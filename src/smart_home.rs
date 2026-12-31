// Smart Home Lights Control: Native Smart Life / Tuya Cloud API, Local WiZ UDP, Home Assistant API, or Webhooks
use crate::pc_control::{normalize_str, similarity_ratio};
use crate::settings::LumiSettings;
use sha2::{Digest, Sha256};
use std::net::UdpSocket;
use std::time::{Duration, SystemTime, UNIX_EPOCH};

// --- PURE-RUST HMAC-SHA256 FOR TUYA / SMART LIFE OPENAPI V2.0 ---

fn sha256_hex_lower(data: &[u8]) -> String {
    let mut h = Sha256::new();
    h.update(data);
    h.finalize().iter().map(|b| format!("{b:02x}")).collect()
}

fn hmac_sha256_hex_upper(key: &[u8], msg: &[u8]) -> String {
    const BLOCK: usize = 64;
    let mut k_block = [0u8; BLOCK];
    if key.len() > BLOCK {
        let mut h = Sha256::new();
        h.update(key);
        k_block[..32].copy_from_slice(&h.finalize());
    } else {
        k_block[..key.len()].copy_from_slice(key);
    }
    let mut ipad = [0x36u8; BLOCK];
    let mut opad = [0x5cu8; BLOCK];
    for i in 0..BLOCK {
        ipad[i] ^= k_block[i];
        opad[i] ^= k_block[i];
    }
    let mut inner = Sha256::new();
    inner.update(&ipad);
    inner.update(msg);
    let inner_hash = inner.finalize();

    let mut outer = Sha256::new();
    outer.update(&opad);
    outer.update(&inner_hash);
    outer.finalize().iter().map(|b| format!("{b:02X}")).collect()
}

fn tuya_now_ms() -> u128 {
    SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .unwrap_or_default()
        .as_millis()
}

fn tuya_base_url(region: &str) -> String {
    let r = region.trim().trim_end_matches('/');
    if r.is_empty() {
        "https://openapi.tuyaus.com".into()
    } else {
        r.to_string()
    }
}

fn tuya_get_token(
    client: &reqwest::blocking::Client,
    base: &str,
    access_id: &str,
    access_secret: &str,
) -> Result<(String, String), String> {
    let path = "/v1.0/token?grant_type=1";
    let t = tuya_now_ms().to_string();
    let body_hash = sha256_hex_lower(b"");
    let string_to_sign = format!("GET\n{body_hash}\n\n{path}");
    let sign_str = format!("{access_id}{t}{string_to_sign}");
    let sign = hmac_sha256_hex_upper(access_secret.as_bytes(), sign_str.as_bytes());

    let resp = client
        .get(format!("{base}{path}"))
        .header("client_id", access_id)
        .header("sign", sign)
        .header("t", t)
        .header("sign_method", "HMAC-SHA256")
        .send()
        .map_err(|e| format!("Error conectando con Smart Life / Tuya: {e}"))?;

    let val: serde_json::Value = resp.json().map_err(|e| e.to_string())?;
    if val["success"].as_bool() != Some(true) {
        let msg = val["msg"].as_str().unwrap_or("Credenciales o región incorrectas");
        return Err(format!("Smart Life / Tuya rechazó la conexión: {msg}"));
    }
    let token = val["result"]["access_token"]
        .as_str()
        .ok_or_else(|| "Tuya no devolvió access_token".to_string())?
        .to_string();
    let uid = val["result"]["uid"].as_str().unwrap_or("").to_string();
    Ok((token, uid))
}

fn tuya_signed_request(
    client: &reqwest::blocking::Client,
    base: &str,
    access_id: &str,
    access_secret: &str,
    token: &str,
    method: &str,
    path: &str,
    body_json: Option<&str>,
) -> Result<serde_json::Value, String> {
    let t = tuya_now_ms().to_string();
    let body_str = body_json.unwrap_or("");
    let body_hash = sha256_hex_lower(body_str.as_bytes());
    let string_to_sign = format!("{method}\n{body_hash}\n\n{path}");
    let sign_str = format!("{access_id}{token}{t}{string_to_sign}");
    let sign = hmac_sha256_hex_upper(access_secret.as_bytes(), sign_str.as_bytes());

    let url = format!("{base}{path}");
    let mut req = match method {
        "POST" => client
            .post(&url)
            .header("Content-Type", "application/json")
            .body(body_str.to_string()),
        _ => client.get(&url),
    };
    req = req
        .header("client_id", access_id)
        .header("access_token", token)
        .header("sign", sign)
        .header("t", t)
        .header("sign_method", "HMAC-SHA256");

    let resp = req.send().map_err(|e| format!("Error Tuya API: {e}"))?;
    resp.json::<serde_json::Value>().map_err(|e| e.to_string())
}

