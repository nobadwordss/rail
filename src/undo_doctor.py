"""Test the real snapshot engine in the final sandbox, not the person's worktree."""
import os
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
sys.path.insert(0,str(Path(__file__).resolve().parent))
from freehand_compat import installed_profile
profile = installed_profile()
if not profile:
    print('SKIP: native /undo is unverified; no FreeHand internals tested or patched.')
    sys.exit(0)
from snapshot_git import install
install(profile['undo'])
from freehand.snapshots import Snapshots
with TemporaryDirectory(prefix='.fh-undo-check-',dir=Path.home()/'.freehand') as tmp:
    root=Path(tmp);os.environ['FREEHAND_HOME']=str(root/'state');(root/'session').mkdir();work=root/'repo';work.mkdir()
    p=work/'note';p.write_text('before');snap=Snapshots(root/'session',work);ref=snap.checkpoint('doctor')
    if not ref:sys.exit('FAIL checkpoint: '+str(snap.disabled))
    p.write_text('after');snap.restore(ref)
    if p.read_text()!='before':sys.exit('FAIL restore')
    print('PASS: FreeHand checkpoint and restore in an isolated scratch repository.')
