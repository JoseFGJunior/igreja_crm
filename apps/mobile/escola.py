"""Student accounts are isolated from church administrative accounts."""
from datetime import timedelta
from functools import wraps
import hashlib
import json
import re
import secrets

from django.contrib.auth.hashers import check_password, make_password
from django.db import IntegrityError, transaction
from django.db.models import F
from django.http import JsonResponse
from django.middleware.csrf import get_token
from django.utils import timezone
from django.views.decorators.csrf import csrf_protect

from .escola_models import (AlunoBiblico, CursoBiblico, LicaoBiblica,
    InscricaoBiblica, LimiteEscola, ProgressoBiblico, SessaoBiblica)
from .views import _configuracao_ativa
from .ebd_frequencia import registrar_estudo

COOKIE = 'elo_escola_sessao'
COOKIE_PATH = '/api/mobile/v1/escola/'


def error(message, status=400):
    return JsonResponse({'detail': message}, status=status)


def endpoint(methods):
    def decorate(view):
        @wraps(view)
        @csrf_protect
        def wrapped(request):
            if request.method not in methods:
                return error('Método não permitido.', 405)
            if len(request.body) > 12000:
                return error('Conteúdo muito grande.', 413)
            try:
                body = json.loads(request.body) if request.body else {}
            except (ValueError, UnicodeDecodeError):
                return error('Dados inválidos.')
            if not isinstance(body, dict):
                return error('Dados inválidos.')
            tenant = str(request.GET.get('tenant') or body.get('tenant') or '').strip()
            config = _configuracao_ativa(tenant) if tenant else None
            if not config:
                return error('Igreja não encontrada.', 404)
            response = view(request, config.igreja, body)
            response['Cache-Control'] = 'no-store'
            return response
        return wrapped
    return decorate


def student(request, igreja):
    token = request.COOKIES.get(COOKIE, '')
    if not token or len(token) > 200:
        return None
    session = SessaoBiblica.objects.select_related('aluno').filter(
        token_hash=hashlib.sha256(token.encode()).hexdigest(),
        aluno__igreja=igreja, expira_em__gt=timezone.now()).first()
    if session:
        AlunoBiblico.objects.filter(pk=session.aluno_id).update(ultimo_acesso_em=timezone.now())
        return session.aluno
    return None


def telefone_valido(value):
    if not isinstance(value, str) or len(value) > 40 or not re.fullmatch(r'[+\d\s().-]+', value):
        return None
    digits = re.sub(r'\D', '', value)
    if len(set(digits)) == 1 or digits.startswith('0'):
        return None
    if value.strip().startswith('+'):
        return '+' + digits if 10 <= len(digits) <= 15 else None
    if len(digits) in (10, 11):
        return digits
    if digits.startswith('55') and len(digits) in (12, 13):
        return '+' + digits
    return None


def aluno_publico(aluno):
    return {'nome':aluno.nome, 'usuario':aluno.usuario, 'telefone':aluno.telefone,
            'telefone_pendente':not bool(telefone_valido(aluno.telefone))}


def auth_limit(request, igreja):
    now = timezone.now()
    # Shared database counter works across all application workers.
    bucket = int(now.timestamp()) // 900
    key = hashlib.sha256(f'{igreja.pk}:{request.META.get("REMOTE_ADDR", "")}:{bucket}'.encode()).hexdigest()
    LimiteEscola.objects.filter(expira_em__lt=now).delete()
    row, _ = LimiteEscola.objects.get_or_create(chave=key, defaults={'expira_em':now + timedelta(minutes=30)})
    LimiteEscola.objects.filter(pk=row.pk).update(tentativas=F('tentativas') + 1)
    row.refresh_from_db()
    return row.tentativas <= 30


