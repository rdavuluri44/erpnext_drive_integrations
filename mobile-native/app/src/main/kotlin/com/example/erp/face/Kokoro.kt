package com.example.erp.face

import ai.onnxruntime.OnnxTensor
import ai.onnxruntime.OrtEnvironment
import ai.onnxruntime.OrtSession
import android.content.Context
import android.media.AudioAttributes
import android.media.AudioFormat
import android.media.AudioTrack
import android.speech.tts.TextToSpeech
import com.example.erp.core.Seal
import org.json.JSONObject
import java.io.File
import java.nio.ByteBuffer
import java.nio.ByteOrder
import java.nio.FloatBuffer
import java.nio.LongBuffer
import java.util.Locale
import java.util.concurrent.Executors
import java.util.concurrent.atomic.AtomicInteger
import javax.crypto.Mac
import javax.crypto.spec.SecretKeySpec

/**
 * Kokoro (hexgrad, Apache-2.0) speaking on the phone through ONNX Runtime (Microsoft, MIT). The sounds of each word
 * come from misaki's dictionaries (hexgrad, Apache-2.0) only: no espeak, nothing GPL. A word missing from the
 * dictionaries is left out, so every sentence the app speaks is checked against them first (all 38 were, 30 Nov).
 * Sentences are made once and kept in the app's storage, so after the first start they play at once. A kept sentence
 * may say a worker's name, so each is sealed with the app's data key as every other store on the phone (b64, L2):
 * unreadable while the app is locked (then it is made again and not kept), deleted with the face data at every wipe
 * ([Store.wipe]), and one sealed under an erased key is deleted when read.
 */
class Kokoro(private val context: Context) {
    @Volatile var ready = false
        private set
    /** Why Kokoro could not start, or null: shown on the home screen, not only in the phone's log (audit T-H8). */
    @Volatile var error: String? = null
    // Taken in load(), not when Kokoro is made: without ONNX Runtime's native library, making Kokoro (and so the
    // Voice) threw and face work could not start; now load() fails, the error shows and the phone's voice speaks
    // (face port, 1 Dec, point 3).
    private lateinit var env: OrtEnvironment
    private lateinit var session: OrtSession
    private val dictionary = HashMap<String, String>(200_000)
    private val vocab = HashMap<Char, Long>()
    private val styles = java.util.concurrent.ConcurrentHashMap<String, FloatArray>()
    private val made = File(context.filesDir, DIR)

    /** Slow (a few seconds): run it off the main thread. */
    fun load() {
        // First, before anything that can fail: sentences of an older version (clear files before 5.13) never stay.
        emptyOld(made)
        env = OrtEnvironment.getEnvironment()
        // A second guard beside the removed telemetry starter (manifest) and the refused address (network_security.xml):
        // ONNX Runtime's own switch for its usage statistics, off (second review, 1 Dec).
        env.setTelemetry(false)
        session = env.createSession(FaceFiles.file(context, MODEL).path, OrtSession.SessionOptions().apply { setIntraOpNumThreads(4) })
        for (name in listOf("us_gold.json", "us_silver.json")) {
            val words = JSONObject(pinnedText(name))
            for (key in words.keys()) {
                if (dictionary.containsKey(key)) continue // gold before silver
                val entry = words.get(key)
                val sounds = when (entry) {
                    is String -> entry
                    is JSONObject -> entry.optString("DEFAULT").ifEmpty { entry.keys().asSequence().map { entry.optString(it) }.firstOrNull { it.isNotEmpty() } ?: "" }
                    else -> ""
                }
                if (sounds.isNotEmpty()) dictionary[key] = sounds
            }
        }
        val tokens = JSONObject(pinnedText("kokoro_tokenizer.json"))
            .getJSONObject("model").getJSONObject("vocab")
        for (key in tokens.keys()) if (key.length == 1) vocab[key[0]] = tokens.getLong(key)
        ready = true
    }

    private fun lookup(word: String): String? =
        dictionary[word] ?: dictionary[word.lowercase(Locale.ROOT)] ?: dictionary[word.lowercase(Locale.ROOT).replaceFirstChar { it.titlecase(Locale.ROOT) }]

