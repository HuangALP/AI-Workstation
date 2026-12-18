icons.Board='M3 4h18v16H3z M9 4v16 M15 4v16 M5.5 8h1 M11.5 8h1 M17.5 8h1 M11.5 12h1'
Object.assign(labels,{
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
const expandedTasks=new Set()
const boardCount=(arr,key)=>arr.filter(t=>t.status===key).length
function boardShortcut(){
 if(!live)return ''
 const list=data.board?.projects||[],all=list.flatMap(p=>p.tasks)
 return `<button class="boardJump spread wrap" onclick="go('Board')"><span class="row">${icon('Board',20)}<b>Open task board</b></span>
 <span class="row"><span>Accepted</span><b>${boardCount(all,'accepted')} / ${all.length}</b><span>Blocked</span><b>${boardCount(all,'blocked')}</b> →</span></button>`
}
function resetBoard(){boardProject=boardOwner=boardState='';render()}
function boardRow(t,id){
 const value=(label,v)=>v&&v!=='—'&&v!=='-'?`<div><dt>${label}</dt><dd translate="no">${esc(v)}</dd></div>`:''
 return `<details class="boardRow" data-key="${esc(id)}" ${expandedTasks.has(id)?'open':''}>
 <summary><span class="boardDot ${t.status}"></span><span class="boardTitle"><b translate="no">${esc(t.title)}</b>
 <small class="row"><i style="background:${col(t.owner)||'#97a3b2'}"></i><span>${ownerLabel(t.owner)}</span></small></span>
 <span class="boardBadge ${t.status}">${boardStates[t.status]}</span><span class="boardArrow">⌄</span></summary>
 <dl>${t.incomplete?'<dt class="boardMissing">Missing evidence or result</dt>':''}${value('Evidence',t.evidence)}${value('Result or blocker',t.result)}${value('Next step',t.action)}</dl></details>`
}
body.addEventListener('toggle',e=>{
 const el=e.target
 if(el.matches('.boardRow')&&el.isConnected){
  if(el.open)expandedTasks.add(el.dataset.key)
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
 const count=k=>boardCount(all,k)
 const opt=(val,label,current,raw=false)=>`<option value="${esc(val)}" ${val===current?'selected':''} ${raw?'translate="no"':''}>${esc(label)}</option>`
 let html=`<section class="board">`
 if(model.errors.length)html+=`<div class="notice"><b>Task records unavailable</b> · <span translate="no">${esc(model.errors.join(', '))}</span></div>`
 if(data.checked-model.scanned>35000)html+='<div class="notice">Some records may be stale.</div>'
 html+=`<div class="boardTools">
 <select aria-label="Project filter" onchange="boardProject=this.value;render()">${opt('','All projects',boardProject)}${list.map(p=>opt(p.id,p.name+' · '+p.id,boardProject,true)).join('')}</select>
 <select aria-label="Owner" onchange="boardOwner=this.value;render()">${boardOwners.map(v=>opt(v,ownerLabel(v),boardOwner)).join('')}</select>
 <select aria-label="Task status" onchange="boardState=this.value;render()">${opt('','All tasks',boardState)}${Object.entries(boardStates).map(([v,l])=>opt(v,l,boardState)).join('')}</select>
 <button class="action" onclick="resetBoard()">Reset filters</button></div>
 <div class="boardTeam">${agents.map((a,i)=>{
  const rows=all.filter(t=>t.owner===a),open=rows.length-boardCount(rows,'accepted')
  return `<button style="--agent:${col(a)}" aria-pressed="${boardOwner===a}" onclick="boardOwner=boardOwner===agents[${i}]?'':agents[${i}];render()">
   ${mark(a)}<strong>${a}</strong><span class="boardLoad">${open}</span><small>Open</small>
   <small>${!rows.length?'No tasks assigned':`<span>Accepted</span> ${rows.length-open}/${rows.length}`}</small></button>`
 }).join('')}</div>
 <div class="boardSummary">${Object.entries(boardStates).map(([k,v])=>`<button aria-pressed="${boardState===k}" onclick="boardState=boardState==='${k}'?'':'${k}';render()"><i class="boardDot ${k}"></i><span>${v}</span> <b>${count(k)}</b></button>`).join('')}</div>
 <p class="mut small">Totals include all registered tasks in the selected projects.</p>`
 let results=0
 for(const p of scoped){
  const rows=p.tasks.filter(t=>(!boardOwner||t.owner===boardOwner)&&(!boardState||t.status===boardState))
  if(!rows.length)continue
  results+=rows.length
  const done=boardCount(p.tasks,'accepted')
  html+=`<article class="card boardCard"><div class="boardHead"><div class="spread wrap"><h2 translate="no">${esc(p.name)}</h2>
  <div class="row"><b>${done} / ${p.tasks.length}</b><span>Accepted</span></div></div>
  <div class="boardBar">${['accepted','active','review','blocked','todo'].map(k=>`<i class="${k}" style="width:${100*boardCount(p.tasks,k)/p.tasks.length}%"></i>`).join('')}</div>
  <small><span translate="no">${esc(p.id)}</span> · <span>Updated</span> <time>${fmt(p.updated,true)}</time></small></div>`
  for(const milestone of new Set(rows.map(t=>t.milestone))){
   html+=`<h3 ${milestone?'translate="no"':''}>${esc(milestone||'Other tasks')}</h3>`
   for(const t of rows.filter(t=>t.milestone===milestone))html+=boardRow(t,JSON.stringify([p.id,milestone,t.title]))
  }
  html+='</article>'
 }
 if(!results)html+=empty(list.length?'No tasks match these filters.':'No projects registered.')+(!list.length?'<p class="sub">Use the project-management skill to register tasks in Atlas.</p>':'')
 html+=`<small><span>Last board scan</span> · <time id="boardScan">${fmt(model.scanned,true)}</time></small>
 <details class="card boardFolders" ${boardFoldersOpen?'open':''} ontoggle="if(this.isConnected)boardFoldersOpen=this.open"><summary>Activity by folder</summary><p class="mut small">Session activity does not establish ownership or completion.</p>`
 for(const p of projects){
  const rows=data.sessions.filter(s=>s.project===p)
  html+=`<button class="spread wrap" onclick="scope(${attr(p)})"><b translate="no">${esc(p)}</b><span>${[...new Set(rows.map(s=>s.agent))].join(' · ')}</span><time>${fmt(Math.max(...rows.map(s=>s.end)))} ↗</time></button>`
 }
 return html+'</details></section>'
}
let boardFoldersOpen=false
