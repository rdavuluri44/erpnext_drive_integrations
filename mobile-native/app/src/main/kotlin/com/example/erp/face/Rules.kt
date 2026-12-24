package com.example.erp.face

import com.example.erp.core.FaceNumbers
import java.util.Locale
import kotlin.math.min
import kotlin.math.sqrt

/*
 * Every identity decision of the trial, as plain functions with no Android in them, so the PC tests each path of the
 * path table: one case per row in RulesCheck, run on the PC by RulesTest (plan of 1 Dec: this used to point to a
 * private audit that is not in this repository). The session only gathers the face readings; what is saved, sent to
 * the PM, refused or recognised is decided here.
 */

const val AURA_SIZE = 512 // AuraFace's numbers per face

fun unit(v: FloatArray): FloatArray {
    val n = sqrt(v.sumOf { (it * it).toDouble() }).toFloat().coerceAtLeast(1e-9f)
    return FloatArray(v.size) { v[it] / n }
}

/** Both unit length. A different length or a broken number is never compared: [valid] refuses it first. */
fun cosine(a: FloatArray, b: FloatArray): Double {
    if (a.size != b.size) return Double.NaN
    return a.indices.sumOf { (a[it] * b[it]).toDouble() }
}

/** A registered person: one AuraFace template (MD, 30 November: one face per person). Older registrations may hold
 *  none (before AuraFace) or several (before the one-face rule): [Rules.mixed] and [Rules.usable] sort them out. */
class Person(val label: String, val aura: List<FloatArray>, val alpha: DoubleArray, val made: Long,
             val deleted: String? = null, val deletedAt: Long = 0) // set on the marks of deleted people: why and when

/** One failed attendance check of a registered person (MD, 30 November): a live face in good light and position that
 *  was not recognised, which the supervisor said was [label]. Three of them in seven days open re-registration. */
class Failure(val label: String, val aura: FloatArray, val at: Long)

/** Why a face may be deleted (MD, 30 November): never to change a face (that is re-registration after failed checks).
 *  Face attendance is part of the employment contract, so there is no separate "consent withdrawn": ending it means the
 *  employment ends (MD, 30 Nov). */
const val WRONG_FACE = "Wrong face found"
val DELETE_REASONS = listOf("Employment ended", WRONG_FACE)

// P310: the stored face download's re-registration numbers (core FaceNumbers), never looser than the MD's of 30 Nov.
val FAILS_NEEDED: Int get() = FaceNumbers.reregistrationAttempts // failed checks that open re-registration (3 or more)
val FAIL_DAYS: Long get() = FaceNumbers.reregistrationDays.toLong() // within this many days (7 or fewer)
// From the first to the last failed check at least this long (MD, 30 Nov): a check again after about an hour, so
// three failures cannot be gathered in two minutes (a mask, then "Again" twice).
val FAIL_SPREAD_MS: Long get() = FaceNumbers.reregistrationMinHours * 3_600_000L // `reregistration_min_hours` (1 or more)
// Failed tries closer than this to the one before are one attendance attempt (MD, 30 Nov: "Again" pressed three times
// is one attempt). 10 minutes: the MD, 30 Nov.
val ATTEMPT_GAP_MS: Long get() = FaceNumbers.attemptWindowMinutes * 60_000L // `attempt_window_minutes` (10 or more)
// The new face against the faces that failed: the same person on other days (the match line; MD, 30 Nov).
val FAIL_MATCH: Double get() = MATCH_AURA

/** Waiting for the PM. [ownScore]: a re-registration, the new face against the person's current (or deleted) one.
 *  [lookAlike]: a new name whose face is close to another person (from the floor to the match line). */
class Request(
    val label: String, val aura: FloatArray, val alpha: DoubleArray, val made: Long,
    val ownScore: Double?, val lookAlike: String? = null, val lookAlikeScore: Double? = null,
    val failScore: Double? = null, val fails: Int = 0, // a re-registration: against the failed checks' faces, and how many
    // The app's registrations (P155; API.md `face_enrol`): a first registration waits for the PM too (`kind: first`),
    // and [by], who registered it, may never approve it. The trial's own page leaves both empty.
    val kind: String? = null, val by: String? = null,
)

object Rules {
    /** The failed checks of this name in the last [FAIL_DAYS] days before [now]. */
    fun recentFailures(label: String, failures: List<Failure>, now: Long): List<Failure> =
        failures.filter { key(it.label) == key(label) && it.at <= now && now - it.at <= FAIL_DAYS * 86_400_000L && valid(it.aura) }

