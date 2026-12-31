#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

mod actions;
mod ai;
mod app_launcher;
mod edge_drm;
mod gui_agent;
mod mobile_server;
mod pc_control;
mod settings;
mod smart_home;
mod spotify;
mod voice;
mod vosk_stt;
mod whatsapp;

use actions::execute_ai_actions;
use ai::{ask_ai, extract_links, is_gcalendar_connected, record_memory_turn, refresh_calendar_context, DetectedLink};
use app_launcher::{open_in_chrome, refresh_apps_index};
use chrono::Local;
use cpal::traits::{DeviceTrait, HostTrait, StreamTrait};
use pc_control::{get_volume, get_volume_state};
use serde::Serialize;
use settings::{apply_windows_autostart, LumiSettings};
use spotify::{
    get_active_media_track, get_spotify_track, is_spotify_account_connected, next_track, play_pause,
    prev_track, start_spotify_oauth, SpotifyTrack,
};
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::{Arc, Mutex};
use std::time::Duration;
use sysinfo::System;
use tauri::menu::{Menu, MenuItem};
use tauri::tray::{MouseButton, MouseButtonState, TrayIconBuilder, TrayIconEvent};
use tauri::{AppHandle, Emitter, Manager, PhysicalPosition, PhysicalSize, State, WindowEvent};
use voice::{
    encode_wav_16k, extract_wake_command, fetch_elevenlabs_voices, record_vad_phrase, record_while,
    rms_to_visual, speak, stop_speaking, transcribe_wake_local, transcribe_wav_google,
};
use whatsapp::WhatsAppBridge;
use windows::Win32::Foundation::{BOOL, RECT};
use windows::Win32::Graphics::Dwm::{
    DwmSetWindowAttribute, DWMSBT_NONE, DWMSBT_TRANSIENTWINDOW, DWMWA_SYSTEMBACKDROP_TYPE,
    DWMWA_USE_IMMERSIVE_DARK_MODE, DWMWA_WINDOW_CORNER_PREFERENCE, DWMWCP_ROUND,
};
use windows::Win32::Graphics::Gdi::{GetMonitorInfoW, MonitorFromWindow, MONITORINFO, MONITOR_DEFAULTTONEAREST};
use windows::Win32::UI::Input::KeyboardAndMouse::{GetAsyncKeyState, VK_F8, VK_MENU, VK_SPACE};
use windows::Win32::UI::WindowsAndMessaging::{
    GetClassNameW, GetForegroundWindow, GetWindowLongW, GetWindowRect, GetWindowThreadProcessId,
    SetWindowPos, ShowWindow, GWL_STYLE, HWND_NOTOPMOST, HWND_TOPMOST, SWP_NOACTIVATE, SWP_NOMOVE,
    SWP_NOSIZE, SW_HIDE, SW_SHOWNOACTIVATE, WS_CAPTION,
};

#[derive(Debug, Clone, Serialize)]
struct HistoryEntry {
    time: String,
    prompt: String,
    reply: String,
}

#[derive(Debug, Clone, Serialize)]
struct ReplyPayload {
    prompt: String,
    reply: String,
    links: Vec<DetectedLink>,
    is_error: bool,
    from_voice: bool,
}

#[derive(Debug, Clone, Serialize)]
struct PcStats {
    cpu_pct: f32,
    ram_pct: f32,
    volume_pct: i32,
    history: Vec<HistoryEntry>,
}

#[derive(Debug, Clone, Serialize)]
struct ConnectionsStatus {
    calendar: bool,
    whatsapp_available: bool,
    whatsapp_connected: bool,
    spotify_playing: bool,
    spotify_account_connected: bool,
    ai_provider: String,
    ai_configured: bool,
}

#[derive(Debug, Clone, Serialize)]
struct QrResponse {
    qr_data_url: Option<String>,
    message: String,
    connected: bool,
}

#[derive(Debug, Clone, Serialize)]
struct VolumeHudPayload {
    volume_pct: i32,
    muted: bool,
}

#[derive(Debug, Clone, Serialize)]
struct UpdateInfo {
    has_update: bool,
    current_version: String,
    latest_version: String,
    release_url: String,
    message: String,
}

const GITHUB_REPO: &str = "Octa12416/lumi-assistant";
const GITHUB_RELEASES_URL: &str = "https://github.com/Octa12416/lumi-assistant/releases";
const GITHUB_REPO_URL: &str = "https://github.com/Octa12416/lumi-assistant";

fn parse_semver(v: &str) -> (u32, u32, u32) {
    let clean = v.trim().trim_start_matches(['v', 'V']);
    let mut parts = clean.split('.').map(|p| p.parse::<u32>().unwrap_or(0));
    (
        parts.next().unwrap_or(0),
        parts.next().unwrap_or(0),
        parts.next().unwrap_or(0),
    )
}

fn fetch_github_update_info() -> UpdateInfo {
    let current = env!("CARGO_PKG_VERSION").to_string();
    let client = match reqwest::blocking::Client::builder()
        .timeout(Duration::from_secs(8))
        .user_agent(format!("LumiAssistant/{current}"))
        .build()
    {
        Ok(c) => c,
        Err(_) => {
            return UpdateInfo {
                has_update: false,
                current_version: current.clone(),
                latest_version: current,
                release_url: GITHUB_REPO_URL.into(),
                message: "No pude consultar GitHub en este momento.".into(),
            }
        }
    };

    let api_url = format!("https://api.github.com/repos/{GITHUB_REPO}/releases/latest");
    if let Ok(resp) = client.get(&api_url).send() {
        if resp.status().is_success() {
            if let Ok(val) = resp.json::<serde_json::Value>() {
                let tag = val["tag_name"].as_str().unwrap_or(&current).to_string();
                let html_url = val["html_url"]
                    .as_str()
                    .unwrap_or(GITHUB_RELEASES_URL)
                    .to_string();
                let has_update = parse_semver(&tag) > parse_semver(&current);
                let message = if has_update {
                    format!("¡Hay una nueva versión disponible ({tag})! Tocá para ir a GitHub.")
                } else {
                    format!("Tenés la última versión (v{current}).")
                };
                return UpdateInfo {
                    has_update,
                    current_version: current,
                    latest_version: tag,
                    release_url: html_url,
                    message,
                };
            }
        }
    }

    UpdateInfo {
        has_update: false,
        current_version: current.clone(),
        latest_version: format!("v{current}"),
        release_url: GITHUB_REPO_URL.into(),
        message: format!("Versión actual v{current} · Revisá el repositorio en GitHub."),
    }
}

