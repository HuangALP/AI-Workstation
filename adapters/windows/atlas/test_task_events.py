import unittest,tempfile,sys,json
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
import task_events as e
from board import parse
class Timeline(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.path=self.root/'task-events-v1.json'
        self.now=1800000000000
    def scan(self,status='active',owner='Codex',pid='one',ms='private-milestone',**kw):
        self.now+=1000
        row=dict(owner=owner,status=status,milestone=ms,title='private-note',evidence='SECRET',action='private',result='sensitive')
        board=dict(scanned=self.now,projects=[dict(id=pid,tasks=[row],activity=[{'signal':'Working'}])],**kw)
        e.attach(board,self.root)
        return board,row.get('changes',[])
    def test_baseline_silence_review(self):
        self.assertEqual(self.scan()[1],[])
        self.now+=e.DAY*15
        self.assertEqual(self.scan()[1],[])
        change=self.scan('review','Antigravity')[1]
        self.assertEqual(change,[[self.now,'Codex','active','Antigravity','review']])
        self.assertEqual(change,self.scan('review','Antigravity')[1])
        self.assertEqual(len(self.scan('accepted','Antigravity')[1]),2)
        for k in ['private','SECRET','sensitive','Working']:self.assertNotIn(k,self.path.read_text())
    def test_namespace_and_removal(self):
        self.scan()
        self.assertFalse(self.scan('review',ms='other')[1])
        self.assertFalse(self.scan('accepted',pid='two',ms='other')[1])
        self.assertFalse(self.scan('blocked')[1])
        e.attach(dict(projects=[],scanned=self.now),self.root)
        self.assertEqual(json.loads(self.path.read_text()),{})
    def test_corruption_pause_and_disable(self):
        self.scan()
        old=self.path.read_bytes()
        for kw in [dict(errors=['bad']),dict(partial=True)]:
            self.assertEqual(self.scan('blocked',**kw)[0]['timeline'],'paused')
            self.assertEqual(self.path.read_bytes(),old)
        self.path.write_text('{')
        self.assertEqual(self.scan()[0]['timeline'],'paused')
        self.assertEqual(self.path.read_text(),'{')
        (self.root/'disable-task-events').touch()
        self.assertNotIn('timeline',self.scan()[0])
    def test_bounded(self):
        for i in range(25):last=self.scan(['active','review'][i%2])[1]
        self.assertEqual(len(last),12)
        self.now+=31*e.DAY
        self.assertFalse(self.scan()[1])
    def test_broken_rows_preserve_last_snapshot(self):
        self.scan()
        before=self.path.read_bytes()
        b=dict(scanned=self.now+1000,projects=[dict(id='one',issues=[dict(line=4,code='status')],tasks=[])])
        e.attach(b,self.root)
        self.assertEqual(b.get('timeline'),'paused')
        self.assertEqual(self.path.read_bytes(),before)
    def test_no_bypass(self):
        state='|任务|负责人|状态|版本及依据位置|验收结果或阻塞原因|下一步及解除条件|\n|---|---|---|---|---|---|\n|a|Codex|已验收|—|—|—|'
        self.scan()
        self.assertEqual(self.scan(parse(state)[0]['status'])[1][0][-1],'review')
if __name__=='__main__':unittest.main()
