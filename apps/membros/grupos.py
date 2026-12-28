from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db import IntegrityError, transaction
from django.db.models import Count
from django.shortcuts import get_object_or_404, redirect, render
from .models import GrupoMembro
from .forms import GrupoMembroForm
from .views import get_igreja_selecionada


@login_required
def grupos_view(request, pk=None):
    pode_editar = request.user.has_perm('membros.add_membro') or request.user.has_perm('membros.change_membro')
    if not pode_editar and not request.user.has_perm('membros.view_membro'):
        raise PermissionDenied
    igreja = get_igreja_selecionada(request)
    if igreja is None:
        return redirect('dashboard')
    grupo = get_object_or_404(GrupoMembro, pk=pk, igreja=igreja) if pk else None
    if (pk or request.method == 'POST') and not pode_editar:
        raise PermissionDenied
    form = GrupoMembroForm(request.POST if request.method == 'POST' else None, instance=grupo, igreja=igreja)
    if request.method == 'POST' and form.is_valid():
        try:
            with transaction.atomic():
                form.save()
        except IntegrityError:
            form.add_error('nome', 'Já existe um grupo com este nome nesta igreja.')
        else:
            return redirect('membro_grupos')
    grupos = GrupoMembro.objects.filter(igreja=igreja).annotate(total_membros=Count('membros'))
    return render(request, 'membros/grupos.html', {'igreja': igreja, 'grupos': grupos, 'form': form, 'grupo': grupo, 'pode_editar': pode_editar})
