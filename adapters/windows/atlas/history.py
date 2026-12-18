"""Read-only, local session index. No model reasoning, raw shell commands or tool bodies in the UI."""
import collections, datetime as dt, hashlib, itertools, json, os, re, shutil, sqlite3, subprocess, time
from contextlib import contextmanager
from pathlib import Path
from urllib.parse import unquote

HERE=Path(__file__).resolve().parent
H=Path.home()
C,G,D=H/'.codex',H/'.gemini',H/'.dsh'
A,B,F='Codex','Antigravity','DeepSeek'
TOKEN=re.compile(r'\b(Codex|DeepSeek|Antigravity)_([a-f0-9]{12,32})\b',re.I)
NAME={x.lower():x for x in (A,B,F)}
cache={}

def ms(s):
    if isinstance(s,(float,int)):return int(s if s>10**11 else s*1000)
    try:return max(0,int(dt.datetime.fromisoformat(s.replace('Z','+00:00')).timestamp()*1000))
    except (TypeError,ValueError,AttributeError,OverflowError,OSError):return 0

def safe(s,n=220):
    text=re.sub(r'\s+',' ',str(s or '')).strip()
    text=re.sub(r'(?i)(?:https?://\S+|[\w.+-]+@[\w.-]+\.\w+|(?:password|secret|authorization|api[_ -]?key|access[_ -]?token)\s*[:=]\s*\S+|(?:sk-|ghp_|github_pat_)\S+|[A-Za-z0-9_\-+/=]{45,})','[redacted]',text)
    text=re.sub(r'(?i)[A-Z]:[\\/]Users[\\/][^\\/]+[\\/]','~/',text)
    return text[:n]+('…' if len(text)>n else '')

def project(value):
    p=unquote(str(value or '')).replace('\\','/').rstrip('/')
    if re.search(r'/peer-[\da-f-]{20,}',p,re.I):return 'Peer requests'
    if p.endswith('/new-chat') or not p:return 'Unassigned'
    return safe(p.split('/')[-1],65) or 'Unassigned'

@contextmanager
def connect(p):
    # Normal read-only mode includes uncheckpointed writes. Locked-down Windows readers
    # may need the checkpointed database when SQLite cannot open shared memory.
    for extra in ('','&immutable=1'):
        try:
            conn=sqlite3.connect(p.as_uri()+'?mode=ro'+extra,uri=True,timeout=.3)
            conn.row_factory=sqlite3.Row
            conn.execute('PRAGMA query_only=ON')
            conn.execute('SELECT count(*) FROM sqlite_master').fetchone()
            break
        except sqlite3.Error:
            if 'conn' in locals():conn.close()
            if extra:raise
    try:yield conn
    finally:conn.close()

def new(agent,uid,mode,folder,start,end,title=''):
    # Match the same workspace across Windows paths and file: URIs without exposing paths.
    path=str(folder or '').replace('\\','/')
    if path.lower().startswith('file:///'):path=unquote(path[8:])
    path=path.removeprefix('//?/').rstrip('/').casefold()
    key=hashlib.sha256(path.encode('utf8')).hexdigest()[:16] if path else ''
    return dict(agent=agent,id=agent[0]+':'+uid,mode=mode,project=project(folder),workspace=key,start=ms(start),end=ms(end),
        title=safe(title,88),status='Recorded',events=[],tags=set(),parent='',partial=False)
def event(s,t,kind,label):
    if label:s['events'].append([ms(t) or s['start'],kind,safe(label,370 if kind in ('answer','request') else 100)])
def finish(s):
    s['events'].sort(key=lambda x:x[0])
    if s['events']:
        s['end']=max(s['end'],s['events'][-1][0])
        if not s['start']:s['start']=s['events'][0][0]
    if s['status']=='Open turn' and time.time()*1000-s['end']>900000:s['status']='Unresolved'
    if not s['title']:s['title']=safe(next((e[2] for e in s['events'] if e[1]=='request'),''),88)
    if not s['title']:s['title']='Session '+s['id'][2:10]
    if s['project']=='Peer requests' and re.match('Text-only consultation|Read-only consultation',s['title'],re.I):
        s['title']='Peer consultation · '+s['agent']+' · '+s['id'][2:10]
    return s

