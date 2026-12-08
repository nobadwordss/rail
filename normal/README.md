# Rail Normal Mode (experimental Linux backend)

From a standalone Git checkout, `rail freehand` launches Normal Mode with a dedicated per-project home. Public documentation and package registries do not require a per-site approval. See [the product contract](../NORMAL.md). The opt-in installer switches the managed `rail` command without removing the old release, FreeHand, its login or its conversations. Existing legacy subcommands such as `rail pi` and `rail review` continue to use the legacy installation when present.

## Try it

Prerequisites: non-root Linux with unprivileged user namespaces and seccomp, Node 22.12+, bash, bubblewrap, socat, ripgrep, Python 3, **`@anthropic-ai/sandbox-runtime@0.0.83`**, and a trusted FreeHand Python console script (tested with `uv tool install freehand-ai==0.1.3`). The launcher searches `~/.local/bin`, `/usr/local/bin`, `/usr/bin` and `/bin` for the tools. `srt` must resolve to the npm package, not a shell wrapper. Use a dedicated launcher checkout outside the project that FreeHand edits. The example assumes Rail was cloned at `$HOME/rail`:

```sh
# Once, from your trusted normal-mode checkout:
python3 -I normal/install.py
# From your home terminal or a standalone Git project:
rail freehand
# Optional checks: rail freehand doctor, rail freehand --version
# To continue later: rail freehand --resume
```

Starting in `~` creates or reuses Rail's private `~/RailWorkspace` project and prints its path; it never grants access to your whole home. Existing standalone projects still use their own working directory. An unrelated file, directory or symlink named `~/RailWorkspace` is not adopted or overwritten.

**Authentication:** this preview supports a host-provided `OPENAI_API_KEY`, not importing your ChatGPT sign-in. Supply it through your usual trusted host secret manager, not a project file, command argument, or FreeHand's interactive login. Real keys are not required for tests. When a key is present SRT terminates TLS in the host process and substitutes the masked key for requests to `api.openai.com` only. Do not enter another secret in the sandbox. A child can still consume the model account by using the placeholder with the allowed provider; this is not a spending limit. TLS-pinned clients may not work in credentialed mode. Other provider credentials and private package feeds are intentionally not forwarded.

**Storage:** the physical workspace path selects a private `~/.rail-normal/<sha256>/` which persists the session, HOME and package caches. Moving the checkout gives it a new state directory. This directory is writable by project code and is not trusted by the host. Delete only the matching directory after closing all of its sessions to forget that workspace. The actual host home is hidden except for the workspace, its Rail state, the necessary FreeHand/Python install and SRT helpers. System files outside the home are not generally read-denied. Do not place secrets in the workspace. Top-level `.git` is read-only; staging, committing, pushing and reviewing changes are host operations. Do not run unreviewed project code on the host. With no key, public DNS names on TCP 443 are allowed, not validated as HTTPS content. An existing upstream proxy is unsupported; no silent fallback.

**Scope:** no production claims for hostile workloads. Linux development preview only; macOS and native Windows refuse to run. Command: `run -- COMMAND [ARG...]` uses the same sandbox as `freehand`. `doctor` checks permissions, Unix sockets and inherited auth channels; it is not an end-to-end network, login, or resume test.

## Verify

The launcher requires a standalone checkout (not linked worktrees, not inside the Rail checkout). Each project gets private scratch space; `/tmp/claude` is not shared. SRT and its host-side proxy helpers are trusted components; those helpers may inherit the host API key. The mask protects it from the sandboxed workload, not from host software. Relocated known authentication stores that overlap required read grants cause startup to fail.

```sh
node --test normal/*.test.mjs
python3 -B normal/test-boundary.py --online     # official Python docs and public npm package; dummy credential
python3 -B normal/test-session.py              # actual FreeHand edit, test and resume; local scripted provider
python3 -B normal/bench.py --cwd /path/to/separate/git/project --expect-version 0.1.3
```

Without `--online` the boundary checks need no public downloads. The test creates a disposable ordinary Git project and removes its Rail state. No install, daemon, telemetry, model call, or new npm dependencies for Rail itself. The separately installed SRT and FreeHand are runtime dependencies, not included in launcher-size figures.
