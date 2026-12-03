// An exact reviewed release enables adapters, never a >= version comparison.
// The probe runs *inside* SRT with no review key and no terminal access.
import fs from 'node:fs';
import path from 'node:path';
const profiles = JSON.parse(fs.readFileSync(new URL('./freehand-compat.json',import.meta.url),'utf8'));
export function freehandPlan(version, reviewRequested, table=profiles) {
  if (!/^[a-zA-Z0-9][a-zA-Z0-9.+_-]{0,79}$/.test(version) || /[\r\n]/.test(version)) throw Error('Invalid FreeHand distribution metadata');
  const row=Object.hasOwn(table,version)?table[version]:null;
  const f=new Set(row?.features ?? []), undo=row?.undo ?? [];
  if ([...f].some(x=>!['session','clipboard','review','push'].includes(x)) ||
      (f.size && !f.has('session')) ||
      undo.some(x=>!['git-env','device-masks','nested-repos'].includes(x))) throw Error('Invalid reviewed FreeHand profile');
  const review=Boolean(reviewRequested && f.has('review'));
  return {version,channel:f.has('session'),clipboard:f.has('clipboard'),review,push:Boolean(reviewRequested && f.has('push')),undo};
}
export function freehandTarget(plan,{interpreter,entry,dir},args){
  // A stock console entry point needs no assumptions about upstream's private modules.
  const bootstrap=plan.channel || plan.undo.length;
  return [interpreter,'-I','-B',bootstrap?path.join(dir,'single_session.py'):entry,...args];
}
