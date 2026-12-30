use once_cell::sync::Lazy;
use regex::Regex;
use std::collections::{HashMap, HashSet};
use std::os::windows::process::CommandExt;
use std::path::Path;
use std::process::Command;
use std::thread;
use std::time::Duration;
use windows::Win32::Foundation::{LPARAM, WPARAM};
use windows::Win32::Media::Audio::Endpoints::IAudioEndpointVolume;
use windows::Win32::Media::Audio::{eMultimedia, eRender, IMMDeviceEnumerator, MMDeviceEnumerator};
use windows::Win32::System::Com::{
    CoCreateInstance, CoInitializeEx, CLSCTX_ALL, COINIT_MULTITHREADED,
};
use windows::Win32::UI::Input::KeyboardAndMouse::{
    keybd_event, mouse_event, KEYEVENTF_KEYUP, MOUSEEVENTF_MOVE, VK_CONTROL, VK_D, VK_F4, VK_LWIN,
    VK_MENU, VK_TAB, VK_W,
};
use windows::Win32::UI::WindowsAndMessaging::{
    SendMessageW, HWND_BROADCAST, SC_MONITORPOWER, WM_SYSCOMMAND,
};

const CREATE_NO_WINDOW: u32 = 0x08000000;

static DANGEROUS_PS_RE: Lazy<Regex> = Lazy::new(|| {
    Regex::new(
        r"(?i)(format-volume|\bformat\s+[a-z]:|remove-item\s+.*c:\\windows|rd\s+/s.*c:\\windows|bcdedit|diskpart|clear-disk)",
    )
    .unwrap()
});

static PROTECTED_PROCS: Lazy<HashSet<&'static str>> = Lazy::new(|| {
    [
        "explorer.exe",
        "csrss.exe",
        "wininit.exe",
        "winlogon.exe",
        "lsass.exe",
        "services.exe",
        "svchost.exe",
        "system",
        "dwm.exe",
        "lumi.exe",
    ]
    .into_iter()
    .collect()
});

pub fn normalize_str(s: &str) -> String {
    let mut out = String::with_capacity(s.len());
    for ch in s.to_lowercase().chars() {
        let mapped = match ch {
            'á' | 'à' | 'ä' | 'â' => 'a',
            'é' | 'è' | 'ë' | 'ê' => 'e',
            'í' | 'ì' | 'ï' | 'î' => 'i',
            'ó' | 'ò' | 'ö' | 'ô' => 'o',
            'ú' | 'ù' | 'ü' | 'û' => 'u',
            'ñ' => 'n',
            c if c.is_ascii_alphanumeric() => c,
            _ => ' ',
        };
        out.push(mapped);
    }
    out.split_whitespace().collect::<Vec<_>>().join(" ")
}

pub fn similarity_ratio(a: &str, b: &str) -> f32 {
    if a == b {
        return 1.0;
    }
    let a_chars: Vec<char> = a.chars().collect();
    let b_chars: Vec<char> = b.chars().collect();
    let n = a_chars.len();
    let m = b_chars.len();
    if n == 0 || m == 0 {
        return 0.0;
    }
    let mut prev = vec![0usize; m + 1];
    let mut curr = vec![0usize; m + 1];
    for j in 0..=m {
        prev[j] = j;
    }
    for i in 1..=n {
        curr[0] = i;
        for j in 1..=m {
            let cost = if a_chars[i - 1] == b_chars[j - 1] { 0 } else { 1 };
            curr[j] = (prev[j] + 1).min(curr[j - 1] + 1).min(prev[j - 1] + cost);
        }
        std::mem::swap(&mut prev, &mut curr);
    }
    let dist = prev[m] as f32;
    1.0 - (dist / (n.max(m) as f32))
}

fn get_volume_endpoint() -> Option<IAudioEndpointVolume> {
    unsafe {
        let _ = CoInitializeEx(None, COINIT_MULTITHREADED);
        let enumerator: IMMDeviceEnumerator =
            CoCreateInstance(&MMDeviceEnumerator, None, CLSCTX_ALL).ok()?;
        let device = enumerator
            .GetDefaultAudioEndpoint(eRender, eMultimedia)
            .ok()?;
        device.Activate::<IAudioEndpointVolume>(CLSCTX_ALL, None).ok()
    }
}

