from datetime import date
from importlib import import_module
from types import SimpleNamespace
from django.apps import apps
from django.test import TestCase
from django.urls import reverse
from apps.accounts.models import Usuario, UsuarioIgreja
from apps.igrejas.models import Igreja
from apps.mobile.models import ConfiguracaoApp
from apps.eventos.models import Evento
from apps.eventos.responsaveis import separar_responsaveis
from apps.eventos.importacao import parse_eventos_xlsx
from apps.core.views import build_xlsx


class ResponsaveisTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.igreja = Igreja.objects.create(nome='Teste A', slug='eventos-test-a')
        cls.outra = Igreja.objects.create(nome='Teste B', slug='eventos-test-b')
        cls.user = Usuario.objects.create_user(username='teste-eventos-campos')
        UsuarioIgreja.objects.create(usuario=cls.user, igreja=cls.igreja)
        ConfiguracaoApp.objects.create(igreja=cls.igreja, ativo=True)
        ConfiguracaoApp.objects.create(igreja=cls.outra, ativo=True)

    def login(self):
        self.client.force_login(self.user)
        session = self.client.session
        session['igreja_id'] = self.igreja.pk
        session.save()

    def test_extract_actual_legacy_formats_without_consuming_empty_roles(self):
        for text, expected in [
            ('Dirigente: IR.A\nPregador: PR.B', ('IR.A', 'PR.B')),
            ('Dirigente:Ir.A Pregador:Pr.B', ('Ir.A', 'Pr.B')),
            ('DIRIGENTE IR.A PREGADOR:PR.B', ('IR.A', 'PR.B')),
            ('Dirigente: \nPregador: PR.B', ('', 'PR.B')),
            ('Pregador : Pastor junior', ('', 'Pastor junior')),
            ('PREGADOR DC.WENDEL', ('', 'DC.WENDEL')),
            ('PARTICIPANTES DO CULTO, MCM , SHB, PREGADOR DA NOITE PASTOR JUNIOR', ('', 'PASTOR JUNIOR')),
            ('Culto de gratidão', ('', '')),
        ]:
            with self.subTest(text=text):
                data, _ = separar_responsaveis(text)
                self.assertEqual((data['dirigente'], data['pregador']), expected)

    def test_migration_backfills_all_tenants_preserves_description_and_existing_values(self):
        a = Evento.objects.create(igreja=self.igreja, titulo='A', data=date.today(), descricao='Bem-vindos\nDirigente: Maria\nPregador: João\nEntrada livre')
        b = Evento.objects.create(igreja=self.outra, titulo='B', data=date.today(), descricao='Dirigente: Ana\nPregador: José', pregador='Novo pregador')
        migration = import_module('apps.eventos.migrations.0003_evento_dirigente_pregador')
        migration.preencher(apps, SimpleNamespace(connection=SimpleNamespace(alias='default')))
        a.refresh_from_db(); b.refresh_from_db()
        self.assertEqual((a.dirigente, a.pregador), ('Maria', 'João'))
        self.assertEqual(a.descricao, 'Bem-vindos\nDirigente: Maria\nPregador: João\nEntrada livre')
        self.assertEqual((b.dirigente, b.pregador), ('Ana', 'Novo pregador'))
        migration.preencher(apps, SimpleNamespace(connection=SimpleNamespace(alias='default')))
        self.assertEqual( Evento.objects.get(pk=b.pk).pregador, 'Novo pregador')

    def test_public_api_uses_new_values_including_empty_and_hides_legacy_role_lines(self):
        event = Evento.objects.create(igreja=self.igreja, titulo='Culto', data=date.today(), dirigente='Nova dirigente', pregador='', descricao='Dirigente: Antiga\nPregador: Antigo\nTodos convidados')
        Evento.objects.create(igreja=self.outra, titulo='Privado de outra igreja', data=date.today(), pregador='Outro')
        for route, key in [('eventos', 'eventos'), ('home', 'proximos_eventos')]:
            data = self.client.get('/api/mobile/v1/' + route + '/', {'tenant': self.igreja.slug}).json()[key]
            self.assertEqual(len(data), 1)
            self.assertEqual(data[0]['id'], event.pk)
            self.assertEqual(data[0]['dirigente'], 'Nova dirigente')
            self.assertEqual(data[0]['pregador'], '')
            self.assertEqual(data[0]['descricao'], 'Todos convidados')

    def test_create_edit_display_and_tenant_isolation(self):
        self.login()
        payload = dict(titulo='Culto novo', data=date.today().isoformat(), categoria='CULTO', dirigente='Dirigente A', pregador='Pregador B', descricao='Mensagem especial')
        self.assertContains(self.client.get(reverse('evento_create')), 'name="dirigente"')
        self.assertEqual(self.client.post(reverse('evento_create'), payload).status_code, 302)
        event = Evento.objects.get(titulo='Culto novo')
        self.assertEqual((event.igreja_id, event.dirigente, event.pregador), (self.igreja.pk, 'Dirigente A', 'Pregador B'))
        payload.update(dirigente='Dirigente C', pregador='')
        self.assertEqual(self.client.post(reverse('evento_update', args=[event.pk]), payload).status_code, 302)
        self.assertContains(self.client.get(reverse('evento_detail', args=[event.pk])), 'Dirigente C')
        other = Evento.objects.create(igreja=self.outra, titulo='Outro', data=date.today())
        self.assertEqual(self.client.post(reverse('evento_update', args=[other.pk]), payload).status_code, 404)

    def test_excel_import_preview_confirm_and_export_new_columns(self):
        self.login()
        sheet = build_xlsx([['LOCAL', 'EVENTO', 'HORA', 'DATA', 'DIRIGENTE', 'PREGADOR'], ['Templo', 'Culto Excel', '19:00', date.today().strftime('%d/%m/%Y'), 'Maria', 'João']], sheet_name='Eventos')
        rows, errors = parse_eventos_xlsx(sheet)
        self.assertEqual(errors, [])
        self.assertEqual((rows[0]['dirigente'], rows[0]['pregador'], rows[0]['descricao']), ('Maria', 'João', ''))
        session = self.client.session; session['eventos_importacao'] = rows; session.save()
        self.assertEqual(self.client.post(reverse('evento_importar_confirmar')).status_code, 302)
        event = Evento.objects.get(titulo='Culto Excel')
        self.assertEqual((event.dirigente, event.pregador), ('Maria', 'João'))
        response = self.client.get(reverse('eventos_exportar_excel'), {'data_inicio': date.today().isoformat(), 'data_fim': date.today().isoformat()})
        from io import BytesIO
        from apps.eventos.importacao import _read_workbook
        exported = _read_workbook(BytesIO(response.content))
        self.assertEqual(exported[1][:4], ['Título', 'Dirigente', 'Pregador', 'Descrição'])
        self.assertEqual(exported[2][1:3], ['Maria', 'João'])