    /** The failed tries grouped into attendance attempts: a try within [ATTEMPT_GAP_MS] of the one before belongs
     *  to the same attempt. Each attempt is its list of tries, in time order. */
    fun attempts(fails: List<Failure>): List<List<Failure>> {
        val out = mutableListOf<MutableList<Failure>>()
        for (f in fails.sortedBy { it.at }) {
            if (out.isNotEmpty() && f.at - out.last().last().at < ATTEMPT_GAP_MS) out.last() += f else out += mutableListOf(f)
        }
        return out
    }

    /** P310: "an hour" or "2 hours": the stored `reregistration_min_hours`, as the sentences say it. */
    fun spreadWords(): String = FaceNumbers.reregistrationMinHours.let { if (it == 1) "an hour" else "$it hours" }

    /** Re-registration may be asked for: enough failed attempts, the last starting [FAIL_SPREAD_MS] or more after the first. */
    fun reregistrationOpen(fails: List<Failure>): Boolean {
        val a = attempts(fails)
        return a.size >= FAILS_NEEDED && a.last().first().at - a.first().first().at >= FAIL_SPREAD_MS
    }

    /** Minutes until an attempt again can open re-registration (0 when it can now). */
    fun minutesToWait(fails: List<Failure>, now: Long): Long =
        ((fails.minOf { it.at } + FAIL_SPREAD_MS - now + 59_999) / 60_000).coerceAtLeast(0)

    /** The marks left after [label] is approved or deleted again: a face deleted as wrong is never forgotten, so it
     *  stays blocked under every name (review: approval used to throw it away). */
    fun marksAfter(removed: List<Person>, label: String) = removed.filter { key(it.label) != key(label) || it.deleted == WRONG_FACE }

    /** The face found wrong for this name, when the new face is that face again. */
    fun wrongFaceAgain(a: FloatArray, k: String, removed: List<Person>) =
        removed.firstOrNull { key(it.label) == k && it.deleted == WRONG_FACE && usable(it) && score(a, it) >= SAME_FACE_AURA }

    /** When an attempt can open re-registration: "in about N minutes", or "now". */
    fun whenToTry(fails: List<Failure>, now: Long) = minutesToWait(fails, now).let { if (it > 0) "in about $it minutes" else "now" }

    /** What the worker's greyed or open "Re-register" button says, or null when nothing failed. */
    fun reregisterHint(label: String, failures: List<Failure>, now: Long): String? {
        val fails = recentFailures(label, failures, now)
        if (fails.isEmpty()) return null
        val n = attempts(fails).size
        return when {
            reregistrationOpen(fails) -> "Re-register: open ($n failed attendance attempts). You ask by hand; the PM approves."
            n >= FAILS_NEEDED -> "Re-register opens if an attempt ${whenToTry(fails, now)} fails too (now $n failed attempts)."
            else -> "Re-register opens after $FAILS_NEEDED failed attendance attempts, the last ${spreadWords()} after the first (now $n of $FAILS_NEEDED)."
        }
    }

    /** The lowest score of [a] against each failed face: every one must be the person, not only their average
     *  (review 1b: two other faces could hide inside a mean). */
    fun failMatch(a: FloatArray, fails: List<Failure>) = fails.minOfOrNull { cosine(a, it.aura) }

    /** A deleted face that is the person's earlier face (a mark of a face found to be wrong is not: review 1c; it
     *  still blocks that face under other names). */
    private fun earlierFace(k: String, removed: List<Person>) =
        removed.lastOrNull { key(it.label) == k && usable(it) && it.deleted != WRONG_FACE }

    /** Why "This was [label]" is not taken for this failed face, or null: a face below the floor against the
     *  person's current face is another person, whatever the supervisor says (review 1b). */
    fun failureProblem(label: String, aura: FloatArray, people: List<Person>): String? {
        if (!valid(aura)) return "the face reading is broken"
        val own = merged(people).firstOrNull { key(it.label) == key(label) } ?: return "$label is not registered"
        if (!usable(own)) return "$label's record is not one face"
        val s = score(aura, own)
        return if (s < SAME_PERSON_FLOOR) "this face is not $label's (AuraFace %.3f; the same person scores %.2f or more)".format(s, SAME_PERSON_FLOOR) else null
    }

