"""Widgets dinámicos en PySide6: Apps/Conexiones, Monitor de PC (CPU/RAM/Batería) y Portapapeles."""

from __future__ import annotations

import ctypes
import os
import re
import shutil
import subprocess
import threading
import webbrowser
from datetime import datetime
from typing import Callable

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from lumi.spotify_tracker import obtener_cancion_spotify, spotify_play_pause

_URL_START_RE = re.compile(r"^(https?://|www\.)", re.IGNORECASE)


# --- MONITOR DE SISTEMA NATIVO WINDOWS (cero dependencias extra) ---

class _FILETIME(ctypes.Structure):
    _fields_ = [("dwLowDateTime", ctypes.c_uint32), ("dwHighDateTime", ctypes.c_uint32)]


class _MEMORYSTATUSEX(ctypes.Structure):
    _fields_ = [
        ("dwLength", ctypes.c_uint32),
        ("dwMemoryLoad", ctypes.c_uint32),
        ("ullTotalPhys", ctypes.c_uint64),
        ("ullAvailPhys", ctypes.c_uint64),
        ("ullTotalPageFile", ctypes.c_uint64),
        ("ullAvailPageFile", ctypes.c_uint64),
        ("ullTotalVirtual", ctypes.c_uint64),
        ("ullAvailVirtual", ctypes.c_uint64),
        ("ullAvailExtendedVirtual", ctypes.c_uint64),
    ]


class _SYSTEM_POWER_STATUS(ctypes.Structure):
    _fields_ = [
        ("ACLineStatus", ctypes.c_ubyte),
        ("BatteryFlag", ctypes.c_ubyte),
        ("BatteryLifePercent", ctypes.c_ubyte),
        ("SystemStatusFlag", ctypes.c_ubyte),
        ("BatteryLifeTime", ctypes.c_uint32),
        ("BatteryFullLifeTime", ctypes.c_uint32),
    ]


class MonitorSistema:
    def __init__(self) -> None:
        self._prev_idle = 0
        self._prev_total = 0
        self._leer_cpu_raw()

    def _leer_cpu_raw(self) -> tuple[int, int]:
        idle, kernel, user = _FILETIME(), _FILETIME(), _FILETIME()
        ctypes.windll.kernel32.GetSystemTimes(
            ctypes.byref(idle), ctypes.byref(kernel), ctypes.byref(user)
        )
        idle_t = (idle.dwHighDateTime << 32) | idle.dwLowDateTime
        kernel_t = (kernel.dwHighDateTime << 32) | kernel.dwLowDateTime
        user_t = (user.dwHighDateTime << 32) | user.dwLowDateTime
        return idle_t, kernel_t + user_t

    def leer_cpu_pct(self) -> int:
        try:
            idle_t, total_t = self._leer_cpu_raw()
            d_idle = idle_t - self._prev_idle
            d_total = total_t - self._prev_total
            self._prev_idle, self._prev_total = idle_t, total_t
            if d_total <= 0:
                return 0
            return max(0, min(100, int(100 * (1.0 - d_idle / d_total))))
        except Exception:
            return 0

    def leer_ram(self) -> tuple[int, float, float]:
        try:
            mem = _MEMORYSTATUSEX()
            mem.dwLength = ctypes.sizeof(_MEMORYSTATUSEX)
            ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(mem))
            total_gb = mem.ullTotalPhys / (1024 ** 3)
            usada_gb = (mem.ullTotalPhys - mem.ullAvailPhys) / (1024 ** 3)
            return int(mem.dwMemoryLoad), usada_gb, total_gb
        except Exception:
            return 0, 0.0, 0.0

    def leer_bateria(self) -> tuple[int | None, bool]:
        try:
            st = _SYSTEM_POWER_STATUS()
            if not ctypes.windll.kernel32.GetSystemPowerStatus(ctypes.byref(st)):
                return None, True
            enchufada = st.ACLineStatus == 1
            if st.BatteryFlag == 128 or st.BatteryLifePercent > 100:
                return None, enchufada
            return int(st.BatteryLifePercent), enchufada
        except Exception:
            return None, True


