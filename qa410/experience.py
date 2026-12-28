"""User-flow probes for the official Windows release. Disposable GitHub runner only."""
import os, sys, time, json, statistics, ctypes as C, subprocess as sp, hashlib, urllib.request
from pathlib import Path
from ctypes import wintypes as W

if (sys.platform != 'win32' or os.getenv('RUNNER_ENVIRONMENT') != 'github-hosted'
    or os.getenv('GITHUB_REPOSITORY') != 'Han12342/deskpad-qa'
    or os.getenv('GITHUB_ACTIONS') != 'true'):
    raise SystemExit('Runs only in the dedicated GitHub-hosted test job.')
clock=time.perf_counter
U,K,P=C.windll.user32,C.windll.kernel32,C.windll.psapi
try: U.SetProcessDpiAwarenessContext(C.c_void_p(-4))
except Exception: U.SetProcessDPIAware()
U.FindWindowW.restype=W.HWND
U.SendMessageTimeoutW.restype=C.c_ssize_t
K.OpenProcess.restype=W.HANDLE
U.GetWindowThreadProcessId.argtypes=[W.HWND,C.POINTER(W.DWORD)]
def log(s):
    print('QA',s,flush=True)
    with open(os.environ['GITHUB_STEP_SUMMARY'],'a',encoding='utf-8') as f:
        f.write('- '+str(s)+'\n')
def wait(fn,timeout=15,interval=.025):
    t=clock()
    while clock()-t<timeout:
        ok=fn()
        if ok: return ok
        time.sleep(interval)
    raise RuntimeError('condition timed out, seconds='+str(timeout))
def window(cls):
    return U.FindWindowW(cls,None)
def owner(h):
    p=W.DWORD()
    U.GetWindowThreadProcessId(h,C.byref(p))
    return p.value
def visible(h):
    return bool(h and U.IsWindowVisible(W.HWND(h)))
def rect(h):
    r=W.RECT()
    if not h or not U.GetWindowRect(W.HWND(h),C.byref(r)): return None
    return (r.left,r.top,r.right-r.left,r.bottom-r.top)
def send(h,msg,w,l=0):
    if owner(h)!=procid: raise RuntimeError('Unexpected window owner')
    out=C.c_size_t()
    t=clock()
    if not U.SendMessageTimeoutW(W.HWND(h),msg,w,l,2,6000,C.byref(out)):
        raise RuntimeError('Message delivery failed or hung')
    return round(1000*(clock()-t),2)
def stats(a):
    return dict(n=len(a),median=round(statistics.median(a),2),p95=round(sorted(a)[int((len(a)-1)*.95)],2),maximum=round(max(a),2))
def key(k): return send(overlay,0x100,k,1)
def chars(s):
    return [send(overlay,0x102,ord(c),1) for c in s]
class Mem(C.Structure):
    _fields_=[('size',W.DWORD),('faults',W.DWORD)]+[(x,C.c_size_t) for x in ('peak','working','pp','p','np','n','pf','pfpeak','private')]
def snapshot():
    m=Mem();m.size=C.sizeof(m)
    hs=W.DWORD()
    if not P.GetProcessMemoryInfo(hp,C.byref(m),m.size):raise RuntimeError('memory unavailable')
    K.GetProcessHandleCount(hp,C.byref(hs))
    times=[C.c_uint64() for _ in range(4)]
    if not K.GetProcessTimes(hp,*(C.byref(x) for x in times)):raise RuntimeError('runner app no longer alive')
    return (clock(),(times[2].value+times[3].value)*1e-7,round(m.working/2**20,1),round(m.private/2**20,1),hs.value,U.GetGuiResources(hp,0),U.GetGuiResources(hp,1))
def sample(name,seconds):
    a=snapshot();time.sleep(seconds);b=snapshot()
    log(f'{name}: CPU {100*(b[1]-a[1])/(b[0]-a[0])/os.cpu_count():.2f}% of {os.cpu_count()} vCPU, working/private MiB, handles, GDI, USER {b[2:]}')
    return b

