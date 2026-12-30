use crate::pc_control::{normalize_str, similarity_ratio};
use once_cell::sync::Lazy;
use std::collections::{HashMap, HashSet};
use std::fs;
use std::os::windows::process::CommandExt;
use std::path::{Path, PathBuf};
use std::process::Command;
use std::sync::Mutex;

const CREATE_NO_WINDOW: u32 = 0x08000000;

#[derive(Debug, Clone)]
pub struct AppEntry {
    pub name: String,
    pub norm: String,
    pub kind: String, // "file" | "uwp" | "cmd"
    pub target: String,
}

static APPS_CACHE: Lazy<Mutex<Option<Vec<AppEntry>>>> = Lazy::new(|| Mutex::new(None));

pub fn find_chrome() -> Option<String> {
    let home = std::env::var("USERPROFILE").unwrap_or_default();
    let candidates = [
        r"C:\Program Files\Google\Chrome\Application\chrome.exe".to_string(),
        r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe".to_string(),
        format!(r"{home}\AppData\Local\Google\Chrome\Application\chrome.exe"),
    ];
    for c in candidates {
        if Path::new(&c).exists() {
            return Some(c);
        }
    }
    None
}

pub fn shell_open(target: &str) -> Result<(), String> {
    Command::new("cmd")
        .args(["/C", "start", "", target])
        .creation_flags(CREATE_NO_WINDOW)
        .spawn()
        .map(|_| ())
        .map_err(|e| e.to_string())
}

pub fn open_in_chrome(url: Option<&str>) -> (bool, String) {
    if let Some(chrome) = find_chrome() {
        let mut cmd = Command::new(&chrome);
        if let Some(u) = url {
            cmd.arg(u);
        }
        if cmd.spawn().is_ok() {
            return (
                true,
                url.map(|u| format!("Google Chrome ({u})"))
                    .unwrap_or_else(|| "Google Chrome".into()),
            );
        }
    }
    if let Some(u) = url {
        if shell_open(u).is_ok() {
            return (true, u.to_string());
        }
        return (false, format!("No pude abrir el navegador con {u}."));
    }
    if shell_open("chrome").is_ok() {
        return (true, "Google Chrome".into());
    }
    (false, "No pude abrir Google Chrome.".into())
}

fn walk_dir_shortcuts(dir: &Path, seen: &mut HashSet<String>, out: &mut Vec<AppEntry>) {
    let Ok(entries) = fs::read_dir(dir) else { return };
    for entry in entries.flatten() {
        let path = entry.path();
        if path.is_dir() {
            walk_dir_shortcuts(&path, seen, out);
        } else if let Some(fname) = path.file_name().and_then(|s| s.to_str()) {
            let low = fname.to_lowercase();
            if !(low.ends_with(".lnk") || low.ends_with(".url") || low.ends_with(".exe")) {
                continue;
            }
            if low.contains("uninstall")
                || low.contains("desinstalar")
                || low.contains("readme")
                || low.contains("help")
                || low.contains("ayuda")
            {
                continue;
            }
            let stem = path
                .file_stem()
                .and_then(|s| s.to_str())
                .unwrap_or("")
                .trim()
                .to_string();
            let nn = normalize_str(&stem);
            if !nn.is_empty() && seen.insert(nn.clone()) {
                out.push(AppEntry {
                    name: stem,
                    norm: nn,
                    kind: "file".into(),
                    target: path.to_string_lossy().to_string(),
                });
            }
        }
    }
}

fn scan_shortcuts() -> Vec<AppEntry> {
    let home = std::env::var("USERPROFILE").unwrap_or_default();
    let appdata = std::env::var("APPDATA").unwrap_or_default();
    let programdata = std::env::var("PROGRAMDATA").unwrap_or_else(|_| r"C:\ProgramData".into());

    let dirs = [
        PathBuf::from(&appdata).join(r"Microsoft\Windows\Start Menu\Programs"),
        PathBuf::from(&programdata).join(r"Microsoft\Windows\Start Menu\Programs"),
        PathBuf::from(&home).join("Desktop"),
        PathBuf::from(&home).join(r"OneDrive\Escritorio"),
        PathBuf::from(&home).join(r"OneDrive\Desktop"),
        PathBuf::from(r"C:\Users\Public\Desktop"),
    ];

    let mut seen = HashSet::new();
    let mut out = Vec::new();
    for d in dirs {
        if d.is_dir() {
            walk_dir_shortcuts(&d, &mut seen, &mut out);
        }
    }
    out
}

