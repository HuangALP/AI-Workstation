"""Local Atlas monitor. No transcription or raw log output is written to its state directory."""
import json,os,time,sys,threading,subprocess,urllib.request,secrets,webbrowser
from pathlib import Path
from datetime import datetime
from history import C,G,D,H,HERE,collect
from board import read_board
import autotrack
import task_events

STATE=Path(os.environ.get('LOCALAPPDATA',str(H)))/'AgentAtlas'
INFO=STATE/'monitor.json'
STOP=STATE/'stop'
def atomic(p,value):
    tmp=p.with_suffix('.'+secrets.token_hex(6)+'.tmp')
    tmp.write_text(json.dumps(value,ensure_ascii=False),encoding='utf8')
    tmp.replace(p)
def fingerprint():
    files=[C/'state_5.sqlite',C/'state_5.sqlite-wal',D/'peer-cli/checks.log',G/'antigravity-cli/peerconsult/checks.log']
    for folder in ('sessions','archived_sessions'):
        files.extend((C/folder).rglob('*.jsonl'))
    for folder in ('antigravity','antigravity-cli'):
        d=G/folder
        files.extend(d.glob('conversation_summaries.db*'))
        files.extend((d/'conversations').glob('*.db*'))
    files.extend((D/'sessions').rglob('session*.jsonl*'))
    result={}
    for p in files:
        if p.name.endswith('-shm'):continue
        try:
            stat=p.stat()
            result[str(p)]=(stat.st_size,stat.st_mtime_ns)
        except OSError:pass
    return result

def metrics(data,hours=24,show_names=False):
    cutoff=data['stamp']-hours*3600000
    sessions=[s for s in data['sessions'] if s['end']>=cutoff]
    def totals(ss):
        ev=[e for s in ss for e in s['events'] if e[0]>=cutoff]
        errors=sum(e[1]=='error' for e in ev)
        return dict(sessions=len(ss),requests=sum(e[1]=='request' for e in ev),
            replies=sum(e[1]=='answer' for e in ev),tool_events=sum(e[1]=='tool' for e in ev),
            file_events=sum(e[1]=='file' for e in ev),error_events=errors,
            open_turns=sum(s['status']=='Open turn' for s in ss))
    recent=[v for v in data['links'] if v['at']>=cutoff]
    when=lambda at:datetime.fromtimestamp(at/1000).astimezone().isoformat(timespec='seconds')
    result={'as_of':when(data['stamp']),'hours':hours,'source_warnings':len(data['warnings']),
      'all_agents':totals(sessions),'by_agent':{a:totals([s for s in sessions if s['agent']==a]) for a in ('Codex','Antigravity','DeepSeek')},
      'handoffs':{k:sum(l['state']==k for l in recent) for k in ('Verified','Returned','Attempt','Blocked')}}
    issues=[]
    for s in sessions:
        last_reply=max((t for t,k,_ in s['events'] if k=='answer'),default=0)
        denied={t for t,k,v in s['events'] if k=='handoff' and v.endswith('Blocked')}
        for t,k,v in s['events']:
            if t<cutoff:continue
            if (k=='error' and t not in denied) or (k=='handoff' and v.endswith('Blocked')):
                issues.append((t,{'time':when(t),'agent':s['agent'],'kind':'error' if k=='error' else 'blocked call','later_reply':last_reply>t}))
    result['alerts_without_later_reply']=sum(not i['later_reply'] for _,i in issues)
    result['recent_alerts']=[i for _,i in sorted(issues,key=lambda pair:-pair[0])[:6]]
    result['routes']={}
    for l in recent:
        route=l['origin']+' to '+l['target']
        row=result['routes'].setdefault(route,{'last':when(l['at'])})
        row[l['state']]=row.get(l['state'],0)+1
    if show_names:
        result['folders']={name:totals([s for s in sessions if s['project']==name]) for name in dict.fromkeys(s['project'] for s in sessions)}
    return result

class Monitor:
    def __init__(self,persist=False):
        self.persist=persist
        self.tracked=None
        self.value=None
        self.previous=None
        self.last=0
        self.failed=False
        self.board=None
        self.finished=threading.Event()
        self.tick()
    def tick(self):
        try:
            sig=fingerprint()
            if self.value is None or sig!=self.previous or self.failed or time.monotonic()-self.last>120:
                fresh=collect()
                self.value=fresh
                self.previous=sig
                self.last=time.monotonic()
            self.failed=False
        except Exception:
            self.failed=True
            if self.value is None:raise
        try:
            board=read_board()
            try:
                autotrack.apply(board,self.value,board['scanned'])
                if self.failed:board['partial']=True
            except Exception:
                board=read_board()
                board['errors'].append('tracking.json')
            if self.persist and board.get('tracking') and not board.get('partial'):
                tracked=autotrack.index(board)
                if self.tracked!=tracked:
                    try:
                        atomic(STATE/'auto-index.json',tracked)
                        self.tracked=tracked
                    except OSError:
                        board['errors'].append('auto-index.json')
            if self.persist:task_events.attach(board,STATE)
            if not self.board or any(board.get(k)!=self.board.get(k) for k in ('projects','errors','tracking','days','partial','timeline')):
                board['revision']=max(time.time_ns()//1000000,(self.board or {}).get('revision',0)+1)
            else:
                board['revision']=self.board['revision']
            self.board=board
        except Exception:
            self.board=dict(projects=[],errors=['projects'],scanned=0,revision=int(time.time()*1000))
    def get(self):
        result=dict(self.value)
        result['board']=self.board
        result['checked']=int(time.time()*1000)
        if self.failed:result['warnings']=[*result['warnings'],'Last scan failed. Showing the previous history.']
        return result
    def run(self):
        while not self.finished.wait(10):self.tick()

def current():
    try:
        info=json.loads(INFO.read_text(encoding='utf8'))
        if not (isinstance(info['port'],int) and 1024<=info['port']<=65535):return
        import re
        if not re.fullmatch('[a-zA-Z0-9_-]{32}',info['key']):return
        url='http://127.0.0.1:'+str(info['port'])+'/'+info['key']+'/'
        class NoRedirect(urllib.request.HTTPRedirectHandler):
            def redirect_request(self,*args):return None
        op=urllib.request.build_opener(urllib.request.ProxyHandler({}),NoRedirect())
        with op.open(url+'health',timeout=2) as r:
            if r.read(80)==b'Atlas local monitor':return url
    except (ValueError,KeyError,TypeError,OSError):return

def launch(open_tab=True):
    STATE.mkdir(parents=True,exist_ok=True)
    url=current()
    if not url:
        exe=Path(sys.executable).with_name('pythonw.exe')
        proc=subprocess.Popen([str(exe if exe.exists() else sys.executable),'-I','-B','-X','utf8',str(HERE/'start.py'),'--background'],
              cwd=HERE,stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,
              creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
        for i in range(100):
            time.sleep(.2)
            url=current()
            if url or proc.poll() is not None:break
    if not url:raise SystemExit('Could not start Atlas. Run Start Atlas.cmd again or use Atlas.html.')
    print('Atlas is running locally. Use Stop Atlas.cmd to end monitoring.')
    if open_tab:webbrowser.open(url)

def stop():
    if current():
        info=json.loads(INFO.read_text(encoding='utf8'))
        atomic(STOP,info['key'])
        for _ in range(35):
            time.sleep(.1)
            if not INFO.exists():break
        print('Stop requested.' if INFO.exists() else 'Atlas stopped.')
    else:print('No active Atlas monitor.')
