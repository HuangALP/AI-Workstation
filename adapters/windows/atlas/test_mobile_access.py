"""Synthetic local status. Never open a real node or print an invitation."""
import contextlib
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import mobile_access as m


class Pairing(unittest.TestCase):
    def test_distinct_nodes(self):
        with tempfile.TemporaryDirectory() as tmp, contextlib.redirect_stdout(io.StringIO()):
            root = Path(tmp).resolve()
            (root / 'pair.json').write_text('{"Phone":"1/phone"}')
            (root / 'tablet.json').write_text('{"Primary":"1/phone","Device":"1/tab"}')
            peers = [{'Name':'a','ID':'1/aa'}, {'Name':'b','ID':'1/bb'}]
            status = {'State':'Running','Address':'fake','Candidates':peers}
            with patch.object(m, 'ROOT', root), patch.object(m, 'running', return_value=status):
                peers.append({'Name':'A','ID':'1/cc'})
                with self.assertRaises(SystemExit):
                    m.shadowrocket('a')
                self.assertFalse((root / 'shadowrocket.json').exists())
                peers.pop()
                m.shadowrocket(' A ')
                p = root / 'shadowrocket.json'
                before = p.read_bytes()
                self.assertEqual(json.loads(before)['Target'], '1/aa')
                with self.assertRaises(SystemExit):
                    m.shadowrocket('a','shadowrocket-ipad')
                m.shadowrocket('b','shadowrocket-ipad')
                self.assertEqual(json.loads((root/'shadowrocket-ipad.json').read_bytes())['Target'],'1/bb')
                self.assertEqual(p.read_bytes(), before)

if __name__ == '__main__':
    unittest.main()
