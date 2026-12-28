"""Pestañita superior ultra compacta con Lumi protagonista y globo de diálogo al expandirse."""

from __future__ import annotations

import html
import math
import re
import threading
import webbrowser
from datetime import datetime
from typing import Callable

from PySide6.QtCore import QEasingCurve, QPointF, QPropertyAnimation, QRect, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QCursor, QIcon, QPainter, QPainterPath, QPen, QPixmap, QPolygonF
from PySide6.QtWidgets import (
    QApplication,
    QGraphicsDropShadowEffect,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QSizePolicy,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from lumi.agy_client import EnlaceDetectado, extraer_enlaces
from lumi.mascot import LumiMascotWidget
from lumi.settings import LumiSettings
from lumi.spotify_tracker import (
    CancionSpotify,
    obtener_cancion_spotify,
    obtener_portada_cancion,
    spotify_anterior,
    spotify_play_pause,
    spotify_siguiente,
)

_TOKEN_URL_RE = re.compile(
    r"(\[[^\]]+\]\(https?://[^)\s]+\)|https?://[^\s<>()\"'\]]+|www\.[^\s<>()\"'\]]+)",
    re.IGNORECASE,
)

PILL_SIZES = {
    "solo_lumi": (40, 28),
    "solo_hora": (58, 26),
    "lumi_y_hora": (82, 28),
}
SPOTIFY_PILL_W, SPOTIFY_PILL_H = 236, 30
LISTEN_W, LISTEN_H = 216, 36
EXPANDED_W, EXPANDED_H = 472, 224
SHADOW_PAD = 10
TOP_MARGIN = 4

ISLAND_QSS = """
QWidget#IslandFrame {
    background-color: #0B0B0D;
    border: 1px solid #3D2314;
    border-radius: 14px;
}
QWidget#IslandFrame[expanded="true"] {
    border: 1.5px solid #EA580C;
    border-radius: 20px;
}
QLabel#PillClock {
    color: #FFEDD5;
    font-family: "Segoe UI Semibold";
    font-size: 11px;
}
QLabel#PillStatus {
    color: #FFF7ED;
    font-family: "Segoe UI Semibold";
    font-size: 11px;
}
QLabel#HeaderTitle {
    color: #FFF7ED;
    font-family: "Segoe UI Semibold";
    font-size: 12px;
}
QLabel#PromptMeta {
    color: #D6B49B;
    font-size: 10px;
}
QPushButton#IconBtn {
    background-color: #191412;
    color: #FDBA74;
    border: 1px solid #3D2314;
    border-radius: 8px;
    padding: 2px 6px;
    font-size: 11px;
}
QPushButton#IconBtn:hover {
    background-color: #2E1A0E;
    color: #FFF7ED;
    border-color: #FB923C;
}
QPushButton#AccentChip {
    background-color: #EA580C;
    color: #FFF7ED;
    border: 1px solid #FB923C;
    border-radius: 8px;
    padding: 4px 9px;
    font-family: "Segoe UI Semibold";
    font-size: 11px;
}
QPushButton#AccentChip:hover {
    background-color: #F97316;
    color: #FFFFFF;
}
QPushButton#SubtleBtn {
    background-color: #1D1613;
    color: #FED7AA;
    border: 1px solid #3D2314;
    border-radius: 8px;
    padding: 4px 9px;
    font-size: 11px;
}
QPushButton#SubtleBtn:hover {
    background-color: #2E1A0E;
    color: #FFFFFF;
}
QTextBrowser#BubbleText {
    background-color: transparent;
    color: #FFF7ED;
    border: none;
    font-family: "Segoe UI";
    font-size: 12px;
    selection-background-color: #C2410C;
}
QLineEdit#PromptInput {
    background-color: #151214;
    color: #FFF7ED;
    border: 1px solid #3D2314;
    border-radius: 9px;
    padding: 5px 9px;
    font-size: 11px;
}
QLineEdit#PromptInput:focus {
    border: 1px solid #FB923C;
}
"""


def crear_icono_lumi() -> QIcon:
    """Genera el ícono multi-resolución oficial de Lumi (naranja con orejitas y ojos grandes)."""
    icon = QIcon()
    for sz in (16, 24, 32, 48, 64, 128):
        pix = QPixmap(sz, sz)
        pix.fill(Qt.GlobalColor.transparent)
        p = QPainter(pix)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        s = float(sz)
        cx, cy = s / 2.0, s * 0.56
        rx, ry = s * 0.36, s * 0.32

        # Orejitas
        p.setPen(QPen(QColor("#EA580C"), max(0.8, s * 0.03)))
        p.setBrush(QColor("#FB923C"))
        for sign in (-1, 1):
            ear = QPainterPath()
            ear.moveTo(cx + sign * rx * 0.76, cy - ry * 0.18)
            ear.quadTo(cx + sign * rx * 0.62, cy - ry * 1.25, cx + sign * rx * 0.14, cy - ry * 0.76)
            ear.closeSubpath()
            p.drawPath(ear)

        # Cuerpo malvavisco (squircle suave)
        p.drawRoundedRect(QRectF(cx - rx, cy - ry, rx * 2, ry * 2), rx * 0.64, ry * 0.64)

        # Ojos grandes expresivos (sin boca)
        p.setPen(Qt.PenStyle.NoPen)
        ex_dx = rx * 0.36
        ey = cy + ry * 0.02
        for sign in (-1, 1):
            ex = cx + sign * ex_dx
            p.setBrush(QColor("#160A04"))
            p.drawEllipse(QPointF(ex, ey), s * 0.085, s * 0.105)
            p.setBrush(QColor("#FFFFFF"))
            p.drawEllipse(QPointF(ex - s * 0.025, ey - s * 0.032), s * 0.032, s * 0.032)

        p.end()
        icon.addPixmap(pix)
    return icon


class MediaVectorButton(QWidget):
    """Botón multimedia vectorial puro en naranja sin fondo ni emojis (prev | pause | next)."""

    clicked = Signal()

    def __init__(self, tipo: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.tipo = tipo  # "prev" | "pause" | "next"
        self._hover = False
        self.setFixedSize(26, 26)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)

    def enterEvent(self, event) -> None:
        self._hover = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
        self._hover = False
        self.update()
        super().leaveEvent(event)

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit()
        super().mousePressEvent(event)

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        col = QColor("#FFEDD5") if self._hover else QColor("#FB923C")
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(col)

        w, h = float(self.width()), float(self.height())
        cy = h / 2.0

        if self.tipo == "prev":
            # Barra vertical izquierda + triángulo apuntando a la izquierda
            p.drawRoundedRect(QRectF(5.5, cy - 5.5, 2.2, 11.0), 1.0, 1.0)
            tri = QPolygonF([
                QPointF(8.8, cy),
                QPointF(18.5, cy - 5.8),
                QPointF(18.5, cy + 5.8),
            ])
            p.drawPolygon(tri)
        elif self.tipo == "next":
            # Triángulo apuntando a la derecha + barra vertical derecha
            tri = QPolygonF([
                QPointF(17.2, cy),
                QPointF(7.5, cy - 5.8),
                QPointF(7.5, cy + 5.8),
            ])
            p.drawPolygon(tri)
            p.drawRoundedRect(QRectF(18.3, cy - 5.5, 2.2, 11.0), 1.0, 1.0)
        else:
            # Pausa (dos barras redondeadas limpias)
            p.drawRoundedRect(QRectF(8.0, cy - 6.0, 3.2, 12.0), 1.4, 1.4)
            p.drawRoundedRect(QRectF(14.8, cy - 6.0, 3.2, 12.0), 1.4, 1.4)


class AlbumCoverWidget(QWidget):
    """Portada redondeada de la canción (36x36) con fallback vectorial naranja."""

    def __init__(self, size: int = 36, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setFixedSize(size, size)
        self._pixmap: QPixmap | None = None

    def set_image_bytes(self, data: bytes | None) -> None:
        if data:
            pix = QPixmap()
            if pix.loadFromData(data):
                self._pixmap = pix.scaled(
                    self.width(),
                    self.height(),
                    Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                    Qt.TransformationMode.SmoothTransformation,
                )
                self.update()
                return
        self._pixmap = None
        self.update()

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        r = QRectF(0, 0, self.width(), self.height())
        clip = QPainterPath()
        clip.addRoundedRect(r, 8.0, 8.0)
        p.setClipPath(clip)

        if self._pixmap is not None:
            dx = (self.width() - self._pixmap.width()) // 2
            dy = (self.height() - self._pixmap.height()) // 2
            p.drawPixmap(dx, dy, self._pixmap)
        else:
            p.fillRect(r, QColor("#261710"))
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor("#FB923C"))
            # Nota musical vectorial limpia
            p.drawEllipse(QPointF(14, 24), 4.0, 3.2)
            p.drawRoundedRect(QRectF(16.8, 10, 2.2, 14), 1.0, 1.0)
            p.drawRoundedRect(QRectF(16.8, 10, 8.0, 3.0), 1.2, 1.2)


class SpeechBubbleWidget(QWidget):
    """Globo de diálogo estilizado con colita apuntando a Lumi."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self._tail_w = 10

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        tw = self._tail_w
        r = QRectF(tw, 1, self.width() - tw - 1, self.height() - 2)
        rad = 14.0

        path = QPainterPath()
        path.addRoundedRect(r, rad, rad)

        # Colita del globo apuntando a la boca de Lumi (lado izquierdo)
        tail_y = min(r.height() * 0.45, 42.0)
        tail = QPainterPath()
        tail.moveTo(tw + 2, tail_y - 7)
        tail.lineTo(1, tail_y)
        tail.lineTo(tw + 2, tail_y + 7)
        tail.closeSubpath()

        combined = path.united(tail)
        p.setBrush(QColor("#1A1412"))
        p.setPen(QPen(QColor("#5C2D14"), 1.2))
        p.drawPath(combined)


class AudioMeterWidget(QWidget):
    """Ecualizador vivo a 60 FPS que baila claramente con el micrófono."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setFixedSize(58, 22)
        self._target = 0.0
        self._smooth = 0.0
        self._phase = 0.0
        self._timer = QTimer(self)
        self._timer.setInterval(16)
        self._timer.timeout.connect(self._tick)
        self._timer.start()

    def set_level(self, val: float) -> None:
        self._target = max(0.0, min(1.0, val))

    def _tick(self) -> None:
        self._phase += 0.16
        alpha = 0.36 if self._target > self._smooth else 0.15
        self._smooth += (self._target - self._smooth) * alpha
        self.update()

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.setPen(Qt.PenStyle.NoPen)
        bars = 9
        mid = (bars - 1) / 2.0
        for i in range(bars):
            env = max(0.35, 1.0 - abs(i - mid) / (mid + 1.2))
            wave = 0.65 + 0.35 * math.sin(self._phase + i * 0.95)
            h = 3.5 + (self.height() - 5.0) * min(1.0, (0.12 + self._smooth * 1.15) * env * wave)
            x = 2.0 + i * 6.2
            y = (self.height() - h) / 2.0
            col = QColor("#FB923C") if self._smooth > 0.2 else QColor("#EA580C")
            p.setBrush(col)
            p.drawRoundedRect(x, y, 3.8, h, 1.9, 1.9)


def texto_a_html_con_links(texto: str) -> str:
    partes = _TOKEN_URL_RE.split(texto)
    out: list[str] = []
    for parte in partes:
        if not parte:
            continue
        md = re.fullmatch(r"\[([^\]]+)\]\((https?://[^)\s]+)\)", parte)
        if md:
            etiqueta = html.escape(md.group(1))
            url = html.escape(md.group(2).rstrip(".,;:!?"), quote=True)
            out.append(f'<a href="{url}" style="color:#FB923C; text-decoration:underline;">{etiqueta}</a>')
        elif re.fullmatch(r"(https?://[^\s<>()\"'\]]+|www\.[^\s<>()\"'\]]+)", parte, re.IGNORECASE):
            limpia = parte.rstrip(".,;:!?)]}")
            cola = html.escape(parte[len(limpia) :])
            href = limpia if limpia.lower().startswith("http") else f"https://{limpia}"
            out.append(
                f'<a href="{html.escape(href, quote=True)}" style="color:#FB923C; text-decoration:underline;">'
                f"{html.escape(limpia)}</a>{cola}"
            )
        else:
            out.append(html.escape(parte).replace("\n", "<br>"))
    return "".join(out)


class LumiIsland(QWidget):
    """Pestañita superior diminuta que se abre con Lumi grande y globo de diálogo."""

    sig_estado_listo = Signal()
    sig_estado_escuchando = Signal(str)
    sig_nivel_mic = Signal(float)
    sig_estado_pensando = Signal(str)
    sig_hablando = Signal(bool)
    sig_mostrar_respuesta = Signal(str, str)
    sig_sync_hero = Signal(str, str)
    sig_portada_lista = Signal(object)

    def __init__(
        self,
        get_settings: Callable[[], LumiSettings],
        on_submit_text: Callable[[str], None],
        on_repeat_voice: Callable[[str], None],
        on_stop_voice: Callable[[], None],
        on_open_hub: Callable[[], None],
    ) -> None:
        super().__init__()
        self.get_settings = get_settings
        self.on_submit_text = on_submit_text
        self.on_repeat_voice = on_repeat_voice
        self.on_stop_voice = on_stop_voice
        self.on_open_hub = on_open_hub

        self.setWindowTitle("Lumi")
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setStyleSheet(ISLAND_QSS)
        self.setMinimumSize(0, 0)

        self.modo = "pill"
        self.fijada = False
        self.hablando = False
        self.ultimo_prompt = ""
        self.ultima_respuesta = ""
        self.ultimos_enlaces: list[EnlaceDetectado] = []
        self._cancion_spotify: CancionSpotify | None = None
        self._anim_dots = 0
        self._thinking_base = "Pensando"

        cfg = self.get_settings()

        root_lay = QVBoxLayout(self)
        root_lay.setContentsMargins(SHADOW_PAD, 2, SHADOW_PAD, SHADOW_PAD)
        root_lay.setSpacing(0)

        self.frame = QWidget()
        self.frame.setObjectName("IslandFrame")
        self.frame.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Ignored)
        shadow = QGraphicsDropShadowEffect(self.frame)
        shadow.setBlurRadius(18)
        shadow.setOffset(0, 5)
        shadow.setColor(QColor(0, 0, 0, 175))
        self.frame.setGraphicsEffect(shadow)
        root_lay.addWidget(self.frame)

        frame_lay = QVBoxLayout(self.frame)
        frame_lay.setContentsMargins(0, 0, 0, 0)
        frame_lay.setSpacing(0)

        # --- VISTA 1: PÍLDORA DIMINUTA ---
        self.pill_widget = QWidget()
        self.pill_widget.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Ignored)
        pill_lay = QHBoxLayout(self.pill_widget)
        pill_lay.setAlignment(Qt.AlignmentFlag.AlignCenter)
        pill_lay.setContentsMargins(7, 2, 9, 2)
        pill_lay.setSpacing(6)

        self.pill_mascot = LumiMascotWidget(
            size=22, color_tema=cfg.lumi_color, traje=cfg.lumi_traje, interactivo=False
        )
        pill_lay.addWidget(self.pill_mascot)

        self.pill_status = QLabel("")
        self.pill_status.setObjectName("PillStatus")
        self.pill_status.hide()
        pill_lay.addWidget(self.pill_status)

        self.audio_meter = AudioMeterWidget()
        self.audio_meter.hide()
        pill_lay.addWidget(self.audio_meter)

        self.pill_clock = QLabel(datetime.now().strftime("%H:%M"))
        self.pill_clock.setObjectName("PillClock")
        pill_lay.addWidget(self.pill_clock)

        frame_lay.addWidget(self.pill_widget)

        # --- VISTA 2: TARJETA EXPANDIDA CON LUMI PROTAGONISTA + GLOBO DE DIÁLOGO ---
        self.exp_widget = QWidget()
        self.exp_widget.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Ignored)
        exp_lay = QVBoxLayout(self.exp_widget)
        exp_lay.setContentsMargins(12, 8, 12, 10)
        exp_lay.setSpacing(8)

        # Barra superior minimalista
        header = QHBoxLayout()
        header.setSpacing(6)

        self.lbl_header = QLabel("✨ Lumi")
        self.lbl_header.setObjectName("HeaderTitle")
        header.addWidget(self.lbl_header)

        self.lbl_prompt = QLabel("")
        self.lbl_prompt.setObjectName("PromptMeta")
        header.addWidget(self.lbl_prompt, 1)

        self.btn_voz = QPushButton("🔊")
        self.btn_voz.setObjectName("IconBtn")
        self.btn_voz.setToolTip("Repetir / Silenciar")
        self.btn_voz.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_voz.clicked.connect(self._accion_voz)
        header.addWidget(self.btn_voz)

        self.btn_cfg = QPushButton("⚙️ Config")
        self.btn_cfg.setObjectName("IconBtn")
        self.btn_cfg.setToolTip("Abrir Configuración, Trajes y Conexiones")
        self.btn_cfg.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_cfg.clicked.connect(self.on_open_hub)
        header.addWidget(self.btn_cfg)

        self.btn_pin = QPushButton("📌")
        self.btn_pin.setObjectName("IconBtn")
        self.btn_pin.setToolTip("Fijar abierta")
        self.btn_pin.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_pin.clicked.connect(self._toggle_pin)
        header.addWidget(self.btn_pin)

        exp_lay.addLayout(header)

        # Escenario principal: Lumi GRANDE a la izquierda + Globo de diálogo a la derecha
        stage_row = QHBoxLayout()
        stage_row.setSpacing(6)

        lumi_col = QVBoxLayout()
        lumi_col.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lumi_col.setSpacing(2)

        self.header_mascot = LumiMascotWidget(
            size=88, color_tema=cfg.lumi_color, traje=cfg.lumi_traje, interactivo=True
        )
        self.header_mascot.setToolTip("¡Haceme clic!")
        lumi_col.addWidget(self.header_mascot, alignment=Qt.AlignmentFlag.AlignCenter)

        stage_row.addLayout(lumi_col)

        # Globo de diálogo
        self.bubble = SpeechBubbleWidget()
        bubble_lay = QVBoxLayout(self.bubble)
        bubble_lay.setContentsMargins(18, 9, 10, 9)
        bubble_lay.setSpacing(5)

        self.response_view = QTextBrowser()
        self.response_view.setObjectName("BubbleText")
        self.response_view.setOpenExternalLinks(True)
        self.response_view.setHtml(
            "<span style='color:#FED7AA;'>¡Hola! Soy <b>Lumi</b>. Tocame para saludar, mantené <b>F8</b> o escribime abajo.</span>"
        )
        bubble_lay.addWidget(self.response_view, 1)

        self.links_container = QWidget()
        self.links_lay = QVBoxLayout(self.links_container)
        self.links_lay.setContentsMargins(0, 0, 0, 0)
        self.links_lay.setSpacing(4)
        self.links_container.hide()
        bubble_lay.addWidget(self.links_container)

        stage_row.addWidget(self.bubble, 1)
        exp_lay.addLayout(stage_row, 1)

        # Píldora dinámica de Spotify debajo de Lumi (portada + título/artista + controles naranjas sin fondo)
        self.spotify_bar = QWidget()
        self.spotify_bar.setStyleSheet(
            "background-color: #151214; border: 1px solid #3D2314; border-radius: 14px;"
        )
        sp_lay = QHBoxLayout(self.spotify_bar)
        sp_lay.setContentsMargins(8, 6, 10, 6)
        sp_lay.setSpacing(10)

        self.album_cover = AlbumCoverWidget(size=36)
        sp_lay.addWidget(self.album_cover)

        sp_txt_col = QVBoxLayout()
        sp_txt_col.setContentsMargins(0, 0, 0, 0)
        sp_txt_col.setSpacing(1)
        self.lbl_spotify_title = QLabel("Canción")
        self.lbl_spotify_title.setStyleSheet(
            "color: #FFF7ED; font-family: 'Segoe UI Semibold'; font-size: 12px; border: none; background: transparent;"
        )
        self.lbl_spotify_artist = QLabel("Artista")
        self.lbl_spotify_artist.setStyleSheet(
            "color: #D6B49B; font-size: 10px; border: none; background: transparent;"
        )
        sp_txt_col.addWidget(self.lbl_spotify_title)
        sp_txt_col.addWidget(self.lbl_spotify_artist)
        sp_lay.addLayout(sp_txt_col, 1)

        for tipo, fn in (("prev", spotify_anterior), ("pause", spotify_play_pause), ("next", spotify_siguiente)):
            btn_m = MediaVectorButton(tipo)
            btn_m.clicked.connect(fn)
            sp_lay.addWidget(btn_m)

        self.spotify_bar.hide()
        exp_lay.addWidget(self.spotify_bar)

        # Input compacto
        foot = QHBoxLayout()
        foot.setSpacing(5)
        self.input_edit = QLineEdit()
        self.input_edit.setObjectName("PromptInput")
        self.input_edit.setPlaceholderText("Escribile a Lumi o mantené F8...")
        self.input_edit.returnPressed.connect(self._enviar_texto)
        self.input_edit.textChanged.connect(self._on_escribiendo)
        foot.addWidget(self.input_edit, 1)

        self.btn_send = QPushButton("Enviar")
        self.btn_send.setObjectName("AccentChip")
        self.btn_send.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_send.clicked.connect(self._enviar_texto)
        foot.addWidget(self.btn_send)

        self.btn_copy = QPushButton("Copiar")
        self.btn_copy.setObjectName("SubtleBtn")
        self.btn_copy.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_copy.clicked.connect(self._copiar_respuesta)
        foot.addWidget(self.btn_copy)

        exp_lay.addLayout(foot)

        self.exp_widget.hide()
        frame_lay.addWidget(self.exp_widget)

        # Animación suave y relajada centrada (60 FPS)
        self._geo_anim = QPropertyAnimation(self, b"geometry")
        self._geo_anim.setDuration(300)
        self._geo_anim.setEasingCurve(QEasingCurve.Type.OutCubic)

        self._hover_open_timer = QTimer(self)
        self._hover_open_timer.setSingleShot(True)
        self._hover_open_timer.timeout.connect(self._abrir_por_hover)

        self._hover_close_timer = QTimer(self)
        self._hover_close_timer.setSingleShot(True)
        self._hover_close_timer.timeout.connect(self._cerrar_por_hover)

        self._thinking_timer = QTimer(self)
        self._thinking_timer.setInterval(350)
        self._thinking_timer.timeout.connect(self._tick_thinking)

        self._clock_timer = QTimer(self)
        self._clock_timer.setInterval(1000)
        self._clock_timer.timeout.connect(self._tick_reloj)
        self._clock_timer.start()

        # Señales thread-safe
        self.sig_estado_listo.connect(self._on_estado_listo)
        self.sig_estado_escuchando.connect(self._on_estado_escuchando)
        self.sig_nivel_mic.connect(self._on_nivel_mic)
        self.sig_estado_pensando.connect(self._on_estado_pensando)
        self.sig_hablando.connect(self._on_hablando)
        self.sig_mostrar_respuesta.connect(self._on_mostrar_respuesta)
        self.sig_portada_lista.connect(self.album_cover.set_image_bytes)

        self.aplicar_preferencias_pill(animar=False)

    def _rect_centrado(self, content_w: int, content_h: int) -> QRect:
        screen = QApplication.primaryScreen()
        geo = screen.availableGeometry() if screen else QRect(0, 0, 1920, 1080)
        total_w = content_w + SHADOW_PAD * 2
        total_h = content_h + SHADOW_PAD + 2
        x = geo.x() + (geo.width() - total_w) // 2
        y = geo.y() + TOP_MARGIN
        return QRect(x, y, total_w, total_h)

    def _animar_a(self, content_w: int, content_h: int, duracion: int = 300) -> None:
        destino = self._rect_centrado(content_w, content_h)
        if duracion <= 0:
            self._geo_anim.stop()
            self.setGeometry(destino)
            return
        if self.geometry() == destino:
            return
        self._geo_anim.stop()
        self._geo_anim.setDuration(duracion)
        self._geo_anim.setStartValue(self.geometry())
        self._geo_anim.setEndValue(destino)
        self._geo_anim.start()

    def _set_mascot(self, estado: str, texto: str = "") -> None:
        self.pill_mascot.set_estado(estado)
        self.header_mascot.set_estado(estado)
        if not texto:
            etiquetas = {
                "idle": f"Listo · {datetime.now().strftime('%H:%M')}",
                "hover": "¡Hola! Pasá a charlar",
                "listening": "Te estoy escuchando...",
                "typing": "Leyendo lo que escribís...",
                "thinking": "Pensando...",
                "speaking": "Hablando...",
                "music": f"🎵 {self._cancion_spotify.texto_completo}" if self._cancion_spotify else "🎵 Escuchando música",
                "error": "Hubo un aviso",
            }
            texto = etiquetas.get(estado, "Lumi")
        if self._cancion_spotify is not None and estado == "idle":
            estado = "music"
            self.pill_mascot.set_estado("music")
            self.header_mascot.set_estado("music")
            texto = f"🎵 {self._cancion_spotify.texto_completo}"
        self.sig_sync_hero.emit(estado, texto)

    def _on_escribiendo(self, texto: str) -> None:
        if self.hablando or self.modo in ("listening", "thinking"):
            return
        if texto.strip():
            prog = min(1.0, len(texto) / 36.0)
            self.header_mascot.set_typing_progress(prog)
            self._set_mascot("typing")
        else:
            self._set_mascot("music" if self._cancion_spotify else "idle")

    def _set_frame_expanded_style(self, expanded: bool) -> None:
        self.frame.setProperty("expanded", expanded)
        self.frame.style().unpolish(self.frame)
        self.frame.style().polish(self.frame)

    def aplicar_preferencias_pill(self, animar: bool = True) -> None:
        """Actualiza color, traje y modo de la pestañita según settings."""
        cfg = self.get_settings()
        self.pill_mascot.set_apariencia(cfg.lumi_color, cfg.lumi_traje)
        self.header_mascot.set_apariencia(cfg.lumi_color, cfg.lumi_traje)

        if self.modo != "pill":
            return

        self.exp_widget.hide()
        self.pill_widget.show()
        self.pill_status.hide()
        self.audio_meter.hide()
        self._set_frame_expanded_style(False)

        modo_p = cfg.modo_pill
        if self._cancion_spotify is not None and not self.hablando:
            self.pill_mascot.show()
            self.pill_clock.hide()
            self.pill_status.setText(f"🎵 {self._cancion_spotify.texto_corto}")
            self.pill_status.setStyleSheet("color: #4ADE80; font-family: 'Segoe UI Semibold'; font-size: 11px;")
            self.pill_status.show()
            self._set_mascot("music")
            w, h = SPOTIFY_PILL_W, SPOTIFY_PILL_H
        elif self.hablando:
            self.pill_status.setStyleSheet("")
            self.pill_mascot.show()
            self.pill_clock.setVisible(modo_p != "solo_lumi")
            w, h = PILL_SIZES["lumi_y_hora" if modo_p != "solo_lumi" else "solo_lumi"]
        elif modo_p == "solo_lumi":
            self.pill_status.setStyleSheet("")
            self.pill_mascot.show()
            self.pill_clock.hide()
            w, h = PILL_SIZES["solo_lumi"]
        elif modo_p == "solo_hora":
            self.pill_status.setStyleSheet("")
            self.pill_mascot.hide()
            self.pill_clock.show()
            w, h = PILL_SIZES["solo_hora"]
        else:
            self.pill_status.setStyleSheet("")
            self.pill_mascot.show()
            self.pill_clock.show()
            w, h = PILL_SIZES["lumi_y_hora"]

        self._animar_a(w, h, duracion=270 if animar else 0)

    def _mouse_dentro(self) -> bool:
        return self.geometry().adjusted(-8, -6, 8, 8).contains(QCursor.pos())

    def enterEvent(self, event) -> None:
        super().enterEvent(event)
        self._hover_close_timer.stop()
        cfg = self.get_settings()
        if self.modo == "pill":
            self._set_mascot("hover")
            if cfg.hover_para_abrir:
                self._hover_open_timer.start(cfg.hover_abrir_ms)

    def leaveEvent(self, event) -> None:
        super().leaveEvent(event)
        self._hover_open_timer.stop()
        if self.modo == "pill":
            self._set_mascot("speaking" if self.hablando else "idle")
        elif self.modo == "expanded" and not self.fijada:
            cfg = self.get_settings()
            self._hover_close_timer.start(cfg.hover_cerrar_ms)

    def mousePressEvent(self, event) -> None:
        if self.modo == "pill" and event.button() == Qt.MouseButton.LeftButton:
            self.header_mascot.reaccionar_clic()
            self.expandir(por_clic=True)
        super().mousePressEvent(event)

    def keyPressEvent(self, event) -> None:
        if event.key() == Qt.Key.Key_Escape:
            self.colapsar(forzar=True)
        super().keyPressEvent(event)

    def _abrir_por_hover(self) -> None:
        if self.modo == "pill" and self._mouse_dentro():
            self.expandir(por_clic=False)

    def _cerrar_por_hover(self) -> None:
        if self.modo != "expanded" or self.fijada:
            return
        if self._mouse_dentro():
            return
        if self.input_edit.hasFocus() and self.input_edit.text().strip():
            return
        self.colapsar(forzar=False)

    def _toggle_pin(self) -> None:
        self.fijada = not self.fijada
        self.btn_pin.setText("📍" if self.fijada else "📌")

    def expandir(self, por_clic: bool = False) -> None:
        self._hover_open_timer.stop()
        self._hover_close_timer.stop()
        self._thinking_timer.stop()
        self.modo = "expanded"
        self.pill_widget.hide()
        self.exp_widget.show()
        self._set_frame_expanded_style(True)
        if not self.hablando:
            self._set_mascot("hover" if not por_clic else "idle")
        extra_h = min(92, len(self.ultimos_enlaces) * 32)
        if self._cancion_spotify is not None:
            extra_h += 54
        self._animar_a(EXPANDED_W, EXPANDED_H + extra_h, duracion=300)

    def colapsar(self, forzar: bool = False) -> None:
        self._hover_open_timer.stop()
        self._hover_close_timer.stop()
        self._thinking_timer.stop()
        if forzar:
            self.fijada = False
            self.btn_pin.setText("📌")
        self.modo = "pill"
        self._set_mascot("speaking" if self.hablando else "idle")
        self.aplicar_preferencias_pill(animar=True)

    def _on_estado_listo(self) -> None:
        self._thinking_timer.stop()
        self._set_mascot("speaking" if self.hablando else "idle")
        self.aplicar_preferencias_pill(animar=True)

    def _on_estado_escuchando(self, etiqueta: str) -> None:
        self._hover_open_timer.stop()
        self._hover_close_timer.stop()
        self._thinking_timer.stop()
        self.modo = "listening"
        self.exp_widget.hide()
        self.pill_widget.show()
        self.pill_mascot.show()
        self.pill_clock.hide()
        self.pill_status.setStyleSheet("")
        self.pill_status.setText(etiqueta)
        self.pill_status.show()
        self.audio_meter.show()
        self._set_frame_expanded_style(False)
        self._set_mascot("listening", etiqueta)
        self._animar_a(LISTEN_W, LISTEN_H, duracion=250)

    def _on_nivel_mic(self, nivel: float) -> None:
        self.pill_mascot.set_nivel_mic(nivel)
        self.header_mascot.set_nivel_mic(nivel)
        self.audio_meter.set_level(nivel)

    def _on_estado_pensando(self, etiqueta: str) -> None:
        self._hover_open_timer.stop()
        self._hover_close_timer.stop()
        self.modo = "thinking"
        self._thinking_base = etiqueta
        self._anim_dots = 0
        self.exp_widget.hide()
        self.pill_widget.show()
        self.pill_mascot.show()
        self.audio_meter.hide()
        self.pill_clock.hide()
        self.pill_status.setStyleSheet("")
        self.pill_status.setText(f"{etiqueta}...")
        self.pill_status.show()
        self._set_frame_expanded_style(False)
        self._set_mascot("thinking", f"{etiqueta}...")
        self._animar_a(LISTEN_W - 18, LISTEN_H, duracion=250)
        self._thinking_timer.start()

    def _tick_thinking(self) -> None:
        if self.modo != "thinking":
            self._thinking_timer.stop()
            return
        self._anim_dots = (self._anim_dots + 1) % 3
        self.pill_status.setText(f"{self._thinking_base}{'.' * (self._anim_dots + 1)}")

    def _on_hablando(self, activo: bool) -> None:
        self.hablando = activo
        self.btn_voz.setText("⏹" if activo else "🔊")
        if activo:
            self._set_mascot("speaking")
        elif self.modo in ("pill", "expanded"):
            self._set_mascot("idle")
        if self.modo == "pill":
            self.aplicar_preferencias_pill(animar=True)

    def _on_mostrar_respuesta(self, prompt: str, respuesta: str) -> None:
        self._thinking_timer.stop()
        self.ultimo_prompt = prompt
        self.ultima_respuesta = respuesta
        self.ultimos_enlaces = extraer_enlaces(respuesta)

        self.lbl_prompt.setText(f"· {prompt[:40]}" if prompt else "")
        cuerpo_html = ""
        if prompt:
            cuerpo_html += f"<div style='color:#D6B49B; font-size:11px; margin-bottom:5px;'><b>Vos:</b> {html.escape(prompt)}</div>"
        cuerpo_html += f"<div>{texto_a_html_con_links(respuesta)}</div>"
        self.response_view.setHtml(cuerpo_html)

        while self.links_lay.count():
            item = self.links_lay.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

        if self.ultimos_enlaces:
            self.links_container.show()
            for enlace in self.ultimos_enlaces[:2]:
                row_w = QWidget()
                row = QHBoxLayout(row_w)
                row.setContentsMargins(0, 0, 0, 0)
                row.setSpacing(5)

                btn_open = QPushButton(f"🔗  Abrir {enlace.etiqueta}")
                btn_open.setObjectName("AccentChip")
                btn_open.setCursor(Qt.CursorShape.PointingHandCursor)
                btn_open.clicked.connect(lambda _c=False, u=enlace.url: webbrowser.open(u))
                row.addWidget(btn_open, 1)

                btn_cp = QPushButton("Copiar")
                btn_cp.setObjectName("SubtleBtn")
                btn_cp.setCursor(Qt.CursorShape.PointingHandCursor)
                btn_cp.clicked.connect(lambda _c=False, u=enlace.url: QApplication.clipboard().setText(u))
                row.addWidget(btn_cp)

                self.links_lay.addWidget(row_w)
        else:
            self.links_container.hide()

        # No abrir en grande automáticamente si el usuario no tiene la isla abierta
        if self.modo == "expanded":
            extra_h = min(92, len(self.ultimos_enlaces) * 32)
            if self._cancion_spotify is not None:
                extra_h += 54
            self._animar_a(EXPANDED_W, EXPANDED_H + extra_h, duracion=260)
        else:
            self.colapsar(forzar=False)

    def _accion_voz(self) -> None:
        if self.hablando:
            self.on_stop_voice()
        elif self.ultima_respuesta:
            self.on_repeat_voice(self.ultima_respuesta)

    def _enviar_texto(self) -> None:
        texto = self.input_edit.text().strip()
        if not texto:
            return
        self.input_edit.clear()
        self.on_submit_text(texto)

    def _copiar_respuesta(self) -> None:
        if not self.ultima_respuesta:
            return
        QApplication.clipboard().setText(self.ultima_respuesta)
        self.btn_copy.setText("✓")
        QTimer.singleShot(1200, lambda: self.btn_copy.setText("Copiar"))

    def _tick_reloj(self) -> None:
        self.pill_clock.setText(datetime.now().strftime("%H:%M"))
        cancion = obtener_cancion_spotify()
        cambio = (
            (cancion is None) != (self._cancion_spotify is None)
            or (cancion is not None and self._cancion_spotify is not None and cancion != self._cancion_spotify)
        )
        if cambio:
            self._cancion_spotify = cancion
            if cancion is not None:
                tit = cancion.titulo if len(cancion.titulo) <= 30 else cancion.titulo[:29] + "…"
                art = cancion.artista if len(cancion.artista) <= 34 else cancion.artista[:33] + "…"
                self.lbl_spotify_title.setText(tit)
                self.lbl_spotify_artist.setText(art)
                self.album_cover.set_image_bytes(None)
                self.spotify_bar.show()

                # Descargar portada de álbum en segundo plano sin trabar la UI
                def _cargar_portada(a=cancion.artista, t=cancion.titulo):
                    raw = obtener_portada_cancion(a, t)
                    self.sig_portada_lista.emit(raw)

                threading.Thread(target=_cargar_portada, daemon=True).start()

                if self.modo in ("pill", "expanded") and not self.hablando and not self.input_edit.text().strip():
                    self._set_mascot("music")
            else:
                self.spotify_bar.hide()
                self.album_cover.set_image_bytes(None)
                if self.modo in ("pill", "expanded") and not self.hablando and not self.input_edit.text().strip():
                    self._set_mascot("idle")

            if self.modo == "pill":
                self.aplicar_preferencias_pill(animar=True)
            elif self.modo == "expanded":
                extra_h = min(92, len(self.ultimos_enlaces) * 32) + (54 if cancion else 0)
                self._animar_a(EXPANDED_W, EXPANDED_H + extra_h, duracion=240)
