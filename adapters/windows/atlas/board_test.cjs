const fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict')
const deps=path.join(require('os').homedir(),'.cache/codex-runtimes/codex-primary-runtime/dependencies')
const {chromium}=require(path.join(deps,'node/node_modules/playwright'))
const read=name=>fs.readFileSync(path.join(__dirname,name),'utf8')
const fake=()=>({stamp:Date.now(),checked:Date.now(),sessions:[],links:[],warnings:[],
 board:{scanned:Date.now(),revision:1,errors:[],projects:[{id:'sample',name:'交付清单',updated:Date.now(),tasks:
 ['active','review','blocked','accepted','todo'].map((status,i)=>({status,title:['配置工作环境','复核数据','验证交接','记录结果','交付说明'][i],
 owner:['Codex','Antigravity','DeepSeek','Codex','待分配'][i],milestone:'第一阶段',result:'对照原件',action:'确认新版本',evidence:'log <script>bad()</script>'}))}]}})
async function test(){
 // A disposable context with no real profile, network or history endpoint.
 const b=await chromium.launch({channel:'msedge',headless:true,chromiumSandbox:true,args:['--disable-background-networking','--no-first-run','--disable-sync','--host-resolver-rules=MAP * ~NOTFOUND']})
 try{
 const p=await b.newPage({viewport:{width:390,height:844},locale:'zh-CN',isMobile:true,hasTouch:true,serviceWorkers:'block'})
 p.setDefaultTimeout(4000)
 const errors=[]
 p.on('pageerror',e=>errors.push(e.message))
 const d=fake()
 const html=read('index.html').replace('__BOARD_STYLE__',()=>read('board.css')).replace('__BOARD__',()=>read('board.js'))
 .replace('__INSIGHTS__',()=>read('insights.js')).replace('__LANGUAGE__',()=>read('language.js')+'\n'+read('localize.js'))
 .replace('__ATLAS_DATA__',()=>JSON.stringify(d).replaceAll('<','\\u003c'))
 await p.context().route('**/*',r=>{
  const u=new URL(r.request().url())
  if(u.origin!=='http://atlas.invalid')return r.abort()
  if(u.pathname==='/history')return r.fulfill({json:d})
  if(u.pathname==='/')return r.fulfill({contentType:'text/html',body:html})
  return r.abort()
 })
 await p.goto('http://atlas.invalid/#board')
 assert.deepEqual(errors,[])
 assert.equal(await p.locator('.boardRow').count(),5)
 await p.locator('summary').first().click()
 assert((await p.locator('dd').first().textContent()).includes('<script>'))
 d.board.revision++;d.board.projects[0].tasks[2].status='review'
 await p.locator('#refresh').click()
 await p.waitForFunction(()=>document.querySelectorAll('.boardBadge.review').length===2)
 assert.equal(await p.locator('.boardRow[open]').count(),1)
 await p.locator('.boardTeam button').nth(1).click()
 assert.equal(await p.locator('.boardRow').count(),1)
 await p.locator('.boardTools .action').click()
 await p.locator('.boardTools select').last().selectOption('review')
 assert.equal(await p.locator('.boardRow').count(),2)
 await p.locator('.boardTools .action').click()
 d.board.tracking=true
 d.board.revision++
 d.board.projects.push({id:'auto1',name:'自动发现的项目',updated:0,latest:Date.now(),tasks:[],activity:[
   {sid:'demo',agent:'DeepSeek',signal:'Recent request',at:Date.now(),title:'检查交付物 <b>文字</b>',rounds:1,files:0,errors:0}]})
 await p.locator('#refresh').click()
 await p.locator('.boardSignal').waitFor()
 assert.equal(await p.locator('.boardCard').count(),2)
 assert.equal(await p.locator('.boardSignal b').count(),0)
 await p.locator('.boardTools select').last().selectOption('auto')
 assert.equal(await p.locator('.boardRow').count(),0)
 assert.equal(await p.locator('.boardSignal').count(),1)
 d.board.revision++
 d.board.projects[1].activity[0].signal='Reply recorded'
 await p.locator('#refresh').click()
 await p.locator('.boardSignal .review').waitFor()
 await p.locator('.boardTools .action').click()
 d.board.revision++;d.board.timeline='ready'
 d.board.projects[0].tasks[0].changes=[
  [d.board.scanned-9*86400000,'Codex','todo','Codex','active'],
  [d.board.scanned-1000,'DeepSeek','active','Codex','active'],
  [d.board.scanned,'PRIVATE','review','Codex','accepted']]
 await p.locator('#refresh').click()
 await p.locator('.taskTrail').waitFor()
 assert.equal(await p.locator('.taskChange').count(),1)
 assert(!/PRIVATE|script|配置工作环境|检查交付物/.test(await p.locator('.taskTrail').innerText()))
 await p.locator('.trailControls button').nth(1).click()
 assert.equal(await p.locator('.taskChange').count(),2)
 await p.locator('.trailControls button').last().click()
 assert.equal(await p.locator('.taskChange').count(),1)
 await p.locator('.boardTools select').nth(1).selectOption('DeepSeek')
 assert.equal(await p.locator('.taskChange').count(),0)
 await p.locator('.boardTools .action').click()
 const [manual,tracked]=d.board.projects
 const sample=p.locator('.boardCard').filter({hasText:'交付清单'})
 const auto=p.locator('.boardCard').filter({hasText:'自动发现的项目'})
 const ratio=/\d+\s*\/\s*\d+/
 const refresh=async()=>{d.board.revision++;await p.locator('#refresh').click()}
 manual.issues=[{line:17,code:'status'},{line:31,code:'owner'}]
 tracked.issues=[{line:42,code:'columns'}]
 await refresh()
 await sample.locator('.boardRepair').waitFor()
 assert.match(await sample.locator('.boardRepair').innerText(),/17[\s\S]*31/)
 assert.equal(await sample.locator('.boardRow').count(),5)
 assert.equal(await sample.locator('.taskTrail').count(),0)
 assert.equal(await sample.locator('.boardBar').count(),0)
 assert.doesNotMatch(await sample.locator('.boardHead .spread').innerText(),ratio)
 assert.doesNotMatch(await p.locator('.boardTeam').innerText(),ratio)
 assert.match(await auto.locator('.boardRepair').innerText(),/42/)
 assert.equal(await auto.locator('.boardSignal').count(),1)
 assert.doesNotMatch(await auto.innerText(),/Tracking only|仅跟踪动态/)
 await p.evaluate(()=>go('Overview'))
 await p.locator('.boardJump .boardRepair').waitFor()
 assert.doesNotMatch(await p.locator('.boardJump').innerText(),ratio)
 await p.locator('.boardJump').click()
 for(const lang of ['zh','both','en']){
  await p.locator('#language').selectOption(lang)
  for(const width of [320,390,768,1280]){
   await p.setViewportSize({width,height:844})
   assert(await p.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),lang+' overflow '+width)
  }
 }
 await p.locator('#language').selectOption('zh')
 await p.setViewportSize({width:390,height:844})
 // With no readable task or activity, the repair card must still stand alone.
 const saved=manual.tasks
 manual.tasks=[]
 await refresh()
 await p.waitForFunction(()=>!document.querySelector('.boardRow'))
 assert.equal(await sample.locator('.boardRepair').count(),1)
 assert.doesNotMatch(await sample.innerText(),/Tracking only|仅跟踪动态/)
 manual.tasks=saved
 manual.issues=[]
 tracked.issues=[]
 await refresh()
 await sample.locator('.boardBar').waitFor()
 assert.equal(await p.locator('.boardRepair').count(),0)
 assert.equal(await sample.locator('.boardRow').count(),5)
 assert.match(await sample.locator('.boardHead .spread').innerText(),/1\s*\/\s*5/)
 assert.match(await auto.innerText(),/仅跟踪动态/)
 if(process.env.ATLAS_BOARD_PREVIEW)await p.screenshot({path:process.env.ATLAS_BOARD_PREVIEW})
 await p.evaluate(()=>go('Overview'))
 await p.locator('.boardJump').click()
 assert(p.url().endsWith('#board'))
 assert.deepEqual(errors,[])
// Never invoke a protocol handler or the OS clipboard. All values are synthetic.
 const js=read('directory.js')
 assert.equal(js.split('location.assign(').length,2)
 const demo=html.replace('/*TEAM_MODULE*/null',()=>js.replace('location.assign(','window.recorded.push('))
 const tab=await b.newPage({locale:'zh-CN',serviceWorkers:'block'})
 tab.setDefaultTimeout(5000)
 const uid='12345678-1234-4234-9234-123456789abc'
 const rows=['工作端','个人端'].map((device,i)=>({device,project:device,role:'示例',alias:i?'Ａ B':'Demo',title:i?'【Ａ B】示例':'【Demo】示例',topics:[],offline:false}))
 let resolve=true
 await tab.addInitScript(()=>{
   window.recorded=[]
   Object.defineProperty(navigator,'clipboard',{value:{async writeText(value){
     if(window.rejectWrite)throw Error()
     window.copied=value
   }}})
 })
 await tab.route('**/*',r=>{
   const u=new URL(r.request().url())
   if(u.origin!=='http://atlas.invalid')return r.abort()
   if(u.pathname==='/')return r.fulfill({contentType:'text/html',body:demo})
   if(u.pathname==='/history')return r.fulfill({json:d})
   if(u.pathname!=='/directory-data')return r.abort()
   if(r.request().headers()['x-atlas-open'])return r.fulfill({json:resolve?{id:uid}:{}})
   return r.fulfill({json:{status:'ok',rows,actions:{0:'a'.repeat(48)}}})
 })
 await tab.goto('http://atlas.invalid/#directory')
 await tab.waitForSelector('.dtOpen')
 assert.equal(await tab.locator('.dtOpen').count(),1)
 await tab.locator('.dtCopy').nth(1).click()
 assert.equal(await tab.evaluate(()=>window.copied),'Ａ B')
 assert.equal(await tab.locator('.dtCopy').nth(1).textContent(),'✓')
 await tab.evaluate(()=>window.rejectWrite=true)
 await tab.locator('.dtCopy').first().click()
 await tab.waitForSelector('.dtHint input')
 assert.equal(await tab.locator('.dtHint input').inputValue(),'Demo')
 assert.deepEqual(await tab.evaluate(()=>window.recorded),[])
 await tab.click('.dtOpen')
 await tab.waitForFunction(()=>window.recorded.length===1)
 assert.equal(await tab.evaluate(()=>window.recorded[0]),'codex://threads/'+uid)
 assert(!(await tab.content()).includes(uid))
 resolve=false
 await tab.click('.dtOpen')
 await tab.waitForSelector('.dtOpen',{state:'detached'})
 assert.equal(await tab.evaluate(()=>window.recorded.length),1)
 assert.equal(await tab.locator('.dtCopy').count(),2)
 await tab.close()

 console.log('Board browser checks passed')
 }finally{await b.close()}
}
test().catch(e=>{console.error(e.message.slice(0,500));process.exitCode=1})
