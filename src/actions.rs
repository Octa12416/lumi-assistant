use crate::app_launcher::{open_app_or_game, open_in_chrome, play_youtube_video, refresh_apps_index, shell_open};
use crate::pc_control::{
    change_volume, close_app, install_program, mute_volume, open_folder, run_powershell,
    set_volume, system_cmd, uninstall_program,
};
use crate::settings::{apply_windows_autostart, LumiSettings};
use crate::spotify::{next_track, play_pause, prev_track, spotify_play_query, spotify_set_mode};
use once_cell::sync::Lazy;
use regex::Regex;

static ACTION_RE: Lazy<Regex> = Lazy::new(|| Regex::new(r"(?s)\[\[ACTION:(\{.*?\})\]\]").unwrap());

#[derive(Debug, Clone)]
pub struct ActionResult {
    pub clean_text: String,
    pub settings_changed: bool,
    pub open_config: bool,
    pub whatsapp_messages: Vec<String>,
    pub had_errors: bool,
}

pub fn execute_ai_actions(ai_response: &str, settings: &mut LumiSettings) -> ActionResult {
    let mut settings_changed = false;
    let mut open_config = false;
    let mut wa_msgs = Vec::new();
    let mut errors = Vec::new();

    for cap in ACTION_RE.captures_iter(ai_response) {
        let raw_json = &cap[1];
        let Ok(act) = serde_json::from_str::<serde_json::Value>(raw_json) else {
            continue;
        };
        let kind = act["type"].as_str().unwrap_or("").trim().to_lowercase();
        match kind.as_str() {
            "open_chrome" => {
                let (ok, det) = open_in_chrome(act["url"].as_str());
                if !ok { errors.push(det); }
            }
            "open_url" => {
                let raw = act["url"].as_str().unwrap_or("").trim();
                if !raw.is_empty() {
                    let url = if raw.to_lowercase().starts_with("http") {
                        raw.to_string()
                    } else {
                        format!("https://{raw}")
                    };
                    let (ok, det) = open_in_chrome(Some(&url));
                    if !ok { errors.push(det); }
                } else {
                    errors.push("No se recibió una URL válida.".into());
                }
            }
            "open_app" => {
                let app = act["app"].as_str().unwrap_or("");
                let (ok, det) = open_app_or_game(app);
                if !ok { errors.push(det); }
            }
            "close_app" => {
                let app = act["app"].as_str().unwrap_or("");
                let (ok, det) = close_app(app);
                if !ok { errors.push(det); }
            }
            "install_app" => {
                let app = act["app"].as_str().unwrap_or("");
                let (ok, det) = install_program(app);
                if ok {
                    refresh_apps_index(true);
                } else {
                    errors.push(det);
                }
            }
            "uninstall_app" => {
                let app = act["app"].as_str().unwrap_or("");
                let (ok, det) = uninstall_program(app);
                if ok {
                    refresh_apps_index(true);
                } else {
                    errors.push(det);
                }
            }
            "run_powershell" => {
                let cmd = act["command"].as_str().unwrap_or("");
                let (ok, det) = run_powershell(cmd);
                if !ok { errors.push(det); }
            }
            "volume_set" => {
                let lvl = act["level"].as_i64().unwrap_or(50) as i32;
                let (ok, det) = set_volume(lvl);
                if !ok { errors.push(det); }
            }
            "volume_change" => {
                let delta = act["delta"].as_i64().unwrap_or(10) as i32;
                let (ok, det) = change_volume(delta);
                if !ok { errors.push(det); }
            }
            "volume_mute" => {
                let mute = act["mute"].as_bool();
                let (ok, det) = mute_volume(mute);
                if !ok { errors.push(det); }
            }
            "system_cmd" => {
                let cmd = act["cmd"].as_str().unwrap_or("");
                let (ok, det) = system_cmd(cmd);
                if !ok { errors.push(det); }
            }
            "open_folder" => {
                let folder = act["folder"].as_str().unwrap_or("");
                let (ok, det) = open_folder(folder);
                if !ok { errors.push(det); }
            }
            "youtube_play" => {
                let q = act["query"].as_str().unwrap_or("");
                let (ok, det) = play_youtube_video(q);
                if !ok { errors.push(det); }
            }
            "spotify_play" => {
                let q = act["query"].as_str().unwrap_or("");
                let kind = act["kind"].as_str().unwrap_or("auto");
                let shuffle = act["shuffle"].as_bool();
                let repeat = act["repeat"].as_str();
                let (ok, det) = spotify_play_query(settings, q, kind, shuffle, repeat);
                if !ok { errors.push(det); }
            }
            "spotify_mode" => {
                let shuffle = act["shuffle"].as_bool();
                let repeat = act["repeat"].as_str();
                let (ok, det) = spotify_set_mode(settings, shuffle, repeat);
                if !ok { errors.push(det); }
            }
            "spotify_search" => {
                let q = act["query"].as_str().unwrap_or("").trim();
                if !q.is_empty() {
                    let (ok, det) = spotify_play_query(settings, q, "auto", None, None);
                    if !ok {
                        let uri = format!("spotify:search:{}", urlencoding::encode(q));
                        if shell_open(&uri).is_err() {
                            errors.push(det);
                        }
                    }
                }
            }
            "spotify_control" => match act["cmd"].as_str().unwrap_or("").to_lowercase().as_str() {
                "play" | "pause" | "play_pause" => play_pause(),
                "next" | "siguiente" => next_track(),
                "prev" | "previous" | "anterior" => prev_track(),
                _ => {}
            },
            "send_whatsapp" => {
                let txt = act["text"].as_str().unwrap_or("").trim();
                if !txt.is_empty() {
                    wa_msgs.push(txt.to_string());
                }
            }
            "open_config" => {
                open_config = true;
            }
            "set_config" => {
                if let Some(ch) = act["changes"].as_object() {
                    if let Some(v) = ch.get("wake_word_activo").and_then(|v| v.as_bool()) {
                        settings.wake_word_activo = v;
                        settings_changed = true;
                    }
                    if let Some(v) = ch.get("hover_para_abrir").and_then(|v| v.as_bool()) {
                        settings.hover_para_abrir = v;
                        settings_changed = true;
                    }
                    if let Some(v) = ch.get("leer_respuestas").and_then(|v| v.as_bool()) {
                        settings.leer_respuestas = v;
                        settings_changed = true;
                    }
                    if let Some(v) = ch.get("iniciar_con_windows").and_then(|v| v.as_bool()) {
                        settings.iniciar_con_windows = v;
                        apply_windows_autostart(v);
                        settings_changed = true;
                    }
                    if let Some(v) = ch.get("ocultar_en_pantalla_completa").and_then(|v| v.as_bool()) {
                        settings.ocultar_en_pantalla_completa = v;
                        settings_changed = true;
                    }
                    if let Some(v) = ch.get("mostrar_widget_musica").and_then(|v| v.as_bool()) {
                        settings.mostrar_widget_musica = v;
                        settings_changed = true;
                    }
                    if let Some(v) = ch.get("modo_pill").and_then(|v| v.as_str()) {
                        if matches!(v, "lumi_y_hora" | "solo_lumi" | "solo_hora") {
                            settings.modo_pill = v.to_string();
                            settings_changed = true;
                        }
                    }
                    if let Some(v) = ch.get("lumi_color").and_then(|v| v.as_str()) {
                        if matches!(v, "naranja" | "dorado" | "rosa" | "violeta" | "celeste" | "menta") {
                            settings.lumi_color = v.to_string();
                            settings_changed = true;
                        }
                    }
                    if let Some(v) = ch.get("lumi_traje").and_then(|v| v.as_str()) {
                        if matches!(v, "ninguno" | "tematico" | "navidad" | "halloween" | "corona" | "lentes" | "auriculares" | "gorro_mago" | "moño" | "astronauta") {
                            settings.lumi_traje = v.to_string();
                            settings_changed = true;
                        }
                    }
                    if let Some(v) = ch.get("proveedor_voz").and_then(|v| v.as_str()) {
                        if matches!(v, "edge" | "elevenlabs") {
                            settings.proveedor_voz = v.to_string();
                            settings_changed = true;
                        }
                    }
                    if let Some(v) = ch.get("voz_neural").and_then(|v| v.as_str()) {
                        settings.voz_neural = v.to_string();
                        settings_changed = true;
                    }
                    if let Some(v) = ch.get("velocidad_voz").and_then(|v| v.as_i64()) {
                        settings.velocidad_voz = (v as i32).clamp(-20, 30);
                        settings_changed = true;
                    }
                    if settings_changed {
                        let _ = settings.save();
                    }
                }
            }
            _ => {}
        }
    }

    let mut clean_text = ACTION_RE.replace_all(ai_response, "").trim().to_string();
    let had_errors = !errors.is_empty();
    if had_errors {
        clean_text = errors.join(" ");
    }
    if clean_text.is_empty() {
        clean_text = "Listo.".into();
    }

    ActionResult {
        clean_text,
        settings_changed,
        open_config,
        whatsapp_messages: wa_msgs,
        had_errors,
    }
}
