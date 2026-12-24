package com.example.erp.face

import android.content.Context
import android.graphics.Bitmap
import android.util.AtomicFile
import android.util.Base64
import android.util.Log
import com.example.erp.core.Seal
import com.google.mediapipe.framework.image.BitmapImageBuilder
import com.google.mediapipe.tasks.core.BaseOptions
import com.google.mediapipe.tasks.core.Delegate
import com.google.mediapipe.tasks.vision.core.RunningMode
import com.google.mediapipe.tasks.vision.facelandmarker.FaceLandmarker
import kotlinx.coroutines.flow.MutableStateFlow
import org.json.JSONArray
import org.json.JSONObject
import java.io.File
import java.io.IOException
import java.nio.ByteBuffer
import java.nio.ByteOrder
import java.util.Locale
import kotlin.math.abs
import kotlin.math.asin
import kotlin.math.atan2
import kotlin.math.hypot
import kotlin.math.max
import kotlin.math.min
import kotlin.math.sqrt


/** The people (on this phone only) and every attempt's numbers (for the PC: adb pull). No pictures.
 *  Each file is written whole to a new file and then swapped in (AtomicFile), so a crash or a power cut never leaves a
 *  half-written file. A file that cannot be read is kept aside and everything stops (audit T-C4): an empty list would
 *  open every name to any face.
 *  Changed from the trial (plan of 1 Dec, MD: nothing face-related in plain files): every file is sealed with the app's
 *  data key ([Seal], the key a fingerprint match releases) and kept in the app's private `files/face/`, never in the
 *  external folder. Without the key nothing is written, and nothing is read as if empty. */
class Store(context: Context, name: String = APP) {
    /** Why the store cannot be trusted, or null. While set, nothing is registered, checked, approved or deleted. */
    val broken = MutableStateFlow<String?>(null)
    // All in the app's private folder, the attempts too (plan of 1 Dec: no longer in the external folder for adb pull).
    private val dir = folder(context, name)
    private val peopleFile = AtomicFile(File(dir, "people.json"))
    private val pendingFile = AtomicFile(File(dir, "reregistrations.json"))
    private val removedFile = AtomicFile(File(dir, "removed.json"))
    val attemptsFile = File(dir, "attempts.jsonl") // one attempt per line, added at the end (audit T-H6); each line sealed
    /** Counted up by [forgetInMemory]: attempts read before a wipe are not put back after it (plan of 1 Dec). */
    private var forgotten = 0
    val people = MutableStateFlow(load(peopleFile, "registered people") { it.map(::person) })
    val pending = MutableStateFlow(load(pendingFile, "requests for the PM") { it.map(::request) })
    /** People deleted on this phone: their face stays as a mark, so registering the name again still needs the PM
     *  and their face is not registered under another name (audit T-H4). "Delete everything" clears them. */
    val removed = MutableStateFlow(load(removedFile, "deleted people") { it.map(::person) })
    private val failuresFile = AtomicFile(File(dir, "failed-checks.json"))
    /** Failed attendance checks the supervisor said were a registered person (MD, 30 Nov: three in seven days open
     *  re-registration). Cleared when that person is recognised, approved or deleted. */
    val failures = MutableStateFlow(load(failuresFile, "failed checks") { it.map(::failure) })
    /** Short copies (only what the Results screen shows), read in the background: the file grows with every attempt. */
    val attempts = MutableStateFlow<List<JSONObject>>(emptyList())
    private val picksFile = AtomicFile(File(dir, "picks.json"))
    /** Names picked by hand on this phone (the MD's limits on picking, 30 Nov): who and when, never a face. Kept until
     *  the face data is wiped, never dropped by the clock (second review, 1 Dec: a clock set back must not erase them),
     *  for the per-worker limit (picks since the registration in use) and the weekly watch. */
    val picks = MutableStateFlow(load(picksFile, "picked names") { it.map { o -> Pick(o.getString("label"), o.getLong("at")) } })

    init {
        Thread { loadAttempts() }.start()
    }

