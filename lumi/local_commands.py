"""Comandos locales instantáneos: auto-configuración por voz, trajes/colores y TODOS los calendarios de Google."""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import unicodedata
import urllib.parse
import webbrowser
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Callable

from lumi.settings import COLORES_LUMI, TRAJES_LUMI, VOCES_DISPONIBLES, LumiSettings
from lumi.spotify_tracker import spotify_anterior, spotify_play_pause, spotify_siguiente


@dataclass
class ResultadoComandoLocal:
    respuesta: str
    settings_modificadas: bool = False
    abrir_config: bool = False
    enviar_whatsapp: str | None = None


def _norm(texto: str) -> str:
    s = unicodedata.normalize("NFD", texto.lower())
    s = "".join(ch for ch in s if unicodedata.category(ch) != "Mn")
    s = re.sub(r"[^a-z0-9\s]", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def _limpiar_nombre_calendario(cal: dict) -> str:
    nombre = (cal.get("summaryOverride") or cal.get("summary") or "").strip()
    if nombre.startswith("http"):
        return "IESA" if "iesa" in nombre.lower() else "Externo"
    return nombre or "Calendario"


def _obtener_todos_los_calendarios(gcal_cmd: str, env: dict) -> list[tuple[str, str, bool]]:
    """Devuelve [(cal_id, nombre_corto, es_primario)] de todos los calendarios seleccionados."""
    creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    try:
        res = subprocess.run(
            [gcal_cmd, "readonly", "calendars", "--json"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            env=env,
            creationflags=creationflags,
            timeout=10,
        )
        if res.returncode != 0 or not res.stdout.strip():
            return [("primary", "Principal", True)]
        lista = json.loads(res.stdout)
        cals: list[tuple[str, str, bool]] = []
        ya_feriados = False
        for c in lista:
            cid = c.get("id")
            if not cid or not c.get("selected", True):
                continue
            # Evitar duplicar 3 calendarios de feriados de Argentina idénticos
            if "#holiday@" in cid:
                if ya_feriados:
                    continue
                ya_feriados = True
            cals.append((cid, _limpiar_nombre_calendario(c), bool(c.get("primary", False))))
        return cals or [("primary", "Principal", True)]
    except Exception:
        return [("primary", "Principal", True)]


def _parsear_sort_key(ev: dict) -> str:
    st = ev.get("start") or {}
    return st.get("dateTime") or (st.get("date", "") + "T00:00:00")


def _formatear_cuando(ev: dict, incluir_fecha: bool = True) -> str:
    st = ev.get("start") or {}
    if "dateTime" in st:
        try:
            dt = datetime.fromisoformat(st["dateTime"])
            return dt.strftime("%d/%m a las %H:%M") if incluir_fecha else f"a las {dt.strftime('%H:%M')}"
        except Exception:
            return st["dateTime"][:16]
    fecha = st.get("date", "")
    try:
        return datetime.strptime(fecha, "%Y-%m-%d").strftime("%d/%m")
    except Exception:
        return fecha


_FILTROS_ESPECIFICOS: list[tuple[tuple[str, ...], tuple[str, ...], str]] = [
    (("almorzar", "almuerzo", "almuerza"), ("almuerzo",), "almuerzo"),
    (("desayunar", "desayuno", "desayuna"), ("desayuno",), "desayuno"),
    (("cenar", "cena", "ceno"), ("cena",), "cena"),
    (("merendar", "merienda"), ("merienda",), "merienda"),
    (("trabajo", "laburo"), ("trabajo",), "trabajo"),
    (("estudio", "facultad", "cursada", "examen"), ("estudio",), "estudio"),
    (("deporte", "entrenar", "gimnasio", "futbol"), ("deporte",), "deporte"),
    (("formula 1", "f1", "carrera"), ("formula 1",), "Fórmula 1"),
    (("familia",), ("familia",), "familia"),
    (("casa",), ("casa",), "casa"),
    (("cumpleanos", "cumple"), ("cumpleanos", "cumple"), "cumpleaños"),
    (("logia",), ("logia",), "Logia"),
    (("capacitacion",), ("capacitacion",), "capacitación"),
    (("menu semanal", "menu", "comer", "comida"), ("menu semanal", "almuerzo", "cena", "desayuno"), "menú"),
]

_STOPWORDS_CAL = {
    "que", "tengo", "hay", "toca", "para", "en", "el", "la", "los", "las", "mi", "mis",
    "de", "del", "hoy", "manana", "esta", "semana", "proximo", "proximos", "evento", "eventos",
    "calendario", "calendarios", "agenda", "dia", "todo", "toda", "decime", "mostrame", "fijate",
    "cual", "es", "son", "un", "una", "por", "favor", "lumi", "hey", "cuando", "a", "hora",
}


def _extraer_filtro_puntual(norm_prompt: str) -> tuple[tuple[str, ...], str] | None:
    """Si el usuario pregunta por algo puntual (ej. 'almorzar', 'trabajo', 'auditoria'), devuelve los términos a filtrar."""
    # Si pide explícitamente todo el día / agenda general sin especificar tema, no filtrar
    for triggers, match_terms, etiqueta in _FILTROS_ESPECIFICOS:
        if any(t in norm_prompt for t in triggers):
            return match_terms, etiqueta

    # Buscar alguna palabra clave específica (ej. 'dentista', 'auditoria', 'puntodot')
    tokens = [w for w in norm_prompt.split() if len(w) >= 4 and w not in _STOPWORDS_CAL]
    if tokens:
        return tuple(tokens), tokens[0]
    return None


def _consultar_calendar_directo(
    norm_prompt: str,
    solo_hoy: bool = False,
    solo_manana: bool = False,
) -> str | None:
    """Consulta TODOS los calendarios de Google en paralelo y filtra solo lo que pidió el usuario."""
    home = os.path.expanduser("~")
    gcal_cmd = shutil.which("gcalendar") or os.path.join(
        home, ".gemini", "config", "plugins", "gcalendar", "skills", "gcalendar", "scripts", "gcalendar.cmd"
    )
    if not gcal_cmd or not os.path.exists(gcal_cmd):
        return None

    env = os.environ.copy()
    env["ANTIGRAVITY_APP_DATA_DIR"] = os.path.join(home, ".gemini", "antigravity")
    creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)

    calendarios = _obtener_todos_los_calendarios(gcal_cmd, env)
    fecha_obj = datetime.now() + (timedelta(days=1) if solo_manana else timedelta(days=0))
    fecha_str = fecha_obj.strftime("%Y-%m-%d")

    def _fetch_uno(cal_tuple: tuple[str, str, bool]) -> list[tuple[str, bool, dict]]:
        cid, cnom, es_prim = cal_tuple
        cmd = [gcal_cmd, "readonly", "events", "--cal", cid, "--json"]
        if solo_hoy or solo_manana:
            cmd.extend(["--date", fecha_str, "--max", "12"])
        else:
            cmd.extend(["--max", "6"])
        try:
            res = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                env=env,
                creationflags=creationflags,
                timeout=10,
            )
            if res.returncode != 0:
                return []
            raw = (res.stdout or "").strip()
            if not raw or raw == "null":
                return []
            evs = json.loads(raw)
            return [(cnom, es_prim, ev) for ev in evs if isinstance(ev, dict)]
        except Exception:
            return []

    todos: list[tuple[str, bool, dict]] = []
    with ThreadPoolExecutor(max_workers=min(8, max(1, len(calendarios)))) as pool:
        for batch in pool.map(_fetch_uno, calendarios):
            todos.extend(batch)

    vistos: set[tuple[str, str]] = set()
    unicos: list[tuple[str, bool, dict]] = []
    for cnom, es_prim, ev in sorted(todos, key=lambda x: _parsear_sort_key(x[2])):
        key = ((ev.get("summary") or "").strip().lower(), _parsear_sort_key(ev)[:16])
        if key in vistos:
            continue
        vistos.add(key)
        unicos.append((cnom, es_prim, ev))

    # --- FILTRADO INTELIGENTE SI PREGUNTÓ ALGO PUNTUAL ---
    filtro = _extraer_filtro_puntual(norm_prompt)
    dia_txt = "Hoy" if solo_hoy else ("Mañana" if solo_manana else "Próximamente")

    if filtro is not None:
        match_terms, etiqueta = filtro
        coincidencias = []
        for cnom, es_prim, ev in unicos:
            texto_ev = _norm(f"{ev.get('summary', '')} {ev.get('description', '')} {cnom}")
            if any(term in texto_ev for term in match_terms):
                coincidencias.append((cnom, es_prim, ev))

        if not coincidencias:
            return f"{dia_txt} no encontré nada de {etiqueta} en tus calendarios."

        if len(coincidencias) == 1:
            cnom, _es_prim, ev = coincidencias[0]
            titulo = ev.get("summary") or "Evento"
            cuando = _formatear_cuando(ev, incluir_fecha=not (solo_hoy or solo_manana))
            link = ev.get("htmlLink") or "https://calendar.google.com"
            if solo_hoy or solo_manana:
                return f"{dia_txt} {cuando} tenés {titulo}.\n{link}"
            return f"El {cuando} tenés {titulo}.\n{link}"

        lineas = []
        for cnom, es_prim, ev in coincidencias[:5]:
            titulo = ev.get("summary") or "Evento"
            cuando = _formatear_cuando(ev, incluir_fecha=not (solo_hoy or solo_manana))
            lineas.append(f"• {cuando}: {titulo}")
        link = coincidencias[0][2].get("htmlLink") or "https://calendar.google.com"
        return f"De {etiqueta} {dia_txt.lower()} tenés:\n" + "\n".join(lineas) + f"\n{link}"

    # --- RESPUESTA GENERAL DEL DÍA / AGENDA COMPLETA ---
    if not unicos:
        if solo_hoy:
            proximos = _consultar_calendar_directo("", solo_hoy=False, solo_manana=False)
            if proximos and "No tenés próximos eventos" not in proximos:
                return f"Hoy venís libre, no tenés nada agendado. {proximos}"
            return "Hoy venís totalmente libre, no tenés eventos agendados. https://calendar.google.com"
        if solo_manana:
            return "Mañana venís libre, no tenés nada agendado. https://calendar.google.com"
        return "No tenés próximos eventos en tus calendarios. https://calendar.google.com"

    lineas = []
    for cnom, es_prim, ev in unicos[:6]:
        titulo = ev.get("summary") or "Evento sin título"
        cuando = _formatear_cuando(ev, incluir_fecha=not (solo_hoy or solo_manana))
        etiqueta_cal = f" [{cnom}]" if not es_prim else ""
        lineas.append(f"• {cuando}: {titulo}{etiqueta_cal}")

    primer_link = unicos[0][2].get("htmlLink") or "https://calendar.google.com"
    prefijo = "Hoy tenés esto en tu agenda:" if solo_hoy else ("Mañana tenés:" if solo_manana else "Tus próximos eventos:")
    return f"{prefijo}\n" + "\n".join(lineas) + f"\n{primer_link}"


