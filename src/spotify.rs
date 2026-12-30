use base64::Engine;
use once_cell::sync::Lazy;
use serde::Serialize;
use std::collections::HashMap;
use std::sync::Mutex;
use windows::core::PWSTR;
use windows::Media::Control::{
    GlobalSystemMediaTransportControlsSessionManager,
    GlobalSystemMediaTransportControlsSessionPlaybackStatus,
};
use windows::Win32::Foundation::{BOOL, CloseHandle, HWND, LPARAM};
use windows::Win32::System::Threading::{
    OpenProcess, QueryFullProcessImageNameW, PROCESS_NAME_WIN32, PROCESS_QUERY_LIMITED_INFORMATION,
};
use windows::Win32::UI::Input::KeyboardAndMouse::{keybd_event, KEYEVENTF_KEYUP};
use windows::Win32::UI::WindowsAndMessaging::{
    EnumWindows, GetWindowTextLengthW, GetWindowTextW, GetWindowThreadProcessId, IsWindowVisible,
};

const VK_MEDIA_NEXT_TRACK: u8 = 0xB0;
const VK_MEDIA_PREV_TRACK: u8 = 0xB1;
const VK_MEDIA_PLAY_PAUSE: u8 = 0xB3;

static COVER_CACHE: Lazy<Mutex<HashMap<String, Option<String>>>> =
    Lazy::new(|| Mutex::new(HashMap::new()));

#[derive(Debug, Clone, Serialize)]
pub struct SpotifyTrack {
    pub artist: String,
    pub title: String,
    pub short_text: String,
    pub full_text: String,
    pub cover_data_url: Option<String>,
}

fn process_name(pid: u32) -> String {
    unsafe {
        let Ok(handle) = OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, false, pid) else {
            return String::new();
        };
        let mut buf = [0u16; 512];
        let mut size = buf.len() as u32;
        let ok = QueryFullProcessImageNameW(
            handle,
            PROCESS_NAME_WIN32,
            PWSTR(buf.as_mut_ptr()),
            &mut size,
        )
        .is_ok();
        let _ = CloseHandle(handle);
        if ok && size > 0 {
            let full = String::from_utf16_lossy(&buf[..size as usize]);
            return full
                .rsplit('\\')
                .next()
                .unwrap_or("")
                .to_lowercase();
        }
        String::new()
    }
}

unsafe extern "system" fn enum_cb(hwnd: HWND, lparam: LPARAM) -> BOOL {
    if !IsWindowVisible(hwnd).as_bool() {
        return BOOL(1);
    }
    let len = GetWindowTextLengthW(hwnd);
    if len <= 0 {
        return BOOL(1);
    }
    let mut pid: u32 = 0;
    GetWindowThreadProcessId(hwnd, Some(&mut pid));
    if process_name(pid) != "spotify.exe" {
        return BOOL(1);
    }

    let mut buf = vec![0u16; (len + 1) as usize];
    let copied = GetWindowTextW(hwnd, &mut buf);
    if copied <= 0 {
        return BOOL(1);
    }
    let title = String::from_utf16_lossy(&buf[..copied as usize]).trim().to_string();
    let low = title.to_lowercase();
    if matches!(
        low.as_str(),
        "" | "spotify" | "spotify free" | "spotify premium" | "advertisement"
    ) {
        return BOOL(1);
    }

    if let Some((artist, song)) = title.split_once(" - ") {
        let out = &mut *(lparam.0 as *mut Option<(String, String)>);
        *out = Some((artist.trim().to_string(), song.trim().to_string()));
        return BOOL(0);
    }
    BOOL(1)
}

pub fn get_spotify_track_raw() -> Option<(String, String)> {
    let mut found: Option<(String, String)> = None;
    unsafe {
        let ptr = &mut found as *mut Option<(String, String)> as isize;
        let _ = EnumWindows(Some(enum_cb), LPARAM(ptr));
    }
    found
}

