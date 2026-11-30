"""Local evidence recorder: explicit isolated paths, append-only runs, no app imports."""
import argparse
from datetime import datetime, timezone
import hashlib
import importlib.metadata
import json
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys
import time
from uuid import uuid4

APP = Path(__file__).resolve().parents[1]
REPO = APP.parent


def write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def sources():
    result = subprocess.run(['git', '-c', 'safe.directory=' + REPO.as_posix(), '-C', str(REPO),
                             'ls-files', '-co', '--exclude-standard', '-z'], capture_output=True, check=True)
    return {name: sha(REPO / name) for name in sorted(set(result.stdout.decode().split('\0')) - {''})
            if (REPO / name).is_file()}


def inventory(folder, label):
    write(folder / ('inventory-' + label + '.json'), dict(sources=sources(), files={
        p.relative_to(folder).as_posix(): dict(bytes=p.stat().st_size, sha256=sha(p))
        for p in folder.rglob('*') if p.is_file() and not p.name.startswith('inventory-')
        and p.suffix not in ('.db', '.db-wal', '.db-shm')
    }))


def main():
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')
    parser = argparse.ArgumentParser()
    parser.add_argument('action', choices=['init', 'run', 'inventory', 'seal'])
    parser.add_argument('--root', type=Path)
    parser.add_argument('--label', default='manual')
    args, command = parser.parse_known_args()
    if args.action == 'init':
        folder = APP / 'artifacts/1c' / (datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ-') + uuid4().hex[:8])
        folder.mkdir(parents=True)
        before = sources()
        write(folder / 'source-before.json', before)
        for name in before:
            target = folder / 'source-before' / name
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(REPO / name, target)
        write(folder / 'environment-before.json', dict(python=sys.version, executable=sys.executable,
              platform=platform.platform(), packages=dict(sorted((d.metadata['Name'], d.version)
              for d in importlib.metadata.distributions())), concurrency=1, fuzz=False, random='none'))
        old = {p.relative_to(APP / 'artifacts').as_posix(): sha(p) for p in (APP / 'artifacts').rglob('*')
               if p.is_file() and not p.is_relative_to(folder) and p.suffix not in ('.db-wal', '.db-shm')}
        write(folder / 'old-artifacts-before.json', old)
        inventory(folder, 'before')
        print(folder.as_posix())
        return
    if args.root is None:
        parser.error('--root required')
    folder = args.root.resolve()
    if not folder.is_relative_to(APP / 'artifacts/1c') or not folder.is_dir():
        parser.error('existing isolated 1c run required')
    if args.action == 'run':
        if command and command[0] == '--': command = command[1:]
        if command and (APP / command[0]).is_file():
            command[0] = str((APP / command[0]).resolve())
        log = folder / 'logs' / args.label
        if any(log.with_suffix(s).exists() for s in ('.json', '.stdout.txt', '.stderr.txt')):
            raise FileExistsError(log)
        log.parent.mkdir(exist_ok=True)
        env = dict(os.environ, DATABASE_URL='sqlite:///' + (folder / 'isolated-process.db').as_posix(),
                   PYTHONIOENCODING='utf-8', PYTHONUTF8='1', RUN_PRIVATE_BASELINE_TESTS='0')
        start = datetime.now(timezone.utc).isoformat()
        t0 = time.perf_counter()
        with log.with_suffix('.stdout.txt').open('wb') as out, log.with_suffix('.stderr.txt').open('wb') as err:
            try:
                result = subprocess.run(command, cwd=APP, env=env, stdout=out, stderr=err)
            except OSError as error:
                err.write(str(error).encode('utf-8'))
                result = subprocess.CompletedProcess(command, 127)
        write(log.with_suffix('.json'), dict(command=command, cwd=str(APP), database_url=env['DATABASE_URL'],
              started_at=start, seconds=time.perf_counter()-t0, exit_code=result.returncode))
        inventory(folder, args.label)
        print(json.dumps(dict(label=args.label, exit_code=result.returncode, log=str(log)), ensure_ascii=True))
        print(log.with_suffix('.stdout.txt').read_text(encoding='utf-8', errors='replace')[-4500:])
        if result.returncode: print(log.with_suffix('.stderr.txt').read_text(encoding='utf-8', errors='replace')[-2500:])
        sys.exit(result.returncode)
    inventory(folder, args.label)
    if args.action == 'seal':
        write(folder / 'manifest.json', dict(run_id=folder.name, unit='1C', status='submitted',
              files={p.relative_to(folder).as_posix(): sha(p) for p in folder.rglob('*')
                     if p.is_file() and p.name not in ('manifest.json', 'checksums.sha256')}))
        lines = [sha(p) + '  ' + p.relative_to(folder).as_posix() for p in sorted(folder.rglob('*'))
                 if p.is_file() and p.name != 'checksums.sha256']
        (folder / 'checksums.sha256').write_text('\n'.join(lines) + '\n', encoding='utf-8')
        print('checksums.sha256 ' + sha(folder / 'checksums.sha256'))


if __name__ == '__main__':
    main()
