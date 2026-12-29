# ✨ Lumi Assistant

Asistente de escritorio **100% independiente y open source** con **Isla Dinámica a 60 FPS** para Windows, impulsado por **PySide6**, **IA multi-proveedor (Gemini, Groq, OpenAI, Ollama local)** y **ElevenLabs / Edge Neural TTS**.

## Características principales

- **Cerebro IA independiente (sin depender de tener otra app abierta):**
  - Compatible con **Google Gemini** (gratis, 1-2 s), **Groq / Llama 3.3** (gratis, <1 s), **OpenAI**, **Ollama local (100% offline)** y **Antigravity CLI** opcional.
  - Memoria conversacional de los últimos turnos para entender contexto, sinónimos y referencias naturales.
- **Lanzador universal de programas y juegos en Windows (verificado):**
  - Escanea automáticamente el Menú Inicio, Escritorio y todas las apps/juegos instalados (`Get-StartApps`: Chrome, Spotify, Discord, Steam, Epic Games, GeForce NOW, Fortnite, VS Code, etc.).
  - **Sin respuestas falsas:** verifica el resultado real de cada acción antes de responder; si un programa o juego no existe en la PC, lo informa con honestidad.
- **Mascota animada "Lumi" (forma de malvavisco, sin boca, 100% expresiva por ojos):**
  - Parpadea, inclina la cabeza al escucharte, mira hacia el cuadro de texto mientras escribís, hace cara pensativa con burbujitas, baila con notitas musicales cuando suena Spotify y salta/guiña el ojo al hacerle clic.
- **Vestidor visual (🎨 Personalizar):**
  - 6 colores (*Naranja Solar*, *Dorado Real*, *Rosa Sakura*, *Violeta Galaxia*, *Celeste Neón*, *Menta Fresca*) y 7 accesorios (*Clásico*, *Corona*, *Lentes de Sol*, *Auriculares*, *Mago*, *Moño*, *Astronauta*), con vista previa en vivo.
- **Isla Dinámica discreta + globo de diálogo:**
  - En reposo se mantiene diminuta y centrada arriba (*Lumi + hora*, *solo Lumi* o *solo hora*).
  - Al hablarle por voz responde sin abrirse en grande para no tapar tu pantalla; pasás el mouse por arriba y se despliega el globo de diálogo con toda la conversación y links clickeables.
- **Píldora de Spotify:**
  - Muestra la **portada real del álbum**, título, artista y controles vectoriales naranjas (`|<`, `❚❚`, `>|`) solo cuando suena `Spotify.exe` (ignora navegadores/series).
- **Voz rápida en memoria (ElevenLabs + Edge TTS) + `"Hey Lumi"` / `F8`:**
  - Podés controlar cualquier configuración de Lumi con lenguaje natural y configurar inicio automático con Windows.
- **Integraciones:** Google Calendar (multi-calendario), Spotify, WhatsApp (opcional con GOWA local), Notion, Vercel, GitHub y Supabase.

## Instalación

Requiere **Python 3.10+** en Windows.

```bash
git clone https://github.com/Octa12416/lumi-assistant.git
cd lumi-assistant
pip install -r requirements.txt
```

## Uso

Hacé doble clic en `iniciar_lumi.bat` o ejecutá:

```bash
pythonw lumi.pyw
```

1. Abrí **⚙️ Config** (desde la pestañita arriba o clic derecho en el ícono de **Lumi** en la bandeja del sistema).
2. En **🔌 Conexiones → 🧠 Cerebro IA**, elegí **Google Gemini** o **Groq** (ambos tienen plan gratuito) y pegá tu API Key, o elegí **Ollama** para usarlo 100% offline.
3. Mantené **F8** (o decí *"Hey Lumi"*) y pedile lo que quieras: abrir juegos/programas, buscar en Chrome/YouTube, controlar Spotify, consultar tus calendarios o cambiar la apariencia de Lumi.

## Estructura del proyecto

```text
lumi-assistant/
├── lumi.pyw                # Punto de entrada principal (sin consola)
├── iniciar_lumi.bat        # Lanzador rápido para Windows
├── requirements.txt        # Dependencias Python
├── settings.example.json   # Plantilla de configuración
└── lumi/
    ├── agy_client.py       # Cerebro IA multi-proveedor (Gemini/Groq/OpenAI/Ollama/Antigravity)
    ├── actions.py          # Ejecutor verificado de acciones (nunca miente si algo falla)
    ├── app_launcher.py     # Escáner y lanzador universal de apps y juegos de Windows
    ├── mascot.py           # Bichito Lumi malvavisco 60 FPS (ojos expresivos, trajes, colores)
    ├── island_ui.py        # Isla dinámica superior + globo de diálogo + píldora Spotify
    ├── hub_window.py       # Ventana unificada (pastilla grande, vestidor, conexiones, IA)
    ├── voice.py            # ElevenLabs + Edge TTS en memoria + listener "Hey Lumi"
    ├── spotify_tracker.py  # Detector exclusivo de Spotify.exe + portada de álbum + controles
    ├── whatsapp_bridge.py  # Puente opcional local de WhatsApp por QR
    ├── widgets.py          # Panel de conexiones, monitor PC y portapapeles
    └── settings.py         # Persistencia JSON, inicio con Windows y catálogos
```

## Licencia

[MIT](LICENSE)
