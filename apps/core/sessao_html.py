import re,unicodedata
from html import unescape
from html.parser import HTMLParser
import nh3
from django.core.exceptions import ValidationError

TAGS={'p','div','br','h2','h3','strong','b','em','i','ul','ol','li','blockquote'}
def sanitize(value,required=False):
    if len(value or '')>200_000:raise ValidationError('O texto excede o limite de 200 mil caracteres.')
    result=nh3.clean(value or '',tags=TAGS,attributes={},clean_content_tags={'script','style','iframe','object','svg','math'},link_rel=None)
    if required and not plain(result):raise ValidationError('Preencha um texto visível.')
    return result

class PlainParser(HTMLParser):
    def __init__(self):super().__init__();self.parts=[]
    def handle_starttag(self,tag,attrs):
        if tag in TAGS:self.parts.append(' ')
    def handle_endtag(self,tag):self.parts.append(' ')
    def handle_data(self,data):self.parts.append(data)

def plain(value):
    parser=PlainParser();parser.feed(value or '')
    return ' '.join(''.join(c for c in ''.join(parser.parts).replace('\xa0',' ') if unicodedata.category(c)!='Cf').split())

def search_text(value):
    return ''.join(c for c in unicodedata.normalize('NFKD',plain(value)) if not unicodedata.combining(c)).lower()
