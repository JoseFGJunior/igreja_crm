from datetime import datetime,timedelta,timezone as dt_timezone
from types import SimpleNamespace
from unittest.mock import patch
import importlib
from django.apps import apps
from django.contrib.auth.hashers import make_password
from django.contrib.auth.models import Permission
from django.db import connection
from django.test import Client,TestCase
from django.urls import reverse
from django.utils import timezone
from apps.accounts.models import Usuario,UsuarioIgreja
from apps.igrejas.models import Igreja
from apps.mobile.models import ConfiguracaoApp
from apps.mobile.ebd_frequencia import registrar_estudo,alunos_com_estudo
from apps.mobile.escola_models import (AlunoBiblico,AtividadeBiblica,CursoBiblico,EncontroBiblico,InscricaoBiblica,LicaoBiblica,PresencaBiblica,ProgressoBiblico)


class TrackingStudyTests(TestCase):
    def setUp(self):
        self.church=Igreja.objects.create(nome='Igreja de estudo',slug='freq')
        ConfiguracaoApp.objects.create(igreja=self.church,ativo=True)
        self.course=CursoBiblico.objects.get(slug='reconstruindo-vidas')
        self.lesson=self.course.modulos.get(ordem=1).licoes.first()
        self.client.post('/api/mobile/v1/escola/autenticar/?tenant=freq',{'acao':'cadastrar','nome':'Aluno de frequência','usuario':'aluno','telefone':'81987654321','senha':'Senha-segura-2026!'},content_type='application/json')
        self.client.post('/api/mobile/v1/escola/inscrever/?tenant=freq',{'curso_id':self.course.pk},content_type='application/json')
        self.aluno=AlunoBiblico.objects.get(igreja=self.church)

    def getlesson(self,lesson=None):
        return self.client.get(f'/api/mobile/v1/escola/licao/?tenant=freq&id={(lesson or self.lesson).pk}')

    def answer(self,value):
        return self.client.post('/api/mobile/v1/escola/licao/?tenant=freq',{'id':self.lesson.pk,'resposta':value},content_type='application/json')

    def test_catalog_login_and_enrollment_are_not_study_presence(self):
        self.client.get('/api/mobile/v1/escola/catalogo/?tenant=freq')
        self.assertEqual(AtividadeBiblica.objects.count(),0)
        self.assertEqual(self.getlesson().status_code,200)
        self.assertEqual(self.getlesson().status_code,200)
        self.assertEqual(AtividadeBiblica.objects.count(),1)

    def test_multiple_lessons_same_day_count_one_study_day(self):
        self.getlesson()
        other=self.course.modulos.get(ordem=2).licoes.first()
        self.getlesson(other)
        self.assertEqual(AtividadeBiblica.objects.count(),2)
        aluno=alunos_com_estudo(AlunoBiblico.objects.filter(pk=self.aluno.pk)).get()
        self.assertEqual(aluno.dias_estudo_mes,1)

    def test_failed_requests_do_not_count_as_study(self):
        self.assertEqual(self.answer(None).status_code,400)
        self.assertEqual(self.getlesson(self.course.modulos.get(ordem=1).licoes.get(ordem=2)).status_code,409)
        self.assertEqual(AtividadeBiblica.objects.count(),0)
        anonymous=Client()
        self.assertEqual(anonymous.get(f'/api/mobile/v1/escola/licao/?tenant=freq&id={self.lesson.pk}').status_code,401)
        self.assertEqual(AtividadeBiblica.objects.count(),0)

    def test_completion_and_revision_do_not_invent_new_completions(self):
        correct=self.lesson.conteudo['pergunta']['correta']
        self.answer((correct+1)%3)
        self.assertIsNone(AtividadeBiblica.objects.get().concluida_em)
        self.answer(correct)
        original=AtividadeBiblica.objects.get().concluida_em
        self.answer(correct)
        self.assertEqual(AtividadeBiblica.objects.get().concluida_em,original)
        tomorrow=timezone.now()+timedelta(days=1)
        with patch('apps.mobile.ebd_frequencia.timezone.now',return_value=tomorrow):
            self.getlesson()
            self.answer(correct)
        self.assertEqual(AtividadeBiblica.objects.count(),2)
        self.assertEqual(AtividadeBiblica.objects.filter(concluida_em__isnull=False).count(),1)

    def test_brazil_midnight_creates_a_new_day(self):
        with patch('apps.mobile.ebd_frequencia.timezone.now',return_value=datetime(2026,12,15,2,59,tzinfo=dt_timezone.utc)):
            registrar_estudo(self.aluno,self.lesson)
        with patch('apps.mobile.ebd_frequencia.timezone.now',return_value=datetime(2026,12,15,3,1,tzinfo=dt_timezone.utc)):
            registrar_estudo(self.aluno,self.lesson)
        self.assertEqual({d.isoformat() for d in AtividadeBiblica.objects.values_list('data',flat=True)},{'2026-12-14','2026-12-15'})

    def test_backfill_uses_only_recorded_completion_and_is_idempotent(self):
        progress=ProgressoBiblico.objects.create(aluno=self.aluno,licao=self.lesson)
        moment=datetime(2026,12,15,2,30,tzinfo=dt_timezone.utc)
        ProgressoBiblico.objects.filter(pk=progress.pk).update(concluido_em=moment)
        migration=importlib.import_module('apps.mobile.migrations.0016_frequencia_ebd')
        migration.backfill(apps,SimpleNamespace(connection=connection))
        migration.backfill(apps,SimpleNamespace(connection=connection))
        record=AtividadeBiblica.objects.get()
        self.assertEqual(record.data.isoformat(),'2026-12-14')
        self.assertTrue(record.historico)
        self.assertEqual(record.concluida_em,moment)
        self.assertTrue(ProgressoBiblico.objects.filter(pk=progress.pk).exists())


