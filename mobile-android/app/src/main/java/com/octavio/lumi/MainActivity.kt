package com.octavio.lumi

import android.Manifest
import android.annotation.SuppressLint
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.graphics.Color
import android.graphics.drawable.GradientDrawable
import android.media.AudioAttributes
import android.media.AudioFocusRequest
import android.media.AudioFormat
import android.media.AudioManager
import android.media.AudioRecord
import android.media.MediaPlayer
import android.media.MediaRecorder
import android.media.ToneGenerator
import android.os.Bundle
import android.os.Handler
import android.os.Looper
import android.speech.RecognitionListener
import android.speech.RecognizerIntent
import android.speech.SpeechRecognizer
import android.text.InputType
import android.util.Base64
import android.view.Gravity
import android.view.View
import android.view.WindowManager
import android.webkit.JavascriptInterface
import android.webkit.WebChromeClient
import android.webkit.WebResourceError
import android.webkit.WebResourceRequest
import android.webkit.WebSettings
import android.webkit.WebView
import android.webkit.WebViewClient
import android.widget.Button
import android.widget.EditText
import android.widget.FrameLayout
import android.widget.LinearLayout
import android.widget.TextView
import android.widget.Toast
import androidx.appcompat.app.AppCompatActivity
import androidx.core.app.ActivityCompat
import androidx.core.content.ContextCompat
import org.json.JSONObject
import org.vosk.Model
import org.vosk.Recognizer
import java.io.File
import java.io.FileOutputStream
import java.util.concurrent.atomic.AtomicBoolean

class MainActivity : AppCompatActivity() {

    private enum class ListenMode {
        STOPPED,
        WAKE_SILENT,
        COMMAND_LISTENING,
        BUSY
    }

    private val prefsName = "lumi_mobile_prefs"
    private val keyServerUrl = "server_url"
    private val reqAudioPerm = 1001

    private val mainHandler = Handler(Looper.getMainLooper())
    private lateinit var rootFrame: FrameLayout
    private lateinit var webView: WebView
    private lateinit var setupContainer: LinearLayout
    private lateinit var urlInput: EditText
    private lateinit var setupErrorText: TextView
    private lateinit var audioManager: AudioManager

    private var speechRecognizer: SpeechRecognizer? = null
    private var mediaPlayer: MediaPlayer? = null
    private var audioFocusRequest: AudioFocusRequest? = null

    // Stage 1: Silent offline Vosk wake-word detector (ZERO beeps, ZERO music pauses!)
    private var voskModel: Model? = null
    private val voskLoading = AtomicBoolean(false)
    private val wakeLoopActive = AtomicBoolean(false)
    private var wakeThread: Thread? = null

    @Volatile
    private var mode: ListenMode = ListenMode.STOPPED
    @Volatile
    private var pageLoaded: Boolean = false
    @Volatile
    private var isForeground: Boolean = false

    private val wakeWords = listOf("lumi", "lumen", "lunes", "yumi", "rumi", "hey lumi")
    private val voskGrammar = "[\"lumi\", \"lumen\", \"lunes\", \"yumi\", \"rumi\", \"hey lumi\", \"[unk]\"]"

