from datetime import date, datetime, time, timezone as dt_timezone
from io import BytesIO
from unittest.mock import patch
from xml.etree import ElementTree as ET
from zipfile import ZipFile

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.core.cache import cache
from django.db import IntegrityError, transaction
from django.test import Client, TestCase
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import UsuarioIgreja
from apps.igrejas.models import Igreja
from apps.mobile.models import ConfiguracaoApp
from .forms import RegistroVoluntarioForm
from .models import RegistroVoluntario

NS = {'s': 'http://schemas.openxmlformats.org/spreadsheetml/2006/main'}


class VoluntariosTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.a = Igreja.objects.create(nome='Igreja A', slug='igreja-a')
        cls.b = Igreja.objects.create(nome='Igreja B', slug='igreja-b')
        for igreja in (cls.a, cls.b):
            ConfiguracaoApp.objects.create(igreja=igreja, ativo=True)
        cls.user_a = get_user_model().objects.create_user(username='admin-a')
        cls.user_b = get_user_model().objects.create_user(username='admin-b')
        permissions = Permission.objects.filter(content_type__app_label='voluntarios')
        for user, igreja in ((cls.user_a, cls.a), (cls.user_b, cls.b)):
            user.user_permissions.set(permissions)
            UsuarioIgreja.objects.create(usuario=user, igreja=igreja, igreja_default=True)
        cls.ra = RegistroVoluntario.objects.create(igreja=cls.a, data=date(2026, 10, 22), hora=time(10, 10), voluntario='DC. José', local='Portaria')
        cls.rb = RegistroVoluntario.objects.create(igreja=cls.b, data=date(2026, 10, 22), hora=time(19), voluntario='João Paz', local='Recepção')

    def setUp(self):
        cache.clear()
        self.login(self.user_a, self.a)

    def login(self, user, igreja):
        self.client.force_login(user)
        session = self.client.session
        session['igreja_id'] = igreja.pk
        session.save()

    def dados(self, **kwargs):
        return dict(data='2026-10-22', hora='10:10', voluntario='Maria', local='Recepção', publicado='on', **kwargs)

    def api(self, **kwargs):
        params = {'tenant': self.a.slug, 'periodo': 'semana', **kwargs}
        with patch('apps.voluntarios.api.timezone.localdate', return_value=date(2026, 10, 22)):
            return self.client.get(reverse('mobile_api:voluntarios'), params)

    def test_criacao_atribui_igreja_e_ignora_parametros_forjados(self):
        response = self.client.post(reverse('voluntario_create') + '?tenant=igreja-b', self.dados(igreja=self.b.pk, igreja_id=self.b.pk))
        self.assertEqual(response.status_code, 302)
        self.assertEqual(RegistroVoluntario.objects.get(voluntario='Maria').igreja, self.a)
        self.assertNotIn('igreja', RegistroVoluntarioForm.base_fields)
        self.assertNotIn('igreja_id', RegistroVoluntarioForm.base_fields)

    def test_campos_obrigatorios_e_limites(self):
        for campo in ('data', 'hora', 'voluntario', 'local'):
            dados = self.dados()
            dados[campo] = ''
            self.assertIn(campo, RegistroVoluntarioForm(dados).errors)
        for campo, valor in (('data', 'inválida'), ('hora', '25:99'), ('voluntario', 'x' * 151), ('local', 'x' * 201)):
            dados = self.dados()
            dados[campo] = valor
            self.assertIn(campo, RegistroVoluntarioForm(dados).errors)
        self.assertFalse(RegistroVoluntarioForm(self.dados() | {'voluntario': '   '}).is_valid())

    def test_banco_exige_igreja(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            RegistroVoluntario.objects.create(data=date(2026, 10, 22), hora=time(10), voluntario='Sem igreja', local='Porta')

    def test_formulario_preenche_data_hora_e_aceita_multiplos_registros(self):
        form = RegistroVoluntarioForm()
        self.assertEqual(form.initial['data'], timezone.localdate())
        self.assertIsInstance(form.initial['hora'], time)
        for _ in range(2):
            self.assertEqual(self.client.post(reverse('voluntario_create'), self.dados()).status_code, 302)
        self.assertEqual(RegistroVoluntario.objects.filter(igreja=self.a, voluntario='Maria').count(), 2)

    def test_edicao_preserva_igreja_e_filtros(self):
        url = reverse('voluntario_update', args=[self.ra.pk]) + '?local=Portaria&page=2'
        self.assertEqual(self.client.get(url).status_code, 200)
        response = self.client.post(url, self.dados(igreja_id=self.b.pk))
        self.assertRedirects(response, reverse('voluntario_list') + '?local=Portaria&page=2', fetch_redirect_response=False)
        self.ra.refresh_from_db()
        self.assertEqual(self.ra.igreja, self.a)
        self.assertEqual(self.ra.voluntario, 'Maria')

    def test_exclusao_exige_confirmacao_post(self):
        url = reverse('voluntario_delete', args=[self.ra.pk])
        self.assertContains(self.client.get(url), 'Confirmar exclusão')
        self.assertTrue(RegistroVoluntario.objects.filter(pk=self.ra.pk).exists())
        self.assertEqual(self.client.post(url).status_code, 302)
        self.assertFalse(RegistroVoluntario.objects.filter(pk=self.ra.pk).exists())

    def test_csrf_exigido_para_escritas(self):
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.user_a)
        session = client.session
        session['igreja_id'] = self.a.pk
        session.save()
        for name, args in (('voluntario_create', []), ('voluntario_update', [self.ra.pk]), ('voluntario_delete', [self.ra.pk])):
            self.assertEqual(client.post(reverse(name, args=args), self.dados()).status_code, 403)

    def test_isolamento_bidirecional_listagem_urls_ids_e_posts(self):
        for user, igreja, propria, outra in ((self.user_a, self.a, self.ra, self.rb), (self.user_b, self.b, self.rb, self.ra)):
            self.login(user, igreja)
            params = {'igreja_id': outra.igreja_id, 'igreja': outra.igreja_id, 'tenant': outra.igreja.slug}
            response = self.client.get(reverse('voluntario_list'), params)
            self.assertContains(response, propria.voluntario)
            self.assertNotContains(response, outra.voluntario)
            for name in ('voluntario_update', 'voluntario_delete'):
                url = reverse(name, args=[outra.pk])
                self.assertEqual(self.client.get(url, params).status_code, 404)
                self.assertEqual(self.client.post(url, self.dados(**params)).status_code, 404)
        self.rb.refresh_from_db()
        self.assertEqual(self.rb.voluntario, 'João Paz')

    def test_sessao_sem_vinculo_nao_concede_acesso_inclusive_superusuario(self):
        for superuser in (False, True):
            self.user_a.is_superuser = superuser
            self.user_a.save()
            self.login(self.user_a, self.b)
            for name, args in (('voluntario_list', []), ('voluntario_create', []), ('voluntario_export', []), ('voluntario_update', [self.rb.pk]), ('voluntario_delete', [self.rb.pk])):
                self.assertRedirects(self.client.get(reverse(name, args=args)), reverse('dashboard'), fetch_redirect_response=False)

    def test_sem_sessao_vinculo_inativo_ou_igreja_inativa(self):
        session = self.client.session
        session.pop('igreja_id')
        session.save()
        self.assertRedirects(self.client.get(reverse('voluntario_list')), reverse('dashboard'), fetch_redirect_response=False)
        self.login(self.user_a, self.a)
        UsuarioIgreja.objects.filter(usuario=self.user_a).update(ativo=False)
        self.assertEqual(self.client.post(reverse('voluntario_create'), self.dados()).status_code, 302)
        self.assertFalse(RegistroVoluntario.objects.filter(voluntario='Maria').exists())
        UsuarioIgreja.objects.filter(usuario=self.user_a).update(ativo=True)
        self.a.ativa = False
        self.a.save()
        self.assertRedirects(self.client.get(reverse('voluntario_export')), reverse('dashboard'), fetch_redirect_response=False)

    def test_anonimo_e_permissoes_por_operacao(self):
        operations = [('voluntario_list', [], 'view', 'get'), ('voluntario_create', [], 'add', 'post'), ('voluntario_update', [self.ra.pk], 'change', 'post'), ('voluntario_delete', [self.ra.pk], 'delete', 'post'), ('voluntario_export', [], 'view', 'get')]
        self.client.logout()
        for name, args, _, method in operations:
            self.assertEqual(getattr(self.client, method)(reverse(name, args=args)).status_code, 302)
        self.user_a.user_permissions.clear()
        self.login(self.user_a, self.a)
        for name, args, permission, method in operations:
            url = reverse(name, args=args)
            self.assertEqual(getattr(self.client, method)(url).status_code, 403)
            self.user_a.user_permissions.add(Permission.objects.get(content_type__app_label='voluntarios', codename=f'{permission}_registrovoluntario'))
            self.assertNotEqual(getattr(self.client, method)(url).status_code, 403)
            self.user_a.user_permissions.clear()

    def test_menu_respeita_permissoes(self):
        self.assertContains(self.client.get(reverse('voluntario_list')), 'Controle de Voluntários')
        self.user_a.user_permissions.clear()
        response = self.client.get(reverse('dashboard'))
        self.assertNotContains(response, 'Controle de Voluntários')

    def test_usuario_apenas_cadastro_retorna_a_pagina_permitida(self):
        self.user_a.user_permissions.set(Permission.objects.filter(content_type__app_label='voluntarios', codename='add_registrovoluntario'))
        self.assertContains(self.client.get(reverse('voluntario_create')), 'Novo voluntário')
        self.assertRedirects(self.client.post(reverse('voluntario_create'), self.dados()), reverse('voluntario_create'))

    def test_filtros_isolados_e_combinados(self):
        RegistroVoluntario.objects.create(igreja=self.a, data=date(2026, 11, 1), hora=time(9), voluntario='Maria', local='Recepção')
        for params, esperado in (({'data_inicio': '2026-10-01', 'data_fim': '2026-10-31'}, 'DC. José'), ({'voluntario': 'josé'}, 'DC. José'), ({'local': 'cepção'}, 'Maria'), ({'data_inicio': '2026-11-01', 'data_fim': '2026-11-01', 'voluntario': 'MARIA', 'local': 'Recepção'}, 'Maria')):
            response = self.client.get(reverse('voluntario_list'), params)
            self.assertEqual([item.voluntario for item in response.context['page_obj']], [esperado])

    def test_filtros_invalidos_e_periodo_vazio(self):
        for params in ({'data_inicio': 'invalida'}, {'data_inicio': '2026-11-01', 'data_fim': '2026-10-01'}, {'voluntario': 'Inexistente'}):
            response = self.client.get(reverse('voluntario_list'), params)
            self.assertEqual(response.context['total'], 0)
            self.assertEqual(self.client.get(reverse('voluntario_export'), params).status_code, 302)

    def test_excel_todos_os_filtrados_e_isolamento_bidirecional(self):
        for igreja in (self.a, self.b):
            RegistroVoluntario.objects.bulk_create([RegistroVoluntario(igreja=igreja, data=date(2026, 10, 23), hora=time(11), voluntario=f'{igreja.slug} Pessoa {n}', local='Recepção') for n in range(31)])
        for user, igreja, outra in ((self.user_a, self.a, self.b), (self.user_b, self.b, self.a)):
            self.login(user, igreja)
            params = {'data_inicio': '2026-10-23', 'data_fim': '2026-10-23', 'local': 'Recepção', 'voluntario': igreja.slug, 'page': '2', 'igreja_id': outra.pk}
            self.assertEqual(len(self.client.get(reverse('voluntario_list'), params).context['page_obj']), 6)
            response = self.client.get(reverse('voluntario_export'), params)
            self.assertEqual(response.status_code, 200)
            self.assertIn('voluntarios_2026-10-23_a_2026-10-23.xlsx', response['Content-Disposition'])
            with ZipFile(BytesIO(response.content)) as workbook:
                sheet = ET.fromstring(workbook.read('xl/worksheets/sheet1.xml'))
                rows = sheet.findall('s:sheetData/s:row', NS)
                self.assertEqual(len(rows), 32)
                self.assertNotIn(outra.slug, workbook.read('xl/worksheets/sheet1.xml').decode())
                self.assertEqual(rows[1][0].get('s'), '2')
                self.assertEqual(rows[1][1].get('s'), '3')
                self.assertIsNotNone(sheet.find('s:cols', NS))
                self.assertIn('dd/mm/yyyy', workbook.read('xl/styles.xml').decode())

    def test_excel_textos_permanecem_strings_sem_formulas(self):
        for value in ('=HYPERLINK("https://example.com")', '+1+2', '-1+2', '@SUM(A1)', '\t=1+1', 'José & <Maria>', 'Texto\x01controle'):
            RegistroVoluntario.objects.create(igreja=self.a, data=date(2026, 10, 22), hora=time(10), voluntario=value, local=value)
        response = self.client.get(reverse('voluntario_export'))
        with ZipFile(BytesIO(response.content)) as workbook:
            sheet = ET.fromstring(workbook.read('xl/worksheets/sheet1.xml'))
            self.assertEqual(sheet.findall('.//s:f', NS), [])
            rows = sheet.findall('s:sheetData/s:row', NS)
            self.assertIn('José & <Maria>', [row[2].find('s:is/s:t', NS).text for row in rows[1:]])
            for row in rows[1:]:
                self.assertEqual(row[2].get('t'), 'inlineStr')
                self.assertEqual(row[3].get('t'), 'inlineStr')

    def test_api_publica_isolamento_em_ambas_igrejas_sem_login(self):
        self.client.logout()
        for igreja, propria, outra in ((self.a, self.ra, self.rb), (self.b, self.rb, self.ra)):
            payload = self.api(tenant=igreja.slug).json()
            self.assertEqual([item['voluntario'] for item in payload['registros']], [propria.voluntario])
            self.assertNotIn(outra.voluntario, str(payload))
            self.assertEqual(set(payload['registros'][0]), {'data', 'hora', 'voluntario', 'local'})

    def test_api_nao_publicados_e_semanas_segunda_a_domingo(self):
        self.ra.publicado = False
        self.ra.save()
        for dia in (18, 19, 25, 26):
            RegistroVoluntario.objects.create(igreja=self.a, data=date(2026, 10, dia), hora=time(10), voluntario=f'Dia {dia}', local='Portaria')
        self.assertEqual([item['voluntario'] for item in self.api().json()['registros']], ['Dia 19', 'Dia 25'])
        self.assertEqual([item['voluntario'] for item in self.api(periodo='mes').json()['registros']], ['Dia 18', 'Dia 19', 'Dia 25', 'Dia 26'])

    def test_api_valida_tenant_periodo_e_parametros_manipulados(self):
        for params, status in (({'tenant': ''}, 400), ({'tenant': 'inexistente'}, 404), ({'periodo': 'ano'}, 400), ({'igreja_id': self.b.pk}, 400), ({'pk': self.rb.pk}, 400), ({'publicado': 'false'}, 400), ({'page': '0'}, 400), ({'page': 'abc'}, 400), ({'page': '999'}, 404)):
            self.assertEqual(self.api(**params).status_code, status)
        self.assertEqual(self.client.get(reverse('mobile_api:voluntarios')).status_code, 400)
        self.assertEqual(self.client.get(reverse('mobile_api:voluntarios') + '?tenant=igreja-a&tenant=igreja-b').status_code, 400)

    def test_api_igreja_e_configuracao_inativas(self):
        ConfiguracaoApp.objects.filter(igreja=self.a).update(ativo=False)
        self.assertEqual(self.api().status_code, 404)
        ConfiguracaoApp.objects.filter(igreja=self.a).update(ativo=True)
        self.a.ativa = False
        self.a.save()
        self.assertEqual(self.api().status_code, 404)

    def test_api_apenas_leitura_e_cors(self):
        for method in ('post', 'put', 'patch', 'delete'):
            self.assertEqual(getattr(self.client, method)(reverse('mobile_api:voluntarios'), self.dados()).status_code, 405)
        self.assertEqual(self.client.options(reverse('mobile_api:voluntarios')).status_code, 204)
        self.assertEqual(self.api()['Access-Control-Allow-Origin'], '*')

    def test_api_vazia_paginacao_e_ordenacao(self):
        self.ra.delete()
        self.assertEqual(self.api().json()['registros'], [])
        RegistroVoluntario.objects.bulk_create([RegistroVoluntario(igreja=self.a, data=date(2026, 10, 22), hora=time(10), voluntario=f'Pessoa {n}', local='Portaria') for n in range(101)])
        payload = self.api().json()
        self.assertEqual(len(payload['registros']), 100)
        self.assertEqual(payload['proxima_pagina'], 2)
        self.assertEqual(payload['total'], 101)
        self.assertEqual(len(self.api(page='2').json()['registros']), 1)

    def test_api_considera_fuso_do_sistema(self):
        # UTC Monday is still Sunday in São Paulo: the previous week must be selected.
        with patch('django.utils.timezone.now', return_value=datetime(2026, 10, 26, 1, tzinfo=dt_timezone.utc)):
            response = self.client.get(reverse('mobile_api:voluntarios'), {'tenant': self.a.slug})
        self.assertEqual(response.json()['registros'][0]['voluntario'], 'DC. José')

    def test_api_limite_de_requisicoes(self):
        with patch('apps.voluntarios.api.cache.add', return_value=False), patch('apps.voluntarios.api.cache.incr', return_value=121):
            response = self.api()
        self.assertEqual(response.status_code, 429)
        self.assertEqual(response['Retry-After'], '60')
