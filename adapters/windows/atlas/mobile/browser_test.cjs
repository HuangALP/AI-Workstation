const {chromium}=require(require('node:path').join(require('node:os').homedir(),'.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules/playwright'))
const assert=require('node:assert/strict')
// Synthetic endpoints and stubbed writes only. Do not access a system clipboard.
async function checkAliasCopy(page){
 const alias='Ａb  ３校对';
 const ts=new Date().toISOString().replace(/\.\d+Z/,'Z');
 await page.route('**/team',route=>route.fulfill({json:{
  schema:1,verified_at:ts,checked_at:ts,status:'ok',rows:[
   {device:'work',alias,role:'检查书目',offline:false},
   {device:'personal',alias:'ab3校对',role:'检查版次',offline:false}
  ]}}))
 await page.evaluate(()=>{
  window.copyLog=[]
  Object.defineProperty(navigator,'clipboard',{value:{
   writeText:async text=>{window.copyLog.push(text);if(window.denyCopy)throw Error('denied')}
  }})
  Object.defineProperty(document,'execCommand',{value:()=>{window.copyLog.push('UNEXPECTED');return false}})
  if(!window.isSecureContext||!navigator.clipboard.writeText)throw Error('expected secure loopback')
 })
 await page.locator('#view .focus .task summary').first().click()
 await page.getByRole('button',{name:'去通讯录查找'}).first().click()
 await page.locator('#roDevice').selectOption('work')
 await page.locator('#roFilter').selectOption('same')
 const copy=page.locator('#roList .roCopy')
 await copy.waitFor()
 assert.equal(await copy.getAttribute('title'),'复制简称')
 await copy.tap()
 await page.locator('#roList .roCopy.done').waitFor()
 assert.deepEqual(await page.evaluate(()=>window.copyLog),[alias])
 await page.locator('#roLang').click()
 await page.evaluate(()=>{window.denyCopy=true})
 assert.match(await copy.getAttribute('aria-label'),/Copy short name/)
 await copy.press('Enter')
 assert.equal(await page.locator('#roList .roManual input').inputValue(),alias)
 assert.deepEqual(await page.evaluate(()=>window.copyLog),[alias,alias])
 assert.equal(await page.locator('#roList a, #roList .done').count(),0)
 await page.getByRole('button',{name:/返回任务/}).click()
 assert.equal(await page.locator('#view .focus .task[open]').count(),1)
 assert.equal(await page.locator('#roList').count(),0)
 await page.unroute('**/team')
}

async function checkFollow(page){
 await page.reload()
 const card=page.locator('#view .focus .task').first()
 await card.locator('summary').click()
 await card.getByText('依据 · 已登记依据，原件请在电脑端核对。').waitFor()
 await card.getByText('收藏到接着想').click()
 assert.deepEqual(await page.evaluate(()=>Object.keys(localStorage)),['atlas-mobile-task-pins-v1'])
 assert.match(await page.evaluate(()=>localStorage.getItem('atlas-mobile-task-pins-v1')),/^\["[0-9a-f]{16}"\]$/)
 await page.reload()
 const pin=page.locator('#ideas .task')
 await pin.locator('summary').click()
 await pin.getByText('下一步 · 检查手机显示').waitFor()
 await pin.getByText('取消收藏').click()
 assert.equal(await pin.count(),0)
 const Steps=['decision','accept','blocked','check',''].map((Follow,i)=>({
  Group:'阶段',Title:'虚构任务'+i,Owner:'Codex',Status:i===0||i===2?'blocked':'review',Follow,Proof:'已登记截图',Note:'样稿完成',Next:'核对结果'
 }))
 await page.route('**/changes',route=>route.fulfill({json:{Version:'demo',Scanned:Date.now(),Agents:{},Projects:{demo:{Name:'虚构项目',Steps,Owners:{Codex:{blocked:2,review:3}}}}}}))
 await page.locator('#refresh').click()
 await page.getByText('我有 2 项待处理').waitFor()
 assert.deepEqual(await page.locator('.stats button').allTextContents(),['1等我决定','1我来验收','1受阻','1待核对'])
 assert.equal(await page.locator('.focus .task:visible').count(),3)
 assert.match(await card.innerText(),/受阻/)
 await page.getByText('再看 1 项').click()
 assert.equal(await page.locator('.focus .task:visible').count(),4)
 await page.locator('.stats button').nth(1).click()
 assert.equal(await page.locator('.focus .task').count(),1)
 await card.locator('summary').click()
 await card.getByText('依据 · 已登记截图，原件请在电脑端核对。').waitFor()
 await page.setViewportSize({width:320,height:600})
 assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth))
 await page.getByText('显示全部跟进项').click()
 await page.unroute('**/changes')
}