pub fn get_volume() -> Option<i32> {
    let ep = get_volume_endpoint()?;
    unsafe {
        let scalar = ep.GetMasterVolumeLevelScalar().ok()?;
        Some((scalar * 100.0).round() as i32)
    }
}

pub fn get_volume_state() -> Option<(i32, bool)> {
    let ep = get_volume_endpoint()?;
    unsafe {
        let scalar = ep.GetMasterVolumeLevelScalar().ok()?;
        let muted = ep.GetMute().map(|b| b.as_bool()).unwrap_or(false);
        Some(((scalar * 100.0).round() as i32, muted))
    }
}

pub fn set_volume(percent: i32) -> (bool, String) {
    let pct = percent.clamp(0, 100);
    let Some(ep) = get_volume_endpoint() else {
        return (false, "No pude acceder al control de volumen de Windows.".into());
    };
    unsafe {
        let _ = ep.SetMute(false, std::ptr::null());
        if ep
            .SetMasterVolumeLevelScalar(pct as f32 / 100.0, std::ptr::null())
            .is_ok()
        {
            return (true, format!("Volumen en {pct}%."));
        }
    }
    (false, "No pude cambiar el volumen de Windows.".into())
}

pub fn change_volume(delta: i32) -> (bool, String) {
    let Some(cur) = get_volume() else {
        return (false, "No pude leer el volumen actual de Windows.".into());
    };
    set_volume(cur + delta)
}

pub fn mute_volume(mute: Option<bool>) -> (bool, String) {
    let Some(ep) = get_volume_endpoint() else {
        return (false, "No pude acceder al audio de Windows.".into());
    };
    unsafe {
        let target = match mute {
            Some(m) => m,
            None => !ep.GetMute().map(|b| b.as_bool()).unwrap_or(false),
        };
        if ep.SetMute(target, std::ptr::null()).is_ok() {
            return (
                true,
                if target {
                    "PC silenciada.".into()
                } else {
                    "Audio reactivado.".into()
                },
            );
        }
    }
    (false, "No pude cambiar el silencio de Windows.".into())
}

fn list_active_processes() -> Vec<String> {
    let output = Command::new("tasklist")
        .args(["/FO", "CSV", "/NH"])
        .creation_flags(CREATE_NO_WINDOW)
        .output();
    let Ok(res) = output else { return vec![] };
    let stdout = String::from_utf8_lossy(&res.stdout);
    let mut seen = HashSet::new();
    let mut out = Vec::new();
    for line in stdout.lines() {
        if let Some(rest) = line.strip_prefix('"') {
            if let Some(proc_name) = rest.split('"').next() {
                let low = proc_name.to_lowercase();
                if !low.is_empty() && seen.insert(low) {
                    out.push(proc_name.to_string());
                }
            }
        }
    }
    out
}

