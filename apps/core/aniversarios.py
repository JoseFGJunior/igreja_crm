from datetime import date,timedelta
import uuid
from django.db import transaction
from .models import VersiculoAniversario,SequenciaVersiculoAniversario,MensagemAniversariantesGerada
from apps.igrejas.models import Igreja
from zoneinfo import ZoneInfo
from urllib.parse import urlencode,quote
from django import forms
from django.contrib import messages
from django.contrib.auth.decorators import login_required,permission_required
from django.http import HttpResponse,HttpResponseBadRequest,Http404
from django.shortcuts import redirect,render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET,require_http_methods
from apps.membros.models import Membro
from apps.mobile.models import ConfiguracaoApp
from apps.portal.models import ConfiguracaoSiteIgreja
from .views import get_igreja_selecionada
from .aniversario_arte import BirthdayRow,pages,render_card


class BirthdayFilter(forms.Form):
    periodo=forms.ChoiceField(choices=[('dia','Aniversariantes do dia'),('semana','Aniversariantes da semana')],initial='semana')
    data=forms.DateField(widget=forms.DateInput(attrs={'type':'date'}))
    visitantes=forms.BooleanField(required=False,label='Incluir visitantes')
    def __init__(self,*args,**kwargs):
        super().__init__(*args,**kwargs)
        for field in self.fields.values():field.widget.attrs['class']='form-check-input' if isinstance(field,forms.BooleanField) else 'form-select' if isinstance(field,forms.ChoiceField) else 'form-control'


class ChurchLogoForm(forms.Form):
    logo=forms.ImageField(label='Logo da igreja')
    def clean_logo(self):
        image=self.cleaned_data['logo']
        if image.size>5*1024*1024:raise forms.ValidationError('A imagem deve ter até 5 MB.')
        if image.image.format not in ['PNG','JPEG','WEBP']:raise forms.ValidationError('Envie uma imagem PNG, JPG ou WebP.')
        if image.image.width*image.image.height>25_000_000:raise forms.ValidationError('A imagem tem resolução muito grande.')
        return image


def selection(igreja,data):
    today=timezone.localdate(timezone=ZoneInfo('America/Sao_Paulo'))
    form=BirthdayFilter(data or {'periodo':'semana','data':today.isoformat()})
    if not form.is_valid():return form,None
    reference=form.cleaned_data['data']
    if not 1900<=reference.year<=2100:return form,None
    period=form.cleaned_data['periodo']
    start=reference if period=='dia' else reference-timedelta(days=reference.weekday())
    end=start if period=='dia' else start+timedelta(days=6)
    days={((start+timedelta(days=i)).month,(start+timedelta(days=i)).day):start+timedelta(days=i) for i in range((end-start).days+1)}
    statuses=['MEMBRO','CONGREGADO']+(['VISITANTE'] if form.cleaned_data['visitantes'] else [])
    # Matching actual month/day handles New Year and Feb 29 without inventing dates.
    members=Membro.objects.filter(igreja=igreja,status__in=statuses).exclude(data_nascimento__isnull=True).only('nome','status','data_nascimento')
    rows=[BirthdayRow(m.nome,m.get_status_display(),days[(m.data_nascimento.month,m.data_nascimento.day)]) for m in members if (m.data_nascimento.month,m.data_nascimento.day) in days]
    rows.sort(key=lambda r:(r.dia,r.nome.casefold()))
    chunks=pages(rows)
    return form,{'rows':rows,'chunks':chunks,'period':period,'reference':reference,'start':start,'end':end}


def church_logo(igreja):
    app=ConfiguracaoApp.objects.filter(igreja=igreja).first()
    if app and app.logo:return app.logo
    portal=ConfiguracaoSiteIgreja.objects.filter(igreja=igreja).first()
    return portal.logo if portal and portal.logo else None


def saved_selection(batch):
    rows=[BirthdayRow(row['nome'],row['categoria'],date.fromisoformat(row['dia'])) for row in batch.aniversariantes]
    return {'rows':rows,'chunks':pages(rows),'period':batch.periodo,'reference':batch.referencia,
            'start':batch.inicio,'end':batch.fim,'verse':batch.versiculo_texto,'verse_reference':batch.versiculo_referencia}


@transaction.atomic
def generate_message(igreja,selected,pedido):
    # The existing church row serializes first use as well as later rotations.
    Igreja.objects.select_for_update().get(pk=igreja.pk)
    previous=MensagemAniversariantesGerada.objects.filter(igreja=igreja,pedido=pedido).first()
    if previous:return previous
    if not selected['rows']:return None
    counter,_=SequenciaVersiculoAniversario.objects.get_or_create(igreja=igreja)
    verse=VersiculoAniversario.objects.filter(ordem__gt=counter.ultima_ordem).first() or VersiculoAniversario.objects.first()
    if verse is None:raise RuntimeError('Versículos de aniversário não cadastrados.')
    batch=MensagemAniversariantesGerada.objects.create(igreja=igreja,pedido=pedido,versiculo=verse,
        versiculo_texto=verse.texto,versiculo_referencia=verse.referencia,periodo=selected['period'],
        referencia=selected['reference'],inicio=selected['start'],fim=selected['end'],
        aniversariantes=[{'nome':row.nome,'categoria':row.categoria,'dia':row.dia.isoformat()} for row in selected['rows']])
    counter.ultima_ordem=verse.ordem;counter.save(update_fields=['ultima_ordem'])
    return batch