fn scan_start_apps_uwp() -> Vec<AppEntry> {
    let res = Command::new("powershell")
        .args([
            "-NoProfile",
            "-Command",
            "Get-StartApps | Select-Object Name, AppID | ConvertTo-Json -Compress",
        ])
        .creation_flags(CREATE_NO_WINDOW)
        .output();
    let Ok(out) = res else { return vec![] };
    if !out.status.success() {
        return vec![];
    }
    let text = String::from_utf8_lossy(&out.stdout);
    let Ok(val) = serde_json::from_str::<serde_json::Value>(text.trim()) else {
        return vec![];
    };
    let items = match val {
        serde_json::Value::Array(arr) => arr,
        obj @ serde_json::Value::Object(_) => vec![obj],
        _ => vec![],
    };
    let mut list = Vec::new();
    for item in items {
        let name = item["Name"].as_str().unwrap_or("").trim().to_string();
        let aid = item["AppID"].as_str().unwrap_or("").trim().to_string();
        let nn = normalize_str(&name);
        if !name.is_empty() && !aid.is_empty() && !nn.is_empty() {
            list.push(AppEntry {
                name,
                norm: nn,
                kind: "uwp".into(),
                target: aid,
            });
        }
    }
    list
}

fn base_system_entries() -> Vec<AppEntry> {
    let base = [
        ("Google Chrome", "chrome", "cmd", "chrome"),
        ("Spotify", "spotify", "cmd", "spotify:"),
        ("Calculadora", "calculadora", "cmd", "calc.exe"),
        ("Calculator", "calculator", "cmd", "calc.exe"),
        ("Bloc de notas", "bloc de notas", "cmd", "notepad.exe"),
        ("Notepad", "notepad", "cmd", "notepad.exe"),
        ("Explorador de archivos", "explorador", "cmd", "explorer.exe"),
        ("Paint", "paint", "cmd", "mspaint.exe"),
        ("Terminal", "terminal", "cmd", "wt.exe"),
        ("PowerShell", "powershell", "cmd", "powershell.exe"),
        ("Configuración de Windows", "configuracion de windows", "cmd", "ms-settings:"),
        ("Administrador de tareas", "administrador de tareas", "cmd", "taskmgr.exe"),
        ("VS Code", "vs code", "cmd", "code"),
        ("Discord", "discord", "cmd", "discord:"),
        ("Steam", "steam", "cmd", "steam://open/main"),
    ];
    base.into_iter()
        .map(|(n, nn, k, t)| AppEntry {
            name: n.into(),
            norm: nn.into(),
            kind: k.into(),
            target: t.into(),
        })
        .collect()
}

pub fn refresh_apps_index(force: bool) -> Vec<AppEntry> {
    if !force {
        if let Ok(guard) = APPS_CACHE.lock() {
            if let Some(ref list) = *guard {
                return list.clone();
            }
        }
    }
    let mut entries = Vec::new();
    entries.extend(scan_shortcuts());
    entries.extend(scan_start_apps_uwp());
    entries.extend(base_system_entries());

    if let Ok(mut guard) = APPS_CACHE.lock() {
        *guard = Some(entries.clone());
    }
    entries
}

pub fn find_app(query: &str) -> Option<AppEntry> {
    let mut q = normalize_str(query);
    if q.is_empty() {
        return None;
    }
    let aliases: HashMap<&str, &str> = HashMap::from([
        ("navegador", "google chrome"),
        ("chrome", "google chrome"),
        ("vscode", "visual studio code"),
        ("vs code", "visual studio code"),
        ("geforce", "geforce now"),
        ("gfn", "geforce now"),
        ("epic", "epic games launcher"),
        ("archivos", "explorador"),
        ("carpeta", "explorador"),
    ]);
    if let Some(mapped) = aliases.get(q.as_str()) {
        q = (*mapped).to_string();
    }

    let index = refresh_apps_index(false);
    if let Some(exact) = index.iter().find(|a| a.norm == q) {
        return Some(exact.clone());
    }

    let mut partials: Vec<&AppEntry> = index
        .iter()
        .filter(|a| a.norm.contains(&q) || q.contains(&a.norm))
        .collect();
    if !partials.is_empty() {
        partials.sort_by_key(|a| (if a.norm.starts_with(&q) { 0 } else { 1 }, a.norm.len()));
        return Some(partials[0].clone());
    }

    let mut best: Option<(&AppEntry, f32)> = None;
    for app in &index {
        let sc = similarity_ratio(&q, &app.norm);
        if best.map(|b| sc > b.1).unwrap_or(true) {
            best = Some((app, sc));
        }
    }
    if let Some((app, sc)) = best {
        if sc >= 0.68 {
            return Some(app.clone());
        }
    }
    None
}

