import fs from 'node:fs';
import path from 'node:path';

// The host supervisor uses system package locations, never a repository's PATH.
export const systemDirs = ['/usr/local/bin', '/usr/bin', '/bin', '/run/current-system/sw/bin'];
export const systemPath = systemDirs.join(':');

export function systemTool(name, optional = false) {
  for (const dir of systemDirs) {
    const candidate = path.join(dir, name);
    try {
      fs.accessSync(candidate, fs.constants.X_OK);
      if (fs.statSync(candidate).isFile()) return candidate;
    } catch (error) {
      if (!['ENOENT', 'EACCES', 'ENOTDIR'].includes(error.code)) throw error;
    }
  }
  if (optional) return null;
  throw Error(`Missing system executable: ${name} (searched ${systemPath})`);
}

export function runtimeRoot(home, uid, xdg, loginDir = `/run/user/${uid}`) {
  if (xdg) {
    if (!path.isAbsolute(xdg)) throw Error('XDG_RUNTIME_DIR must be absolute');
    return xdg;
  }
  if (fs.existsSync(loginDir)) return loginDir;
  const fallback = path.join(home, '.local/state/srt-auto/runtime');
  fs.mkdirSync(fallback, {recursive:true, mode:0o700});
  if (fs.realpathSync(fallback) !== fallback) throw Error('Unexpected runtime directory symlink');
  return fallback;
}