_SITIOS_WEB: dict[str, tuple[str, str]] = {
    "youtube": ("YouTube", "https://www.youtube.com"),
    "gmail": ("Gmail", "https://mail.google.com"),
    "google calendar": ("Google Calendar", "https://calendar.google.com"),
    "google drive": ("Google Drive", "https://drive.google.com"),
    "drive": ("Google Drive", "https://drive.google.com"),
    "notion": ("Notion", "https://www.notion.so"),
    "github": ("GitHub", "https://github.com"),
    "vercel": ("Vercel", "https://vercel.com/dashboard"),
    "supabase": ("Supabase", "https://supabase.com/dashboard"),
    "chatgpt": ("ChatGPT", "https://chatgpt.com"),
    "gemini": ("Gemini", "https://gemini.google.com"),
    "whatsapp": ("WhatsApp Web", "https://web.whatsapp.com"),
    "instagram": ("Instagram", "https://www.instagram.com"),
    "twitter": ("X", "https://x.com"),
    "netflix": ("Netflix", "https://www.netflix.com"),
    "twitch": ("Twitch", "https://www.twitch.tv"),
    "mercadolibre": ("Mercado Libre", "https://www.mercadolibre.com.ar"),
    "mercado libre": ("Mercado Libre", "https://www.mercadolibre.com.ar"),
    "google": ("Google", "https://www.google.com"),
}