pub fn fetch_cover_data_url(artist: &str, title: &str) -> Option<String> {
    let key = format!("{}||{}", artist.to_lowercase(), title.to_lowercase());
    if let Ok(cache) = COVER_CACHE.lock() {
        if let Some(cached) = cache.get(&key) {
            return cached.clone();
        }
    }

    let raw_query = format!("{artist} {title}");
    let query = urlencoding::encode(&raw_query);
    let url = format!("https://itunes.apple.com/search?term={query}&media=music&entity=song&limit=1");
    let client = reqwest::blocking::Client::builder()
        .timeout(std::time::Duration::from_secs(5))
        .user_agent("LumiAssistant/2.0")
        .build()
        .ok()?;

    let mut result: Option<String> = None;
    if let Ok(resp) = client.get(&url).send() {
        if let Ok(val) = resp.json::<serde_json::Value>() {
            if let Some(art_url) = val["results"][0]["artworkUrl100"].as_str() {
                let big = art_url.replace("100x100", "200x200");
                if let Ok(img_resp) = client.get(&big).send() {
                    if let Ok(bytes) = img_resp.bytes() {
                        let b64 = base64::engine::general_purpose::STANDARD.encode(&bytes);
                        result = Some(format!("data:image/jpeg;base64,{b64}"));
                    }
                }
            }
        }
    }

    if let Ok(mut cache) = COVER_CACHE.lock() {
        cache.insert(key, result.clone());
    }
    result
}

pub fn get_windows_media_raw() -> Option<(String, String)> {
    let manager = GlobalSystemMediaTransportControlsSessionManager::RequestAsync()
        .ok()?
        .get()
        .ok()?;
    let session = manager.GetCurrentSession().ok()?;
    let playback = session.GetPlaybackInfo().ok()?;
    let status = playback.PlaybackStatus().ok()?;
    if status != GlobalSystemMediaTransportControlsSessionPlaybackStatus::Playing {
        return None;
    }
    let props = session.TryGetMediaPropertiesAsync().ok()?.get().ok()?;
    let raw_title = props.Title().ok()?.to_string();
    let title = raw_title
        .trim()
        .trim_end_matches(" - YouTube")
        .trim_end_matches(" - YouTube Music")
        .trim()
        .to_string();
    if title.is_empty() {
        return None;
    }
    let mut artist = props
        .Artist()
        .ok()
        .map(|s| s.to_string().trim().to_string())
        .unwrap_or_default();
    if artist.is_empty() {
        if let Ok(app_id) = session.SourceAppUserModelId() {
            let low = app_id.to_string().to_lowercase();
            artist = if low.contains("spotify") {
                "Spotify".into()
            } else if low.contains("chrome") {
                "Chrome".into()
            } else if low.contains("msedge") || low.contains("edge") {
                "Edge".into()
            } else if low.contains("firefox") {
                "Firefox".into()
            } else if low.contains("apple") || low.contains("music") {
                "Apple Music".into()
            } else {
                "Media".into()
            };
        }
    }
    Some((artist, title))
}

fn build_track(artist: String, title: String, with_cover: bool) -> SpotifyTrack {
    let full_text = if artist.is_empty() {
        title.clone()
    } else {
        format!("{title} — {artist}")
    };
    let combined = if artist.is_empty() {
        title.clone()
    } else {
        format!("{title} · {artist}")
    };
    let short_text = if combined.chars().count() > 29 {
        let s: String = combined.chars().take(28).collect();
        format!("{s}…")
    } else {
        combined
    };
    let cover_data_url = if with_cover {
        fetch_cover_data_url(&artist, &title)
    } else {
        None
    };
    SpotifyTrack {
        artist,
        title,
        short_text,
        full_text,
        cover_data_url,
    }
}

pub fn get_spotify_track(with_cover: bool) -> Option<SpotifyTrack> {
    let (artist, title) = get_spotify_track_raw()?;
    Some(build_track(artist, title, with_cover))
}

pub fn get_active_media_track(with_cover: bool, use_universal_smtc: bool) -> Option<SpotifyTrack> {
    if use_universal_smtc {
        if let Some((artist, title)) = get_windows_media_raw() {
            return Some(build_track(artist, title, with_cover));
        }
    }
    get_spotify_track(with_cover)
}

fn press_media_key(vk: u8) {
    unsafe {
        keybd_event(vk, 0, Default::default(), 0);
        keybd_event(vk, 0, KEYEVENTF_KEYUP, 0);
    }
}

