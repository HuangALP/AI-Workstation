icons.Board='M3 4h18v16H3z M9 4v16 M15 4v16 M5.5 8h1 M11.5 8h1 M17.5 8h1 M11.5 12h1'
Object.assign(labels,{
 'Needs repair':'待修','Check STATE.md':'请检查 STATE.md','Progress hidden until repaired.':'修正后再统计进度。',
 'Progress hidden while records are unavailable.':'记录读取不完整，暂不统计进度。',
 'Projects with activity':'有动态的项目',
 'Owner and status filters apply to readable tasks only.':'负责人和状态只筛选可读任务，待修提示保留。',
 'Use a listed task status: 待办、进行中、阻塞、待验收、已验收.':'状态请填待办、进行中、阻塞、待验收或已验收。',
 'Use Codex, Antigravity, DeepSeek, 用户 or 待分配.':'负责人请填 Codex、Antigravity、DeepSeek、用户或待分配。',
 'Enter a task title.':'请补上任务名称。','Use six columns and remove extra pipes.':'请保留六列，检查是否多写了竖线。',
 'Use unique task titles within each milestone.':'同一里程碑内任务重名，请核对并区分名称。',
 'Add six separator cells with --- below the header.':'请在表头下方用六个 --- 单元格分隔。',
 'Restore the standard six-column task header.':'请恢复标准六列任务表头。','Add a task row below the separator.':'请在分隔行下方补充任务。',
 'Auto-tracked':'自动跟踪','Session updates':'会话动态','Working':'处理中','Recent request':'收到请求',
 'No recent update':'暂未更新','Outcome unclear':'结果待核对','Reply recorded':'已回复 · 待核对',
 'Automatic tracking':'自动登记','Tracking only':'仅跟踪动态','Activity is separate from accepted tasks.':'自动动态不计入任务验收。',
 'Latest activity':'最近活动','File events':'文件事件','Issues':'异常','View session':'查看会话','User requests':'用户请求',
 'More sessions':'更多会话','Some sources unavailable':'部分来源暂时无法读取','Tracked sessions':'跟踪会话',
 'Board':'任务看板','Task board':'项目管理看板','Assignments, acceptance evidence and next steps.':'查看分工、验收依据和下一步。',
 'Accepted':'已验收','Review':'待验收','In progress':'进行中','To do':'待办','Needs attention':'需处理',
 'All projects':'全部项目','All tasks':'全部任务','All owners':'全部负责人','Owner':'负责人','Task status':'任务状态',
 'Project filter':'项目筛选','No owner':'待分配','User':'用户','Updated':'记录更新','Evidence':'依据','Result or blocker':'结果或阻塞原因',
 'Next step':'下一步','Missing evidence or result':'缺少依据或验收结果','Open task board':'打开项目管理看板',
 'No tasks match these filters.':'当前筛选条件下没有任务。','Reset filters':'重置筛选','No projects registered.':'尚未登记项目。',
 'Task records unavailable':'无法读取任务记录','Live view required':'请打开实时看板查看任务',
 'Totals include all registered tasks in the selected projects.':'验收数按所选项目的全部登记任务统计。',
 'Activity by folder':'按文件夹查看活动','Session activity does not establish ownership or completion.':'会话记录仅表示有活动，不能据此认定任务归属或完成度。',
 'Other tasks':'其他任务','Open':'未验收','Recorded tasks':'登记任务','Filter by owner':'按负责人筛选',
 'Use the project-management skill to register tasks in Atlas.':'可让助手用 project-management 技能把任务登记到 Atlas。',
 'Some records may be stale.':'部分记录可能已过期。','No tasks assigned':'暂无分配','Last board scan':'任务扫描时间'
})
const boardStates={active:'In progress',blocked:'Blocked',review:'Review',todo:'To do',accepted:'Accepted'}
const boardOwners=['',...agents,'用户','待分配']
const ownerLabel=v=>({'用户':'User','待分配':'No owner'}[v]||v||'All owners')
let boardProject='',boardOwner='',boardState=''
const moreTracked=new Set()
function activityView(p,rows){
 if(!rows.length)return ''
 const row=a=>`<button class="boardSignal" onclick="openSession(${attr(a.sid)})">
  <span class="signalTop"><strong style="color:${col(a.agent)}">${esc(a.agent)}</strong><time>${fmt(a.at)}</time>
  <span class="boardBadge ${a.signal==='Working'?'active':a.signal==='Needs attention'?'blocked':a.signal==='Reply recorded'?'review':'todo'}">${esc(a.signal)}</span></span>
  <span translate="no">${esc(a.title)}</span>
  <small><span>User requests</span> ${a.rounds} · <span>File events</span> ${a.files} · <span>Issues</span> ${a.errors} · <span>View session</span> ↗</small>
 </button>`
 return '<h3>Session updates</h3>'+rows.slice(0,3).map(row).join('')+(rows.length>3?
  `<details data-track="${esc(p.id)}" ${moreTracked.has(p.id)?'open':''}><summary><span>More sessions</span> (${rows.length-3})</summary>${rows.slice(3).map(row).join('')}</details>`:'')
}
const expandedTasks=new Set()
const boardCount=(arr,key)=>arr.filter(t=>t.status===key).length
const boardFixes={
 status:'Use a listed task status: 待办、进行中、阻塞、待验收、已验收.',
 owner:'Use Codex, Antigravity, DeepSeek, 用户 or 待分配.',
 title:'Enter a task title.',columns:'Use six columns and remove extra pipes.',
 duplicate:'Use unique task titles within each milestone.',
 separator:'Add six separator cells with --- below the header.',
 header:'Restore the standard six-column task header.',empty:'Add a task row below the separator.'
}
function repairLine({line,code}){
 const n=Number.isSafeInteger(line)&&line>0?line:'?'
 const zh='第 '+n+' 行',en='Line '+n
 const where=language==='zh'?zh:language==='both'?zh+' / '+en:en
 const fix=Object.hasOwn(boardFixes,code)?boardFixes[code]:'Check STATE.md'
 return `<span class="boardFix"><b translate="no">${where}</b><span>${fix}</span></span>`
}
function repairSummary(list){
 const affected=list.filter(p=>p.issues?.length)
 if(!affected.length)return ''
 const total=affected.reduce((n,p)=>n+p.issues.length,0)
 const first=affected[0]
 return `<span class="boardRepair"><strong><span>Needs repair</span> · ${total}</strong>
 <span>Progress hidden until repaired.</span>
 <span class="boardExample"><b translate="no">${esc(first.name)}</b>${repairLine(first.issues[0])}</span></span>`
}
function boardShortcut(){
 if(!live)return ''
 const list=data.board?.projects||[],all=list.flatMap(p=>p.tasks)
 const unavailable=data.board?.errors?.length?'<span class="boardRepair"><strong>Task records unavailable</strong><span>Progress hidden while records are unavailable.</span></span>':''
 const repair=unavailable+repairSummary(list)
 return `<button class="boardJump spread wrap" onclick="go('Board')"><span class="row">${icon('Board',20)}<b>Open task board</b></span>
 ${repair||`<span class="row"><span>Accepted</span><b>${boardCount(all,'accepted')} / ${all.length}</b><span>Blocked</span><b>${boardCount(all,'blocked')}</b> →</span>`}</button>`
}
function resetBoard(){boardProject=boardOwner=boardState='';render()}
function boardRow(p,t,id,num){
 return `<details class="boardRow" data-key="${esc(id)}" ${expandedTasks.has(id)?'open':''}>
 <summary><span class="boardDot ${t.status}"></span><span class="boardTitle"><b translate="no">${esc(t.title)}</b>
  <small class="row">${num?'<span>#'+num+'</span>':''}<i style="background:${col(t.owner)||'#97a3b2'}"></i><span>${ownerLabel(t.owner)}</span></small></span>
 <span class="boardBadge ${t.status}">${boardStates[t.status]}</span><span class="boardArrow">⌄</span></summary>
 ${taskFields(p,t)}</details>`
}
body.addEventListener('toggle',e=>{
 const el=e.target
 if(el.matches('.followActivity')&&el.isConnected)activityOpen=el.open
 if(el.dataset.track&&el.isConnected){
  if(el.open)moreTracked.add(el.dataset.track)
  else moreTracked.delete(el.dataset.track)
 }
 if(el.matches('.boardRow')&&el.isConnected){
  if(el.open){expandedTasks.add(el.dataset.key);mountFollow(el)}
  else expandedTasks.delete(el.dataset.key)
 }
},true)
function boardView(){
 if(!live)return empty('Live view required')
 const model=data.board
 if(!model)return empty('Task records unavailable')
 const list=model.projects
 if(boardProject&&!list.some(p=>p.id===boardProject))boardProject=''
 const scoped=list.filter(p=>!boardProject||boardProject===p.id),all=scoped.flatMap(p=>p.tasks)
 const repair=repairSummary(scoped)
 const unavailable=!!model.errors.length&&!boardProject
 const incomplete=unavailable||!!repair
 const count=k=>boardCount(all,k)
 const opt=(val,label,current,raw=false)=>`<option value="${esc(val)}" ${val===current?'selected':''} ${raw?'translate="no"':''}>${esc(label)}</option>`
 let html=`<section class="board">`
 if(model.tracking){
  const active=list.filter(p=>p.activity?.length).length
  html+=`<div class="boardAuto"><b>Automatic tracking</b><span>${model.errors.length||repair?`<span>Projects with activity</span> ${active}`:`${active} / ${list.length}`}</span><small>Activity is separate from accepted tasks.</small></div>`
 }
 if(model.partial)html+='<div class="notice">Some sources unavailable</div>'
 if(model.errors.length)html+=`<div class="notice"><b>Task records unavailable</b> · <span translate="no">${esc(model.errors.join(', '))}</span>${unavailable?' <span>Progress hidden while records are unavailable.</span>':''}</div>`
 if(data.checked-model.scanned>35000)html+='<div class="notice">Some records may be stale.</div>'
 html+=repair
 html+=`<div class="boardTools">
 <select aria-label="Project filter" onchange="boardProject=this.value;render()">${opt('','All projects',boardProject)}${list.map(p=>opt(p.id,p.name+' · '+p.id,boardProject,true)).join('')}</select>
 <select aria-label="Owner" onchange="boardOwner=this.value;render()">${boardOwners.map(v=>opt(v,ownerLabel(v),boardOwner)).join('')}</select>
 <select aria-label="Task status" onchange="boardState=this.value;render()">${opt('','All tasks',boardState)}${Object.entries(boardStates).map(([v,l])=>opt(v,l,boardState)).join('')}${model.tracking?opt('auto','Auto-tracked',boardState):''}</select>
 <button class="action" onclick="resetBoard()">Reset filters</button></div>
 <div class="boardTeam">${agents.map((a,i)=>{
  const rows=all.filter(t=>t.owner===a),open=rows.length-boardCount(rows,'accepted')
  return `<button style="--agent:${col(a)}" aria-pressed="${boardOwner===a}" onclick="boardOwner=boardOwner===agents[${i}]?'':agents[${i}];render()">
   ${mark(a)}<strong>${a}</strong>${incomplete?'':`<span class="boardLoad">${open}</span><small>Open</small>
   <small>${!rows.length?'No tasks assigned':`<span>Accepted</span> ${rows.length-open}/${rows.length}`}</small>`}
   ${model.tracking?`<small class="trackedNum"><span>Tracked sessions</span> ${scoped.flatMap(p=>p.activity||[]).filter(t=>t.agent===a).length}</small>`:''}</button>`
 }).join('')}</div>
 <div class="boardSummary">${Object.entries(boardStates).map(([k,v])=>`<button aria-pressed="${boardState===k}" onclick="boardState=boardState==='${k}'?'':'${k}';render()"><i class="boardDot ${k}"></i><span>${v}</span> ${incomplete?'':`<b>${count(k)}</b>`}</button>`).join('')}</div>
 ${repair?'<p class="mut small">Owner and status filters apply to readable tasks only.</p>':unavailable?'':'<p class="mut small">Totals include all registered tasks in the selected projects.</p>'}`
 let results=0
 for(const p of scoped){
  const rows=p.tasks.filter(t=>(!boardOwner||t.owner===boardOwner)&&(!boardState||t.status===boardState))
  const activity=(!boardState||boardState==='auto')?(p.activity||[]).filter(a=>!boardOwner||boardOwner===a.agent):[]
  const issues=p.issues||[]
  if(!rows.length&&!activity.length&&!issues.length)continue
  results+=rows.length+activity.length+issues.length
  const done=boardCount(p.tasks,'accepted')
  html+=`<article class="card boardCard"><div class="boardHead"><div class="spread wrap"><h2 translate="no">${esc(p.name)}</h2>
  ${issues.length?'<span class="boardBadge review">Needs repair</span>':p.tasks.length?`<div class="row"><b>${done} / ${p.tasks.length}</b><span>Accepted</span></div>`:'<span class="boardBadge todo">Tracking only</span>'}</div>
  ${!issues.length&&p.tasks.length?`<div class="boardBar">${['accepted','active','review','blocked','todo'].map(k=>`<i class="${k}" style="width:${100*boardCount(p.tasks,k)/p.tasks.length}%"></i>`).join('')}</div>`:''}
  <small><span translate="no">${esc(p.id)}</span> · <span>${p.updated?'Updated':'Latest activity'}</span> <time>${fmt(p.updated||p.latest,true)}</time></small></div>`
  if(issues.length)html+=`<div class="boardRepair"><strong>Check STATE.md</strong>${issues.map(repairLine).join('')}</div>`
  if(model.timeline && rows.length && !issues.length)html+=taskTrail(p,rows,model)
  html+=activityView(p,activity)
  for(const milestone of new Set(rows.map(t=>t.milestone))){
   html+=`<h3 ${milestone?'translate="no"':''}>${esc(milestone||'Other tasks')}</h3>`
   for(const t of rows.filter(t=>t.milestone===milestone))html+=boardRow(p,t,JSON.stringify([p.id,milestone,t.title]),model.timeline&&!issues.length?p.tasks.indexOf(t)+1:0)
  }
  html+='</article>'
 }
 if(!results&&(list.length||!unavailable))html+=empty(list.length?'No tasks match these filters.':'No projects registered.')+(!list.length?'<p class="sub">Use the project-management skill to register tasks in Atlas.</p>':'')
 html+=`<small><span>Last board scan</span> · <time id="boardScan">${fmt(model.scanned,true)}</time></small>
 <details class="card boardFolders" ${boardFoldersOpen?'open':''} ontoggle="if(this.isConnected)boardFoldersOpen=this.open"><summary>Activity by folder</summary><p class="mut small">Session activity does not establish ownership or completion.</p>`
 for(const p of projects){
  const rows=data.sessions.filter(s=>s.project===p)
  html+=`<button class="spread wrap" onclick="scope(${attr(p)})"><b translate="no">${esc(p)}</b><span>${[...new Set(rows.map(s=>s.agent))].join(' · ')}</span><time>${fmt(Math.max(...rows.map(s=>s.end)))} ↗</time></button>`
 }
 return html+'</details></section>'
}
let boardFoldersOpen=false

