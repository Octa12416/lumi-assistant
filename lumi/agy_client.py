"""Cerebro IA independiente de Lumi (Gemini, Groq, OpenAI, Ollama local y Antigravity opcional)."""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import datetime, timedelta
from urllib.parse import urlparse

from lumi.app_launcher import resumen_apps_instaladas
from lumi.pc_control import obtener_volumen
from lumi.settings import COLORES_LUMI, TRAJES_LUMI, VOCES_DISPONIBLES, LumiSettings
from lumi.spotify_tracker import obtener_cancion_spotify

_MD_LINK_RE = re.compile(r"\[([^\]]+)\]\((https?://[^)\s]+)\)")
_RAW_URL_RE = re.compile(r"(https?://[^\s<>()\"'\]]+|www\.[^\s<>()\"'\]]+)", re.IGNORECASE)

_cal_cache_texto: str = ""
_cal_cache_ts: float = 0.0
_CAL_TTL_S = 300.0

_memoria_turnos: list[tuple[str, str]] = []


@dataclass
class EnlaceDetectado:
    etiqueta: str
    url: str


def extraer_enlaces(texto: str) -> list[EnlaceDetectado]:
    enlaces: list[EnlaceDetectado] = []
    vistos: set[str] = set()

    for etiqueta, url in _MD_LINK_RE.findall(texto):
        url_limpia = url.rstrip(".,;:!?")
        if url_limpia not in vistos:
            vistos.add(url_limpia)
            enlaces.append(EnlaceDetectado(etiqueta=etiqueta.strip(), url=url_limpia))

    for match in _RAW_URL_RE.findall(texto):
        url_limpia = match.rstrip(".,;:!?)]}")
        url_completa = url_limpia if url_limpia.lower().startswith("http") else f"https://{url_limpia}"
        if url_completa not in vistos:
            vistos.add(url_completa)
            parsed = urlparse(url_completa)
            host = parsed.netloc.replace("www.", "") or url_limpia
            path = parsed.path.strip("/")
            etiqueta = f"{host}/{path[:24]}..." if len(path) > 24 else (f"{host}/{path}" if path else host)
            enlaces.append(EnlaceDetectado(etiqueta=etiqueta, url=url_completa))

    return enlaces


def _limpiar_nombre_cal(cal: dict) -> str:
    nombre = (cal.get("summaryOverride") or cal.get("summary") or "").strip()
    if nombre.startswith("http"):
        return "Externo"
    return nombre or "Calendario"


def refrescar_contexto_calendarios(forzar: bool = False) -> str:
    """Lee eventos de los próximos 7 días de todos los calendarios de Google si gcalendar está disponible."""
    global _cal_cache_texto, _cal_cache_ts
    ahora = time.time()
    if not forzar and _cal_cache_texto and (ahora - _cal_cache_ts) < _CAL_TTL_S:
        return _cal_cache_texto

    home = os.path.expanduser("~")
    gcal_cmd = shutil.which("gcalendar") or os.path.join(
        home, ".gemini", "config", "plugins", "gcalendar", "skills", "gcalendar", "scripts", "gcalendar.cmd"
    )
    if not gcal_cmd or not os.path.exists(gcal_cmd):
        return _cal_cache_texto

    env = os.environ.copy()
    env["ANTIGRAVITY_APP_DATA_DIR"] = os.path.join(home, ".gemini", "antigravity")
    creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)

    try:
        res_cals = subprocess.run(
            [gcal_cmd, "readonly", "calendars", "--json"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            env=env,
            creationflags=creationflags,
            timeout=10,
        )
        calendarios: list[tuple[str, str]] = []
        if res_cals.returncode == 0 and res_cals.stdout.strip():
            ya_feriados = False
            for c in json.loads(res_cals.stdout):
                cid = c.get("id")
                if not cid or not c.get("selected", True):
                    continue
                if "#holiday@" in cid:
                    if ya_feriados:
                        continue
                    ya_feriados = True
                calendarios.append((cid, _limpiar_nombre_cal(c)))
        if not calendarios:
            calendarios = [("primary", "Principal")]

        start_iso = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0).astimezone().isoformat()
        end_iso = (datetime.now() + timedelta(days=7)).replace(hour=23, minute=59, second=0, microsecond=0).astimezone().isoformat()

        def _fetch(cal_pair: tuple[str, str]) -> list[tuple[str, str, str, str]]:
            cid, cnom = cal_pair
            try:
                r = subprocess.run(
                    [gcal_cmd, "readonly", "events", "--cal", cid, "--start", start_iso, "--end", end_iso, "--max", "12", "--json"],
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    env=env,
                    creationflags=creationflags,
                    timeout=10,
                )
                if r.returncode != 0 or not r.stdout.strip() or r.stdout.strip() == "null":
                    return []
                out = []
                for ev in json.loads(r.stdout):
                    st = ev.get("start") or {}
                    cuando = st.get("dateTime") or st.get("date") or ""
                    out.append((cuando, cnom, ev.get("summary") or "", ev.get("htmlLink") or ""))
                return out
            except Exception:
                return []

        eventos: list[tuple[str, str, str, str]] = []
        with ThreadPoolExecutor(max_workers=min(8, len(calendarios))) as pool:
            for batch in pool.map(_fetch, calendarios):
                eventos.extend(batch)

        eventos.sort(key=lambda x: x[0])
        vistos: set[tuple[str, str]] = set()
        lineas: list[str] = []
        for cuando, cnom, titulo, link in eventos:
            key = (titulo.lower(), cuando[:16])
            if key in vistos:
                continue
            vistos.add(key)
            lineas.append(f"- {cuando[:16]} | [{cnom}] {titulo} | {link}")

        _cal_cache_texto = "\n".join(lineas[:40]) if lineas else "(Sin eventos en los próximos 7 días)"
        _cal_cache_ts = time.time()
    except Exception as e:
        print(f"[Calendar cache]: {e}")
    return _cal_cache_texto


