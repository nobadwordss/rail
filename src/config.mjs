import {systemPath} from './linux.mjs';
import fs from 'node:fs';
import path from 'node:path';
import {privateNets,modelHosts} from './policy.mjs';

// Common host credential stores. Inspect existence/targets, never their contents.
const stores = `.ssh .gnupg .git-credentials .bashrc .bash_profile .bash_login .profile .config/git .gitconfig .config/gh .netrc .authinfo .authinfo.gpg .aws .config/gcloud .kube .docker .local/share/keyrings .pki .password-store .config/git-credential-manager .local/share/git-credential-manager .local/share/opencode/auth.json .codex/auth.json .npmrc .pypirc .config/containers/auth.json .config/helm/registry .config/rclone .local/share/containers/auth.json .bash_history .zsh_history`.split(' ');
const browsers = `.mozilla .config/mozilla .cache/mozilla .librewolf .waterfox .floorp .zen .config/chromium .config/google-chrome .config/google-chrome-beta .config/google-chrome-unstable .config/BraveSoftware .config/microsoft-edge .config/vivaldi .config/opera .config/helium .config/thorium .config/epiphany .local/share/epiphany .local/share/webkitgtk .cache/chromium .cache/google-chrome .cache/BraveSoftware .cache/microsoft-edge .cache/vivaldi .cache/opera .cache/epiphany .config/qutebrowser .local/share/qutebrowser .local/share/falkon snap/firefox snap/chromium`.split(' ');
export function masks(home, runtime, additional = []) {
  const candidates = [...stores,...browsers,...additional].map(p=>path.join(home,p));
  if(runtime) for(const rel of ['credentials','keyring','containers/auth.json','gcr','gnupg']) candidates.push(path.join(runtime,rel));
  const flat = path.join(home,'.var/app');
  if(fs.existsSync(flat)) for(const name of fs.readdirSync(flat)) if (/firefox|mozilla|chrom|brave|vivaldi|opera|librewolf|microsoftedge|waterfox|floorp|zen_browser|epiphany|falkon|qutebrowser/i.test(name)) candidates.push(path.join(flat,name));
  // Fail closed on errors other than absent entries. A resolved alias needs the same mask.
  const out = new Set();
  for(const p of candidates) {try {const target=fs.realpathSync(p); out.add(target);} catch(e){if(e.code!=='ENOENT'&&e.code!=='ENOTDIR')throw e;}}
  return [...out];
}
const same=(a,b)=>Array.isArray(a)&&a.length===b.length&&b.every(x=>a.includes(x));
export function config(base,home,extraMasks) {
  const f=base.filesystem,n=base.network;
  if (!f || !n || Object.keys(base).some(k=>!['filesystem','network'].includes(k)) ||
      Object.keys(f).some(k=>!['allowWrite','denyWrite','denyRead'].includes(k)) ||
      Object.keys(n).some(k=>!['allowedDomains','deniedDomains','deniedResolvedAddresses','strictAllowlist'].includes(k)) ||
      !same(f.allowWrite,['.','~/.freehand']) || !same(n.allowedDomains,modelHosts) ||
      !['~/.ssh','~/.gnupg'].every(x=>f.denyRead?.includes(x)) ||
      !['./.git','./.agents','./.codex','./.aws','~/.srt-settings.json'].every(x=>f.denyWrite?.includes(x))) throw Error('Unexpected base policy; review it before using this launcher');
  return {filesystem:{...f,denyRead:[...f.denyRead,...extraMasks.map(path=>({path,literal:true}))]},network:{...n,allowedDomains:modelHosts.map(x=>x+':443'),strictAllowlist:n.strictAllowlist ?? false,allowAllUnixSockets:false,deniedResolvedAddresses:[...new Set([...n.deniedResolvedAddresses??[],...privateNets])]}};
}
export function checkParent(env) {
  if(Object.entries(env).some(([k,v])=>v && /^(?:(?:http|https|all)_proxy|CLAUDE_CODE_HOST_(HTTP|SOCKS)_PROXY_PORT)$/i.test(k))) throw Error('An upstream proxy or outer SRT is active. Start from a normal host terminal; do not strip the proxy environment.');
}
export function childEnv(env,home,status) {
  const kept=Object.fromEntries(['TERM','COLORTERM','LANG','LC_ALL','LC_CTYPE','USER','LOGNAME','TZ'].filter(k=>env[k]).map(k=>[k,env[k]]));
  return {...kept,HOME:home,PATH:`${home}/.local/bin:${systemPath}`,SHELL:'/bin/bash',FH_SRT_STATUS:status,GIT_TERMINAL_PROMPT:'0',GIT_CONFIG_NOSYSTEM:'1',GIT_CONFIG_GLOBAL:'/dev/null',PYTHONNOUSERSITE:'1'};
}
