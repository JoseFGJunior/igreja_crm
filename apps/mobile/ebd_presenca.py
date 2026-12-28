from django import forms
from django.contrib import messages
from django.contrib.auth.decorators import login_required,permission_required
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db import transaction
from django.http import HttpResponseBadRequest
from django.shortcuts import get_object_or_404,redirect,render
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods
from .escola_models import AlunoBiblico,CursoBiblico,EncontroBiblico,InscricaoBiblica,PresencaBiblica
from .views import get_igreja_selecionada


class EncontroForm(forms.ModelForm):
    inicio=forms.DateTimeField(label='Data e horário',input_formats=['%Y-%m-%dT%H:%M'],widget=forms.DateTimeInput(format='%Y-%m-%dT%H:%M',attrs={'type':'datetime-local','class':'form-control'}))
    class Meta:
        model=EncontroBiblico
        fields=['curso','titulo','inicio','modalidade']
        labels={'curso':'Curso','titulo':'Nome do encontro','modalidade':'Modalidade'}
        widgets={'curso':forms.Select(attrs={'class':'form-select'}),'titulo':forms.TextInput(attrs={'class':'form-control'}),'modalidade':forms.Select(attrs={'class':'form-select'})}
    def __init__(self,*args,**kwargs):
        super().__init__(*args,**kwargs)
        self.fields['curso'].queryset=CursoBiblico.objects.filter(ativo=True).order_by('titulo')
        self.fields['curso'].label_from_instance=lambda c:c.titulo


def eligible_students(meeting):
    return AlunoBiblico.objects.filter(igreja=meeting.igreja,inscricoes__curso=meeting.curso,
        inscricoes__inscrito_em__lte=meeting.inicio).order_by('nome','pk')


@login_required
@permission_required('membros.view_membro',raise_exception=True)
@never_cache
@require_http_methods(['GET','POST'])
def encontros_ebd(request):
    igreja=get_igreja_selecionada(request)
    if not igreja:
        return redirect('dashboard')
    can_edit=request.user.has_perm('membros.change_membro')
    if request.method=='POST' and not can_edit:
        raise PermissionDenied
    form=EncontroForm(request.POST or None)
    if request.method=='POST' and form.is_valid():
        meeting=form.save(commit=False)
        meeting.igreja=igreja
        meeting.criado_por=request.user
        meeting.save()
        messages.success(request,'Encontro cadastrado. A chamada ficará disponível a partir do horário marcado.')
        return redirect('chamada_ebd',encontro_id=meeting.pk)
    meetings=EncontroBiblico.objects.filter(igreja=igreja).select_related('curso')
    course=request.GET.get('curso','')
    if course.isdigit():
        meetings=meetings.filter(curso_id=int(course))
    page=Paginator(meetings,20).get_page(request.GET.get('page'))
    return render(request,'mobile/encontros_ebd.html',{'igreja':igreja,'form':form,'page_obj':page,
        'pode_editar':can_edit,'cursos':CursoBiblico.objects.order_by('titulo'),'curso_selecionado':course})


@login_required
@permission_required('membros.view_membro',raise_exception=True)
@never_cache
@require_http_methods(['GET','POST'])
def chamada_ebd(request,encontro_id):
    igreja=get_igreja_selecionada(request)
    if not igreja:
        return redirect('dashboard')
    meeting=get_object_or_404(EncontroBiblico,pk=encontro_id,igreja=igreja)
    can_edit=request.user.has_perm('membros.change_membro')
    started=meeting.inicio<=timezone.now()
    students=eligible_students(meeting)
    page=Paginator(students,50).get_page(request.GET.get('page'))
    if request.method=='POST':
        if not can_edit:
            raise PermissionDenied
        if not started:
            return HttpResponseBadRequest('A chamada só pode ser registrada a partir do horário do encontro.')
        page_ids={a.pk for a in page.object_list}
        submitted={}
        for key in request.POST:
            if key.startswith('presenca_'):
                value=request.POST.get(key)
                ident=key.removeprefix('presenca_')
                if not ident.isdigit() or int(ident) not in page_ids or value not in dict(PresencaBiblica.SITUACOES):
                    return HttpResponseBadRequest('Aluno ou situação de presença inválidos.')
                submitted[int(ident)]=value
        with transaction.atomic():
            for ident,value in submitted.items():
                PresencaBiblica.objects.update_or_create(encontro=meeting,aluno_id=ident,
                    defaults={'situacao':value,'atualizado_por':request.user})
        messages.success(request,'Chamada salva. Presenças não informadas continuam pendentes.')
        return redirect(request.path+'?page='+str(page.number))
    rows={row.aluno_id:row for row in PresencaBiblica.objects.filter(encontro=meeting,aluno__in=students)}
    counts={'presente':0,'falta':0,'justificada':0}
    for row in rows.values():
        if row.situacao in counts:
            counts[row.situacao]+=1
    for aluno in page.object_list:
        aluno.presenca=rows.get(aluno.pk)
        aluno.situacao=aluno.presenca.situacao if aluno.presenca else 'pendente'
    return render(request,'mobile/chamada_ebd.html',{'igreja':igreja,'encontro':meeting,'page_obj':page,
        'pode_editar':can_edit and started,'futuro':not started,'situacoes':PresencaBiblica.SITUACOES,
        'contagens':counts,'pendentes':students.count()-sum(counts.values())})