pub fn play_pause() {
    press_media_key(VK_MEDIA_PLAY_PAUSE);
}

pub fn next_track() {
    press_media_key(VK_MEDIA_NEXT_TRACK);
}

pub fn prev_track() {
    press_media_key(VK_MEDIA_PREV_TRACK);
}

// --- SPOTIFY WEB API (OAUTH 2.0 PKCE + REPRODUCCIÓN REAL) ---

use crate::app_launcher::{open_in_chrome, shell_open};
use crate::pc_control::{normalize_str, similarity_ratio};
use crate::settings::LumiSettings;
use sha2::{Digest, Sha256};
use std::time::{Duration, SystemTime, UNIX_EPOCH};

const SPOTIFY_REDIRECT_URI: &str = "http://127.0.0.1:8888/callback";
const SPOTIFY_SCOPES: &str = "user-modify-playback-state user-read-playback-state user-read-currently-playing playlist-read-private playlist-read-collaborative user-library-read";

fn now_epoch_secs() -> i64 {
    SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .unwrap_or_default()
        .as_secs() as i64
}

pub fn is_spotify_account_connected(settings: &LumiSettings) -> bool {
    !settings.spotify_client_id.trim().is_empty()
        && (!settings.spotify_access_token.trim().is_empty()
            || !settings.spotify_refresh_token.trim().is_empty())
}

pub fn start_spotify_oauth(client_id: &str) -> Result<(String, String, i64), String> {
    let cid = client_id.trim();
    if cid.is_empty() {
        return Err("Pegá primero tu Spotify Client ID.".into());
    }
    let is_valid_cid = cid.len() == 32 && cid.chars().all(|c| c.is_ascii_hexdigit());
    if !is_valid_cid {
        return Err(
            "Ese no es un Client ID de Spotify (debe tener exactamente 32 letras/números sin prefijos como 'spak_'). Copialo desde Spotify Developer Dashboard → tu App → Settings → Client ID."
                .into(),
        );
    }

    // Generate PKCE verifier & challenge
    let verifier = format!(
        "{}{}",
        uuid::Uuid::new_v4().simple(),
        uuid::Uuid::new_v4().simple()
    );
    let mut hasher = Sha256::new();
    hasher.update(verifier.as_bytes());
    let challenge = base64::engine::general_purpose::URL_SAFE_NO_PAD.encode(hasher.finalize());

    let auth_url = format!(
        "https://accounts.spotify.com/authorize?response_type=code&client_id={}&scope={}&redirect_uri={}&code_challenge_method=S256&code_challenge={}",
        urlencoding::encode(cid),
        urlencoding::encode(SPOTIFY_SCOPES),
        urlencoding::encode(SPOTIFY_REDIRECT_URI),
        urlencoding::encode(&challenge)
    );

    let server = tiny_http::Server::http("127.0.0.1:8888")
        .map_err(|e| format!("No pude abrir el puerto local 8888 para Spotify ({e})."))?;

    let _ = open_in_chrome(Some(&auth_url));

    let deadline = std::time::Instant::now() + Duration::from_secs(120);
    let mut auth_code: Option<String> = None;

    while std::time::Instant::now() < deadline {
        if let Ok(Some(req)) = server.recv_timeout(Duration::from_millis(400)) {
            let url = req.url().to_string();
            if url.starts_with("/callback") {
                if let Some(q) = url.split_once('?').map(|(_, q)| q) {
                    for pair in q.split('&') {
                        if let Some((k, v)) = pair.split_once('=') {
                            if k == "code" {
                                auth_code = Some(
                                    urlencoding::decode(v)
                                        .map(|c| c.into_owned())
                                        .unwrap_or_else(|_| v.to_string()),
                                );
                            }
                        }
                    }
                }
                let html = if auth_code.is_some() {
                    "<html><body style='background:#0D0A09;color:#FFF7ED;font-family:Segoe UI,sans-serif;display:flex;align-items:center;justify-content:center;height:100vh;text-align:center'><div><h2 style='color:#FB923C'>¡Spotify conectado con Lumi!</h2><p>Ya podés cerrar esta pestaña y pedirle música a Lumi.</p></div></body></html>"
                } else {
                    "<html><body style='background:#0D0A09;color:#F87171;font-family:Segoe UI,sans-serif;display:flex;align-items:center;justify-content:center;height:100vh'><h2>Autorización cancelada.</h2></body></html>"
                };
                let resp = tiny_http::Response::from_string(html).with_header(
                    tiny_http::Header::from_bytes(&b"Content-Type"[..], &b"text/html; charset=utf-8"[..]).unwrap(),
                );
                let _ = req.respond(resp);
                break;
            }
        }
    }

    let code = auth_code.ok_or_else(|| "No se completó la autorización en Spotify (tiempo agotado).".to_string())?;

    let client = reqwest::blocking::Client::builder()
        .timeout(Duration::from_secs(12))
        .build()
        .map_err(|e| e.to_string())?;

    let resp = client
        .post("https://accounts.spotify.com/api/token")
        .form(&[
            ("grant_type", "authorization_code"),
            ("code", code.as_str()),
            ("redirect_uri", SPOTIFY_REDIRECT_URI),
            ("client_id", cid),
            ("code_verifier", verifier.as_str()),
        ])
        .send()
        .map_err(|e| format!("Error pidiendo token a Spotify: {e}"))?;

    if !resp.status().is_success() {
        let err = resp.text().unwrap_or_default();
        return Err(format!("Spotify rechazó el token: {err}"));
    }

    let val: serde_json::Value = resp.json().map_err(|e| e.to_string())?;
    let access = val["access_token"]
        .as_str()
        .ok_or_else(|| "Spotify no devolvió access_token".to_string())?
        .to_string();
    let refresh = val["refresh_token"].as_str().unwrap_or("").to_string();
    let expires_in = val["expires_in"].as_i64().unwrap_or(3600);
    let expires_at = now_epoch_secs() + expires_in - 60;

    Ok((access, refresh, expires_at))
}