struct AppState {
    settings: Arc<Mutex<LumiSettings>>,
    whatsapp: Arc<WhatsAppBridge>,
    busy: Arc<AtomicBool>,
    speaking: Arc<AtomicBool>,
    history: Arc<Mutex<Vec<HistoryEntry>>>,
    sys: Mutex<System>,
}

fn trace_log(msg: &str) {
    let path = settings::base_dir().join("lumi_trace.log");
    if let Ok(meta) = std::fs::metadata(&path) {
        if meta.len() > 65536 {
            let _ = std::fs::write(&path, "");
        }
    }
    if let Ok(mut f) = std::fs::OpenOptions::new().create(true).append(true).open(&path) {
        use std::io::Write;
        let _ = writeln!(f, "[{}] {}", Local::now().format("%H:%M:%S"), msg);
    }
}

fn emit_mood(app: &AppHandle, mood: &str) {
    let _ = app.emit("lumi-mood", mood);
}

fn apply_hub_liquid_glass(app: &AppHandle, enable_glass: bool) {
    if let Some(hub) = app.get_webview_window("hub") {
        if let Ok(hwnd_raw) = hub.hwnd() {
            let hwnd = windows::Win32::Foundation::HWND(hwnd_raw.0);
            unsafe {
                let dark = BOOL(1);
                let _ = DwmSetWindowAttribute(
                    hwnd,
                    DWMWA_USE_IMMERSIVE_DARK_MODE,
                    &dark as *const _ as *const _,
                    std::mem::size_of::<BOOL>() as u32,
                );
                let corner = DWMWCP_ROUND;
                let _ = DwmSetWindowAttribute(
                    hwnd,
                    DWMWA_WINDOW_CORNER_PREFERENCE,
                    &corner as *const _ as *const _,
                    std::mem::size_of_val(&corner) as u32,
                );
                let backdrop = if enable_glass {
                    DWMSBT_TRANSIENTWINDOW
                } else {
                    DWMSBT_NONE
                };
                let _ = DwmSetWindowAttribute(
                    hwnd,
                    DWMWA_SYSTEMBACKDROP_TYPE,
                    &backdrop as *const _ as *const _,
                    std::mem::size_of_val(&backdrop) as u32,
                );
            }
        }
    }
}

fn center_island_window(
    app: &AppHandle,
    logical_w: f64,
    logical_h: f64,
    top_offset_px: i32,
    posicion: &str,
    side_card: bool,
) {
    if let Some(win) = app.get_webview_window("island") {
        if let Ok(Some(monitor)) = win.primary_monitor() {
            let scale = monitor.scale_factor();
            let mon_size = monitor.size();
            let mon_pos = monitor.position();
            let phys_w = (logical_w * scale).round() as u32;
            let phys_h = (logical_h * scale).round() as u32;
            let margin_x = (14.0 * scale).round() as i32;
            let (x, y) = if side_card {
                let corner_pad = (8.0 * scale).round() as i32;
                let sy = mon_pos.y + corner_pad;
                let sx = if posicion == "top_left" {
                    mon_pos.x + corner_pad
                } else {
                    mon_pos.x + mon_size.width as i32 - phys_w as i32 - corner_pad
                };
                (sx, sy)
            } else {
                let offset = top_offset_px.clamp(0, 120) as f64;
                let top_y = mon_pos.y + (offset * scale).round() as i32;
                let pos_x = match posicion {
                    "top_left" => mon_pos.x + margin_x,
                    "top_right" => mon_pos.x + mon_size.width as i32 - phys_w as i32 - margin_x,
                    _ => mon_pos.x + ((mon_size.width as i32 - phys_w as i32) / 2),
                };
                (pos_x, top_y)
            };
            let _ = win.set_size(PhysicalSize::new(phys_w, phys_h));
            let _ = win.set_position(PhysicalPosition::new(x, y));
        }
    }
}

