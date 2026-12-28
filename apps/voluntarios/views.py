from functools import wraps

from django.contrib import messages
from django.contrib.auth.decorators import login_required, permission_required
from django.core.paginator import Paginator
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_http_methods, require_safe

from apps.mobile.views import get_igreja_selecionada
from .excel import exportar_xlsx
from .forms import FiltrosVoluntariosForm, RegistroVoluntarioForm
from .models import RegistroVoluntario


def acesso_igreja(permission):
    """Use the existing authenticated tenant resolver; never accept a client tenant."""
    def decorator(view):
        @login_required
        @permission_required(f'voluntarios.{permission}_registrovoluntario', raise_exception=True)
        @wraps(view)
        def wrapped(request, *args, **kwargs):
            igreja = get_igreja_selecionada(request)
            if igreja is None:
                return redirect('dashboard')
            return view(request, igreja, *args, **kwargs)
        return wrapped
    return decorator


def queryset_igreja(igreja):
    return RegistroVoluntario.objects.filter(igreja=igreja)


def parametros_retorno(request):
    # Keep only local filter values; never accept an arbitrary redirect URL.
    params = request.GET.copy()
    for key in list(params):
        if key not in (*FiltrosVoluntariosForm.base_fields, 'page'):
            del params[key]
    return params.urlencode()


def destino_retorno(request):
    if request.user.has_perm('voluntarios.view_registrovoluntario'):
        return 'voluntario_list'
    if request.user.has_perm('voluntarios.add_registrovoluntario'):
        return 'voluntario_create'
    return 'dashboard'


def voltar(request):
    query = parametros_retorno(request)
    return redirect(reverse(destino_retorno(request)) + ('?' + query if query else ''))


@acesso_igreja('view')
@require_safe
def listar(request, igreja):
    form = FiltrosVoluntariosForm(request.GET)
    registros = form.filtrar(queryset_igreja(igreja))
    page = Paginator(registros, 25).get_page(request.GET.get('page'))
    return render(request, 'voluntarios/list.html', {
        'igreja': igreja, 'filtros': form, 'page_obj': page,
        'query': parametros_retorno(request), 'total': page.paginator.count,
    })


def salvar(request, igreja, registro=None):
    form = RegistroVoluntarioForm(request.POST if request.method == 'POST' else None, instance=registro)
    if request.method == 'POST' and form.is_valid():
        objeto = form.save(commit=False)
        objeto.igreja = igreja
        objeto.save()
        messages.success(request, 'Registro de voluntário salvo com sucesso.')
        return voltar(request)
    return render(request, 'voluntarios/form.html', {
        'igreja': igreja, 'form': form, 'query': parametros_retorno(request), 'retorno_nome': destino_retorno(request),
        'titulo': 'Editar voluntário' if registro else 'Novo voluntário',
    })


@acesso_igreja('add')
@require_http_methods(['GET', 'POST'])
def criar(request, igreja):
    return salvar(request, igreja)


@acesso_igreja('change')
@require_http_methods(['GET', 'POST'])
def editar(request, igreja, pk):
    registro = get_object_or_404(queryset_igreja(igreja), pk=pk)
    return salvar(request, igreja, registro)


@acesso_igreja('delete')
@require_http_methods(['GET', 'POST'])
def excluir(request, igreja, pk):
    registro = get_object_or_404(queryset_igreja(igreja), pk=pk)
    if request.method == 'POST':
        registro.delete()
        messages.success(request, 'Registro de voluntário excluído.')
        return voltar(request)
    return render(request, 'voluntarios/confirm_delete.html', {
        'igreja': igreja, 'registro': registro, 'query': parametros_retorno(request), 'retorno_nome': destino_retorno(request),
    })


@acesso_igreja('view')
@require_safe
def exportar(request, igreja):
    form = FiltrosVoluntariosForm(request.GET)
    if not form.is_valid():
        messages.error(request, 'Corrija os filtros antes de exportar.')
        return voltar(request)
    registros = form.filtrar(queryset_igreja(igreja))
    if not registros.exists():
        messages.info(request, 'Nenhum registro encontrado para exportação.')
        return voltar(request)
    # Never paginate exports. The same form applies tenant-scoped filters to both views.
    response = HttpResponse(exportar_xlsx(registros.iterator()), content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
    inicio = form.cleaned_data.get('data_inicio') or registros.first().data
    fim = form.cleaned_data.get('data_fim') or registros.last().data
    response['Content-Disposition'] = f'attachment; filename="voluntarios_{inicio:%Y-%m-%d}_a_{fim:%Y-%m-%d}.xlsx"'
    response['Cache-Control'] = 'private, no-store'
    return response