fn ensure_valid_token(settings: &mut LumiSettings) -> Result<String, String> {
    if !is_spotify_account_connected(settings) {
        return Err(
            "Todavía no tengo tu cuenta de Spotify conectada. Para conectarla: abrí ⚙️ Config → 🔌 Conexiones → 🎵 Spotify, creá una app gratis en https://developer.spotify.com/dashboard con Redirect URI http://127.0.0.1:8888/callback, pegá tu Client ID de 32 caracteres y tocá 'Conectar Spotify'."
                .into(),
        );
    }
    if !settings.spotify_access_token.is_empty() && now_epoch_secs() < settings.spotify_token_expires_at {
        return Ok(settings.spotify_access_token.clone());
    }
    if settings.spotify_refresh_token.is_empty() {
        return Err("Tu sesión de Spotify venció. Volvé a conectarlo en ⚙️ Config → 🔌 Conexiones.".into());
    }

    let client = reqwest::blocking::Client::builder()
        .timeout(Duration::from_secs(12))
        .build()
        .map_err(|e| e.to_string())?;
    let resp = client
        .post("https://accounts.spotify.com/api/token")
        .form(&[
            ("grant_type", "refresh_token"),
            ("refresh_token", settings.spotify_refresh_token.as_str()),
            ("client_id", settings.spotify_client_id.as_str()),
        ])
        .send()
        .map_err(|e| format!("Error renovando token de Spotify: {e}"))?;

    if !resp.status().is_success() {
        return Err("No pude renovar la sesión de Spotify. Volvé a conectarlo en ⚙️ Config.".into());
    }
    let val: serde_json::Value = resp.json().map_err(|e| e.to_string())?;
    let access = val["access_token"]
        .as_str()
        .ok_or_else(|| "No se recibió nuevo access_token".to_string())?
        .to_string();
    if let Some(new_ref) = val["refresh_token"].as_str() {
        if !new_ref.is_empty() {
            settings.spotify_refresh_token = new_ref.to_string();
        }
    }
    let expires_in = val["expires_in"].as_i64().unwrap_or(3600);
    settings.spotify_access_token = access.clone();
    settings.spotify_token_expires_at = now_epoch_secs() + expires_in - 60;
    let _ = settings.save();
    Ok(access)
}

