// Lightweight Rust LAN server for Lumi Mobile (installable PWA + authenticated REST API sharing the exact same Lumi Brain)
use crate::pc_control::{get_volume, system_cmd};
use crate::settings::LumiSettings;
use crate::smart_home::{control_smart_light, tuya_list_devices};
use crate::spotify::{get_spotify_track, next_track, play_pause, prev_track};
use crate::voice::synthesize_tts_mp3_bytes;
use base64::Engine;
use serde::Serialize;
use std::net::UdpSocket;
use std::sync::{Arc, Mutex};

const MOBILE_HTML: &str = include_str!("../ui/mobile.html");
const MASCOT_JS: &str = include_str!("../ui/mascot.js");
const ICON_ICO: &[u8] = include_bytes!("../icons/icon.ico");
const APK_DOWNLOAD_URL: &str = "https://github.com/Octa12416/lumi-assistant/releases/download/mobile-latest/LumiMobile.apk";

const PAIR_HTML: &str = r##"<!doctype html>
<html lang="es">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width,initial-scale=1.0" />
  <title>Conectar Lumi Mobile</title>
  <style>
    body{margin:0;min-height:100vh;display:flex;align-items:center;justify-content:center;padding:24px;
      background:radial-gradient(circle at 50% 25%,rgba(255,140,36,.22),transparent 60%),#07070B;
      color:#FFF4E8;font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,sans-serif;text-align:center}
    .card{max-width:380px;width:100%;padding:28px 22px;border-radius:26px;
      background:rgba(24,22,28,.82);border:1px solid rgba(255,140,36,.28);backdrop-filter:blur(18px)}
    h1{margin:0 0 8px;font-size:24px}
    p{margin:0 0 22px;font-size:14px;color:#B8B2AC;line-height:1.45}
    .btn{display:block;width:100%;box-sizing:border-box;padding:14px 18px;border-radius:16px;
      font-size:15px;font-weight:600;text-decoration:none;margin-bottom:10px}
    .primary{background:#FF8C24;color:#120D08}
    .secondary{background:rgba(255,255,255,.08);color:#FFF4E8;border:1px solid rgba(255,255,255,.14)}
    .link{display:inline-block;margin-top:8px;font-size:13px;color:#FF8C24;text-decoration:none}
  </style>
</head>
<body>
  <div class="card">
    <h1>✨ Lumi Mobile</h1>
    <p>Abriendo la app y conectando con tu PC... Si todavía no la instalaste, te llevamos directo a descargar el APK.</p>
    <a id="btnOpen" class="btn primary" href="#">🚀 Abrir Lumi Mobile</a>
    <a id="btnApk" class="btn secondary" href="https://github.com/Octa12416/lumi-assistant/releases/download/mobile-latest/LumiMobile.apk">📲 Descargar LumiMobile.apk</a>
    <a id="btnWeb" class="link" href="/">Abrir versión web en el navegador</a>
  </div>
  <script>
    const apkUrl = "https://github.com/Octa12416/lumi-assistant/releases/download/mobile-latest/LumiMobile.apk";
    const qs = location.search || "";
    const targetUrl = location.origin + "/" + qs;
    const isAndroid = /Android/i.test(navigator.userAgent);
    const intentUrl = "intent://connect?url=" + encodeURIComponent(targetUrl)
      + "#Intent;scheme=lumi;package=com.octavio.lumi;S.browser_fallback_url="
      + encodeURIComponent(apkUrl) + ";end";
    document.getElementById("btnOpen").href = isAndroid ? intentUrl : ("lumi://connect?url=" + encodeURIComponent(targetUrl));
    document.getElementById("btnWeb").href = targetUrl;
    if (isAndroid) {
      setTimeout(() => { window.location.href = intentUrl; }, 120);
    }
  </script>
</body>
</html>"##;

#[derive(Debug, Clone, Serialize)]
pub struct MobileServerInfo {
    pub enabled: bool,
    pub lan_ip: String,
    pub port: u16,
    pub url: String,
    pub pair_url: String,
    pub apk_url: String,
    pub token: String,
}

pub fn detect_lan_ip() -> String {
    if let Ok(sock) = UdpSocket::bind("0.0.0.0:0") {
        if sock.connect("8.8.8.8:80").is_ok() {
            if let Ok(addr) = sock.local_addr() {
                return addr.ip().to_string();
            }
        }
    }
    "127.0.0.1".into()
}

pub fn get_mobile_info(settings: &LumiSettings) -> MobileServerInfo {
    let ip = detect_lan_ip();
    let port = if settings.mobile_port == 0 { 3745 } else { settings.mobile_port };
    let token = settings.mobile_token.clone();
    let url = format!("http://{ip}:{port}/?t={token}");
    let pair_url = format!("http://{ip}:{port}/pair?t={token}");
    MobileServerInfo {
        enabled: settings.mobile_enabled,
        lan_ip: ip,
        port,
        url,
        pair_url,
        apk_url: APK_DOWNLOAD_URL.to_string(),
        token,
    }
}

fn header(k: &str, v: &str) -> tiny_http::Header {
    tiny_http::Header::from_bytes(k.as_bytes(), v.as_bytes()).unwrap()
}

fn respond_json(req: tiny_http::Request, status: u16, val: &serde_json::Value) {
    let body = serde_json::to_string(val).unwrap_or_else(|_| "{}".into());
    let resp = tiny_http::Response::from_string(body)
        .with_status_code(status)
        .with_header(header("Content-Type", "application/json; charset=utf-8"))
        .with_header(header("Access-Control-Allow-Origin", "*"));
    let _ = req.respond(resp);
}

fn extract_query_param(url: &str, key: &str) -> Option<String> {
    let q = url.split_once('?')?.1;
    for pair in q.split('&') {
        if let Some((k, v)) = pair.split_once('=') {
            if k == key {
                return Some(
                    urlencoding::decode(v)
                        .map(|c| c.into_owned())
                        .unwrap_or_else(|_| v.to_string()),
                );
            }
        }
    }
    None
}

fn check_auth(req: &tiny_http::Request, expected_token: &str) -> bool {
    if expected_token.trim().is_empty() {
        return true;
    }
    if let Some(t) = extract_query_param(req.url(), "t") {
        if t == expected_token {
            return true;
        }
    }
    for h in req.headers() {
        if h.field.equiv("X-Lumi-Token") && h.value.as_str() == expected_token {
            return true;
        }
    }
    false
}

pub fn start_mobile_server<FChat, FHist>(
    settings: Arc<Mutex<LumiSettings>>,
    on_chat: FChat,
    get_history: FHist,
) where
    FChat: Fn(String) -> String + Send + Sync + 'static,
    FHist: Fn() -> serde_json::Value + Send + Sync + 'static,
{
    let (enabled, port) = {
        let g = settings.lock().unwrap();
        (g.mobile_enabled, if g.mobile_port == 0 { 3745 } else { g.mobile_port })
    };
    if !enabled {
        return;
    }

    let on_chat = Arc::new(on_chat);
    let get_history = Arc::new(get_history);

    std::thread::spawn(move || {
        let bind_addr = format!("0.0.0.0:{port}");
        let Ok(server) = tiny_http::Server::http(&bind_addr) else {
            return;
        };

        for mut req in server.incoming_requests() {
            let url = req.url().to_string();
            let path = url.split('?').next().unwrap_or("/");
            let method = req.method().as_str().to_uppercase();

            // Static PWA assets (no token needed for manifest/icon/mascot.js)
            if method == "GET" && path == "/" {
                let resp = tiny_http::Response::from_string(MOBILE_HTML)
                    .with_header(header("Content-Type", "text/html; charset=utf-8"))
                    .with_header(header("Cache-Control", "no-cache"));
                let _ = req.respond(resp);
                continue;
            }
            if method == "GET" && path == "/pair" {
                let resp = tiny_http::Response::from_string(PAIR_HTML)
                    .with_header(header("Content-Type", "text/html; charset=utf-8"))
                    .with_header(header("Cache-Control", "no-cache"));
                let _ = req.respond(resp);
                continue;
            }
            if method == "GET" && path == "/mascot.js" {
                let resp = tiny_http::Response::from_string(MASCOT_JS)
                    .with_header(header("Content-Type", "application/javascript; charset=utf-8"));
                let _ = req.respond(resp);
                continue;
            }
            if method == "GET" && path == "/icon.ico" {
                let resp = tiny_http::Response::from_data(ICON_ICO.to_vec())
                    .with_header(header("Content-Type", "image/x-icon"));
                let _ = req.respond(resp);
                continue;
            }
            if method == "GET" && path == "/manifest.json" {
                let manifest = serde_json::json!({
                    "name": "Lumi Assistant",
                    "short_name": "Lumi",
                    "start_url": "/",
                    "display": "standalone",
                    "background_color": "#0D0A09",
                    "theme_color": "#FB923C",
                    "icons": [
                        { "src": "/icon.ico", "sizes": "128x128 64x64 32x32", "type": "image/x-icon" }
                    ]
                });
                respond_json(req, 200, &manifest);
                continue;
            }
            if method == "OPTIONS" {
                let resp = tiny_http::Response::from_string("")
                    .with_status_code(204)
                    .with_header(header("Access-Control-Allow-Origin", "*"))
                    .with_header(header("Access-Control-Allow-Headers", "Content-Type, X-Lumi-Token"))
                    .with_header(header("Access-Control-Allow-Methods", "GET, POST, OPTIONS"));
                let _ = req.respond(resp);
                continue;
            }

            // Authenticated API routes
            let cfg_snap = settings.lock().unwrap().clone();
            if !check_auth(&req, &cfg_snap.mobile_token) {
                respond_json(req, 401, &serde_json::json!({ "error": "Token inválido. Escaneá el QR desde Lumi en tu PC." }));
                continue;
            }

            if method == "GET" && path == "/api/state" {
                let track = get_spotify_track(false);
                let vol = get_volume().unwrap_or(0);
                let lights: Vec<String> = if cfg_snap.smart_home_provider == "smart_life" {
                    tuya_list_devices(&cfg_snap)
                        .map(|list| list.into_iter().map(|d| d.name).collect())
                        .unwrap_or_default()
                } else {
                    vec![]
                };
                let hist = get_history();
                respond_json(
                    req,
                    200,
                    &serde_json::json!({
                        "color": cfg_snap.lumi_color,
                        "traje": cfg_snap.lumi_traje,
                        "volume": vol,
                        "media": track.map(|t| t.short_text),
                        "lights": lights,
                        "smart_home": cfg_snap.smart_home_provider,
                        "history": hist,
                    }),
                );
                continue;
            }

            if method == "POST" && path == "/api/chat" {
                let mut body = String::new();
                let _ = req.as_reader().read_to_string(&mut body);
                let parsed = serde_json::from_str::<serde_json::Value>(&body).unwrap_or_default();
                let text = parsed["text"].as_str().unwrap_or("").trim().to_string();
                let want_audio = parsed["audio"].as_bool().unwrap_or(true);
                if text.is_empty() {
                    respond_json(req, 400, &serde_json::json!({ "error": "Mensaje vacío" }));
                    continue;
                }
                let chat_fn = on_chat.clone();
                let cfg_tts = cfg_snap.clone();
                std::thread::spawn(move || {
                    let reply = chat_fn(text);
                    let audio_b64 = if want_audio {
                        synthesize_tts_mp3_bytes(&reply, &cfg_tts)
                            .map(|b| base64::engine::general_purpose::STANDARD.encode(b))
                    } else {
                        None
                    };
                    respond_json(
                        req,
                        200,
                        &serde_json::json!({
                            "reply": reply,
                            "audio_b64": audio_b64,
                        }),
                    );
                });
                continue;
            }

            if method == "POST" && path == "/api/light" {
                let mut body = String::new();
                let _ = req.as_reader().read_to_string(&mut body);
                let parsed = serde_json::from_str::<serde_json::Value>(&body).unwrap_or_default();
                let name = parsed["name"].as_str().unwrap_or("todas").to_string();
                let on = parsed["on"].as_bool().unwrap_or(true);
                let cfg_l = cfg_snap.clone();
                std::thread::spawn(move || {
                    let (ok, msg) = control_smart_light(&cfg_l, &name, on);
                    respond_json(req, if ok { 200 } else { 400 }, &serde_json::json!({ "ok": ok, "message": msg }));
                });
                continue;
            }

            if method == "POST" && path == "/api/quick" {
                let mut body = String::new();
                let _ = req.as_reader().read_to_string(&mut body);
                let parsed = serde_json::from_str::<serde_json::Value>(&body).unwrap_or_default();
                let cmd = parsed["cmd"].as_str().unwrap_or("");
                let (ok, msg) = match cmd {
                    "media_play" => { play_pause(); (true, "Play/Pausa enviado.".into()) }
                    "media_next" => { next_track(); (true, "Siguiente pista.".into()) }
                    "media_prev" => { prev_track(); (true, "Pista anterior.".into()) }
                    "screen_off" => system_cmd("screen_off"),
                    "screen_on" => system_cmd("screen_on"),
                    "lock_pc" => system_cmd("lock_pc"),
                    _ => (false, "Comando desconocido.".into()),
                };
                respond_json(req, 200, &serde_json::json!({ "ok": ok, "message": msg }));
                continue;
            }

            respond_json(req, 404, &serde_json::json!({ "error": "Not found" }));
        }
    });
}
