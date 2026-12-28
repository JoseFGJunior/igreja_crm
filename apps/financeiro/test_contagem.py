from datetime import date
from decimal import Decimal
from io import BytesIO
from unittest.mock import patch
from concurrent.futures import ThreadPoolExecutor
from django.test import TestCase,TransactionTestCase,Client
from django.contrib.auth.models import Permission
from django.core.exceptions import ValidationError
from django.db import connections
from django.db.models.deletion import ProtectedError
from django.urls import reverse
from PIL import Image
from apps.accounts.models import Usuario,UsuarioIgreja
from apps.igrejas.models import Igreja
from .models import ContagemArrecadacao,LancamentoFinanceiro,CategoriaFinanceira,FechamentoFinanceiroMensal
from .contagem_forms import ContagemForm
from .contagem_services import nova_operacao,registrar,estornar


class BaseContagem:
    def setup_contagem(self):
        self.igreja=Igreja.objects.create(nome='Igreja das contagens',slug='contagem-teste',plano='COMPLETO')
        self.outra=Igreja.objects.create(nome='Outra igreja',slug='contagem-outra',plano='COMPLETO')
        self.usuario=Usuario.objects.create_user(username='tesoureiro-contagem',is_superuser=True)
        UsuarioIgreja.objects.create(usuario=self.usuario,igreja=self.igreja)
        self.categoria=CategoriaFinanceira.objects.create(igreja=self.igreja,nome='DIZIMOS',tipo='ENTRADA')
        self.client.force_login(self.usuario)
        session=self.client.session;session['igreja_id']=self.igreja.pk;session.save()

    def payload(self,**overrides):
        payload=dict(operacao=nova_operacao(self.igreja,self.usuario),data_arrecadacao='2026-10-01',conferido_por='João, Fernando e José',observacoes='Culto de domingo',**{f'quantidade_{v}':q for v,q in zip((2,5,10,20,50,100,200),(10,15,20,18,12,8,2))})
        payload.update(overrides);return payload

    def dados(self,payload=None):
        form=ContagemForm(payload or self.payload());self.assertTrue(form.is_valid(),form.errors);return form.cleaned_data

    def contar(self,payload=None):return registrar(self.igreja,self.usuario,self.dados(payload))[0]


