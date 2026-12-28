from datetime import date
from django.test import TestCase
from django.urls import reverse
from django.contrib.auth.models import Permission
from apps.accounts.models import Usuario, UsuarioIgreja
from apps.igrejas.models import Igreja
from apps.membros.models import Membro


class DataConversaoTests(TestCase):
    def setUp(self):
        self.igreja=Igreja.objects.create(nome='Igreja teste conversão',slug='teste-conversao')
        self.outra=Igreja.objects.create(nome='Outra igreja conversão',slug='outra-conversao')
        self.usuario=Usuario.objects.create_user(username='teste-data-conversao')
        UsuarioIgreja.objects.create(usuario=self.usuario,igreja=self.igreja)
        self.usuario.user_permissions.add(*Permission.objects.filter(content_type__app_label='membros',codename__in=['add_membro','change_membro','view_membro']))
        self.client.force_login(self.usuario)
        session=self.client.session; session['igreja_id']=self.igreja.pk; session.save()

    def test_create_edit_display_and_clear_optional_conversion_date(self):
        self.assertContains(self.client.get(reverse('membro_create')),'name="data_conversao"')
        data={'nome':'Membro teste conversão','status':'MEMBRO','data_conversao':'2015-08-23','data_batismo':'2016-01-10'}
        self.assertEqual(self.client.post(reverse('membro_create'),data).status_code,302)
        membro=Membro.objects.get(nome=data['nome'])
        self.assertEqual((membro.igreja_id,membro.data_conversao,membro.data_batismo),(self.igreja.pk,date(2015,8,23),date(2016,1,10)))
        self.assertContains(self.client.get(reverse('membro_update',args=[membro.pk])),'value="2015-08-23"')
        data['data_conversao']='2017-02-20'
        self.assertEqual(self.client.post(reverse('membro_update',args=[membro.pk]),data).status_code,302)
        membro.refresh_from_db(); self.assertEqual(membro.data_conversao,date(2017,2,20))
        data['data_conversao']=''
        self.assertEqual(self.client.post(reverse('membro_update',args=[membro.pk]),data).status_code,302)
        membro.refresh_from_db(); self.assertIsNone(membro.data_conversao)
        self.assertEqual(membro.data_batismo,date(2016,1,10))

    def test_missing_date_is_optional_and_invalid_date_does_not_change_saved_value(self):
        data={'nome':'Sem data informada','status':'MEMBRO'}
        self.assertEqual(self.client.post(reverse('membro_create'),data).status_code,302)
        membro=Membro.objects.get(nome=data['nome']); self.assertIsNone(membro.data_conversao)
        data['data_conversao']='2020-02-31'
        response=self.client.post(reverse('membro_update',args=[membro.pk]),data)
        self.assertEqual(response.status_code,200)
        self.assertIn('data_conversao',response.context['form'].errors)
        membro.refresh_from_db(); self.assertIsNone(membro.data_conversao)

    def test_member_date_keeps_existing_permissions_and_tenant_isolation(self):
        membro=Membro.objects.create(igreja=self.outra,nome='Outro membro',data_conversao=date(2010,1,1))
        self.assertEqual(self.client.post(reverse('membro_update',args=[membro.pk]),{'nome':membro.nome,'status':'MEMBRO','data_conversao':'2020-01-01'}).status_code,404)
        membro.refresh_from_db(); self.assertEqual(membro.data_conversao,date(2010,1,1))
        own=Membro.objects.create(igreja=self.igreja,nome='Membro protegido')
        self.usuario.user_permissions.clear()
        self.assertEqual(self.client.post(reverse('membro_update',args=[own.pk]),{'nome':own.nome,'status':'MEMBRO','data_conversao':'2020-01-01'}).status_code,403)
        own.refresh_from_db(); self.assertIsNone(own.data_conversao)
