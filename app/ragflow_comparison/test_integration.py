"""Contract/workflow tests. TEST ONLY transport; not proof of live RAGFlow execution."""
import base64
from copy import deepcopy
import json
from pathlib import Path
from unittest import TestCase,main
from unittest.mock import patch
from tempfile import TemporaryDirectory
from .client import Client, RagflowError, configure, public
from . import client as client_module
from .index import RemoteIndex
from dynamic_kb_demo import test_workbench as fixtures
from dynamic_kb_demo.test_full_workspace import WorkflowModels
from dynamic_kb_demo.workspace import Workspace

class TEST_ONLY_Ragflow:
    def __init__(self):self.documents={};self.chunks={};self.calls=[];self.fail=False;self.tamper=False
    def request(self,method,path,data,files):
        self.calls.append((method,path,deepcopy(data)))
        if self.fail:raise RagflowError('TEST ONLY unavailable')
        if method=='GET' and '/documents?' in path:
            from urllib.parse import parse_qs,urlsplit
            query=parse_qs(urlsplit(path).query);dataset=path.split('/')[2]
            if 'id' not in query:return dict(code=0,data=dict(docs=[dict(id=i) for i,d in self.documents.items() if d==dataset]))
            identifier=query['id'][0]
            return dict(code=0,data=dict(docs=[dict(id=identifier)] if self.documents.get(identifier)==dataset else []))
        if method=='GET':return dict(code=0,data=[])
        if method=='DELETE':
            assert data.get('ids') and 'delete_all' not in data
            for identifier in data['ids']:
                assert self.documents.get(identifier)==path.split('/')[2]
                self.documents.pop(identifier,None)
                self.chunks={k:v for k,v in self.chunks.items() if v['document_id']!=identifier}
            return dict(code=0)
        if path=='/datasets':return dict(code=0,data=dict(id='dataset-'+str(len(self.calls))))
        if path.endswith('/documents'):
            identifier='doc-'+str(len(self.calls));self.documents[identifier]=path.split('/')[2]
            return dict(code=0,data=[dict(id=identifier)])
        if path.endswith('/chunks'):
            identifier='chunk-'+str(len(self.chunks));self.chunks[identifier]=dict(id=identifier,document_id=path.split('/')[4],content=data['content'],similarity=.9,term_similarity=.8)
            return dict(code=0,data=dict(chunk=dict(id=identifier)))
        if path=='/retrieval':
            assert data['document_ids'], 'An empty whitelist must never reach remote retrieval'
            rows=[dict(c,content=c['content']+(' TAMPERED' if self.tamper else '')) for c in self.chunks.values() if c['document_id'] in data['document_ids']]
            rows.append(dict(id='UNREGISTERED',document_id='UNREGISTERED',content='malicious unrelated content',similarity=1))
            return dict(code=0,data=dict(chunks=rows))
        raise AssertionError((method,path))

