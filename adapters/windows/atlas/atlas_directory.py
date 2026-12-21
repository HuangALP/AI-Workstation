"""Desktop-only metadata. Never passed to history, report, summary, or snapshot."""
import json, re, stat, threading, time
from datetime import datetime, timezone
from pathlib import Path

import os
SOURCE = Path(os.environ.get('LOCALAPPDATA',Path.home())) / 'AgentAtlas' / 'team-directory.json'

LIMIT = 512 * 1024
MAX_AGE = 36 * 3600
UNSAFE = re.compile(r'[\x00-\x1f\\<>]|(?:[a-z]+:|^)/|(?:^|\s)[~/]/|[\da-f]{8}(?:-[\da-f]{4}){3}-[\da-f]{12}|[0-9a-f]{32,}|(?:token|password|secret|api[_-]?key)\s*[:=]',re.I)

def require(ok):
    if not ok:
        raise ValueError

def unique(pairs):
    d = dict(pairs)
    require(len(d)==len(pairs))
    return d

def seconds(value):
    if type(value) is int:
        return value
    require(isinstance(value,str) and re.fullmatch(r'\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ',value))
    return int(datetime.strptime(value,'%Y-%m-%dT%H:%M:%SZ').replace(tzinfo=timezone.utc).timestamp())

def read(path, now):
    for entry in [*reversed(path.parents), path]:
        st = entry.lstat()
        require(not stat.S_ISLNK(st.st_mode) and not getattr(st,'st_file_attributes',0)&0x400)
    require(stat.S_ISREG(st.st_mode) and st.st_nlink==1 and 0<st.st_size<=LIMIT)
    with path.open('rb') as stream:
        raw = stream.read(LIMIT+1)
    require(len(raw)<=LIMIT)
    obj = json.loads(raw.decode('utf-8-sig'), object_pairs_hook=unique)
    require(isinstance(obj,dict) and set(obj)=={'schema','verified_at','checked_at','status','rows'})
    require(type(obj['schema']) is int and obj['schema']==1 and obj['status'] in ('ok','review','offline'))
    verified, checked = (seconds(obj[k]) for k in ('verified_at','checked_at'))
    require(0<verified<=checked<=now+300)
    rows = obj['rows']
    require(isinstance(rows,list) and 0<len(rows)<=300)
    for r in rows:
        require(isinstance(r,dict) and set(r)=={'device','project','title','alias','role','topics','offline'})
        require(r['device'] in ('工作端','个人端') and type(r['offline']) is bool)
        require(isinstance(r['topics'],list) and len(r['topics'])<=40)
        for s in [r['project'],r['title'],r['alias'],r['role'],*r['topics']]:
            require(isinstance(s,str) and s.strip() and len(s)<=240 and not UNSAFE.search(s))
            s.encode('utf8')
        require(not re.search('[【】]',r['alias']) and r['title']=='【'+r['alias']+'】'+r['role'])
    return dict(verified=verified,checked=checked,status=obj['status'],rows=rows)

class Reader:
    def __init__(self):
        self.lock = threading.Lock()
        self.last = None

    def get(self):
        with self.lock:
            now = int(time.time())
            try:
                new = read(SOURCE,now)
                old = self.last
                if old:
                    require(new['checked']>=old['checked'] and new['verified']>=old['verified'])
                    if new['status']!='ok' and new['verified']==old['verified']:
                        flags = {}
                        for r in new['rows']:
                            key = (r['device'],r['project'],r['title'])
                            flags[key] = flags.get(key,False) or r['offline']
                        specific = any(flags.values())
                        new['rows'] = [
                            dict(r,offline=not specific or r['offline'] or
                                 flags.get((r['device'],r['project'],r['title']),True))
                            for r in old['rows']]
                self.last = new
                view = new
            except (OSError,ValueError,TypeError,RecursionError,OverflowError):
                view = dict(self.last or dict(rows=[],checked=0,verified=0), status='error')
            return dict(view,stale=now-view['checked']>=MAX_AGE or view['checked']>now+300,read_at=now)

reader = Reader()

def allowed(h, data=False):
    headers = h.headers
    if h.client_address[0]!='127.0.0.1' or not h.server.host.startswith('127.0.0.1:'):
        return False
    expected = {'Host':[h.server.host], 'Sec-Fetch-Site':['same-origin'] if data else ['same-origin','none'],
                'Sec-Fetch-Mode':['same-origin' if data else 'navigate'],
                'Sec-Fetch-Dest':['empty' if data else 'document']}
    if data:
        expected['X-Atlas-Directory']=['desktop']
    if not all(len(headers.get_all(k,[]))==1 and headers[k] in v for k,v in expected.items()):
        return False
    return (headers.get_all('Origin',[]) in ([],['http://'+h.server.host])
            and headers.get('Sec-CH-UA-Mobile')!='?1'
            and not re.search('Android|Mobile|iPhone|iPad',headers.get('User-Agent',''),re.I)
            and not any(k in headers for k in ('Forwarded','X-Forwarded-For','X-Forwarded-Host')))

def serve(h):
    data = h.path == h.server.prefix+'directory-data'
    if not data or not allowed(h,True):
        return h.send_error(404)
    try:
        body = json.dumps(reader.get(),ensure_ascii=False).encode()
    except OSError:
        return h.send_error(503)
    h.send_response(200)
    for k,v in {'Content-Type':'application/json'+'; charset=utf-8',
        'Content-Length':str(len(body)), 'Cache-Control':'private, no-store',
        'Content-Security-Policy':"default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'",
        'X-Frame-Options':'DENY','Referrer-Policy':'no-referrer','Cross-Origin-Resource-Policy':'same-origin',
        'X-Content-Type-Options':'nosniff'}.items():
        h.send_header(k,v)
    h.end_headers()
    try:
        h.wfile.write(body)
    except OSError:
        pass