_OAUTH_URL_RE = re.compile(r"https?://[^\s\"'<>]+")


def _ejecutar_login_google_en_navegador(
    cmd_args: list[str],
    on_status: Callable[[str], None],
) -> None:
    """Ejecuta gcalendar/gmail auth login sin CMD, abre Chrome con el link y mantiene vivo el callback."""
    def _worker():
        on_status("🌐 Abriendo...")
        proc = None
        try:
            creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
            proc = subprocess.Popen(
                cmd_args,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                bufsize=1,
                encoding="utf-8",
                errors="replace",
                creationflags=creationflags,
            )
            abrio_url = False
            if proc.stdout:
                for line in iter(proc.stdout.readline, ""):
                    m = _OAUTH_URL_RE.search(line)
                    if m and not abrio_url:
                        url = m.group(0).rstrip(".,;:)")
                        webbrowser.open(url)
                        abrio_url = True
                        on_status("⏳ Aprobá en Chrome...")
            code = proc.wait(timeout=180)
            if code == 0:
                on_status("✓ Conectado")
            else:
                on_status("⚠️ Reintentar")
        except Exception as e:
            print(f"[OAuth Login Error]: {e}")
            on_status("⚠️ Error")
        finally:
            if proc and proc.poll() is None:
                try:
                    subprocess.run(
                        ["taskkill", "/PID", str(proc.pid), "/T", "/F"],
                        capture_output=True,
                        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                    )
                except Exception:
                    pass

    threading.Thread(target=_worker, daemon=True).start()


def _lanzar_login_consola(comando: str) -> None:
    """Para CLIs interactivas como gh / vercel sin comillas problemáticas."""
    subprocess.Popen(
        ["cmd", "/k", comando],
        creationflags=getattr(subprocess, "CREATE_NEW_CONSOLE", 0),
    )