def parts(x):
    return ' '.join(str(e.get('text','')) for e in (x or []) if isinstance(e,dict) and str(e.get('type')).lower()=='text')

def command(s,t,item,links):
    cmd=item.get('command') or ''
    cmd=str(cmd[-1] if isinstance(cmd,list) else cmd)
    output=str(item.get('aggregated_output') or '')
    bad=item.get('status')=='failed'
    event(s,t,'error' if bad else 'tool','Shell command failed' if bad else 'Shell command')
    # Match invocations, never references in arbitrary prose, file names or check logs.
    peers=[]
    if re.search(r'(?im)^\s*&\s+(?:"[^"\n]*\\agy\.exe"|\$a|\$cli)\s+(?:--settings \$settings )?-p\s',cmd):
        peers.append(B)
    if re.search(r'(?im)(?:^\s*|\|\s*)&\s+\$(?:d|cli)\s+--profile headless\b',cmd) and '--help' not in cmd:
        peers.append(F)
    for dest in peers:
        state='Attempt'
        if len(peers)==1 and (bad or 'auto-denied' in output or 'MISSING_CREDENTIAL' in output):state='Blocked'
        if re.search(('AGY' if dest==B else 'DSH')+r' exit 0\b',output) or (len(peers)==1 and re.search(r'\b(?:AGY|DSH)_OK',output) and not bad):state='Returned'
        ref=link(s,t,dest,state,'CLI command · timestamp at command end')
        ref['_cmd']=cmd
        links.append(ref)
    if re.search(r'(?i)\$helper\s+-Peer|Ask-Peer\.ps1"?\s+-Peer',cmd):
        for match in re.finditer(r'(Antigravity|DeepSeek) exit=0 (?:exact|exactMatch)=True (?:received|token)=(\w+)',output):
            links.append(link(s,t,match[1],'Verified','Exact CLI challenge reply',match[2]))
        for match in re.finditer(r'(Antigravity|DeepSeek) exit=0 question=',output):
            links.append(link(s,t,match[1],'Returned','CLI consultation · process returned'))
def link(s,t,dest,state,source,token=''):
    return dict(origin=s['agent'],sender=s['id'],target=dest,receiver='',at=ms(t),state=state,source=source,token=token)
def codex(out,links,warn):
    files={f.stem[-36:]:f for folder in ('sessions','archived_sessions') for f in (C/folder).rglob('*.jsonl')}
    parents={}
    try:
        with connect(C/'state_5.sqlite') as c:
            parents=dict(c.execute('select child_thread_id,parent_thread_id from thread_spawn_edges'))
            for r in c.execute('select id,created_at,updated_at,cwd,title,source,archived from threads'):
                if 'guardian' in r['source']:continue
                s=new(A,r['id'],'Archive' if r['archived'] else 'Local',r['cwd'],r['created_at'],r['updated_at'],r['title'])
                if r['id'] in parents:s['parent']='C:'+parents[r['id']]
                out[s['id']]=s
    except sqlite3.Error:warn.append('Codex thread index unavailable. Using session files.')
    for uid,p in files.items():
        try:
            s=out.get('C:'+uid)
            with p.open(encoding='utf-8') as f:
                for line in f:
                    try:x=json.loads(line)
                    except ValueError:continue
                    y=x.get('payload') or {};t=ms(x.get('timestamp'))
                    if x.get('type')=='session_meta':
                        if 'guardian' in str(y.get('source','')):break
                        if not s:s=new(A,uid,'Local',y.get('cwd'),t,t)
                        out[s['id']]=s
                    if not s or x.get('type')!='event_msg':continue
                    k=y.get('type')
                    if k in ('task_started','task_complete','turn_aborted','error'):
                        s['status']={'task_started':'Open turn','task_complete':'Replied','turn_aborted':'Stopped','error':'Error'}[k]
                        s['end']=max(s['end'],t)
                    if k in ('user_message','agent_message') and y.get('phase')!='commentary':
                        event(s,t,'request' if k=='user_message' else 'answer',y.get('message'))
                    it=y.get('item') or {};kind=it.get('type')
                    if kind=='UserMessage':event(s,t,'request',parts(it.get('content')))
                    if kind=='AgentMessage' and it.get('phase') in ('final_answer',None):event(s,t,'answer',parts(it.get('content')))
                    if kind=='CommandExecution':command(s,t,it,links)
                    if kind=='McpToolCall':event(s,t,'error' if it.get('status')=='failed' else 'tool',str(it.get('server'))+' / '+str(it.get('tool')))
                    if kind=='FileChange':event(s,t,'file','File change · '+str(it.get('status','recorded')))
                    if kind=='Extension':event(s,t,'tool',it.get('kind','Extension'))
        except Exception:warn.append('Codex file unavailable · '+uid[:8])
    for s in out.values():
        if not s['events']:s['partial']=True