fn process_user_prompt(
    app: &AppHandle,
    settings_arc: &Arc<Mutex<LumiSettings>>,
    whatsapp: &Arc<WhatsAppBridge>,
    busy: &Arc<AtomicBool>,
    speaking: &Arc<AtomicBool>,
    history: &Arc<Mutex<Vec<HistoryEntry>>>,
    prompt: String,
    from_voice: bool,
    speak_reply: bool,
) -> String {
    let clean_prompt = prompt.trim().to_string();
    if clean_prompt.is_empty() {
        busy.store(false, Ordering::SeqCst);
        emit_mood(app, "idle");
        return String::new();
    }

    busy.store(true, Ordering::SeqCst);
    emit_mood(app, "thinking");
    trace_log(&format!("PROMPT start: {clean_prompt}"));

    // Never hold settings_arc lock during network / action / web_search / GUI execution!
    let mut cfg_work = settings_arc.lock().unwrap().clone();
    let raw_reply = ask_ai(&clean_prompt, &cfg_work);
    trace_log(&format!("ASK_AI raw: {}", raw_reply.chars().take(160).collect::<String>()));

    let mut action_res = execute_ai_actions(&raw_reply, &mut cfg_work);
    trace_log(&format!(
        "ACTIONS done: bg={} err={} clean={}",
        action_res.background_findings.len(),
        action_res.had_errors,
        action_res.clean_text.chars().take(120).collect::<String>()
    ));
    if action_res.settings_changed {
        *settings_arc.lock().unwrap() = cfg_work.clone();
    }

    // If Lumi researched something in her invisible background workspace (web_search / read_webpage),
    // do a silent 2nd turn to answer the user directly with those real findings (zero windows opened!).
    if !action_res.background_findings.is_empty() && !action_res.had_errors {
        let followup_prompt = format!(
            "El usuario preguntó: \"{clean_prompt}\"\n\nResultados obtenidos en tu espacio de trabajo invisible:\n{}\n\nRespondé directo al usuario en español argentino (1 a 3 frases claras y útiles) usando esta información, sin emitir más etiquetas [[ACTION:...]].",
            action_res.background_findings.join("\n\n")
        );
        let synthesized = ask_ai(&followup_prompt, &cfg_work);
        let res2 = execute_ai_actions(&synthesized, &mut cfg_work);
        action_res.clean_text = res2.clean_text;
        trace_log(&format!("2ND_TURN clean: {}", action_res.clean_text.chars().take(120).collect::<String>()));
    }

    if action_res.settings_changed {
        let updated = settings_arc.lock().unwrap().clone();
        let _ = app.emit("settings-updated", &updated);
    }

    if action_res.open_config {
        if let Some(hub) = app.get_webview_window("hub") {
            let _ = hub.show();
            let _ = hub.unminimize();
            let _ = hub.set_focus();
        }
    }

    let mut wa_errors = Vec::new();
    for msg in &action_res.whatsapp_messages {
        let (ok, detail) = whatsapp.send_to_self(msg);
        if !ok {
            wa_errors.push(detail);
        }
    }
    if !wa_errors.is_empty() {
        action_res.clean_text = wa_errors.join(" ");
        action_res.had_errors = true;
    }

    record_memory_turn(&clean_prompt, &action_res.clean_text);
    let links = extract_links(&action_res.clean_text);

    if let Ok(mut h) = history.lock() {
        h.insert(
            0,
            HistoryEntry {
                time: Local::now().format("%H:%M").to_string(),
                prompt: clean_prompt.clone(),
                reply: action_res.clean_text.clone(),
            },
        );
        if h.len() > 25 {
            h.truncate(25);
        }
    }

    let payload = ReplyPayload {
        prompt: clean_prompt,
        reply: action_res.clean_text.clone(),
        links,
        is_error: action_res.had_errors,
        from_voice,
    };
    let _ = app.emit("lumi-reply", &payload);

    let cfg_after = settings_arc.lock().unwrap().clone();
    if speak_reply && cfg_after.leer_respuestas {
        let app_s = app.clone();
        let app_e = app.clone();
        let sp_flag = speaking.clone();
        let sp_flag2 = speaking.clone();
        let reply_for_tts = action_res.clean_text.clone();
        let busy_done = busy.clone();
        std::thread::spawn(move || {
            struct DoneGuard {
                app: AppHandle,
                sp: Arc<AtomicBool>,
                busy: Arc<AtomicBool>,
            }
            impl Drop for DoneGuard {
                fn drop(&mut self) {
                    self.sp.store(false, Ordering::SeqCst);
                    self.busy.store(false, Ordering::SeqCst);
                    emit_mood(&self.app, "idle");
                }
            }
            let _guard = DoneGuard {
                app: app_e,
                sp: sp_flag2,
                busy: busy_done,
            };
            speak(
                &reply_for_tts,
                &cfg_after,
                move || {
                    sp_flag.store(true, Ordering::SeqCst);
                    emit_mood(&app_s, "speaking");
                },
                || {},
            );
        });
    } else {
        busy.store(false, Ordering::SeqCst);
        emit_mood(app, if action_res.had_errors { "error" } else { "idle" });
    }

    action_res.clean_text
}

#[tauri::command]
fn get_settings(state: State<AppState>) -> LumiSettings {
    state.settings.lock().unwrap().clone()
}

#[tauri::command]
fn save_settings(app: AppHandle, state: State<AppState>, new_settings: LumiSettings) -> Result<(), String> {
    let (old_autostart, old_theme) = {
        let g = state.settings.lock().unwrap();
        (g.iniciar_con_windows, g.estilo_visual.clone())
    };
    if old_autostart != new_settings.iniciar_con_windows {
        apply_windows_autostart(new_settings.iniciar_con_windows);
    }
    if old_theme != new_settings.estilo_visual {
        apply_hub_liquid_glass(&app, new_settings.estilo_visual != "clasico");
    }
    new_settings.save()?;
    *state.settings.lock().unwrap() = new_settings.clone();
    let _ = app.emit("settings-updated", &new_settings);
    Ok(())
}

#[tauri::command]
fn send_message(app: AppHandle, state: State<AppState>, text: String) {
    let settings = state.settings.clone();
    let wa = state.whatsapp.clone();
    let busy = state.busy.clone();
    let speaking = state.speaking.clone();
    let history = state.history.clone();
    std::thread::spawn(move || {
        process_user_prompt(&app, &settings, &wa, &busy, &speaking, &history, text, false, true);
    });
}

#[tauri::command]
fn start_voice_input(app: AppHandle, state: State<AppState>) {
    if state.busy.load(Ordering::SeqCst) {
        return;
    }
    let settings = state.settings.clone();
    let wa = state.whatsapp.clone();
    let busy = state.busy.clone();
    let speaking = state.speaking.clone();
    let history = state.history.clone();
    std::thread::spawn(move || {
        stop_speaking();
        busy.store(true, Ordering::SeqCst);
        emit_mood(&app, "listening");
        let cfg = settings.lock().unwrap().clone();
        let app_lvl = app.clone();
        let recorded = record_vad_phrase(cfg.sensibilidad_mic.max(55) as f32, move |lvl| {
            let _ = app_lvl.emit("mic-level", lvl);
        });
        let _ = app.emit("mic-level", 0.0f32);
        if let Some((samples, sr)) = recorded {
            emit_mood(&app, "thinking");
            let wav = encode_wav_16k(&samples, sr);
            let txt = transcribe_wav_google(wav, &cfg.idioma_stt);
            if !txt.is_empty() {
                process_user_prompt(&app, &settings, &wa, &busy, &speaking, &history, txt, true, true);
                return;
            }
        }
        busy.store(false, Ordering::SeqCst);
        emit_mood(&app, "idle");
    });
}