    /** The sounds of a sentence, word by word, with the two small words the dictionary says too strongly. A name is
     *  written in braces, `{Asha}`: each of its words from the dictionary when it is there (an English word such as
     *  "Mister"), otherwise by the spelling rules for Indian names in English letters. */
    fun sounds(text: String): String {
        // Android's pattern reader (ICU) needs the closing brace escaped too; the PC's Java does not (found 30 Nov).
        val tokens = Regex("\\{[^\\}]*\\}|[A-Za-z']+|[;:,.!?]").findAll(text).map { it.value }.toList()
        val out = StringBuilder()
        var missing = 0
        for ((i, token) in tokens.withIndex()) {
            if (token.length == 1 && token[0] in ";:,.!?") { out.append(token); continue }
            if (token.startsWith("{")) {
                val name = Regex("[A-Za-z]+").findAll(token).joinToString(" ") { lookup(it.value) ?: nameSounds(it.value) }
                if (name.isEmpty()) continue
                if (out.isNotEmpty()) out.append(' ')
                out.append(name)
                continue
            }
            val sounds = when (token.lowercase(Locale.ROOT)) {
                "a" -> "ɐ"
                "the" -> if (tokens.getOrNull(i + 1)?.let { lookup(it) }?.trimStart('ˈ', 'ˌ')?.firstOrNull()?.let { it in VOWELS } == true) "ði" else "ðə"
                else -> lookup(token)
            } ?: run { missing++; null } ?: continue
            if (out.isNotEmpty()) out.append(' ')
            out.append(sounds)
        }
        // Only how many: a word can be a worker's name ("Recognised: <name>"), and no name goes to the phone's log (b64, S3).
        if (missing > 0) android.util.Log.w("Kokoro", "$missing word(s) not in the dictionary, left out")
        return out.toString().trim()
    }

    /** An Indian name in English letters as Kokoro's sounds (tried on the PC on 30 November with 16 common names).
     *  English letters do not show a long or a short "a": the first one is taken long (Asha = Aa-sha), a later one
     *  short; "aa" is always long. "Say it as" on the home screen corrects any name the rules get wrong. */
    fun nameSounds(word: String): String {
        val w = word.lowercase(Locale.ROOT)
        val found = ArrayList<Pair<String, String>>()
        var i = 0
        while (i < w.length) {
            val rule = NAME_RULES.firstOrNull { w.startsWith(it.first, i) }
            if (rule == null) { i++; continue } // a letter outside the rules is left out
            val doubled = found.isNotEmpty() && found.last().first == rule.first && rule.first !in "aeiou"
            if (!doubled) found += rule
            i += rule.first.length
        }
        val out = StringBuilder()
        var vowels = 0
        for ((k, pair) in found.withIndex()) {
            var sound = pair.second
            if (sound == "A?") sound = if (vowels == 0) "ɑ" else if (k == found.size - 1) "ə" else "ʌ"
            if ((sound == "ɪ" || pair.first == "y") && k == found.size - 1) sound = "i" // Ravi, Reddy end in a long "ee"
            val vowel = sound[0] in NAME_VOWELS
            if (vowel && vowels == 0) out.append('ˈ')
            if (vowel) vowels++
            out.append(sound)
        }
        return out.toString()
    }

    /** A voice file, only as the pinned one (FaceFiles: the downloaded copy or the field build's). */
    private fun pinnedBytes(name: String): ByteArray {
        check(name in PINS) { "$name is not a pinned voice file" }
        return FaceFiles.raw(context, name)
    }

    private fun pinnedText(name: String) = String(pinnedBytes(name), Charsets.UTF_8)

    private fun style(voice: String): FloatArray = styles.getOrPut(voice) {
        val bytes = pinnedBytes("$voice.bin")
        val floats = FloatArray(bytes.size / 4)
        ByteBuffer.wrap(bytes).order(ByteOrder.LITTLE_ENDIAN).asFloatBuffer().get(floats)
        floats
    }

