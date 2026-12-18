"""Read only dedicated Atlas project summaries. Never follow links into a workspace."""
import os
import re
import sys
import time
from pathlib import Path
if __name__ == '__main__':
    sys.path.insert(0, str(Path(__file__).resolve().parent))
from history import safe

ROOT = Path(os.environ.get('LOCALAPPDATA', Path.home())) / 'AgentAtlas' / 'projects'
COLUMNS = ('任务','负责人','状态','版本及依据位置','验收结果或阻塞原因','下一步及解除条件')
STATES = {'待办':'todo','进行中':'active','阻塞':'blocked','待验收':'review',
          '待复核':'review','已验收':'accepted'}
OWNERS = {'Codex','Antigravity','DeepSeek','待分配','用户'}
LIMIT = 128 * 1024

def plain(path):
    return not path.is_symlink() and not path.is_junction()

def text(path):
    if not plain(path) or not path.is_file() or path.stat().st_nlink != 1:
        raise ValueError('unsafe file')
    with path.open('rb') as f:
        data = f.read(LIMIT + 1)
    if len(data) > LIMIT:
        raise ValueError('oversize')
    return data.decode('utf-8-sig')

def clean(s):
    s = re.sub(r'(?i)(?:\b100\.\d+\.\d+\.\d+\b|(?:配对码|验证码|密码|密钥|令牌|token)\s*[：:=]?\s*\S+|\b\d{10}\b|tskey-\S+|[a-z]:[\\/]\S+)', '[redacted]', s)
    return safe(s, 180)

def cells(line):
    return tuple(x.strip() for x in re.split(r'(?<!\\)\|', line[1:-1]))

def parse(state):
    rows, seen = [], set()
    group = ''
    mode = 0
    for raw in state.splitlines():
        line = raw.strip()
        if line.startswith('## '):
            group = clean(line[3:])
            mode = 0
            continue
        if not (line.startswith('|') and line.endswith('|')):
            mode = 0
            continue
        fields = cells(line)
        if fields == COLUMNS:
            mode = 1
            continue
        if not mode:
            continue
        if len(fields) != len(COLUMNS):
            raise ValueError('wrong cell count')
        if mode == 1:
            if not all(re.fullmatch(r':?-{2,}:?', x) for x in fields):
                raise ValueError('separator')
            mode = 2
            continue
        title, owner, status, evidence, result, action = fields
        owner = {'DeepSeek Harness':'DeepSeek','':'待分配'}.get(owner,owner)
        if not title or owner not in OWNERS or status not in STATES or (group,title) in seen:
            raise ValueError('invalid row')
        seen.add((group,title))
        missing = any(v.strip() in ('','-','—','待补','待查','无','N/A') for v in (evidence,result))
        unverified = status == '已验收' and missing
        rows.append(dict(title=clean(title),owner=owner,status='review' if unverified else STATES[status],
                         milestone=group,evidence=clean(evidence),result=clean(result),action=clean(action),
                         incomplete=unverified))
    if not rows:
        raise ValueError('no recognized task table')
    return rows

def read_board(root=ROOT):
    projects, errors = [], []
    try:
        if not plain(root) or not plain(root.parent):
            raise ValueError('unsafe root')
        dirs = sorted(root.iterdir()) if root.exists() else []
    except (OSError,ValueError):
        dirs = []
        errors.append('projects')
    total = 0
    for folder in dirs:
        if not re.fullmatch('[a-zA-Z0-9_-]{1,48}', folder.name):
            continue
        try:
            if not plain(folder) or not folder.is_dir():
                raise ValueError('unsafe folder')
            title = next((l[2:].strip() for l in text(folder/'PROJECT.md').splitlines()
                          if l.startswith('# ')), '')
            state = folder/'STATE.md'
            version = state.stat().st_mtime_ns
            rows = parse(text(state))
            if not title or version != state.stat().st_mtime_ns or total+len(rows)>2000:
                raise ValueError('incomplete or too many tasks')
            total += len(rows)
            projects.append(dict(id=folder.name,name=clean(title),updated=version//1000000,tasks=rows))
        except (OSError,ValueError):
            errors.append(folder.name)
    projects.sort(key=lambda p:-p['updated'])
    return dict(projects=projects,errors=errors,scanned=int(time.time()*1000))

if __name__=='__main__':
    view=read_board()
    for project in view['projects']:
        tasks=project['tasks']
        print(project['id'],len(tasks),'tasks,',sum(t['status']=='accepted' for t in tasks),'accepted,',
              sum(t['incomplete'] for t in tasks),'incomplete evidence')
    print('Unreadable projects:',len(view['errors']))
    raise SystemExit(bool(view['errors']))