def registrar_turno_memoria(prompt: str, respuesta: str) -> None:
    _memoria_turnos.append((prompt, respuesta))
    if len(_memoria_turnos) > 6:
        del _memoria_turnos[:-6]


def _construir_system_prompt(settings: LumiSettings) -> str:
    ahora_str = datetime.now().strftime("%Y-%m-%d %H:%M (%A)")
    cal_txt = refrescar_contexto_calendarios(forzar=False) or "(Sin calendario conectado)"
    cancion = obtener_cancion_spotify()
    spotify_str = cancion.texto_completo if cancion else "Nada reproduciéndose"
    vol = obtener_volumen()
    vol_str = f"{vol}%" if vol is not None else "desconocido"
    apps_txt = resumen_apps_instaladas(limite=50)

    colores_ok = ", ".join(c[0] for c in COLORES_LUMI)
    trajes_ok = ", ".join(t[0] for t in TRAJES_LUMI)
    voces_ok = ", ".join(f"{cod} ({nom.split('·')[0].strip()})" for cod, nom in VOCES_DISPONIBLES)

    return f"""Sos Lumi, un compañero virtual inteligente, cercano y natural que vive en el escritorio Windows del usuario.
Fecha y hora actual: {ahora_str}
Estado actual de Lumi: color={settings.lumi_color}, traje={settings.lumi_traje}, modo_pill={settings.modo_pill}, wake_word_activo={settings.wake_word_activo}, hover_para_abrir={settings.hover_para_abrir}, leer_respuestas={settings.leer_respuestas}, proveedor_voz={settings.proveedor_voz}, voz_neural={settings.voz_neural}, velocidad_voz={settings.velocidad_voz}
Volumen actual de Windows: {vol_str} | Spotify ahora: {spotify_str}
Algunas apps y juegos instalados en esta PC: {apps_txt}

Eventos reales de TODOS los calendarios de Google del usuario (próximos 7 días):
{cal_txt}

REGLAS IMPORTANTES:
- Respondé en español rioplatense natural (voseo), cálido y conciso (1 a 3 frases), entendiendo sinónimos, contexto y lunfardo.
- Si te preguntan algo puntual del calendario (ej. "qué morfo hoy", "qué tengo de trabajo"), respondé SOLO eso puntual, no todo el día. Si piden todo el día/agenda, ahí sí listá todo.
- SÍ tenés permiso total para abrir, cerrar, INSTALAR y DESINSTALAR cualquier programa o juego, cerrar pestañas/ventanas, controlar el volumen de Windows, abrir carpetas, ejecutar tareas de Windows con PowerShell y controlar Spotify cuando el usuario te lo pida. NUNCA digas "no puedo desinstalar", "no puedo instalar" ni "no puedo cerrar aplicaciones".
- Solo ejecutá acciones que el usuario te haya pedido (nunca hagas cosas destructivas por tu cuenta).
- NUNCA digas que hiciste una acción sin emitir la etiqueta [[ACTION:...]] correspondiente al final de tu respuesta.
- Nunca devuelvas URLs de 127.0.0.1 o localhost.

ACCIONES REALES QUE PODÉS EMITIR AL FINAL DE TU RESPUESTA:
- Abrir Google Chrome: [[ACTION:{{"type":"open_chrome"}}]]
- Abrir una web o búsqueda en Chrome: [[ACTION:{{"type":"open_url","url":"https://..."}}]]
- Abrir CUALQUIER programa o juego en Windows: [[ACTION:{{"type":"open_app","app":"Nombre del programa o juego"}}]]
- Cerrar CUALQUIER programa o juego abierto: [[ACTION:{{"type":"close_app","app":"Nombre del programa o juego"}}]]
- Instalar CUALQUIER programa en Windows (vía winget): [[ACTION:{{"type":"install_app","app":"Nombre del programa"}}]]
- Desinstalar CUALQUIER programa instalado en Windows: [[ACTION:{{"type":"uninstall_app","app":"Nombre del programa"}}]]
- Ejecutar una acción general de Windows con PowerShell (crear/mover/borrar archivos o carpetas, vaciar papelera, etc.): [[ACTION:{{"type":"run_powershell","command":"..."}}]]
- Poner el volumen de Windows en un porcentaje exacto (0..100): [[ACTION:{{"type":"volume_set","level":50}}]]
- Subir o bajar el volumen (ej. +15 o -15): [[ACTION:{{"type":"volume_change","delta":15}}]]
- Silenciar / desmutear Windows (true, false o null para alternar): [[ACTION:{{"type":"volume_mute","mute":true}}]]
- Control de ventanas/sistema (close_tab, close_window, show_desktop, switch_window, lock_pc, screen_off, screen_on, sleep_pc): [[ACTION:{{"type":"system_cmd","cmd":"close_tab"}}]]
- Abrir carpeta (descargas, documentos, escritorio, imagenes, musica, videos): [[ACTION:{{"type":"open_folder","folder":"descargas"}}]]
- Buscar música en Spotify: [[ACTION:{{"type":"spotify_search","query":"..."}}]]
- Controlar Spotify (play_pause, next, prev): [[ACTION:{{"type":"spotify_control","cmd":"play_pause"}}]]
- Enviar un mensaje/link/resumen al WhatsApp del usuario: [[ACTION:{{"type":"send_whatsapp","text":"..."}}]]
- Abrir la ventana de Configuración de Lumi: [[ACTION:{{"type":"open_config"}}]]
- Cambiar ajustes de Lumi: [[ACTION:{{"type":"set_config","changes":{{...}}}}]]
  Campos válidos: wake_word_activo (bool), hover_para_abrir (bool), leer_respuestas (bool), iniciar_con_windows (bool), modo_pill (lumi_y_hora|solo_lumi|solo_hora), lumi_color ({colores_ok}), lumi_traje ({trajes_ok}), proveedor_voz (edge|elevenlabs), voz_neural ({voces_ok}), velocidad_voz (-20..30)."""