    /** Counts towards re-registration: a live face that passed every step (good light and position) and was not
     *  recognised, not sure, or taken for a stranger (MD, 30 Nov). Photos, "not live", a changed face never count. */
    fun countsAsFailure(c: Check, live: Boolean, sessionFailed: Boolean, a: FloatArray?): Boolean =
        !c.recognised && live && !sessionFailed && a != null && valid(a) && c.known > 0 && c.strangerScores.isNotEmpty() &&
            (c.title.startsWith("Not recognised") || c.title.startsWith("Not sure") || c.title.startsWith("Wrong: taken"))

    /** One spelling of a name for every comparison: "Asha", " asha " and "ASHA" are one person. */
    fun key(name: String) = clean(name).lowercase(Locale.ROOT)

    fun clean(name: String) = name.trim().split(' ', '\t', '\n').filter { it.isNotEmpty() }.joinToString(" ")

    /** Why a typed name cannot be used, or null. Never cut: two long names cut to 12 letters became one person. */
    fun nameProblem(name: String): String? = when {
        clean(name).isEmpty() -> "Type a name or code."
        clean(name).length > 12 -> "At most 12 letters (it is never cut, so two long names never become one)."
        clean(name).any { it.code > 0x7e || it.code < 0x20 } -> "English letters, digits and spaces only (look-alike letters of other alphabets are refused)."
        else -> null
    }

    fun valid(v: FloatArray) = v.size == AURA_SIZE && v.all { it.isFinite() }

    fun mean(vs: List<FloatArray>): FloatArray = unit(FloatArray(vs[0].size) { k -> vs.sumOf { it[k].toDouble() }.toFloat() })

    /** The lowest score between any two of these faces (1.0 for one face). */
    fun steadiest(vs: List<FloatArray>): Double {
        var low = 1.0
        for (i in vs.indices) for (j in i + 1 until vs.size) low = min(low, cosine(vs[i], vs[j]))
        return low
    }

    /** Registrations of one name that are not one face (someone added to another person's name before 30 Nov). */
    fun mixed(p: Person) = p.aura.size > 1 && steadiest(p.aura) < SAME_SESSION

    /** Used for recognition and as "the current face": an AuraFace registration that is one face. */
    fun usable(p: Person) = p.aura.isNotEmpty() && !mixed(p) && p.aura.all { valid(it) }

    fun score(a: FloatArray, p: Person) = p.aura.filter { valid(it) }.maxOfOrNull { cosine(a, it) } ?: -1.0

    /** Records of one name as one record (older versions could keep "Asha" and "asha" apart; review F10): two
     *  different faces under one name are then a mixed record, one face twice is still one person. */
    fun merged(list: List<Person>): List<Person> = list.groupBy { key(it.label) }.values.map { g ->
        if (g.size == 1) g[0] else Person(g[0].label, g.flatMap { it.aura }, g[0].alpha, g.maxOf { it.made })
    }

    /** What a registration does. */
    sealed class Reg {
        class Refuse(val title: String, val lines: List<String>, val fail: String, val record: Map<String, Any>) : Reg()
        object Save : Reg()
        class Ask(val request: Request) : Reg()
    }

    /** Another face close to this one: a registered person, a deleted one, or a request waiting for the PM. */
    class Close(val label: String, val score: Double, val where: String)

    private fun closest(a: FloatArray, key: String, people: List<Person>, removed: List<Person>, pending: List<Request>): Close? =
        (merged(people).filter { key(it.label) != key }.map { Close(it.label, score(a, it), "registered") } +
            merged(removed).filter { key(it.label) != key }.map { Close(it.label, score(a, it), "deleted") } +
            pending.filter { key(it.label) != key && valid(it.aura) }.map { Close(it.label, cosine(a, it.aura), "waiting for the PM") })
            .maxByOrNull { it.score }

