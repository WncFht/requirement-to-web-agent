import json
from types import SimpleNamespace
from scripts.isolated_review import IsolatedReview, packet
from scripts.loop_budget import LoopBudget

SOURCE = {'id':'R', 'description':'Preserve the original account identity',
          'scenarios':[{'id':'C', 'steps':[{'Given':'signed out', 'When':'Save',
                                          'Then':'Invalid save creates no record'}]}]}


def test_packet_exposes_mutated_implementation_and_incorrect_self_expectation(tmp_path):
    (tmp_path/'app.jsx').write_text('function saveInvalid() { records.push(form); }')
    (tmp_path/'tests').mkdir()
    (tmp_path/'tests/app.test.mjs').write_text('assert.equal(records.length, 1)')
    content = json.dumps(packet(tmp_path, SOURCE))
    assert all(t in content for t in ('Invalid save creates no record', 'records.push(form)',
                                       'records.length, 1', 'original account identity'))
    assert 'trajectory' not in content


def test_single_audited_request_and_context_switches(tmp_path):
    calls=[]
    model=SimpleNamespace(_sent_prefix_len=200)
    def query(messages, **kwargs):
        calls.append((messages, kwargs))
        assert model._sent_prefix_len == 0
        assert len(messages) == 2 and messages[0]['role'] == 'system'
        assert 'completion claims' in messages[0]['content']
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content='C: wrong save'))],
                               model_dump=lambda: {'usage':{'prompt_tokens':100}})
    model._query=query
    review=IsolatedReview(tmp_path,SOURCE,model,LoopBudget(3600,clock=lambda:0))
    feedback=review.feedback()
    assert 'C: wrong save' in feedback and review.feedback() is None
    assert len(calls)==1 and calls[0][1]['num_retries']==0
    assert calls[0][1]['timeout']==90 and calls[0][1]['tool_choice']=='none'
    assert calls[0][1]['reasoning_effort']=='none' and calls[0][1]['max_tokens']==2200
    assert model._sent_prefix_len==0
    assert json.loads((tmp_path/'.arc_adapter/isolated-review.json').read_text())['status']=='reviewed'


def test_skip_when_not_enough_repair_time_and_failed_request_does_not_block(tmp_path):
    budget=LoopBudget(600,clock=lambda:0)
    budget.clock=lambda:250  # Work deadline 510, only 260 seconds left.
    model=SimpleNamespace(_sent_prefix_len=10)
    review=IsolatedReview(tmp_path,SOURCE,model,budget)
    assert review.feedback() is None and not review.attempted
    budget.clock=lambda:0
    calls=[]
    def fail(*a,**k):
        calls.append(1); raise TimeoutError('sensitive transport information')
    model._query=fail
    assert review.feedback() is None and review.feedback() is None
    assert calls==[1] and model._sent_prefix_len==0
    report=json.loads((tmp_path/'.arc_adapter/isolated-review.json').read_text())
    assert report['status']=='failed' and report['error_type']=='TimeoutError'
    assert report['max_output_tokens']==2200


def test_empty_source_does_not_spend_a_review_request(tmp_path):
    review=IsolatedReview(tmp_path, {'id':'ROOT'}, object(), LoopBudget(3600,clock=lambda:0))
    assert review.feedback() is None and not review.attempted


def test_real_http_review_transport_logs_usage_without_executing_tools(tmp_path, monkeypatch):
    import threading
    from http.server import BaseHTTPRequestHandler, HTTPServer
    from progress import ModelProgress
    from scripts.loop_budget import BudgetModel
    from minisweagent.models.litellm_model import LitellmModel
    received=[]
    class Handler(BaseHTTPRequestHandler):
        def log_message(self,*a): pass
        def do_POST(self):
            received.append(json.loads(self.rfile.read(int(self.headers['Content-Length']))))
            body=json.dumps({'id':'review', 'object':'chat.completion', 'created':0, 'model':'local',
                'choices':[{'index':0,'finish_reason':'stop','message':{
                    'role':'assistant','content':'C: Invalid save stores a record contrary to source.'}}],
                'usage':{'prompt_tokens':19,'completion_tokens':9,'total_tokens':28}}).encode()
            self.send_response(200); self.send_header('Content-Type','application/json')
            self.send_header('Content-Length',str(len(body))); self.end_headers(); self.wfile.write(body)
    server=HTTPServer(('127.0.0.1',0),Handler)
    thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
    monkeypatch.setenv('OPENAI_API_KEY','CANARY_REVIEW_KEY')
    monkeypatch.setenv('OPENAI_BASE_URL',f'http://127.0.0.1:{server.server_port}/v1')
    class Model(BudgetModel,ModelProgress,LitellmModel): pass
    model=Model(model_name='openai/local',model_kwargs={'timeout':10,'reasoning_effort':'low'},cost_tracking='ignore_errors')
    budget=LoopBudget(3600); model.budget=budget
    folder=tmp_path/'.arc_adapter';folder.mkdir();model.calllog_dir=folder
    try:
        feedback=IsolatedReview(tmp_path,SOURCE,model,budget).feedback()
        assert 'Invalid save stores a record' in feedback
        assert len(received)==1 and received[0]['tool_choice']=='none'
        assert received[0]['reasoning_effort']=='none'
        assert model.config.model_kwargs['reasoning_effort']=='low'
        records=[json.loads(x) for x in (folder/'calls.jsonl').read_text().splitlines()]
        assert len(records)==1 and records[0]['usage']['prompt_tokens']==19
        assert json.loads((folder/'payloads.jsonl').read_text())['prefix_len']==0
        assert 'CANARY_REVIEW_KEY' not in (folder/'isolated-review.json').read_text()
    finally:
        server.shutdown();server.server_close();thread.join(5)


def test_empty_reasoning_limited_response_is_preserved_without_retry(tmp_path):
    response={'choices':[{'finish_reason':'length','message':{'content':None,
        'reasoning_content':'unfinished audit'}}], 'usage':{'completion_tokens':2200}}
    calls=[]
    def query(*args,**kwargs):
        calls.append(kwargs)
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=None))],
                               model_dump=lambda:response)
    model=SimpleNamespace(_sent_prefix_len=20,_query=query)
    review=IsolatedReview(tmp_path,SOURCE,model,LoopBudget(3600,clock=lambda:0))
    assert review.feedback() is None and review.feedback() is None
    record=json.loads((tmp_path/'.arc_adapter/isolated-review.json').read_text())
    assert record['status']=='failed' and record['response']==response
    assert len(calls)==1 and calls[0]['max_tokens']==2200
    assert model._sent_prefix_len==0
