import importlib
from types import SimpleNamespace
from django.apps import apps
from django.db import connection
from django.test import TestCase
from apps.igrejas.models import Igreja
from apps.mobile.models import ConfiguracaoApp
from apps.mobile.escola_models import CursoBiblico, ModuloBiblico, LicaoBiblica, ProgressoBiblico, AlunoBiblico


class NewModulesTests(TestCase):
    def setUp(self):
        church=Igreja.objects.create(nome='Igreja dos módulos',slug='modulos')
        ConfiguracaoApp.objects.create(igreja=church,ativo=True)
        response=self.client.post('/api/mobile/v1/escola/autenticar/?tenant=modulos',{'acao':'cadastrar','nome':'Aluno teste','usuario':'modulos','telefone':'81987654321','senha':'Senha-segura-2026!'},content_type='application/json')
        self.assertEqual(response.status_code,200)
        self.course=CursoBiblico.objects.get(slug='reconstruindo-vidas')
        self.client.post('/api/mobile/v1/escola/inscrever/?tenant=modulos',{'curso_id':self.course.pk},content_type='application/json')

    def test_same_course_has_three_ordered_modules_and_ten_lessons(self):
        data=self.client.get('/api/mobile/v1/escola/catalogo/?tenant=modulos').json()
        course=next(c for c in data['cursos'] if c['id']==self.course.pk)
        self.assertEqual([m['titulo'] for m in course['modulos']],['Quem governa suas emoções?','O caminho da restauração da alma','Reconstruídos pelo Criador'])
        self.assertEqual([len(m['licoes']) for m in course['modulos']],[4,3,3])
        self.assertEqual(len(data['cursos']),1)

    def test_new_lessons_have_activities_and_first_reference_matches_quote(self):
        expected={2:['Salmo 51:12','Isaías 53:4','Romanos 8:1'],3:['Salmo 139:14','Salmo 139:15','Salmo 139:16']}
        for module in self.course.modulos.filter(ordem__in=[2,3]):
            for i,lesson in enumerate(module.licoes.all()):
                content=lesson.conteudo
                self.assertEqual(content['referencias'][0],expected[module.ordem][i])
                self.assertTrue(content['paragrafos'] and content['reflexao'] and content['pratica'])
                quiz=content['pergunta']
                self.assertEqual(len(quiz['opcoes']),3)
                self.assertIn(quiz['correta'],range(3))

    def test_seed_is_idempotent_and_preserves_first_module_and_progress(self):
        first=self.course.modulos.get(ordem=1)
        originals=list(first.licoes.values('id','titulo','conteudo'))
        aluno=AlunoBiblico.objects.get(usuario='modulos')
        progress=ProgressoBiblico.objects.create(aluno=aluno,licao=first.licoes.first())
        ModuloBiblico.objects.filter(curso=self.course,ordem__in=[2,3]).delete()
        migration=importlib.import_module('apps.mobile.migrations.0015_modulos_restauracao_criador')
        for _ in range(2):
            migration.seed(apps,SimpleNamespace(connection=connection))
        self.assertEqual(self.course.modulos.count(),3)
        self.assertEqual(LicaoBiblica.objects.filter(modulo__curso=self.course).count(),10)
        self.assertEqual(list(first.licoes.values('id','titulo','conteudo')),originals)
        self.assertTrue(ProgressoBiblico.objects.filter(pk=progress.pk,aluno=aluno).exists())

    def test_sequence_and_completion_are_specific_to_each_new_module(self):
        for module in self.course.modulos.filter(ordem__in=[2,3]):
            lessons=list(module.licoes.all())
            second=self.client.get(f'/api/mobile/v1/escola/licao/?tenant=modulos&id={lessons[1].pk}')
            self.assertEqual(second.status_code,409)
            for lesson in lessons:
                response=self.client.get(f'/api/mobile/v1/escola/licao/?tenant=modulos&id={lesson.pk}')
                self.assertEqual(response.status_code,200)
                self.assertNotIn('correta',response.json()['pergunta'])
                response=self.client.post('/api/mobile/v1/escola/licao/?tenant=modulos',{'id':lesson.pk,'resposta':lesson.conteudo['pergunta']['correta']},content_type='application/json')
                self.assertTrue(response.json()['correta'])
        data=self.client.get('/api/mobile/v1/escola/catalogo/?tenant=modulos').json()
        modules=data['cursos'][0]['modulos']
        self.assertTrue(all(l['concluida'] for m in modules[1:] for l in m['licoes']))
        self.assertFalse(any(l['concluida'] for l in modules[0]['licoes']))