    @SuppressLint("SetJavaScriptEnabled")
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        window.addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)
        audioManager = getSystemService(Context.AUDIO_SERVICE) as AudioManager

        rootFrame = FrameLayout(this).apply {
            setBackgroundColor(Color.parseColor("#07070B"))
        }

        webView = WebView(this).apply {
            setBackgroundColor(Color.parseColor("#07070B"))
            settings.javaScriptEnabled = true
            settings.domStorageEnabled = true
            settings.mediaPlaybackRequiresUserGesture = false
            settings.cacheMode = WebSettings.LOAD_DEFAULT
            addJavascriptInterface(LumiJsBridge(), "LumiAndroid")
            webChromeClient = WebChromeClient()
            webViewClient = object : WebViewClient() {
                override fun onPageFinished(view: WebView?, url: String?) {
                    super.onPageFinished(view, url)
                    pageLoaded = true
                    if (hasAudioPermission()) {
                        ensureVoskLoadedAndStartWake()
                    } else {
                        requestAudioPermission()
                    }
                }

                override fun onReceivedError(
                    view: WebView?,
                    request: WebResourceRequest?,
                    error: WebResourceError?
                ) {
                    super.onReceivedError(view, request, error)
                    if (request?.isForMainFrame == true) {
                        pageLoaded = false
                        stopAllListening()
                        showSetup("No pude conectar con tu PC. Revisá que Lumi esté abierto y que estés en el mismo Wi-Fi.")
                    }
                }
            }
        }

        setupContainer = buildSetupView()

        rootFrame.addView(
            webView,
            FrameLayout.LayoutParams(
                FrameLayout.LayoutParams.MATCH_PARENT,
                FrameLayout.LayoutParams.MATCH_PARENT
            )
        )
        rootFrame.addView(
            setupContainer,
            FrameLayout.LayoutParams(
                FrameLayout.LayoutParams.MATCH_PARENT,
                FrameLayout.LayoutParams.MATCH_PARENT
            )
        )
        setContentView(rootFrame)

        val deepUrl = extractDeepLinkUrl(intent)
        val savedUrl = getSavedUrl()
        when {
            !deepUrl.isNullOrBlank() -> {
                saveUrl(deepUrl)
                connectToUrl(deepUrl)
            }
            !savedUrl.isNullOrBlank() -> connectToUrl(savedUrl)
            else -> showSetup(null)
        }
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        setIntent(intent)
        val deepUrl = extractDeepLinkUrl(intent)
        if (!deepUrl.isNullOrBlank()) {
            saveUrl(deepUrl)
            stopAllListening()
            stopAudioPlayer()
            releaseAudioFocus()
            connectToUrl(deepUrl)
            Toast.makeText(this, "Conectado a tu PC", Toast.LENGTH_SHORT).show()
        }
    }

    private fun extractDeepLinkUrl(intent: Intent?): String? {
        val data = intent?.data ?: return null
        if (data.scheme != "lumi" || data.host != "connect") return null
        val raw = data.getQueryParameter("url")?.trim().orEmpty()
        return if (raw.startsWith("http://") || raw.startsWith("https://")) raw else null
    }

    private fun buildSetupView(): LinearLayout {
        val dp = resources.displayMetrics.density
        val pad = (28 * dp).toInt()

        return LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            gravity = Gravity.CENTER
            setPadding(pad, pad, pad, pad)
            setBackgroundColor(Color.parseColor("#07070B"))

            val title = TextView(this@MainActivity).apply {
                text = "Lumi Mobile"
                textSize = 30f
                setTextColor(Color.parseColor("#FFF4E8"))
                gravity = Gravity.CENTER
            }

            val subtitle = TextView(this@MainActivity).apply {
                text = "Escaneá el QR de Lumi Hub en tu PC\no pegá acá el link de Lumi Mobile:"
                textSize = 14f
                setTextColor(Color.parseColor("#B5B0AA"))
                gravity = Gravity.CENTER
                setPadding(0, (12 * dp).toInt(), 0, (24 * dp).toInt())
            }

            val inputBg = GradientDrawable().apply {
                setColor(Color.parseColor("#161620"))
                cornerRadius = 16 * dp
                setStroke((1 * dp).toInt(), Color.parseColor("#33FF8C24"))
            }

            urlInput = EditText(this@MainActivity).apply {
                hint = "http://192.168.1.x:3745/?t=..."
                setHintTextColor(Color.parseColor("#6E6A66"))
                setTextColor(Color.WHITE)
                textSize = 14f
                inputType = InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_VARIATION_URI
                background = inputBg
                setPadding((16 * dp).toInt(), (14 * dp).toInt(), (16 * dp).toInt(), (14 * dp).toInt())
                setSingleLine(true)
            }

            setupErrorText = TextView(this@MainActivity).apply {
                text = ""
                textSize = 13f
                setTextColor(Color.parseColor("#FF7A59"))
                gravity = Gravity.CENTER
                setPadding(0, (12 * dp).toInt(), 0, (12 * dp).toInt())
                visibility = View.GONE
            }

            val btnBg = GradientDrawable().apply {
                setColor(Color.parseColor("#FF8C24"))
                cornerRadius = 18 * dp
            }

            val connectBtn = Button(this@MainActivity).apply {
                text = "Conectar con Lumi"
                setTextColor(Color.parseColor("#110D08"))
                textSize = 16f
                isAllCaps = false
                background = btnBg
                setPadding((24 * dp).toInt(), (14 * dp).toInt(), (24 * dp).toInt(), (14 * dp).toInt())
                setOnClickListener {
                    val raw = urlInput.text.toString().trim()
                    if (!raw.startsWith("http://") && !raw.startsWith("https://")) {
                        setupErrorText.text = "Pegá el link completo empezando con http://"
                        setupErrorText.visibility = View.VISIBLE
                        return@setOnClickListener
                    }
                    saveUrl(raw)
                    connectToUrl(raw)
                }
            }

            val tip = TextView(this@MainActivity).apply {
                text = "Tip: Una vez conectada, tocá el estado arriba para cambiar la PC."
                textSize = 12f
                setTextColor(Color.parseColor("#77726E"))
                gravity = Gravity.CENTER
                setPadding(0, (24 * dp).toInt(), 0, 0)
            }

            addView(title)
            addView(subtitle)
            addView(
                urlInput,
                LinearLayout.LayoutParams(
                    LinearLayout.LayoutParams.MATCH_PARENT,
                    LinearLayout.LayoutParams.WRAP_CONTENT
                )
            )
            addView(setupErrorText)
            val btnParams = LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT,
                LinearLayout.LayoutParams.WRAP_CONTENT
            ).apply {
                topMargin = (18 * dp).toInt()
            }
            addView(connectBtn, btnParams)
            addView(tip)
        }
    }

    private fun showSetup(errorMsg: String?) {
        setupContainer.visibility = View.VISIBLE
        webView.visibility = View.GONE
        val saved = getSavedUrl()
        if (!saved.isNullOrBlank() && urlInput.text.isNullOrBlank()) {
            urlInput.setText(saved)
        }
        if (!errorMsg.isNullOrBlank()) {
            setupErrorText.text = errorMsg
            setupErrorText.visibility = View.VISIBLE
        } else {
            setupErrorText.visibility = View.GONE
        }
    }

    private fun connectToUrl(url: String) {
        setupContainer.visibility = View.GONE
        webView.visibility = View.VISIBLE
        pageLoaded = false
        webView.loadUrl(url)
    }

    private fun getSavedUrl(): String? {
        return getSharedPreferences(prefsName, Context.MODE_PRIVATE).getString(keyServerUrl, null)
    }

    private fun saveUrl(url: String) {
        getSharedPreferences(prefsName, Context.MODE_PRIVATE)
            .edit()
            .putString(keyServerUrl, url)
            .apply()
    }

    private fun hasAudioPermission(): Boolean {
        return ContextCompat.checkSelfPermission(
            this,
            Manifest.permission.RECORD_AUDIO
        ) == PackageManager.PERMISSION_GRANTED
    }

    private fun requestAudioPermission() {
        ActivityCompat.requestPermissions(
            this,
            arrayOf(Manifest.permission.RECORD_AUDIO),
            reqAudioPerm
        )
    }

    override fun onRequestPermissionsResult(
        requestCode: Int,
        permissions: Array<out String>,
        grantResults: IntArray
    ) {
        super.onRequestPermissionsResult(requestCode, permissions, grantResults)
        if (requestCode == reqAudioPerm && grantResults.isNotEmpty() && grantResults[0] == PackageManager.PERMISSION_GRANTED) {
            if (pageLoaded) ensureVoskLoadedAndStartWake()
        } else {
            Toast.makeText(this, "Necesito permiso de micrófono para escuchar 'Lumi'", Toast.LENGTH_LONG).show()
        }
    }

    override fun onResume() {
        super.onResume()
        isForeground = true
        if (pageLoaded && hasAudioPermission() && mode == ListenMode.STOPPED) {
            ensureVoskLoadedAndStartWake()
        }
    }

    override fun onPause() {
        super.onPause()
        isForeground = false
        stopAllListening()
        stopAudioPlayer()
        releaseAudioFocus()
    }

    override fun onDestroy() {
        super.onDestroy()
        stopAllListening()
        stopAudioPlayer()
        releaseAudioFocus()
        try {
            voskModel?.close()
        } catch (_: Exception) {
        }
        voskModel = null
    }

    private fun evalJs(script: String) {
        mainHandler.post {
            webView.evaluateJavascript(script, null)
        }
    }

    private fun jsQuote(s: String): String = JSONObject.quote(s)

    // =========================================================================
    // AUDIO FOCUS (Google Assistant behavior: pause music ONLY when summoned,
    // resume music automatically when Lumi finishes answering!)
    // =========================================================================
    private fun requestAssistantAudioFocus() {
        try {
            val attrs = AudioAttributes.Builder()
                .setUsage(AudioAttributes.USAGE_ASSISTANT)
                .setContentType(AudioAttributes.CONTENT_TYPE_SPEECH)
                .build()
            val req = AudioFocusRequest.Builder(AudioManager.AUDIOFOCUS_GAIN_TRANSIENT)
                .setAudioAttributes(attrs)
                .setWillPauseWhenDucked(false)
                .build()
            audioFocusRequest = req
            audioManager.requestAudioFocus(req)
        } catch (_: Exception) {
        }
    }

    private fun releaseAudioFocus() {
        try {
            audioFocusRequest?.let { audioManager.abandonAudioFocusRequest(it) }
        } catch (_: Exception) {
        }
        audioFocusRequest = null
    }

    // =========================================================================
    // STAGE 1: 100% OFFLINE SILENT VOSK WAKE-WORD DETECTOR
    // Uses raw AudioRecord (no SpeechRecognizer loop, no beeps, no music pause!)
    // =========================================================================
    private fun ensureVoskLoadedAndStartWake() {
        if (voskModel != null) {
            startSilentWakeLoop()
            return
        }
        if (!voskLoading.compareAndSet(false, true)) return

        evalJs("window.__lumiNativeMood && window.__lumiNativeMood('idle', 'Preparando escucha silenciosa...');")
        Thread {
            try {
                val modelDir = unpackVoskModelIfNeeded()
                val loaded = Model(modelDir.absolutePath)
                voskModel = loaded
                voskLoading.set(false)
                mainHandler.post {
                    if (isForeground && pageLoaded && mode != ListenMode.COMMAND_LISTENING && mode != ListenMode.BUSY) {
                        startSilentWakeLoop()
                    }
                }
            } catch (_: Exception) {
                voskLoading.set(false)
                evalJs("window.__lumiNativeMood && window.__lumiNativeMood('idle', 'Tocá a Lumi para hablar');")
            }
        }.start()
    }

    private fun unpackVoskModelIfNeeded(): File {
        val targetDir = File(filesDir, "vosk-model-es")
        val sentinel = File(targetDir, ".ready_v1")
        if (sentinel.exists()) return targetDir
        targetDir.deleteRecursively()
        targetDir.mkdirs()
        copyAssetFolder("model-es", targetDir)
        sentinel.writeText("ok")
        return targetDir
    }

    private fun copyAssetFolder(assetPath: String, destDir: File) {
        val entries = assets.list(assetPath) ?: return
        if (entries.isEmpty()) {
            assets.open(assetPath).use { input ->
                FileOutputStream(destDir).use { output ->
                    input.copyTo(output)
                }
            }
        } else {
            destDir.mkdirs()
            for (name in entries) {
                val subAsset = "$assetPath/$name"
                val subDest = File(destDir, name)
                val subEntries = assets.list(subAsset)
                if (subEntries != null && subEntries.isNotEmpty()) {
                    copyAssetFolder(subAsset, subDest)
                } else {
                    assets.open(subAsset).use { input ->
                        FileOutputStream(subDest).use { output ->
                            input.copyTo(output)
                        }
                    }
                }
            }
        }
    }

    @SuppressLint("MissingPermission")
    private fun startSilentWakeLoop() {
        mainHandler.post {
            if (!isForeground || !pageLoaded || !hasAudioPermission()) return@post
            val model = voskModel ?: return@post
            if (wakeLoopActive.get()) return@post

            stopSpeechRecognizerOnly()
            releaseAudioFocus()
            mode = ListenMode.WAKE_SILENT
            wakeLoopActive.set(true)
            evalJs("window.__lumiNativeMood && window.__lumiNativeMood('idle', \"Escuchando 'Lumi'\");")

            val t = Thread {
                val sampleRate = 16000
                val minBuf = AudioRecord.getMinBufferSize(
                    sampleRate,
                    AudioFormat.CHANNEL_IN_MONO,
                    AudioFormat.ENCODING_PCM_16BIT
                )
                val bufferSize = maxOf(minBuf * 2, 8192)
                var recorder: AudioRecord? = null
                var recognizer: Recognizer? = null

                try {
                    // VOICE_RECOGNITION avoids aggressive AGC and NEVER takes audio focus or beeps
                    val rec = AudioRecord(
                        MediaRecorder.AudioSource.VOICE_RECOGNITION,
                        sampleRate,
                        AudioFormat.CHANNEL_IN_MONO,
                        AudioFormat.ENCODING_PCM_16BIT,
                        bufferSize
                    )
                    recorder = rec
                    if (rec.state != AudioRecord.STATE_INITIALIZED) {
                        wakeLoopActive.set(false)
                        return@Thread
                    }
                    val voskRec = Recognizer(model, sampleRate.toFloat(), voskGrammar)
                    recognizer = voskRec
                    val pcm = ShortArray(2048)
                    rec.startRecording()

                    while (wakeLoopActive.get() && isForeground && mode == ListenMode.WAKE_SILENT) {
                        val read = rec.read(pcm, 0, pcm.size)
                        if (read <= 0) continue

                        val isFinal = voskRec.acceptWaveForm(pcm, read)
                        val jsonStr = if (isFinal) voskRec.result else voskRec.partialResult
                        val heard = extractVoskText(jsonStr)
                        if (heard.isNotEmpty() && containsWakeWord(heard)) {
                            wakeLoopActive.set(false)
                            try {
                                rec.stop()
                                rec.release()
                            } catch (_: Exception) {
                            }
                            recorder = null
                            try {
                                voskRec.close()
                            } catch (_: Exception) {
                            }
                            recognizer = null
                            // Small breath so mic hardware is fully released before SpeechRecognizer opens
                            mainHandler.postDelayed({
                                if (isForeground && pageLoaded) {
                                    startCommandListening()
                                }
                            }, 120)
                            return@Thread
                        }
                    }
                } catch (_: Exception) {
                } finally {
                    wakeLoopActive.set(false)
                    try {
                        recorder?.stop()
                    } catch (_: Exception) {
                    }
                    try {
                        recorder?.release()
                    } catch (_: Exception) {
                    }
                    try {
                        recognizer?.close()
                    } catch (_: Exception) {
                    }
                }
            }
            wakeThread = t
            t.start()
        }
    }

    private fun stopSilentWakeLoop() {
        wakeLoopActive.set(false)
        val t = wakeThread
        wakeThread = null
        if (t != null && t != Thread.currentThread()) {
            try {
                t.join(250)
            } catch (_: Exception) {
            }
        }
    }

    private fun extractVoskText(jsonStr: String?): String {
        if (jsonStr.isNullOrBlank()) return ""
        return try {
            val obj = JSONObject(jsonStr)
            (obj.optString("text").ifEmpty { obj.optString("partial") }).lowercase().trim()
        } catch (_: Exception) {
            ""
        }
    }

    private fun containsWakeWord(text: String): Boolean {
        val tokens = text.split(" ").filter { it.isNotBlank() && it != "[unk]" }
        if (tokens.isEmpty()) return false
        val joined = tokens.joinToString(" ")
        return wakeWords.any { w -> tokens.contains(w) || joined.contains(w) }
    }

    // =========================================================================
    // STAGE 2: ONE-SHOT COMMAND LISTENING (ONLY after "Lumi" or tap!)
    // Gently pauses music via AudioFocus, captures full Spanish command,
    // plays Lumi's reply, then resumes music and returns to silent wake mode!
    // =========================================================================
    private fun startCommandListening() {
        mainHandler.post {
            if (!isForeground || !pageLoaded) return@post
            if (!hasAudioPermission()) {
                requestAudioPermission()
                return@post
            }
            stopSilentWakeLoop()
            stopAudioPlayer()
            stopSpeechRecognizerOnly()

            mode = ListenMode.COMMAND_LISTENING
            requestAssistantAudioFocus()
            playChime()
            evalJs("window.__lumiNativeMood && window.__lumiNativeMood('listening', 'Escuchándote...');")
            evalJs("window.__lumiNativeHeard && window.__lumiNativeHeard('Hablame...');")

            if (!SpeechRecognizer.isRecognitionAvailable(this)) {
                releaseAudioFocus()
                startSilentWakeLoop()
                return@post
            }

            val recognizer = SpeechRecognizer.createSpeechRecognizer(this)
            speechRecognizer = recognizer

            recognizer.setRecognitionListener(object : RecognitionListener {
                override fun onReadyForSpeech(params: Bundle?) {}
                override fun onBeginningOfSpeech() {}
                override fun onRmsChanged(rmsdB: Float) {}
                override fun onBufferReceived(buffer: ByteArray?) {}
                override fun onEndOfSpeech() {}
                override fun onEvent(eventType: Int, params: Bundle?) {}

                override fun onPartialResults(partialResults: Bundle?) {
                    val text = partialResults
                        ?.getStringArrayList(SpeechRecognizer.RESULTS_RECOGNITION)
                        ?.firstOrNull()?.trim().orEmpty()
                    if (text.isNotEmpty()) {
                        evalJs("window.__lumiNativeHeard && window.__lumiNativeHeard(${jsQuote(text)});")
                    }
                }

                override fun onResults(results: Bundle?) {
                    val best = results
                        ?.getStringArrayList(SpeechRecognizer.RESULTS_RECOGNITION)
                        ?.firstOrNull()?.trim().orEmpty()
                    stopSpeechRecognizerOnly()

                    if (best.isNotEmpty()) {
                        mode = ListenMode.BUSY
                        evalJs("window.__lumiNativeCommand && window.__lumiNativeCommand(${jsQuote(best)});")
                    } else {
                        evalJs("window.__lumiNativeHeard && window.__lumiNativeHeard(\"Decí 'Lumi' o tocá el micrófono\");")
                        releaseAudioFocus()
                        startSilentWakeLoop()
                    }
                }

                override fun onError(error: Int) {
                    stopSpeechRecognizerOnly()
                    evalJs("window.__lumiNativeHeard && window.__lumiNativeHeard(\"Decí 'Lumi' o tocá el micrófono\");")
                    releaseAudioFocus()
                    mainHandler.postDelayed({
                        if (isForeground && pageLoaded) startSilentWakeLoop()
                    }, 300)
                }
            })

            val intent = Intent(RecognizerIntent.ACTION_RECOGNIZE_SPEECH).apply {
                putExtra(RecognizerIntent.EXTRA_LANGUAGE_MODEL, RecognizerIntent.LANGUAGE_MODEL_FREE_FORM)
                putExtra(RecognizerIntent.EXTRA_LANGUAGE, "es-AR")
                putExtra(RecognizerIntent.EXTRA_LANGUAGE_PREFERENCE, "es-AR")
                putExtra(RecognizerIntent.EXTRA_PARTIAL_RESULTS, true)
                putExtra(RecognizerIntent.EXTRA_MAX_RESULTS, 3)
            }
            try {
                recognizer.startListening(intent)
            } catch (_: Exception) {
                stopSpeechRecognizerOnly()
                releaseAudioFocus()
                startSilentWakeLoop()
            }
        }
    }

    private fun stopSpeechRecognizerOnly() {
        try {
            speechRecognizer?.cancel()
            speechRecognizer?.destroy()
        } catch (_: Exception) {
        }
        speechRecognizer = null
    }

    private fun stopAllListening() {
        mode = ListenMode.STOPPED
        stopSilentWakeLoop()
        stopSpeechRecognizerOnly()
    }

    private fun playChime() {
        try {
            val tg = ToneGenerator(AudioManager.STREAM_MUSIC, 45)
            tg.startTone(ToneGenerator.TONE_PROP_BEEP, 80)
            mainHandler.postDelayed({ tg.release() }, 200)
        } catch (_: Exception) {
        }
    }

    private fun stopAudioPlayer() {
        try {
            mediaPlayer?.stop()
            mediaPlayer?.release()
        } catch (_: Exception) {
        }
        mediaPlayer = null
    }

    private fun playBase64AudioInternal(b64: String) {
        mainHandler.post {
            stopSilentWakeLoop()
            stopSpeechRecognizerOnly()
            mode = ListenMode.BUSY
            stopAudioPlayer()
            requestAssistantAudioFocus()
            try {
                val bytes = Base64.decode(b64, Base64.DEFAULT)
                val tmp = File(cacheDir, "lumi_reply.mp3")
                FileOutputStream(tmp).use { it.write(bytes) }

                val mp = MediaPlayer().apply {
                    setAudioAttributes(
                        AudioAttributes.Builder()
                            .setContentType(AudioAttributes.CONTENT_TYPE_SPEECH)
                            .setUsage(AudioAttributes.USAGE_ASSISTANT)
                            .build()
                    )
                    setDataSource(tmp.absolutePath)
                    setOnCompletionListener {
                        stopAudioPlayer()
                        releaseAudioFocus()
                        startSilentWakeLoop()
                    }
                    setOnErrorListener { _, _, _ ->
                        stopAudioPlayer()
                        releaseAudioFocus()
                        startSilentWakeLoop()
                        true
                    }
                    prepare()
                    start()
                }
                mediaPlayer = mp
            } catch (_: Exception) {
                releaseAudioFocus()
                startSilentWakeLoop()
            }
        }
    }

    inner class LumiJsBridge {
        @JavascriptInterface
        fun startListenNow() {
            startCommandListening()
        }

        @JavascriptInterface
        fun playAudioBase64(b64: String) {
            playBase64AudioInternal(b64)
        }

        @JavascriptInterface
        fun resumeWakeWord() {
            mainHandler.post {
                releaseAudioFocus()
                startSilentWakeLoop()
            }
        }

        @JavascriptInterface
        fun openSettings() {
            mainHandler.post {
                stopAllListening()
                stopAudioPlayer()
                releaseAudioFocus()
                showSetup(null)
            }
        }
    }
}
