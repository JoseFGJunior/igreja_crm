from django import forms
from .sessao_models import SessaoAdministrativa as Sessao
from .sessao_html import sanitize

class StyledForm(forms.Form):
    def __init__(self,*args,**kwargs):
        super().__init__(*args,**kwargs)
        for field in self.fields.values():
            if not isinstance(field.widget,forms.HiddenInput):
                field.widget.attrs['class']='form-check-input' if isinstance(field.widget,forms.CheckboxInput) else 'form-select' if isinstance(field.widget,forms.Select) else 'form-control'

class SessionForm(StyledForm):
    numero=forms.IntegerField(label='Número',min_value=1,max_value=2_147_483_647,required=False,help_text='Deixe vazio para o sistema atribuir o próximo número disponível no ano da data.')
    data=forms.DateField(label='Data',widget=forms.DateInput(format='%Y-%m-%d',attrs={'type':'date'}))
    horario=forms.TimeField(label='Horário',required=False,widget=forms.TimeInput(format='%H:%M',attrs={'type':'time'}))
    tipo=forms.ChoiceField(label='Tipo',choices=Sessao.Tipo.choices)
    presidente=forms.CharField(label='Pastor presidente',max_length=255)
    primeira_secretaria=forms.CharField(label='Primeira secretária',max_length=255)
    segunda_secretaria=forms.CharField(label='Segunda secretária',max_length=255,required=False)
    pauta_html=forms.CharField(label='Pauta',max_length=200_000,widget=forms.Textarea(attrs={'rows':12,'data-rich-editor':'true'}))
    token=forms.CharField(required=False,widget=forms.HiddenInput)
    def clean_pauta_html(self):return sanitize(self.cleaned_data['pauta_html'],required=True)
    def clean_data(self):
        value=self.cleaned_data['data']
        if not 1900<=value.year<=2100:raise forms.ValidationError('Informe uma data entre 1900 e 2100.')
        return value

class DraftForm(StyledForm):
    conteudo_html=forms.CharField(label='Texto da ata',max_length=200_000,widget=forms.Textarea(attrs={'rows':18,'data-rich-editor':'true'}))
    justificativa=forms.CharField(label='Justificativa da nova versão ou correção',required=False,max_length=10_000,widget=forms.Textarea(attrs={'rows':2}))
    token=forms.CharField(required=False,widget=forms.HiddenInput)
    def clean_conteudo_html(self):return sanitize(self.cleaned_data['conteudo_html'],required=True)

class ImportForm(StyledForm):
    arquivo=forms.FileField(label='PDF original',widget=forms.ClearableFileInput(attrs={'accept':'application/pdf,.pdf'}))
    justificativa=forms.CharField(label='Justificativa (obrigatória para substituir ata já aprovada)',required=False,max_length=10_000,widget=forms.Textarea(attrs={'rows':2}))

class TransitionForm(StyledForm):
    situacao=forms.ChoiceField(label='Nova situação',choices=Sessao.Situacao.choices)
    motivo=forms.CharField(label='Motivo do cancelamento',required=False,max_length=10_000,widget=forms.Textarea(attrs={'rows':2}))

class ApproveForm(StyledForm):
    token=forms.CharField(widget=forms.HiddenInput)
    session_token=forms.CharField(widget=forms.HiddenInput)
    revisado=forms.BooleanField(label='Revisei o conteúdo e o PDF desta versão e confirmo sua aprovação.')
