import calendar
from datetime import datetime,time,timedelta
from zoneinfo import ZoneInfo
from django.core.paginator import Paginator
from django.db.models import Count,IntegerField,OuterRef,Q,Subquery
from django.db.models.functions import Coalesce
from django.utils import timezone
from .escola_models import AtividadeBiblica,EncontroBiblico,PresencaBiblica

BRT=ZoneInfo('America/Sao_Paulo')


def registrar_estudo(aluno,licao,concluiu=False):
    now=timezone.now()
    row,_=AtividadeBiblica.objects.get_or_create(aluno=aluno,licao=licao,data=now.astimezone(BRT).date(),
        defaults={'primeiro_em':now,'ultimo_em':now})
    updates={'ultimo_em':now}
    if concluiu and row.concluida_em is None:
        updates['concluida_em']=now
    AtividadeBiblica.objects.filter(pk=row.pk).update(**updates)


def alunos_com_estudo(alunos):
    today=timezone.localdate(timezone=BRT)
    start=today.replace(day=1)
    nextmonth=(start.replace(day=28)+timedelta(days=4)).replace(day=1)
    last=AtividadeBiblica.objects.filter(aluno_id=OuterRef('pk')).order_by('-ultimo_em').values('ultimo_em')[:1]
    days=AtividadeBiblica.objects.filter(aluno_id=OuterRef('pk'),data__gte=start,data__lt=nextmonth).order_by().values('aluno_id').annotate(n=Count('data',distinct=True)).values('n')
    return alunos.annotate(ultimo_estudo=Subquery(last),dias_estudo_mes=Coalesce(Subquery(days,output_field=IntegerField()),0))


def limite_dias(days):
    today=timezone.localdate(timezone=BRT)
    return datetime.combine(today-timedelta(days=days-1),time.min,tzinfo=BRT)


def selo_estudo(last):
    if not last:
        return {'texto':'Ainda não estudou','cor':'secondary','dias':None}
    days=max(0,(timezone.localdate(timezone=BRT)-last.astimezone(BRT).date()).days)
    if days>=30:
        color='danger'
    elif days>=15:
        color='warning'
    elif days>=7:
        color='info'
    else:
        color='success'
    text='Estudou hoje' if days==0 else f'Há {days} dia'+('s' if days!=1 else '')+' sem estudar'
    return {'texto':text,'cor':color,'dias':days}


def frequencia_aluno(request,aluno,inscricoes):
    today=timezone.localdate(timezone=BRT)
    try:
        month=datetime.strptime(request.GET.get('mes',''),'%Y-%m').date().replace(day=1)
        if not 2000<=month.year<=2100:
            raise ValueError
    except (ValueError,TypeError):
        month=today.replace(day=1)
    end=(month.replace(day=28)+timedelta(days=4)).replace(day=1)
    previous=(month-timedelta(days=1)).replace(day=1)
    course=request.GET.get('curso','')
    course_id=int(course) if course.isdigit() and any(i.curso_id==int(course) for i in inscricoes) else None
    records=AtividadeBiblica.objects.filter(aluno=aluno)
    if course_id:
        records=records.filter(licao__modulo__curso_id=course_id)
    last=records.order_by('-ultimo_em').values_list('ultimo_em',flat=True).first()
    monthly=records.filter(data__gte=month,data__lt=end)
    stats={row['data']:row for row in monthly.values('data').annotate(licoes=Count('id'),concluidas=Count('id',filter=Q(concluida_em__isnull=False)))}
    weeks=[]
    for week in calendar.Calendar().monthdatescalendar(month.year,month.month):
        weeks.append([{'data':day,'atual':day.month==month.month,'hoje':day==today,**stats.get(day,{'licoes':0,'concluidas':0})} for day in week])
    history=Paginator(monthly.select_related('licao__modulo__curso').order_by('-ultimo_em','-pk'),20).get_page(request.GET.get('historico_page'))
    eligible=Q(pk__in=[])
    for enrollment in inscricoes:
        if not course_id or enrollment.curso_id==course_id:
            eligible|=Q(curso_id=enrollment.curso_id,inicio__gte=enrollment.inscrito_em)
    meetings=EncontroBiblico.objects.filter(igreja=aluno.igreja,inicio__lte=timezone.now()).filter(eligible)
    attendance=PresencaBiblica.objects.filter(aluno=aluno,encontro__in=meetings)
    counts={row['situacao']:row['n'] for row in attendance.values('situacao').annotate(n=Count('id'))}
    present=counts.get('presente',0)
    absent=counts.get('falta',0)
    justified=counts.get('justificada',0)
    marked=present+absent+justified
    params=request.GET.copy()
    params.pop('historico_page',None)
    return {'mes':month,'anterior':previous.strftime('%Y-%m'),'proximo':end.strftime('%Y-%m'),
        'curso_id':course_id,'semanas':weeks,'dias':len(stats),'conclusoes':monthly.filter(concluida_em__isnull=False).count(),
        'ultimo_estudo':last,'selo':selo_estudo(last),'historico':history,'params':params.urlencode(),
        'presencas':present,'faltas':absent,'justificadas':justified,'pendentes':meetings.count()-marked,
        'percentual_presenca':round(present/marked*100) if marked else None}
