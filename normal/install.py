#!/usr/bin/env python3
"""Install Normal Mode as the user's rail command, preserving a managed legacy CLI."""
import fcntl
import hashlib
import os
from pathlib import Path
import re
import shlex
import shutil
import subprocess
import sys
import tempfile


def install():
    if sys.platform != 'linux' or os.getuid() == 0:
        raise ValueError('Use a non-root Linux account.')
    os.umask(0o077)
    home=Path.home().resolve(); base=home/'.local/lib/rail-normal'; bindir=home/'.local/bin'
    src=Path(__file__).resolve().parents[1]
    node=shutil.which('node',path='/usr/local/bin:/usr/bin:/bin')
    if not node: raise ValueError('Install system Node 22.12+ first.')
    node=str(Path(node).resolve())
    v=subprocess.check_output([node,'--version'],text=True,env={'PATH':'/usr/bin:/bin'}).strip()
    if not re.match(r'^v\d+\.\d+\.\d+',v) or tuple(map(int,v[1:].split('.')[:2])) < (22,12): raise ValueError('Node 22.12+ required.')
    for d in [bindir,base]:
        d.mkdir(parents=True,exist_ok=True)
        if d.resolve()!=d or d.stat().st_uid!=os.getuid() or d.stat().st_mode & 0o022: raise ValueError(f'Unsafe install directory: {d}')
    cli=bindir/'rail'; legacy=home/'.local/lib/freehand-srt/current/launch.mjs'
    files={n:(src/n).read_bytes() for n in ['normal/paths.mjs','normal/policy.mjs','core/exec.mjs','src/layout.mjs','src/upstream-versions.json','adapters/pi/launch.mjs','adapters/pi/normal.mjs','adapters/pi/adapter.mjs']}
    q=shlex.quote
    # No implicit fallback to either legacy agent. Keep explicit read-only review utilities.
    template=f'''#!/bin/sh
unset NODE_OPTIONS NODE_PATH NODE_COMPILE_CACHE
case "${{1:-}}" in
  pi) shift; RAIL_SOURCE_ROOT={q(str(src))}; export RAIL_SOURCE_ROOT; exec {q(node)} @ENTRY@ "$@" ;;
  freehand) printf '%s\\n' 'rail freehand: native login with isolated tools is not supported by this adapter yet. No agent started; no API-key fallback.' >&2; exit 78;;
  ''|-h|--help) printf '%s\\n' 'Rail Normal Mode (Fedora): rail pi [--continue | --resume] [-p "message"]' 'FreeHand: native tool isolation not yet supported.';;
  review|github) if [ -f {q(str(legacy))} ]; then exec {q(node)} {q(str(legacy))} "$@"; fi; exit 2;;
  *) printf '%s\\n' 'Unknown command. Try rail --help.' >&2; exit 2;;
esac
'''
    digest=hashlib.sha256(template.encode()+b'\0'+b'\0'.join(n.encode()+b'\0'+b for n,b in sorted(files.items()))).hexdigest()
    release=base/digest; files['rail']=template.replace('@ENTRY@',q(str(release/'adapters/pi/launch.mjs'))).encode()
    with (base/'.install.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX)
        if os.path.lexists(cli):
            target=Path(os.readlink(cli)) if cli.is_symlink() else None
            managed=target is not None and target.name=='rail' and target.parent.parent==base and re.fullmatch('[0-9a-f]{64}',target.parent.name)
            if target!=legacy and not managed: raise ValueError(f'Not replacing unrelated executable: {cli}')
        if not release.exists():
            with tempfile.TemporaryDirectory(dir=base) as tmp:
                stage=Path(tmp)/'files'; stage.mkdir()
                for n,b in files.items():
                    p=stage/n; p.parent.mkdir(parents=True,exist_ok=True); p.write_bytes(b); p.chmod(0o700 if n=='rail' else 0o600)
                stage.rename(release)
        if release.is_symlink() or any((release/n).is_symlink() or (release/n).read_bytes()!=b for n,b in files.items()): raise ValueError('Installed release differs from source')
        with tempfile.TemporaryDirectory(dir=bindir) as tmp:
            link=Path(tmp)/'rail'; link.symlink_to(release/'rail'); os.replace(link,cli)
    print(f'Installed {cli} (Normal Mode); FreeHand and user data were not changed.')

if __name__=='__main__':
    try: install()
    except (OSError,ValueError,subprocess.SubprocessError) as exc: sys.exit(f'rail install: {exc}')