def inspect_shell(label):
    top=window('DeskPad_TopMenuBar_v4')
    dock=window('DeskPad_LiquidGlass_Dock_v3')
    def info(h):
        if not h or owner(h)!=procid: return ('not found',False)
        return (rect(h),visible(h))
    log(f'{label} (x,y,w,h; visible): top={info(top)} dock={info(dock)} overlay={info(overlay)}')
def local_animation_probe(h):
    # Per-window only. Sample an interior patch of our artificial launcher.
    # Some DComp/VM combinations do not expose pixels to GDI. Report as inconclusive.
    import zlib
    if not visible(h) or owner(h)!=procid:return
    G=C.windll.gdi32
    U.GetDC.restype=G.CreateCompatibleDC.restype=G.CreateCompatibleBitmap.restype=G.SelectObject.restype=W.HANDLE
    dc=W.HANDLE(U.GetDC(W.HWND(h)))
    if not dc: return
    dst=W.HANDLE(G.CreateCompatibleDC(dc)); w=320; ht=144
    bmp=W.HANDLE(G.CreateCompatibleBitmap(dc,w,ht))
    prior=W.HANDLE(G.SelectObject(dst,bmp))
    buf=C.create_string_buffer(w*ht*4)
    def probe():
        if not visible(h) or owner(h)!=procid:return None
        if not G.BitBlt(dst,0,0,w,ht,dc,170,182,0x00CC0020):return None
        n=G.GetBitmapBits(bmp,len(buf),buf)
        if n<1:return None
        return zlib.crc32(buf.raw[:n])
    try:
        for k in (0x22,0x21,0x22,0x21):
            time.sleep(.35)
            pre=[probe() for _ in range(3)]
            rows=[]; t=clock()
            key(k)
            while clock()-t<1.15:
                crc=probe()
                rows.append((round((clock()-t)*1000),crc))
                time.sleep(.015)
            delta=[tm for (tm,cur),prev in zip(rows,[pre[-1]]+[c for _,c in rows]) if cur!=prev]
            if None in pre or any(c is None for _,c in rows) or len(set(pre))!=1 or not delta:
                log('DComp patch unavailable or unstable, no inference about presentation')
            else:
                log(f'Patch approx: samples={len(rows)}, changes={len(delta)}, first/last observed change ms={delta[0]}/{delta[-1]}, final differs={rows[-1][1]!=pre[-1]}')
    finally:
        G.SelectObject(dst,prior); G.DeleteObject(bmp); G.DeleteDC(dst); U.ReleaseDC(W.HWND(h),dc)

work=Path(os.environ['GITHUB_WORKSPACE'])
data=Path(os.environ['LOCALAPPDATA'])/'DeskPad'
dest=work/'OfficialQA'
ipc='DeskPad_IPC_Window_v1'
if data.exists() or dest.exists() or window(ipc): raise RuntimeError('expected a clean, disposable runner')
installer=Path(os.environ['RUNNER_TEMP'])/'release410.exe'
url='https://github.com/LukeNcCode/DeskPad/releases/download/v4.10.0/DeskPad-Setup-4.10.0.exe'
with urllib.request.urlopen(url,timeout=80) as res: installer.write_bytes(res.read())
if hashlib.sha256(installer.read_bytes()).hexdigest()!='7c00ec5489c3ed153f78fea3c7ed8abb532f81c627b835e8b9785a48a6cfe7b4': raise RuntimeError('release mismatch')
data.mkdir()
cfg=dict(hide_native_taskbar=False,win_key_launchpad=False,clipboard_enabled=False,auto_update_enabled=False,spotlight_hotkey_enabled=False,top_bar_enabled=True,top_bar_show_perf_monitor=True,auto_hide=False,enabled=True)
(data/'dock_config.json').write_text(json.dumps(cfg),encoding='utf-8')
desktop=C.create_unicode_buffer(1024)
if C.windll.shell32.SHGetFolderPathW(None,16,None,0,desktop)!=0: raise RuntimeError('desktop unavailable')
desk=Path(desktop.value)
for i in range(176):
    icon=Path(os.environ['SystemRoot'])/'System32'/'shell32.dll'
    (desk/f'FlowQA{i:03d}.url').write_text(f'[InternetShortcut]\nURL=https://example.invalid/{i}\nIconFile={icon}\nIconIndex={i%40}\n',encoding='utf-8')
