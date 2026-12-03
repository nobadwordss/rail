"""Metadata only: even the version probe must not import FreeHand internals."""
import json
import os
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path


def installed_version():
    try:
        return version('freehand-ai')
    except PackageNotFoundError:
        return 'unknown'


def installed_profile():
    actual = installed_version()
    if os.environ.get('FH_FREEHAND_VERSION') != actual:
        raise SystemExit('FreeHand changed during launch. Restart srt freehand.')
    return json.loads(Path(__file__).with_name('freehand-compat.json').read_text()).get(actual, {})


if __name__ == '__main__':
    print(installed_version())
