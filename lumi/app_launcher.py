"""Buscador y lanzador universal de cualquier programa o juego instalado en Windows (con verificación real)."""

from __future__ import annotations

import difflib
import json
import os
import re
import shutil
import subprocess
import threading
import unicodedata
import webbrowser
from dataclasses import dataclass

_cache_lock = threading.Lock()
_apps_index: list["AppEntrada"] = []
_index_cargado = False


@dataclass
class AppEntrada:
    nombre: str
    nombre_norm: str
    tipo: str  # "file" | "uwp" | "cmd"
    destino: str


def _norm(texto: str) -> str:
    s = unicodedata.normalize("NFD", texto.lower())
    s = "".join(ch for ch in s if unicodedata.category(ch) != "Mn")
    s = re.sub(r"[^a-z0-9\s]", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def encontrar_chrome() -> str | None:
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


def abrir_en_chrome(url: str | None = None) -> tuple[bool, str]:
    """Abre Google Chrome (o una URL en Chrome) y devuelve (exito, detalle)."""
    chrome = encontrar_chrome()
    try:
        if chrome:
            subprocess.Popen([chrome, url] if url else [chrome])
            return True, f"Google Chrome ({url})" if url else "Google Chrome"
        if url:
            if webbrowser.open(url):
                return True, url
            return False, f"No se pudo abrir el navegador con {url}"
        os.startfile("chrome")
        return True, "Google Chrome"
    except Exception as e:
        if url:
            try:
                webbrowser.open(url)
                return True, url
            except Exception:
                pass
        return False, f"No pude abrir Google Chrome ({e})"


def _escanear_accesos_directos() -> list[AppEntrada]:
    """Escanea Menú Inicio, Escritorio y carpetas de juegos (Epic/Steam/ProgramData)."""
    home = os.path.expanduser("~")
    carpetas = [
        os.path.join(os.environ.get("APPDATA", ""), r"Microsoft\Windows\Start Menu\Programs"),
        os.path.join(os.environ.get("PROGRAMDATA", r"C:\ProgramData"), r"Microsoft\Windows\Start Menu\Programs"),
        os.path.join(home, "Desktop"),
        os.path.join(home, "OneDrive", "Escritorio"),
        os.path.join(home, "OneDrive", "Desktop"),
        r"C:\Users\Public\Desktop",
    ]
    encontrados: list[AppEntrada] = []
    vistos: set[str] = set()

    for base in carpetas:
        if not base or not os.path.isdir(base):
            continue
        for root, _dirs, files in os.walk(base):
            for fname in files:
                low = fname.lower()
                if not low.endswith((".lnk", ".url", ".exe")):
                    continue
                if any(skip in low for skip in ("uninstall", "desinstalar", "readme", "help", "ayuda")):
                    continue
                ruta = os.path.join(root, fname)
                nombre = os.path.splitext(fname)[0].strip()
                nn = _norm(nombre)
                if nn and nn not in vistos:
                    vistos.add(nn)
                    encontrados.append(AppEntrada(nombre=nombre, nombre_norm=nn, tipo="file", destino=ruta))
    return encontrados


def _escanear_start_apps_uwp() -> list[AppEntrada]:
    """Usa Get-StartApps de Windows para detectar apps Store, Xbox, Epic, GeForce NOW, juegos, etc."""
    try:
        creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        res = subprocess.run(
            [
                "powershell",
                "-NoProfile",
                "-Command",
                "Get-StartApps | Select-Object Name, AppID | ConvertTo-Json -Compress",
            ],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            creationflags=creationflags,
            timeout=10,
        )
        if res.returncode != 0 or not res.stdout.strip():
            return []
        data = json.loads(res.stdout)
        if isinstance(data, dict):
            data = [data]
        out: list[AppEntrada] = []
        for item in data:
            nom = str(item.get("Name") or "").strip()
            aid = str(item.get("AppID") or "").strip()
            nn = _norm(nom)
            if nom and aid and nn:
                out.append(AppEntrada(nombre=nom, nombre_norm=nn, tipo="uwp", destino=aid))
        return out
    except Exception as e:
        print(f"[AppLauncher Get-StartApps]: {e}")
        return []


def _entradas_sistema_base() -> list[AppEntrada]:
    base = [
        ("Google Chrome", "chrome", "cmd", "chrome"),
        ("Spotify", "spotify", "cmd", "spotify:"),
        ("Calculadora", "calculadora", "cmd", "calc.exe"),
        ("Calculator", "calculator", "cmd", "calc.exe"),
        ("Bloc de notas", "bloc de notas", "cmd", "notepad.exe"),
        ("Notepad", "notepad", "cmd", "notepad.exe"),
        ("Explorador de archivos", "explorador", "cmd", "explorer.exe"),
        ("Paint", "paint", "cmd", "mspaint.exe"),
        ("Terminal", "terminal", "cmd", "wt.exe" if shutil.which("wt") else "powershell.exe"),
        ("PowerShell", "powershell", "cmd", "powershell.exe"),
        ("Configuración de Windows", "configuracion de windows", "cmd", "ms-settings:"),
        ("Administrador de tareas", "administrador de tareas", "cmd", "taskmgr.exe"),
        ("VS Code", "vs code", "cmd", "code"),
        ("Discord", "discord", "cmd", "discord:"),
        ("Steam", "steam", "cmd", "steam://open/main"),
    ]
    return [AppEntrada(n, nn, t, d) for n, nn, t, d in base]


def refrescar_indice_apps(forzar: bool = False) -> list[AppEntrada]:
    """Construye el índice completo de apps y juegos instalados en Windows."""
    global _apps_index, _index_cargado
    with _cache_lock:
        if _index_cargado and not forzar:
            return list(_apps_index)

    entradas: list[AppEntrada] = []
    # Primero accesos directos (.lnk/.url/.exe), luego Get-StartApps (UWP/juegos/Epic/GeForce), luego base
    entradas.extend(_escanear_accesos_directos())
    entradas.extend(_escanear_start_apps_uwp())
    entradas.extend(_entradas_sistema_base())

    with _cache_lock:
        _apps_index = entradas
        _index_cargado = True
    return list(entradas)


def buscar_app(consulta: str) -> AppEntrada | None:
    """Busca la mejor coincidencia entre todas las apps y juegos instalados."""
    q = _norm(consulta)
    if not q:
        return None

    # Sinónimos comunes
    alias = {
        "navegador": "google chrome",
        "chrome": "google chrome",
        "vscode": "visual studio code",
        "vs code": "visual studio code",
        "geforce": "geforce now",
        "gfn": "geforce now",
        "epic": "epic games launcher",
        "archivos": "explorador",
        "carpeta": "explorador",
    }
    q = alias.get(q, q)

    indice = refrescar_indice_apps(forzar=False)

    # 1. Coincidencia exacta
    for app in indice:
        if app.nombre_norm == q:
            return app

    # 2. Subcadena directa (preferir el nombre más corto y exacto)
    parciales = [app for app in indice if q in app.nombre_norm or app.nombre_norm in q]
    if parciales:
        parciales.sort(key=lambda a: (0 if a.nombre_norm.startswith(q) else 1, len(a.nombre_norm)))
        return parciales[0]

    # 3. Coincidencia difusa (fuzzy) para errores de dictado (ej. "fornite" -> "fortnite", "yifors now" -> "geforce now")
    mejor: AppEntrada | None = None
    mejor_score = 0.0
    for app in indice:
        score = difflib.SequenceMatcher(None, q, app.nombre_norm).ratio()
        if score > mejor_score:
            mejor_score = score
            mejor = app
    if mejor and mejor_score >= 0.68:
        return mejor

    return None


def abrir_app_o_juego(nombre_pedido: str) -> tuple[bool, str]:
    """Busca y ejecuta realmente cualquier app o juego en Windows. Devuelve (exito, mensaje_real)."""
    q = (nombre_pedido or "").strip()
    if not q:
        return False, "No indicaste qué programa abrir."

    # Caso especial Chrome
    if _norm(q) in ("chrome", "google chrome", "navegador"):
        return abrir_en_chrome()

    # Si es una ruta existente en disco
    if os.path.exists(q):
        try:
            os.startfile(q)
            return True, os.path.basename(q)
        except Exception as e:
            return False, f"Encontré {q} pero no pude abrirlo ({e})."

    # Buscar en el índice completo (si no está, refrescar una vez por si se instaló recién)
    app = buscar_app(q)
    if app is None:
        refrescar_indice_apps(forzar=True)
        app = buscar_app(q)

    # Último intento: ejecutable en PATH (ej. "notepad", "calc", "code")
    if app is None:
        en_path = shutil.which(q)
        if en_path:
            try:
                subprocess.Popen([en_path])
                return True, q
            except Exception as e:
                return False, f"No pude iniciar {q} ({e})."
        return False, f"No encontré '{q}' instalado en tu computadora."

    # Ejecutar según el tipo encontrado y verificar que no haya error
    try:
        if app.tipo == "file":
            if not os.path.exists(app.destino):
                return False, f"El acceso directo de '{app.nombre}' ya no existe."
            os.startfile(app.destino)
            return True, app.nombre
        elif app.tipo == "uwp":
            subprocess.Popen(["explorer.exe", f"shell:AppsFolder\\{app.destino}"])
            return True, app.nombre
        elif app.tipo == "cmd":
            if app.destino.endswith(":") or "://" in app.destino:
                os.startfile(app.destino)
                return True, app.nombre
            exe = shutil.which(app.destino)
            if exe:
                subprocess.Popen([exe])
                return True, app.nombre
            # Fallback os.startfile (funciona para calc.exe, notepad.exe, winword, excel, etc.)
            os.startfile(app.destino)
            return True, app.nombre
    except Exception as e:
        return False, f"Intenté abrir '{app.nombre}' pero Windows devolvió un error ({e})."

    return False, f"No pude abrir '{q}'."


def resumen_apps_instaladas(limite: int = 45) -> str:
    """Devuelve una lista corta de programas/juegos instalados para ayudar a la IA a elegir el nombre exacto."""
    indice = refrescar_indice_apps(forzar=False)
    nombres: list[str] = []
    vistos: set[str] = set()
    for app in indice:
        if app.nombre_norm not in vistos and len(app.nombre) <= 32:
            vistos.add(app.nombre_norm)
            nombres.append(app.nombre)
            if len(nombres) >= limite:
                break
    return ", ".join(nombres)