pub fn open_app_or_game(requested: &str) -> (bool, String) {
    let q = requested.trim();
    if q.is_empty() {
        return (false, "No indicaste qué programa abrir.".into());
    }
    let norm = normalize_str(q);
    if matches!(norm.as_str(), "chrome" | "google chrome" | "navegador") {
        return open_in_chrome(None);
    }

    if Path::new(q).exists() {
        return match shell_open(q) {
            Ok(_) => (true, q.to_string()),
            Err(e) => (false, format!("Encontré {q} pero no pude abrirlo ({e}).")),
        };
    }

    let app = find_app(q).or_else(|| {
        refresh_apps_index(true);
        find_app(q)
    });

    let Some(app) = app else {
        return (false, format!("No encontré '{q}' instalado en tu computadora."));
    };

    match app.kind.as_str() {
        "file" => {
            if !Path::new(&app.target).exists() {
                return (false, format!("El acceso directo de '{}' ya no existe.", app.name));
            }
            match shell_open(&app.target) {
                Ok(_) => (true, app.name),
                Err(e) => (false, format!("Error abriendo '{}': {e}", app.name)),
            }
        }
        "uwp" => {
            let arg = format!("shell:AppsFolder\\{}", app.target);
            match Command::new("explorer.exe").arg(&arg).spawn() {
                Ok(_) => (true, app.name),
                Err(e) => (false, format!("Error abriendo '{}': {e}", app.name)),
            }
        }
        _ => match shell_open(&app.target) {
            Ok(_) => (true, app.name),
            Err(e) => (false, format!("Error abriendo '{}': {e}", app.name)),
        },
    }
}

pub fn installed_apps_summary(limit: usize) -> String {
    let index = refresh_apps_index(false);
    let mut seen = HashSet::new();
    let mut out = Vec::new();
    for app in index {
        if app.name.len() <= 32 && seen.insert(app.norm) {
            out.push(app.name);
            if out.len() >= limit {
                break;
            }
        }
    }
    out.join(", ")
}

pub fn play_youtube_video(query: &str) -> (bool, String) {
    let q = query.trim();
    if q.is_empty() {
        return (false, "No indicaste qué video reproducir en YouTube.".into());
    }
    // If already a direct YouTube watch URL, open directly
    if q.contains("youtube.com/watch") || q.contains("youtu.be/") {
        return open_in_chrome(Some(q));
    }

    let search_url = format!(
        "https://www.youtube.com/results?search_query={}",
        urlencoding::encode(q)
    );
    let client = match reqwest::blocking::Client::builder()
        .timeout(std::time::Duration::from_secs(10))
        .user_agent("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0.0.0 Safari/537.36")
        .build()
    {
        Ok(c) => c,
        Err(e) => return (false, format!("Error creando cliente HTTP para YouTube: {e}")),
    };

    if let Ok(resp) = client
        .get(&search_url)
        .header("Accept-Language", "es-AR,es;q=0.9,en;q=0.8")
        .send()
    {
        if let Ok(html) = resp.text() {
            if let Ok(re) = regex::Regex::new(r#""videoRenderer":\{"videoId":"([a-zA-Z0-9_-]{11})""#) {
                if let Some(cap) = re.captures(&html) {
                    let vid = &cap[1];
                    let watch_url = format!("https://www.youtube.com/watch?v={vid}");
                    let (ok, det) = open_in_chrome(Some(&watch_url));
                    return if ok {
                        (true, format!("Reproduciendo en YouTube ({watch_url})"))
                    } else {
                        (false, det)
                    };
                }
            }
        }
    }

    // Fallback: open search results if YouTube HTML failed
    let (ok, det) = open_in_chrome(Some(&search_url));
    if ok {
        (true, format!("Abrí la búsqueda en YouTube ({q})"))
    } else {
        (false, det)
    }
}
