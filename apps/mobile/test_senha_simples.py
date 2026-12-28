from django.contrib.auth.hashers import check_password
from django.test import TestCase,override_settings
from apps.igrejas.models import Igreja
from apps.mobile.models import ConfiguracaoApp
from apps.mobile.escola_models import AlunoBiblico


class SimpleStudentPasswordTests(TestCase):
    def setUp(self):
        church=Igreja.objects.create(nome='Escola simples',slug='senha-simples')
        ConfiguracaoApp.objects.create(igreja=church,ativo=True)
        self.url='/api/mobile/v1/escola/autenticar/?tenant=senha-simples'
        self.body={'acao':'cadastrar','nome':'Aluno teste','usuario':'aluno','telefone':'81987654321'}

    @override_settings(AUTH_PASSWORD_VALIDATORS=[
        {'NAME':'django.contrib.auth.password_validation.MinimumLengthValidator','OPTIONS':{'min_length':12}},
        {'NAME':'django.contrib.auth.password_validation.NumericPasswordValidator'},
        {'NAME':'django.contrib.auth.password_validation.CommonPasswordValidator'}])
    def test_six_numeric_characters_can_register_and_log_in_without_affecting_admin_rules(self):
        response=self.client.post(self.url,{**self.body,'senha':'123456'},content_type='application/json')
        self.assertEqual(response.status_code,200)
        aluno=AlunoBiblico.objects.get()
        self.assertNotEqual(aluno.senha,'123456')
        self.assertTrue(check_password('123456',aluno.senha))
        response=self.client.post(self.url,{'acao':'entrar','usuario':'aluno','senha':'123456'},content_type='application/json')
        self.assertEqual(response.status_code,200)
        from django.contrib.auth.password_validation import validate_password
        from django.core.exceptions import ValidationError
        with self.assertRaises(ValidationError):
            validate_password('123456')

    def test_short_or_blank_password_is_rejected(self):
        for password in ['12345','', '      ']:
            response=self.client.post(self.url,{**self.body,'senha':password},content_type='application/json')
            self.assertEqual(response.status_code,400)
        self.assertFalse(AlunoBiblico.objects.exists())

    def test_existing_letter_passwords_and_wrong_password_checks_continue_working(self):
        self.assertEqual(self.client.post(self.url,{**self.body,'senha':'Senha-antiga-2026!'},content_type='application/json').status_code,200)
        for password,expected in [('Senha-antiga-2026!',200),('incorreta',401)]:
            self.assertEqual(self.client.post(self.url,{'acao':'entrar','usuario':'aluno','senha':password},content_type='application/json').status_code,expected)
