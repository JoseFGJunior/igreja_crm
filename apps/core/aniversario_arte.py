from dataclasses import dataclass
from datetime import date
from io import BytesIO
from pathlib import Path
from functools import lru_cache
from PIL import Image,ImageDraw,ImageFont,ImageOps

DATA=Path(__file__).parent/'data'
BURGUNDY='#701B21'
GOLD='#AF7E30'

@dataclass
class BirthdayRow:
    nome:str
    categoria:str
    dia:date


@lru_cache(maxsize=128)
def font(size,bold=False,italic=False):
    f=ImageFont.truetype(str(DATA/('Lora-Italic.ttf' if italic else 'Lora.ttf')),size)
    f.set_variation_by_axes([700 if bold else 400])
    return f


def wrap(value,f,width):
    lines=[]
    line=''
    for word in value.split():
        if f.getlength(word)>width:
            if line:lines.append(line);line=''
            part=''
            for char in word:
                if part and f.getlength(part+char)>width:lines.append(part);part=''
                part+=char
            if part:line=part
        elif line and f.getlength(line+' '+word)>width:
            lines.append(line);line=word
        else:
            line=(line+' '+word).strip()
    if line:lines.append(line)
    return lines or ['']


def layout(row):
    size=43
    while size>27 and len(wrap(row.nome,font(size,True),650))>3:
        size-=1
    lines=wrap(row.nome,font(size,True),650)
    height=max(133,len(lines)*(size+5)+51)
    return size,lines,height


def pages(rows):
    result=[];current=[];height=0
    for row in rows:
        rowheight=layout(row)[2]
        if current and (len(current)==3 or height+rowheight>545):
            result.append(current);current=[];height=0
        current.append(row);height+=rowheight
    if current:result.append(current)
    return result


def center(draw,text,y,size,color=BURGUNDY,bold=False,italic=False):
    f=font(size,bold,italic)
    draw.text(((1440-f.getlength(text))/2,y),text,font=f,fill=color)


def gift(draw,x,y,size=65):
    k=size/65
    def line(points):draw.line([(x+a*k,y+b*k) for a,b in points],fill=GOLD,width=4,joint='curve')
    draw.rounded_rectangle((x+5*k,y+24*k,x+60*k,y+62*k),radius=4,outline=GOLD,width=4)
    draw.rectangle((x+1*k,y+15*k,x+64*k,y+29*k),outline=GOLD,width=4)
    line([(32,16),(32,61)])
    draw.ellipse((x+12*k,y+1*k,x+33*k,y+17*k),outline=GOLD,width=4)
    draw.ellipse((x+32*k,y+1*k,x+53*k,y+17*k),outline=GOLD,width=4)


def render_card(rows,church,period,start,end,page=1,total=1,logo=None,verse=None,verse_reference=None):
    im=Image.open(DATA/'aniversarios-fundo.jpg').convert('RGBA')
    overlay=Image.new('RGBA',im.size)
    d=ImageDraw.Draw(overlay)
    if logo:
        try:
            with logo.open('rb') as source:
                image=Image.open(source)
                if image.width*image.height>25_000_000:raise ValueError('Logo muito grande')
                image=image.convert('RGBA')
                bounds=image.getchannel('A').getbbox()
                if bounds:image=image.crop(bounds)
                image.thumbnail((230,150),Image.Resampling.LANCZOS)
                overlay.paste(image,((1440-image.width)//2,22+(150-image.height)//2),image)
        except (OSError,ValueError):
            gift(d,680,55,80)
    else:
        gift(d,680,55,80)
    center(d,'Feliz',164,82,bold=True,italic=True)
    center(d,'Aniversário!',250,100,bold=True,italic=True)
    center(d,'Pedimos que toda a igreja parabenize',382,32)
    d.rounded_rectangle((230,438,1210,500),radius=18,fill=BURGUNDY)
    center(d,'os aniversariantes do dia!' if period=='dia' else 'os aniversariantes da semana!',448,34,color='#FFFFFF',bold=True)
    interval=start.strftime('%d/%m/%Y') if period=='dia' else start.strftime('%d/%m')+' a '+end.strftime('%d/%m/%Y')
    if total>1:interval+=f'  •  Cartão {page} de {total}'
    center(d,interval,519,24,color='#714B27')
    heights=[layout(row)[2] for row in rows]
    panelheight=max(410,sum(heights)+22)
    top=568
    d.rounded_rectangle((158,top,1282,top+panelheight),radius=56,fill=(255,253,246,231),outline=GOLD,width=2)
    slack=(panelheight-22-sum(heights))/len(rows) if rows else 0
    y=top+11
    for index,row in enumerate(rows):
        size,lines,height=layout(row)
        height+=slack
        if index:d.line((192,y,1248,y),fill='#D8BA88',width=2)
        cy=y+height/2
        gift(d,213,int(cy-32))
        d.line((307,y+25,307,y+height-25),fill=GOLD,width=2)
        ty=y+(height-(len(lines)*(size+5)+32))/2
        for line in lines:
            d.text((350,ty),line,font=font(size,True),fill=BURGUNDY);ty+=size+5
        d.text((352,ty+4),row.categoria,font=font(28),fill='#80551C')
        d.line((1040,y+25,1040,y+height-25),fill=GOLD,width=2)
        value=row.dia.strftime('%d/%m')
        f=font(43,True)
        d.text((1153-f.getlength(value)/2,cy-28),value,font=f,fill=BURGUNDY)
        y+=height
    d.rounded_rectangle((164,1150,1276,1240),radius=24,fill=(121,41,47,238))
    for index,line in enumerate(['Que Deus abençoe a vida de cada um,','com saúde, paz, alegria e muitas vitórias!']):
        center(d,line,1159+index*37,28,color='#FFFFFF',italic=True)
    if verse:
        size=28
        while size>18 and len(wrap(verse,font(size,italic=True),1080))>3:size-=1
        lines=wrap(verse,font(size,italic=True),1080)
        for index,line in enumerate(lines):center(d,line,1250+index*(size+5),size,italic=True)
        center(d,verse_reference or '',1254+len(lines)*(size+5),24,bold=True)
    size=22
    while size>12 and len(wrap(church,font(size,True),1100))>2:size-=1
    for index,line in enumerate(wrap(church,font(size,True),1100)):
        center(d,line,1375+index*(size+2),size,bold=True)
    if verse:center(d,'Bíblia Livre © 2018 Diego Santos, Mario Sérgio e Marco Teles • CC BY 3.0 Brasil',1420,11,color='#714B27')
    im=Image.alpha_composite(im,overlay).convert('RGB')
    output=BytesIO();im.save(output,'PNG',optimize=True)
    return output.getvalue()
