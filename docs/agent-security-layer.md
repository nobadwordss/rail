# Rail — A security layer for coding agents.

Keep your agent. Keep your authentication. Limit its blast radius.

**Implementation update:** the branch installer now packages a Fedora `rail pi` Normal launcher for managed Pi 1.8.0; `rail freehand` explicitly refuses unsupported native tool isolation. See [the current launch contract](../normal/README.md). The design history and probe-only results below describe earlier stages, not the current installer's dispatch table.

## Decision

Put the model's **tools**, not the whole agent, behind SRT. A supported adapter starts the stock agent with its original auth storage, model selection, provider and session handling. The agent uses those itself; Rail must not import, copy, exchange, refresh, mask or inject provider tokens. The Core receives a fixed mode, a validated project root, a tool operation and its data — never the host's credential-bearing environment. Auto-review is not on this path. Do not change the installed default until the adapter qualifies.

## Why the first prototype lost native authentication

Baseline: remote `main` at `82cab0b`; the local comparison ends at `149a9d9`. `git diff --quiet origin/main...149a9d9 -- src test install.sh get-rail.sh` returned success: the existing implementation was not rewritten. The branch instead added `normal/`, its own installer and tests. The two `rail freehand` commands mean different things depending on which launcher is installed.[1]

| Path | Where model and tools run | What happens to sign-in |
|---|---|---|
| `main`, `src/sandbox.mjs` / `src/config.mjs` | Same sandbox; restrict destinations to OpenAI auth/model hosts | Real `~/.freehand` is shared with children. Stock sign-in is possible by design, but the tool/auth separation required here is absent. |
| Preview, `normal/rail.mjs` | Still the same sandbox, now with public egress | Changes `HOME` and `FREEHAND_HOME` to a per-project directory, supplies a read-only signed-out JSON store, and discards the host environment. A host OpenAI API key is a separate SRT credential-masking path. These are deliberate semantics, not a permissions bug. |
| Legacy Pi, `src/pi-bootstrap.mjs` / `src/pi-profile.mjs` | Custom bootstrap, profile and network adapter | Reads a synthetic credential, replaces `fetch` and has a dedicated public-read review channel. Do not make this the basis of native Pi auth; retain only reusable boundary tests and general SRT code. |
| New direction | Stock host agent; each model tool operation goes through the same Core | No model/provider/auth shim and no preference for any one model. Tools cannot read the agent's auth store, private session/config files, other projects' data, or authentication sockets. |

Choosing a different permission for the synthetic `auth.json` cannot restore native sign-in and tool credential isolation simultaneously. Do not patch FreeHand, import ChatGPT refresh tokens, or expose the real store to shell children.

## Agent integration choices

**Pi first.** Pi 1.8.0 documents execution overrides for built-ins and a separate `user_bash` handler; `--no-builtin-tools`, `--no-extensions` and `--no-mcp` exist in the installed CLI. Implement or disable every active execution surface. Wrapping Bash alone leaves read/write/edit on the host. `grep`'s operations interface does not move its actual search off the host: use a whole-tool implementation or leave it disabled. `!` and `!!` have a separate dispatch path. Extension registration is not itself an OS sandbox. Unreviewed host extensions, MCP servers, host-side command expansion and optional tools must not be presented as protected.[4]

**FreeHand second.** As of December 8, 2026, PR #231 is open and unmerged (head `5a6d8d8`). Its `attach()` assigns `agent.bash_runner` and constructs its own supported backends; that is not evidence of a published external SRT backend registration API. The PR includes an MCP bridge with its own access implications. Do not install the PR, monkey-patch FreeHand, or equate `--sandbox-network full` with Rail Normal. The installed 0.1.3 CLI does not advertise `--sandbox`. Gate future support on an actual compatible release, all tool paths and Fedora tests, not merely on the PR merging.[2][3]

## Policy contract (targets, not a release claim)

| Tool policy | Normal (default target) | Medium | Strict |
|---|---|---|---|
| Public egress | Public HTTPS for docs, packages and tool dependencies without per-site approval; document unsupported protocols | Explicit destinations only, no interactive default exception | None |
| Project files | Read/write | Read/write | Read only |
| Local Git commits | Target: unsigned commit to a disposable branch with hooks/config and host credentials protected | Same unless configured otherwise | No |
| Other write targets | Private scratch/cache only | Same | Private scratch only |
| Auth, host processes/sockets, private networks/metadata, Rail code and policy | Protected | Protected | Protected |

