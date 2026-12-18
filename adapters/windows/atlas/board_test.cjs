const fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict')
const deps=path.join(require('os').homedir(),'.cache/codex-runtimes/codex-primary-runtime/dependencies')
const {chromium}=require(path.join(deps,'node/node_modules/playwright'))
const read=name=>fs.readFileSync(path.join(__dirname,name),'utf8')
const fake=()=>({stamp:Date.now(),checked:Date.now(),sessions:[],links:[],warnings:[],
 board:{scanned:Date.now(),revision:1,errors:[],projects:[{id:'sample',name:'交付清单',updated:Date.now(),tasks:
 ['active','review','blocked','accepted','todo'].map((status,i)=>({status,title:['配置工作环境','复核数据','验证交接','记录结果','交付说明'][i],
 owner:['Codex','Antigravity','DeepSeek','Codex','待分配'][i],milestone:'第一阶段',result:'对照原件',action:'确认新版本',evidence:'log <script>bad()</script>'}))}]}})
async function test(){
 const b=await chromium.launch({channel:'msedge',headless:true,args:['--disable-background-networking','--no-first-run']})
 try{
 const p=await b.newPage({viewport:{width:390,height:844},locale:'zh-CN',isMobile:true,hasTouch:true})
 p.setDefaultTimeout(4000)
 const errors=[]
 p.on('pageerror',e=>errors.push(e.message))
 const d=fake()
 const html=read('index.html').replace('__BOARD_STYLE__',()=>read('board.css')).replace('__BOARD__',()=>read('board.js'))
 .replace('__INSIGHTS__',()=>read('insights.js')).replace('__LANGUAGE__',()=>read('language.js')+'\n'+read('localize.js'))
 .replace('__ATLAS_DATA__',()=>JSON.stringify(d).replaceAll('<','\\u003c'))
 await p.route('**/*',r=>r.request().url().endsWith('/history')?r.fulfill({json:d}):r.fulfill({contentType:'text/html',body:html}))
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
 for(const lang of ['zh','both','en']){
  await p.locator('#language').selectOption(lang)
  for(const width of [320,390,768,1280]){
   await p.setViewportSize({width,height:844})
   assert(await p.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),lang+' overflow '+width)
  }
 }
 await p.locator('#language').selectOption('zh')
 await p.setViewportSize({width:390,height:844})
 if(process.env.ATLAS_BOARD_PREVIEW)await p.screenshot({path:process.env.ATLAS_BOARD_PREVIEW})
 await p.evaluate(()=>go('Overview'))
 await p.locator('.boardJump').click()
 assert(p.url().endsWith('#board'))
 assert.deepEqual(errors,[])
 console.log('Board browser checks passed')
 }finally{await b.close()}
}
test().catch(e=>{console.error(e.message.slice(0,500));process.exitCode=1})
