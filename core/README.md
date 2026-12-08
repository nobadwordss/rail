# Rail Core (Fedora prototype)

One trusted Node process per tool operation. From the **project root**, not this checkout:

```sh
/usr/bin/env -i PATH=/usr/bin:/bin /usr/bin/node /absolute/path/to/rail/core/exec.mjs --mode normal -- /usr/bin/git status --short
```

The adapter must supply an absolute trusted Node and Core path, fixed mode, physical cwd, literal argv and only stdin/stdout/stderr. Do not pass the host environment: Node startup options and loader variables take effect **before** JavaScript can clear them. Pass relocated profile/store path metadata when applicable, never credentials. Do not use this with project-local agent profiles, secrets, hardlinks to sensitive files, bind mounts, or a workspace concurrently modified by an untrusted host process. The adapter remains responsible for every host-side tool surface. Core does not load the agent, sign in, initialize a project, reuse host Git settings, or call a model.

Requires the existing non-root Fedora SRT 0.0.83 installation with its seccomp helper, working user namespaces, system tools and `/run/user/UID`. A missing dependency or unenforceable rule is an error; no native fallback. The cwd must be a user-owned, non-hidden standalone Git checkout under the account home, not Rail, an ancestor or a descendant. Linked/shared checkouts and repos without an existing `.git/hooks` directory are refused. No host project repair or initialization.

| Mode | Worktree | Outbound connections via SRT |
| --- | --- | --- |
| Normal | Read/write | Public DNS names on TCP 443; private resolved addresses denied |
| Medium | Read/write | Only `docs.python.org:443` and `registry.npmjs.org:443` |
| Strict | Read only | Deny all destinations |

All modes keep the project’s `.git` read-only. **Staging and local commits are intentionally unsupported.** A real commit must write the index, objects and refs; permission to change them is not a safe transaction restricted to an unsigned disposable branch. Core has no such transaction broker. Review and commit separately. The sandbox has ephemeral HOME/TMPDIR and no persistent package cache. Host home and root filesystem are masked apart from the explicit worktree, runtime/toolchain, public CA, relay and kernel interfaces. Masked directories may support ephemeral writes: successful file creation there is not a change to the real host file. Public access can transmit readable project data; port filtering does not inspect or require HTTPS content.

```sh
/usr/bin/python3 -IB core/test_core.py                  # offline fixtures
RAIL_TEST_PUBLIC=1 /usr/bin/python3 -IB core/test_core.py  # also GET docs, manifest and pinned tarball
```

Tests use disposable standalone repositories and a local Unix listener. The online lane also installs `is-number@7.0.0` with an empty cache and lifecycle scripts disabled, then requires it inside the sandbox; nothing is installed on the host. This is not qualification of Pi/FreeHand, account authentication, other OSes, arbitrary busy/concurrent workspaces, resource exhaustion, or hostile-code containment.
