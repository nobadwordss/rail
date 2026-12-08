#!/usr/bin/env python3
"""Compare end-to-end FreeHand --version launches (Linux, Python stdlib + GNU time)."""

import argparse
import os
from pathlib import Path
import re
import shlex
import statistics
import subprocess
import time


def positive(text):
    value = int(text)
    if value < 1:
        raise argparse.ArgumentTypeError('must be at least 1')
    return value


def measure(command, cwd, env, expected):
    start = time.perf_counter_ns()
    result = subprocess.run(['/usr/bin/time', '-f', '\nBENCH_MAXRSS_KIB=%M', '--', *command],
                            cwd=cwd, env=env, stdin=subprocess.DEVNULL, capture_output=True)
    elapsed_ms = (time.perf_counter_ns() - start) / 1_000_000
    if result.returncode:
        raise ValueError(f'exit {result.returncode}: {result.stderr.decode(errors="replace").strip()}')
    if result.stdout != expected:
        raise ValueError(f'expected stdout {expected!r}, got {result.stdout!r}')
    rss = re.search(rb'\nBENCH_MAXRSS_KIB=(\d+)\n\Z', result.stderr)
    if not rss:
        raise ValueError('missing peak RSS from /usr/bin/time (GNU time required)')
    return elapsed_ms, int(rss[1])


def main():
    p = argparse.ArgumentParser(description=__doc__, epilog='Use a disposable, credential-free test '
        'account or isolated home and a separate Git worktree. This runner is not a sandbox.')
    p.add_argument('--cwd', type=Path, default=Path.cwd(), help='Git repository root for BOTH commands')
    p.add_argument('--expect-version', required=True, metavar='VERSION', help='require exact stdout: freehand VERSION plus newline')
    p.add_argument('--warmup', type=positive, default=1, help='discard this many warmup pairs (default: 1)')
    p.add_argument('--samples', type=positive, default=10, help='measured pairs (default: 10)')
    p.add_argument('--smoke', action='store_true', help='use the installed legacy rail for both commands')
    args = p.parse_args()
    cwd = args.cwd.resolve()
    # Never forward provider keys, agent sockets or user-controlled runtime options.
    # Keep proxy indicators so the launchers can reject an unsupported outer proxy.
    keep = {'HOME', 'PATH', 'USER', 'LOGNAME', 'LANG', 'LC_ALL', 'LC_CTYPE', 'TZ', 'TERM', 'TMPDIR', 'XDG_RUNTIME_DIR'}
    proxies = {'http_proxy', 'https_proxy', 'all_proxy', 'claude_code_host_http_proxy_port', 'claude_code_host_socks_proxy_port'}
    env = {k: v for k, v in os.environ.items() if k in keep or k.lower() in proxies}
    if not (cwd / '.git').exists():
        p.error('--cwd must name a Git repository root with .git')
    if not re.fullmatch(r'[0-9][A-Za-z0-9.+_-]*', args.expect_version):
        p.error('--expect-version must be a version token, e.g. 0.1.3')
    expected = f'freehand {args.expect_version}\n'.encode('ascii')
    legacy = ['rail', 'freehand', '--version']
    candidate = ['node', str(Path(__file__).resolve().with_name('rail.mjs')), 'freehand', '--version']
    commands = {'legacy': legacy, 'legacy-repeat' if args.smoke else 'candidate': legacy if args.smoke else candidate}
    samples = {label: [] for label in commands}
    print(f'cwd: {cwd}; expected: freehand {args.expect_version}; warmup pairs: {args.warmup}; measured pairs: {args.samples}')
    for label, command in commands.items():
        print(f'{label}: {shlex.join(command)}')
    for phase, pairs in [('warmup', args.warmup), ('sample', args.samples)]:
        for i in range(pairs):
            for label in (reversed(commands) if i % 2 else commands):
                try:
                    row = measure(commands[label], cwd, env, expected)
                except (OSError, ValueError) as e:
                    p.exit(1, f'{phase} {i+1}, {label}: {e}\n')
                if phase == 'sample':
                    samples[label].append(row)
                    print(f'pair {i+1} {label}: {row[0]:.2f} ms, {row[1]} KiB')
    print('launcher        median_ms   max_RSS_KiB')
    for label, rows in samples.items():
        times, peaks = zip(*rows)
        print(f'{label:<15} {statistics.median(times):>9.2f} {max(peaks):>13}')
    print('Wall time includes GNU time startup through command exit. RSS is the largest measured GNU time %M: '
          'peak resident KiB of the largest accounted process (launcher or waited-for descendant), '
          'not the simultaneous process-tree total or launcher-only memory.')


if __name__ == '__main__':
    main()
