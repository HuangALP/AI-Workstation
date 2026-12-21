'use strict';
// 仅处理传入的元数据，不查账号和会话内容。
const fs=require('node:fs'), path=require('node:path');
function rules(){
const norm=s=>String(s??'').normalize('NFKC').toUpperCase().toLowerCase().replace(/\s+/gu,'');
const text=x=>typeof x==='string'?x.trim():'';
function parse(title){
  const m=title.match(/^(?:【([^】]+)】|（([^）]+)）|\(([^)]+)\)|\[([^\]]+)\])\s*(.*)$/u);
  if(m)return {alias:(m[1]||m[2]||m[3]||m[4]).trim(),role:m[5].trim()};
  const tail=title.match(/^(.+?)\s*[（(]([^()（）]+)[）)]$/u);
  return tail?{alias:tail[2].trim(),role:tail[1].trim()}:{alias:title,role:''};
}
function similar(a,b){
  if(a.topics.some(x=>b.topics.includes(x)) || norm(a.role)===norm(b.role))return true;
  const words=s=>norm(s).replace(/分析|管理|维护|与|及|团队|协作|项目|负责人|支持|主控|总控|服务|专员/gu,'');
  const pairs=s=>{const arr=[...s];return new Set(arr.slice(1).map((c,i)=>arr[i]+c))};
  const x=pairs(words(a.alias).replace(/^ai/u,'')),y=pairs(words(b.alias).replace(/^ai/u,''));
  const project=pairs(norm(a.project));
  if([...x].some(t=>y.has(t) && t!=='工作' &&
      !(project.has(t) && norm(a.project)===norm(b.project))))return true;
  const u=pairs(words(a.role)),v=pairs(words(b.role));
  const shared=[...u].filter(t=>v.has(t)).length;
  return shared>=2 && shared*2>=Math.min(u.size,v.size);
}
function directory(input,local=false){
  const rows=[], seen=new Set();
  for(const raw of input){
    const title=text(raw.title), roleName=parse(title);
    const device=text(raw.device), project=text(raw.project), alias=/^[【（(\[]/u.test(title)?roleName.alias:(text(raw.alias)||roleName.alias);
    const role=text(raw.role)||roleName.role||(raw.aliasOnly===true?alias:'');
    const topics=Array.isArray(raw.topics)?raw.topics.map(text).filter(Boolean):[];
    if(!title||!device||!project||!norm(alias)||!norm(role)||raw.unknown===true||/^(未知(职责)?|待确认|待定|unknown)$/i.test(norm(alias))||/^(未知(职责)?|待定|不明|未确认|待确认|未分配|unknown|[-—?？])$/i.test(norm(role))||
       raw.archived||raw.temporary||raw.oneOff||raw.persistent===false||!['','active','offline','persistent','长期','有效','离线','待复核','离线待复核'].includes(raw.status??''))continue;
    const id=text(raw.id);
    if(id){
      const key=JSON.stringify([norm(device),id.toLowerCase()]);
      if(seen.has(key))continue;
      seen.add(key);
    }
    const canOpen=local && !raw.offline && !/offline|离线|待复核/.test(raw.status||'') && raw.verifiedLocal===true && /^[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}$/i.test(id);
    rows.push({title,device,project,alias,role,topics,aliasOnly:raw.aliasOnly===true,direction:text(raw.direction),preferred:raw.preferred===true,
      offline:raw.offline===true||/offline|离线|待复核/.test(raw.status||''),
      href:canOpen?'codex://threads/'+id:'',same:[],near:[],suggestion:''});
  }
  const used=new Set(rows.map(r=>norm(r.alias)));
  const place=r=>r.device+' / '+r.project;
  for(const a of rows)for(const b of rows){
    if(a===b)continue;
    if(norm(a.alias)===norm(b.alias))a.same.push(place(b)+' · '+b.title);
    else if(similar(a,b))a.near.push(place(b)+' · '+b.title);
  }
  for(const a of rows){
    if(!a.same.length)continue;
    if(a.preferred){a.suggestion='保留用户指定名称';continue}
    const peers=rows.filter(b=>a!==b && norm(a.alias)===norm(b.alias));
    const options=[r=>r.device,r=>r.project,r=>r.direction,place].filter(fmt=>fmt(a)&&peers.every(b=>norm(fmt(a))!==norm(fmt(b))))
      .map(fmt=>fmt(a)).sort((s,t)=>[...s].length-[...t].length);
    const proposal=options.map(q=>q+' · '+a.alias).find(x=>!used.has(norm(x)));
    a.suggestion=proposal?'建议用【'+proposal+'】':'同一范围仍有重名，请按职责确认';
    if(proposal)used.add(norm(proposal));
  }
  return {rows,excluded:input.length-rows.length};
}
return {norm,parse,similar,directory};
}
const {norm,directory}=rules();
function render(input,{local=false,scope='仅演示虚构条目'}={}){
  const payload={...directory(input,local),local,scope};
  const html=fs.readFileSync(path.join(__dirname,'template.html'),'utf8');
  return html.replace('/*RULES*/null',()=> '('+rules.toString()+')()').replace('/*DIRECTORY*/null',()=>JSON.stringify(payload).replace(/</g,'\\u003c').replace(/&/g,'\\u0026'));
}
module.exports={directory,norm,render};
if(require.main===module){
  if(process.argv.length!==2)throw Error('只生成内置演示，不接受输入或输出路径');
  fs.writeFileSync(path.join(__dirname,'demo.html'),render(require('./sample.json')),{flag:'wx'});
}
