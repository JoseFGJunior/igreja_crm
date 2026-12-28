from datetime import date
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

from django.contrib import admin
from django.test import TestCase

from apps.igrejas.forms import IgrejaAdminForm
from apps.igrejas.models import Igreja
from apps.mobile.compartilhamento import ASSINATURA, dados_compartilhamento
from apps.mobile.models import ConfiguracaoApp
from apps.mobile.palavra_diaria import palavra_publica
from apps.portal.models import ConfiguracaoSiteIgreja


class WhatsAppSharingTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.day = date(2026, 12, 10)
        cls.a = Igreja.objects.create(nome='Igreja A', slug='igreja-a', instagram='https://www.instagram.com/igreja.a/')
        cls.b = Igreja.objects.create(nome='Igreja B', slug='igreja-b', instagram='https://www.instagram.com/igreja.b/')
        cls.config = ConfiguracaoApp.objects.create(igreja=cls.a, ativo=True)
        cls.other = ConfiguracaoApp.objects.create(igreja=cls.b, ativo=True)

    def daily(self, config=None):
        config = config or self.config
        return palavra_publica(config, self.day)

    def test_message_contains_scripture_reflection_signature_and_church_instagram(self):
        word = self.daily()
        share = dados_compartilhamento(self.config, word)
        text = share['texto']
        for expected in (word.texto_biblico, word.referencia_biblica, word.reflexao,
                         word.aplicacao, word.oracao, ASSINATURA, self.a.nome,
                         self.a.instagram, word.metadados_publicos['creditos'], word.metadados_publicos['licenca']):
            self.assertIn(expected, text)
        self.assertEqual(ASSINATURA, 'att. Pr.Junior seu servo.')
        self.assertEqual(text.count(ASSINATURA), 1)

    def test_whatsapp_encoding_preserves_accents_newlines_and_special_characters(self):
        word = self.daily()
        word.reflexao = 'Esperança & consolo? Amor + fé = paz.\nUma nova manhã!'
        share = dados_compartilhamento(self.config, word)
        parsed = urlsplit(share['whatsapp_url'])
        self.assertEqual(parsed.scheme, 'https')
        self.assertEqual(parsed.netloc, 'wa.me')
        self.assertEqual(parse_qs(parsed.query), {'text': [share['texto']]})

    def test_sharing_uses_only_the_selected_tenants_contacts(self):
        first = dados_compartilhamento(self.config, self.daily())
        second = dados_compartilhamento(self.other, self.daily(self.other))
        self.assertNotIn(self.b.instagram, first['texto'])
        self.assertNotIn(self.a.instagram, second['texto'])
        self.assertEqual(first['instagram'], self.a.instagram)
        self.assertEqual(second['instagram'], self.b.instagram)
        self.assertEqual(self.daily().texto_biblico, self.daily(self.other).texto_biblico)

    def test_saved_church_instagram_has_priority_over_legacy_fields(self):
        self.config.instagram = 'https://www.instagram.com/antigo/'
        self.config.save()
        ConfiguracaoSiteIgreja.objects.create(igreja=self.a, titulo_site='A', instagram='https://www.instagram.com/portal/')
        share = dados_compartilhamento(self.config, self.daily())
        self.assertEqual(share['instagram'], self.a.instagram)
        self.assertNotIn('/antigo/', share['texto'])
        self.assertNotIn('/portal/', share['texto'])

    def test_instagram_absent_does_not_add_empty_or_foreign_link(self):
        self.a.instagram = ''
        self.a.save()
        share = dados_compartilhamento(self.config, self.daily())
        self.assertEqual(share['instagram'], '')
        self.assertNotIn('Instagram da igreja:', share['texto'])
        self.assertIn(ASSINATURA, share['texto'])

    def test_existing_app_and_portal_instagrams_remain_usable(self):
        self.a.instagram = ''
        self.a.save()
        self.config.instagram = 'https://www.instagram.com/app/'
        self.assertEqual(dados_compartilhamento(self.config, self.daily())['instagram'], self.config.instagram)
        self.config.instagram = ''
        ConfiguracaoSiteIgreja.objects.create(igreja=self.a, titulo_site='A', instagram='https://www.instagram.com/portal/')
        self.assertEqual(dados_compartilhamento(self.config, self.daily())['instagram'], 'https://www.instagram.com/portal/')

    def test_api_and_prototype_provide_the_share_action(self):
        with patch('apps.mobile.palavra_diaria.hoje_brasilia', return_value=self.day):
            response = self.client.get('/api/mobile/v1/palavra-do-dia/?tenant=igreja-a')
            home = self.client.get('/api/mobile/v1/home/?tenant=igreja-a')
            page = self.client.get('/api/mobile/v1/prototipo/?tenant=igreja-a')
        self.assertEqual(response.status_code, 200)
        share = response.json()['compartilhamento']
        self.assertEqual(share['instagram'], self.a.instagram)
        self.assertEqual(home.json()['igreja']['instagram'], self.a.instagram)
        self.assertEqual(response.json(), home.json()['palavra_dia'])
        self.assertContains(page, 'Compartilhar no WhatsApp')
        self.assertContains(page, share['whatsapp_url'])

    def test_saving_a_new_instagram_updates_the_next_public_read(self):
        self.a.instagram = 'https://www.instagram.com/novo.perfil/'
        self.a.save(update_fields=['instagram'])
        with patch('apps.mobile.palavra_diaria.hoje_brasilia', return_value=self.day):
            response = self.client.get('/api/mobile/v1/palavra-do-dia/?tenant=igreja-a')
        self.assertEqual(response.json()['compartilhamento']['instagram'], self.a.instagram)


class ChurchInstagramFormTests(TestCase):
    def form(self, value):
        return IgrejaAdminForm(data={'nome': 'Nova igreja', 'slug': 'nova', 'ativa': True, 'plano': 'COMPLETO', 'instagram': value})

    def test_admin_has_editable_instagram_field(self):
        self.assertIs(admin.site._registry[Igreja].form, IgrejaAdminForm)
        self.assertIn('instagram', IgrejaAdminForm().fields)

    def test_handles_and_urls_are_normalized_and_saved(self):
        for value in ('@minha.igreja', 'minha.igreja', 'https://instagram.com/minha.igreja/?utm_source=app', 'instagram.com/minha.igreja/'):
            form = self.form(value)
            self.assertTrue(form.is_valid(), form.errors)
            self.assertEqual(form.cleaned_data['instagram'], 'https://www.instagram.com/minha.igreja/')
        member = self.form('@minha.igreja').save()
        member.refresh_from_db()
        self.assertEqual(member.instagram, 'https://www.instagram.com/minha.igreja/')

    def test_empty_profile_is_optional_and_invalid_links_are_rejected(self):
        self.assertTrue(self.form('').is_valid())
        for value in ('https://example.com/igreja', 'https://instagram.com/reel/video/', 'perfil com espaços', 'https://instagram.com:invalid/perfil', 'https://[invalid'):
            form = self.form(value)
            self.assertFalse(form.is_valid(), value)
            self.assertIn('instagram', form.errors)
