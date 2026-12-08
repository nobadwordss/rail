#!/usr/bin/env bash
# Download Rail's source archive, then delegate to its normal local installer.
set -euo pipefail

install_rail() (
  umask 077
  if [[ ${OSTYPE:-} != linux* || $EUID == 0 ]]; then
    printf '%s\n' 'Install Rail as a regular Linux user (no sudo).' >&2
    exit 1
  fi

  local ref tmp
  case $# in
    0) ref=refs/heads/main ;;
    1)
      if [[ $1 == --help || $1 == -h ]]; then
        printf '%s\n' 'Usage: bash get-rail.sh [--commit FULL_GITHUB_COMMIT_SHA]'
        exit 0
      fi
      printf '%s\n' 'Usage: bash get-rail.sh [--commit FULL_GITHUB_COMMIT_SHA]' >&2
      exit 2
      ;;
    2)
      if [[ $1 != --commit || ! $2 =~ ^[0-9a-fA-F]{40}$ ]]; then
        printf '%s\n' 'Use --commit followed by a full 40-character GitHub commit SHA.' >&2
        exit 2
      fi
      ref=$2
      ;;
    *) printf '%s\n' 'Usage: bash get-rail.sh [--commit FULL_GITHUB_COMMIT_SHA]' >&2; exit 2 ;;
  esac

  local tool
  for tool in curl tar mktemp; do
    command -v "$tool" >/dev/null || { printf 'Missing required command: %s\n' "$tool" >&2; exit 1; }
  done
  tmp=$(mktemp -d "${TMPDIR:-/tmp}/rail-install.XXXXXXXX")
  trap 'rm -rf -- "$tmp"' EXIT
  trap 'exit 130' INT
  trap 'exit 143' TERM
  trap 'exit 129' HUP

  curl -q --fail --silent --show-error --location \
    --proto '=https' --proto-redir '=https' --connect-timeout 15 --max-time 120 \
    --output "$tmp/rail.tar.gz" "https://codeload.github.com/nobadwordss/rail/tar.gz/$ref"
  mkdir "$tmp/source"
  unset TAR_OPTIONS
  tar -xzf "$tmp/rail.tar.gz" -C "$tmp/source" --strip-components=1
  [[ -f "$tmp/source/install.sh" && -d "$tmp/source/src" ]] ||
    { printf '%s\n' 'Rail source archive is incomplete.' >&2; exit 1; }
  bash "$tmp/source/install.sh"
  printf 'Verify the launcher with: %q --help\n' "$HOME/.local/bin/rail"
)

# Keep the call last so a partial script from curl cannot install anything.
install_rail "$@"
