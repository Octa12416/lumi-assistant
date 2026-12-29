"""Gestión de configuración persistente (settings.json), voces, colores y trajes de Lumi."""

from __future__ import annotations

import json
import os
import shutil
import sys
from dataclasses import asdict, dataclass, field

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SETTINGS_PATH = os.path.join(BASE_DIR, "settings.json")

VOCES_DISPONIBLES: list[tuple[str, str]] = [
    ("es-AR-ElenaNeural", "Elena · Argentina (Femenina)"),
    ("es-AR-TomasNeural", "Tomás · Argentina (Masculina)"),
    ("es-MX-DaliaNeural", "Dalia · México (Femenina)"),
    ("es-MX-JorgeNeural", "Jorge · México (Masculina)"),
    ("es-ES-ElviraNeural", "Elvira · España (Femenina)"),
    ("es-ES-AlvaroNeural", "Álvaro · España (Masculina)"),
    ("es-CO-SalomeNeural", "Salomé · Colombia (Femenina)"),
    ("es-US-PalomaNeural", "Paloma · Neutro (Femenina)"),
]

VOCES_ELEVENLABS_DEFAULT: list[tuple[str, str]] = [
    ("EXAVITQu4vr4xnSDxMaL", "Sarah · Cálida y natural (Multilingüe)"),
    ("FGY2WhTYpPnrIDTdsKH5", "Laura · Expresiva (Multilingüe)"),
    ("XrExE9yKIg1WjnnlVkGX", "Matilda · Clara y amigable (Multilingüe)"),
    ("pFZP5JQG7iQjIQuC4Bku", "Lily · Suave (Multilingüe)"),
    ("TX3LPaxmHKxFdv7VOQHJ", "Liam · Masculina natural (Multilingüe)"),
    ("iP95p4xoKVk53GoZ742B", "Chris · Conversacional (Multilingüe)"),
]

MODELOS_ELEVENLABS: list[tuple[str, str]] = [
    ("eleven_flash_v2_5", "Flash v2.5 (Ultra rápido · natural en español)"),
    ("eleven_multilingual_v2", "Multilingual v2 (Máxima naturalidad)"),
]

MODOS_PILL: list[tuple[str, str]] = [
    ("lumi_y_hora", "Carita de Lumi + Hora"),
    ("solo_lumi", "Solo carita de Lumi"),
    ("solo_hora", "Solo la hora (Lumi aparece al hablar/trabajar)"),
]

PROVEEDORES_IA: list[tuple[str, str, str, str]] = [
    ("gemini", "Google Gemini (Gratis · 1-2s · Independiente)", "gemini-3.5-flash-lite", "https://aistudio.google.com/apikey"),
    ("groq", "Groq · Llama 3.3 (Gratis · <1s · Independiente)", "llama-3.3-70b-versatile", "https://console.groq.com/keys"),
    ("openai", "OpenAI · GPT-4o mini (Independiente)", "gpt-4o-mini", "https://platform.openai.com/api-keys"),
    ("ollama", "Ollama Local (100% Offline en tu PC · Gratis)", "llama3.2", "https://ollama.com"),
    ("antigravity", "Antigravity CLI (usa tu sesión de Antigravity)", "default", "https://antigravity.google"),
]

# Paletas de color para personalizar a Lumi: (clave, nombre, cuerpo, borde, brillo)
COLORES_LUMI: list[tuple[str, str, str, str, str]] = [
    ("naranja", "🍊 Naranja Solar", "#FB923C", "#EA580C", "#FFEDD5"),
    ("dorado", "✨ Dorado Real", "#FBBF24", "#D97706", "#FEF3C7"),
    ("rosa", "🌸 Rosa Sakura", "#F472B6", "#DB2777", "#FCE7F3"),
    ("violeta", "🔮 Violeta Galaxia", "#C084FC", "#9333EA", "#F3E8FF"),
    ("celeste", "💎 Celeste Neón", "#38BDF8", "#0284C7", "#E0F2FE"),
    ("menta", "🌿 Menta Fresca", "#34D399", "#059669", "#D1FAE5"),
]

