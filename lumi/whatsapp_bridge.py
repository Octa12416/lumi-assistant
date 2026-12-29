"""Puente bidireccional de WhatsApp (GOWA local) para Lumi: PC ↔ Teléfono en tu chat propio."""

from __future__ import annotations

import json
import os
import re
import subprocess
import threading
import time
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, HTTPServer
from typing import Callable

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WHATSAPP_DIR = os.path.join(BASE_DIR, "whatsapp_data")
GOWA_EXE = os.path.join(WHATSAPP_DIR, "gowa.exe")

GOWA_PORT = 3741
WEBHOOK_PORT = 3742
GOWA_BASE = f"http://127.0.0.1:{GOWA_PORT}"
DEVICE_ID = "lumi"
REPLY_PREFIX = "✨ Lumi:"

_WAKE_WA_RE = re.compile(r"^(?:/?lumi)\b[\s,.:;-]*(.*)$", re.IGNORECASE | re.DOTALL)


class WhatsAppBridge:
    """Gestiona gowa.exe en segundo plano, login por QR, envío al teléfono y comandos remotos."""

    def __init__(self, on_remote_command: Callable[[str], str] | None = None) -> None:
        self.on_remote_command = on_remote_command
        self._proc: subprocess.Popen | None = None
        self._server: HTTPServer | None = None
        self._my_jid: str = ""
        self._running = False
        self._seen_ids: set[str] = set()

    def disponible(self) -> bool:
        return os.path.exists(GOWA_EXE)

    def iniciar(self) -> None:
        if self._running or not self.disponible():
            return
        self._running = True
        self._iniciar_webhook_server()
        self._iniciar_gowa()

    def detener(self) -> None:
        self._running = False
        if self._server is not None:
            try:
                self._server.shutdown()
                self._server.server_close()
            except Exception:
                pass
            self._server = None
        if self._proc is not None and self._proc.poll() is None:
            try:
                self._proc.terminate()
                self._proc.wait(timeout=3)
            except Exception:
                try:
                    self._proc.kill()
                except Exception:
                    pass
            self._proc = None

    def _iniciar_gowa(self) -> None:
        # Si ya hay un GOWA vivo en 3741, reutilizarlo
        if self._ping_gowa():
            self.actualizar_mi_jid()
            return

        os.makedirs(WHATSAPP_DIR, exist_ok=True)
        cmd = [
            GOWA_EXE,
            "rest",
            "-p",
            str(GOWA_PORT),
            "--webhook",
            f"http://127.0.0.1:{WEBHOOK_PORT}/webhook",
            "--webhook-events",
            "message",
            "--webhook-ignore-jids",
            "@g.us",
            "--auto-mark-read=false",
        ]
        try:
            env = os.environ.copy()
            env["APP_HOST"] = "127.0.0.1"
            creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
            self._proc = subprocess.Popen(
                cmd,
                cwd=WHATSAPP_DIR,
                env=env,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                creationflags=creationflags,
            )
            threading.Thread(target=self._esperar_y_detectar_jid, daemon=True).start()
        except Exception as e:
            print(f"[WhatsApp] Error iniciando GOWA: {e}")

    def _esperar_y_detectar_jid(self) -> None:
        for _ in range(25):
            if not self._running:
                return
            if self._ping_gowa():
                self.actualizar_mi_jid()
                return
            time.sleep(0.4)

    def _ping_gowa(self) -> bool:
        try:
            req = urllib.request.Request(f"{GOWA_BASE}/app/devices", method="GET")
            with urllib.request.urlopen(req, timeout=1.5) as resp:
                return resp.status == 200
        except Exception:
            return False

    def _get_json(self, path: str, timeout: float = 8.0) -> dict:
        req = urllib.request.Request(
            f"{GOWA_BASE}{path}",
            headers={"Accept": "application/json", "X-Device-Id": DEVICE_ID},
            method="GET",
        )
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))

    def _post_json(self, path: str, payload: dict, timeout: float = 12.0) -> dict:
        data = json.dumps(payload).encode("utf-8")
        req = urllib.request.Request(
            f"{GOWA_BASE}{path}",
            data=data,
            headers={
                "Content-Type": "application/json",
                "Accept": "application/json",
                "X-Device-Id": DEVICE_ID,
            },
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))

    def _asegurar_dispositivo(self) -> None:
        """Crea el dispositivo 'lumi' en GOWA v10+ si todavía no existe."""
        try:
            self._post_json("/devices", {"device_id": DEVICE_ID}, timeout=4.0)
        except Exception:
            pass

    def actualizar_mi_jid(self) -> str:
        """Consulta /devices y /app/devices y obtiene tu propio JID/número conectado."""
        try:
            data = self._get_json("/devices", timeout=3.0)
            res = data.get("results") or {}
            lista = res.get("data") if isinstance(res, dict) else res
            if isinstance(lista, list):
                for item in lista:
                    if item.get("id") and item.get("id") != DEVICE_ID:
                        continue
                    jid = item.get("jid") or item.get("device") or ""
                    state = str(item.get("state") or "").lower()
                    if jid and state in ("logged_in", "connected", ""):
                        if "@" in jid:
                            user_part, domain = jid.split("@", 1)
                            user_part = user_part.split(":", 1)[0]
                            self._my_jid = f"{user_part}@{domain}"
                        else:
                            self._my_jid = jid
                        return self._my_jid
        except Exception:
            pass
        return self._my_jid

    def esta_conectado(self) -> bool:
        jid = self.actualizar_mi_jid()
        return bool(jid)

    def obtener_qr_png(self) -> tuple[bytes | None, str]:
        """Solicita el QR a GOWA v10+ y devuelve (png_bytes, mensaje_estado)."""
        if not self._ping_gowa():
            self._iniciar_gowa()
            time.sleep(1.5)
        self._asegurar_dispositivo()
        try:
            data = self._get_json(f"/devices/{DEVICE_ID}/login", timeout=10.0)
            res = data.get("results") or {}
            qr_link = res.get("qr_link") or ""
            if qr_link:
                if qr_link.startswith("/"):
                    qr_link = f"{GOWA_BASE}{qr_link}"
                with urllib.request.urlopen(qr_link, timeout=8.0) as img_resp:
                    return img_resp.read(), "Escaneá este QR en WhatsApp → Dispositivos vinculados"
            msg = data.get("message") or ""
            if "already" in msg.lower() or self.esta_conectado():
                return None, "✓ Tu WhatsApp ya está vinculado."
            return None, msg or "No se pudo generar el QR todavía."
        except urllib.error.HTTPError as e:
            body = ""
            try:
                body = e.read().decode("utf-8", errors="replace")
            except Exception:
                pass
            if "already" in body.lower() or self.esta_conectado():
                return None, "✓ Tu WhatsApp ya está vinculado."
            return None, f"Error HTTP {e.code} al pedir el QR."
        except Exception as e:
            return None, f"Esperando a GOWA... ({e})"

    def enviar_a_mi_telefono(self, texto: str) -> tuple[bool, str]:
        """Envía un mensaje directo a tu propio chat de WhatsApp ('Vos mismo')."""
        jid = self.actualizar_mi_jid()
        if not jid:
            return False, "WhatsApp no está vinculado todavía. Abrí ⚙️ Config → 🔌 Conexiones → 💬 WhatsApp → Vincular QR."
        cuerpo = texto if texto.startswith(REPLY_PREFIX) else f"{REPLY_PREFIX}\n{texto}"
        try:
            self._post_json("/send/message", {"phone": jid, "message": cuerpo})
            return True, "Listo, te lo mandé a tu WhatsApp."
        except Exception as e:
            return False, f"No pude enviarlo a WhatsApp ({e})."

    # --- WEBHOOK RECEPTOR (TELÉFONO → PC) ---

    def _iniciar_webhook_server(self) -> None:
        bridge = self

        class _Handler(BaseHTTPRequestHandler):
            def log_message(self, format, *args):
                pass  # Silencioso

            def do_POST(self):
                length = int(self.headers.get("Content-Length", "0") or "0")
                raw = self.rfile.read(length) if length > 0 else b"{}"
                self.send_response(200)
                self.end_headers()
                self.wfile.write(b"ok")
                try:
                    payload = json.loads(raw.decode("utf-8", errors="replace"))
                    threading.Thread(
                        target=bridge._procesar_webhook, args=(payload,), daemon=True
                    ).start()
                except Exception as e:
                    print(f"[WhatsApp webhook parse]: {e}")

        try:
            self._server = HTTPServer(("127.0.0.1", WEBHOOK_PORT), _Handler)
            threading.Thread(target=self._server.serve_forever, daemon=True).start()
        except OSError as e:
            print(f"[WhatsApp webhook port]: {e}")

    def _extraer_texto_y_remitente(self, data: dict) -> tuple[str, str, str, bool]:
        """Extrae (msg_id, chat_jid, texto, es_mio) soportando distintos formatos de webhook GOWA."""
        p = data.get("payload") if isinstance(data.get("payload"), dict) else data
        msg_id = str(p.get("id") or data.get("id") or "")

        chat_jid = str(
            p.get("chat_id")
            or p.get("from")
            or data.get("from")
            or ""
        )
        sender_jid = str(p.get("sender_id") or p.get("from") or "")
        es_mio = bool(p.get("from_me") or p.get("is_from_me") or data.get("from_me"))

        # Extraer texto del mensaje
        body = p.get("body") or p.get("text") or ""
        if not body and isinstance(p.get("message"), dict):
            m = p["message"]
            body = m.get("text") or m.get("conversation") or m.get("caption") or ""
        elif not body and isinstance(p.get("message"), str):
            body = p["message"]

        # Verificar si es tu propio chat (self-chat)
        my_num = self._my_jid.split("@")[0] if self._my_jid else ""
        if my_num and (my_num in chat_jid and (es_mio or my_num in sender_jid)):
            es_mio = True

        return msg_id, chat_jid, str(body).strip(), es_mio

    def _procesar_webhook(self, data: dict) -> None:
        if not self.on_remote_command:
            return
        if not self._my_jid:
            self.actualizar_mi_jid()

        msg_id, chat_jid, texto, es_mio = self._extraer_texto_y_remitente(data)
        if not texto:
            return
        if msg_id:
            if msg_id in self._seen_ids:
                return
            self._seen_ids.add(msg_id)
            if len(self._seen_ids) > 200:
                self._seen_ids.clear()

        # Ignorar grupos y respuestas propias de Lumi (evita bucles infinitos)
        if "@g.us" in chat_jid or texto.startswith(REPLY_PREFIX):
            return

        # Solo aceptar comandos desde tu propio WhatsApp
        my_num = self._my_jid.split("@")[0] if self._my_jid else ""
        if not es_mio and (not my_num or my_num not in chat_jid):
            return

        # Solo responder si el mensaje empieza con "Lumi" o "/lumi"
        m = _WAKE_WA_RE.match(texto)
        if not m:
            return

        comando = m.group(1).strip()
        if not comando:
            self.enviar_a_mi_telefono("¡Acá estoy! Decime qué necesitás que haga en tu compu.")
            return

        try:
            respuesta = self.on_remote_command(comando)
            if respuesta:
                self.enviar_a_mi_telefono(respuesta)
        except Exception as e:
            self.enviar_a_mi_telefono(f"Hubo un problemita ejecutando eso: {e}")