def detectar_conexiones() -> list[dict]:
    home = os.path.expanduser("~")
    gcal_cmd = shutil.which("gcalendar") or os.path.join(
        home, ".gemini", "config", "plugins", "gcalendar", "skills", "gcalendar", "scripts", "gcalendar.cmd"
    )
    agy_ok = bool(shutil.which("agy")) or os.path.exists(
        os.path.join(home, "AppData", "Local", "agy", "bin", "agy.exe")
    )
    tiene_notion = os.path.exists(os.path.join(home, ".gemini", "antigravity", "mcp", "notion_notion"))
    tiene_vercel = bool(shutil.which("vercel")) or os.path.exists(
        os.path.join(home, ".gemini", "config", "plugins", "vercel-plugin")
    )
    tiene_github = bool(shutil.which("gh"))
    tiene_gcal = bool(gcal_cmd and os.path.exists(gcal_cmd))
    gcal_logueado = os.path.exists(
        os.path.join(home, ".gemini", "antigravity", "plugin_data", "gcalendar", "token.json")
    )
    tiene_supabase = os.path.exists(os.path.join(home, ".gemini", "config", "plugins", "supabase"))

    spotify_exe = os.path.join(home, "AppData", "Roaming", "Spotify", "Spotify.exe")
    tiene_spotify = os.path.exists(spotify_exe) or bool(shutil.which("spotify")) or (obtener_cancion_spotify() is not None)
    cancion_now = obtener_cancion_spotify()

    gcal_args = [gcal_cmd, "auth", "login"] if tiene_gcal else ["gcalendar", "auth", "login"]

    return [
        {
            "nombre": "Antigravity",
            "icono": "⚡",
            "activo": agy_ok,
            "estado_custom": "● Conectado" if agy_ok else "○ No detectado",
            "url": "https://antigravity.google",
            "oauth_args": None,
            "login_cmd": None,
            "acciones": [],
        },
        {
            "nombre": "Workspace",
            "icono": "📅",
            "activo": gcal_logueado or tiene_gcal,
            "estado_custom": "● Calendar OK" if gcal_logueado else ("○ Falta login" if tiene_gcal else "○ Sin plugin"),
            "url": "https://calendar.google.com",
            "oauth_args": gcal_args,
            "login_label": "🔄 Reconectar" if gcal_logueado else "🔑 Conectar",
            "login_cmd": None,
            "acciones": [
                ("Agenda hoy", "¿Qué tengo hoy en mis calendarios?"),
            ],
        },
        {
            "nombre": "Spotify",
            "icono": "🎵",
            "activo": tiene_spotify,
            "estado_custom": "● Sonando" if cancion_now else ("● Conectado" if tiene_spotify else "● Web / App"),
            "url": "spotify:",
            "oauth_args": None,
            "login_cmd": None,
            "custom_btn": ("⏯ Play/Pausa", spotify_play_pause),
            "acciones": [
                ("Poner música", "Abrí Spotify y poné música."),
            ],
        },
        {
            "nombre": "Notion",
            "icono": "📝",
            "activo": tiene_notion,
            "url": "https://www.notion.so",
            "oauth_args": None,
            "login_cmd": None,
            "acciones": [
                ("Páginas", "Buscá mis páginas recientes en Notion y pasame sus links web."),
            ],
        },
        {
            "nombre": "Vercel",
            "icono": "▲",
            "activo": tiene_vercel,
            "url": "https://vercel.com/dashboard",
            "oauth_args": None,
            "login_cmd": "vercel login",
            "acciones": [
                ("Proyectos", "Revisá mis proyectos en Vercel y pasame sus URLs públicas."),
            ],
        },
        {
            "nombre": "GitHub",
            "icono": "🐙",
            "activo": tiene_github,
            "url": "https://github.com",
            "oauth_args": None,
            "login_cmd": "gh auth login",
            "acciones": [
                ("Repos", "Usando gh CLI, listá mis repositorios más recientes con sus links."),
            ],
        },
        {
            "nombre": "Supabase",
            "icono": "🟢",
            "activo": tiene_supabase,
            "url": "https://supabase.com/dashboard",
            "oauth_args": None,
            "login_cmd": None,
            "acciones": [
                ("Proyectos", "Revisá mis proyectos en Supabase y su estado."),
            ],
        },
    ]


class ConexionesWidget(QWidget):
    """Panel de integraciones conectadas con botones rápidos y login OAuth directo en navegador."""

    sig_btn_text = Signal(object, str)

    def __init__(self, on_run_prompt: Callable[[str], None], parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.on_run_prompt = on_run_prompt
        self.sig_btn_text.connect(lambda btn, txt: btn.setText(txt))

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 4, 0, 0)
        layout.setSpacing(6)

        for app in detectar_conexiones():
            card = QWidget()
            card.setObjectName("Card")
            card.setMinimumHeight(42)
            row = QHBoxLayout(card)
            row.setContentsMargins(10, 7, 10, 7)
            row.setSpacing(8)

            lbl_name = QLabel(f"{app['icono']}  {app['nombre']}")
            lbl_name.setObjectName("CardTitle")
            lbl_name.setFixedWidth(96)
            row.addWidget(lbl_name)

            estado_txt = app.get("estado_custom") or ("● Conectado" if app["activo"] else "○ Sin config")
            lbl_status = QLabel(estado_txt)
            lbl_status.setObjectName("StatusOk" if app["activo"] else "StatusMuted")
            lbl_status.setFixedWidth(104)
            row.addWidget(lbl_status)

            row.addStretch()

            if app.get("custom_btn"):
                et_c, fn_c = app["custom_btn"]
                btn_c = QPushButton(et_c)
                btn_c.setObjectName("SubtleBtn")
                btn_c.setCursor(Qt.CursorShape.PointingHandCursor)
                btn_c.clicked.connect(lambda _c=False, f=fn_c: f())
                row.addWidget(btn_c)

            if app.get("oauth_args"):
                btn_login = QPushButton(app.get("login_label", "🔑 Conectar"))
                btn_login.setObjectName("SubtleBtn")
                btn_login.setToolTip("Abre Google en tu navegador y guarda la sesión para Lumi")
                btn_login.setCursor(Qt.CursorShape.PointingHandCursor)
                btn_login.clicked.connect(
                    lambda _c=False, args=app["oauth_args"], b=btn_login: _ejecutar_login_google_en_navegador(
                        args, lambda msg, btn=b: self.sig_btn_text.emit(btn, msg)
                    )
                )
                row.addWidget(btn_login)
            elif app.get("login_cmd"):
                btn_login = QPushButton("🔑 Conectar")
                btn_login.setObjectName("SubtleBtn")
                btn_login.setToolTip("Abrir login de CLI")
                btn_login.setCursor(Qt.CursorShape.PointingHandCursor)
                btn_login.clicked.connect(
                    lambda _c=False, cmd=app["login_cmd"]: _lanzar_login_consola(cmd)
                )
                row.addWidget(btn_login)

            for etiqueta, prompt in app["acciones"]:
                btn = QPushButton(etiqueta)
                btn.setObjectName("AccentChip")
                btn.setCursor(Qt.CursorShape.PointingHandCursor)
                btn.clicked.connect(lambda _c=False, p=prompt: self.on_run_prompt(p))
                row.addWidget(btn)

            btn_web = QPushButton("↗")
            btn_web.setObjectName("IconBtn")
            btn_web.setFixedSize(26, 24)
            btn_web.setCursor(Qt.CursorShape.PointingHandCursor)
            btn_web.setToolTip(f"Abrir {app['url']}")
            btn_web.clicked.connect(lambda _c=False, u=app["url"]: webbrowser.open(u))
            row.addWidget(btn_web)

            layout.addWidget(card)

        layout.addStretch()