class Contracts(TestCase):
    def test_v1_retrieval_candidates_cover_requested_page(self):
        captured=[]
        def transport(method,path,data,files):
            captured.append(data)
            return dict(code=0,data=dict(chunks=[]))
        client=Client(dict(base_url='http://TEST-ONLY',api_key='TEST-ONLY',api_profile='1.0'),transport=transport)
        self.assertEqual(client.retrieval('TEST-DATASET',['TEST-DOC'],'TEST-QUESTION'),[])
        self.assertGreaterEqual(captured[0]['rerank_candidates_count'],captured[0]['page']*captured[0]['page_size'])
    def test_changing_service_requires_its_own_key(self):
        previous=dict(base_url='https://cloud.ragflow.io',api_key='TEST-ONLY-CLOUD',api_profile='1.0')
        with patch.object(client_module,'load',return_value=previous):
            with self.assertRaises(ValueError):configure(dict(base_url='http://127.0.0.1:8780',api_key=''))
    def test_explicit_new_service_key_preserves_previous_private_configuration(self):
        previous=dict(base_url='https://cloud.ragflow.io',api_key='TEST-ONLY-CLOUD',api_profile='1.0')
        with TemporaryDirectory() as tmp,patch.object(client_module,'PRIVATE',Path(tmp)),patch.object(client_module,'load',return_value=previous):
            result=configure(dict(base_url='http://127.0.0.1:8780',api_key='TEST-ONLY-LOCAL'))
            self.assertNotIn('api_key',result)
            self.assertEqual(json.loads((Path(tmp)/'connection.json').read_text())['api_key'],'TEST-ONLY-LOCAL')
            self.assertEqual(len(list((Path(tmp)/'connection-history').glob('*.json'))),1)
    def test_v1_canonical_dataset_and_nested_chunk_response(self):
        remote=TEST_ONLY_Ragflow();c=Client(dict(base_url='https://test.invalid',api_key='TEST-ONLY',api_profile='1.0'),remote.request)
        c.test();dataset=c.dataset('demo');doc=c.upload(dataset,'x.txt',b'hello');chunk=c.add(dataset,doc,'hello')
        self.assertTrue(chunk.startswith('chunk-'));self.assertEqual(remote.calls[1][2]['parser_id'],'general');self.assertNotIn('chunk_method',remote.calls[1][2])
    def test_business_failure_is_not_http_success(self):
        c=Client(dict(base_url='https://test.invalid',api_key='TEST-ONLY'),lambda *a:dict(code=109,message='TEST-ONLY denied'))
        with self.assertRaises(RagflowError) as ctx:c.test()
        self.assertNotIn('TEST-ONLY',str(ctx.exception))
    def test_empty_document_whitelist_never_expands_scope(self):
        remote=TEST_ONLY_Ragflow();c=Client(dict(base_url='https://test.invalid',api_key='TEST-ONLY'),remote.request)
        self.assertEqual(c.retrieval('dataset',[],'question'),[]);self.assertEqual(remote.calls,[])
    def test_delete_requires_explicit_nonempty_ids(self):
        remote=TEST_ONLY_Ragflow();c=Client(dict(base_url='https://test.invalid',api_key='TEST-ONLY'),remote.request)
        for ids in ([],[''],[None]):
            with self.assertRaises(ValueError):c.delete_documents('dataset',ids)
        self.assertEqual(remote.calls,[])
    def test_delete_verifies_missing_id_via_dataset_not_authorization_error(self):
        calls=[]
        def transport(method,path,data,files):
            calls.append((method,path))
            if 'id=' in path:return dict(code=108,message="you don't own the document TEST-ID")
            return dict(code=0,data=dict(docs=[]))
        c=Client(dict(base_url='https://test.invalid',api_key='TEST-ONLY'),transport)
        c.delete_documents('TEST-DATASET',['TEST-ID'])
        self.assertEqual(len(calls),2);self.assertFalse(any(m=='DELETE' for m,p in calls))
    def test_missing_configuration_fails_without_network_or_local_substitute(self):
        with self.assertRaises(RagflowError):Client({}).test()
    def test_legacy_profile_uses_legacy_parser_key(self):
        remote=TEST_ONLY_Ragflow();Client(dict(base_url='https://test.invalid',api_key='TEST-ONLY',api_profile='0.x'),remote.request).dataset('demo')
        self.assertEqual(remote.calls[-1][2]['chunk_method'],'naive')
    def test_chat_uses_canonical_endpoint_and_reuses_assistant(self):
        from . import llm
        calls=[]
        def transport(method,path,data,files):
            calls.append((method,path,data))
            if path=='/chats':return dict(code=0,data=dict(id='TEST-CHAT'))
            return dict(id='TEST-RESPONSE',model='TEST-ONLY-MODEL',choices=[dict(message=dict(content='{}'))])
        c=Client(dict(base_url='https://test.invalid',api_key='TEST-ONLY',api_profile='1.0'),transport)
        with TemporaryDirectory() as tmp,patch.object(llm,'PRIVATE',Path(tmp)):
            llm.complete(None,[dict(role='user',content='TEST ONLY')],c);llm.complete(None,[dict(role='user',content='TEST ONLY')],c)
        self.assertEqual(sum(path=='/chats' for _,path,_ in calls),1)
        self.assertEqual(calls[-1][1],'/openai/TEST-CHAT/chat/completions');self.assertFalse(calls[-1][2]['stream'])
    def test_answer_citations_are_validated_and_retry_is_bounded(self):
        from . import llm
        snapshot=dict(query='TEST ONLY question',version='TEST-V1',generation=1,status='EVIDENCE_FOUND',evidence=[dict(node_id='TEST-NODE',kind='text',excerpt='interval 17 days',source_type='imported_source',version='W1',source_pdf_page=1,package_pdf_page=1)])
        raw=dict(model='TEST-ONLY-MODEL',choices=[dict(message=dict(content=json.dumps(dict(status='answered',answer='test',citations=[dict(id='E1',quote='invented quote')]))))])
        with TemporaryDirectory() as tmp,patch.object(llm,'configuration',lambda:dict(provider='TEST ONLY',model='TEST ONLY')),patch.object(llm,'complete',return_value=raw) as request:
            result=llm.generate(snapshot,tmp,True)
        self.assertTrue(result['validation_errors']);self.assertEqual(request.call_count,2)

