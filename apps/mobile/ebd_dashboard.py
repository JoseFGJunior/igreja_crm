from collections import defaultdict

from django.contrib.auth.decorators import login_required, permission_required
from django.core.paginator import Paginator
from django.db.models import Count, F, IntegerField, OuterRef, Q, Subquery
from django.db.models.functions import Coalesce
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET

from .escola_models import AlunoBiblico, CursoBiblico, InscricaoBiblica, LicaoBiblica, ProgressoBiblico
from .views import get_igreja_selecionada
from .ebd_frequencia import alunos_com_estudo,limite_dias,selo_estudo,frequencia_aluno


def enrollments(igreja):
    done = ProgressoBiblico.objects.filter(aluno_id=OuterRef('aluno_id'),licao__modulo__curso_id=OuterRef('curso_id')).order_by().values('aluno_id').annotate(n=Count('pk')).values('n')
    total = LicaoBiblica.objects.filter(modulo__curso_id=OuterRef('curso_id')).order_by().values('modulo__curso_id').annotate(n=Count('pk')).values('n')
    return InscricaoBiblica.objects.filter(aluno__igreja=igreja).select_related('curso','aluno').annotate(
        concluidas=Coalesce(Subquery(done,output_field=IntegerField()),0),
        total=Coalesce(Subquery(total,output_field=IntegerField()),0))


def status(item):
    if item.total and item.concluidas >= item.total:
        return 'concluido'
    return 'andamento' if item.iniciado_em or item.concluidas else 'nao_iniciado'


LABELS = {'concluido':'Concluído','andamento':'Em andamento','nao_iniciado':'Não iniciado'}


def decorate(item):
    item.situacao=status(item)
    item.rotulo=LABELS[item.situacao]
    item.percentual=min(100,round(item.concluidas/item.total*100)) if item.total else 0
    return item


@login_required
@permission_required('membros.view_membro',raise_exception=True)
@never_cache
@require_GET
def gestao_ebd(request):
    igreja=get_igreja_selecionada(request)
    if not igreja:
        return redirect('dashboard')
    alunos=alunos_com_estudo(AlunoBiblico.objects.filter(igreja=igreja))
    alertas={'sete':alunos.filter(ultimo_estudo__lt=limite_dias(7)).count(),
        'quinze':alunos.filter(ultimo_estudo__lt=limite_dias(15)).count(),
        'trinta':alunos.filter(ultimo_estudo__lt=limite_dias(30)).count(),
        'nunca':alunos.filter(ultimo_estudo__isnull=True).count()}
    all_enrollments=enrollments(igreja)
    summary=defaultdict(lambda:{'inscritos':0,'nao_iniciado':0,'andamento':0,'concluido':0})
    totals={'inscritos':0,'nao_iniciado':0,'andamento':0,'concluido':0}
    for item in all_enrollments.iterator():
        key=status(item)
        summary[item.curso_id]['inscritos']+=1
        summary[item.curso_id][key]+=1
        totals['inscritos']+=1
        totals[key]+=1
    courses=[]
    for course in CursoBiblico.objects.order_by('titulo','pk'):
        courses.append({'curso':course,**summary[course.pk]})
    cadastro_total=alunos.count()
    sem_inscricao=alunos.exclude(inscricoes__isnull=False).count()
    telefone_pendente=alunos.filter(telefone='').count()
    inatividade=request.GET.get('inatividade','')
    if inatividade in ('7','15','30'):
        alunos=alunos.filter(ultimo_estudo__lt=limite_dias(int(inatividade)))
    elif inatividade=='nunca':
        alunos=alunos.filter(ultimo_estudo__isnull=True)
    elif inatividade=='ativo':
        alunos=alunos.filter(ultimo_estudo__gte=limite_dias(7))
    else:
        inatividade=''
    selected_course=request.GET.get('curso','')
    selected_course=int(selected_course) if selected_course.isdigit() and any(c['curso'].pk==int(selected_course) for c in courses) else None
    selected_status=request.GET.get('situacao','')
    if selected_status not in ('nao_iniciado','andamento','concluido','sem_inscricao'):
        selected_status=''
    query=request.GET.get('q','').strip()[:120]
    if query:
        digits=''.join(c for c in query if c.isdigit())
        matching=Q(nome__icontains=query)|Q(usuario__icontains=query)|Q(telefone__icontains=query)
        if len(digits)>=3:
            matching|=Q(telefone__icontains=digits)
        alunos=alunos.filter(matching)
    matched=all_enrollments
    if selected_course:
        matched=matched.filter(curso_id=selected_course)
    if selected_status=='nao_iniciado':
        matched=matched.filter(concluidas=0,iniciado_em__isnull=True)
    elif selected_status=='andamento':
        matched=matched.filter(Q(concluidas__gt=0)|Q(iniciado_em__isnull=False)).exclude(total__gt=0,concluidas__gte=F('total'))
    elif selected_status=='concluido':
        matched=matched.filter(total__gt=0,concluidas__gte=F('total'))
    if selected_status=='sem_inscricao':
        alunos=alunos.filter(inscricoes__isnull=True)
        if selected_course:
            alunos=alunos.none()
    elif selected_course or selected_status:
        alunos=alunos.filter(pk__in=matched.values('aluno_id'))
    page=Paginator(alunos.order_by('nome','pk'),25).get_page(request.GET.get('page'))
    per_student=defaultdict(list)
    for item in matched.filter(aluno_id__in=[a.pk for a in page.object_list]).order_by('curso__titulo'):
        per_student[item.aluno_id].append(decorate(item))
    for aluno in page.object_list:
        aluno.selo_estudo=selo_estudo(aluno.ultimo_estudo)
        aluno.cursos=per_student[aluno.pk]
        activities=[i.ultima_atividade_em for i in aluno.cursos if i.ultima_atividade_em]
        if aluno.ultimo_acesso_em:
            activities.append(aluno.ultimo_acesso_em)
        aluno.ultima_atividade=max(activities) if activities else None
    params=request.GET.copy()
    params.pop('page',None)
    return render(request,'mobile/gestao_ebd.html',{'igreja':igreja,'cursos':courses,'totais':totals,
        'total_alunos':cadastro_total,'sem_inscricao':sem_inscricao,'telefone_pendente':telefone_pendente,
        'page_obj':page,'curso_selecionado':selected_course,'situacao_selecionada':selected_status,
        'q':query,'query_string':params.urlencode(),'alertas':alertas,'inatividade':inatividade})


@login_required
@permission_required('membros.view_membro',raise_exception=True)
@never_cache
@require_GET
def aluno_ebd(request,aluno_id):
    igreja=get_igreja_selecionada(request)
    if not igreja:
        return redirect('dashboard')
    aluno=get_object_or_404(AlunoBiblico,pk=aluno_id,igreja=igreja)
    inscritos=list(enrollments(igreja).filter(aluno=aluno).order_by('curso__titulo'))
    completed=dict(ProgressoBiblico.objects.filter(aluno=aluno).values_list('licao_id','concluido_em'))
    for item in inscritos:
        decorate(item)
        modules=[]
        for module in item.curso.modulos.prefetch_related('licoes').all():
            lessons=list(module.licoes.all())
            for lesson in lessons:
                lesson.concluido_em=completed.get(lesson.pk)
            modules.append({'modulo':module,'licoes':lessons,'concluidas':sum(l.pk in completed for l in lessons),'total':len(lessons)})
        item.modulos_progresso=modules
    return render(request,'mobile/aluno_ebd.html',{'igreja':igreja,'aluno':aluno,'inscricoes':inscritos,
        'frequencia':frequencia_aluno(request,aluno,inscritos)})