sp.run([str(installer),'/SP-','/VERYSILENT','/SUPPRESSMSGBOXES','/NORESTART','/NOICONS','/MERGETASKS=!contextmenu,!autostart',f'/DIR={dest}'],timeout=90,check=True)
exe=dest/'deskpad.exe'
def runapp(arg):
    return sp.run([str(exe),arg],cwd=dest,check=True,timeout=20,creationflags=sp.CREATE_NO_WINDOW)
host=wait(lambda:window(ipc),25)
procid=owner(host)
hp=W.HANDLE(K.OpenProcess(0x0410,False,procid))
if not hp: raise RuntimeError('app counters unavailable')
try:
    overlay=wait(lambda:window('DeskPad_Launchpad_Overlay_v1'))
    log('Official 4.10.0 file '+hashlib.sha256(exe.read_bytes()).hexdigest()[:16]+', synthetic desktop=176, display='+str((U.GetSystemMetrics(0),U.GetSystemMetrics(1)))+' dpi='+str(U.GetDpiForWindow(W.HWND(overlay))))
    time.sleep(4)
    if visible(overlay):key(27);wait(lambda:not visible(overlay))
    inspect_shell('Settled before')
    sample('Hidden baseline',6)
    sample('Idle control before stress',25)
    shows=[];hides=[];events=[];ping=[];opens=[]
    for i in range(60):
        start=clock()
        runapp('--show')
        wait(lambda:visible(overlay))
        shows.append(1000*(clock()-start))
        time.sleep(.48)
        if i in (0,29,59):inspect_shell('Open '+str(i+1))
        if i==0:
            sample('Visible idle',3)
            try:local_animation_probe(overlay)
            except Exception as err:log('Patch unavailable: '+type(err).__name__)
        a=snapshot()
        sequence=[0x22]*4+[0x21]*4
        if i%2:chars('FlowQA')
        for k in sequence:
            events.append(key(k))
            time.sleep(.095 if i%3 else .32)
            ping.append(send(overlay,0,0))
        if i%2:key(27)
        time.sleep(.38)
        b=snapshot()
        opens.append(round(100*(b[1]-a[1])/(b[0]-a[0])/os.cpu_count(),2))
        start=clock();key(27)
        wait(lambda:not visible(overlay))
        hides.append(1000*(clock()-start))
        time.sleep(.6)
        if i in (0,2,5,8,11,17,23,29,35,41,47,53,59):sample('After close '+str(i+1),2)
    log('Open via CLI until WS_VISIBLE (ms, includes launcher): '+str(stats(shows)))
    log('Esc to hidden (ms): '+str(stats(hides)))
    log('Direct PageUp/Down app handler (ms, excludes animation): '+str(stats(events)))
    log('Mid-transition UI thread WM_NULL round trip (ms): '+str(stats(ping)))
    log('CPU across page sequences, normalized %: '+str(stats(opens)))
    inspect_shell('Settled after')
    sample('Post-run idle',15)
    sample('Extended idle',45)
    inspect_shell('After cooldown')
    logfile=(data/'Logs'/'deskpad.log').read_text(encoding='utf-8',errors='replace')
    if 'v4.10.0 starting' not in logfile:raise RuntimeError('wrong version')
    crash=data/'Logs'/'crash.log'
    log('Crash bytes='+str(crash.stat().st_size if crash.exists() else 0)+', ERROR count='+str(logfile.count('[ERROR'))+', still alive='+str(visible(overlay)==False and owner(host)==procid))
finally:
    if window(ipc)==host and owner(host)==procid:runapp('--quit')
    K.CloseHandle(hp)