#[tauri::command]
fn stop_voice() {
    stop_speaking();
}

#[tauri::command]
fn open_hub(app: AppHandle) {
    if let Some(hub) = app.get_webview_window("hub") {
        let _ = hub.show();
        let _ = hub.unminimize();
        let _ = hub.set_focus();
    }
}

#[tauri::command]
fn hide_hub(app: AppHandle) {
    if let Some(hub) = app.get_webview_window("hub") {
        let _ = hub.hide();
    }
}

#[tauri::command]
fn open_external_url(url: String) {
    let _ = open_in_chrome(Some(&url));
}

#[tauri::command]
fn spotify_action(cmd: String) {
    match cmd.as_str() {
        "play_pause" => play_pause(),
        "next" => next_track(),
        "prev" => prev_track(),
        _ => {}
    }
}

#[tauri::command]
fn resize_island(
    app: AppHandle,
    state: State<AppState>,
    width: f64,
    height: f64,
    side_card: Option<bool>,
) {
    let (top_offset, pos) = {
        let g = state.settings.lock().unwrap();
        (g.offset_superior_px, g.posicion_isla.clone())
    };
    center_island_window(&app, width, height, top_offset, &pos, side_card.unwrap_or(false));
}

#[tauri::command]
fn set_island_visible(app: AppHandle, visible: bool) {
    if let Some(win) = app.get_webview_window("island") {
        if let Ok(hwnd) = win.hwnd() {
            unsafe {
                let _ = ShowWindow(
                    windows::Win32::Foundation::HWND(hwnd.0),
                    if visible { SW_SHOWNOACTIVATE } else { SW_HIDE },
                );
            }
        } else if visible {
            let _ = win.show();
        } else {
            let _ = win.hide();
        }
    }
}

#[tauri::command]
fn set_mood_broadcast(app: AppHandle, mood: String) {
    emit_mood(&app, &mood);
}

#[tauri::command]
fn get_pc_stats(state: State<AppState>) -> PcStats {
    let mut sys = state.sys.lock().unwrap();
    sys.refresh_cpu_usage();
    sys.refresh_memory();
    let cpu_pct = sys.global_cpu_usage();
    let ram_pct = if sys.total_memory() > 0 {
        (sys.used_memory() as f32 / sys.total_memory() as f32) * 100.0
    } else {
        0.0
    };
    let volume_pct = get_volume().unwrap_or(0);
    let history = state.history.lock().unwrap().clone();
    PcStats {
        cpu_pct,
        ram_pct,
        volume_pct,
        history,
    }
}

#[tauri::command]
fn get_connections_status(state: State<AppState>) -> ConnectionsStatus {
    let cfg = state.settings.lock().unwrap().clone();
    let ai_configured = match cfg.ai_provider.as_str() {
        "ollama" => true,
        _ => !cfg.ai_api_key.trim().is_empty(),
    };
    ConnectionsStatus {
        calendar: is_gcalendar_connected(),
        whatsapp_available: state.whatsapp.is_available(),
        whatsapp_connected: state.whatsapp.is_connected(),
        spotify_playing: get_spotify_track(false).is_some(),
        spotify_account_connected: is_spotify_account_connected(&cfg),
        ai_provider: cfg.ai_provider,
        ai_configured,
    }
}

#[tauri::command]
async fn spotify_connect(app: AppHandle, state: State<'_, AppState>, client_id: String) -> Result<String, String> {
    let cid = client_id.trim().to_string();
    {
        let mut cfg = state.settings.lock().unwrap();
        cfg.spotify_client_id = cid.clone();
        let _ = cfg.save();
    }
    let (access, refresh, expires_at) = tauri::async_runtime::spawn_blocking(move || {
        start_spotify_oauth(&cid)
    })
    .await
    .map_err(|e| e.to_string())??;

    let updated = {
        let mut cfg = state.settings.lock().unwrap();
        cfg.spotify_access_token = access;
        if !refresh.is_empty() {
            cfg.spotify_refresh_token = refresh;
        }
        cfg.spotify_token_expires_at = expires_at;
        let _ = cfg.save();
        cfg.clone()
    };
    let _ = app.emit("settings-updated", &updated);
    Ok("¡Spotify conectado correctamente!".into())
}

#[tauri::command]
fn spotify_disconnect(app: AppHandle, state: State<AppState>) -> Result<(), String> {
    let updated = {
        let mut cfg = state.settings.lock().unwrap();
        cfg.spotify_access_token.clear();
        cfg.spotify_refresh_token.clear();
        cfg.spotify_token_expires_at = 0;
        let _ = cfg.save();
        cfg.clone()
    };
    let _ = app.emit("settings-updated", &updated);
    Ok(())
}

#[tauri::command]
fn whatsapp_get_qr(state: State<AppState>) -> QrResponse {
    let (qr_data_url, message) = state.whatsapp.get_qr_data_url();
    let connected = state.whatsapp.is_connected();
    QrResponse {
        qr_data_url,
        message,
        connected,
    }
}

#[tauri::command]
fn whatsapp_send_test(state: State<AppState>) -> (bool, String) {
    state
        .whatsapp
        .send_to_self("¡Hola! Soy Lumi y tu WhatsApp está conectado al 100%.")
}

#[tauri::command]
fn test_tts_voice(app: AppHandle, state: State<AppState>) {
    let cfg = state.settings.lock().unwrap().clone();
    std::thread::spawn(move || {
        let app1 = app.clone();
        let app2 = app.clone();
        speak(
            "¡Hola! Soy Lumi. Así suena mi voz ahora, ¿te gusta?",
            &cfg,
            move || emit_mood(&app1, "speaking"),
            move || emit_mood(&app2, "idle"),
        );
    });
}

