"""Ventana principal unificada de Lumi: paleta naranja brillante, pastilla grande viva y auto-guardado."""

from __future__ import annotations

import html
import threading
import webbrowser
from datetime import datetime
from typing import Callable

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QAction, QPixmap
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QDialog,
    QFormLayout,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMenu,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSlider,
    QStackedWidget,
    QSystemTrayIcon,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from lumi.island_ui import AudioMeterWidget, crear_icono_lumi, texto_a_html_con_links
from lumi.mascot import LumiMascotWidget
from lumi.settings import (
    COLORES_LUMI,
    MODELOS_ELEVENLABS,
    MODOS_PILL,
    PROVEEDORES_IA,
    TRAJES_LUMI,
    VOCES_DISPONIBLES,
    VOCES_ELEVENLABS_DEFAULT,
    LumiSettings,
    aplicar_inicio_windows,
)
from lumi.voice import hablar, obtener_voces_elevenlabs
from lumi.widgets import ConexionesWidget, PortapapelesWidget, SistemaWidget

HUB_QSS = """
QMainWindow, QWidget#HubRoot {
    background-color: #09090B;
    color: #FFF7ED;
    font-family: "Segoe UI";
    font-size: 12px;
}
QWidget#HeroPill {
    background-color: #131113;
    border: 1.5px solid #EA580C;
    border-radius: 34px;
}
QWidget#SettingsPanel {
    background-color: #111012;
    border: 1px solid #2A1D15;
    border-radius: 18px;
}
QWidget#Card {
    background-color: #181416;
    border: 1px solid #2E1F16;
    border-radius: 12px;
}
QGroupBox {
    background-color: #181416;
    border: 1px solid #2E1F16;
    border-radius: 12px;
    margin-top: 14px;
    padding: 13px;
    font-weight: 600;
    color: #FB923C;
}
QGroupBox::title {
    subcontrol-origin: margin;
    left: 12px;
    padding: 0 6px;
}
QPushButton#NavPill {
    background-color: #181416;
    color: #D6B49B;
    border: 1px solid #2E1F16;
    border-radius: 12px;
    padding: 7px 14px;
    font-family: "Segoe UI Semibold";
    font-size: 12px;
}
QPushButton#NavPill:hover {
    background-color: #271810;
    color: #FFF7ED;
    border-color: #FB923C;
}
QPushButton#NavPill[active="true"] {
    background-color: #EA580C;
    color: #FFFFFF;
    border: 1px solid #FB923C;
}
QPushButton#AccentChip {
    background-color: #EA580C;
    color: #FFF7ED;
    border: 1px solid #FB923C;
    border-radius: 8px;
    padding: 5px 11px;
    font-weight: 600;
    font-size: 11px;
}
QPushButton#AccentChip:hover {
    background-color: #F97316;
    color: #FFFFFF;
}
QPushButton#SubtleBtn, QPushButton#IconBtn {
    background-color: #1E1714;
    color: #FED7AA;
    border: 1px solid #3D2416;
    border-radius: 8px;
    padding: 5px 10px;
    font-size: 11px;
}
QPushButton#SubtleBtn:hover, QPushButton#IconBtn:hover {
    background-color: #331D11;
    color: #FFFFFF;
    border-color: #FB923C;
}
QPushButton#DangerBtn {
    background-color: #261214;
    color: #FCA5A5;
    border: 1px solid #4A1C20;
    border-radius: 10px;
    padding: 6px 12px;
    font-weight: 600;
    font-size: 11px;
}
QPushButton#DangerBtn:hover {
    background-color: #4A1C20;
    color: #FFFFFF;
}
QComboBox, QLineEdit {
    background-color: #0D0C0E;
    color: #FFF7ED;
    border: 1px solid #3B2417;
    border-radius: 8px;
    padding: 6px 10px;
}
QComboBox:focus, QLineEdit:focus {
    border: 1px solid #FB923C;
}
QComboBox QAbstractItemView {
    background-color: #181416;
    color: #FFF7ED;
    selection-background-color: #EA580C;
}
QCheckBox {
    color: #FFEDD5;
    spacing: 8px;
}
QCheckBox::indicator {
    width: 16px;
    height: 16px;
    border-radius: 5px;
    border: 1px solid #59331E;
    background: #0D0C0E;
}
QCheckBox::indicator:checked {
    background: #F97316;
    border-color: #FB923C;
}
QSlider::groove:horizontal {
    height: 6px;
    background: #271C16;
    border-radius: 3px;
}
QSlider::handle:horizontal {
    background: #FB923C;
    border: 2px solid #FFEDD5;
    width: 14px;
    margin: -5px 0;
    border-radius: 8px;
}
QLabel#SectionTitle {
    font-size: 16px;
    font-weight: 700;
    color: #FFF7ED;
}
QLabel#SectionSub {
    font-size: 11px;
    color: #C4A48D;
}
QLabel#CardTitle {
    color: #FFF7ED;
    font-weight: 600;
    font-size: 12px;
}
QLabel#StatusOk {
    color: #FB923C;
    font-weight: 600;
    font-size: 11px;
}
QLabel#StatusMuted {
    color: #8C7568;
    font-size: 11px;
}
QTextBrowser#HistoryBox {
    background-color: #181416;
    color: #FFEDD5;
    border: 1px solid #2E1F16;
    border-radius: 12px;
    padding: 10px;
}
QScrollArea {
    background: transparent;
    border: none;
}
QScrollBar:vertical {
    background: #0E0D0F;
    width: 8px;
    margin: 2px 0 2px 0;
    border-radius: 4px;
}
QScrollBar::handle:vertical {
    background: #4A2816;
    min-height: 28px;
    border-radius: 4px;
}
QScrollBar::handle:vertical:hover {
    background: #EA580C;
}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {
    height: 0px;
}
"""


