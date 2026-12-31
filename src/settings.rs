use serde::{Deserialize, Serialize};
use std::fs;
use std::path::PathBuf;
use winreg::enums::*;
use winreg::RegKey;

pub fn base_dir() -> PathBuf {
    if let Ok(exe) = std::env::current_exe() {
        if let Some(parent) = exe.parent() {
            // If running from target/release or target/debug during dev, check ancestor for settings.json
            let candidate = parent.join("settings.json");
            if candidate.exists() {
                return parent.to_path_buf();
            }
            if let Some(p2) = parent.parent().and_then(|p| p.parent()) {
                if p2.join("settings.json").exists() || p2.join("Cargo.toml").exists() {
                    return p2.to_path_buf();
                }
            }
            return parent.to_path_buf();
        }
    }
    std::env::current_dir().unwrap_or_else(|_| PathBuf::from("."))
}

pub fn settings_path() -> PathBuf {
    base_dir().join("settings.json")
}

fn default_proveedor_voz() -> String { "edge".into() }
fn default_voz_neural() -> String { "es-AR-ElenaNeural".into() }
fn default_velocidad_voz() -> i32 { 8 }
fn default_elevenlabs_voice() -> String { "EXAVITQu4vr4xnSDxMaL".into() }
fn default_elevenlabs_model() -> String { "eleven_flash_v2_5".into() }
fn default_true() -> bool { true }
fn default_idioma_stt() -> String { "es-AR".into() }
fn default_tecla() -> String { "F8".into() }
fn default_wake_words() -> Vec<String> {
    vec![
        "lumi".into(),
        "hey lumi".into(),
        "ey lumi".into(),
        "oye lumi".into(),
        "hola lumi".into(),
        "ok lumi".into(),
    ]
}
fn default_sensibilidad() -> i32 { 110 }
fn default_color() -> String { "naranja".into() }
fn default_traje() -> String { "ninguno".into() }
fn default_modo_pill() -> String { "lumi_y_hora".into() }
fn default_hover_abrir() -> u32 { 130 }
fn default_hover_cerrar() -> u32 { 440 }
fn default_ai_provider() -> String { "gemini".into() }
fn default_ai_model() -> String { "gemini-3.5-flash-lite".into() }
fn default_ollama_url() -> String { "http://127.0.0.1:11434".into() }
fn default_agy_path() -> String { "agy".into() }
fn default_estilo_visual() -> String { "liquid_glass".into() }
fn default_offset_superior_px() -> i32 { 6 }
fn default_posicion_isla() -> String { "top_center".into() }
fn default_mobile_port() -> u16 { 3745 }
fn default_mobile_token() -> String {
    uuid::Uuid::new_v4().simple().to_string().chars().take(16).collect()
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct LumiSettings {
    #[serde(default = "default_proveedor_voz")]
    pub proveedor_voz: String,
    #[serde(default = "default_voz_neural")]
    pub voz_neural: String,
    #[serde(default = "default_velocidad_voz")]
    pub velocidad_voz: i32,
    #[serde(default)]
    pub elevenlabs_api_key: String,
    #[serde(default = "default_elevenlabs_voice")]
    pub elevenlabs_voice_id: String,
    #[serde(default = "default_elevenlabs_model")]
    pub elevenlabs_model: String,
    #[serde(default = "default_true")]
    pub leer_respuestas: bool,

    #[serde(default = "default_idioma_stt")]
    pub idioma_stt: String,
    #[serde(default = "default_tecla")]
    pub tecla_activacion: String,
    #[serde(default = "default_true")]
    pub wake_word_activo: bool,
    #[serde(default = "default_wake_words")]
    pub wake_words: Vec<String>,
    #[serde(default = "default_sensibilidad")]
    pub sensibilidad_mic: i32,

    #[serde(default = "default_color")]
    pub lumi_color: String,
    #[serde(default = "default_traje")]
    pub lumi_traje: String,

    #[serde(default = "default_modo_pill")]
    pub modo_pill: String,
    #[serde(default = "default_true")]
    pub hover_para_abrir: bool,
    #[serde(default = "default_hover_abrir")]
    pub hover_abrir_ms: u32,
    #[serde(default = "default_hover_cerrar")]
    pub hover_cerrar_ms: u32,
    #[serde(default = "default_true")]
    pub iniciar_con_windows: bool,
    #[serde(default = "default_true")]
    pub check_updates_auto: bool,
    #[serde(default = "default_true")]
    pub ocultar_en_pantalla_completa: bool,
    #[serde(default = "default_true")]
    pub mostrar_widget_musica: bool,
    #[serde(default = "default_estilo_visual")]
    pub estilo_visual: String,
    #[serde(default = "default_offset_superior_px")]
    pub offset_superior_px: i32,
    #[serde(default = "default_posicion_isla")]
    pub posicion_isla: String,
    #[serde(default)]
    pub ocultar_barra: bool,
    #[serde(default = "default_true")]
    pub atajo_spotlight: bool,
    #[serde(default = "default_true")]
    pub mostrar_hud_volumen: bool,
    #[serde(default = "default_true")]
    pub media_universal_windows: bool,

    #[serde(default = "default_ai_provider")]
    pub ai_provider: String,
    #[serde(default)]
    pub ai_api_key: String,
    #[serde(default = "default_ai_model")]
    pub ai_model: String,
    #[serde(default = "default_ollama_url")]
    pub ollama_url: String,

    #[serde(default = "default_agy_path")]
    pub agy_path: String,
    #[serde(default = "default_true")]
    pub usar_servidor_compartido: bool,

    // Spotify OAuth PKCE
    #[serde(default)]
    pub spotify_client_id: String,
    #[serde(default)]
    pub spotify_access_token: String,
    #[serde(default)]
    pub spotify_refresh_token: String,
    #[serde(default)]
    pub spotify_token_expires_at: i64,

    // Smart Home / Lights (none | smart_life | wiz_local | home_assistant | webhook)
    #[serde(default)]
    pub smart_home_provider: String,
    #[serde(default)]
    pub tuya_access_id: String,
    #[serde(default)]
    pub tuya_access_secret: String,
    #[serde(default)]
    pub tuya_region: String,
    #[serde(default)]
    pub tuya_uid: String,
    #[serde(default)]
    pub ha_url: String,
    #[serde(default)]
    pub ha_token: String,
    #[serde(default)]
    pub light_webhook_on: String,
    #[serde(default)]
    pub light_webhook_off: String,

    // Lumi Mobile companion server (LAN PWA / Mobile App)
    #[serde(default = "default_true")]
    pub mobile_enabled: bool,
    #[serde(default = "default_mobile_port")]
    pub mobile_port: u16,
    #[serde(default = "default_mobile_token")]
    pub mobile_token: String,
}

impl Default for LumiSettings {
    fn default() -> Self {
        Self {
            proveedor_voz: default_proveedor_voz(),
            voz_neural: default_voz_neural(),
            velocidad_voz: default_velocidad_voz(),
            elevenlabs_api_key: String::new(),
            elevenlabs_voice_id: default_elevenlabs_voice(),
            elevenlabs_model: default_elevenlabs_model(),
            leer_respuestas: true,
            idioma_stt: default_idioma_stt(),
            tecla_activacion: default_tecla(),
            wake_word_activo: true,
            wake_words: default_wake_words(),
            sensibilidad_mic: default_sensibilidad(),
            lumi_color: default_color(),
            lumi_traje: default_traje(),
            modo_pill: default_modo_pill(),
            hover_para_abrir: true,
            hover_abrir_ms: default_hover_abrir(),
            hover_cerrar_ms: default_hover_cerrar(),
            iniciar_con_windows: true,
            check_updates_auto: true,
            ocultar_en_pantalla_completa: true,
            mostrar_widget_musica: true,
            estilo_visual: default_estilo_visual(),
            offset_superior_px: default_offset_superior_px(),
            posicion_isla: default_posicion_isla(),
            ocultar_barra: false,
            atajo_spotlight: true,
            mostrar_hud_volumen: true,
            media_universal_windows: true,
            ai_provider: default_ai_provider(),
            ai_api_key: String::new(),
            ai_model: default_ai_model(),
            ollama_url: default_ollama_url(),
            agy_path: default_agy_path(),
            usar_servidor_compartido: true,
            spotify_client_id: String::new(),
            spotify_access_token: String::new(),
            spotify_refresh_token: String::new(),
            spotify_token_expires_at: 0,
            smart_home_provider: String::new(),
            tuya_access_id: String::new(),
            tuya_access_secret: String::new(),
            tuya_region: "https://openapi.tuyaus.com".into(),
            tuya_uid: String::new(),
            ha_url: String::new(),
            ha_token: String::new(),
            light_webhook_on: String::new(),
            light_webhook_off: String::new(),
            mobile_enabled: true,
            mobile_port: default_mobile_port(),
            mobile_token: default_mobile_token(),
        }
    }
}

impl LumiSettings {
    pub fn rate_str(&self) -> String {
        if self.velocidad_voz >= 0 {
            format!("+{}%", self.velocidad_voz)
        } else {
            format!("{}%", self.velocidad_voz)
        }
    }

    pub fn load() -> Self {
        let path = settings_path();
        if path.exists() {
            if let Ok(raw) = fs::read_to_string(&path) {
                let clean = raw.trim_start_matches('\u{feff}');
                if let Ok(cfg) = serde_json::from_str::<LumiSettings>(clean) {
                    return cfg;
                }
            }
            // Never overwrite an existing settings.json on parse error (protects API keys)
            return Self::default();
        }
        let def = Self::default();
        let _ = def.save();
        def
    }

    pub fn save(&self) -> Result<(), String> {
        let path = settings_path();
        let json = serde_json::to_string_pretty(self).map_err(|e| e.to_string())?;
        fs::write(&path, json).map_err(|e| e.to_string())
    }
}

pub fn apply_windows_autostart(enable: bool) -> bool {
    let hkcu = RegKey::predef(HKEY_CURRENT_USER);
    let path = "Software\\Microsoft\\Windows\\CurrentVersion\\Run";
    let Ok((key, _)) = hkcu.create_subkey(path) else {
        return false;
    };
    if enable {
        if let Ok(exe) = std::env::current_exe() {
            let val = format!("\"{}\"", exe.to_string_lossy());
            return key.set_value("LumiAssistant", &val).is_ok();
        }
        false
    } else {
        let _ = key.delete_value("LumiAssistant");
        true
    }
}
