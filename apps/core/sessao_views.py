from functools import wraps
import hashlib
from html import escape
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.contrib.postgres.search import SearchQuery,SearchVector
from django.core.exceptions import PermissionDenied,ValidationError
from django.core.paginator import Paginator
from django.db.models import Exists,OuterRef,Q,Max
from django.http import Http404,HttpResponse
from django.shortcuts import get_object_or_404,redirect,render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.clickjacking import xframe_options_sameorigin
from django.views.decorators.http import require_http_methods,require_GET,require_POST
from .views import get_igreja_selecionada
from .sessao_models import SessaoAdministrativa as Sessao,VersaoAta,DocumentoAta,ConteudoDocumentoAta
from .sessao_forms import SessionForm,DraftForm,ImportForm,TransitionForm,ApproveForm
from .sessao_html import sanitize,plain,search_text
from .sessao_pdf import session_pdf
from . import sessao_services as service

def has(user,permission):return user.has_perm('core.'+permission)

def protected(permission=None):
    def decorate(view):
        @login_required
        @never_cache
        @wraps(view)
        def wrapper(request,*args,**kwargs):
            if not has(request.user,'view_sessaoadministrativa') or (permission and not has(request.user,permission)):raise PermissionDenied
            request.sessao_igreja=get_igreja_selecionada(request)
            if not request.sessao_igreja:raise Http404
            return view(request,*args,**kwargs)
        return wrapper
    return decorate

def session(request,pk):return get_object_or_404(Sessao.objects.select_related('igreja'),pk=pk,igreja=request.sessao_igreja)

def can_read(user):return any(has(user,p) for p in ['consultar_documento_ata','editar_ata','aprovar_ata','consultar_historico_ata'])

def visible_versions(request,sessao):
    qs=sessao.versoes.all()
    if has(request.user,'consultar_historico_ata'):return qs
    if not can_read(request.user):return qs.none()
    drafts=Q(estado='rascunho') if has(request.user,'aprovar_ata') else Q(estado='rascunho',criado_por=request.user) if has(request.user,'editar_ata') else Q(pk__in=[])
    return qs.filter(Q(estado='aprovada')|drafts)

def version(request,sessao,pk):
    try:pk=int(pk)
    except (ValueError,TypeError):raise Http404
    return get_object_or_404(visible_versions(request,sessao),pk=pk)

def errors(form,exc):
    for text in exc.messages:form.add_error(None,text)

def context(request,sessao=None,**extra):
    return {'igreja':request.sessao_igreja,'sessao':sessao,'pode_gerir':has(request.user,'gerir_sessao'),
            'pode_editar_ata':has(request.user,'editar_ata'),'pode_documento':has(request.user,'consultar_documento_ata'),
            'pode_aprovar':has(request.user,'aprovar_ata'),'pode_historico':has(request.user,'consultar_historico_ata'),**extra}

@protected()
@require_GET
def list_sessions(request):
    qs=Sessao.objects.filter(igreja=request.sessao_igreja)
    year=request.GET.get('ano','');kind=request.GET.get('tipo','');status=request.GET.get('situacao','');query=request.GET.get('q','').strip()[:150]
    if year:
        try:qs=qs.filter(ano=int(year))
        except ValueError:qs=qs.none()
    if kind:qs=qs.filter(tipo=kind)
    if status:qs=qs.filter(situacao=status)
    scope=request.GET.get('escopo','oficial')
    if scope=='historico' and not has(request.user,'consultar_historico_ata'):raise PermissionDenied
    if query:
        normalized=search_text(query)
        search=SearchQuery(normalized,config='portuguese',search_type='plain')
        qs=qs.annotate(busca=SearchVector('texto_busca',config='portuguese'))
        match=Q(busca=search)|Q(texto_busca__icontains=normalized)
        number=query.split('/')
        if number[0].isdigit():
            match|=Q(numero=int(number[0]))
            if len(number)==2 and number[1].isdigit():match=Q(numero=int(number[0]),ano=int(number[1]))
        if can_read(request.user):
            versions=VersaoAta.objects.filter(sessao_id=OuterRef('pk')).annotate(busca=SearchVector('texto_busca',config='portuguese')).filter(Q(busca=search)|Q(texto_busca__icontains=normalized))
            if scope!='historico':versions=versions.filter(estado='aprovada')
            qs=qs.annotate(ata_corresponde=Exists(versions));match|=Q(ata_corresponde=True)
        qs=qs.filter(match)
    qs=qs.annotate(tem_ata=Exists(VersaoAta.objects.filter(sessao_id=OuterRef('pk'))))
    page=Paginator(qs,20).get_page(request.GET.get('page'))
    params=request.GET.copy();params.pop('page',None)
    return render(request,'core/sessoes/list.html',context(request,page=page,filtro=request.GET,tipos=Sessao.Tipo.choices,situacoes=Sessao.Situacao.choices,params=params.urlencode()))

