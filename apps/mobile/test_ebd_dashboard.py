from django.contrib.auth.hashers import make_password
from django.contrib.auth.models import Permission
from django.test import TestCase, Client
from django.urls import reverse
from apps.accounts.models import Usuario, UsuarioIgreja
from apps.igrejas.models import Igreja
from apps.mobile.models import ConfiguracaoApp
from apps.mobile.escola_models import AlunoBiblico, CursoBiblico, InscricaoBiblica, LicaoBiblica, ProgressoBiblico


class EbdDashboardTests(TestCase):
    def setUp(self):
        self.church=Igreja.objects.create(nome='Igreja local',slug='ebd-local')
        self.other=Igreja.objects.create(nome='Outra igreja',slug='ebd-outra')
        self.user=Usuario.objects.create_user(username='secretaria',password='senha-teste')
        self.relation=UsuarioIgreja.objects.create(usuario=self.user,igreja=self.church,ativo=True)
        self.user.user_permissions.add(Permission.objects.get(content_type__app_label='membros',codename='view_membro'))
        self.client.force_login(self.user)
        session=self.client.session
        session['igreja_id']=self.church.pk
        session.save()
        self.course=CursoBiblico.objects.get(slug='reconstruindo-vidas')
        self.lessons=list(LicaoBiblica.objects.filter(modulo__curso=self.course).order_by('ordem'))
        self.new=self.aluno('Ainda não começou')
        self.active=self.aluno('Aluno em estudo')
        self.finished=self.aluno('Aluno concluinte')
        self.unenrolled=self.aluno('Sem inscrição')
        for aluno in (self.new,self.active,self.finished):
            InscricaoBiblica.objects.create(aluno=aluno,curso=self.course)
        ProgressoBiblico.objects.create(aluno=self.active,licao=self.lessons[0])
        for lesson in self.lessons:
            ProgressoBiblico.objects.create(aluno=self.finished,licao=lesson)
        self.foreign=self.aluno('Pessoa de outra igreja',self.other)
        InscricaoBiblica.objects.create(aluno=self.foreign,curso=self.course)
        ProgressoBiblico.objects.create(aluno=self.foreign,licao=self.lessons[0])

    def aluno(self,name,church=None):
        return AlunoBiblico.objects.create(igreja=church or self.church,nome=name,usuario=name[:40],telefone='81987654321',senha=make_password('teste-only'))

    def test_permission_and_active_membership_are_required(self):
        anonymous=Client()
        self.assertEqual(anonymous.get(reverse('gestao_ebd')).status_code,302)
        self.user.user_permissions.clear()
        self.assertEqual(self.client.get(reverse('gestao_ebd')).status_code,403)
        self.user.user_permissions.add(Permission.objects.get(content_type__app_label='membros',codename='view_membro'))
        self.relation.ativo=False
        self.relation.save()
        self.assertEqual(self.client.get(reverse('gestao_ebd')).status_code,302)

    def test_course_counts_are_distinct_and_tenant_scoped(self):
        response=self.client.get(reverse('gestao_ebd'))
        self.assertEqual(response.status_code,200)
        self.assertEqual(response.context['total_alunos'],4)
        self.assertEqual(response.context['sem_inscricao'],1)
        row=next(c for c in response.context['cursos'] if c['curso'].pk==self.course.pk)
        self.assertEqual((row['inscritos'],row['nao_iniciado'],row['andamento'],row['concluido']),(3,1,1,1))
        self.assertNotContains(response,self.foreign.nome)
        self.assertContains(response,'Gestão de EBD')
        self.assertIn('no-store',response.headers['Cache-Control'])

    def test_status_course_and_contact_filters(self):
        for status,expected in [('nao_iniciado',self.new),('andamento',self.active),('concluido',self.finished),('sem_inscricao',self.unenrolled)]:
            response=self.client.get(reverse('gestao_ebd'),{'situacao':status})
            self.assertEqual([a.pk for a in response.context['page_obj']],[expected.pk])
        response=self.client.get(reverse('gestao_ebd'),{'curso':self.course.pk,'q':'Aluno em'})
        self.assertEqual([a.pk for a in response.context['page_obj']],[self.active.pk])
        response=self.client.get(reverse('gestao_ebd'),{'q':'(81) 98765-4321'})
        self.assertEqual(response.context['page_obj'].paginator.count,4)
        response=self.client.get(reverse('gestao_ebd'),{'curso':'invalido','situacao':'invalida','page':'x'})
        self.assertEqual(response.status_code,200)

    def test_multiple_courses_do_not_inflate_counts(self):
        othercourse=CursoBiblico.objects.create(slug='segundo',titulo='Outro curso',descricao='Outro estudo')
        InscricaoBiblica.objects.create(aluno=self.active,curso=othercourse)
        response=self.client.get(reverse('gestao_ebd'))
        self.assertEqual(response.context['total_alunos'],4)
        self.assertEqual(response.context['totais']['inscritos'],4)
        self.assertEqual(response.context['totais']['concluido'],1)
        course_row=next(r for r in response.context['cursos'] if r['curso'].pk==othercourse.pk)
        self.assertEqual(course_row['inscritos'],1)
        self.assertEqual(course_row['nao_iniciado'],1)

    def test_individual_progress_and_foreign_student_404(self):
        response=self.client.get(reverse('aluno_ebd',args=[self.active.pk]))
        self.assertContains(response,self.active.nome)
        self.assertContains(response,f'{round(100/len(self.lessons))}%')
        self.assertEqual(response.context['inscricoes'][0].concluidas,1)
        self.assertEqual(self.client.get(reverse('aluno_ebd',args=[self.foreign.pk])).status_code,404)

    def test_unenrolled_and_phone_pending_students_visible(self):
        self.unenrolled.telefone=''
        self.unenrolled.save()
        response=self.client.get(reverse('gestao_ebd'))
        self.assertEqual(response.context['telefone_pendente'],1)
        self.assertContains(response,'Telefone pendente')
        self.assertContains(self.client.get(reverse('aluno_ebd',args=[self.unenrolled.pk])),'ainda não se inscreveu')

    def test_historical_progress_becomes_enrollment_without_enrolling_every_account(self):
        import importlib
        from types import SimpleNamespace
        from django.apps import apps
        from django.db import connection
        InscricaoBiblica.objects.all().delete()
        migration=importlib.import_module('apps.mobile.migrations.0014_telefone_inscricao_ebd')
        migration.preserve_enrollments(apps,SimpleNamespace(connection=connection))
        migration.preserve_enrollments(apps,SimpleNamespace(connection=connection))
        self.assertEqual(InscricaoBiblica.objects.filter(aluno__igreja=self.church).count(),2)
        self.assertFalse(InscricaoBiblica.objects.filter(aluno=self.unenrolled).exists())
        entry=InscricaoBiblica.objects.get(aluno=self.active,curso=self.course)
        self.assertEqual(entry.iniciado_em,ProgressoBiblico.objects.get(aluno=self.active).concluido_em)