    /**
     * One registration under [label] from the straight-on faces [frames] (unit length). [removed]: people deleted on
     * this phone, kept as a mark so that deleting a name and registering it again still needs the PM (audit T-H4).
     */
    fun register(typed: String, frames: List<FloatArray>, at: Long, alpha: DoubleArray,
                 people: List<Person>, removed: List<Person>, pending: List<Request>, failures: List<Failure> = emptyList()): Reg {
        val label = clean(typed)
        if (frames.isEmpty()) return Reg.Refuse("No face seen. Try again.", emptyList(), "No face reading", emptyMap())
        if (!frames.all { valid(it) }) return Reg.Refuse("The face reading failed. Try again.",
            listOf("A face reading had broken numbers; nothing was saved."), "Broken face reading", emptyMap())
        val low = steadiest(frames)
        if (low < SAME_SESSION) return Reg.Refuse(
            "The face changed during registration. Not saved.",
            listOf("Two photos of this registration differ: AuraFace %.3f (one person scores %.1f or more)".format(low, SAME_SESSION),
                "Only the person being registered may be in front of the camera."),
            "The face changed", mapOf("session_min" to low),
        )
        val a = mean(frames)
        val k = key(label)
        val own = merged(people).firstOrNull { key(it.label) == k }
        if (own != null && own.aura.isEmpty()) return Reg.Refuse(
            "This name has an old registration. Not saved.",
            listOf("$label was registered before AuraFace: a new registration replaces it once the project manager confirms it; HR or the admin arrange it."),
            "Old registration", emptyMap(),
        )
        if (own != null && !usable(own)) return Reg.Refuse(
            "This name holds two different faces. Not saved.",
            listOf("$label's registrations are not one face: HR or the admin look into it."),
            "Mixed registration", emptyMap(),
        )
        // A registered face that still works is never replaced (MD, 30 November): re-registration opens only after
        // the face failed at attendance three times in seven days.
        val fails = if (own != null) recentFailures(own.label, failures, at) else emptyList()
        if (own != null && !reregistrationOpen(fails)) return Reg.Refuse(
            "Re-registration is not open yet. Not saved.",
            listOf("${own.label} is registered. A new face is taken only after ${own.label}'s face failed $FAILS_NEEDED attendance attempts in $FAIL_DAYS days, the last at least ${spreadWords()} after the first (now ${attempts(fails).size} of $FAILS_NEEDED).",
                if (attempts(fails).size >= FAILS_NEEDED) "Try a check of ${own.label} again ${whenToTry(fails, at)}; if it fails again, you may ask for re-registration."
                else "After a check that was not recognised, choose \"This was ${own.label}\" on the result."),
            "Re-registration not open (${attempts(fails).size} of $FAILS_NEEDED failed attempts)", mapOf("failed_attempts" to attempts(fails).size),
        )
        val earlier = own ?: earlierFace(k, removed)
        val ownScore = earlier?.let { score(a, it) }
        if (ownScore != null && ownScore < SAME_PERSON_FLOOR) return Reg.Refuse(
            "This is not the same person as $label. Not saved.",
            listOf("AuraFace %.3f against $label's ${if (own == null) "deleted" else "current"} face (the same person scores %.2f or more)".format(ownScore, SAME_PERSON_FLOOR),
                "Re-registration is only for the same person whose face changed (a beard, a shaved head).",
                "If it really is $label after a very big change, HR checks $label's identity document and registers $label afresh."),
            "Not the same person as $label", mapOf("own_score" to ownScore),
        )
        val failScore = failMatch(a, fails)
        if (failScore != null && !(failScore >= FAIL_MATCH)) return Reg.Refuse(
            "This is not the face that failed the checks. Not saved.",
            listOf("AuraFace %.3f against the least alike of ${own!!.label}'s failed checks (the same person scores %.2f or more)".format(failScore, FAIL_MATCH),
                "Only the person whose checks failed can be registered again."),
            "Not the face that failed", mapOf("fail_score" to failScore),
        )
        val near = closest(a, k, people, removed, pending)
        if (near != null && near.score >= SAME_FACE_AURA) return Reg.Refuse(
            "Already registered as ${near.label}. Not saved.",
            listOf("Same face as ${near.label} (${near.where}): AuraFace %.3f (match from %.2f)".format(near.score, SAME_FACE_AURA),
                if (near.where == "deleted") "To register this person again, use the name ${near.label}: the PM approves it."
                else "One person is never registered under two names."),
            "Same face as ${near.label}", mapOf("same_face_as" to near.label, "same_face_score" to near.score, "same_face_where" to near.where),
        )
        wrongFaceAgain(a, k, removed)?.let { w -> return Reg.Refuse(
            "This is the face that was found wrong for this name. Not saved.",
            listOf("It was deleted from ${w.label} as \"$WRONG_FACE\": AuraFace %.3f against it.".format(score(a, w)),
                "The real ${w.label} registers in person, with HR checking the identity document."),
            "The face found wrong for ${w.label}", mapOf("wrong_face_score" to score(a, w)),
        ) }
        val alike = near?.takeIf { it.score >= REREG_FLOOR }
        // A name deleted before (its record was mixed or old, so only the name is kept) goes to the PM (review F1).
        val deletedName = own == null && earlier == null && removed.any { key(it.label) == k }
        // A request waiting under this name stays the PM's: a retry that scores lower never skips it (review F3).
        val waiting = pending.firstOrNull { key(it.label) == k }
        if (ownScore == null && alike == null && !deletedName && waiting == null) return Reg.Save
        return Reg.Ask(Request(own?.label ?: label, a, alpha, at, ownScore, alike?.label ?: waiting?.lookAlike,
            alike?.score ?: waiting?.lookAlikeScore, failScore, fails.size))
    }