# Trajes / accesorios dibujados vectorialmente sobre Lumi
TRAJES_LUMI: list[tuple[str, str]] = [
    ("ninguno", "✨ Clásico"),
    ("corona", "👑 Corona"),
    ("lentes", "🕶️ Lentes de Sol"),
    ("auriculares", "🎧 Auriculares"),
    ("gorro_mago", "🧙 Mago"),
    ("moño", "🎀 Moño"),
    ("astronauta", "🧑‍🚀 Astronauta"),
]


def _detectar_agy_path() -> str:
    en_path = shutil.which("agy")
    if en_path:
        return en_path
    candidato = os.path.join(os.path.expanduser("~"), "AppData", "Local", "agy", "bin", "agy.exe")
    if os.path.exists(candidato):
        return candidato
    return "agy"


@dataclass
class LumiSettings:
    # Proveedor de voz: "edge" | "elevenlabs"
    proveedor_voz: str = "edge"

    # Edge Neural TTS (gratis)
    voz_neural: str = "es-AR-ElenaNeural"
    velocidad_voz: int = 8

    # ElevenLabs TTS (ultra natural)
    elevenlabs_api_key: str = ""
    elevenlabs_voice_id: str = "EXAVITQu4vr4xnSDxMaL"
    elevenlabs_model: str = "eleven_flash_v2_5"

    leer_respuestas: bool = True

    # Reconocimiento y activación
    idioma_stt: str = "es-AR"
    tecla_activacion: str = "F8"
    wake_word_activo: bool = True
    wake_words: list[str] = field(
        default_factory=lambda: ["hey lumi", "ey lumi", "oye lumi", "hola lumi", "ok lumi", "lumi"]
    )
    sensibilidad_mic: int = 300

    # Personalización de Lumi (color y traje)
    lumi_color: str = "naranja"
    lumi_traje: str = "ninguno"

    # Apariencia de la pestaña superior (isla)
    modo_pill: str = "lumi_y_hora"
    hover_para_abrir: bool = True
    hover_abrir_ms: int = 130
    hover_cerrar_ms: int = 440
    iniciar_con_windows: bool = True

    # Cerebro IA independiente (gemini | groq | openai | ollama | antigravity)
    ai_provider: str = "gemini"
    ai_api_key: str = ""
    ai_model: str = "gemini-3.5-flash-lite"
    ollama_url: str = "http://127.0.0.1:11434"

    # Conexión Antigravity CLI (opcional)
    agy_path: str = field(default_factory=_detectar_agy_path)
    usar_servidor_compartido: bool = True

    @property
    def rate_str(self) -> str:
        signo = "+" if self.velocidad_voz >= 0 else ""
        return f"{signo}{self.velocidad_voz}%"

    def guardar(self) -> None:
        with open(SETTINGS_PATH, "w", encoding="utf-8") as f:
            json.dump(asdict(self), f, ensure_ascii=False, indent=2)

    @classmethod
    def cargar(cls) -> "LumiSettings":
        if not os.path.exists(SETTINGS_PATH):
            cfg = cls()
            cfg.guardar()
            return cfg
        try:
            with open(SETTINGS_PATH, "r", encoding="utf-8") as f:
                data = json.load(f)
            valid_fields = {k for k in cls.__dataclass_fields__.keys()}
            filtrado = {k: v for k, v in data.items() if k in valid_fields}
            return cls(**filtrado)
        except Exception as e:
            print(f"[Settings] Error leyendo settings.json, usando valores por defecto: {e}")
            return cls()


def aplicar_inicio_windows(activar: bool) -> bool:
    """Registra o quita a Lumi del inicio automático de Windows (HKCU\\...\\Run)."""
    try:
        import winreg

        clave_ruta = r"Software\Microsoft\Windows\CurrentVersion\Run"
        nombre_val = "LumiAssistant"
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, clave_ruta, 0, winreg.KEY_SET_VALUE) as key:
            if activar:
                py_dir = os.path.dirname(sys.executable)
                pythonw = os.path.join(py_dir, "pythonw.exe")
                exe = pythonw if os.path.exists(pythonw) else sys.executable
                script = os.path.join(BASE_DIR, "lumi.pyw")
                winreg.SetValueEx(key, nombre_val, 0, winreg.REG_SZ, f'"{exe}" "{script}"')
            else:
                try:
                    winreg.DeleteValue(key, nombre_val)
                except FileNotFoundError:
                    pass
        return True
    except Exception as e:
        print(f"[Autostart Windows]: {e}")
        return False

