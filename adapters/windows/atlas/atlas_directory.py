"""Desktop-only metadata. Never passed to history, report, summary, or snapshot."""
import json, re, stat, threading, time
from datetime import datetime, timezone
from pathlib import Path

import os, hashlib, secrets, unicodedata
from collections import Counter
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

def read_object(path):
    for entry in [*reversed(path.parents), path]:
        st = entry.lstat()
        require(not stat.S_ISLNK(st.st_mode) and not getattr(st,'st_file_attributes',0)&0x400)
    require(stat.S_ISREG(st.st_mode) and st.st_nlink==1 and 0<st.st_size<=LIMIT)
    with path.open('rb') as stream:
        raw = stream.read(LIMIT+1)
    require(len(raw)<=LIMIT)
    return json.loads(raw.decode('utf-8-sig'), object_pairs_hook=unique)

def read(path,now):
    obj = read_object(path)
    require(isinstance(obj,dict) and set(obj)=={'schema','verified_at','checked_at','status','rows'})
    require(type(obj['schema']) is int and obj['schema']==1 and obj['status'] in ('ok','review','offline'))
    verified, checked = (seconds(obj[k]) for k in ('verified_at','checked_at'))
    require(0<verified<=checked<=now+300)
    rows = obj['rows']
    require(isinstance(rows,list) and 0<len(rows)<=300)
    for r in rows:
        require(isinstance(r,dict) and set(r)=={'device','project','title','alias','role','topics','offline'})
        devices = ('家庭端',) if LOCAL_DEVICE == '家庭端' else ('工作端','个人端')
        require(r['device'] in devices and type(r['offline']) is bool)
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
        self.anchor = None

    def expiry_time(self, wall):
        """The wall clock can shorten a live process's deadline, never extend it."""
        with self.lock:
            tick = time.monotonic_ns()
            if self.anchor is not None:
                start, base = self.anchor
                require(tick >= start)
                elapsed = tick - start
                if (wall - base) * 1_000_000_000 <= elapsed:
                    return base + elapsed // 1_000_000_000
            self.anchor = tick, wall
            return wall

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

# Set this independently in the reviewed local adapter, never from a browser request.
LOCAL_DEVICE = None
LINKS = Path(os.environ['LOCALAPPDATA'])/'AgentAtlas'/'team-links.json' if os.environ.get('LOCALAPPDATA') else None
HANDLE_KEY = secrets.token_bytes(32)
UUID = re.compile(r'[0-9a-f]{8}-[0-9a-f]{4}-[1-8][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}',re.I|re.ASCII)

def folded(name):
    return ''.join(unicodedata.normalize('NFKC',name).upper().lower().split())

def eligible(view):
    """No stale link cache. Re-read on click, bind handles to this local view."""
    try:
        now=int(time.time())
        require(LOCAL_DEVICE in ('工作端','个人端','家庭端') and LINKS and LINKS.is_absolute())
        expiry = reader.expiry_time(now)
        require(view['status']=='ok' and not view['stale'] and now>=view['verified']
                and expiry-view['verified']<MAX_AGE
                and view['checked']<=now)
        data=read_object(LINKS)
        require(isinstance(data,dict) and set(data)=={'schema','device','verified_at','status','rows'})
        require(type(data['schema']) is int and data['schema']==1 and data['device']==LOCAL_DEVICE)
        require(data['status']=='ok' and isinstance(data['verified_at'],str))
        verified=seconds(data['verified_at'])
        require(now>=verified and expiry-verified<MAX_AGE)
        records=data['rows']
        require(isinstance(records,list) and 0<len(records)<=300)
        aliases,ids=Counter(),Counter()
        by_name={}
        for row in records:
            require(isinstance(row,dict) and set(row)=={'alias','id'})
            name,ident=row['alias'],row['id']
            require(isinstance(name,str) and 0<len(name)<=240 and folded(name)
                    and not re.search(r'[【】\x00-\x1f\x7f]',name) and not UNSAFE.search(name))
            require(isinstance(ident,str) and UUID.fullmatch(ident))
            aliases[folded(name)]+=1
            ids[ident.lower()]+=1
            by_name[name]=ident.lower()
        names=Counter(folded(x['alias']) for x in view['rows'])
        result={}
        for i,r in enumerate(view['rows']):
            name=r['alias']
            ident=by_name.get(name)
            if (r['device']!=LOCAL_DEVICE or r['offline'] or not ident or ids[ident]!=1
                    or names[folded(name)]!=1 or aliases[folded(name)]!=1):
                continue
            material=json.dumps([i,r,ident,verified,view['verified'],view['checked']],sort_keys=True).encode()
            ticket=hashlib.blake2s(material,key=HANDLE_KEY,digest_size=24).hexdigest()
            result[ticket]=(i,ident)
        return result
    except (OSError,ValueError,TypeError,RecursionError,OverflowError,KeyError):
        return {}

def response(requests, sessions=()):
    if sessions:
        if requests or len(sessions)!=1 or not sessions[0].startswith('C:'):
            return {}
        sid=sessions[0][2:]
        if not UUID.fullmatch(sid):
            return {}
    view=reader.get()
    valid=eligible(view)
    if sessions:
        # Same opaque ticket as the directory. Only a second request made on
        # click can redeem it, after a fresh read of both local sources.
        for ticket,(i,ident) in valid.items():
            if ident==sid:
                return dict(alias=view['rows'][i]['alias'],ticket=ticket)
        return {}
    if requests:
        if len(requests)!=1 or not re.fullmatch('[0-9a-f]{48}',requests[0]):
            return {}
        pair=valid.get(requests[0])
        return {'id':pair[1]} if pair else {}
    return dict(view,actions={i:ticket for ticket,(i,_) in valid.items()})


def serve(h):
    data = h.path == h.server.prefix+'directory-data'
    if not data or not allowed(h,True):
        return h.send_error(404)
    try:
        body = json.dumps(response(h.headers.get_all('X-Atlas-Open',[]),
                                   h.headers.get_all('X-Atlas-Session',[])),ensure_ascii=False).encode()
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
