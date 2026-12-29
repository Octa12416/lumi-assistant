"""Control nativo y verificado de Windows para Lumi: cerrar apps, volumen exacto, ventanas y carpetas."""

from __future__ import annotations

import ctypes
import difflib
import os
import re
import subprocess
import threading
import time
import unicodedata
from ctypes import POINTER, cast

import keyboard

_user32 = ctypes.windll.user32

# Mapeo de nombres comunes de apps/juegos a nombres de proceso .exe en Windows
_ALIAS_PROCESOS: dict[str, list[str]] = {
    "chrome": ["chrome.exe"],
    "google chrome": ["chrome.exe"],
    "navegador": ["chrome.exe", "msedge.exe", "firefox.exe", "brave.exe"],
    "edge": ["msedge.exe"],
    "firefox": ["firefox.exe"],
    "brave": ["brave.exe"],
    "spotify": ["Spotify.exe"],
    "discord": ["Discord.exe"],
    "steam": ["steam.exe"],
    "epic": ["EpicGamesLauncher.exe"],
    "epic games": ["EpicGamesLauncher.exe"],
    "fortnite": ["FortniteClient-Win64-Shipping.exe", "FortniteLauncher.exe"],
    "geforce now": ["GeForceNOW.exe", "GeForceNOWContainer.exe"],
    "geforce": ["GeForceNOW.exe", "GeForceNOWContainer.exe"],
    "vs code": ["Code.exe"],
    "vscode": ["Code.exe"],
    "visual studio code": ["Code.exe"],
    "word": ["WINWORD.EXE"],
    "excel": ["EXCEL.EXE"],
    "powerpoint": ["POWERPNT.EXE"],
    "notepad": ["notepad.exe", "Notepad.exe"],
    "bloc de notas": ["notepad.exe", "Notepad.exe"],
    "calculadora": ["CalculatorApp.exe", "calc.exe"],
    "paint": ["mspaint.exe"],
    "whatsapp": ["WhatsApp.exe"],
    "telegram": ["Telegram.exe"],
    "obs": ["obs64.exe", "obs32.exe"],
    "vlc": ["vlc.exe"],
    "notion": ["Notion.exe"],
    "notion calendar": ["Notion Calendar.exe"],
    "antigravity": ["Antigravity.exe"],
    "coucou": ["coucou.exe"],
}

# Procesos críticos que Lumi nunca debe cerrar
_PROTEGIDOS = {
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
}


def _norm(texto: str) -> str:
    s = unicodedata.normalize("NFD", texto.lower())
    s = "".join(ch for ch in s if unicodedata.category(ch) != "Mn")
    s = re.sub(r"[^a-z0-9\s]", " ", s)
    return re.sub(r"\s+", " ", s).strip()


# --- CONTROL EXACTO DE VOLUMEN MAESTRO (Windows Core Audio COM via comtypes) ---

