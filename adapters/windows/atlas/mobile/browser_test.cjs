const {chromium}=require(require('node:path').join(require('node:os').homedir(),'.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules/playwright'))
const assert=require('node:assert/strict')
async function run(){
 const browser=await chromium.launch({channel:'msedge',headless:true,args:['--disable-background-networking','--no-first-run']})
 try{
  const page=await browser.newPage({locale:'zh-CN',isMobile:true,hasTouch:true,viewport:{width:390,height:844}})
  page.setDefaultTimeout(4000)
  const downloads=[]
  page.on('download',download=>downloads.push(download.suggestedFilename()))
  page.on('response',res=>{
   if(res.request().method()==='POST') console.log('POST origin',res.request().headers().origin,'status',res.status(),'content-type',res.headers()['content-type'],'bytes',res.headers()['content-length'])
  })
  await page.goto(process.argv[2]+'/')
  await page.locator('input').fill('1234567890')
  await page.locator('button').click()
  await page.getByText('Mobile dashboard').waitFor()
  assert.equal(page.url(),process.argv[2]+'/')
  assert.equal(downloads.length,0)
  console.log('Dashboard opened without download')
 }finally{await browser.close()}
}
run().catch(err=>{console.error(err.message);process.exitCode=1})
