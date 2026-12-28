from django import forms
from django.utils import timezone

from .models import RegistroVoluntario


class RegistroVoluntarioForm(forms.ModelForm):
    class Meta:
        model = RegistroVoluntario
        fields = ('data', 'hora', 'voluntario', 'local', 'publicado')
        widgets = {
            'data': forms.DateInput(format='%Y-%m-%d', attrs={'type': 'date'}),
            'hora': forms.TimeInput(format='%H:%M', attrs={'type': 'time'}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if not self.instance.pk and not self.is_bound:
            agora = timezone.localtime()
            self.initial.setdefault('data', agora.date())
            self.initial.setdefault('hora', agora.time().replace(second=0, microsecond=0))
        for name, field in self.fields.items():
            field.widget.attrs['class'] = 'form-check-input' if name == 'publicado' else 'form-control'


class FiltrosVoluntariosForm(forms.Form):
    data_inicio = forms.DateField(label='Data inicial', required=False, widget=forms.DateInput(attrs={'type': 'date'}))
    data_fim = forms.DateField(label='Data final', required=False, widget=forms.DateInput(attrs={'type': 'date'}))
    voluntario = forms.CharField(label='Voluntário', max_length=150, required=False)
    local = forms.CharField(label='Local de atuação', max_length=200, required=False)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            field.widget.attrs['class'] = 'form-control'

    def clean(self):
        data = super().clean()
        if data.get('data_inicio') and data.get('data_fim') and data['data_inicio'] > data['data_fim']:
            raise forms.ValidationError('A data inicial deve ser anterior ou igual à data final.')
        return data

    def filtrar(self, queryset):
        if not self.is_valid():
            return queryset.none()
        for field, lookup in (('data_inicio', 'data__gte'), ('data_fim', 'data__lte'), ('voluntario', 'voluntario__icontains'), ('local', 'local__icontains')):
            if self.cleaned_data.get(field):
                queryset = queryset.filter(**{lookup: self.cleaned_data[field]})
        return queryset