#[tauri::command]
async fn check_github_updates() -> UpdateInfo {
    tauri::async_runtime::spawn_blocking(fetch_github_update_info)
        .await
        .unwrap_or_else(|_| UpdateInfo {
            has_update: false,
            current_version: env!("CARGO_PKG_VERSION").into(),
            latest_version: env!("CARGO_PKG_VERSION").into(),
            release_url: GITHUB_REPO_URL.into(),
            message: "No pude consultar GitHub.".into(),
        })
}

#[tauri::command]
fn get_mobile_server_info(state: State<AppState>) -> mobile_server::MobileServerInfo {
    let cfg = state.settings.lock().unwrap();
    mobile_server::get_mobile_info(&cfg)
}

#[tauri::command]
async fn smart_home_discover_tuya(state: State<'_, AppState>) -> Result<Vec<String>, String> {
    let cfg = state.settings.lock().unwrap().clone();
    tauri::async_runtime::spawn_blocking(move || {
        smart_home::tuya_list_devices(&cfg).map(|list| list.into_iter().map(|d| d.name).collect())
    })
    .await
    .map_err(|e| e.to_string())?
}

#[tauri::command]
fn fetch_el_voices(api_key: String) -> Result<Vec<(String, String)>, String> {
    fetch_elevenlabs_voices(&api_key)
}

fn is_foreground_fullscreen() -> bool {
    unsafe {
        let hwnd = GetForegroundWindow();
        if hwnd.0.is_null() {
            return false;
        }
        let mut pid: u32 = 0;
        GetWindowThreadProcessId(hwnd, Some(&mut pid));
        if pid == std::process::id() {
            return false;
        }
        // Ignore Windows desktop & taskbar shell classes
        let mut cls_buf = [0u16; 128];
        let cls_len = GetClassNameW(hwnd, &mut cls_buf);
        if cls_len > 0 {
            let cls = String::from_utf16_lossy(&cls_buf[..cls_len as usize]);
            if matches!(cls.as_str(), "Progman" | "WorkerW" | "Shell_TrayWnd" | "Shell_SecondaryTrayWnd") {
                return false;
            }
        }
        let mut win_rect = RECT::default();
        if GetWindowRect(hwnd, &mut win_rect).is_err() {
            return false;
        }
        let hmon = MonitorFromWindow(hwnd, MONITOR_DEFAULTTONEAREST);
        if hmon.is_invalid() {
            return false;
        }
        let mut mi = MONITORINFO {
            cbSize: std::mem::size_of::<MONITORINFO>() as u32,
            ..Default::default()
        };
        if !GetMonitorInfoW(hmon, &mut mi).as_bool() {
            return false;
        }
        let mon = mi.rcMonitor;
        let work = mi.rcWork;
        let covers_full_monitor = win_rect.left <= mon.left
            && win_rect.top <= mon.top
            && win_rect.right >= mon.right
            && win_rect.bottom >= mon.bottom;
        if !covers_full_monitor {
            return false;
        }
        // Distinguish true fullscreen (games, F11/YouTube fullscreen) from normal maximized windows
        let style = GetWindowLongW(hwnd, GWL_STYLE) as u32;
        let has_caption = (style & WS_CAPTION.0) == WS_CAPTION.0;
        let covers_taskbar = work.bottom < mon.bottom && win_rect.bottom >= mon.bottom;
        !has_caption || covers_taskbar
    }
}