Object.assign(labels,{
 'Task timeline':'任务时间线','Owner changes':'负责人变化','Latest 7 days':'近 7 天','Latest 30 days':'近 30 天',
 'State changes':'状态变化','Show more changes':'更多变化','Show fewer':'收起',
 'Waiting for review':'当前待验收','Current blockers':'当前阻塞','User action':'当前用户待办',
 'Observed changes only. Assignment does not confirm acceptance.':'仅记录观测到的变化，分配不代表接手。',
 'No changes observed in this period.':'本期暂无变化，首次发现只建立基线。',
 'Timeline paused. Check board sources.':'时间线暂停，请检查任务来源。',
 'Times reflect scans. Up to 12 changes per current task.':'时间为扫描时间，每项现有任务最多保留 12 条变化。',
 'Current task filters apply.':'按当前任务筛选。','All changes':'全部变化'
})
let trailDays=7,trailOwners=false
const trailExpanded=new Set()
function taskTrail(p,rows,model){
 if(model.timeline!=='ready')return '<p class="notice">Timeline paused. Check board sources.</p>'
 const items=[]
 for(const r of rows){
  for(const x of (r.changes||[])){
   if(!Array.isArray(x)||x.length!==5)continue
   const [at,a,s,b,t]=x
   if(!Number.isSafeInteger(at)||at>model.scanned||at<model.scanned-86400000*trailDays||
     !boardOwners.includes(a)||!boardOwners.includes(b)||!a||!b||
     !Object.hasOwn(boardStates,s)||!Object.hasOwn(boardStates,t)||(trailOwners&&a===b))continue
   items.push({at,a,s,b,t,n:p.tasks.indexOf(r)+1})
  }
 }
 items.sort((a,b)=>b.at-a.at||a.n-b.n)
 const expanded=trailExpanded.has(p.id)
 const stats=[['Waiting for review',boardCount(rows,'review')],['Current blockers',boardCount(rows,'blocked')],
  ['User action',rows.filter(r=>r.owner==='用户'&&r.status!=='accepted').length]]
 const line=({at,a,s,b,t,n})=>`<div class="taskChange">
  <time>${fmt(at,true)}</time><b>#${n}</b>
  <div><span>${a===b?'State changes':'Owner changes'}</span> · <span>${esc(ownerLabel(a))}</span>
  <span>${boardStates[s]}</span> → <strong><span>${esc(ownerLabel(b))}</span> <span>${boardStates[t]}</span></strong></div></div>`
 return `<section class="taskTrail">
  <div class="spread wrap"><strong>Task timeline</strong><small>Current task filters apply.</small></div>
  <div class="trailStats">${stats.map(([k,n])=>`<div><b>${n}</b> <span>${k}</span></div>`).join('')}</div>
  <div class="trailControls">${[7,30].map(d=>`<button aria-pressed="${d===trailDays}" onclick="trailDays=${d};render()">Latest ${d} days</button>`).join('')}
   <button aria-pressed="${trailOwners}" onclick="trailOwners=!trailOwners;render()">Owner changes</button></div>
  ${items.length?items.slice(0,expanded?items.length:4).map(line).join(''):'<p>No changes observed in this period.</p>'}
  ${items.length>4?`<button onclick="trailExpanded.${expanded?'delete':'add'}(${attr(p.id)});render()">${expanded?'Show fewer':'Show more changes'}</button>`:''}
  <small>Observed changes only. Assignment does not confirm acceptance.</small>
  <small>Times reflect scans. Up to 12 changes per current task.</small>
 </section>`
}

