"""Detector nativo de Spotify en Windows (ignora navegadores, series, YouTube, Netflix)."""

from __future__ import annotations

import ctypes
import json
import urllib.parse
import urllib.request
from ctypes import wintypes
from dataclasses import dataclass

_cover_cache: dict[tuple[str, str], bytes] = {}


def obtener_portada_cancion(artista: str, titulo: str) -> bytes | None:
    """Busca la portada del álbum en iTunes Search API (gratis, sin API key) con caché en memoria."""
    clave = (artista.lower().strip(), titulo.lower().strip())
    if clave in _cover_cache:
        return _cover_cache[clave] or None

    query = urllib.parse.quote(f"{artista} {titulo}")
    url = f"https://itunes.apple.com/search?term={query}&media=music&entity=song&limit=1"
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "LumiAssistant/1.0"})
        with urllib.request.urlopen(req, timeout=5) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        results = data.get("results") or []
        if results and results[0].get("artworkUrl100"):
            img_url = results[0]["artworkUrl100"].replace("100x100", "200x200")
            with urllib.request.urlopen(img_url, timeout=6) as img_resp:
                raw = img_resp.read()
            _cover_cache[clave] = raw
            return raw
    except Exception:
        pass
    _cover_cache[clave] = b""
    return None

_user32 = ctypes.windll.user32
_kernel32 = ctypes.windll.kernel32

_PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
_VK_MEDIA_NEXT_TRACK = 0xB0
_VK_MEDIA_PREV_TRACK = 0xB1
_VK_MEDIA_PLAY_PAUSE = 0xB3
_KEYEVENTF_KEYUP = 0x0002

_TITULOS_INACTIVOS = {"", "spotify", "spotify free", "spotify premium", "advertisement"}


@dataclass
class CancionSpotify:
    artista: str
    titulo: str

    @property
    def texto_corto(self) -> str:
        combinado = f"{self.titulo} · {self.artista}"
        return combinado[:28] + "…" if len(combinado) > 29 else combinado

    @property
    def texto_completo(self) -> str:
        return f"{self.titulo} — {self.artista}"


def _nombre_proceso(pid: int) -> str:
    h = _kernel32.OpenProcess(_PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not h:
        return ""
    try:
        buf = ctypes.create_unicode_buffer(512)
        size = wintypes.DWORD(512)
        if _kernel32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(size)):
            ruta = buf.value
            return ruta.rsplit("\\", 1)[-1].lower()
        return ""
    finally:
        _kernel32.CloseHandle(h)


def obtener_cancion_spotify() -> CancionSpotify | None:
    """Devuelve la canción actual SOLO si Spotify.exe está reproduciendo (nunca series/navegadores)."""
    resultado: list[CancionSpotify] = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def _enum_cb(hwnd, _lparam):
        if not _user32.IsWindowVisible(hwnd):
            return True
        length = _user32.GetWindowTextLengthW(hwnd)
        if length <= 0:
            return True
        pid = wintypes.DWORD()
        _user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if _nombre_proceso(pid.value) != "spotify.exe":
            return True

        buf = ctypes.create_unicode_buffer(length + 1)
        _user32.GetWindowTextW(hwnd, buf, length + 1)
        titulo_ventana = buf.value.strip()
        if titulo_ventana.lower() in _TITULOS_INACTIVOS:
            return True

        if " - " in titulo_ventana:
            artista, cancion = titulo_ventana.split(" - ", 1)
            resultado.append(CancionSpotify(artista=artista.strip(), titulo=cancion.strip()))
            return False  # Encontrado
        return True

    try:
        _user32.EnumWindows(_enum_cb, 0)
    except Exception:
        return None
    return resultado[0] if resultado else None


def _pulsar_tecla_media(vk: int) -> None:
    try:
        _user32.keybd_event(vk, 0, 0, 0)
        _user32.keybd_event(vk, 0, _KEYEVENTF_KEYUP, 0)
    except Exception:
        pass


def spotify_play_pause() -> None:
    _pulsar_tecla_media(_VK_MEDIA_PLAY_PAUSE)


def spotify_siguiente() -> None:
    _pulsar_tecla_media(_VK_MEDIA_NEXT_TRACK)


def spotify_anterior() -> None:
    _pulsar_tecla_media(_VK_MEDIA_PREV_TRACK)
