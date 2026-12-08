#!/usr/bin/env python3
"""Compare stock Pi's own offline provider/model selection with an explicit extension.
This is a host-side identity smoke test, NOT a proof of tool isolation, an active
subscription, native token refresh or provider availability. Does not read auth
contents, send prompts, install extensions or replace the user's agent directory.
Use a trusted source path and an ordinary disposable Git project.
"""
import argparse, json, os, shutil, subprocess
from pathlib import Path


def identity(pi, cwd, extension=None):
    args=[pi,'--offline','--mode','rpc','--no-session','--no-extensions','--no-builtin-tools','--no-mcp','--no-skills','--no-themes','--no-prompt-templates','--no-context-files']
    if extension: args.extend(['-e',str(extension)])
    response=subprocess.run(args,cwd=cwd,input=json.dumps({'type':'get_state','id':'model-state'})+'\n',text=True,capture_output=True,timeout=30,check=True)
    if extension and ('failed to load extension' in response.stderr.lower() or 'error loading extension' in response.stderr.lower()): raise RuntimeError('Pi reported an extension error')
    replies=[json.loads(line) for line in response.stdout.splitlines() if line.startswith('{')]
    hits=[r for r in replies if r.get('id')=='model-state' and r.get('success')]
    if len(hits)!=1: raise RuntimeError('No unique successful RPC response')
    model=hits[0]['data'].get('model') or {}; pair=(model.get('provider'),model.get('id'))
    if not all(pair): raise RuntimeError('No selected model in native profile')
    return pair


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--extension',type=Path);p.add_argument('--cwd',type=Path,required=True);a=p.parse_args();pi=shutil.which('pi')
    if not pi: p.error('pi not on PATH')
    if a.extension and not a.extension.is_file():p.error('extension path not found')
    auth=Path(os.environ.get('PI_CODING_AGENT_DIR') or Path.home()/'.pi/agent')/'auth.json'
    def metadata():
        try: s=auth.stat(); return s.st_dev,s.st_ino,s.st_size,s.st_mtime_ns
        except FileNotFoundError: return None
    before=metadata(); native=identity(pi,a.cwd)
    if a.extension and identity(pi,a.cwd,a.extension.resolve())!=native: raise RuntimeError('Selected model or provider changed')
    if metadata()!=before: raise RuntimeError('Native auth store metadata changed')
    print('PASS: native provider/model '+('unchanged with extension' if a.extension else 'available (stock control)')+'; native auth file metadata unchanged; no model call.')

if __name__=='__main__': main()