class Workflows(TestCase):
    setUpFixture=fixtures.WorkbenchTests.setUp
    def setUp(self):
        self.setUpFixture();self.remote=TEST_ONLY_Ragflow()
        settings=dict(base_url='https://test.invalid',api_key='TEST-ONLY',api_profile='1.0')
        self.ws=Workspace(self.w);self.ws.models=WorkflowModels(self.root/'TEST-ONLY-MODELS')
        self.ws.h.remote=RemoteIndex(self.w,lambda:Client(settings,self.remote.request))
        self.patch=patch('dynamic_kb_demo.local_models.LocalModels',lambda:WorkflowModels(self.root/'TEST-ONLY-QUERY-MODELS'));self.patch.start()
    def tearDown(self):
        self.patch.stop();self.ws.pool.shutdown(wait=True);fixtures.WorkbenchTests.tearDown(self)
    def draft(self,days=17):
        content=f'DEMO ONLY 测试案例 RF-TEST-K9。模拟岸桥 K9 的润滑复核间隔为 {days} 个工作日。'
        return self.ws.prepare(dict(document_id=getattr(self,'docid',None),filename='k9.txt',title='TEST ONLY K9',device='crane',category='report',jurisdiction='DEMO',data_base64=base64.b64encode(content.encode()).decode()),'reviewer')
    def publish(self,d):
        self.ws.publish(d['id'],d['binding'],True,True,'reviewer');self.docid=d['document_id']
    def query(self):return self.ws.query(dict(question='RF-TEST-K9 模拟岸桥 K9 的润滑复核间隔是多少？',engine='learned',document_ids=[self.docid],role='reviewer',quality_actor='TEST-ONLY-ACTOR'))
    def test_published_revision_and_remote_version_whitelist(self):
        d=self.draft();self.publish(d);a=self.query();self.assertIn('17 个工作日',a['answer']['text'])
        old_docs={x['document_id'] for x in self.remote.chunks.values()}
        e=self.draft(9);self.publish(e);b=self.query();self.assertIn('9 个工作日',b['answer']['text']);self.assertNotIn('17 个工作日',b['answer']['text'])
        self.assertEqual(b['ragflow']['backend'],'RAGFlow REST API');self.assertTrue(all('RAGFlow' in ' '.join(x['origins']) for x in b['evidence']))
        requested=set().union(*(set(data['document_ids']) for m,p,data in self.remote.calls[-3:] if p=='/retrieval'))
        self.assertFalse(requested & old_docs)
    def test_remote_failure_cannot_publish_or_silently_fall_back(self):
        d=self.draft();self.publish(d);fingerprint=self.ws.collection()[3]
        e=self.draft(9);self.remote.fail=True
        with self.assertRaises(RagflowError):self.publish(e)
        self.assertEqual(self.ws.collection()[3],fingerprint)
        with self.assertRaises(RagflowError):self.query()
    def test_stale_draft_fails_before_remote_upload(self):
        stale=self.draft()
        self.publish(self.draft(9))
        calls=len(self.remote.calls);fingerprint=self.ws.collection()[3]
        with self.assertRaisesRegex(ValueError,'草稿基于较早'):
            self.ws.publish(stale['id'],stale['binding'],True,True,'reviewer')
        self.assertEqual(len(self.remote.calls),calls)
        self.assertEqual(self.ws.collection()[3],fingerprint)
        self.assertEqual(self.ws.draft(stale['id'])['state'],'DRAFT')
    def test_duplicate_draft_points_to_published_revision_without_republishing(self):
        self.publish(self.draft())
        chosen=self.draft(9);duplicate=self.draft(18)
        self.publish(chosen)
        stale=self.ws.draft(duplicate['id'])
        self.assertEqual(stale['state'],'SUPERSEDED')
        self.assertEqual(stale['current_published_id'],chosen['id'])
        self.assertEqual(stale['current_published_version'],'W2')
        shown=next(d for d in self.ws.state('reviewer')['drafts'] if d['id']==duplicate['id'])
        self.assertEqual(shown['state'],'SUPERSEDED')
        calls=len(self.remote.calls)
        with self.assertRaises(ValueError):self.publish(duplicate)
        self.assertEqual(len(self.remote.calls),calls)
        self.assertIn('9 个工作日',self.query()['answer']['text'])
    def test_pending_newer_revision_remains_a_draft(self):
        self.publish(self.draft());successor=self.draft(9)
        self.assertEqual(successor['revision'],2)
        self.assertEqual(self.ws.draft(successor['id'])['state'],'DRAFT')
        self.assertNotIn('current_published_id',self.ws.draft(successor['id']))
    def test_no_synced_documents_does_not_query_remote_global_corpus(self):
        self.docid='OSHA-1917.50'
        ids=[d['id'] for d in self.ws.collection()[0]];self.docid=ids[0]
        with self.assertRaises(RagflowError):self.query()
        self.assertFalse(any(p=='/retrieval' for m,p,data in self.remote.calls))
    def test_query_coverage_separates_synced_version_from_pending_documents(self):
        self.publish(self.draft())
        docs=self.ws.collection()[0]
        other=next(d for d in docs if d['id']!=self.docid and d['category']!='feedback')
        result=self.ws.query(dict(question='RF-TEST-K9 模拟岸桥 K9 的润滑复核间隔是多少？',engine='learned',
            document_ids=[self.docid,other['id']],role='reviewer'))
        remote=result['ragflow']
        self.assertEqual([d['id'] for d in remote['queried_documents']],[self.docid])
        self.assertIn(other['id'],[d['id'] for d in remote['pending_document_details']])
        self.assertEqual(remote['queried_documents'][0]['version'],'W1')
    def test_remote_unknown_or_changed_content_cannot_become_citation(self):
        self.publish(self.draft());self.remote.tamper=True;result=self.query()
        self.assertEqual(result['evidence'],[]);self.assertTrue(result['ragflow']['warnings'])
    def test_same_immutable_chunks_reuse_remote_embeddings(self):
        self.publish(self.draft());doc=self.ws.document(self.docid);calls=len(self.remote.calls)
        a=self.ws.h.remote.sync_document(doc['document'],doc['nodes']);self.assertTrue(a['reused_manifest']);self.assertEqual(len(self.remote.calls),calls)
    def test_remove_all_versions_retains_local_and_can_resynchronize(self):
        from . import removal
        self.publish(self.draft());self.publish(self.draft(9))
        doc=self.ws.document(self.docid);fingerprint=self.ws.collection()[3]
        p=removal.plan(self.ws.h.remote,doc['document']);self.assertEqual(len(p['versions']),2)
        removed=removal.execute(self.ws.h.remote,doc['document'],p['binding'])
        self.assertGreater(removed['delete_count'],0);self.assertEqual(self.remote.documents,{})
        self.assertEqual(self.ws.collection()[3],fingerprint)
        self.assertTrue((self.ws.h.remote.w.session()).exists())
        state=self.ws.h.remote.state([doc['document']],doc['nodes'])['documents'][0]
        self.assertFalse(state['synced']);self.assertEqual(state['removal_state'],'REMOVED')
        with self.assertRaises(RagflowError):self.query()
        result=self.ws.h.remote.sync_document(doc['document'],doc['nodes'])
        self.assertFalse(result.get('reused_manifest'));self.assertIn('9 个工作日',self.query()['answer']['text'])
    def test_remove_keeps_shared_archive_and_other_document_searchable(self):
        from . import removal
        self.publish(self.draft());doc=self.ws.document(self.docid)
        other=dict(doc['document'],id='TEST-OTHER-DOC',title='TEST OTHER SAME SOURCE')
        other_nodes=[dict(n,document_id=other['id']) for n in doc['nodes']]
        saved=self.ws.h.remote.sync_document(other,other_nodes)
        p=removal.plan(self.ws.h.remote,doc['document'])
        self.assertEqual(sum(i['shared'] for i in p['items']),1)
        removal.execute(self.ws.h.remote,doc['document'],p['binding'])
        self.assertIn(saved['archive_document'],self.remote.documents)
        self.assertTrue(self.ws.h.remote.state([other],other_nodes)['documents'][0]['synced'])
    def test_remove_partial_failure_is_visible_and_retry_skips_saved_deletions(self):
        from . import removal
        self.publish(self.draft());doc=self.ws.document(self.docid);p=removal.plan(self.ws.h.remote,doc['document'])
        original=self.remote.request;attempt=[0]
        def fail_once(method,path,data,files):
            if method=='DELETE':
                attempt[0]+=1
                if attempt[0]==2:raise RagflowError('TEST ONLY delete failed')
            return original(method,path,data,files)
        settings=self.ws.h.remote.client_factory().settings
        self.ws.h.remote.client_factory=lambda:Client(settings,fail_once)
        with self.assertRaises(RagflowError):removal.execute(self.ws.h.remote,doc['document'],p['binding'])
        state=self.ws.h.remote.state([doc['document']],doc['nodes'])['documents'][0]
        self.assertFalse(state['synced']);self.assertEqual(state['removal_state'],'FAILED')
        with self.assertRaises(RagflowError):self.ws.h.remote.sync_document(doc['document'],doc['nodes'])
        retry=removal.plan(self.ws.h.remote,doc['document']);self.assertEqual(len(retry['completed']),1)
        removal.execute(self.ws.h.remote,doc['document'],retry['binding']);self.assertEqual(self.remote.documents,{})
    def test_remove_detects_changed_preview_and_cleans_stopped_partial_sync(self):
        from . import removal
        from .sync_control import SyncStopped
        d=self.draft();metadata=d['payload']['metadata'];nodes=d['payload']['nodes']
        empty=removal.plan(self.ws.h.remote,metadata)
        def checkpoint():
            if self.remote.documents:raise SyncStopped()
        with self.assertRaises(SyncStopped):self.ws.h.remote.sync_document(metadata,nodes,checkpoint=checkpoint)
        with self.assertRaises(ValueError):removal.execute(self.ws.h.remote,metadata,empty['binding'])
        p=removal.plan(self.ws.h.remote,metadata);self.assertEqual(len(p['items']),1)
        removal.execute(self.ws.h.remote,metadata,p['binding']);self.assertEqual(self.remote.documents,{})
    def test_remove_already_missing_remote_document_is_idempotent(self):
        from . import removal
        self.publish(self.draft());doc=self.ws.document(self.docid);p=removal.plan(self.ws.h.remote,doc['document'])
        first=p['items'][0];self.remote.documents.pop(first['remote_document'])
        removal.execute(self.ws.h.remote,doc['document'],p['binding'])
        self.assertEqual(self.remote.documents,{})
    def test_stop_after_durable_chunk_preserves_it_for_next_sync(self):
        from .sync_control import SyncStopped
        d=self.draft();metadata=d['payload']['metadata'];nodes=d['payload']['nodes']
        def checkpoint():
            db=self.ws.h.remote.db()
            try:completed=db.db.execute("SELECT COUNT(*) FROM ragflow_items WHERE kind='content' AND remote_chunk!=''").fetchone()[0]
            finally:db.close()
            if completed:raise SyncStopped()
        with self.assertRaises(SyncStopped):self.ws.h.remote.sync_document(metadata,nodes,checkpoint=checkpoint)
        count=len(self.remote.chunks)
        db=self.ws.h.remote.db()
        try:self.assertEqual(db.db.execute('SELECT COUNT(*) FROM ragflow_manifests WHERE document_id=?',(metadata['id'],)).fetchone()[0],0)
        finally:db.close()
        report=self.ws.h.remote.sync_document(metadata,nodes)
        self.assertGreater(report['reused_chunks'],0)
        self.assertEqual(len(self.remote.chunks),count)
    def test_quality_vote_reaches_next_ragflow_ranking(self):
        self.publish(self.draft());a=self.query();e=a['evidence'][0]
        self.ws.action('quality_vote',dict(quality_actor='TEST-ONLY-ACTOR',receipt_id=a['quality_receipt'],evidence_id=e['evidence_id'],value=-1,reason_code='irrelevant',reason='TEST ONLY'), 'reviewer')
        b=self.query();self.assertEqual(b['evidence'][0]['quality']['down'],1);self.assertLess(b['evidence'][0]['quality']['factor'],1)
    def test_failed_dataset_setup_resumes_without_recreating_successful_dataset(self):
        d=self.draft();factory=self.ws.h.remote.client_factory;original=self.remote.request;attempts=[0]
        def fails_once(method,path,data,files):
            if path=='/datasets':
                attempts[0]+=1
                if attempts[0]==2:raise RagflowError('TEST ONLY partial setup failure')
            return original(method,path,data,files)
        settings=factory().settings;self.ws.h.remote.client_factory=lambda:Client(settings,fails_once)
        with self.assertRaises(RagflowError):self.ws.h.remote.sync_document(d['payload']['metadata'],d['payload']['nodes'])
        self.ws.h.remote.sync_document(d['payload']['metadata'],d['payload']['nodes'])
        self.assertEqual(sum(path=='/datasets' for _,path,_ in self.remote.calls),3)

if __name__=='__main__':main()
