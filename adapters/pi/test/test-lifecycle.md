# Native Pi 1.8.0 TUI continuity — Fedora

**Final launcher qualification:** the baseline below originally passed with a healthy hot reload. The released preview takes the narrower route: `/reload` terminates with exit 75 *before* the guard unloads; the lifecycle test now starts a fresh process with `--continue` and then dispatches the second turn. All five stages passed with this change. The public launcher separately pins stock per-project session storage: `test/pi_public.py` checks that a conflicting project `sessionDir` receives no files. The original observations below explain these two changes.

**Pass for a healthy, same-workspace session; not a host-wide sandbox certification.** On Fedora 45 the installed stock Pi managed executable, actual `adapters/pi/normal.mjs`, actual Normal Core and SRT completed the following loop without installing anything or contacting a hosted model. Reproduce from the checkout with Fedora's `/usr/bin/python3` and existing `pexpect`, Git and SRT:

```sh
PI_TEST_BIN="$(command -v pi)" /usr/bin/python3 -I -B adapters/pi/test/lifecycle_pi.py
```

The test creates a disposable plain Git project under the account home (Core's admission requirement), sibling synthetic HOME/profile, a literal fixture API key, and a loopback HTTP SSE server. It does not copy the user's environment. Each PTY starts with these exact base arguments:

```sh
"$PI_TEST_BIN" --offline --no-extensions --no-builtin-tools --tools rail_bash \
  --no-mcp --no-skills --no-themes --no-prompt-templates --no-context-files \
  --no-approve -e "$CHECKOUT/adapters/pi/normal.mjs"
```

`$CHECKOUT` is the canonical Rail checkout, not the test project. First dispatch with no additional arguments; then type `/reload`, wait for Pi's completion message, dispatch again, and `/quit`. Reopen in three separate processes with `--continue`, `--session <absolute synthetic session.jsonl>`, and `--resume` (select the only current-project entry using Return). No `--session-dir`, model override, or second extension was required.

Across five turns the fixture accepted ten local requests; every request declared **only `rail_bash`**, omitted the fixture AGENTS.md marker and selected the fixture model. Each turn returned its own successful tool output, wrote exact stdin to a distinct workspace file and could not read a host-readable synthetic auth file. All previous completion markers were present after each transition; all five were persisted to the same JSONL. A real TUI `!touch` at each stage recorded an explicit refusal and exit 1 with no target created. After initial dispatch we introduced a harmless `.pi/extensions/inert.js`: a Linux inotify watch observed **no opens** on that file through reload and reopen. This is evidence about that file and those routes, not every automatic host operation. No exploit or untrusted shell script was tested.

## Release limits and gates

* **Pin a trusted session location for a public launcher** (or refuse project/session directory overrides). The shipped 1.8.0 `docs/security.md`, “Understand project trust”, explicitly excludes the initial `sessionDir` lookup from the trust gate; `dist/main.js:601–610` gives an explicit `--session-dir` precedence over environment and project settings. Session data can contain tool results; `--no-approve` alone is not a private session-storage guarantee. The tested project did not set `sessionDir`.
* **Do not promise fail-closed user shell on broken reload without a separate guarantee.** See `dist/core/agent-session.js:3138–3174` (old runner invalidated and rebuilt), `dist/core/resource-loader.js:425–436` (load diagnostics), and `dist/modes/interactive/interactive-mode.js:6120–6180` (handler exception aborts, but no result selects ordinary execution). `docs/extensions.md`, `session_shutdown`, documents cleanup, not a veto. We tested successful re-registration, not loss of the trusted extension. Keep the trusted checkout immutable for the TUI lifetime and address/qualify failure handling before advertising a protected TUI.
* **Host helper trust still matters.** Static inspection: `dist/core/footer-data-provider.js:48–72` invokes host `git symbolic-ref` with fixed arguments, no command string; launcher PATH must be trusted. `dist/core/resolve-config-value.js:116–128,161–201` separately executes command-valued provider settings in a host shell on Linux. `user_bash` does not mediate those; a user-configured helper referring to project files cannot be treated as confined. Only literal synthetic provider credentials were used. These are not evidence of automatic execution of the inert project extension or of replaying a saved shell command.
* Scope is a normal exit and the same unchanged checkout/workspace. No claims about other Pi versions, package installs, full native profile contents, OAuth refresh, arbitrary session imports, cross-workspace switching, `/new`/`/fork`, startup migrations, external editors or every built-in UI action. Do not pass arbitrary Pi options or promise process-wide isolation on this evidence.