def _encontrar_chrome() -> str | None:
    candidatos = [
        shutil.which("chrome"),
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
        os.path.join(os.path.expanduser("~"), r"AppData\Local\Google\Chrome\Application\chrome.exe"),
    ]
    for c in candidatos:
        if c and os.path.exists(c):
            return c
    return None


def _abrir_en_chrome(url: str | None = None) -> bool:
    """Abre Google Chrome directamente (con o sin URL)."""
    chrome = _encontrar_chrome()
    try:
        if chrome:
            args = [chrome, url] if url else [chrome]
            subprocess.Popen(args)
            return True
        if url:
            webbrowser.open(url)
            return True
        os.startfile("chrome")
        return True
    except Exception as e:
        print(f"[Abrir Chrome]: {e}")
        if url:
            webbrowser.open(url)
            return True
        return False


def _intentar_abrir_app_o_web(prompt: str, n: str) -> ResultadoComandoLocal | None:
    """Ejecuta localmente pedidos de abrir Google Chrome, buscar en web o abrir apps de Windows."""
    # 1. Buscar en YouTube: "buscá/buscame/poné/poneme/abrime X en youtube"
    m_yt = re.search(
        r"\b(?:busc\w*|pon\w*|reproduc\w*|abr\w*)\s+(.+?)\s+en\s+youtube\b",
        n,
    )
    if m_yt:
        q = m_yt.group(1).strip()
        url = f"https://www.youtube.com/results?search_query={urllib.parse.quote_plus(q)}"
        _abrir_en_chrome(url)
        return ResultadoComandoLocal(f"Listo, ahí te busqué '{q}' en YouTube.\n{url}")

    # 2. Buscar en Spotify: "buscá/buscame/poné/poneme X en spotify"
    m_sp = re.search(r"\b(?:busc\w*|pon\w*|reproduc\w*)\s+(.+?)\s+en\s+spotify\b", n)
    if m_sp:
        q = m_sp.group(1).strip()
        uri = f"spotify:search:{urllib.parse.quote(q)}"
        try:
            os.startfile(uri)
        except Exception:
            _abrir_en_chrome(f"https://open.spotify.com/search/{urllib.parse.quote(q)}")
        return ResultadoComandoLocal(f"Listo, ahí te abrí '{q}' en Spotify.")

    # 3. Buscar o abrir algo en Google Chrome / Google
    m_ch = re.search(
        r"\b(?:busc\w*|abr\w*|investig\w*|entr\w*\s+a|ir\s+a)\s+(.+?)\s+en\s+(?:google\s+chrome|chrome|google)\b",
        n,
    )
    if m_ch:
        q = m_ch.group(1).strip()
        for clave, (nom, url_sitio) in _SITIOS_WEB.items():
            if q == clave or clave in q:
                _abrir_en_chrome(url_sitio)
                return ResultadoComandoLocal(f"Listo, ya te abrí {nom} en Google Chrome.\n{url_sitio}")
        url = f"https://www.google.com/search?q={urllib.parse.quote_plus(q)}"
        _abrir_en_chrome(url)
        return ResultadoComandoLocal(f"Ahí te busqué '{q}' en Google Chrome.\n{url}")

    # 4. Pedidos con cualquier conjugación de abrir / entrar / iniciar / ejecutar / poner
    quiere_abrir = bool(
        re.search(r"\b(?:abr\w*|entr\w*|inici\w*|ejecut\w*|lanz\w*|pon(?:e|er|eme))\b", n)
    )
    if not quiere_abrir:
        return None

    # 4a. Abrir Google Chrome solo
    if any(k in n for k in ("google chrome", "chrome", "navegador")):
        if _abrir_en_chrome():
            return ResultadoComandoLocal("Listo, ya te abrí Google Chrome.")
        return ResultadoComandoLocal("No encontré Google Chrome instalado en tu computadora.")

    # 4b. URL o dominio explícito (ej. "abrí reddit.com" o "abrí https://...")
    m_dom = re.search(r"(https?://\S+|(?:www\.)?[a-z0-9-]+\.(?:com|org|net|io|dev|app|ar|es|ai|tv|gg)(?:/\S*)?)", prompt, re.IGNORECASE)
    if m_dom:
        raw_u = m_dom.group(1).rstrip(".,;:!?")
        url = raw_u if raw_u.lower().startswith("http") else f"https://{raw_u}"
        _abrir_en_chrome(url)
        return ResultadoComandoLocal(f"Listo, te abrí {raw_u} en Chrome.\n{url}")

    # 4c. Apps de escritorio de Windows
    apps_win: list[tuple[tuple[str, ...], str, Callable[[], None]]] = [
        (("spotify",), "Spotify", lambda: os.startfile("spotify:")),
        (("calculadora",), "la Calculadora", lambda: subprocess.Popen(["calc.exe"])),
        (("bloc de notas", "notepad"), "el Bloc de notas", lambda: subprocess.Popen(["notepad.exe"])),
        (("explorador", "archivos", "mis documentos"), "el Explorador de archivos", lambda: subprocess.Popen(["explorer.exe"])),
        (("terminal", "powershell", "consola", "cmd"), "la Terminal", lambda: subprocess.Popen(["wt.exe"]) if shutil.which("wt") else subprocess.Popen(["powershell.exe"])),
        (("paint",), "Paint", lambda: subprocess.Popen(["mspaint.exe"])),
        (("vs code", "vscode", "visual studio code"), "VS Code", lambda: subprocess.Popen(["code"], shell=True)),
        (("word",), "Microsoft Word", lambda: os.startfile("winword")),
        (("excel",), "Microsoft Excel", lambda: os.startfile("excel")),
        (("powerpoint",), "PowerPoint", lambda: os.startfile("powerpnt")),
        (("discord",), "Discord", lambda: os.startfile("discord:")),
    ]
    for triggers, nombre_app, launcher in apps_win:
        if any(t in n for t in triggers):
            try:
                launcher()
                return ResultadoComandoLocal(f"Listo, ya te abrí {nombre_app}.")
            except Exception as e:
                print(f"[Abrir app {nombre_app}]: {e}")

    # 4d. Sitios web populares directos (ej. "abrí youtube", "abrí notion", "abrí github")
    for clave, (nom, url_sitio) in _SITIOS_WEB.items():
        if re.search(rf"\b{re.escape(clave)}\b", n):
            _abrir_en_chrome(url_sitio)
            return ResultadoComandoLocal(f"Listo, ya te abrí {nom} en Google Chrome.\n{url_sitio}")

    return None


