import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from codex_wakeup import deliver


def test_submit_to_active_thread_through_owning_server_once(tmp_path):
    requests = []
    active = [True, False]

    class Client:
        def request(self, method, params):
            requests.append(method)
            if method == 'thread/read':
                return {'thread': {'status': {'type': 'active' if active.pop(0) else 'idle'}, 'turns': []}}
            assert method == 'turn/start'
            assert '[arcbench-hook:' in params['input'][0]['text']
            return {'turn': {'id': 'accepted-turn'}}

        def close(self):
            pass

    result = deliver('thread', 'continue exploration', tmp_path, client_factory=Client, pause=lambda _: None)
    assert result['status'] == 'accepted'
    assert requests == ['thread/read', 'turn/start']
    deliver('thread', 'continue exploration', tmp_path, client_factory=Client, pause=lambda _: None)
    assert requests == ['thread/read', 'turn/start']


def test_lost_acknowledgement_reconciles_before_resending(tmp_path):
    turns, starts = [], []

    class Client:
        def request(self, method, params):
            if method == 'thread/read':
                return {'thread': {'status': {'type': 'idle'}, 'turns': turns}}
            starts.append(params)
            turns.append({'id': 'already-accepted', 'items': [
                {'type': 'userMessage', 'content': params['input']} ]})
            raise EOFError('Acknowledgement lost')

        def close(self):
            pass

    result = deliver('thread', 'continue exploration', tmp_path, client_factory=Client, pause=lambda _: None)
    assert result['status'] == 'accepted'
    assert result['reconciled'] is True
    assert len(starts) == 1


def test_recover_after_process_died_between_send_and_receipt(tmp_path):
    # Reuse the persisted marker from a failed connection attempt.
    class Unavailable:
        def __init__(self):
            raise ConnectionError('App server temporarily unavailable')

    class Stop(Exception):
        pass

    try:
        deliver('thread', 'recover', tmp_path, client_factory=Unavailable,
                pause=lambda _: (_ for _ in ()).throw(Stop()))
    except Stop:
        pass
    state = json.loads((tmp_path / 'wakeup.json').read_text())

    class Reconnected:
        def request(self, method, params):
            assert method == 'thread/read'
            return {'thread': {'status': {'type': 'active'}, 'turns': [
                {'id': 'previously-started', 'items': [{'type': 'userMessage',
                 'content': [{'type': 'text', 'text': state['marker'] + '\nrecover'}]}]}]}}

        def close(self):
            pass

    result = deliver('thread', 'recover', tmp_path, client_factory=Reconnected)
    assert result['turn_id'] == 'previously-started'


def test_tool_output_containing_marker_is_not_a_delivery_receipt(tmp_path):
    starts = []

    class Client:
        def request(self, method, params):
            if method == 'thread/read':
                import hashlib
                marker = '[arcbench-hook:' + hashlib.sha256(b'recover').hexdigest()[:24] + ']'
                return {'thread': {'status': {'type': 'active'}, 'turns': [
                    {'id': 'tool-only', 'items': [{'type': 'commandExecution',
                      'aggregatedOutput': marker + '\nrecover'}]}]}}
            starts.append(params)
            return {'turn': {'id': 'real-delivery'}}

        def close(self):
            pass

    result = deliver('thread', 'recover', tmp_path, client_factory=Client)
    assert result['turn_id'] == 'real-delivery'
    assert len(starts) == 1
