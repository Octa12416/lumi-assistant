package com.octavio.lumi

import android.Manifest
import android.annotation.SuppressLint
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.graphics.Color
import android.graphics.drawable.GradientDrawable
import android.media.AudioAttributes
import android.media.MediaPlayer
import android.media.ToneGenerator
import android.media.AudioManager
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
import java.io.File
import java.io.FileOutputStream

class MainActivity : AppCompatActivity() {

    private enum class ListenMode {
        STOPPED,
        WAKE_LISTENING,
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

    private var speechRecognizer: SpeechRecognizer? = null
    private var mediaPlayer: MediaPlayer? = null
    private var mode: ListenMode = ListenMode.STOPPED
    private var pageLoaded: Boolean = false
    private var isForeground: Boolean = false

    private val wakeVariants = listOf(
        "lumi", "lumen", "lunes", "lu mi", "lo me", "los me",
        "rummy", "yumi", "rumi", "lummi", "lummy", "hey lumi"
    )

    private val restartRunnable = Runnable {
        if (isForeground && pageLoaded && mode == ListenMode.WAKE_LISTENING) {
            startRecognizerInternal(isCommand = false)
        }
    }

    @SuppressLint("SetJavaScriptEnabled")
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        window.addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)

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
                        startWakeWordLoop()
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
                        stopListening()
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
            stopListening()
            stopAudioPlayer()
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
                text = "Abrí Lumi Hub en tu PC → 📱 Lumi Mobile\ny pegá acá el link que aparece en pantalla:"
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
            if (pageLoaded) startWakeWordLoop()
        } else {
            Toast.makeText(this, "Necesito permiso de micrófono para escuchar 'Lumi'", Toast.LENGTH_LONG).show()
        }
    }

    override fun onResume() {
        super.onResume()
        isForeground = true
        if (pageLoaded && hasAudioPermission() && mode == ListenMode.STOPPED) {
            startWakeWordLoop()
        }
    }

    override fun onPause() {
        super.onPause()
        isForeground = false
        stopListening()
        stopAudioPlayer()
    }

    override fun onDestroy() {
        super.onDestroy()
        stopListening()
        stopAudioPlayer()
    }

    private fun evalJs(script: String) {
        mainHandler.post {
            webView.evaluateJavascript(script, null)
        }
    }

    private fun jsQuote(s: String): String = JSONObject.quote(s)

    private fun startWakeWordLoop() {
        mainHandler.post {
            if (!isForeground || !pageLoaded || !hasAudioPermission()) return@post
            if (!SpeechRecognizer.isRecognitionAvailable(this)) {
                evalJs("window.__lumiNativeMood && window.__lumiNativeMood('idle', 'Tocá a Lumi para hablar');")
                return@post
            }
            mode = ListenMode.WAKE_LISTENING
            evalJs("window.__lumiNativeMood && window.__lumiNativeMood('idle', \"Escuchando 'Lumi'\");")
            mainHandler.removeCallbacks(restartRunnable)
            mainHandler.postDelayed(restartRunnable, 350)
        }
    }

    private fun startCommandListening() {
        mainHandler.post {
            if (!isForeground || !pageLoaded) return@post
            if (!hasAudioPermission()) {
                requestAudioPermission()
                return@post
            }
            stopAudioPlayer()
            mainHandler.removeCallbacks(restartRunnable)
            mode = ListenMode.COMMAND_LISTENING
            playChime()
            evalJs("window.__lumiNativeMood && window.__lumiNativeMood('listening', 'Escuchándote...');")
            evalJs("window.__lumiNativeHeard && window.__lumiNativeHeard('Hablame...');")
            startRecognizerInternal(isCommand = true)
        }
    }

    private fun stopListening() {
        mainHandler.removeCallbacks(restartRunnable)
        mode = ListenMode.STOPPED
        try {
            speechRecognizer?.cancel()
            speechRecognizer?.destroy()
        } catch (_: Exception) {
        }
        speechRecognizer = null
    }

    private fun startRecognizerInternal(isCommand: Boolean) {
        try {
            speechRecognizer?.cancel()
            speechRecognizer?.destroy()
        } catch (_: Exception) {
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
                val matches = partialResults?.getStringArrayList(SpeechRecognizer.RESULTS_RECOGNITION)
                val text = matches?.firstOrNull()?.trim() ?: return
                if (text.isEmpty()) return

                if (isCommand) {
                    evalJs("window.__lumiNativeHeard && window.__lumiNativeHeard(${jsQuote(text)});")
                } else {
                    val lower = text.lowercase()
                    if (wakeVariants.any { lower.contains(it) }) {
                        // Wake word spotted early — wait briefly for full sentence in onResults
                        evalJs("window.__lumiNativeMood && window.__lumiNativeMood('listening', 'Te escucho...');")
                    }
                }
            }

            override fun onResults(results: Bundle?) {
                val matches = results?.getStringArrayList(SpeechRecognizer.RESULTS_RECOGNITION)
                val best = matches?.firstOrNull()?.trim().orEmpty()

                if (isCommand) {
                    if (best.isNotEmpty()) {
                        mode = ListenMode.BUSY
                        evalJs("window.__lumiNativeCommand && window.__lumiNativeCommand(${jsQuote(best)});")
                    } else {
                        startWakeWordLoop()
                    }
                } else {
                    val cmd = extractAfterWakeWord(best)
                    when {
                        cmd == null -> {
                            // Not addressed to Lumi — keep listening passively
                            scheduleWakeRestart(450)
                        }
                        cmd.length >= 3 -> {
                            // User said "Lumi prendé la luz de la oficina" in one breath!
                            mode = ListenMode.BUSY
                            evalJs("window.__lumiNativeCommand && window.__lumiNativeCommand(${jsQuote(cmd)});")
                        }
                        else -> {
                            // User just said "Lumi" — open command listening!
                            startCommandListening()
                        }
                    }
                }
            }

            override fun onError(error: Int) {
                if (isCommand) {
                    evalJs("window.__lumiNativeHeard && window.__lumiNativeHeard(\"Decí 'Lumi' o tocá el micrófono\");")
                    startWakeWordLoop()
                } else {
                    val delay = when (error) {
                        SpeechRecognizer.ERROR_RECOGNIZER_BUSY -> 900L
                        SpeechRecognizer.ERROR_NETWORK, SpeechRecognizer.ERROR_NETWORK_TIMEOUT -> 1500L
                        else -> 500L
                    }
                    scheduleWakeRestart(delay)
                }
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
            scheduleWakeRestart(1000)
        }
    }

    private fun scheduleWakeRestart(delayMs: Long) {
        if (isForeground && pageLoaded && mode == ListenMode.WAKE_LISTENING) {
            mainHandler.removeCallbacks(restartRunnable)
            mainHandler.postDelayed(restartRunnable, delayMs)
        }
    }

    private fun extractAfterWakeWord(raw: String): String? {
        val lower = raw.lowercase().trim()
        if (lower.isEmpty()) return null
        for (variant in wakeVariants) {
            val idx = lower.indexOf(variant)
            if (idx >= 0) {
                val after = raw.substring(idx + variant.length).trim(' ', ',', '.', '!', '?', ':')
                return after
            }
        }
        return null
    }

    private fun playChime() {
        try {
            val tg = ToneGenerator(AudioManager.STREAM_NOTIFICATION, 55)
            tg.startTone(ToneGenerator.TONE_PROP_BEEP, 90)
            mainHandler.postDelayed({ tg.release() }, 250)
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
            stopListening()
            mode = ListenMode.BUSY
            stopAudioPlayer()
            try {
                val bytes = Base64.decode(b64, Base64.DEFAULT)
                val tmp = File(cacheDir, "lumi_reply.mp3")
                FileOutputStream(tmp).use { it.write(bytes) }

                val mp = MediaPlayer().apply {
                    setAudioAttributes(
                        AudioAttributes.Builder()
                            .setContentType(AudioAttributes.CONTENT_TYPE_SPEECH)
                            .setUsage(AudioAttributes.USAGE_MEDIA)
                            .build()
                    )
                    setDataSource(tmp.absolutePath)
                    setOnCompletionListener {
                        stopAudioPlayer()
                        startWakeWordLoop()
                    }
                    setOnErrorListener { _, _, _ ->
                        stopAudioPlayer()
                        startWakeWordLoop()
                        true
                    }
                    prepare()
                    start()
                }
                mediaPlayer = mp
            } catch (_: Exception) {
                startWakeWordLoop()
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
            startWakeWordLoop()
        }

        @JavascriptInterface
        fun openSettings() {
            mainHandler.post {
                stopListening()
                stopAudioPlayer()
                showSetup(null)
            }
        }
    }
}
