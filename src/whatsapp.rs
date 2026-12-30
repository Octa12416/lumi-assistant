use crate::settings::base_dir;
use crate::voice::transcribe_wav_google;
use base64::Engine;
use once_cell::sync::Lazy;
use regex::Regex;
use std::collections::HashSet;
use std::fs;
use std::os::windows::process::CommandExt;
use std::path::PathBuf;
use std::process::{Child, Command, Stdio};
use std::sync::{Arc, Mutex};
use std::time::Duration;

const CREATE_NO_WINDOW: u32 = 0x08000000;
const GOWA_PORT: u16 = 3741;
const WEBHOOK_PORT: u16 = 3742;
const GOWA_BASE: &str = "http://127.0.0.1:3741";
const DEVICE_ID: &str = "lumi";
const REPLY_PREFIX: &str = "✨ Lumi:";

static WAKE_WA_RE: Lazy<Regex> =
    Lazy::new(|| Regex::new(r"(?is)^(?:/?lumi)\b[\s,.:;-]*(.*)$").unwrap());

pub struct WhatsAppBridge {
    proc_child: Mutex<Option<Child>>,
    my_jid: Mutex<String>,
    seen_ids: Mutex<HashSet<String>>,
    running: Mutex<bool>,
}

impl WhatsAppBridge {
    pub fn new() -> Arc<Self> {
        Arc::new(Self {
            proc_child: Mutex::new(None),
            my_jid: Mutex::new(String::new()),
            seen_ids: Mutex::new(HashSet::new()),
            running: Mutex::new(false),
        })
    }

    pub fn whatsapp_dir(&self) -> PathBuf {
        base_dir().join("whatsapp_data")
    }

    pub fn gowa_exe(&self) -> PathBuf {
        self.whatsapp_dir().join("gowa.exe")
    }

    pub fn is_available(&self) -> bool {
        self.gowa_exe().exists()
    }

    pub fn start<F>(self: &Arc<Self>, on_remote_cmd: F)
    where
        F: Fn(String) -> String + Send + Sync + 'static,
    {
        if !self.is_available() {
            return;
        }
        {
            let mut r = self.running.lock().unwrap();
            if *r {
                return;
            }
            *r = true;
        }
        self.start_webhook_server(Arc::new(on_remote_cmd));
        self.start_gowa();
    }

    pub fn stop(&self) {
        if let Ok(mut r) = self.running.lock() {
            *r = false;
        }
        if let Ok(mut g) = self.proc_child.lock() {
            if let Some(ref mut child) = *g {
                let _ = child.kill();
            }
            *g = None;
        }
    }

    fn ping_gowa(&self) -> bool {
        reqwest::blocking::Client::builder()
            .timeout(Duration::from_millis(1500))
            .build()
            .ok()
            .and_then(|c| c.get(format!("{GOWA_BASE}/app/devices")).send().ok())
            .map(|r| r.status().is_success())
            .unwrap_or(false)
    }

    fn start_gowa(self: &Arc<Self>) {
        if self.ping_gowa() {
            self.refresh_my_jid();
            return;
        }
        let dir = self.whatsapp_dir();
        let _ = fs::create_dir_all(&dir);
        let webhook = format!("http://127.0.0.1:{WEBHOOK_PORT}/webhook");
        if let Ok(child) = Command::new(self.gowa_exe())
            .args([
                "rest",
                "-p",
                &GOWA_PORT.to_string(),
                "--webhook",
                &webhook,
                "--webhook-events",
                "message",
                "--webhook-ignore-jids",
                "@g.us",
                "--auto-mark-read=false",
            ])
            .current_dir(&dir)
            .env("APP_HOST", "127.0.0.1")
            .stdout(Stdio::null())
            .stderr(Stdio::null())
            .creation_flags(CREATE_NO_WINDOW)
            .spawn()
        {
            if let Ok(mut g) = self.proc_child.lock() {
                *g = Some(child);
            }
            let me = self.clone();
            std::thread::spawn(move || {
                for _ in 0..25 {
                    if me.ping_gowa() {
                        me.refresh_my_jid();
                        return;
                    }
                    std::thread::sleep(Duration::from_millis(400));
                }
            });
        }
    }