def _llamar_gemini(prompt: str, system_prompt: str, api_key: str, model: str) -> str:
    modelo = model or "gemini-3.5-flash-lite"
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{modelo}:generateContent?key={api_key}"

    contents = []
    for u, a in _memoria_turnos[-5:]:
        contents.append({"role": "user", "parts": [{"text": u}]})
        contents.append({"role": "model", "parts": [{"text": a}]})
    contents.append({"role": "user", "parts": [{"text": prompt}]})

    payload = {
        "system_instruction": {"parts": [{"text": system_prompt}]},
        "contents": contents,
        "generationConfig": {"temperature": 0.65, "maxOutputTokens": 500},
    }
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=22) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    cands = data.get("candidates") or []
    if cands:
        parts = (cands[0].get("content") or {}).get("parts") or []
        return "".join(p.get("text", "") for p in parts).strip()
    return "No recibí respuesta de Gemini."


def _llamar_openai_compatible(
    prompt: str, system_prompt: str, api_key: str, model: str, endpoint: str
) -> str:
    messages = [{"role": "system", "content": system_prompt}]
    for u, a in _memoria_turnos[-5:]:
        messages.append({"role": "user", "content": u})
        messages.append({"role": "assistant", "content": a})
    messages.append({"role": "user", "content": prompt})

    payload = {"model": model, "messages": messages, "temperature": 0.65, "max_tokens": 500}
    headers = {"Content-Type": "application/json"}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"

    req = urllib.request.Request(
        endpoint,
        data=json.dumps(payload).encode("utf-8"),
        headers=headers,
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=22) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    choices = data.get("choices") or []
    if choices:
        return str((choices[0].get("message") or {}).get("content") or "").strip()
    return "No recibí respuesta del modelo."


