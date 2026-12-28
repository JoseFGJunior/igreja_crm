from datetime import date
from io import BytesIO
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from unittest.mock import patch
import hashlib
from django.contrib.auth.models import Permission
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import DatabaseError,connection,transaction,close_old_connections
from django.test import TestCase,TransactionTestCase,Client,override_settings
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from pypdf import PdfReader,PdfWriter
from pypdf.generic import NameObject,DictionaryObject,TextStringObject
import subprocess
from reportlab.pdfgen.canvas import Canvas
from apps.accounts.models import Usuario,UsuarioIgreja
from apps.igrejas.models import Igreja
from apps.core.sessao_models import SessaoAdministrativa as Sessao,VersaoAta,DocumentoAta,ConteudoDocumentoAta,AuditoriaSessao
from apps.core.sessao_forms import SessionForm
from apps.core.sessao_html import sanitize,plain
from apps.core.sessao_pdf import session_pdf
from apps.core import sessao_services as service

PERMS=['view_sessaoadministrativa','gerir_sessao','editar_ata','consultar_documento_ata','aprovar_ata','consultar_historico_ata']
def session_data(**kwargs):
    return {'numero':None,'data':date(2026,12,17),'horario':None,'tipo':'ordinaria','presidente':'Presidente de exemplo','primeira_secretaria':'Secretária de exemplo','segunda_secretaria':'','pauta_html':'<h2>Abertura</h2><p>Oração e prestação de contas.</p>',**kwargs}
def pdf(text='Ata de exemplo: oração e deliberações.'):
    out=BytesIO();canvas=Canvas(out);canvas.drawString(50,800,text);canvas.save();return out.getvalue()
def upload(data=None,name='ata.pdf'):return SimpleUploadedFile(name,data or pdf(),content_type='application/pdf')