    fn get_json(&self, path: &str) -> Result<serde_json::Value, String> {
        let client = reqwest::blocking::Client::builder()
            .timeout(Duration::from_secs(8))
            .build()
            .map_err(|e| e.to_string())?;
        let resp = client
            .get(format!("{GOWA_BASE}{path}"))
            .header("Accept", "application/json")
            .header("X-Device-Id", DEVICE_ID)
            .send()
            .map_err(|e| e.to_string())?;
        resp.json().map_err(|e| e.to_string())
    }

    fn post_json(&self, path: &str, payload: serde_json::Value) -> Result<serde_json::Value, String> {
        let client = reqwest::blocking::Client::builder()
            .timeout(Duration::from_secs(12))
            .build()
            .map_err(|e| e.to_string())?;
        let resp = client
            .post(format!("{GOWA_BASE}{path}"))
            .header("Accept", "application/json")
            .header("X-Device-Id", DEVICE_ID)
            .json(&payload)
            .send()
            .map_err(|e| e.to_string())?;
        resp.json().map_err(|e| e.to_string())
    }

    pub fn refresh_my_jid(&self) -> String {
        if let Ok(data) = self.get_json("/devices") {
            let list = data["results"]["data"]
                .as_array()
                .or_else(|| data["results"].as_array());
            if let Some(arr) = list {
                for item in arr {
                    if let Some(id) = item["id"].as_str() {
                        if id != DEVICE_ID {
                            continue;
                        }
                    }
                    let jid = item["jid"]
                        .as_str()
                        .or_else(|| item["device"].as_str())
                        .unwrap_or("");
                    let state = item["state"].as_str().unwrap_or("").to_lowercase();
                    if !jid.is_empty() && matches!(state.as_str(), "logged_in" | "connected" | "") {
                        let clean = if let Some((u, d)) = jid.split_once('@') {
                            let u_clean = u.split(':').next().unwrap_or(u);
                            format!("{u_clean}@{d}")
                        } else {
                            jid.to_string()
                        };
                        if let Ok(mut g) = self.my_jid.lock() {
                            *g = clean.clone();
                        }
                        return clean;
                    }
                }
            }
        }
        self.my_jid.lock().map(|g| g.clone()).unwrap_or_default()
    }

    pub fn is_connected(&self) -> bool {
        !self.refresh_my_jid().is_empty()
    }

    pub fn get_qr_data_url(self: &Arc<Self>) -> (Option<String>, String) {
        if !self.is_available() {
            return (None, "No se encontró whatsapp_data/gowa.exe.".into());
        }
        if !self.ping_gowa() {
            self.start_gowa();
            std::thread::sleep(Duration::from_millis(1500));
        }
        let _ = self.post_json("/devices", serde_json::json!({"device_id": DEVICE_ID}));
        match self.get_json(&format!("/devices/{DEVICE_ID}/login")) {
            Ok(data) => {
                if let Some(link) = data["results"]["qr_link"].as_str() {
                    let full = if link.starts_with('/') {
                        format!("{GOWA_BASE}{link}")
                    } else {
                        link.to_string()
                    };
                    if let Ok(resp) = reqwest::blocking::get(&full) {
                        if let Ok(bytes) = resp.bytes() {
                            let b64 = base64::engine::general_purpose::STANDARD.encode(&bytes);
                            return (
                                Some(format!("data:image/png;base64,{b64}")),
                                "Escaneá este QR en WhatsApp → Dispositivos vinculados".into(),
                            );
                        }
                    }
                }
                if self.is_connected() {
                    return (None, "✓ Tu WhatsApp ya está vinculado.".into());
                }
                (
                    None,
                    data["message"]
                        .as_str()
                        .unwrap_or("No se pudo generar el QR todavía.")
                        .to_string(),
                )
            }
            Err(_) => {
                if self.is_connected() {
                    (None, "✓ Tu WhatsApp ya está vinculado.".into())
                } else {
                    (None, "Esperando a GOWA...".into())
                }
            }
        }
    }