class FrequencyManagementTests(TestCase):
    def setUp(self):
        self.church=Igreja.objects.create(nome='Igreja de frequência',slug='frequencia')
        self.other=Igreja.objects.create(nome='Outra igreja',slug='freq-outra')
        self.course=CursoBiblico.objects.get(slug='reconstruindo-vidas')
        self.lesson=self.course.modulos.get(ordem=1).licoes.first()
        self.user=Usuario.objects.create_user(username='secretaria-frequencia',password='teste-only')
        self.user.user_permissions.add(*Permission.objects.filter(content_type__app_label='membros',codename__in=['view_membro','change_membro']))
        UsuarioIgreja.objects.create(usuario=self.user,igreja=self.church,ativo=True)
        self.client.force_login(self.user)
        session=self.client.session
        session['igreja_id']=self.church.pk
        session.save()
        self.aluno=self.create_student('Aluno local')
        self.foreign=self.create_student('Aluno estrangeiro',self.other)
        self.meeting=EncontroBiblico.objects.create(igreja=self.church,curso=self.course,titulo='Encontro de estudo',inicio=timezone.now()-timedelta(days=1),criado_por=self.user)

    def create_student(self,name,church=None):
        aluno=AlunoBiblico.objects.create(igreja=church or self.church,nome=name,usuario=name,telefone='81987654321',senha=make_password('test-only'))
        entry=InscricaoBiblica.objects.create(aluno=aluno,curso=self.course)
        InscricaoBiblica.objects.filter(pk=entry.pk).update(inscrito_em=timezone.now()-timedelta(days=60))
        return aluno

    def activity(self,aluno,days=0,lesson=None):
        now=timezone.now()-timedelta(days=days)
        with patch('apps.mobile.ebd_frequencia.timezone.now',return_value=now):
            registrar_estudo(aluno,lesson or self.lesson)

    def test_inactivity_alerts_and_filters_ignore_login_and_other_churches(self):
        for days in [1,8,17,35]:
            aluno=self.create_student(f'Aluno {days}')
            self.activity(aluno,days)
        self.activity(self.foreign,90)
        response=self.client.get(reverse('gestao_ebd'))
        self.assertEqual(response.context['alertas'],{'sete':3,'quinze':2,'trinta':1,'nunca':1})
        for value,expected in [('7',3),('15',2),('30',1),('nunca',1),('ativo',1)]:
            response=self.client.get(reverse('gestao_ebd'),{'inatividade':value})
            self.assertEqual(response.context['page_obj'].paginator.count,expected)
        self.assertNotContains(response,self.foreign.nome)

    def test_calendar_history_month_and_course_filters(self):
        moment=datetime(2026,12,14,14,0,tzinfo=dt_timezone.utc)
        with patch('apps.mobile.ebd_frequencia.timezone.now',return_value=moment):
            registrar_estudo(self.aluno,self.lesson,concluiu=True)
            registrar_estudo(self.aluno,self.course.modulos.get(ordem=2).licoes.first())
        response=self.client.get(reverse('aluno_ebd',args=[self.aluno.pk]),{'mes':'2026-12','curso':self.course.pk})
        self.assertEqual(response.status_code,200)
        frequency=response.context['frequencia']
        self.assertEqual((frequency['dias'],frequency['conclusoes']),(1,1))
        self.assertEqual(frequency['historico'].paginator.count,2)
        self.assertContains(response,'Calendário de dias de estudo')
        self.assertContains(response,'Concluiu a lição')
        self.assertEqual(self.client.get(reverse('aluno_ebd',args=[self.foreign.pk])).status_code,404)
        empty=self.client.get(reverse('aluno_ebd',args=[self.aluno.pk]),{'mes':'2026-11'})
        self.assertEqual(empty.context['frequencia']['dias'],0)
        self.assertEqual(self.client.get(reverse('aluno_ebd',args=[self.aluno.pk]),{'mes':'inválido'}).status_code,200)

    def test_chamada_filters_tenant_and_enrollment_date(self):
        late=self.create_student('Inscrito depois')
        InscricaoBiblica.objects.filter(aluno=late).update(inscrito_em=timezone.now())
        response=self.client.get(reverse('chamada_ebd',args=[self.meeting.pk]))
        self.assertContains(response,self.aluno.nome)
        self.assertNotContains(response,self.foreign.nome)
        self.assertNotContains(response,late.nome)
        foreign=EncontroBiblico.objects.create(igreja=self.other,curso=self.course,titulo='Privado',inicio=timezone.now())
        self.assertEqual(self.client.get(reverse('chamada_ebd',args=[foreign.pk])).status_code,404)
        self.assertEqual(self.client.post(reverse('chamada_ebd',args=[self.meeting.pk]),{f'presenca_{self.foreign.pk}':'presente'}).status_code,400)
        self.assertFalse(PresencaBiblica.objects.exists())

    def test_save_correct_and_clear_presence_keeps_a_single_audited_record(self):
        url=reverse('chamada_ebd',args=[self.meeting.pk])
        for value in ['presente','falta','justificada','pendente']:
            response=self.client.post(url,{f'presenca_{self.aluno.pk}':value})
            self.assertEqual(response.status_code,302)
            record=PresencaBiblica.objects.get()
            self.assertEqual(record.situacao,value)
            self.assertEqual(record.atualizado_por,self.user)
        response=self.client.get(url)
        self.assertEqual(response.context['pendentes'],1)
        self.assertEqual(response.context['contagens']['falta'],0)

    def test_percentage_excludes_pending_but_includes_justified(self):
        for i,value in enumerate(['presente','falta','justificada',None]):
            meeting=EncontroBiblico.objects.create(igreja=self.church,curso=self.course,titulo=f'Aula {i}',inicio=timezone.now()-timedelta(days=i+2))
            if value:
                PresencaBiblica.objects.create(encontro=meeting,aluno=self.aluno,situacao=value)
        response=self.client.get(reverse('aluno_ebd',args=[self.aluno.pk]))
        f=response.context['frequencia']
        self.assertEqual((f['presencas'],f['faltas'],f['justificadas'],f['pendentes']),(1,1,1,2))
        self.assertEqual(f['percentual_presenca'],33)

    def test_read_only_user_cannot_create_or_change_presence(self):
        self.user.user_permissions.remove(Permission.objects.get(content_type__app_label='membros',codename='change_membro'))
        self.assertEqual(self.client.get(reverse('encontros_ebd')).status_code,200)
        self.assertEqual(self.client.get(reverse('chamada_ebd',args=[self.meeting.pk])).status_code,200)
        self.assertEqual(self.client.post(reverse('encontros_ebd'),{}).status_code,403)
        self.assertEqual(self.client.post(reverse('chamada_ebd',args=[self.meeting.pk]),{f'presenca_{self.aluno.pk}':'presente'}).status_code,403)

    def test_future_chamada_and_invalid_status_are_rejected(self):
        future=EncontroBiblico.objects.create(igreja=self.church,curso=self.course,titulo='Futuro',inicio=timezone.now()+timedelta(days=1))
        self.assertEqual(self.client.post(reverse('chamada_ebd',args=[future.pk]),{f'presenca_{self.aluno.pk}':'presente'}).status_code,400)
        self.assertEqual(self.client.post(reverse('chamada_ebd',args=[self.meeting.pk]),{f'presenca_{self.aluno.pk}':'qualquer'}).status_code,400)
        self.assertFalse(PresencaBiblica.objects.exists())

    def test_meeting_creation_is_tenant_scoped_and_csrf_protected(self):
        moment=timezone.localtime(timezone.now()).strftime('%Y-%m-%dT%H:%M')
        response=self.client.post(reverse('encontros_ebd'),{'curso':self.course.pk,'titulo':'Novo encontro','inicio':moment,'modalidade':'online','igreja':self.other.pk})
        self.assertEqual(response.status_code,302)
        self.assertTrue(EncontroBiblico.objects.filter(titulo='Novo encontro',igreja=self.church,criado_por=self.user).exists())
        strict=Client(enforce_csrf_checks=True)
        strict.force_login(self.user)
        session=strict.session
        session['igreja_id']=self.church.pk
        session.save()
        self.assertEqual(strict.post(reverse('chamada_ebd',args=[self.meeting.pk]),{f'presenca_{self.aluno.pk}':'presente'}).status_code,403)