class SessionsTests(TestCase):
    def setUp(self):
        self.a=Igreja.objects.create(nome='Igreja de exemplo A',slug='sessoes-a')
        self.b=Igreja.objects.create(nome='Igreja de exemplo B',slug='sessoes-b')
        self.user=Usuario.objects.create_user(username='secretaria-sessoes',password='test-only')
        self.user.user_permissions.add(*Permission.objects.filter(content_type__app_label='core',codename__in=PERMS))
        self.link=UsuarioIgreja.objects.create(usuario=self.user,igreja=self.a,ativo=True)
        self.client.force_login(self.user)
        session=self.client.session;session['igreja_id']=self.a.pk;session.save()
        self.s=service.save_session(self.a,self.user,session_data())

    def route(self,name,**kwargs):return reverse('sessoes:'+name,kwargs=kwargs)
    def draft(self,s=None,text='<p>Ata de exemplo com decisões registradas.</p>',reason=''):
        return service.save_draft(s or self.s,self.user,text,reason)
    def approved(self,s=None):
        s=s or self.s
        v=self.draft(s)
        service.transition(s,self.user,'realizada');s.refresh_from_db()
        return service.approve(s,self.user,v.pk,True,v.atualizado_em.isoformat(),s.atualizado_em.isoformat())
    def drop(self,*perms):
        self.user.user_permissions.remove(*Permission.objects.filter(content_type__app_label='core',codename__in=perms))

    def test_create_without_minutes_auto_number_and_scoped_uniqueness(self):
        self.assertFalse(self.s.versoes.exists())
        self.assertEqual(self.s.situacao,'agendada')
        with self.assertRaises(ValidationError):service.save_session(self.a,self.user,session_data(numero=1))
        other=service.save_session(self.b,self.user,session_data(numero=1))
        self.assertEqual(other.numero,1)
        next_year=service.save_session(self.a,self.user,session_data(numero=1,data=date(2027,1,1)))
        self.assertEqual(next_year.ano,2027)
        response=self.client.post(self.route('create'),{**session_data(),'data':'2026-12-18','horario':'','numero':''})
        self.assertEqual(response.status_code,302)
        self.assertEqual(Sessao.objects.filter(igreja=self.a,ano=2026).count(),2)

    def test_invalid_required_fields_and_invisible_html(self):
        for value in ['<p><br></p>','<script>alert(1)</script>','<div>&nbsp;\u200b\u200d\ufeff</div>']:
            with self.assertRaises(ValidationError):sanitize(value,required=True)
        form=SessionForm({**session_data(),'data':'2026-12-17','presidente':' ','pauta_html':'<p><br></p>'})
        self.assertFalse(form.is_valid())
        self.assertIn('presidente',form.errors);self.assertIn('pauta_html',form.errors)

    def test_edit_derived_year_and_optimistic_lock(self):
        old=self.s.atualizado_em.isoformat()
        service.save_session(self.a,self.user,session_data(data=date(2027,2,1)),self.s.pk,old)
        self.s.refresh_from_db();self.assertEqual(self.s.ano,2027)
        with self.assertRaises(ValidationError):service.save_session(self.a,self.user,session_data(),self.s.pk,old)
        self.assertTrue(AuditoriaSessao.objects.filter(sessao=self.s,acao='sessao_editada').exists())

    def test_rich_text_sanitized_and_long_pdf_is_paginated(self):
        safe=sanitize('<h2>Relatório</h2><p onclick="x()"><b>Decisões</b><img src="http://evil.invalid/a"><script>x()</script></p><ol><li>Primeira decisão</li><li><i>Segunda decisão</i></li></ol>')
        self.assertNotIn('script',safe);self.assertNotIn('onclick',safe);self.assertNotIn('<img',safe)
        output=session_pdf(self.s,'Pauta',safe+'<p>Oração, bênção e prestação de contas.</p>'*250,notes=True)
        reader=PdfReader(BytesIO(output));self.assertGreater(len(reader.pages),2)
        text='\n'.join(page.extract_text() for page in reader.pages)
        for expected in ['Igreja de exemplo A','Presidente de exemplo','Secretária de exemplo','Primeira decisão','Segunda decisão','bênção','Anotações']:
            self.assertIn(expected,text)

    def test_import_extract_and_download_original_identical_bytes(self):
        data=pdf()
        parsed=service.parse_upload(upload(data));self.assertIn('oração',parsed[2]['text'])
        version=service.import_minutes(self.s,self.user,parsed)
        doc=version.documentos.get(tipo='original')
        response=self.client.get(self.route('download',pk=self.s.pk,doc_id=doc.pk))
        self.assertEqual(response.status_code,200);self.assertEqual(response.content,data)
        self.assertEqual(doc.sha256,hashlib.sha256(response.content).hexdigest())
        self.assertEqual(response['Content-Type'],'application/pdf');self.assertIn('attachment',response['Content-Disposition'])
        self.assertIn('no-store',response['Cache-Control']);self.assertEqual(response['X-Content-Type-Options'],'nosniff')
        self.assertIn('sandbox',response['Content-Security-Policy'])

    def test_invalid_large_password_and_active_pdfs_rejected(self):
        for data,name in [(b'fake','ata.pdf'),(pdf(),'ata.txt'),(b'%PDF-1.7\nnot-a-real-pdf\n%%EOF','ata.pdf')]:
            with self.assertRaises(ValidationError):service.parse_upload(upload(data,name))
        with override_settings(SESSOES_MAX_PDF_BYTES=20):
            with self.assertRaises(ValidationError):service.parse_upload(upload())
        writer=PdfWriter();writer.add_blank_page(100,100);writer.encrypt('password');out=BytesIO();writer.write(out)
        with self.assertRaises(ValidationError):service.parse_upload(upload(out.getvalue()))
        writer=PdfWriter();writer.add_blank_page(100,100)
        writer._root_object[NameObject('/OpenAction')]=DictionaryObject({NameObject('/S'):NameObject('/JavaScript'),NameObject('/JS'):TextStringObject('app.alert(1)')})
        out=BytesIO();writer.write(out)
        with self.assertRaises(ValidationError):service.parse_upload(upload(out.getvalue()))

    def test_image_only_pdf_archives_without_ocr(self):
        writer=PdfWriter();writer.add_blank_page(300,300);out=BytesIO();writer.write(out)
        parsed=service.parse_upload(upload(out.getvalue()))
        self.assertEqual(parsed[2]['state'],'revisao')
        version=service.import_minutes(self.s,self.user,parsed)
        response=self.client.get(self.route('detail',pk=self.s.pk),{'versao':version.pk})
        self.assertContains(response,'OCR não está instalado')
        self.assertEqual(bytes(version.documentos.first().conteudo.dados),out.getvalue())

    def test_extraction_failure_does_not_discard_valid_original(self):
        data=pdf();fake={'text':'','state':'falha','code':'limite_extracao'}
        version=service.import_minutes(self.s,self.user,(data,'ata.pdf',fake))
        self.assertEqual(bytes(version.documentos.first().conteudo.dados),data)
        response=self.client.get(self.route('detail',pk=self.s.pk),{'versao':version.pk})
        self.assertContains(response,'O PDF original foi preservado')

    def test_extraction_timeout_after_validation_keeps_original(self):
        with patch('apps.core.sessao_services.subprocess.Popen') as process:
            process.return_value.communicate.side_effect=[subprocess.TimeoutExpired('worker',15),(b'{"valid":true}\n',None)]
            parsed=service.parse_upload(upload())
            process.return_value.kill.assert_called_once()
        self.assertEqual(parsed[2]['state'],'falha')
        version=service.import_minutes(self.s,self.user,parsed)
        self.assertEqual(bytes(version.documentos.first().conteudo.dados),parsed[0])

    def test_http_draft_review_approve_and_finalize_workflow(self):
        response=self.client.post(self.route('new_minutes',pk=self.s.pk),{'conteudo_html':'<h2>Ata</h2><p>Texto revisado.</p>','justificativa':''})
        self.assertEqual(response.status_code,302)
        version=self.s.versoes.get()
        response=self.client.post(self.route('status',pk=self.s.pk),{'situacao':'realizada'})
        self.assertEqual(response.status_code,302)
        response=self.client.get(self.route('detail',pk=self.s.pk),{'versao':version.pk})
        form=response.context['approve_form']
        response=self.client.post(self.route('approve',pk=self.s.pk,version_id=version.pk),{'revisado':'on','token':form.initial['token'],'session_token':form.initial['session_token']})
        self.assertEqual(response.status_code,302)
        version.refresh_from_db();self.assertEqual(version.estado,'aprovada')
        response=self.client.post(self.route('status',pk=self.s.pk),{'situacao':'finalizada'})
        self.assertEqual(response.status_code,302)
        self.s.refresh_from_db();self.assertEqual(self.s.situacao,'finalizada')

    def test_write_reopen_update_pdf_and_copy_extracted_preserves_original(self):
        v=self.draft()
        response=self.client.get(self.route('edit_minutes',pk=self.s.pk,version_id=v.pk))
        self.assertContains(response,'Ata de exemplo')
        service.save_draft(self.s,self.user,'<p>Texto corrigido.</p>',version_id=v.pk,token=v.atualizado_em.isoformat())
        v.refresh_from_db();self.assertIn('corrigido',v.conteudo_html)
        self.assertEqual(v.documentos.count(),2)
        original=pdf();imported=service.import_minutes(self.s,self.user,service.parse_upload(upload(original)))
        copied=service.save_draft(self.s,self.user,'<p>Provisório</p>',base_id=imported.pk,copy_extracted=True)
        self.assertIn('oração',copied.conteudo_html)
        self.assertEqual(bytes(imported.documentos.get(tipo='original').conteudo.dados),original)

    def test_approve_finalize_correct_and_keep_official_until_replacement(self):
        with self.assertRaises(ValidationError):service.transition(self.s,self.user,'finalizada')
        first=self.approved();self.s.refresh_from_db()
        service.transition(self.s,self.user,'finalizada');self.s.refresh_from_db()
        old_bytes=bytes(first.documentos.first().conteudo.dados)
        with self.assertRaises(ValidationError):service.save_draft(self.s,self.user,'<p>Correção</p>')
        corrected=self.draft(text='<p>Correção aprovada em nova versão.</p>',reason='Correção do registro de votação')
        self.assertEqual(VersaoAta.objects.get(sessao=self.s,estado='aprovada').pk,first.pk)
        self.assertEqual(self.s.situacao,'finalizada')
        service.approve(self.s,self.user,corrected.pk,True,corrected.atualizado_em.isoformat(),self.s.atualizado_em.isoformat())
        first.refresh_from_db();self.assertEqual(first.estado,'substituida')
        self.assertEqual(bytes(first.documentos.first().conteudo.dados),old_bytes)
        self.assertEqual(VersaoAta.objects.get(sessao=self.s,estado='aprovada').pk,corrected.pk)
        with self.assertRaises(ValidationError):service.transition(self.s,self.user,'cancelada','Motivo')
        with self.assertRaises(ValidationError):service.save_session(self.a,self.user,session_data(),self.s.pk,self.s.atualizado_em.isoformat())

    def test_approved_versions_and_document_bytes_guarded_in_database(self):
        v=self.approved();doc=v.documentos.first()
        for change in [lambda:VersaoAta.objects.filter(pk=v.pk).update(conteudo_html='alterado'),lambda:DocumentoAta.objects.filter(pk=doc.pk).update(nome='alterado.pdf'),lambda:ConteudoDocumentoAta.objects.filter(documento=doc).update(dados=b'changed'),lambda:AuditoriaSessao.objects.filter(sessao=self.s).update(acao='alterado')]:
            with self.assertRaises(DatabaseError),transaction.atomic():change()
        with self.assertRaises(DatabaseError),transaction.atomic():service.document(v,self.user,pdf(),'gerado','indevido.pdf')

    def test_document_binary_metadata_consistency(self):
        version=self.draft()
        doc=DocumentoAta.objects.create(versao=version,tipo='gerado',nome='inconsistente.pdf',tamanho=10,sha256='0'*64,criado_por=self.user)
        with self.assertRaises(DatabaseError),transaction.atomic():ConteudoDocumentoAta.objects.create(documento=doc,dados=b'errado')

    def test_approval_checks_review_and_stale_editor(self):
        v=self.draft();service.transition(self.s,self.user,'realizada');self.s.refresh_from_db()
        token=v.atualizado_em.isoformat()
        with self.assertRaises(ValidationError):service.approve(self.s,self.user,v.pk,False,token,self.s.atualizado_em.isoformat())
        service.save_draft(self.s,self.user,'<p>Modificado após a revisão.</p>',version_id=v.pk,token=token)
        with self.assertRaises(ValidationError):service.approve(self.s,self.user,v.pk,True,token,self.s.atualizado_em.isoformat())
        self.assertFalse(self.s.versoes.filter(estado='aprovada').exists())

    def test_search_official_only_history_permissions_filter_and_pagination(self):
        v=self.approved();self.s.refresh_from_db()
        draft=self.draft(text='<p>Assunto reservado nebulosa</p>',reason='Revisão')
        response=self.client.get(self.route('list'),{'q':'nebulosa'})
        self.assertEqual(response.context['page'].paginator.count,0)
        response=self.client.get(self.route('list'),{'q':'nebulosa','escopo':'historico'})
        self.assertEqual(response.context['page'].paginator.count,1)
        self.drop('consultar_historico_ata')
        self.assertEqual(self.client.get(self.route('list'),{'q':'nebulosa','escopo':'historico'}).status_code,403)
        response=self.client.get(self.route('list'),{'q':'decisões','ano':'2026','tipo':'ordinaria','situacao':'realizada'})
        self.assertEqual(response.context['page'].paginator.count,1)
        for _ in range(22):service.save_session(self.a,self.user,session_data())
        self.assertEqual(len(self.client.get(self.route('list')).context['page']),20)
        self.assertEqual(len(self.client.get(self.route('list'),{'page':'2'}).context['page']),3)

    def test_no_pdf_binary_queries_on_lists_details_or_history(self):
        self.draft()
        for name,kwargs in [('list',{}),('detail',{'pk':self.s.pk}),('history',{'pk':self.s.pk})]:
            with CaptureQueriesContext(connection) as queries:
                response=self.client.get(self.route(name,**kwargs));self.assertEqual(response.status_code,200)
            self.assertFalse(any('core_conteudodocumentoata' in query['sql'].lower() for query in queries),name)

    def test_every_route_rejects_cross_tenant_and_forged_related_ids(self):
        other=service.save_session(self.b,self.user,session_data())
        v=self.draft(other);doc=v.documentos.first()
        routes=[('detail','get',{}),('edit','get',{}),('agenda_pdf','get',{}),('import','post',{}),('new_minutes','post',{}),('edit_minutes','post',{'version_id':v.pk}),('generate_pdf','post',{'version_id':v.pk}),('approve','post',{'version_id':v.pk}),('history','get',{}),('document','get',{'doc_id':doc.pk}),('download','get',{'doc_id':doc.pk}),('status','post',{})]
        for name,method,args in routes:
            self.assertEqual(getattr(self.client,method)(self.route(name,pk=other.pk,**args),{}).status_code,404,name)
        self.assertEqual(self.client.get(self.route('document',pk=self.s.pk,doc_id=doc.pk)).status_code,404)
        self.assertEqual(self.client.get(self.route('edit_minutes',pk=self.s.pk,version_id=v.pk)).status_code,404)
        response=self.client.get(self.route('list'),{'igreja':self.b.pk,'tenant':self.b.slug})
        self.assertEqual(response.context['page'].paginator.count,1)

    def test_action_permissions_and_session_membership_are_enforced(self):
        v=self.draft();doc=v.documentos.first()
        cases=[('gerir_sessao','create','get',{}),('editar_ata','import','get',{'pk':self.s.pk}),('consultar_documento_ata','download','get',{'pk':self.s.pk,'doc_id':doc.pk}),('aprovar_ata','approve','post',{'pk':self.s.pk,'version_id':v.pk}),('consultar_historico_ata','history','get',{'pk':self.s.pk})]
        for perm,name,method,args in cases:
            self.drop(perm)
            self.assertEqual(getattr(self.client,method)(self.route(name,**args)).status_code,403,name)
            self.user.user_permissions.add(Permission.objects.get(content_type__app_label='core',codename=perm))
        self.link.ativo=False;self.link.save()
        self.assertEqual(self.client.get(self.route('list')).status_code,404)
        self.assertEqual(Client().get(self.route('list')).status_code,302)

    def test_csrf_for_all_mutations_and_get_cannot_mutate(self):
        v=self.draft()
        client=Client(enforce_csrf_checks=True);client.force_login(self.user)
        state=client.session;state['igreja_id']=self.a.pk;state.save()
        for name,args in [('create',{}),('edit',{'pk':self.s.pk}),('import',{'pk':self.s.pk}),('new_minutes',{'pk':self.s.pk}),('edit_minutes',{'pk':self.s.pk,'version_id':v.pk}),('generate_pdf',{'pk':self.s.pk,'version_id':v.pk}),('approve',{'pk':self.s.pk,'version_id':v.pk}),('status',{'pk':self.s.pk})]:
            self.assertEqual(client.post(self.route(name,**args),{}).status_code,403,name)
        for name in ['generate_pdf','approve']:
            self.assertEqual(self.client.get(self.route(name,pk=self.s.pk,version_id=v.pk)).status_code,405)

    def test_cancel_requires_reason_records_audit_and_blocks_edits(self):
        with self.assertRaises(ValidationError):service.transition(self.s,self.user,'cancelada',' ')
        service.transition(self.s,self.user,'cancelada','Reunião remarcada');self.s.refresh_from_db()
        self.assertEqual(self.s.motivo_cancelamento,'Reunião remarcada')
        with self.assertRaises(ValidationError):self.draft()
        event=self.s.eventos_auditoria.first();self.assertEqual(event.metadados,{'anterior':'agendada','nova':'cancelada'})

    def test_hidden_drafts_and_old_versions_not_visible_without_permission(self):
        official=self.approved();self.s.refresh_from_db()
        private=self.draft(text='<p>Conteúdo reservado.</p>',reason='Correção')
        self.drop('editar_ata','aprovar_ata','consultar_historico_ata')
        self.assertEqual(self.client.get(self.route('detail',pk=self.s.pk),{'versao':private.pk}).status_code,404)
        self.assertEqual(self.client.get(self.route('download',pk=self.s.pk,doc_id=private.documentos.first().pk)).status_code,404)
        self.assertEqual(self.client.get(self.route('detail',pk=self.s.pk),{'versao':official.pk}).status_code,200)
        self.drop('consultar_documento_ata')
        response=self.client.get(self.route('detail',pk=self.s.pk));self.assertNotContains(response,'Ata de exemplo com decisões')

