# Pi 1.8.0: Rail Normal adapter

`launch.mjs` runs the stock managed Pi release with `normal.mjs` explicitly loaded outside the project. The [branch installer](../../normal/README.md) exposes it as `rail pi`. The extension registers one sandboxed shell. No Rail files belong in `~/.pi`. The initial probe evidence below is historical; `python3 -IB test/pi_public.py` separately exercises the public command from a temporary installation. A live native-model smoke turn in an empty disposable project also produced the requested on-disk marker with no Rail credential handling. This did not test token refresh.

## Reproduce

From the Rail checkout, with Node, Python 3.11+, Git and stock Pi 1.8.0 on Linux:

```sh
node --test adapters/pi/test/adapter.test.mjs
PI_TEST_BIN="$(command -v pi)" python3 -I -B adapters/pi/test/probe_pi.py
# Same integration suite for an already unpacked trusted upstream Linux binary:
PI_TEST_BIN=/absolute/path/to/pi/pi python3 -I -B adapters/pi/test/probe_pi.py
```

`PI_TEST_BIN` must identify the executable, not an npm module. The tool tests check its version **in a synthetic HOME**. No installs, user profiles, `--model`, provider CLI override, or global extension registration. Disposable end-to-end projects are created under the home directory and removed.

**Observed December 8, 2026:** 5 Node tests and 6 integration tests passed on the installed `~/.local/bin/pi`, including stock Pi → extension → real Core → SRT → workspace edit with the fixture host auth store unavailable. The initial 5 recorder/refusal integration cases also passed on the official standalone Linux x64 ELF. On this machine the former resolves to Pi's managed shell wrapper and `@earendil-works/pi-coding-agent@1.8.0/dist/bundle/cli.js`, **not** an ELF. The second test used the official v1.8.0 archive unpacked temporarily, not installed (SHA-256 `acb943e33e71fe6f4db786f869724d3f43fa20dccac5d6b6b7e0d7461831a2f0`). No old SDK was imported or assumed interchangeable.[1]

The fake provider inspected the **actual request**: only `rail_bash` was declared, the fixture's configured default model stayed selected, and fixture `AGENTS.md` text was absent. One request issued a tool call; the next carried its stdout and stderr. A receipt written by a separate Node process verified exact argv, stdin, cwd and environment. A separate run saw Core's exit 71 become a Pi tool error. RPC user Bash returned refusal, and an explicitly missing extension or throwing factory stopped startup. The recorder never runs the model-supplied program. These tests do **not** certify Core confinement, arbitrary RPC/TUI, real OAuth availability/refresh, or other Pi versions.

## Interface for the trusted host

`adapter.mjs` exports **only** `registerRailProbe(pi, { node, core, workspace, mode })`; it is not a default-export Pi extension. The test privately supplies Pi's `ExtensionAPI` via a disposable extension. Provide canonical trusted bootstrap locations independently of the model/project: Node and `…/core/exec.mjs` outside the target, `workspace` a standalone Git checkout separate from Rail, `mode` exactly `normal`, `medium` or `strict`. Trust/ownership of these paths and their ancestors is a caller precondition; Core owns admission and policy. No module resolution from the project or shell lookup of Node/Core.

| Surface | Behavior |
|---|---|
| `rail_bash({command, stdin?})` | Calls `NODE CORE --mode MODE -- /bin/bash -c COMMAND` with `shell:false`, fixed workspace cwd, only `PATH=/usr/bin:/bin` and `LANG=C.UTF-8` in the Core bootstrap environment. The program is one literal argv element; UTF-8 stdin is a pipe (empty/EOF by default). Exit, stdout and stderr returned separately; drain both streams, keep first 64 KiB each in memory, never spill to a host file. Abort signals Core, not a new host shell; process-tree teardown belongs to Core. |
| Stock `bash`, `read`, `write`, `edit`, `grep`, `find`, `ls`, `powershell`, MCP, codemode, tool search, other tools | Not provided. The probe sets `--no-builtin-tools --tools rail_bash` (an exact allowlist), `--no-extensions --no-mcp`, one explicit trusted test extension, `--no-approve --no-skills --no-prompt-templates --no-themes --no-context-files`. Non-default fixture tool lists cannot widen it. The adapter refuses dispatch if the registered or active set is not exactly `rail_bash`, or the session cwd has changed. File operations in the tool's Bash program belong to Core. |
| User `!` / `!!` / RPC `bash` | A separate `user_bash` hook returns an explicit failed result. The test sends only a fixed benign RPC command. No arbitrary RPC proxy or interactive shell is exported.[2][5] |