    /** The sentence as 24 kHz sound, from storage when it was made before. */
    fun audio(text: String, voice: String, speed: Float = SPEED): FloatArray {
        val spoken = sounds(text)
        val wipes = madeToken() // taken first: a wipe while the sentence is made keeps it from being written after
        // By the sounds, so a changed rule makes the sentence again; null while locked: made, not kept.
        val file = madeName(spoken, voice, speed)?.let { File(made, it) }
        file?.let(::readMade)?.let { return it }
        val ids = spoken.mapNotNull { c -> vocab[c] }
        val left = spoken.length - ids.size
        if (left > 0) android.util.Log.w("Kokoro", "$left sound(s) not in Kokoro's list, left out")
        // The messages never hold the sentence: it can hold a name, and the callers log what is thrown (b64, S3).
        check(ids.isNotEmpty()) { "no sounds for the sentence" }
        val all = style(voice)
        val row = ids.size.coerceAtMost(all.size / 256 - 1)
        val styleRow = all.copyOfRange(row * 256, row * 256 + 256)
        val input = LongArray(ids.size + 2).also { for (i in ids.indices) it[i + 1] = ids[i] }
        val samples = OnnxTensor.createTensor(env, LongBuffer.wrap(input), longArrayOf(1, input.size.toLong())).use { a ->
            OnnxTensor.createTensor(env, FloatBuffer.wrap(styleRow), longArrayOf(1, 256)).use { b ->
                OnnxTensor.createTensor(env, FloatBuffer.wrap(floatArrayOf(speed)), longArrayOf(1)).use { c ->
                    session.run(mapOf("input_ids" to a, "style" to b, "speed" to c)).use { r ->
                        val out = r[0].value
                        @Suppress("UNCHECKED_CAST")
                        if (out is Array<*>) (out[0] as FloatArray) else out as FloatArray
                    }
                }
            }
        }
        check(samples.isNotEmpty()) { "Kokoro gave no sound for the sentence" }
        if (file != null) writeMade(file, samples, wipes)
        return samples
    }

    fun close() { if (ready) runCatching { session.close() } }