pub fn close_app(name: &str) -> (bool, String) {
    let q = normalize_str(name);
    if q.is_empty() {
        return (false, "No indicaste qué aplicación cerrar.".into());
    }

    let aliases: HashMap<&str, &[&str]> = HashMap::from([
        ("chrome", &["chrome.exe"][..]),
        ("google chrome", &["chrome.exe"][..]),
        ("navegador", &["chrome.exe", "msedge.exe", "firefox.exe", "brave.exe"][..]),
        ("edge", &["msedge.exe"][..]),
        ("firefox", &["firefox.exe"][..]),
        ("brave", &["brave.exe"][..]),
        ("spotify", &["Spotify.exe"][..]),
        ("discord", &["Discord.exe"][..]),
        ("steam", &["steam.exe"][..]),
        ("epic", &["EpicGamesLauncher.exe"][..]),
        ("epic games", &["EpicGamesLauncher.exe"][..]),
        ("fortnite", &["FortniteClient-Win64-Shipping.exe", "FortniteLauncher.exe"][..]),
        ("geforce now", &["GeForceNOW.exe", "GeForceNOWContainer.exe"][..]),
        ("geforce", &["GeForceNOW.exe", "GeForceNOWContainer.exe"][..]),
        ("vs code", &["Code.exe"][..]),
        ("vscode", &["Code.exe"][..]),
        ("visual studio code", &["Code.exe"][..]),
        ("word", &["WINWORD.EXE"][..]),
        ("excel", &["EXCEL.EXE"][..]),
        ("powerpoint", &["POWERPNT.EXE"][..]),
        ("notepad", &["notepad.exe", "Notepad.exe"][..]),
        ("bloc de notas", &["notepad.exe", "Notepad.exe"][..]),
        ("calculadora", &["CalculatorApp.exe", "calc.exe"][..]),
        ("paint", &["mspaint.exe"][..]),
        ("whatsapp", &["WhatsApp.exe"][..]),
        ("telegram", &["Telegram.exe"][..]),
        ("obs", &["obs64.exe", "obs32.exe"][..]),
        ("vlc", &["vlc.exe"][..]),
        ("notion", &["Notion.exe"][..]),
        ("antigravity", &["Antigravity.exe"][..]),
    ]);

    let active = list_active_processes();
    let active_map: HashMap<String, String> =
        active.into_iter().map(|p| (p.to_lowercase(), p)).collect();

    let mut candidates: Vec<String> = Vec::new();
    if let Some(exes) = aliases.get(q.as_str()) {
        for exe in *exes {
            if let Some(orig) = active_map.get(&exe.to_lowercase()) {
                candidates.push(orig.clone());
            }
        }
    }

    let q_nospace = q.replace(' ', "");
    if candidates.is_empty() {
        for (low, orig) in &active_map {
            if PROTECTED_PROCS.contains(low.as_str()) {
                continue;
            }
            let base = low.strip_suffix(".exe").unwrap_or(low);
            if base.len() >= 3 && (base == q_nospace || base.contains(&q_nospace) || q_nospace.contains(base)) {
                candidates.push(orig.clone());
            }
        }
    }

    if candidates.is_empty() {
        let mut best: Option<(String, f32)> = None;
        for (low, orig) in &active_map {
            if PROTECTED_PROCS.contains(low.as_str()) {
                continue;
            }
            let base = low.strip_suffix(".exe").unwrap_or(low);
            let sc = similarity_ratio(&q_nospace, base);
            if best.as_ref().map(|b| sc > b.1).unwrap_or(true) {
                best = Some((orig.clone(), sc));
            }
        }
        if let Some((orig, sc)) = best {
            if sc >= 0.72 {
                candidates.push(orig);
            }
        }
    }

    if candidates.is_empty() {
        return (false, format!("'{name}' no estaba abierto en este momento."));
    }

    let mut closed = 0;
    for exe in candidates {
        if PROTECTED_PROCS.contains(exe.to_lowercase().as_str()) {
            continue;
        }
        if let Ok(r) = Command::new("taskkill")
            .args(["/IM", &exe, "/T", "/F"])
            .creation_flags(CREATE_NO_WINDOW)
            .output()
        {
            if r.status.success() {
                closed += 1;
            }
        }
    }

    if closed > 0 {
        (true, format!("Cerré {name}."))
    } else {
        (
            false,
            format!("No pude cerrar '{name}' (puede requerir permisos de administrador)."),
        )
    }
}

fn send_combo(mod_vk: u8, key_vk: u8) {
    unsafe {
        keybd_event(mod_vk, 0, Default::default(), 0);
        keybd_event(key_vk, 0, Default::default(), 0);
        keybd_event(key_vk, 0, KEYEVENTF_KEYUP, 0);
        keybd_event(mod_vk, 0, KEYEVENTF_KEYUP, 0);
    }
}

