// Native Windows GUI Agent (Win32 Screen Capture + Mouse/Keyboard/Unicode + Virtual Desktops + Background Headless Web Worker)
use crate::settings::LumiSettings;
use base64::Engine;
use once_cell::sync::Lazy;
use regex::Regex;
use std::os::windows::process::CommandExt;
use std::process::Command;
use std::time::Duration;
use windows::Win32::UI::Input::KeyboardAndMouse::{
    GetAsyncKeyState, SendInput, keybd_event, mouse_event, INPUT, INPUT_0, INPUT_KEYBOARD,
    KEYBDINPUT, KEYEVENTF_KEYUP, KEYEVENTF_UNICODE, MOUSEEVENTF_LEFTDOWN, MOUSEEVENTF_LEFTUP,
    MOUSEEVENTF_RIGHTDOWN, MOUSEEVENTF_RIGHTUP, MOUSEEVENTF_WHEEL, VK_BACK, VK_CONTROL, VK_D,
    VK_DOWN, VK_ESCAPE, VK_F4, VK_LEFT, VK_LWIN, VK_MENU, VK_RETURN, VK_RIGHT, VK_SHIFT,
    VK_SPACE, VK_TAB, VK_UP,
};
use windows::Win32::UI::WindowsAndMessaging::{
    GetSystemMetrics, SetCursorPos, SM_CXSCREEN, SM_CYSCREEN,
};

const CREATE_NO_WINDOW: u32 = 0x08000000;

static HTML_TAG_RE: Lazy<Regex> = Lazy::new(|| Regex::new(r"(?s)<[^>]+>").unwrap());
static SCRIPT_STYLE_RE: Lazy<Regex> =
    Lazy::new(|| Regex::new(r"(?is)<(script|style|noscript)[^>]*>.*?</\1>").unwrap());

// --- 1. LUMI'S INVISIBLE BACKGROUND WORKSPACE (NO WINDOWS OPENED ON USER'S DESKTOP) ---

fn strip_html(html: &str) -> String {
    let no_scripts = SCRIPT_STYLE_RE.replace_all(html, " ");
    let no_tags = HTML_TAG_RE.replace_all(&no_scripts, " ");
    no_tags
        .replace("&amp;", "&")
        .replace("&quot;", "\"")
        .replace("&#39;", "'")
        .replace("&lt;", "<")
        .replace("&gt;", ">")
        .replace("&nbsp;", " ")
        .split_whitespace()
        .collect::<Vec<_>>()
        .join(" ")
}

