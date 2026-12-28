"""Bichito animado 'Lumi' sin boca (expresión 100% por ojos, estilo Mochi/EVE) a 60 FPS."""

from __future__ import annotations

import math
import random

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QBrush, QColor, QFont, QPainter, QPainterPath, QPen, QPolygonF, QRadialGradient
from PySide6.QtWidgets import QWidget

from lumi.settings import COLORES_LUMI

_MAPA_COLORES = {
    clave: (QColor(cuerpo), QColor(borde), QColor(brillo))
    for clave, _nom, cuerpo, borde, brillo in COLORES_LUMI
}


class LumiMascotWidget(QWidget):
    """Mascota sin boca: toda su emoción vive en unos ojos grandes, brillantes y expresivos a 60 FPS."""

    clicked = Signal()

    PALETA_ESTADOS = {
        "listening": (QColor("#FF5722"), QColor("#DC2626"), QColor("#FFE4D6")),
        "thinking": (QColor("#F59E0B"), QColor("#B45309"), QColor("#FEF3C7")),
        "error": (QColor("#F87171"), QColor("#DC2626"), QColor("#FEE2E2")),
    }

    def __init__(
        self,
        size: int = 34,
        color_tema: str = "naranja",
        traje: str = "ninguno",
        interactivo: bool = True,
        animado: bool = True,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setFixedSize(size, size)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        if interactivo:
            self.setCursor(Qt.CursorShape.PointingHandCursor)

        self._interactivo = interactivo
        self._animado = animado
        self._estado = "idle"
        self._color_tema = color_tema
        self._traje = traje
        self._target_level = 0.0
        self._smooth_level = 0.0
        self._typing_cursor = 0.5
        self._t = random.uniform(0.0, 6.0)
        self._blink_timer = random.uniform(2.0, 4.5)
        self._blink_progress = 0.0
        self._blinking = False

        self._click_timer = 0.0
        self._click_style = 0

        self._timer = QTimer(self)
        self._timer.setInterval(16 if animado else 80)
        self._timer.timeout.connect(self._tick)
        if animado:
            self._timer.start()

    def set_estado(self, estado: str) -> None:
        self._estado = estado
        self.update()

    def set_apariencia(self, color_tema: str, traje: str) -> None:
        self._color_tema = color_tema if color_tema in _MAPA_COLORES else "naranja"
        self._traje = traje
        self.update()

    def set_nivel_mic(self, nivel: float) -> None:
        self._target_level = max(0.0, min(1.0, nivel))

    def set_typing_progress(self, progress: float) -> None:
        self._typing_cursor = max(0.0, min(1.0, progress))

    def reaccionar_clic(self) -> None:
        self._click_timer = 1.0
        self._click_style = (self._click_style + 1) % 3
        self.update()

    def mousePressEvent(self, event) -> None:
        if self._interactivo and event.button() == Qt.MouseButton.LeftButton:
            self.reaccionar_clic()
            self.clicked.emit()
        super().mousePressEvent(event)

    def _tick(self) -> None:
        self._t += 0.042
        self._smooth_level += (self._target_level - self._smooth_level) * 0.20
        if self._estado != "listening":
            self._target_level *= 0.88

        if self._click_timer > 0.0:
            self._click_timer = max(0.0, self._click_timer - 0.014)

        self._blink_timer -= 0.016
        if self._blink_timer <= 0 and not self._blinking:
            self._blinking = True
            self._blink_progress = 0.0
            self._blink_timer = random.uniform(2.8, 5.8)

        if self._blinking:
            self._blink_progress += 0.16
            if self._blink_progress >= 2.0:
                self._blinking = False
                self._blink_progress = 0.0

        self.update()

    def _colores_actuales(self) -> tuple[QColor, QColor, QColor]:
        if self._estado in self.PALETA_ESTADOS:
            return self.PALETA_ESTADOS[self._estado]
        return _MAPA_COLORES.get(self._color_tema, _MAPA_COLORES["naranja"])

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        s = float(self.width())
        scale = s / 42.0
        cx = s / 2.0
        cuerpo, borde, brillo = self._colores_actuales()

        # --- FÍSICA Y POSTURA SEGÚN ESTADO ---
        click_jump = 0.0
        tilt_deg = 0.0
        shift_x = 0.0
        squash_x = 1.0
        squash_y = 1.0

        if self._click_timer > 0.0:
            p = self._click_timer
            click_jump = -abs(math.sin(p * math.pi * 1.5)) * (s * 0.12)
            tilt_deg += math.sin(p * math.pi * 3.0) * 9.0
            squash_x = 1.0 + math.sin(p * math.pi * 1.5) * 0.07
            squash_y = 1.0 - math.sin(p * math.pi * 1.5) * 0.05

        if self._estado == "music":
            groove = math.sin(self._t * 2.0)
            bob = -abs(math.sin(self._t * 2.0)) * (s * 0.07)
            tilt_deg += groove * 9.5
            shift_x = groove * (s * 0.045)
            squash_x = 1.0 + abs(groove) * 0.04
            squash_y = 1.0 - abs(groove) * 0.03
        elif self._estado == "listening":
            bob = -self._smooth_level * (s * 0.10) + math.sin(self._t * 2.0) * 0.6 * scale
            tilt_deg += 9.5 + math.sin(self._t * 1.3) * 2.0
        elif self._estado == "typing":
            bob = math.sin(self._t * 1.1) * 0.5 * scale
            tilt_deg += 5.5
            shift_x = 1.5 * scale
        elif self._estado == "thinking":
            bob = math.sin(self._t * 1.0) * 0.9 * scale
            tilt_deg += -6.5 + math.sin(self._t * 0.8) * 2.2
        elif self._estado == "hover":
            bob = -abs(math.sin(self._t * 1.5)) * (s * 0.055)
        elif self._estado == "speaking":
            pulse = math.sin(self._t * 2.8)
            bob = pulse * 1.0 * scale
            tilt_deg += math.sin(self._t * 1.8) * 3.8
            squash_y = 1.0 + pulse * 0.03
            squash_x = 1.0 - pulse * 0.025
        else:
            bob = math.sin(self._t * 0.9) * 0.9 * scale if self._animado else 0.0

        cx_draw = cx + shift_x
        cy = s * 0.58 + bob + click_jump
        rx = s * 0.305 * squash_x
        ry = s * 0.275 * squash_y

        # Aura cálida
        aura_r = rx * (1.46 + (self._smooth_level * 0.35 if self._estado == "listening" else 0.08 * math.sin(self._t)))
        aura = QRadialGradient(QPointF(cx_draw, cy), aura_r)
        glow_col = QColor("#4ADE80") if self._estado == "music" else QColor(cuerpo)
        glow_col.setAlpha(108 if (self._click_timer > 0 or self._estado in ("listening", "speaking", "hover", "music")) else 58)
        aura.setColorAt(0.0, glow_col)
        aura.setColorAt(1.0, QColor(0, 0, 0, 0))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QBrush(aura))
        painter.drawRoundedRect(
            QRectF(cx_draw - aura_r, cy - aura_r * 0.92, aura_r * 2, aura_r * 1.84),
            aura_r * 0.65,
            aura_r * 0.65,
        )

        # --- EFECTOS FLOTANTES SEGÚN ESTADO ---
        if self._click_timer > 0.0:
            p = 1.0 - self._click_timer
            alpha = int(255 * self._click_timer)
            for k in range(5):
                ang = (k * 2 * math.pi / 5.0) + p * 1.4
                dist = rx * (1.15 + p * 0.55)
                sx = cx_draw + math.cos(ang) * dist
                sy = cy + math.sin(ang) * dist * 0.85
                col_st = QColor("#FDE047") if k % 2 == 0 else QColor(brillo)
                col_st.setAlpha(alpha)
                painter.setBrush(col_st)
                painter.drawEllipse(QPointF(sx, sy), 2.1 * scale, 2.1 * scale)

        elif self._estado == "thinking":
            for i, (dx, dy, rad) in enumerate(((1.05, -0.55, 1.5), (1.28, -0.95, 2.1), (1.42, -1.42, 2.8))):
                pulse = 0.65 + 0.35 * math.sin(self._t * 2.5 - i * 0.9)
                col_b = QColor("#FEF3C7")
                col_b.setAlpha(int(215 * pulse))
                painter.setBrush(col_b)
                painter.drawEllipse(QPointF(cx_draw + rx * dx, cy + ry * dy), rad * scale, rad * scale)

        elif self._estado == "music" and s >= 30:
            font = QFont("Segoe UI Symbol", max(7, int(7.5 * scale)))
            painter.setFont(font)
            for i, sym in enumerate(("♪", "♫")):
                phase = (self._t * 0.9 + i * 1.5) % 2.4
                alpha = int(255 * max(0.0, 1.0 - abs(phase - 1.2) / 1.2))
                nx = cx_draw + (rx * (0.95 if i == 0 else -1.25)) + math.sin(self._t * 2 + i) * 2.0 * scale
                ny = cy - ry * 0.7 - phase * 6.0 * scale
                col_n = QColor("#4ADE80") if i == 0 else QColor("#FDE047")
                col_n.setAlpha(alpha)
                painter.setPen(col_n)
                painter.drawText(QPointF(nx, ny), sym)
            painter.setPen(Qt.PenStyle.NoPen)

        elif self._estado == "listening" and s >= 30:
            pen_w = QPen(QColor("#FDBA74"), max(1.0, 1.2 * scale), Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)
            painter.setPen(pen_w)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            for k in range(2):
                r_arc = rx * (1.2 + k * 0.28 + self._smooth_level * 0.15)
                painter.drawArc(
                    QRectF(cx_draw - r_arc, cy - r_arc * 0.85, r_arc * 2, r_arc * 1.7),
                    -25 * 16,
                    50 * 16,
                )

        # --- CUERPO ---
        painter.save()
        painter.translate(cx_draw, cy)
        if tilt_deg != 0.0:
            painter.rotate(tilt_deg)
        painter.translate(-cx_draw, -cy)

        grad_body = QRadialGradient(QPointF(cx_draw - rx * 0.3, cy - ry * 0.42), rx * 1.55)
        grad_body.setColorAt(0.0, brillo)
        grad_body.setColorAt(0.36, cuerpo)
        grad_body.setColorAt(1.0, borde)

        painter.setBrush(QBrush(grad_body))
        painter.setPen(QPen(borde, max(0.8, 0.9 * scale)))

        if self._traje not in ("gorro_mago", "astronauta"):
            for sign in (-1, 1):
                ear_lift = 0.0
                if self._estado == "listening" and sign == 1:
                    ear_lift = 3.4 * scale
                elif self._click_timer > 0 or self._estado in ("hover", "music"):
                    ear_lift = 1.9 * scale
                ear = QPainterPath()
                ear.moveTo(cx_draw + sign * rx * 0.78, cy - ry * 0.18)
                ear.quadTo(
                    cx_draw + sign * rx * 0.62,
                    cy - ry * 1.25 - ear_lift,
                    cx_draw + sign * rx * 0.14,
                    cy - ry * 0.78,
                )
                ear.closeSubpath()
                painter.drawPath(ear)

        # Cuerpo en forma de malvavisco mullido (squircle suave, ni bolita ni cuadrado rígido)
        body_rect = QRectF(cx_draw - rx, cy - ry, rx * 2.0, ry * 2.0)
        painter.drawRoundedRect(body_rect, rx * 0.64, ry * 0.64)

        # Brillo superior suave de malvavisco
        hi_col = QColor(brillo)
        hi_col.setAlpha(95)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(hi_col)
        painter.drawRoundedRect(
            QRectF(cx_draw - rx * 0.62, cy - ry * 0.78, rx * 0.82, ry * 0.24),
            ry * 0.12,
            ry * 0.12,
        )

        # Mejillitas suaves
        cheek = QColor("#FDE68A")
        cheek.setAlpha(155 if (self._click_timer > 0 or self._estado in ("hover", "speaking", "music")) else 95)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(cheek)
        for sign in (-1, 1):
            painter.drawEllipse(QPointF(cx_draw + sign * rx * 0.56, cy + ry * 0.28), 2.5 * scale, 1.5 * scale)

        # --- OJOS PROTAGONISTAS (SIN BOCA) ---
        eye_dx = rx * 0.36
        eye_y = cy + ry * 0.02  # Centrados verticalmente al no tener boca
        dark = QColor("#160A04")

        if self._click_timer > 0.0 and self._click_style == 0:
            # Guiño súper expresivo (^ ◉)
            pen = QPen(dark, max(1.8, 2.2 * scale), Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)
            painter.setPen(pen)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            ex_l = cx_draw - eye_dx
            painter.drawArc(QRectF(ex_l - 3.4 * scale, eye_y - 2.6 * scale, 6.8 * scale, 5.4 * scale), 18 * 16, 144 * 16)
            ex_r = cx_draw + eye_dx
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(dark)
            painter.drawEllipse(QPointF(ex_r, eye_y), 3.1 * scale, 3.6 * scale)
            painter.setBrush(QColor("#FFFFFF"))
            painter.drawEllipse(QPointF(ex_r - 0.9 * scale, eye_y - 1.1 * scale), 1.15 * scale, 1.15 * scale)
            painter.drawEllipse(QPointF(ex_r + 0.9 * scale, eye_y + 0.9 * scale), 0.55 * scale, 0.55 * scale)

        elif self._click_timer > 0.0 and self._click_style == 1:
            # Ojos estrellita (✦ ✦)
            painter.setPen(Qt.PenStyle.NoPen)
            for sign in (-1, 1):
                ex = cx_draw + sign * eye_dx
                painter.setBrush(dark)
                painter.drawEllipse(QPointF(ex, eye_y), 3.2 * scale, 3.5 * scale)
                painter.setBrush(QColor("#FDE047"))
                r_st = 2.1 * scale
                star = QPolygonF([
                    QPointF(ex, eye_y - r_st),
                    QPointF(ex + r_st * 0.32, eye_y - r_st * 0.32),
                    QPointF(ex + r_st, eye_y),
                    QPointF(ex + r_st * 0.32, eye_y + r_st * 0.32),
                    QPointF(ex, eye_y + r_st),
                    QPointF(ex - r_st * 0.32, eye_y + r_st * 0.32),
                    QPointF(ex - r_st, eye_y),
                    QPointF(ex - r_st * 0.32, eye_y - r_st * 0.32),
                ])
                painter.drawPolygon(star)

        elif self._estado in ("hover", "music") or self._click_timer > 0.0:
            # Arcos felices grandes (^ ^)
            pen = QPen(dark, max(1.8, 2.2 * scale), Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)
            painter.setPen(pen)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            for sign in (-1, 1):
                ex = cx_draw + sign * eye_dx
                painter.drawArc(
                    QRectF(ex - 3.3 * scale, eye_y - 2.6 * scale, 6.6 * scale, 5.6 * scale),
                    18 * 16,
                    144 * 16,
                )

        elif self._estado == "speaking":
            # Ojos cálidos y expresivos que laten/sonríen rítmicamente al hablar (sin boca)
            squint = 0.55 + 0.45 * abs(math.sin(self._t * 3.8))
            painter.setPen(Qt.PenStyle.NoPen)
            for sign in (-1, 1):
                ex = cx_draw + sign * eye_dx
                if squint < 0.72:
                    # Arco sonriente suave en los picos de voz
                    pen = QPen(dark, max(1.8, 2.2 * scale), Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)
                    painter.setPen(pen)
                    painter.setBrush(Qt.BrushStyle.NoBrush)
                    painter.drawArc(
                        QRectF(ex - 3.2 * scale, eye_y - 2.3 * scale, 6.4 * scale, 5.0 * scale),
                        18 * 16,
                        144 * 16,
                    )
                    painter.setPen(Qt.PenStyle.NoPen)
                else:
                    painter.setBrush(dark)
                    painter.drawEllipse(QPointF(ex, eye_y), 3.0 * scale, 3.2 * scale * squint)
                    painter.setBrush(QColor("#FFFFFF"))
                    painter.drawEllipse(QPointF(ex - 0.85 * scale, eye_y - 0.9 * scale), 1.05 * scale, 1.05 * scale)

        elif self._estado == "error":
            # Ojos > < apenados
            pen = QPen(dark, max(1.6, 2.0 * scale), Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)
            painter.setPen(pen)
            ex_l = cx_draw - eye_dx
            ex_r = cx_draw + eye_dx
            painter.drawLine(QPointF(ex_l - 2.2 * scale, eye_y - 2.2 * scale), QPointF(ex_l + 2.0 * scale, eye_y))
            painter.drawLine(QPointF(ex_l + 2.0 * scale, eye_y), QPointF(ex_l - 2.2 * scale, eye_y + 2.2 * scale))
            painter.drawLine(QPointF(ex_r + 2.2 * scale, eye_y - 2.2 * scale), QPointF(ex_r - 2.0 * scale, eye_y))
            painter.drawLine(QPointF(ex_r - 2.0 * scale, eye_y), QPointF(ex_r + 2.2 * scale, eye_y + 2.2 * scale))

        else:
            # Ojos grandes ovalados súper expresivos (idle, listening, typing, thinking)
            look_x, look_y = 0.0, 0.0
            if self._estado == "thinking":
                look_x = (1.7 + math.sin(self._t * 1.1) * 0.9) * scale
                look_y = -1.8 * scale
            elif self._estado == "typing":
                look_x = (1.3 + self._typing_cursor * 2.0) * scale
                look_y = 2.1 * scale
            elif self._estado == "listening":
                look_x = 0.6 * scale
                look_y = -0.3 * scale

            open_ratio = 1.0
            if self._blinking and self._animado:
                open_ratio = max(0.10, abs(1.0 - self._blink_progress))

            base_rx = (3.25 if self._estado == "listening" else 2.85) * scale
            base_ry = (3.85 if self._estado == "listening" else 3.45) * scale

            painter.setPen(Qt.PenStyle.NoPen)
            for sign in (-1, 1):
                ex = cx_draw + sign * eye_dx + look_x
                ey = eye_y + look_y
                # Al pensar, entrecierra un poquito el ojo izquierdo (gesto "hmm...")
                ry_eye = base_ry * open_ratio * (0.68 if (self._estado == "thinking" and sign == -1) else 1.0)
                painter.setBrush(dark)
                painter.drawEllipse(QPointF(ex, ey), base_rx, ry_eye)

                if open_ratio > 0.45:
                    painter.setBrush(QColor("#FFFFFF"))
                    painter.drawEllipse(QPointF(ex - 0.85 * scale, ey - 1.05 * scale), 1.1 * scale, 1.1 * scale)
                    painter.drawEllipse(QPointF(ex + 0.85 * scale, ey + 0.95 * scale), 0.52 * scale, 0.52 * scale)

        # --- TRAJES / ACCESORIOS ---
        self._dibujar_traje(painter, cx_draw, cy, rx, ry, scale)

        painter.restore()

    def _dibujar_traje(
        self, painter: QPainter, cx: float, cy: float, rx: float, ry: float, scale: float
    ) -> None:
        traje = self._traje
        if traje == "ninguno":
            return

        if traje == "corona":
            base_y = cy - ry * 0.88
            w = rx * 0.62
            h = ry * 0.56
            poly = QPolygonF([
                QPointF(cx - w, base_y),
                QPointF(cx - w * 1.1, base_y - h),
                QPointF(cx - w * 0.38, base_y - h * 0.42),
                QPointF(cx, base_y - h * 1.18),
                QPointF(cx + w * 0.38, base_y - h * 0.42),
                QPointF(cx + w * 1.1, base_y - h),
                QPointF(cx + w, base_y),
            ])
            painter.setBrush(QColor("#FACC15"))
            painter.setPen(QPen(QColor("#B45309"), max(0.8, 0.9 * scale)))
            painter.drawPolygon(poly)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor("#EF4444"))
            painter.drawEllipse(QPointF(cx, base_y - h * 0.32), 1.4 * scale, 1.4 * scale)

        elif traje == "lentes":
            ey = cy + ry * 0.02
            lw = rx * 0.46
            lh = ry * 0.38
            painter.setBrush(QColor("#0F172A"))
            painter.setPen(QPen(QColor("#FDE047"), max(0.9, 1.0 * scale)))
            painter.drawRoundedRect(QRectF(cx - rx * 0.60, ey - lh * 0.55, lw, lh), 2.8 * scale, 2.8 * scale)
            painter.drawRoundedRect(QRectF(cx + rx * 0.14, ey - lh * 0.55, lw, lh), 2.8 * scale, 2.8 * scale)
            painter.drawLine(QPointF(cx - rx * 0.14, ey - lh * 0.10), QPointF(cx + rx * 0.14, ey - lh * 0.10))
            painter.setPen(QPen(QColor("#94A3B8"), max(0.7, 0.8 * scale)))
            painter.drawLine(QPointF(cx - rx * 0.48, ey - lh * 0.34), QPointF(cx - rx * 0.32, ey + lh * 0.28))
            painter.drawLine(QPointF(cx + rx * 0.26, ey - lh * 0.34), QPointF(cx + rx * 0.42, ey + lh * 0.28))

        elif traje == "auriculares":
            pen_band = QPen(QColor("#1E293B"), max(1.6, 2.2 * scale), Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)
            painter.setPen(pen_band)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawArc(
                QRectF(cx - rx * 1.12, cy - ry * 1.22, rx * 2.24, ry * 2.0),
                10 * 16,
                160 * 16,
            )
            painter.setPen(QPen(QColor("#FB923C"), max(0.8, 0.9 * scale)))
            painter.setBrush(QColor("#0F172A"))
            for sign in (-1, 1):
                px = cx + sign * rx * 1.02 - (2.2 * scale)
                painter.drawRoundedRect(QRectF(px, cy - ry * 0.25, 4.4 * scale, ry * 0.72), 2.0 * scale, 2.0 * scale)

        elif traje == "gorro_mago":
            brim_y = cy - ry * 0.72
            painter.setBrush(QColor("#581C87"))
            painter.setPen(QPen(QColor("#A855F7"), max(0.8, 0.9 * scale)))
            painter.drawEllipse(QPointF(cx, brim_y), rx * 0.98, ry * 0.24)
            cone = QPolygonF([
                QPointF(cx - rx * 0.62, brim_y),
                QPointF(cx + rx * 0.18, brim_y - ry * 1.38),
                QPointF(cx + rx * 0.62, brim_y),
            ])
            painter.drawPolygon(cone)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor("#FACC15"))
            painter.drawEllipse(QPointF(cx + rx * 0.04, brim_y - ry * 0.45), 1.8 * scale, 1.8 * scale)

        elif traje == "moño":
            bx = cx + rx * 0.48
            by = cy - ry * 0.85
            painter.setBrush(QColor("#F43F5E"))
            painter.setPen(QPen(QColor("#9F1239"), max(0.7, 0.8 * scale)))
            left_w = QPolygonF([
                QPointF(bx, by),
                QPointF(bx - 4.2 * scale, by - 2.6 * scale),
                QPointF(bx - 3.6 * scale, by + 2.4 * scale),
            ])
            right_w = QPolygonF([
                QPointF(bx, by),
                QPointF(bx + 4.4 * scale, by - 2.0 * scale),
                QPointF(bx + 3.4 * scale, by + 2.8 * scale),
            ])
            painter.drawPolygon(left_w)
            painter.drawPolygon(right_w)
            painter.setBrush(QColor("#FDA4AF"))
            painter.drawEllipse(QPointF(bx, by), 1.4 * scale, 1.4 * scale)

        elif traje == "astronauta":
            dome_col = QColor("#E0F2FE")
            dome_col.setAlpha(42)
            painter.setBrush(dome_col)
            painter.setPen(QPen(QColor("#BAE6FD"), max(1.1, 1.4 * scale)))
            painter.drawEllipse(QPointF(cx, cy - ry * 0.04), rx * 1.24, ry * 1.28)
            pen_ref = QPen(QColor("#FFFFFF"), max(1.0, 1.2 * scale), Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)
            painter.setPen(pen_ref)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawArc(
                QRectF(cx - rx * 1.0, cy - ry * 1.05, rx * 1.6, ry * 1.6),
                115 * 16,
                42 * 16,
            )
