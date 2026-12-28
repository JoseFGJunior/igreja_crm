from datetime import timedelta
from importlib import import_module
from types import SimpleNamespace
from django.apps import apps
from django.test import TestCase, RequestFactory
from django.urls import reverse
from django.utils import timezone
from apps.accounts.models import Usuario, UsuarioIgreja
from apps.eventos.models import Evento
from apps.igrejas.models import Igreja
from apps.mobile.models import ConfiguracaoApp
from apps.portal.models import ConfiguracaoSiteIgreja
from apps.portal.views import ctx


class ConfirmacoesEventosTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.igreja = Igreja.objects.create(nome='Igreja confirmações A', slug='confirmacoes-a')
        cls.outra = Igreja.objects.create(nome='Igreja confirmações B', slug='confirmacoes-b')
        cls.usuario = Usuario.objects.create_user(username='confirmacoes-secretaria')
        UsuarioIgreja.objects.create(usuario=cls.usuario, igreja=cls.igreja)
        ConfiguracaoApp.objects.create(igreja=cls.igreja, ativo=True)
        ConfiguracaoApp.objects.create(igreja=cls.outra, ativo=True)

    def evento(self, **kwargs):
        values = dict(igreja=self.igreja, titulo='Especial', categoria='ESPECIAL', data=timezone.localdate()+timedelta(days=1))
        values.update(kwargs)
        return Evento.objects.create(**values)

    def login(self):
        self.client.force_login(self.usuario)
        session=self.client.session; session['igreja_id']=self.igreja.pk; session.save()

    def ids_publicos(self, endpoint='eventos', tenant=None):
        key='eventos' if endpoint=='eventos' else 'proximos_eventos'
        response=self.client.get('/api/mobile/v1/'+endpoint+'/', {'tenant':tenant or self.igreja.slug})
        self.assertEqual(response.status_code,200)
        return {row['id'] for row in response.json()[key]}

    def test_each_confirmation_combination_and_other_categories(self):
        for pastor in (False, True):
            for pagamento in (False, True):
                event=self.evento(aprovacao_pastor=pastor, pagamento_taxa_confirmado=pagamento)
                self.assertEqual(Evento.objects.publicados().filter(pk=event.pk).exists(),pastor and pagamento)
                for endpoint in ('eventos','home'):
                    self.assertEqual(event.pk in self.ids_publicos(endpoint),pastor and pagamento)
        for categoria,_ in Evento.CATEGORIA_CHOICES:
            if categoria!='ESPECIAL':
                event=self.evento(categoria=categoria)
                self.assertIn(event.pk,self.ids_publicos())

    def test_revoking_confirmation_immediately_removes_event(self):
        event=self.evento(aprovacao_pastor=True,pagamento_taxa_confirmado=True)
        self.assertIn(event.pk,self.ids_publicos())
        event.pagamento_taxa_confirmado=False; event.save()
        self.assertNotIn(event.pk,self.ids_publicos())
        self.assertNotIn(event.pk,self.ids_publicos('home'))
        self.assertEqual(event.status_publicacao,'Aguardando confirmação do pagamento')

    def test_old_event_exemption_does_not_claim_payment_or_override_visibility(self):
        event=self.evento(dispensado_confirmacoes=True)
        self.assertIn(event.pk,self.ids_publicos())
        self.assertFalse(event.aprovacao_pastor)
        self.assertFalse(event.pagamento_taxa_confirmado)
        event.exibir_site=False; event.save()
        self.assertNotIn(event.pk,self.ids_publicos())

    def test_migration_exempts_existing_but_new_events_require_confirmations(self):
        old=self.evento()
        old_other_category=self.evento(categoria='CULTO')
        migration=import_module('apps.eventos.migrations.0004_confirmacoes_evento_especial')
        migration.preservar_eventos_existentes(apps,SimpleNamespace(connection=SimpleNamespace(alias='default')))
        old.refresh_from_db(); old_other_category.refresh_from_db()
        self.assertTrue(old.dispensado_confirmacoes)
        self.assertTrue(old_other_category.dispensado_confirmacoes)
        self.assertFalse(old.aprovacao_pastor or old.pagamento_taxa_confirmado)
        new=self.evento()
        self.assertFalse(new.dispensado_confirmacoes)
        self.assertIn(old.pk,self.ids_publicos())
        self.assertNotIn(new.pk,self.ids_publicos())

    def test_public_portal_prototype_and_tenant_boundaries(self):
        hidden=self.evento(titulo='Especial pendente invisível')
        visible=self.evento(titulo='Especial confirmado visível',aprovacao_pastor=True,pagamento_taxa_confirmado=True)
        other=self.evento(igreja=self.outra,aprovacao_pastor=True,pagamento_taxa_confirmado=True)
        self.assertEqual(self.ids_publicos(),{visible.pk})
        self.assertEqual(self.ids_publicos(tenant=self.outra.slug),{other.pk})
        config=ConfiguracaoSiteIgreja.objects.create(igreja=self.igreja)
        context=ctx(config,RequestFactory().get('/'))
        self.assertEqual({e.pk for e in context['eventos']},{visible.pk})
        response=self.client.get('/api/mobile/v1/prototipo/',{'tenant':self.igreja.slug})
        self.assertEqual(response.status_code,200)
        self.assertNotContains(response,hidden.titulo)

    def test_private_form_allows_pending_and_confirmed_and_prevents_exemption_injection(self):
        self.login()
        payload=dict(titulo='Novo especial',data=(timezone.localdate()+timedelta(days=1)).isoformat(),categoria='ESPECIAL',dispensado_confirmacoes='on')
        response=self.client.get(reverse('evento_create'))
        self.assertContains(response,'name="aprovacao_pastor"')
        self.assertContains(response,'name="pagamento_taxa_confirmado"')
        self.assertNotContains(response,'name="dispensado_confirmacoes"')
        self.assertEqual(self.client.post(reverse('evento_create'),payload).status_code,302)
        event=Evento.objects.get(titulo='Novo especial')
        self.assertFalse(event.dispensado_confirmacoes)
        self.assertNotIn(event.pk,self.ids_publicos())
        self.assertContains(self.client.get(reverse('evento_detail',args=[event.pk])),'Aguardando aprovação do pastor e confirmação do pagamento')
        payload['aprovacao_pastor']='on'
        self.assertEqual(self.client.post(reverse('evento_update',args=[event.pk]),payload).status_code,302)
        self.assertNotIn(event.pk,self.ids_publicos())
        payload['pagamento_taxa_confirmado']='on'
        self.assertEqual(self.client.post(reverse('evento_update',args=[event.pk]),payload).status_code,302)
        self.assertIn(event.pk,self.ids_publicos())
        other=self.evento(igreja=self.outra)
        self.assertEqual(self.client.post(reverse('evento_update',args=[other.pk]),payload).status_code,404)

    def test_changing_new_regular_event_to_special_requires_both(self):
        event=self.evento(categoria='CULTO')
        self.assertIn(event.pk,self.ids_publicos())
        event.categoria='ESPECIAL'; event.save()
        self.assertNotIn(event.pk,self.ids_publicos())

    def test_filters_before_public_home_limit(self):
        for i in range(12):
            self.evento(data=timezone.localdate(),titulo=f'Pendente {i:02}')
        approved=self.evento(aprovacao_pastor=True,pagamento_taxa_confirmado=True)
        self.assertEqual(self.ids_publicos('home'),{approved.pk})