    companion object {
        const val MODEL = "kokoro_q8.onnx"

        /** Every voice file is used only when it is the pinned one (second review, 1 Dec): the face trial's files. */
        val PINS = mapOf(
            MODEL to "fbae9257e1e05ffc727e951ef9b9c98418e6d79f1c9b6b13bd59f5c9028a1478",
            "af_heart.bin" to "d583ccff3cdca2f7fae535cb998ac07e9fcb90f09737b9a41fa2734ec44a8f0b",
            "af_bella.bin" to "f69d836209b78eb8c66e75e3cda491e26ea838a3674257e9d4e5703cbaf55c8b",
            "us_gold.json" to "dc414872a49a28ae6c141463d502fd945f3b2fde040484fdc47d00cc4612686f",
            "us_silver.json" to "de8f67be911bb6c659187b4a65fd966b6a30e56350e0f790d763210b053ac475",
            "kokoro_tokenizer.json" to "77a02c8e164413299b4b4c403b14f8e0e1c1b727db4d46a09d6327b861060a34",
        )
        // Of the sound rules, the model and the kept files: a new one empties the stored sentences. 5.13: sealed files
        // (b64, L2), so the sentences kept in the clear before go at the first start; 5.14: names keyed (b64).
        const val VERSION = "5.14"
        const val SPEED = 0.95f // a little slower than normal: calm and clear

        /** A kept sentence as sound; null when there is none, the app is locked, or it is damaged or was sealed with
         *  another key (both deleted: made again). The file's name is bound into the seal. */
        internal fun readMade(file: File): FloatArray? {
            if (file.length() == 0L) return null.also { file.delete() } // empty (a power cut): made again (audit T-C5)
            val sealed = runCatching { file.readBytes() }.getOrNull() ?: return null
            // Null: the app is locked (kept for later); empty: not sealed with this key, or changed (deleted below).
            val plain = com.example.erp.app.Session.withKey { Seal.open(it, SEAL + file.name, sealed) ?: ByteArray(0) } ?: return null
            if (plain.isEmpty() || plain.size % 4 != 0) return null.also { file.delete() }
            return FloatArray(plain.size / 4).also { ByteBuffer.wrap(plain).order(ByteOrder.LITTLE_ENDIAN).asFloatBuffer().get(it) }
        }

        /**
         * The file name of a sentence: a keyed hash (HMAC-SHA256) of the voice, speed and sounds, under a key drawn
         * from the data key, so the phone's files cannot be tested against a guessed name (b64). Null while locked.
         */
        internal fun madeName(spoken: String, voice: String, speed: Float): String? = com.example.erp.app.Session.withKey { key ->
            val names = nameKey(key)
            try {
                Mac.getInstance("HmacSHA256").apply { init(SecretKeySpec(names, "HmacSHA256")) }
                    .doFinal("$voice|$speed|$spoken".toByteArray()).take(16).joinToString("") { "%02x".format(it) } + ".f32"
            } finally {
                names.fill(0)
            }
        }

        /** The names' own key, drawn from the data key with HKDF (never the data key itself). */
        internal fun nameKey(dataKey: ByteArray): ByteArray =
            com.example.erp.core.FacePhone.hkdf(dataKey, ByteArray(0), NAME_KEY.toByteArray(), 32)

        /** The wipe count now: [writeMade] writes only while no wipe of the sentences came since. */
        internal fun madeToken(): Int = madeWipes

        /**
         * Keeps a sentence sealed; while the app is locked it is not kept at all (never in the clear), nor when a wipe
         * came since [token] was taken (the clip was made for the person before it).
         */
        internal fun writeMade(file: File, samples: FloatArray, token: Int) {
            val plain = ByteBuffer.allocate(samples.size * 4).order(ByteOrder.LITTLE_ENDIAN).also { it.asFloatBuffer().put(samples) }.array()
            val sealed = com.example.erp.app.Session.withKey { Seal.seal(it, SEAL + file.name, plain) } ?: return
            // A file of its own for each write: two threads making one sentence never write into one file (audit T-M1).
            val part = File.createTempFile(file.name, ".part", file.parentFile)
            java.io.FileOutputStream(part).use { o ->
                o.write(sealed)
                o.fd.sync()
            }
            // Under the wipe's lock: a wipe either came before (nothing is kept) or comes after (it deletes the file).
            synchronized(MADE_LOCK) { if (token != madeWipes || !part.renameTo(file)) part.delete() }
        }

        /** Every kept sentence goes (with the face data, [Store.wipe]); the version mark stays. Works while locked. */
        fun wipeMade(context: Context) = synchronized(MADE_LOCK) {
            madeWipes++
            File(context.filesDir, DIR).listFiles()?.forEach { if (it.name != MARK) it.deleteRecursively() }
        }

        /** Sounds made by an older version (of the rules, the model or the kept files) are never played: emptied. */
        internal fun emptyOld(made: File) = synchronized(MADE_LOCK) {
            val mark = File(made, MARK)
            if (!mark.exists() || mark.readText() != VERSION) {
                madeWipes++ // a sentence being made under the old version is not written after the emptying
                made.deleteRecursively()
                made.mkdirs()
                mark.writeText(VERSION)
            }
        }

        private val MADE_LOCK = Any()
        @Volatile private var madeWipes = 0
        internal const val DIR = "voice"
        private const val MARK = "version"
        private const val NAME_KEY = "voice file names"

        private const val SEAL = "voice/"
        private const val VOWELS = "aeiouAEIOUæɑɐɒɔəɛɜɪʊʌ"
        private const val NAME_VOWELS = "ɑiuIWAɛɪOʌə"
        // Longest spelling first. Indian "th" and "dh" are a dental t and d; "ph" is said f.
        private val NAME_RULES = listOf(
            "aa" to "ɑ", "ee" to "i", "ii" to "i", "oo" to "u", "uu" to "u", "ai" to "I", "ay" to "I", "au" to "W",
            "ou" to "W", "ei" to "A", "ey" to "A", "chh" to "ʧ", "ch" to "ʧ", "sh" to "ʃ", "zh" to "ʒ", "kh" to "k",
            "gh" to "ɡ", "jh" to "ʤ", "th" to "t", "dh" to "d", "bh" to "b", "ph" to "f", "ck" to "k", "ng" to "ŋɡ",
            "nk" to "ŋk", "x" to "ks", "q" to "k", "c" to "k", "j" to "ʤ", "r" to "ɹ", "y" to "j", "w" to "w", "v" to "v",
            "b" to "b", "d" to "d", "f" to "f", "g" to "ɡ", "h" to "h", "k" to "k", "l" to "l", "m" to "m", "n" to "n",
            "p" to "p", "s" to "s", "t" to "t", "z" to "z", "a" to "A?", "e" to "ɛ", "i" to "ɪ", "o" to "O", "u" to "u",
        )
    }
}

