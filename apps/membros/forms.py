from django import forms
from django.contrib.auth import get_user_model

from apps.membros.models import MensagemWhatsAppVisitante, Membro, GrupoMembro
from django.db.models import Q
from apps.mobile.models import PedidoOracao
from apps.membros.services import normalizar_whatsapp
from apps.accounts.models import UsuarioIgreja


class MembroForm(forms.ModelForm):

    tipo_cuidado_especial = forms.MultipleChoiceField(
        choices=Membro.TIPO_CUIDADO_CHOICES,
        required=False,
        widget=forms.CheckboxSelectMultiple(
            attrs={'class': 'form-check-input'}
        )
    )

    class Meta:
        model = Membro
        fields = (
            'nome',
            'foto',
            'autoriza_exibir_aniversario_site',
            'email',
            'telefone',
            'data_nascimento',
            'endereco',
            'bairro',
            'cidade',
            'status',
            'cargo',
            'grupo',
            'batizado',
            'data_conversao',
            'data_batismo',
            'necessita_cuidado_especial',
            'tipo_cuidado_especial',
            'prioridade_cuidado',
            'responsavel_cuidado',
            'observacao_cuidado_especial',
        )
        widgets = {
            'nome': forms.TextInput(attrs={'class': 'form-control'}),
            'foto': forms.ClearableFileInput(attrs={
                'class': 'form-control',
                'accept': 'image/jpeg,image/png,image/webp',
            }),
            'autoriza_exibir_aniversario_site': forms.CheckboxInput(
                attrs={'class': 'form-check-input'}
            ),
            'email': forms.EmailInput(attrs={'class': 'form-control'}),
            'telefone': forms.TextInput(attrs={'class': 'form-control'}),
            'data_nascimento': forms.DateInput(
                format='%Y-%m-%d',
                attrs={
                    'class': 'form-control',
                    'type': 'date',
                }
            ),
            'endereco': forms.TextInput(attrs={'class': 'form-control'}),
            'bairro': forms.TextInput(attrs={'class': 'form-control'}),
            'cidade': forms.TextInput(attrs={'class': 'form-control'}),
            'status': forms.Select(attrs={'class': 'form-select'}),
            'grupo': forms.Select(attrs={'class': 'form-select'}),
            'cargo': forms.TextInput(attrs={'class': 'form-control'}),
            'batizado': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
            'data_conversao': forms.DateInput(format='%Y-%m-%d', attrs={'class': 'form-control', 'type': 'date'}),
            'data_batismo': forms.DateInput(
                format='%Y-%m-%d',
                attrs={
                    'class': 'form-control',
                    'type': 'date',
                }
            ),
            'necessita_cuidado_especial': forms.CheckboxInput(
                attrs={'class': 'form-check-input'}
            ),
            'prioridade_cuidado': forms.Select(attrs={'class': 'form-select'}),
            'responsavel_cuidado': forms.TextInput(attrs={'class': 'form-control'}),
            'observacao_cuidado_especial': forms.Textarea(
                attrs={
                    'class': 'form-control',
                    'rows': 4,
                }
            ),
        }

    def __init__(self, *args, igreja=None, **kwargs):
        super().__init__(*args, **kwargs)
        igreja_id = igreja.pk if igreja else self.instance.igreja_id
        grupos = GrupoMembro.objects.filter(igreja_id=igreja_id) if igreja_id else GrupoMembro.objects.none()
        self.fields['grupo'].queryset = grupos.filter(Q(ativo=True) | Q(pk=self.instance.grupo_id))
        self.fields['grupo'].empty_label = 'Não informado'

        if self.instance and self.instance.tipo_cuidado_especial:
            self.initial['tipo_cuidado_especial'] = [
                tipo.strip()
                for tipo in self.instance.tipo_cuidado_especial.split(',')
                if tipo.strip()
            ]

        self.fields['prioridade_cuidado'].required = False

    def clean_tipo_cuidado_especial(self):
        tipos = self.cleaned_data.get('tipo_cuidado_especial') or []

        return ','.join(tipos)