# Only read known user-visible protobuf fields. Skip all other payloads.
def fields(b):
    it=iter(b)
    def var():
        v=0
        for i in range(10):
            k=next(it);v|=(k&127)<<(7*i)
            if k<128:return v
        raise ValueError
    while True:
        try:
            h=var();w=h%8
            if h<8 or w not in (0,1,2,5):break
            if not w:v=var()
            else:
                n=var() if w==2 else 4 if w==5 else 8
                if n>len(b):break
                v=bytes(itertools.islice(it,n))
            yield h//8,v
        except (ValueError,StopIteration):break
def get(b,k):
    return next((v for n,v in fields(b) if n==k),b'') if isinstance(b,bytes) else b''
def txt(b):
    return b.decode('utf8','replace') if isinstance(b,bytes) else ''
def peer(s,t,name,raw,bad,links):
    match=re.search('ask_(codex|deepseek|antigravity)',name,re.I)
    if not match:return
    tag=TOKEN.search(raw)
    links.append(link(s,t,NAME[match[1].lower()],'Blocked' if bad else 'Returned' if raw else 'Attempt','Peer MCP tool result',tag[0] if tag else ''))
def gravity(out,links,warn):
    for dirname,mode in [('antigravity','Desktop'),('antigravity-cli','CLI')]:
        d=G/dirname
        try:
            with connect(d/'conversation_summaries.db') as c:
                info={r['conversation_id']:r for r in c.execute('select conversation_id,title,workspace_uris,last_modified_time,status,parent_conversation_id from conversation_summaries')}
        except sqlite3.Error:info={};warn.append('Antigravity '+mode+' summary index unavailable.')
        files={p.stem:p for p in (d/'conversations').glob('*.db')}
        for uid in set(files)|set(info):
            if 'A:'+uid in out:continue
            r=info.get(uid)
            try:folder=json.loads(r['workspace_uris'])[0] if r and r['workspace_uris'] else ''
            except Exception:folder=''
            s=new(B,uid,mode,folder,0,r['last_modified_time'] if r else 0,r['title'] if r else '')
            if r and r['parent_conversation_id']:s['parent']='A:'+r['parent_conversation_id']
            if r and 'IDLE' in r['status']:s['status']='Idle'
            if uid in files:
                try:
                    with connect(files[uid]) as c:
                        for k,status,m,payload in c.execute('select step_type,status,metadata,step_payload from steps order by idx'):
                            stamp=get(m,1);sec=get(stamp,1)
                            if not isinstance(sec,int):continue
                            t=sec*1000+(get(stamp,2) or 0)//1000000
                            if not s['start']:s['start']=t
                            s['end']=max(s['end'],t)
                            if k==14:
                                msg=txt(get(get(payload,19),2));event(s,t,'request',msg);s['tags'].update(tag[0] for tag in TOKEN.finditer(msg))
                            elif k==15:
                                ans=txt(get(get(payload,20),1))
                                if ans:event(s,t,'answer',ans)
                            elif k==132:
                                params={};result=''
                                for n,b in fields(get(payload,140)):
                                    if n==1:params[txt(get(b,1))]=txt(get(b,2))
                                    if n==2:result=txt(get(b,1))
                                server=params.get('ServerName','');tool=params.get('ToolName','')
                                bad=status in (6,7) or 'isError: true' in result
                                event(s,t,'error' if bad else 'tool',(server+' / '+tool) if server else 'Agent tool')
                                if server=='peerconsult':peer(s,t,tool,result,bad,links)
                except Exception:s['partial']=True;warn.append('Antigravity steps unavailable · '+uid[:8])
            if not s['events']:s['partial']=True
            if s['end']:out[s['id']]=s