pub fn system_cmd(cmd: &str) -> (bool, String) {
    let c = normalize_str(cmd);
    match c.as_str() {
        "close tab" | "cerrar pestana" | "close_tab" => {
            send_combo(VK_CONTROL.0 as u8, VK_W.0 as u8);
            (true, "Cerré la pestaña actual.".into())
        }
        "close window" | "cerrar ventana" | "close_window" => {
            send_combo(VK_MENU.0 as u8, VK_F4.0 as u8);
            (true, "Cerré la ventana activa.".into())
        }
        "show desktop" | "minimize all" | "mostrar escritorio" | "minimizar todo" | "show_desktop" => {
            send_combo(VK_LWIN.0 as u8, VK_D.0 as u8);
            (true, "Mostré el escritorio.".into())
        }
        "switch window" | "cambiar ventana" | "switch_window" => {
            send_combo(VK_MENU.0 as u8, VK_TAB.0 as u8);
            (true, "Cambié de ventana.".into())
        }
        "lock" | "lock pc" | "bloquear" | "lock_pc" => {
            let _ = Command::new("rundll32.exe")
                .args(["user32.dll,LockWorkStation"])
                .creation_flags(CREATE_NO_WINDOW)
                .spawn();
            (true, "PC bloqueada.".into())
        }
        "screen off" | "apagar pantalla" | "apagar monitor" | "screen_off" => {
            thread::spawn(|| {
                thread::sleep(Duration::from_millis(450));
                unsafe {
                    let _ = SendMessageW(
                        HWND_BROADCAST,
                        WM_SYSCOMMAND,
                        WPARAM(SC_MONITORPOWER as usize),
                        LPARAM(2),
                    );
                }
            });
            (true, "Apagué el monitor (tu sesión sigue abierta).".into())
        }
        "screen on" | "prender pantalla" | "encender pantalla" | "prender monitor" | "screen_on" => {
            unsafe {
                let _ = SendMessageW(
                    HWND_BROADCAST,
                    WM_SYSCOMMAND,
                    WPARAM(SC_MONITORPOWER as usize),
                    LPARAM(-1),
                );
                mouse_event(MOUSEEVENTF_MOVE, 1, 0, 0, 0);
                mouse_event(MOUSEEVENTF_MOVE, -1, 0, 0, 0);
            }
            (true, "Monitor encendido.".into())
        }
        "sleep" | "sleep pc" | "suspender" | "sleep_pc" => {
            let _ = Command::new("rundll32.exe")
                .args(["powrprof.dll,SetSuspendState", "0,1,0"])
                .creation_flags(CREATE_NO_WINDOW)
                .spawn();
            (true, "Suspendiendo la computadora.".into())
        }
        _ => (false, format!("No reconozco el comando de sistema '{cmd}'.")),
    }
}

pub fn open_folder(name: &str) -> (bool, String) {
    let home = std::env::var("USERPROFILE").unwrap_or_default();
    let q = normalize_str(name);
    let target = match q.as_str() {
        "descargas" | "downloads" => format!("{home}\\Downloads"),
        "documentos" | "documents" => format!("{home}\\Documents"),
        "escritorio" | "desktop" => {
            let od = format!("{home}\\OneDrive\\Escritorio");
            if Path::new(&od).is_dir() { od } else { format!("{home}\\Desktop") }
        }
        "imagenes" | "pictures" => format!("{home}\\Pictures"),
        "musica" | "music" => format!("{home}\\Music"),
        "videos" => format!("{home}\\Videos"),
        _ => name.to_string(),
    };
    if !Path::new(&target).is_dir() {
        return (false, format!("No encontré la carpeta '{name}'."));
    }
    match Command::new("explorer.exe").arg(&target).spawn() {
        Ok(_) => (true, format!("Abrí la carpeta {name}.")),
        Err(e) => (false, format!("No pude abrir la carpeta '{name}' ({e}).")),
    }
}

fn find_winget_id(subcmd: &str, query: &str) -> Option<String> {
    let res = Command::new("winget")
        .args([subcmd, query, "--accept-source-agreements"])
        .creation_flags(CREATE_NO_WINDOW)
        .output()
        .ok()?;
    let stdout = String::from_utf8_lossy(&res.stdout);
    let lines: Vec<&str> = stdout.lines().filter(|l| !l.trim().is_empty()).collect();
    let sep = lines.iter().position(|l| l.starts_with("---"))?;
    let first = lines.get(sep + 1)?;
    let split_re = Regex::new(r"\s{2,}").ok()?;
    let cols: Vec<&str> = split_re.split(first.trim()).collect();
    if cols.len() >= 2 && !cols[1].is_empty() {
        return Some(cols[1].trim().to_string());
    }
    None
}

