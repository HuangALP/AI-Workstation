// Mounted only on desktop browser navigation. No records in history or storage.
(() => {
  const tr=(cn,en)=>language==='zh'?cn:language==='en'?en:cn+' / '+en
  labels.Directory='团队通讯录'
  labels['Find responsibilities and check names across known devices.']='查找负责人，在全部已知设备范围内核对简称。'
  icons.Directory='M4 3h16v18H4z M2 8h4 M2 16h4 M10 9a2.5 2.5 0 1 0 5 0a2.5 2.5 0 1 0 -5 0 M8 17q4-7 9 0'
  // Normalization, title parsing and near matches from examples/session-directory.
  const norm=s=>String(s??'').normalize('NFKC').toUpperCase().toLowerCase().replace(/\s+/gu,'');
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
  const filters={dtDevice:'',dtProject:'',dtFind:'',dtRole:'',dtProposed:'',dtStatus:''}
  let snapshot, rows=[], inFlight=false, loaded=0, disconnected=false
  const device=x=>x==='家庭端'?tr('家庭端','Home'):x==='工作端'?tr('工作端','Work'):tr('个人端','Personal')
  const current=()=>page==='Directory'&&$('dtArea')
  const time=n=>n?fmt(n*1000,true):tr('暂无','Unknown')
  function summary(){
    const v=snapshot||{}, pending=rows.filter(r=>r.offline)
    const issues=[disconnected?tr('连接中断','Disconnected'):v.status==='error'?tr('无法核验名册','Unverified source'):
      v.status==='offline'?tr('来源离线','Source offline'):v.status==='review'?tr('等待复核','Review needed'):'',
      v.stale&&v.checked?tr('补查已过期或时钟异常','Stale check or clock error'):'',
      ...new Set(pending.map(r=>device(r.device)+' '+tr('待核','pending')))].filter(Boolean)
    const count=k=>rows.filter(x=>x.device===k).length
    const home=count('家庭端')>0
    $('dtSummary').innerHTML='<div class="card metrics">'+[
      metric(tr('全部条目','Entries'),rows.length,tr('仅本机可读','Local only'),'Directory'),
      ...home?[metric(device('家庭端'),count('家庭端'),tr('本机名册','Local records'),'Sessions')]:[
        metric(device('工作端'),count('工作端'),tr('本机名册','Local records'),'Sessions'),
        metric(device('个人端'),count('个人端'),tr('授权范围','Shared scope'),'Handoffs')],
      metric(tr('待复核','Pending'),pending.length,tr('含离线条目','Includes offline'),'Alerts')
    ].join('')+'</div><div class="row wrap mut dtTimes"><span>'+tr('最近成功核实','Last verified')+' '+time(v.verified)+'</span><span>'+
      tr('来源最近尝试','Last attempt')+' '+time(v.checked)+'</span></div>'+
      (issues.length?'<div class="notice">'+issues.join(' · ')+'</div>':'')
  }
  function check(){
    const {alias,role}=parse(filters.dtProposed.trim()), key=norm(alias)
    const hits=rows.filter(r=>norm(r.alias)===key)
    const near=rows.filter(r=>norm(r.alias)!==key&&[{alias,role,topics:[]},...hits].some(a=>similar(a,r)))
    const msg=hits.length?tr('已占用','Already used'):tr('已知范围内未见同名','No match in known entries')
    $('dtAnswer').textContent=key?(!rows.length?tr('无可核实名册，暂不能查重','No verified list available'):
      [msg,...hits.map(place),...near.map(r=>tr('近似','Similar')+' · '+place(r))].join('\n')):''
  }
  const hasProject=r=>norm(r.project)!==norm(r.device)
  const place=r=>[device(r.device),...(hasProject(r)?[r.project]:[]),r.title].join(' · ')
const copyGlyph='<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" aria-hidden="true"><rect x="8" y="8" width="12" height="13" rx="2"/><path d="M15 5V4a1 1 0 0 0-1-1H4a1 1 0 0 0-1 1v11a1 1 0 0 0 1 1h1"/></svg>'
  const label=(btn,text)=>{btn.title=text;btn.setAttribute('aria-label',text)}
  function aliasControls(r){
    const name=esc(r.alias)
    const open=tr('在本机 Codex 打开','Open in local Codex')
    const copy=tr('复制简称','Copy alias')
    const button=r.ticket&&!r.offline&&!r.same.length
      ?'<button type="button" class="dtOpen" title="'+open+'" aria-label="'+open+' · '+name+'">'+name+'</button>'
      :'<strong>'+name+'</strong>'
    return '<div class="dtName">'+button+'<button type="button" class="dtCopy" title="'+copy+'" aria-label="'+copy+' · '+name+'">'+copyGlyph+'</button></div><div class="dtHint" role="status"></div>'
  }
  let opening=false
  async function directoryRequest(extra={}){
    const res=await fetch('directory-data',{mode:'same-origin',headers:{'X-Atlas-Directory':'desktop',...extra},
      cache:'no-store',redirect:'error',signal:AbortSignal.timeout(3500)})
    if(!res.ok)throw Error()
    return res.json()
  }
  function bindActions(node,r,active=()=>current()&&!disconnected){
    const copy=node.querySelector('.dtCopy'),open=node.querySelector('.dtOpen'),hint=node.querySelector('.dtHint')
    copy.onclick=async e=>{
      e.stopPropagation()
      hint.replaceChildren()
      try{
        await navigator.clipboard.writeText(r.alias)
        copy.textContent='✓'
        const done=tr('已复制','Copied')
        label(copy,done);hint.textContent=done
        clearTimeout(copy.timer)
        copy.timer=setTimeout(()=>{
          copy.innerHTML=copyGlyph
          label(copy,tr('复制简称','Copy alias')+' · '+r.alias)
          if(hint.textContent===done)hint.replaceChildren()
        },1600)
      }catch{
        copy.innerHTML=copyGlyph
        label(copy,tr('复制简称','Copy alias')+' · '+r.alias)
        const field=document.createElement('input')
        field.readOnly=true;field.value=r.alias;field.autocomplete='off';field.spellcheck=false
        const msg=tr('请手动复制','Select and copy manually')
        label(field,msg);hint.replaceChildren(msg,field);field.focus();field.select()
      }
    }
    if(open)open.onclick=async e=>{
      e.stopPropagation()
      if(opening||!e.isTrusted||!active()||!open.isConnected)return
      opening=true
      try{
        const {id}=await directoryRequest({'X-Atlas-Open':r.ticket})
        if(typeof id!=='string'||id.length!==36||!/^[0-9a-f]{8}-[0-9a-f]{4}-[1-8][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i.test(id))throw Error()
        if(r.sid&&r.sid!=='C:'+id)throw Error()
        if(!active()||!open.isConnected||document.hidden||!r.ticket)return
        location.assign('codex://threads/'+id)
      }catch{
        r.ticket=null
        const text=document.createElement('strong')
        text.textContent=r.alias;open.replaceWith(text)
        hint.textContent=tr('链接待核，请复制简称','Unverified link. Copy the alias.')
      }finally{opening=false}
    }
  }

  // Coalesce task contacts into one directory read per render. A session detail
  // asks about just one local ID in a header, never in a URL or persistent cache.
  const pending=new Map()
  function lookup(sid){
    if(!pending.has(sid)){
      const headers=sid?{'X-Atlas-Session':sid}:{}
      pending.set(sid,directoryRequest(headers).finally(()=>pending.delete(sid)))
    }
    return pending.get(sid)
  }
  window.atlasFollow=async (host,target={})=>{
    if(!host?.isConnected)return
    const {sid,alias}=target
    const node=document.createElement('div')
    node.className='mut small'
    node.translate=false
    host.replaceChildren(node)
    node.textContent=tr('正在核实…','Checking…')
    try{
      if(!!alias===!!sid)throw Error()
      let name,ticket
      if(sid){
        if(typeof sid!=='string'||sid.length!==38||!/^C:[0-9a-f]{8}-[0-9a-f]{4}-[1-8][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/.test(sid))throw Error()
        if(!pending.has(sid)&&pending.size>=5){
          const retry=document.createElement('button')
          retry.type='button';retry.className='action'
          retry.textContent=tr('核实本机会话','Check local session')
          retry.onclick=e=>{e.stopPropagation();window.atlasFollow(host,{sid})}
          node.replaceChildren(retry)
          return
        }
        const item=await lookup(sid)
        name=item.alias;ticket=item.ticket
        if(typeof name!=='string'||!name||!ticket)throw Error()
      }else{
        if(typeof alias!=='string')throw Error()
        const v=await lookup('')
        if(v.status!=='ok'||v.stale||!(v.read_at>=v.checked&&v.read_at-v.verified<36*3600))throw Error()
        const matches=v.rows.filter(r=>norm(r.alias)===norm(alias))
        if(matches.length!==1||matches[0].alias!==alias||matches[0].offline)throw Error()
        name=alias;ticket=v.actions?.[v.rows.indexOf(matches[0])]
      }
      if(!node.isConnected)return
      if(ticket&&!/^[0-9a-f]{48}$/.test(ticket))throw Error()
      const r={alias:name,ticket,sid,same:[]}
      node.innerHTML=aliasControls(r)
      node.querySelector('.dtName').classList.add('row','wrap')
      node.querySelector('.dtOpen')?.classList.add('action')
      if(!ticket)node.querySelector('.dtHint').textContent=tr('仅可复制简称','Copy only')
      bindActions(node,r,()=>node.isConnected)
    }catch{
      node.textContent=tr('未核实联系人，请查看线索','Unverified contact. Check the details.')
    }
  }

  function draw(){
    const f=filters, terms=f.dtFind.trim().split(/\s+/u).map(norm)
    const list=rows.filter(r=>(!f.dtDevice||f.dtDevice===r.device)&&(!f.dtProject||f.dtProject===r.project)
      &&(!f.dtStatus|| (f.dtStatus==='pending'?r.offline:r[f.dtStatus].length))
      &&norm([r.role,...r.topics].join('|')).includes(norm(f.dtRole))
      &&terms.every(t=>norm([r.alias,r.title,r.project,r.role,...r.topics].join('|')).includes(t)))
    $('dtCount').textContent=tr('会话','Sessions')+' · '+list.length+' / '+rows.length
    $('dtList').innerHTML=list.map(r=>{
      const details=(name,items)=>items.length?'<details><summary>'+name+' · '+items.length+'</summary>'+
        items.map(x=>'<div>'+esc(place(x))+'</div>').join('')+'</details>':''
      return '<article><div>'+aliasControls(r)+'<div class="mut">'+esc(r.role)+'</div></div>'+
        '<div><span class="pill">'+device(r.device)+'</span>'+(hasProject(r)?' '+esc(r.project):'')+'</div><div>'+
        (r.offline?'<span class="dtWarn">'+tr('待复核','Pending')+'</span>':'')+
        details(tr('同名','Duplicates'),r.same)+details(tr('职责近似','Similar roles'),r.near)+'</div></article>'
    }).join('')||'<div class="section mut">'+(!snapshot&&!disconnected?tr('正在读取…','Loading…'):rows.length?
      tr('没有匹配条目','No matches'):tr('暂无可信名册，等待核实','Waiting for a verified directory'))+'</div>'
    $('dtList').querySelectorAll('article').forEach((node,i)=>bindActions(node,list[i]))
    check()
  }
  function choices(){
    for(const [id,key,title] of [['dtDevice','device',tr('全部设备','All devices')],['dtProject','project',tr('全部项目','All projects')]]){
      const field=$(id), values=[...new Set(rows.filter(r=>key!=='project'||hasProject(r)).map(r=>r[key]))]
      if(key==='project'){
        field.hidden=!values.length
        field.parentElement.classList.toggle('dtSimple',field.hidden)
      }
      field.replaceChildren(new Option(title,''))
      values.forEach(v=>field.add(new Option(key==='device'?device(v):v,v)))
      if(!values.includes(filters[id]))filters[id]=''
      field.value=filters[id]
    }
  }
  async function load(force=false){
    if(!current()||inFlight||(!force&&Date.now()-loaded<60000))return
    inFlight=true
    try{
      const res=await fetch('directory-data',{mode:'same-origin',headers:{'X-Atlas-Directory':'desktop'},cache:'no-store',redirect:'error',signal:AbortSignal.timeout(6000)})
      if(!res.ok)throw Error()
      const v=await res.json()
      if(!Array.isArray(v.rows)||(!v.rows.length&&snapshot?.rows.length))throw Error()
      snapshot=v;disconnected=false
    }catch{disconnected=true}
    finally{loaded=Date.now();inFlight=false}
    const v=snapshot||{rows:[]}
    const warn=disconnected||v.stale||v.status==='error'||(v.status!=='ok'&&!v.rows.some(r=>r.offline))
    rows=v.rows.map((r,i)=>({...r,ticket:warn?null:v.actions?.[i],offline:warn||r.offline,same:[],near:[]}))
    for(const a of rows)for(const b of rows){
      if(a===b)continue
      if(norm(a.alias)===norm(b.alias))a.same.push(b)
      else if(similar(a,b))a.near.push(b)
    }
    if(current()){summary();choices();draw()}
  }
  function mount(){
    const input=(id,label)=>'<label class="search row">'+icon('search',15)+'<input type="search" id="'+id+'" autocomplete="off" spellcheck="false" aria-label="'+label+'" placeholder="'+label+'"></label>'
    $('dtArea').innerHTML='<div id="dtSummary" role="status"></div><div class="panel"><div class="card section">'+
      '<div class="dtFilters">'+input('dtFind',tr('简称或关键词','Alias or keyword'))+input('dtRole',tr('职责','Role'))+
      '<select id="dtDevice" aria-label="'+tr('设备','Device')+'"></select><select id="dtProject" aria-label="'+tr('项目','Project')+'"></select></div>'+
      '<div class="dtCheck row wrap">'+input('dtProposed',tr('起名前查全表','Check name across all entries'))+
      '<span class="mut">'+tr('忽略空白、大小写与全半角','Ignores spacing, case and width')+'</span></div><div role="status" id="dtAnswer"></div></div>'+
      '<div class="card"><div class="head spread wrap"><h2 id="dtCount"></h2><div class="row wrap"><select id="dtStatus" aria-label="'+tr('状态','Status')+'">'+
      [['',tr('全部条目','All entries')],['same',tr('简称冲突','Duplicates')],['near',tr('职责近似','Similar roles')],['pending',tr('待复核','Pending')]].map(([v,t])=>'<option value="'+v+'">'+t+'</option>').join('')+
      '</select><button class="btn" id="dtReset">'+tr('重置','Reset')+'</button><button class="btn dark" id="dtRefresh">'+tr('刷新名册','Refresh directory')+
      '</button></div></div><div id="dtList"></div></div></div>'
    summary();choices()
    for(const k of Object.keys(filters)){
      $(k).value=filters[k]
      $(k).oninput=e=>{filters[k]=e.target.value;k==='dtProposed'?check():draw()}
    }
    $('dtReset').onclick=()=>{for(const k of Object.keys(filters))$(k).value=filters[k]='';draw()}
    $('dtRefresh').onclick=()=>load(true)
    draw();load()
  }
  return {mount,load}
})()
