let language=/^zh/i.test(navigator.language)?'zh':'en'
try{const pref=localStorage.getItem('atlas-language');if(['en','zh','both'].includes(pref))language=pref}catch{}
const nouns={'sessions':'个会话','agents':'个智能体','requests':'条请求','replies':'条回复','tools':'次工具调用','tool events':'次工具调用','file events':'次文件事件','outbound':'次发出调用','errors':'条错误','handoffs':'次协作调用','related handoffs':'条关联调用','project folders':'个项目文件夹','blocked handoff records':'条受阻调用','error records':'条错误记录','unread':'条未读','open at last scan':'个会话在上次扫描时仍在处理'}
function zhText(s){
 if(Object.hasOwn(labels,s))return labels[s]
 let m=s.match(/^(\d+) (.+)$/)
 if(m&&Object.hasOwn(nouns,m[2]))return m[1]+' '+nouns[m[2]]
 if(m&&m[2].startsWith('sessions have missing'))return '有 '+m[1]+' 个会话的时间线不完整或缺失。日志可能遗漏调用，正在写入的记录可能稍后才会显示。看板不展示原始命令输出或私有推理字段，也不打开凭据文件。消息摘要的自动脱敏并不完整，请勿公开此页面。'
 if(m&&m[2].startsWith('other unread records'))return '另有 '+m[1]+' 条未读记录已有后续回复。'
 if(m&&m[2].startsWith('error or blocked handoff'))return '有 '+m[1]+' 条错误或受阻调用，请查看提醒。'
 if(m=s.match(/^(\d+) of (\d+) routes observed$/))return '已记录 '+m[1]+' / '+m[2]+' 条路径'
 if(m=s.match(/^(\d+) of (\d+) milestones$/))return '已完成 '+m[1]+' / '+m[2]+' 个里程碑'
 if(m=s.match(/^Mark read \((\d+)\)$/))return '标为已读 ('+m[1]+')'
 if(m=s.match(/^Share of (\d+) (.+)$/))return '共 '+m[1]+' '+(nouns[m[2]]||m[2])+'，按占比显示'
 if(m=s.match(/^From (Codex|DeepSeek|Antigravity)$/))return '来自 '+m[1]
 if(m=s.match(/^(Codex|DeepSeek|Antigravity) session$/))return m[1]+' 会话'
 if(m=s.match(/^(Codex|DeepSeek|Antigravity) sessions$/))return m[1]+' 会话'
 if(m=s.match(/^(Codex|DeepSeek|Antigravity) to (\w+): (\d+)$/))return m[1]+' 至 '+m[2]+'，共 '+m[3]+' 次'
 if(m=s.match(/^(\d+) records, (\d+) verified$/))return m[1]+' 条记录，'+m[2]+' 条已验证'
 if(m=s.match(/^[Rr]equest (\d+)$/))return '第 '+m[1]+' 条请求'
 if(s==='Topic')return '主题'
 if(s.includes(' · '))return s.split(' · ').map(zhText).join(' · ')
 return s
}
function localized(s){
 if(language==='en')return s
 const cn=zhText(s)
 if(language==='both'&&cn!==s&&s.endsWith(' ↗'))return cn.slice(0,-2)+' / '+s
 return language==='both'&&cn!==s?cn+' / '+s:cn
}
function translateView(root){
 if(language==='en')return
 const walk=document.createTreeWalker(root,NodeFilter.SHOW_TEXT)
 let texts=[],node
 while(node=walk.nextNode())texts.push(node)
 for(const n of texts){
  const parent=n.parentElement
  if(!parent||parent.closest('[translate="no"],code,.task label,.tr .ell,.node text:first-of-type,time'))continue
  const en=n.nodeValue.trim()
  if(!en)continue
  const cn=zhText(en)
  if(cn===en)continue
  if(language==='both'&&parent.closest('svg')){
    n.nodeValue=en.match(/^\d+ sessions$/)?cn+' / '+en.split(' ')[1]:localized(en)
  }else if(language==='both'&&!parent.closest('option,button.action,.tag,.legend,.feeditem .ell')&&parent.matches('h1,h2,.nav,.nav .ell,aside .cap,.sub,.metric small,.metric .mut,.th span,.section.text,.section .text,.under small,.head strong,.label,.box.text,.foot,.mut.small')){
    const group=document.createElement('span'),second=document.createElement('span')
    group.className='language-pair';second.className='english';second.lang='en';second.textContent=en
    group.append(cn,second);n.replaceWith(group)
  }else n.nodeValue=n.nodeValue.replace(en,()=>localized(en))
 }
 for(const el of root.querySelectorAll('[aria-label],[title],[placeholder]')){
   for(const a of ['aria-label','placeholder','title'])if(el.hasAttribute(a))el.setAttribute(a,localized(el.getAttribute(a)))
 }
}
function setLanguage(){
 const select=$('language')
 select.value=language
 document.documentElement.lang=language==='en'?'en':'zh-Hans'
 document.documentElement.dataset.language=language
 document.title='Atlas · '+localized('Agent activity')
 query.placeholder=localized('Find sessions')
 query.setAttribute('aria-label',localized('Search sessions'))
 $('menu').setAttribute('aria-label',localized('Menu'))
 $('refresh').title=localized('Refresh history')
 $('refresh').setAttribute('aria-label',localized('Refresh history'))
 $('closeDrawer').textContent=localized('Close ✕')
}
$('language').onchange=e=>{
 const drafts=Array.from(document.querySelectorAll('.forms input'),n=>n.value)
 language=e.target.value
 try{localStorage.setItem('atlas-language',language)}catch{}
 setLanguage();render()
 document.querySelectorAll('.forms input').forEach((n,i)=>n.value=drafts[i]||'')
 e.target.blur()
}
setLanguage()