class NumberConcurrencyTests(TransactionTestCase):
    def setUp(self):
        self.church=Igreja.objects.create(nome='Igreja concorrência',slug='sessoes-concorrencia')
        self.user=Usuario.objects.create_user(username='concorrencia-sessoes')
    def test_simultaneous_auto_numbering_has_no_collisions(self):
        barrier=Barrier(2)
        def create():
            close_old_connections()
            try:
                church=Igreja.objects.get(pk=self.church.pk);user=Usuario.objects.get(pk=self.user.pk);barrier.wait(timeout=10)
                return service.save_session(church,user,session_data()).numero
            finally:close_old_connections()
        with ThreadPoolExecutor(max_workers=2) as pool:results=list(pool.map(lambda _:create(),range(2)))
        self.assertEqual(sorted(results),[1,2])
    def test_simultaneous_manual_duplicate_is_rejected(self):
        barrier=Barrier(2)
        def create():
            close_old_connections()
            try:
                church=Igreja.objects.get(pk=self.church.pk);user=Usuario.objects.get(pk=self.user.pk);barrier.wait(timeout=10)
                try:service.save_session(church,user,session_data(numero=1));return 'created'
                except ValidationError:return 'duplicate'
            finally:close_old_connections()
        with ThreadPoolExecutor(max_workers=2) as pool:results=list(pool.map(lambda _:create(),range(2)))
        self.assertEqual(sorted(results),['created','duplicate'])