class IdentificacaoMembroForm(forms.ModelForm):
    class Meta:
        model = Membro
        fields = (
            'nome', 'telefone', 'status', 'foto',
            'autoriza_exibir_aniversario_site',
        )
        widgets = {
            'nome': forms.TextInput(attrs={
                'class': 'form-control form-control-lg',
                'placeholder': 'Nome completo',
                'autocomplete': 'name',
            }),
            'telefone': forms.TextInput(attrs={
                'class': 'form-control form-control-lg',
                'placeholder': '(00) 00000-0000',
                'autocomplete': 'tel',
            }),
            'status': forms.Select(attrs={'class': 'form-select form-select-lg'}),
            'foto': forms.ClearableFileInput(attrs={
                'class': 'form-control',
                'accept': 'image/*',
            }),
            'autoriza_exibir_aniversario_site': forms.CheckboxInput(
                attrs={'class': 'form-check-input'}
            ),
        }


class VisitanteForm(forms.ModelForm):

    class Meta:
        model = Membro
        fields = (
            'nome', 'whatsapp', 'telefone', 'data_primeira_visita',
            'origem_visitante', 'observacao_visitante',
            'responsavel_visitante',
        )
        widgets = {
            'nome': forms.TextInput(attrs={'class': 'form-control'}),
            'whatsapp': forms.TextInput(attrs={'class': 'form-control'}),
            'telefone': forms.TextInput(attrs={'class': 'form-control'}),
            'data_primeira_visita': forms.DateInput(
                format='%Y-%m-%d',
                attrs={'class': 'form-control', 'type': 'date'}
            ),
            'origem_visitante': forms.TextInput(attrs={'class': 'form-control'}),
            'observacao_visitante': forms.Textarea(
                attrs={'class': 'form-control', 'rows': 3}
            ),
            'responsavel_visitante': forms.Select(attrs={'class': 'form-select'}),
        }

    def __init__(self, *args, igreja=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.igreja = igreja
        self.fields['data_primeira_visita'].required = True
        usuario_ids = UsuarioIgreja.objects.filter(
            igreja=igreja,
            ativo=True,
        ).values_list('usuario_id', flat=True)
        self.fields['responsavel_visitante'].queryset = get_user_model().objects.filter(
            id__in=usuario_ids
        ).order_by('username')

    def clean_whatsapp(self):
        whatsapp = normalizar_whatsapp(self.cleaned_data['whatsapp'])
        if not whatsapp:
            raise forms.ValidationError('Informe o WhatsApp.')

        if self.igreja:
            existentes = Membro.objects.filter(
                igreja=self.igreja,
                status='VISITANTE',
                whatsapp=whatsapp,
            )
            if self.instance.pk:
                existentes = existentes.exclude(pk=self.instance.pk)
            if existentes.exists():
                raise forms.ValidationError(
                    'Já existe um visitante com este WhatsApp nesta igreja.'
                )

        return whatsapp

    def save(self, commit=True):
        visitante = super().save(commit=False)
        visitante.status = 'VISITANTE'
        if commit:
            visitante.save()
        return visitante


class MensagemWhatsAppVisitanteForm(forms.ModelForm):

    class Meta:
        model = MensagemWhatsAppVisitante
        fields = ('tipo', 'mensagem')
        widgets = {
            'tipo': forms.Select(attrs={'class': 'form-select'}),
            'mensagem': forms.Textarea(attrs={'class': 'form-control', 'rows': 8}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['tipo'].disabled = True

class PedidoOracaoForm(forms.ModelForm):

    class Meta:
        model = PedidoOracao
        fields = ('nome', 'telefone', 'pedido', 'atendido')
        widgets = {
            'nome': forms.TextInput(attrs={'class': 'form-control', 'autocomplete': 'name'}),
            'telefone': forms.TextInput(attrs={'class': 'form-control', 'autocomplete': 'tel'}),
            'pedido': forms.Textarea(attrs={'class': 'form-control', 'rows': 6}),
            'atendido': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
        }

class GrupoMembroForm(forms.ModelForm):
    class Meta:
        model = GrupoMembro
        fields = ('nome', 'ativo')
        widgets = {'nome': forms.TextInput(attrs={'class': 'form-control'}), 'ativo': forms.CheckboxInput(attrs={'class': 'form-check-input'})}

    def __init__(self, *args, igreja, **kwargs):
        super().__init__(*args, **kwargs)
        self.instance.igreja = igreja
        self.igreja = igreja

    def clean_nome(self):
        nome = self.cleaned_data['nome'].strip()
        if GrupoMembro.objects.filter(igreja=self.igreja, nome__iexact=nome).exclude(pk=self.instance.pk).exists():
            raise forms.ValidationError('Já existe um grupo com este nome nesta igreja.')
        return nome
