from django.db import models


class CursoBiblico(models.Model):
    slug = models.SlugField(unique=True)
    titulo = models.CharField(max_length=200)
    descricao = models.TextField()
    ativo = models.BooleanField(default=True)


class ModuloBiblico(models.Model):
    curso = models.ForeignKey(CursoBiblico, on_delete=models.CASCADE, related_name='modulos')
    titulo = models.CharField(max_length=200)
    descricao = models.TextField()
    referencia = models.CharField(max_length=200)
    ordem = models.PositiveIntegerField()
    class Meta:
        ordering = ['ordem', 'id']
        constraints = [models.UniqueConstraint(fields=['curso', 'ordem'], name='escola_modulo_ordem')]


class LicaoBiblica(models.Model):
    modulo = models.ForeignKey(ModuloBiblico, on_delete=models.CASCADE, related_name='licoes')
    titulo = models.CharField(max_length=200)
    ordem = models.PositiveIntegerField()
    conteudo = models.JSONField(default=dict)
    class Meta:
        ordering = ['ordem', 'id']
        constraints = [models.UniqueConstraint(fields=['modulo', 'ordem'], name='escola_licao_ordem')]


class AlunoBiblico(models.Model):
    igreja = models.ForeignKey('igrejas.Igreja', on_delete=models.CASCADE)
    nome = models.CharField(max_length=150)
    usuario = models.CharField(max_length=40)
    telefone = models.CharField(max_length=20, default='', blank=True)
    ultimo_acesso_em = models.DateTimeField(null=True, blank=True)
    senha = models.CharField(max_length=128)
    criado_em = models.DateTimeField(auto_now_add=True)
    class Meta:
        constraints = [models.UniqueConstraint(fields=['igreja', 'usuario'], name='escola_aluno_usuario')]


class SessaoBiblica(models.Model):
    aluno = models.ForeignKey(AlunoBiblico, on_delete=models.CASCADE)
    token_hash = models.CharField(max_length=64, unique=True)
    expira_em = models.DateTimeField(db_index=True)


class ProgressoBiblico(models.Model):
    aluno = models.ForeignKey(AlunoBiblico, on_delete=models.CASCADE)
    licao = models.ForeignKey(LicaoBiblica, on_delete=models.CASCADE)
    concluido_em = models.DateTimeField(auto_now_add=True)
    class Meta:
        constraints = [models.UniqueConstraint(fields=['aluno', 'licao'], name='escola_progresso_unico')]


class LimiteEscola(models.Model):
    chave = models.CharField(max_length=64, primary_key=True)
    tentativas = models.PositiveIntegerField(default=0)
    expira_em = models.DateTimeField(db_index=True)


class InscricaoBiblica(models.Model):
    aluno = models.ForeignKey(AlunoBiblico, on_delete=models.CASCADE, related_name='inscricoes')
    curso = models.ForeignKey(CursoBiblico, on_delete=models.CASCADE, related_name='inscricoes')
    inscrito_em = models.DateTimeField(auto_now_add=True)
    iniciado_em = models.DateTimeField(null=True, blank=True)
    ultima_atividade_em = models.DateTimeField(null=True, blank=True)
    class Meta:
        constraints = [models.UniqueConstraint(fields=['aluno', 'curso'], name='escola_inscricao_unica')]


class AtividadeBiblica(models.Model):
    aluno = models.ForeignKey(AlunoBiblico,on_delete=models.CASCADE,related_name='atividades_estudo')
    licao = models.ForeignKey(LicaoBiblica,on_delete=models.CASCADE)
    data = models.DateField(db_index=True)
    primeiro_em = models.DateTimeField()
    ultimo_em = models.DateTimeField(db_index=True)
    concluida_em = models.DateTimeField(null=True,blank=True)
    historico = models.BooleanField(default=False)
    class Meta:
        constraints = [models.UniqueConstraint(fields=['aluno','licao','data'],name='escola_atividade_dia_unica')]


class EncontroBiblico(models.Model):
    igreja = models.ForeignKey('igrejas.Igreja',on_delete=models.CASCADE)
    curso = models.ForeignKey(CursoBiblico,on_delete=models.CASCADE)
    titulo = models.CharField(max_length=150)
    inicio = models.DateTimeField(db_index=True)
    modalidade = models.CharField(max_length=12,choices=[('presencial','Presencial'),('online','Online')],default='presencial')
    criado_por = models.ForeignKey('accounts.Usuario',on_delete=models.SET_NULL,null=True)
    criado_em = models.DateTimeField(auto_now_add=True)
    class Meta:
        ordering = ['-inicio','-id']


class PresencaBiblica(models.Model):
    SITUACOES = [('pendente','Não informado'),('presente','Presente'),('falta','Falta'),('justificada','Ausência justificada')]
    encontro = models.ForeignKey(EncontroBiblico,on_delete=models.CASCADE,related_name='presencas')
    aluno = models.ForeignKey(AlunoBiblico,on_delete=models.CASCADE)
    situacao = models.CharField(max_length=12,choices=SITUACOES,default='pendente')
    atualizado_por = models.ForeignKey('accounts.Usuario',on_delete=models.SET_NULL,null=True)
    atualizado_em = models.DateTimeField(auto_now=True)
    class Meta:
        constraints = [models.UniqueConstraint(fields=['encontro','aluno'],name='escola_presenca_unica')]
