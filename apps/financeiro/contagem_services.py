from decimal import Decimal
from uuid import uuid4,UUID
import unicodedata
from django.core import signing
from django.core.exceptions import ValidationError,PermissionDenied
from django.db import transaction
from django.utils import timezone
from apps.igrejas.models import Igreja
from apps.accounts.models import UsuarioIgreja
from .models import CategoriaFinanceira,LancamentoFinanceiro,FechamentoFinanceiroMensal,ContagemArrecadacao
from .contagem_models import CEDULAS

SALT='financeiro.contagem.operacao.v1'


def nova_operacao(igreja,user):
    return signing.dumps({'token':str(uuid4()),'igreja':igreja.pk,'usuario':user.pk},salt=SALT)


def validar_operacao(operacao,igreja,user):
    try:
        valor=signing.loads(operacao,salt=SALT,max_age=86400)
        if valor['igreja']!=igreja.pk or valor['usuario']!=user.pk:raise ValueError
        return UUID(valor['token'])
    except (signing.BadSignature,KeyError,ValueError,TypeError):
        raise ValidationError('Esta operação expirou ou não pertence à igreja e ao usuário atuais. Inicie uma nova contagem.')


def autorizar(igreja,user,permissao):
    if not user.is_authenticated or not user.has_perm('financeiro.'+permissao):raise PermissionDenied
    if not igreja.plano_completo_ativo or not UsuarioIgreja.objects.filter(igreja=igreja,usuario=user,ativo=True,igreja__ativa=True).exists():raise PermissionDenied


def normalizar(texto):
    return ''.join(c for c in unicodedata.normalize('NFKD',texto.strip().casefold()) if not unicodedata.combining(c))


def categoria_dizimo(igreja):
    categorias=[c for c in CategoriaFinanceira.objects.filter(igreja=igreja,tipo='ENTRADA',ativa=True) if normalizar(c.nome) in ('dizimo','dizimos')]
    if len(categorias)!=1:
        raise ValidationError('Configuração financeira: mantenha uma única categoria de entrada ativa chamada Dízimo ou Dízimos nesta igreja antes de salvar a contagem.')
    if LancamentoFinanceiro.FORMA_DINHEIRO not in dict(LancamentoFinanceiro.FORMA_PAGAMENTO_CHOICES):
        raise ValidationError('Configuração financeira: a forma de pagamento Dinheiro não está disponível.')
    return categorias[0]


def validar_mes_aberto(igreja,data):
    if FechamentoFinanceiroMensal.objects.filter(igreja=igreja,competencia=data.replace(day=1),status='FECHADO').exists():
        raise ValidationError('Esta competência está fechada. Reabra o mês antes de registrar ou estornar a contagem.')


@transaction.atomic
def registrar(igreja,user,dados):
    autorizar(igreja,user,'add_lancamentofinanceiro')
    chave=validar_operacao(dados['operacao'],igreja,user)
    Igreja.objects.select_for_update().get(pk=igreja.pk)
    anterior=ContagemArrecadacao.objects.filter(igreja=igreja,chave_idempotencia=chave).first()
    if anterior:
        if anterior.responsavel_id!=user.pk:raise PermissionDenied
        if any(getattr(anterior,campo)!=dados[campo] for campo in ['data_arrecadacao','conferido_por','observacoes',*[f'quantidade_{v}' for v in CEDULAS]]):
            raise ValidationError('Esta operação já foi registrada com outros dados. Inicie uma nova contagem.')
        return anterior,False
    quantidades={f'quantidade_{v}':dados[f'quantidade_{v}'] for v in CEDULAS}
    if any(type(q) is not int or q<0 or q>2147483647 for q in quantidades.values()):raise ValidationError('Quantidades inválidas.')
    total=sum(Decimal(v)*quantidades[f'quantidade_{v}'] for v in CEDULAS).quantize(Decimal('.01'))
    if not 0<total<=Decimal('9999999999.99') or not dados['conferido_por'].strip():raise ValidationError('Informe conferentes e uma contagem válida.')
    validar_mes_aberto(igreja,dados['data_arrecadacao'])
    categoria=categoria_dizimo(igreja)
    entrada=LancamentoFinanceiro.objects.create(igreja=igreja,tipo='ENTRADA',categoria=categoria,descricao='Arrecadação de dízimos e ofertas',valor=total,data=dados['data_arrecadacao'],forma_pagamento='DINHEIRO')
    contagem=ContagemArrecadacao.objects.create(igreja=igreja,data_arrecadacao=dados['data_arrecadacao'],conferido_por=dados['conferido_por'],observacoes=dados.get('observacoes',''),valor_total=total,**quantidades,chave_idempotencia=chave,responsavel=user,responsavel_nome=user.get_full_name() or user.get_username(),lancamento_financeiro=entrada,numero_lancamento=entrada.pk,dados_lancamento={'id':entrada.pk,'tipo':entrada.tipo,'categoria_id':categoria.pk,'categoria':categoria.nome,'descricao':entrada.descricao,'valor':str(total),'data':entrada.data.isoformat(),'forma_pagamento':'DINHEIRO','responsavel_id':user.pk})
    # Reference is part of the immutable financial record from its first commit.
    entrada.observacao=f'Origem: contagem de cédulas / Contagem #{contagem.pk}. Responsável: {contagem.responsavel_nome}.'
    LancamentoFinanceiro.objects.filter(pk=entrada.pk).update(observacao=entrada.observacao)
    contagem.dados_lancamento['observacao']=entrada.observacao
    ContagemArrecadacao.objects.filter(pk=contagem.pk).update(dados_lancamento=contagem.dados_lancamento)
    return contagem,True


@transaction.atomic
def estornar(igreja,user,pk,motivo):
    autorizar(igreja,user,'delete_lancamentofinanceiro')
    Igreja.objects.select_for_update().get(pk=igreja.pk)
    contagem=ContagemArrecadacao.objects.select_for_update().get(pk=pk,igreja=igreja)
    if contagem.status=='CANCELADA':return contagem,False
    motivo=motivo.strip()
    if not motivo or len(motivo)>2000:raise ValidationError('Informe um motivo válido para o cancelamento.')
    validar_mes_aberto(igreja,contagem.data_arrecadacao)
    entrada=LancamentoFinanceiro.objects.select_for_update().get(pk=contagem.lancamento_financeiro_id,igreja=igreja)
    # The existing finance module reverses by removing an entry in an open month.
    # Preserve its original ID and complete financial snapshot in the immutable count.
    ContagemArrecadacao.objects.filter(pk=contagem.pk).update(status='CANCELADA',cancelado_em=timezone.now(),cancelado_por=user,motivo_cancelamento=motivo,lancamento_financeiro=None,updated_at=timezone.now())
    entrada.delete()
    contagem.refresh_from_db()
    return contagem,True
