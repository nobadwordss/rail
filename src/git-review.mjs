// Human-side, read-only handoff. Never stages, commits, pushes, or starts a pager.
import {spawnSync} from 'node:child_process';
import {systemTool} from './linux.mjs';

export function showReview() {
  const git = systemTool('git');
  const env = {...process.env, GIT_OPTIONAL_LOCKS: '0', GIT_TERMINAL_PROMPT: '0'};
  const plan = [
    ['Working tree (including untracked filenames)', ['status', '--short', '--untracked-files=all']],
    ['Unstaged changes', ['diff', '--no-ext-diff', '--no-textconv', '--']],
    ['Staged changes', ['diff', '--cached', '--no-ext-diff', '--no-textconv', '--']],
  ];
  for (const [label, argv] of plan) {
    console.log(`\n== ${label} ==`);
    const result = spawnSync(git, ['--no-pager', '-c', 'core.fsmonitor=false', ...argv], {
      env,
      stdio: 'inherit',
    });
    if (result.error) throw result.error;
    if (result.status !== 0) return result.status ?? 1;
  }
  return 0;
}