## Why not just wrap the four built-in factories?

Pi exports `create{Bash,Read,Write,Edit}ToolDefinition(cwd, {operations})`. The official interfaces and the surrounding code matter:[2][3]

- **Bash:** `exec(command, cwd, {onData, signal, timeout, env}) → {exitCode}`. Its factory prepares a host shell environment and its output accumulator may spill truncated output on the host. The small whole-tool replacement avoids both and supports explicit stdin.
- **Read:** `readFile`, `access`, optional `detectImageMimeType` and `createReadStream`. Its built-in path resolver probes the host filesystem **before** the supplied operations.
- **Write/edit:** write has `mkdir`/`writeFile`; edit has `access`/`readFile`/`writeFile` and an array of `{oldText,newText}` edits. Both use a mutation queue whose key resolves a host `realpath`. **Grep:** the search itself still runs local ripgrep; its operations interface is not a remote search backend.

The above tool implementations were byte-identical between the release and upstream main `cb8a92f81e4e48313f761870b2921f85b94c2d2e` when checked. The SDK also supports an explicit tool allowlist, `customTools` and a resource loader. An SDK host that controls its whole session is another design; this probe doesn't start an SDK session or import a second Pi in the CLI process.[6][9]

## Why no production launcher

In this release an explicit extension load diagnostic **does** cause CLI startup to exit 1; that is not evidence that startup silently restores built-ins.[4] But a CLI tool allowlist is not a mandatory host-wide execution policy. User Bash has its own default execution path if there is no `user_bash` handler. Session reload invalidates the old extension runner and rebuilds the registry; we have not qualified hook presence across reload, new/resume/fork, alternate UI input, external editors, prompt/file expansion, or arbitrary RPC operations such as export.[5][7][8] A promise about initial registration cannot protect all of them. The probe does not expose those interfaces to an operator. Extensions and providers run as privileged host code; registering a tool does not isolate another plugin.[2] The clean Core environment cannot on its own protect credentials deliberately placed inside a readable project. Before promoting this, require tested workspace/store disjointness (including relocated stores), real Core end-to-end policy, lifetime controls and separate evidence for native authenticated operation.

## Sources

[1] https://github.com/earendil-works/pi/releases/tag/v1.8.0
[2] https://github.com/earendil-works/pi/blob/v1.8.0/packages/coding-agent/docs/extensions.md
[3] https://github.com/earendil-works/pi/tree/v1.8.0/packages/coding-agent/src/core/tools
[4] https://github.com/earendil-works/pi/blob/v1.8.0/packages/coding-agent/src/main.ts
[5] https://github.com/earendil-works/pi/blob/v1.8.0/packages/coding-agent/src/modes/rpc/rpc-mode.ts
[6] https://github.com/earendil-works/pi/blob/cb8a92f81e4e48313f761870b2921f85b94c2d2e/packages/coding-agent/src/core/sdk.ts
[7] https://github.com/earendil-works/pi/blob/v1.8.0/packages/coding-agent/src/core/agent-session.ts
[8] https://github.com/earendil-works/pi/blob/v1.8.0/packages/coding-agent/docs/cli.md
[9] https://github.com/earendil-works/pi/tree/cb8a92f81e4e48313f761870b2921f85b94c2d2e/packages/coding-agent/src/core/tools
