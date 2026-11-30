"""Queue work on the existing Codex app server, without a second thread writer."""

import base64
import fcntl
import hashlib
import json
import os
import socket
import struct
import time
from pathlib import Path

from wait_run import save


class AppServer:
    """Small WebSocket JSON-RPC client for the local Unix socket (stdlib only)."""

    def __init__(self, path=None, timeout=30):
        path = path or Path.home() / '.codex/app-server-control/app-server-control.sock'
        self.socket = socket.socket(socket.AF_UNIX)
        self.socket.settimeout(timeout)
        self.socket.connect(str(path))
        key = base64.b64encode(os.urandom(16)).decode()
        self.socket.sendall((
            'GET / HTTP/1.1\r\nHost: localhost\r\nUpgrade: websocket\r\n'
            'Connection: Upgrade\r\nSec-WebSocket-Version: 13\r\n'
            f'Sec-WebSocket-Key: {key}\r\n\r\n'
        ).encode())
        header = bytearray()
        while not header.endswith(b'\r\n\r\n'):
            header.extend(self.read(1))
            if len(header) > 16384:
                raise RuntimeError('Invalid local WebSocket handshake')
        expected = base64.b64encode(hashlib.sha1(
            (key + '258EAFA5-E914-47DA-95CA-C5AB0DC85B11').encode()).digest())
        if not header.startswith(b'HTTP/1.1 101 ') or expected.lower() not in header.lower():
            raise RuntimeError('Local app server WebSocket handshake failed')
        self.sequence = 0
        self.request('initialize', {'clientInfo': {'name': 'arcbench_hook', 'version': '2.0'}})
        self.send({'method': 'initialized', 'params': {}})

    def read(self, size):
        data = bytearray()
        while len(data) < size:
            chunk = self.socket.recv(size - len(data))
            if not chunk:
                raise EOFError('App server disconnected')
            data.extend(chunk)
        return bytes(data)

    def frame(self, payload, opcode=1):
        size, mask = len(payload), os.urandom(4)
        header = bytes([0x80 | opcode, 0x80 | size]) if size < 126 else (
            bytes([0x80 | opcode, 0xfe]) + struct.pack('!H', size) if size < 65536 else
            bytes([0x80 | opcode, 0xff]) + struct.pack('!Q', size))
        self.socket.sendall(header + mask + bytes(b ^ mask[i % 4] for i, b in enumerate(payload)))

    def send(self, value):
        self.frame(json.dumps(value, ensure_ascii=False).encode())

    def receive(self):
        fragments = bytearray()
        while True:
            first, second = self.read(2)
            opcode, size = first & 15, second & 127
            if size == 126:
                size = struct.unpack('!H', self.read(2))[0]
            elif size == 127:
                size = struct.unpack('!Q', self.read(8))[0]
            if size > 32 * 1024 * 1024:
                raise RuntimeError('App server frame too large')
            mask = self.read(4) if second & 128 else None
            payload = self.read(size)
            if mask:
                payload = bytes(b ^ mask[i % 4] for i, b in enumerate(payload))
            if opcode == 8:
                raise EOFError('App server closed connection')
            if opcode == 9:
                self.frame(payload, 10)
                continue
            if opcode == 10:
                continue
            fragments.extend(payload)
            if first & 128:
                return json.loads(fragments)

    def request(self, method, params):
        self.sequence += 1
        number = self.sequence
        self.send({'id': number, 'method': method, 'params': params})
        while True:
            result = self.receive()
            if result.get('id') != number:
                continue
            if 'error' in result:
                raise RuntimeError(f'{method}: {result["error"]}')
            return result['result']

    def close(self):
        self.socket.close()


def deliver(thread_id, prompt, folder, *, client_factory=AppServer, pause=time.sleep):
    # A supervisor restart can overlap an orphaned callback. Share one outbox.
    with (folder / 'wakeup.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        return _deliver(thread_id, prompt, folder, client_factory=client_factory, pause=pause)


def _deliver(thread_id, prompt, folder, *, client_factory, pause):
    """Durable outbox sent through the thread's owning server.

    A lost acknowledgement is reconciled from persisted turns before retrying.
    Starting a turn does not submit a paid ARC-Bench run.
    """
    path = folder / 'wakeup.json'
    marker = '[arcbench-hook:' + hashlib.sha256(prompt.encode()).hexdigest()[:24] + ']'
    message = marker + '\n' + prompt
    state = json.loads(path.read_text()) if path.exists() else {'status': 'pending', 'marker': marker}
    if state['status'] == 'accepted':
        return state
    while True:
        client = None
        try:
            client = client_factory()
            thread = client.request('thread/read', {'threadId': thread_id, 'includeTurns': True})['thread']
            # Reconcile an ambiguous acknowledgement, including after restart.
            for turn in thread.get('turns', []):
                if any(item.get('type') == 'userMessage' and any(
                    part.get('type') == 'text' and part.get('text', '').startswith(marker + '\n')
                    for part in item.get('content', [])) for item in turn.get('items', [])):
                    state.update(status='accepted', turn_id=turn.get('id'), reconciled=True)
                    save(path, state)
                    return state
            state.update(status='sending', sent_at=time.time())
            save(path, state)
            # The owning server accepts input for an active turn as well.
            result = client.request('turn/start', {
                'threadId': thread_id, 'input': [{'type': 'text', 'text': message}],
                'clientUserMessageId': state['marker'],
            })
            state.update(status='accepted', turn_id=result['turn']['id'], accepted_at=time.time())
            save(path, state)
            return state
        except Exception as error:
            state.update(last_error_type=type(error).__name__, last_error=str(error)[:500],
                         checked_at=time.time())
            save(path, state)
        finally:
            if client is not None:
                client.close()
        pause(30)  # Local app-server availability check, never ARC-Bench polling.