def deepseek(out,links,warn):
    root=D/'sessions'
    files=[p for p in root.rglob('session*.jsonl*') if p.suffix in ('.zstd','.jsonl')]
    node=H/'.cache/codex-runtimes/codex-primary-runtime/dependencies/node/bin/node.exe'
    todo=[]
    for p in files:
        st=p.stat()
        if cache.get(p,(None,))[0]!=(st.st_size,st.st_mtime_ns):todo.append(p)
    if todo:
        result=subprocess.run([str(node) if node.exists() else 'node',str(HERE/'deepseek.cjs')],input=json.dumps(list(map(str,todo))),capture_output=True,timeout=30,encoding='utf-8',creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
        if result.returncode:raise RuntimeError('Node decoding failed')
        for path,line in zip(todo,result.stdout.split('\n')):
            if not line:continue
            st=path.stat();cache[path]=((st.st_size,st.st_mtime_ns),json.loads(line))
    for p in files:
        r=cache[p][1]
        if r.get('error'):warn.append('Unreadable DeepSeek session · '+p.parent.name[-8:]);continue
        s=new(F,r['id'],'Harness',r.get('folder'),r['start'],r.get('end'),r.get('title'))
        s['status']=r.get('status','Recorded');s['partial']=r.get('partial',False)
        for t,k,v in r['events']:
            if k=='request':s['tags'].update(tag[0] for tag in TOKEN.finditer(v))
            if k in ('peer','error') and v.startswith('mcp__peerconsult__'):
                name,_,raw=v.partition(' ');peer(s,t,name,raw,k=='error',links)
            elif k!='peer':event(s,t,k,v.replace('mcp__','').replace('__',' / ') if k=='tool' else v)
        out[s['id']]=s

def collect():
    warn=[];out={};links=[]
    for loader in (codex,gravity,deepseek):
        try:loader(out,links,warn)
        except Exception as exc:warn.append(loader.__name__+' unavailable · '+type(exc).__name__)
    for s in out.values():finish(s)
    for origin,p in [(B,G/'antigravity-cli/peerconsult/checks.log'),(F,D/'peer-cli/checks.log')]:
        if not p.exists():continue
        for row in p.read_text(encoding='utf8').splitlines():
            match=TOKEN.search(row)
            if not match:continue
            token=match[0];at=ms(row.split()[0]);dest=NAME[match[1].lower()]
            hit=next((v for v in links if v['origin']==origin and v['token']==token),None)
            if hit:hit.update(state='Verified',at=at,source='Peer tool + matching check log')
            else:links.append(link({'agent':origin,'id':''},at,dest,'Verified','Peer check log only',token))
    for l in links:
        cmd=l.pop('_cmd','')
        targets=[s for s in out.values() if s['agent']==l['target'] and l['token'] in s['tags']]
        if cmd:
            targets=[]
            for cand in out.values():
                if cand['agent']!=l['target'] or not 0<=l['at']-cand['start']<300000:continue
                req=next((e[2] for e in cand['events'] if e[1]=='request'),'')
                if len(req)>32 and '[redacted]' not in req and req.rstrip('…') in safe(cmd,30000):
                    targets.append(cand)
            if len(targets)==1:
                l['source']+=' · matching request text and time'
                if l['state']=='Attempt' and any(e[1]=='answer' for e in targets[0]['events']):l['state']='Returned'
        if len(targets)==1:
            dst=targets[0];l['receiver']=dst['id']
            src=out.get(l['sender'])
            if src and dst['project']=='Peer requests' and src['project']!='Peer requests':dst['project']=src['project']
        if l['sender'] in out:
            event(out[l['sender']],l['at'],'handoff',l['target']+' · '+l['state'])
    for s in out.values():
        s.pop('tags');s['events'].sort(key=lambda x:x[0])
    return {'sessions':sorted(out.values(),key=lambda s:s['end'],reverse=True),'links':sorted(links,key=lambda l:l['at'],reverse=True),'warnings':warn,'stamp':int(time.time()*1000)}

if __name__=='__main__':
    r=collect()
    print(r['warnings'])
    for k in ('agent','project','status','partial'):print(k,collections.Counter(s[k] for s in r['sessions']))
    print(collections.Counter((l['origin'],l['target'],l['state']) for l in r['links']))
    print(len([l for l in r['links'] if l['receiver']]),'linked receivers')
    print(collections.Counter(e[1] for s in r['sessions'] for e in s['events']))
