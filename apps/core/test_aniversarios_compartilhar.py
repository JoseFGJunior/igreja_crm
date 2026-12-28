import uuid
from datetime import date
from io import BytesIO
from tempfile import TemporaryDirectory
from unittest.mock import patch
from PIL import Image
from django.contrib.auth.models import Permission
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase,Client,override_settings
from django.urls import reverse
from apps.accounts.models import Usuario,UsuarioIgreja
from apps.igrejas.models import Igreja
from apps.membros.models import Membro
from apps.mobile.models import ConfiguracaoApp
from apps.core.models import VersiculoAniversario,SequenciaVersiculoAniversario,MensagemAniversariantesGerada
from apps.core.aniversarios import selection,generate_message,saved_selection,share_text
from apps.core.aniversario_arte import BirthdayRow,pages,render_card


def logo(color='red'):
    output=BytesIO();Image.new('RGBA',(150,150),color).save(output,'PNG')
    return SimpleUploadedFile('logo.png',output.getvalue(),content_type='image/png')


class BirthdaySharingTests(TestCase):
    def setUp(self):
        self.a=Igreja.objects.create(nome='Igreja A',slug='igreja-a')
        self.b=Igreja.objects.create(nome='Igreja B',slug='igreja-b')
        self.user=Usuario.objects.create_user(username='secretaria-aniversarios',password='teste-only')
        self.user.user_permissions.add(Permission.objects.get(content_type__app_label='membros',codename='view_membro'))
        self.relation=UsuarioIgreja.objects.create(usuario=self.user,igreja=self.a,ativo=True)
        self.client.force_login(self.user)
        self.select_church(self.a)
        self.member=Membro.objects.create(igreja=self.a,nome='Pessoa aniversariante A',status='MEMBRO',data_nascimento=date(1980,12,17))
        Membro.objects.create(igreja=self.a,nome='Pessoa congregada',status='CONGREGADO',data_nascimento=date(1970,12,19))
        Membro.objects.create(igreja=self.a,nome='Pessoa visitante',status='VISITANTE',data_nascimento=date(1990,12,20))
        Membro.objects.create(igreja=self.a,nome='Pessoa inativa',status='INATIVO',data_nascimento=date(1991,12,18))
        Membro.objects.create(igreja=self.a,nome='Sem data',status='MEMBRO')
        Membro.objects.create(igreja=self.b,nome='Pessoa privada de B',status='MEMBRO',data_nascimento=date(1960,12,17))
        self.params={'periodo':'semana','data':'2026-12-17'}
        self.media=TemporaryDirectory()
        self.addCleanup(self.media.cleanup)
        settings=override_settings(MEDIA_ROOT=self.media.name)
        settings.enable();self.addCleanup(settings.disable)

    def select_church(self,church):
        session=self.client.session;session['igreja_id']=church.pk;session.save()

    def generate(self,params=None):
        response=self.client.post(reverse('aniversarios_compartilhar'),{**(params or self.params),'acao':'gerar','pedido':str(uuid.uuid4())})
        self.assertEqual(response.status_code,302)
        return {'mensagem':response.url.split('mensagem=')[1]}

    def test_selection_day_week_and_visitors(self):
        response=self.client.get(reverse('aniversarios_compartilhar'),self.generate())
        self.assertEqual(response.status_code,200)
        self.assertEqual(len(response.context['selecionado']['rows']),2)
        self.assertContains(response,self.member.nome)
        for name in ['Pessoa privada de B','Pessoa visitante','Pessoa inativa','Sem data','1980']:
            self.assertNotContains(response,name)
        response=self.client.get(reverse('aniversarios_compartilhar'),{**self.params,'visitantes':'on'})
        self.assertEqual(len(response.context['selecionado']['rows']),3)
        response=self.client.get(reverse('aniversarios_compartilhar'),{'periodo':'dia','data':'2026-12-17'})
        self.assertEqual(len(response.context['selecionado']['rows']),1)

    def test_week_wraps_the_year_in_date_order(self):
        Membro.objects.create(igreja=self.a,nome='Dezembro',data_nascimento=date(1980,12,31))
        Membro.objects.create(igreja=self.a,nome='Janeiro',data_nascimento=date(1981,1,1))
        form,result=selection(self.a,{'periodo':'semana','data':'2026-12-31'})
        self.assertTrue(form.is_valid())
        self.assertEqual([r.nome for r in result['rows']],['Dezembro','Janeiro'])
        self.assertEqual(result['end'],date(2027,1,3))

    def test_february_29_is_not_moved_to_another_day(self):
        Membro.objects.create(igreja=self.a,nome='Dia extra',data_nascimento=date(2000,2,29))
        _,result=selection(self.a,{'periodo':'dia','data':'2028-02-29'})
        self.assertEqual(len(result['rows']),1)
        _,result=selection(self.a,{'periodo':'dia','data':'2027-02-28'})
        self.assertEqual(result['rows'],[])

    def test_png_and_download_headers_are_private(self):
        response=self.client.get(reverse('aniversario_cartao'),{**self.generate(),'baixar':'1'})
        self.assertEqual(response.status_code,200)
        self.assertEqual(response['Content-Type'],'image/png')
        self.assertIn('attachment',response['Content-Disposition'])
        self.assertIn('no-store',response['Cache-Control'])
        self.assertEqual(response['X-Content-Type-Options'],'nosniff')
        image=Image.open(BytesIO(response.content))
        self.assertEqual(image.size,(1440,1440))

    def test_permissions_and_membership_apply_to_page_and_image(self):
        for name in ['aniversarios_compartilhar','aniversario_cartao']:
            self.assertEqual(Client().get(reverse(name),self.params).status_code,302)
        self.user.user_permissions.clear()
        self.assertEqual(self.client.get(reverse('aniversarios_compartilhar'),self.params).status_code,403)
        self.user.user_permissions.add(Permission.objects.get(content_type__app_label='membros',codename='view_membro'))
        self.relation.ativo=False;self.relation.save()
        self.assertEqual(self.client.get(reverse('aniversario_cartao'),self.params).status_code,404)

    def test_church_query_parameters_cannot_select_another_church(self):
        response=self.client.get(reverse('aniversarios_compartilhar'),{**self.generate(),'igreja':self.b.pk,'tenant':self.b.slug})
        self.assertContains(response,self.member.nome)
        self.assertNotContains(response,'Pessoa privada de B')

    def test_empty_invalid_and_nonexistent_card(self):
        response=self.client.get(reverse('aniversarios_compartilhar'),{'periodo':'dia','data':'2026-08-01'})
        self.assertContains(response,'Nenhum aniversariante')
        self.assertEqual(self.client.get(reverse('aniversario_cartao'),{'periodo':'dia','data':'2026-08-01'}).status_code,404)
        self.assertEqual(self.client.get(reverse('aniversario_cartao'),{'periodo':'dia','data':'inválida'}).status_code,404)
        self.assertEqual(self.client.get(reverse('aniversario_cartao'),{**self.generate(),'pagina':'999'}).status_code,404)
        self.assertEqual(self.client.get(reverse('aniversario_cartao'),{**self.generate(),'pagina':'texto'}).status_code,400)

    def test_card_pagination_retains_all_long_names(self):
        rows=[BirthdayRow(('Antônio '+'W'*190)[:200],'Membro',date(2026,12,17)) for _ in range(8)]
        chunks=pages(rows)
        self.assertEqual(sum(len(c) for c in chunks),8)
        self.assertGreater(len(chunks),1)
        for i,chunk in enumerate(chunks,1):
            output=render_card(chunk,self.a.nome,'semana',date(2026,12,14),date(2026,12,20),i,len(chunks))
            self.assertEqual(Image.open(BytesIO(output)).size,(1440,1440))

    def test_logo_follows_the_selected_church(self):
        a=ConfiguracaoApp.objects.create(igreja=self.a,logo=logo('red'))
        b=ConfiguracaoApp.objects.create(igreja=self.b,logo=logo('blue'))
        first=self.client.get(reverse('aniversario_cartao'),self.generate()).content
        UsuarioIgreja.objects.create(usuario=self.user,igreja=self.b,ativo=True)
        self.select_church(self.b)
        second=self.client.get(reverse('aniversario_cartao'),self.generate()).content
        self.assertNotEqual(first,second)
        response=self.client.get(reverse('aniversarios_compartilhar'),self.generate())
        self.assertEqual(response.context['logo'].name,b.logo.name)
        self.assertNotEqual(a.logo.name,b.logo.name)

    def test_logo_upload_requires_its_own_permission_and_stays_in_church(self):
        self.assertEqual(self.client.post(reverse('aniversarios_compartilhar'),{'logo':logo()}).status_code,403)
        self.user.user_permissions.add(Permission.objects.get(content_type__app_label='mobile',codename='change_configuracaoapp'))
        response=self.client.post(reverse('aniversarios_compartilhar'),{'logo':logo(),'igreja':self.b.pk})
        self.assertEqual(response.status_code,302)
        self.assertTrue(ConfiguracaoApp.objects.get(igreja=self.a).logo)
        self.assertFalse(ConfiguracaoApp.objects.get(igreja=self.a).ativo)
        self.assertFalse(ConfiguracaoApp.objects.filter(igreja=self.b).exists())

    def test_names_are_html_escaped_and_share_uses_real_image_file(self):
        self.member.nome='<script>alert(1)</script>';self.member.save()
        response=self.client.get(reverse('aniversarios_compartilhar'),self.generate())
        self.assertContains(response,'&lt;script&gt;alert(1)&lt;/script&gt;')
        self.assertContains(response,'new File([blob]')
        self.assertContains(response,'navigator.canShare({files:[file]})')
        self.assertContains(response,'Baixar cartão')


    def test_ten_verses_repeat_and_church_sequences_are_independent(self):
        self.assertEqual(VersiculoAniversario.objects.count(),10)
        _,selected=selection(self.a,self.params)
        orders=[generate_message(self.a,selected,uuid.uuid4()).versiculo.ordem for _ in range(11)]
        self.assertEqual(orders,list(range(1,11))+[1])
        _,selected_b=selection(self.b,self.params)
        self.assertEqual(generate_message(self.b,selected_b,uuid.uuid4()).versiculo.ordem,1)

    def test_retry_and_preview_do_not_advance_and_snapshots_are_stable(self):
        self.client.get(reverse('aniversarios_compartilhar'),self.params)
        self.assertFalse(SequenciaVersiculoAniversario.objects.exists())
        pedido=uuid.uuid4()
        _,selected=selection(self.a,self.params)
        batch=generate_message(self.a,selected,pedido)
        self.assertEqual(generate_message(self.a,selected,pedido).pk,batch.pk)
        self.member.nome='Nome modificado';self.member.save()
        params={'mensagem':batch.pk}
        for _ in range(2):
            response=self.client.get(reverse('aniversarios_compartilhar'),params)
            self.assertContains(response,'Pessoa aniversariante A')
            self.assertContains(response,batch.versiculo_texto)
            self.assertContains(response,batch.versiculo_referencia)
            self.assertNotContains(response,'Nome modificado')
        image=self.client.get(reverse('aniversario_cartao'),params)
        download=self.client.get(reverse('aniversario_cartao'),{**params,'baixar':'1'})
        self.assertEqual(image.content,download.content)
        self.assertEqual(SequenciaVersiculoAniversario.objects.get(igreja=self.a).ultima_ordem,1)
        self.assertEqual(MensagemAniversariantesGerada.objects.filter(igreja=self.a).count(),1)

    def test_empty_message_does_not_consume_verse(self):
        response=self.client.post(reverse('aniversarios_compartilhar'),{'acao':'gerar','pedido':uuid.uuid4(),'periodo':'dia','data':'2026-08-01'})
        self.assertContains(response,'Nenhum aniversariante')
        self.assertFalse(SequenciaVersiculoAniversario.objects.exists())
        self.assertFalse(MensagemAniversariantesGerada.objects.exists())

    def test_batch_is_private_to_its_church(self):
        params=self.generate()
        UsuarioIgreja.objects.create(usuario=self.user,igreja=self.b,ativo=True)
        self.select_church(self.b)
        for name in ['aniversarios_compartilhar','aniversario_cartao']:
            self.assertEqual(self.client.get(reverse(name),params).status_code,404)

    def test_generating_requires_csrf(self):
        client=Client(enforce_csrf_checks=True);client.force_login(self.user)
        session=client.session;session['igreja_id']=self.a.pk;session.save()
        response=client.post(reverse('aniversarios_compartilhar'),{**self.params,'acao':'gerar','pedido':uuid.uuid4()})
        self.assertEqual(response.status_code,403)
        self.assertFalse(MensagemAniversariantesGerada.objects.exists())

    def test_same_verse_is_rendered_in_every_page_and_caption(self):
        for i in range(7):Membro.objects.create(igreja=self.a,nome=f'Pessoa adicional {i}',status='MEMBRO',data_nascimento=date(1980,12,17))
        params=self.generate()
        response=self.client.get(reverse('aniversarios_compartilhar'),params)
        batch=MensagemAniversariantesGerada.objects.get(pk=params['mensagem'])
        self.assertGreater(len(response.context['cartoes']),1)
        for card in response.context['cartoes']:
            self.assertIn(batch.versiculo_texto,card['text'])
            with patch('apps.core.aniversarios.render_card',return_value=b'png') as renderer:
                self.assertEqual(self.client.get(card['url']).status_code,200)
                self.assertEqual(renderer.call_args.kwargs['verse'],batch.versiculo_texto)
                self.assertEqual(renderer.call_args.kwargs['verse_reference'],batch.versiculo_referencia)
        self.assertEqual(SequenciaVersiculoAniversario.objects.get(igreja=self.a).ultima_ordem,1)