/** What the app says: Kokoro's Heart or Bella, or the phone's own voice. One sentence at a time; a newer one stops
 *  the older. Sentences with a name (results) are said as a fixed sentence without it. */
class Voice(context: Context) : TextToSpeech.OnInitListener {
    enum class Kind(val label: String, val file: String?) { HEART("Heart", "af_heart"), BELLA("Bella", "af_bella"), PHONE("Phone's voice", null) }

    @Volatile var kind = Kind.HEART
    // Read at every sentence of the self check-in: at media volume 0 nothing is said (P381).
    private val app = context.applicationContext
    private val tts = TextToSpeech(context, this)
    @Volatile private var ttsReady = false
    val kokoro = Kokoro(context)
    private val worker = Executors.newSingleThreadExecutor()
    private val preparer = Executors.newSingleThreadExecutor()
    private val latest = AtomicInteger()
    @Volatile private var track: AudioTrack? = null
    @Volatile var prepared = 0
        private set

    @Volatile private var closed = false
    /** The start-up self-test of the voice with a name, shown on the home screen. */
    @Volatile var selfTest = "Voice self-test not run yet"
        private set

    init {
        preparer.execute {
            try {
                kokoro.load()
                val test = line("Registration complete: Ashvika")
                val n = kokoro.audio(test, "af_heart").size
                selfTest = "Voice self-test ok: \"$test\" ($n samples)"
                android.util.Log.i("Kokoro", "selftest voice ok 1/1: $n samples for \"$test\" sounds ${kokoro.sounds(test)}")
            } catch (t: Throwable) {
                kokoro.error = "${t.javaClass.simpleName}: ${t.message}"
                selfTest = "Voice self-test FAILED: ${kokoro.error}"
                android.util.Log.e("Kokoro", "load or self-test failed", t)
            }
            prepare()
        }
    }

    override fun onInit(status: Int) {
        if (status != TextToSpeech.SUCCESS) return
        if (tts.setLanguage(Locale.Builder().setLanguage("en").setRegion("IN").build()) < 0) tts.setLanguage(Locale.UK)
        tts.setSpeechRate(0.95f)
        ttsReady = true
    }

    /** Makes every fixed sentence in the chosen voice once, in the background, so it plays at once later. */
    /** Work for a voice thread; after close() it is dropped instead of throwing (review F7). */
    private fun run(pool: java.util.concurrent.ExecutorService, job: () -> Unit) {
        if (closed) return
        runCatching { pool.execute(job) }.onFailure { android.util.Log.w("Kokoro", "voice work dropped: ${it.message}") }
    }

    fun prepare() = run(preparer) {
        val file = kind.file ?: return@run
        if (!kokoro.ready) return@run
        prepared = 0
        failed = 0
        for (line in LINES) {
            if (closed || kind.file != file) return@run // another voice was chosen: its own round counts
            try {
                kokoro.audio(line, file)
                prepared++ // successes only (audit T-H8)
            } catch (t: Throwable) {
                failed++
                android.util.Log.e("Kokoro", "prepare failed: $line", t)
            }
        }
    }

    @Volatile var failed = 0
        private set

    /** How each name is said: the "Say it as" spelling the person registering typed, else the display name. */
    @Volatile var sayAs: Map<String, String> = emptyMap()

    // The display names come from FaceKit.names, set from the employee list (face port, 1 Dec, point 1).
    private fun spoken(label: String) = "{" + spokenName(label, sayAs, FaceKit.names) + "}"

    /** Results carry a name: the voice says it, as each person's name is set to be said. */
    fun line(text: String): String = sentence(text, ::spoken)