fn spawn_background_services(
    app: AppHandle,
    settings: Arc<Mutex<LumiSettings>>,
    whatsapp: Arc<WhatsAppBridge>,
    busy: Arc<AtomicBool>,
    speaking: Arc<AtomicBool>,
    history: Arc<Mutex<Vec<HistoryEntry>>>,
) {
    // 1. Preload calendar & installed apps + start WhatsApp bridge + optional GitHub update check
    {
        let app_wa = app.clone();
        let app_upd = app.clone();
        let set_wa = settings.clone();
        let check_auto = settings.lock().unwrap().check_updates_auto;
        let wa_ref = whatsapp.clone();
        let wa_cb_ref = whatsapp.clone();
        let busy_wa = busy.clone();
        let sp_wa = speaking.clone();
        let hist_wa = history.clone();
        std::thread::spawn(move || {
            let _ = refresh_apps_index(false);
            let _ = refresh_calendar_context(false);
            if check_auto {
                let info = fetch_github_update_info();
                if info.has_update {
                    let _ = app_upd.emit("update-available", &info);
                }
            }
            wa_ref.start(move |cmd| {
                process_user_prompt(
                    &app_wa,
                    &set_wa,
                    &wa_cb_ref,
                    &busy_wa,
                    &sp_wa,
                    &hist_wa,
                    cmd,
                    false,
                    false,
                )
            });
        });
    }

    // 1b. Start Lumi Mobile LAN companion server (PWA + API sharing exact same Lumi Brain)
    {
        let app_mob = app.clone();
        let set_mob = settings.clone();
        let wa_mob = whatsapp.clone();
        let busy_mob = busy.clone();
        let sp_mob = speaking.clone();
        let hist_mob = history.clone();
        let hist_read = history.clone();
        mobile_server::start_mobile_server(
            settings.clone(),
            move |cmd| {
                process_user_prompt(
                    &app_mob,
                    &set_mob,
                    &wa_mob,
                    &busy_mob,
                    &sp_mob,
                    &hist_mob,
                    cmd,
                    false,
                    false,
                )
            },
            move || {
                let h = hist_read.lock().unwrap().clone();
                serde_json::to_value(h).unwrap_or_else(|_| serde_json::json!([]))
            },
        );
    }

    // 2. Spotify poller (every 2.5s) + Fullscreen z-order watcher (every 250ms)
    // In true fullscreen games/videos, drops Lumi underneath (HWND_NOTOPMOST) instead of hiding it,
    // and brings it temporarily on top (HWND_TOPMOST, no focus steal) when you speak to Lumi.
    {
        let app_fs = app.clone();
        let set_fs = settings.clone();
        let busy_fs = busy.clone();
        let sp_fs = speaking.clone();
        std::thread::spawn(move || {
            let mut underneath_fs = false;
            let mut grace_until: Option<std::time::Instant> = None;
            loop {
                let hide_enabled = set_fs.lock().unwrap().ocultar_en_pantalla_completa;
                let is_active = busy_fs.load(Ordering::SeqCst) || sp_fs.load(Ordering::SeqCst);
                if is_active {
                    grace_until = Some(std::time::Instant::now() + Duration::from_secs(4));
                }
                let in_grace = grace_until
                    .map(|t| std::time::Instant::now() < t)
                    .unwrap_or(false);

                let should_go_under =
                    hide_enabled && is_foreground_fullscreen() && !is_active && !in_grace;
                if should_go_under != underneath_fs {
                    underneath_fs = should_go_under;
                    if let Some(win) = app_fs.get_webview_window("island") {
                        if let Ok(hwnd) = win.hwnd() {
                            unsafe {
                                let _ = SetWindowPos(
                                    windows::Win32::Foundation::HWND(hwnd.0),
                                    if underneath_fs { HWND_NOTOPMOST } else { HWND_TOPMOST },
                                    0,
                                    0,
                                    0,
                                    0,
                                    SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE,
                                );
                            }
                        } else {
                            let _ = win.set_always_on_top(!underneath_fs);
                        }
                    }
                }
                std::thread::sleep(Duration::from_millis(250));
            }
        });
    }
    {
        let app_sp = app.clone();
        let set_sp = settings.clone();
        std::thread::spawn(move || {
            let mut last_key = String::new();
            loop {
                let use_smtc = set_sp.lock().unwrap().media_universal_windows;
                let track: Option<SpotifyTrack> = get_active_media_track(true, use_smtc);
                let cur_key = track
                    .as_ref()
                    .map(|t| t.full_text.clone())
                    .unwrap_or_default();
                if cur_key != last_key {
                    last_key = cur_key;
                    let _ = app_sp.emit("spotify-update", &track);
                }
                std::thread::sleep(Duration::from_millis(2000));
            }
        });
    }

    // 2b. System Volume / Mute HUD watcher (emits on change for iPhone-style Dynamic Island HUD)
    {
        let app_vol = app.clone();
        let set_vol = settings.clone();
        std::thread::spawn(move || {
            let mut last_state: Option<(i32, bool)> = get_volume_state();
            loop {
                std::thread::sleep(Duration::from_millis(180));
                if !set_vol.lock().unwrap().mostrar_hud_volumen {
                    continue;
                }
                if let Some(cur) = get_volume_state() {
                    if last_state != Some(cur) {
                        last_state = Some(cur);
                        let _ = app_vol.emit(
                            "volume-hud",
                            &VolumeHudPayload {
                                volume_pct: cur.0,
                                muted: cur.1,
                            },
                        );
                    }
                }
            }
        });
    }

    // 2c. Global Spotlight-style hotkey (Alt + Space) to toggle & focus Dynamic Island input
    {
        let app_hot = app.clone();
        let set_hot = settings.clone();
        std::thread::spawn(move || {
            let mut was_down = false;
            loop {
                let enabled = set_hot.lock().unwrap().atajo_spotlight;
                if enabled {
                    let alt_down = unsafe { (GetAsyncKeyState(VK_MENU.0 as i32) as u16 & 0x8000) != 0 };
                    let space_down = unsafe { (GetAsyncKeyState(VK_SPACE.0 as i32) as u16 & 0x8000) != 0 };
                    let combo = alt_down && space_down;
                    if combo && !was_down {
                        if let Some(win) = app_hot.get_webview_window("island") {
                            let _ = win.set_always_on_top(true);
                            let _ = win.show();
                            let _ = win.set_focus();
                        }
                        let _ = app_hot.emit("toggle-spotlight", ());
                    }
                    was_down = combo;
                } else {
                    was_down = false;
                }
                std::thread::sleep(Duration::from_millis(35));
            }
        });
    }

    // 3. Global F8 push-to-talk listener
    {
        let app_f8 = app.clone();
        let set_f8 = settings.clone();
        let wa_f8 = whatsapp.clone();
        let busy_f8 = busy.clone();
        let sp_f8 = speaking.clone();
        let hist_f8 = history.clone();
        std::thread::spawn(move || loop {
            let pressed = unsafe { (GetAsyncKeyState(VK_F8.0 as i32) as u16 & 0x8000) != 0 };
            if pressed && !busy_f8.load(Ordering::SeqCst) {
                stop_speaking();
                busy_f8.store(true, Ordering::SeqCst);
                emit_mood(&app_f8, "listening");
                let app_lvl = app_f8.clone();
                let recorded = record_while(
                    || unsafe { (GetAsyncKeyState(VK_F8.0 as i32) as u16 & 0x8000) != 0 },
                    move |lvl| {
                        let _ = app_lvl.emit("mic-level", lvl);
                    },
                );
                let _ = app_f8.emit("mic-level", 0.0f32);
                if let Some((samples, sr)) = recorded {
                    emit_mood(&app_f8, "thinking");
                    let lang = set_f8.lock().unwrap().idioma_stt.clone();
                    let wav = encode_wav_16k(&samples, sr);
                    let txt = transcribe_wav_google(wav, &lang);
                    if !txt.is_empty() {
                        process_user_prompt(
                            &app_f8, &set_f8, &wa_f8, &busy_f8, &sp_f8, &hist_f8, txt, true, true,
                        );
                        continue;
                    }
                }
                busy_f8.store(false, Ordering::SeqCst);
                emit_mood(&app_f8, "idle");
            }
            std::thread::sleep(Duration::from_millis(35));
        });
    }

    // 4. Passive "Hey Lumi" wake-word listener
    {
        let app_wk = app.clone();
        let set_wk = settings.clone();
        let wa_wk = whatsapp.clone();
        let busy_wk = busy.clone();
        let sp_wk = speaking.clone();
        let hist_wk = history.clone();
        std::thread::spawn(move || {
            let host = cpal::default_host();
            loop {
                let cfg = set_wk.lock().unwrap().clone();
                if !cfg.wake_word_activo || busy_wk.load(Ordering::SeqCst) || sp_wk.load(Ordering::SeqCst) {
                    std::thread::sleep(Duration::from_millis(250));
                    continue;
                }
                let Some(device) = host.default_input_device() else {
                    std::thread::sleep(Duration::from_secs(2));
                    continue;
                };
                let Ok(config) = device.default_input_config() else {
                    std::thread::sleep(Duration::from_secs(2));
                    continue;
                };
                let sr = config.sample_rate().0;
                let ch = config.channels() as usize;
                let clip_ready: Arc<Mutex<Option<Vec<i16>>>> = Arc::new(Mutex::new(None));
                let clip_c = clip_ready.clone();
                let set_c = set_wk.clone();
                let busy_c = busy_wk.clone();
                let sp_c = sp_wk.clone();
                let app_rms = app_wk.clone();

                let mut pre_buf: Vec<i16> = Vec::new();
                let mut rec_buf: Vec<i16> = Vec::new();
                let mut in_voice = false;
                let mut silence_samples = 0usize;
                let mut voice_samples = 0usize;
                let mut last_rms_emit = std::time::Instant::now();
                let mut cached_thresh = cfg.sensibilidad_mic.max(45) as f32;
                let mut last_cfg_refresh = std::time::Instant::now();

                let stream_res = device.build_input_stream(
                    &config.into(),
                    move |data: &[f32], _| {
                        if busy_c.load(Ordering::SeqCst) || sp_c.load(Ordering::SeqCst) {
                            in_voice = false;
                            rec_buf.clear();
                            return;
                        }
                        if last_cfg_refresh.elapsed() >= Duration::from_millis(500) {
                            last_cfg_refresh = std::time::Instant::now();
                            if let Ok(g) = set_c.try_lock() {
                                if !g.wake_word_activo {
                                    in_voice = false;
                                    rec_buf.clear();
                                    return;
                                }
                                cached_thresh = g.sensibilidad_mic.max(45) as f32;
                            }
                        }
                        let mut sum_sq = 0.0f32;
                        let mut mono = Vec::with_capacity(data.len() / ch.max(1));
                        for frame in data.chunks(ch.max(1)) {
                            let s = (frame[0] * 32767.0).clamp(-32768.0, 32767.0);
                            sum_sq += s * s;
                            mono.push(s as i16);
                        }
                        if mono.is_empty() {
                            return;
                        }
                        let rms = (sum_sq / mono.len() as f32).sqrt();
                        if last_rms_emit.elapsed() >= Duration::from_millis(120) {
                            last_rms_emit = std::time::Instant::now();
                            let _ = app_rms.emit("hub-mic-rms", rms_to_visual(rms));
                        }
                        let thresh = cached_thresh;

                        if !in_voice {
                            pre_buf.extend_from_slice(&mono);
                            let max_pre = (sr as usize) / 2;
                            if pre_buf.len() > max_pre {
                                let drain = pre_buf.len() - max_pre;
                                pre_buf.drain(0..drain);
                            }
                            if rms >= thresh {
                                in_voice = true;
                                rec_buf = pre_buf.clone();
                                silence_samples = 0;
                                voice_samples = mono.len();
                            }
                        } else {
                            rec_buf.extend_from_slice(&mono);
                            voice_samples += mono.len();
                            if rms >= thresh * 0.55 {
                                silence_samples = 0;
                            } else {
                                silence_samples += mono.len();
                            }
                            if silence_samples >= (sr as usize * 48 / 100) || voice_samples >= (sr as usize * 6) {
                                let finished = std::mem::take(&mut rec_buf);
                                pre_buf.clear();
                                in_voice = false;
                                if finished.len() >= (sr as usize * 25 / 100) {
                                    if let Ok(mut slot) = clip_c.lock() {
                                        *slot = Some(finished);
                                    }
                                }
                            }
                        }
                    },
                    |_| {},
                    None,
                );

                let Ok(stream) = stream_res else {
                    std::thread::sleep(Duration::from_secs(2));
                    continue;
                };
                let _ = stream.play();

                loop {
                    let cfg_now = set_wk.lock().unwrap().clone();
                    if !cfg_now.wake_word_activo || busy_wk.load(Ordering::SeqCst) || sp_wk.load(Ordering::SeqCst) {
                        break;
                    }
                    let maybe_clip = clip_ready.lock().unwrap().take();
                    if let Some(samples) = maybe_clip {
                        let wav = encode_wav_16k(&samples, sr);
                        // Stage 1: 100% local Vosk wake-word check (0 API calls!)
                        let txt = transcribe_wake_local(&wav);
                        if !txt.is_empty() {
                            trace_log(&format!("WAKE_VOSK heard: '{txt}'"));
                            let cfg_check = set_wk.lock().unwrap().clone();
                            if cfg_check.wake_word_activo && !busy_wk.load(Ordering::SeqCst) {
                                let (matched, cmd) = extract_wake_command(&txt, &cfg_check.wake_words);
                                if matched {
                                    trace_log(&format!("WAKE_MATCH cmd='{cmd}'"));
                                    drop(stream);
                                    if !cmd.is_empty() {
                                        // Stage 2: Re-transcribe the exact command audio with high-accuracy Gemini STT!
                                        busy_wk.store(true, Ordering::SeqCst);
                                        emit_mood(&app_wk, "thinking");
                                        let accurate_full = transcribe_wav_google(wav, &cfg_check.idioma_stt);
                                        let final_cmd = if !accurate_full.is_empty() {
                                            let (_, stripped) = extract_wake_command(&accurate_full, &cfg_check.wake_words);
                                            if stripped.is_empty() { accurate_full } else { stripped }
                                        } else {
                                            cmd
                                        };
                                        process_user_prompt(
                                            &app_wk, &set_wk, &wa_wk, &busy_wk, &sp_wk, &hist_wk, final_cmd, true, true,
                                        );
                                    } else {
                                        busy_wk.store(true, Ordering::SeqCst);
                                        emit_mood(&app_wk, "listening");
                                        let app_lvl = app_wk.clone();
                                        let rec2 = record_vad_phrase(cfg_check.sensibilidad_mic.max(55) as f32, move |lvl| {
                                            let _ = app_lvl.emit("mic-level", lvl);
                                        });
                                        let _ = app_wk.emit("mic-level", 0.0f32);
                                        if let Some((s2, sr2)) = rec2 {
                                            let w2 = encode_wav_16k(&s2, sr2);
                                            let t2 = transcribe_wav_google(w2, &cfg_check.idioma_stt);
                                            if !t2.is_empty() {
                                                process_user_prompt(
                                                    &app_wk, &set_wk, &wa_wk, &busy_wk, &sp_wk, &hist_wk, t2, true, true,
                                                );
                                            } else {
                                                busy_wk.store(false, Ordering::SeqCst);
                                                emit_mood(&app_wk, "idle");
                                            }
                                        } else {
                                            busy_wk.store(false, Ordering::SeqCst);
                                            emit_mood(&app_wk, "idle");
                                        }
                                    }
                                    break;
                                }
                            }
                        }
                    }
                    std::thread::sleep(Duration::from_millis(80));
                }
            }
        });
    }
}