    /** The signed-in person [me] may approve [r]: never their own registration, and never one whose maker is unknown. */
    fun mayApprove(r: Request, me: String?): Boolean = me != null && !r.by.isNullOrBlank() && key(me).isNotEmpty() && key(r.by) != key(me)

    /**
     * [register] for the app (P155; API.md `face_enrol`): every registration that would change a face waits for the
     * PM, a first one too, and each request names who made it ([by], never blank) and its kind: `first` (a new name,
     * also registered again while it waits), `look_alike`, `reregistration` (a face in use or deleted, which [register]
     * already sends to the PM). The trial's own page keeps [register].
     */
    /** The registration Session's decision: the app's ([registerFor]) when [by] is set, the trial page's otherwise. */
    fun decide(by: String?, typed: String, frames: List<FloatArray>, at: Long, alpha: DoubleArray,
               people: List<Person>, removed: List<Person>, pending: List<Request>, failures: List<Failure> = emptyList()): Reg =
        if (by != null) registerFor(by, typed, frames, at, alpha, people, removed, pending, failures)
        else register(typed, frames, at, alpha, people, removed, pending, failures)

    fun registerFor(by: String, typed: String, frames: List<FloatArray>, at: Long, alpha: DoubleArray,
                    people: List<Person>, removed: List<Person>, pending: List<Request>, failures: List<Failure> = emptyList()): Reg {
        require(by.isNotBlank()) { "a registration needs the person who makes it" }
        val reg = register(typed, frames, at, alpha, people, removed, pending, failures)
        val waiting = pending.firstOrNull { key(it.label) == key(typed) }
        fun kind(r: Request) = when {
            waiting?.kind == "first" && r.ownScore == null -> "first"
            r.ownScore != null -> "reregistration"
            r.lookAlike != null -> "look_alike"
            else -> "first"
        }
        return when (reg) {
            is Reg.Refuse -> reg
            Reg.Save -> Reg.Ask(Request(clean(typed), mean(frames), alpha, at, null, kind = "first", by = by))
            is Reg.Ask -> reg.request.let { r -> Reg.Ask(Request(r.label, r.aura, r.alpha, r.made, r.ownScore, r.lookAlike, r.lookAlikeScore, r.failScore, r.fails, kind(r), by)) }
        }
    }

    /** Why the PM cannot approve this request now, or null. Checked again at approval: the people may have changed
     *  since the request was made, and requests made before the floor existed are still on the phone (audit T-C3). */
    fun approvalProblem(r: Request, people: List<Person>, removed: List<Person>, pending: List<Request>,
                        failures: List<Failure> = emptyList(), now: Long = r.made): String? {
        if (!valid(r.aura)) return "The face reading is broken: reject it."
        val k = key(r.label)
        val own = merged(people).firstOrNull { key(it.label) == k }
        if (own != null && !usable(own)) return "${r.label}'s record is not one face: reject it; HR or the admin look into it."
        if (r.ownScore == null && own != null) return "${r.label} was registered meanwhile: reject it."
        val earlier = own ?: earlierFace(k, removed)
        if (r.ownScore != null && earlier == null) return "${r.label} is no longer registered: reject it."
        wrongFaceAgain(r.aura, k, removed)?.let { return "This is the face that was found wrong for ${it.label}: reject it." }
        if (earlier != null) {
            val s = score(r.aura, earlier)
            if (s < SAME_PERSON_FLOOR) return "NOT the same person as ${r.label} (%.3f): reject it.".format(s)
        }
        val near = closest(r.aura, k, people, removed, pending)
        if (near != null && near.score >= SAME_FACE_AURA) return "This face is ${near.label}'s (${near.where}, %.3f): reject it.".format(near.score)
        if (own != null) {
            // Recognised again since the request (the failed checks were cleared): the old face works, nothing to replace.
            val fails = recentFailures(own.label, failures, now)
            if (attempts(fails).size < FAILS_NEEDED) return "${r.label}'s face works again, or the failed checks are older than $FAIL_DAYS days: reject it."
            if (!reregistrationOpen(fails)) return "The failed checks of ${r.label} are less than an hour apart: reject it."
            val f = failMatch(r.aura, fails) ?: -1.0
            if (!(f >= FAIL_MATCH)) return "Not the face that failed the checks (%.3f): reject it.".format(f)
        }
        return null
    }

