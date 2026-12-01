"""Register a run with one launchd-managed watcher service shared by all runs."""

import argparse
import json
import os
import plistlib
import subprocess
import sys
from pathlib import Path

from wait_run import save
from watch_service import STATE, register

LABEL = 'local.arcbench.watch-service'


def ensure_service(python=sys.executable):
    control = Path(__file__).resolve().parent
    domain = f'gui/{os.getuid()}'
    plist = Path.home() / 'Library/LaunchAgents' / (LABEL + '.plist')
    plist.parent.mkdir(parents=True, exist_ok=True)
    STATE.mkdir(parents=True, exist_ok=True)
    command = [str(python), str(control / 'watch_service.py'), '--state', str(STATE)]
    config = {
        'Label': LABEL, 'ProgramArguments': command, 'WorkingDirectory': str(Path.home()),
        'RunAtLoad': True, 'KeepAlive': True, 'ThrottleInterval': 60,
        'ProcessType': 'Background',
        'StandardOutPath': str(STATE / 'service.log'),
        'StandardErrorPath': str(STATE / 'service.log'),
        'EnvironmentVariables': {
            'PYTHONPATH': '/Users/fanghaotian/Downloads/arcbench-mcp',
            'PATH': os.environ.get('PATH', '/usr/bin:/bin'),
        },
    }
    loaded = subprocess.run(['launchctl', 'print', f'{domain}/{LABEL}'], capture_output=True)
    if loaded.returncode == 0:
        if not plist.exists() or plistlib.loads(plist.read_bytes()) != config:
            raise RuntimeError('Shared watcher configuration changed; explicitly restart after checking active runs')
    else:
        plist.write_bytes(plistlib.dumps(config))
        plist.chmod(0o600)
        subprocess.run(['launchctl', 'bootstrap', domain, str(plist)], check=True, capture_output=True)
    return {'label': LABEL, 'domain': domain, 'plist': str(plist), 'command': command,
            'log': str(STATE / 'service.log'), 'mode': 'shared-process', 'registry': str(STATE / 'runs')}


def install(run_id, out, thread_id, python=sys.executable):
    out = Path(out).resolve()
    out.mkdir(parents=True, exist_ok=True)
    register(STATE, run_id, out, thread_id)
    result = ensure_service(python)
    save(out / 'watcher-service.json', result)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--run', required=True)
    parser.add_argument('--out', type=Path, required=True)
    parser.add_argument('--thread', required=True)
    args = parser.parse_args()
    print(json.dumps(install(args.run, args.out, args.thread)))


if __name__ == '__main__':
    main()
