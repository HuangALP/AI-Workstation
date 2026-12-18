"""Offline discovery and progress checks. All sessions are synthetic."""
import copy
import json
import os
import sys
import tempfile
from pathlib import Path
import unittest
sys.path.insert(0,os.path.dirname(__file__))
import autotrack as auto
import history
import monitor
from unittest.mock import patch

NOW=1_800_000_000_000

def session(who='Codex',key='1',folder=r'C:\demo\Landing',title='Release notes'):
    s=history.new(who,key,'Local',folder,NOW-1000,NOW,title)
    s.pop('tags')
    s['events']=[[NOW-1000,'request','Please draft a launch summary']]
    s['status']='Open turn'
    return s

def merge(*sessions,rules=None,links=None,now=NOW):
    b=dict(projects=[],errors=[])
    auto.apply(b,dict(sessions=list(sessions),links=links or []),now,rules or {})
    return b

class Discovery(unittest.TestCase):
    def test_private_settings_and_off_switch(self):
        with tempfile.TemporaryDirectory() as tmp:
            cfg=Path(tmp)/'tracking.json'
            self.assertEqual(auto.config(cfg),{})
            cfg.write_text('{"enabled":false}',encoding='utf8')
            self.assertEqual(merge(session(),rules=auto.config(cfg))['projects'],[])
            cfg.write_text('{"enabled":"false"}',encoding='utf8')
            with self.assertRaises(ValueError):auto.config(cfg)
            cfg.write_text('{"threads":{"a":"../unsafe"}}',encoding='utf8')
            with self.assertRaises(ValueError):auto.config(cfg)

    def test_workspace_and_thread_overrides(self):
        a=session()
        b=session('DeepSeek')
        rules={'workspaces':{a['workspace']:'shared'},'threads':{auto.thread(b):''}}
        self.assertEqual([p['id'] for p in merge(a,b,rules=rules)['projects']],['shared'])
        rules['threads'][auto.thread(b)]='second'
        self.assertEqual({p['id'] for p in merge(a,b,rules=rules)['projects']},{'shared','second'})

    def test_three_clients_and_namesakes(self):
        one,two,three=session(folder=r'\\?\C:\demo\Landing'),session('Antigravity',folder='file:///c%3A/demo/landing/'),session('DeepSeek')
        b=merge(one,two,three,session(key='2',folder='C:/another/Landing'))
        self.assertEqual([len(p['activity']) for p in b['projects']],[3,1])
        self.assertEqual(len(merge(session(folder='C:/Codex'),session(key='2',folder='C:/Codex'))['projects']),2)

    def test_manual_acceptance_is_preserved(self):
        s=session()
        b=dict(projects=[dict(id='existing',updated=7,tasks=[dict(title='Done',status='accepted')])],errors=[])
        old=copy.deepcopy(b['projects'][0]['tasks'])
        rules={'threads':{auto.thread(s):'existing'}}
        auto.apply(b,dict(sessions=[s]),NOW,rules)
        self.assertEqual(len(b['projects']),1)
        self.assertEqual(b['projects'][0]['tasks'],old)
        self.assertEqual(b['projects'][0]['activity'][0]['signal'],'Working')

    def test_no_duplicates_or_maintenance(self):
        probe=session()
        probe['events'][0][2]='Return only this exact string: ABC1234'
        child=session(key='2')
        child['parent']='C:1'
        linked=session('Antigravity')
        internal=session('DeepSeek')
        internal['events'][0][2]='<system-reminder> irrelevant'
        archived=session(key='3')
        archived['mode']='Archive'
        self.assertEqual(merge(probe,child,linked,internal,archived,session(title='Mnemon · Idle review'),
                        links=[dict(receiver=linked['id'])])['projects'],[])

    def test_late_reply_and_reopening(self):
        s=session()
        def signal():
            return merge(s)['projects'][0]['activity'][0]['signal']
        self.assertEqual(signal(),'Working')
        s['status']='Error'
        self.assertEqual(signal(),'Needs attention')
        s['events'].append([NOW,'answer','Done'])
        s['status']='Replied'
        self.assertEqual(signal(),'Reply recorded')
        self.assertEqual(merge(s,now=NOW+31*auto.DAY)['projects'],[])
        rules={'closedThrough':{auto.thread(s):NOW}}
        self.assertFalse(merge(s,rules=rules)['projects'])
        s['events'].append([NOW+1,'request','New work'])
        self.assertTrue(merge(s,rules=rules)['projects'])
        self.assertEqual(signal(),'Recent request')

    def test_sensitive_title_and_index(self):
        s=session(folder='C:/Codex',title='密码 1234567890')
        v=merge(s)
        self.assertNotIn('1234567890',str(v))
        raw=json.dumps(auto.index(v))
        for x in ('launch summary','C:/','1234567890',s['id']):self.assertNotIn(x,raw)

    def test_monitor_refresh(self):
        s=session('DeepSeek')
        def board():
            return dict(projects=[],errors=[],scanned=NOW)
        with patch.object(monitor,'read_board',board),patch.object(auto,'config',return_value={}),\
             patch.object(monitor,'fingerprint',side_effect=[1,2,3,4]),\
             patch.object(monitor,'atomic') as save,patch.object(monitor,'collect') as load:
            load.return_value=dict(sessions=[],links=[],warnings=[])
            m=monitor.Monitor(persist=True)
            self.assertEqual(m.get()['board']['projects'],[])
            load.return_value=dict(sessions=[s],links=[],warnings=[])
            m.tick()
            before=m.get()['board']
            s['events'].append([NOW,'answer','Done'])
            s['status']='Replied'
            m.tick()
            current=m.get()['board']
            self.assertEqual(current['projects'][0]['activity'][0]['signal'],'Reply recorded')
            self.assertEqual(current['projects'][0]['tasks'],[])
            self.assertGreater(current['revision'],before['revision'])
            m.tick()
            self.assertEqual(save.call_count,3)

if __name__=='__main__':unittest.main()
