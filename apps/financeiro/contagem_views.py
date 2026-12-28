from functools import wraps
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.core.exceptions import PermissionDenied,ValidationError
from django.core.paginator import Paginator
from django.db.models import Q
from django.http import HttpResponse
from django.shortcuts import render,redirect,get_object_or_404
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods
from .views import get_igreja_selecionada
from .models import ContagemArrecadacao
from .contagem_models import CEDULAS
from .contagem_forms import ContagemForm,CancelamentoForm,HistoricoForm
from . import contagem_services as service


def protegido(*permissoes):
    def decorate(view):
        @login_required
        @never_cache
        @wraps(view)
        def wrapper(request,*args,**kwargs):
            igreja=get_igreja_selecionada(request)
            if igreja is None:return redirect('dashboard')
            if not igreja.plano_completo_ativo:return render(request,'financeiro/plano_bloqueado.html',{'igreja':igreja})
            if not any(request.user.has_perm('financeiro.'+p) for p in permissoes):raise PermissionDenied
            request.igreja_contagem=igreja
            return view(request,*args,**kwargs)
        return wrapper
    return decorate


def obter(request,pk):
    return get_object_or_404(ContagemArrecadacao.objects.select_related('igreja','responsavel','cancelado_por','lancamento_financeiro'),pk=pk,igreja=request.igreja_contagem)


@protegido('add_lancamentofinanceiro')
@require_http_methods(['GET','POST'])
def nova(request):
    igreja=request.igreja_contagem
    form=ContagemForm(request.POST if request.method=='POST' else None,initial={'operacao':service.nova_operacao(igreja,request.user)})
    if request.method=='POST' and form.is_valid():
        if request.POST.get('acao')=='editar':
            return render(request,'financeiro/contagem_form.html',{'igreja':igreja,'form':form})
        try:
            service.validar_operacao(form.cleaned_data['operacao'],igreja,request.user)
            if request.POST.get('acao')=='confirmar':
                if request.POST.get('confirmar_contagem')!='on':raise ValidationError('Marque a confirmação antes de salvar.')
                registro,criado=service.registrar(igreja,request.user,form.cleaned_data)
                messages.success(request,'Contagem confirmada e entrada financeira registrada.' if criado else 'Esta contagem já foi registrada. Nenhuma entrada foi duplicada.')
                return redirect('financeiro_contagem_detail',pk=registro.pk)
            if request.POST.get('acao')!='conferir':raise ValidationError('Ação inválida.')
            service.validar_mes_aberto(igreja,form.cleaned_data['data_arrecadacao'])
            service.categoria_dizimo(igreja)
        except ValidationError as exc:
            form.add_error(None,exc)
        else:
            dados=form.cleaned_data
            valores=[(nome,valor.isoformat() if hasattr(valor,'isoformat') else valor) for nome,valor in dados.items() if nome!='valor_total']
            linhas=[{'valor':v,'quantidade':dados[f'quantidade_{v}'],'subtotal':v*dados[f'quantidade_{v}']} for v in CEDULAS]
            return render(request,'financeiro/contagem_confirmar.html',{'igreja':igreja,'dados':dados,'valores':valores,'linhas':linhas,'total_cedulas':sum(dados[f'quantidade_{v}'] for v in CEDULAS)})
    return render(request,'financeiro/contagem_form.html',{'igreja':igreja,'form':form})


@protegido('view_lancamentofinanceiro')
@require_http_methods(['GET'])
def historico(request):
    igreja=request.igreja_contagem
    form=HistoricoForm(request.GET)
    registros=ContagemArrecadacao.objects.filter(igreja=igreja).select_related('responsavel')
    if form.is_valid():
        dados=form.cleaned_data
        if dados.get('inicio'):registros=registros.filter(data_arrecadacao__gte=dados['inicio'])
        if dados.get('fim'):registros=registros.filter(data_arrecadacao__lte=dados['fim'])
        if dados.get('status'):registros=registros.filter(status=dados['status'])
        if dados.get('busca'):registros=registros.filter(Q(conferido_por__icontains=dados['busca'])|Q(responsavel_nome__icontains=dados['busca'])|Q(responsavel__username__icontains=dados['busca']))
    else:registros=registros.none()
    pagina=Paginator(registros,25).get_page(request.GET.get('page'))
    query=request.GET.copy();query.pop('page',None)
    return render(request,'financeiro/contagem_historico.html',{'igreja':igreja,'form':form,'pagina':pagina,'filtros_query':query.urlencode()})


@protegido('view_lancamentofinanceiro','add_lancamentofinanceiro','delete_lancamentofinanceiro')
@require_http_methods(['GET'])
def detalhe(request,pk):
    registro=obter(request,pk)
    return render(request,'financeiro/contagem_detalhe.html',{'igreja':request.igreja_contagem,'registro':registro})


@protegido('view_lancamentofinanceiro','add_lancamentofinanceiro','delete_lancamentofinanceiro')
@require_http_methods(['GET'])
def comprovante(request,pk):
    registro=obter(request,pk)
    try:
        from .contagem_png import gerar_comprovante
        imagem=gerar_comprovante(registro)
    except Exception:
        import logging
        logging.getLogger(__name__).exception('Falha ao gerar comprovante de contagem %s',registro.pk)
        return render(request,'financeiro/contagem_png_erro.html',{'igreja':request.igreja_contagem,'registro':registro},status=503)
    response=HttpResponse(imagem,content_type='image/png')
    tipo='attachment' if request.GET.get('download')=='1' else 'inline'
    response['Content-Disposition']=f'{tipo}; filename="comprovante-arrecadacao-{registro.pk}.png"'
    response['Cache-Control']='private, no-store, max-age=0'
    response['X-Content-Type-Options']='nosniff'
    return response


@protegido('delete_lancamentofinanceiro')
@require_http_methods(['GET','POST'])
def cancelar(request,pk):
    registro=obter(request,pk)
    if registro.status=='CANCELADA':
        messages.info(request,'Esta contagem já está cancelada. Nenhum novo estorno foi feito.')
        return redirect('financeiro_contagem_detail',pk=pk)
    form=CancelamentoForm(request.POST if request.method=='POST' else None)
    if request.method=='POST' and form.is_valid():
        try:service.estornar(request.igreja_contagem,request.user,pk,form.cleaned_data['motivo'])
        except ValidationError as exc:form.add_error(None,exc)
        else:
            messages.success(request,'Contagem cancelada. A entrada foi retirada do financeiro, mantendo os dados originais no histórico da contagem.')
            return redirect('financeiro_contagem_detail',pk=pk)
    return render(request,'financeiro/contagem_cancelar.html',{'igreja':request.igreja_contagem,'registro':registro,'form':form})
