"""Synthetic tests for Atlas. Run with Python 3.12."""
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parent))
import board
import monitor
import atlas

TABLE = """## Release
| 任务 | 负责人 | 状态 | 版本及依据位置 | 验收结果或阻塞原因 | 下一步及解除条件 |
| --- | --- | --- | --- | --- | --- |
| Build | Codex | 已验收 | build.log | pass | — |
| Review | Antigravity | 已验收 | — | missing | verify |
| Verify | DeepSeek Harness | 阻塞 | tests | missing input | get sample |
"""

class BoardTests(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root=Path(temp.name)
        self.one=self.root/'sample'
        self.one.mkdir()
        (self.one/'PROJECT.md').write_text('# Test\nPrivate body',encoding='utf8')
        self.state=self.one/'STATE.md'
        self.write(TABLE)

    def write(self,data):
        self.state.write_text(data,encoding='utf8')

    def test_evidence(self):
        view=board.read_board(self.root)
        rows=view['projects'][0]['tasks']
        self.assertEqual([t['status'] for t in rows],['accepted','review','blocked'])
        self.assertEqual(rows[2]['owner'],'DeepSeek')
        self.assertTrue(rows[1]['incomplete'])
        self.assertNotIn('Private body',str(view))

    def test_invalid_project_does_not_hide_other_projects(self):
        (self.root/'broken').mkdir()
        view=board.read_board(self.root)
        self.assertEqual(view['errors'],['broken'])
        self.assertEqual(len(view['projects']),1)
        for invalid in (TABLE+TABLE,TABLE.replace('| 阻塞 |','| maybe |'),'no table'):
            self.write(invalid)
            self.assertFalse(board.read_board(self.root)['projects'])

    def test_escape_and_private_values(self):
        self.write(TABLE.replace('build.log','https://example.invalid/token').replace('tests','配对码 1234567890').replace('Verify','</script><script>bad()</script>'))
        view=board.read_board(self.root)
        self.assertNotIn('1234567890',str(view))
        self.assertNotIn('example.invalid',str(view))
        self.assertNotIn('</script><script>bad()',atlas.render({'board':view}))

    def test_block_link(self):
        (self.root/'copy.txt').hardlink_to(self.state)
        self.assertEqual(board.read_board(self.root)['errors'],['sample'])

    def test_refresh_no_chat(self):
        with patch.object(monitor.autotrack,'config',return_value={}), \
             patch.object(monitor,'read_board',lambda:board.read_board(self.root)), \
             patch.object(monitor,'fingerprint',lambda:{}), \
             patch.object(monitor,'collect',return_value={'stamp':1,'sessions':[],'links':[],'warnings':[]}) as collect:
            m=monitor.Monitor()
            before=m.get()['board']
            self.write(TABLE.replace('| 阻塞 |','| 进行中 |'))
            m.tick()
            self.assertEqual(collect.call_count,1)
            self.assertEqual(m.get()['board']['projects'][0]['tasks'][2]['status'],'active')
            self.assertEqual(before['projects'][0]['tasks'][2]['status'],'blocked')

if __name__=='__main__':
    unittest.main()
