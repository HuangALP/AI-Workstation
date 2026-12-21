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
        self.enterContext(patch.object(directory,'LINKS',self.source.with_name('links.json')))
        self.enterContext(patch.object(directory,'LOCAL_DEVICE',None))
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

    def test_strict_links(self):
        self.write(rows=self.rows[:1])
        uid='12345678-1234-4234-9234-123456789abc'
        row=dict(alias='DemoAlias',id=uid)
        link=self.source.with_name('links.json')
        when=lambda n:time.strftime('%Y-%m-%dT%H:%M:%SZ',time.gmtime(n))
        def setup(**changes):
            data=dict(schema=1,status='ok',device='工作端',verified_at=when(self.now),rows=[row])
            data.update(changes)
            link.write_text(json.dumps(data),'utf8')
            return directory.response([])['actions']
        self.assertFalse(setup())
        self.enterContext(patch.object(directory,'LOCAL_DEVICE','工作端'))
        self.assertEqual(list(setup()),[0])
        ticket=directory.response([])['actions'][0]
        sid='C:'+uid
        self.assertEqual(directory.response([],[sid]),dict(alias='DemoAlias',ticket=ticket))
        for args in [[sid,sid],['DemoAlias'],[uid],['D:'+uid],[sid+' '],[sid[:-1]+'d']]:
            self.assertEqual(directory.response([],args),{})
        self.assertEqual(directory.response([ticket],[sid]),{})
        self.assertNotIn(uid,json.dumps(directory.response([])))
        self.assertEqual(directory.response([ticket]),{'id':uid})
        for args in [[ticket,ticket],['bad'],[ticket+'0']]:
            self.assertEqual(directory.response(args),{})
        setup(rows=[dict(row,id=uid[:-1]+'d')])
        self.assertFalse(directory.response([ticket]))
        self.assertFalse(directory.response([],[sid]))
        for bad in [dict(device='个人端'),dict(status='review'),dict(status='offline'),dict(schema=True),
                    dict(verified_at=self.now),dict(verified_at=when(self.now-36*3600)),
                    dict(verified_at=when(self.now+500)),dict(rows=[]),dict(rows=[row,row]),
                    dict(rows=[row,dict(row,alias='Other')]),
                    dict(rows=[row,dict(alias='Ｄemo Alias',id=uid[:-1]+'d')]),
                    dict(rows=[dict(row,alias='demoalias')]),dict(rows=[dict(row,id=uid+'/extra')]),
                    dict(rows=[dict(row,id=uid.replace('-',''))]),dict(rows=[dict(row,id='0'*36)]),
                    dict(rows=[dict(row,url='extra')]),dict(extra=True)]:
            self.assertFalse(setup(**bad))
            self.assertFalse(directory.response([ticket]))
            self.assertFalse(directory.response([],[sid]))
        setup()
        for rows in [self.rows,[self.rows[1]],[dict(self.rows[0],offline=True)]]:
            self.write(rows=rows)
            self.assertFalse(directory.response([])['actions'])
            self.assertFalse(directory.response([],[sid]))
        self.write(rows=self.rows[:1])
        link.write_bytes(b'{"schema":1,"schema":1}')
        self.assertFalse(directory.response([ticket]))
        link.unlink()
        self.assertFalse(directory.response([])['actions'])
        setup()
        self.source.unlink()
        self.assertFalse(directory.response([ticket]))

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
        self.write(rows=self.rows[:1])
        self.enterContext(patch.object(directory,'LOCAL_DEVICE','工作端'))
        uid='12345678-1234-4234-9234-123456789abc'
        stamp=time.strftime('%Y-%m-%dT%H:%M:%SZ',time.gmtime(self.now))
        directory.LINKS.write_text(json.dumps(dict(schema=1,status='ok',device='工作端',
            verified_at=stamp,rows=[dict(alias='DemoAlias',id=uid)])),'utf8')
        query={**local,'X-Atlas-Session':'C:'+uid}
        self.assertEqual(get('directory-data',{**query,'User-Agent':'iPhone'})[0],404)
        self.assertEqual(get('directory-data',{**query,'Sec-Fetch-Site':'cross-site'})[0],404)
        status,body,headers=get('directory-data',query)
        self.assertEqual(status,200)
        self.assertIn('no-store',headers['Cache-Control'])
        self.assertNotIn(uid.encode(),body)
        item=json.loads(body)
        self.assertEqual(set(item),{'alias','ticket'})
        self.assertEqual(item['alias'],'DemoAlias')
        opening={**local,'X-Atlas-Open':item['ticket']}
        self.assertEqual(json.loads(get('directory-data',opening)[1]),dict(id=uid))
        self.write(status='review')
        self.assertEqual(json.loads(get('directory-data',opening)[1]),{})
        self.assertEqual(json.loads(get('directory-data',query)[1]),{})

if __name__=='__main__':
    unittest.main()