    pub fn send_to_self(&self, text: &str) -> (bool, String) {
        if !self.is_available() {
            return (
                false,
                "Todavía no tengo configurado WhatsApp en esta PC. Para conectarlo, colocá gowa.exe dentro de la carpeta whatsapp_data, reiniciá Lumi y vinculalo desde ⚙️ Config → 🔌 Conexiones → 💬 WhatsApp → Vincular QR."
                    .into(),
            );
        }
        let jid = self.refresh_my_jid();
        if jid.is_empty() {
            return (
                false,
                "Todavía no tengo vinculado tu WhatsApp. Para conectarlo: abrí ⚙️ Config → 🔌 Conexiones → 💬 WhatsApp → 'Vincular QR', y escaneá el código desde WhatsApp en tu teléfono → Dispositivos vinculados."
                    .into(),
            );
        }
        let body = if text.starts_with(REPLY_PREFIX) {
            text.to_string()
        } else {
            format!("{REPLY_PREFIX}\n{text}")
        };
        match self.post_json(
            "/send/message",
            serde_json::json!({"phone": jid, "message": body}),
        ) {
            Ok(_) => (true, "Listo, te lo mandé a tu WhatsApp.".into()),
            Err(e) => (false, format!("No pude enviarlo a WhatsApp ({e}).")),
        }
    }

    fn start_webhook_server(
        self: &Arc<Self>,
        on_cmd: Arc<dyn Fn(String) -> String + Send + Sync + 'static>,
    ) {
        let me = self.clone();
        std::thread::spawn(move || {
            let Ok(server) = tiny_http::Server::http(format!("127.0.0.1:{WEBHOOK_PORT}")) else {
                return;
            };
            for mut req in server.incoming_requests() {
                let mut body = String::new();
                let _ = req.as_reader().read_to_string(&mut body);
                let _ = req.respond(tiny_http::Response::from_string("ok"));
                if let Ok(val) = serde_json::from_str::<serde_json::Value>(&body) {
                    let me2 = me.clone();
                    let cb = on_cmd.clone();
                    std::thread::spawn(move || me2.handle_webhook(val, cb));
                }
            }
        });
    }

    fn find_audio_path(&self, data: &serde_json::Value) -> Option<String> {
        let p = data.get("payload").unwrap_or(data);
        let mut cands = Vec::new();
        for key in ["audio", "voice", "ptt", "media", "file"] {
            if let Some(s) = p[key].as_str() {
                cands.push(s.trim().to_string());
            } else if let Some(obj) = p[key].as_object() {
                for sub in ["path", "file_path", "media_path", "url", "filename"] {
                    if let Some(sv) = obj.get(sub).and_then(|v| v.as_str()) {
                        cands.push(sv.trim().to_string());
                    }
                }
            }
        }
        for key in ["media_path", "file_path", "path"] {
            if let Some(s) = p[key].as_str() {
                cands.push(s.trim().to_string());
            }
        }
        for c in cands {
            if c.is_empty() {
                continue;
            }
            let low = c.to_lowercase();
            if low.ends_with(".ogg")
                || low.ends_with(".opus")
                || low.ends_with(".mp3")
                || low.ends_with(".m4a")
                || low.ends_with(".wav")
                || low.contains("audio")
                || low.contains("media")
            {
                let pb = PathBuf::from(&c);
                if pb.is_absolute() && pb.exists() {
                    return Some(c);
                }
                let rel = self.whatsapp_dir().join(c.trim_start_matches(&['/', '\\'][..]));
                if rel.exists() {
                    return Some(rel.to_string_lossy().to_string());
                }
                if c.starts_with("http://") || c.starts_with("https://") {
                    return Some(c);
                }
                if c.starts_with("/statics/") {
                    return Some(format!("{GOWA_BASE}{c}"));
                }
            }
        }
        None
    }

