# 🟠 Lumi Assistant

**Lumi** es un asistente virtual open-source para Windows estilo **Dynamic Island**, liviano, rápido y con una mascota animada a 60 FPS que vive en la parte superior de tu pantalla.

![License](https://img.shields.io/badge/license-MIT-orange)
![Platform](https://img.shields.io/badge/platform-Windows%2010%2F11-blue)
![Language](https://img.shields.io/badge/built%20with-Rust%20%2B%20Tauri%20v2-orange)
![Version](https://img.shields.io/badge/version-2.0.0-brightgreen)

---

## 🎯 Qué puede hacer Lumi

- 🎮 **Abrir y cerrar juegos y programas:** abre y cierra cualquier aplicación o juego instalado en tu PC (Google Chrome, Steam, Epic Games, GeForce NOW, Fortnite, Discord, Spotify, Word, apps de Microsoft Store, accesos directos del Menú Inicio y Escritorio).
- 📦 **Instalar y desinstalar programas:** busca, descarga e instala o desinstala programas automáticamente usando `winget` y Microsoft Store.
- 🔊 **Control total de Windows:** volumen exacto (0–100%), subir/bajar/silenciar audio, abrir carpetas (*Descargas, Documentos, Escritorio, Imágenes, Música, Videos*), cerrar pestañas o ventanas, mostrar el escritorio, apagar/prender el monitor o bloquear la PC.
- ▶️ **Reproducir videos directo en YouTube:** cuando le pedís un video, busca el resultado real y lo reproduce directamente en Google Chrome (sin dejarte en la página de búsqueda).
- 🎵 **Media universal de Windows + Spotify integrado:**
  - Detecta automáticamente música y videos reproduciéndose en **cualquier app de Windows** (YouTube, Chrome, Edge, Spotify, Apple Music) mediante SMTC nativo, con controles en la isla.
  - Conectá tu cuenta de Spotify para reproducir tus playlists, canciones o artistas y cambiar el modo (*aleatorio / en orden / repetir*) por voz.
- 🪟 **Estilo Liquid Glass (Apple) + Integración nativa de Windows:**
  - Tema **Liquid Glass** con desenfoque Acrylic real de Windows 11 (`DwmSetWindowAttribute`), bordes especulares y ventana de configuración sin bordes con controles estilo macOS (con opción para alternar al tema clásico).
  - **HUD de volumen y silencio** estilo iPhone directamente en la Dynamic Island al cambiar el volumen de Windows.
  - **Atajo rápido global `Alt + Espacio`** (estilo Spotlight) para abrir y escribirle a Lumi desde cualquier pantalla, además de `F8` y *"Lumi"*.
  - **Separación superior configurable (0–80 px)** para acoplar la isla sin superponerse con barras superiores o docks estilo macOS (Windhawk, Seelen UI, MyDockFinder).
- 🕹️ **Modo Pantalla Completa automático:** Lumi detecta automáticamente cuando estás jugando (GeForce NOW, juegos fullscreen) o viendo videos en pantalla completa y se oculta sola para no taparte la pantalla.
- 🎙️ **Voz natural + `"Lumi"` + `F8`:**
  - Hablale diciendo **"Lumi"** o manteniendo presionada la tecla `F8`.
  - Indicador visual claro en la pestaña superior cuando te escucha, piensa o habla.
  - Voces neuronales gratuitas (Argentina, México, España, Colombia y más) + soporte opcional para **ElevenLabs**.
  - Si desactivás la lectura en voz alta, Lumi abre automáticamente el cuadro de texto grande para que puedas leer su respuesta.
- 🎨 **Mascota personalizable + Trajes temáticos:**
  - Diseño malvavisco sin boca (expresión 100% por ojos) a 60 FPS con 6 colores y varios accesorios.
  - Modo **🎉 Temático automático** que cambia el traje según la época del año (🎅 gorro navideño en diciembre, 🎃 sombrero de bruja en Halloween, 💘 corazón en San Valentín, 🌸 flor en primavera).
- 📅 **Google Calendar y 💬 WhatsApp (opcionales):** leé tus eventos de calendario y controlá tu PC desde tu propio chat de WhatsApp por texto o notas de voz.
- 🔄 **Actualizador automático:** revisa GitHub al iniciar y te avisa si hay una versión nueva disponible.

---

## 💬 Ejemplos de uso (voz o texto)

### 🎮 Juegos y Programas
- *"Lumi, abrí GeForce NOW"* / *"abrí Fortnite"* / *"abrí Discord"*
- *"Lumi, abrí Google Chrome"* / *"cerrá Chrome"*
- *"Lumi, instalame VLC"* / *"desinstalá tal programa"*

### ▶️ YouTube y 🎵 Spotify
- *"Lumi, reproducí en YouTube el último video de..."*
- *"Lumi, poné mi playlist de gym en aleatorio en Spotify"*
- *"Lumi, pausá la música"* / *"pasá a la siguiente canción"*

### 💻 Volumen y Control de PC
- *"Lumi, poné el volumen en 50"* / *"muteá la compu"*
- *"Lumi, abrí la carpeta de Descargas"*
- *"Lumi, cerrá esta pestaña"* / *"mostrá el escritorio"* / *"bloqueá la PC"*

### 🎨 Personalización y Ajustes por voz
- *"Lumi, ponete el traje temático"* / *"ponete la corona"* / *"cambiá tu color a rosa"*
- *"Lumi, desactivá el widget de música"* / *"desactivá la lectura en voz alta"*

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

El ejecutable final queda en `target/release/lumi.exe` (junto a `WebView2Loader.dll` si compilás con `gnu`). Ejecutalo y Lumi aparecerá arriba de tu pantalla y en la bandeja del sistema de Windows.

---

## ⚙️ Configuración rápida (1 minuto)

Hacé clic derecho en el ícono de **Lumi** en la bandeja del sistema (o tocá ⚙️ en la isla) para abrir la ventana de Configuración:

1. **Cerebro IA (`🔌 Conexiones → 🧠 Cerebro IA`):**
   - **Google Gemini (recomendado, gratis):** creá tu API Key en [Google AI Studio](https://aistudio.google.com/apikey) y pegala en Lumi.
   - **Groq (gratis y ultra rápido):** creá tu API Key en [Groq Console](https://console.groq.com/keys).
   - **OpenAI:** pegá tu API Key de OpenAI.
   - **Ollama Local (100% offline):** instalá [Ollama](https://ollama.com) y elegí tu modelo local.
2. **Spotify (`🔌 Conexiones → 🎵 Spotify`, opcional):**
   - Creá una app en [Spotify Developer Dashboard](https://developer.spotify.com/dashboard) con Redirect URI `http://127.0.0.1:8888/callback` y Web API habilitado.
   - Copiá el **Client ID** (32 caracteres), pegalo en Lumi y tocá **Conectar Spotify**.
3. **Personalizar y Pestaña (`🎨 Personalizar` / `✨ Pestaña`):**
   - Elegí color, traje (o **🎉 Temático**), activá o desactivá el widget de música, el ocultado en pantalla completa y el inicio automático con Windows.

> Todos tus ajustes se guardan automáticamente en `settings.json` (ignorado por Git para proteger tus claves).

---

## 📄 Licencia

Distribuido bajo licencia **MIT**. Consultá [LICENSE](LICENSE) para más información.
