"""Motor de voz rápido en memoria (ElevenLabs + Edge TTS con precarga por frases) y 'Hey Lumi'."""

from __future__ import annotations

import asyncio
import difflib
import io
import json
import os
import re
import tempfile
import threading
import time
import unicodedata
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from typing import Callable

import edge_tts
import keyboard
import numpy as np
import sounddevice as sd
import soundfile as sf
import speech_recognition as sr

from lumi.settings import LumiSettings

SAMPLE_RATE = 16000
_URL_RE = re.compile(r"https?://[^\s<>()\"'\]]+|www\.[^\s<>()\"'\]]+", re.IGNORECASE)
_MD_LINK_RE = re.compile(r"\[([^\]]+)\]\((https?://[^)\s]+)\)")
_SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?])\s+|\n+")

_speak_lock = threading.Lock()
_stop_event = threading.Event()


def _normalizar_texto(texto: str) -> str:
    s = unicodedata.normalize("NFD", texto.lower())
    s = "".join(ch for ch in s if unicodedata.category(ch) != "Mn")
    s = re.sub(r"[^a-z0-9\s]", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def _rms_a_nivel_visual(rms: float) -> float:
    if rms < 35.0:
        return 0.0
    norm = min(1.0, (rms / 850.0) ** 0.62)
    return max(0.08, norm)


def extraer_comando_wake_word(texto: str, wake_words: list[str]) -> tuple[bool, str]:
    norm = _normalizar_texto(texto)
    if not norm:
        return False, ""

    palabras_orig = texto.split()
    palabras_norm = norm.split()

    ordenadas = sorted({_normalizar_texto(w) for w in wake_words if w.strip()}, key=len, reverse=True)
    for wake in ordenadas:
        patron = rf"(?:^|\s){re.escape(wake)}(?:\s+|$)"
        m = re.search(patron, norm)
        if m:
            pos_fin = len(norm[: m.end()].split())
            resto = " ".join(palabras_orig[pos_fin:]).strip(" ,.:;!?-")
            return True, resto

    variantes_conocidas = {"lumi", "lumy", "lummi", "loomi", "bloomy", "lumis", "luni", "alumi"}
    for idx, tok in enumerate(palabras_norm[:4]):
        es_parecida = (
            tok in variantes_conocidas
            or (len(tok) >= 4 and difflib.SequenceMatcher(None, tok, "lumi").ratio() >= 0.75)
        )
        if es_parecida:
            resto = " ".join(palabras_orig[idx + 1 :]).strip(" ,.:;!?-")
            return True, resto

    return False, ""


def preparar_texto_para_voz(texto: str) -> str:
    if not texto:
        return ""
    limpio = _MD_LINK_RE.sub(r"\1", texto)
    hubo_url = False

    def _reemplazar_url(_match: re.Match) -> str:
        nonlocal hubo_url
        if not hubo_url:
            hubo_url = True
            return "el enlace que te dejé en la isla"
        return ""

    limpio = _URL_RE.sub(_reemplazar_url, limpio)
    limpio = re.sub(r"[`*_#>•]+", " ", limpio)
    limpio = re.sub(r"[ \t]+", " ", limpio).strip()
    return limpio


def _dividir_en_frases(texto: str) -> list[str]:
    """Divide respuestas largas en frases cortas para empezar a hablar al instante."""
    partes = [p.strip() for p in _SENTENCE_SPLIT_RE.split(texto) if p.strip()]
    if not partes:
        return []
    # Agrupar frases demasiado cortitas (< 28 chars) con la siguiente para que suene fluido
    resultado: list[str] = []
    for p in partes:
        if resultado and len(resultado[-1]) < 28:
            resultado[-1] = f"{resultado[-1]} {p}"
        else:
            resultado.append(p)
    return resultado[:6]


def detener_voz() -> None:
    _stop_event.set()
    try:
        sd.stop()
    except Exception:
        pass


def reproducir_tono_activacion() -> None:
    try:
        dur = 0.14
        t = np.linspace(0, dur, int(SAMPLE_RATE * dur), False)
        onda = 0.16 * np.sin(2 * np.pi * 660 * t) * np.exp(-t * 14)
        onda2 = 0.14 * np.sin(2 * np.pi * 880 * t) * np.exp(-np.maximum(0, t - 0.05) * 18)
        sd.play((onda + onda2).astype(np.float32), SAMPLE_RATE)
        sd.wait()
    except Exception:
        pass


def obtener_voces_elevenlabs(api_key: str) -> list[tuple[str, str]]:
    api_key = api_key.strip()
    if not api_key:
        raise ValueError("Pegá tu API Key de ElevenLabs primero.")
    req = urllib.request.Request(
        "https://api.elevenlabs.io/v1/voices",
        headers={"xi-api-key": api_key, "Accept": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=12) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    voces: list[tuple[str, str]] = []
    for v in data.get("voices", []):
        vid = v.get("voice_id")
        name = v.get("name", "Voz")
        cat = v.get("category", "")
        if vid:
            etiqueta = f"{name} ({cat})" if cat else name
            voces.append((vid, etiqueta))
    return voces


def _sintetizar_elevenlabs_bytes(texto: str, settings: LumiSettings) -> bytes:
    api_key = settings.elevenlabs_api_key.strip()
    if not api_key:
        raise ValueError("Falta API Key de ElevenLabs.")

    url = (
        f"https://api.elevenlabs.io/v1/text-to-speech/{settings.elevenlabs_voice_id}"
        "?optimize_streaming_latency=4"
    )
    payload = json.dumps(
        {
            "text": texto,
            "model_id": settings.elevenlabs_model or "eleven_flash_v2_5",
            "voice_settings": {
                "stability": 0.48,
                "similarity_boost": 0.78,
                "style": 0.15,
                "use_speaker_boost": True,
            },
        }
    ).encode("utf-8")

    req = urllib.request.Request(
        url,
        data=payload,
        method="POST",
        headers={
            "xi-api-key": api_key,
            "Content-Type": "application/json",
            "Accept": "audio/mpeg",
        },
    )
    with urllib.request.urlopen(req, timeout=15) as resp:
        return resp.read()


def _sintetizar_edge_bytes(texto: str, voz: str, rate: str) -> bytes:
    """Descarga el audio MP3 directamente en memoria RAM (sin escribir a disco)."""
    async def _run() -> bytes:
        communicate = edge_tts.Communicate(texto, voice=voz, rate=rate)
        buf = bytearray()
        async for chunk in communicate.stream():
            if chunk.get("type") == "audio":
                buf.extend(chunk["data"])
        return bytes(buf)

    loop = asyncio.new_event_loop()
    try:
        asyncio.set_event_loop(loop)
        return loop.run_until_complete(_run())
    finally:
        loop.close()


def _sintetizar_frase(frase: str, settings: LumiSettings) -> tuple[np.ndarray, int]:
    """Sintetiza y decodifica una frase a PCM en memoria."""
    audio_bytes: bytes | None = None
    if settings.proveedor_voz == "elevenlabs" and settings.elevenlabs_api_key.strip():
        try:
            audio_bytes = _sintetizar_elevenlabs_bytes(frase, settings)
        except Exception as e:
            print(f"[ElevenLabs aviso, fallback Edge]: {e}")

    if not audio_bytes:
        audio_bytes = _sintetizar_edge_bytes(frase, settings.voz_neural, settings.rate_str)

    data, sr_out = sf.read(io.BytesIO(audio_bytes), dtype="float32")
    return data, sr_out


def _hablar_fallback_windows(texto: str) -> None:
    try:
        import pyttsx3

        engine = pyttsx3.init()
        engine.setProperty("rate", 190)
        engine.say(texto)
        engine.runAndWait()
        engine.stop()
    except Exception as e:
        print(f"[Error fallback TTS]: {e}")


def hablar(
    texto: str,
    settings: LumiSettings,
    on_start: Callable[[], None] | None = None,
    on_end: Callable[[], None] | None = None,
) -> None:
    """Reproduce con latencia mínima: sintetiza en memoria y precarga la siguiente frase en paralelo."""
    texto_hablado = preparar_texto_para_voz(texto)
    if not texto_hablado:
        return

    detener_voz()

    with _speak_lock:
        _stop_event.clear()
        if on_start:
            on_start()

        frases = _dividir_en_frases(texto_hablado)
        if not frases:
            if on_end:
                on_end()
            return

        try:
            with ThreadPoolExecutor(max_workers=2) as pool:
                futuros = [pool.submit(_sintetizar_frase, f, settings) for f in frases]
                for fut in futuros:
                    if _stop_event.is_set():
                        break
                    data, sr_out = fut.result(timeout=18)
                    if _stop_event.is_set():
                        break
                    sd.play(data, sr_out)
                    sd.wait()
        except Exception as e:
            print(f"[Aviso TTS, usando fallback local]: {e}")
            if not _stop_event.is_set():
                _hablar_fallback_windows(texto_hablado)
        finally:
            if on_end:
                on_end()


def grabar_audio_mientras_mantiene(
    tecla: str,
    on_level: Callable[[float], None] | None = None,
) -> np.ndarray | None:
    chunks: list[np.ndarray] = []

    def callback(indata, frames, time_info, status):
        chunks.append(indata.copy())
        if on_level:
            rms = float(np.sqrt(np.mean(indata.astype(np.float32) ** 2)))
            on_level(_rms_a_nivel_visual(rms))

    with sd.InputStream(
        samplerate=SAMPLE_RATE,
        channels=1,
        dtype="int16",
        blocksize=512,
        callback=callback,
    ):
        while keyboard.is_pressed(tecla):
            sd.sleep(30)

    if not chunks:
        return None
    audio = np.concatenate(chunks, axis=0)
    if len(audio) < int(SAMPLE_RATE * 0.2):
        return None
    return audio


def grabar_frase_vad(
    umbral_rms: int = 300,
    silencio_fin_s: float = 0.8,
    max_duracion_s: float = 9.0,
    espera_inicio_s: float = 4.5,
    on_level: Callable[[float], None] | None = None,
) -> np.ndarray | None:
    block_ms = 50
    block_size = int(SAMPLE_RATE * block_ms / 1000)
    chunks: list[np.ndarray] = []
    hablo = False
    silencio_ms = 0
    espera_ms = 0
    total_ms = 0

    with sd.InputStream(samplerate=SAMPLE_RATE, channels=1, dtype="int16", blocksize=block_size) as stream:
        while total_ms < int(max_duracion_s * 1000):
            indata, _ = stream.read(block_size)
            rms = float(np.sqrt(np.mean(indata.astype(np.float32) ** 2)))
            if on_level:
                on_level(_rms_a_nivel_visual(rms))

            if rms >= umbral_rms:
                hablo = True
                silencio_ms = 0
                chunks.append(indata.copy())
            elif hablo:
                chunks.append(indata.copy())
                silencio_ms += block_ms
                if silencio_ms >= int(silencio_fin_s * 1000):
                    break
            else:
                espera_ms += block_ms
                if espera_ms >= int(espera_inicio_s * 1000):
                    break
            total_ms += block_ms

    if not hablo or not chunks:
        return None
    return np.concatenate(chunks, axis=0)


def transcribir_audio(audio_data: np.ndarray, idioma: str = "es-AR") -> str:
    recognizer = sr.Recognizer()
    tmp_path = ""
    try:
        with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tmp:
            tmp_path = tmp.name
        sf.write(tmp_path, audio_data, SAMPLE_RATE)
        with sr.AudioFile(tmp_path) as source:
            audio = recognizer.record(source)
        return recognizer.recognize_google(audio, language=idioma).strip()
    except sr.UnknownValueError:
        return ""
    except Exception as e:
        print(f"[Error transcripción]: {e}")
        return ""
    finally:
        if tmp_path and os.path.exists(tmp_path):
            try:
                os.remove(tmp_path)
            except OSError:
                pass


class WakeWordListener:
    """Escucha pasivamente 'Hey Lumi' con VAD sensible y transcripción rápida."""

    def __init__(
        self,
        get_settings: Callable[[], LumiSettings],
        is_paused: Callable[[], bool],
        on_wake_detected: Callable[[str], None],
        on_rms_sample: Callable[[float], None] | None = None,
    ) -> None:
        self.get_settings = get_settings
        self.is_paused = is_paused
        self.on_wake_detected = on_wake_detected
        self.on_rms_sample = on_rms_sample
        self._running = False
        self._thread: threading.Thread | None = None

    def iniciar(self) -> None:
        if self._running:
            return
        self._running = True
        self._thread = threading.Thread(target=self._loop, daemon=True)
        self._thread.start()

    def detener(self) -> None:
        self._running = False

    def _loop(self) -> None:
        block_ms = 60
        block_size = int(SAMPLE_RATE * block_ms / 1000)

        while self._running:
            settings = self.get_settings()
            if not settings.wake_word_activo or self.is_paused():
                time.sleep(0.2)
                continue

            try:
                with sd.InputStream(
                    samplerate=SAMPLE_RATE,
                    channels=1,
                    dtype="int16",
                    blocksize=block_size,
                ) as stream:
                    pre_buffer: list[np.ndarray] = []
                    grabando: list[np.ndarray] = []
                    en_voz = False
                    silencio_ms = 0
                    voz_ms = 0

                    while self._running:
                        settings = self.get_settings()
                        if not settings.wake_word_activo or self.is_paused():
                            break

                        indata, _ = stream.read(block_size)
                        rms = float(np.sqrt(np.mean(indata.astype(np.float32) ** 2)))
                        if self.on_rms_sample:
                            self.on_rms_sample(rms)

                        umbral = max(120, settings.sensibilidad_mic)
                        if not en_voz:
                            pre_buffer.append(indata.copy())
                            if len(pre_buffer) > 6:
                                pre_buffer.pop(0)
                            if rms >= umbral:
                                en_voz = True
                                grabando = list(pre_buffer)
                                silencio_ms = 0
                                voz_ms = block_ms
                        else:
                            grabando.append(indata.copy())
                            voz_ms += block_ms
                            if rms >= umbral * 0.65:
                                silencio_ms = 0
                            else:
                                silencio_ms += block_ms

                            if silencio_ms >= 540 or voz_ms >= 6500:
                                clip = np.concatenate(grabando, axis=0)
                                en_voz = False
                                grabando = []
                                pre_buffer = []

                                if len(clip) >= int(SAMPLE_RATE * 0.35):
                                    cfg_now = self.get_settings()
                                    if not cfg_now.wake_word_activo or self.is_paused():
                                        break
                                    texto = transcribir_audio(clip, cfg_now.idioma_stt)
                                    if texto:
                                        cfg_now = self.get_settings()
                                        if not cfg_now.wake_word_activo or self.is_paused():
                                            break
                                        activado, comando = extraer_comando_wake_word(
                                            texto, cfg_now.wake_words
                                        )
                                        if activado:
                                            self.on_wake_detected(comando)
                                            break
            except Exception as e:
                print(f"[WakeWord] Aviso micrófono: {e}")
                time.sleep(1.0)
