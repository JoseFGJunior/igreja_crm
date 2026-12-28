from datetime import date, datetime, timedelta, timezone as dt_timezone
from unittest.mock import patch

from django.test import TestCase, SimpleTestCase, override_settings

from apps.igrejas.models import Igreja
from apps.mobile.models import ConfiguracaoApp, MensagemBiblicaDiaria, PalavraDoDia
from apps.mobile.palavra_diaria import INICIO_CICLO, hoje_brasilia, ordem_do_dia, palavra_publica


class CalendarTests(SimpleTestCase):
    def test_complete_three_year_cycle_and_wrap(self):
        start = date(2026, 12, 10)
        positions = [ordem_do_dia(start, start + timedelta(days=n)) for n in range(1095)]
        self.assertEqual(positions, list(range(1, 1096)))
        self.assertEqual(ordem_do_dia(start, start + timedelta(days=1095)), 1)
        self.assertEqual(ordem_do_dia(start, start + timedelta(days=2190)), 1)
        self.assertEqual(ordem_do_dia(start, start - timedelta(days=1)), 1)

    def test_leap_day_is_a_real_day_in_sequence(self):
        start = date(2028, 2, 28)
        self.assertEqual(ordem_do_dia(start, date(2028, 2, 29)), 2)
        self.assertEqual(ordem_do_dia(start, date(2028, 3, 1)), 3)

    @override_settings(TIME_ZONE='UTC')
    def test_midnight_uses_brasilia_even_if_server_is_utc(self):
        with patch('django.utils.timezone.now', return_value=datetime(2026, 12, 11, 2, 59, 59, tzinfo=dt_timezone.utc)):
            self.assertEqual(hoje_brasilia(), date(2026, 12, 10))
        with patch('django.utils.timezone.now', return_value=datetime(2026, 12, 11, 3, 0, tzinfo=dt_timezone.utc)):
            self.assertEqual(hoje_brasilia(), date(2026, 12, 11))


class DailyWordTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.start = date(2026, 12, 10)
        cls.a = Igreja.objects.create(nome='SIB Cruz', slug='sibcruz')
        cls.b = Igreja.objects.create(nome='Outra', slug='outra')
        cls.config = ConfiguracaoApp.objects.create(igreja=cls.a, ativo=True, palavra_automatica_inicio=cls.start)
        cls.other = ConfiguracaoApp.objects.create(igreja=cls.b, ativo=True, palavra_automatica_inicio=cls.start + timedelta(days=1))

    def test_seed_is_complete_and_has_1095_distinct_messages(self):
        rows = list(MensagemBiblicaDiaria.objects.order_by('ordem').values())
        self.assertEqual(len(rows), 1095)
        self.assertEqual([x['ordem'] for x in rows], list(range(1, 1096)))
        self.assertEqual(len({(x['texto_biblico'], x['reflexao'], x['aplicacao']) for x in rows}), 1095)
        self.assertEqual(len({x['referencia_biblica'] for x in rows}), 365)
        self.assertEqual({x['tema'] for x in rows}, {'MOTIVACAO', 'ESPERANCA', 'CONSOLO'})
        self.assertTrue(all(all(x[key].strip() for key in ('titulo', 'texto_biblico', 'referencia_biblica', 'reflexao', 'aplicacao', 'oracao')) for x in rows))

    def test_clicks_do_not_advance_and_next_day_changes(self):
        first = palavra_publica(self.config, self.start)
        again = palavra_publica(self.config, self.start)
        tomorrow = palavra_publica(self.config, self.start + timedelta(days=1))
        self.assertEqual(first.id, again.id)
        self.assertNotEqual(first.id, tomorrow.id)
        self.assertEqual(first.metadados_publicos['ordem_ciclo'], 1)
        self.assertEqual(tomorrow.metadados_publicos['ordem_ciclo'], 2)

    def test_last_then_first_from_real_catalogue(self):
        last = palavra_publica(self.config, self.start + timedelta(days=1094))
        restart = palavra_publica(self.config, self.start + timedelta(days=1095))
        self.assertEqual(last.metadados_publicos['ordem_ciclo'], 1095)
        self.assertEqual(restart.metadados_publicos['ordem_ciclo'], 1)
        self.assertEqual(restart.texto_biblico, palavra_publica(self.config, self.start).texto_biblico)

    def test_private_foreign_future_and_unpublished_words_never_leak(self):
        for church, day, published, status in [
            (self.b, self.start, True, 'PUBLICADO'),
            (self.a, self.start + timedelta(days=1), True, 'PUBLICADO'),
            (self.a, self.start, False, 'PUBLICADO'),
            (self.a, self.start - timedelta(days=1), True, 'RASCUNHO'),
        ]:
            PalavraDoDia.objects.create(igreja=church, data=day, titulo='Não deve aparecer', publicado=published, status=status)
        word = palavra_publica(self.config, self.start)
        self.assertNotEqual(word.titulo, 'Não deve aparecer')
        self.assertEqual(word.igreja_id, self.a.id)

    def test_local_publications_cannot_override_the_shared_word(self):
        PalavraDoDia.objects.create(igreja=self.a, data=self.start, titulo='Da minha igreja', publicado=True, status='PUBLICADO')
        first = palavra_publica(self.config, self.start)
        second = palavra_publica(self.other, self.start)
        self.assertEqual(first.metadados_publicos['origem'], 'automatica')
        self.assertEqual(first.texto_biblico, second.texto_biblico)
        self.assertEqual(first.titulo, second.titulo)
        self.assertNotEqual(first.titulo, 'Da minha igreja')

    def test_older_manual_word_does_not_freeze_automatic_calendar(self):
        PalavraDoDia.objects.create(igreja=self.a, data=self.start - timedelta(days=1), titulo='Antiga', publicado=True, status='PUBLICADO')
        self.assertEqual(palavra_publica(self.config, self.start).metadados_publicos['origem'], 'automatica')

    def test_api_home_and_prototype_agree_and_preserve_tenant(self):
        with patch('apps.mobile.palavra_diaria.hoje_brasilia', return_value=self.start):
            daily = self.client.get('/api/mobile/v1/palavra-do-dia/?tenant=SIBCRUZ')
            home = self.client.get('/api/mobile/v1/home/?tenant=sibcruz')
            page = self.client.get('/api/mobile/v1/prototipo/?tenant=sibcruz')
        self.assertEqual(daily.status_code, 200)
        self.assertEqual(home.status_code, 200)
        self.assertEqual(page.status_code, 200)
        self.assertEqual(daily.json(), home.json()['palavra_dia'])
        self.assertEqual(daily.json()['igreja_id'], self.a.id)
        self.assertEqual(daily.json()['data'], self.start.isoformat())
        self.assertIn('03:00', daily.json()['proxima_atualizacao'])
        self.assertEqual(daily.headers['Cache-Control'], 'no-store')
        self.assertContains(page, daily.json()['referencia_biblica'])
        self.assertContains(page, 'Bíblia Livre')

    def test_invalid_and_disabled_tenant_cannot_read_another_church(self):
        self.assertEqual(self.client.get('/api/mobile/v1/palavra-do-dia/?tenant=missing').status_code, 404)
        self.config.ativo = False
        self.config.save()
        self.assertEqual(self.client.get('/api/mobile/v1/palavra-do-dia/?tenant=sibcruz').status_code, 404)

    def test_all_churches_share_the_cycle_regardless_of_local_start(self):
        self.assertEqual(INICIO_CICLO, self.start)
        for offset in (0, 1, 364, 365, 1094, 1095, 2190):
            day = INICIO_CICLO + timedelta(days=offset)
            first = palavra_publica(self.config, day)
            second = palavra_publica(self.other, day)
            self.assertEqual(first.id, second.id)
            self.assertEqual(first.reflexao, second.reflexao)
            self.assertEqual(first.metadados_publicos['ordem_ciclo'], offset % 1095 + 1)
            self.assertEqual(first.igreja_id, self.a.id)
            self.assertEqual(second.igreja_id, self.b.id)

    def test_new_church_joins_current_global_day_instead_of_restarting(self):
        later = INICIO_CICLO + timedelta(days=500)
        church = Igreja.objects.create(nome='Nova Igreja', slug='nova')
        config = ConfiguracaoApp.objects.create(igreja=church, ativo=True, palavra_automatica_inicio=later)
        existing = palavra_publica(self.config, later)
        new = palavra_publica(config, later)
        self.assertEqual(existing.id, new.id)
        self.assertEqual(new.metadados_publicos['ordem_ciclo'], 501)

    def test_missing_global_message_never_falls_back_to_local_content(self):
        PalavraDoDia.objects.create(igreja=self.a, data=self.start, titulo='Só local', publicado=True, status='PUBLICADO')
        MensagemBiblicaDiaria.objects.filter(ordem=1).delete()
        self.assertIsNone(palavra_publica(self.config, self.start))
