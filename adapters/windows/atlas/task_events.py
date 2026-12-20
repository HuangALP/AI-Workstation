"""Bounded, local observations of curated board rows. Never import prompts or session activity."""
import hashlib,json,os,re,secrets
from pathlib import Path
from board import plain, OWNERS, STATES

STATES_SET=set(STATES.values())
DAY=86400000
LIMIT=12
def identity(pid,row):
    return hashlib.sha256(json.dumps([pid,row['milestone'],row['title']],ensure_ascii=False).encode()).hexdigest()
def valid(v):
    return (type(v)==list and len(v)==3 and type(v[0])==int and 0<v[0]<10**14
            and v[1] in OWNERS and v[2] in STATES_SET)
def snapshot(board,previous):
    now=board['scanned']
    current={}
    projected=[]
    for project in board['projects']:
        for row in project['tasks']:
            key=identity(project['id'],row)
            if key in current:raise ValueError('ambiguous task identity')
            old=previous.get(key,[])
            if not isinstance(old,list) or not all(valid(event) for event in old): raise ValueError('invalid history')
            if old and (any(a[0]>=b[0] for a,b in zip(old,old[1:])) or old[-1][0]>now):raise ValueError('clock moved backwards')
            fresh=[now,row['owner'],row['status']]
            if not valid(fresh):raise ValueError('unknown state')
            trail=old[:]
            if not old or old[-1][1:]!=fresh[1:]:
                if old and old[-1][0]==now:raise ValueError('timestamp collision')
                trail.append(fresh)
            # The first retained observation is only an anchor, never a claimed transition.
            trail=trail[-(LIMIT+1):]
            current[key]=trail
            changes=[]
            for before,after in zip(trail,trail[1:]):
                if after[0]>=now-30*DAY:
                    changes.append([after[0],before[1],before[2],after[1],after[2]])
            projected.append((row,changes))
    return current,projected

def attach(board,root):
    root=Path(root)
    if (root/'disable-task-events').exists(): return
    if board.get('errors') or board.get('partial') or any(p.get('issues') for p in board['projects']):
        board['timeline']='paused'
        return
    path=root/'task-events-v1.json'
    try:
        if not plain(path) or not plain(root):raise ValueError()
        old={}
        if path.exists():
            stat=path.stat()
            if not path.is_file() or stat.st_nlink!=1 or stat.st_size>4_000_000:raise ValueError()
            old=json.loads(path.read_text(encoding='utf8'))
            if type(old)!=dict or any(not re.fullmatch('[0-9a-f]{64}',k) for k in old):raise ValueError()
        fresh,pairs=snapshot(board,old)
        if fresh!=old:
            temp=path.with_suffix('.'+secrets.token_hex(8)+'.tmp')
            with temp.open('x',encoding='utf8') as stream:
                json.dump(fresh,stream,separators=(',',':'))
            os.replace(temp,path)
        for row,delta in pairs:
            if delta:row['changes']=delta
        board['timeline']='ready'
    except (OSError,ValueError,TypeError,KeyError,RecursionError):
        board['timeline']='paused'