    /** Each registered person's sentences, made in the background so they play at once at attendance. */
    fun prepareNames(labels: List<String>) = run(preparer) {
        val file = kind.file ?: return@run
        if (!kokoro.ready) return@run
        for (label in labels) for (title in listOf("Recognised: $label", "Registration complete: $label")) {
            // The log never holds the sentence: it holds a name (second review, 1 Dec).
            runCatching { kokoro.audio(line(title), file) }.onFailure { android.util.Log.e("Kokoro", "a name sentence failed", it) }
        }
    }

    /**
     * [checkIn] (P318, P381: self check-in only): at the media volume, also on silent and vibrate; nothing at media
     * volume 0. Without it (registration, team marking, the trial page) the voice is as before. [result]: the outcome of
     * the check, not a step; at the self check-in it is never spoken on silent and vibrate (owner, 25 Dec 2026).
     */
    fun say(text: String, checkIn: Boolean = false, result: Boolean = false) {
        val line = line(text)
        val turn = latest.incrementAndGet()
        val file = kind.file
        if (closed) return
        // b136 (owner's review): at media volume 0 nothing at all: no step, no worker's name, no fallback voice.
        if (checkIn && (com.example.erp.app.soundOff(app) || result && com.example.erp.app.onSilent(app))) {
            stop()
            return
        }
        if (file == null || !kokoro.ready) {
            stop()
            if (ttsReady) tts.speak(line.replace("{", "").replace("}", ""), TextToSpeech.QUEUE_FLUSH, null, line)
            return
        }
        run(worker) {
            val audio = runCatching { kokoro.audio(line, file) }.onFailure { android.util.Log.e("Kokoro", "say failed", it) }.getOrNull()
            if (turn != latest.get() || closed) return@run // a newer sentence came meanwhile, or the app closed
            if (checkIn && result && com.example.erp.app.onSilent(app)) return@run // put on silent while it was made
            // An error while playing must never stop the app (audit T-C5): the phone's voice says it instead.
            val played = audio != null && runCatching { play(audio, checkIn) }.onFailure { android.util.Log.e("Kokoro", "play failed", it) }.isSuccess
            if (!played && ttsReady && !closed) tts.speak(line.replace("{", "").replace("}", ""), TextToSpeech.QUEUE_FLUSH, null, line)
        }
    }

    @Synchronized private fun play(audio: FloatArray, checkIn: Boolean) {
        stop()
        if (closed) return
        val t = AudioTrack.Builder()
            // b136: the media volume, as the phone's own voice and the "Sound is off" line use it; the system-sound
            // volume used before is silent on many phones (no voice heard in the MD's tests).
            .setAudioAttributes(AudioAttributes.Builder().setUsage(voiceUsage(checkIn))
                .setContentType(AudioAttributes.CONTENT_TYPE_SPEECH).build())
            .setAudioFormat(AudioFormat.Builder().setEncoding(AudioFormat.ENCODING_PCM_FLOAT).setSampleRate(24_000)
                .setChannelMask(AudioFormat.CHANNEL_OUT_MONO).build())
            .setBufferSizeInBytes(audio.size * 4).setTransferMode(AudioTrack.MODE_STATIC).build()
        try {
            val n = t.write(audio, 0, audio.size, AudioTrack.WRITE_BLOCKING)
            check(n == audio.size) { "AudioTrack took $n of ${audio.size} samples" }
            t.play()
        } catch (e: Throwable) {
            t.release() // never left open (review F8)
            throw e
        }
        track = t
    }

    @Synchronized private fun stop() {
        if (ttsReady) tts.stop()
        track?.let { runCatching { it.stop() }; it.release() }
        track = null
    }

    fun close() {
        closed = true
        stop()
        tts.shutdown()
        worker.shutdownNow()
        preparer.shutdownNow()
        Thread { // the session closes once the sentence being made has finished
            preparer.awaitTermination(10, java.util.concurrent.TimeUnit.SECONDS)
            worker.awaitTermination(10, java.util.concurrent.TimeUnit.SECONDS)
            kokoro.close()
        }.start()
    }

