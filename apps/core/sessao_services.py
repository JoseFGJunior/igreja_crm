import hashlib,json,subprocess,sys
from pathlib import Path
from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Max
from django.utils import timezone
from django.utils.text import get_valid_filename
from .sessao_models import SessaoAdministrativa as Sessao,VersaoAta,DocumentoAta,ConteudoDocumentoAta,AuditoriaSessao
from .sessao_html import sanitize,plain,search_text
from .sessao_pdf import session_pdf
from apps.igrejas.models import Igreja

def audit(sessao,user,action,version=None,**metadata):
    AuditoriaSessao.objects.create(igreja_id=sessao.igreja_id,sessao=sessao,versao=version,usuario=user,acao=action,metadados=metadata)

def editable_session(sessao):
    if sessao.situacao in ['finalizada','cancelada']:raise ValidationError('Esta sessão está encerrada e seus dados estão preservados.')
    if sessao.versoes.filter(estado='aprovada').exists():raise ValidationError('Os dados da sessão estão preservados porque já existe uma ata aprovada.')

@transaction.atomic
def save_session(igreja,user,data,pk=None,token=None):
    Igreja.objects.select_for_update().get(pk=igreja.pk)
    sessao=Sessao.objects.select_for_update().get(pk=pk,igreja=igreja) if pk else Sessao(igreja=igreja,criado_por=user)
    if pk:
        editable_session(sessao)
        if token!=sessao.atualizado_em.isoformat():raise ValidationError('A sessão foi alterada por outra pessoa. Reabra o cadastro antes de salvar.')
    ano=data['data'].year
    numero=data.get('numero')
    if not numero:numero=(Sessao.objects.filter(igreja=igreja,ano=ano).aggregate(m=Max('numero'))['m'] or 0)+1
    if Sessao.objects.filter(igreja=igreja,ano=ano,numero=numero).exclude(pk=sessao.pk).exists():raise ValidationError('Já existe uma sessão com este número e ano nesta igreja.')
    for field in ['data','horario','tipo','presidente','primeira_secretaria','segunda_secretaria']:setattr(sessao,field,data[field])
    sessao.numero=numero;sessao.ano=ano;sessao.pauta_html=sanitize(data['pauta_html'],required=True)
    sessao.texto_busca=search_text(' '.join([sessao.presidente,sessao.primeira_secretaria,sessao.segunda_secretaria,sessao.pauta_html]))
    sessao.atualizado_por=user;sessao.save()
    audit(sessao,user,'sessao_editada' if pk else 'sessao_criada')
    return sessao

def parse_upload(upload):
    limit=getattr(settings,'SESSOES_MAX_PDF_BYTES',20*1024*1024)
    if upload.size>limit:raise ValidationError(f'O PDF deve ter até {limit//(1024*1024)} MB.')
    name=Path(upload.name.replace('\\','/')).name
    if not name.lower().endswith('.pdf'):raise ValidationError('Envie um arquivo com extensão PDF.')
    data=upload.read(limit+1)
    if len(data)>limit or not data.startswith(b'%PDF-') or b'%%EOF' not in data[-2048:]:raise ValidationError('O arquivo não é um PDF válido ou excede o limite.')
    worker=Path(__file__).with_name('sessao_pdf_worker.py')
    process=subprocess.Popen([sys.executable,str(worker),str(limit)],stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL)
    try:output,_=process.communicate(data,timeout=getattr(settings,'SESSOES_PDF_TIMEOUT',15))
    except subprocess.TimeoutExpired:
        process.kill();output,_=process.communicate()
    lines=output.splitlines()
    try:validation=json.loads(lines[0])
    except (IndexError,ValueError):raise ValidationError('Não foi possível validar o PDF dentro dos limites. Simplifique o arquivo e tente novamente.')
    if not validation.get('valid'):
        errors={'senha':'PDFs protegidos por senha não são aceitos.','paginas':'O PDF deve ter entre 1 e 200 páginas.','conteudo_ativo':'O PDF contém ações ou anexos ativos. Exporte uma cópia simples para arquivamento.'}
        raise ValidationError(errors.get(validation.get('code'),'A estrutura do PDF é inválida ou excede os limites de processamento.'))
    try:extraction=json.loads(lines[1])
    except (IndexError,ValueError):extraction={'text':'','state':'falha','code':'limite_extracao'}
    return data,name[:255],extraction

def document(version,user,data,kind,filename):
    doc=DocumentoAta.objects.create(versao=version,tipo=kind,nome=filename,mime_type='application/pdf',tamanho=len(data),sha256=hashlib.sha256(data).hexdigest(),criado_por=user)
    ConteudoDocumentoAta.objects.create(documento=doc,dados=data)
    return doc

def check_open(sessao):
    if sessao.situacao=='cancelada':raise ValidationError('Não é possível alterar atas de uma sessão cancelada.')

def next_version(sessao,user,origin,reason,base=None):
    check_open(sessao)
    if sessao.versoes.filter(estado__in=['aprovada','substituida']).exists() and not reason.strip():raise ValidationError('Informe a justificativa da nova versão.')
    number=(sessao.versoes.aggregate(m=Max('numero'))['m'] or 0)+1
    return VersaoAta(sessao=sessao,numero=number,origem=origin,justificativa=reason.strip(),criado_por=user,atualizado_por=user,
                     conteudo_html=base.conteudo_html if base else '')

@transaction.atomic
def import_minutes(sessao,user,parsed,reason=''):
    sessao=Sessao.objects.select_for_update().get(pk=sessao.pk,igreja_id=sessao.igreja_id)
    data,name,extraction=parsed
    version=next_version(sessao,user,'importacao',reason)
    version.texto_extraido=extraction['text'];version.texto_busca=search_text(version.texto_extraido)
    version.extracao_estado=extraction['state'];version.extracao_erro=extraction['code'];version.save()
    document(version,user,data,'original',name);audit(sessao,user,'pdf_importado',version,tamanho=len(data))
    return version

