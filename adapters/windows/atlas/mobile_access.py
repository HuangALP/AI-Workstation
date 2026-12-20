"""Control only the optional Tailscale node installed for this local Atlas."""
import json, os, subprocess, time
from pathlib import Path

ROOT = Path(os.environ['LOCALAPPDATA'])/'AgentAtlas'/'Tailscale'
APP = ROOT/'atlas-private.exe'
FLAG = ROOT/'enabled'
DISABLED = ROOT/'disabled'

def running():
    import ctypes
    from ctypes import wintypes
    api = ctypes.WinDLL('kernel32')
    api.OpenProcess.restype = wintypes.HANDLE
    api.QueryFullProcessImageNameW.argtypes = (wintypes.HANDLE,wintypes.DWORD,wintypes.LPWSTR,ctypes.POINTER(wintypes.DWORD))
    api.CloseHandle.argtypes = (wintypes.HANDLE,)
    try:
        status = json.loads((ROOT/'connection.json').read_text('utf-8'))
        pid = int(status['PID'])
        if not pid:
            return
        proc = api.OpenProcess(0x1000,False,pid)
        if proc:
            try:
                size = wintypes.DWORD(32768)
                name = ctypes.create_unicode_buffer(size.value)
                if api.QueryFullProcessImageNameW(proc,0,name,ctypes.byref(size)) and Path(name.value)==APP:
                    return status
            finally:
                api.CloseHandle(proc)
    except (OSError,KeyError,ValueError):
        return

def start():
    if not APP.exists() or DISABLED.exists() or running():
        return
    FLAG.touch()
    proc = subprocess.Popen([str(APP)],cwd=ROOT,stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,
                            stderr=subprocess.DEVNULL,creationflags=subprocess.CREATE_NO_WINDOW)
    for _ in range(50):
        if running() or proc.poll() is not None:
            return
        time.sleep(.1)

def stop():
    FLAG.unlink(missing_ok=True)
    for _ in range(100):
        if not running():
            return
        time.sleep(.1)
    print('Tailscale is still shutting down. Check Mobile Atlas again.')

def invite_tablet():
    import secrets, tempfile
    state = running()
    if not state or state['State'] != 'Running' or not state.get('Address'):
        raise SystemExit('Start the private Atlas gateway first.')
    primary = json.loads((ROOT/'pair.json').read_text(encoding='utf8')).get('Phone')
    if not primary:
        raise SystemExit('Pair your phone first.')
    p = ROOT/'tablet.json'
    if p.resolve() != p or (p.exists() and p.stat().st_nlink != 1):
        raise SystemExit('Unexpected tablet pairing file.')
    old = json.loads(p.read_text(encoding='utf8')) if p.exists() else {}
    print('Atlas:',state['Address'])
    if old.get('Primary') == primary and old.get('Device'):
        print('Tablet already paired. No change.')
        return
    now = int(time.time())
    if old.get('Primary') == primary and old.get('Expires',0)>now and len(old.get('Code',''))==10:
        invite = old
    else:
        invite = dict(Primary=primary, Code=f'{secrets.randbelow(10**10):010d}', Expires=now+86400)
        with tempfile.NamedTemporaryFile('w',dir=ROOT,delete=False,encoding='utf8') as out:
            json.dump(invite,out)
        os.replace(out.name,p)
    print('Private one-time tablet code:',invite['Code'])
    print('Expires:',time.strftime('%Y-%m-%d %H:%M:%S %z',time.localtime(invite['Expires'])))

SLOTS = {'shadowrocket':'iPhone', 'shadowrocket-ipad':'iPad'}

