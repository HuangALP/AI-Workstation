const fs=require('node:fs'), z=require('node:zlib'), path=require('node:path')
const text=v=>Array.isArray(v)?v.filter(x=>x.type==='text').map(x=>x.text).join(' '):typeof v==='string'?v:''
for(const filename of JSON.parse(fs.readFileSync(0,'utf8'))){
 try{
  const buf=fs.readFileSync(filename)
  const src=filename.endsWith('.zstd')?z.zstdDecompressSync(buf,{finishFlush:z.constants.ZSTD_e_flush,maxOutputLength:256*1024*1024}):buf
  let s={events:[],title:'',turns:0},calls=new Map()
  for(let line of src.toString('utf8').split('\n')){
   if(!line.trim())continue
   let r;try{r=JSON.parse(line)}catch{s.partial=true;continue}
   let d=r.data||{},m=d.message||{},t=r.time||r.createdAt
   if(r.type==='session'){Object.assign(s,{start:t,id:r.id,folder:r.cwd});continue}
   if(!t)continue
   s.end=t
   const ev=(kind,label)=>s.events.push([t,kind,(label||'').slice(0,1600)])
   switch(r.type){
    case 'session/title':s.title=d.title;break
    case 'user/message':ev('request',text(d.content));break
    case 'turn/start':s.turns++;s.status='Open turn';break
    case 'turn/end':s.status=({completed:'Replied',cancelled:'Stopped',aborted:'Stopped',error:'Error'})[d.reason?.kind]||'Ended';break
    case 'assistant/message':{
     const ans=text(m.content);if(ans)ev('answer',ans);break}
    case 'tool/call':calls.set(d.callId,d.name);ev('tool',d.name);break
    case 'tool/result':{
     const tool=calls.get(m.toolCallId)||''
     if(tool.includes('peerconsult'))ev(m.isError?'error':'peer',tool+' '+text(m.content).slice(0,500))
     else if(m.isError)ev('error',tool||'Tool error')
     break}
    case 'deliverables/presented':ev('file','Deliverables presented');break
   }
  }
  if(!s.id||!s.start)throw Error('metadata')
  console.log(JSON.stringify(s))
 }catch(e){console.log(JSON.stringify({error:true}))}
}