#[derive(Debug, Clone)]
pub struct TuyaDevice {
    pub id: String,
    pub name: String,
    pub switch_code: String,
}

fn detect_switch_code(dev: &serde_json::Value) -> String {
    if let Some(statuses) = dev["status"].as_array() {
        for st in statuses {
            if let Some(code) = st["code"].as_str() {
                if matches!(code, "switch_led" | "switch_1" | "switch" | "switch_all") {
                    return code.to_string();
                }
            }
        }
    }
    let cat = dev["category"].as_str().unwrap_or("");
    if matches!(cat, "dj" | "dd" | "fwd" | "tgq" | "xdd" | "dc" | "fsd") {
        "switch_led".into()
    } else {
        "switch_1".into()
    }
}

pub fn tuya_list_devices(settings: &LumiSettings) -> Result<Vec<TuyaDevice>, String> {
    let cid = settings.tuya_access_id.trim();
    let sec = settings.tuya_access_secret.trim();
    if cid.is_empty() || sec.is_empty() {
        return Err("Faltan Access ID y Access Secret de Tuya / Smart Life en ⚙️ Config → 🔌 Conexiones → 💡 Luces.".into());
    }
    let base = tuya_base_url(&settings.tuya_region);
    let client = reqwest::blocking::Client::builder()
        .timeout(Duration::from_secs(12))
        .build()
        .map_err(|e| e.to_string())?;

    let (token, tok_uid) = tuya_get_token(&client, &base, cid, sec)?;
    let uid = if !settings.tuya_uid.trim().is_empty() {
        settings.tuya_uid.trim().to_string()
    } else {
        tok_uid
    };

    // Try user devices endpoint first, fallback to iot-01 associated-users devices
    let mut raw_list: Vec<serde_json::Value> = Vec::new();
    if !uid.is_empty() {
        let path = format!("/v1.0/users/{uid}/devices");
        if let Ok(val) = tuya_signed_request(&client, &base, cid, sec, &token, "GET", &path, None) {
            if let Some(arr) = val["result"].as_array() {
                raw_list = arr.clone();
            }
        }
    }
    if raw_list.is_empty() {
        let path = "/v1.0/iot-01/associated-users/devices?last_row_key=&size=50";
        if let Ok(val) = tuya_signed_request(&client, &base, cid, sec, &token, "GET", path, None) {
            if let Some(arr) = val["result"]["devices"].as_array() {
                raw_list = arr.clone();
            }
        }
    }

    let mut devices = Vec::new();
    for d in raw_list {
        let id = d["id"].as_str().unwrap_or("").to_string();
        let name = d["name"].as_str().unwrap_or("").trim().to_string();
        if !id.is_empty() && !name.is_empty() {
            let switch_code = detect_switch_code(&d);
            devices.push(TuyaDevice { id, name, switch_code });
        }
    }

    if devices.is_empty() {
        return Err("Conecté con Tuya pero no aparecieron focos. Revisá que tu app Smart Life esté vinculada en Tuya IoT → Devices → Link Tuya App Account y elegí la región correcta (América Oeste).".into());
    }
    Ok(devices)
}