/// Searches the web silently in Lumi's invisible background workspace (zero browser windows opened).
pub fn background_web_search(query: &str) -> (bool, String) {
    let q = query.trim();
    if q.is_empty() {
        return (false, "No indicaste qué buscar.".into());
    }
    let url = format!(
        "https://html.duckduckgo.com/html/?q={}",
        urlencoding::encode(q)
    );
    let Ok(client) = reqwest::blocking::Client::builder()
        .timeout(Duration::from_secs(12))
        .user_agent("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0.0.0 Safari/537.36")
        .build()
    else {
        return (false, "Error iniciando buscador en segundo plano.".into());
    };

    let Ok(resp) = client
        .get(&url)
        .header("Accept-Language", "es-AR,es;q=0.9,en;q=0.8")
        .send()
    else {
        return (false, "No pude conectar a internet desde el espacio de trabajo de Lumi.".into());
    };

    let Ok(html) = resp.text() else {
        return (false, "Error leyendo resultados de búsqueda.".into());
    };

    let snippet_re = Regex::new(r#"(?s)class="result__a"[^>]*>(.*?)</a>.*?class="result__snippet"[^>]*>(.*?)</a>"#).unwrap();
    let mut results = Vec::new();
    for cap in snippet_re.captures_iter(&html).take(6) {
        let title = strip_html(&cap[1]);
        let snip = strip_html(&cap[2]);
        if !title.is_empty() {
            results.push(format!("- {title}: {snip}"));
        }
    }

    if results.is_empty() {
        let fallback = strip_html(&html);
        let short: String = fallback.chars().take(1200).collect();
        if short.is_empty() {
            return (false, format!("No encontré resultados claros para '{q}'."));
        }
        return (true, short);
    }

    (true, results.join("\n"))
}

/// Reads a webpage silently in Lumi's invisible background workspace (zero browser windows opened).
pub fn background_read_webpage(url: &str) -> (bool, String) {
    let raw = url.trim();
    if raw.is_empty() {
        return (false, "No se indicó ninguna URL.".into());
    }
    let full = if raw.to_lowercase().starts_with("http") {
        raw.to_string()
    } else {
        format!("https://{raw}")
    };
    let Ok(client) = reqwest::blocking::Client::builder()
        .timeout(Duration::from_secs(12))
        .user_agent("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0.0.0 Safari/537.36")
        .build()
    else {
        return (false, "Error creando cliente HTTP.".into());
    };

    match client.get(&full).send() {
        Ok(resp) if resp.status().is_success() => {
            let text = strip_html(&resp.text().unwrap_or_default());
            let short: String = text.chars().take(2400).collect();
            if short.is_empty() {
                (false, "La página no tenía texto legible.".into())
            } else {
                (true, short)
            }
        }
        Ok(resp) => (false, format!("La página devolvió HTTP {}.", resp.status().as_u16())),
        Err(e) => (false, format!("No pude leer la página ({e}).")),
    }
}

// --- 2. WINDOWS 11 VIRTUAL DESKTOPS (LUMI'S SEPARATE DESKTOP) ---

fn send_vk_chord(vks: &[u8]) {
    unsafe {
        for &vk in vks {
            keybd_event(vk, 0, Default::default(), 0);
        }
        std::thread::sleep(Duration::from_millis(35));
        for &vk in vks.iter().rev() {
            keybd_event(vk, 0, KEYEVENTF_KEYUP, 0);
        }
    }
}

pub fn virtual_desktop_cmd(cmd: &str) -> (bool, String) {
    match cmd.trim().to_lowercase().as_str() {
        "new" | "crear" | "nuevo" => {
            send_vk_chord(&[VK_LWIN.0 as u8, VK_CONTROL.0 as u8, VK_D.0 as u8]);
            (true, "Creé un escritorio virtual nuevo para Lumi.".into())
        }
        "next" | "siguiente" | "derecha" | "right" => {
            send_vk_chord(&[VK_LWIN.0 as u8, VK_CONTROL.0 as u8, VK_RIGHT.0 as u8]);
            (true, "Cambié al escritorio virtual siguiente.".into())
        }
        "prev" | "anterior" | "izquierda" | "left" => {
            send_vk_chord(&[VK_LWIN.0 as u8, VK_CONTROL.0 as u8, VK_LEFT.0 as u8]);
            (true, "Volví al escritorio virtual anterior.".into())
        }
        "close" | "cerrar" => {
            send_vk_chord(&[VK_LWIN.0 as u8, VK_CONTROL.0 as u8, VK_F4.0 as u8]);
            (true, "Cerré el escritorio virtual actual.".into())
        }
        _ => (false, format!("Comando de escritorio virtual no reconocido: '{cmd}'.")),
    }
}

// --- 3. NATIVE WIN32 MOUSE, KEYBOARD & UNICODE TYPING ---

pub fn screen_size() -> (i32, i32) {
    unsafe { (GetSystemMetrics(SM_CXSCREEN).max(1), GetSystemMetrics(SM_CYSCREEN).max(1)) }
}

pub fn mouse_click_norm(x_norm: i32, y_norm: i32, right_click: bool, double_click: bool) -> (bool, String) {
    let (sw, sh) = screen_size();
    let px = ((x_norm.clamp(0, 1000) as f64 / 1000.0) * sw as f64).round() as i32;
    let py = ((y_norm.clamp(0, 1000) as f64 / 1000.0) * sh as f64).round() as i32;
    unsafe {
        let _ = SetCursorPos(px, py);
        std::thread::sleep(Duration::from_millis(60));
        let (down, up) = if right_click {
            (MOUSEEVENTF_RIGHTDOWN, MOUSEEVENTF_RIGHTUP)
        } else {
            (MOUSEEVENTF_LEFTDOWN, MOUSEEVENTF_LEFTUP)
        };
        mouse_event(down, 0, 0, 0, 0);
        mouse_event(up, 0, 0, 0, 0);
        if double_click {
            std::thread::sleep(Duration::from_millis(70));
            mouse_event(down, 0, 0, 0, 0);
            mouse_event(up, 0, 0, 0, 0);
        }
    }
    (true, format!("Hice clic en ({px}, {py})."))
}

pub fn mouse_scroll(delta: i32) {
    unsafe {
        mouse_event(MOUSEEVENTF_WHEEL, 0, 0, delta, 0);
    }
}

pub fn type_unicode_text(text: &str, press_enter: bool) -> (bool, String) {
    if text.is_empty() {
        return (false, "No se recibió texto para escribir.".into());
    }
    let mut inputs: Vec<INPUT> = Vec::new();
    for u in text.encode_utf16() {
        inputs.push(INPUT {
            r#type: INPUT_KEYBOARD,
            Anonymous: INPUT_0 {
                ki: KEYBDINPUT {
                    wVk: Default::default(),
                    wScan: u,
                    dwFlags: KEYEVENTF_UNICODE,
                    time: 0,
                    dwExtraInfo: 0,
                },
            },
        });
        inputs.push(INPUT {
            r#type: INPUT_KEYBOARD,
            Anonymous: INPUT_0 {
                ki: KEYBDINPUT {
                    wVk: Default::default(),
                    wScan: u,
                    dwFlags: KEYEVENTF_UNICODE | KEYEVENTF_KEYUP,
                    time: 0,
                    dwExtraInfo: 0,
                },
            },
        });
    }
    unsafe {
        SendInput(&inputs, std::mem::size_of::<INPUT>() as i32);
    }
    if press_enter {
        std::thread::sleep(Duration::from_millis(60));
        send_vk_chord(&[VK_RETURN.0 as u8]);
    }
    (true, "Texto escrito.".into())
}

fn parse_key_vk(tok: &str) -> Option<u8> {
    match tok.trim().to_lowercase().as_str() {
        "ctrl" | "control" => Some(VK_CONTROL.0 as u8),
        "alt" | "menu" => Some(VK_MENU.0 as u8),
        "shift" => Some(VK_SHIFT.0 as u8),
        "win" | "windows" | "meta" => Some(VK_LWIN.0 as u8),
        "enter" | "return" => Some(VK_RETURN.0 as u8),
        "tab" => Some(VK_TAB.0 as u8),
        "esc" | "escape" => Some(VK_ESCAPE.0 as u8),
        "space" | "espacio" => Some(VK_SPACE.0 as u8),
        "backspace" | "back" => Some(VK_BACK.0 as u8),
        "up" => Some(VK_UP.0 as u8),
        "down" => Some(VK_DOWN.0 as u8),
        "left" => Some(VK_LEFT.0 as u8),
        "right" => Some(VK_RIGHT.0 as u8),
        "f4" => Some(VK_F4.0 as u8),
        s if s.len() == 1 => {
            let b = s.as_bytes()[0].to_ascii_uppercase();
            if b.is_ascii_alphanumeric() { Some(b) } else { None }
        }
        _ => None,
    }
}

pub fn press_hotkey(combo: &str) -> (bool, String) {
    let vks: Vec<u8> = combo
        .split('+')
        .filter_map(parse_key_vk)
        .collect();
    if vks.is_empty() {
        return (false, format!("No reconozco el atajo '{combo}'."));
    }
    send_vk_chord(&vks);
    (true, format!("Presioné {combo}."))
}

// --- 4. SCREEN CAPTURE + MULTI-STEP GEMINI VISION COMPUTER-USE AGENT ---

pub fn capture_screen_jpeg_b64() -> Option<String> {
    let tmp = std::env::temp_dir().join(format!("lumi_scr_{}.jpg", uuid::Uuid::new_v4().simple()));
    let tmp_str = tmp.to_string_lossy().replace('\'', "''");
    let script = format!(
        r#"Add-Type -AssemblyName System.Windows.Forms,System.Drawing;
$b = [System.Windows.Forms.Screen]::PrimaryScreen.Bounds;
$bmp = New-Object System.Drawing.Bitmap($b.Width, $b.Height);
$g = [System.Drawing.Graphics]::FromImage($bmp);
$g.CopyFromScreen($b.Location, [System.Drawing.Point]::Empty, $b.Size);
$tw = 1280; $th = [int]($b.Height * 1280 / $b.Width);
$res = New-Object System.Drawing.Bitmap($tw, $th);
$g2 = [System.Drawing.Graphics]::FromImage($res);
$g2.InterpolationMode = [System.Drawing.Drawing2D.InterpolationMode]::Bilinear;
$g2.DrawImage($bmp, 0, 0, $tw, $th);
$res.Save('{tmp_str}', [System.Drawing.Imaging.ImageFormat]::Jpeg);
$g.Dispose(); $g2.Dispose(); $bmp.Dispose(); $res.Dispose();"#
    );
    let ok = Command::new("powershell")
        .args(["-NoProfile", "-Command", &script])
        .creation_flags(CREATE_NO_WINDOW)
        .output()
        .map(|o| o.status.success())
        .unwrap_or(false);
    if !ok {
        return None;
    }
    let bytes = std::fs::read(&tmp).ok();
    let _ = std::fs::remove_file(&tmp);
    bytes.map(|b| base64::engine::general_purpose::STANDARD.encode(&b))
}

fn ask_vision_next_step(
    goal: &str,
    step_history: &[String],
    screenshot_b64: &str,
    settings: &LumiSettings,
) -> Result<serde_json::Value, String> {
    let api_key = if settings.ai_provider.eq_ignore_ascii_case("gemini") && !settings.ai_api_key.trim().is_empty() {
        settings.ai_api_key.trim().to_string()
    } else {
        std::env::var("GEMINI_API_KEY").unwrap_or_default().trim().to_string()
    };
    if api_key.is_empty() {
        return Err("Para controlar la pantalla con visión necesitás una API Key de Gemini configurada en ⚙️ Config.".into());
    }

    let hist_txt = if step_history.is_empty() {
        "Ningún paso todavía.".into()
    } else {
        step_history.join("\n")
    };

    let prompt = format!(
        r#"Sos el agente de control visual de escritorio de Lumi en Windows.
OBJETIVO DEL USUARIO: {goal}
PASOS YA EJECUTADOS:
{hist_txt}

Mirando esta captura actual de la pantalla (coordenadas normalizadas x=0..1000 izquierda->derecha, y=0..1000 arriba->abajo), devolvé UN SOLO objeto JSON (sin markdown ni texto extra) con la siguiente acción exacta para cumplir el objetivo:
- Hacer clic: {{"action":"click","x":500,"y":300,"right":false,"double":false,"reason":"qué botón estás tocando"}}
- Escribir texto en el campo enfocado: {{"action":"type","text":"texto exacto","enter":true,"reason":"qué escribís"}}
- Presionar atajo/tecla (ej. "ctrl+n", "ctrl+l", "enter", "escape", "tab"): {{"action":"hotkey","keys":"ctrl+n","reason":"para qué"}}
- Hacer scroll (negativo=bajar, positivo=subir): {{"action":"scroll","delta":-360,"reason":"por qué"}}
- Esperar a que cargue una app: {{"action":"wait","ms":1200,"reason":"esperando que abra"}}
- Si el objetivo YA se cumplió en la pantalla actual: {{"action":"done","summary":"resumen breve en español argentino de lo que lograste"}}
- Si no es posible o requiere contraseña/pago: {{"action":"abort","summary":"explicación breve"}}"#
    );

    let client = reqwest::blocking::Client::builder()
        .timeout(Duration::from_secs(20))
        .build()
        .map_err(|e| e.to_string())?;

    let primary = if settings.ai_model.trim().is_empty() {
        "gemini-3.5-flash-lite"
    } else {
        settings.ai_model.trim()
    };
    let models = [
        primary,
        "gemini-3.5-flash-lite",
        "gemini-3.1-flash-lite",
        "gemini-3-flash-preview",
        "gemini-3.5-flash",
    ];
    let payload = serde_json::json!({
        "contents": [{
            "role": "user",
            "parts": [
                { "text": prompt },
                { "inline_data": { "mime_type": "image/jpeg", "data": screenshot_b64 } }
            ]
        }],
        "generationConfig": { "temperature": 0.1, "maxOutputTokens": 240 }
    });

    for (i, m) in models.iter().enumerate() {
        if i > 0 && *m == primary {
            continue;
        }
        let url = format!(
            "https://generativelanguage.googleapis.com/v1beta/models/{m}:generateContent?key={api_key}"
        );
        if let Ok(resp) = client.post(&url).json(&payload).send() {
            let status = resp.status().as_u16();
            if resp.status().is_success() {
                let val: serde_json::Value = resp.json().map_err(|e| e.to_string())?;
                let raw = val["candidates"][0]["content"]["parts"][0]["text"]
                    .as_str()
                    .unwrap_or("")
                    .trim();
                let cleaned = raw
                    .trim_start_matches("```json")
                    .trim_start_matches("```")
                    .trim_end_matches("```")
                    .trim();
                return serde_json::from_str::<serde_json::Value>(cleaned)
                    .map_err(|e| format!("JSON inválido de visión: {e}"));
            } else if status != 429 && status != 404 {
                return Err(format!("Error visión HTTP {status}"));
            }
        }
    }
    Err("No pude consultar el modelo de visión de Gemini.".into())
}

/// Executes a multi-step GUI task directly on the Windows desktop using live screenshots + Win32 input.
pub fn run_gui_task(goal: &str, settings: &LumiSettings) -> (bool, String) {
    let g = goal.trim();
    if g.is_empty() {
        return (false, "No indicaste qué hacer en la pantalla.".into());
    }

    let mut history: Vec<String> = Vec::new();
    for step in 1..=6 {
        // Emergency stop if user holds Escape
        if unsafe { (GetAsyncKeyState(VK_ESCAPE.0 as i32) as u16 & 0x8000) != 0 } {
            return (true, "Cancelé la automatización porque apretaste Escape.".into());
        }

        let Some(shot) = capture_screen_jpeg_b64() else {
            return (false, "No pude capturar la pantalla para ver dónde hacer clic.".into());
        };

        let next = match ask_vision_next_step(g, &history, &shot, settings) {
            Ok(v) => v,
            Err(e) => return (false, e),
        };

        let action = next["action"].as_str().unwrap_or("").to_lowercase();
        let reason = next["reason"].as_str().unwrap_or("").to_string();

        match action.as_str() {
            "done" => {
                let summary = next["summary"].as_str().unwrap_or("Listo, ya lo hice en tu pantalla.");
                return (true, summary.to_string());
            }
            "abort" => {
                let summary = next["summary"].as_str().unwrap_or("No pude completarlo en la pantalla.");
                return (false, summary.to_string());
            }
            "click" => {
                let x = next["x"].as_i64().unwrap_or(500) as i32;
                let y = next["y"].as_i64().unwrap_or(500) as i32;
                let right = next["right"].as_bool().unwrap_or(false);
                let dbl = next["double"].as_bool().unwrap_or(false);
                let _ = mouse_click_norm(x, y, right, dbl);
                history.push(format!("Paso {step}: click({x},{y}) — {reason}"));
                std::thread::sleep(Duration::from_millis(750));
            }
            "type" => {
                let text = next["text"].as_str().unwrap_or("");
                let enter = next["enter"].as_bool().unwrap_or(false);
                let _ = type_unicode_text(text, enter);
                history.push(format!("Paso {step}: type('{text}', enter={enter}) — {reason}"));
                std::thread::sleep(Duration::from_millis(700));
            }
            "hotkey" => {
                let keys = next["keys"].as_str().unwrap_or("");
                let _ = press_hotkey(keys);
                history.push(format!("Paso {step}: hotkey('{keys}') — {reason}"));
                std::thread::sleep(Duration::from_millis(700));
            }
            "scroll" => {
                let delta = next["delta"].as_i64().unwrap_or(-360) as i32;
                mouse_scroll(delta);
                history.push(format!("Paso {step}: scroll({delta}) — {reason}"));
                std::thread::sleep(Duration::from_millis(500));
            }
            "wait" => {
                let ms = (next["ms"].as_u64().unwrap_or(1000)).clamp(300, 3000);
                std::thread::sleep(Duration::from_millis(ms));
                history.push(format!("Paso {step}: wait({ms}ms) — {reason}"));
            }
            _ => {
                return (false, "No entendí el siguiente paso visual a ejecutar.".into());
            }
        }
    }

    (true, "Avancé con los pasos en tu pantalla.".into())
}
