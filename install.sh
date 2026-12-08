#!/usr/bin/env bash
# Linux Bash integration. One release pointer selects both entry points.
set -euo pipefail
umask 077
src=$(cd -- "$(dirname -- "$0")/src" && pwd -P)
base=$HOME/.local/lib/freehand-srt
bin=$HOME/.local/bin/rail
legacy=$HOME/.local/bin/freehand-srt
rc=$HOME/.bashrc.d/freehand-srt.bash
if [[ -n ${SANDBOX_RUNTIME:-}${CLAUDE_CODE_HOST_HTTP_PROXY_PORT:-}${FREEHAND_SESSION:-} ]]; then
  echo 'Install from a host shell.' >&2
  exit 1
fi
mkdir -p -- "$base/releases" "${bin%/*}" "${rc%/*}"
exec 9<"$base"
flock -x 9

# Do not overwrite unrelated tools named rail or remove an unmanaged legacy command.
if [[ -e $bin || -L $bin ]]; then
  [[ $(readlink -- "$bin" || true) == "$base/current/launch.mjs" ]] ||
    { echo "Unmanaged executable: $bin" >&2; exit 1; }
fi
remove_legacy=false
if [[ -L $legacy ]]; then
  case $(readlink -- "$legacy") in
    "$base/current/launch.mjs"|"$HOME"/.local/lib/freehand-srt-r.*/launch.mjs) remove_legacy=true ;;
  esac
fi
if [[ -e $rc || -L $rc ]]; then
  if [[ $(readlink -- "$rc" || true) != "$base/current/srt.bash" ]] && ! cmp -s "$rc" "$src/srt.bash"; then
    echo "Unmanaged shell configuration: $rc" >&2; exit 1
  fi
fi
stage=$(mktemp -d "$base/.install.XXXXXXXX")
trap 'rm -rf -- "$stage"' EXIT
mkdir "$stage/files"
install -m 600 -- "$src"/*.mjs "$src"/*.py "$src"/*.json "$src"/agent-guide.md "$src/srt.bash" "$stage/files/"
if type -P pi >/dev/null; then
  PATH=$(getconf PATH) cc -O2 -Wall -Wextra -Werror -shared -fPIC -o "$stage/files/pi-guard.so" "$src/pi-guard.c"
fi
# Pin the installed interpreter so later project-local PATH entries are ignored.
node_bin=$(type -P node)
node_bin=$(readlink -f -- "$node_bin")
case $node_bin in
  /usr/*|/opt/*|/nix/store/*|"$HOME"/.local/*) ;;
  *) echo "Install Node in a trusted system or user installation tree." >&2; exit 1 ;;
esac
if [[ $node_bin =~ [[:space:]] ]]; then echo 'Node interpreter path contains whitespace' >&2; exit 1; fi
"$node_bin" -e 'const [m,n]=process.versions.node.split(".").map(Number); process.exit(m>22 || m===22 && n>=12 ? 0 : 1)' || { echo 'Node 22.12+ required' >&2; exit 1; }
{ printf '#!%s\n' "$node_bin"; tail -n +2 "$src/launch.mjs"; } > "$stage/files/launch.mjs"
chmod 700 "$stage/files/launch.mjs"
digest=$(cd "$stage/files" && sha256sum -- * | sha256sum)
release="releases/${digest%% *}"
if [[ ! -d $base/$release ]]; then
  mv -T -- "$stage/files" "$base/$release"
elif ! diff -qr -- "$stage/files" "$base/$release"; then
  echo 'Installed release differs from its source.' >&2; exit 1
fi
link_entry() {
  local target=$1 entry=$2
  [[ $(readlink -- "$entry" || true) == "$target" ]] && return 0
  # Stage on the destination filesystem for atomic rename.
  local tmp
  tmp=$(mktemp -d "${entry%/*}/.freehand-link.XXXXXXXX")
  if ln -s -- "$target" "$tmp/link" && mv -Tf -- "$tmp/link" "$entry"; then
    rmdir -- "$tmp"
  else
    rm -rf -- "$tmp"
    return 1
  fi
}
link_entry "$release" "$base/current"
link_entry "$base/current/launch.mjs" "$bin"
link_entry "$base/current/srt.bash" "$rc"
if [[ $remove_legacy == true ]]; then rm -- "$legacy"; fi
printf 'Installed %s\n' "$bin"
