"""Install a per-run launchd watcher that restarts after an unexpected exit."""

import argparse
import json
import os
import plistlib
import subprocess
import sys
from pathlib import Path


def install(run_id, out, thread_id, python=sys.executable):
    control = Path(__file__).resolve().parent
    out = Path(out).resolve()
    out.mkdir(parents=True, exist_ok=True)
    label = f'local.arcbench.watch.{run_id}'
    domain = f'gui/{os.getuid()}'
    plist = Path.home() / 'Library/LaunchAgents' / (label + '.plist')
    plist.parent.mkdir(parents=True, exist_ok=True)
    service_dir = Path.home() / '.local/state/arcbench-watchers' / run_id
    service_dir.mkdir(parents=True, exist_ok=True)
    command = [str(python), str(control / 'watch_run.py'), '--run', run_id, '--out', str(out),
               '--on-complete', str(python), str(control / 'resume_exploration.py'),
               '--run', run_id, '--out', str(out), '--thread', thread_id]
    config = {
        # launchd cannot reliably chdir/open its stdio inside macOS Downloads.
        # Absolute script/artifact paths still refer to the original checkout.
        'Label': label, 'ProgramArguments': command, 'WorkingDirectory': str(Path.home()),
        'RunAtLoad': True, 'KeepAlive': {'SuccessfulExit': False}, 'ThrottleInterval': 60,
        'ProcessType': 'Background',
        'StandardOutPath': str(service_dir / 'listener.log'),
        'StandardErrorPath': str(service_dir / 'listener.log'),
        'EnvironmentVariables': {
            'PYTHONPATH': '/Users/fanghaotian/Downloads/arcbench-mcp',
            'PATH': os.environ.get('PATH', '/usr/bin:/bin'),
        },
    }
    # Only replace this task's watcher; never restart the Codex app server.
    subprocess.run(['launchctl', 'bootout', f'{domain}/{label}'], capture_output=True)
    plist.write_bytes(plistlib.dumps(config))
    plist.chmod(0o600)
    subprocess.run(['launchctl', 'bootstrap', domain, str(plist)], check=True, capture_output=True)
    result = {'label': label, 'domain': domain, 'plist': str(plist), 'command': command,
              'log': str(service_dir / 'listener.log')}
    (out / 'watcher-service.json').write_text(json.dumps(result, indent=2) + '\n')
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
