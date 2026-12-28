import json
from datetime import timedelta
from uuid import uuid4

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.test import TestCase
from django.utils import timezone

from apps.accounts.models import UsuarioIgreja
from apps.igrejas.models import Igreja
from apps.mobile.analytics import EVENTOS_PALAVRA, metricas_palavra
from apps.mobile.models import AcessoApp, ConfiguracaoApp


class AccessAnalyticsTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.a = Igreja.objects.create(nome='Igreja A', slug='igreja-a')
        cls.b = Igreja.objects.create(nome='Igreja B', slug='igreja-b')
        ConfiguracaoApp.objects.create(igreja=cls.a, ativo=True)
        ConfiguracaoApp.objects.create(igreja=cls.b, ativo=True)

    def payload(self, event='palavra_dia_clique', tenant='igreja-a'):
        return {'evento_id': str(uuid4()), 'tenant': tenant, 'visitante_id': 'anonimo-teste',
                'evento': event, 'recurso': 'Palavra do Dia', 'dispositivo': 'web',
                'dados': {'data_palavra': '2026-12-10', 'ordem_ciclo': 1, 'referencia': 'Filipenses 4:4', 'ocorrido_em': timezone.now().isoformat()}}

    def post(self, payload):
        return self.client.post('/api/mobile/v1/acessos/', data=json.dumps(payload), content_type='application/json')

    def test_all_requested_clicks_and_outcomes_are_persisted(self):
        for event in EVENTOS_PALAVRA:
            payload = self.payload(event)
            self.assertEqual(self.post(payload).status_code, 201)
            record = AcessoApp.objects.get(evento_id=payload['evento_id'])
            self.assertEqual(record.igreja_id, self.a.id)
            self.assertEqual(record.evento, event)
            self.assertEqual(record.dados['referencia'], 'Filipenses 4:4')
            self.assertIsNotNone(record.acessado_em)
        self.assertEqual(AcessoApp.objects.count(), len(EVENTOS_PALAVRA))

    def test_network_retries_do_not_duplicate_clicks(self):
        payload = self.payload('palavra_dia_whatsapp_clique')
        self.assertEqual(self.post(payload).status_code, 201)
        for _ in range(3):
            self.assertEqual(self.post(payload).status_code, 200)
        self.assertEqual(AcessoApp.objects.count(), 1)

    def test_opening_click_is_linked_to_the_global_word_when_not_loaded_yet(self):
        payload = self.payload()
        payload['dados'] = {'origem': 'home'}
        self.assertEqual(self.post(payload).status_code, 201)
        record = AcessoApp.objects.get()
        self.assertEqual(record.dados['data_palavra'], timezone.localdate().isoformat())
        self.assertTrue(record.dados['referencia'])
        self.assertTrue(1 <= record.dados['ordem_ciclo'] <= 1095)

    def test_distinct_clicks_from_same_visitor_are_counted_separately(self):
        self.post(self.payload())
        self.post(self.payload())
        self.assertEqual(AcessoApp.objects.count(), 2)

    def test_uuid_cannot_move_an_event_between_churches(self):
        payload = self.payload()
        self.post(payload)
        payload['tenant'] = 'igreja-b'
        self.assertEqual(self.post(payload).status_code, 409)
        self.assertEqual(AcessoApp.objects.filter(igreja=self.a).count(), 1)
        self.assertEqual(AcessoApp.objects.filter(igreja=self.b).count(), 0)

    def test_tenant_is_required_for_new_daily_word_events(self):
        payload = self.payload()
        del payload['tenant']
        self.assertEqual(self.post(payload).status_code, 400)
        payload['tenant'] = 'inexistente'
        self.assertEqual(self.post(payload).status_code, 404)
        self.assertEqual(AcessoApp.objects.count(), 0)

    def test_no_message_or_recipient_details_are_stored(self):
        payload = self.payload()
        payload['igreja_id'] = self.b.id
        payload['dados'].update({'texto': 'Mensagem completa', 'telefone_destino': '123', 'grupo': 'privado'})
        self.assertEqual(self.post(payload).status_code, 201)
        record = AcessoApp.objects.get()
        self.assertEqual(record.igreja_id, self.a.id)
        for key in ('texto', 'telefone_destino', 'grupo'):
            self.assertNotIn(key, record.dados)

    def test_bad_json_uuid_and_unknown_event_are_rejected(self):
        for value in ([], None, 'string'):
            self.assertEqual(self.post(value).status_code, 400)
        for event_id in (None, 'not-a-uuid'):
            payload = self.payload()
            payload['evento_id'] = event_id
            self.assertEqual(self.post(payload).status_code, 400)
        self.assertEqual(self.post(self.payload('palavra_dia_evento_desconhecido')).status_code, 400)
        self.assertEqual(AcessoApp.objects.count(), 0)

    def test_legacy_access_tracking_still_works(self):
        payload = self.payload('recurso_acessado')
        del payload['evento_id']
        self.assertEqual(self.post(payload).status_code, 201)
        self.assertIsNone(AcessoApp.objects.get().evento_id)

    def test_dashboard_metrics_separate_clicks_successes_and_other_tenants(self):
        for event in ('palavra_dia_clique', 'palavra_dia_whatsapp_clique', 'palavra_dia_copiar_clique', 'palavra_dia_copia_concluida', 'palavra_dia_compartilhamento_cancelado'):
            self.post(self.payload(event))
        self.post(self.payload('palavra_dia_clique', 'igreja-b'))
        old = AcessoApp.objects.create(igreja=self.a, visitante_id='antigo', evento='palavra_dia_clique')
        AcessoApp.objects.filter(pk=old.pk).update(acessado_em=timezone.now() - timedelta(days=2))
        rows = metricas_palavra(AcessoApp.objects.filter(igreja=self.a))
        self.assertEqual([(r['total'], r['hoje']) for r in rows], [(2, 1), (1, 1), (1, 1), (1, 1)])

    def test_authenticated_dashboard_only_shows_selected_church(self):
        user = get_user_model().objects.create_user(username='gestor', password='test-only')
        user.user_permissions.add(Permission.objects.get(codename='view_acessoapp'))
        UsuarioIgreja.objects.create(usuario=user, igreja=self.a, ativo=True)
        self.client.force_login(user)
        session = self.client.session
        session['igreja_id'] = self.a.id
        session.save()
        self.post(self.payload('palavra_dia_clique'))
        foreign = self.payload('palavra_dia_clique', 'igreja-b')
        foreign['visitante_id'] = 'visitante-outra-igreja'
        self.post(foreign)
        response = self.client.get('/mensagens/acessos/')
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Palavra do Dia — cliques e ações')
        self.assertEqual(response.context['palavra_metricas'][0]['total'], 1)
        self.assertNotContains(response, 'visitante-outra-igreja')

    def test_anonymous_visitor_cannot_read_dashboard(self):
        self.assertEqual(self.client.get('/mensagens/acessos/').status_code, 302)
