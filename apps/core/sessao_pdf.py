from html import escape
from html.parser import HTMLParser
from io import BytesIO
from PIL import Image as PILImage
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.lib.units import cm
from reportlab.platypus import SimpleDocTemplate,Paragraph,Spacer,Image,ListFlowable,ListItem
from .sessao_html import sanitize

class Node:
    def __init__(self,tag):self.tag=tag;self.children=[]

class Tree(HTMLParser):
    def __init__(self):super().__init__();self.root=Node('root');self.stack=[self.root]
    def handle_starttag(self,tag,attrs):
        node=Node(tag);self.stack[-1].children.append(node)
        if tag!='br':self.stack.append(node)
    def handle_endtag(self,tag):
        for i in range(len(self.stack)-1,0,-1):
            if self.stack[i].tag==tag:self.stack=self.stack[:i];break
    def handle_data(self,data):self.stack[-1].children.append(data)

def blocks(html,styles):
    tree=Tree();tree.feed(sanitize(html))
    def inline(node):
        if isinstance(node,str):return escape(node)
        tag={'strong':'b','em':'i'}.get(node.tag,node.tag)
        if tag=='br':return '<br/>'
        value=''.join(inline(child) for child in node.children)
        return f'<{tag}>{value}</{tag}>' if tag in {'b','i'} else value
    def convert(node):
        if isinstance(node,str):return [Paragraph(escape(node),styles['BodyText'])] if node.strip() else []
        if node.tag in {'ul','ol'}:
            items=[ListItem(convert(child)) for child in node.children if isinstance(child,Node) and child.tag=='li']
            return [ListFlowable(items,bulletType='1' if node.tag=='ol' else 'bullet',start='1' if node.tag=='ol' else None,leftIndent=18)] if items else []
        result=[];run=[]
        def flush():
            if run:
                content=''.join(inline(child) for child in run)
                if content.strip():result.append(Paragraph(content,styles['Heading2' if node.tag=='h2' else 'Heading3' if node.tag=='h3' else 'BodyText']))
                run.clear()
        for child in node.children:
            if isinstance(child,Node) and child.tag in {'p','div','h2','h3','ul','ol','blockquote'}:
                flush();result.extend(convert(child))
            else:run.append(child)
        flush();return result
    return convert(tree.root)

def session_pdf(sessao,title,html,*,notes=False):
    styles=getSampleStyleSheet()
    styles['BodyText'].fontName='Helvetica';styles['BodyText'].fontSize=11;styles['BodyText'].leading=17
    styles['BodyText'].spaceAfter=9
    stream=BytesIO()
    doc=SimpleDocTemplate(stream,pagesize=A4,rightMargin=2*cm,leftMargin=2*cm,topMargin=1.5*cm,bottomMargin=2*cm,
                          title=f'{title} - Sessão {sessao}',author=sessao.igreja.nome)
    story=[]
    from .aniversarios import church_logo
    logo=church_logo(sessao.igreja)
    if logo:
        try:
            with logo.open('rb') as source:
                image=PILImage.open(source)
                if image.width*image.height>25_000_000:raise ValueError('logo')
                image=image.convert('RGBA');image.thumbnail((600,300))
                buf=BytesIO();image.save(buf,'PNG');buf.seek(0)
            story.append(Image(buf,width=image.width*min(110/image.width,65/image.height),height=image.height*min(110/image.width,65/image.height)))
        except (OSError,ValueError):pass
    story+=[Paragraph(escape(sessao.igreja.nome),styles['Title']),Paragraph(escape(title),styles['Heading1'])]
    info=[f'Sessão {sessao.numero}/{sessao.ano} — {sessao.get_tipo_display()}',f'Data: {sessao.data:%d/%m/%Y}'+(f' às {sessao.horario:%H:%M}' if sessao.horario else ''),
          f'Presidente: {sessao.presidente}',f'Primeira secretária: {sessao.primeira_secretaria}']
    if sessao.segunda_secretaria:info.append(f'Segunda secretária: {sessao.segunda_secretaria}')
    story.extend(Paragraph(escape(line),styles['BodyText']) for line in info)
    story.append(Spacer(1,12));story.extend(blocks(html,styles))
    if notes:
        story.extend([Spacer(1,18),Paragraph('Anotações',styles['Heading2'])])
        story.extend(Paragraph('________________________________________________________________________',styles['BodyText']) for _ in range(4))
    def footer(canvas,document):
        canvas.saveState();canvas.setFont('Helvetica',8);canvas.setFillColor(colors.HexColor('#64748b'))
        canvas.drawString(2*cm,1.1*cm,f'Sessão {sessao.numero}/{sessao.ano} • Documento de acesso restrito')
        canvas.drawRightString(A4[0]-2*cm,1.1*cm,f'Página {document.page}');canvas.restoreState()
    doc.build(story,onFirstPage=footer,onLaterPages=footer)
    return stream.getvalue()