class SistemaWidget(QWidget):
    """Monitor de PC (CPU, RAM, Batería y Reloj) en vivo."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.monitor = MonitorSistema()

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 4, 0, 0)
        layout.setSpacing(8)

        # Cabecera reloj + batería
        top = QHBoxLayout()
        self.lbl_hora = QLabel("--:--:--")
        self.lbl_hora.setStyleSheet("font-size: 20px; font-weight: 700; color: #F8FAFC;")
        top.addWidget(self.lbl_hora)

        self.lbl_fecha = QLabel("")
        self.lbl_fecha.setStyleSheet("font-size: 11px; color: #94A3B8; margin-top: 6px;")
        top.addWidget(self.lbl_fecha)
        top.addStretch()

        self.lbl_bat = QLabel("")
        self.lbl_bat.setStyleSheet("font-size: 11px; font-weight: 600; color: #34D399;")
        top.addWidget(self.lbl_bat)
        layout.addLayout(top)

        cpu_card, self.cpu_bar, self.cpu_val = self._crear_tarjeta_barra("CPU", "#FB923C")
        ram_card, self.ram_bar, self.ram_val = self._crear_tarjeta_barra("Memoria RAM", "#F59E0B")
        layout.addWidget(cpu_card)
        layout.addWidget(ram_card)
        layout.addStretch()

        self.actualizar()

    def _crear_tarjeta_barra(self, titulo: str, color: str) -> tuple[QWidget, QProgressBar, QLabel]:
        card = QWidget()
        card.setObjectName("Card")
        v = QVBoxLayout(card)
        v.setContentsMargins(12, 9, 12, 10)
        v.setSpacing(6)

        row = QHBoxLayout()
        lbl = QLabel(titulo)
        lbl.setObjectName("CardTitle")
        row.addWidget(lbl)
        row.addStretch()
        val = QLabel("0%")
        val.setStyleSheet("font-size: 11px; color: #94A3B8;")
        row.addWidget(val)
        v.addLayout(row)

        bar = QProgressBar()
        bar.setRange(0, 100)
        bar.setTextVisible(False)
        bar.setFixedHeight(7)
        bar.setStyleSheet(
            f"QProgressBar {{ background: #0B0E14; border-radius: 3px; border: none; }}"
            f"QProgressBar::chunk {{ background: {color}; border-radius: 3px; }}"
        )
        v.addWidget(bar)
        return card, bar, val

    def actualizar(self) -> None:
        ahora = datetime.now()
        self.lbl_hora.setText(ahora.strftime("%H:%M:%S"))
        self.lbl_fecha.setText(ahora.strftime("%d/%m/%Y"))

        cpu = self.monitor.leer_cpu_pct()
        ram_pct, ram_used, ram_tot = self.monitor.leer_ram()
        bat_pct, enchufada = self.monitor.leer_bateria()

        self.cpu_bar.setValue(cpu)
        self.cpu_val.setText(f"{cpu}%")
        self.ram_bar.setValue(ram_pct)
        self.ram_val.setText(f"{ram_pct}%  ({ram_used:.1f} / {ram_tot:.1f} GB)")

        if bat_pct is None:
            self.lbl_bat.setText("⚡ Corriente")
            self.lbl_bat.setStyleSheet("font-size: 11px; color: #94A3B8;")
        else:
            icono = "⚡" if enchufada else "🔋"
            color = "#34D399" if bat_pct > 25 else "#FB7185"
            self.lbl_bat.setText(f"{icono} {bat_pct}%")
            self.lbl_bat.setStyleSheet(f"font-size: 11px; font-weight: 600; color: {color};")


class PortapapelesWidget(QWidget):
    """Historial del portapapeles con 1 clic para copiar o abrir enlaces."""

    def __init__(self, on_copy: Callable[[str], None], parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.on_copy = on_copy
        self.items: list[str] = []

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 4, 0, 0)

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        self.scroll.setStyleSheet("background: transparent;")

        self.container = QWidget()
        self.container.setStyleSheet("background: transparent;")
        self.list_layout = QVBoxLayout(self.container)
        self.list_layout.setContentsMargins(0, 0, 0, 0)
        self.list_layout.setSpacing(5)
        self.scroll.setWidget(self.container)
        outer.addWidget(self.scroll)

        self._render()

    def registrar(self, texto: str) -> None:
        texto = texto.strip()
        if not texto:
            return
        if self.items and self.items[0] == texto:
            return
        if texto in self.items:
            self.items.remove(texto)
        self.items.insert(0, texto)
        del self.items[10:]
        self._render()

    def _render(self) -> None:
        while self.list_layout.count():
            item = self.list_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

        if not self.items:
            lbl = QLabel("Copiá cualquier texto o link (Ctrl+C) y aparecerá acá.")
            lbl.setStyleSheet("color: #64748B; font-size: 11px; padding: 14px;")
            lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
            self.list_layout.addWidget(lbl)
            self.list_layout.addStretch()
            return

        for texto in self.items[:8]:
            card = QWidget()
            card.setObjectName("Card")
            row = QHBoxLayout(card)
            row.setContentsMargins(10, 6, 8, 6)
            row.setSpacing(6)

            resumen = texto.replace("\n", " ")
            if len(resumen) > 54:
                resumen = resumen[:54] + "..."

            es_url = bool(_URL_START_RE.match(texto))
            lbl = QLabel(("🔗 " if es_url else "📄 ") + resumen)
            lbl.setStyleSheet(f"font-size: 11px; color: {'#60A5FA' if es_url else '#E2E8F0'};")
            row.addWidget(lbl, 1)

            if es_url:
                url = texto if texto.lower().startswith("http") else f"https://{texto}"
                btn_open = QPushButton("Abrir")
                btn_open.setObjectName("AccentChip")
                btn_open.setCursor(Qt.CursorShape.PointingHandCursor)
                btn_open.clicked.connect(lambda _c=False, u=url: webbrowser.open(u))
                row.addWidget(btn_open)

            btn_cp = QPushButton("Copiar")
            btn_cp.setObjectName("SubtleBtn")
            btn_cp.setCursor(Qt.CursorShape.PointingHandCursor)
            btn_cp.clicked.connect(lambda _c=False, t=texto: self.on_copy(t))
            row.addWidget(btn_cp)

            self.list_layout.addWidget(card)

        self.list_layout.addStretch()
