# 🟠 Lumi Assistant

**Lumi** es un asistente virtual open-source para Windows estilo **Dynamic Island**, liviano, rápido y con una mascota animada a 60 FPS que vive en la parte superior de tu pantalla.

![License](https://img.shields.io/badge/license-MIT-orange)
![Platform](https://img.shields.io/badge/platform-Windows%2010%2F11-blue)
![Version](https://img.shields.io/badge/version-2.0.0-brightgreen)

---

## ✨ Características principales

- **Mascota animada "Lumi" a 60 FPS:** diseño malvavisco sin boca (expresión 100% por ojos), 6 paletas de color y **trajes vectoriales**, incluyendo modo **🎉 Temático automático** que cambia según la festividad del año (🎅 gorro navideño en diciembre, 🎃 sombrero de bruja en Halloween, 💘 corazón en San Valentín, 🌸 flor en primavera).
- **Isla Dinámica superior:** píldora discreta y centrada que se despliega con animaciones fluidas al pasar el mouse. Si desactivás la lectura en voz alta, se abre automáticamente para que puedas leer cada respuesta.
- **Voz natural + `"Lumi"` + `F8`:**
  - Activación por voz diciendo **"Lumi"** o manteniendo presionada la tecla `F8`.
  - Indicador visual en vivo en la pestaña con punto parpadeante y barras de micrófono.
  - Voces neuronales gratuitas de **Microsoft Edge** (Argentina, México, España, Colombia y más) + soporte opcional para **ElevenLabs**.
- **Cerebro IA a elección:** conectá **Google Gemini** (`gemini-3.5-flash-lite`, gratis), **Groq** (`llama-3.3-70b-versatile`, gratis), **OpenAI** u **Ollama local** (100% offline).
- **Control real de Windows:**
  - Abrir y cerrar cualquier programa o juego instalado (Chrome, Steam, Epic, GeForce NOW, apps de Store, etc.).
  - Instalar y desinstalar programas automáticamente (`winget` y Microsoft Store).
  - Control exacto de volumen (0–100% y silencio), carpetas, pestañas, ventanas y pantalla.
  - Reproducción directa de videos en **YouTube** en Google Chrome.
- **Spotify integrado:**
  - Píldora flotante con portada real del álbum y controles (anterior, pausa/play, siguiente) que aparece solo cuando suena Spotify.
  - Conexión OAuth con tu cuenta de Spotify para reproducir tus playlists, canciones y cambiar el modo (aleatorio / repetir) por voz.
- **WhatsApp (opcional):** puente local por QR para mandar mensajes o notas de voz desde tu propio chat de WhatsApp y controlar la PC desde el teléfono.
- **Actualizador automático:** consulta GitHub para avisarte si hay una versión más nueva disponible.

---

## 🚀 Instalación y compilación

### Requisitos
- **Windows 10 / 11** (WebView2 ya viene preinstalado en Windows 11).
- [Rust](https://rustup.rs/) (`stable-x86_64-pc-windows-gnu` o `msvc`).

### Compilar desde el código fuente
```bash
git clone https://github.com/Octa12416/lumi-assistant.git
cd lumi-assistant
cargo build --release
```

Al terminar, el ejecutable queda en `target/release/lumi.exe` (junto a `WebView2Loader.dll` si compilás con `gnu`). Ejecutalo y Lumi aparecerá arriba de tu pantalla y en la bandeja del sistema.

---

## ⚙️ Configuración inicial (1 minuto)

Hacé clic derecho en el ícono de **Lumi** en la bandeja del sistema (o tocá ⚙️ en la isla) para abrir el Hub:

1. **Cerebro IA (`🔌 Conexiones → 🧠 Cerebro IA`):**
   - **Google Gemini (recomendado, gratis):** sacá tu API Key en [Google AI Studio](https://aistudio.google.com/apikey) y pegala en Lumi.
   - **Groq (gratis y súper rápido):** sacá tu API Key en [Groq Console](https://console.groq.com/keys).
   - **Ollama Local (offline):** instalá [Ollama](https://ollama.com) y elegí tu modelo local.
2. **Spotify (`🔌 Conexiones → 🎵 Spotify`, opcional):**
   - Creá una app en [Spotify Developer Dashboard](https://developer.spotify.com/dashboard) con Redirect URI `http://127.0.0.1:8888/callback` y Web API habilitado.
   - Copiá el **Client ID** (32 caracteres), pegalo en Lumi y tocá **Conectar Spotify**.
3. **Personalizar (`🎨 Personalizar`):**
   - Elegí el color y el traje de Lumi (probá **🎉 Temático** para que cambie solo según la época del año).

> Todos tus cambios se guardan automáticamente en `settings.json` (ignorado por Git para proteger tus claves).

---

## 💬 Ejemplos de cosas que le podés pedir

- *"Lumi, abrí Chrome y reproducí en YouTube el último video de..."*
- *"Lumi, poné el volumen en 40"* / *"muteá la compu"*
- *"Lumi, cerrá Discord"* / *"instalame VLC"* / *"desinstalá..."*
- *"Lumi, poné mi playlist de entrenamiento en aleatorio en Spotify"*
- *"Lumi, ponete el traje temático"* / *"cambiá tu color a rosa"* / *"desactivá la lectura en voz alta"*

---

## 📄 Licencia

Distribuido bajo licencia **MIT**. Consultá [LICENSE](LICENSE) para más información.
