use crate::edge_drm::{
    adjust_clock_skew_from_http_date, generate_muid, generate_sec_ms_gec_v2, SEC_MS_GEC_VERSION,
    TRUSTED_CLIENT_TOKEN,
};
use crate::pc_control::{normalize_str, similarity_ratio};
use crate::settings::LumiSettings;
use cpal::traits::{DeviceTrait, HostTrait, StreamTrait};
use futures_util::{SinkExt, StreamExt};
use once_cell::sync::Lazy;
use regex::Regex;
use rodio::{Decoder, OutputStream, Sink};
use std::io::Cursor;
use std::os::windows::process::CommandExt;
use std::process::Command;
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::{Arc, Mutex};
use std::time::Duration;
use tokio_tungstenite::tungstenite::client::IntoClientRequest;
use tokio_tungstenite::tungstenite::Message;
use uuid::Uuid;

const CREATE_NO_WINDOW: u32 = 0x08000000;

static STOP_SPEAKING: AtomicBool = AtomicBool::new(false);
static SPEAK_LOCK: Lazy<Mutex<()>> = Lazy::new(|| Mutex::new(()));
static URL_RE: Lazy<Regex> =
    Lazy::new(|| Regex::new(r#"(?i)https?://[^\s<>()"'\]]+|www\.[^\s<>()"'\]]+"#).unwrap());
static MD_LINK_RE: Lazy<Regex> =
    Lazy::new(|| Regex::new(r"\[([^\]]+)\]\((https?://[^)\s]+)\)").unwrap());

pub fn stop_speaking() {
    STOP_SPEAKING.store(true, Ordering::SeqCst);
}

pub fn rms_to_visual(rms: f32) -> f32 {
    if rms < 35.0 {
        return 0.0;
    }
    (rms / 850.0).powf(0.62).clamp(0.08, 1.0)
}

pub fn prepare_text_for_speech(text: &str) -> String {
    let s = MD_LINK_RE.replace_all(text, "$1").to_string();
    let mut replaced_first = false;
    let s = URL_RE
        .replace_all(&s, |_: &regex::Captures| {
            if !replaced_first {
                replaced_first = true;
                "el enlace que te dejé en la isla"
            } else {
                ""
            }
        })
        .to_string();
    s.replace(&['`', '*', '_', '#', '>', '•'][..], " ")
        .split_whitespace()
        .collect::<Vec<_>>()
        .join(" ")
}

fn xml_escape(s: &str) -> String {
    s.replace('&', "&amp;")
        .replace('<', "&lt;")
        .replace('>', "&gt;")
        .replace('"', "&quot;")
        .replace('\'', "&apos;")
}

async fn synthesize_edge_tts_once(text: &str, voice: &str, rate: &str) -> Result<Vec<u8>, (String, Option<String>)> {
    let conn_id = Uuid::new_v4().simple().to_string();
    let sec_gec = generate_sec_ms_gec_v2();
    let url = format!(
        "wss://speech.platform.bing.com/consumer/speech/synthesize/readaloud/edge/v1?TrustedClientToken={TRUSTED_CLIENT_TOKEN}&ConnectionId={conn_id}&Sec-MS-GEC={sec_gec}&Sec-MS-GEC-Version={SEC_MS_GEC_VERSION}"
    );

    let mut req = url.into_client_request().map_err(|e| (e.to_string(), None))?;
    let h = req.headers_mut();
    h.insert("Pragma", "no-cache".parse().unwrap());
    h.insert("Cache-Control", "no-cache".parse().unwrap());
    h.insert("Origin", "chrome-extension://jdiccldimpdaibmpdkjnbmckianbfold".parse().unwrap());
    h.insert("Accept-Language", "en-US,en;q=0.9".parse().unwrap());
    h.insert(
        "User-Agent",
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/143.0.0.0 Safari/537.36 Edg/143.0.0.0"
            .parse()
            .unwrap(),
    );
    h.insert("Cookie", format!("muid={};", generate_muid()).parse().unwrap());

    let (mut ws, _) = match tokio_tungstenite::connect_async(req).await {
        Ok(ok) => ok,
        Err(tokio_tungstenite::tungstenite::Error::Http(resp)) => {
            let date_hdr = resp
                .headers()
                .get("date")
                .and_then(|v| v.to_str().ok())
                .map(|s| s.to_string());
            return Err((format!("Edge HTTP {}", resp.status()), date_hdr));
        }
        Err(e) => return Err((e.to_string(), None)),
    };

    let ts = chrono::Utc::now().format("%a %b %d %Y %H:%M:%S GMT+0000 (Coordinated Universal Time)").to_string();
    let config_msg = format!(
        "X-Timestamp:{ts}\r\nContent-Type:application/json; charset=utf-8\r\nPath:speech.config\r\n\r\n{{\"context\":{{\"synthesis\":{{\"audio\":{{\"metadataoptions\":{{\"sentenceBoundaryEnabled\":\"false\",\"wordBoundaryEnabled\":\"false\"}},\"outputFormat\":\"audio-24khz-48kbitrate-mono-mp3\"}}}}}}}}"
    );
    ws.send(Message::Text(config_msg.into()))
        .await
        .map_err(|e| (e.to_string(), None))?;

    let req_id = Uuid::new_v4().simple().to_string();
    let escaped = xml_escape(text);
    let ssml = format!(
        "X-RequestId:{req_id}\r\nContent-Type:application/ssml+xml\r\nX-Timestamp:{ts}Z\r\nPath:ssml\r\n\r\n<speak version='1.0' xmlns='http://www.w3.org/2001/10/synthesis' xml:lang='en-US'><voice name='{voice}'><prosody pitch='+0Hz' rate='{rate}' volume='+0%'>{escaped}</prosody></voice></speak>"
    );
    ws.send(Message::Text(ssml.into()))
        .await
        .map_err(|e| (e.to_string(), None))?;

    let mut audio_bytes = Vec::new();
    while let Some(msg) = ws.next().await {
        match msg {
            Ok(Message::Binary(bin)) => {
                if bin.len() > 2 {
                    let header_len = u16::from_be_bytes([bin[0], bin[1]]) as usize;
                    let start = 2 + header_len;
                    if start < bin.len() {
                        audio_bytes.extend_from_slice(&bin[start..]);
                    }
                }
            }
            Ok(Message::Text(txt)) => {
                if txt.contains("Path:turn.end") {
                    break;
                }
            }
            Ok(Message::Close(_)) => break,
            Err(e) => return Err((e.to_string(), None)),
            _ => {}
        }
    }

    if audio_bytes.is_empty() {
        Err(("Edge TTS devolvió audio vacío".into(), None))
    } else {
        Ok(audio_bytes)
    }
}

async fn synthesize_edge_tts_async(text: &str, voice: &str, rate: &str) -> Result<Vec<u8>, String> {
    match synthesize_edge_tts_once(text, voice, rate).await {
        Ok(bytes) => Ok(bytes),
        Err((_, Some(date_hdr))) => {
            adjust_clock_skew_from_http_date(&date_hdr);
            synthesize_edge_tts_once(text, voice, rate)
                .await
                .map_err(|(e, _)| e)
        }
        Err((e, None)) => Err(e),
    }
}

fn synthesize_elevenlabs(text: &str, settings: &LumiSettings) -> Result<Vec<u8>, String> {
    let key = settings.elevenlabs_api_key.trim();
    if key.is_empty() {
        return Err("No API key".into());
    }
    let url = format!(
        "https://api.elevenlabs.io/v1/text-to-speech/{}?optimize_streaming_latency=4",
        settings.elevenlabs_voice_id
    );
    let payload = serde_json::json!({
        "text": text,
        "model_id": if settings.elevenlabs_model.is_empty() { "eleven_flash_v2_5" } else { &settings.elevenlabs_model },
        "voice_settings": {
            "stability": 0.48,
            "similarity_boost": 0.78,
            "style": 0.15,
            "use_speaker_boost": true
        }
    });
    let client = reqwest::blocking::Client::builder()
        .timeout(Duration::from_secs(15))
        .build()
        .map_err(|e| e.to_string())?;
    let resp = client
        .post(&url)
        .header("xi-api-key", key)
        .header("Accept", "audio/mpeg")
        .json(&payload)
        .send()
        .map_err(|e| e.to_string())?;
    if !resp.status().is_success() {
        return Err(format!("ElevenLabs HTTP {}", resp.status().as_u16()));
    }
    resp.bytes().map(|b| b.to_vec()).map_err(|e| e.to_string())
}

fn play_mp3_bytes(bytes: Vec<u8>) -> Result<(), String> {
    let (_stream, handle) = OutputStream::try_default().map_err(|e| e.to_string())?;
    let sink = Sink::try_new(&handle).map_err(|e| e.to_string())?;
    let cursor = Cursor::new(bytes);
    let source = Decoder::new(cursor).map_err(|e| e.to_string())?;
    sink.append(source);
    while !sink.empty() {
        if STOP_SPEAKING.load(Ordering::SeqCst) {
            sink.stop();
            break;
        }
        std::thread::sleep(Duration::from_millis(30));
    }
    Ok(())
}

fn speak_windows_sapi_fallback(text: &str) {
    let safe = text.replace('\'', "''");
    let script = format!(
        "Add-Type -AssemblyName System.Speech; $s = New-Object System.Speech.Synthesis.SpeechSynthesizer; $s.Rate = 2; $s.Speak('{safe}')"
    );
    let _ = Command::new("powershell")
        .args(["-NoProfile", "-Command", &script])
        .creation_flags(CREATE_NO_WINDOW)
        .output();
}

pub fn speak<F1, F2>(text: &str, settings: &LumiSettings, on_start: F1, on_end: F2)
where
    F1: FnOnce(),
    F2: FnOnce(),
{
    let spoken = prepare_text_for_speech(text);
    if spoken.is_empty() {
        return;
    }
    stop_speaking();
    let _guard = SPEAK_LOCK.lock().unwrap();
    STOP_SPEAKING.store(false, Ordering::SeqCst);
    on_start();

    let mut mp3: Option<Vec<u8>> = None;
    if settings.proveedor_voz == "elevenlabs" && !settings.elevenlabs_api_key.trim().is_empty() {
        if let Ok(b) = synthesize_elevenlabs(&spoken, settings) {
            mp3 = Some(b);
        }
    }

    if mp3.is_none() {
        if let Ok(rt) = tokio::runtime::Builder::new_current_thread()
            .enable_all()
            .build()
        {
            if let Ok(b) = rt.block_on(synthesize_edge_tts_async(
                &spoken,
                &settings.voz_neural,
                &settings.rate_str(),
            )) {
                mp3 = Some(b);
            }
        }
    }

    if let Some(bytes) = mp3 {
        if play_mp3_bytes(bytes).is_err() && !STOP_SPEAKING.load(Ordering::SeqCst) {
            speak_windows_sapi_fallback(&spoken);
        }
    } else if !STOP_SPEAKING.load(Ordering::SeqCst) {
        speak_windows_sapi_fallback(&spoken);
    }

    on_end();
}

pub fn fetch_elevenlabs_voices(api_key: &str) -> Result<Vec<(String, String)>, String> {
    let key = api_key.trim();
    if key.is_empty() {
        return Err("Pegá tu API Key de ElevenLabs primero.".into());
    }
    let client = reqwest::blocking::Client::builder()
        .timeout(Duration::from_secs(12))
        .build()
        .map_err(|e| e.to_string())?;
    let resp = client
        .get("https://api.elevenlabs.io/v1/voices")
        .header("xi-api-key", key)
        .send()
        .map_err(|e| e.to_string())?;
    let data: serde_json::Value = resp.json().map_err(|e| e.to_string())?;
    let mut out = Vec::new();
    if let Some(arr) = data["voices"].as_array() {
        for v in arr {
            if let Some(vid) = v["voice_id"].as_str() {
                let name = v["name"].as_str().unwrap_or("Voz");
                let cat = v["category"].as_str().unwrap_or("");
                let label = if cat.is_empty() {
                    name.to_string()
                } else {
                    format!("{name} ({cat})")
                };
                out.push((vid.to_string(), label));
            }
        }
    }
    Ok(out)
}

pub fn encode_wav_16k(samples: &[i16], src_rate: u32) -> Vec<u8> {
    let target_rate = 16000u32;
    let resampled: Vec<i16> = if src_rate == target_rate || samples.is_empty() {
        samples.to_vec()
    } else {
        let out_len = ((samples.len() as f64) * (target_rate as f64) / (src_rate as f64)).round() as usize;
        let mut out = Vec::with_capacity(out_len);
        for i in 0..out_len {
            let pos = (i as f64) * (src_rate as f64) / (target_rate as f64);
            let idx = (pos as usize).min(samples.len() - 1);
            out.push(samples[idx]);
        }
        out
    };

    let mut buf = Cursor::new(Vec::new());
    let spec = hound::WavSpec {
        channels: 1,
        sample_rate: target_rate,
        bits_per_sample: 16,
        sample_format: hound::SampleFormat::Int,
    };
    if let Ok(mut writer) = hound::WavWriter::new(&mut buf, spec) {
        for s in resampled {
            let _ = writer.write_sample(s);
        }
        let _ = writer.finalize();
    }
    buf.into_inner()
}

pub fn transcribe_wav_google(wav_bytes: Vec<u8>, lang: &str) -> String {
    if wav_bytes.len() < 1200 {
        return String::new();
    }
    let client = match reqwest::blocking::Client::builder()
        .timeout(Duration::from_secs(14))
        .build()
    {
        Ok(c) => c,
        Err(_) => return String::new(),
    };

    // 1. Prefer user's own Gemini API Key (from settings.json or GEMINI_API_KEY env) for native multimodal audio transcription
    let cfg = LumiSettings::load();
    let gemini_key = if cfg.ai_provider.eq_ignore_ascii_case("gemini") && !cfg.ai_api_key.trim().is_empty() {
        cfg.ai_api_key.trim().to_string()
    } else {
        std::env::var("GEMINI_API_KEY").unwrap_or_default().trim().to_string()
    };

    if !gemini_key.is_empty() {
        use base64::Engine;
        let b64 = base64::engine::general_purpose::STANDARD.encode(&wav_bytes);
        let model = if cfg.ai_model.trim().is_empty() {
            "gemini-3.5-flash-lite"
        } else {
            cfg.ai_model.trim()
        };
        let url = format!(
            "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={gemini_key}"
        );
        let payload = serde_json::json!({
            "contents": [{
                "role": "user",
                "parts": [
                    {
                        "text": format!(
                            "Transcribí exactamente lo que dice la persona en este audio (idioma: {lang}). Devolvé SOLO el texto transcrito, sin comillas ni aclaraciones. Si solo hay ruido o silencio, devolvé una cadena vacía."
                        )
                    },
                    {
                        "inline_data": {
                            "mime_type": "audio/wav",
                            "data": b64
                        }
                    }
                ]
            }],
            "generationConfig": { "temperature": 0.0, "maxOutputTokens": 120 }
        });
        if let Ok(resp) = client.post(&url).json(&payload).send() {
            if resp.status().is_success() {
                if let Ok(val) = resp.json::<serde_json::Value>() {
                    if let Some(t) = val["candidates"][0]["content"]["parts"][0]["text"].as_str() {
                        return t.trim().trim_matches('"').to_string();
                    }
                }
            }
        }
    }

    // 2. Optional Google Speech-to-Text v2 via user-supplied GOOGLE_STT_KEY environment variable
    if let Ok(stt_key) = std::env::var("GOOGLE_STT_KEY") {
        let k = stt_key.trim();
        if !k.is_empty() {
            let g_url = format!(
                "https://www.google.com/speech-api/v2/recognize?client=chromium&lang={}&key={}",
                urlencoding::encode(lang),
                urlencoding::encode(k)
            );
            if let Ok(resp) = client
                .post(&g_url)
                .header("Content-Type", "audio/l16; rate=16000;")
                .body(wav_bytes)
                .send()
            {
                if let Ok(body) = resp.text() {
                    for line in body.lines() {
                        if let Ok(val) = serde_json::from_str::<serde_json::Value>(line) {
                            if let Some(t) = val["result"][0]["alternative"][0]["transcript"].as_str() {
                                if !t.trim().is_empty() {
                                    return t.trim().to_string();
                                }
                            }
                        }
                    }
                }
            }
        }
    }

    String::new()
}

pub fn extract_wake_command(text: &str, wake_words: &[String]) -> (bool, String) {
    let norm = normalize_str(text);
    if norm.is_empty() {
        return (false, String::new());
    }
    let orig_words: Vec<&str> = text.split_whitespace().collect();
    let norm_words: Vec<&str> = norm.split_whitespace().collect();

    let mut wakes: Vec<String> = wake_words
        .iter()
        .map(|w| normalize_str(w))
        .filter(|w| !w.is_empty())
        .collect();
    wakes.sort_by_key(|w| std::cmp::Reverse(w.len()));

    for w in wakes {
        let w_parts: Vec<&str> = w.split_whitespace().collect();
        if w_parts.is_empty() || w_parts.len() > norm_words.len() {
            continue;
        }
        for i in 0..=(norm_words.len() - w_parts.len()) {
            if norm_words[i..i + w_parts.len()] == w_parts[..] {
                let rest = orig_words[(i + w_parts.len()).min(orig_words.len())..]
                    .join(" ")
                    .trim_matches(&[' ', ',', '.', ':', ';', '!', '?', '-'][..])
                    .to_string();
                return (true, rest);
            }
        }
    }

    let variants = ["lumi", "lumy", "lummi", "loomi", "bloomy", "lumis", "luni", "alumi"];
    for (idx, tok) in norm_words.iter().take(4).enumerate() {
        if variants.contains(tok) || (tok.len() >= 4 && similarity_ratio(tok, "lumi") >= 0.75) {
            let rest = orig_words[(idx + 1).min(orig_words.len())..]
                .join(" ")
                .trim_matches(&[' ', ',', '.', ':', ';', '!', '?', '-'][..])
                .to_string();
            return (true, rest);
        }
    }

    (false, String::new())
}

pub fn record_while<FKeep, FLevel>(mut keep_going: FKeep, on_level: FLevel) -> Option<(Vec<i16>, u32)>
where
    FKeep: FnMut() -> bool,
    FLevel: Fn(f32) + Send + Sync + 'static,
{
    let host = cpal::default_host();
    let device = host.default_input_device()?;
    let config = device.default_input_config().ok()?;
    let sample_rate = config.sample_rate().0;
    let channels = config.channels() as usize;

    let buf: Arc<Mutex<Vec<i16>>> = Arc::new(Mutex::new(Vec::new()));
    let buf_c = buf.clone();
    let on_lvl = Arc::new(on_level);

    let stream = match config.sample_format() {
        cpal::SampleFormat::F32 => device
            .build_input_stream(
                &config.into(),
                move |data: &[f32], _| {
                    let mut sum_sq = 0.0f32;
                    let mut mono = Vec::with_capacity(data.len() / channels.max(1));
                    for frame in data.chunks(channels.max(1)) {
                        let s = (frame[0] * 32767.0).clamp(-32768.0, 32767.0);
                        sum_sq += s * s;
                        mono.push(s as i16);
                    }
                    if !mono.is_empty() {
                        let rms = (sum_sq / mono.len() as f32).sqrt();
                        on_lvl(rms_to_visual(rms));
                        if let Ok(mut b) = buf_c.lock() {
                            b.extend_from_slice(&mono);
                        }
                    }
                },
                |_| {},
                None,
            )
            .ok()?,
        cpal::SampleFormat::I16 => device
            .build_input_stream(
                &config.into(),
                move |data: &[i16], _| {
                    let mut sum_sq = 0.0f32;
                    let mut mono = Vec::with_capacity(data.len() / channels.max(1));
                    for frame in data.chunks(channels.max(1)) {
                        let s = frame[0] as f32;
                        sum_sq += s * s;
                        mono.push(frame[0]);
                    }
                    if !mono.is_empty() {
                        let rms = (sum_sq / mono.len() as f32).sqrt();
                        on_lvl(rms_to_visual(rms));
                        if let Ok(mut b) = buf_c.lock() {
                            b.extend_from_slice(&mono);
                        }
                    }
                },
                |_| {},
                None,
            )
            .ok()?,
        _ => return None,
    };

    let _ = stream.play();
    while keep_going() {
        std::thread::sleep(Duration::from_millis(25));
    }
    drop(stream);

    let samples = buf.lock().ok()?.clone();
    if samples.len() < (sample_rate as usize / 5) {
        return None;
    }
    Some((samples, sample_rate))
}

pub fn record_vad_phrase<FLevel>(
    threshold_rms: f32,
    on_level: FLevel,
) -> Option<(Vec<i16>, u32)>
where
    FLevel: Fn(f32) + Send + Sync + 'static,
{
    let host = cpal::default_host();
    let device = host.default_input_device()?;
    let config = device.default_input_config().ok()?;
    let sample_rate = config.sample_rate().0;
    let channels = config.channels() as usize;

    let buf: Arc<Mutex<Vec<i16>>> = Arc::new(Mutex::new(Vec::new()));
    let spoke = Arc::new(AtomicBool::new(false));
    let last_voice_ms = Arc::new(Mutex::new(0u64));
    let start = std::time::Instant::now();

    let buf_c = buf.clone();
    let spoke_c = spoke.clone();
    let lv_c = last_voice_ms.clone();
    let on_lvl = Arc::new(on_level);

    let stream = match config.sample_format() {
        cpal::SampleFormat::F32 => device
            .build_input_stream(
                &config.into(),
                move |data: &[f32], _| {
                    let mut sum_sq = 0.0f32;
                    let mut mono = Vec::with_capacity(data.len() / channels.max(1));
                    for frame in data.chunks(channels.max(1)) {
                        let s = (frame[0] * 32767.0).clamp(-32768.0, 32767.0);
                        sum_sq += s * s;
                        mono.push(s as i16);
                    }
                    if !mono.is_empty() {
                        let rms = (sum_sq / mono.len() as f32).sqrt();
                        on_lvl(rms_to_visual(rms));
                        if rms >= threshold_rms {
                            spoke_c.store(true, Ordering::SeqCst);
                            if let Ok(mut lv) = lv_c.lock() {
                                *lv = start.elapsed().as_millis() as u64;
                            }
                        }
                        if spoke_c.load(Ordering::SeqCst) {
                            if let Ok(mut b) = buf_c.lock() {
                                b.extend_from_slice(&mono);
                            }
                        }
                    }
                },
                |_| {},
                None,
            )
            .ok()?,
        _ => return None,
    };

    let _ = stream.play();
    loop {
        std::thread::sleep(Duration::from_millis(40));
        let elapsed = start.elapsed().as_millis() as u64;
        if elapsed > 9000 {
            break;
        }
        if spoke.load(Ordering::SeqCst) {
            let lv = *last_voice_ms.lock().unwrap();
            if elapsed.saturating_sub(lv) >= 850 {
                break;
            }
        } else if elapsed >= 4500 {
            break;
        }
    }
    drop(stream);

    if !spoke.load(Ordering::SeqCst) {
        return None;
    }
    let samples = buf.lock().ok()?.clone();
    Some((samples, sample_rate))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn test_edge_neural_tts_live() {
        let rt = tokio::runtime::Builder::new_current_thread()
            .enable_all()
            .build()
            .unwrap();
        let bytes = rt
            .block_on(synthesize_edge_tts_async("Hola Octavio, ya volvio mi voz natural.", "es-AR-ElenaNeural", "+8%"))
            .expect("Edge Neural TTS debe devolver audio MP3");
        assert!(bytes.len() > 2000, "Audio MP3 muy chico: {}", bytes.len());
        println!("EDGE_TTS_OK bytes={}", bytes.len());
    }
}