@transaction.atomic
def save_draft(sessao,user,html,reason='',version_id=None,base_id=None,token=None,copy_extracted=False):
    sessao=Sessao.objects.select_for_update().get(pk=sessao.pk,igreja_id=sessao.igreja_id);check_open(sessao)
    if version_id:
        version=VersaoAta.objects.select_for_update().get(pk=version_id,sessao=sessao)
        if version.estado!='rascunho':raise ValidationError('Esta versão está preservada. Crie uma nova versão para corrigir.')
        if token!=version.atualizado_em.isoformat():raise ValidationError('O rascunho foi alterado por outra pessoa. Reabra antes de salvar.')
    else:
        base=VersaoAta.objects.get(pk=base_id,sessao=sessao) if base_id else None
        version=next_version(sessao,user,'redacao',reason,base)
        if copy_extracted and base:
            from html import escape
            html='<p>'+escape(base.texto_extraido).replace('\n','<br>')+'</p>'
    version.conteudo_html=sanitize(html,required=True);version.justificativa=reason.strip()
    if sessao.versoes.filter(estado='aprovada').exists() and not version.justificativa:raise ValidationError('Informe a justificativa da correção.')
    version.texto_busca=search_text(version.conteudo_html+' '+version.texto_extraido)
    version.atualizado_por=user;version.save()
    # Each save produces its own immutable PDF; older generated documents remain private history.
    data=session_pdf(sessao,f'Ata — versão {version.numero} (rascunho)',version.conteudo_html)
    document(version,user,data,'gerado',f'ata-{sessao.numero}-{sessao.ano}-v{version.numero}.pdf')
    audit(sessao,user,'rascunho_salvo',version)
    return version

@transaction.atomic
def generate_pdf(sessao,user,version_id):
    sessao=Sessao.objects.select_for_update().get(pk=sessao.pk,igreja_id=sessao.igreja_id);check_open(sessao)
    version=VersaoAta.objects.select_for_update().get(pk=version_id,sessao=sessao)
    if version.estado!='rascunho':raise ValidationError('O PDF aprovado está preservado. Crie uma nova versão para corrigir.')
    if not plain(version.conteudo_html):raise ValidationError('Redija o texto da ata antes de gerar o PDF.')
    data=session_pdf(sessao,f'Ata — versão {version.numero} (rascunho)',version.conteudo_html)
    doc=document(version,user,data,'gerado',f'ata-{sessao.numero}-{sessao.ano}-v{version.numero}.pdf')
    audit(sessao,user,'pdf_gerado',version);return doc

@transaction.atomic
def approve(sessao,user,version_id,reviewed=False,token=None,session_token=None):
    sessao=Sessao.objects.select_for_update().get(pk=sessao.pk,igreja_id=sessao.igreja_id)
    if sessao.situacao not in ['realizada','aguardando','finalizada']:raise ValidationError('Marque a reunião como realizada antes de aprovar sua ata.')
    version=VersaoAta.objects.select_for_update().get(pk=version_id,sessao=sessao)
    if version.estado!='rascunho':raise ValidationError('Somente rascunhos podem ser aprovados.')
    if token!=version.atualizado_em.isoformat() or session_token!=sessao.atualizado_em.isoformat():raise ValidationError('A ata ou a sessão foi alterada após a abertura da revisão. Reabra e confira o PDF antes de aprovar.')
    if not reviewed:raise ValidationError('Confirme a revisão do conteúdo e do PDF antes de aprovar.')
    if version.conteudo_html:
        # Official generated PDF has no draft watermark and is frozen with this version.
        data=session_pdf(sessao,f'Ata — versão {version.numero}',version.conteudo_html)
        document(version,user,data,'gerado',f'ata-{sessao.numero}-{sessao.ano}-v{version.numero}.pdf')
    if not version.documentos.filter(conteudo__isnull=False).exists():raise ValidationError('A aprovação exige um PDF disponível.')
    previous=sessao.versoes.filter(estado='aprovada').first()
    if previous:
        previous.estado='substituida';previous.save(update_fields=['estado'])
    version.estado='aprovada';version.aprovado_por=user;version.aprovado_em=timezone.now();version.save()
    audit(sessao,user,'ata_aprovada',version,substitui=previous.pk if previous else None)
    return version

@transaction.atomic
def transition(sessao,user,target,reason=''):
    sessao=Sessao.objects.select_for_update().get(pk=sessao.pk,igreja_id=sessao.igreja_id)
    allowed={'agendada':{'realizada','aguardando','cancelada'},'realizada':{'aguardando','finalizada','cancelada'},'aguardando':{'realizada','finalizada','cancelada'},'finalizada':set(),'cancelada':set()}
    if target not in allowed.get(sessao.situacao,set()):raise ValidationError('Esta mudança de situação não é permitida.')
    if target=='cancelada' and not reason.strip():raise ValidationError('Informe o motivo do cancelamento.')
    if target=='finalizada' and not sessao.versoes.filter(estado='aprovada',documentos__conteudo__isnull=False).exists():raise ValidationError('A sessão só pode ser finalizada com uma ata aprovada e PDF disponível.')
    old=sessao.situacao;sessao.situacao=target;sessao.atualizado_por=user
    if target=='cancelada':sessao.motivo_cancelamento=reason.strip()
    sessao.save(update_fields=['situacao','motivo_cancelamento','atualizado_por','atualizado_em'])
    audit(sessao,user,'situacao_alterada',anterior=old,nova=target)
    return sessao