class WhatsAppQRDialog(QDialog):
    """Ventana liviana para vincular WhatsApp con Lumi escaneando el QR."""

    sig_qr_cargado = Signal(object, str)
    sig_conectado = Signal()

    def __init__(self, wa_bridge, parent=None) -> None:
        super().__init__(parent)
        self.wa = wa_bridge
        self.setWindowTitle("Vincular WhatsApp con Lumi")
        self.setFixedSize(360, 440)
        self.setStyleSheet(
            "QDialog { background-color: #0D0C0E; color: #FFF7ED; font-family: 'Segoe UI'; }"
            "QPushButton { background-color: #EA580C; color: #FFF7ED; border: 1px solid #FB923C; "
            "border-radius: 9px; padding: 7px 12px; font-weight: 600; font-size: 11px; }"
            "QPushButton:hover { background-color: #F97316; }"
            "QPushButton#Subtle { background-color: #1E1714; color: #FED7AA; border: 1px solid #3D2416; }"
            "QPushButton#Subtle:hover { background-color: #331D11; }"
        )

        lay = QVBoxLayout(self)
        lay.setContentsMargins(20, 18, 20, 18)
        lay.setSpacing(10)
        lay.setAlignment(Qt.AlignmentFlag.AlignCenter)

        title = QLabel("💬 Vincular WhatsApp")
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        title.setStyleSheet("font-size: 16px; font-weight: 700; color: #FFF7ED;")
        lay.addWidget(title)

        self.lbl_info = QLabel("Generando código QR...")
        self.lbl_info.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lbl_info.setWordWrap(True)
        self.lbl_info.setStyleSheet("font-size: 11px; color: #FDBA74;")
        lay.addWidget(self.lbl_info)

        self.lbl_qr = QLabel("⏳")
        self.lbl_qr.setFixedSize(240, 240)
        self.lbl_qr.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lbl_qr.setStyleSheet("background-color: #FFFFFF; border-radius: 14px; color: #180C05; font-size: 28px;")
        lay.addWidget(self.lbl_qr, alignment=Qt.AlignmentFlag.AlignCenter)

        hint = QLabel("En tu celu: WhatsApp → ⋮ → Dispositivos vinculados → Vincular dispositivo.\nDespués mandá 'Lumi ...' en tu propio chat.")
        hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        hint.setWordWrap(True)
        hint.setStyleSheet("font-size: 10px; color: #C4A48D;")
        lay.addWidget(hint)

        row = QHBoxLayout()
        btn_ref = QPushButton("🔄 Nuevo QR")
        btn_ref.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_ref.clicked.connect(self._pedir_qr)
        row.addWidget(btn_ref)

        btn_web = QPushButton("🌐 Abrir web")
        btn_web.setObjectName("Subtle")
        btn_web.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_web.clicked.connect(lambda: webbrowser.open("http://127.0.0.1:3741"))
        row.addWidget(btn_web)
        lay.addLayout(row)

        self.sig_qr_cargado.connect(self._mostrar_qr)
        self.sig_conectado.connect(self._on_conectado)

        self._poll_timer = QTimer(self)
        self._poll_timer.setInterval(2500)
        self._poll_timer.timeout.connect(self._chequear_conexion)
        self._poll_timer.start()

        self._pedir_qr()

    def _pedir_qr(self) -> None:
        self.lbl_info.setText("Generando código QR...")

        def _w():
            png, msg = self.wa.obtener_qr_png()
            self.sig_qr_cargado.emit(png, msg)

        threading.Thread(target=_w, daemon=True).start()

    def _mostrar_qr(self, png_bytes, msg: str) -> None:
        self.lbl_info.setText(msg)
        if png_bytes:
            pix = QPixmap()
            if pix.loadFromData(png_bytes):
                self.lbl_qr.setPixmap(
                    pix.scaled(224, 224, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
                )
                return
        if "vinculado" in msg.lower():
            self.lbl_qr.setText("✓")

    def _chequear_conexion(self) -> None:
        def _w():
            if self.wa.esta_conectado():
                self.sig_conectado.emit()

        threading.Thread(target=_w, daemon=True).start()

    def _on_conectado(self) -> None:
        self._poll_timer.stop()
        self.lbl_info.setText("✓ ¡WhatsApp vinculado con Lumi!")
        self.lbl_qr.setText("✓")


class TrajeCardWidget(QWidget):
    """Tarjeta clickeable que muestra la carita real de Lumi usando ese traje/accesorio."""

    clicked = Signal(str)

    def __init__(
        self,
        clave: str,
        nombre: str,
        color_tema: str,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.clave = clave
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedHeight(86)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(6, 5, 6, 6)
        lay.setSpacing(2)
        lay.setAlignment(Qt.AlignmentFlag.AlignCenter)

        self.preview = LumiMascotWidget(
            size=48, color_tema=color_tema, traje=clave, interactivo=False, animado=False
        )
        lay.addWidget(self.preview, alignment=Qt.AlignmentFlag.AlignCenter)

        self.lbl = QLabel(nombre)
        self.lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lbl.setStyleSheet("font-size: 11px; font-weight: 600; color: #FFEDD5; background: transparent; border: none;")
        lay.addWidget(self.lbl)

    def set_color(self, color_tema: str) -> None:
        self.preview.set_apariencia(color_tema, self.clave)

    def set_seleccionado(self, activo: bool) -> None:
        if activo:
            self.setStyleSheet(
                "TrajeCardWidget { background-color: #3A1909; border: 2px solid #FB923C; border-radius: 12px; }"
            )
        else:
            self.setStyleSheet(
                "TrajeCardWidget { background-color: #181416; border: 1px solid #2E1F16; border-radius: 12px; }"
                "TrajeCardWidget:hover { background-color: #261912; border-color: #EA580C; }"
            )

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit(self.clave)
        super().mousePressEvent(event)


class HeroPillWidget(QWidget):
    """Pastilla grande separada arriba en la configuración que replica en vivo a Lumi."""

    def __init__(self, color_tema: str = "naranja", traje: str = "ninguno", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("HeroPill")
        self.setFixedHeight(74)
        self._estado_actual = "idle"

        lay = QHBoxLayout(self)
        lay.setContentsMargins(18, 6, 20, 6)
        lay.setSpacing(14)

        self.mascot = LumiMascotWidget(size=60, color_tema=color_tema, traje=traje, interactivo=True)
        self.mascot.setToolTip("¡Haceme clic!")
        lay.addWidget(self.mascot)

        text_col = QVBoxLayout()
        text_col.setSpacing(1)
        self.lbl_title = QLabel("Lumi")
        self.lbl_title.setStyleSheet("font-size: 16px; font-weight: 700; color: #FFF7ED;")
        text_col.addWidget(self.lbl_title)

        self.lbl_state = QLabel("Listo · Esperando tu voz")
        self.lbl_state.setStyleSheet("font-size: 12px; color: #FDBA74;")
        text_col.addWidget(self.lbl_state)
        lay.addLayout(text_col, 1)

        self.meter = AudioMeterWidget()
        self.meter.hide()
        lay.addWidget(self.meter)

        self.lbl_clock = QLabel(datetime.now().strftime("%H:%M"))
        self.lbl_clock.setStyleSheet("font-size: 15px; font-weight: 700; color: #FB923C;")
        lay.addWidget(self.lbl_clock)

    def enterEvent(self, event) -> None:
        super().enterEvent(event)
        if self._estado_actual == "idle":
            self.mascot.set_estado("hover")

    def leaveEvent(self, event) -> None:
        super().leaveEvent(event)
        self.mascot.set_estado(self._estado_actual)

    def actualizar_estado(self, estado: str, texto: str) -> None:
        self._estado_actual = estado
        self.mascot.set_estado(estado)
        self.lbl_state.setText(texto)
        self.meter.setVisible(estado == "listening")

    def actualizar_nivel_mic(self, nivel: float) -> None:
        self.mascot.set_nivel_mic(nivel)
        self.meter.set_level(nivel)

    def actualizar_reloj(self) -> None:
        self.lbl_clock.setText(datetime.now().strftime("%H:%M"))


class LumiHubWindow(QMainWindow):
    """Ventana unificada con pastilla grande separada arriba y auto-guardado instantáneo."""

    sig_rms = Signal(float)
    sig_eleven_voces = Signal(list, str)
    sig_sync_settings = Signal(object)
    sig_open_front = Signal()

    def __init__(
        self,
        settings: LumiSettings,
        on_save_settings: Callable[[LumiSettings], None],
        on_run_prompt: Callable[[str], None],
        on_open_island: Callable[[], None],
        on_quit_app: Callable[[], None],
        whatsapp_bridge=None,
    ) -> None:
        super().__init__()
        self.settings = settings
        self.on_save_settings = on_save_settings
        self.on_run_prompt = on_run_prompt
        self.on_open_island = on_open_island
        self.on_quit_app = on_quit_app
        self.whatsapp_bridge = whatsapp_bridge
        self._cerrando_app = False
        self._cargando_ui = True
        self._ultimo_clip = ""
        self._historial: list[tuple[str, str, str]] = []

        self.setWindowTitle("Lumi · Configuración y Conexiones")
        self.setWindowIcon(crear_icono_lumi())
        self.resize(780, 640)
        self.setMinimumSize(660, 560)
        self.setStyleSheet(HUB_QSS)

        self.sig_rms.connect(self._actualizar_barra_mic)
        self.sig_eleven_voces.connect(self._on_voces_eleven_cargadas)
        self.sig_sync_settings.connect(self._reflejar_settings_en_ui)
        self.sig_open_front.connect(self.mostrar_al_frente)

        root = QWidget()
        root.setObjectName("HubRoot")
        self.setCentralWidget(root)

        outer_lay = QVBoxLayout(root)
        outer_lay.setContentsMargins(20, 18, 20, 18)
        outer_lay.setSpacing(14)

        # --- 1. PASTILLA GRANDE SEPARADA ARRIBA (HERO PILL) ---
        hero_row = QHBoxLayout()
        hero_row.addStretch()
        self.hero_pill = HeroPillWidget(color_tema=self.settings.lumi_color, traje=self.settings.lumi_traje)
        self.hero_pill.setMinimumWidth(460)
        self.hero_pill.setMaximumWidth(560)
        hero_row.addWidget(self.hero_pill, 1)
        hero_row.addStretch()
        outer_lay.addLayout(hero_row)

        # --- 2. CONTENEDOR SEPARADO DE CONFIGURACIONES ---
        panel = QWidget()
        panel.setObjectName("SettingsPanel")
        panel_lay = QVBoxLayout(panel)
        panel_lay.setContentsMargins(18, 16, 18, 16)
        panel_lay.setSpacing(12)

        # Barra de navegación por pestañas + indicador de auto-guardado + salir
        nav_row = QHBoxLayout()
        nav_row.setSpacing(6)

        self.nav_btns: list[QPushButton] = []
        for idx, titulo in enumerate(
            ("🎨 Personalizar", "🔌 Conexiones", "🎙️ Voz y Hey Lumi", "✨ Pestaña", "📊 PC")
        ):
            btn = QPushButton(titulo)
            btn.setObjectName("NavPill")
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.clicked.connect(lambda _c=False, i=idx: self._seleccionar_pagina(i))
            nav_row.addWidget(btn)
            self.nav_btns.append(btn)

        nav_row.addStretch()

        self.lbl_saved = QLabel("")
        self.lbl_saved.setStyleSheet("color: #FB923C; font-weight: 600; font-size: 11px;")
        nav_row.addWidget(self.lbl_saved)

        btn_quit = QPushButton("Salir")
        btn_quit.setObjectName("DangerBtn")
        btn_quit.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_quit.clicked.connect(self.salir_definitivamente)
        nav_row.addWidget(btn_quit)

        panel_lay.addLayout(nav_row)

        self.pages = QStackedWidget()
        panel_lay.addWidget(self.pages, 1)

        self._construir_pagina_personalizar()
        self._construir_pagina_conexiones()
        self._construir_pagina_voz()
        self._construir_pagina_isla()
        self._construir_pagina_sistema()

        outer_lay.addWidget(panel, 1)

        # System Tray Icon
        self._setup_tray()

        # Timer periódico (reloj de la pastilla grande + PC + portapapeles)
        self._timer = QTimer(self)
        self._timer.setInterval(1200)
        self._timer.timeout.connect(self._tick)
        self._timer.start()

        self._cargando_ui = False
        self._seleccionar_pagina(0)

    def _setup_tray(self) -> None:
        self.tray = QSystemTrayIcon(crear_icono_lumi(), self)
        self.tray.setToolTip("Lumi · Asistente")
        menu = QMenu()

        act_cfg = QAction("⚙️ Abrir Configuración y Conexiones", self)
        act_cfg.triggered.connect(self.mostrar_al_frente)
        menu.addAction(act_cfg)

        act_island = QAction("✨ Abrir pestañita superior", self)
        act_island.triggered.connect(self.on_open_island)
        menu.addAction(act_island)

        menu.addSeparator()
        act_quit = QAction("Salir de Lumi", self)
        act_quit.triggered.connect(self.salir_definitivamente)
        menu.addAction(act_quit)

        self.tray.setContextMenu(menu)
        self.tray.activated.connect(
            lambda reason: self.mostrar_al_frente()
            if reason == QSystemTrayIcon.ActivationReason.Trigger
            else None
        )
        self.tray.show()

    def sincronizar_hero(self, estado: str, texto: str) -> None:
        self.hero_pill.actualizar_estado(estado, texto)

    def sincronizar_nivel_mic(self, nivel: float) -> None:
        self.hero_pill.actualizar_nivel_mic(nivel)

    def _agregar_pagina_con_scroll(self, page: QWidget) -> None:
        """Envuelve cada pestaña en un QScrollArea limpio para que nada se amontone sin maximizar."""
        page.setStyleSheet("background: transparent;")
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setWidget(page)
        self.pages.addWidget(scroll)

    def _construir_pagina_personalizar(self) -> None:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(0, 4, 0, 0)
        lay.setSpacing(12)

        t = QLabel("Personalizá a Lumi")
        t.setObjectName("SectionTitle")
        lay.addWidget(t)

        sub = QLabel(
            "Elegí el color y el traje de Lumi. También podés hacer clic en Lumi arriba para verlo saltar y guiñar el ojo."
        )
        sub.setObjectName("SectionSub")
        sub.setWordWrap(True)
        lay.addWidget(sub)

        # Colores
        grp_col = QGroupBox("Color de Lumi")
        grid_c = QGridLayout(grp_col)
        grid_c.setSpacing(8)
        self._color_btns: dict[str, QPushButton] = {}
        self._color_seleccionado = self.settings.lumi_color

        for idx, (clave, nombre, hex_cuerpo, _borde, _brillo) in enumerate(COLORES_LUMI):
            btn = QPushButton(nombre)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.clicked.connect(lambda _c=False, k=clave: self._elegir_color(k))
            btn.setProperty("hex_color", hex_cuerpo)
            grid_c.addWidget(btn, idx // 3, idx % 3)
            self._color_btns[clave] = btn
        lay.addWidget(grp_col)

        # Trajes / Accesorios con vista previa real de Lumi
        grp_tr = QGroupBox("Trajes y accesorios (tocá para probar)")
        grid_t = QGridLayout(grp_tr)
        grid_t.setSpacing(8)
        self._traje_cards: dict[str, TrajeCardWidget] = {}
        self._traje_seleccionado = self.settings.lumi_traje

        for idx, (clave, nombre) in enumerate(TRAJES_LUMI):
            card = TrajeCardWidget(clave, nombre, self._color_seleccionado)
            card.clicked.connect(self._elegir_traje)
            grid_t.addWidget(card, idx // 4, idx % 4)
            self._traje_cards[clave] = card
        lay.addWidget(grp_tr)

        lay.addStretch()
        self._actualizar_estilos_vestidor()
        self._agregar_pagina_con_scroll(page)

    def _elegir_color(self, clave: str) -> None:
        self._color_seleccionado = clave
        self._actualizar_estilos_vestidor()
        self.hero_pill.mascot.set_apariencia(self._color_seleccionado, self._traje_seleccionado)
        self.hero_pill.mascot.reaccionar_clic()
        self._auto_guardar()

    def _elegir_traje(self, clave: str) -> None:
        self._traje_seleccionado = clave
        self._actualizar_estilos_vestidor()
        self.hero_pill.mascot.set_apariencia(self._color_seleccionado, self._traje_seleccionado)
        self.hero_pill.mascot.reaccionar_clic()
        self._auto_guardar()

    def _actualizar_estilos_vestidor(self) -> None:
        for clave, btn in self._color_btns.items():
            hx = btn.property("hex_color") or "#FB923C"
            if clave == self._color_seleccionado:
                btn.setStyleSheet(
                    f"background-color: {hx}; color: #180C05; border: 2px solid #FFF7ED; "
                    f"border-radius: 10px; padding: 8px 10px; font-weight: 700;"
                )
            else:
                btn.setStyleSheet(
                    f"background-color: #1A1514; color: #FFEDD5; border: 1px solid {hx}; "
                    f"border-radius: 10px; padding: 8px 10px; font-weight: 600;"
                )
        for clave, card in self._traje_cards.items():
            card.set_color(self._color_seleccionado)
            card.set_seleccionado(clave == self._traje_seleccionado)

    def _construir_pagina_conexiones(self) -> None:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(0, 4, 0, 0)
        lay.setSpacing(10)

        t = QLabel("Conexiones")
        t.setObjectName("SectionTitle")
        lay.addWidget(t)

        sub = QLabel(
            "Lumi se conecta automáticamente con Antigravity, Google Workspace (todos tus calendarios), Spotify y tus herramientas."
        )
        sub.setObjectName("SectionSub")
        sub.setWordWrap(True)
        lay.addWidget(sub)

        self.conexiones_widget = ConexionesWidget(on_run_prompt=self.on_run_prompt)
        lay.addWidget(self.conexiones_widget)

        # Tarjeta local de WhatsApp (PC ↔ Teléfono por QR)
        if self.whatsapp_bridge is not None and self.whatsapp_bridge.disponible():
            wa_card = QWidget()
            wa_card.setObjectName("Card")
            wa_card.setMinimumHeight(44)
            wa_row = QHBoxLayout(wa_card)
            wa_row.setContentsMargins(10, 8, 10, 8)
            wa_row.setSpacing(8)

            lbl_wa = QLabel("💬  WhatsApp (Teléfono)")
            lbl_wa.setObjectName("CardTitle")
            wa_row.addWidget(lbl_wa)

            self.lbl_wa_status = QLabel("● Listo para vincular")
            self.lbl_wa_status.setObjectName("StatusOk")
            wa_row.addWidget(self.lbl_wa_status)
            wa_row.addStretch()

            btn_qr = QPushButton("📱 Vincular QR")
            btn_qr.setObjectName("AccentChip")
            btn_qr.setCursor(Qt.CursorShape.PointingHandCursor)
            btn_qr.clicked.connect(self._abrir_qr_whatsapp)
            wa_row.addWidget(btn_qr)

            btn_test_wa = QPushButton("Enviar prueba")
            btn_test_wa.setObjectName("SubtleBtn")
            btn_test_wa.setCursor(Qt.CursorShape.PointingHandCursor)
            btn_test_wa.clicked.connect(self._probar_whatsapp)
            wa_row.addWidget(btn_test_wa)

            lay.addWidget(wa_card)

        grp_ai = QGroupBox("🧠 Cerebro IA independiente (no requiere Antigravity abierto)")
        ai_form = QFormLayout(grp_ai)
        ai_form.setSpacing(7)

        self.cmb_ai_prov = QComboBox()
        for clave, desc, _def_mod, _url in PROVEEDORES_IA:
            self.cmb_ai_prov.addItem(desc, clave)
        idx_ai = self.cmb_ai_prov.findData(self.settings.ai_provider)
        self.cmb_ai_prov.setCurrentIndex(idx_ai if idx_ai >= 0 else 0)
        self.cmb_ai_prov.currentIndexChanged.connect(self._on_ai_prov_cambiado)
        ai_form.addRow("Proveedor:", self.cmb_ai_prov)

        ai_key_row = QHBoxLayout()
        self.txt_ai_key = QLineEdit(self.settings.ai_api_key)
        self.txt_ai_key.setEchoMode(QLineEdit.EchoMode.Password)
        self.txt_ai_key.setPlaceholderText("Pegá tu API Key (se guarda solo en tu PC)")
        self.txt_ai_key.textChanged.connect(self._auto_guardar)
        ai_key_row.addWidget(self.txt_ai_key, 1)

        self.btn_ai_key_link = QPushButton("Obtener Key ↗")
        self.btn_ai_key_link.setObjectName("SubtleBtn")
        self.btn_ai_key_link.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_ai_key_link.clicked.connect(self._abrir_link_ai_key)
        ai_key_row.addWidget(self.btn_ai_key_link)
        ai_form.addRow("API Key:", ai_key_row)

        self.txt_ai_model = QLineEdit(self.settings.ai_model)
        self.txt_ai_model.setPlaceholderText("gemini-2.5-flash / llama-3.3-70b-versatile / gpt-4o-mini")
        self.txt_ai_model.editingFinished.connect(self._auto_guardar)
        ai_form.addRow("Modelo:", self.txt_ai_model)

        self.chk_shared = QCheckBox("Usar servidor compartido si elegís Antigravity CLI")
        self.chk_shared.setChecked(self.settings.usar_servidor_compartido)
        self.chk_shared.toggled.connect(self._auto_guardar)
        ai_form.addRow("", self.chk_shared)

        lay.addWidget(grp_ai)
        lay.addStretch()

        self._agregar_pagina_con_scroll(page)

    def _on_ai_prov_cambiado(self) -> None:
        prov = self.cmb_ai_prov.currentData()
        for clave, _desc, def_mod, _url in PROVEEDORES_IA:
            if clave == prov:
                if not self._cargando_ui:
                    self.txt_ai_model.setText(def_mod)
                break
        self._auto_guardar()

    def _abrir_link_ai_key(self) -> None:
        prov = self.cmb_ai_prov.currentData()
        for clave, _desc, _def_mod, url in PROVEEDORES_IA:
            if clave == prov:
                webbrowser.open(url)
                return

    def _abrir_qr_whatsapp(self) -> None:
        if not self.whatsapp_bridge:
            return
        dlg = WhatsAppQRDialog(self.whatsapp_bridge, self)
        dlg.exec()
        if self.whatsapp_bridge.esta_conectado():
            self.lbl_wa_status.setText("● Conectado")

    def _probar_whatsapp(self) -> None:
        if not self.whatsapp_bridge:
            return
        self.lbl_wa_status.setText("Enviando...")

        def _w():
            ok, msg = self.whatsapp_bridge.enviar_a_mi_telefono(
                "¡Hola! Soy Lumi desde tu PC. Podés mandarme mensajes empezando con 'Lumi' para controlar tu compu."
            )
            QTimer.singleShot(0, lambda: self.lbl_wa_status.setText("● Enviado ✓" if ok else "○ Falta vincular QR"))

        threading.Thread(target=_w, daemon=True).start()

    def _construir_pagina_voz(self) -> None:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(0, 4, 0, 0)
        lay.setSpacing(10)

        grp_voz = QGroupBox("Motor de voz (se guarda automáticamente)")
        vf = QFormLayout(grp_voz)
        vf.setSpacing(8)

        prov_row = QHBoxLayout()
        self.cmb_proveedor = QComboBox()
        self.cmb_proveedor.addItem("ElevenLabs · Voz ultra humana (API Key)", "elevenlabs")
        self.cmb_proveedor.addItem("Edge Neural TTS · Gratis sin API Key", "edge")
        idx_p = self.cmb_proveedor.findData(self.settings.proveedor_voz)
        self.cmb_proveedor.setCurrentIndex(idx_p if idx_p >= 0 else 1)
        self.cmb_proveedor.currentIndexChanged.connect(self._on_proveedor_cambiado)
        prov_row.addWidget(self.cmb_proveedor, 1)

        btn_test = QPushButton("🔊 Probar voz")
        btn_test.setObjectName("AccentChip")
        btn_test.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_test.clicked.connect(self._probar_voz)
        prov_row.addWidget(btn_test)
        vf.addRow("Proveedor:", prov_row)

        # --- ElevenLabs ---
        self.eleven_widget = QWidget()
        el_form = QFormLayout(self.eleven_widget)
        el_form.setContentsMargins(0, 4, 0, 0)
        el_form.setSpacing(7)

        key_row = QHBoxLayout()
        self.txt_eleven_key = QLineEdit(self.settings.elevenlabs_api_key)
        self.txt_eleven_key.setEchoMode(QLineEdit.EchoMode.Password)
        self.txt_eleven_key.setPlaceholderText("Pegá tu sk_... de ElevenLabs")
        self.txt_eleven_key.textChanged.connect(self._auto_guardar)
        key_row.addWidget(self.txt_eleven_key, 1)

        btn_get_key = QPushButton("Obtener Key ↗")
        btn_get_key.setObjectName("SubtleBtn")
        btn_get_key.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_get_key.clicked.connect(lambda: webbrowser.open("https://elevenlabs.io/app/settings/api-keys"))
        key_row.addWidget(btn_get_key)
        el_form.addRow("API Key:", key_row)

        el_voice_row = QHBoxLayout()
        self.cmb_eleven_voz = QComboBox()
        for vid, vname in VOCES_ELEVENLABS_DEFAULT:
            self.cmb_eleven_voz.addItem(vname, vid)
        idx_ev = self.cmb_eleven_voz.findData(self.settings.elevenlabs_voice_id)
        if idx_ev >= 0:
            self.cmb_eleven_voz.setCurrentIndex(idx_ev)
        self.cmb_eleven_voz.currentIndexChanged.connect(self._auto_guardar)
        el_voice_row.addWidget(self.cmb_eleven_voz, 1)

        self.btn_load_voices = QPushButton("🔄 Mis voces")
        self.btn_load_voices.setObjectName("SubtleBtn")
        self.btn_load_voices.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_load_voices.clicked.connect(self._cargar_voces_eleven)
        el_voice_row.addWidget(self.btn_load_voices)
        el_form.addRow("Voz:", el_voice_row)

        self.cmb_eleven_model = QComboBox()
        for mid, mname in MODELOS_ELEVENLABS:
            self.cmb_eleven_model.addItem(mname, mid)
        idx_em = self.cmb_eleven_model.findData(self.settings.elevenlabs_model)
        if idx_em >= 0:
            self.cmb_eleven_model.setCurrentIndex(idx_em)
        self.cmb_eleven_model.currentIndexChanged.connect(self._auto_guardar)
        el_form.addRow("Modelo:", self.cmb_eleven_model)

        self.lbl_eleven_status = QLabel("")
        self.lbl_eleven_status.setStyleSheet("color: #FDBA74; font-size: 11px;")
        el_form.addRow("", self.lbl_eleven_status)
        vf.addRow(self.eleven_widget)

        # --- Edge TTS ---
        self.edge_widget = QWidget()
        ed_form = QFormLayout(self.edge_widget)
        ed_form.setContentsMargins(0, 4, 0, 0)
        ed_form.setSpacing(7)

        self.cmb_voz = QComboBox()
        for codigo, nombre in VOCES_DISPONIBLES:
            self.cmb_voz.addItem(nombre, codigo)
        idx = self.cmb_voz.findData(self.settings.voz_neural)
        if idx >= 0:
            self.cmb_voz.setCurrentIndex(idx)
        self.cmb_voz.currentIndexChanged.connect(self._auto_guardar)
        ed_form.addRow("Voz:", self.cmb_voz)

        vel_row = QHBoxLayout()
        self.sld_vel = QSlider(Qt.Orientation.Horizontal)
        self.sld_vel.setRange(-20, 30)
        self.sld_vel.setValue(self.settings.velocidad_voz)
        self.lbl_vel = QLabel(f"{self.settings.velocidad_voz:+d}%")
        self.lbl_vel.setFixedWidth(44)
        self.sld_vel.valueChanged.connect(self._on_vel_cambiada)
        vel_row.addWidget(self.sld_vel, 1)
        vel_row.addWidget(self.lbl_vel)
        ed_form.addRow("Velocidad:", vel_row)
        vf.addRow(self.edge_widget)

        self.chk_leer = QCheckBox("Leer respuestas en voz alta automáticamente")
        self.chk_leer.setChecked(self.settings.leer_respuestas)
        self.chk_leer.toggled.connect(self._auto_guardar)
        vf.addRow("", self.chk_leer)
        lay.addWidget(grp_voz)

        # --- Activación por voz ("Hey Lumi") ---
        grp_act = QGroupBox("Activación por voz (\"Hey Lumi\") y tecla")
        af = QFormLayout(grp_act)
        af.setSpacing(8)

        self.chk_wake = QCheckBox("Activar escucha continua (\"Hey Lumi, ...\")")
        self.chk_wake.setChecked(self.settings.wake_word_activo)
        self.chk_wake.toggled.connect(self._auto_guardar)
        af.addRow("", self.chk_wake)

        self.txt_wakes = QLineEdit(", ".join(self.settings.wake_words))
        self.txt_wakes.editingFinished.connect(self._auto_guardar)
        af.addRow("Frases clave:", self.txt_wakes)

        sens_row = QHBoxLayout()
        self.sld_sens = QSlider(Qt.Orientation.Horizontal)
        self.sld_sens.setRange(120, 1400)
        self.sld_sens.setValue(self.settings.sensibilidad_mic)
        self.lbl_sens = QLabel(str(self.settings.sensibilidad_mic))
        self.lbl_sens.setFixedWidth(40)
        self.sld_sens.valueChanged.connect(self._on_sens_cambiada)
        sens_row.addWidget(self.sld_sens, 1)
        sens_row.addWidget(self.lbl_sens)
        af.addRow("Umbral mic:", sens_row)

        mic_row = QHBoxLayout()
        self.mic_bar = QProgressBar()
        self.mic_bar.setRange(0, 1400)
        self.mic_bar.setTextVisible(False)
        self.mic_bar.setFixedHeight(8)
        self.mic_bar.setStyleSheet(
            "QProgressBar { background: #0D0C0E; border-radius: 4px; border: none; }"
            "QProgressBar::chunk { background: #FB923C; border-radius: 4px; }"
        )
        self.lbl_mic_rms = QLabel("RMS: 0")
        self.lbl_mic_rms.setStyleSheet("color: #C4A48D; font-size: 11px;")
        self.lbl_mic_rms.setFixedWidth(64)
        mic_row.addWidget(self.mic_bar, 1)
        mic_row.addWidget(self.lbl_mic_rms)
        af.addRow("Tu mic hoy:", mic_row)

        self.cmb_tecla = QComboBox()
        for k in ("F8", "F9", "F10", "F7", "F6", "F12"):
            self.cmb_tecla.addItem(k)
        self.cmb_tecla.setCurrentText(self.settings.tecla_activacion)
        self.cmb_tecla.currentIndexChanged.connect(self._auto_guardar)
        af.addRow("Tecla mantener:", self.cmb_tecla)
        lay.addWidget(grp_act)

        lay.addStretch()
        self._actualizar_visibilidad_proveedor()
        self._agregar_pagina_con_scroll(page)

    def _construir_pagina_isla(self) -> None:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(0, 4, 0, 0)
        lay.setSpacing(10)

        t = QLabel("Pestaña superior (Isla)")
        t.setObjectName("SectionTitle")
        lay.addWidget(t)

        sub = QLabel(
            "Elegí qué querés ver en la pestañita chiquita de arriba en reposo. "
            "Cuando escucha, piensa, habla o suena Spotify, Lumi se adapta sola."
        )
        sub.setObjectName("SectionSub")
        sub.setWordWrap(True)
        lay.addWidget(sub)

        grp = QGroupBox("Apariencia y comportamiento")
        f = QFormLayout(grp)
        f.setSpacing(12)

        self.cmb_modo_pill = QComboBox()
        for clave, desc in MODOS_PILL:
            self.cmb_modo_pill.addItem(desc, clave)
        idx = self.cmb_modo_pill.findData(self.settings.modo_pill)
        if idx >= 0:
            self.cmb_modo_pill.setCurrentIndex(idx)
        self.cmb_modo_pill.currentIndexChanged.connect(self._auto_guardar)
        f.addRow("Mostrar en reposo:", self.cmb_modo_pill)

        self.chk_hover = QCheckBox("Expandir pestaña automáticamente al pasar el mouse")
        self.chk_hover.setChecked(self.settings.hover_para_abrir)
        self.chk_hover.toggled.connect(self._auto_guardar)
        f.addRow("", self.chk_hover)

        self.chk_autostart = QCheckBox("Iniciar Lumi automáticamente al prender Windows")
        self.chk_autostart.setChecked(self.settings.iniciar_con_windows)
        self.chk_autostart.toggled.connect(self._auto_guardar)
        f.addRow("", self.chk_autostart)

        lay.addWidget(grp)
        lay.addStretch()
        self._agregar_pagina_con_scroll(page)

    def _construir_pagina_sistema(self) -> None:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(0, 4, 0, 0)
        lay.setSpacing(10)

        self.sistema_widget = SistemaWidget()
        lay.addWidget(self.sistema_widget)

        grp_clip = QGroupBox("Portapapeles reciente")
        cl = QVBoxLayout(grp_clip)
        self.clip_widget = PortapapelesWidget(on_copy=lambda txt: QApplication.clipboard().setText(txt))
        self.clip_widget.setMaximumHeight(120)
        cl.addWidget(self.clip_widget)
        lay.addWidget(grp_clip)

        grp_hist = QGroupBox("Historial de respuestas de Lumi")
        hl = QVBoxLayout(grp_hist)
        self.hist_browser = QTextBrowser()
        self.hist_browser.setObjectName("HistoryBox")
        self.hist_browser.setOpenExternalLinks(True)
        self.hist_browser.setHtml("<span style='color:#8C7568;'>Todavía no hay consultas en esta sesión.</span>")
        self.hist_browser.setMinimumHeight(140)
        hl.addWidget(self.hist_browser)
        lay.addWidget(grp_hist, 1)

        self._agregar_pagina_con_scroll(page)

    def _on_proveedor_cambiado(self) -> None:
        self._actualizar_visibilidad_proveedor()
        self._auto_guardar()

    def _on_vel_cambiada(self, v: int) -> None:
        self.lbl_vel.setText(f"{v:+d}%")
        self._auto_guardar()

    def _on_sens_cambiada(self, v: int) -> None:
        self.lbl_sens.setText(str(v))
        self._auto_guardar()

    def _actualizar_visibilidad_proveedor(self) -> None:
        es_eleven = self.cmb_proveedor.currentData() == "elevenlabs"
        self.eleven_widget.setVisible(es_eleven)
        self.edge_widget.setVisible(not es_eleven)

    def _actualizar_barra_mic(self, rms: float) -> None:
        if not self.isVisible() or self.isMinimized() or self.pages.currentIndex() != 2:
            return
        val = int(min(1400, rms))
        self.mic_bar.setValue(val)
        self.lbl_mic_rms.setText(f"RMS: {val}")

    def _cargar_voces_eleven(self) -> None:
        key = self.txt_eleven_key.text().strip()
        if not key:
            self.lbl_eleven_status.setText("⚠️ Pegá primero tu API Key de ElevenLabs.")
            return
        self.lbl_eleven_status.setText("Cargando voces...")

        def _worker():
            try:
                voces = obtener_voces_elevenlabs(key)
                self.sig_eleven_voces.emit(voces, f"✓ {len(voces)} voces cargadas")
            except Exception as e:
                self.sig_eleven_voces.emit([], f"⚠️ Error: {e}")

        threading.Thread(target=_worker, daemon=True).start()

    def _on_voces_eleven_cargadas(self, voces: list, msg: str) -> None:
        self.lbl_eleven_status.setText(msg)
        if not voces:
            return
        self._cargando_ui = True
        actual = self.cmb_eleven_voz.currentData()
        self.cmb_eleven_voz.clear()
        for vid, vname in voces:
            self.cmb_eleven_voz.addItem(vname, vid)
        idx = self.cmb_eleven_voz.findData(actual)
        if idx >= 0:
            self.cmb_eleven_voz.setCurrentIndex(idx)
        self._cargando_ui = False
        self._auto_guardar()

    def _seleccionar_pagina(self, idx: int) -> None:
        self.pages.setCurrentIndex(idx)
        for i, btn in enumerate(self.nav_btns):
            btn.setProperty("active", i == idx)
            btn.style().unpolish(btn)
            btn.style().polish(btn)
        if idx == 4:
            self.sistema_widget.actualizar()

    def registrar_historial(self, prompt: str, respuesta: str) -> None:
        hora = datetime.now().strftime("%H:%M")
        self._historial.insert(0, (hora, prompt, respuesta))
        del self._historial[25:]
        bloques = []
        for h, p, r in self._historial:
            bloques.append(
                f"<div style='margin-bottom:10px;'>"
                f"<span style='color:#D6B49B; font-size:11px;'>[{h}] {html.escape(p or 'Consulta')}</span><br>"
                f"{texto_a_html_con_links(r)}</div>"
            )
        self.hist_browser.setHtml("".join(bloques))

    def _construir_settings(self) -> LumiSettings:
        wakes = [w.strip() for w in self.txt_wakes.text().split(",") if w.strip()]
        if not wakes:
            wakes = ["hey lumi", "lumi"]
        return LumiSettings(
            proveedor_voz=self.cmb_proveedor.currentData() or "edge",
            voz_neural=self.cmb_voz.currentData() or "es-AR-ElenaNeural",
            velocidad_voz=self.sld_vel.value(),
            elevenlabs_api_key=self.txt_eleven_key.text().strip(),
            elevenlabs_voice_id=self.cmb_eleven_voz.currentData() or "EXAVITQu4vr4xnSDxMaL",
            elevenlabs_model=self.cmb_eleven_model.currentData() or "eleven_flash_v2_5",
            leer_respuestas=self.chk_leer.isChecked(),
            idioma_stt=self.settings.idioma_stt,
            tecla_activacion=self.cmb_tecla.currentText() or "F8",
            wake_word_activo=self.chk_wake.isChecked(),
            wake_words=wakes,
            sensibilidad_mic=self.sld_sens.value(),
            lumi_color=self._color_seleccionado,
            lumi_traje=self._traje_seleccionado,
            modo_pill=self.cmb_modo_pill.currentData() or "lumi_y_hora",
            hover_para_abrir=self.chk_hover.isChecked(),
            hover_abrir_ms=self.settings.hover_abrir_ms,
            hover_cerrar_ms=self.settings.hover_cerrar_ms,
            iniciar_con_windows=self.chk_autostart.isChecked(),
            ai_provider=self.cmb_ai_prov.currentData() or "gemini",
            ai_api_key=self.txt_ai_key.text().strip(),
            ai_model=self.txt_ai_model.text().strip() or "gemini-2.5-flash",
            ollama_url=self.settings.ollama_url,
            agy_path=self.settings.agy_path,
            usar_servidor_compartido=self.chk_shared.isChecked(),
        )

    def _reflejar_settings_en_ui(self, nueva: LumiSettings) -> None:
        """Sincroniza los controles de Configuración cuando Lumi cambia un ajuste por voz."""
        self._cargando_ui = True
        try:
            self.settings = nueva
            self.chk_wake.setChecked(nueva.wake_word_activo)
            self.chk_hover.setChecked(nueva.hover_para_abrir)
            self.chk_leer.setChecked(nueva.leer_respuestas)
            self.chk_shared.setChecked(nueva.usar_servidor_compartido)
            self.sld_vel.setValue(nueva.velocidad_voz)
            self.lbl_vel.setText(f"{nueva.velocidad_voz:+d}%")
            self.sld_sens.setValue(nueva.sensibilidad_mic)
            self.lbl_sens.setText(str(nueva.sensibilidad_mic))

            idx_p = self.cmb_proveedor.findData(nueva.proveedor_voz)
            if idx_p >= 0:
                self.cmb_proveedor.setCurrentIndex(idx_p)
            self._actualizar_visibilidad_proveedor()

            idx_v = self.cmb_voz.findData(nueva.voz_neural)
            if idx_v >= 0:
                self.cmb_voz.setCurrentIndex(idx_v)

            idx_m = self.cmb_modo_pill.findData(nueva.modo_pill)
            if idx_m >= 0:
                self.cmb_modo_pill.setCurrentIndex(idx_m)

            self._color_seleccionado = nueva.lumi_color
            self._traje_seleccionado = nueva.lumi_traje
            self._actualizar_estilos_vestidor()
            self.hero_pill.mascot.set_apariencia(nueva.lumi_color, nueva.lumi_traje)

            self.lbl_saved.setText("✓ Actualizado por voz")
            QTimer.singleShot(1800, lambda: self.lbl_saved.setText(""))
        finally:
            self._cargando_ui = False

    def _auto_guardar(self, *_args) -> None:
        if self._cargando_ui:
            return
        nuevo = self._construir_settings()
        nuevo.guardar()
        aplicar_inicio_windows(nuevo.iniciar_con_windows)
        self.settings = nuevo
        self.on_save_settings(nuevo)
        self.lbl_saved.setText("✓ Guardado")
        QTimer.singleShot(1300, lambda: self.lbl_saved.setText(""))

    def _probar_voz(self) -> None:
        cfg_tmp = self._construir_settings()
        threading.Thread(
            target=hablar,
            args=("Hola, soy Lumi. Así sueno con esta voz.", cfg_tmp),
            daemon=True,
        ).start()

    def _tick(self) -> None:
        self.hero_pill.actualizar_reloj()
        if self.isVisible() and not self.isMinimized() and self.pages.currentIndex() == 4:
            self.sistema_widget.actualizar()
        clip = QApplication.clipboard().text()
        if clip and clip.strip() and clip != self._ultimo_clip:
            self._ultimo_clip = clip
            self.clip_widget.registrar(clip)

    def mostrar_al_frente(self) -> None:
        self.showNormal()
        self.raise_()
        self.activateWindow()

    def closeEvent(self, event) -> None:
        if not self._cerrando_app:
            # Al tocar X, cierra la ventana y la saca de la barra de tareas (queda en la bandeja del sistema)
            event.ignore()
            self.hide()
        else:
            super().closeEvent(event)

    def salir_definitivamente(self) -> None:
        self._cerrando_app = True
        self.tray.hide()
        self.on_quit_app()
        QApplication.quit()
