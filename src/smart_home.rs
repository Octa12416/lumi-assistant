// Smart Home Lights Control: Local WiZ UDP, Home Assistant API, or Webhooks (IFTTT / Google Home / Smart Life)
use crate::pc_control::normalize_str;
use crate::settings::LumiSettings;
use std::net::UdpSocket;
use std::time::Duration;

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