def procesar_comando_local(
    prompt: str,
    settings: LumiSettings,
    ultima_respuesta: str = "",
) -> ResultadoComandoLocal | None:
    """Intercepta comandos de auto-configuración, personalización, Spotify, WhatsApp y Google Calendar."""
    n = _norm(prompt)
    if not n:
        return None

    # 0. CONTROLES RÁPIDOS DE SPOTIFY (útil desde PC y desde el teléfono por WhatsApp!)
    if any(k in n for k in ("pausa spotify", "pausa la musica", "pausar musica", "pone pausa", "reanuda la musica", "play spotify")):
        spotify_play_pause()
        return ResultadoComandoLocal("Listo, toqué play/pausa en Spotify.")
    if any(k in n for k in ("siguiente cancion", "pasa de tema", "cambia de cancion", "proximo tema")):
        spotify_siguiente()
        return ResultadoComandoLocal("¡Listo! Pasé a la siguiente canción.")
    if any(k in n for k in ("cancion anterior", "tema anterior", "volvi al tema anterior")):
        spotify_anterior()
        return ResultadoComandoLocal("Listo, volví al tema anterior.")

    # 0.5 ENVIAR AL TELÉFONO / WHATSAPP
    pide_enviar_celu = any(
        k in n
        for k in (
            "al telefono",
            "al celu",
            "al celular",
            "al whatsapp",
            "por whatsapp",
            "a mi whatsapp",
            "a mi telefono",
            "a mi celu",
        )
    ) and any(v in n for v in ("manda", "envia", "pasa"))

    if pide_enviar_celu:
        # Si pide mandar algo del calendario al celu (ej. "mandame qué toca almorzar hoy al celu")
        limpio_sin_celu = re.sub(
            r"\b(mandame|mandamelo|enviame|pasame|al telefono|al celu|al celular|al whatsapp|por whatsapp|a mi whatsapp|a mi telefono|a mi celu)\b",
            "",
            n,
        ).strip()
        if any(k in limpio_sin_celu for k in ("calendario", "agenda", "almorzar", "almuerzo", "cena", "ceno", "desayuno", "trabajo", "eventos")):
            solo_hoy = "hoy" in limpio_sin_celu and "semana" not in limpio_sin_celu
            solo_manana = "manana" in limpio_sin_celu and "hoy" not in limpio_sin_celu
            cal_txt = _consultar_calendar_directo(limpio_sin_celu, solo_hoy=solo_hoy, solo_manana=solo_manana)
            if cal_txt:
                return ResultadoComandoLocal(
                    "Listo, te mandé eso a tu WhatsApp.",
                    enviar_whatsapp=cal_txt,
                )

        # Si dice "mandame esto / el link / lo último al celu"
        if any(k in n for k in ("esto", "eso", "ultimo", "ultima", "link", "enlace", "respuesta")) or len(limpio_sin_celu) < 4:
            if ultima_respuesta:
                return ResultadoComandoLocal(
                    "Ahí te lo mandé a tu WhatsApp.",
                    enviar_whatsapp=ultima_respuesta,
                )
            return ResultadoComandoLocal("Todavía no tengo ninguna respuesta reciente para mandarte al teléfono.")

        # Si dictó un texto puntual para mandarse al celu
        return ResultadoComandoLocal(
            "Listo, te lo envié a tu WhatsApp.",
            enviar_whatsapp=prompt,
        )

    quiere_desactivar = any(
        p in n for p in ("desactiva", "desactivar", "apaga", "apagar", "saca", "sacar", "quita", "quitar", "deja de", "no uses", "no escuches")
    )
    quiere_activar = any(
        p in n for p in ("activa", "activar", "prende", "prender", "habilita", "habilitar", "pone", "poner", "usa", "usar")
    )

    # 1. ACTIVACIÓN POR VOZ ("Hey Lumi")
    habla_de_wake = any(
        k in n
        for k in (
            "activacion por voz",
            "escucha continua",
            "escucha por voz",
            "hey lumi",
            "llamado por voz",
            "llamada por voz",
            "wake word",
            "activar por voz",
            "activarte por voz",
        )
    )
    if habla_de_wake:
        if quiere_desactivar:
            settings.wake_word_activo = False
            settings.guardar()
            return ResultadoComandoLocal(
                f"Dale, ya apagué el 'Hey Lumi' así no te interrumpo. Cuando me necesites apretá {settings.tecla_activacion} y acá estoy.",
                settings_modificadas=True,
            )
        if quiere_activar:
            settings.wake_word_activo = True
            settings.guardar()
            return ResultadoComandoLocal(
                "¡De una! Ya estoy atento, cuando quieras decime 'Hey Lumi' y te escucho.",
                settings_modificadas=True,
            )

    # 2. PERSONALIZACIÓN DE TRAJES Y COLORES POR VOZ
    mapa_trajes = {
        "corona": "corona",
        "lentes": "lentes",
        "anteojos": "lentes",
        "gafas": "lentes",
        "auriculares": "auriculares",
        "cascos": "auriculares",
        "mago": "gorro_mago",
        "sombrero": "gorro_mago",
        "mono": "moño",
        "lazo": "moño",
        "astronauta": "astronauta",
        "casco espacial": "astronauta",
        "espacial": "astronauta",
    }
    if any(k in n for k in ("sacate el traje", "sin traje", "traje clasico", "quitate el")):
        settings.lumi_traje = "ninguno"
        settings.guardar()
        return ResultadoComandoLocal("Hecho, vuelvo a mi look clásico de siempre.", settings_modificadas=True)

    for palabra, clave_traje in mapa_trajes.items():
        if palabra in n and any(v in n for v in ("ponete", "pone", "usa", "cambia", "traje", "disfraz")):
            settings.lumi_traje = clave_traje
            settings.guardar()
            nombre_t = dict(TRAJES_LUMI).get(clave_traje, clave_traje)
            return ResultadoComandoLocal(f"¡Me queda re bien! Ya me puse {nombre_t}.", settings_modificadas=True)

    if any(v in n for v in ("color", "cambiate a", "ponete de color", "pintate")):
        for clave_c, nom_c, *_ in COLORES_LUMI:
            if clave_c in n:
                settings.lumi_color = clave_c
                settings.guardar()
                return ResultadoComandoLocal(f"¡Cambio de look! Ahora estoy en {nom_c}.", settings_modificadas=True)

    # 3. MODO DE LA PESTAÑA SUPERIOR
    if any(k in n for k in ("solo la hora", "solo hora", "mostra la hora", "mostrar la hora", "mostrar solo la hora")):
        settings.modo_pill = "solo_hora"
        settings.guardar()
        return ResultadoComandoLocal("Dale, me escondo un poquito y dejo solo la hora arriba.", settings_modificadas=True)
    if any(k in n for k in ("solo lumi", "solo tu carita", "solo carita", "solo la carita", "mostrar solo lumi")):
        settings.modo_pill = "solo_lumi"
        settings.guardar()
        return ResultadoComandoLocal("Perfecto, dejo solo mi carita asomando arriba.", settings_modificadas=True)
    if any(k in n for k in ("lumi y la hora", "carita y hora", "carita y la hora", "hora y carita", "hora y lumi")):
        settings.modo_pill = "lumi_y_hora"
        settings.guardar()
        return ResultadoComandoLocal("Listo, volvemos a mostrar mi carita junto con la hora.", settings_modificadas=True)

    # 4. HOVER
    if any(k in n for k in ("hover", "pasar el mouse", "apoyar el mouse", "al pasar el cursor")):
        if quiere_desactivar or "no te abras" in n or "no abras" in n:
            settings.hover_para_abrir = False
            settings.guardar()
            return ResultadoComandoLocal("Dale, ya no me abro solo al pasar el mouse. Si querés charlar, haceme clic.", settings_modificadas=True)
        if quiere_activar or "abrite" in n:
            settings.hover_para_abrir = True
            settings.guardar()
            return ResultadoComandoLocal("¡Listo! Ahora apenas pases el mouse por arriba me asomo.", settings_modificadas=True)

    # 5. LEER RESPUESTAS EN VOZ ALTA
    if any(k in n for k in ("no leas", "deja de hablar", "modo silencio", "silencia las respuestas", "desactiva la voz")):
        settings.leer_respuestas = False
        settings.guardar()
        return ResultadoComandoLocal("Entendido, me pongo en modo silencioso y te respondo solo por escrito.", settings_modificadas=True)
    if any(k in n for k in ("volve a hablar", "lee las respuestas", "activa la voz", "leer respuestas")):
        settings.leer_respuestas = True
        settings.guardar()
        return ResultadoComandoLocal("¡Volví con voz! Ya te leo todo en voz alta otra vez.", settings_modificadas=True)

    # 6. VELOCIDAD DE VOZ
    if any(k in n for k in ("habla mas rapido", "voz mas rapida", "subi la velocidad")):
        settings.velocidad_voz = min(30, settings.velocidad_voz + 10)
        settings.guardar()
        return ResultadoComandoLocal(f"Listo, subí la velocidad de mi voz a {settings.rate_str}.", settings_modificadas=True)
    if any(k in n for k in ("habla mas lento", "voz mas lenta", "baja la velocidad")):
        settings.velocidad_voz = max(-20, settings.velocidad_voz - 10)
        settings.guardar()
        return ResultadoComandoLocal(f"Listo, bajé la velocidad de mi voz a {settings.rate_str}.", settings_modificadas=True)

    # 7. CAMBIAR PROVEEDOR O VOZ
    if "elevenlabs" in n or "eleven labs" in n:
        settings.proveedor_voz = "elevenlabs"
        settings.guardar()
        aviso = "" if settings.elevenlabs_api_key else " Acordate de pegar tu API Key en Configuración."
        return ResultadoComandoLocal(
            f"Listo, cambié el motor de voz a ElevenLabs.{aviso}",
            settings_modificadas=True,
            abrir_config=not bool(settings.elevenlabs_api_key),
        )
    if "edge" in n and ("voz" in n or "motor" in n or "usa" in n or "cambia" in n):
        settings.proveedor_voz = "edge"
        settings.guardar()
        return ResultadoComandoLocal("Listo, cambié el motor de voz a Edge Neural gratuito.", settings_modificadas=True)

    if "voz" in n and any(v in n for v in ("cambia", "cambiar", "pone", "poner", "usa", "usar")):
        for codigo, etiqueta in VOCES_DISPONIBLES:
            nombre_pila = _norm(etiqueta.split("·")[0])
            if nombre_pila and nombre_pila in n:
                settings.proveedor_voz = "edge"
                settings.voz_neural = codigo
                settings.guardar()
                return ResultadoComandoLocal(
                    f"Listo, cambié mi voz a {etiqueta.split('·')[0].strip()}.",
                    settings_modificadas=True,
                )

    # 8. ABRIR CONFIGURACIÓN DE LUMI
    if any(k in n for k in ("abri la configuracion", "abrir configuracion", "abri configuracion", "abri los ajustes", "abrir ajustes")):
        return ResultadoComandoLocal("Abriendo la ventana de configuración de Lumi.", abrir_config=True)

    # 8.5 ABRIR GOOGLE CHROME, SITIOS WEB, BÚSQUEDAS Y APPS DE WINDOWS DIRECTAMENTE
    res_abrir = _intentar_abrir_app_o_web(prompt, n)
    if res_abrir is not None:
        return res_abrir

    # 9. CONSULTA DIRECTA DE TODOS LOS CALENDARIOS DE GOOGLE (puntual o agenda completa)
    es_lectura_calendar = any(
        k in n
        for k in (
            "calendario",
            "calendarios",
            "agenda",
            "eventos",
            "evento",
            "reuniones",
            "turnos",
            "menu semanal",
            "almorzar",
            "almuerzo",
            "almuerza",
            "desayunar",
            "desayuno",
            "cenar",
            "cena",
            "ceno",
            "merendar",
            "merienda",
            "que comemos",
            "que toca comer",
            "de trabajo",
            "de estudio",
            "de deporte",
            "de familia",
        )
    )
    es_escritura = any(k in n for k in ("crea", "crear", "agrega", "agregar", "agenda un", "agendar", "borra", "borrar", "elimina", "eliminar", "edita", "mover"))
    if es_lectura_calendar and not es_escritura:
        solo_hoy = "hoy" in n and "semana" not in n and "proxim" not in n
        solo_manana = "manana" in n and "hoy" not in n
        resp_cal = _consultar_calendar_directo(n, solo_hoy=solo_hoy, solo_manana=solo_manana)
        if resp_cal:
            return ResultadoComandoLocal(resp_cal)

    return None
