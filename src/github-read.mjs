// Run only a user-requested read. Credentials stay with the host gh process.
import {spawnSync} from 'node:child_process';
import {systemTool} from './linux.mjs';

export function githubReadArgs(args) {
  const [kind, repo, number] = args;
  if (args.length !== 3 || !['issue', 'pr'].includes(kind) ||
      !/^[A-Za-z0-9][A-Za-z0-9-]*\/[A-Za-z0-9_.-]+$/.test(repo) ||
      repo.endsWith('/.') || repo.endsWith('/..') ||
      !/^[1-9][0-9]{0,9}$/.test(number)) {
    throw Error('Usage: rail github <issue|pr> <owner/repo> <number>');
  }
  return ['api', '--hostname', 'github.com', '--method', 'GET',
    `repos/${repo}/${kind === 'issue' ? 'issues' : 'pulls'}/${number}`,
    '--jq', '{title, state, url: .html_url, body}'];
}

export function showGitHub(args) {
  if (process.env.FH_SRT_STATUS) throw Error('Run rail github in your regular terminal, not in FreeHand.');
  const argv = githubReadArgs(args);
  const env = {...process.env, GH_PROMPT_DISABLED: '1', GH_PAGER: 'cat'};
  const result = spawnSync(systemTool('gh'), argv, {env, stdio: 'inherit'});
  if (result.error) throw result.error;
  return result.status ?? 1;
}
