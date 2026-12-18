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

def divider(line):
    line = line.strip()
    if '|' not in line:
        return False
    parts = line.removeprefix('|').removesuffix('|').split('|')
    return all(re.fullmatch(r':?-{2,}:?', part.strip()) for part in parts)

def scan(state):
    """Read only tables whose layout is known. Diagnostics never contain cell text."""
    rows, issues, seen = [], [], set()
    group = ''
    header = 0
    has_data = expect_separator = False
    gap = []

    def issue(number, code):
        issues.append(dict(line=number, code=code))

    def finish():
        if header and not has_data:
            issue(header, 'empty')
        gap.clear()

    lines = state.splitlines()
    for number, raw in enumerate(lines, 1):
        line = raw.strip()
        if re.match(r'^#{1,6}\s', line):
            finish()
            header = 0
            if line.startswith('## '):
                group = clean(line[3:])
            continue
        if '|' not in line:
            if header:
                gap.append((number, bool(line)))
            continue
        framed = line.startswith('|') and line.endswith('|') and not line.endswith(r'\|')
        # Partial borders are only used to identify corruption, never to infer cells.
        fields = cells(line) if framed else tuple(
            part.strip() for part in line.removeprefix('|').removesuffix('|').split('|'))
        known_owner = len(fields) >= 2 and (
            fields[1] in OWNERS or fields[1] == 'DeepSeek Harness')
        known_status = len(fields) >= 3 and fields[2] in STATES
        if not (known_owner and known_status) and (
                fields[:3] == COLUMNS[:3] or len(set(fields).intersection(COLUMNS)) >= 4):
            finish()
            if framed and fields == COLUMNS:
                header = number
                expect_separator = True
                has_data = False
            else:
                issue(number, 'header')
                header = 0
            continue
        if not header:
            continue
        marks = sum(bool(re.fullmatch(r':?-{2,}:?', x)) for x in fields)
        separator = framed and len(fields) == len(COLUMNS) == marks
        # Keep the known schema across blanks and any number of broken pipe
        # rows. Detect another table by its own divider, not its column names.
        paragraph = len(gap) > 1 and any(nonempty for _, nonempty in gap)
        other_table = (not separator and number < len(lines) and divider(lines[number])
                       and (gap or not (known_owner and known_status)))
        if paragraph or other_table or (gap and not expect_separator and divider(line)):
            if not other_table and (known_owner or known_status or divider(line)):
                issue(number, 'header')
            finish()
            header = 0
            continue
        if gap:
            for n, nonempty in gap:
                if nonempty or expect_separator:
                    issue(n, 'separator' if expect_separator else 'columns')
            gap.clear()
            if not separator and expect_separator:
                expect_separator = False
        if expect_separator:
            expect_separator = False
            if separator:
                continue
            issue(number, 'separator')
            # A missing separator must not consume the first task.
            if marks and marks >= len(fields) - 1:
                continue
        elif separator:
            issue(number, 'separator')
            continue
        has_data = True
        if not framed or len(fields) != len(COLUMNS):
            issue(number, 'columns')
            continue
        title, owner, status, evidence, result, action = fields
        owner = {'DeepSeek Harness':'DeepSeek','':'待分配'}.get(owner,owner)
        error = ('title' if not title else 'owner' if owner not in OWNERS else
                 'status' if status not in STATES else 'duplicate' if (group,title) in seen else None)
        if error:
            issue(number, error)
            continue
        seen.add((group,title))
        missing = any(v.strip() in ('','-','—','待补','待查','无','N/A') for v in (evidence,result))
        unverified = status == '已验收' and missing
        rows.append(dict(title=clean(title),owner=owner,status='review' if unverified else STATES[status],
                         milestone=group,evidence=clean(evidence),result=clean(result),action=clean(action),
                         incomplete=unverified))
    finish()
    if not rows and not issues:
        raise ValueError('no recognized task table')
    return rows, sorted(issues, key=lambda item:item['line'])

def parse(state):
    rows, issues = scan(state)
    if issues:
        raise ValueError('invalid task table')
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
            rows, issues = scan(text(state))
            count = len(rows) + len(issues)
            if not title or version != state.stat().st_mtime_ns or total+count>2000:
                raise ValueError('incomplete or too many tasks')
            total += count
            projects.append(dict(id=folder.name,name=clean(title),updated=version//1000000,
                                 tasks=rows,issues=issues))
        except (OSError,ValueError):
            errors.append(folder.name)
    projects.sort(key=lambda p:-p['updated'])
    return dict(projects=projects,errors=errors,scanned=int(time.time()*1000))

if __name__=='__main__':
    view=read_board()
    failed=bool(view['errors'])
    for project in view['projects']:
        tasks=project['tasks']
        print(project['id'],len(tasks),'tasks,',sum(t['status']=='accepted' for t in tasks),'accepted,',
              sum(t['incomplete'] for t in tasks),'incomplete evidence')
        for issue in project['issues']:
            print('  line',issue['line'],issue['code'])
            failed=True
    print('Unreadable projects:',len(view['errors']))
    raise SystemExit(failed)
