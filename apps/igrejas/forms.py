import re
from urllib.parse import urlsplit

from django import forms

from .models import Igreja


class IgrejaAdminForm(forms.ModelForm):
    instagram = forms.CharField(
        label='Instagram', required=False,
        help_text='Informe @perfil ou o link do Instagram da igreja. Será incluído no compartilhamento da Palavra do Dia.',
    )

    class Meta:
        model = Igreja
        fields = '__all__'

    def clean_instagram(self):
        value = self.cleaned_data.get('instagram', '').strip()
        if not value:
            return ''
        if value.startswith('@'):
            handle = value[1:]
        elif re.fullmatch(r'[A-Za-z0-9._]{1,30}', value):
            handle = value
        else:
            try:
                parsed = urlsplit(value if '://' in value else 'https://' + value)
                valid = parsed.scheme in ('http', 'https') and parsed.hostname in ('instagram.com', 'www.instagram.com') and not parsed.username and not parsed.password and not parsed.port
            except ValueError:
                valid = False
            if not valid:
                raise forms.ValidationError('Informe um perfil ou link válido do Instagram.')
            handle = parsed.path.strip('/')
        if not re.fullmatch(r'[A-Za-z0-9._]{1,30}', handle):
            raise forms.ValidationError('Informe o perfil da igreja, por exemplo @suaigreja.')
        return 'https://www.instagram.com/' + handle + '/'