def session_response(aluno):
    token = secrets.token_urlsafe(32)
    SessaoBiblica.objects.filter(expira_em__lt=timezone.now()).delete()
    SessaoBiblica.objects.create(aluno=aluno, token_hash=hashlib.sha256(token.encode()).hexdigest(),
        expira_em=timezone.now() + timedelta(days=14))
    AlunoBiblico.objects.filter(pk=aluno.pk).update(ultimo_acesso_em=timezone.now())
    response = JsonResponse({'aluno': aluno_publico(aluno)})
    response.set_cookie(COOKIE, token, max_age=14*86400, httponly=True,
        secure=True, samesite='Lax', path=COOKIE_PATH)
    return response


@endpoint(['GET'])
def catalogo(request, igreja, body):
    aluno = student(request, igreja)
    completed = list(ProgressoBiblico.objects.filter(aluno=aluno).values_list('licao_id', flat=True)) if aluno else []
    courses = []
    enrolled = set(InscricaoBiblica.objects.filter(aluno=aluno).values_list('curso_id',flat=True)) if aluno else set()
    for course in CursoBiblico.objects.filter(ativo=True).prefetch_related('modulos__licoes'):
        modules = []
        for module in course.modulos.all():
            modules.append({'id':module.pk, 'titulo':module.titulo, 'descricao':module.descricao,
                'referencia':module.referencia, 'licoes':[
                    {'id':lesson.pk, 'titulo':lesson.titulo, 'ordem':lesson.ordem,
                     'concluida':lesson.pk in completed} for lesson in module.licoes.all()]})
        courses.append({'id':course.pk, 'titulo':course.titulo, 'descricao':course.descricao, 'modulos':modules, 'inscrito':course.pk in enrolled})
    return JsonResponse({'csrf':get_token(request), 'aluno':aluno_publico(aluno) if aluno else None,
        'igreja':igreja.nome, 'cursos':courses})


@endpoint(['POST'])
def autenticar(request, igreja, body):
    if not auth_limit(request, igreja):
        return error('Muitas tentativas. Aguarde 15 minutos para tentar novamente.', 429)
    usuario = str(body.get('usuario', '')).strip().lower()
    senha = body.get('senha', '')
    if not re.fullmatch(r'[a-z0-9._-]{3,40}', usuario) or not isinstance(senha, str) or len(senha) > 128:
        return error('Use um usuário com 3 a 40 letras sem acentos, números, ponto, hífen ou sublinhado.')
    if body.get('acao') == 'cadastrar':
        nome = str(body.get('nome', '')).strip()
        telefone = telefone_valido(body.get('telefone'))
        if not telefone:
            return error('Informe um telefone de contato válido com DDD. Para número internacional, use + e o código do país.')
        if not 2 <= len(nome) <= 150 or (len(senha) < 6 or not senha.strip()):
            return error('Informe seu nome e uma senha com pelo menos 6 caracteres; pode usar somente números.')
        try:
            with transaction.atomic():
                aluno = AlunoBiblico.objects.create(igreja=igreja, nome=nome, usuario=usuario, telefone=telefone, senha=make_password(senha))
        except IntegrityError:
            return error('Esse usuário já está cadastrado nesta igreja. Escolha outro ou entre na sua conta.', 409)
    elif body.get('acao') == 'entrar':
        aluno = AlunoBiblico.objects.filter(igreja=igreja, usuario=usuario).first()
        if not aluno:
            make_password(senha)
            return error('Usuário ou senha incorretos.', 401)
        if not check_password(senha, aluno.senha):
            return error('Usuário ou senha incorretos.', 401)
    else:
        return error('Ação inválida.')
    old = request.COOKIES.get(COOKIE, '')
    SessaoBiblica.objects.filter(token_hash=hashlib.sha256(old.encode()).hexdigest()).delete()
    return session_response(aluno)


@endpoint(['POST'])
def sair(request, igreja, body):
    aluno = student(request, igreja)
    if aluno:
        token_hash = hashlib.sha256(request.COOKIES[COOKIE].encode()).hexdigest()
        SessaoBiblica.objects.filter(aluno=aluno, token_hash=token_hash).delete()
    response = JsonResponse({'ok':True})
    response.delete_cookie(COOKIE, path=COOKIE_PATH, samesite='Lax')
    return response


