"""Offline tests. Never use real profiles or start agents."""
import contextlib
import io
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parent))
from stage import PARTS, files, stage

class StageTest(unittest.TestCase):
    def setUp(self):
        root=tempfile.TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.home=Path(root.name)/'test user'
        self.local=self.home/'Local'
        silence=contextlib.redirect_stdout(io.StringIO())
        silence.__enter__()
        self.addCleanup(silence.__exit__,None,None,None)

    def test_repeat(self):
        self.assertEqual(stage(self.home,self.local,PARTS),0)
        self.assertFalse(self.home.exists())
        for _ in range(2):
            self.assertEqual(stage(self.home,self.local,PARTS,True),0)
        for path,content in files(self.home,self.local,PARTS).items():
            self.assertEqual(path.read_bytes(),content)
        self.assertFalse((self.local/'AgentAtlas/Tailscale').exists())

    def test_mobile_bundle(self):
        self.assertEqual(stage(self.home,self.local,['atlas','mobile'],True),0)
        app=self.local/'AgentAtlas/app'
        for n in ['compact.go','compact.html','timeline.go','compact_test.go','timeline_test.go']:
            self.assertTrue((app/'mobile'/n).is_file())
        for n in ['task_events.py','test_task_events.py','test_mobile_access.py','Pair Tablet.cmd','Pair iPad Shadowrocket.cmd','Unpair Shadowrocket.cmd']:
            self.assertTrue((app/n).is_file())
        self.assertFalse((app.parent/'Tailscale').exists())
    def test_conflict_late_in_plan(self):
        target=self.local/'AgentAtlas/app/mobile/go.mod'
        target.parent.mkdir(parents=True)
        target.write_bytes(b'custom')
        self.assertEqual(stage(self.home,self.local,PARTS,True),2)
        self.assertFalse((self.home/'.dsh').exists())
        self.assertEqual(target.read_bytes(),b'custom')

    def test_skills_only(self):
        self.assertEqual(stage(self.home,self.local,['skills'],True),0)
        for name in ('harness-dispatch','project-management'):
            paths=[self.home/base/name/'SKILL.md' for base in
                   ('.codex/skills','.gemini/config/skills','.dsh/skills')]
            self.assertEqual(len({p.read_bytes() for p in paths}),1)
        self.assertFalse(self.local.exists())
        target=self.home/'.dsh/skills/harness-dispatch/SKILL.md'
        target.write_bytes(b'user edits')
        self.assertEqual(stage(self.home,self.local,['skills'],True),2)
        self.assertEqual(target.read_bytes(),b'user edits')

    def test_tracking_is_staged_without_private_state(self):
        root=self.local/'AgentAtlas'
        root.mkdir(parents=True)
        settings=root/'tracking.json'
        settings.write_bytes(b'{"enabled":false}')
        self.assertEqual(stage(self.home,self.local,['atlas'],True),0)
        for name in ('autotrack.py','test_tracking.py','monitor.py','start.py'):
            self.assertTrue((root/'app'/name).is_file())
        self.assertEqual(settings.read_bytes(),b'{"enabled":false}')
        self.assertFalse((root/'auto-index.json').exists())
        self.assertFalse((root/'projects').exists())
        self.assertFalse((root/'Tailscale').exists())

if __name__=='__main__':
    unittest.main()