    private fun <T> load(f: AtomicFile, what: String, parse: (List<JSONObject>) -> List<T>): List<T> {
        if (!f.baseFile.exists() && !File(f.baseFile.path + ".bak").exists()) return emptyList()
        return try {
            // Locked: the file is not empty, only closed (plan of 1 Dec), so everything stops; nothing is kept aside.
            val plain = open(f.baseFile.name, f.readFully()) ?: run {
                Log.e(TAG, "$what: the app is locked, the file was not read")
                broken.value = LOCKED
                return emptyList()
            }
            val a = JSONArray(String(plain))
            parse((0 until a.length()).map { a.getJSONObject(it) })
        } catch (t: Exception) {
            val bad = File(f.baseFile.path + ".bad-" + System.currentTimeMillis())
            // Copied, not moved: every start stops again until "Delete everything" (review F4).
            runCatching { f.baseFile.copyTo(bad) }.onFailure { Log.e(TAG, "could not copy the damaged file", it) }
            Log.e(TAG, "$what: the file could not be read (${t.javaClass.simpleName}); kept as ${bad.name}")
            broken.value = "The file of $what could not be read (kept aside as ${bad.name}). Registering, checking and " +
                "approving are stopped. Copy the file to the PC, then use Delete everything."
            emptyList()
        }
    }

    private fun vec(x: JSONArray) = FloatArray(x.length()) { x.getDouble(it).toFloat() }

    private fun person(o: JSONObject): Person {
        val al = o.getJSONArray("alpha")
        // Registrations of version 3 and earlier have no AuraFace template: the home screen asks to delete and register.
        val aura = o.optJSONArray("aura")?.let { x -> (0 until x.length()).map { vec(x.getJSONArray(it)) } } ?: emptyList()
        return Person(o.getString("label"), aura, DoubleArray(al.length()) { al.getDouble(it) }, o.getLong("made"),
            o.optString("deleted").takeIf { it.isNotEmpty() && it != "null" }, o.optLong("deleted_at"))
    }

    private fun failure(o: JSONObject) = Failure(o.getString("label"), vec(o.getJSONArray("aura")), o.getLong("at"))

    private fun request(o: JSONObject): Request {
        val al = o.getJSONArray("alpha")
        fun num(k: String) = if (!o.has(k) || o.isNull(k)) null else o.getDouble(k)
        return Request(o.getString("label"), vec(o.getJSONArray("aura")), DoubleArray(al.length()) { al.getDouble(it) },
            o.getLong("made"), num("own_score"), o.optString("look_alike").takeIf { it.isNotEmpty() && it != "null" }, num("look_alike_score"),
            num("fail_score"), o.optInt("fails"), o.optString("kind").takeIf { it.isNotEmpty() && it != "null" }, o.optString("by").takeIf { it.isNotEmpty() && it != "null" })
    }

    private fun write(f: AtomicFile, a: JSONArray) = synchronized(FILES) {
        // Sealed before the file is opened (plan of 1 Dec): a locked app writes nothing, and nothing in the clear.
        val sealed = seal(f.baseFile.name, a.toString().toByteArray())
        val out = f.startWrite()
        try {
            out.write(sealed)
            f.finishWrite(out) // synced to storage, then swapped in
        } catch (t: Throwable) {
            f.failWrite(out)
            throw t
        }
    }

    /** Written first, then shown: a failed write (a full disk) never leaves the screen and the file apart, never
     *  crashes a button, and stops everything like a damaged file (review F5). */
    private fun saved(what: String, block: () -> Unit): Boolean = try {
        block()
        true
    } catch (t: Exception) {
        Log.e(TAG, "$what could not be saved", t)
        broken.value = "Saving $what failed (${t.message}). Registering, checking and approving are stopped; restart the app."
        false
    }

    private fun setPeople(list: List<Person>) = saved("the registered people") { write(peopleFile, people(list)); people.value = list }
    private fun setRemoved(list: List<Person>) = saved("the deleted people") { write(removedFile, people(list)); removed.value = list }
    private fun setFailures(list: List<Failure>) = saved("the failed checks") {
        write(failuresFile, JSONArray().also { a ->
            for (f in list) a.put(JSONObject().put("label", f.label).put("at", f.at).put("aura", JSONArray(f.aura.map { it.toDouble() })))
        })
        failures.value = list
    }
    private fun setPicks(list: List<Pick>) = saved("the picked names") {
        write(picksFile, JSONArray().also { a -> for (k in list) a.put(JSONObject().put("label", k.label).put("at", k.at)) })
        picks.value = list
    }

    /** One name picked by hand (plan of 1 Dec). False when it could not be kept: then nothing may be accepted. */
    @Synchronized fun addPick(label: String): Boolean {
        if (broken.value != null) return false
        return setPicks(picks.value + Pick(label, System.currentTimeMillis()))
    }