@protected('gerir_sessao')
@require_http_methods(['GET','POST'])
def edit_session(request,pk=None):
    sessao=session(request,pk) if pk else None
    if sessao:
        try:service.editable_session(sessao)
        except ValidationError as exc:
            messages.error(request,' '.join(exc.messages));return redirect('sessoes:detail',pk=pk)
    initial={name:getattr(sessao,name) for name in ['numero','data','horario','tipo','presidente','primeira_secretaria','segunda_secretaria','pauta_html']} if sessao else {'data':timezone.localdate(),'tipo':'ordinaria'}
    if sessao:initial['token']=sessao.atualizado_em.isoformat()
    form=SessionForm(request.POST if request.method=='POST' else None,initial=initial)
    if request.method=='POST' and form.is_valid():
        try:
            saved=service.save_session(request.sessao_igreja,request.user,form.cleaned_data,pk,form.cleaned_data.get('token'))
            messages.success(request,'Sessão salva.');return redirect('sessoes:detail',pk=saved.pk)
        except ValidationError as exc:errors(form,exc)
    year=initial['data'].year
    suggested=(Sessao.objects.filter(igreja=request.sessao_igreja,ano=year).aggregate(m=Max('numero'))['m'] or 0)+1
    return render(request,'core/sessoes/form.html',context(request,sessao,form=form,title='Editar sessão' if sessao else 'Nova sessão',suggested=suggested))

@protected()
@require_GET
def detail(request,pk):
    sessao=session(request,pk)
    versions=visible_versions(request,sessao).select_related('criado_por','aprovado_por')
    current=versions.filter(estado='aprovada').first()
    chosen=version(request,sessao,request.GET['versao']) if request.GET.get('versao') else current or versions.first()
    docs=[]
    if chosen and has(request.user,'consultar_documento_ata'):
        available=chosen.documentos.all()
        docs=list(available if has(request.user,'consultar_historico_ata') else available[:1])
    draft_editable=chosen and chosen.estado=='rascunho' and has(request.user,'editar_ata') and sessao.situacao!='cancelada'
    return render(request,'core/sessoes/detail.html',context(request,sessao,versions=versions,atual=current,versao=chosen,documentos=docs,
        pauta=sanitize(sessao.pauta_html),conteudo=sanitize(chosen.conteudo_html) if chosen else '',editar_rascunho=draft_editable,
        import_form=ImportForm(),status_form=TransitionForm(),approve_form=ApproveForm(initial={'token':chosen.atualizado_em.isoformat() if chosen else '', 'session_token':sessao.atualizado_em.isoformat()})))

def pdf_response(data,filename,download=False):
    response=HttpResponse(data,content_type='application/pdf')
    response['Content-Disposition']=('attachment' if download else 'inline')+f'; filename="{filename}"'
    response['X-Content-Type-Options']='nosniff'
    response['Content-Security-Policy']="sandbox; default-src 'none'; frame-ancestors 'self'"
    response['Cache-Control']='private, no-store, max-age=0'
    response['X-Robots-Tag']='noindex, nofollow'
    return response

@protected()
@require_GET
@xframe_options_sameorigin
def agenda_pdf(request,pk):
    sessao=session(request,pk)
    return pdf_response(session_pdf(sessao,'Pauta',sessao.pauta_html,notes=True),f'pauta-{sessao.numero}-{sessao.ano}.pdf',request.GET.get('baixar')=='1')

@protected('editar_ata')
@require_http_methods(['GET','POST'])
def upload_minutes(request,pk):
    sessao=session(request,pk)
    form=ImportForm(request.POST if request.method=='POST' else None,request.FILES if request.method=='POST' else None)
    if request.method=='POST' and form.is_valid():
        try:
            parsed=service.parse_upload(form.cleaned_data['arquivo'])
            saved=service.import_minutes(sessao,request.user,parsed,form.cleaned_data['justificativa'])
            messages.success(request,'PDF original arquivado. Revise o documento antes de aprovar.')
            return redirect(reverse('sessoes:detail',args=[pk])+f'?versao={saved.pk}')
        except ValidationError as exc:errors(form,exc)
    return render(request,'core/sessoes/form.html',context(request,sessao,form=form,title='Importar ata em PDF',upload=True))

