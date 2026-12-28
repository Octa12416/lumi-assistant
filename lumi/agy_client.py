"""Cliente para Antigravity CLI con soporte directo para Google Calendar (token local) y Spotify."""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
from dataclasses import dataclass
from datetime import datetime, timedelta
from urllib.parse import urlparse

from lumi.settings import LumiSettings

_MD_LINK_RE = re.compile(r"\[([^\]]+)\]\((https?://[^)\s]+)\)")
_RAW_URL_RE = re.compile(r"(https?://[^\s<>()\"'\]]+|www\.[^\s<>()\"'\]]+)", re.IGNORECASE)
_CALENDAR_WORDS_RE = re.compile(
    r"\b(calendario|agenda|evento|eventos|reunion|reuniones|cita|citas|turno|turnos|gcalendar)\b",
    re.IGNORECASE,
)


@dataclass
class EnlaceDetectado:
    etiqueta: str
    url: str


def extraer_enlaces(texto: str) -> list[EnlaceDetectado]:
    """Extrae enlaces únicos (markdown y URLs sueltas) preservando el orden."""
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


def _obtener_contexto_calendario_local() -> str:
    """Lee los próximos eventos reales directamente desde gcalendar ya autenticado."""
    home = os.path.expanduser("~")
    gcal_cmd = shutil.which("gcalendar") or os.path.join(
        home, ".gemini", "config", "plugins", "gcalendar", "skills", "gcalendar", "scripts", "gcalendar.cmd"
    )
    if not gcal_cmd or not os.path.exists(gcal_cmd):
        return ""

    env = os.environ.copy()
    env["ANTIGRAVITY_APP_DATA_DIR"] = os.path.join(home, ".gemini", "antigravity")

    try:
        creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        res = subprocess.run(
            [gcal_cmd, "readonly", "events", "--max", "15", "--json"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            env=env,
            creationflags=creationflags,
            timeout=12,
        )
        if res.returncode == 0 and res.stdout.strip():
            return res.stdout.strip()[:4500]
    except Exception as e:
        print(f"[Calendar pre-fetch]: {e}")
    return ""


def ejecutar_agy(prompt: str, settings: LumiSettings) -> str:
    """Envía el prompt a Antigravity CLI con contexto real de Calendar y soporte para Spotify/apps."""
    extra_ctx = ""
    if _CALENDAR_WORDS_RE.search(prompt):
        cal_json = _obtener_contexto_calendario_local()
        if cal_json:
            hoy_str = datetime.now().strftime("%Y-%m-%d %H:%M")
            extra_ctx = (
                f"\n\n[DATOS EN VIVO DE GOOGLE CALENDAR del usuario (hoy es {hoy_str})]:\n"
                f"{cal_json}\n"
                "Usá directamente estos datos reales de su Google Calendar para responder. "
                "NO le pidas iniciar sesión en gcalendar porque ya está autenticado. "
                "Si mencionás un enlace al calendario, usá https://calendar.google.com."
            )

    prompt_enriquecido = (
        f"{prompt}{extra_ctx}\n\n"
        "Personalidad y estilo de Lumi:\n"
        "- Sos Lumi, un compañero virtual cercano, despierto y natural que vive en el escritorio del usuario.\n"
        "- Hablale con naturalidad en español rioplatense/argentino (voseo suave), adaptándote a su tono "
        "(si te habla relajado o con humor, seguile la onda; si te pide algo puntual o serio, sé claro y directo).\n"
        "- Evitá frases robóticas o de manual como 'Como asistente de IA', 'Tarea completada con éxito' o listas frías.\n"
        "- Respondé conciso y conversacional (1 a 3 frases que suenen bien al hablarlas en voz alta).\n"
        "- Si el pedido involucra Google Calendar, Notion, Vercel, GitHub (gh) o Supabase, "
        "usá directamente las herramientas conectadas.\n"
        "- Si el usuario pide reproducir música o una canción en Spotify, podés abrir Spotify "
        "o buscarla con `start spotify:search:<consulta>` y reproducirla.\n"
        "- Incluí la URL web pública completa (https://...) cuando menciones un evento, página, repo o deploy.\n"
        "- Nunca devuelvas URLs temporales de 127.0.0.1 o localhost."
    )

    comando = [settings.agy_path]
    if not settings.usar_servidor_compartido:
        comando.append("--no-server")
    comando.extend(["-p", prompt_enriquecido, "--output-format", "json"])

    env = os.environ.copy()
    env["ANTIGRAVITY_APP_DATA_DIR"] = os.path.join(os.path.expanduser("~"), ".gemini", "antigravity")

    try:
        creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        resultado = subprocess.run(
            comando,
            capture_output=True,
            text=True,
            encoding="utf-8",
            env=env,
            creationflags=creationflags,
            timeout=120,
        )
        if resultado.returncode != 0:
            err = (resultado.stderr or resultado.stdout or "").strip()
            print(f"[Error agy]: {err}")
            return "Hubo un error al consultar a Antigravity. Revisá que la sesión esté activa."

        salida = (resultado.stdout or "").strip()
        if not salida:
            return "Listo, tarea ejecutada."

        data = json.loads(salida)
        respuesta = (data.get("response") or data.get("message") or "").strip()
        return respuesta if respuesta else "Listo, ya lo hice."
    except subprocess.TimeoutExpired:
        return "La consulta tardó demasiado. Probá de nuevo con un pedido más puntual."
    except json.JSONDecodeError:
        return (resultado.stdout or "").strip() or "Listo, tarea completada."
    except FileNotFoundError:
        return f"No encontré agy.exe en {settings.agy_path}. Podés configurarlo en ⚙️ Config."
    except Exception as e:
        print(f"[Error ejecución]: {e}")
        return "No pude procesar la respuesta."
