const {execFile}=require('node:child_process')
const {join}=require('node:path')
const {homedir}=require('node:os')
const {randomBytes}=require('node:crypto')
const {appendFileSync}=require('node:fs')
const rl=require('node:readline').createInterface({input:process.stdin})
const pwsh=join(homedir(),'.cache','codex-runtimes','codex-primary-runtime','dependencies','native','powershell','pwsh.exe')
const tools=['Codex','DeepSeek'].map(peer=>({
 name:'ask_'+peer.toLowerCase(),description:'Consult '+peer+' only when explicitly requested by the user. Sends text to an external AI. No secrets, tools, files or recursive requests.',
 inputSchema:{type:'object',properties:{question:{type:'string',minLength:1,maxLength:8000}},required:['question'],additionalProperties:false}
}))
const active=new Map()
const send=x=>process.stdout.write(JSON.stringify(x)+'\n')
rl.on('line',line=>{
 let req
 try {req=JSON.parse(line)}catch{return}
 const {id,method,params:p}=req||{}
 if(method==='notifications/cancelled')active.get(p?.requestId)?.kill()
 if(id==null)return
 const ok=result=>send({jsonrpc:'2.0',id,result})
 const fail=(message,code=-32602)=>send({jsonrpc:'2.0',id,error:{code,message}})
 if(method==='initialize')return ok({protocolVersion:'2025-06-18',capabilities:{tools:{}},serverInfo:{name:'peerconsult',version:'1.0.0'}})
 if(method==='ping')return ok({})
 if(method==='tools/list')return ok({tools})
 if(method!=='tools/call')return fail('Unknown method',-32601)
 const peer=({ask_codex:'Codex',ask_deepseek:'DeepSeek'})[p?.name]
 let q=p?.arguments?.question
 if(!tools.some(t=>t.name===p?.name)||typeof q!=='string'||!q.trim()||q.length>8000||q.includes('\0')||Object.keys(p.arguments).length!==1)return fail('Expected a single text question')
 if(process.env.ATLAS_PEER_CHILD)return fail('Nested consultation blocked')
 if(active.size>=2||active.has(id))return fail('Busy')
 const probe=q==='PEER_CONNECTION_TEST'
 const token=probe?peer+'_'+randomBytes(9).toString('hex'):null
 if(probe)q='Return only this exact string: '+token
 const child=execFile(pwsh,['-NoProfile','-NonInteractive','-File',join(homedir(),'.dsh','peer-cli','Ask-Peer.ps1'),'-Peer',peer,'-Question','Question: '+q],
 {cwd:__dirname,windowsHide:true,timeout:150000,maxBuffer:1048576},(err,out)=>{
   active.delete(id)
   const bad=!!err||!out.trim()||(probe&&token!==out.trim())
   if(probe&&!bad)try{appendFileSync(join(__dirname,'checks.log'),new Date().toISOString()+' '+token+'\n')}catch{}
   ok({isError:bad,content:[{type:'text',text:bad?'Consultation failed. Check peer CLI access.':out.trim()}]})
 })
 child.stdin.end()
 active.set(id,child)
})
rl.on('close',()=>{for(const child of active.values())child.kill()})
