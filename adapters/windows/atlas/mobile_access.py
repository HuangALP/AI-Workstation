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

def show():
    state = running()
    if not state:
        print('Atlas mobile access is off.')
        return
    print('Tailscale:',state['State'])
    if state['Login']:
        print('Open this private link on your phone to authorize atlas-live:',state['Login'])
    if state['Address']:
        print('On your phone, open',state['Address'])
        binding = json.loads((ROOT/'pair.json').read_text('utf-8'))
        if binding['Phone']:
            print('Phone paired.')
        else:
            print('Private one-time pairing code:',binding['Code'])

if __name__=='__main__':
    import sys
    if sys.argv[1:]==['disable']:
        DISABLED.touch()
        stop()
    elif sys.argv[1:]==['enable']:
        DISABLED.unlink(missing_ok=True)
        start()
    show()
