from django.test import TestCase
from django.urls import reverse
from django.contrib.auth.models import Permission
from django.core.exceptions import ValidationError
from apps.accounts.models import Usuario, UsuarioIgreja
from apps.igrejas.models import Igreja
from apps.membros.models import Membro, GrupoMembro
from apps.membros.forms import MembroForm


class GruposMembrosTests(TestCase):
    def setUp(self):
        self.igreja=Igreja.objects.create(nome='Igreja grupos A',slug='grupos-a')
        self.outra=Igreja.objects.create(nome='Igreja grupos B',slug='grupos-b')
        self.usuario=Usuario.objects.create_user(username='grupos-secretaria')
        UsuarioIgreja.objects.create(usuario=self.usuario,igreja=self.igreja)
        self.usuario.user_permissions.add(*Permission.objects.filter(content_type__app_label='membros',codename__in=['view_membro','add_membro','change_membro']))
        self.client.force_login(self.usuario)
        session=self.client.session;session['igreja_id']=self.igreja.pk;session.save()
        self.jovens=GrupoMembro.objects.get(igreja=self.igreja,nome='Jovens')

    def test_defaults_created_for_each_new_church(self):
        expected={'Homens','Mulheres','Crianças','Jovens','Boa Idade'}
        self.assertEqual(set(GrupoMembro.objects.filter(igreja=self.igreja).values_list('nome',flat=True)),expected)
        self.assertEqual(set(GrupoMembro.objects.filter(igreja=self.outra).values_list('nome',flat=True)),expected)

    def test_create_new_converted_with_group_and_combine_filters(self):
        payload={'nome':'Maria teste grupos','status':'NOVO_CONVERTIDO','grupo':self.jovens.pk,'data_conversao':'2020-01-10'}
        self.assertEqual(self.client.post(reverse('membro_create'),payload).status_code,302)
        membro=Membro.objects.get(nome=payload['nome'])
        self.assertEqual((membro.status,membro.grupo_id),('NOVO_CONVERTIDO',self.jovens.pk))
        self.assertContains(self.client.get(reverse('membro_update',args=[membro.pk])),f'value="{self.jovens.pk}" selected')
        Membro.objects.create(igreja=self.igreja,nome='Outra pessoa',status='MEMBRO',grupo=self.jovens)
        response=self.client.get(reverse('membro_list'),{'q':'Maria','status':'NOVO_CONVERTIDO','grupo':self.jovens.pk})
        self.assertContains(response,payload['nome']);self.assertNotContains(response,'Outra pessoa')
        self.assertEqual(response.context['total_membros'],1)
        payload['grupo']=''
        self.assertEqual(self.client.post(reverse('membro_update',args=[membro.pk]),payload).status_code,302)
        membro.refresh_from_db();self.assertIsNone(membro.grupo_id)
        self.assertContains(self.client.get(reverse('membro_list'),{'grupo':'sem-grupo'}),payload['nome'])

    def test_group_management_rename_deactivate_preserves_members_and_reactivate(self):
        member=Membro.objects.create(igreja=self.igreja,nome='Membro vinculado',grupo=self.jovens)
        response=self.client.post(reverse('membro_grupos'),{'nome':' Universitários ','ativo':'on'})
        self.assertEqual(response.status_code,302)
        self.assertTrue(GrupoMembro.objects.filter(igreja=self.igreja,nome='Universitários').exists())
        response=self.client.post(reverse('membro_grupo_editar',args=[self.jovens.pk]),{'nome':'Juventude'})
        self.assertEqual(response.status_code,302)
        member.refresh_from_db();self.jovens.refresh_from_db()
        self.assertFalse(self.jovens.ativo);self.assertEqual(member.grupo.nome,'Juventude')
        self.assertNotIn(self.jovens,MembroForm(igreja=self.igreja).fields['grupo'].queryset)
        self.assertIn(self.jovens,MembroForm(instance=member,igreja=self.igreja).fields['grupo'].queryset)
        self.assertContains(self.client.get(reverse('membro_list'),{'grupo':self.jovens.pk}),member.nome)
        self.assertEqual(self.client.post(reverse('membro_grupo_editar',args=[self.jovens.pk]),{'nome':'Juventude','ativo':'on'}).status_code,302)
        self.assertIn(GrupoMembro.objects.get(pk=self.jovens.pk),MembroForm(igreja=self.igreja).fields['grupo'].queryset)

    def test_duplicate_names_rejected_with_case_and_whitespace(self):
        response=self.client.post(reverse('membro_grupos'),{'nome':' jovens ','ativo':'on'})
        self.assertEqual(response.status_code,200)
        self.assertContains(response,'Já existe um grupo')
        self.assertEqual(GrupoMembro.objects.filter(igreja=self.igreja,nome__iexact='Jovens').count(),1)

    def test_cross_tenant_group_assignments_and_edits_rejected(self):
        other=GrupoMembro.objects.create(igreja=self.outra,nome='Outro grupo privado')
        self.assertNotContains(self.client.get(reverse('membro_grupos')),other.nome)
        self.assertEqual(self.client.get(reverse('membro_grupo_editar',args=[other.pk])).status_code,404)
        self.assertEqual(self.client.post(reverse('membro_grupo_editar',args=[other.pk]),{'nome':'Alterado','ativo':'on'}).status_code,404)
        response=self.client.post(reverse('membro_create'),{'nome':'Tentativa','status':'MEMBRO','grupo':other.pk})
        self.assertEqual(response.status_code,200);self.assertIn('grupo',response.context['form'].errors)
        self.assertFalse(Membro.objects.filter(nome='Tentativa').exists())
        bad=Membro(igreja=self.igreja,nome='Incorreto',grupo=other)
        with self.assertRaises(ValidationError):bad.full_clean()
        self.assertEqual(self.client.get(reverse('membro_list'),{'grupo':other.pk}).context['total_membros'],0)

    def test_read_only_and_no_member_permission_users_cannot_change_groups(self):
        self.usuario.user_permissions.remove(*Permission.objects.filter(content_type__app_label='membros',codename__in=['add_membro','change_membro']))
        self.assertEqual(self.client.get(reverse('membro_grupos')).status_code,200)
        self.assertEqual(self.client.post(reverse('membro_grupos'),{'nome':'Não permitido','ativo':'on'}).status_code,403)
        self.usuario.user_permissions.clear()
        self.assertEqual(self.client.get(reverse('membro_grupos')).status_code,403)

    def test_invalid_group_filter_is_safe(self):
        for value in ['abc','-1','9'*100]:
            response=self.client.get(reverse('membro_list'),{'grupo':value})
            self.assertEqual(response.status_code,200)
            self.assertEqual(response.context['total_membros'],0)
