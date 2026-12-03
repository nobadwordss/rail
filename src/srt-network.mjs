// Only this adapter imports SRT's non-public DNS/matcher helpers. These checks
// prevent unnecessary disclosure to the reviewer; SRT still checks the actual dial.
import path from 'node:path';
import {pathToFileURL} from 'node:url';
export async function reviewBoundaries(pkg,network){
  const part=name=>import(pathToFileURL(path.join(pkg,'dist/sandbox',name+'.js')));
  const {matchesDomainPatternWithPort:matches}=await part('domain-pattern');
  const {createResolvedAddressGuard}=await part('resolved-address-guard');
  const lookup=createResolvedAddressGuard(network).lookupFor(443);
  const listed=(host,domains)=>domains.some(d=>matches(host,443,d));
  return {
    forbidden:host=>listed(host,network.deniedDomains) ||
      (network.strictAllowlist===true && !listed(host,network.allowedDomains)),
    publicAddress:host=>new Promise(resolve=>{
      const timer=setTimeout(()=>resolve(false),1800);
      lookup(host,{all:true},(err,ips)=>{clearTimeout(timer);resolve(!err && Boolean(ips?.length));});
    }),
  };
}
