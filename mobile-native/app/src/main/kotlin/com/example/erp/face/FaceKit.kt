package com.example.erp.face

import android.annotation.SuppressLint
import android.content.Context
import android.util.Log
import com.example.erp.app.Safe
import kotlinx.coroutines.flow.MutableStateFlow
import org.json.JSONObject
import java.util.concurrent.ExecutorService
import java.util.concurrent.Executors

/**
 * The face add-on's state for the whole app, as the face trial's activity held it (copied from the trial's
 * `MainActivity`, MD 1 Dec 2026: "exactly like the face trial"): one background thread does all face work, the
 * models load once, the 82 rule cases and the maths self-check run on this phone before anything can be registered.
 * Changed from the trial: the voice choice and the "Say it as" spellings are kept in the app's safe (locked with the
 * phone's key) instead of plain preferences, and a phone without the face models says so.
 */
// Holds only the application's context (Engine, Store and Voice take `applicationContext`), which lives as long as the
// process: no screen is kept alive by it.
@SuppressLint("StaticFieldLeak")
object FaceKit {
    val worker: ExecutorService = Executors.newSingleThreadExecutor()

    @Volatile
    var engine: Engine? = null
        private set
    val status = MutableStateFlow("Loading the face models")
    lateinit var store: Store
        private set
    /** The Face trial page's own store (test builds): separate from [store], so the trial page never changes the app's faces. */
    lateinit var trialStore: Store
        private set
    lateinit var voice: Voice
        private set
    private var started = false

    /**
     * Each label's display name, set by the screens from the employee list: in the app a face is labelled with the
     * employee ID, and the voice says this name instead (face port, 1 Dec, point 1). Empty in the trial's test page,
     * where the label is the typed name and is said itself.
     */
    @Volatile
    var names: Map<String, String> = emptyMap()
    private lateinit var safe: Safe

    /**
     * True when the face files are on this phone: downloaded from the server and checked (P135, [FaceFiles]), or inside
     * the field build. Without them nothing face starts, and the screens say where to get them.
     */
    fun available(context: Context): Boolean = FaceFiles.ready(context)

    /**
     * Once per process, when a face screen first opens (the app is unlocked then, so the safe can be read). Started
     * only where the models are: without them nothing is made, and the screens say the add-on is missing.
     */
    @Synchronized
    fun start(context: Context) {
        if (started) return
        val app = context.applicationContext
        if (!available(app)) {
            status.value = NOT_HERE
            return
        }
        // Everything is made first and set only together, then started: an error while making one never leaves FaceKit
        // half-started (face port, 1 Dec, point 3). A Kokoro that cannot start no longer throws here: its error shows
        // on the voice line and the phone's voice speaks instead.
        val s = Safe(app)
        val st = Store(app)
        val trial = Store(app, Store.TRIAL)
        val v = Voice(app).apply {
            kind = runCatching { Voice.Kind.valueOf(s.get(VOICE) ?: "HEART") }.getOrDefault(Voice.Kind.HEART)
            sayAs = runCatching {
                val o = JSONObject(s.get(SAY_AS) ?: "{}")
                o.keys().asSequence().associateWith { o.getString(it) }
            }.getOrDefault(emptyMap())
        }
        safe = s
        store = st
        trialStore = trial
        voice = v
        started = true
        worker.execute {
            status.value = try {
                val e = Engine(app)
                // Every identity rule, on this phone, before anything can be registered (lesson E20).
                val rules = RulesCheck.summary(RulesCheck.run(e.strangers.aura))
                Log.i("Rules", "selftest $rules")
                val maths = selfCheck(e.model)
                engine = e
                (if (rules.startsWith("Rules self-test ok")) maths else "Self-check FAILED: $rules · $maths") +
                    (if (e.gpu) " · graphics chip" else " · main processor") + " · ${e.strangers.size} strangers loaded · $rules"
            } catch (t: Throwable) {
                Log.e("Start", "could not start", t)
                "Could not start: ${t.javaClass.simpleName}: ${t.message}"
            }
        }
    }

    /** Register and Check work only when the self-checks passed, the engine loaded and the store can be trusted. */
    fun ready(state: String = status.value): Boolean = engine != null && state.startsWith("Self-check passed") && store.broken.value == null

    /** The voice the person chose, kept for the next start. */
    fun keepVoice(kind: Voice.Kind) {
        voice.kind = kind
        safe.put(VOICE, kind.name)
    }

    /**
     * "Say it as" for one name; the person's sentences are made again in the new way. Synchronized with [forget] and
     * [withdraw], so a spelling is never written back after a wipe.
     */
    @Synchronized
    fun keepSayAs(label: String, spelling: String, prepare: Boolean = true) {
        if (label.isEmpty()) return
        val map = voice.sayAs.toMutableMap()
        if (spelling.isBlank()) map.remove(label) else map[label] = spelling.trim()
        voice.sayAs = map
        safe.put(SAY_AS, JSONObject(map as Map<*, *>).toString())
        if (prepare) voice.prepareNames(listOf(label))
    }

    /**
     * Everything face on this phone goes (at sign-out, another person, and when the phone's key is lost or made anew;
     * plan of 1 Dec): the people, requests, marks, failed checks, attempts, the names' made-up sounds, the phone's
     * downloaded faces, key and registration, and the downloaded face files (MD, 2 Dec). Works while locked.
     */
    @Synchronized
    fun forget(context: Context) {
        Store.wipe(context.applicationContext)
        // The server's faces of the person's sites, the phone's face key and registration (P135), and the downloaded face
        // files (MD, 2 Dec): the next person downloads them only if the server gives them face work.
        PhoneFaces.wipe(context, files = true)
        // The next person never sees the previous person's status lines.
        PhoneFaces.now.value = FilesNow(FilesNow.Kind.NONE, "")
        FaceFiles.now.value = FilesNow(FilesNow.Kind.NONE, "")
        names = emptyMap() // the previous person's list and spellings must not reach the next one (second review, 1 Dec)
        if (started) {
            store.forgetInMemory()
            trialStore.forgetInMemory()
            voice.sayAs = emptyMap()
        }
    }

    /**
     * The workers' face records of this phone go (R15: the face part withdrawn, `face_part_not_granted`, or the person
     * became a project manager). The trial page's own store (test builds) stays. Works while locked.
     */
    @Synchronized
    fun withdraw(context: Context) {
        Store.wipe(context.applicationContext, trialToo = false)
        PhoneFaces.wipe(context) // P135: the downloaded faces, the face key and the registration go too
        names = emptyMap()
        // The workers' "say it as" spellings are theirs too: in memory and in the safe.
        Safe(context.applicationContext).remove(SAY_AS)
        if (started) {
            store.forgetInMemory()
            voice.sayAs = emptyMap()
        }
    }

    /** What a face screen says on a phone without the face models. */
    const val NOT_HERE = "The face files are not on this phone yet. Open More, then This phone, to download them."
    private const val VOICE = "face.voice"
    internal const val SAY_AS = "face.say_as"
}
