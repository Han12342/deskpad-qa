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

class AppBar(C.Structure):
    _fields_=[('size',W.DWORD),('hwnd',W.HWND),('msg',W.UINT),('edge',W.UINT),('rect',W.RECT),('lparam',C.c_ssize_t)]
def taskbar(label):
    tb=window('Shell_TrayWnd')
    area=W.RECT()
    U.SystemParametersInfoW(0x0030,0,C.byref(area),0)
    ab=AppBar();ab.size=C.sizeof(ab)
    auto=bool(C.windll.shell32.SHAppBarMessage(4,C.byref(ab))&1)
    info=(visible(tb),auto,rect(tb),(area.left,area.top,area.right,area.bottom))
    log(f'Native taskbar {label} (visible, autohide, rect, work area): {info}')
    return info
before=taskbar('before install')
cfg=dict(hide_native_taskbar=True,win_key_launchpad=False,clipboard_enabled=False,auto_update_enabled=False,spotlight_hotkey_enabled=False,top_bar_enabled=True,top_bar_show_perf_monitor=True,auto_hide=False,enabled=True)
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
    taskbar('running')

    def group(label,kind,cycles=16):
        a=snapshot()
        marks=[];opening=[];input_times=[];pings=[];closing=[]
        for i in range(cycles):
            if visible(overlay): raise RuntimeError('not closed before next sequence')
            start=clock()
            if kind=='CLI':runapp('--show')
            else:send(host,0x8002,0)
            wait(lambda:visible(overlay),4,.01)
            opening.append(1000*(clock()-start))
            time.sleep(.40)
            if label=='warmup' and i==0: inspect_shell('During launch');taskbar('during launch')
            if kind=='scroll':
                for code in (0x22,0x22,0x22,0x21,0x21,0x21):
                    input_times.append(key(code));time.sleep(.095);pings.append(send(overlay,0,0))
            if kind=='type':
                input_times.extend(chars('FlowQA'))
                time.sleep(.27)
                pings.append(send(overlay,0,0))
                key(27)
            if kind=='system':
                input_times.extend(chars('a'))
                time.sleep(.12);key(0x23);time.sleep(.08);pings.append(send(overlay,0,0));key(27)
            time.sleep(.15)
            start=clock();key(27)
            wait(lambda:not visible(overlay),4,.01)
            closing.append(1000*(clock()-start));time.sleep(.39)
            if i%4==3:marks.append(snapshot()[4])
        time.sleep(2)
        b=snapshot()
        pct=100*(b[1]-a[1])/(b[0]-a[0])/os.cpu_count()
        log(f'Phase {label} mode={kind} iterations={cycles} time_s={b[0]-a[0]:.1f} CPU={pct:.2f}% handles={a[4]} -> {marks} -> {b[4]} delta={b[4]-a[4]} private_MiB={a[3]}->{b[3]} GDI_USER={b[5:]}')
        log(f'Latency {label} ms opening={stats(opening)} hiding={stats(closing)}')
        if input_times: log(f'Event {label} ms handler={stats(input_times)} ping={stats(pings)}')
    sample('Hidden baseline',6)
    group('warmup','IPC',4)
    sample('Idle A',25)
    group('No input A','IPC')
    group('No input external','CLI')
    group('Page transitions','scroll')
    group('Exact typing','type')
    group('Catalog End','system')
    group('No input B','IPC')
    sample('Idle B',25)
    inspect_shell('After workload')
    taskbar('after workload')
    # Open a search window on the disposable runner. Never activate a result.
    popup=window('DeskPad_Spotlight_Bar_v1')
    if not visible(popup):
        send(host,0x8008,0)
        time.sleep(.8)
        popup=window('DeskPad_Spotlight_Bar_v1')
        if visible(popup) and owner(popup)==procid:
            empty=rect(popup)
            for ch in 'FlowQA':send(popup,0x102,ord(ch),1)
            time.sleep(.7)
            results=rect(popup)
            log(f'Spotlight VM empty={empty} results={results} visible={visible(popup)}')
            if visible(popup):send(host,0x8008,0)
            time.sleep(.45)
            log(f'Spotlight after close visible={visible(popup)}')
        else:log('Spotlight not visible; no data for IPC window')
    inspect_shell('After Spotlight')
    sample('End sample',6)
    logfile=(data/'Logs'/'deskpad.log').read_text(encoding='utf-8',errors='replace')
    if 'v4.10.0 starting' not in logfile:raise RuntimeError('wrong version')
    crash=data/'Logs'/'crash.log'
    log('Crash bytes='+str(crash.stat().st_size if crash.exists() else 0)+', ERROR count='+str(logfile.count('[ERROR'))+', still alive='+str(visible(overlay)==False and owner(host)==procid))
finally:
    if window(ipc)==host and owner(host)==procid:runapp('--quit')
    K.CloseHandle(hp)

wait(lambda:window(ipc)!=host,12)
for i in (1,3,8):
    time.sleep(i)
    after=taskbar('after quit +'+str(i)+'s wait')
log(f'Native taskbar visibility and auto-hide match={before[:2]==after[:2]} workarea_match={before[3]==after[3]}')
