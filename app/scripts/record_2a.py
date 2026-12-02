"""Append-only 2A verification recorder. Every child gets explicit public paths."""
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import time

APP=Path(__file__).resolve().parents[1]
REPO=APP.parent
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def write(p,d):p.parent.mkdir(parents=True,exist_ok=True);p.write_text(json.dumps(d,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
def sources():
    result={}
    for rel in ('backend','frontend/src','importer','tests','scripts','docs'):
        for p in (APP/rel).rglob('*'):
            if p.is_file() and '__pycache__' not in p.parts and p.suffix in ('.py','.ts','.vue','.cjs','.json','.md','.txt','.css'):
                result[p.relative_to(REPO).as_posix()]=sha(p)
    for p in (REPO/'AGENTS.md',REPO/'PLANS.md',APP/'frontend/package.json',APP/'frontend/package-lock.json'):
        result[p.relative_to(REPO).as_posix()]=sha(p)
    return dict(sorted(result.items()))
def main():
    sys.stdout.reconfigure(encoding='utf-8',errors='replace')
    root=Path(sys.argv[1]).resolve();label=sys.argv[2];command=sys.argv[3:]
    if command and command[0]=='--':command=command[1:]
    if not root.is_relative_to(APP/'artifacts/2a-implementation') or not root.is_dir():raise ValueError('existing isolated 2A run required')
    if not label.replace('-','').replace('_','').isalnum():raise ValueError('safe label required')
    folder=root/'rounds'/label;folder.mkdir(parents=True,exist_ok=False)
    if (APP/command[0]).is_file():command[0]=str((APP/command[0]).resolve())
    env=dict(os.environ,DATABASE_URL='sqlite:///'+(folder/'process.db').as_posix(),IMAGE_ROOT=(folder/'images').as_posix(),
        NOTES_ROOT=(REPO/'examples/notes').as_posix(),NOTES_SYNC_CONFIG=(APP/'importer/notes.json').as_posix(),
        BANK_SNAPSHOT=(REPO/'examples/bank.json').as_posix(),RUN_PRIVATE_BASELINE_TESTS='0',
        PYTHONIOENCODING='utf-8',PYTHONUTF8='1',PYTHONDONTWRITEBYTECODE='1',LLM_API_KEY='',LLM_MODEL='',LLM_BASE_URL='http://127.0.0.1:1/v1')
    env.pop('PROJECT_LINKS_FILE',None)
    write(folder/'inventory-before.json',dict(sources=sources()))
    t0=time.perf_counter();started=datetime.now(timezone.utc).isoformat()
    with (folder/'stdout.txt').open('wb') as out,(folder/'stderr.txt').open('wb') as err:
        try:result=subprocess.run(command,cwd=APP,env=env,stdout=out,stderr=err)
        except OSError as e:err.write(str(e).encode());result=subprocess.CompletedProcess(command,127)
    write(folder/'command.json',dict(run_id=root.name+'/'+label,command=command,cwd=str(APP),started_at=started,seconds=time.perf_counter()-t0,exit_code=result.returncode,
        environment={k:env[k] for k in ('DATABASE_URL','IMAGE_ROOT','NOTES_ROOT','NOTES_SYNC_CONFIG','BANK_SNAPSHOT','RUN_PRIVATE_BASELINE_TESTS')},
        external_model_calls_disabled=True,model=None,prompt=None,random='none; identity IDs archived',performance_experiment=False,
        C4='2d73a6e1f5c61109c5b44c6ac43d0bb770682240498fdbfa29b7e626fac8a8e0'))
    write(folder/'inventory-after.json',dict(sources=sources(),files={p.relative_to(folder).as_posix():dict(bytes=p.stat().st_size,sha256=sha(p)) for p in folder.rglob('*') if p.is_file() and p.name!='inventory-after.json'}))
    print(json.dumps(dict(label=label,exit_code=result.returncode),ensure_ascii=False));print((folder/'stdout.txt').read_text(encoding='utf-8',errors='replace')[-3000:])
    if result.returncode:print((folder/'stderr.txt').read_text(encoding='utf-8',errors='replace')[-1800:])
    sys.exit(result.returncode)
if __name__=='__main__':main()
