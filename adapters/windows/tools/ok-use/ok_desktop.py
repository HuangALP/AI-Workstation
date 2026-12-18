"""Limited Windows desktop integration for OK-Use 1.3.2."""
import ctypes as c
from ctypes import wintypes as w
from importlib.metadata import version
import functools
import os
from mcp.server import MCPServer
from ok_use.server import build_server

def ready():
    try:
        session=w.DWORD()
        if not c.windll.kernel32.ProcessIdToSessionId(os.getpid(),c.byref(session)): return False
        ptr=c.c_void_p()
        size=w.DWORD()
        api=c.windll.wtsapi32
        if not api.WTSQuerySessionInformationW(None,session,25,c.byref(ptr),c.byref(size)): return False
        try:
            if size.value<20 or not ptr.value: return False
            info=c.cast(ptr,c.POINTER(w.DWORD))
            if info[0]!=1 or info[2]!=session.value or info[4]!=1: return False
        finally:
            api.WTSFreeMemory(ptr)
        return not c.windll.shell32.IsUserAnAdmin()
    except Exception:
        return False

def guard(fn):
    @functools.wraps(fn)
    def checked(*args,**kwargs):
        if not ready(): raise PermissionError("Requires an unlocked standard-user Windows session.")
        return fn(*args,**kwargs)
    return checked

names="""screenshot zoom list_windows list_controls inspect_window find_elements element_action
element_text list_monitors cursor_position click double_click mouse_move drag scroll type_text
key set_text window_action""".split()
original=build_server()
tools=[]
for name in names:
    item=original._tool_manager.get_tool(name)
    if not item or item.is_async: raise RuntimeError("Unexpected OK-Use tool definition")
    item.fn=guard(item.fn)
    tools.append(item)
app=MCPServer("ok-use",tools=tools,log_level="ERROR",
    instructions="Use only for user-requested desktop work. Prefer targeted accessibility actions. Respect approvals and never interact with lock, sign-in or security prompts.")

@app.tool()
def integration_status() -> dict:
    """Read the OK-Use package version and readiness. No desktop contents or account details."""
    return {"version":version("ok-use"),"desktop_tools":len(tools),"desktop_ready":ready(),
            "mode":"local-standard-user","shell":False,"elevation":False}

if __name__=="__main__":
    app.run()
