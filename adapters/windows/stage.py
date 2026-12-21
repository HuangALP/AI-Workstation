"""Stage selected Windows sources only. No network, account, service or client config changes."""
import argparse
import os
from pathlib import Path

SRC = Path(__file__).resolve().parent
PARTS = ('peer', 'tools', 'desktop', 'atlas', 'mobile', 'skills')

def files(home, local, parts):
    entries = {}
    def add(name, dest):
        entries[dest / Path(name).name] = (SRC / name).read_bytes()
    kit = local / 'AgentToolkit'
    atlas = local / 'AgentAtlas' / 'app'
    if 'skills' in parts:
        for root in (home/'.codex/skills',home/'.gemini/config/skills',home/'.dsh/skills'):
            for name in ('harness-dispatch','project-management'):
                add('skills/'+name+'/SKILL.md',root/name)
    if 'peer' in parts:
        for name in ('peer-server.cjs','Ask-Peer.ps1','harness-login.yml'):
            add('peer/'+name, home/'.dsh/peer-cli')
        add('peer/Ask-Codex.ps1', home/'.gemini/config/skills/ask-codex')
        add('peer/server.cjs', home/'.gemini/antigravity-cli/peerconsult')
        for name in ('ask-deepseek','ask-antigravity'):
            add('skills/'+name+'/SKILL.md',home/'.codex/skills'/name)
    if 'tools' in parts:
        for name in ('shared_tools.py','convert_local.py','requirements.txt'):
            add('tools/'+name,kit)
        entries[kit/'inbox.txt']=str(kit/'AI-Inbox').encode('utf-8')
    if 'desktop' in parts:
        for name in ('ok_desktop.py','requirements.txt'):
            add('tools/ok-use/'+name,kit/'ok-use')
    if 'atlas' in parts:
        for name in ('atlas.py','history.py','start.py','monitor.py','mobile_access.py',
                     'atlas_directory.py','directory.js','test_directory.py',
                     'board.py','board.js','board.css','test_board.py','board_test.cjs',
                     'autotrack.py','test_tracking.py','task_events.py','test_task_events.py','test_mobile_access.py',
                     'Pair Tablet.cmd','Unpair Tablet.cmd','Pair Shadowrocket.cmd','Unpair Shadowrocket.cmd',
                     'Pair iPad Shadowrocket.cmd','Unpair iPad Shadowrocket.cmd',
                     'deepseek.cjs','index.html','language.js','localize.js','insights.js',
                     'Start Atlas.cmd','Stop Atlas.cmd','Mobile Atlas.cmd','Enable Mobile.cmd','Disable Mobile.cmd'):
            add('atlas/'+name,atlas)
        add('skills/atlas-status/SKILL.md',home/'.codex/skills/atlas-status')
    if 'mobile' in parts:
        for name in ('main.go','main_test.go','page.go','compact.go','compact.html','compact_test.go',
                     'team.go','team_windows.go','team_other.go','team_test.go',
                     'timeline.go','timeline_test.go','browser_test.cjs','go.sum','go.mod'):
            add('atlas/mobile/'+name,atlas/'mobile')
    return entries

def stage(home, local, parts, apply=False):
    entries=files(home,local,parts)
    pending={}
    conflict=False
    for dest,data in entries.items():
        if any(p.is_symlink() or p.is_junction() for p in (dest,*dest.parents)):
            label='LINK'
        elif not dest.exists():
            label='NEW'
            pending[dest]=data
        elif dest.is_file() and dest.read_bytes()==data:
            label='SAME'
        else:
            label='CONFLICT'
        print(label, dest)
        conflict |= label in ('CONFLICT','LINK')
    inbox=local/'AgentToolkit/AI-Inbox'
    if 'tools' in parts and (inbox.is_symlink() or inbox.is_junction() or (inbox.exists() and not inbox.is_dir())):
        print('CONFLICT',inbox)
        conflict=True
    if conflict:
        print('Review differences first. No files staged.')
        return 2
    if apply:
        for dest,data in pending.items():
            dest.parent.mkdir(parents=True,exist_ok=True)
            with dest.open('xb') as f:
                f.write(data)
        if 'tools' in parts:
            inbox.mkdir(exist_ok=True)
    print('Created' if apply else 'Would create',len(pending),'files')
    return 0

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('parts',nargs='+',choices=PARTS)
    parser.add_argument('--apply',action='store_true')
    args=parser.parse_args()
    if os.name!='nt':
        parser.error('Windows only')
    raise SystemExit(stage(Path.home(),Path(os.environ['LOCALAPPDATA']),args.parts,args.apply))