@protected('editar_ata')
@require_http_methods(['GET','POST'])
def edit_minutes(request,pk,version_id=None):
    sessao=session(request,pk)
    chosen=version(request,sessao,version_id) if version_id else None
    base=version(request,sessao,request.GET['base']) if request.GET.get('base') and not chosen else None
    if chosen and chosen.estado!='rascunho':
        messages.error(request,'Esta versão está preservada. Use Nova versão para corrigir.');return redirect('sessoes:detail',pk=pk)
    initial={'conteudo_html':sanitize(chosen.conteudo_html) if chosen else sanitize(base.conteudo_html) if base else '',
             'justificativa':chosen.justificativa if chosen else '', 'token':chosen.atualizado_em.isoformat() if chosen else ''}
    if base and request.GET.get('extraido')=='1':initial['conteudo_html']='<p>'+escape(base.texto_extraido).replace('\n','<br>')+'</p>'
    form=DraftForm(request.POST if request.method=='POST' else None,initial=initial)
    if request.method=='POST' and form.is_valid():
        try:
            saved=service.save_draft(sessao,request.user,form.cleaned_data['conteudo_html'],form.cleaned_data['justificativa'],version_id,base.pk if base else None,form.cleaned_data.get('token'))
            messages.success(request,'Rascunho salvo com PDF disponível para revisão.')
            return redirect(reverse('sessoes:detail',args=[pk])+f'?versao={saved.pk}')
        except ValidationError as exc:errors(form,exc)
    return render(request,'core/sessoes/form.html',context(request,sessao,form=form,title=f'Editar rascunho v{chosen.numero}' if chosen else 'Nova versão da ata',draft=True))

@protected('editar_ata')
@require_POST
def minutes_pdf(request,pk,version_id):
    sessao=session(request,pk);version(request,sessao,version_id)
    try:service.generate_pdf(sessao,request.user,version_id);messages.success(request,'PDF gerado para revisão.')
    except ValidationError as exc:messages.error(request,' '.join(exc.messages))
    return redirect(reverse('sessoes:detail',args=[pk])+f'?versao={version_id}')

@protected('aprovar_ata')
@require_POST
def approve_minutes(request,pk,version_id):
    if not has(request.user,'consultar_documento_ata'):raise PermissionDenied
    sessao=session(request,pk);version(request,sessao,version_id)
    form=ApproveForm(request.POST)
    try:
        if not form.is_valid():raise ValidationError('Confirme a revisão do conteúdo e do PDF.')
        service.approve(sessao,request.user,version_id,form.cleaned_data['revisado'],form.cleaned_data['token'],form.cleaned_data['session_token']);messages.success(request,'Ata aprovada. A versão anterior permanece no histórico.')
    except ValidationError as exc:messages.error(request,' '.join(exc.messages))
    return redirect(reverse('sessoes:detail',args=[pk])+f'?versao={version_id}')

@protected('consultar_historico_ata')
@require_GET
def history(request,pk):
    sessao=session(request,pk)
    return render(request,'core/sessoes/history.html',context(request,sessao,versions=sessao.versoes.select_related('criado_por','aprovado_por'),
        eventos=Paginator(sessao.eventos_auditoria.select_related('usuario'),30).get_page(request.GET.get('page'))))

@protected('consultar_documento_ata')
@require_GET
@xframe_options_sameorigin
def document_view(request,pk,doc_id,download=False):
    sessao=session(request,pk)
    doc=get_object_or_404(DocumentoAta.objects.select_related('versao'),pk=doc_id,versao__sessao=sessao)
    version(request,sessao,doc.versao_id)
    if not has(request.user,'consultar_historico_ata') and doc.pk!=doc.versao.documentos.first().pk:raise Http404
    content=get_object_or_404(ConteudoDocumentoAta,documento=doc)
    data=bytes(content.dados)
    if len(data)!=doc.tamanho or hashlib.sha256(data).hexdigest()!=doc.sha256:raise Http404
    response=pdf_response(data,f'ata-{sessao.numero}-{sessao.ano}-v{doc.versao.numero}-{doc.tipo}.pdf',download)
    service.audit(sessao,request.user,'documento_baixado' if download else 'documento_consultado',doc.versao,documento=doc.pk)
    return response

@protected()
@require_POST
def change_status(request,pk):
    sessao=session(request,pk);form=TransitionForm(request.POST)
    target=request.POST.get('situacao')
    if not has(request.user,'aprovar_ata' if target=='finalizada' else 'gerir_sessao'):raise PermissionDenied
    if form.is_valid():
        try:service.transition(sessao,request.user,form.cleaned_data['situacao'],form.cleaned_data['motivo']);messages.success(request,'Situação atualizada.')
        except ValidationError as exc:messages.error(request,' '.join(exc.messages))
    else:messages.error(request,'Confira a situação e o motivo informados.')
    return redirect('sessoes:detail',pk=pk)