pub fn install_program(name: &str) -> (bool, String) {
    let q = name.trim();
    if q.is_empty() {
        return (false, "No indicaste qué programa instalar.".into());
    }
    let pkg_id = find_winget_id("search", q);
    let mut cmd = Command::new("winget");
    if let Some(ref id) = pkg_id {
        cmd.args([
            "install",
            "--id",
            id,
            "--exact",
            "--accept-package-agreements",
            "--accept-source-agreements",
        ]);
    } else {
        cmd.args([
            "install",
            q,
            "--accept-package-agreements",
            "--accept-source-agreements",
        ]);
    }
    match cmd.creation_flags(CREATE_NO_WINDOW).output() {
        Ok(res) => {
            let out = format!(
                "{}\n{}",
                String::from_utf8_lossy(&res.stdout),
                String::from_utf8_lossy(&res.stderr)
            )
            .to_lowercase();
            if res.status.success()
                || out.contains("successfully installed")
                || out.contains("instalado correctamente")
            {
                return (true, format!("Instalé {q} correctamente."));
            }
            if out.contains("already installed") || out.contains("ya está instalado") {
                return (true, format!("{q} ya estaba instalado en tu computadora."));
            }
            (
                false,
                format!("No pude instalar '{q}' automáticamente con winget."),
            )
        }
        Err(e) => (false, format!("Error ejecutando winget: {e}")),
    }
}

pub fn uninstall_program(name: &str) -> (bool, String) {
    let q = name.trim();
    if q.is_empty() {
        return (false, "No indicaste qué programa desinstalar.".into());
    }
    let pkg_id = find_winget_id("list", q);
    let mut cmd = Command::new("winget");
    if let Some(ref id) = pkg_id {
        cmd.args(["uninstall", "--id", id, "--exact", "--accept-source-agreements"]);
    } else {
        cmd.args(["uninstall", q, "--accept-source-agreements"]);
    }
    if let Ok(res) = cmd.creation_flags(CREATE_NO_WINDOW).output() {
        let out = format!(
            "{}\n{}",
            String::from_utf8_lossy(&res.stdout),
            String::from_utf8_lossy(&res.stderr)
        )
        .to_lowercase();
        if res.status.success()
            || out.contains("successfully uninstalled")
            || out.contains("desinstalado correctamente")
        {
            return (true, format!("Desinstalé {q} correctamente."));
        }
    }

    // Fallback AppxPackage (Microsoft Store apps)
    let ps_safe = q.replace('\'', "''");
    let script = format!(
        "$p = Get-AppxPackage '*{ps_safe}*' | Select-Object -First 1; if ($p) {{ $p | Remove-AppxPackage; Write-Output ('REMOVED:' + $p.Name) }} else {{ exit 2 }}"
    );
    if let Ok(ps) = Command::new("powershell")
        .args(["-NoProfile", "-Command", &script])
        .creation_flags(CREATE_NO_WINDOW)
        .output()
    {
        if ps.status.success() && String::from_utf8_lossy(&ps.stdout).contains("REMOVED:") {
            return (true, format!("Desinstalé {q} correctamente."));
        }
    }

    (
        false,
        format!("No encontré o no pude desinstalar '{q}' (puede requerir confirmación manual o no estar instalado)."),
    )
}

pub fn run_powershell(command: &str) -> (bool, String) {
    let cmd = command.trim();
    if cmd.is_empty() {
        return (false, "No se recibió ningún comando para ejecutar.".into());
    }
    if DANGEROUS_PS_RE.is_match(cmd) {
        return (
            false,
            "Bloqueé ese comando por seguridad para proteger Windows.".into(),
        );
    }
    match Command::new("powershell")
        .args(["-NoProfile", "-Command", cmd])
        .creation_flags(CREATE_NO_WINDOW)
        .output()
    {
        Ok(res) => {
            if res.status.success() {
                let out = String::from_utf8_lossy(&res.stdout).trim().to_string();
                let short: String = out.chars().take(300).collect();
                (true, if short.is_empty() { "Comando ejecutado.".into() } else { short })
            } else {
                let err = String::from_utf8_lossy(&res.stderr);
                let short: String = err.trim().chars().take(180).collect();
                (false, format!("El comando falló: {short}"))
            }
        }
        Err(e) => (false, format!("Error ejecutando PowerShell: {e}")),
    }
}