    /** What one attendance check found. [second]: the next registered person or the closest stranger, whichever is higher. */
    class Check(
        val title: String, val recognised: Boolean, val scores: List<Pair<Person, Double>>, val strangerTop: List<Int>,
        val strangerScores: DoubleArray, val nearestScore: Double, val strangerWins: Boolean, val gap: Double?, val known: Int,
    )

    /**
     * Attendance among the registered people and the synthetic strangers. [a]: the session's face (unit length) or
     * null. A mixed registration is never recognised (audit T-C2). Without strangers nothing is recognised (T-M2).
     */
    fun attendance(a: FloatArray?, live: Boolean, people: List<Person>, strangers: Array<FloatArray>): Check {
        val known = merged(people).filter { usable(it) }
        val ok = a != null && valid(a)
        val scores = if (!ok) emptyList() else known.map { it to score(a!!, it) }.sortedByDescending { it.second }
        val ss = if (!ok) DoubleArray(0) else DoubleArray(strangers.size) { cosine(a!!, strangers[it]) }
        val top = ss.indices.sortedByDescending { ss[it] }.take(5)
        val nearestScore = top.firstOrNull()?.let { ss[it] } ?: -1.0
        val best = scores.firstOrNull()
        val next = scores.drop(1).firstOrNull()
        val strangerWins = top.isNotEmpty() && nearestScore >= MATCH_AURA && nearestScore > (best?.second ?: -1.0)
        val second = maxOf(next?.second ?: -1.0, nearestScore)
        val gap = best?.let { it.second - second }
        val clearGap = gap != null && gap >= MARGIN
        val recognised = ok && live && strangers.isNotEmpty() && best != null && best.second >= MATCH_AURA && !strangerWins && clearGap
        val title = when {
            known.isEmpty() -> "Register again first (new model)"
            a == null -> "No face seen. Try again."
            !ok -> "The face reading failed. Try again."
            strangers.isEmpty() -> "The stranger check did not load. Not recorded."
            !live -> "Not a live face"
            strangerWins -> "Wrong: taken for stranger #${top.first()}"
            recognised -> "Recognised: ${best!!.first.label}"
            best != null && best.second >= MATCH_AURA && !clearGap ->
                "Not sure: ${best.first.label} or ${if (next != null && next.second >= nearestScore) next.first.label else "a stranger"}"
            else -> "Not recognised. If you wear a mask, take it off and try again."
        }
        return Check(title, recognised, scores, top, ss, nearestScore, strangerWins, gap, known.size)
    }

    /**
     * Whether the session proved a live person. [failed]: a step failed or the face changed. Registration: the
     * moves' depth and every straight-on reading at least "maybe live". Attendance: every reading live, or the one
     * request (a blink, or a small turn with depth; a turn that could not be measured asked a blink as well).
     */
    fun live(register: Boolean, failed: Boolean, flat: Double?, reals: List<Double>, stepUp: Step?, extraBlink: Boolean): Boolean {
        val f = flat?.takeIf { it.isFinite() }
        return when {
            failed -> false
            register -> f != null && f >= FLAT_MIN && reals.isNotEmpty() && reals.min() >= FAS_LOW
            stepUp == null -> reals.isNotEmpty() && reals.average() >= FAS_HIGH && reals.min() >= FAS_LOW
            stepUp == Step.BLINK_ONCE -> true // the blink was seen, and the last face is the first (Step.AGAIN)
            else -> if (f != null) f >= FLAT_MIN else extraBlink
        }
    }
}
