from decimal import Decimal
import re
from django import forms
from django.utils import timezone
from .contagem_models import CEDULAS


class QuantidadeField(forms.IntegerField):
    def to_python(self,value):
        if value not in self.empty_values and not re.fullmatch(r'\d+',str(value).strip()):
            raise forms.ValidationError('Informe uma quantidade inteira não negativa.')
        return super().to_python(value)


class ContagemForm(forms.Form):
    operacao=forms.CharField(widget=forms.HiddenInput)
    data_arrecadacao=forms.DateField(label='Data da arrecadação',initial=timezone.localdate,widget=forms.DateInput(format='%Y-%m-%d',attrs={'type':'date','class':'form-control'}))
    conferido_por=forms.CharField(label='Conferido por',max_length=500,widget=forms.Textarea(attrs={'rows':2,'class':'form-control','placeholder':'Ex.: João, Fernando e José'}))
    observacoes=forms.CharField(label='Observações',required=False,max_length=10000,widget=forms.Textarea(attrs={'rows':3,'class':'form-control'}))
    for cedula in CEDULAS:
        locals()[f'quantidade_{cedula}']=QuantidadeField(label=f'R$ {cedula},00',min_value=0,max_value=2147483647,initial=0,widget=forms.NumberInput(attrs={'class':'form-control text-center quantidade-cedula','min':0,'max':2147483647,'step':1,'inputmode':'numeric'}))
    del cedula

    def clean(self):
        dados=super().clean()
        if any(f'quantidade_{valor}' not in dados for valor in CEDULAS):return dados
        total=sum(Decimal(valor)*dados[f'quantidade_{valor}'] for valor in CEDULAS)
        if not 0 < total <= Decimal('9999999999.99'):
            raise forms.ValidationError('Informe ao menos uma cédula. O total deve ser maior que zero e não pode superar R$ 9.999.999.999,99.')
        dados['valor_total']=total.quantize(Decimal('.01'))
        return dados

    @property
    def linhas(self):
        return [{'valor':valor,'campo':self[f'quantidade_{valor}'],'cor':cor} for valor,cor in zip(CEDULAS,['#3679ac','#946ba4','#b85757','#bd8c2f','#986c43','#478a9a','#798275'])]


class CancelamentoForm(forms.Form):
    motivo=forms.CharField(label='Motivo do cancelamento',max_length=2000,widget=forms.Textarea(attrs={'rows':4,'class':'form-control'}))
    confirmar=forms.BooleanField(label='Confirmo o estorno desta contagem e da entrada financeira vinculada.',widget=forms.CheckboxInput(attrs={'class':'form-check-input'}))


class HistoricoForm(forms.Form):
    inicio=forms.DateField(label='Data inicial',required=False,widget=forms.DateInput(format='%Y-%m-%d',attrs={'type':'date','class':'form-control'}))
    fim=forms.DateField(label='Data final',required=False,widget=forms.DateInput(format='%Y-%m-%d',attrs={'type':'date','class':'form-control'}))
    busca=forms.CharField(label='Conferentes ou responsável',required=False,max_length=500,widget=forms.TextInput(attrs={'class':'form-control'}))
    status=forms.ChoiceField(label='Situação',required=False,choices=[('','Todas'),('CONFIRMADA','Confirmada'),('CANCELADA','Cancelada')],widget=forms.Select(attrs={'class':'form-select'}))
    def clean(self):
        dados=super().clean()
        if dados.get('inicio') and dados.get('fim') and dados['inicio']>dados['fim']:
            raise forms.ValidationError('A data final deve ser igual ou posterior à data inicial.')
        return dados