def shadowrocket(expected, slot='shadowrocket'):
    """Issue a short local invitation for one verified Tailscale node."""
    import secrets, tempfile
    state = running()
    if not state or state.get('State') != 'Running' or not state.get('Address'):
        raise SystemExit('Start the private Atlas gateway first.')
    primary = json.loads((ROOT/'pair.json').read_text(encoding='utf8')).get('Phone')
    tab = json.loads((ROOT/'tablet.json').read_text(encoding='utf8'))
    if not primary or tab.get('Primary') != primary or not tab.get('Device'):
        raise SystemExit('Original phone and tablet must already be paired.')
    if slot not in SLOTS:
        raise SystemExit('Invalid device type.')
    p = ROOT/(slot+'.json')
    if p.resolve() != p or (p.exists() and p.stat().st_nlink != 1):
        raise SystemExit('Unexpected Shadowrocket pairing file.')
    old = json.loads(p.read_text(encoding='utf8')) if p.exists() else {}
    if old.get('Device'):
        print('Shadowrocket slot occupied. No change.')
        return
    name = expected.strip().casefold()
    matches = [peer for peer in state.get('Candidates') or []
               if name and peer.get('Name','').casefold() == name]
    if len(matches) != 1:
        raise SystemExit('No unique matching iOS node. No change.')
    target = matches[0]
    device = target.get('ID')
    for other in SLOTS:
        other_path = ROOT/(other+'.json')
        if other != slot and other_path.exists():
            peer = json.loads(other_path.read_text(encoding='utf8'))
            if device and device in (peer.get('Device'),peer.get('Target')):
                raise SystemExit('Already paired or invited in the other slot.')
    if (not expected or not device or device in (primary, tab['Device'])
            or not device.startswith(primary.split('/')[0]+'/')):
        raise SystemExit('No unique matching iOS node. No change.')
    now = int(time.time())
    if old:
        if old.get('Primary') != primary or old.get('Target') != device:
            raise SystemExit('Different pending device. Revoke the old invitation first.')
        if old.get('Expires',0) > now and len(old.get('Code','')) == 10:
            raise SystemExit('An invitation is already active. No change.')
    invite = dict(Primary=primary, Target=device, Code=f'{secrets.randbelow(10**10):010d}', Expires=now+1800)
    with tempfile.NamedTemporaryFile('w',dir=ROOT,delete=False,encoding='utf8') as out:
        json.dump(invite,out)
    try:
        if old:
            os.replace(out.name,p)
        else:
            os.rename(out.name,p)  # Windows refuses to overwrite an existing slot
    finally:
        Path(out.name).unlink(missing_ok=True)
    print('Private one-time Shadowrocket code:', invite['Code'])
    print('Expires:',time.strftime('%Y-%m-%d %H:%M:%S %z',time.localtime(invite['Expires'])))

def show():
    state = running()
    if not state:
        print('Atlas mobile access is off.')
        return
    print('Tailscale:',state['State'])
    if state['Login']:
        print('Open this private link on your phone to authorize this Atlas node:',state['Login'])
    if state['Address']:
        print('On your phone, open',state['Address'])
        binding = json.loads((ROOT/'pair.json').read_text('utf-8'))
        if binding['Phone']:
            print('Phone paired.')
            if (ROOT/'tablet.json').exists():
                tab = json.loads((ROOT/'tablet.json').read_text(encoding='utf8'))
                if tab.get('Primary') == binding['Phone'] and tab.get('Device'):
                    print('Tablet paired.')
            for slot, label in SLOTS.items():
                path = ROOT/(slot+'.json')
                if not path.exists():
                    continue
                alt = json.loads(path.read_text(encoding='utf8'))
                if alt.get('Primary') == binding['Phone']:
                    if alt.get('Device'):
                        print(label, 'Shadowrocket paired.')
                    elif alt.get('Expires',0) > time.time():
                        print(label, 'Shadowrocket invitation pending.')
                    else:
                        print(label, 'Shadowrocket invitation expired.')
        else:
            print('Private one-time pairing code:',binding['Code'])

if __name__=='__main__':
    import sys
    if len(sys.argv) in (2,3) and sys.argv[1] in SLOTS:
        shadowrocket(sys.argv[2] if len(sys.argv)==3 else input('Tailscale iOS device name: ').strip(), sys.argv[1])
        raise SystemExit(0)
    if len(sys.argv)==2 and sys.argv[1] in ('unpair-shadowrocket','unpair-shadowrocket-ipad'):
        slot = sys.argv[1].removeprefix('unpair-')
        if input(f'Revoke {SLOTS[slot]} Shadowrocket only? Type YES to confirm: ').strip()=='YES':
            target = ROOT/(slot+'.json')
            # Let an in-flight pairing POST finish before revoking an invitation.
            pending = target.exists() and not json.loads(target.read_text(encoding='utf8')).get('Device')
            restart = pending and bool(running())
            if restart:
                stop()
            try:
                if pending and running():
                    raise SystemExit('Gateway still busy. Revocation not completed.')
                target.unlink(missing_ok=True)
            finally:
                if restart:
                    start()
            print(SLOTS[slot], 'Shadowrocket access revoked. Other devices unchanged.')
        raise SystemExit(0)
    if sys.argv[1:]==['tablet']:
        invite_tablet()
        raise SystemExit(0)
    if sys.argv[1:]==['unpair-tablet']:
        if input('Revoke tablet access only? Type YES to confirm: ').strip()=='YES':
            (ROOT/'tablet.json').unlink(missing_ok=True)
            print('Tablet access revoked. Phone unchanged.')
        raise SystemExit(0)
    if sys.argv[1:]==['disable']:
        DISABLED.touch()
        stop()
    elif sys.argv[1:]==['enable']:
        DISABLED.unlink(missing_ok=True)
        start()
    show()