    private fun setPending(list: List<Request>) = saved("the requests for the PM") { write(pendingFile, pendingJson(list)); pending.value = list }

    private fun people(list: List<Person>) = JSONArray().also { a ->
        for (p in list) a.put(
            JSONObject().put("label", p.label).put("made", p.made)
                .put("deleted", p.deleted ?: JSONObject.NULL).put("deleted_at", p.deletedAt)
                .put("aura", JSONArray(p.aura.map { v -> JSONArray(v.map { it.toDouble() }) }))
                .put("alpha", JSONArray(p.alpha.toList())),
        )
    }

    private fun pendingJson(list: List<Request>) = JSONArray().also { a ->
        for (r in list) a.put(
            JSONObject().put("label", r.label).put("made", r.made).put("own_score", r.ownScore ?: JSONObject.NULL)
                .put("look_alike", r.lookAlike ?: JSONObject.NULL).put("look_alike_score", r.lookAlikeScore ?: JSONObject.NULL)
                .put("fail_score", r.failScore ?: JSONObject.NULL).put("fails", r.fails)
                .put("kind", r.kind ?: JSONObject.NULL).put("by", r.by ?: JSONObject.NULL)
                .put("aura", JSONArray(r.aura.map { it.toDouble() })).put("alpha", JSONArray(r.alpha.toList())),
        )
    }

    private fun same(a: String, b: String) = Rules.key(a) == Rules.key(b)

    /**
     * A worker's face on this phone (P155): a usable record is registered; a first registration waiting for the PM is
     * not yet (`awaiting_confirmation`, `kind: first`), so the worker counts as not registered.
     */
    fun workerFace(employee: String): com.example.erp.core.WorkerFace = when {
        Rules.merged(people.value).any { same(it.label, employee) && Rules.usable(it) } -> com.example.erp.core.WorkerFace.REGISTERED
        pending.value.any { same(it.label, employee) } -> com.example.erp.core.WorkerFace.WAITING_FOR_PM
        else -> com.example.erp.core.WorkerFace.NOT_REGISTERED
    }

    /** The hand marks of [employee] that were saved (K15), as their times. */
    fun handMarks(employee: String): List<Long> = picks.value.filter { same(it.label, employee) }.map { it.at }

    /** A new person, only when [Rules.register] said Save (MD, 30 November 2026: one face per person, never two). */
    @Synchronized fun add(p: Person): Boolean {
        if (broken.value != null || people.value.any { same(it.label, p.label) }) return false
        return setPeople(people.value + p)
    }

    @Synchronized fun remove(label: String, reason: String) {
        if (broken.value != null || reason !in DELETE_REASONS) return
        val gone = Rules.merged(people.value.filter { same(it.label, label) })
        // A usable face is kept as a mark; a mixed or old record keeps its name only, so registering the name again
        // still goes to the PM (review F1). The mark first: a crash after it never loses it.
        val now = System.currentTimeMillis()
        val marks = gone.map { Person(it.label, if (Rules.usable(it)) it.aura else emptyList(), it.alpha, it.made, reason, now) }
        if (!setRemoved(Rules.marksAfter(removed.value, label) + marks)) return
        if (!setPeople(people.value.filter { !same(it.label, label) })) return
        if (!setPending(pending.value.filter { !same(it.label, label) })) return
        setFailures(failures.value.filter { !same(it.label, label) })
    }

