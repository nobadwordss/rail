// Host broker: validate intent, obtain a verdict, then (and only then) exchange
// it for a short SRT command lease. This module cannot grant a session host.
import {mac,reviewFrame} from './session-channel.mjs';
import {publicRead,publishAction,usableEvidence} from './review-actions.mjs';
import {modelHosts} from './policy.mjs';

const reasons={allow:'This public lookup matches the user request.',deny:'This action is not authorized.',ask:'No connection made. Clarify which public document to read, or explicitly request fh-read <exact URL> in the input.'};
export class Reviews {
  constructor({key,modelCall,policy,manager,reply,forbidden,publicAddress,publishEnabled=false,timeout=20000}) {
    if(typeof forbidden!=='function' || typeof publicAddress!=='function')throw Error('Review requires SRT boundary checks');
    Object.assign(this,{key,modelCall,policy,manager,reply,forbidden,publicAddress,publishEnabled,timeout});
    this.seq=0; this.leases=new Map(); this.closed=false; this.busy=false;
    this.stats={candidates:0,calls:0,allow:0,deny:0,ask:0,explicitReads:0};
  }
  summary(){return {...this.stats,approvalRate:this.stats.candidates?this.stats.allow/this.stats.candidates:null};}
  lease(seq,destination,ms){
    const id=mac(this.key,`lease:${seq}`);
    this.manager.registerCommandNetworkLists(id,{allowedDomains:[destination]});
    this.leases.set(id,{destination,timer:setTimeout(()=>this.release(id),ms).unref()});
  }
  release(id){
    const lease=this.leases.get(id); if(!lease)return;
    clearTimeout(lease.timer); this.manager.unregisterCommandNetworkLists(id); this.leases.delete(id);
  }
  revoke(destination){for(const [id,l] of this.leases)if(l.destination===destination)this.release(id);}
  close(){this.closed=true;for(const id of this.leases.keys())this.release(id);}
  blocked(e){return this.forbidden(e.host) || this.policy.refused.has(e.key);}

  async assess(action,message){
    this.stats.candidates++;
    if(!usableEvidence(message) || this.busy || this.stats.calls>=32)return 'ask';
    this.stats.calls++; this.busy=true;
    try {
      const decision=await this.modelCall({action,message});
      return ['allow','deny','ask'].includes(decision)?decision:'ask';
    } catch { return 'ask'; } finally { this.busy=false; }
  }
  async frame(line){
    if(this.closed)return;
    const f=reviewFrame(line,this.key); if(!f || f.seq<=this.seq)return;
    const {seq,op}=f; this.seq=seq;
    if(op==='end'){if(Number.isSafeInteger(f.call))this.release(mac(this.key,`lease:${f.call}`));return;}
    if(op!=='read' && op!=='publish')return;
    const read=op==='read';
    const e=read?publicRead(f.command):publishAction(f.target);
    const current=()=>!this.closed && seq===this.seq;
    const answer=(decision)=>{if(current())this.reply({seq,decision,reason:!read && decision==='allow'?'Explicit publication authorized.':(reasons[decision]??'')});};
    if(!e || this.blocked(e) || (read?!this.modelCall:!this.publishEnabled)){answer('deny');return;}
    // This literal comes from signed foreground input, not the command or tool output.
    const explicit=read && typeof f.message==='string' && f.message.startsWith('fh-read ');
    if(explicit && f.message!=='fh-read '+e.action.url){answer('deny');return;}
    if(read && (this.policy.allowed.has(e.key)||modelHosts.includes(e.host))){answer('rule');return;}
    if(!await this.publicAddress(e.host)){
      if(current()){this.policy.report(e.key,'No verified public address.');answer('deny');}return;
    }
    if(!current())return;
    if(this.blocked(e)){answer('deny');return;}
    let outcome=read && !explicit?await this.assess(e.action,f.message):'allow';
    if(!current())return;
    if(this.blocked(e))outcome='deny';
    if(explicit && outcome==='allow')this.stats.explicitReads++;
    if(read && !explicit)this.stats[outcome]++;
    this.policy.audit(e.host,read?(explicit?'explicit-read':'reviewer'):'explicit-push',outcome);
    if(outcome==='allow')this.lease(seq,e.key,read?this.timeout:90000);
    else this.policy.report(e.key,reasons[outcome]); // never enqueue a host-wide grant for an individual action
    answer(outcome);
  }
}
