"""Ejecutor real y verificado de acciones en Windows disparadas por el cerebro IA de Lumi."""

from __future__ import annotations

import json
import os
import re
import urllib.parse
from dataclasses import dataclass

from lumi.app_launcher import abrir_app_o_juego, abrir_en_chrome, refrescar_indice_apps
from lumi.pc_control import (
    abrir_carpeta,
    ajustar_volumen,
    cerrar_app,
    control_ventana_o_sistema,
    desinstalar_programa,
    ejecutar_powershell,
    establecer_volumen,
    instalar_programa,
    silenciar_volumen,
)
from lumi.settings import COLORES_LUMI, TRAJES_LUMI, LumiSettings, aplicar_inicio_windows
from lumi.spotify_tracker import spotify_anterior, spotify_play_pause, spotify_siguiente

_ACTION_TAG_RE = re.compile(r"\[\[ACTION:(\{.*?\})\]\]", re.DOTALL)

_VALID_COLORS = {c[0] for c in COLORES_LUMI}
_VALID_TRAJES = {t[0] for t in TRAJES_LUMI}


@dataclass
class ResultadoAcciones:
    texto_limpio: str
    settings_modificadas: bool = False
    abrir_config: bool = False
    mensajes_whatsapp: list[str] | None = None
    errores: list[str] | None = None