    /** "This was [label]": a failed check of a registered person, with the face that failed. */
    /** The sentence for the card: recorded (n of 3), or why not. Every one is also a line in the results file, so
     *  who said which check was whom stays after the PM decides (review 3). */
    @Synchronized fun addFailure(label: String, aura: FloatArray): String {
        broken.value?.let { return "Not recorded: $it" }
        Rules.failureProblem(label, aura, people.value)?.let { return "Not recorded: $it." }
        // The same check recorded twice (the screen rebuilt and tapped again) counts once.
        if (failures.value.any { it.aura.contentEquals(aura) }) return "Already recorded."
        val now = System.currentTimeMillis()
        // Only failures of the last seven days are kept; one dated later than now (a clock set wrong) never counts.
        val kept = failures.value.filter { it.at in (now - FAIL_DAYS * 86_400_000L)..now }
        if (!setFailures(kept + Failure(label, aura, now))) return "Not recorded: ${broken.value}"
        val n = Rules.recentFailures(label, failures.value, now).size
        val own = Rules.merged(people.value).first { same(it.label, label) }
        runCatching { addAttempt(JSONObject().put("time", now).put("mode", "failed_check").put("label", own.label)
            .put("title", "Failed check of ${own.label} ($n tries in $FAIL_DAYS days)").put("own_score", Rules.score(aura, own))) }
            .onFailure { Log.e(TAG, "the failed check line could not be saved", it) }
        val fails = Rules.recentFailures(label, failures.value, now)
        val tries = Rules.attempts(fails)
        val a = tries.size
        val same = if (tries.last().size > 1) " (try ${tries.last().size} of this attempt)" else ""
        // Never sent by itself (MD, 30 Nov): the supervisor decides whether to ask, and the PM approves.
        return when {
            a < FAILS_NEEDED -> "Failed attendance attempt $a of $FAILS_NEEDED for ${own.label}$same. Try again later; re-registration opens after $FAILS_NEEDED, the last ${Rules.spreadWords()} after the first."
            !Rules.reregistrationOpen(fails) -> "Failed attendance attempt $a for ${own.label}$same. Try a check of ${own.label} again " +
                "${Rules.whenToTry(fails, now)}; if it fails again, you may ask for re-registration."
            else -> "Failed attendance attempt $a for ${own.label}$same: you may now ask for re-registration (the Re-register button on the home screen; the PM approves)."
        }
    }

    /** Recognised: the face works, so its failed checks no longer count. */
    @Synchronized fun clearFailures(label: String) {
        if (broken.value != null || failures.value.none { same(it.label, label) }) return
        setFailures(failures.value.filter { !same(it.label, label) })
    }



    /** A request for the PM (MD, 30 November 2026): a re-registration of a person whose face changed, or a new name
     *  whose face is close to another person's. The old face stays in use until the PM approves. One per name. */
    @Synchronized fun request(r: Request): Boolean {
        if (broken.value != null) return false
        return setPending(pending.value.filter { !same(it.label, r.label) } + r)
    }

    /** Why the PM cannot approve this request now, or null (shown on the card; the button stays off). */
    fun approvalProblem(r: Request): String? = broken.value ?: Rules.approvalProblem(r, people.value, removed.value, pending.value,
        failures.value, System.currentTimeMillis())

    /** The PM approves: checked again, then the new face replaces the old one (never added to it). */
    @Synchronized fun approve(r: Request): String? {
        approvalProblem(r)?.let { return it }
        if (!setPeople(people.value.filter { !same(it.label, r.label) } + Person(r.label, listOf(r.aura), r.alpha, r.made))) return broken.value
        if (!setPending(pending.value.filter { it !== r })) return broken.value
        if (!setRemoved(Rules.marksAfter(removed.value, r.label))) return broken.value
        if (!setFailures(failures.value.filter { !same(it.label, r.label) })) return broken.value
        return null
    }

    @Synchronized fun reject(r: Request) {
        if (broken.value != null) return
        setPending(pending.value.filter { it !== r })
    }

    /** One line added to the file; only a short copy is kept in memory. Each line is sealed on its own and written as
     *  base64 (plan of 1 Dec); locked, it throws and nothing is written (the callers say the line was not saved). */
    @Synchronized fun addAttempt(o: JSONObject) {
        synchronized(FILES) {
            val line = Base64.encodeToString(seal(attemptsFile.name, o.toString().toByteArray()), Base64.NO_WRAP)
            dir.mkdirs() // after a wipe the folder is gone
            attemptsFile.appendText(line + "\n")
        }
        attempts.value = attempts.value + short(o)
    }

    // The trial's one-time conversion of the old attempts.json is left out: this app never had that file (plan of 1 Dec).
    private fun loadAttempts() {
        val round = synchronized(this) { forgotten }
        if (!attemptsFile.exists()) return
        var bad = 0
        // A copy of the key, wiped after: the app's key is not held while the whole file is read (second review, 1 Dec:
        // every fingerprint and safe call waits while the key is in use).
        val key = com.example.erp.app.Session.withKey { it.copyOf() }
        val list = key?.let {
            val read = ArrayList<JSONObject>()
            try {
                attemptsFile.forEachLine { line ->
                    // A line that is cut off, changed or sealed with another key is skipped and counted, as the trial does.
                    if (line.isNotBlank()) try {
                        val plain = Seal.open(key, attemptsFile.name, Base64.decode(line, Base64.NO_WRAP)) ?: throw IOException("not sealed with this key")
                        read += short(JSONObject(String(plain)))
                    } catch (e: Exception) { bad++ }
                }
            } finally {
                key.fill(0)
            }
            read
        }
        if (list == null) { // locked: the results are not empty, only closed (plan of 1 Dec)
            Log.e(TAG, "attempts.jsonl: the app is locked, the file was not read")
            broken.compareAndSet(null, LOCKED)
            return
        }
        if (bad > 0) Log.e(TAG, "attempts.jsonl: $bad lines could not be read (a cut-off last line after a crash?)")
        synchronized(this) { // attempts added while the file was read: kept once (the same time is the same attempt)
            if (round != forgotten) return // wiped meanwhile: what was read belongs to nobody now
            val seen = list.map { it.optLong("time") }.toSet()
            attempts.value = list + attempts.value.filter { it.optLong("time") !in seen }
        }
    }