class ContagemTests(BaseContagem,TestCase):
    def setUp(self):self.setup_contagem()

    def test_example_85_notes_2455_and_financial_mapping(self):
        count=self.contar()
        self.assertEqual((count.total_cedulas,count.valor_total),(85,Decimal('2455.00')))
        entry=count.lancamento_financeiro
        self.assertEqual((entry.igreja_id,entry.tipo,entry.categoria_id,entry.forma_pagamento,entry.valor,entry.data),(self.igreja.pk,'ENTRADA',self.categoria.pk,'DINHEIRO',Decimal('2455.00'),date(2026,10,1)))
        self.assertEqual(entry.descricao,'Arrecadação de dízimos e ofertas')
        self.assertIn(str(count.pk),entry.observacao)
        self.assertEqual(count.responsavel_id,self.usuario.pk)

    def test_rejects_negative_fractional_zero_missing_names_and_overflow(self):
        for overrides in [{'quantidade_2':'-1'},{'quantidade_2':'1.5'},{'quantidade_2':'1e2'},{'conferido_por':'   '},{'quantidade_200':'2147483648'},{f'quantidade_{v}':0 for v in (2,5,10,20,50,100,200)},{f'quantidade_{v}':2147483647 for v in (2,5,10,20,50,100,200)}]:
            self.assertFalse(ContagemForm(self.payload(**overrides)).is_valid())

    def test_preview_confirmation_and_server_total_ignore_browser_value(self):
        payload=self.payload(valor_total='0.01')
        response=self.client.post(reverse('financeiro_contagem_create'),{**payload,'acao':'conferir'})
        self.assertContains(response,'Confirmar e salvar');self.assertFalse(ContagemArrecadacao.objects.exists())
        response=self.client.post(reverse('financeiro_contagem_create'),{**payload,'acao':'confirmar'})
        self.assertEqual(response.status_code,200);self.assertFalse(ContagemArrecadacao.objects.exists())
        response=self.client.post(reverse('financeiro_contagem_create'),{**payload,'acao':'confirmar','confirmar_contagem':'on'})
        self.assertEqual(response.status_code,302);self.assertEqual(ContagemArrecadacao.objects.get().valor_total,Decimal('2455.00'))

    def test_idempotent_replay_and_distinct_same_day_counts(self):
        dados=self.dados();one,created=registrar(self.igreja,self.usuario,dados)
        two,created=registrar(self.igreja,self.usuario,dados)
        self.assertEqual(one.pk,two.pk);self.assertFalse(created)
        self.contar();self.assertEqual(LancamentoFinanceiro.objects.count(),2)
        dados['quantidade_2']=20
        with self.assertRaises(ValidationError):registrar(self.igreja,self.usuario,dados)

    def test_transaction_rolls_back_finance_if_count_fails(self):
        with patch.object(ContagemArrecadacao.objects,'create',side_effect=RuntimeError('forced')):
            with self.assertRaises(RuntimeError):self.contar()
        self.assertEqual(LancamentoFinanceiro.objects.count(),0);self.assertEqual(ContagemArrecadacao.objects.count(),0)

    def test_finance_failure_and_missing_configuration_do_not_create_partial_counts(self):
        with patch.object(LancamentoFinanceiro.objects,'create',side_effect=RuntimeError('forced')):
            with self.assertRaises(RuntimeError):self.contar()
        self.assertFalse(ContagemArrecadacao.objects.exists())
        self.categoria.ativa=False;self.categoria.save()
        with self.assertRaises(ValidationError):self.contar()
        self.assertFalse(LancamentoFinanceiro.objects.exists())

    def test_closed_month_blocks_creation_and_cancel(self):
        count=self.contar()
        FechamentoFinanceiroMensal.objects.create(igreja=self.igreja,competencia=date(2026,10,1),saldo_inicial=0,origem_saldo_inicial='IMPLANTACAO',status='FECHADO')
        with self.assertRaises(ValidationError):self.contar()
        with self.assertRaises(ValidationError):estornar(self.igreja,self.usuario,count.pk,'Erro na contagem')
        self.assertEqual(LancamentoFinanceiro.objects.count(),1)

    def test_cancel_once_preserves_audit_removes_entry_and_marks_png(self):
        count=self.contar();number=count.numero_lancamento
        canceled,changed=estornar(self.igreja,self.usuario,count.pk,'Erro de conferência')
        self.assertTrue(changed);self.assertEqual(canceled.status,'CANCELADA');self.assertIsNone(canceled.lancamento_financeiro_id)
        self.assertEqual((canceled.valor_total,canceled.numero_lancamento,canceled.cancelado_por_id,canceled.motivo_cancelamento),(Decimal('2455.00'),number,self.usuario.pk,'Erro de conferência'))
        self.assertEqual(canceled.dados_lancamento['valor'],'2455.00');self.assertFalse(LancamentoFinanceiro.objects.exists())
        _,changed=estornar(self.igreja,self.usuario,count.pk,'Outro motivo');self.assertFalse(changed)
        png=self.client.get(reverse('financeiro_contagem_png',args=[count.pk]))
        image=Image.open(BytesIO(png.content));pixel=image.getpixel((10,50));self.assertGreater(pixel[0],pixel[1]+50)

    def test_count_and_linked_entry_immutable_regular_routes_redirect(self):
        count=self.contar();entry=count.lancamento_financeiro
        with self.assertRaises(ValidationError):count.save()
        with self.assertRaises(ValidationError):count.delete()
        with self.assertRaises(ValidationError):entry.save()
        with self.assertRaises(ProtectedError):entry.delete()
        for route in ('financeiro_entrada_update','financeiro_entrada_delete'):
            self.assertRedirects(self.client.post(reverse(route,args=[entry.pk]),{}),reverse('financeiro_contagem_detail',args=[count.pk]))
        self.assertEqual(LancamentoFinanceiro.objects.count(),1)

    def test_png_failure_retains_count_and_retry_never_duplicates(self):
        count=self.contar()
        with self.assertLogs('apps.financeiro.contagem_views',level='ERROR'), patch('apps.financeiro.contagem_png.gerar_comprovante',side_effect=RuntimeError('forced')):
            self.assertEqual(self.client.get(reverse('financeiro_contagem_png',args=[count.pk])).status_code,503)
        self.assertEqual(ContagemArrecadacao.objects.count(),1);self.assertEqual(LancamentoFinanceiro.objects.count(),1)
        for _ in range(2):
            response=self.client.get(reverse('financeiro_contagem_png',args=[count.pk]));self.assertEqual(response['Content-Type'],'image/png')
            image=Image.open(BytesIO(response.content));self.assertEqual(image.width,1080);self.assertGreaterEqual(image.height,1080)
        self.assertEqual(LancamentoFinanceiro.objects.count(),1)

    def test_long_names_receipt_wrapping_preserves_all_text(self):
        from .contagem_png import quebrar,fonte,gerar_comprovante
        nomes=('João Maria de Albuquerque e José da Conceição '*20)[:500]
        self.assertEqual(' '.join(quebrar(nomes,fonte(31),860)),' '.join(nomes.split()))
        count=self.contar(self.payload(conferido_por=nomes))
        image=Image.open(BytesIO(gerar_comprovante(count)));self.assertGreater(image.height,1080)

    def test_tenant_access_token_and_history_filters(self):
        count=self.contar()
        session=self.client.session;session['igreja_id']=self.outra.pk;session.save()
        UsuarioIgreja.objects.create(usuario=self.usuario,igreja=self.outra)
        for route in ('financeiro_contagem_detail','financeiro_contagem_png','financeiro_contagem_cancel'):
            self.assertEqual(self.client.get(reverse(route,args=[count.pk])).status_code,404)
        self.assertNotContains(self.client.get(reverse('financeiro_contagem_list')),count.conferido_por)
        response=self.client.post(reverse('financeiro_contagem_create'),{**self.payload(),'acao':'confirmar','confirmar_contagem':'on'})
        self.assertEqual(response.status_code,200);self.assertEqual(ContagemArrecadacao.objects.count(),1)
        session=self.client.session;session['igreja_id']=self.igreja.pk;session.save()
        self.assertContains(self.client.get(reverse('financeiro_contagem_list'),{'inicio':'2026-10-01','fim':'2026-10-01','busca':'Fernando','status':'CONFIRMADA'}),count.conferido_por)
        self.assertNotContains(self.client.get(reverse('financeiro_contagem_list'),{'status':'CANCELADA'}),count.conferido_por)

    def test_auth_permissions_post_only_and_csrf(self):
        count=self.contar();self.client.logout()
        self.assertEqual(self.client.get(reverse('financeiro_contagem_png',args=[count.pk])).status_code,302)
        user=Usuario.objects.create_user(username='sem-permissao-contagem');UsuarioIgreja.objects.create(usuario=user,igreja=self.igreja)
        self.client.force_login(user);session=self.client.session;session['igreja_id']=self.igreja.pk;session.save()
        self.assertEqual(self.client.get(reverse('financeiro_contagem_create')).status_code,403)
        user.user_permissions.add(Permission.objects.get(content_type__app_label='financeiro',codename='view_lancamentofinanceiro'))
        self.assertEqual(self.client.post(reverse('financeiro_contagem_cancel',args=[count.pk]),{'motivo':'x','confirmar':'on'}).status_code,403)
        self.assertEqual(self.client.post(reverse('financeiro_contagem_detail',args=[count.pk]),{}).status_code,405)
        csrf=Client(enforce_csrf_checks=True);csrf.force_login(self.usuario);session=csrf.session;session['igreja_id']=self.igreja.pk;session.save()
        self.assertEqual(csrf.post(reverse('financeiro_contagem_create'),self.payload()).status_code,403)


class ConcorrenciaContagemTests(BaseContagem,TransactionTestCase):
    def setUp(self):self.setup_contagem()

    def test_concurrent_duplicate_submissions_create_single_entry(self):
        dados=self.dados();igreja_id=self.igreja.pk;user_id=self.usuario.pk
        def salvar(_):
            try:
                igreja=Igreja.objects.get(pk=igreja_id);user=Usuario.objects.get(pk=user_id)
                return registrar(igreja,user,dados)[0].pk
            finally:connections.close_all()
        with ThreadPoolExecutor(max_workers=2) as pool:ids=list(pool.map(salvar,range(2)))
        self.assertEqual(ids[0],ids[1]);self.assertEqual(ContagemArrecadacao.objects.count(),1);self.assertEqual(LancamentoFinanceiro.objects.count(),1)
