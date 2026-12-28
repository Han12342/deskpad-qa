"""Compile private in-module test cases, use live Windows rendering objects and synthetic input only."""
import os,sys,subprocess as sp,tempfile,glob
from pathlib import Path
sys.stdout.reconfigure(encoding="utf-8",errors="backslashreplace")
sys.stderr.reconfigure(encoding="utf-8",errors="backslashreplace")
if (sys.platform!='win32' or os.getenv('RUNNER_ENVIRONMENT')!='github-hosted' or os.getenv('GITHUB_REPOSITORY')!='Han12342/deskpad-qa'):
    raise SystemExit('Use only on a clean GitHub-hosted Windows QA runner')
pin='c909a6d22ecc245cacac0ba032aa12b116bd2704'
wd=Path(os.environ['RUNNER_TEMP'])/'deskpad-layout'
wd.mkdir()
os.chdir(wd)
run=lambda *a:sp.run(a,check=True)
run('git','init','-q','.')
run('git','fetch','-q','--depth','1','https://github.com/LukeNcCode/DeskPad.git',pin)
run('git','checkout','-q','--detach','FETCH_HEAD')
if sp.check_output(['git','rev-parse','HEAD']).decode().strip()!=pin:raise RuntimeError('commit mismatch')
vs=Path(os.environ['ProgramFiles(x86)'])/'Microsoft Visual Studio/Installer/vswhere.exe'
lib=sp.check_output([vs,'-latest','-products','*','-find',r'VC\Tools\MSVC\*\bin\Hostx64\x64\lib.exe'],text=True).splitlines()[0]
(wd/'system.def').write_text('LIBRARY USER32.dll\nEXPORTS\n  SetWindowCompositionAttribute\n')
run(lib,'/nologo','/machine:x64','/def:system.def','/out:system.lib')
os.environ.update(RUSTFLAGS='-C link-arg='+str(wd/'system.lib'),CARGO_PROFILE_TEST_DEBUG='0',CARGO_PROFILE_TEST_OPT_LEVEL='2',CARGO_INCREMENTAL='0',CARGO_TERM_COLOR='never')
def append(mod,body):
    with (Path('crates/deskpad/src')/(mod+'.rs')).open('a',encoding='utf-8') as f:f.write('\n'+body+'\n')
append('main',r'''
#[cfg(test)]
pub(crate) fn qa_app(name: &str) -> crate::shortcuts::AppShortcut {
    use crate::app_catalog::{AffinityRank,AppCategory};
    use crate::shortcuts::{AppShortcut, IconSource, LaunchTarget};
    let path = std::env::temp_dir().join(format!("{name}.qa"));
    AppShortcut { id:name.to_string(),name:name.to_string(),target:LaunchTarget::File(path.clone()),
        icon_source:IconSource::ShortcutFile(path),in_main_grid:true,
        affinity:AffinityRank { category:AppCategory::Other,sub_rank:0 },
        search:crate::search::SearchIndex::build_with_aliases(name,&[]) }
}

#[cfg(test)]
pub(crate) fn sample_tray(i:u32)->crate::tray_proxy::TrayIconItem{
    use crate::tray_proxy::{TrayIconItem,TrayIconId};
    TrayIconItem{id:TrayIconId{hwnd_raw:0,uid:i},pin_key:format!("QA{i}"),target_hwnd:Default::default(),
        uid:i,callback_msg:0,version:4,guid:None,tooltip:format!("Item {i}"),proc_name:"dummy".into(),
        exe_path:None,hidden:false,pixels:None,last_valid_pixels:None,blink_dimmed:false,icon_version:1,order_seq:i as u64}
}
#[cfg(test)]
pub(crate) fn profile_qa()->crate::dock_config::DockConfig{
    use crate::dock_config::{DockConfig,HotkeySpec};
    DockConfig{enabled:false,hide_native_taskbar:false,win_key_launchpad:false,top_bar_enabled:false,
       spotlight_hotkey_enabled:false,clipboard_enabled:false,auto_update_enabled:false,
       screenshot_hotkey:HotkeySpec::disabled(),clipboard_hotkey:HotkeySpec::disabled(),..DockConfig::default()}
}
''')