@endpoint(['GET', 'POST'])
def licao(request, igreja, body):
    aluno = student(request, igreja)
    if not aluno:
        return error('Entre na sua conta para estudar.', 401)
    if not telefone_valido(aluno.telefone):
        return error('Complete seu telefone de contato para continuar estudando.', 409)
    lesson = LicaoBiblica.objects.select_related('modulo__curso').filter(
        pk=str(request.GET.get('id') or body.get('id') or '') if str(request.GET.get('id') or body.get('id') or '').isdigit() else 0,
        modulo__curso__ativo=True).first()
    if not lesson:
        return error('Lição não encontrada.', 404)
    enrollment = InscricaoBiblica.objects.filter(aluno=aluno,curso=lesson.modulo.curso).first()
    if not enrollment:
        return error('Inscreva-se no curso para começar. Se necessário, atualize o aplicativo.', 409)
    previous = LicaoBiblica.objects.filter(modulo=lesson.modulo, ordem__lt=lesson.ordem)
    done = ProgressoBiblico.objects.filter(aluno=aluno, licao__in=previous).count()
    if done != previous.count():
        return error('Conclua a lição anterior para continuar.', 409)
    InscricaoBiblica.objects.filter(pk=enrollment.pk).update(ultima_atividade_em=timezone.now())
    InscricaoBiblica.objects.filter(pk=enrollment.pk,iniciado_em__isnull=True).update(iniciado_em=timezone.now())
    content = dict(lesson.conteudo)
    quiz = content.pop('pergunta')
    if request.method == 'POST':
        answer = body.get('resposta')
        if not isinstance(answer, int) or isinstance(answer, bool) or answer < 0 or answer >= len(quiz['opcoes']):
            return error('Escolha uma resposta.')
        correct = answer == quiz['correta']
        with transaction.atomic():
            created=False
            if correct:
                _,created=ProgressoBiblico.objects.get_or_create(aluno=aluno, licao=lesson)
            registrar_estudo(aluno,lesson,concluiu=correct and created)
        return JsonResponse({'correta':correct, 'explicacao':quiz['explicacao'] if correct else 'Releia o estudo e tente novamente. Você pode aprender no seu ritmo.'})
    registrar_estudo(aluno,lesson)
    return JsonResponse({'id':lesson.pk, 'titulo':lesson.titulo, 'ordem':lesson.ordem,
        'conteudo':content, 'pergunta':{'texto':quiz['texto'], 'opcoes':quiz['opcoes']},
        'concluida':ProgressoBiblico.objects.filter(aluno=aluno, licao=lesson).exists()})


@endpoint(['POST'])
def perfil(request, igreja, body):
    aluno = student(request, igreja)
    if not aluno:
        return error('Entre na sua conta.', 401)
    telefone = telefone_valido(body.get('telefone'))
    if not telefone:
        return error('Informe um telefone de contato válido com DDD.')
    aluno.telefone = telefone
    aluno.save(update_fields=['telefone'])
    return JsonResponse({'aluno':aluno_publico(aluno)})


@endpoint(['POST'])
def inscrever(request, igreja, body):
    aluno = student(request, igreja)
    if not aluno:
        return error('Entre na sua conta.', 401)
    if not telefone_valido(aluno.telefone):
        return error('Complete seu telefone de contato antes de se inscrever.', 409)
    ident = body.get('curso_id')
    course = CursoBiblico.objects.filter(pk=ident if str(ident).isdigit() else 0,ativo=True).first()
    if not course:
        return error('Curso não encontrado.', 404)
    enrollment, _ = InscricaoBiblica.objects.get_or_create(aluno=aluno,curso=course)
    InscricaoBiblica.objects.filter(pk=enrollment.pk).update(ultima_atividade_em=timezone.now())
    return JsonResponse({'inscrito':True,'curso_id':course.pk})
