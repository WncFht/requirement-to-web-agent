"""Read final artifacts once; intended as wait_run.py's completion callback."""

import argparse
import json
from pathlib import Path, PurePosixPath
from zipfile import ZipFile


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--run', required=True)
    parser.add_argument('--out', type=Path, required=True)
    args = parser.parse_args()
    from arcbench_mcp.api import ArcBenchClient
    args.out.mkdir(parents=True, exist_ok=True)
    downloaded = args.out / 'download.json'
    if downloaded.exists():
        previous = json.loads(downloaded.read_text())
        artifact = args.out / 'artifact/.arc_adapter/trajectory.json'
        if Path(previous['path']).exists() and artifact.exists():
            print(json.dumps({'run': args.run, 'collection': 'already_completed'}))
            return
    download = ArcBenchClient().download('project_zip', args.run, args.out)
    (args.out / 'download.json').write_text(json.dumps(download, ensure_ascii=False, indent=2) + '\n')
    with ZipFile(download['path']) as archive:
        entries = [name for name in archive.namelist() if name.endswith('/.arc_adapter/trajectory.json')]
        if len(entries) != 1:
            raise ValueError('Expected exactly one agent trajectory in the archive')
        prefix = entries[0].removesuffix('.arc_adapter/trajectory.json')
        for entry in archive.infolist():
            if entry.is_dir() or not entry.filename.startswith(prefix):
                continue
            relative = PurePosixPath(entry.filename.removeprefix(prefix))
            if relative.is_absolute() or '..' in relative.parts:
                raise ValueError('Unsafe archive path')
            # Keep a separate source snapshot; the generator checkout is never changed.
            target = args.out / 'artifact' / str(relative)
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(archive.read(entry))
    print(json.dumps({'run': args.run, 'archive': download['path'],
                      'artifact': str(args.out / 'artifact')}))


if __name__ == '__main__':
    main()