// Follow-up uses recorded ownership and evidence only. The directory resolves actions.
Object.assign(labels,{
 'Follow-up':'跟进与灵感',
 'All tasks and saved ideas. Folder and time filters apply to activity below.':'这里汇总全部任务和收藏。文件夹与时间只筛选下方的活动统计。',
 'Activity and statistics':'活动与统计','My decisions':'等我决定','My reviews':'我来验收',
 'Blocked tasks':'受阻','To verify':'待核对','For me':'需要我处理','Back to my tasks':'回到我的事项',
 'Nothing needs you right now.':'暂时不用你处理','No tasks in this group.':'这一组暂无任务。',
 'Only readable tasks are shown. Check the board for missing records.':'仅展示可读任务，请到看板核对缺项。',
 'Recent results':'最近成果','No accepted results yet.':'暂无已验收的成果。',
 'Task details':'任务详情','View details':'查看详情','Not recorded':'未记录','Project updated':'项目更新',
 'Status observed':'观察到状态变化','No linked session':'未指定联系人','More':'展开全部',
 'Contact unavailable':'暂时无法核实联系人','Review the last exchange':'回顾上次对话',
 'Pick up later':'接着想','Outside the task list':'不计入待办',
 'Save a task or session from its details.':'打开任务或会话详情，收藏想继续的内容。',
 '☆ Save for later':'☆ 收藏到接着想','★ Saved':'★ 已收藏','Remove saved item':'移除收藏',
 'Saved in this browser only. Clearing site data removes saved items.':'仅保存在当前浏览器。清除网站数据会丢失收藏。',
 'Changes last only until this page reloads.':'无法持久保存，本次更改仅保留到刷新前。',
 'Saved item unavailable':'收藏的来源暂不可用','Loading saved items…':'正在读取收藏…'
})
const followLabels={decision:'My decisions',accept:'My reviews',blocked:'Blocked tasks',check:'To verify'}
const followColors={decision:'warn',accept:'good',blocked:'bad',check:'blue'}
const hasRecord=v=>typeof v==='string'&&!['','-','—','待补','待查','无','N/A'].includes(v.trim())
function followKind(t){
 if(Object.hasOwn(t,'followKind'))return Object.hasOwn(followLabels,t.followKind)?t.followKind:''
 if(t.owner==='用户'&&t.status!=='accepted')
  return t.status==='review'&&!t.incomplete&&hasRecord(t.evidence)&&hasRecord(t.result)?'accept':'decision'
 return t.status==='blocked'?'blocked':t.status==='review'?'check':''
}
function followTarget(t){
 return t.followAlias?`<div class="followTarget" data-alias="${esc(t.followAlias)}"></div>`:''
}
function mountFollow(root){
 for(const host of root.querySelectorAll('.followTarget')){
  if(host.closest('.boardRow:not([open])')||host.dataset.mounted)continue
  host.dataset.mounted='1'
  const sid=data.sessions[host.dataset.session]?.id
  if(typeof window.atlasFollow==='function'&&(sid||host.dataset.alias))
   window.atlasFollow(host,sid?{sid}:{alias:host.dataset.alias})
  else host.textContent=localized('Contact unavailable')
 }
 if(root.querySelector('.ideaList,.ideaToggle'))refreshIdeas()
}
function taskFields(p,t){
 const value=(label,v)=>`<div><dt>${label}</dt><dd>${hasRecord(v)?'<span translate="no">'+esc(v)+'</span>':'<span class="mut">Not recorded</span>'}</dd></div>`
 return `<dl class="followFields">${t.incomplete||t.followMissing?'<dt class="boardMissing">Missing evidence or result</dt>':''}
 ${value('Evidence',t.evidence)}${value('Result or blocker',t.result)}${value('Next step',t.action)}</dl>
 <div class="row wrap followDestination">${followTarget(t)||'<small>No linked session</small>'}${ideaButton(taskSource(p,t))}</div>`
}
let followGroup='',activityOpen=false
const followExpanded=new Set()
function moreFollow(name,total){
 return total<=3?'':`<button class="action followMore" aria-expanded="${followExpanded.has(name)}" onclick="followExpanded.${followExpanded.has(name)?'delete':'add'}('${name}');${name==='ideas'?'refreshIdeas()':'render()'}"><span>${followExpanded.has(name)?'Show fewer':'More'}</span> (${total})</button>`
}
function taskInfo(pi,ti){
 const p=data.board?.projects[pi],t=p?.tasks[ti]
 if(!t)return
 show('Task details',`<h2 translate="no">${esc(t.title)}</h2><div class="sub"><span translate="no">${esc([p.name,t.milestone].filter(Boolean).join(' · '))}</span>
 · <span>${esc(ownerLabel(t.owner))}</span> · <span>${boardStates[t.status]}</span></div>${taskFields(p,t)}`)
}
function followCard({p,t,pi,ti,kind,at},done){
 const open=`taskInfo(${pi},${ti})`
 const line=(label,v)=>`<p class="followLine"><b>${label}</b> ${hasRecord(v)?'<span translate="no">'+esc(v)+'</span>':'<span>Not recorded</span>'}</p>`
 return `<article class="followCard"><div class="row wrap"><span class="tag ${followColors[kind]||'good'}">${followLabels[kind]||'Accepted'}</span>
 <small translate="no">${esc(p.name)}</small><small>${esc(ownerLabel(t.owner))}</small></div>
 <button class="followTitle" translate="no" onclick="${open}">${esc(t.title)}</button>
 ${kind==='accept'?line('Evidence',t.evidence):''}
 ${line('Result or blocker',t.result)}${done?'':line('Next step',t.action)}
 <div class="row wrap followControls">${done?'':followTarget(t)}<button class="action" onclick="${open}">View details</button>
 ${at||p.updated?`<small><span>${at?'Status observed':'Project updated'}</span> <time>${fmt(at||p.updated)}</time></small>`:''}</div></article>`
}
function followOverview(){
 const model=data.board,list=model?.projects||[]
 const stale=!!notice||data.checked-model?.scanned>35000
 const partial=!model||model.errors?.length||model.partial||list.some(p=>p.issues?.length)
 const rows=list.flatMap((p,pi)=>p.tasks.map((t,ti)=>{
  const at=(t.changes||[]).reduce((last,x)=>Array.isArray(x)&&x.length===5&&Number.isSafeInteger(x[0])&&x[0]<=model.scanned&&x[3]===t.owner&&x[4]===t.status?Math.max(last,x[0]):last,0)
  return {t,p,pi,ti,kind:followKind(t),at}
 })).sort((a,b)=>b.at-a.at||(b.p.updated||0)-(a.p.updated||0))
 const needs=rows.filter(r=>followGroup?r.kind===followGroup:['decision','accept'].includes(r.kind))
 const done=rows.filter(r=>r.t.status==='accepted'&&!r.t.incomplete&&!r.t.followMissing&&hasRecord(r.t.evidence)&&hasRecord(r.t.result))
 const cards=(set,key,emptyText)=>set.length?set.slice(0,followExpanded.has(key)?set.length:3).map(r=>followCard(r,key==='done')).join('')+moreFollow(key,set.length):empty(emptyText)
 return `<section class="follow">
 <div class="followTabs">${Object.entries(followLabels).map(([k,title])=>`<button class="card" aria-pressed="${followGroup===k}" onclick="followGroup=followGroup==='${k}'?'':'${k}';followExpanded.delete('tasks');render()">
 <span>${title}</span><strong class="tag ${followColors[k]}">${rows.filter(r=>r.kind===k).length}</strong></button>`).join('')}</div>
 ${partial?'<div class="notice">Only readable tasks are shown. Check the board for missing records.</div>':stale?'<div class="notice">Some records may be stale.</div>':''}
 <div class="grid"><div class="panel"><section class="card">
 <div class="head spread wrap"><h2>${followLabels[followGroup]||'For me'}</h2>${followGroup?`<button class="action" onclick="followGroup='';followExpanded.delete('tasks');render()">Back to my tasks</button>`:''}</div>
 ${cards(needs,'tasks',partial||stale?'Some sources unavailable':followGroup?'No tasks in this group.':'Nothing needs you right now.')}</section>
 <section class="card"><div class="head"><h2>Recent results</h2></div>${cards(done,'done',partial?'Some sources unavailable':'No accepted results yet.')}</section></div>
 <section class="card"><div class="head spread wrap"><h2>Pick up later</h2><small>Outside the task list</small></div><div class="ideaList"></div></section>
 </div></section>`
}