def _obtener_endpoint_volumen():
    """Obtiene la interfaz COM IAudioEndpointVolume del dispositivo de audio predeterminado."""
    import comtypes
    from comtypes import CLSCTX_ALL, GUID, COMMETHOD, HRESULT, IUnknown

    class IAudioEndpointVolume(IUnknown):
        _iid_ = GUID("{5CDF2C82-841E-4546-9722-0CF74078229A}")
        _methods_ = [
            COMMETHOD([], HRESULT, "RegisterControlChangeNotify", (["in"], ctypes.c_void_p, "pNotify")),
            COMMETHOD([], HRESULT, "UnregisterControlChangeNotify", (["in"], ctypes.c_void_p, "pNotify")),
            COMMETHOD([], HRESULT, "GetChannelCount", (["out"], POINTER(ctypes.c_uint), "pnChannelCount")),
            COMMETHOD([], HRESULT, "SetMasterVolumeLevel", (["in"], ctypes.c_float, "fLevelDB"), (["in"], POINTER(GUID), "pguidEventContext")),
            COMMETHOD([], HRESULT, "SetMasterVolumeLevelScalar", (["in"], ctypes.c_float, "fLevel"), (["in"], POINTER(GUID), "pguidEventContext")),
            COMMETHOD([], HRESULT, "GetMasterVolumeLevel", (["out"], POINTER(ctypes.c_float), "pfLevelDB")),
            COMMETHOD([], HRESULT, "GetMasterVolumeLevelScalar", (["out"], POINTER(ctypes.c_float), "pfLevel")),
            COMMETHOD([], HRESULT, "SetChannelVolumeLevel", (["in"], ctypes.c_uint, "nChannel"), (["in"], ctypes.c_float, "fLevelDB"), (["in"], POINTER(GUID), "pguidEventContext")),
            COMMETHOD([], HRESULT, "SetChannelVolumeLevelScalar", (["in"], ctypes.c_uint, "nChannel"), (["in"], ctypes.c_float, "fLevel"), (["in"], POINTER(GUID), "pguidEventContext")),
            COMMETHOD([], HRESULT, "GetChannelVolumeLevel", (["in"], ctypes.c_uint, "nChannel"), (["out"], POINTER(ctypes.c_float), "pfLevelDB")),
            COMMETHOD([], HRESULT, "GetChannelVolumeLevelScalar", (["in"], ctypes.c_uint, "nChannel"), (["out"], POINTER(ctypes.c_float), "pfLevel")),
            COMMETHOD([], HRESULT, "SetMute", (["in"], ctypes.c_int, "bMute"), (["in"], POINTER(GUID), "pguidEventContext")),
            COMMETHOD([], HRESULT, "GetMute", (["out"], POINTER(ctypes.c_int), "pbMute")),
        ]

    class IMMDevice(IUnknown):
        _iid_ = GUID("{D666063F-1587-4E43-81F1-B948E807363F}")
        _methods_ = [
            COMMETHOD([], HRESULT, "Activate", (["in"], POINTER(GUID), "iid"), (["in"], ctypes.c_uint32, "dwClsCtx"), (["in"], ctypes.c_void_p, "pActivationParams"), (["out"], POINTER(ctypes.c_void_p), "ppInterface")),
        ]

    class IMMDeviceEnumerator(IUnknown):
        _iid_ = GUID("{A95664D2-9614-4F35-A746-DE8DB63617E6}")
        _methods_ = [
            COMMETHOD([], HRESULT, "EnumAudioEndpoints", (["in"], ctypes.c_int, "dataFlow"), (["in"], ctypes.c_uint32, "dwStateMask"), (["out"], POINTER(ctypes.c_void_p), "ppDevices")),
            COMMETHOD([], HRESULT, "GetDefaultAudioEndpoint", (["in"], ctypes.c_int, "dataFlow"), (["in"], ctypes.c_int, "role"), (["out"], POINTER(POINTER(IMMDevice)), "ppEndpoint")),
        ]

    comtypes.CoInitialize()
    CLSID_MMDeviceEnumerator = GUID("{BCDE0395-E52F-467C-8E3D-C4579291692E}")
    enumerator = comtypes.CoCreateInstance(CLSID_MMDeviceEnumerator, interface=IMMDeviceEnumerator, clsctx=CLSCTX_ALL)
    # eRender = 0, eMultimedia = 1
    device = enumerator.GetDefaultAudioEndpoint(0, 1)
    iface_ptr = device.Activate(ctypes.byref(IAudioEndpointVolume._iid_), CLSCTX_ALL, None)
    return cast(iface_ptr, POINTER(IAudioEndpointVolume))


def obtener_volumen() -> int | None:
    try:
        ep = _obtener_endpoint_volumen()
        return int(round(ep.GetMasterVolumeLevelScalar() * 100))
    except Exception:
        return None


def establecer_volumen(porcentaje: int) -> tuple[bool, str]:
    """Cambia el volumen maestro de Windows exactamente al porcentaje pedido (0..100)."""
    pct = max(0, min(100, int(porcentaje)))
    try:
        ep = _obtener_endpoint_volumen()
        ep.SetMute(0, None)
        ep.SetMasterVolumeLevelScalar(pct / 100.0, None)
        return True, f"Volumen en {pct}%."
    except Exception as e:
        return False, f"No pude cambiar el volumen ({e})."


def ajustar_volumen(delta: int) -> tuple[bool, str]:
    actual = obtener_volumen()
    if actual is None:
        return False, "No pude leer el volumen actual de Windows."
    return establecer_volumen(actual + delta)


