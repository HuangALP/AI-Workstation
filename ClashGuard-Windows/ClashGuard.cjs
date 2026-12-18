'use strict'
const fs=require('node:fs'), path=require('node:path'), http=require('node:http')
const dir=path.join(process.env.APPDATA,'io.github.clash-verge-rev.clash-verge-rev')
const read=file=>fs.readFileSync(path.join(dir,file),'utf8')
const field=(str,key)=>str.match(new RegExp('^'+key+':[ \\t]*(.*)$','m'))?.[1].trim().replace(/^(['"])(.*)\1$/,'$2')
const {profile,script}=require('./binding.json'), group='Proxy'
const binding=require('./profile.cjs')
const settings=()=>read('clash-verge.yaml')
let cfg,socketPath,secret
async function connect(){
 cfg=settings()
 secret=field(cfg,'secret')
 const pipe=field(cfg,'external-controller-pipe')
 if(!/^\\\\\.\\pipe\\verge-mihomo[-\w]+$/.test(pipe))throw Error('pipe unavailable')
 for(const p of new Set([pipe.replace('sidecar-release-', 'production-'),pipe])){
   socketPath=p
   try{if((await api('/version')).version)return}catch(e){if(p===pipe)throw e}
 }
 throw Error('pipe unavailable')
}
function api(url,body){
 return new Promise((resolve,reject)=>{
 const data=body?JSON.stringify(body):''
 const req=http.request({socketPath,path:url,method:body?'PUT':'GET',agent:false,
 headers:{Authorization:'Bearer '+secret,'Content-Type':'application/json','Content-Length':Buffer.byteLength(data)}},res=>{
 let s=''
 res.setEncoding('utf8').on('data',c=>s+=c).on('end',()=>{
 if(res.statusCode>=300)return reject(Error('HTTP '+res.statusCode))
 try{resolve(s?JSON.parse(s):{})}catch{reject(Error('invalid response'))}
 })
 })
 const timer=setTimeout(()=>req.destroy(Error('timeout')),7000)
 req.on('close',()=>clearTimeout(timer)).on('error',reject).end(data)
 })
}
const url='https://connectivitycheck.gstatic.com/generate_204'
const delay=async(name,target=url)=>{try{
 const r=await api('/proxies/'+encodeURIComponent(name)+'/delay?timeout=3500&url='+encodeURIComponent(target))
 if(r.delay>0)return r.delay
}catch{}
return Infinity}
const rate=n=>Number(n.match(/流量倍率[:：]\s*(\d+(?:\.\d+)?)\s*$/)?.[1])
const snapshot=async()=> (await api('/proxies')).proxies[group]


const chat='https://chatgpt.com/robots.txt'
const probe=async name=>{
 const times=await Promise.all([delay(name),delay(name,chat)])
 const ok=times.filter(Number.isFinite)
 return {name,count:ok.length,ms:ok.length?Math.max(...ok):Infinity,cost:rate(name)||Infinity,
   targets:times.map((t,i)=>Number.isFinite(t)?['Google','ChatGPT'][i]:'').filter(Boolean).join('+')||'none'}
}
const preferred=x=>x.ms<=120&&x.cost<=1.2
const score=x=>x.ms+60*Math.min(3,x.cost)
const rank=(a,b)=>b.count-a.count||Number(preferred(b))-Number(preferred(a))||
 (preferred(a)?a.cost-b.cost||a.ms-b.ms:score(a)-score(b))
const median=xs=>xs.sort((a,b)=>a-b)[Math.floor(xs.length/2)]
async function scan(g){
 const queue=g.all.filter(n=>g.node(n)&&n!==g.now)
 const results=[]
 async function worker(){
 while(queue.length){
 results.push(await probe(queue.shift()))
 }}
 await Promise.all(Array.from({length:4},worker))
 return results.sort(rank)
}
const audit=process.argv.includes('--audit'), live=process.argv.includes('--apply')&&!audit
const logFile=path.join(__dirname,'ClashGuard.log')
function log(msg){
 const line=new Date().toLocaleString('sv-SE')+' '+msg
 console.log(line)
 if(live){
 if(fs.existsSync(logFile)&&fs.statSync(logFile).size>512000)fs.renameSync(logFile,logFile+'.old')
 fs.appendFileSync(logFile,line+'\n')
 }}
async function active(){
 return field(read('profiles.yaml'),'current')===profile && settings()===cfg && (await api('/configs')).mode.toLowerCase()==='rule'
}
function buildRules(source,first){
 const parts=source.split(/^rules:[ \t]*\r?\n/m)
 if(parts.length!==2)return
 const lines=parts[1].trim().split(/\r?\n/)
 if(!lines.every(r=>/^- (DOMAIN(-SUFFIX|-KEYWORD)?|IP-CIDR6?|GEOIP|MATCH),[^\r\n]+$/.test(r))||lines.at(-1)!=='- MATCH,Proxy')return
 const base=lines.map(r=>r.slice(2))
 const merged=first.concat(base.filter(r=>!first.includes(r)))
 return {base,merged,payload:parts[0]+'rules:\n'+merged.map(r=>'- '+r).join('\n')+'\n'}
}
function matches(lines,rules){
 return lines.every((s,i)=>{
 const [type,value,target]=s.split(','), r=rules[i]
 return r&&!r.extra?.disabled&&type.replace(/-/g,'').replace('CIDR6','CIDR')===r.type.toUpperCase()&&
 (type==='MATCH'?r.proxy===value:r.payload.toLowerCase()===value.toLowerCase()&&r.proxy===target)
 })
}
async function guardRules(){
 const source=fs.readFileSync(path.join(__dirname,'ClashGuard.rules.js'),'utf8')
 const first=JSON.parse(source.match(/var first = (\[[\s\S]*?\]);/)[1])
 const bound=()=>binding(read('profiles.yaml'),profile).script===script
 if(!bound())return log('warning profile binding changed')
 const file=path.join(dir,'profiles',script+'.js')
 const stored=fs.existsSync(file)?fs.readFileSync(file,'utf8'):''
 if(stored.trim()!==source.trim()){
 if(stored.trim()&&!/^\/\/ Define main function \(script entry\)\s*function main\(config, profileName\) \{\s*return config;\s*\}\s*$/.test(stored.trim()))return log('warning custom script preserved')
 if(live&&await active()&&bound()){
 fs.writeFileSync(file,source,{flag:fs.existsSync(file)?'w':'wx'})
 log('restored profile enhancement')
 }}
 const {rules}=await api('/rules')
 if(matches(first,rules))return log('rules OK '+rules.length)
 const plan=buildRules(cfg,first)
 if(!live||!plan||!rules.length||plan.base.length!==rules.length||!matches(plan.base,rules))return log('warning rules differ, reload skipped')
 const old=(await snapshot())?.now
 if(!old||!bound()||!await active()||field(cfg,'mode')!=='rule')return log('skip reload')
 await api('/configs?force=false',{payload:plan.payload})
 try{
 if(!matches(first,(await api('/rules')).rules)||(await snapshot()).now!==old)throw Error('verification')
 log('restored runtime rules')
 }catch(e){
 if(settings()===cfg&&bound())await api('/configs?force=false',{payload:cfg})
 throw e
 }
}
async function main(){
 await connect()
 if(!await active())return log('skip profile/config/mode')
 if(binding(read('profiles.yaml'),profile).script!==script)throw Error('binding changed')
 if(process.argv.includes('--verify')){
   const g=await snapshot()
   if(g?.type!=='Selector'||!g.all.some(n=>rate(n)>0))throw Error('expected Proxy selector and multiplier labels')
   await guardRules();return log('verified selector and binding')
 }
 try{await guardRules()}catch(e){log('warning rule check failed '+(e.code||'configuration'))}
 const {proxies}=await api('/proxies'), g=proxies[group], old=g?.now
 const node=n=>proxies[n]&&!proxies[n].all&&!/^(direct|reject.*|pass|compatible|selector|urltest|fallback|loadbalance)$/i.test(proxies[n].type)&&!/剩余|到期|重置|官网|订阅/.test(n)
 if(g?.type!=='Selector'||!node(old))return log('skip manual/auto/unknown')
 g.node=node
 const samples=[await probe(old)]
 if(samples[0].count<2||samples[0].ms>180||audit){
 for(let i=0;i<2;i++){
 await new Promise(done=>setTimeout(done,1500))
 samples.push(await probe(old))
 }}
 const current=median(samples.map(x=>x.count===2?x.ms:Infinity))
 log(old+' ms='+samples.map(x=>x.ms+'('+x.count+'/2'+(x.count===1?' '+x.targets:'')+')').join(','))
 const streak=path.join(__dirname,'ClashGuard.slow')
 const outage=samples.every(v=>v.count===0)
 const degraded=median(samples.map(v=>v.count))<2
 if(live){
 const previous=fs.existsSync(streak)?JSON.parse(fs.readFileSync(streak,'utf8')):{}
 const age=Date.now()-previous.time
 if(current<=180){
 if(previous.name)fs.writeFileSync(streak,'{}')
 }else{
 fs.writeFileSync(streak,JSON.stringify({name:old,time:Date.now()}))
 if(!outage&&(previous.name!==old||!(age>=240000&&age<=720000)))return log('slow, wait for next round')
 }
 }
 if(current<=180&&!audit)return log('keep')
 const stamp=path.join(__dirname,'ClashGuard.last')
 if(!audit&&!degraded&&fs.existsSync(stamp)&&Date.now()-fs.statSync(stamp).mtimeMs<3600000)return log('cooldown')
 const list=await scan(g)
 if(audit)console.table(list)
 if(current<=180)return log('keep')
 const baseline=await probe(old)
 const better=(x,y)=>x.count>y.count||
   (!degraded&&x.count===2&&y.count===2&&y.ms>180&&x.ms<=0.75*Math.min(current,y.ms))
 const change=async(from,to)=>{
 if(!await active())return false
 const latest=await snapshot()
 if(latest.now!==from||!latest.all.includes(to))return false
 await api('/proxies/'+group,{name:to})
 return (await snapshot()).now===to
 }
 let selected=old
 for(const candidate of list){
 if(!better(candidate,baseline))continue
 if(!live)return log('dry run '+candidate.name+' '+candidate.ms)
 const [best,again]=await Promise.all([probe(candidate.name),probe(old)])
 if(!better(best,again)||best.count<candidate.count)continue
 if(!await change(selected,best.name))return log('selection changed, stop')
 log('switch '+selected+' -> '+best.name+' '+best.ms)
 selected=best.name
 fs.writeFileSync(stamp,old)
 if((await probe(selected)).count>=best.count)return
 const [after,original]=await Promise.all([probe(selected),probe(old)])
 if(after.count>=best.count)return
 if(original.count>=after.count&&original.count&&await change(selected,old))return log('restored '+old)
 if(after.count)return log('partial connectivity')
 }
 log('no better reachable node, retry next round')
}
main().catch(e=>{log('error '+(e.code||(/^HTTP \d+$/.test(e.message)?e.message:'check Clash'))); process.exitCode=1})
