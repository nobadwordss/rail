"""Keep one TUI conversation per host grant cache, without changing the install.
This guard never reads a transcript and does not modify tool results.
"""
import json
import re
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from freehand_compat import installed_profile
profile = installed_profile()  # recheck before importing or patching upstream
if not profile:
    sys.exit('No verified FreeHand adapters. Restart in base SRT mode.')
from freehand import cli
if profile['undo']:
    from snapshot_git import install as install_undo
    install_undo(profile['undo'])
if 'session' not in profile['features']:
    sys.exit(cli.main())  # undo-only profile, no control channel
from freehand import ui
if 'clipboard' in profile['features']:
    from image_input import local_selection
    local_selection(ui)
import review_client
request_resume = review_client.install(ui, ui.Agent)
# FreeHand reads project instructions when composing the first turn. Supply
# the launcher's own network instructions in every new project's context.
guide = (Path(__file__).parent / 'agent-guide.md').read_text().strip()
project_context = ui.session.context_block

def context_with_network_guide(*args, **kwargs):
    context = project_context(*args, **kwargs)
    if guide in context:
        return context
    return context + '\n' + guide + '\n\n'

ui.session.context_block = context_with_network_guide
opened = False
original = ui.Interactive.open

def open_once(self, directory):
    global opened
    if opened:
        session_id = directory.name
        if (not re.fullmatch(r'\d{8}-\d{6}-[a-f0-9]+', session_id)
                or directory.resolve() != Path.home() / '.freehand' / 'sessions' / session_id):
            raise ui.session.SettingsError('Invalid session directory')
        metadata = json.loads((directory / 'session.json').read_text())
        if metadata.get('cwd') != str(Path.cwd()):
            raise ui.session.SettingsError('Start srt freehand in the original project to resume this conversation.')
        request_resume(session_id)
        raise SystemExit(75)
    opened = True
    return original(self, directory)

ui.Interactive.open = open_once
sys.exit(cli.main())
