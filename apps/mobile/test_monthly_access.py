from datetime import date, datetime, timezone as datetime_timezone
from uuid import uuid4

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.template.loader import render_to_string
from django.test import TestCase

from apps.accounts.models import UsuarioIgreja
from apps.igrejas.models import Igreja
from apps.mobile.models import AcessoApp
from apps.mobile.monthly_access import monthly_accesses


class MonthlyAccessTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.a = Igreja.objects.create(nome='Igreja A', slug='igreja-a')
        cls.b = Igreja.objects.create(nome='Igreja B', slug='igreja-b')

    def log(self, resource, when='2026-01-15T12:00:00+00:00', event='recurso_acessado', church=None, unique=False):
        record = AcessoApp.objects.create(igreja=church or self.a, visitante_id='visitante', evento=event,
                                         recurso=resource, evento_id=uuid4() if unique else None)
        AcessoApp.objects.filter(pk=record.pk).update(acessado_em=datetime.fromisoformat(when))
        return record

    def chart(self, year='2026'):
        return monthly_accesses(AcessoApp.objects.filter(igreja=self.a), year, today=date(2026, 12, 10))

    def test_groups_resources_by_month_and_fills_zero_months(self):
        self.log('Eventos')
        self.log('Eventos', '2026-02-15T12:00:00+00:00')
        self.log('Eventos', '2026-02-16T12:00:00+00:00')
        self.log('Mensagens')
        chart = self.chart()
        series = {s['nome']: s for s in chart['series']}
        self.assertEqual(series['Eventos']['valores'], [1, 2] + [0] * 10)
        self.assertEqual(series['Mensagens']['valores'], [1] + [0] * 11)
        self.assertEqual(chart['totais_mensais'], [2, 2] + [0] * 10)
        self.assertEqual(chart['total'], 4)
        self.assertEqual(len(chart['meses']), 12)

    def test_counts_each_click_once_including_legacy_daily_word_accesses(self):
        self.log('Palavra do Dia', event='palavra_dia_clique', unique=True)
        self.log('Palavra do Dia', unique=True)  # Generic duplicate from the new app.
        self.log('Mensagem do dia')  # Legacy app: this is the only access event.
        self.log('Palavra do Dia', event='palavra_dia_copia_concluida', unique=True)
        self.log('Palavra do Dia', event='palavra_dia_whatsapp_clique', unique=True)
        self.log('Palavra do Dia', event='palavra_dia_compartilhamento_retorno', unique=True)
        self.log('Palavra do Dia', event='palavra_dia_copiar_clique', unique=True)
        self.log('Aplicativo', event='app_aberto')
        chart = self.chart()
        series = {s['nome']: s['total'] for s in chart['series']}
        self.assertEqual(series, {'Palavra do Dia': 2, 'Compartilhar no WhatsApp': 1, 'Copiar para grupo': 1})
        self.assertEqual(chart['total'], 4)

    def test_spelling_and_case_variants_are_merged(self):
        self.log('Pedidos de Oração')
        self.log('pedidos de oração')
        self.log('Voluntarios')
        self.log('Voluntários')
        series = {s['nome']: s['total'] for s in self.chart()['series']}
        self.assertEqual(series, {'Pedidos de oração': 2, 'Voluntários': 2})

    def test_year_and_month_boundaries_use_brasilia(self):
        self.log('Eventos', '2027-01-01T02:59:59+00:00')  # Still December in Brazil.
        self.log('Mensagens', '2027-01-01T03:00:00+00:00')
        old = self.chart('2026')
        new = self.chart('2027')
        self.assertEqual(old['totais_mensais'], [0] * 11 + [1])
        self.assertEqual(new['totais_mensais'], [1] + [0] * 11)
        self.assertEqual(old['series'][0]['nome'], 'Eventos')
        self.assertEqual(new['series'][0]['nome'], 'Mensagens')

    def test_resources_and_year_options_do_not_leak_between_churches(self):
        self.log('Eventos')
        self.log('Recurso privado da outra igreja', '2020-05-01T12:00:00+00:00', church=self.b)
        chart = self.chart()
        self.assertEqual(chart['total'], 1)
        self.assertEqual(chart['anos'], [2026])
        self.assertNotIn('privado', str(chart))

    def test_invalid_year_falls_back_to_current_year(self):
        self.log('Eventos')
        for value in (None, '', 'invalido', '-1', '9999', '100000000', '2025'):
            self.assertEqual(self.chart(value)['ano'], 2026)

    def test_empty_year_has_no_fake_accesses_and_shows_empty_state(self):
        chart = self.chart()
        self.assertEqual(chart['total'], 0)
        self.assertEqual(chart['series'], [])
        self.assertEqual(chart['totais_mensais'], [0] * 12)
        html = render_to_string('mobile/acessos_mensais.html', {'grafico_mensal': chart, 'igreja': self.a})
        self.assertIn('Nenhum acesso a recursos registrado em 2026', html)
        self.assertIn('Ver dados em tabela', html)

    def test_resource_labels_cannot_inject_script_into_chart_or_table(self):
        label = '</script><script>alert(1)</script>'
        self.log(label)
        html = render_to_string('mobile/acessos_mensais.html', {'grafico_mensal': self.chart(), 'igreja': self.a})
        self.assertNotIn(label, html)
        self.assertIn('\\u003C/script\\u003E', html)
        self.assertIn('&lt;script&gt;alert(1)&lt;/script&gt;', html)

    def test_dashboard_renders_chart_for_authorized_selected_church(self):
        user = get_user_model().objects.create_user(username='gestor-grafico', password='test-only')
        user.user_permissions.add(Permission.objects.get(codename='view_acessoapp'))
        UsuarioIgreja.objects.create(usuario=user, igreja=self.a, ativo=True)
        self.client.force_login(user)
        session = self.client.session
        session['igreja_id'] = self.a.id
        session.save()
        self.log('Eventos')
        self.log('Eventos', '2025-05-01T12:00:00+00:00')
        self.log('Outra igreja', '2025-06-01T12:00:00+00:00', church=self.b)
        response = self.client.get('/mensagens/acessos/?ano=2025&tenant=igreja-b')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context['grafico_mensal']['total'], 1)
        self.assertEqual(response.context['grafico_mensal']['ano'], 2025)
        self.assertContains(response, 'Acessos por recurso e mês')
        self.assertContains(response, 'monthly-access-chart')
        self.assertContains(response, 'chart.js@4.4.7')

    def test_chart_keeps_dashboard_authentication_and_permissions(self):
        self.assertEqual(self.client.get('/mensagens/acessos/').status_code, 302)
        user = get_user_model().objects.create_user(username='sem-permissao', password='test-only')
        self.client.force_login(user)
        self.assertEqual(self.client.get('/mensagens/acessos/').status_code, 403)