class EbdPhoneEnrollmentTests(TestCase):
    def setUp(self):
        church=Igreja.objects.create(nome='EBD',slug='ebd')
        ConfiguracaoApp.objects.create(igreja=church,ativo=True)
        self.course=CursoBiblico.objects.get(slug='reconstruindo-vidas')
        self.body={'acao':'cadastrar','nome':'Pessoa teste','usuario':'aluno','senha':'Minha-Senha-2026!'}

    def url(self,path):
        return f'/api/mobile/v1/escola/{path}/?tenant=ebd'

    def post(self,path,data):
        return self.client.post(self.url(path),data,content_type='application/json')

    def signup(self):
        response=self.post('autenticar',{**self.body,'telefone':'(81) 98765-4321'})
        self.assertEqual(response.status_code,200)

    def test_phone_required_and_invalid_values_rejected(self):
        for value in (None,'','123','telefone','11111111111','<script>81999999999</script>'):
            response=self.post('autenticar',{**self.body,'telefone':value})
            self.assertEqual(response.status_code,400)
        self.assertFalse(AlunoBiblico.objects.exists())
        self.signup()
        self.assertEqual(AlunoBiblico.objects.get().telefone,'81987654321')

    def test_enrollment_is_explicit_idempotent_and_course_scoped(self):
        self.signup()
        self.assertEqual(InscricaoBiblica.objects.count(),0)
        catalog=self.client.get(self.url('catalogo')).json()
        self.assertFalse(catalog['cursos'][0]['inscrito'])
        for _ in range(2):
            self.assertEqual(self.post('inscrever',{'curso_id':self.course.pk}).status_code,200)
        self.assertEqual(InscricaoBiblica.objects.count(),1)
        self.assertTrue(self.client.get(self.url('catalogo')).json()['cursos'][0]['inscrito'])
        self.course.ativo=False
        self.course.save()
        self.assertEqual(self.post('inscrever',{'curso_id':self.course.pk}).status_code,404)

    def test_legacy_student_must_complete_phone_without_losing_progress(self):
        self.signup()
        aluno=AlunoBiblico.objects.get()
        lesson=LicaoBiblica.objects.filter(modulo__curso=self.course).order_by('ordem').first()
        ProgressoBiblico.objects.create(aluno=aluno,licao=lesson)
        AlunoBiblico.objects.filter(pk=aluno.pk).update(telefone='')
        self.assertTrue(self.client.get(self.url('catalogo')).json()['aluno']['telefone_pendente'])
        self.assertEqual(self.post('inscrever',{'curso_id':self.course.pk}).status_code,409)
        self.assertEqual(self.client.get(self.url('licao')+f'&id={lesson.pk}').status_code,409)
        self.assertEqual(self.post('perfil',{'telefone':'(81) 98888-7777'}).status_code,200)
        self.assertEqual(ProgressoBiblico.objects.filter(aluno=aluno).count(),1)
        self.assertFalse(self.client.get(self.url('catalogo')).json()['aluno']['telefone_pendente'])

    def test_student_cannot_access_management_and_profile_is_private(self):
        self.signup()
        self.assertEqual(self.client.get(reverse('gestao_ebd')).status_code,302)
        anonymous=Client()
        response=anonymous.get(self.url('catalogo'))
        self.assertNotContains(response,'81987654321')
        self.assertEqual(anonymous.post(self.url('perfil'),{'telefone':'81987654321'},content_type='application/json').status_code,401)
        self.assertEqual(anonymous.post(self.url('inscrever'),{'curso_id':self.course.pk},content_type='application/json').status_code,401)

    def test_lesson_requires_enrollment_and_updates_last_activity(self):
        self.signup()
        lesson=LicaoBiblica.objects.filter(modulo__curso=self.course).order_by('ordem').first()
        self.assertEqual(self.client.get(self.url('licao')+f'&id={lesson.pk}').status_code,409)
        self.post('inscrever',{'curso_id':self.course.pk})
        enrollment=InscricaoBiblica.objects.get()
        before=enrollment.ultima_atividade_em
        self.assertEqual(self.client.get(self.url('licao')+f'&id={lesson.pk}').status_code,200)
        enrollment.refresh_from_db()
        self.assertGreaterEqual(enrollment.ultima_atividade_em,before)
        self.assertIsNotNone(AlunoBiblico.objects.get().ultimo_acesso_em)
