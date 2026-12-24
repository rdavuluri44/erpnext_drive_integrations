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
        internal set // the tests set it; otherwise only [start] and [forget]
    private const val LOADING = "Loading the face models"
    val status = MutableStateFlow(LOADING)
    lateinit var store: Store
        private set
    /** The Face trial page's own store (test builds): separate from [store], so the trial page never changes the app's faces. */
    lateinit var trialStore: Store
        private set
    lateinit var voice: Voice
        private set
    /** Whether [start] ran since the process began or since the last [forget] (the tests set and read it). */
    @Volatile internal var started = false
    internal val isStarted: Boolean get() = started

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
        // P310: the face engine's numbers from the stored face download, also after a cold start without signal.
        runCatching { PhoneFaces.held(app) }
        safe = s
        store = st
        trialStore = trial
        voice = v
        started = true
        startedFull = true
        val began = generationNow
        worker.execute { finishStart(app, began) }
    }

    /** The wipe count when a start or build began (the tests read it). */
    internal val generationNow: Long get() = synchronized(engineLock) { generation }

    /** The self-checks' status line for a new engine (a seam for the tests: MediaPipe and the models cannot run there). */
    internal var checks: (Engine) -> String = { made ->
        // Every identity rule, on this phone, before anything can be registered (lesson E20).
        val rules = RulesCheck.summary(RulesCheck.run(made.strangers.aura))
        Log.i("Rules", "selftest $rules")
        val maths = selfCheck(made.model)
        (if (rules.startsWith("Rules self-test ok")) maths else "Self-check FAILED: $rules · $maths") +
            (if (made.gpu) " · graphics chip" else " · main processor") + " · ${made.strangers.size} strangers loaded · $rules"
    }

    /**
     * [start]'s work on the face thread: the engine and its self-checks. P349: a wipe while it ran wins; nothing of this
     * start is shown after it (the next face screen starts again). The engine is shown only when the self-checks passed
     * (the identity rules and the maths, "Self-check passed"); after a failure the status says so and [engine] stays
     * null, so no screen reads an engine that failed its checks (owner, #482, 22 Dec 2026).
     */
    internal fun finishStart(app: Context, began: Long) {
        var e: Engine? = null
        val said = try {
            val made = engineOnly(app) ?: error("the face engine could not be made")
            checks(made).also { if (it.startsWith("Self-check passed")) e = made }
        } catch (t: Throwable) {
            Log.e("Start", "could not start", t)
            "Could not start: ${t.javaClass.simpleName}: ${t.message}"
        }
        synchronized(engineLock) {
            if (generation == began) {
                if (e != null) engine = e
                status.value = said
            }
        }
    }

    /** The full wipe's stored part: the face stores and the downloaded faces and face files; false: a part stayed (P323). A seam for the tests. */
    internal var wipeStored: (Context) -> Boolean = { c ->
        val folders = Store.wipe(c.applicationContext)
        // The server's faces of the person's sites, the phone's face key and registration (P135), and the downloaded
        // face files (MD, 2 Dec): the next person downloads them only if the server gives them face work.
        val phone = PhoneFaces.wipe(c, files = true)
        folders && phone
    }
    /** What a start holds in memory: the people and the spellings (a seam for the tests). */
    internal var forgetMemory: () -> Unit = { store.forgetInMemory(); trialStore.forgetInMemory(); voice.sayAs = emptyMap() }
    /** Closes the start's voice and its Kokoro (a seam for the tests). */
    internal var closeVoice: () -> Unit = { voice.close() }

    /** Guards [made] and [generation] only, held for an instant: [forget] never waits for an engine being built. */
    private val engineLock = Any()
    /** One engine build at a time (start and the hint), so two are never built together; [forget] never takes it. */
    private val buildLock = Any()
    /** Raised by [forget] after the files are deleted: a build that began before it is thrown away, never kept. */
    private var generation = 0L
    /** Builds the engine from the files on the phone, or null without them (a seam for the tests). */
    internal var build: (Context) -> Engine? = { c -> if (!available(c)) null else Engine(c) }

    /**
     * The one engine made in this process; [engine] shows it only after the self-checks ran, as before P349. [forget]
     * drops it, so the next one is made from the files then on the phone (a model update never meets a stale engine).
     */
    @Volatile internal var made: Engine? = null

    /** Set when [start] runs (the voice, the stores and Kokoro are made); only the tests read and reset it. */
    @Volatile internal var startedFull = false

    /**
     * P349: the face engine alone (AuraFace, the landmarker, the live check), with no voice, Kokoro or store, for the
     * own-face hint of a person without face work. [start] then uses the same engine and still sets [engine] only after
     * its self-checks. Blocks: off the main thread only. Null when the face files are not here or the engine could not be made.
     */
    fun engineOnly(context: Context): Engine? {
        synchronized(buildLock) {
            made?.let { return it }
            val began = synchronized(engineLock) { generation }
            val e = build(context.applicationContext) ?: return null
            synchronized(engineLock) {
                // A wipe while it was built: its files may be gone; it is dropped (Engine has no close; the collector frees it).
                return if (generation != began) null else e.also { made = it }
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
    fun forget(context: Context): Boolean {
        // P349 first: a throw below must not leave a stale "no face work"; the next person starts with the face check.
        val role = OwnFaceKeep.forgetWork(context)
        val stored = try {
            wipeStored(context)
        } finally {
            // P349: after the files are gone (a build or start that began before is thrown away), even if a wipe above
            // threw. The next face screen runs [start] and its self-checks again (owner's agent, #482, 22 Dec 2026).
            synchronized(engineLock) { generation++; made = null; engine = null; status.value = LOADING }
            if (started) {
                try {
                    forgetMemory()
                } finally {
                    closeVoice() // the next start makes its own: one voice (and Kokoro) at a time
                    started = false
                }
            }
        }
        // The next person never sees the previous person's status lines.
        PhoneFaces.now.value = FilesNow(FilesNow.Kind.NONE, "")
        FaceFiles.now.value = FilesNow(FilesNow.Kind.NONE, "")
        names = emptyMap() // the previous person's list and spellings must not reach the next one (second review, 1 Dec)
        return role && stored // P323: false when a face folder, the face wipe's last step or P349's own copy or role answer was not done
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