fn find_active_device(client: &reqwest::blocking::Client, token: &str) -> Option<String> {
    let fetch = || -> Option<String> {
        let resp = client
            .get("https://api.spotify.com/v1/me/player/devices")
            .bearer_auth(token)
            .send()
            .ok()?;
        let val: serde_json::Value = resp.json().ok()?;
        let devices = val["devices"].as_array()?;
        if let Some(act) = devices.iter().find(|d| d["is_active"].as_bool() == Some(true)) {
            return act["id"].as_str().map(|s| s.to_string());
        }
        devices
            .iter()
            .find(|d| d["type"].as_str() == Some("Computer"))
            .or_else(|| devices.first())
            .and_then(|d| d["id"].as_str().map(|s| s.to_string()))
    };

    if let Some(id) = fetch() {
        return Some(id);
    }
    // Launch Spotify Desktop if no device is awake and wait briefly
    let _ = shell_open("spotify:");
    for _ in 0..6 {
        std::thread::sleep(Duration::from_millis(600));
        if let Some(id) = fetch() {
            return Some(id);
        }
    }
    None
}

pub fn spotify_set_mode(
    settings: &mut LumiSettings,
    shuffle: Option<bool>,
    repeat: Option<&str>,
) -> (bool, String) {
    let token = match ensure_valid_token(settings) {
        Ok(t) => t,
        Err(e) => return (false, e),
    };
    let Ok(client) = reqwest::blocking::Client::builder()
        .timeout(Duration::from_secs(10))
        .build()
    else {
        return (false, "Error creando cliente HTTP.".into());
    };
    let device_q = find_active_device(&client, &token)
        .map(|id| format!("&device_id={id}"))
        .unwrap_or_default();

    let mut msgs = Vec::new();
    if let Some(sh) = shuffle {
        let url = format!("https://api.spotify.com/v1/me/player/shuffle?state={sh}{device_q}");
        let _ = client.put(&url).bearer_auth(&token).header("Content-Length", "0").send();
        msgs.push(if sh { "modo aleatorio activado" } else { "modo en orden activado" });
    }
    if let Some(rep) = repeat {
        let r = match rep.to_lowercase().as_str() {
            "track" | "cancion" | "canción" => "track",
            "context" | "lista" | "playlist" | "album" => "context",
            _ => "off",
        };
        let url = format!("https://api.spotify.com/v1/me/player/repeat?state={r}{device_q}");
        let _ = client.put(&url).bearer_auth(&token).header("Content-Length", "0").send();
        msgs.push(match r {
            "track" => "repetir canción activado",
            "context" => "repetir lista activado",
            _ => "repetición desactivada",
        });
    }
    if msgs.is_empty() {
        (true, "Modo de Spotify actualizado.".into())
    } else {
        (true, format!("Spotify: {}.", msgs.join(", ")))
    }
}