async function run(){
 const browser=await chromium.launch({channel:'msedge',headless:true,chromiumSandbox:true,args:['--disable-background-networking','--no-first-run']})
 try{
  const tablet=process.argv[3]==='tablet'
  const shadow=process.argv[3]==='shadowrocket'
  const ipad=process.argv[3]==='ipad'
  const page=await browser.newPage({locale:'zh-CN',isMobile:true,hasTouch:true,viewport:(tablet||ipad)?{width:820,height:1180}:{width:390,height:844}})
  page.setDefaultTimeout(4000)
  const downloads=[]
  page.on('download',download=>downloads.push(download.suggestedFilename()))
  page.on('response',res=>{
   if(res.request().method()==='POST') console.log('POST origin',res.request().headers().origin,'status',res.status(),'content-type',res.headers()['content-type'],'bytes',res.headers()['content-length'])
  })
  await page.goto(process.argv[2]+'/')
  await page.getByText(ipad?'配对 iPad 上的 Shadowrocket':shadow?'配对 iPhone 上的 Shadowrocket':tablet?'配对这台平板':'配对这部手机').waitFor()
  await page.locator('input').fill(ipad?'0521654987':shadow?'0421654987':tablet?'0321654987':'1234567890')
  await page.locator('button').click()
  await page.getByText('Demo Alpha',{exact:true}).waitFor()
  assert.equal(await page.getByRole('heading',{name:'暂时不用你处理'}).count(),1)
  assert.equal(await page.locator('.stats button').allTextContents().then(x=>x.join(',')),'0等我决定,0我来验收,0受阻,1待核对')
  assert.equal((await page.content()).includes('NEVER_SHOW'),false)
  assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth))
  const wait=page.waitForResponse(r=>r.url().endsWith('/changes'))
  await page.getByRole('button',{name:'刷新',exact:true}).click()
  assert.equal((await wait).status(),204)
  await page.waitForFunction(()=>!document.getElementById('refresh').disabled)
  assert.equal(await page.locator('#notice').textContent(),'')
  for(const [view,label] of [['协作','接手未确认'],['任务树','下一步 · 检查手机显示'],['时间线','最近的变化'],['概览','助手最近动态']]){
   await page.getByRole('button',{name:view,exact:true}).click()
   if(view==='任务树')await page.locator('.step summary').first().click()
   await page.getByText(label,{exact:true}).waitFor()
   assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth))
   if(view==='时间线'){
    await page.getByLabel('事件类别').selectOption('task')
    await page.getByText('复核交接 · 进行中 → 待验收',{exact:true}).waitFor()
    await page.getByLabel('选择项目').selectOption({label:'Demo Bravo'})
    await page.getByText('这个范围内没有可核对的记录。').waitFor()
   }
  }
  if(ipad){
   await page.route('**/changes',route=>route.fulfill({status:503,body:'offline'}))
   await page.locator('#refresh').click()
   await page.getByText('刷新失败，保留上次结果。').waitFor()
   await page.getByText('Demo Alpha',{exact:true}).waitFor()
   await page.unroute('**/changes')
   await page.locator('#refresh').click()
   await page.waitForFunction(()=>document.getElementById('notice').textContent==='')
   await page.route('**/changes',async route=>{
    const base=route.request().headers()['x-atlas-base']
    const patch=base==='changed'
      ? {Version:'removed',Base:base,Removed:['new'],Projects:{}}
      : {Version:'changed',Base:base,Projects:{new:{Name:'Demo Delta',Owners:{DeepSeek:{blocked:1}}}}}
    await route.fulfill({json:{...patch,Scanned:Date.now(),Agents:{}}})
   })
   await page.locator('#refresh').click()
   await page.getByText('Demo Delta').waitFor()
   await page.getByText('Demo Alpha',{exact:true}).waitFor()
   await page.locator('#refresh').click()
   await page.getByText('Demo Delta').waitFor({state:'detached'})
   await page.getByText('Demo Alpha',{exact:true}).waitFor()
   await page.unroute('**/changes')
   await page.locator('#refresh').click()
   await page.waitForFunction(()=>!document.getElementById('refresh').disabled)
   assert.equal(await page.locator('#notice').textContent(),'')
   await page.getByText('Demo Alpha',{exact:true}).waitFor()
  }
  if(tablet||ipad){
   await page.locator('#view .focus .task summary').first().click()
   await page.getByRole('button',{name:'去通讯录查找'}).first().click()
   await page.getByText('仅限已配对的本人手机',{exact:true}).waitFor()
   assert.equal(await page.locator('#roList button,#roList h3').count(),0)
  }
  if(!tablet&&!ipad&&!shadow){
   await checkAliasCopy(page)
   await checkFollow(page)
  }
  assert.equal(page.url(),process.argv[2]+'/')
  assert.equal(downloads.length,0)
  console.log('Dashboard opened without download')
 }finally{await browser.close()}
}
run().catch(err=>{console.error(err.message);process.exitCode=1})