def ejecutar_acciones_ia(respuesta_ia: str, settings: LumiSettings) -> ResultadoAcciones:
    """Ejecuta bloques [[ACTION:{...}]] verificando que realmente funcionen (nunca miente si falla)."""
    settings_changed = False
    abrir_cfg = False
    wa_msgs: list[str] = []
    errores: list[str] = []

    for raw_json in _ACTION_TAG_RE.findall(respuesta_ia):
        try:
            act = json.loads(raw_json)
        except Exception as e:
            print(f"[Action JSON parse error]: {e} | {raw_json}")
            continue

        tipo = str(act.get("type") or "").strip().lower()
        try:
            if tipo == "open_chrome":
                ok, detalle = abrir_en_chrome(act.get("url"))
                if not ok:
                    errores.append(detalle)
            elif tipo == "open_url":
                url = str(act.get("url") or "").strip()
                if url:
                    if not url.lower().startswith("http"):
                        url = f"https://{url}"
                    ok, detalle = abrir_en_chrome(url)
                    if not ok:
                        errores.append(detalle)
                else:
                    errores.append("No se recibió una URL válida para abrir.")
            elif tipo == "open_app":
                app_name = str(act.get("app") or "").strip()
                ok, detalle = abrir_app_o_juego(app_name)
                if not ok:
                    errores.append(detalle)
            elif tipo == "close_app":
                app_name = str(act.get("app") or "").strip()
                ok, detalle = cerrar_app(app_name)
                if not ok:
                    errores.append(detalle)
            elif tipo == "volume_set":
                ok, detalle = establecer_volumen(int(act.get("level", 50)))
                if not ok:
                    errores.append(detalle)
            elif tipo == "volume_change":
                ok, detalle = ajustar_volumen(int(act.get("delta", 10)))
                if not ok:
                    errores.append(detalle)
            elif tipo == "volume_mute":
                mute_val = act.get("mute")
                ok, detalle = silenciar_volumen(None if mute_val is None else bool(mute_val))
                if not ok:
                    errores.append(detalle)
            elif tipo == "system_cmd":
                ok, detalle = control_ventana_o_sistema(str(act.get("cmd") or ""))
                if not ok:
                    errores.append(detalle)
            elif tipo == "open_folder":
                ok, detalle = abrir_carpeta(str(act.get("folder") or ""))
                if not ok:
                    errores.append(detalle)
            elif tipo == "install_app":
                ok, detalle = instalar_programa(str(act.get("app") or ""))
                if ok:
                    refrescar_indice_apps(forzar=True)
                else:
                    errores.append(detalle)
            elif tipo == "uninstall_app":
                ok, detalle = desinstalar_programa(str(act.get("app") or ""))
                if ok:
                    refrescar_indice_apps(forzar=True)
                else:
                    errores.append(detalle)
            elif tipo == "run_powershell":
                ok, detalle = ejecutar_powershell(str(act.get("command") or ""))
                if not ok:
                    errores.append(detalle)
            elif tipo == "spotify_search":
                q = str(act.get("query") or "").strip()
                if q:
                    try:
                        os.startfile(f"spotify:search:{urllib.parse.quote(q)}")
                    except Exception:
                        ok, detalle = abrir_en_chrome(f"https://open.spotify.com/search/{urllib.parse.quote(q)}")
                        if not ok:
                            errores.append(detalle)
            elif tipo == "spotify_control":
                cmd = str(act.get("cmd") or "").lower()
                if cmd in ("play", "pause", "play_pause"):
                    spotify_play_pause()
                elif cmd in ("next", "siguiente"):
                    spotify_siguiente()
                elif cmd in ("prev", "previous", "anterior"):
                    spotify_anterior()
            elif tipo == "send_whatsapp":
                txt = str(act.get("text") or "").strip()
                if txt:
                    wa_msgs.append(txt)
            elif tipo == "open_config":
                abrir_cfg = True
            elif tipo == "set_config":
                changes = act.get("changes") or {}
                if isinstance(changes, dict):
                    if "wake_word_activo" in changes:
                        settings.wake_word_activo = bool(changes["wake_word_activo"])
                        settings_changed = True
                    if "hover_para_abrir" in changes:
                        settings.hover_para_abrir = bool(changes["hover_para_abrir"])
                        settings_changed = True
                    if "leer_respuestas" in changes:
                        settings.leer_respuestas = bool(changes["leer_respuestas"])
                        settings_changed = True
                    if "iniciar_con_windows" in changes:
                        settings.iniciar_con_windows = bool(changes["iniciar_con_windows"])
                        aplicar_inicio_windows(settings.iniciar_con_windows)
                        settings_changed = True
                    if "modo_pill" in changes and changes["modo_pill"] in ("lumi_y_hora", "solo_lumi", "solo_hora"):
                        settings.modo_pill = str(changes["modo_pill"])
                        settings_changed = True
                    if "lumi_color" in changes and changes["lumi_color"] in _VALID_COLORS:
                        settings.lumi_color = str(changes["lumi_color"])
                        settings_changed = True
                    if "lumi_traje" in changes and changes["lumi_traje"] in _VALID_TRAJES:
                        settings.lumi_traje = str(changes["lumi_traje"])
                        settings_changed = True
                    if "proveedor_voz" in changes and changes["proveedor_voz"] in ("edge", "elevenlabs"):
                        settings.proveedor_voz = str(changes["proveedor_voz"])
                        settings_changed = True
                    if "voz_neural" in changes:
                        settings.voz_neural = str(changes["voz_neural"])
                        settings_changed = True
                    if "velocidad_voz" in changes:
                        settings.velocidad_voz = max(-20, min(30, int(changes["velocidad_voz"])))
                        settings_changed = True
                    if settings_changed:
                        settings.guardar()
        except Exception as e:
            errores.append(f"Error ejecutando {tipo}: {e}")

    texto_limpio = _ACTION_TAG_RE.sub("", respuesta_ia).strip()
    texto_limpio = re.sub(r"\n{3,}", "\n\n", texto_limpio)

    # Si alguna acción falló, NUNCA mentir diciendo "Listo, ya lo abrí": reportar el error real
    if errores:
        texto_limpio = " ".join(errores)

    return ResultadoAcciones(
        texto_limpio=texto_limpio or "Listo.",
        settings_modificadas=settings_changed,
        abrir_config=abrir_cfg,
        mensajes_whatsapp=wa_msgs or None,
        errores=errores or None,
    )