fn control_tuya_smart_life(settings: &LumiSettings, light_name: &str, turn_on: bool) -> (bool, String) {
    let devices = match tuya_list_devices(settings) {
        Ok(d) => d,
        Err(e) => return (false, e),
    };
    let cid = settings.tuya_access_id.trim();
    let sec = settings.tuya_access_secret.trim();
    let base = tuya_base_url(&settings.tuya_region);
    let Ok(client) = reqwest::blocking::Client::builder()
        .timeout(Duration::from_secs(12))
        .build()
    else {
        return (false, "Error creando cliente HTTP.".into());
    };
    let Ok((token, _)) = tuya_get_token(&client, &base, cid, sec) else {
        return (false, "No pude autenticar con Smart Life / Tuya.".into());
    };

    let q = normalize_str(light_name);
    let targets: Vec<&TuyaDevice> = if q.is_empty()
        || matches!(q.as_str(), "todas" | "todo" | "luces" | "las luces" | "la luz" | "luz" | "all")
    {
        devices.iter().collect()
    } else {
        let mut matched: Vec<&TuyaDevice> = devices
            .iter()
            .filter(|d| {
                let dn = normalize_str(&d.name);
                dn.contains(&q) || q.contains(&dn)
            })
            .collect();
        if matched.is_empty() {
            if let Some((best, sc)) = devices
                .iter()
                .map(|d| (d, similarity_ratio(&q, &normalize_str(&d.name))))
                .max_by(|a, b| a.1.partial_cmp(&b.1).unwrap_or(std::cmp::Ordering::Equal))
            {
                if sc >= 0.55 {
                    matched.push(best);
                }
            }
        }
        matched
    };

    if targets.is_empty() {
        let names: Vec<&str> = devices.iter().map(|d| d.name.as_str()).collect();
        return (
            false,
            format!("No encontré una luz llamada '{light_name}'. Tus dispositivos en Smart Life son: {}.", names.join(", ")),
        );
    }

    let mut ok_names = Vec::new();
    for dev in targets {
        let path = format!("/v1.0/iot-03/devices/{}/commands", dev.id);
        let body = serde_json::json!({
            "commands": [{ "code": dev.switch_code, "value": turn_on }]
        })
        .to_string();
        if let Ok(val) = tuya_signed_request(&client, &base, cid, sec, &token, "POST", &path, Some(&body)) {
            if val["success"].as_bool() == Some(true) {
                ok_names.push(dev.name.clone());
                continue;
            }
        }
        // Fallback code if bulb uses switch_1 instead of switch_led (or vice-versa)
        let alt_code = if dev.switch_code == "switch_led" { "switch_1" } else { "switch_led" };
        let alt_body = serde_json::json!({
            "commands": [{ "code": alt_code, "value": turn_on }]
        })
        .to_string();
        if let Ok(val) = tuya_signed_request(&client, &base, cid, sec, &token, "POST", &path, Some(&alt_body)) {
            if val["success"].as_bool() == Some(true) {
                ok_names.push(dev.name.clone());
            }
        }
    }

    if ok_names.is_empty() {
        (false, "Smart Life no pudo cambiar el estado de la luz (verificá que el foco esté online).".into())
    } else {
        let verb = if turn_on { "Prendí" } else { "Apagué" };
        (true, format!("{verb}: {}.", ok_names.join(", ")))
    }
}

fn control_wiz_udp(turn_on: bool) -> (bool, String) {
    let Ok(sock) = UdpSocket::bind("0.0.0.0:0") else {
        return (false, "No pude abrir el socket UDP local para buscar luces WiZ.".into());
    };
    let _ = sock.set_broadcast(true);
    let _ = sock.set_read_timeout(Some(Duration::from_millis(900)));

    let payload = format!(
        r#"{{"id":1,"method":"setState","params":{{"state":{}}}}}"#,
        if turn_on { "true" } else { "false" }
    );
    if sock.send_to(payload.as_bytes(), "255.255.255.255:38899").is_err() {
        return (false, "No pude enviar señal a la red local para las luces WiZ.".into());
    }
    let mut buf = [0u8; 512];
    let mut replies = 0;
    while sock.recv_from(&mut buf).is_ok() {
        replies += 1;
        if replies >= 8 {
            break;
        }
    }
    if replies > 0 {
        (
            true,
            if turn_on {
                "Prendí las luces.".into()
            } else {
                "Apagué las luces.".into()
            },
        )
    } else {
        (false, "No encontré focos WiZ respondiendo en tu Wi-Fi local.".into())
    }
}

