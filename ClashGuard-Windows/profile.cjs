'use strict'
const fs=require('node:fs'), path=require('node:path')
function binding(text, expected){
 const profile=text.match(/^current: ([\w-]+)\s*$/m)?.[1]
 const items=text.split(/^- uid: /m).slice(1)
 const find=id=>items.find(s=>s.split(/\r?\n/)[0]===id)
 const selected=find(profile)
 const script=selected?.match(/^    script: ([\w-]+)\s*$/m)?.[1]
 const entry=find(script)
 if(!profile||expected&&profile!==expected||!script||!/^  type: remote\s*$/m.test(selected)||
    !entry||!/^  type: script\s*$/m.test(entry)||entry.match(/^  file: ([\w-]+\.js)\s*$/m)?.[1]!==script+'.js'||
    items.filter(s=>s.match(/^    script: ([\w-]+)\s*$/m)?.[1]===script).length!==1)
   throw Error('Expected one active remote profile with a dedicated script')
 return {profile,script}
}
module.exports=binding
if(require.main===module){
 const dir=path.join(process.env.APPDATA,'io.github.clash-verge-rev.clash-verge-rev')
 const ids=binding(fs.readFileSync(path.join(dir,'profiles.yaml'),'utf8'))
 const file=path.join(dir,'profiles',ids.script+'.js')
 const old=fs.readFileSync(file,'utf8')
 const ours=fs.readFileSync(path.join(__dirname,'ClashGuard.rules.js'),'utf8')
 if(old.trim()!==ours.trim()&&old.trim()&&!/^\/\/ Define main function \(script entry\)\s*function main\(config, profileName\) \{\s*return config;\s*\}\s*$/.test(old))
   throw Error('Custom script found. Preserve and merge manually.')
 if(process.argv.includes('--bind')){
   fs.writeFileSync(path.join(__dirname,'original.bak'),old,{flag:'wx'})
   fs.writeFileSync(path.join(__dirname,'binding.json'),JSON.stringify(ids),{flag:'wx'})
 }
 console.log('Profile check OK')
}
