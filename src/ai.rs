use crate::app_launcher::installed_apps_summary;
use crate::pc_control::get_volume;
use crate::settings::LumiSettings;
use crate::spotify::{get_spotify_track, is_spotify_account_connected};
use chrono::{Duration as ChronoDur, Local};
use once_cell::sync::Lazy;
use regex::Regex;
use serde::Serialize;
use std::collections::HashSet;
use std::os::windows::process::CommandExt;
use std::path::Path;
use std::process::Command;
use std::sync::Mutex;
use std::time::{Duration, Instant};

const CREATE_NO_WINDOW: u32 = 0x08000000;

static MD_LINK_RE: Lazy<Regex> =
    Lazy::new(|| Regex::new(r"\[([^\]]+)\]\((https?://[^)\s]+)\)").unwrap());
static RAW_URL_RE: Lazy<Regex> =
    Lazy::new(|| Regex::new(r#"(?i)(https?://[^\s<>()"'\]]+|www\.[^\s<>()"'\]]+)"#).unwrap());

static CAL_CACHE: Lazy<Mutex<(String, Option<Instant>)>> =
    Lazy::new(|| Mutex::new((String::new(), None)));
static MEMORY_TURNS: Lazy<Mutex<Vec<(String, String)>>> = Lazy::new(|| Mutex::new(Vec::new()));

#[derive(Debug, Clone, Serialize)]
pub struct DetectedLink {
    pub label: String,
    pub url: String,
}

pub fn extract_links(text: &str) -> Vec<DetectedLink> {
    let mut links = Vec::new();
    let mut seen = HashSet::new();

    for cap in MD_LINK_RE.captures_iter(text) {
        let label = cap[1].trim().to_string();
        let url = cap[2].trim_end_matches(&['.', ',', ';', ':', '!', '?'][..]).to_string();
        if seen.insert(url.clone()) {
            links.push(DetectedLink { label, url });
        }
    }

    for mat in RAW_URL_RE.find_iter(text) {
        let raw = mat
            .as_str()
            .trim_end_matches(&['.', ',', ';', ':', '!', '?', ')', ']', '}'][..]);
        let full = if raw.to_lowercase().starts_with("http") {
            raw.to_string()
        } else {
            format!("https://{raw}")
        };
        if seen.insert(full.clone()) {
            let short = full
                .trim_start_matches("https://")
                .trim_start_matches("http://")
                .trim_start_matches("www.");
            let label = if short.chars().count() > 34 {
                let s: String = short.chars().take(33).collect();
                format!("{s}…")
            } else {
                short.to_string()
            };
            links.push(DetectedLink { label, url: full });
        }
    }

    links
}

pub fn record_memory_turn(prompt: &str, response: &str) {
    if let Ok(mut mem) = MEMORY_TURNS.lock() {
        mem.push((prompt.to_string(), response.to_string()));
        if mem.len() > 6 {
            let drain = mem.len() - 6;
            mem.drain(0..drain);
        }
    }
}

fn find_gcalendar_cmd() -> Option<String> {
    let home = std::env::var("USERPROFILE").unwrap_or_default();
    let script = format!(
        r"{home}\.gemini\config\plugins\gcalendar\skills\gcalendar\scripts\gcalendar.cmd"
    );
    if Path::new(&script).exists() {
        return Some(script);
    }
    if Command::new("where")
        .arg("gcalendar")
        .creation_flags(CREATE_NO_WINDOW)
        .output()
        .map(|o| o.status.success())
        .unwrap_or(false)
    {
        return Some("gcalendar".into());
    }
    None
}

pub fn is_gcalendar_connected() -> bool {
    let home = std::env::var("USERPROFILE").unwrap_or_default();
    let tok = format!(r"{home}\.gemini\antigravity\plugin_data\gcalendar\token.json");
    Path::new(&tok).exists()
}

pub fn refresh_calendar_context(force: bool) -> String {
    if !force {
        if let Ok(guard) = CAL_CACHE.lock() {
            if !guard.0.is_empty() {
                if let Some(ts) = guard.1 {
                    if ts.elapsed() < Duration::from_secs(300) {
                        return guard.0.clone();
                    }
                }
            }
        }
    }

    let Some(gcal_cmd) = find_gcalendar_cmd() else {
        return CAL_CACHE.lock().map(|g| g.0.clone()).unwrap_or_default();
    };
    let home = std::env::var("USERPROFILE").unwrap_or_default();
    let app_data = format!(r"{home}\.gemini\antigravity");

    let cals_res = Command::new("cmd")
        .args(["/C", &gcal_cmd, "readonly", "calendars", "--json"])
        .env("ANTIGRAVITY_APP_DATA_DIR", &app_data)
        .creation_flags(CREATE_NO_WINDOW)
        .output();

    let mut calendars: Vec<(String, String)> = Vec::new();
    if let Ok(out) = cals_res {
        if out.status.success() {
            if let Ok(serde_json::Value::Array(arr)) =
                serde_json::from_slice::<serde_json::Value>(&out.stdout)
            {
                let mut had_holiday = false;
                for c in arr {
                    let cid = c["id"].as_str().unwrap_or("").to_string();
                    if cid.is_empty() || c["selected"].as_bool() == Some(false) {
                        continue;
                    }
                    if cid.contains("#holiday@") {
                        if had_holiday {
                            continue;
                        }
                        had_holiday = true;
                    }
                    let name = c["summaryOverride"]
                        .as_str()
                        .or_else(|| c["summary"].as_str())
                        .unwrap_or("Calendario")
                        .trim();
                    let clean = if name.starts_with("http") { "Externo" } else { name };
                    calendars.push((cid, clean.to_string()));
                }
            }
        }
    }
    if calendars.is_empty() {
        calendars.push(("primary".into(), "Principal".into()));
    }

    let now = Local::now();
    let start_iso = now.format("%Y-%m-%dT00:00:00%:z").to_string();
    let end_iso = (now + ChronoDur::days(7))
        .format("%Y-%m-%dT23:59:00%:z")
        .to_string();

    let mut handles = Vec::new();
    for (cid, cname) in calendars {
        let gcmd = gcal_cmd.clone();
        let adata = app_data.clone();
        let s_iso = start_iso.clone();
        let e_iso = end_iso.clone();
        handles.push(std::thread::spawn(move || {
            let mut batch = Vec::new();
            let Ok(r) = Command::new("cmd")
                .args([
                    "/C", &gcmd, "readonly", "events", "--cal", &cid, "--start", &s_iso, "--end",
                    &e_iso, "--max", "12", "--json",
                ])
                .env("ANTIGRAVITY_APP_DATA_DIR", &adata)
                .creation_flags(CREATE_NO_WINDOW)
                .output()
            else {
                return batch;
            };
            if !r.status.success() {
                return batch;
            }
            if let Ok(serde_json::Value::Array(evs)) =
                serde_json::from_slice::<serde_json::Value>(&r.stdout)
            {
                for ev in evs {
                    let when = ev["start"]["dateTime"]
                        .as_str()
                        .or_else(|| ev["start"]["date"].as_str())
                        .unwrap_or("")
                        .to_string();
                    let title = ev["summary"].as_str().unwrap_or("").to_string();
                    let link = ev["htmlLink"].as_str().unwrap_or("").to_string();
                    batch.push((when, cname.clone(), title, link));
                }
            }
            batch
        }));
    }

    let mut events = Vec::new();
    for h in handles {
        if let Ok(b) = h.join() {
            events.extend(b);
        }
    }
    events.sort_by(|a, b| a.0.cmp(&b.0));

    let mut seen = HashSet::new();
    let mut lines = Vec::new();
    for (when, cname, title, link) in events {
        let short_when: String = when.chars().take(16).collect();
        let key = (title.to_lowercase(), short_when.clone());
        if seen.insert(key) {
            lines.push(format!("- {short_when} | [{cname}] {title} | {link}"));
            if lines.len() >= 40 {
                break;
            }
        }
    }

    let result = if lines.is_empty() {
        "(Sin eventos en los próximos 7 días)".into()
    } else {
        lines.join("\n")
    };

    if let Ok(mut guard) = CAL_CACHE.lock() {
        *guard = (result.clone(), Some(Instant::now()));
    }
    result
}

fn build_system_prompt(settings: &LumiSettings) -> String {
    let now_str = Local::now().format("%Y-%m-%d %H:%M (%A)").to_string();
    let cal_txt = {
        let c = refresh_calendar_context(false);
        if c.is_empty() { "(Sin calendario conectado)".into() } else { c }
    };
    let spotify_str = get_spotify_track(false)
        .map(|t| t.full_text)
        .unwrap_or_else(|| "Nada reproduciéndose".into());
    let vol_str = get_volume()
        .map(|v| format!("{v}%"))
        .unwrap_or_else(|| "desconocido".into());
    let apps_txt = installed_apps_summary(50);
    let sp_conn = if is_spotify_account_connected(settings) { "conectado" } else { "NO conectado" };
    let cal_conn = if is_gcalendar_connected() { "conectado" } else { "NO conectado" };

    format!(
        r#"Sos Lumi, un compañero virtual inteligente, cercano y natural que vive en el escritorio Windows del usuario.
Fecha y hora actual: {now_str}
Estado actual de Lumi: color={color}, traje={traje}, modo_pill={pill}, wake_word_activo={wake}, hover_para_abrir={hover}, leer_respuestas={leer}, proveedor_voz={pvoz}, voz_neural={vneu}, velocidad_voz={vel}
Conexiones: Spotify={sp_conn} | Google Calendar={cal_conn}
Volumen actual de Windows: {vol_str} | Spotify ahora: {spotify_str}
Algunas apps y juegos instalados en esta PC: {apps_txt}

Eventos reales de TODOS los calendarios de Google del usuario (próximos 7 días):
{cal_txt}

REGLAS IMPORTANTES:
- Respondé en español rioplatense natural (voseo), cálido y conciso (1 a 3 frases), entendiendo sinónimos, contexto y lunfardo.
- Si te preguntan algo puntual del calendario (ej. "qué morfo hoy", "qué tengo de trabajo"), respondé SOLO eso puntual, no todo el día. Si piden todo el día/agenda, ahí sí listá todo.
- Si el usuario te pide algo de una conexión que NO está conectada (ej. Spotify, WhatsApp o Google Calendar), NO inventes que lo hiciste: explicale claramente paso a paso cómo conectarla desde ⚙️ Config → 🔌 Conexiones (para Spotify: crear app en https://developer.spotify.com/dashboard con Redirect URI http://127.0.0.1:8888/callback, pegar el Client ID de 32 caracteres y tocar Conectar Spotify; para WhatsApp: ir a ⚙️ Config → 🔌 Conexiones → 💬 WhatsApp → Vincular QR y escanearlo desde Dispositivos vinculados; para Google Calendar: vincular la cuenta de Google Calendar).
- SÍ tenés permiso total para abrir, cerrar, INSTALAR y DESINSTALAR cualquier programa o juego, cerrar pestañas/ventanas, controlar el volumen de Windows, abrir carpetas, ejecutar tareas de Windows con PowerShell, controlar Spotify, hacer búsquedas en segundo plano en tu propio espacio de trabajo invisible SIN abrir Chrome encima del escritorio del usuario, y controlar el mouse/teclado visualmente en pantalla cuando el usuario te lo pida.
- REGLA DE ESCRITORIO PROPIO vs ESCRITORIO DEL USUARIO:
  * Si el usuario te PREGUNTA algo que requiere investigar en internet, ver precios, clima, noticias, leer una web o consultar su calendario, hacelo en tu espacio invisible con `web_search` o `read_webpage` (NUNCA le abras Chrome encima si solo te preguntó algo).
  * Si el usuario te pide ABRIR algo en su PC, usá `open_app` / `open_chrome` / `youtube_play`.
  * Si el usuario te pide HACER CLIC o interactuar dentro de una app en su pantalla (ej. "abrí Antigravity y abrí un chat nuevo", "hacé clic en tal botón", "escribí X en esa ventana"), emití primero `open_app` si hace falta y luego `gui_task` con el objetivo exacto!
- Solo ejecutá acciones que el usuario te haya pedido (nunca hagas cosas destructivas por tu cuenta).
- NUNCA digas que hiciste una acción sin emitir la etiqueta [[ACTION:...]] correspondiente al final de tu respuesta.
- Nunca devuelvas URLs de 127.0.0.1 o localhost.

ACCIONES REALES QUE PODÉS EMITIR AL FINAL DE TU RESPUESTA:
- Investigar en internet en tu espacio invisible (SIN abrir ventanas en la PC del usuario): [[ACTION:{{"type":"web_search","query":"..."}}]]
- Leer una página web en tu espacio invisible (SIN abrir ventanas): [[ACTION:{{"type":"read_webpage","url":"https://..."}}]]
- Usar escritorios virtuales de Windows 11 (new, next, prev, close): [[ACTION:{{"type":"virtual_desktop","cmd":"new"}}]]
- Interactuar visualmente en la pantalla del usuario (ver pantalla, hacer clic, escribir, abrir un chat dentro de Antigravity/Discord/etc.): [[ACTION:{{"type":"gui_task","goal":"descripción exacta de lo que hay que hacer en pantalla"}}]]
- Escribir texto directo donde esté el cursor: [[ACTION:{{"type":"type_text","text":"...","enter":true}}]]
- Presionar un atajo de teclado (ej. "ctrl+n", "ctrl+l", "enter"): [[ACTION:{{"type":"press_key","keys":"ctrl+n"}}]]
- Prender o apagar luces de la casa (on: true para prender, false para apagar; name: nombre de la habitación o "todas"): [[ACTION:{{"type":"smart_light","name":"todas","on":false}}]]
- Abrir Google Chrome: [[ACTION:{{"type":"open_chrome"}}]]
- Abrir una web o búsqueda en Chrome: [[ACTION:{{"type":"open_url","url":"https://..."}}]]
- Abrir CUALQUIER programa o juego en Windows: [[ACTION:{{"type":"open_app","app":"Nombre del programa o juego"}}]]
- Cerrar CUALQUIER programa o juego abierto: [[ACTION:{{"type":"close_app","app":"Nombre del programa o juego"}}]]
- Instalar CUALQUIER programa en Windows (vía winget): [[ACTION:{{"type":"install_app","app":"Nombre del programa"}}]]
- Desinstalar CUALQUIER programa instalado en Windows: [[ACTION:{{"type":"uninstall_app","app":"Nombre del programa"}}]]
- Ejecutar una acción general de Windows con PowerShell: [[ACTION:{{"type":"run_powershell","command":"..."}}]]
- Poner el volumen de Windows en un porcentaje exacto (0..100): [[ACTION:{{"type":"volume_set","level":50}}]]
- Subir o bajar el volumen (ej. +15 o -15): [[ACTION:{{"type":"volume_change","delta":15}}]]
- Silenciar / desmutear Windows (true, false o null): [[ACTION:{{"type":"volume_mute","mute":true}}]]
- Control de ventanas/sistema (close_tab, close_window, show_desktop, switch_window, lock_pc, screen_off, screen_on, sleep_pc): [[ACTION:{{"type":"system_cmd","cmd":"close_tab"}}]]
- Abrir carpeta (descargas, documentos, escritorio, imagenes, musica, videos): [[ACTION:{{"type":"open_folder","folder":"descargas"}}]]
- Reproducir directamente un video en YouTube en Chrome (USÁ SIEMPRE ESTO cuando pidan poner/reproducir un video en YouTube, nunca una URL de búsqueda): [[ACTION:{{"type":"youtube_play","query":"nombre del video o artista"}}]]
- Reproducir música/playlist/artista/álbum DIRECTAMENTE en Spotify (kind: "playlist"|"track"|"artist"|"album"|"auto", shuffle: true|false|null, repeat: "off"|"track"|"context"|null): [[ACTION:{{"type":"spotify_play","query":"nombre de la lista o canción","kind":"auto","shuffle":null,"repeat":null}}]]
- Cambiar modo de reproducción de Spotify (aleatorio / en orden / repetir): [[ACTION:{{"type":"spotify_mode","shuffle":true,"repeat":"context"}}]]
- Controlar Spotify (play_pause, next, prev): [[ACTION:{{"type":"spotify_control","cmd":"play_pause"}}]]
- Enviar un mensaje/link/resumen al WhatsApp del usuario: [[ACTION:{{"type":"send_whatsapp","text":"..."}}]]
- Abrir la ventana de Configuración de Lumi: [[ACTION:{{"type":"open_config"}}]]
- Cambiar ajustes de Lumi: [[ACTION:{{"type":"set_config","changes":{{...}}}}]]
  Campos válidos: wake_word_activo (bool), hover_para_abrir (bool), leer_respuestas (bool), iniciar_con_windows (bool), ocultar_en_pantalla_completa (bool), mostrar_widget_musica (bool), modo_pill (lumi_y_hora|solo_lumi|solo_hora), lumi_color (naranja|dorado|rosa|violeta|celeste|menta), lumi_traje (ninguno|tematico|navidad|halloween|corona|lentes|auriculares|gorro_mago|moño|astronauta), proveedor_voz (edge|elevenlabs), voz_neural, velocidad_voz (-20..30)."#,
        color = settings.lumi_color,
        traje = settings.lumi_traje,
        pill = settings.modo_pill,
        wake = settings.wake_word_activo,
        hover = settings.hover_para_abrir,
        leer = settings.leer_respuestas,
        pvoz = settings.proveedor_voz,
        vneu = settings.voz_neural,
        vel = settings.velocidad_voz,
    )
}

fn call_gemini(prompt: &str, system_prompt: &str, api_key: &str, model: &str) -> Result<String, String> {
    let modelo = if model.trim().is_empty() { "gemini-3.5-flash-lite" } else { model.trim() };
    let url = format!(
        "https://generativelanguage.googleapis.com/v1beta/models/{modelo}:generateContent?key={api_key}"
    );
    let mut contents = Vec::new();
    if let Ok(mem) = MEMORY_TURNS.lock() {
        for (u, a) in mem.iter().rev().take(5).rev() {
            contents.push(serde_json::json!({"role": "user", "parts": [{"text": u}]}));
            contents.push(serde_json::json!({"role": "model", "parts": [{"text": a}]}));
        }
    }
    contents.push(serde_json::json!({"role": "user", "parts": [{"text": prompt}]}));

    let payload = serde_json::json!({
        "system_instruction": {"parts": [{"text": system_prompt}]},
        "contents": contents,
        "generationConfig": {"temperature": 0.65, "maxOutputTokens": 500}
    });

    let client = reqwest::blocking::Client::builder()
        .timeout(Duration::from_secs(24))
        .build()
        .map_err(|e| e.to_string())?;
    let resp = client.post(&url).json(&payload).send().map_err(|e| e.to_string())?;
    if !resp.status().is_success() {
        return Err(format!("HTTP {}", resp.status().as_u16()));
    }
    let data: serde_json::Value = resp.json().map_err(|e| e.to_string())?;
    let mut out = String::new();
    if let Some(parts) = data["candidates"][0]["content"]["parts"].as_array() {
        for p in parts {
            if let Some(t) = p["text"].as_str() {
                out.push_str(t);
            }
        }
    }
    if out.trim().is_empty() {
        Ok("No recibí respuesta de Gemini.".into())
    } else {
        Ok(out.trim().to_string())
    }
}

fn call_openai_compat(
    prompt: &str,
    system_prompt: &str,
    api_key: &str,
    model: &str,
    endpoint: &str,
) -> Result<String, String> {
    let mut messages = vec![serde_json::json!({"role": "system", "content": system_prompt})];
    if let Ok(mem) = MEMORY_TURNS.lock() {
        for (u, a) in mem.iter().rev().take(5).rev() {
            messages.push(serde_json::json!({"role": "user", "content": u}));
            messages.push(serde_json::json!({"role": "assistant", "content": a}));
        }
    }
    messages.push(serde_json::json!({"role": "user", "content": prompt}));

    let payload = serde_json::json!({
        "model": model,
        "messages": messages,
        "temperature": 0.65,
        "max_tokens": 500
    });

    let client = reqwest::blocking::Client::builder()
        .timeout(Duration::from_secs(24))
        .build()
        .map_err(|e| e.to_string())?;
    let mut req = client.post(endpoint).json(&payload);
    if !api_key.is_empty() {
        req = req.bearer_auth(api_key);
    }
    let resp = req.send().map_err(|e| e.to_string())?;
    if !resp.status().is_success() {
        return Err(format!("HTTP {}", resp.status().as_u16()));
    }
    let data: serde_json::Value = resp.json().map_err(|e| e.to_string())?;
    Ok(data["choices"][0]["message"]["content"]
        .as_str()
        .unwrap_or("No recibí respuesta del modelo.")
        .trim()
        .to_string())
}

fn call_ollama(prompt: &str, system_prompt: &str, base_url: &str, model: &str) -> Result<String, String> {
    let url = format!("{}/api/chat", base_url.trim_end_matches('/'));
    let mut messages = vec![serde_json::json!({"role": "system", "content": system_prompt})];
    if let Ok(mem) = MEMORY_TURNS.lock() {
        for (u, a) in mem.iter().rev().take(3).rev() {
            messages.push(serde_json::json!({"role": "user", "content": u}));
            messages.push(serde_json::json!({"role": "assistant", "content": a}));
        }
    }
    messages.push(serde_json::json!({"role": "user", "content": prompt}));

    let payload = serde_json::json!({
        "model": if model.is_empty() { "qwen2.5:1.5b" } else { model },
        "messages": messages,
        "stream": false,
        "keep_alive": "60m",
        "options": {"num_predict": 160, "num_ctx": 2048, "temperature": 0.55}
    });

    let client = reqwest::blocking::Client::builder()
        .timeout(Duration::from_secs(90))
        .build()
        .map_err(|e| e.to_string())?;
    let resp = client.post(&url).json(&payload).send().map_err(|e| e.to_string())?;
    if !resp.status().is_success() {
        return Err(format!("HTTP {}", resp.status().as_u16()));
    }
    let data: serde_json::Value = resp.json().map_err(|e| e.to_string())?;
    Ok(data["message"]["content"]
        .as_str()
        .unwrap_or("")
        .trim()
        .to_string())
}

pub fn ask_ai(prompt: &str, settings: &LumiSettings) -> String {
    let system_prompt = build_system_prompt(settings);
    let prov = settings.ai_provider.to_lowercase();
    let mut api_key = settings.ai_api_key.trim().to_string();
    if api_key.is_empty() {
        api_key = match prov.as_str() {
            "gemini" => std::env::var("GEMINI_API_KEY").unwrap_or_default(),
            "groq" => std::env::var("GROQ_API_KEY").unwrap_or_default(),
            "openai" => std::env::var("OPENAI_API_KEY").unwrap_or_default(),
            _ => String::new(),
        };
    }

    let res = match prov.as_str() {
        "gemini" if !api_key.is_empty() => {
            let primary = if settings.ai_model.trim().is_empty() {
                "gemini-3.5-flash-lite"
            } else {
                settings.ai_model.trim()
            };
            let fallbacks = [
                primary,
                "gemini-3.5-flash-lite",
                "gemini-3.1-flash-lite",
                "gemini-3-flash-preview",
                "gemini-3.5-flash",
            ];
            let mut last_err = String::new();
            let mut ok_res: Option<String> = None;
            for (i, m) in fallbacks.iter().enumerate() {
                if i > 0 && *m == primary {
                    continue;
                }
                match call_gemini(prompt, &system_prompt, &api_key, m) {
                    Ok(t) => {
                        ok_res = Some(t);
                        break;
                    }
                    Err(e) => {
                        let is_retryable = e.contains("429") || e.contains("404");
                        last_err = e;
                        if !is_retryable {
                            break;
                        }
                    }
                }
            }
            ok_res.ok_or(last_err)
        }
        "groq" if !api_key.is_empty() => call_openai_compat(
            prompt,
            &system_prompt,
            &api_key,
            if settings.ai_model.is_empty() { "llama-3.3-70b-versatile" } else { &settings.ai_model },
            "https://api.groq.com/openai/v1/chat/completions",
        ),
        "openai" if !api_key.is_empty() => call_openai_compat(
            prompt,
            &system_prompt,
            &api_key,
            if settings.ai_model.is_empty() { "gpt-4o-mini" } else { &settings.ai_model },
            "https://api.openai.com/api/v1/chat/completions",
        ),
        "ollama" => call_ollama(prompt, &system_prompt, &settings.ollama_url, &settings.ai_model),
        _ => {
            return "Para empezar a usar Lumi, pegá una API Key gratuita de Gemini o Groq en ⚙️ Config → 🔌 Conexiones → Cerebro IA.".into();
        }
    };

    match res {
        Ok(text) => text,
        Err(err) => format!("Error de conexión con {prov} ({err}). Revisá tu API Key en ⚙️ Config."),
    }
}