// Only digests leave memory. Rebuild labels from the current model, never from storage.
const ideaStore='atlas-ideas-v1',ideaKeys=new Map()
let ideas=[],ideasTemporary=!window.crypto?.subtle,ideaGeneration=0
if(live&&!ideasTemporary){
 try{
  const saved=JSON.parse(localStorage.getItem(ideaStore)||'[]')
  if(!Array.isArray(saved)||saved.some(v=>typeof v!=='string'||!/^[0-9a-f]{64}$/.test(v)))throw Error()
  ideas=[...new Set(saved)]
 }catch{ideasTemporary=true}
}
function ideaKey(source){
 if(!ideaKeys.has(source)){
  const temporary='temp-'+ideaKeys.size
  const key=window.crypto?.subtle?crypto.subtle.digest('SHA-256',new TextEncoder().encode(source))
   .then(buf=>Array.from(new Uint8Array(buf),x=>x.toString(16).padStart(2,'0')).join(''))
   .catch(()=>{ideasTemporary=true;return temporary}):Promise.resolve(temporary)
  ideaKeys.set(source,key)
 }
 return ideaKeys.get(source)
}
function ideaNote(){
 return ideasTemporary?'Changes last only until this page reloads.':'Saved in this browser only. Clearing site data removes saved items.'
}
function storeIdea(key,remove){
 ideas=ideas.filter(k=>k!==key)
 if(!remove)ideas.unshift(key)
 if(!ideasTemporary){
  try{localStorage.setItem(ideaStore,JSON.stringify(ideas))}catch{ideasTemporary=true}
 }
 refreshIdeas()
}
function ideaButton(source){
 return `<button class="btn ideaToggle" data-source="${esc(source)}" disabled>☆ Save for later</button><small class="ideaNote">${ideaNote()}</small>`
}
function sessionTarget(i){return `<div class="followTarget" data-session="${i}"></div>`}
function sessionActions(s){
 return `<div class="row wrap followDestination">${sessionTarget(data.sessions.indexOf(s))}${ideaButton('atlas-idea-v1/'+s.id)}</div>`
}
function taskSource(p,t){return 'atlas-task-v1/'+JSON.stringify([p.id,t.milestone||'',t.title])}
async function refreshIdeas(){
 const generation=++ideaGeneration
 for(const note of document.querySelectorAll('.ideaNote'))note.textContent=localized(ideaNote())
 for(const button of document.querySelectorAll('.ideaToggle')){
  if(button.closest('.boardRow:not([open])'))continue
  const source=button.dataset.source
  const load=async()=>{
   const key=await ideaKey(source)
   if(!button.isConnected)return
   const saved=ideas.includes(key)
   button.textContent=localized(saved?'★ Saved':'☆ Save for later')
   button.setAttribute('aria-pressed',String(saved))
   button.onclick=()=>storeIdea(key,ideas.includes(key))
   button.disabled=false
  }
  load()
 }
 const list=document.querySelector('.ideaList')
 if(!list)return
 if(!list.firstChild)list.textContent=localized('Loading saved items…')
 const visible=ideas.slice(0,followExpanded.has('ideas')?ideas.length:3)
 const matches=new Map()
 if(visible.length){
  const wanted=new Set(visible)
  const match=async(source,item)=>{
   const key=await ideaKey(source)
   if(wanted.has(key))matches.set(key,matches.has(key)?null:item)
  }
  await Promise.all([
   ...data.sessions.map((s,i)=>match('atlas-idea-v1/'+s.id,{s,i})),
   ...(data.board?.projects||[]).flatMap((p,pi)=>p.tasks.map((t,ti)=>match(taskSource(p,t),{p,t,pi,ti})))
  ])
 }
 if(generation!==ideaGeneration||!list.isConnected)return
 list.innerHTML=(visible.map(key=>{
  const {s,i,p,t,pi,ti}=matches.get(key)||{}
  const open=s?'openSession('+attr(s.id)+')':'taskInfo('+pi+','+ti+')'
  return `<article class="followCard"><div class="spread wrap"><small translate="no">${esc(s?.project||p?.name)}</small>
   <button class="action ideaRemove">Remove saved item</button></div>
   ${s||t?`<button class="followTitle" translate="no" onclick="${open}">${esc((s||t).title)}</button>
   ${s?`<div class="row wrap">${tag(s.status)}<time class="mut small">${fmt(s.end)}</time></div>`:
   `<p class="followLine"><b>Next step</b> ${hasRecord(t.action)?'<span translate="no">'+esc(t.action)+'</span>':'<span>Not recorded</span>'}</p>`}
   <div class="row wrap followControls">${s?sessionTarget(i):followTarget(t)}<button class="action" onclick="${open}">${s?'Review the last exchange':'View details'}</button></div>`:
   '<p class="mut">Saved item unavailable</p>'}</article>`
 }).join('')||empty('Save a task or session from its details.'))+moreFollow('ideas',ideas.length)+`<p class="ideaNote">${ideaNote()}</p>`
 list.querySelectorAll('.ideaRemove').forEach((button,i)=>button.onclick=()=>storeIdea(visible[i],true))
 translateView(list)
 mountFollow(list)
}