fn main() {
    let loaded = LumiSettings::load();
    apply_windows_autostart(loaded.iniciar_con_windows);

    let settings_arc = Arc::new(Mutex::new(loaded));
    let whatsapp_arc = WhatsAppBridge::new();
    let busy_arc = Arc::new(AtomicBool::new(false));
    let speaking_arc = Arc::new(AtomicBool::new(false));
    let history_arc = Arc::new(Mutex::new(Vec::<HistoryEntry>::new()));

    let state = AppState {
        settings: settings_arc.clone(),
        whatsapp: whatsapp_arc.clone(),
        busy: busy_arc.clone(),
        speaking: speaking_arc.clone(),
        history: history_arc.clone(),
        sys: Mutex::new(System::new_all()),
    };

    tauri::Builder::default()
        .manage(state)
        .setup(move |app| {
            let handle = app.handle().clone();

            // Position initial collapsed island pill & apply Liquid Glass DWM backdrop on Hub
            let (init_offset, init_glass, init_pos, init_hide_bar) = {
                let g = settings_arc.lock().unwrap();
                (
                    g.offset_superior_px,
                    g.estilo_visual != "clasico",
                    g.posicion_isla.clone(),
                    g.ocultar_barra,
                )
            };
            center_island_window(&handle, 120.0, 44.0, init_offset, &init_pos, false);
            apply_hub_liquid_glass(&handle, init_glass);
            if init_hide_bar {
                if let Some(win) = handle.get_webview_window("island") {
                    let _ = win.hide();
                }
            }

            // Hide Hub window on close instead of exiting
            if let Some(hub) = app.get_webview_window("hub") {
                let hub_clone = hub.clone();
                hub.on_window_event(move |ev| {
                    if let WindowEvent::CloseRequested { api, .. } = ev {
                        api.prevent_close();
                        let _ = hub_clone.hide();
                    }
                });
            }

            // Build native Windows System Tray
            let open_item = MenuItem::with_id(app, "open_hub", "⚙️ Abrir Configuración", true, None::<&str>)?;
            let speak_item = MenuItem::with_id(app, "speak", "🎤 Hablar con Lumi (F8)", true, None::<&str>)?;
            let quit_item = MenuItem::with_id(app, "quit", "Salir de Lumi", true, None::<&str>)?;
            let menu = Menu::with_items(app, &[&open_item, &speak_item, &quit_item])?;

            let wa_quit = whatsapp_arc.clone();
            let _tray = TrayIconBuilder::new()
                .icon(app.default_window_icon().unwrap().clone())
                .tooltip("Lumi Assistant")
                .menu(&menu)
                .on_menu_event(move |app, event| match event.id.as_ref() {
                    "open_hub" => {
                        if let Some(hub) = app.get_webview_window("hub") {
                            let _ = hub.show();
                            let _ = hub.unminimize();
                            let _ = hub.set_focus();
                        }
                    }
                    "speak" => {
                        let _ = app.emit("trigger-voice", ());
                    }
                    "quit" => {
                        wa_quit.stop();
                        app.exit(0);
                    }
                    _ => {}
                })
                .on_tray_icon_event(|tray, event| {
                    if let TrayIconEvent::Click {
                        button: MouseButton::Left,
                        button_state: MouseButtonState::Up,
                        ..
                    } = event
                    {
                        let app = tray.app_handle();
                        if let Some(hub) = app.get_webview_window("hub") {
                            let _ = hub.show();
                            let _ = hub.unminimize();
                            let _ = hub.set_focus();
                        }
                    }
                })
                .build(app)?;

            spawn_background_services(
                handle,
                settings_arc.clone(),
                whatsapp_arc.clone(),
                busy_arc.clone(),
                speaking_arc.clone(),
                history_arc.clone(),
            );

            Ok(())
        })
        .invoke_handler(tauri::generate_handler![
            get_settings,
            save_settings,
            send_message,
            start_voice_input,
            stop_voice,
            open_hub,
            hide_hub,
            open_external_url,
            spotify_action,
            resize_island,
            set_island_visible,
            set_mood_broadcast,
            get_pc_stats,
            get_connections_status,
            whatsapp_get_qr,
            whatsapp_send_test,
            spotify_connect,
            spotify_disconnect,
            check_github_updates,
            get_mobile_server_info,
            smart_home_discover_tuya,
            test_tts_voice,
            fetch_el_voices,
        ])
        .run(tauri::generate_context!())
        .expect("error while running Lumi");
}
