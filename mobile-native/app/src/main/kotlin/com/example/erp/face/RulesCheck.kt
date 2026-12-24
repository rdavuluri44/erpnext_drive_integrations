package com.example.erp.face

import java.util.Random
import kotlin.math.sqrt

/**
 * One case per row of the path table (docs/audits/2026-11-30-face-attendance-deep-audit.md, section 7), on synthetic
 * faces only: real AuraFace numbers of ControlFace10K strangers, and faces made at an exact score from them. Run on
 * the PC (RulesTest) and at every start on the phone (the home screen shows "Rules self-test ok n/n"), because
 * Android's text and number formatting is not the PC's (lesson E20).
 */
object RulesCheck {
    class Case(val name: String, val ok: Boolean, val detail: String)

    /** A face scoring exactly [c] against [s] (both unit length). */
    fun at(s: FloatArray, c: Double, seed: Long): FloatArray {
        val r = Random(seed)
        val n = FloatArray(s.size) { r.nextGaussian().toFloat() }
        val d = cosine(n, s)
        val o = unit(FloatArray(s.size) { (n[it] - d * s[it]).toFloat() }) // the part of n at right angles to s
        val k = sqrt(1 - c * c)
        return unit(FloatArray(s.size) { (c * s[it] + k * o[it]).toFloat() })
    }

    /** A face between two people: [ca] towards [x] and [cb] towards [y] (nearly at right angles), the rest elsewhere. */
    fun mix(x: FloatArray, ca: Double, y: FloatArray, cb: Double, seed: Long): FloatArray {
        val r = at(x, 0.0, seed) // a direction at right angles to x
        val ry = cosine(r, y)
        val o = unit(FloatArray(x.size) { (r[it] - ry * y[it]).toFloat() })
        val k = sqrt((1 - ca * ca - cb * cb).coerceAtLeast(0.0))
        return unit(FloatArray(x.size) { (ca * x[it] + cb * y[it] + k * o[it]).toFloat() })
    }

    private const val DAY = 86_400_000L

    private fun p(label: String, vararg aura: FloatArray) = Person(label, aura.toList(), DoubleArray(0), 0)

    /** P310: the cases are written for the values fixed before P310, so they run with those, whatever the server stored. */
    fun run(strangers: Array<FloatArray>): List<Case> = com.example.erp.core.FaceNumbers.asBefore { runFixed(strangers) }

