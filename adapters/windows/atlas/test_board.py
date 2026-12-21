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
GROUP, HEADER, SEP, BUILD, REVIEW, VERIFY = TABLE.splitlines()
BAD = '| Private-canary | Codex | typo | local-only.log | secret-note | hidden-action |'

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

    def test_follow_rules(self):
        for owner,state,evidence,tag,expected in [
                ('用户','待验收','v1','','accept'),
                ('用户','阻塞','v1','','decision'),
                ('用户','待办','—','','decision'),
                ('用户','待验收','—','','check'),
                ('Codex','待复核','v1','','check'),
                ('Codex','进行中','v1','',''),
                ('Codex','阻塞','v1','','blocked'),
                ('Codex','阻塞','v1','【等我决定】','decision'),
                ('用户','待验收','v1','【助手复核】',''),
                ('Codex','待验收','v1','【我来验收】','accept'),
                ('Codex','待验收','—','【我来验收】','check'),
                ('Codex','已验收','—','【等我决定】','check'),
                ('用户','已验收','v1','【等我决定】',''),
                ('用户','待验收','v1','【待核对】','check')]:
            for prefix in (tag, tag+' 【联系：Ｄemo 名】', '【联系：Ｄemo 名】 '+tag):
                with self.subTest(owner=owner,state=state,prefix=prefix,evidence=evidence):
                    line=f'| Demo | {owner} | {state} | {evidence} | pass | {prefix}  Next |'
                    row,=board.parse('\n'.join([HEADER,SEP,line]))
                    self.assertEqual(row['action'],'Next')
                    self.assertEqual(row['followAlias'],'Ｄemo 名' if '联系' in prefix else '')
                    self.assertEqual(row['followKind'],expected)
                    self.assertIs(row['followMissing'],evidence=='—')
                    self.assertEqual(row['status'],'review' if row['incomplete'] else board.STATES[state])
        row,=board.parse('\n'.join([HEADER,SEP,'| Demo | 用户 | 待验收 | log | 待补 | Next |']))
        self.assertTrue(row['followMissing'])
        self.assertEqual(row['followKind'],'check')

    def test_bad_contact_does_not_expose_unparsed_hints(self):
        for prefix in ['【联系：Canary】【联系：Canary】','【助手复核】【我来验收】',
                       '【等我决定】【等我决定】','【联系：】','【联系： Canary】',
                       '【联系：Canary','text 【联系：Canary】','【联系:Canary】',
                       '【联 系：Canary】','【联系：Canary】】','[联系：Canary]',
                       '【联系：【Canary】】','【联系：<Canary>】','【联系：token=Canary】',
                       '【联系：12345678-1234-4234-9234-123456789abc】']:
            row,=board.parse('\n'.join([HEADER,SEP,VERIFY.replace('get sample',prefix+' Next')]))
            self.assertEqual((row['followAlias'],row['action'],row['followKind']),('','','check'))
            self.assertNotIn('Canary',str(row))
        alias='Ｄemo  名'
        self.assertEqual(board.follow(f'【联系：{alias}】 Next','Codex','active',False)['followAlias'],alias)

    def test_invalid_project_does_not_hide_other_projects(self):
        (self.root/'broken').mkdir()
        view=board.read_board(self.root)
        self.assertEqual(view['errors'],['broken'])
        self.assertEqual(len(view['projects']),1)
        for invalid in ('no table', '| Other | Table |\n| --- | --- |\n| A | B |'):
            self.write(invalid)
            self.assertFalse(board.read_board(self.root)['projects'])

    def project(self,lines,issues):
        self.write('\n'.join(lines))
        original=self.state.read_bytes()
        view=board.read_board(self.root)
        self.assertEqual(self.state.read_bytes(),original)
        self.assertEqual(view['errors'],[])
        project,=view['projects']
        self.assertEqual(project.get('issues',[]),[dict(line=n,code=c) for n,c in issues])
        for issue in project.get('issues',[]):
            self.assertIs(type(issue['line']),int)
        for value in ('Private-canary','local-only.log','secret-note','hidden-action'):
            self.assertNotIn(value,str(view))
        return project

    def test_strict_api_still_rejects_malformed_input(self):
        for invalid in (TABLE+TABLE,TABLE.replace('阻塞','maybe'),TABLE.replace(SEP+'\n',''),
                        TABLE.replace('Codex','Unknown'),TABLE.replace('Build',''),TABLE+BAD,'no table'):
            with self.assertRaises(ValueError):
                board.parse(invalid)
        self.assertEqual(len(board.parse(TABLE)),3)

    def test_bad_rows_are_isolated_and_redacted(self):
        lines=['Intro','',GROUP,HEADER,SEP,BUILD,BAD,REVIEW.replace('Antigravity','Private-canary'),
               BUILD.replace('Build',''),BAD.replace('typo','待办')[:-1],
               '| Private-canary | wrong width |',REVIEW,VERIFY]
        p=self.project(lines,[(7,'status'),(8,'owner'),(9,'title'),(10,'columns'),(11,'columns')])
        self.assertEqual(p['tasks'],board.parse(TABLE))

    def test_short_row_after_blank_keeps_following_task(self):
        for broken in ('| Private-canary | Codex | 进行中 | x |',
                       '| Private-canary | Codex |',
                       '| Private-canary | Unknown | 进行中 | x |'):
            lines=[GROUP,HEADER,SEP,BUILD,'',broken,REVIEW.replace('已验收','进行中')]
            p=self.project(lines,[(6,'columns')])
            self.assertEqual([t['status'] for t in p['tasks']],['accepted','active'])
            with self.assertRaises(ValueError):
                board.parse('\n'.join(lines))

    def test_unrelated_table_after_blank_is_not_a_task(self):
        lines=[GROUP,HEADER,SEP,BUILD,'','| Tool | Codex | Days |',
               '| --- | --- | --- |','| Private-canary | x | 2 |','## Next',HEADER,SEP,VERIFY]
        p=self.project(lines,[])
        self.assertEqual([t['title'] for t in p['tasks']],['Build','Verify'])

    def test_bad_row_before_repeated_divider_keeps_next_task(self):
        for damaged,code in [(BAD,'status'),(BAD.replace('Codex | typo','Unknown | 待办'),'owner'),
                             ('| Private-canary |','columns'),(BUILD.replace('Build','New').replace('Codex',''),None)]:
            with self.subTest(damaged=damaged):
                lines=[GROUP,HEADER,SEP,BUILD,damaged,SEP,VERIFY]
                p=self.project(lines,([(5,code)] if code else [])+[(6,'separator')])
                self.assertEqual([t['title'] for t in p['tasks']],
                                 ['Build','Verify'] if code else ['Build','New','Verify'])
                if not code:
                    self.assertEqual(p['tasks'][1]['owner'],'待分配')
                with self.assertRaises(ValueError):
                    board.parse('\n'.join(lines))

    def test_unrelated_table_with_its_own_divider_ends_task_scan(self):
        for head,sep in [('| Tool | Codex | Days |','| --- | --- | --- |'),
                         ('| Tool | Group | Days | Cost | Date | Name |',SEP)]:
            lines=[GROUP,HEADER,SEP,BUILD,head,sep,VERIFY.replace('Verify','Private-canary')]
            self.assertEqual([t['title'] for t in self.project(lines,[])['tasks']],['Build'])

    def test_damaged_run_after_gap_recovers_without_guessing_other_tables(self):
        for damaged in (['|坏行|错误|'], ['|坏行|错误|','| Private-canary |','',BAD]):
            lines=[GROUP,HEADER,SEP,BUILD,'',*damaged,REVIEW.replace('已验收','进行中')]
            errors=[(6,'columns')] if len(damaged)==1 else [(6,'columns'),(7,'columns'),(9,'status')]
            p=self.project(lines,errors)
            self.assertEqual([t['status'] for t in p['tasks']],['accepted','active'])
            with self.assertRaises(ValueError):
                board.parse('\n'.join(lines))
        lines=[GROUP,HEADER,SEP,BUILD,'','|坏行|错误|','| Other | Table |',
               '| --- | --- |',BUILD.replace('Build','Private-canary'),'## Next',HEADER,SEP,VERIFY]
        p=self.project(lines,[(6,'columns')])
        self.assertEqual([t['title'] for t in p['tasks']],['Build','Verify'])

    def test_first_valid_row_wins_only_in_its_group(self):
        lines=[GROUP,HEADER,SEP,BUILD.replace('已验收','typo'),BUILD,
               BUILD.replace('已验收','待办').replace('build.log','local-only.log'),
               '## Next',HEADER,SEP,BUILD.replace('Codex','')]
        p=self.project(lines,[(4,'status'),(6,'duplicate')])
        self.assertEqual([(r['milestone'],r['owner'],r['status']) for r in p['tasks']],
                         [('Release','Codex','accepted'),('Next','待分配','accepted')])
        p=self.project((TABLE+TABLE).splitlines(),[(10,'duplicate'),(11,'duplicate'),(12,'duplicate')])
        self.assertEqual(p['tasks'],board.parse(TABLE))

    def test_missing_and_damaged_separator_do_not_discard_tasks(self):
        for lines in ([GROUP,HEADER,BUILD,REVIEW,VERIFY],
                      [GROUP,HEADER,SEP.replace('---','x',1),BUILD,REVIEW,VERIFY]):
            p=self.project(lines,[(3,'separator')])
            self.assertEqual(p['tasks'],board.parse(TABLE))

    def test_bad_header_and_empty_table_recover_at_next_group(self):
        lines=[GROUP,HEADER.replace('负责人','Private-canary'),SEP,BUILD,
               '## Empty',HEADER,SEP,'## Next',HEADER,SEP,VERIFY]
        p=self.project(lines,[(2,'header'),(6,'empty')])
        self.assertEqual([(r['title'],r['milestone']) for r in p['tasks']],[('Verify','Next')])

    def test_all_invalid_still_has_manual_project_and_automatic_activity(self):
        p=self.project([GROUP,HEADER,SEP,BAD],[(4,'status')])
        self.assertEqual(p['tasks'],[])
        view=board.read_board(self.root)
        now=view['scanned']
        session=dict(mode='Local',id='synthetic',project='Demo',title='Release notes',
                     agent='Codex',events=[[now,'request','Check release notes']],
                     status='Open turn',end=now,workspace='demo')
        monitor.autotrack.apply(view,{'sessions':[session]},now,{'workspaces':{'demo':'sample'}})
        merged,=view['projects']
        self.assertEqual((merged['id'],merged['name']),('sample','Test'))
        self.assertEqual(merged['tasks'],[])
        self.assertEqual(merged['issues'],p['issues'])
        self.assertEqual(merged['activity'][0]['signal'],'Working')
        self.assertNotIn('Private-canary',str(view))

    def test_combined_limit_includes_issues_across_projects(self):
        lines=[GROUP,HEADER,SEP]+[f'|T{i}|Codex|待办|-|-|-|' for i in range(1998)]+[BAD,BAD]
        p=self.project(lines,[(2002,'status'),(2003,'status')])
        self.assertEqual(len(p['tasks']),1998)
        extra=self.root/'zz'
        extra.mkdir()
        (extra/'PROJECT.md').write_text('# Extra',encoding='utf8')
        (extra/'STATE.md').write_text('\n'.join([GROUP,HEADER,SEP,BUILD]),encoding='utf8')
        self.assertEqual(board.read_board(self.root)['errors'],['zz'])
        self.write('\n'.join(lines+[BAD]))
        view=board.read_board(self.root)
        self.assertEqual(view['errors'],['sample'])
        self.assertEqual([p['id'] for p in view['projects']],['zz'])

    def test_file_failures_do_not_return_partial_results(self):
        for data in (TABLE.encode()+b'\xff',TABLE.encode()+b' '*(128*1024)):
            self.state.write_bytes(data)
            view=board.read_board(self.root)
            self.assertEqual(view['errors'],['sample'])
            self.assertFalse(view['projects'])
        self.write(TABLE)
        with patch.object(board,'text',side_effect=PermissionError('Private-canary')):
            view=board.read_board(self.root)
            self.assertEqual(view['errors'],['sample'])
            self.assertFalse(view['projects'])
            self.assertNotIn('Private-canary',str(view))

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
            self.write(TABLE.replace(REVIEW,BAD))
            m.tick()
            broken=m.get()['board']
            self.assertEqual(broken['projects'][0]['issues'],[dict(line=5,code='status')])
            self.assertEqual(len(broken['projects'][0]['tasks']),2)
            self.write(TABLE)
            m.tick()
            fixed=m.get()['board']
            self.assertGreater(fixed['revision'],broken['revision'])
            self.assertFalse(fixed['projects'][0].get('issues'))
            self.assertEqual(fixed['projects'][0]['tasks'],board.parse(TABLE))
            self.assertEqual(collect.call_count,1)

if __name__=='__main__':
    unittest.main()
