"""Run with --snapshot for a portable local overview, or without arguments for live history."""
import json, secrets, sys, re, webbrowser, threading, os, socket
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from history import HERE, collect, safe

def encode(obj):
    return json.dumps(obj,ensure_ascii=False,separators=(',',':')).replace('<',r'\u003c').replace('>',r'\u003e').replace('&',r'\u0026')

def render(obj,desktop=False):
    source=(HERE/'index.html').read_text(encoding='utf8')
    for tag,name in [('__BOARD_STYLE__','board.css'),('__BOARD__','board.js'),('__INSIGHTS__','insights.js')]:
        source=source.replace(tag,(HERE/name).read_text(encoding='utf8'))
    if desktop:
        source=source.replace('/*TEAM_MODULE*/null',(HERE/'directory.js').read_text(encoding='utf8'))
    return source.replace('__LANGUAGE__',(HERE/'language.js').read_text(encoding='utf8')+'\n'+(HERE/'localize.js').read_text(encoding='utf8')).replace('__ATLAS_DATA__',encode(obj))

TOPICS=[
    ('Collaboration dashboard',r'visualiz.{0,32}(communication|collaboration)|dashboard'),
    ('Desktop automation',r'ok[-_ ]?use|skydiv|computer.use'),
    ('Code review',r'review.{0,28}(code|module)|security issue'),
    ('Documentation lookup',r'public_docs|context7'),
    ('Tool integration',r'workbench|must.have|new tools'),
    ('Desktop restart',r'restart'),
    ('Permissions',r'permission|interactive approval'),
    ('Agent installation',r'install|set up|configure'),
    ('Connectivity test',r'challenge|connectivity|connection test|test.{0,25}communicat|reply only|return only'),
    ('Peer consultation',r'consultation|collaborat|communicat'),
    ('Troubleshooting',r'debug|troubleshoot|报错|修复'),
]

def snapshot():
    data=collect()
    for s in data['sessions']:
        for row in s['events']:
            if row[1]=='request':
                row[2]=next(('Topic · '+label for label,pattern in TOPICS if re.search(pattern,row[2],re.I)),'Open live history for a text excerpt.')
            if row[1]=='answer':row[2]='Open live history for a text excerpt.'
        if s['status']=='Open turn':s['status']='Open at capture'
        s['title']=safe(s['title'],72)
    path=HERE/'Atlas.html'
    path.write_text(render(data),encoding='utf8')
    print(len(data['sessions']),'sessions,',len(data['links']),'handoffs.',len(data['warnings']),'source warnings.')
    return data

class Handler(BaseHTTPRequestHandler):
    def log_message(self,*args):pass
    def do_GET(self):
        import atlas_directory as directory
        if self.path == self.server.prefix+'directory-data':
            return directory.serve(self)
        if self.headers.get('Host')!=self.server.host or self.path not in (self.server.prefix,self.server.prefix+'history',self.server.prefix+'health'):
            return self.send_error(404)
        if self.headers.get('Sec-Fetch-Site') not in (None,'same-origin','none'):return self.send_error(403)
        if self.path.endswith('/health'):
            self.send_response(200)
            self.send_header('Cache-Control','no-store')
            self.end_headers()
            self.wfile.write(b'Atlas local monitor')
            return
        is_json=self.path.endswith('/history')
        data=self.server.monitor.get()
        content=(encode(data) if is_json else render(data,desktop=directory.allowed(self))).encode('utf8')
        self.send_response(200)
        for k,v in {'Content-Type':('application/json' if is_json else 'text/html')+'; charset=utf-8','Cache-Control':'private, no-store','X-Frame-Options':'DENY','X-Content-Type-Options':'nosniff','Referrer-Policy':'no-referrer','Content-Length':str(len(content))}.items():self.send_header(k,v)
        self.end_headers()
        try:self.wfile.write(content)
        except (ConnectionError,OSError):pass

class LocalServer(ThreadingHTTPServer):
    allow_reuse_address=False
    def server_bind(self):
        if hasattr(socket,'SO_EXCLUSIVEADDRUSE'):
            self.socket.setsockopt(socket.SOL_SOCKET,socket.SO_EXCLUSIVEADDRUSE,1)
        super().server_bind()

def serve():
    from monitor import Monitor,STATE,INFO,STOP,atomic,current
    bg='--background' in sys.argv
    if bg:
        STATE.mkdir(parents=True,exist_ok=True)
        if current():return
    try:server=LocalServer(('127.0.0.1',48731),Handler)
    except OSError:server=LocalServer(('127.0.0.1',0),Handler)
    key=secrets.token_urlsafe(24)
    server.prefix='/'+key+'/'
    server.host='127.0.0.1:'+str(server.server_port)
    url='http://'+server.host+server.prefix
    server.monitor=Monitor(persist=bg)
    threading.Thread(target=server.monitor.run,daemon=True).start()
    if bg:
        STOP.unlink(missing_ok=True)
        atomic(INFO,dict(port=server.server_port,key=key,pid=os.getpid()))
    else:
        print('Atlas is available locally. Close this window to stop.\n'+url,flush=True)
        if '--no-browser' not in sys.argv:webbrowser.open(url)
    try:
        server.timeout=1
        while True:
            server.handle_request()
            if bg and STOP.exists() and STOP.read_text(encoding='utf8')==json.dumps(key):break
    except KeyboardInterrupt:pass
    finally:
        server.monitor.finished.set()
        server.server_close()
        if bg and INFO.exists() and key in INFO.read_text(encoding='utf8'):
            INFO.unlink(missing_ok=True)
            STOP.unlink(missing_ok=True)

if __name__=='__main__':
    if '--snapshot' in sys.argv:snapshot()
    else:serve()
