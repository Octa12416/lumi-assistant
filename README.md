# ✨ Lumi Assistant

Asistente de escritorio open source con **Isla Dinámica a 60 FPS** para Windows, impulsado por **PySide6**, **ElevenLabs / Edge Neural TTS** y **Antigravity CLI**.

## Características principales

- **Mascota animada "Lumi" (sin boca, 100% expresiva por ojos):**
  - Parpadea, inclina la cabeza al escucharte, mira hacia el cuadro de texto mientras escribís, hace cara pensativa con burbujitas, baila con notitas musicales cuando suena Spotify y salta/guiña el ojo al hacerle clic.
- **Vestidor visual (🎨 Personalizar):**
  - 6 colores (*Naranja Solar*, *Dorado Real*, *Rosa Sakura*, *Violeta Galaxia*, *Celeste Neón*, *Menta Fresca*) y 7 accesorios (*Clásico*, *Corona*, *Lentes de Sol*, *Auriculares*, *Mago*, *Moño*, *Astronauta*), con vista previa en vivo.
- **Isla Dinámica con globo de diálogo:**
  - En reposo se mantiene diminuta y centrada arriba (*Lumi + hora*, *solo Lumi* o *solo hora*).
  - Al pasar el mouse o hablarle se expande suavemente con Lumi grande hablando en un globo de diálogo y links clickeables.
- **Activación por voz (`"Hey Lumi"`) + `F8` y auto-configuración por voz:**
  - Podés controlar a Lumi hablándole (*"desactivá la activación por voz"*, *"mostrá solo la hora"*, *"ponete los lentes"*, *"cambiá la voz a Tomás"*, *"abrí la configuración"*).
- **Voz rápida en memoria (ElevenLabs + Edge TTS):**
  - Soporta **ElevenLabs** (ultra natural, API Key guardada solo localmente en `settings.json`) y **Edge Neural TTS** (gratis, 8 voces en español), reproduciendo por frases sin esperas innecesarias.
- **Integraciones:**
  - **Google Workspace / Calendar:** consulta todos tus calendarios en paralelo y responde preguntas puntuales (*"¿qué toca almorzar hoy?"*) o tu agenda completa.
  - **Spotify:** muestra la canción actual en una píldora musical con controles `⏮ ⏯ ⏭` solo cuando suena `Spotify.exe` (ignora navegadores/series).
  - **Antigravity, Notion, Vercel, GitHub (`gh`) y Supabase.**
- **Ventana unificada en la barra de tareas** con pastilla grande sincronizada en vivo, auto-guardado instantáneo e ícono propio de Lumi.

## Instalación

Requiere **Python 3.10+** en Windows.

```bash
git clone https://github.com/<tu-usuario>/lumi-assistant.git
cd lumi-assistant
pip install -r requirements.txt
```

## Uso

Hacé doble clic en `iniciar_lumi.bat` o ejecutá:

```bash
pythonw lumi.pyw
```

- **Pestañita superior:** pasá el mouse por arriba para abrir el globo de diálogo o mantené **F8** para hablar.
- **Configuración y Conexiones:** hacé clic en **⚙️ Config** en la pestaña o en el ícono de **Lumi** en la barra de tareas. Todos los cambios se guardan automáticamente en `settings.json` (ignorado por Git).

## Estructura del proyecto

```text
lumi-assistant/
├── lumi.pyw                # Punto de entrada principal (sin consola)
├── iniciar_lumi.bat        # Lanzador rápido para Windows
├── requirements.txt        # Dependencias Python
├── settings.example.json   # Plantilla de configuración
└── lumi/
    ├── mascot.py           # Bichito Lumi 60 FPS (ojos expresivos, trajes, colores)
    ├── island_ui.py        # Isla dinámica superior + globo de diálogo
    ├── hub_window.py       # Ventana unificada (pastilla grande, vestidor, conexiones)
    ├── voice.py            # ElevenLabs + Edge TTS en memoria + listener "Hey Lumi"
    ├── local_commands.py   # Auto-configuración por voz y Google Calendar multi-calendario
    ├── spotify_tracker.py  # Detector exclusivo de Spotify.exe + controles multimedia
    ├── agy_client.py       # Conexión con Antigravity CLI
    ├── widgets.py          # Panel de conexiones, monitor PC y portapapeles
    └── settings.py         # Persistencia JSON y catálogos
```

## Licencia

[MIT](LICENSE)
