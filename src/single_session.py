"""Keep one TUI conversation per host grant cache, without changing the install.
This guard never reads a transcript and does not modify tool results.
"""
import json
import re
import sys
from pathlib import Path
from importlib.metadata import version
from freehand import cli, ui

if version('freehand-ai') != '0.1.1':
    sys.exit('Review the TUI lifecycle before using this FreeHand version.')
sys.path.insert(0, str(Path(__file__).resolve().parent))
import snapshot_git
snapshot_git.install()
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