    private fun short(o: JSONObject) = JSONObject().also { s ->
        for (k in listOf("time", "tag", "camera", "title", "aura_scores", "light", "enhanced_frames", "people_total", "shape", "flat", "blinks", "seconds"))
            if (o.has(k)) s.put(k, o.get(k))
        o.optJSONArray("stranger_top5")?.optJSONObject(0)?.let { s.put("stranger_top5", JSONArray().put(it)) }
    }

    @Synchronized fun clear() {
        people.value = emptyList()
        attempts.value = emptyList()
        pending.value = emptyList()
        removed.value = emptyList()
        failures.value = emptyList()
        picks.value = emptyList()
        picksFile.delete()
        failuresFile.delete()
        peopleFile.delete()
        pendingFile.delete()
        removedFile.delete()
        attemptsFile.delete()
        broken.value = null
    }

    /** What is in memory goes too (after [wipe]): the screens then show an empty phone. */
    @Synchronized fun forgetInMemory() {
        forgotten++
        people.value = emptyList()
        attempts.value = emptyList()
        pending.value = emptyList()
        removed.value = emptyList()
        failures.value = emptyList()
        picks.value = emptyList()
        broken.value = null
    }

    companion object {
        const val TAG = "Store"
        const val LOCKED = "The face files cannot be opened while the app is locked. Registering, checking and approving " +
            "are stopped; open the app with your fingerprint, then restart it."

        /** Held for every write and for [wipe], so no write lands in the folder after it was deleted (plan of 1 Dec). */
        private val FILES = Any()

        /** The app's own face files. */
        const val APP = "face"

        /** The Face trial page's own (test builds; second re-review, 1 Dec): never the app's, so nothing done on the
         *  trial page (register, approve, delete) can change the app's faces. */
        const val TRIAL = "face-trial"

        /** The private folder for every face file of [name] (plan of 1 Dec). */
        fun folder(context: Context, name: String = APP) = File(context.filesDir, name)

        /** Sealed with the app's data key, bound to the file's name. Throws while the app is locked: a failed save. */
        private fun seal(name: String, plain: ByteArray): ByteArray =
            com.example.erp.app.Session.withKey { Seal.seal(it, name, plain) } ?: throw IOException("the app is locked")

        /** Opened with the app's data key; null while the app is locked. Throws when the bytes were not sealed with
         *  this key under this name, or were changed since: treated as a file that cannot be read. */
        private fun open(name: String, sealed: ByteArray): ByteArray? = com.example.erp.app.Session.withKey { key ->
            Seal.open(key, name, sealed) ?: throw IOException("not sealed with this key, or changed")
        }

        /** Every face file on this phone is deleted (sign-out, another person, the key lost or made anew; plan of
         *  1 Dec): the whole face folder, damaged copies too, and the voice's made-up sounds of people's names
         *  (`files/voice/`, see [Kokoro]; its version mark stays, so the voice goes on and makes them again).
         *  Works while the app is locked: deleting needs no key. */
        /** P323: false when a face folder could not be deleted whole. */
        fun wipe(context: Context, trialToo: Boolean = true): Boolean = synchronized(FILES) {
            var whole = true
            for (face in listOfNotNull(folder(context, APP), folder(context, TRIAL).takeIf { trialToo }))
                if (face.exists() && !face.deleteRecursively()) {
                    Log.e(TAG, "a face folder could not be deleted whole")
                    whole = false
                }
            Kokoro.wipeMade(context)
            whole
        }
    }
}

/** A name picked by hand on this phone: whose, and when (epoch ms). */
class Pick(val label: String, val at: Long)
