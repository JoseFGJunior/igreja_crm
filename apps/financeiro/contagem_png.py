from io import BytesIO
from pathlib import Path
from PIL import Image,ImageDraw,ImageFont,ImageOps


def moeda(valor):
    return 'R$ '+f'{valor:,.2f}'.replace(',','X').replace('.',',').replace('X','.')


def fonte(tamanho,negrito=False):
    nomes=['DejaVuSans-Bold.ttf' if negrito else 'DejaVuSans.ttf']
    try:
        import reportlab
        nomes.append(str(Path(reportlab.__file__).parent/'fonts'/('VeraBd.ttf' if negrito else 'Vera.ttf')))
    except ImportError:pass
    for nome in nomes:
        try:return ImageFont.truetype(nome,tamanho)
        except OSError:continue
    return ImageFont.load_default(size=tamanho)


def quebrar(texto,font,largura):
    draw=ImageDraw.Draw(Image.new('RGB',(1,1)))
    linhas=[];linha=''
    for palavra in str(texto).split():
        if linha and draw.textlength(linha+' '+palavra,font=font)>largura:
            linhas.append(linha);linha=''
        while draw.textlength(palavra,font=font)>largura:
            corte=1
            while corte<len(palavra) and draw.textlength(palavra[:corte+1],font=font)<=largura:corte+=1
            if linha:linhas.append(linha);linha=''
            linhas.append(palavra[:corte]);palavra=palavra[corte:]
        linha=(linha+' '+palavra).strip()
    if linha:linhas.append(linha)
    return linhas or ['']


def logo_igreja(igreja):
    from apps.mobile.models import ConfiguracaoApp
    from apps.portal.models import ConfiguracaoSiteIgreja
    for modelo in (ConfiguracaoApp,ConfiguracaoSiteIgreja):
        config=modelo.objects.filter(igreja=igreja).first()
        logo=getattr(config,'logo',None)
        if logo:
            try:
                with logo.open('rb') as file:
                    img=Image.open(file);img.load();return img.convert('RGBA')
            except (OSError,ValueError):continue
    return None


def gerar_comprovante(registro):
    navy='#102D45';gold='#B99143';ink='#203B51';cream='#FBF6EB'
    fnome=fonte(32,True);fconferentes=fonte(31)
    igreja=quebrar(registro.igreja.nome,fnome,880)
    conferentes=quebrar(registro.conferido_por,fconferentes,860)
    inicio_titulo=220+len(igreja)*43
    inicio_nomes=inicio_titulo+468
    altura=max(1080,inicio_nomes+len(conferentes)*43+180)
    img=Image.new('RGB',(1080,altura),cream);draw=ImageDraw.Draw(img)
    draw.rectangle((0,0,1080,18),fill=navy)
    draw.rectangle((0,18,1080,26),fill=gold)
    logo=logo_igreja(registro.igreja)
    if logo:
        logo=ImageOps.contain(logo,(155,155));img.paste(logo,((1080-logo.width)//2,48),logo)
    else:
        draw.ellipse((475,65,605,195),outline=gold,width=3)
        draw.text((540,130),'EP',font=fonte(42,True),fill=navy,anchor='mm')
    y=220
    for linha in igreja:draw.text((540,y),linha,font=fnome,fill=navy,anchor='mt');y+=43
    draw.line((100,y+8,980,y+8),fill=gold,width=2)
    y=inicio_titulo+38
    draw.text((540,y),'COMPROVANTE DE ARRECADAÇÃO',font=fonte(39,True),fill=navy,anchor='mt')
    draw.text((540,y+62),'DÍZIMOS E OFERTAS',font=fonte(27,True),fill=gold,anchor='mt')
    y+=122
    draw.rounded_rectangle((75,y,1005,y+166),radius=25,fill=navy)
    draw.text((540,y+22),'Valor total no gazofilácio',font=fonte(28),fill='white',anchor='mt')
    valor=moeda(registro.valor_total);tamanho=67
    while ImageDraw.Draw(img).textlength(valor,font=fonte(tamanho,True))>860:tamanho-=1
    draw.text((540,y+80),valor,font=fonte(tamanho,True),fill='#EBC56B',anchor='mt')
    y+=195
    draw.text((110,y),f'Data: {registro.data_arrecadacao:%d/%m/%Y}',font=fonte(31,True),fill=ink)
    y+=65
    draw.text((110,y),'Conferido por:',font=fonte(30,True),fill=ink);y+=48
    for linha in conferentes:draw.text((110,y),linha,font=fconferentes,fill=ink);y+=43
    draw.line((100,altura-125,980,altura-125),fill=gold,width=2)
    draw.text((540,altura-105),f'Comprovante nº {registro.pk:06d}',font=fonte(25,True),fill=navy,anchor='mt')
    draw.text((540,altura-58),'Elo Perfeito · Gestão da igreja',font=fonte(21),fill='#647889',anchor='mt')
    if registro.status=='CANCELADA':
        cancelada=Image.new('RGB',(1080,altura+110),'#A0141E')
        cancelada.paste(img,(0,110))
        ImageDraw.Draw(cancelada).text((540,55),'CANCELADO',font=fonte(65,True),fill='white',anchor='mm')
        img=cancelada
    out=BytesIO();img.save(out,format='PNG',optimize=True);return out.getvalue()