def _construir_system_prompt_rapido(settings: LumiSettings) -> str:
    """Prompt compacto optimizado para máxima velocidad en Ollama local (CPU)."""
    ahora_str = datetime.now().strftime("%Y-%m-%d %H:%M")
    cal_lines = (refrescar_contexto_calendarios(forzar=False) or "").splitlines()[:12]
    cal_corto = "\n".join(cal_lines) if cal_lines else "(Sin eventos)"
    cancion = obtener_cancion_spotify()
    sp = cancion.texto_completo if cancion else "Nada"

    return f"""Sos Lumi, asistente cercano en español argentino (voseo), breve (1-2 frases).
Hoy: {ahora_str}. Spotify: {sp}.
Calendario:
{cal_corto}

Si piden abrir algo, controlar Spotify, cambiar ajustes o mandar WhatsApp, agregá al final:
- Chrome: [[ACTION:{{"type":"open_chrome"}}]]
- Web/búsqueda: [[ACTION:{{"type":"open_url","url":"https://..."}}]]
- Abrir app/juego: [[ACTION:{{"type":"open_app","app":"Nombre"}}]]
- Cerrar app/juego: [[ACTION:{{"type":"close_app","app":"Nombre"}}]]
- Instalar / desinstalar app: [[ACTION:{{"type":"install_app","app":"Nombre"}}]] o [[ACTION:{{"type":"uninstall_app","app":"Nombre"}}]]
- PowerShell Windows: [[ACTION:{{"type":"run_powershell","command":"..."}}]]
- Volumen (0..100): [[ACTION:{{"type":"volume_set","level":50}}]] o [[ACTION:{{"type":"volume_mute","mute":true}}]]
- Ventana/sistema (close_tab, close_window, show_desktop, lock_pc, screen_off, screen_on): [[ACTION:{{"type":"system_cmd","cmd":"close_tab"}}]]
- Carpeta: [[ACTION:{{"type":"open_folder","folder":"descargas"}}]]
- Spotify: [[ACTION:{{"type":"spotify_control","cmd":"play_pause|next|prev"}}]] o [[ACTION:{{"type":"spotify_search","query":"..."}}]]
- WhatsApp: [[ACTION:{{"type":"send_whatsapp","text":"..."}}]]
- Config Lumi: [[ACTION:{{"type":"set_config","changes":{{"wake_word_activo":false}}}}]] o [[ACTION:{{"type":"open_config"}}]]
Si preguntan algo puntual del calendario, respondé solo eso."""


def precalentar_ollama(settings: LumiSettings) -> None:
    """Mantiene el modelo de Ollama cargado en RAM para que responda al instante."""
    if (settings.ai_provider or "").lower() != "ollama":
        return
    try:
        url = settings.ollama_url.rstrip("/") + "/api/generate"
        payload = {"model": settings.ai_model or "qwen2.5:1.5b", "prompt": "", "keep_alive": "60m"}
        req = urllib.request.Request(
            url,
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        urllib.request.urlopen(req, timeout=60).read()
    except Exception:
        pass


def _llamar_ollama(prompt: str, system_prompt: str, base_url: str, model: str) -> str:
    url = base_url.rstrip("/") + "/api/chat"
    messages = [{"role": "system", "content": system_prompt}]
    for u, a in _memoria_turnos[-3:]:
        messages.append({"role": "user", "content": u})
        messages.append({"role": "assistant", "content": a})
    messages.append({"role": "user", "content": prompt})

    payload = {
        "model": model or "qwen2.5:1.5b",
        "messages": messages,
        "stream": False,
        "keep_alive": "60m",
        "options": {
            "num_predict": 160,
            "num_ctx": 2048,
            "temperature": 0.55,
        },
    }
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=90) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    return str((data.get("message") or {}).get("content") or "").strip()


