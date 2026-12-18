icons.Workload='M4 20V10h3v10z M11 20V4h3v16z M18 20v-7h3v7z'
icons.Alerts='M4 17h16l-2-3V9a6 6 0 0 0-12 0v5z M10 20q2 3 4 0'
let acknowledged=new Set(),alertsEnabled=false,metricKind='tool',lastAlert=Date.now()
try{
 acknowledged=new Set(JSON.parse(localStorage.getItem('atlas-seen')||'[]'))
 alertsEnabled=live&&localStorage.getItem('atlas-notify')==='yes'
}catch{}
function historyCut(){return days?data.stamp-days*86400000:0}
function findings(sessions=ss,links=ll){
 const rows=[],cut=historyCut(),blocked=links.filter(l=>l.state==='Blocked')
 for(const s of sessions){
  const records=s.events.filter(e=>e[0]>=cut)
  for(let [at,k,info] of records){
    if(k!=='error'||blocked.some(l=>l.sender===s.id&&l.at===at))continue
    rows.push({s,at,info,kind:'Tool error',key:s.id+'-'+at+'-'+info.slice(0,18)})
  }
  if(s.status==='Error'&&!records.some(e=>e[1]==='error'))rows.push({s,at:s.end,info:'Last turn ended in error',kind:'Session error',key:s.id+'-end-'+s.end})
 }
 for(let l of blocked){
  const s=ses(l.sender)
  if(s)rows.push({s,at:l.at,info:l.origin+' → '+l.target,kind:'Blocked',key:s.id+'-'+l.at+'-'+l.target,link:l})
 }
 return rows.sort((a,b)=>b.at-a.at)
}
function later(r){return r.s.events.some(e=>e[0]>r.at&&e[1]==='answer')}
function unseen(rows){return rows.filter(x=>!acknowledged.has(x.key))}
function markAlerts(keys,undo=false){
 for(let key of keys){if(undo)acknowledged.delete(key);else acknowledged.add(key)}
 try{localStorage.setItem('atlas-seen',JSON.stringify([...acknowledged].slice(-5000)))}catch{storage=false}
 render()
}
function visibleErrors(){
 return findings().filter(r=>(!agent||r.s.agent===agent)&&(!status||(status==='Unread'?!acknowledged.has(r.key):status==='No later reply'?!later(r):status==='Later reply'?later(r):status===r.kind)))
}
async function toggleNotify(){
 if(!live||!('Notification' in window))return
 if(alertsEnabled)alertsEnabled=false
 else {
  alertsEnabled=(await Notification.requestPermission())==='granted'
  if(!alertsEnabled){show('Notifications','Your browser did not grant permission. The Alerts page still works.');return}
 }
 lastAlert=Date.now()
 try{localStorage.setItem('atlas-notify',alertsEnabled?'yes':'no')}catch{}
 render()
}
function checkIncoming(previous){
 if(!live)return
 const fresh=unseen(findings(data.sessions,data.links)).filter(x=>x.at>lastAlert&&x.at>previous-30000)
 if(!fresh.length)return
 lastAlert=Math.max(...fresh.map(x=>x.at))
 if(alertsEnabled&&'Notification' in window&&Notification.permission==='granted'){
  try{const n=new Notification(localized('Atlas · new activity to review'),{body:localized(fresh.length+' error or blocked handoff records. Open Alerts for details.'),tag:'atlas-errors'})
  n.onclick=()=>{window.focus();project='';days=0;go('Alerts')}}catch{}
 }
}
function alertView(){
 let rs=visibleErrors(),has=unseen(rs).length
 let head='<div class="head spread wrap"><div class="row filters wrap"><select aria-label="Filter agent" onchange="agent=this.value;render()">'+opts(agents,agent,'All agents')+'</select><select aria-label="Review status" onchange="status=this.value;render()">'+opts(['Unread','No later reply','Later reply','Blocked','Tool error','Session error'],status,'All records')+'</select></div><div class="row wrap">'+(live&&'Notification'in window?'<button class="btn" onclick="toggleNotify()">'+(alertsEnabled?'Disable':'Enable')+' browser alerts</button>':'')+'<button class="btn" onclick="markAlerts(visibleErrors().map(r=>r.key))" '+(has?'':'disabled')+'>Mark read ('+has+')</button></div></div>'
 return '<div class="card">'+head+'<div class="list">'+(rs.map(r=>{
 const isRead=acknowledged.has(r.key)
 const newer=later(r)
 return '<div class="spread wrap" style="border-top:1px solid var(--line);padding:14px 0"><button class="grow" style="min-width:210px" onclick="'+(r.link?'exchange('+data.links.indexOf(r.link)+')':'openSession('+attr(r.s.id)+')')+'"><div class="row wrap">'+mark(r.s.agent)+'<strong>'+esc(r.s.agent)+'</strong><span class="tag bad">'+r.kind+'</span><small>'+fmt(r.at,true)+'</small></div><div class="ell" style="margin:6px 0">'+esc(r.info)+'</div><div class="ell mut small">'+esc(r.s.project)+' · '+(newer?'Later reply recorded':'No later reply in this session')+'</div></button><button class="btn" onclick="markAlerts([decodeURIComponent('+attr(r.key)+')],'+isRead+')">'+(isRead?'Undo read':'Mark read')+'</button></div>'
 }).join('')||empty('No matching failures.'))+'</div></div><p class="foot">Read state is stored in this browser. Browser alerts require a live tab and permission. Later activity does not guarantee recovery.</p>'
}
const measures={tool:'Tool events',request:'Requests',answer:'Replies',handoff:'Outbound',error:'Errors',file:'File events'}
function summary(group){
 let by={};for(let k of Object.keys(measures))by[k]=0
 let last=null,cut=historyCut()
 for(const s of group)for(let e of s.events)if(e[0]>=cut){
  if(e[1] in by)by[e[1]]++
  if(!last||last.at<e[0])last={at:e[0],s,kind:e[1],label:e[2]}
 }
 return {...by,last,open:group.filter(s=>s.status==='Open turn'||s.status==='Open at capture').length}
}
function digest(group){
 const m=summary(group)
 if(!m.last)return '<p class="mut small">No dated events in this range.</p>'
 const alerts=findings(group,ll.filter(l=>group.some(s=>s.id===l.sender)))
 let text=m.open?m.open+' open at last scan':m.last.kind==='answer'?'Latest event was a reply':m.last.kind==='error'?'Latest event was an error':'Latest event was '+({file:'a file change',handoff:'a handoff',tool:'a tool call',request:'a request'})[m.last.kind]
 return '<div class="box"><div class="spread wrap"><strong>'+esc(text)+'</strong>'+tag(m.last.s.agent)+'</div><p class="text" style="margin:6px 0">'+m.request+' requests · '+m.answer+' replies · '+m.file+' file events · '+m.handoff+' outbound</p><button class="action ell" style="max-width:100%" onclick="openSession('+attr(m.last.s.id)+')">Last session · '+esc(m.last.s.title)+'</button><small class="mut" style="display:block;margin-top:5px">'+(alerts.length?alerts.length+' error records · '+unseen(alerts).length+' unread':'No recorded failures')+'</small></div>'
}
function loadPanel(short=false){
 const rows=agents.map(a=>{const group=ss.filter(s=>s.agent===a);return {a,group,m:summary(group)}})
 const total=rows.reduce((sum,r)=>sum+r.m[metricKind],0)
 let html='<div class="card"><div class="head spread wrap"><h2>Agent workload</h2><select aria-label="Workload measure" onchange="metricKind=this.value;render()">'+Object.keys(measures).map(k=>'<option value="'+k+'" '+(metricKind===k?'selected':'')+'>'+measures[k]+'</option>').join('')+'</select></div><div style="padding:0 20px 16px">'
 for(const {a,m,group} of rows){
  const val=m[metricKind],pct=total?Math.round(val*100/total):0
  html+='<button class="loadrow" onclick="who(\''+a+'\')"><span class="row">'+mark(a)+'<b>'+a+'</b></span><span class="track"><i style="width:'+(total?val*100/total:0)+'%;background:'+col(a)+'"></i></span><b class="num">'+val+'</b><small>'+pct+'%</small></button>'
 }
 html+='</div><div class="footer spread wrap"><small>Share of '+total+' '+measures[metricKind].toLowerCase()+' · counts reflect logging coverage</small>'+(short?'<button class="action" onclick="go(\'Workload\')">See activity ↗</button>':'')+'</div></div>'
 if(short)return html
 let first=historyCut()||Math.min(...ss.map(s=>s.start||s.end),data.stamp-3600000)
 let width=Math.max(60000,(data.stamp-first)/24),buckets=Array.from({length:24},()=>[0,0,0])
 rows.forEach(({group},i)=>group.forEach(s=>s.events.forEach(([at,k])=>{
   if(at>=first&&k===metricKind)buckets[Math.min(23,Math.floor((at-first)/width))][i]++
 })))
 let max=Math.max(1,...buckets.map(r=>r.reduce((a,b)=>a+b)))
 html+='<div class="card section"><div class="spread wrap"><h2>Activity over time</h2><small>'+measures[metricKind]+' · 24 intervals</small></div><div class="histogram">'+buckets.map((arr,i)=>{
   let label=fmt(first+i*width)+' — '+agents.map((a,j)=>a+' '+arr[j]).join(', ')
   return '<button title="'+esc(label)+'" aria-label="'+esc(label)+'" onclick="show(\'Activity interval\',decodeURIComponent('+attr(label)+'))">'+arr.map((n,j)=>'<span style="height:'+100*n/max+'%;background:'+colors[j]+'"></span>').join('')+'</button>'
 }).join('')+'</div><div class="spread"><small>'+fmt(first)+'</small><small>'+fmt(data.stamp)+'</small></div><div class="legend">'+agents.map(a=>'<span class="row"><i class="dot" style="background:'+col(a)+'"></i>'+a+'</span>').join('')+'</div></div>'
 return '<div class="panel">'+html+'<div class="cards">'+rows.map(({a,m,group})=>'<div class="card section"><div class="spread"><h2>'+a+'</h2><small>'+group.length+' sessions</small></div>'+digest(group)+'</div>').join('')+'</div></div>'
}
function attention(){
 const events=findings(),daily=unseen(events).filter(e=>e.at>data.stamp-86400000),recent=daily.filter(r=>!later(r))
 return '<div class="card"><div class="head spread"><h2>Review queue</h2><button class="action" onclick="go(\'Alerts\');status=\'No later reply\';render()">Alerts ↗</button></div><div class="section" style="padding-top:0"><div class="row"><b style="font-size:25px">'+recent.length+'</b><span class="mut small">unread with no later reply · 24h</span></div><p class="mut small" style="margin:4px 0 8px">'+(daily.length-recent.length)+' other unread records have later replies.</p>'+ (recent.length?recent.slice(0,3).map(r=>'<button class="feeditem" onclick="openSession('+attr(r.s.id)+')"><div class="spread"><strong>'+r.s.agent+' · '+r.kind+'</strong><time>'+fmt(r.at)+'</time></div></button>').join(''):'<p class="box mut text">No outstanding records in this view. Check Alerts to review earlier errors.</p>')+'</div></div>'
}