append('top_bar',r'''
#[cfg(test)]
mod flow410 {
use super::*;
#[test] fn top_collisions(){
    let _sta=crate::win32_util::ComGuard::init_sta();
    let gpu=SharedGpuContext::new().unwrap();
    let area=RECT{left:0,top:0,right:1920,bottom:1080};
    let bar=TopMenuBar::create(&gpu,HWND::default(),area,96.,false,false,true,false).unwrap();
    let mut b=bar.inner.borrow_mut();
    b.status.date_str="12月28日 周一".into();
    b.status.time_str="20:08".into();
    b.status.has_battery=true;b.status.battery_percent=100;
    b.brightness_available=true;
    for &(width,dpi,n,long,extras) in &[(2560,144,2,false,false),(1920,144,6,true,true),(1366,120,6,true,true),(1280,144,6,true,false),(1920,240,6,true,false),(1280,192,2,true,false),(1366,192,6,true,true),(1280,192,6,true,true)]{
        b.renderer.width_px=width;b.renderer.dpi=dpi as f32;b.renderer.height_px=(30*dpi/96) as u32;
        b.dpi=dpi as f32;b.mon_rect.right=width as i32;
        b.active_app_label=if long {"Microsoft Visual Studio Professional".into()}else{"Desktop".into()};
        b.pinned_tray_icons=(0..n).map(crate::sample_tray).collect();
        b.keep_awake=extras;b.do_not_disturb=extras;
        let l=b.compute_layout();
        println!("QA top {width}px/{dpi}dpi pins={n} long={long} flags={extras} app_end={:.1} tray_start={:.1} gap={:.1} perf={} overlap={}",l.app_name.right,l.tray_btn.left,l.tray_btn.left-l.app_name.right,l.perf_btn.is_some(),l.tray_btn.left<l.app_name.right);
        if width==2560 {assert!(l.tray_btn.left>l.app_name.right);}
        b.active_app_label="Visual Studio Code".into();
        let l=b.compute_layout();
        println!("QA top_vscode {width}px/{dpi}dpi pins={n} flags={extras} gap={:.1} overlap={}",l.tray_btn.left-l.app_name.right,l.tray_btn.left<l.app_name.right);
    }
}
}
''')
append('dock',r'''
#[cfg(test)]
mod flow410 {
use super::*;
#[test] fn dock_overflow(){
    let _sta=crate::win32_util::ComGuard::init_sta();
    let gpu=SharedGpuContext::new().unwrap();
    let dock=LiquidGlassDock::create_with_config(HWND::default(),&gpu,crate::profile_qa(),false).unwrap();
    let mut d=dock.inner.borrow_mut();
    d.config.pinned.clear();d.config.show_dock_finder=true;d.config.show_dock_trash=true;
    d.config.show_launchpad_divider=true;d.config.show_trash_divider=true;
    d.status.has_battery=true;
    d.pinned_tray_icons=(0..2).map(crate::sample_tray).collect();
    d.config.enabled=true;
    for &(width,dpi,top,n,size) in &[(2560,144,true,12,32.),(2560,144,true,44,40.),(2560,144,true,60,32.),(1920,144,true,34,40.),(1920,144,true,42,40.),(1366,120,true,30,40.),(1366,120,false,24,40.),(1280,144,false,18,40.),(1280,192,true,18,32.),(1280,192,false,16,32.)]{
        d.config.top_bar_enabled=top;d.dpi=dpi as f32;d.config.dock_icon_size_dip=size;
        d.mon_rect=RECT{left:0,top:0,right:width,bottom:1080};
        d.apps=(0..n).map(|i|DockAppEntry{key:format!("id{i}"),name:format!("App{i}"),pinned:false,is_folder:false,is_separator:false,launch_path:None,target_exe:None,aumid:None,windows:vec![],is_foreground:false,hover:Spring1D::new(0.),bounce_t:0.,bounce_launch:false}).collect();
        let w=((d.desired_pill_width_dip()+48.)*d.dpi/96.).round() as u32;
        let h=(d.canvas_height_dip()*d.dpi/96.).round() as u32;
        d.renderer.width_px=w;d.renderer.height_px=h;d.renderer.dpi=dpi as f32;
        let l=d.compute_layout(0.);
        let slot=l.apps[0].right-l.apps[0].left;
        let edge=if d.shows_inline_status(){l.desktop_btn.right}else{l.trash.unwrap().right};
        let cw=d.renderer.width_dip();
        println!("QA dock {width}px/{dpi}dpi top={} apps={n} icon={size} slot={slot:.1} canvas={cw:.1} last_app={:.1} trash={:.1} end={edge:.1} clipped={} overlap={}",d.is_top_bar_active(),l.apps.last().unwrap().right,l.trash.unwrap().right,edge>cw+0.1,slot<size-0.1);
        if n==12 {assert!(edge<=cw+0.1 && slot>=size-0.1)}
    }
    d.config.enabled=false;
}
}
''')
append('status_flyout',r'''
#[cfg(test)]
mod flow410 {
use super::*;
#[test] fn tray_access(){
    let _sta=crate::win32_util::ComGuard::init_sta();
    let gpu=SharedGpuContext::new().unwrap();
    let bar=StatusFlyout::create(&gpu,HWND::default(),96.,Default::default()).unwrap();
    let mut b=bar.inner.borrow_mut();
    b.kind=FlyoutKind::Tray;
    for n in [12,13,25,26,36]{
        b.set_tray_snapshot((0..n).map(crate::sample_tray).collect(),vec![]);
        let (w,h)=b.compute_panel_size_dip();
        b.panel_w_dip=w;b.panel_h_dip=h;
        let count=|b:&StatusFlyoutInner|{
            let p=b.panel_rect_dip();
            (0..b.tray_icons.len()).filter(|&i|{
                let r=b.tray_cell_rect(p,i);
                let x=(r.left+r.right)*0.5;let y=(r.top+r.bottom)*0.5;
                x<w && y<h && b.hit_test(x,y)==Some(FlyoutHit::TrayIcon(i))
            }).count()
        };
        let before=count(&b);b.on_mouse_wheel(-120);
        let after=count(&b);
        println!("QA tray n={n} panel={w}x{h} clickable={before} after_wheel={after} inaccessible={}",n as usize-after);
        if n<=25{assert_eq!(after,n as usize)}
    }
    for i in 0..7{b.toggle_tray_pin_at(i)}
    println!("QA tray pin count in UI={} includes_seventh={}",b.tray_pinned_keys.len(),b.tray_pinned_keys.contains(&"QA6".to_string()));
}

#[test] fn list_limits(){
    let _sta=crate::win32_util::ComGuard::init_sta();
    let gpu=SharedGpuContext::new().unwrap();
    let bar=StatusFlyout::create(&gpu,HWND::default(),96.,Default::default()).unwrap();
    let mut b=bar.inner.borrow_mut();
    for n in [5usize,6,7,10]{
        b.kind=FlyoutKind::Volume;
        *b.pending_audio_devices.lock().unwrap()=Some((0..n).map(|i|AudioDeviceInfo{id:i.to_string(),name:format!("Monitor {i}"),is_default:i+1==n}).collect());
        *b.pending_power_plans.lock().unwrap()=Some((0..n).map(|i|PowerPlanInfo{guid:windows::core::GUID::from_u128(i as u128+1),name:format!("Mode {i}"),active:i+1==n}).collect());
        b.consume_async_data();
        for audio in [true,false]{
            b.kind=if audio {FlyoutKind::Volume}else{FlyoutKind::Battery};
            let (w,h)=b.compute_panel_size_dip();b.panel_w_dip=w;b.panel_h_dip=h;
            let p=b.panel_rect_dip();
            let reachable:Vec<_>=(0..n).filter(|&i|{
                let expected=if audio{FlyoutHit::AudioDevice(i)}else{FlyoutHit::PowerPlan(i)};
                b.hit_test(p.left+64.,p.top+142.+i as f32*36.)==Some(expected)
            }).collect();
            let active=if audio {b.audio_devices.iter().position(|d|d.is_default)}else{b.power_plans.iter().position(|d|d.active)}.unwrap();
            println!("QA flyout {} received={n} active1={} reachable={} active_reachable={}",if audio{"audio"}else{"battery"},active+1,reachable.len(),reachable.contains(&active));
            if n==5{assert_eq!(reachable.len(),n);}
        }
        b.kind=FlyoutKind::Settings;b.settings_tab=SettingsTab::System;
        b.settings_cfg.game_fullscreen_blacklist=(0..n).map(|i|format!("demo{i}.exe")).collect();
        let(w,h)=b.compute_panel_size_dip();b.panel_w_dip=w;b.panel_h_dip=h;
        let max=b.settings_max_scroll();b.settings_scroll_y=max;
        let chips=b.settings_game_chip_rects(b.panel_rect_dip());
        println!("QA games stored={n} chips={} max_scroll={max} last_can_remove={} still_blacklisted={}",chips.len(),chips.iter().any(|v|v.1==n-1),b.settings_cfg.is_game_blacklisted(&format!("demo{}.exe",n-1)));
    }
}

}
''')
append('launchpad',r'''
#[cfg(test)]
mod flow410{
use super::*;
#[test] fn grid_and_menu(){
    let _sta=crate::win32_util::ComGuard::init_sta();
    let app=LaunchpadApp::create_for_test(crate::profile_qa(),true).unwrap();
    let mut a=app.inner.borrow_mut();
    assert!(a.dock.is_some());
    a.items=(0..120).map(|i|crate::qa_app(&format!("Example full name number {i}"))).collect();
    a.main_grid_count=a.items.len();
    a.rebuild_filter();
    for (w,h,dpi) in [(2560,1600,144),(1920,1080,120),(1920,1080,144),(1366,768,120),(1280,720,120),(1920,1080,192),(1280,720,144),(1366,768,144),(1280,720,192)]{
        a.renderer.width_px=w;a.renderer.height_px=h;a.renderer.dpi=dpi as f32;
        let g=a.compute_layout();
        let (x,y)=a.slot_center(&g,0,0.);
        let icon_top=y-14.-g.icon_size*0.5;
        let label_top=y-14.+g.icon_size*0.5+8.;
        let click_label=a.hit_test_item(x,label_top+25.).map(|s|s.0);
        let click_icon=a.hit_test_item(x,icon_top+4.).map(|s|s.0);
        let gap=g.cell_h-g.icon_size-42.;
        let click_middle=a.hit_test_item(x,y-14.).map(|s|s.0);
        assert_eq!(click_middle,Some(0));
        a.open_settings_menu(g.btn_settings.right-266.,g.btn_settings.bottom+8.);
        let menu=a.menu.as_ref().unwrap();
        let end=menu.y+12.+menu.entries.iter().map(|e|if e.separator_before{43.0f32}else{34.}).sum::<f32>();
        let view_h=a.renderer.height_dip();
        println!("QA grid {w}x{h}/{dpi}dpi rows={} cell_h={:.1} icon={} gap={gap:.1} click_top={click_icon:?} click_2nd_label={click_label:?} menu_bottom={end:.1} view_h={view_h:.1} menu_clipped={}",g.rows,g.cell_h,g.icon_size,end>view_h);
        a.menu=None;
    }
}
#[test] fn closing_during_loading(){
    let _sta=crate::win32_util::ComGuard::init_sta();
    let app=LaunchpadApp::create_for_test(crate::profile_qa(),true).unwrap();
    let mut a=app.inner.borrow_mut();
    a.main_grid_count=0;
    for wave in 0..3{
        for i in 0..24{
            let id=format!("delayed-{wave}-{i}");
            let mut it=crate::qa_app(&id);it.in_main_grid=false;a.items.push(it);
            a.search_only_icon_ids.insert(id.clone());
            a.loading_search_icon_ids.insert(id.clone());
            a.icon_cache.insert(id.clone(),icon_loader::make_fallback_icon(64));
            a.pending_search_icons.lock().unwrap().push((id,Some(icon_loader::make_fallback_icon(64))));
        }
        a.state=VisibilityState::Hidden;
        a.evict_search_only_icons();
        let after_evict=a.icon_cache.len();
        a.consume_async_search_icons();
        let after_ready=a.icon_cache.len();
        a.evict_search_only_icons();
        let on_gpu=a.items.iter().filter(|i|a.renderer.get_icon(&i.id).is_some()).count();
        println!("QA icons after close wave={} evicted={} after_late={} after_next_evict={} gpu={} tracked={}",wave+1,after_evict,after_ready,a.icon_cache.len(),on_gpu,a.search_only_icon_ids.len());
    }
}
#[test] fn user_typing_and_animation(){
    let _sta=crate::win32_util::ComGuard::init_sta();
    let app=LaunchpadApp::create_for_test(crate::profile_qa(),true).unwrap();
    let mut a=app.inner.borrow_mut();
    let l=a.compute_layout();
    let q="asample-qa-long-query-for-deskpad-search-2026-end-98765";
    let avail=l.search_rect.right-l.search_rect.left-72.;
    let lay=a.renderer.create_layout(q,&a.renderer.fmt_search,avail,40.).unwrap();
    let full=a.renderer.create_layout(q,&a.renderer.fmt_search,2000.,40.).unwrap();
    unsafe{
        let mut m=windows::Win32::Graphics::DirectWrite::DWRITE_TEXT_METRICS::default();
        let mut n=windows::Win32::Graphics::DirectWrite::DWRITE_TEXT_METRICS::default();
        lay.GetMetrics(&mut m).unwrap();full.GetMetrics(&mut n).unwrap();
        println!("QA query chars={} avail={avail:.1} trimmed_width={:.1} natural_width={:.1}",q.len(),m.widthIncludingTrailingWhitespace,n.widthIncludingTrailingWhitespace);
    }
    for n in [35usize,200,1000,3000]{
        a.items=(0..n).map(|i|crate::qa_app(&format!("Example {i:04}"))).collect();
        a.main_grid_count=n;
        a.query.clear();a.visuals.clear();a.rebuild_filter();a.snap_visual_slots();
        a.state=VisibilityState::Open;a.current_page=1;
        let mut elapsed=Vec::new();
        let mut crossed=0;let mut settled=0;
        for frame in 1..=100{
            a.last_frame=Instant::now()-Duration::from_secs_f32(1./60.);
            let t=Instant::now();
            a.tick_animation();
            elapsed.push(t.elapsed().as_micros());
            let id=&a.items[l.per_page].id;
            let x=a.visuals[id].x.pos;
            let dest=a.slot_center(&l,l.per_page,1.).0;
            if (x-dest).abs()<a.renderer.width_dip()*0.5 && crossed==0{crossed=frame}
            if (x-dest).abs()<1. && settled==0{settled=frame}
        }
        a.state=VisibilityState::Hidden;
        elapsed.sort_unstable();
        println!("QA springs entries={n} visible={} half_frame={crossed} within_1dip_frame={settled} tick_us_p50={} p95={} max={} (optimized test, excludes draw)",l.per_page,elapsed[49],elapsed[94],elapsed[99]);
    }
}

#[test] fn jump_and_reflow(){
    let _sta=crate::win32_util::ComGuard::init_sta();
    let app=LaunchpadApp::create_for_test(crate::profile_qa(),true).unwrap();
    let mut a=app.inner.borrow_mut();
    let l=a.compute_layout(); let per=l.per_page;let n=per*6;
    a.items=(0..n).map(|i|{
        let mut t=crate::qa_app(&format!("JumpCase{i:04}"));
        t.in_main_grid=false;t
    }).collect();
    a.main_grid_count=0;
    a.query="JumpCase".into();
    let w=a.renderer.width_dip();
    for warm in [false,true]{
        a.state=VisibilityState::Hidden;
        a.rebuild_filter(); assert_eq!(a.filtered_indices.len(),n);
        if warm{for p in 0..6{a.current_page=p;a.ensure_visible_icons_loaded();}a.current_page=0;}
        a.snap_visual_slots();
        a.on_key_down(VK_END);
        assert_eq!(a.current_page,5);
        let ready=a.items.iter().filter(|it|a.renderer.get_icon(&it.id).is_some()).count();
        a.state=VisibilityState::Open;
        let mut gap=0;let mut max_blank=0;let mut all_blank=0;let mut settle=0;
        for frame in 1..=80{
            a.last_frame=Instant::now()-Duration::from_secs_f32(1./60.);
            a.tick_animation();
            let mut visible=0;let mut blank=0;
            for &idx in &a.filtered_indices {
                let id=&a.items[idx].id;let x=a.visuals[id].x.pos;
                if x>0. && x<w {
                    visible+=1;
                    if a.renderer.get_icon(id).is_none(){blank+=1;}
                }
            }
            if blank>0{gap+=1;max_blank=max_blank.max(blank);}
            if visible>0 && visible==blank{all_blank+=1;}
            let idx=a.filtered_indices[5*per];
            let x=a.visuals[&a.items[idx].id].x.pos;
            if settle==0 && (x-a.slot_center(&l,5*per,5.).0).abs()<1.{settle=frame;}
        }
        a.state=VisibilityState::Hidden;
        println!("QA jump prewarm={warm} results={n} per_page={per} bitmaps_before={ready} frames_with_missing={gap} frames_all_missing={all_blank} max_blank={max_blank} within_1dip={settle} simulation=60Hz");
        if warm{assert_eq!(gap,0)}
    }
    a.rebuild_filter();a.snap_visual_slots();
    let id=a.items[a.filtered_indices[n-1]].id.clone();
    a.query=id.clone();a.rebuild_filter();
    let initial=a.visuals[&id].x.pos;
    let mut first_draw=0;let mut first_center=0;let mut settled=0;
    a.state=VisibilityState::Open;
    for frame in 1..=80 {
        a.last_frame=Instant::now()-Duration::from_secs_f32(1./60.);
        a.tick_animation();
        let x=a.visuals[&id].x.pos;
        if x-l.cell_w<=w+40. && first_draw==0{first_draw=frame;}
        if x<=w && first_center==0{first_center=frame;}
        if (x-a.slot_center(&l,0,0.).0).abs()<1. && settled==0{settled=frame;}
    }
    println!("QA single remaining={} viewport={w:.0} start_x={initial:.1} first_unculled_frame={first_draw} first_center={first_center} within_1dip={settled} simulation=60Hz",a.filtered_indices.len());
    a.state=VisibilityState::Hidden;
    a.evict_search_only_icons();
    let empty=a.icon_cache.len();
    let start=Instant::now();
    while start.elapsed()<Duration::from_secs(6) && a.pending_search_icons.lock().unwrap().len()<n{
        std::thread::sleep(Duration::from_millis(10));
    }
    let pending=a.pending_search_icons.lock().unwrap().len();
    a.consume_async_search_icons();a.evict_search_only_icons();
    let gpu=a.items.iter().filter(|it|a.renderer.get_icon(&it.id).is_some()).count();
    println!("QA real_worker after_hidden_evict={empty} delayed_queue={pending} retained_cpu={} retained_gpu={gpu} tracked={} limit=6s",a.icon_cache.len(),a.search_only_icon_ids.len());
}
#[test] fn wheel_keyboard_and_live_refresh(){
    let _sta=crate::win32_util::ComGuard::init_sta();
    let app=LaunchpadApp::create_for_test(crate::profile_qa(),true).unwrap();
    let mut a=app.inner.borrow_mut();
    let l=a.compute_layout();let per=l.per_page;
    a.items=(0..per*8).map(|i|crate::qa_app(&format!("List {i:04}"))).collect();
    a.main_grid_count=a.items.len();
    for (times,delta,h) in [(1,-120,false),(4,-30,false),(1,-240,false),(2,-120,false),(1,120,true),(4,30,true)]{
        a.rebuild_filter();assert_eq!(a.current_page,0);
        for _ in 0..times {a.on_mouse_wheel(delta,h);}
        println!("QA wheel horizontal={h} count={times} delta={delta} initial=1 final={}",a.current_page+1);
    }
    for n in [176usize,1000,1440,2000]{
        a.filtered_indices=(0..n).collect();
        let pages=a.total_pages(&l);
        let viewport=a.renderer.width_dip();
        let reachable:std::collections::HashSet<_>=(0..viewport as i32).filter_map(|x|a.hit_test_page_dot(x as f32,l.dots_y,&l)).collect();
        println!("QA pagination {n} results width={viewport:.1} pages={pages} accessible_dots={} first={} last={}",reachable.len(),reachable.contains(&0),reachable.contains(&(pages-1)));
    }
    a.rebuild_filter();
    let chars="甲𠮷乙🚀";
    for code in chars.encode_utf16(){a.on_char(code as u32);}
    println!("QA launchpad WM_CHAR typed={chars} received={} chars={}",a.query,a.query.chars().count());
    a.query.clear();
    let v=crate::app_vault::vault_user_dir();
    let p=crate::app_vault::vault_public_dir();
    assert!(v.to_string_lossy().contains("mock-profile"));
    std::fs::create_dir_all(&v).unwrap();std::fs::create_dir_all(&p).unwrap();
    let add=|path:&std::path::Path,name:&str,url:&str| std::fs::write(path.join(format!("{name}.url")),format!("[InternetShortcut]\r\nURL=https://example.invalid/{url}\r\n")).unwrap();
    let n=per*3;
    for i in 0..n{add(&v,&format!("RldTest{i:04}"),&i.to_string());}
    add(&v,"TwoDifferentSites","site-a");
    add(&p,"TwoDifferentSites","site-b");
    a.reload_shortcuts();
    let collisions=||crate::shortcuts::scan_desktop_shortcuts().into_iter().filter(|it|it.id=="twodifferentsites.url").count();
    println!("QA catalog distinct_addresses=2 identically_named_files=2 discovered={}",collisions());
    a.query="RldTest".into();a.rebuild_filter();
    assert_eq!(a.filtered_indices.len(),n);
    a.on_key_down(VK_END);
    let before=(a.current_page+1,a.selected_idx,a.filtered_indices.len());
    let sel=|a:&LaunchpadAppInner|a.selected_idx.map(|i|a.items[a.filtered_indices[i]].id.clone());
    let old=sel(&a);
    add(&v,"OtherUnrelatedSite","unrelated");
    a.reload_shortcuts();
    let after=(a.current_page+1,a.selected_idx,a.filtered_indices.len());
    println!("QA refresh query={} (page,selected0,total) before={before:?} after={after:?} same_selected={} original_still_present={}",a.query,sel(&a)==old,a.filtered_indices.iter().any(|&i|Some(&a.items[i].id)==old.as_ref()));
}


#[test] fn windows_paging_frames(){
    use windows::Win32::UI::WindowsAndMessaging::{PeekMessageW,DispatchMessageW,MSG,PM_REMOVE,MsgWaitForMultipleObjectsEx,QS_ALLINPUT,MWMO_INPUTAVAILABLE};
    let _sta=crate::win32_util::ComGuard::init_sta();
    let mut app=LaunchpadApp::create_for_test(crate::profile_qa(),true).unwrap();
    unsafe{let _=KillTimer(app.ipc_hwnd,STARTUP_WARMUP_TIMER_ID);}
    let pump=|hwnd:HWND|{
        let mut msg=MSG::default();
        unsafe{
            if PeekMessageW(&mut msg,hwnd,0,0,PM_REMOVE).as_bool(){
                let _=DispatchMessageW(&msg);
            }else{
                let _=MsgWaitForMultipleObjectsEx(None,4,QS_ALLINPUT,MWMO_INPUTAVAILABLE);
            }
        }
    };
    {
        let mut a=app.inner.borrow_mut();a.dirty_shortcuts=false;
        a.items=(0..176).map(|i|crate::qa_app(&format!("Speed {i:04}"))).collect();
        a.main_grid_count=a.items.len();
        let fallback=icon_loader::make_fallback_icon(64);
        let ids:Vec<_>=a.items.iter().map(|it|it.id.clone()).collect();
        for id in &ids{let _=a.renderer.ensure_icon(id,&fallback);}
    }
    app.open();
    let t=Instant::now();
    while t.elapsed()<Duration::from_millis(630){pump(app.overlay_hwnd);}
    if app.inner.borrow().state!=VisibilityState::Open{
        println!("QA cadence overlay not retained on this runner, no frame statistics");return;
    }
    for n in [176usize,1200]{
        {
            let mut a=app.inner.borrow_mut();a.pause_anim_timer();a.visuals.clear();
            a.items=(0..n).map(|i|crate::qa_app(&format!("Speed {i:04}"))).collect();
            a.main_grid_count=n;
            let ids:Vec<_>=a.items.iter().map(|it|it.id.clone()).collect();
            let px=icon_loader::make_fallback_icon(64);
            for id in &ids{let _=a.renderer.ensure_icon(id,&px);}
            a.rebuild_filter();a.snap_visual_slots();a.render_frame();
        }
        let t=Instant::now();
        while t.elapsed()<Duration::from_millis(200){pump(app.overlay_hwnd);}
        let mut intervals:Vec<f64>=vec![];
        let mut half:Vec<f64>=vec![];
        let mut near:Vec<f64>=vec![];
        let mut handler:Vec<f64>=vec![];
        let mut lost=0;

        for pass in 0..8{
            let now=Instant::now();
            let (idx,tx,w,mut prev)={
                let mut a=app.inner.borrow_mut();
                a.on_key_down(if pass%2==0{VK_NEXT}else{VK_PRIOR});
                handler.push(now.elapsed().as_secs_f64()*1000.);
                let l=a.compute_layout();
                let pos=l.per_page*a.current_page;
                let idx=a.filtered_indices[pos];
                let dest=a.slot_center(&l,pos,a.current_page as f32).0;
                (idx,dest,a.renderer.width_dip(),a.last_render)
            };
            let mut halfway=false;let mut settled=false;
            while now.elapsed()<Duration::from_millis(1300){
                pump(app.overlay_hwnd);
                let a=app.inner.borrow();
                if a.state!=VisibilityState::Open || a.filtered_indices.len()!=n{lost+=1;break;}
                if a.last_render!=prev{
                    let dt=a.last_render.duration_since(prev).as_secs_f64()*1000.;
                    prev=a.last_render;intervals.push(dt);
                    let dist=(a.visuals[&a.items[idx].id].x.pos-tx).abs();
                    let since=prev.saturating_duration_since(now).as_secs_f64()*1000.;
                    if !halfway && dist<w*0.5{half.push(since);halfway=true;}
                    if !settled && dist<1.{near.push(since);settled=true;}
                }
                if !a.anim_timer_running && settled {break;}
            }
        }
        let fmt=|t:&mut Vec<f64>|->String{
            if t.is_empty(){return "no_data".into();}
            t.sort_by(|x,y|x.total_cmp(y));let n=t.len();
            format!("n={n},med={:.2},p95={:.2},max={:.2}",(t[n/2]+t[(n-1)/2])/2.,t[(n-1)*95/100],t[n-1])
        };
        let over33=intervals.iter().filter(|t|**t>33.34).count();
        let over50=intervals.iter().filter(|t|**t>50.).count();
        println!("QA cadence entries={n} event_ms=[{}] rendered_half_ms=[{}] rendered_within1_ms=[{}] app_render_start_gap_ms=[{}] over33={over33} over50={over50} lost={lost}",fmt(&mut handler),fmt(&mut half),fmt(&mut near),fmt(&mut intervals));
    }
    app.inner.borrow_mut().finish_close();
}

#[test] fn monitor_reflow(){
    let _sta=crate::win32_util::ComGuard::init_sta();
    for menu_open in [false,true]{
        let app=LaunchpadApp::create_for_test(crate::profile_qa(),true).unwrap();
        let report=|a:&LaunchpadAppInner,stage:&str|{
            let l=a.compute_layout();
            let start=a.current_page*l.per_page;
            let last=(start+l.per_page).min(a.filtered_indices.len());
            let shown=a.filtered_indices[start..last].iter().filter(|&&i|a.renderer.get_icon(&a.items[i].id).is_some()).count();
            let sel=a.selected_idx.unwrap_or(99999);
            let selected_visible=(start..last).contains(&sel);
            let menu=a.menu.as_ref().map(|m|(m.x.round() as i32,(m.x+m.width).round() as i32,m.x>=a.renderer.width_dip()));
            println!("QA resize menu_open={menu_open} {stage} width={:.1} per={} page1={} range1={}-{} selected1={} selected_visible={selected_visible} cached={shown} pending={} menu_left_right_off={menu:?}",a.renderer.width_dip(),l.per_page,a.current_page+1,start+1,last,sel+1,a.loading_search_icon_ids.len());
        };
        {
            let mut a=app.inner.borrow_mut();
            a.renderer.resize(2560,1600,144.).unwrap();
            a.items=(0..140).map(|i|{let mut t=crate::qa_app(&format!("SwapX{i:04}"));t.in_main_grid=false;t}).collect();
            a.main_grid_count=0;a.dirty_shortcuts=false;a.query="SwapX".into();
            a.rebuild_filter();a.snap_visual_slots();
            a.on_key_down(VK_END);
            let page=a.current_page as f32;a.page_offset.snap(page);a.snap_visual_slots();
            if menu_open{
                let l=a.compute_layout();
                a.open_settings_menu(l.btn_settings.right-266.,l.btn_settings.bottom+8.);
            }
            let t=Instant::now();
            while !a.loading_search_icon_ids.is_empty() && t.elapsed()<Duration::from_secs(5){
                a.consume_async_search_icons();std::thread::sleep(Duration::from_millis(10));
            }
            a.state=VisibilityState::Open;
            report(&a,"before");
        }
        unsafe{let _=overlay_wnd_proc(app.overlay_hwnd,WM_DISPLAYCHANGE,WPARAM(32),LPARAM(0));}
        let mut a=app.inner.borrow_mut();
        a.consume_async_search_icons();
        report(&a,"after");
        if menu_open{a.on_mouse_wheel(-120,false);report(&a,"after_wheel");a.on_key_down(VK_ESCAPE);}
        a.ensure_visible_icons_loaded();
        report(&a,"forced_prefetch_control");
        a.state=VisibilityState::Hidden;
        let t=Instant::now();
        while !a.loading_search_icon_ids.is_empty() && t.elapsed()<Duration::from_secs(4){
            a.consume_async_search_icons();std::thread::sleep(Duration::from_millis(10));
        }
    }
}
}
''')
append('spotlight',r'''
#[cfg(test)]
mod flow410{
use super::*;
#[test] fn full_results_short_display(){
    let _sta=crate::win32_util::ComGuard::init_sta();
    let gpu=SharedGpuContext::new().unwrap();
    let bar=SpotlightBar::create(&gpu,HWND::default(),false).unwrap();
    let mut b=bar.inner.borrow_mut();
    b.query="report".into();
    b.file_hits=(0..12).map(|i|FileHit{name:format!("report-{i}"),path:std::env::temp_dir().join(format!("report-{i}")),parent:"fixture".into(),is_folder:false}).collect();
    b.rebuild_entries();
    assert_eq!(b.entries.len(),8);
    let ht=b.desired_height_dip();
    for (w,h,dpi) in [(2560,1600,144),(1920,1080,144),(1366,768,120),(1280,720,120),(1920,1080,192),(1280,720,144),(1280,720,192)]{
        let scale=dpi as f32/96.;
        let top=(h as f32*0.21) as i32;
        let end=top+(ht*scale).round() as i32;
        let width=(BAR_W_DIP*scale).round() as i32;
        println!("QA spotlight {w}x{h}/{dpi}dpi rows={} expected_h={ht} top_px={top} bottom_px={end} outside_px={} width_px={width}",b.entries.len(),(end-h).max(0));

        b.win_h_dip=INPUT_H_DIP;
        b.dpi=dpi as f32;
        b.mon_rect=RECT{left:0,top:0,right:w,bottom:h};
        b.win_left_px=(w-width)/2;
        b.win_top_px=top;
        b.sync_window_height();
        let mut r=RECT::default();
        unsafe{GetWindowRect(b.hwnd,&mut r).unwrap();}
        println!("QA native_spotlight simulated={w}x{h}/{dpi}dpi actual_y={} actual_end={} bottom_overflow={} left={} right_overflow={}",r.top,r.bottom,(r.bottom-h).max(0),r.left,(r.right-w).max(0));
    }
}

#[test] fn input_units(){
    let _sta=crate::win32_util::ComGuard::init_sta();
    let gpu=SharedGpuContext::new().unwrap();
    let bar=SpotlightBar::create(&gpu,HWND::default(),false).unwrap();
    let hwnd=bar.inner.borrow().hwnd;
    let text="甲𠮷乙🚀";
    for u in text.encode_utf16(){unsafe{let _=spotlight_wnd_proc(hwnd,WM_CHAR,WPARAM(u as usize),LPARAM(1));}}
    let mut b=bar.inner.borrow_mut();
    let received=b.query.clone();
    b.query.clear();b.cursor_char=0;b.insert_text_at_caret(text);
    println!("QA spotlight WM_CHAR input={text} received={received} direct_text={}",b.query);
}

}
''')
run('rustc','-V')
os.environ['LOCALAPPDATA']=str(wd/'mock-profile')
Path(os.environ['LOCALAPPDATA']).mkdir()
result=sp.run(['cargo','test','--locked','-p','deskpad','--bin','deskpad','flow410::','--','--nocapture','--test-threads=1'],stdout=sp.PIPE,stderr=sp.STDOUT,encoding='utf-8',errors='replace')
print(result.stdout)
outlines=[line[line.index('QA '):] for line in result.stdout.splitlines() if 'QA ' in line]
with open(os.environ['GITHUB_STEP_SUMMARY'],'a',encoding='utf-8') as f:
    f.write('### v4.10.0 Windows geometry, state and latency measurements\n\n')
    f.write('Success means the probes ran. Negative gaps, clipped items and counts give the observed behavior.\n\n')
    f.writelines('- '+line+'\n' for line in outlines)
if result.returncode:sys.exit(result.returncode)
if len(outlines)<70 or '13 passed' not in result.stdout:raise RuntimeError('measurements missing')