fn control_home_assistant(url: &str, token: &str, light_name: &str, turn_on: bool) -> (bool, String) {
    let base = url.trim().trim_end_matches('/');
    let tok = token.trim();
    if base.is_empty() || tok.is_empty() {
        return (false, "Falta configurar la URL y el Token de Home Assistant en ⚙️ Config → 🔌 Conexiones → 💡 Luces.".into());
    }
    let Ok(client) = reqwest::blocking::Client::builder()
        .timeout(Duration::from_secs(8))
        .build()
    else {
        return (false, "Error creando cliente HTTP para Home Assistant.".into());
    };

    let mut entity_id = "all".to_string();
    let q = normalize_str(light_name);
    if !q.is_empty() && !matches!(q.as_str(), "todas" | "todo" | "luces" | "la luz" | "luz" | "all") {
        if let Ok(resp) = client
            .get(format!("{base}/api/states"))
            .bearer_auth(tok)
            .send()
        {
            if let Ok(serde_json::Value::Array(states)) = resp.json::<serde_json::Value>() {
                for st in states {
                    let eid = st["entity_id"].as_str().unwrap_or("");
                    if !(eid.starts_with("light.") || eid.starts_with("switch.")) {
                        continue;
                    }
                    let fname = normalize_str(st["attributes"]["friendly_name"].as_str().unwrap_or(""));
                    if fname.contains(&q) || q.contains(&fname) || eid.to_lowercase().contains(&q.replace(' ', "_")) {
                        entity_id = eid.to_string();
                        break;
                    }
                }
            }
        }
    }

    let domain = if entity_id.starts_with("switch.") { "switch" } else { "light" };
    let svc = if turn_on { "turn_on" } else { "turn_off" };
    let body = serde_json::json!({ "entity_id": entity_id });
    match client
        .post(format!("{base}/api/services/{domain}/{svc}"))
        .bearer_auth(tok)
        .json(&body)
        .send()
    {
        Ok(r) if r.status().is_success() => (
            true,
            if turn_on {
                format!("Prendí {}.", if light_name.is_empty() { "las luces" } else { light_name })
            } else {
                format!("Apagué {}.", if light_name.is_empty() { "las luces" } else { light_name })
            },
        ),
        Ok(r) => (false, format!("Home Assistant devolvió HTTP {}.", r.status().as_u16())),
        Err(e) => (false, format!("No pude conectar con Home Assistant ({e}).")),
    }
}

fn control_webhook(url_on: &str, url_off: &str, turn_on: bool) -> (bool, String) {
    let target = if turn_on { url_on.trim() } else { url_off.trim() };
    if target.is_empty() {
        return (
            false,
            "Todavía no cargaste los enlaces Webhook de tus luces en ⚙️ Config → 🔌 Conexiones → 💡 Luces (podés conectar Google Home / Smart Life / Tapo vía IFTTT o Home Assistant).".into(),
        );
    }
    let Ok(client) = reqwest::blocking::Client::builder()
        .timeout(Duration::from_secs(10))
        .build()
    else {
        return (false, "Error creando cliente HTTP.".into());
    };
    match client.post(target).send().or_else(|_| client.get(target).send()) {
        Ok(r) if r.status().is_success() => (
            true,
            if turn_on { "Prendí las luces.".into() } else { "Apagué las luces.".into() },
        ),
        Ok(r) => (false, format!("El webhook de luces devolvió HTTP {}.", r.status().as_u16())),
        Err(e) => (false, format!("No pude contactar el webhook de luces ({e}).")),
    }
}

pub fn control_smart_light(settings: &LumiSettings, light_name: &str, turn_on: bool) -> (bool, String) {
    match settings.smart_home_provider.trim().to_lowercase().as_str() {
        "smart_life" | "tuya" => control_tuya_smart_life(settings, light_name, turn_on),
        "wiz_local" => control_wiz_udp(turn_on),
        "home_assistant" => control_home_assistant(
            &settings.ha_url,
            &settings.ha_token,
            light_name,
            turn_on,
        ),
        "webhook" => control_webhook(
            &settings.light_webhook_on,
            &settings.light_webhook_off,
            turn_on,
        ),
        _ => (
            false,
            "Todavía no configuraste tus luces en Lumi. Abrí ⚙️ Config → 🔌 Conexiones → 💡 Luces y elegí tu método (WiZ Wi-Fi local, Home Assistant o Webhooks IFTTT para Google Home / Smart Life)."
                .into(),
        ),
    }
}