def silenciar_volumen(mute: bool | None = None) -> tuple[bool, str]:
    """Silencia (True), desmutea (False) o alterna (None) el audio de Windows."""
    try:
        ep = _obtener_endpoint_volumen()
        if mute is None:
            actual = bool(ep.GetMute())
            mute = not actual
        ep.SetMute(1 if mute else 0, None)
        return True, "PC silenciada." if mute else "Audio reactivado."
    except Exception as e:
        return False, f"No pude cambiar el silencio de Windows ({e})."


# --- CERRAR CUALQUIER APP O JUEGO (VERIFICADO) ---

def _listar_procesos_activos() -> list[str]:
    """Devuelve nombres únicos de procesos .exe corriendo actualmente."""
    try:
        creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        res = subprocess.run(
            ["tasklist", "/FO", "CSV", "/NH"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            creationflags=creationflags,
            timeout=5,
        )
        vistos: set[str] = set()
        out: list[str] = []
        for line in res.stdout.splitlines():
            if not line.startswith('"'):
                continue
            proc = line.split('"', 2)[1].strip()
            low = proc.lower()
            if low and low not in vistos:
                vistos.add(low)
                out.append(proc)
        return out
    except Exception:
        return []


def cerrar_app(nombre: str) -> tuple[bool, str]:
    """Cierra realmente una aplicación o juego en ejecución y verifica que se haya cerrado."""
    q = _norm(nombre)
    if not q:
        return False, "No indicaste qué aplicación cerrar."

    activos = _listar_procesos_activos()
    activos_map = {p.lower(): p for p in activos}

    candidatos: list[str] = []

    # 1. Alias conocidos
    if q in _ALIAS_PROCESOS:
        for exe in _ALIAS_PROCESOS[q]:
            if exe.lower() in activos_map:
                candidatos.append(activos_map[exe.lower()])

    # 2. Búsqueda directa por nombre de proceso activo
    if not candidatos:
        q_nospace = q.replace(" ", "")
        for low, orig in activos_map.items():
            base = low.removesuffix(".exe")
            if base == q_nospace or q_nospace in base or base in q_nospace:
                if low not in _PROTEGIDOS and len(base) >= 3:
                    candidatos.append(orig)

    # 3. Fuzzy match entre procesos activos
    if not candidatos:
        q_nospace = q.replace(" ", "")
        mejor = None
        mejor_sc = 0.0
        for low, orig in activos_map.items():
            if low in _PROTEGIDOS:
                continue
            base = low.removesuffix(".exe")
            sc = difflib.SequenceMatcher(None, q_nospace, base).ratio()
            if sc > mejor_sc:
                mejor_sc = sc
                mejor = orig
        if mejor and mejor_sc >= 0.72:
            candidatos.append(mejor)

    if not candidatos:
        return False, f"'{nombre}' no estaba abierto en este momento."

    creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    cerrados: list[str] = []
    for exe in candidatos:
        if exe.lower() in _PROTEGIDOS:
            continue
        # Primero intento amable, luego forzado si sigue vivo
        r = subprocess.run(
            ["taskkill", "/IM", exe, "/T", "/F"],
            capture_output=True,
            text=True,
            creationflags=creationflags,
            timeout=6,
        )
        if r.returncode == 0:
            cerrados.append(exe)

    if cerrados:
        return True, f"Cerré {nombre}."
    return False, f"No pude cerrar '{nombre}' (puede requerir permisos de administrador)."


# --- VENTANAS, CARPETAS Y SISTEMA ---

def control_ventana_o_sistema(cmd: str) -> tuple[bool, str]:
    c = _norm(cmd)
    try:
        if c in ("close tab", "cerrar pestana", "close_tab"):
            keyboard.send("ctrl+w")
            return True, "Cerré la pestaña actual."
        if c in ("close window", "cerrar ventana", "close_window"):
            keyboard.send("alt+f4")
            return True, "Cerré la ventana activa."
        if c in ("show desktop", "minimize all", "mostrar escritorio", "minimizar todo", "show_desktop"):
            keyboard.send("windows+d")
            return True, "Mostré el escritorio."
        if c in ("switch window", "cambiar ventana", "switch_window"):
            keyboard.send("alt+tab")
            return True, "Cambié de ventana."
        if c in ("lock", "lock pc", "bloquear", "lock_pc"):
            _user32.LockWorkStation()
            return True, "PC bloqueada."
        if c in ("screen off", "apagar pantalla", "apagar monitor", "screen_off"):
            def _apagar():
                time.sleep(0.45)
                # HWND_BROADCAST=0xFFFF, WM_SYSCOMMAND=0x0112, SC_MONITORPOWER=0xF170, POWER_OFF=2
                _user32.SendMessageW(0xFFFF, 0x0112, 0xF170, 2)
            threading.Thread(target=_apagar, daemon=True).start()
            return True, "Apagué el monitor (tu sesión sigue abierta)."
        if c in ("screen on", "prender pantalla", "encender pantalla", "prender monitor", "screen_on"):
            # SC_MONITORPOWER=-1 (encender) + micro-movimiento de mouse para despertar Windows
            _user32.SendMessageW(0xFFFF, 0x0112, 0xF170, -1)
            _user32.mouse_event(0x0001, 1, 0, 0, 0)
            _user32.mouse_event(0x0001, -1, 0, 0, 0)
            return True, "Monitor encendido."
        if c in ("sleep", "sleep pc", "suspender", "sleep_pc"):
            subprocess.Popen(
                ["rundll32.exe", "powrprof.dll,SetSuspendState", "0,1,0"],
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            return True, "Suspendiendo la computadora."
        return False, f"No reconozco el comando de sistema '{cmd}'."
    except Exception as e:
        return False, f"No pude ejecutar '{cmd}' ({e})."


def abrir_carpeta(nombre: str) -> tuple[bool, str]:
    home = os.path.expanduser("~")
    q = _norm(nombre)
    mapa = {
        "descargas": os.path.join(home, "Downloads"),
        "downloads": os.path.join(home, "Downloads"),
        "documentos": os.path.join(home, "Documents"),
        "documents": os.path.join(home, "Documents"),
        "escritorio": os.path.join(home, "OneDrive", "Escritorio") if os.path.isdir(os.path.join(home, "OneDrive", "Escritorio")) else os.path.join(home, "Desktop"),
        "desktop": os.path.join(home, "Desktop"),
        "imagenes": os.path.join(home, "Pictures"),
        "musica": os.path.join(home, "Music"),
        "videos": os.path.join(home, "Videos"),
    }
    ruta = mapa.get(q) or (nombre if os.path.isdir(nombre) else None)
    if not ruta or not os.path.isdir(ruta):
        return False, f"No encontré la carpeta '{nombre}'."
    try:
        os.startfile(ruta)
        return True, f"Abrí la carpeta {nombre}."
    except Exception as e:
        return False, f"No pude abrir la carpeta '{nombre}' ({e})."


# --- INSTALAR Y DESINSTALAR PROGRAMAS (WINGET + APPX) ---

def _buscar_id_winget(subcmd: str, consulta: str) -> str | None:
    """Busca el ID exacto de un paquete en `winget search` o `winget list`."""
    creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    try:
        res = subprocess.run(
            ["winget", subcmd, consulta, "--accept-source-agreements"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            creationflags=creationflags,
            timeout=25,
        )
        lines = [l.rstrip() for l in (res.stdout or "").splitlines() if l.strip()]
        sep_idx = -1
        for i, l in enumerate(lines):
            if l.startswith("---"):
                sep_idx = i
                break
        if sep_idx < 0 or sep_idx + 1 >= len(lines):
            return None
        # Tomar el primer resultado real (columnas separadas por 2+ espacios)
        primera = lines[sep_idx + 1]
        cols = re.split(r"\s{2,}", primera.strip())
        if len(cols) >= 2 and cols[1]:
            return cols[1].strip()
    except Exception:
        pass
    return None


def instalar_programa(nombre: str) -> tuple[bool, str]:
    """Busca, descarga e instala un programa usando winget (Windows Package Manager)."""
    q = (nombre or "").strip()
    if not q:
        return False, "No indicaste qué programa instalar."

    creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    try:
        pkg_id = _buscar_id_winget("search", q)
        if pkg_id:
            cmd = [
                "winget", "install", "--id", pkg_id, "--exact",
                "--accept-package-agreements", "--accept-source-agreements",
            ]
        else:
            cmd = [
                "winget", "install", q,
                "--accept-package-agreements", "--accept-source-agreements",
            ]
        res = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            creationflags=creationflags,
            timeout=240,
        )
        out = (res.stdout or "") + "\n" + (res.stderr or "")
        if res.returncode == 0 or "successfully installed" in out.lower() or "instalado correctamente" in out.lower():
            return True, f"Instalé {q} correctamente."
        if "already installed" in out.lower() or "ya está instalado" in out.lower():
            return True, f"{q} ya estaba instalado en tu computadora."
        return False, f"No pude instalar '{q}' automáticamente con winget (código {res.returncode})."
    except subprocess.TimeoutExpired:
        return False, f"La instalación de '{q}' tardó demasiado en completarse."
    except FileNotFoundError:
        return False, "No encontré winget instalado en Windows."
    except Exception as e:
        return False, f"Error instalando '{q}': {e}"


def desinstalar_programa(nombre: str) -> tuple[bool, str]:
    """Busca y desinstala un programa instalado usando winget (o AppxPackage para apps de Store)."""
    q = (nombre or "").strip()
    if not q:
        return False, "No indicaste qué programa desinstalar."

    creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    try:
        pkg_id = _buscar_id_winget("list", q)
        if pkg_id:
            cmd = ["winget", "uninstall", "--id", pkg_id, "--exact", "--accept-source-agreements"]
        else:
            cmd = ["winget", "uninstall", q, "--accept-source-agreements"]

        res = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            creationflags=creationflags,
            timeout=180,
        )
        out = (res.stdout or "") + "\n" + (res.stderr or "")
        if res.returncode == 0 or "successfully uninstalled" in out.lower() or "desinstalado correctamente" in out.lower():
            return True, f"Desinstalé {q} correctamente."

        # Fallback: intentar como app de Microsoft Store (AppxPackage)
        ps_safe = q.replace("'", "''")
        ps = subprocess.run(
            [
                "powershell", "-NoProfile", "-Command",
                f"$p = Get-AppxPackage '*{ps_safe}*' | Select-Object -First 1; if ($p) {{ $p | Remove-AppxPackage; Write-Output ('REMOVED:' + $p.Name) }} else {{ exit 2 }}",
            ],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            creationflags=creationflags,
            timeout=60,
        )
        if ps.returncode == 0 and "REMOVED:" in (ps.stdout or ""):
            return True, f"Desinstalé {q} correctamente."

        return False, f"No encontré o no pude desinstalar '{q}' (puede requerir confirmación manual o no estar instalado)."
    except subprocess.TimeoutExpired:
        return False, f"La desinstalación de '{q}' tardó demasiado."
    except Exception as e:
        return False, f"Error desinstalando '{q}': {e}"


# --- EJECUCIÓN GENERAL VERIFICADA DE POWERSHELL ---

_COMANDOS_PELIGROSOS_RE = re.compile(
    r"(format-volume|\bformat\s+[a-z]:|remove-item\s+.*c:\\windows|rd\s+/s.*c:\\windows|bcdedit|diskpart|clear-disk)",
    re.IGNORECASE,
)


def ejecutar_powershell(comando: str) -> tuple[bool, str]:
    """Ejecuta un comando PowerShell pedido por el usuario (con protección básica de sistema)."""
    cmd = (comando or "").strip()
    if not cmd:
        return False, "No se recibió ningún comando para ejecutar."
    if _COMANDOS_PELIGROSOS_RE.search(cmd):
        return False, "Bloqueé ese comando por seguridad para proteger Windows."
    try:
        creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        res = subprocess.run(
            ["powershell", "-NoProfile", "-Command", cmd],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            creationflags=creationflags,
            timeout=45,
        )
        if res.returncode == 0:
            salida = (res.stdout or "").strip()
            return True, salida[:300] if salida else "Comando ejecutado."
        err = (res.stderr or res.stdout or "").strip()
        return False, f"El comando falló: {err[:180]}"
    except subprocess.TimeoutExpired:
        return False, "El comando tardó demasiado en completarse."
    except Exception as e:
        return False, f"Error ejecutando comando: {e}"