    fn transcribe_whatsapp_audio(&self, src: &str) -> String {
        // Convert .ogg/Opus to 16kHz mono WAV using ffmpeg if installed, or read WAV directly
        let tmp_wav = std::env::temp_dir().join(format!("lumi_wa_{}.wav", uuid::Uuid::new_v4().simple()));
        let ok = Command::new("ffmpeg")
            .args([
                "-y",
                "-i",
                src,
                "-ar",
                "16000",
                "-ac",
                "1",
                tmp_wav.to_str().unwrap_or(""),
            ])
            .creation_flags(CREATE_NO_WINDOW)
            .output()
            .map(|o| o.status.success())
            .unwrap_or(false);

        let result = if ok {
            fs::read(&tmp_wav)
                .map(|b| transcribe_wav_google(b, "es-AR"))
                .unwrap_or_default()
        } else {
            String::new()
        };
        let _ = fs::remove_file(&tmp_wav);
        result
    }

    fn handle_webhook(
        &self,
        data: serde_json::Value,
        on_cmd: Arc<dyn Fn(String) -> String + Send + Sync + 'static>,
    ) {
        if self.my_jid.lock().map(|g| g.is_empty()).unwrap_or(true) {
            self.refresh_my_jid();
        }
        let p = data.get("payload").unwrap_or(&data);
        let msg_id = p["id"]
            .as_str()
            .or_else(|| data["id"].as_str())
            .unwrap_or("")
            .to_string();
        let chat_jid = p["chat_id"]
            .as_str()
            .or_else(|| p["from"].as_str())
            .or_else(|| data["from"].as_str())
            .unwrap_or("")
            .to_string();
        let sender_jid = p["sender_id"]
            .as_str()
            .or_else(|| p["from"].as_str())
            .unwrap_or("");
        let mut from_me = p["from_me"].as_bool().unwrap_or(false)
            || p["is_from_me"].as_bool().unwrap_or(false)
            || data["from_me"].as_bool().unwrap_or(false);

        let mut text = p["body"]
            .as_str()
            .or_else(|| p["text"].as_str())
            .or_else(|| p["message"]["text"].as_str())
            .or_else(|| p["message"]["conversation"].as_str())
            .or_else(|| p["message"]["caption"].as_str())
            .or_else(|| p["message"].as_str())
            .unwrap_or("")
            .trim()
            .to_string();

        let my_jid = self.my_jid.lock().map(|g| g.clone()).unwrap_or_default();
        let my_num = my_jid.split('@').next().unwrap_or("");
        if !my_num.is_empty() && chat_jid.contains(my_num) && (from_me || sender_jid.contains(my_num)) {
            from_me = true;
        }

        let audio_path = self.find_audio_path(&data);
        if text.is_empty() && audio_path.is_none() {
            return;
        }
        if !msg_id.is_empty() {
            let mut seen = self.seen_ids.lock().unwrap();
            if !seen.insert(msg_id) {
                return;
            }
            if seen.len() > 200 {
                seen.clear();
            }
        }
        if chat_jid.contains("@g.us") || text.starts_with(REPLY_PREFIX) {
            return;
        }
        if !from_me && (my_num.is_empty() || !chat_jid.contains(my_num)) {
            return;
        }

        if text.is_empty() {
            if let Some(ref ap) = audio_path {
                text = self.transcribe_whatsapp_audio(ap);
                if text.is_empty() {
                    let _ = self.send_to_self("No llegué a entender bien el audio, ¿me lo repetís?");
                    return;
                }
            }
        }

        let cmd = if let Some(cap) = WAKE_WA_RE.captures(&text) {
            let rest = cap[1].trim();
            if rest.is_empty() { text.clone() } else { rest.to_string() }
        } else {
            text.clone()
        };

        let reply = on_cmd(cmd);
        if !reply.is_empty() {
            let _ = self.send_to_self(&reply);
        }
    }
}