pub fn spotify_play_query(
    settings: &mut LumiSettings,
    query: &str,
    kind: &str,
    shuffle: Option<bool>,
    repeat: Option<&str>,
) -> (bool, String) {
    let q = query.trim();
    if q.is_empty() {
        return (false, "No indicaste qué música o playlist reproducir.".into());
    }
    let token = match ensure_valid_token(settings) {
        Ok(t) => t,
        Err(e) => return (false, e),
    };
    let Ok(client) = reqwest::blocking::Client::builder()
        .timeout(Duration::from_secs(12))
        .build()
    else {
        return (false, "Error creando cliente HTTP.".into());
    };

    let Some(device_id) = find_active_device(&client, &token) else {
        return (false, "No encontré Spotify abierto en tu PC. Abrí Spotify un segundo y volvé a pedírmelo.".into());
    };

    let k = kind.trim().to_lowercase();
    let mut context_uri: Option<String> = None;
    let mut track_uri: Option<String> = None;
    let mut found_name = q.to_string();

    // 1. If playlist or auto, search user's OWN playlists first!
    if k == "playlist" || k == "auto" || k.is_empty() {
        if let Ok(resp) = client
            .get("https://api.spotify.com/v1/me/playlists?limit=50")
            .bearer_auth(&token)
            .send()
        {
            if let Ok(val) = resp.json::<serde_json::Value>() {
                if let Some(items) = val["items"].as_array() {
                    let q_norm = normalize_str(q);
                    let mut best: Option<(String, String, f32)> = None;
                    for it in items {
                        let name = it["name"].as_str().unwrap_or("");
                        let uri = it["uri"].as_str().unwrap_or("");
                        let nn = normalize_str(name);
                        if uri.is_empty() || nn.is_empty() {
                            continue;
                        }
                        let sc = if nn == q_norm {
                            1.0
                        } else if nn.contains(&q_norm) || q_norm.contains(&nn) {
                            0.88
                        } else {
                            similarity_ratio(&q_norm, &nn)
                        };
                        if best.as_ref().map(|b| sc > b.2).unwrap_or(true) {
                            best = Some((name.to_string(), uri.to_string(), sc));
                        }
                    }
                    let threshold = if k == "playlist" { 0.52 } else { 0.78 };
                    if let Some((name, uri, sc)) = best {
                        if sc >= threshold {
                            found_name = name;
                            context_uri = Some(uri);
                        }
                    }
                }
            }
        }
    }

    // 2. Otherwise search Spotify catalog
    if context_uri.is_none() && track_uri.is_none() {
        let search_type = match k.as_str() {
            "playlist" => "playlist",
            "artist" => "artist",
            "album" => "album",
            "track" => "track",
            _ => "track,playlist,artist",
        };
        let url = format!(
            "https://api.spotify.com/v1/search?q={}&type={}&limit=3",
            urlencoding::encode(q),
            search_type
        );
        if let Ok(resp) = client.get(&url).bearer_auth(&token).send() {
            if let Ok(val) = resp.json::<serde_json::Value>() {
                if k == "playlist" {
                    if let Some(it) = val["playlists"]["items"].as_array().and_then(|a| a.first()) {
                        context_uri = it["uri"].as_str().map(|s| s.to_string());
                        if let Some(n) = it["name"].as_str() { found_name = n.to_string(); }
                    }
                } else if k == "artist" {
                    if let Some(it) = val["artists"]["items"].as_array().and_then(|a| a.first()) {
                        context_uri = it["uri"].as_str().map(|s| s.to_string());
                        if let Some(n) = it["name"].as_str() { found_name = n.to_string(); }
                    }
                } else if k == "album" {
                    if let Some(it) = val["albums"]["items"].as_array().and_then(|a| a.first()) {
                        context_uri = it["uri"].as_str().map(|s| s.to_string());
                        if let Some(n) = it["name"].as_str() { found_name = n.to_string(); }
                    }
                } else if let Some(it) = val["tracks"]["items"].as_array().and_then(|a| a.first()) {
                    track_uri = it["uri"].as_str().map(|s| s.to_string());
                    if let Some(n) = it["name"].as_str() { found_name = n.to_string(); }
                } else if let Some(it) = val["playlists"]["items"].as_array().and_then(|a| a.first()) {
                    context_uri = it["uri"].as_str().map(|s| s.to_string());
                    if let Some(n) = it["name"].as_str() { found_name = n.to_string(); }
                }
            }
        }
    }

    if context_uri.is_none() && track_uri.is_none() {
        return (false, format!("No encontré '{q}' en Spotify."));
    }

    // Apply shuffle / repeat if requested
    if shuffle.is_some() || repeat.is_some() {
        let _ = spotify_set_mode(settings, shuffle, repeat);
    }

    let play_url = format!("https://api.spotify.com/v1/me/player/play?device_id={device_id}");
    let body = if let Some(curi) = context_uri {
        serde_json::json!({ "context_uri": curi })
    } else {
        serde_json::json!({ "uris": [track_uri.unwrap()] })
    };

    match client.put(&play_url).bearer_auth(&token).json(&body).send() {
        Ok(resp) if resp.status().is_success() => (true, format!("Reproduciendo {found_name} en Spotify.")),
        Ok(resp) => {
            let code = resp.status().as_u16();
            if code == 403 {
                (false, "Spotify API requiere Spotify Premium para iniciar reproducción remota.".into())
            } else {
                (false, format!("Spotify devolvió error HTTP {code} al reproducir."))
            }
        }
        Err(e) => (false, format!("Error conectando con Spotify: {e}")),
    }
}