    private fun runFixed(strangers: Array<FloatArray>): List<Case> {
        require(strangers.size >= 50) { "needs the strangers" }
        // Three different people: strangers far from each other (below 0.2), so nothing else decides.
        val picks = mutableListOf(0)
        for (i in 1 until strangers.size) if (picks.size < 4 && picks.all { cosine(strangers[it], strangers[i]) < 0.2 }) picks += i
        val (a, b, c, d) = picks.map { strangers[it] }
        val crowd = strangers.filterIndexed { i, _ -> i !in picks }.toTypedArray()
        fun shots(f: FloatArray, seed: Long) = List(5) { at(f, 0.9, seed + it) } // five straight-on photos of one face
        val out = mutableListOf<Case>()
        fun case(name: String, ok: Boolean, detail: () -> String = { "" }) { out += Case(name, ok, if (ok) "" else detail()) }
        fun reg(label: String, f: List<FloatArray>, people: List<Person> = emptyList(), removed: List<Person> = emptyList(),
                pending: List<Request> = emptyList(), failures: List<Failure> = emptyList(), at: Long = DAY) =
            Rules.register(label, f, at, DoubleArray(0), people, removed, pending, failures)
        // Three failed checks of [label] with the face that failed, on the day before the registration.
        fun failed(label: String, face: FloatArray, seed: Long) = List(FAILS_NEEDED) { Failure(label, at(face, 0.95, seed + it), it * (FAIL_SPREAD_MS / 2 + 1)) } // 0, 30 and 60 minutes
        fun refused(r: Rules.Reg, start: String) = r is Rules.Reg.Refuse && r.title.startsWith(start)
        fun describe(r: Rules.Reg) = when (r) { is Rules.Reg.Refuse -> r.title; is Rules.Reg.Ask -> "ask own=${r.request.ownScore} alike=${r.request.lookAlike}"; else -> "save" }

        val sir = p("sir", a)
        val asha = p("asha", b)
        // Registration
        reg("ravi", shots(c, 1), listOf(sir, asha)).let { case("R1 new name, new face: saved", it is Rules.Reg.Save) { describe(it) } }
        reg("ravi", shots(a, 2), listOf(sir, asha)).let { case("R2 new name, a registered face: refused", refused(it, "Already registered as sir")) { describe(it) } }
        reg("ravi", shots(at(a, 0.37, 3), 4), listOf(sir, asha)).let {
            case("R3 new name, close to another person (0.30-0.45): to the PM", it is Rules.Reg.Ask && it.request.lookAlike == "sir" && it.request.ownScore == null) { describe(it) }
        }
        val waiting = Request("hari", at(c, 0.95, 5), DoubleArray(0), 0, 0.8)
        reg("ravi", shots(c, 6), listOf(sir), pending = listOf(waiting)).let { case("R4 new name, a face waiting for the PM: refused", refused(it, "Already registered as hari")) { describe(it) } }
        val changed = at(a, 0.8, 7) // sir after a beard
        reg("sir", shots(changed, 8), listOf(sir, asha), failures = failed("sir", changed, 70)).let {
            case("R5 existing name, same person: to the PM", it is Rules.Reg.Ask && (it.request.ownScore ?: 0.0) > 0.6) { describe(it) }
        }
        reg("sir", shots(c, 9), listOf(sir, asha), failures = failed("sir", c, 90)).let { case("R6 existing name, another person: refused", refused(it, "This is not the same person as sir")) { describe(it) } }
        val far = at(a, 0.38, 10)
        reg("sir", shots(far, 11), listOf(sir, asha), failures = failed("sir", far, 110)).let {
            case("R7 existing name, 0.30-0.45: to the PM (checked in person)", it is Rules.Reg.Ask && (it.request.ownScore ?: 0.0) in 0.30..0.45) { describe(it) }
        }
        // Above the floor against sir, and asha's face (0.45 or more): refused by the duplicate check, not the floor.
        val between = mix(a, 0.40, b, 0.62, 12)
        reg("sir", List(5) { at(between, 0.97, 120L + it) }, listOf(sir, asha), failures = failed("sir", between, 125)).let {
            case("R8 existing name, close to it but another person's face: refused", refused(it, "Already registered as asha")) { describe(it) + " own %.3f asha %.3f".format(cosine(between, a), cosine(between, b)) }
        }
        reg("old", shots(c, 13), listOf(p("old"))).let { case("R9 existing name, old registration: refused", refused(it, "This name has an old registration")) { describe(it) } }
        val mixedSir = p("sir", a, c) // ravi's face added to sir before 30 Nov
        reg("sir", shots(c, 14), listOf(mixedSir)).let { case("R10 existing name, mixed record: refused", refused(it, "This name holds two different faces")) { describe(it) } }
        reg(" SIR ", shots(c, 15), listOf(sir)).let { case("R11 same name in other capitals and spaces: the same person (its re-registration is locked)", refused(it, "Re-registration is not open")) { describe(it) } }
        case("R12 names: empty, too long, other alphabets refused; 12 letters fine",
            Rules.nameProblem("  ") != null && Rules.nameProblem("Ramakrishnan A") != null && Rules.nameProblem("Ashа") != null &&
                Rules.nameProblem("Ramakrishna1") == null && Rules.key("  Asha   T ") == "asha t") {
            listOf("  ", "Ramakrishnan A", "Ashа", "Ramakrishna1").joinToString { "'$it': ${Rules.nameProblem(it)}" } + ", key '${Rules.key("  Asha   T ")}'"
        }
        reg("sir", shots(at(a, 0.8, 16), 17), removed = listOf(sir)).let {
            case("R13 after delete, same name, same person: to the PM", it is Rules.Reg.Ask && (it.request.ownScore ?: 0.0) > 0.6) { describe(it) }
        }
        reg("sir", shots(c, 18), removed = listOf(sir)).let { case("R14 after delete, same name, another person: refused", refused(it, "This is not the same person as sir")) { describe(it) } }
        reg("A", shots(a, 19), removed = listOf(sir)).let { case("R15 after delete, another name, the deleted face: refused", refused(it, "Already registered as sir")) { describe(it) } }
        reg("ravi", listOf(at(c, 0.9, 20), at(c, 0.9, 21), at(d, 0.9, 22)), listOf(sir)).let { case("R16 the face changed between photos: refused", refused(it, "The face changed")) { describe(it) } }
        val broken = at(c, 0.9, 23).also { it[7] = Float.NaN }
        reg("ravi", listOf(broken), listOf(sir)).let { case("R17 a broken face reading: refused", refused(it, "The face reading failed")) { describe(it) } }
        reg("ravi", listOf(FloatArray(128) { 0.1f }), listOf(sir)).let { case("R17b a reading of the wrong size: refused", refused(it, "The face reading failed")) { describe(it) } }
        reg("ravi", emptyList(), listOf(sir)).let { case("R18 no face: refused", it is Rules.Reg.Refuse) { describe(it) } }
        val edge = at(a, REREG_FLOOR + 1e-4, 24)
        reg("sir", listOf(edge), listOf(sir), failures = List(FAILS_NEEDED) { Failure("sir", edge, it * FAIL_SPREAD_MS) }).let { case("R19 exactly at the floor: to the PM", it is Rules.Reg.Ask) { describe(it) } }
        reg("ravi", listOf(at(a, MATCH_AURA + 1e-4, 25)), listOf(sir)).let { case("R19b exactly at the match line, another person: refused", it is Rules.Reg.Refuse) { describe(it) } }

        // Review F1: a mixed record deleted, the name registered again: only the name is kept, and it goes to the PM.
        val nameOnly = p("sir")
        reg("sir", shots(c, 40), removed = listOf(nameOnly)).let {
            case("R20 after deleting a mixed or old record, the same name: to the PM", it is Rules.Reg.Ask && it.request.ownScore == null) { describe(it) }
        }
        reg("ravi", shots(c, 41), listOf(sir), removed = listOf(nameOnly)).let { case("R20b a name-only mark blocks no one else", it is Rules.Reg.Save) { describe(it) } }
        // Review F3: a look-alike request waiting; the retry scores lower and must still go to the PM.
        val first = Request("ravi", at(a, 0.37, 42), DoubleArray(0), 0, null, "sir", 0.37)
        reg("ravi", shots(c, 43), listOf(sir), pending = listOf(first)).let {
            case("R21 a retry while the name waits for the PM: to the PM again", it is Rules.Reg.Ask && it.request.lookAlike == "sir") { describe(it) }
        }
        // Review F10: one name stored twice by an older version.
        reg("Asha", shots(c, 44), listOf(p("asha", b), p("Asha", c))).let { case("R22 two records of one name, two faces: refused as mixed", refused(it, "This name holds two different faces")) { describe(it) } }
        Rules.attendance(at(b, 0.8, 45), true, listOf(p("asha", b), p("Asha", at(b, 0.95, 46)), sir), crowd).let {
            case("R22b two records of one name, one face: recognised, not \"not sure\"", it.recognised) { it.title }
        }

        // Re-registration opens only after failed checks (MD, 30 Nov)
        reg("sir", shots(changed, 50), listOf(sir), failures = failed("sir", changed, 51).take(FAILS_NEEDED - 1)).let {
            case("F1 a working face: re-registration locked (2 of 3 failed checks)", refused(it, "Re-registration is not open")) { describe(it) }
        }
        reg("sir", shots(changed, 52), listOf(sir), failures = failed("sir", changed, 53), at = DAY * (FAIL_DAYS + 1)).let {
            case("F2 failed checks older than 7 days do not count", refused(it, "Re-registration is not open")) { describe(it) }
        }
        val other = mix(a, 0.5, c, 0.5, 54) // close enough to sir (above the floor), not the face that failed
        reg("sir", List(5) { at(other, 0.97, 55L + it) }, listOf(sir), failures = failed("sir", changed, 60)).let {
            case("F3 three failed checks, but another face registers: refused", refused(it, "This is not the face that failed")) { describe(it) + " own %.3f fail %.3f".format(cosine(other, a), cosine(other, changed)) }
        }
        reg("sir", shots(changed, 61), listOf(sir, asha), failures = failed("asha", changed, 62)).let {
            case("F4 another person's failed checks do not open this name", refused(it, "Re-registration is not open")) { describe(it) }
        }
        val reregistration = Request("sir", at(changed, 0.97, 63), DoubleArray(0), DAY, 0.78, null, null, 0.9, FAILS_NEEDED)
        case("F5 approval while the checks still fail", Rules.approvalProblem(reregistration, listOf(sir), emptyList(), listOf(reregistration), failed("sir", changed, 64), DAY) == null) {
            Rules.approvalProblem(reregistration, listOf(sir), emptyList(), listOf(reregistration), failed("sir", changed, 64), DAY) ?: ""
        }
        val mixedFails = failed("sir", changed, 65).take(2) + Failure("sir", at(a, 0.35, 66), 2 * FAIL_SPREAD_MS)
        case("F7 approval when one failed check is another face: cannot be approved",
            Rules.approvalProblem(reregistration, listOf(sir), emptyList(), listOf(reregistration), mixedFails, DAY)?.startsWith("Not the face that failed") == true) {
            Rules.approvalProblem(reregistration, listOf(sir), emptyList(), listOf(reregistration), mixedFails, DAY) ?: "approvable"
        }
        val week = FAIL_DAYS * DAY
        case("F8 the seven-day edge: exactly seven days counts, one moment more does not",
            Rules.recentFailures("sir", listOf(Failure("sir", changed, 0)), week).size == 1 &&
                Rules.recentFailures("sir", listOf(Failure("sir", changed, 0)), week + 1).isEmpty())
        case("F9 a failure dated in the future and a broken one never count",
            Rules.recentFailures("sir", listOf(Failure("sir", changed, DAY + 5), Failure("sir", broken, 5)), DAY).isEmpty())
        case("F10 failures saved as \"SIR \" count for \"sir\"", Rules.recentFailures("sir", List(3) { Failure("SIR ", changed, it.toLong()) }, DAY).size == 3)
        case("F11 \"This was sir\" refused for a face below the floor; taken for sir's changed face",
            Rules.failureProblem("sir", c, listOf(sir)) != null && Rules.failureProblem("sir", changed, listOf(sir)) == null &&
                Rules.failureProblem("nobody", changed, listOf(sir)) != null)
        val wrong = Person("sir", listOf(d), DoubleArray(0), 0, WRONG_FACE, DAY) // a wrong face had been registered as sir
        reg("sir", shots(a, 67), removed = listOf(wrong)).let {
            case("F12 after \"Wrong face found\", the real person registers the name: to the PM", it is Rules.Reg.Ask) { describe(it) }
        }
        reg("dev", shots(d, 68), removed = listOf(wrong)).let { case("F12b the wrong face stays blocked under other names", refused(it, "Already registered as sir")) { describe(it) } }
        val afterApproval = Rules.marksAfter(listOf(wrong), "sir") // the real sir was approved: the wrong mark stays
        reg("dev", shots(d, 90), listOf(sir), removed = afterApproval).let { case("F12c after sir is approved again, the wrong face is still blocked", refused(it, "Already registered as sir")) { describe(it) } }
        reg("sir", shots(d, 91), removed = listOf(wrong)).let { case("F12d the wrong face under the same name again: refused", refused(it, "This is the face that was found wrong")) { describe(it) } }
        val back = Request("sir", at(d, 0.97, 92), DoubleArray(0), 0, null)
        case("F12e approval refuses the wrong face again", Rules.approvalProblem(back, emptyList(), listOf(wrong), listOf(back))?.startsWith("This is the face that was found wrong") == true)
        case("F12f a normal mark is forgotten after approval, a wrong one is kept",
            Rules.marksAfter(listOf(wrong, p("sir", a)), "sir").size == 1 && Rules.marksAfter(listOf(p("asha", b)), "sir").size == 1)
        Rules.attendance(c, true, listOf(sir, asha), crowd).let { case("F13 a live check not recognised counts as a failure", Rules.countsAsFailure(it, true, false, c)) { it.title } }
        Rules.attendance(at(a, 0.8, 69), true, listOf(sir, p("twin", at(a, 0.97, 70))), crowd).let { case("F13b \"not sure\" counts", Rules.countsAsFailure(it, true, false, at(a, 0.8, 69))) { it.title } }
        Rules.attendance(at(a, 0.8, 71), true, listOf(sir, asha), crowd).let { case("F14 a recognised check never counts", !Rules.countsAsFailure(it, true, false, at(a, 0.8, 71))) { it.title } }
        Rules.attendance(c, false, listOf(sir, asha), crowd).let { case("F14b not live never counts", !Rules.countsAsFailure(it, false, false, c)) { it.title } }
        Rules.attendance(c, true, listOf(sir, asha), crowd).let { case("F14d a failed session (a face changed, a second face) never counts", !Rules.countsAsFailure(it, true, true, c)) { it.title } }
        Rules.attendance(c, true, listOf(sir, asha), emptyArray()).let { case("F14c without strangers never counts", !Rules.countsAsFailure(it, true, false, c)) { it.title } }
        val quick = List(FAILS_NEEDED) { Failure("sir", at(changed, 0.95, 80L + it), 60_000L * it) } // three in two minutes
        reg("sir", shots(changed, 83), listOf(sir), failures = quick, at = 3 * 60_000L).let {
            case("F15 three tries within minutes are one attempt: not open",
                refused(it, "Re-registration is not open") && Rules.attempts(quick).size == 1) { describe(it) }
        }
        val soon = List(FAILS_NEEDED) { Failure("sir", at(changed, 0.95, 86L + it), it * 20 * 60_000L) } // attempts at 0, 20, 40 min
        reg("sir", shots(changed, 89), listOf(sir), failures = soon, at = 41 * 60_000L).let {
            case("F15b three attempts within 40 minutes: not open, try again in about 19 minutes",
                refused(it, "Re-registration is not open") && (it as Rules.Reg.Refuse).lines.any { l -> l.contains("again in about 19 minutes") }) { describe(it) + " " + (it as? Rules.Reg.Refuse)?.lines }
        }
        val later = soon + Failure("sir", at(changed, 0.95, 84), FAIL_SPREAD_MS)
        reg("sir", shots(changed, 85), listOf(sir), failures = later, at = FAIL_SPREAD_MS + 60_000L).let {
            case("F16 an attempt failed again an hour after the first: open, to the PM", it is Rules.Reg.Ask) { describe(it) }
        }
        case("F19 the greyed button's words follow the attempts",
            Rules.reregisterHint("sir", emptyList(), DAY) == null &&
                Rules.reregisterHint("sir", quick, 3 * 60_000L)?.contains("now 1 of 3") == true &&
                Rules.reregisterHint("sir", soon, 41 * 60_000L)?.contains("in about 19 minutes") == true &&
                Rules.reregisterHint("sir", later, FAIL_SPREAD_MS + 60_000L)?.startsWith("Re-register: open") == true) {
            listOf(Rules.reregisterHint("sir", quick, 3 * 60_000L), Rules.reregisterHint("sir", soon, 41 * 60_000L), Rules.reregisterHint("sir", later, FAIL_SPREAD_MS + 60_000L)).toString()
        }
        case("F17 approval re-checks the hour",
            Rules.approvalProblem(reregistration, listOf(sir), emptyList(), listOf(reregistration), soon, 41 * 60_000L)?.contains("less than an hour") == true)
        case("F18 the wait is counted from the first failed check; never \"0 minutes\"",
            Rules.minutesToWait(quick, 3 * 60_000L) == 57L && Rules.minutesToWait(later, FAIL_SPREAD_MS) == 0L &&
                Rules.whenToTry(quick, 2 * FAIL_SPREAD_MS) == "now" && Rules.whenToTry(quick, 3 * 60_000L) == "in about 57 minutes")
        case("F6 recognised again since the request (failed checks cleared): cannot be approved",
            Rules.approvalProblem(reregistration, listOf(sir), emptyList(), listOf(reregistration), emptyList(), DAY)?.contains("works again") == true)

        // Live (Session.decide uses Rules.live)
        case("L1 registration: depth and every reading 0.30 or more", Rules.live(true, false, 0.03, listOf(0.9, 0.5, 0.31), null, false))
        case("L2 registration: one reading under 0.30 is not live", !Rules.live(true, false, 0.03, listOf(0.9, 0.95, 0.25), null, false))
        case("L3 registration: flat or unmeasured is not live", !Rules.live(true, false, 0.01, listOf(0.9), null, false) && !Rules.live(true, false, null, listOf(0.9), null, false))
        case("L4 attendance: every reading live", Rules.live(false, false, null, listOf(0.9, 0.85, 0.95, 0.9), null, false))
        case("L5 attendance: a high average with one photo-like reading is not enough", !Rules.live(false, false, null, listOf(0.99, 0.99, 0.99, 0.2), null, false))
        case("L6 a small turn that could not be measured: live only with the blink", !Rules.live(false, false, null, listOf(0.6), Step.LITTLE_LEFT, false) && Rules.live(false, false, null, listOf(0.6), Step.LITTLE_LEFT, true))
        case("L7 a failed step or a changed face is never live", !Rules.live(false, true, null, listOf(0.9, 0.9, 0.9, 0.9), null, false) && !Rules.live(true, true, 0.05, listOf(0.9), null, false))
        case("L8 a broken depth number is not live", !Rules.live(true, false, Double.NaN, listOf(0.9), null, false))

        // Approval
        val ok = Request("sir", at(a, 0.8, 26), DoubleArray(0), DAY, 0.8)
        val sirFails = failed("sir", at(a, 0.8, 26), 260)
        case("A1 a good request can be approved", Rules.approvalProblem(ok, listOf(sir), emptyList(), listOf(ok), sirFails, DAY) == null) { Rules.approvalProblem(ok, listOf(sir), emptyList(), listOf(ok), sirFails, DAY) ?: "" }
        val old = Request("A", at(c, 0.95, 27), DoubleArray(0), 0, -0.009) // made by version 5.10, before the floor
        case("A2 an old request below the floor cannot be approved", Rules.approvalProblem(old, listOf(p("A", a)), emptyList(), listOf(old))?.startsWith("NOT the same person") == true)
        case("A3 the person is gone: cannot be approved", Rules.approvalProblem(ok, emptyList(), emptyList(), listOf(ok)) != null)
        val taken = Request("sir", between, DoubleArray(0), 0, 0.4)
        Rules.approvalProblem(taken, listOf(sir, asha), emptyList(), listOf(taken)).let {
            case("A4 the face is now another person's: cannot be approved", it?.startsWith("This face is asha's") == true) { it ?: "approvable" }
        }
        case("A5 a mixed record: cannot be approved", Rules.approvalProblem(ok, listOf(mixedSir), emptyList(), listOf(ok)) != null)
        val alike = Request("ravi", at(a, 0.37, 29), DoubleArray(0), 0, null, "sir", 0.37)
        case("A6 a look-alike's name registered meanwhile: cannot be approved", Rules.approvalProblem(alike, listOf(sir, p("ravi", c)), emptyList(), listOf(alike)) != null)
        case("A6b a look-alike request alone can be approved by the PM", Rules.approvalProblem(alike, listOf(sir), emptyList(), listOf(alike)) == null)
        val brokenRequest = Request("sir", broken, DoubleArray(0), 0, 0.8)
        case("A7 a broken face reading: cannot be approved", Rules.approvalProblem(brokenRequest, listOf(sir), emptyList(), listOf(brokenRequest)) != null)
        case("A8 a deleted person's request (mark kept): can be approved", Rules.approvalProblem(ok, emptyList(), listOf(sir), listOf(ok)) == null)

        // Attendance
        val people = listOf(sir, asha)
        Rules.attendance(at(a, 0.8, 30), true, people, crowd).let { case("C1 a registered person: recognised", it.title == "Recognised: sir") { it.title } }
        Rules.attendance(c, true, people, crowd).let { case("C2 someone not registered: not recognised", !it.recognised) { it.title } }
        val twin = p("twin", at(a, 0.97, 31))
        Rules.attendance(at(a, 0.8, 32), true, listOf(sir, twin), crowd).let { case("C3 two look-alikes: not sure", it.title.startsWith("Not sure")) { it.title } }
        Rules.attendance(at(c, 0.8, 33), true, listOf(mixedSir, asha), crowd).let { case("C4 a mixed record is never recognised", !it.recognised) { it.title } }
        Rules.attendance(at(a, 0.8, 34), false, people, crowd).let { case("C5 not live: not recorded", it.title == "Not a live face") { it.title } }
        Rules.attendance(at(a, 0.8, 35), true, people, emptyArray()).let { case("C6 no strangers loaded: not recorded", !it.recognised) { it.title } }
        Rules.attendance(at(crowd[0], 0.9, 36), true, listOf(p("x", at(crowd[0], 0.5, 37))), crowd).let { case("C7 closer to a stranger: not recognised", !it.recognised) { it.title } }
        Rules.attendance(broken, true, people, crowd).let { case("C8 a broken face reading: not recognised", !it.recognised && it.title.startsWith("The face reading failed")) { it.title } }
        Rules.attendance(null, true, people, crowd).let { case("C9 no face: not recognised", !it.recognised && it.title.startsWith("No face")) { it.title } }
        Rules.attendance(at(a, MATCH_AURA - 1e-3, 38), true, people, crowd).let { case("C10 just under the match line: not recognised", !it.recognised) { it.title } }
        return out
    }

    /** "Rules self-test ok n/n", or the first failures. */
    fun summary(cases: List<Case>): String {
        val bad = cases.filter { !it.ok }
        return if (bad.isEmpty()) "Rules self-test ok ${cases.size}/${cases.size}"
        else "Rules self-test FAILED ${bad.size}/${cases.size}: " + bad.take(3).joinToString("; ") { "${it.name} (${it.detail})" }
    }
}