def _llamar_antigravity_cli(prompt: str, system_prompt: str, settings: LumiSettings) -> str:
    historial_str = ""
    if _memoria_turnos:
        bloques = [f"Usuario: {u}\nLumi: {a}" for u, a in _memoria_turnos[-5:]]
        historial_str = "\n\nConversación reciente:\n" + "\n---\n".join(bloques)

    full_prompt = (
        f"{system_prompt}{historial_str}\n\n"
        "IMPORTANTE: Para abrir apps, juegos, Chrome, webs, Spotify, WhatsApp, ajustes de Lumi o responder "
        "sobre Google Calendar, NO ejecutes comandos de terminal: respondé directo emitiendo [[ACTION:...]].\n\n"
        f"PEDIDO DEL USUARIO:\n{prompt}"
    )

    comando = [settings.agy_path]
    if not settings.usar_servidor_compartido:
        comando.append("--no-server")
    comando.extend(["-p", full_prompt, "--output-format", "json"])

    env = os.environ.copy()
    env["ANTIGRAVITY_APP_DATA_DIR"] = os.path.join(os.path.expanduser("~"), ".gemini", "antigravity")

    creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    resultado = subprocess.run(
        comando,
        capture_output=True,
        text=True,
        encoding="utf-8",
        env=env,
        creationflags=creationflags,
        timeout=35,
    )
    if resultado.returncode != 0:
        raise RuntimeError((resultado.stderr or resultado.stdout or "Error agy").strip()[:200])
    salida = (resultado.stdout or "").strip()
    if not salida:
        return "Listo."
    try:
        data = json.loads(salida)
        return (data.get("response") or data.get("message") or "").strip() or "Listo."
    except json.JSONDecodeError:
        return salida


def ejecutar_agy(prompt: str, settings: LumiSettings) -> str:
    """Ejecuta el cerebro IA configurado (Gemini/Groq/OpenAI/Ollama independiente, o Antigravity CLI)."""
    system_prompt = _construir_system_prompt(settings)
    prov = (settings.ai_provider or "gemini").lower()
    api_key = settings.ai_api_key.strip()

    # Auto-detectar variables de entorno si el usuario no pegó la key en Configuración
    if not api_key:
        if prov == "gemini":
            api_key = os.environ.get("GEMINI_API_KEY", "").strip()
        elif prov == "groq":
            api_key = os.environ.get("GROQ_API_KEY", "").strip()
        elif prov == "openai":
            api_key = os.environ.get("OPENAI_API_KEY", "").strip()

    try:
        if prov == "gemini" and api_key:
            return _llamar_gemini(prompt, system_prompt, api_key, settings.ai_model or "gemini-3.5-flash-lite")
        if prov == "groq" and api_key:
            return _llamar_openai_compatible(
                prompt,
                system_prompt,
                api_key,
                settings.ai_model or "llama-3.3-70b-versatile",
                "https://api.groq.com/openai/v1/chat/completions",
            )
        if prov == "openai" and api_key:
            return _llamar_openai_compatible(
                prompt,
                system_prompt,
                api_key,
                settings.ai_model or "gpt-4o-mini",
                "https://api.openai.com/v1/chat/completions",
            )
        if prov == "ollama":
            sys_fast = _construir_system_prompt_rapido(settings)
            return _llamar_ollama(prompt, sys_fast, settings.ollama_url, settings.ai_model or "qwen2.5:1.5b")

        # Si el usuario eligió Gemini/Groq/OpenAI pero todavía no puso su API Key, intentar Antigravity si existe
        if prov in ("gemini", "groq", "openai") and not api_key:
            if shutil.which("agy") or os.path.exists(settings.agy_path):
                return _llamar_antigravity_cli(prompt, system_prompt, settings)
            return (
                "Para que Lumi funcione independiente sin Antigravity, pegá una API Key gratuita de Gemini o Groq "
                "en ⚙️ Config → 🔌 Conexiones → Cerebro IA."
            )

        return _llamar_antigravity_cli(prompt, system_prompt, settings)
    except urllib.error.HTTPError as e:
        return f"Error de conexión con {prov} (HTTP {e.code}). Revisá tu API Key en ⚙️ Config."
    except subprocess.TimeoutExpired:
        return "Tardó demasiado en responder. Para respuestas en 1 segundo, configurá una API Key gratis de Gemini o Groq en ⚙️ Config."
    except Exception as e:
        print(f"[Cerebro IA error]: {e}")
        return f"No pude conectarme con la IA ({prov}). Revisá tu conexión o API Key en ⚙️ Config."