The policy applies to **tool subprocesses**, not the host agent's own model traffic. Local test servers inside the sandbox are distinct from host loopback. A public destination plus readable project source can result in data leaving the machine. This is not a VM, full data-loss prevention, or containment of arbitrary code deliberately installed into the trusted host agent.

Reuse SRT 0.0.83 rather than creating another isolation engine.[5] Keep mode and backend selection outside tool arguments. Never fall back to unsandboxed host execution when a dependency, hook, extension or rule is missing. If Core refuses local commits, report that: repository writes in general are not evidence that commits are safely supported. Validate normal repo commits with disposable repos; include writable index/objects/refs and protected hooks/config, no credential helpers or signing agents. Do not grant `.git` wholesale just to pass the positive test.

## Evidence and release gates

- On Fedora 45 the stock FreeHand 0.1.3 offline `doctor` recognized configured credentials; the native store's inode, size and mtime were unchanged. The old `rail freehand doctor` passed *its boundary test*. These are **not** equivalent: neither proves a protected ChatGPT Pro request succeeded.
- Stock Pi 1.8.0 `--offline --no-session --mode rpc` with tool/discovery options disabled returned a successful `get_state` with a model selected, using its own profile. No prompt was sent. Compare this control against the adapter using the same options and profile. A model name or offline auth flag alone is not verification of provider acceptance or token refresh.
- Require a model turn through the adapter using a disposable local provider to exercise actual tool routing; then separately verify native authenticated model traffic. A user's real account test should use the user's chosen model and minimum traffic, avoid exposing keys, and be reported separately. Never accept an assistant's printed assertion as proof that a tool ran: inspect OS-backed effects inside and outside a disposable project.
- Require a matching denial for each allow: edit/test vs sibling writes; local commit vs hook/config writes; external docs/package vs a running host service and metadata; native model access vs no corresponding credential in any tool. Test malformed/missing adapters, runtime errors, non-default Pi settings, and session restart. Mark untested platforms and uncovered tools explicitly.
- No installer or existing public command is switched merely because these experiments exist.

## Fedora results: tools-only prototype

- `RAIL_TEST_PUBLIC=1 /usr/bin/python3 -IB core/test_core.py`: 14 passed, including a fresh-cache npm install and require, TLS, fixture isolation and a live host Unix socket. Medium returned HTTP 200 for an allowlisted documentation site; Medium and Strict rejected unlisted egress. Strict denied worktree writes. `.git` remains read-only in all three modes: no local commits yet.
- `node --test adapters/pi/test/adapter.test.mjs`: 5 passed. `PI_TEST_BIN="$(command -v pi)" python3 -I -B adapters/pi/test/probe_pi.py`: 6 passed. A loopback model fixture requested `rail_bash`; the real tool process used SRT, wrote a host-visible file, and could not open the fixture agent's credential file. No real account or remote model prompt was used.
- `python3 -I -B test/pi_native_state.py --cwd /absolute/standalone/project --extension adapters/pi/test/native-state-extension.mjs`: same stock provider and model with and without the adapter, native auth-file metadata unchanged. This is not proof of an active subscription or token refresh.
- The adapter only exposes `rail_bash`. It is not the installed `rail pi`. Native `read`, `write` and `edit`, arbitrary interactive session reload/resume and a live authenticated turn are not qualified. Cloud metadata/DNS-to-private, all possible host process channels, and hostile filesystem layouts are not independently certified by these tests.

## Sources
[1] https://github.com/nobadwordss/rail/tree/82cab0b669532f7a0c5292f4a83977079607712a
[2] https://github.com/microsoft/FreeHand/pull/231
[3] https://github.com/microsoft/FreeHand/blob/5a6d8d825f72a0bd88419085fc2b5330870aad59/src/freehand/sandbox/__init__.py
[4] https://github.com/earendil-works/pi/blob/v1.8.0/packages/coding-agent/docs/extensions.md
[5] https://github.com/anthropics/sandbox-runtime/tree/v0.0.83