    companion object {
        /**
         * The name the voice says for a label: the person's "Say it as" spelling, else the display name from the
         * employee list (a label in the app is an employee ID, never said aloud), else the label itself, as in the
         * trial, where the label is the typed name (face port, 1 Dec, point 1).
         */
        fun spokenName(label: String, sayAs: Map<String, String>, names: Map<String, String>): String =
            sayAs[label]?.takeIf { it.isNotBlank() } ?: names[label]?.takeIf { it.isNotBlank() } ?: label

        /**
         * A result title as the sentence said, with [name] giving the spoken form of the person's own label (moved out
         * of line() unchanged, so it is tested on the PC; face port, 1 Dec, point 2).
         */
        fun sentence(text: String, name: (String) -> String): String = when {
            text.startsWith("Registration complete: ") -> "You are registered, ${name(text.removePrefix("Registration complete: "))}. Thank you."
            text.startsWith("Recognised: ") -> "Recognised, ${name(text.removePrefix("Recognised: "))}. Thank you."
            // Another person's name is never said aloud: the one being registered must not learn whom they look like.
            text.startsWith("Already registered as ") -> "This face is already registered under another name."
            text.startsWith("Registration of ") ->
                "The registration of ${name(text.removePrefix("Registration of ").substringBefore(" sent to the PM"))} is sent to the project manager for approval."
            text.startsWith("This is not the same person as ") ->
                "This is not the same person as ${name(text.removePrefix("This is not the same person as ").substringBefore(". Not saved"))}. Not saved."
            text.startsWith("Re-registration of ") ->
                "The new registration of ${name(text.removePrefix("Re-registration of ").substringBefore(" sent to the PM"))} is sent to the project manager for approval."
            else -> fixed(text)
        }

        /** Results carry a name or a number; the voice says a fixed sentence instead. */
        fun fixed(text: String): String = when {
            text.startsWith("Registration complete") -> "You are registered. Thank you."
            text.startsWith("Recognised") -> "Recognised. Thank you."
            text.startsWith("Already registered as") -> "This face is already registered under another name."
            text.startsWith("Wrong: taken for stranger") -> "Sorry, I took you for someone else."
            text.startsWith("Not a live face") -> "This does not look like a live face."
            text.startsWith("Register again first") -> "Please register again first."
            text.startsWith("Not sure:") -> "I am not sure who you are. Please look at the phone and try again."
            text.startsWith("Error:") || text.startsWith("Not saved:") -> "Something went wrong. Nothing was saved."
            else -> text
        }

        /** Every sentence the app says (checked against misaki's dictionaries on 30 November: none missing). */
        val LINES: List<String> by lazy {
            val steps = Step.entries.map { it.say }
            steps + steps.map { "Good. $it" } + listOf(
                "Come a little closer.", "Move back a little.", "Move your face to the middle.", "More light, please.",
                "Too bright. Move out of the direct light.", "Hold the phone still.", "Only one person, please.",
                "I can't see a face. Hold the phone in front of your face.", "The other way, please.",
                "Not registered. Try again.",
                "This face is already registered under another name.",
                "Not recognised. If you wear a mask, take it off and try again.", "This does not look like a live face.",
                "No face seen. Try again.", "Sorry, I took you for someone else.", "Please register again first.",
                "I am not sure who you are. Please look at the phone and try again.",
                "The face changed during registration. Not saved.", "The face changed during the check. Try again.",
                "Only one person, please. Not saved.", "Only one person, please. Try again.",
                "This name has an old registration. Not saved.", "This name holds two different faces. Not saved.",
                "The face reading failed. Try again.", "The stranger check did not load. Not recorded.",
                "Something went wrong. Nothing was saved.",
                "The face left the picture. Not saved.", "The face left the picture. Try again.",
                "Re-registration is not open yet. Not saved.", "This is not the face that failed the checks. Not saved.",
            )
        }
    }
}

/** P318: the self check-in's voice plays on the media volume; elsewhere on the system-sound volume, as before. */
internal fun voiceUsage(checkIn: Boolean): Int = if (checkIn) AudioAttributes.USAGE_MEDIA else AudioAttributes.USAGE_ASSISTANCE_SONIFICATION
