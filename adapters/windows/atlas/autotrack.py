"""Project discovery from the existing local event index, with no model calls."""
import hashlib
import json
import re
from board import ROOT, clean, text

CONFIG=ROOT.parent/'tracking.json'
DAY=86400000
GENERIC={'codex','unassigned','new-chat','default-workspace','desktop','documents','google','games','游戏','downloads','home','workspace','projects','temp'}
PROBE=re.compile(r'(?i)peer_connection_test|(?:connectivity|connection|communication) (?:test|check|probe)|(?:reply|return|respond) (?:with )?(?:only|exact)|(?:AGY|DSH|Codex|DeepSeek|Antigravity)_[a-z0-9]{3,}|^(?:test (?:the |registered )*(?:workbench|mcp)|check only the new okuse|use only the workbench public_docs|text-only consultation|read-only consultation)|连通性测试|连接测试')
INTERNAL=re.compile(r'(?i)^\s*(?:<system-reminder>|<environment_context>|<send_user_message_question_reply>|<app-context>|<turn_aborted>|<permissions instructions>|## Referenced ChatGPT conversation:|<local-command-)')
PRIVATE=re.compile(r'(?i)password|token\b|authorization|验证码|配对码|密码|私钥|密钥|[a-z]:[\\/]|https?:|[^\s]+@[^\s]+|\[redacted\]|[a-z0-9_-]{28,}')
KEY=re.compile('[a-zA-Z0-9_-]{1,48}')

def thread(session):
    return hashlib.sha256(session['id'].encode()).hexdigest()[:16]

def config(path=CONFIG):
    if not path.exists():return {}
    data=json.loads(text(path))
    if not isinstance(data,dict):raise ValueError('invalid preferences')
    if not isinstance(data.get('enabled',True),bool):raise ValueError('enabled')
    if type(data.get('days',30)) is not int or not 1<=data.get('days',30)<=36500:raise ValueError('days')
    for section in ('threads','workspaces','names'):
        if not isinstance(data.get(section,{}),dict):raise ValueError(section)
        for key,value in data.get(section,{}).items():
            if not KEY.fullmatch(key) or not isinstance(value,str) or (section!='names' and value and not KEY.fullmatch(value)):
                raise ValueError(section)
    closed=data.get('closedThrough',{})
    if not isinstance(closed,dict) or not all(isinstance(v,int) for v in closed.values()):
        raise ValueError('closedThrough')
    return data

def concise(title,fallback):
    if not title or PRIVATE.search(title) or INTERNAL.search(title) or title.startswith('Session '):
        return fallback
    return clean(title)[:64]

def track(session,now,rules,linked):
    s=session
    if s['mode']=='Archive' or s.get('parent') or s['id'] in linked:return
    if s['project'] in ('Peer requests','PeerSetup') or re.search('Mnemon · Idle review|^Peer consultation ·',s['title'],re.I):return
    requests=[e for e in s['events'] if e[1]=='request' and not INTERNAL.search(e[2])]
    if not requests:return
    last=requests[-1]
    if all(PROBE.search(e[2]) or re.search(r'(?i)acknowledge with (?:AGY|DSH)_OK_',e[2]) for e in requests):return
    digest=thread(s)
    if last[0] <= rules.get('closedThrough',{}).get(digest,-1):return
    ws=s.get('workspace','')
    chosen=rules.get('threads',{}).get(digest,rules.get('workspaces',{}).get(ws))
    if chosen=='':return
    when=max(s['end'],last[0])
    age=max(0,now-when)
    if not chosen and age>rules.get('days',30)*DAY and s['status'] not in ('Open turn','Unresolved','Error') and any(e[1]=='answer' and e[0]>=last[0] for e in s['events']):return
    shared=not ws or s['project'].lower() in GENERIC
    ident=chosen or ('chat-'+digest if shared else 'work-'+ws)
    title=concise(s['title'],s['agent']+' · '+digest[:6])
    name=rules.get('names',{}).get(ident,title if shared else s['project'])
    events=[e for e in s['events'] if e[0]>=last[0]]
    replied=any(e[1]=='answer' for e in events)
    if s['status']=='Stopped':signal='Stopped'
    elif s['status']=='Error':signal='Needs attention'
    elif s['status']=='Open turn' and age<=900000:signal='Working'
    elif s['status']=='Open turn' or s['status']=='Unresolved':signal='No recent update'
    elif replied:signal='Reply recorded'
    elif age<=900000 and s['status'] not in ('Idle','Ended'):signal='Recent request'
    else:signal='Outcome unclear'
    title=rules.get('names',{}).get('t-'+digest,title)
    return ident,clean(name),dict(agent=s['agent'],sid=s['id'],title=clean(title),at=when,signal=signal,
        issued=last[0],thread=digest,rounds=len(requests),
        files=sum(e[1]=='file' for e in events),errors=sum(e[1]=='error' for e in events),
        calls=sum(e[1]=='handoff' for e in events),partial=bool(s.get('partial')))

def apply(view,data,now,rules=None):
    if rules is None:rules=config()
    if rules.get('enabled',True) is False:return
    if type(rules.get('days',30)) is not int or not 1<=rules.get('days',30)<=36500:raise ValueError('days')
    known={p['id']:p for p in view['projects']}
    linked={l['receiver'] for l in data.get('links',[]) if l.get('receiver')}
    for session in data['sessions']:
        entry=track(session,now,rules,linked)
        if not entry:continue
        key,name,row=entry
        if key in view['errors']:continue
        if key not in known:
            known[key]=dict(id=key,name=name,tasks=[],updated=0)
        p=known[key]
        p.setdefault('activity',[]).append(row)
        p['latest']=max(p.get('latest',0),row['at'])
    for p in known.values():
        if p.get('activity'):p['activity'].sort(key=lambda a:-a['at'])
    view['projects']=sorted(known.values(),key=lambda p:-max(p.get('latest',0),p['updated']))
    view['tracking']=True
    view['days']=rules.get('days',30)
    view['partial']=bool(data.get('warnings'))

def index(view):
    # Local discovery ledger: no messages, raw session IDs, credentials or absolute paths.
    return {p['id']:[{k:a[k] for k in ('thread','agent','at','signal','issued','rounds','files','calls','errors')}
            for a in p.get('activity',[])] for p in view['projects'] if p.get('activity')}