def requested_batch(igreja,value):
    try:return MensagemAniversariantesGerada.objects.get(igreja=igreja,pk=uuid.UUID(str(value)))
    except (ValueError,TypeError,AttributeError,MensagemAniversariantesGerada.DoesNotExist):raise Http404


def share_text(igreja,selected,rows,page,total):
    period=selected['period']
    title='Aniversariantes do dia' if period=='dia' else 'Aniversariantes da semana'
    interval=selected['start'].strftime('%d/%m/%Y') if period=='dia' else selected['start'].strftime('%d/%m')+' a '+selected['end'].strftime('%d/%m/%Y')
    lines=[f'🎉 {title} — {interval}',igreja.nome,'']
    for row in rows:lines.append(f'🎂 {row.nome} — {row.dia:%d/%m} ({row.categoria})')
    lines+=['','Que Deus continue abençoando a vida de cada um, com saúde, paz, alegria e muitas vitórias!']
    if selected.get('verse'):
        lines+=['',selected['verse']+' — '+selected['verse_reference'],'Bíblia Livre © 2018 Diego Santos, Mario Sérgio e Marco Teles. CC BY 3.0 Brasil. https://creativecommons.org/licenses/by/3.0/br/']
    if total>1:lines.append(f'Cartão {page} de {total}.')
    return '\n'.join(lines)


@login_required
@permission_required('membros.view_membro',raise_exception=True)
@never_cache
@require_http_methods(['GET','POST'])
def aniversarios_compartilhar(request):
    igreja=get_igreja_selecionada(request)
    if not igreja:return redirect('dashboard')
    can_logo=request.user.has_perm('mobile.change_configuracaoapp')
    logo_form=ChurchLogoForm()
    batch=None
    if request.method=='POST' and (request.POST.get('acao')=='logo' or 'logo' in request.FILES):
        if not can_logo:
            from django.core.exceptions import PermissionDenied
            raise PermissionDenied
        logo_form=ChurchLogoForm(request.POST,request.FILES)
        if logo_form.is_valid():
            config,_=ConfiguracaoApp.objects.get_or_create(igreja=igreja)
            config.logo.save('logo-igreja.'+logo_form.cleaned_data['logo'].image.format.lower().replace('jpeg','jpg'),logo_form.cleaned_data['logo'],save=True)
            messages.success(request,'Logo salva no cadastro da igreja e disponível para os cartões e o aplicativo.')
            return redirect(request.get_full_path())
    if request.method=='POST' and request.POST.get('acao')=='gerar':
        form,selected=selection(igreja,request.POST)
        try:pedido=uuid.UUID(request.POST.get('pedido',''))
        except (ValueError,TypeError,AttributeError):return HttpResponseBadRequest('Atualize a página e tente gerar a mensagem novamente.')
        if selected:
            batch=generate_message(igreja,selected,pedido)
            if batch:return redirect(reverse('aniversarios_compartilhar')+'?'+urlencode({'mensagem':batch.pk}))
    elif request.GET.get('mensagem'):
        batch=requested_batch(igreja,request.GET['mensagem'])
        selected=saved_selection(batch)
        form=BirthdayFilter({'periodo':batch.periodo,'data':batch.referencia.isoformat(),
                            'visitantes':'on' if any(row.categoria=='Visitante' for row in selected['rows']) else ''})
    else:
        form,selected=selection(igreja,request.GET)
    cards=[]
    if batch:
        selected=saved_selection(batch)
        for i,rows in enumerate(selected['chunks'],1):
            text=share_text(igreja,selected,rows,i,len(selected['chunks']))
            cards.append({'page':i,'url':reverse('aniversario_cartao')+'?'+urlencode({'mensagem':batch.pk,'pagina':i}),
                'text':text,'whatsapp':'https://wa.me/?text='+quote(text),
                'filename':f'aniversariantes-{selected["period"]}-{selected["reference"].isoformat()}-{i}.png'})
    return render(request,'core/aniversariantes_compartilhar.html',{'pedido':str(uuid.uuid4()),'igreja':igreja,'form':form,'selecionado':selected,'cartoes':cards,'logo':church_logo(igreja),'logo_form':logo_form,'pode_logo':can_logo})


@login_required
@permission_required('membros.view_membro',raise_exception=True)
@never_cache
@require_GET
def aniversario_cartao(request):
    igreja=get_igreja_selecionada(request)
    if not igreja:raise Http404
    batch=requested_batch(igreja,request.GET.get('mensagem'))
    selected=saved_selection(batch)
    try:page=int(request.GET.get('pagina','1'))
    except ValueError:return HttpResponseBadRequest('Página inválida.')
    if page<1 or page>len(selected['chunks']):raise Http404
    output=render_card(selected['chunks'][page-1],igreja.nome,selected['period'],selected['start'],selected['end'],page,len(selected['chunks']),church_logo(igreja),verse=selected['verse'],verse_reference=selected['verse_reference'])
    response=HttpResponse(output,content_type='image/png')
    disposition='attachment' if request.GET.get('baixar')=='1' else 'inline'
    response['Content-Disposition']=f'{disposition}; filename="aniversariantes-{selected["period"]}-{selected["reference"].isoformat()}-{page}.png"'
    response['X-Content-Type-Options']='nosniff'
    return response
