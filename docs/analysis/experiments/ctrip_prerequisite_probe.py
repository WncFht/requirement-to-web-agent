"""Offline diagnostic replay; never included in generation feedback or task prompts.

Requires an archived Ctrip workspace and the same pinned evaluator/dependencies as
its baseline. Patches are counterfactuals, not task-independent production fixes.
"""
import argparse
import json
import os
from pathlib import Path
import subprocess
import time
import urllib.request
from zipfile import ZipFile


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('archive', type=Path)
    parser.add_argument('output', type=Path, help='new disposable workspace directory')
    parser.add_argument('--tests', type=Path, required=True)
    parser.add_argument('--dependencies', type=Path, required=True, help='application node_modules')
    parser.add_argument('--playwright-cli', type=Path, required=True)
    parser.add_argument('--clock', action='store_true', help='also approximate the public business clock')
    args = parser.parse_args()
    app = args.output.resolve()
    app.mkdir(parents=True, exist_ok=False)
    with ZipFile(args.archive) as archive:
        for entry in archive.infolist():
            path = Path(entry.filename)
            if not path.parts or path.parts[0] != 'template':
                continue
            relative = Path(*path.parts[1:])
            if entry.is_dir() or '..' in relative.parts or not relative.parts:
                continue
            if relative.parts[0] not in {'src', 'public'} and str(relative) not in {
                'server.mjs', 'app.jsx', 'style.css', 'package.json',
            }:
                continue
            target = app / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(archive.read(entry))
    (app / 'node_modules').symlink_to(args.dependencies.resolve(), target_is_directory=True)
    (app / 'official-tests').symlink_to(args.tests.resolve(), target_is_directory=True)
    path = app / 'src/Nav.jsx'
    text = path.read_text()
    changes = []
    for title, route in [('Orders', '/orders'), ('Personal center', '/profile')]:
        old = f'<button type="button" onClick={{() => {{ setAccountOpen(false); nav(\'{route}\'); }}}}>{title}</button>'
        new = f'<a href="{route}" onClick={{e => {{ e.preventDefault(); setAccountOpen(false); nav(\'{route}\'); }}}}>{title}</a>'
        if text.count(old) != 1:
            raise ValueError(f'Unexpected source for {title}; refusing an approximate patch')
        text = text.replace(old, new)
        changes.append({'before': old, 'after': new})
    path.write_text(text)
    if args.clock:
        path = app / 'server.mjs'
        text = path.read_text().replace('Date.now()', 'businessNow()').replace('new Date()', 'new Date(businessNow())')
        path.write_text("const clockStart = process.hrtime.bigint();\n"
                        "const businessNow = () => Date.parse('2026-07-19T08:00:00+08:00') + "
                        "Number(process.hrtime.bigint() - clockStart) / 1e6;\n" + text)
        changes.append({'clock': 'server epoch from public ROOT; advances from server start',
                        'limitation': 'browser evaluator resets independently; startup offset remains'})
    (app / 'changes.json').write_text(json.dumps(changes, indent=2) + '\n')
    subprocess.run(['npm', 'run', 'build'], cwd=app, check=True)
    config = {'testDir': './official-tests', 'timeout': 12000, 'expect': {'timeout': 3500},
              'workers': 4, 'retries': 0,
              'reporter': [['json', {'outputFile': 'official-replay.json'}]],
              'use': {'headless': True, 'actionTimeout': 5000}}
    with (app / 'server.log').open('w') as log:
        server = subprocess.Popen(['node', 'server.mjs'], cwd=app,
                                  env={**os.environ, 'PORT': '0', 'DATABASE_URL': str(app / 'fresh.sqlite')},
                                  stdout=log, stderr=subprocess.STDOUT)
        try:
            import re
            deadline = time.monotonic() + 10
            while True:
                match = re.search(r'Application listening at http://localhost:(\d+)', (app / 'server.log').read_text())
                if match:
                    base = 'http://127.0.0.1:' + match[1]
                    urllib.request.urlopen(base + '/api/health', timeout=1).close()
                    break
                if server.poll() is not None or time.monotonic() >= deadline:
                    raise RuntimeError('Probe application failed to start; inspect server.log')
                time.sleep(.1)
            config['use']['baseURL'] = base
            (app / 'playwright.config.cjs').write_text('module.exports=' + json.dumps(config) + ';\n')
            with (app / 'replay.log').open('w') as out:
                subprocess.run(['node', str(args.playwright_cli.resolve()), 'test'], cwd=app,
                               stdout=out, stderr=subprocess.STDOUT, timeout=600)
            print(json.dumps(json.loads((app / 'official-replay.json').read_text())['stats']))
        finally:
            server.terminate()
            server.wait(timeout=10)


if __name__ == '__main__':
    main()
