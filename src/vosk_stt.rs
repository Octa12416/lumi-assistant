// Local, offline, zero-quota Spanish Speech-to-Text via dynamic libvosk.dll (stt_data/)
use crate::settings::base_dir;
use once_cell::sync::Lazy;
use std::ffi::{c_char, c_float, c_int, c_void, CStr, CString};
use std::os::windows::ffi::OsStrExt;
use std::sync::Mutex;

#[link(name = "kernel32")]
extern "system" {
    fn SetDllDirectoryW(lpPathName: *const u16) -> i32;
    fn LoadLibraryW(lpLibFileName: *const u16) -> *mut c_void;
    fn GetProcAddress(hModule: *mut c_void, lpProcName: *const c_char) -> *mut c_void;
}

type FnSetLogLevel = unsafe extern "C" fn(c_int);
type FnModelNew = unsafe extern "C" fn(*const c_char) -> *mut c_void;
type FnRecNew = unsafe extern "C" fn(*mut c_void, c_float) -> *mut c_void;
type FnRecAccept = unsafe extern "C" fn(*mut c_void, *const c_char, c_int) -> c_int;
type FnRecFinal = unsafe extern "C" fn(*mut c_void) -> *const c_char;
type FnRecFree = unsafe extern "C" fn(*mut c_void);

struct VoskEngine {
    model: *mut c_void,
    rec_new: FnRecNew,
    rec_accept: FnRecAccept,
    rec_final: FnRecFinal,
    rec_free: FnRecFree,
}

// SAFETY: Access to VoskEngine is serialized via Mutex<Option<VoskEngine>>.
unsafe impl Send for VoskEngine {}

static VOSK: Lazy<Mutex<Option<VoskEngine>>> = Lazy::new(|| Mutex::new(load_vosk_engine()));

fn to_wide_null(s: &std::ffi::OsStr) -> Vec<u16> {
    s.encode_wide().chain(std::iter::once(0)).collect()
}

fn load_vosk_engine() -> Option<VoskEngine> {
    let stt_dir = base_dir().join("stt_data");
    let dll_path = stt_dir.join("libvosk.dll");
    let model_path = stt_dir.join("model");
    if !dll_path.exists() || !model_path.is_dir() {
        return None;
    }

    unsafe {
        let dir_w = to_wide_null(stt_dir.as_os_str());
        SetDllDirectoryW(dir_w.as_ptr());

        let dll_w = to_wide_null(dll_path.as_os_str());
        let hmod = LoadLibraryW(dll_w.as_ptr());
        if hmod.is_null() {
            return None;
        }

        let get_sym = |name: &[u8]| -> Option<*mut c_void> {
            let p = GetProcAddress(hmod, name.as_ptr() as *const c_char);
            if p.is_null() { None } else { Some(p) }
        };

        if let Some(p) = get_sym(b"vosk_set_log_level\0") {
            let set_log: FnSetLogLevel = std::mem::transmute(p);
            set_log(-1);
        }

        let model_new: FnModelNew = std::mem::transmute(get_sym(b"vosk_model_new\0")?);
        let rec_new: FnRecNew = std::mem::transmute(get_sym(b"vosk_recognizer_new\0")?);
        let rec_accept: FnRecAccept = std::mem::transmute(get_sym(b"vosk_recognizer_accept_waveform\0")?);
        let rec_final: FnRecFinal = std::mem::transmute(get_sym(b"vosk_recognizer_final_result\0")?);
        let rec_free: FnRecFree = std::mem::transmute(get_sym(b"vosk_recognizer_free\0")?);

        let c_model_path = CString::new(model_path.to_string_lossy().as_bytes()).ok()?;
        let model = model_new(c_model_path.as_ptr());
        if model.is_null() {
            return None;
        }

        Some(VoskEngine {
            model,
            rec_new,
            rec_accept,
            rec_final,
            rec_free,
        })
    }
}

pub fn is_available() -> bool {
    VOSK.lock().map(|g| g.is_some()).unwrap_or(false)
}

pub fn transcribe_pcm_16k(pcm_bytes: &[u8]) -> Option<String> {
    if pcm_bytes.len() < 800 {
        return None;
    }
    let guard = VOSK.lock().ok()?;
    let eng = guard.as_ref()?;
    unsafe {
        let rec = (eng.rec_new)(eng.model, 16000.0);
        if rec.is_null() {
            return None;
        }
        let _ = (eng.rec_accept)(rec, pcm_bytes.as_ptr() as *const c_char, pcm_bytes.len() as c_int);
        let res_ptr = (eng.rec_final)(rec);
        let out = if !res_ptr.is_null() {
            CStr::from_ptr(res_ptr).to_str().ok().and_then(|json_str| {
                serde_json::from_str::<serde_json::Value>(json_str)
                    .ok()
                    .and_then(|v| v["text"].as_str().map(|s| s.trim().to_string()))
            })
        } else {
            None
        };
        (eng.rec_free)(rec);
        out
    }
}
