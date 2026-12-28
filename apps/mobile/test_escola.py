from datetime import timedelta
from django.test import TestCase, Client
from django.utils import timezone
from django.contrib.auth.hashers import check_password
from apps.igrejas.models import Igreja
from apps.mobile.models import ConfiguracaoApp
from apps.mobile.escola_models import AlunoBiblico, CursoBiblico, LicaoBiblica, ProgressoBiblico, SessaoBiblica


class EscolaTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        for slug in ('igreja-a','igreja-b'):
            church=Igreja.objects.create(nome=slug,slug=slug)
            ConfiguracaoApp.objects.create(igreja=church,ativo=True)

    def url(self, resource, tenant='igreja-a'):
        return f'/api/mobile/v1/escola/{resource}/?tenant={tenant}'

    def signup(self, client=None, tenant='igreja-a', usuario='aluno'):
        return (client or self.client).post(self.url('autenticar',tenant), {'acao':'cadastrar','nome':'Aluno Teste','telefone':'81987654321','usuario':usuario,'senha':'Minha-Senha-2026!'},content_type='application/json')

    def enroll(self):
        course=CursoBiblico.objects.get()
        response=self.client.post(self.url('inscrever'),{'curso_id':course.pk},content_type='application/json')
        self.assertEqual(response.status_code,200)

    def test_seed_and_catalog(self):
        data=self.client.get(self.url('catalogo')).json()
        self.assertIsNone(data['aluno'])
        self.assertEqual(len(data['cursos']),1)
        self.assertEqual(data['cursos'][0]['titulo'],'Reconstruindo vidas com a Palavra de Deus')
        self.assertEqual(len(data['cursos'][0]['modulos'][0]['licoes']),4)
        self.assertNotIn('conteudo',data['cursos'][0]['modulos'][0]['licoes'][0])

    def test_registration_hashes_password_and_uses_private_secure_cookie(self):
        response=self.signup()
        self.assertEqual(response.status_code,200)
        aluno=AlunoBiblico.objects.get()
        self.assertTrue(check_password('Minha-Senha-2026!',aluno.senha))
        self.assertNotEqual(aluno.senha,'Minha-Senha-2026!')
        cookie=response.cookies['elo_escola_sessao']
        self.assertTrue(cookie['httponly'])
        self.assertTrue(cookie['secure'])
        self.assertEqual(cookie['samesite'],'Lax')
        self.assertNotEqual(SessaoBiblica.objects.get().token_hash,cookie.value)
        self.assertEqual(self.client.get(self.url('catalogo')).json()['aluno']['nome'],'Aluno Teste')

    def test_accounts_and_progress_are_tenant_isolated(self):
        self.signup()
        self.assertIsNone(self.client.get(self.url('catalogo','igreja-b')).json()['aluno'])
        lesson=LicaoBiblica.objects.first()
        self.assertEqual(self.client.get(self.url('licao','igreja-b')+f'&id={lesson.pk}').status_code,401)
        other=Client()
        self.assertEqual(self.signup(other,'igreja-b').status_code,200)
        self.assertEqual(AlunoBiblico.objects.count(),2)

    def test_invalid_registration_login_and_duplicate(self):
        self.signup()
        self.assertEqual(self.signup().status_code,409)
        response=self.client.post(self.url('autenticar'),{'acao':'entrar','usuario':'aluno','senha':'errada'},content_type='application/json')
        self.assertEqual(response.status_code,401)
        response=self.client.post(self.url('autenticar'),{'acao':'cadastrar','usuario':'outra','nome':'A','senha':'123'},content_type='application/json')
        self.assertEqual(response.status_code,400)

    def test_lesson_requires_login_and_sequence(self):
        lessons=list(LicaoBiblica.objects.filter(modulo__ordem=1).order_by('ordem'))
        self.assertEqual(self.client.get(self.url('licao')+f'&id={lessons[0].pk}').status_code,401)
        self.signup()
        self.enroll()
        self.assertEqual(self.client.get(self.url('licao')+f'&id={lessons[1].pk}').status_code,409)
        data=self.client.get(self.url('licao')+f'&id={lessons[0].pk}').json()
        self.assertNotIn('correta',data['pergunta'])
        self.assertNotIn('pergunta',data['conteudo'])

    def test_wrong_answer_does_not_complete_and_correct_answer_is_idempotent(self):
        self.signup()
        self.enroll()
        lesson=LicaoBiblica.objects.filter(modulo__ordem=1).order_by('ordem').first()
        correct=lesson.conteudo['pergunta']['correta']
        response=self.client.post(self.url('licao'),{'id':lesson.pk,'resposta':(correct+1)%3},content_type='application/json')
        self.assertFalse(response.json()['correta'])
        self.assertEqual(ProgressoBiblico.objects.count(),0)
        for _ in range(2):
            response=self.client.post(self.url('licao'),{'id':lesson.pk,'resposta':correct},content_type='application/json')
            self.assertTrue(response.json()['correta'])
        self.assertEqual(ProgressoBiblico.objects.count(),1)
        catalog=self.client.get(self.url('catalogo')).json()
        self.assertTrue(catalog['cursos'][0]['modulos'][0]['licoes'][0]['concluida'])

    def test_complete_module_logout_and_resume(self):
        self.signup()
        self.enroll()
        for lesson in LicaoBiblica.objects.filter(modulo__ordem=1).order_by('ordem'):
            response=self.client.post(self.url('licao'),{'id':lesson.pk,'resposta':lesson.conteudo['pergunta']['correta']},content_type='application/json')
            self.assertTrue(response.json()['correta'])
        self.assertEqual(ProgressoBiblico.objects.count(),4)
        self.client.post(self.url('sair'),{},content_type='application/json')
        self.assertFalse(SessaoBiblica.objects.exists())
        self.assertIsNone(self.client.get(self.url('catalogo')).json()['aluno'])
        response=self.client.post(self.url('autenticar'),{'acao':'entrar','usuario':'aluno','senha':'Minha-Senha-2026!'},content_type='application/json')
        self.assertEqual(response.status_code,200)
        self.assertTrue(all(l['concluida'] for l in self.client.get(self.url('catalogo')).json()['cursos'][0]['modulos'][0]['licoes']))

    def test_expired_session_and_inactive_course(self):
        self.signup()
        SessaoBiblica.objects.update(expira_em=timezone.now()-timedelta(seconds=1))
        self.assertIsNone(self.client.get(self.url('catalogo')).json()['aluno'])
        CursoBiblico.objects.update(ativo=False)
        self.assertEqual(self.client.get(self.url('catalogo')).json()['cursos'],[])

    def test_csrf_protection(self):
        client=Client(enforce_csrf_checks=True)
        token=client.get(self.url('catalogo')).json()['csrf']
        self.assertEqual(self.signup(client).status_code,403)
        response=client.post(self.url('autenticar'),{'acao':'cadastrar','usuario':'seguro','telefone':'81987654321','nome':'Aluno','senha':'Minha-Senha-2026!'},content_type='application/json',HTTP_X_CSRFTOKEN=token)
        self.assertEqual(response.status_code,200)

    def test_rate_limit_and_invalid_payloads(self):
        for _ in range(30):
            self.client.post(self.url('autenticar'),{'acao':'entrar','usuario':'naoexiste','senha':'incorreta'},content_type='application/json')
        self.assertEqual(self.signup().status_code,429)
        self.assertEqual(self.client.post(self.url('autenticar'),'[]',content_type='application/json').status_code,400)
        self.assertEqual(self.client.get('/api/mobile/v1/escola/catalogo/').status_code,404)
