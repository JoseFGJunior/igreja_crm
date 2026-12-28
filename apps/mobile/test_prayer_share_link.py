from datetime import date
from urllib.parse import parse_qs, urlsplit
from unittest.mock import patch

from django.test import TestCase

from apps.igrejas.models import Igreja
from apps.mobile.compartilhamento import dados_compartilhamento
from apps.mobile.models import ConfiguracaoApp, PedidoOracao
from apps.mobile.palavra_diaria import palavra_publica


class PrayerShareLinkTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.a = Igreja.objects.create(nome='Igreja A', slug='SIBCRUZ')
        cls.b = Igreja.objects.create(nome='Igreja B', slug='PIBCRUZ')
        cls.config_a = ConfiguracaoApp.objects.create(igreja=cls.a, ativo=True)
        cls.config_b = ConfiguracaoApp.objects.create(igreja=cls.b, ativo=True)

    def test_message_ends_with_a_clickable_prayer_link_for_its_own_tenant(self):
        for config in (self.config_a, self.config_b):
            word = palavra_publica(config, date(2026, 12, 10))
            share = dados_compartilhamento(config, word)
            url = share['pedido_oracao_url']
            self.assertTrue(share['texto'].endswith('Adicione seu pedido de oração:\n' + url))
            parsed = urlsplit(url)
            self.assertEqual(parsed.scheme, 'https')
            self.assertEqual(parsed.netloc, 'eloperfeito.net.br')
            self.assertEqual(parsed.path, '/app/')
            self.assertEqual(parse_qs(parsed.query), {'tenant': [config.igreja.slug.lower()], 'screen': ['oracao']})
            self.assertEqual(parse_qs(urlsplit(share['whatsapp_url']).query)['text'][0], share['texto'])

    def test_new_churches_get_their_own_prayer_link_automatically(self):
        church = Igreja.objects.create(nome='Nova igreja', slug='nova-igreja')
        config = ConfiguracaoApp.objects.create(igreja=church, ativo=True)
        share = dados_compartilhamento(config, palavra_publica(config))
        self.assertEqual(parse_qs(urlsplit(share['pedido_oracao_url']).query)['tenant'], ['nova-igreja'])

    def test_daily_api_and_home_use_the_same_text_including_prayer_link(self):
        with patch('apps.mobile.palavra_diaria.hoje_brasilia', return_value=date(2026, 12, 10)):
            daily = self.client.get('/api/mobile/v1/palavra-do-dia/?tenant=sibcruz')
            home = self.client.get('/api/mobile/v1/home/?tenant=sibcruz')
        self.assertEqual(daily.status_code, 200)
        self.assertEqual(daily.json()['compartilhamento'], home.json()['palavra_dia']['compartilhamento'])
        self.assertIn('screen=oracao', daily.json()['compartilhamento']['pedido_oracao_url'])

    def test_existing_prayer_submission_stays_in_selected_church(self):
        config = self.config_b
        share = dados_compartilhamento(config, palavra_publica(config))
        tenant = parse_qs(urlsplit(share['pedido_oracao_url']).query)['tenant'][0]
        response = self.client.post('/api/mobile/v1/pedidos-oracao/', data={'tenant': tenant, 'nome': 'Teste isolado', 'telefone': '81999999999', 'pedido': 'Pedido somente no banco de testes.'}, content_type='application/json')
        self.assertEqual(response.status_code, 201)
        self.assertEqual(PedidoOracao.objects.get().igreja_id, self.b.id)
        self.assertFalse(PedidoOracao.objects.filter(igreja=self.a).exists())
