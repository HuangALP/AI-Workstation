"""Only temporary synthetic records. No running Atlas or browser required."""
import http.client
import json
from pathlib import Path
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).parent))
import atlas
import atlas_directory as directory


class DirectoryTests(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.source=Path(temp.name)/'fiction.json'
        self.enterContext(patch.object(directory,'SOURCE',self.source))
        self.reader=directory.Reader()
        self.enterContext(patch.object(directory,'reader',self.reader))
        self.now=int(time.time())-20
        self.rows=[dict(device=d,project='Demo',title='【DemoAlias】DemoRole',alias='DemoAlias',
                        role='DemoRole',topics=['example'],offline=False) for d in ('工作端','个人端')]

    def write(self,**changes):
        obj=dict(schema=1,verified_at=self.now-10,checked_at=self.now,status='ok',rows=self.rows)
        obj.update(changes)
        self.source.write_text(json.dumps(obj),'utf8')
        return self.reader.get()

    def test_preserve(self):
        self.assertFalse(self.reader.get()['rows'])
        self.assertEqual(self.write()['status'],'ok')
        partial=self.write(status='offline',checked_at=self.now+1,
                           rows=[self.rows[0],dict(self.rows[1],offline=True,topics=[])])
        self.assertEqual(partial['rows'],[self.rows[0],dict(self.rows[1],offline=True)])
        self.assertEqual(partial['verified'],self.now-10)
        self.assertEqual(partial['checked'],self.now+1)
        for change in [dict(checked_at=self.now-1),dict(verified_at=self.now-11),dict(rows=[]),
                       dict(rows=[dict(self.rows[0],id='invalid')]),dict(schema=2)]:
            self.assertEqual(self.write(**change)['status'],'error')
        self.source.write_bytes(b'{')
        self.assertEqual(self.reader.get()['rows'],partial['rows'])
        self.assertEqual(self.write(checked_at=self.now+2,verified_at=self.now+2)['rows'],self.rows)

    def test_bad_input(self):
        for change in [dict(id='fake'),dict(project='https://example.invalid'),dict(title='wrong'),
                       dict(offline=1),dict(project='C:/example'),dict(role='')]:
            self.assertFalse(self.write(rows=[dict(self.rows[0],**change)])['rows'])
        self.assertTrue(self.write(checked_at=self.now-40*3600,verified_at=self.now-41*3600)['stale'])

    def test_routes(self):
        self.write()
        server=atlas.LocalServer(('127.0.0.1',0),atlas.Handler)
        self.addCleanup(server.server_close)
        server.prefix='/test/'
        server.host='127.0.0.1:'+str(server.server_port)
        server.monitor=type('Fake',(),{'get':lambda self:dict(sessions=[],links=[],warnings=[],board={'projects':[]})})()
        threading.Thread(target=server.serve_forever,daemon=True).start()
        self.addCleanup(server.shutdown)
        def get(path,headers):
            conn=http.client.HTTPConnection('127.0.0.1',server.server_port,timeout=3)
            try:
                conn.request('GET',server.prefix+path,headers=headers)
                res=conn.getresponse()
                return res.status,res.read(),res.headers
            finally:
                conn.close()
        nav={'Sec-Fetch-Site':'none','Sec-Fetch-Mode':'navigate','Sec-Fetch-Dest':'document'}
        local={'Sec-Fetch-Site':'same-origin','Sec-Fetch-Dest':'empty','Sec-Fetch-Mode':'same-origin','X-Atlas-Directory':'desktop'}
        for path in ('','history','health'):
            for headers in ({},nav):
                status,body,_=get(path,headers)
                self.assertEqual(status,200)
                self.assertNotIn(b'DemoAlias',body)
                self.assertEqual(b'X-Atlas-Directory' in body,path=='' and headers==nav)
        self.assertNotIn('X-Atlas-Directory',atlas.render({}))
        self.assertEqual(get('directory',nav)[0],404)
        for key,val in {'Host':'invalid','Sec-Fetch-Site':'cross-site','Sec-Fetch-Mode':'cors',
                        'Sec-Fetch-Dest':'document','X-Atlas-Directory':'','Origin':'null','User-Agent':'iPhone'}.items():
            self.assertEqual(get('directory-data',{**local,key:val})[0],404)
        for headers in ({},nav):
            self.assertEqual(get('directory-data',headers)[0],404)
        status,body,headers=get('directory-data',local)
        self.assertEqual(status,200)
        self.assertIn(b'DemoAlias',body)
        self.assertIn('no-store',headers['Cache-Control'])
        self.assertNotIn('Access-Control-Allow-Origin',headers)

if __name__=='__main__':
    unittest.main()
