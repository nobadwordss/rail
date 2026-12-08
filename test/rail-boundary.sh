#!/usr/bin/env bash
# Real SRT smoke test. Uses a temporary HOME and a fake console entry, never model credentials.
set -euo pipefail
[[ $(id -u) != 0 ]] || { echo 'Run as a non-root Linux user.' >&2; exit 1; }
src=$(cd -- "$(dirname -- "$0")/.." && pwd -P)
scratch=$(mktemp -d "${RAIL_TEST_ROOT:-$HOME}/rail-boundary.XXXXXXXX")
trap 'rm -rf -- "$scratch"' EXIT
export HOME="$scratch/home"
export XDG_RUNTIME_DIR="$scratch/run"
mkdir -m 700 "$HOME" "$XDG_RUNTIME_DIR"
mkdir -p "$HOME"/{.local/bin,.freehand,.ssh} "$scratch/repo"
export PATH="$HOME/.local/bin:$PATH"
# Only the fixture's real SRT may be selected. Installing with a temporary HOME does not change the user's setup.
pin=$(node -p 'require(process.argv[1]).srt' "$src/src/upstream-versions.json")
npm install --no-audit --no-fund --prefix "$HOME/.local" --global "@anthropic-ai/sandbox-runtime@$pin"
"$src/install.sh"
printf '%s\n' 'fixture only, not a credential' > "$HOME/.ssh/rail-fixture"
printf '%s\n' 'outside workspace' > "$scratch/outside"
git -C "$scratch/repo" init -q

fixture="$HOME/.local/bin/freehand"
cat > "$fixture" <<'PY'
#!/usr/bin/python3
import errno
import os
from pathlib import Path
from urllib.error import URLError
from urllib.request import urlopen

def must_deny(operation, label):
    try:
        operation()
    except OSError as exc:
        if exc.errno in (errno.EACCES, errno.EPERM, errno.ENOENT, errno.EROFS):
            return
        raise
    raise AssertionError(f"{label}: unexpectedly allowed")

# Reading an empty masked stub is also a valid denial of the original content.
try:
    secret = (Path.home() / ".ssh/rail-fixture").read_bytes()
except OSError as exc:
    if exc.errno not in (errno.EACCES, errno.EPERM, errno.ENOENT, errno.ENOTDIR):
        raise
else:
    assert not secret, "fixture credential contents visible"

must_deny(lambda: Path("../outside").write_text("unexpected"), "outside write")
must_deny(lambda: Path(".git/config").write_text("unexpected"), "Git config write")
Path("workspace-ok").write_text("ok")
try:
    urlopen("https://rail-denial.invalid", timeout=10).close()
except URLError:
    pass
else:
    raise AssertionError("unexpected network access")
status = Path(os.environ["FH_SRT_STATUS"]).read_text()
assert "rail-denial.invalid:443" in status, "no explicit SRT allowlist denial recorded"
print("PASS: fixture reads, outside writes and unlisted network blocked; workspace write works.")
PY
chmod 700 "$fixture"
# Unrelated parent proxies aren't an input to this smoke test.
unset HTTP_PROXY HTTPS_PROXY ALL_PROXY http_proxy https_proxy all_proxy CLAUDE_CODE_HOST_HTTP_PROXY_PORT CLAUDE_CODE_HOST_SOCKS_PROXY_PORT
cd "$scratch/repo"
rail freehand doctor
rail freehand
test "$(cat ../outside)" = 'outside workspace'
test "$(cat workspace-ok)" = ok
git config --local --list >/dev/null
