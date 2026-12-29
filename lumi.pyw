"""Lumi Assistant - Aplicación unificada (pestañita superior + ventana de Configuración en barra de tareas)."""

from __future__ import annotations

import os
import sys
import threading
import time

import keyboard
from PySide6.QtWidgets import QApplication

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

from lumi.actions import ejecutar_acciones_ia
from lumi.agy_client import (
    ejecutar_agy,
    precalentar_ollama,
    refrescar_contexto_calendarios,
    registrar_turno_memoria,
)
from lumi.app_launcher import refrescar_indice_apps
from lumi.hub_window import LumiHubWindow
from lumi.island_ui import LumiIsland, crear_icono_lumi
from lumi.settings import LumiSettings, aplicar_inicio_windows
from lumi.whatsapp_bridge import WhatsAppBridge
from lumi.voice import (
    WakeWordListener,
    detener_voz,
    grabar_audio_mientras_mantiene,
    grabar_frase_vad,
    hablar,
    reproducir_tono_activacion,
    transcribir_audio,
)


class LumiController:
    def __init__(self) -> None:
        self.settings = LumiSettings.cargar()
        self._ocupado = threading.Lock()
        self._activo = True
        self._hablando = False

        self.island = LumiIsland(
            get_settings=lambda: self.settings,
            on_submit_text=self.procesar_texto_manual,
            on_repeat_voice=self.hablar_async,
            on_stop_voice=detener_voz,
            on_open_hub=self.abrir_hub,
        )

        self.whatsapp = WhatsAppBridge(on_remote_command=self._resolver_desde_whatsapp)

        self.hub = LumiHubWindow(
            settings=self.settings,
            on_save_settings=self._aplicar_configuracion,
            on_run_prompt=self.procesar_texto_manual,
            on_open_island=lambda: self.island.expandir(por_clic=True),
            on_quit_app=self.detener,
            whatsapp_bridge=self.whatsapp,
        )

        # Conectar respuestas y estado vivo de Lumi a la ventana principal (pastilla grande)
        self.island.sig_mostrar_respuesta.connect(self.hub.registrar_historial)
        self.island.sig_sync_hero.connect(self.hub.sincronizar_hero)
        self.island.sig_nivel_mic.connect(self.hub.sincronizar_nivel_mic)

        self.wake_listener = WakeWordListener(
            get_settings=lambda: self.settings,
            is_paused=lambda: self._hablando or self._ocupado.locked(),
            on_wake_detected=self._on_hey_lumi,
            on_rms_sample=self.hub.sig_rms.emit,
        )

    def abrir_hub(self) -> None:
        self.hub.mostrar_al_frente()

    def _aplicar_configuracion(self, nueva: LumiSettings) -> None:
        self.settings = nueva
        self.island.aplicar_preferencias_pill(animar=True)

    def hablar_async(self, texto: str) -> None:
        def _run():
            self._hablando = True
            self.island.sig_hablando.emit(True)
            try:
                hablar(texto, self.settings)
            finally:
                self._hablando = False
                self.island.sig_hablando.emit(False)

        threading.Thread(target=_run, daemon=True).start()

    def procesar_texto_manual(self, texto: str) -> None:
        threading.Thread(target=self._ejecutar_consulta, args=(texto,), daemon=True).start()

    def _resolver_desde_whatsapp(self, prompt: str) -> str:
        """Ejecuta un comando enviado desde tu teléfono por WhatsApp y actualiza la isla."""
        respuesta = self._resolver_prompt(prompt)
        self.island.sig_mostrar_respuesta.emit(f"📱 {prompt}", respuesta)
        return respuesta

    def _resolver_prompt(self, prompt: str) -> str:
        """Envía todo al cerebro IA con contexto completo y ejecuta las acciones reales que decida."""
        respuesta_cruda = ejecutar_agy(prompt, self.settings)
        res = ejecutar_acciones_ia(respuesta_cruda, self.settings)

        if res.settings_modificadas:
            self.hub.sig_sync_settings.emit(self.settings)
            self.island.sig_estado_listo.emit()
        if res.abrir_config:
            self.hub.sig_open_front.emit()
        if res.mensajes_whatsapp:
            for msg_wa in res.mensajes_whatsapp:
                ok, err_msg = self.whatsapp.enviar_a_mi_telefono(msg_wa)
                if not ok:
                    res.texto_limpio += f"\n({err_msg})"

        registrar_turno_memoria(prompt, res.texto_limpio)
        return res.texto_limpio

    def _ejecutar_consulta(self, prompt: str) -> None:
        if not self._ocupado.acquire(blocking=False):
            return
        try:
            detener_voz()
            self.island.sig_estado_pensando.emit("Pensando")
            respuesta = self._resolver_prompt(prompt)
            self.island.sig_mostrar_respuesta.emit(prompt, respuesta)
            if self.settings.leer_respuestas:
                self.hablar_async(respuesta)
        finally:
            self._ocupado.release()

    def _on_hey_lumi(self, comando_inline: str) -> None:
        threading.Thread(
            target=self._procesar_hey_lumi, args=(comando_inline,), daemon=True
        ).start()

    def _procesar_hey_lumi(self, comando_inline: str) -> None:
        if not self._ocupado.acquire(blocking=False):
            return
        try:
            detener_voz()
            reproducir_tono_activacion()

            texto = comando_inline.strip()
            if not texto:
                self.island.sig_estado_escuchando.emit("Te escucho...")
                audio = grabar_frase_vad(
                    umbral_rms=self.settings.sensibilidad_mic,
                    on_level=self.island.sig_nivel_mic.emit,
                )
                if audio is None:
                    self.island.sig_estado_listo.emit()
                    return
                self.island.sig_estado_pensando.emit("Transcribiendo")
                texto = transcribir_audio(audio, self.settings.idioma_stt)
                if not texto:
                    self.island.sig_estado_listo.emit()
                    return

            self.island.sig_estado_pensando.emit("Pensando")
            respuesta = self._resolver_prompt(texto)
            self.island.sig_mostrar_respuesta.emit(texto, respuesta)
            if self.settings.leer_respuestas:
                self.hablar_async(respuesta)
        finally:
            self._ocupado.release()

    def _loop_tecla_voz(self) -> None:
        while self._activo:
            tecla = self.settings.tecla_activacion
            try:
                if not keyboard.is_pressed(tecla):
                    time.sleep(0.05)
                    continue

                if not self._ocupado.acquire(blocking=False):
                    while keyboard.is_pressed(tecla):
                        time.sleep(0.05)
                    continue

                try:
                    detener_voz()
                    self.island.sig_estado_escuchando.emit("Escuchando...")
                    audio = grabar_audio_mientras_mantiene(
                        tecla=tecla,
                        on_level=self.island.sig_nivel_mic.emit,
                    )
                    if audio is None:
                        self.island.sig_estado_listo.emit()
                        continue

                    self.island.sig_estado_pensando.emit("Transcribiendo")
                    texto = transcribir_audio(audio, self.settings.idioma_stt)
                    if not texto:
                        self.island.sig_mostrar_respuesta.emit(
                            "",
                            f"No te entendí bien. Probá decir 'Hey Lumi' o mantener {tecla}.",
                        )
                        continue

                    self.island.sig_estado_pensando.emit("Pensando")
                    respuesta = self._resolver_prompt(texto)
                    self.island.sig_mostrar_respuesta.emit(texto, respuesta)
                    if self.settings.leer_respuestas:
                        self.hablar_async(respuesta)
                finally:
                    self._ocupado.release()
            except Exception as e:
                print(f"[Error ciclo tecla]: {e}")
                self.island.sig_estado_listo.emit()
                time.sleep(0.3)

    def detener(self) -> None:
        self._activo = False
        self.wake_listener.detener()
        self.whatsapp.detener()
        detener_voz()
        try:
            self.island.close()
        except Exception:
            pass

    def iniciar(self) -> None:
        aplicar_inicio_windows(self.settings.iniciar_con_windows)
        self.whatsapp.iniciar()
        # Pre-cargar calendarios, índice de programas/juegos y modelo Ollama en segundo plano
        threading.Thread(target=refrescar_contexto_calendarios, kwargs={"forzar": True}, daemon=True).start()
        threading.Thread(target=refrescar_indice_apps, kwargs={"forzar": True}, daemon=True).start()
        threading.Thread(target=precalentar_ollama, args=(self.settings,), daemon=True).start()
        self.island.show()
        # La ventana de configuración queda cerrada hasta abrirla desde la bandeja del sistema o ⚙️ Config
        threading.Thread(target=self._loop_tecla_voz, daemon=True).start()
        self.wake_listener.iniciar()
        if self.settings.leer_respuestas:
            self.hablar_async("Hola, Lumi está listo.")


def _configurar_icono_barra_tareas_windows() -> None:
    """Asigna un AppUserModelID propio para que Windows muestre el logo de Lumi y no el de Python."""
    try:
        import ctypes

        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("lumi.assistant.desktop.1")
    except Exception:
        pass


def main() -> None:
    _configurar_icono_barra_tareas_windows()
    app = QApplication(sys.argv)
    icono = crear_icono_lumi()
    app.setWindowIcon(icono)
    app.setQuitOnLastWindowClosed(False)
    ctrl = LumiController()
    ctrl.hub.setWindowIcon(icono)
    ctrl.iniciar()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
