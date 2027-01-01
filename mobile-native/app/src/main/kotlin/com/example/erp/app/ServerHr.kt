package com.example.erp.app

import android.app.Activity
import android.content.Context
import android.content.ContextWrapper
import android.view.WindowManager
import androidx.activity.compose.BackHandler
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ColumnScope
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalView
import androidx.compose.ui.unit.dp
import com.example.erp.core.AppSettings
import com.example.erp.core.Attendance
import com.example.erp.core.DayWords
import com.example.erp.core.EntryState
import com.example.erp.core.Format
import com.example.erp.core.Holiday
import com.example.erp.core.HrFacts
import com.example.erp.core.HrRead
import com.example.erp.core.Inbox
import com.example.erp.core.LeaveForm
import com.example.erp.core.LeavePage
import com.example.erp.core.FenceTimes
import com.example.erp.core.LeaveSend
import com.example.erp.core.LeaveRequest
import com.example.erp.core.LeaveType
import com.example.erp.core.MyHr
import com.example.erp.core.NO_ANSWER
import com.example.erp.core.Outbox
import com.example.erp.core.Outcome
import com.example.erp.core.OwnEntry
import com.example.erp.core.Part
import com.example.erp.core.PayRecord
import com.example.erp.core.Recovery
import com.example.erp.core.Pending
import com.example.erp.core.RefusalCodes
import com.example.erp.core.Reply
import com.example.erp.core.Saver
import com.example.erp.core.Slip
import com.example.erp.core.Tone
import com.example.erp.core.Tracer
import com.example.erp.core.Transport
import com.example.erp.core.Why
import java.time.LocalDate
import java.time.YearMonth
import java.time.ZoneId
import java.time.format.DateTimeFormatter
import java.util.UUID
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import org.json.JSONArray
import org.json.JSONObject

/**
 * What became of asking for leave or cancelling a request: [done] on the server's word or kept on the phone to send
 * by itself ([kept]); [sentence] to read.
 */
data class LeaveAnswer(val done: Boolean, val sentence: String, val kept: Boolean = false, val lost: Boolean = false)

/**
 * Whose unsent work a call began with, read before the call: the person, how often the outbox was erased and the app
 * key's ID, which is known while locked too. After the answer [ifStill] acts only while all three are the same, under the
 * outbox's own lock, which every keep and the end of every wipe take: the look and the act are one step. A
 * lock and unlock in between changes none of them. The same person signed in again after an erase counts as a change:
 * they were told that the work is gone.
 */
internal class WorkOwner(private val box: OutboxStore?) {
    // The erases are read first.
    private val erasures = box?.erasures
    private val key = box?.lockKey
    val user = box?.user()

    private fun still(box: OutboxStore) = box.erasures == erasures && box.user() == user && box.lockKey == key

    /** [act] for the same person's work; otherwise the call ends as cancelled, so its page is told nothing either. */
    fun <T> ifStill(act: () -> T): T {
        if (box == null) return act()
        return synchronized(box) {
            if (!still(box)) throw CancellationException("the work this call began with is gone")
            act()
        }
    }
}

/** What HR's first page shows, part by part. [me] null with [boot] shown: the account has no employee record. */
class HrHome(
    val boot: Part<String?>,
    val balances: Part<List<LeaveType>>,
    val requests: Part<List<LeaveRequest>>,
    val checkIns: Part<List<OwnEntry>>,
    val holidays: Part<List<Holiday>>,
    /** R5 (LeaveSend LS6): the `start` of the older requests, or null when there are none. */
    val older: Int? = null,
    /** LS7: the server has the leave calls (P237): asking, cancelling, `my_leave` and `my_attendance` by `month`. */
    val leaveServer: Boolean = false,
    /** P288 (FenceTimes F1, F9): the server has the missed check-in claim and the person checks themselves in. */
    val fenceServer: Boolean = false,
) {
    val me: String? get() = (boot as? Part.Shown)?.value
    val parts: List<Part<*>> get() = listOf(balances, requests, checkIns, holidays)
}

/**
 * My HR against the real server (rules and path tables in core `HrRead` and `LeaveSend`): every reading call is a
 * GET as the signed-in person through [reader]. The first page's reads are kept for reading offline (b34, core
 * OfflineCopies); payslips and pay never are. Asking for leave and cancelling one's own request (R1; the owner's
 * P237) go through [writer] and the one Saver, each with its request ID; one without an answer is kept in [outbox] as a
 * late save and sent by itself (core Outbox C51, C52). Every function blocks: call it off the main thread.
 */
class ServerHr(
    private val reader: Transport,
    writer: Transport = reader,
    tracer: Tracer = Tracer(),
    private val outbox: OutboxStore? = null,
    /** `late_save_max_days` (B68). */
    private val lateDays: () -> Int = { AppSettings.DEFAULTS.lateSaveMaxDays },
    private val clock: () -> Long = System::currentTimeMillis,
    /** The leave request being sent, sealed in the safe (wiped with it): an app stopped mid-send keeps its request ID. As [Safe.read]: "" does not open. */
    private val loadDraft: () -> String? = { null },
    private val saveDraft: (String?) -> Boolean = { true },
) {
    /** Tracking IDs whose call Frappe could not find ("Failed to get method": a server without that call). */
    private val missing = HashSet<String>()

    private val codes = RefusalCodes(Transport { method, args, id ->
        writer.call(method, args, id).also { reply ->
            if (reply is Reply.Answer && reply.status == 417 && reply.fields["code"] == null && LeaveSend.noMethod(reply.message)) synchronized(missing) { missing += id }
        }
    })
    private val saver = Saver(tracer, codes)

    private fun <T> read(method: String, args: Map<String, String?> = emptyMap(), parse: (Map<String, String?>) -> T?): Part<T> {
        val reply = reader.call(method, args, UUID.randomUUID().toString())
        HrRead.why(reply)?.let { return Part.Missing(it) }
        return parse((reply as Reply.Answer).fields)?.let { Part.Shown(it) } ?: Part.Missing(Why.UNREADABLE)
    }

    /** The first page: who the person is (`bootstrap`), then their balances, requests, check-ins and holidays. */
    fun home(): HrHome {
        val reply = reader.call(ServerAttendance.BOOTSTRAP, emptyMap(), UUID.randomUUID().toString())
        // The employee ID is text, or null on purpose for an account without an employee record; no field at all: damaged.
        val boot: Part<String?> = HrRead.why(reply)?.let { Part.Missing(it) }
            ?: (reply as Reply.Answer).fields.let { f -> if ("employee" in f) Part.Shown(f["employee"]?.trim()?.takeIf { it.isNotEmpty() }) else Part.Missing(Why.UNREADABLE) }
        val me = (boot as? Part.Shown)?.value
        // Without an employee ID nothing of the person's own is asked for (the page says why and shows no part).
        fun <T> mine(read: (String) -> Part<T>): Part<T> = if (me != null) read(me) else boot as? Part.Missing ?: Part.Missing(Why.NOT_ALLOWED)
        val served = LeaveSend.served((reply as? Reply.Answer)?.fields?.get("contract"))
        val leave = mine { id -> leave(id, 0, served) }
        return HrHome(
            boot,
            mine { read(HrRead.BALANCES) { fields -> HrRead.balances(fields.mapValues { (_, v) -> ServerAttendance.nested(v) }) } },
            when (leave) { is Part.Shown -> Part.Shown(leave.value.requests); is Part.Missing -> leave },
            mine { read(ServerAttendance.MY_ATTENDANCE) { fields -> Attendance.ownDays(ServerAttendance.nested(fields["value"])) } },
            mine { id -> read(HrRead.HOLIDAYS, mapOf("employee" to id)) { HrRead.holidays(ServerAttendance.nested(it["value"])) } },
            older = (leave as? Part.Shown)?.value?.let(LeaveSend::next),
            leaveServer = served,
            fenceServer = (reply as? Reply.Answer)?.fields?.let { f ->
                FenceTimes.server(f["contract"]) && (f["fence_times"] == "true" || f["fence_times"] == "1") && !ServerAttendance.nested(f["check_in_sites"]).let { it as? List<*> }.isNullOrEmpty()
            } == true,
        )
    }

    /** P288 (F11): a missed check-in with that day's site times; online only, never kept to send later. Blocks. */
    fun fenceClaim(day: LocalDate, reason: String, requestId: String): com.example.erp.app.fence.ClaimAnswer {
        val result = saver.save(requestId, "Missed check-in", FenceTimes.CLAIM, FenceTimes.claimArgs(day, reason, requestId))
        val code = codes.take(requestId)
        synchronized(missing) { missing.remove(requestId) }
        return when {
            result.outcome == Outcome.SAVED || result.outcome == Outcome.STORED_DIFFERENTLY ->
                com.example.erp.app.fence.ClaimAnswer(true, FenceTimes.seenLines(FenceTimes.seen(ServerAttendance.nested(result.fields["events"])).orEmpty()), true)
            // Refused with the server's code: a new request after it. No code: no answer (the same request again).
            code != null -> com.example.erp.app.fence.ClaimAnswer(false, listOf(FenceTimes.refusal(code) ?: result.sentence), true)
            else -> com.example.erp.app.fence.ClaimAnswer(false, listOf(result.sentence), false)
        }
    }

    /**
     * R5 (LS1, LS6, LS7): one page of [me]'s leave requests from [start] (`my_leave`). A server without the leave calls
     * ([served] false, by its contract): Frappe HR's own list, the newest page only.
     */
    fun leave(me: String, start: Int, served: Boolean): Part<LeavePage> {
        if (served) return read(LeaveSend.MINE, mapOf("start" to start.toString(), "limit" to LeaveSend.PAGE.toString())) { fields ->
            LeaveSend.page(fields + ("requests" to ServerAttendance.nested(fields["requests"])), me)
        }
        return read(HrRead.REQUESTS, mapOf("employee" to me, "limit" to HrRead.REQUESTS_SHOWN.toString())) { HrRead.requests(ServerAttendance.nested(it["value"]), me)?.let { rows -> LeavePage(rows, 0, false) } }
    }

    /** R3: one month of the person's own check-ins (`my_attendance` with `month`). */
    fun month(month: YearMonth): Part<List<OwnEntry>> =
        read(ServerAttendance.MY_ATTENDANCE, mapOf("month" to month.toString())) { fields -> Attendance.ownDays(ServerAttendance.nested(fields["value"])) }

    /** P1: the person's own submitted payslips, newest first (P144: only [me]'s rows are taken). */
    fun slips(me: String): Part<List<Slip>> = read(
        HrRead.LIST,
        mapOf(
            "doctype" to "Salary Slip",
            "fields" to JSONArray(HrRead.SLIP_FIELDS).toString(),
            "filters" to JSONObject().put("employee", me).put("docstatus", 1).toString(),
            "order_by" to "start_date desc",
            "limit_page_length" to HrRead.SLIPS_SHOWN.toString(),
        ),
    ) { HrRead.slips(ServerAttendance.nested(it["value"]), me) }

    /** P2: the person's own salary package and bank details (`my_pay_details`). */
    fun pay(): Part<List<PayRecord>> = read(HrRead.PAY) { HrRead.pay(ServerAttendance.nested(it["employees"])) }

    /**
     * R1 (LS2): ask for leave under [requestId] (the same for every try of this request). [again]: an earlier try got no
     * answer, so it may have arrived: "nothing was sent" is never said then ([UNSENT]), and the request keeps its ID.
     */
    fun ask(form: LeaveForm, requestId: String, me: String, again: Boolean = false): LeaveAnswer {
        val owner = WorkOwner(outbox)
        val key = "leave|new|$requestId"
        if (outbox?.idOf(key) != null) {
            if (!draftUnreadable()) saveDraft(null)
            return LeaveAnswer(true, Outbox.KEPT, kept = true)
        }
        // Sealed before it leaves the phone, with when it was made: an app stopped before the answer moves it into the
        // outbox at the next start ([adoptUnsent]) under the same request ID. Not sealed: nothing is sent.
        // While this send is on its way, [adoptUnsent] (its own thread) leaves its sealed copy alone.
        if (!InFlight.ids.add(requestId)) return LeaveAnswer(false, SENDING, lost = true)
        try {
            // P370 (the owner's C3 of 23 Dec 2026): never sealed over one that cannot be read; the page asks first.
            if (draftUnreadable()) return LeaveAnswer(false, DRAFT_UNREADABLE)
            val made = clock()
            // The clock offset only when the phone's clock is trusted now; null: never adopted later (Try again here).
            val offset = outbox?.takeIf { !it.unreadable }?.checked(CLOCK_RESTARTED, CLOCK_CHANGED, CLOCK_RESTARTED)?.offsetS
            if (!saveDraft(draftText(me, owner.user, form, requestId, made, offset))) return if (again) LeaveAnswer(false, UNSENT, lost = true) else LeaveAnswer(false, NOT_SEALED)
            val what = leaveWhat(form)
            return write(requestId, "Leave request", LeaveSend.APPLY, LeaveSend.applyArgs(form, requestId), SENT, key, Outbox.leaveDoc("new|$requestId"), what, made, owner, again) { late ->
                LeaveSend.applyArgs(form, requestId, late)
            }.also { owner.ifStill { if (!it.lost) saveDraft(null) } }
        } finally {
            InFlight.ids.remove(requestId)
        }
    }

    /**
     * The leave request IDs being sent now, for the whole app: [adoptUnsent] never takes one of them. The object is also
     * the one lock of [adoptUnsent], [discardUnsent] and the erase after a switched-off account ([Account]), so a check
     * and its act are never split by the other.
     */
    internal object InFlight {
        val ids: MutableSet<String> = java.util.concurrent.ConcurrentHashMap.newKeySet()
    }

    /** Whether the outbox already holds the leave request of [requestId] (it sends by itself; nothing to discard). */
    fun keptAlready(requestId: String): Boolean = outbox?.idOf("leave|new|$requestId") != null

    /** A sealed leave request as stored: its form, request ID, people, when it was made and the clock offset then. */
    private class Sealed(val form: LeaveForm, val id: String, val employee: String, val account: String?, val made: Long, val offset: Long?)

    private fun sealed(text: String? = loadDraft()): Sealed? {
        val json = text?.let { runCatching { JSONObject(it) }.getOrNull() } ?: return null
        // A copy from before b110's recheck (no employee or time; test phones only) cannot be sent either ([draftUnreadable]).
        if (json.optString("employee").isEmpty() || !json.has("made")) return null
        val form = draftForm(json) ?: return null
        return Sealed(form, json.getString("request_id"), json.optString("employee"), json.optString("account").takeIf { it.isNotEmpty() }, json.optLong("made"), json.opt("offset_s").let { (it as? Number)?.toLong() })
    }

    /** P370: a leave request is sealed here that this app cannot read, so it can be neither sent nor replaced until the person removes it. False while locked. */
    fun draftUnreadable(): Boolean = loadDraft()?.let { sealed(it) == null } == true

    /** P370: the person removed the leave request that cannot be read; one that can be read stays. */
    fun dropUnreadableDraft() = synchronized(InFlight) { if (draftUnreadable()) saveDraft(null) }

    /**
     * MD 9 Dec (automatic, no human retry): a leave request sealed before an app stop goes into the outbox as an
     * already-tried late save (`request_status` first) under its request ID and the time it was made, and the sealed
     * copy goes. Left sealed (Try again or Discard on HR's page) only while the outbox cannot take it: unreadable, no
     * sign-in, or no trusted clock offset. True when it was moved (or was in the outbox already).
     */
    fun adoptUnsent(): Boolean = synchronized(InFlight) { adoptLocked() }

    private fun adoptLocked(): Boolean {
        val box = outbox ?: return false
        if (box.unreadable) return false
        val kept = sealed() ?: return false
        val me = box.user() ?: return false
        if (kept.account != me || kept.id in InFlight.ids) return false
        val key = "leave|new|${kept.id}"
        if (box.idOf(key) == null) {
            // Only with the offset sealed on a trusted clock: today's offset would stamp `made` wrongly.
            val offset = kept.offset ?: return false
            val item = Pending(
                kept.id, LeaveSend.APPLY, LeaveSend.applyArgs(kept.form, kept.id, Outbox.lateFields(kept.made, ZoneId.systemDefault(), offset)), leaveWhat(kept.form),
                Outbox.leaveDoc("new|${kept.id}"), key, me, kept.made, lateDays() * Outbox.ONE_DAY_MS, tried = true, offsetS = offset,
            )
            if (!box.keep(item)) return false
        }
        saveDraft(null)
        return true
    }

    /** The leave request of [me] sent without an answer that the outbox could not take: its form and request ID. */
    fun unsent(me: String): Pair<LeaveForm, String>? = sealed()?.takeIf { it.employee == me }?.let { it.form to it.id }

    /**
     * Discard on HR's page: the unanswered request is forgotten on this phone (it may still have arrived), unless the
     * outbox took it meanwhile (its own thread): then false, nothing is forgotten, and it sends by itself.
     */
    fun discardUnsent(requestId: String): Boolean = synchronized(InFlight) {
        // Under the one lock with [adoptUnsent] (MainActivity's background work): never discarded while it is moved.
        if (keptAlready(requestId)) return false
        saveDraft(null)
        true
    }

    private fun draftText(me: String, account: String?, form: LeaveForm, id: String, made: Long, offset: Long?) = JSONObject()
        .put("employee", me).put("account", account).put("request_id", id).put("made", made).put("offset_s", offset)
        .put("leave_type", form.type).put("from_date", form.from?.toString()).put("to_date", form.to?.toString())
        .put("half_day", form.halfDay).put("half_day_date", form.halfDayDate?.toString()).put("description", form.reason).put("work_from_home", form.workFromHome)
        .toString()

    /** R1 (LS3, LS5): cancel [request], the person's own Open draft, under [requestId]. */
    fun cancel(request: LeaveRequest, requestId: String): LeaveAnswer {
        val owner = WorkOwner(outbox)
        val key = "leave|cancel|${request.id}"
        if (outbox?.idOf(key) != null) return LeaveAnswer(true, Outbox.KEPT, kept = true)
        val what = "Cancel leave request: ${Inbox.short(request.type)}, ${MyHr.span(request.from, request.to)}"
        return write(requestId, "Cancel leave request", LeaveSend.CANCEL, LeaveSend.cancelArgs(request, requestId), CANCELLED, key, Outbox.leaveDoc(request.id), what, clock(), owner) { late ->
            LeaveSend.cancelArgs(request, requestId, late)
        }.also { owner.ifStill {} }
    }

    /** One write: the server's answer, or kept on the phone when none came (L1); a refusal in its plain words (LS4). */
    private fun write(id: String, action: String, method: String, args: Map<String, String?>, done: String, key: String, doc: String, what: String, made: Long, owner: WorkOwner, again: Boolean = false, late: (Map<String, String>) -> Map<String, String?>): LeaveAnswer {
        val result = saver.save(id, action, method, args)
        val code = codes.take(id)
        val noMethod = synchronized(missing) { missing.remove(id) }
        val shape = Pending(id, method, emptyMap(), what, doc, key, "", made)
        // Not signed in (the server's 401, the sign-in page's redirect, or the phone's own 401 while locked) is about the
        // sign-in, never a decision on the leave: kept in the outbox as without an answer. Locked now (the copy just sealed
        // cannot be read), or not taken by the outbox: the sealed request stays, and [adoptUnsent] moves it there later.
        if (method == LeaveSend.APPLY && result.outcome == Outcome.NOT_SIGNED_IN) {
            return owner.ifStill { if (loadDraft() == null) null else keep(shape, late, result.paused) } ?: LeaveAnswer(false, UNSENT, lost = true)
        }
        // This try did not leave the phone, but an earlier one may have arrived.
        val notSent = UNSENT.takeIf { again && result.outcome == Outcome.NO_CONNECTION && result.sentence != NO_ANSWER }
        return when {
            result.outcome == Outcome.SAVED || result.outcome == Outcome.STORED_DIFFERENTLY -> LeaveAnswer(true, done)
            // No answer, a busy or paused server (503), or asked to slow down (429): kept and sent again by itself.
            result.outcome == Outcome.NO_CONNECTION || (result.outcome == Outcome.SERVER_FAILED && !result.unsafe) || result.slowDown ->
                owner.ifStill { keep(shape, late, result.paused) } ?: LeaveAnswer(false, notSent ?: result.sentence, lost = true)
            // Still being done on the server under this ID: kept and asked again by itself (as Outbox.settle does).
            code == "in_progress" -> owner.ifStill { keep(shape, late, false) } ?: LeaveAnswer(false, LeaveSend.refusal(code) ?: result.sentence, lost = true)
            // A newer server without the leave calls (Frappe's "Failed to get method"): as if switched off.
            noMethod -> LeaveAnswer(false, LeaveSend.OFF)
            // Refused as not safe: this try did not leave the phone. An earlier one may have arrived: its copy and ID stay.
            result.unsafe -> LeaveAnswer(false, result.sentence, lost = again)
            else -> LeaveAnswer(false, LeaveSend.refusal(code) ?: result.sentence)
        }
    }

    /**
     * L1: no answer (no signal, or lost on the way): kept in the outbox as a late save with when it was made and the
     * last start answer's clock offset, sent by itself after `request_status` (`tried`). Null without an outbox, a
     * server time or a sign-in: the answer as it was (Try again sends the same request ID: done once).
     */
    private fun keep(shape: Pending, late: (Map<String, String>) -> Map<String, String?>, paused: Boolean): LeaveAnswer? {
        val box = outbox ?: return null
        // Not kept, but it may have arrived: the same request ID stays for Try again (lost).
        if (box.unreadable) return LeaveAnswer(false, Outbox.UNREADABLE, lost = true)
        val check = box.checked(CLOCK_RESTARTED, CLOCK_CHANGED, CLOCK_RESTARTED)
        if (check.noTime) return null
        val offset = check.offsetS ?: return LeaveAnswer(false, check.trouble ?: CLOCK_RESTARTED, lost = true)
        val me = box.user() ?: return null
        val made = shape.madeAt
        val item = shape.copy(args = late(Outbox.lateFields(made, ZoneId.systemDefault(), offset)), user = me, madeAt = made, limitMs = lateDays() * Outbox.ONE_DAY_MS, tried = true, offsetS = offset)
        return if (box.keep(item)) LeaveAnswer(true, if (paused) Outbox.PAUSED_KEPT else Outbox.KEPT, kept = true) else null
    }

    companion object {
        /** The safe's name of the leave request being sent (wiped with the safe at sign-out and key erase). */
        const val DRAFT = "hr_leave_draft"

        private fun leaveWhat(form: LeaveForm) = "Leave request: ${Inbox.short(form.type.orEmpty())}, ${MyHr.span(form.from!!, form.to!!)}"

        /** The sealed draft's form; null when it, or its request ID, cannot be read. */
        private fun draftForm(json: JSONObject): LeaveForm? {
            val day = { name: String -> json.optString(name).takeIf { it.isNotEmpty() }?.let { runCatching { LocalDate.parse(it) }.getOrNull() } }
            if (json.optString("request_id").isEmpty()) return null
            return LeaveForm(
                json.optString("leave_type").takeIf { it.isNotEmpty() }, day("from_date") ?: return null, day("to_date") ?: return null,
                json.optBoolean("half_day"), day("half_day_date"), json.optString("description"), json.optBoolean("work_from_home"),
            )
        }

        /**
         * P370: the leave request sealed as a draft ([text], as [Safe.read]) as the sign-out question names it; null: none,
         * or the outbox holds it already ([inOutbox], by its request ID) and names it there.
         */
        internal fun draftWords(text: String?, inOutbox: (String) -> Boolean): String? {
            val json = runCatching { JSONObject(text ?: return null) }.getOrNull()
            val form = json?.let(::draftForm) ?: return "A leave request that cannot be read"
            return leaveWhat(form).takeUnless { inOutbox(json.getString("request_id")) }
        }
        /** P370, as the kept site walk's sentence. */
        const val DRAFT_UNREADABLE = "A leave request saved on this phone cannot be read, so it cannot be sent. To ask for leave, first remove the old one from this phone."
        const val SENT = "Sent. Your leave approver decides it; its state shows under My requests."
        const val CANCELLED = "Cancelled. Your leave approver no longer has it."
        const val SENDING = "This request is being sent now. Wait for its answer."
        const val NOT_SEALED = "This phone could not save the request first, so nothing was sent. Unlock the app and try again; if it stays, free some space on the phone."
        const val CLOCK_CHANGED = "The phone's clock was changed, so this was not kept to send later. Try again when you have signal."
        const val CLOCK_RESTARTED = "The phone was restarted, so this was not kept to send later. Try again when you have signal."
    }
}

private enum class HrPage { HOME, SLIPS, PAY, FORM, REQUEST, CANCEL, RESULT, CLAIM }

private fun toneKind(tone: Tone) = when (tone) {
    Tone.GOOD -> StatusKind.OK
    Tone.CARE -> StatusKind.WARN
    Tone.WRONG -> StatusKind.BAD
    Tone.PLAIN -> StatusKind.NONE
    Tone.WAITING -> StatusKind.WAIT
}

private val CLOCK: DateTimeFormatter = DateTimeFormatter.ofPattern("HH:mm")

/**
 * The only pages that a test build lets be pictured, to find faults on the test phones (MD, 24 Dec 2026). A real build keeps
 * them off as every other page. Pay, faces, sign-up checks, approval documents, team faces and mail are never here.
 */
internal enum class TestPage { DRAW_FENCE, SITE_ZONES, SITE_SETUP, ADMIN_CONSOLE }

/** Whether a page is kept off screenshots: always, but for a [TestPage] in a test build. */
internal fun keptOff(page: TestPage?, testBuild: Boolean): Boolean = page == null || !testBuild

/**
 * S1 (second review, 2 Dec): while real pay is on screen the window is secure in every build: no screenshot, no
 * picture in the recent apps. A window that was secure already (a real build) stays so when the page goes. Only a
 * [TestPage], named by its own screen, is let through, and only in a test build.
 */
@Composable
internal fun KeepOffScreenshots(page: TestPage? = null, testBuild: Boolean = BuildConfig.DEBUG) {
    if (!keptOff(page, testBuild)) return
    val view = LocalView.current
    DisposableEffect(view) {
        val window = view.context.activity()?.window
        val already = window != null && window.attributes.flags and WindowManager.LayoutParams.FLAG_SECURE != 0
        if (window != null && !already) window.addFlags(WindowManager.LayoutParams.FLAG_SECURE)
        onDispose { if (window != null && !already) window.clearFlags(WindowManager.LayoutParams.FLAG_SECURE) }
    }
}

private tailrec fun Context.activity(): Activity? = when (this) {
    is Activity -> this
    is ContextWrapper -> baseContext.activity()
    else -> null
}

/** Every page of the real HR is one scrolling column, so nothing is squeezed at any size. */
@Composable
private fun Page(onBack: () -> Unit, title: String, content: @Composable ColumnScope.() -> Unit) {
    BackHandler(onBack = onBack)
    Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(Look.Gap)) {
        Column(Modifier.widthIn(max = 640.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) {
            TopBar(onBack = onBack)
            Text(title, style = MaterialTheme.typography.headlineMedium, color = Look.Ink)
            content()
        }
    }
}

@Composable
private fun Muted(text: String) = Text(text, style = MaterialTheme.typography.bodyLarge, color = Look.Muted)

/** A part that could not be read says why, in its own place; never as empty. */
@Composable
private fun <T> Shown(part: Part<T>, content: @Composable (T) -> Unit) = when (part) {
    is Part.Shown -> content(part.value)
    is Part.Missing -> Status(if (part.why == Why.NO_CONNECTION) StatusKind.NONE else StatusKind.BAD, part.why.sentence, report = true)
}

/**
 * HR under More in a real build: my leave balances and requests, asking for leave and cancelling my own request that
 * still waits (R1, P145, when the admin's `leave_apply` is on; online only), my attendance by month, holidays, my
 * payslips and my pay and bank details. Payslips and pay are read only when their page opens, hidden until "Show",
 * and forgotten when the page is left (the owner's decisions 13 and 26, P144). Asking and cancelling go with the
 * fingerprint where the setting asks for it (B33); nothing shows as sent or cancelled before the server's answer.
 */
@Composable
fun ServerHrScreen(server: ServerHr, onLeave: () -> Unit, settings: AppSettings, today: LocalDate = LocalDate.now(), sign: (String, (Boolean, String?) -> Unit) -> Unit = { _, done -> done(false, null) }) {
    var page by rememberSaveable { mutableStateOf(HrPage.HOME) }
    var version by remember { mutableIntStateOf(0) }
    var home by remember { mutableStateOf<HrHome?>(null) }
    // b34: the first page from the copy kept on the phone (no connection): its time. Payslips and pay are never kept.
    var asOf by remember { mutableStateOf<Long?>(null) }
    LaunchedEffect(version) {
        val kept = OfflineReads.read({ h: HrHome -> h.boot is Part.Shown && (h.parts + h.boot).none { it is Part.Missing && it.why == Why.UNREADABLE } }) { server.home() }
        asOf = kept.asOf
        home = kept.value
    }
    val scope = rememberCoroutineScope()
    // The unsent form and its request IDs (a retry is the same request; a new ID only after an answer).
    val draft = remember { HrDraft() }
    // R5: older requests read after "Show older requests", and where the next page starts.
    var older by remember { mutableStateOf<List<LeaveRequest>>(emptyList()) }
    var next by remember { mutableStateOf<Int?>(null) }
    var paged by remember { mutableStateOf(false) }
    var olderTrouble by remember { mutableStateOf<String?>(null) }
    var openId by rememberSaveable { mutableStateOf<String?>(null) }
    var trouble by remember { mutableStateOf<String?>(null) }
    var sending by remember { mutableStateOf(false) }
    var asking by remember { mutableStateOf(false) }
    var result by remember { mutableStateOf<LeaveAnswer?>(null) }
    DisposableEffect(Unit) { onDispose { FingerprintQuestion.left(asking) } }
    val back = { page = HrPage.HOME; trouble = null }
    val again: () -> Unit = { home = null; older = emptyList(); next = null; paged = false; olderTrouble = null; version++ }
    val shown = home
    val me = shown?.me
    val facts = shown?.let { factsOf(it) }
    val request = ((shown?.requests as? Part.Shown)?.value.orEmpty() + older).firstOrNull { it.id == openId }
    val fingerprint = settings.ownRequestFingerprint
    // An app stopped mid-send: the same request with its request ID, waiting for Try again or Discard.
    // MD 9 Dec: into the outbox by itself when it can take it; only otherwise Try again or Discard here.
    LaunchedEffect(me) {
        if (me != null && !draft.unanswered) {
            withContext(Dispatchers.IO) { server.adoptUnsent() }
            server.unsent(me)?.let { (f, id) -> draft.restore(f, id) }
        }
    }
    // P370: a kept request that cannot be read: the form's page asks first (looked at each time the form opens).
    var unreadable by remember { mutableStateOf(false) }
    LaunchedEffect(me, page) { unreadable = withContext(Dispatchers.IO) { server.draftUnreadable() } }

    /** The person's own request goes with the fingerprint only where the setting asks for it (B33). */
    fun signed(what: String, go: () -> Unit) {
        if (!fingerprint) return go()
        asking = true
        // The question that did not open says "nothing was sent": not of a request whose earlier try may have arrived.
        sign(what) { ok, why -> asking = false; if (ok) go() else trouble = if (why == FINGERPRINT_NOT_OPENED && page == HrPage.FORM && draft.unanswered) UNSENT else why }
    }

    fun answered(answer: LeaveAnswer, done: () -> Unit) {
        sending = false
        if (answer.done) {
            done()
            result = answer
            page = HrPage.RESULT
            again()
        } else {
            // No answer and not kept: Try again is the same request under the same ID. A refusal frees the form.
            if (answer.lost) draft.noAnswer() else draft.renew()
            trouble = answer.sentence
        }
    }

    fun send(sent: LeaveForm) {
        if (asking || sending || me == null || page != HrPage.FORM) return
        trouble = null
        signed("Ask for ${Inbox.short(sent.type.orEmpty())}: ${MyHr.span(sent.from!!, sent.to!!, MyHr.halfDayOf(sent).takeIf { sent.halfDay })}") {
            sending = true
            val id = draft.requestId
            val again = draft.unanswered
            scope.launch {
                val answer = withContext(Dispatchers.IO) { server.ask(sent, id, me, again) }
                answered(answer) { draft.sent() }
            }
        }
    }

    fun cancel(target: LeaveRequest) {
        if (asking || sending || me == null || page != HrPage.CANCEL) return
        trouble = null
        signed("Cancel leave request: ${Inbox.short(target.type)}, ${MyHr.span(target.from, target.to)}") {
            sending = true
            val id = draft.cancelId(target.id)
            scope.launch {
                val answer = withContext(Dispatchers.IO) { server.cancel(target, id) }
                sending = false
                if (answer.done) answered(answer) { draft.cancelled(target.id) } else trouble = answer.sentence
            }
        }
    }

    fun showOlder(from: Int) {
        if (me == null || sending) return
        sending = true
        olderTrouble = null
        scope.launch {
            when (val read = withContext(Dispatchers.IO) { server.leave(me, from, shown?.leaveServer == true) }) {
                is Part.Shown -> { older = older + read.value.requests; next = LeaveSend.next(read.value); paged = true }
                is Part.Missing -> olderTrouble = read.why.sentence
            }
            sending = false
        }
    }

    when {
        // The answer stays in front while HR is read again behind it.
        page == HrPage.RESULT && result != null -> {
            Page(back, "HR") {
                result?.let { Notice(if (it.kept) StatusKind.WAIT else StatusKind.OK, it.sentence) }
                OutlineButton("Back to HR", back)
            }
        }
        shown == null -> Page(onLeave, "HR") { Status(StatusKind.WAIT, "Reading your HR.") }
        page == HrPage.SLIPS && settings.payslips && me != null -> SlipsPage(server, me, back)
        page == HrPage.PAY && me != null -> PayPage(server, back)
        // P288: the claim only while the server offers it, the admin's switch is on and a connection is there.
        page == HrPage.CLAIM && me != null && shown.fenceServer && settings.fenceTimes && asOf == null ->
            com.example.erp.app.fence.FenceClaimPage(FenceTimes.claimDays(today, (shown.checkIns as? Part.Shown)?.value, settings.fenceKeepDays), back, server::fenceClaim)
        page == HrPage.FORM && facts != null && settings.leaveApply && shown.leaveServer -> {
            BackHandler(onBack = back)
            val now = draft.form ?: LeaveForm(from = today, to = today)
            if (unreadable) UnreadableDraftPage(back) { server.dropUnreadableDraft(); unreadable = false }
            // Sent without an answer (also before the app was stopped): only the same request again, or discarded.
            // Moved into the outbox meanwhile (by itself): it sends by itself; nothing to try again or discard here.
            else if (draft.unanswered && server.keptAlready(draft.requestId)) {
                // The outbox holds it now: this phone's draft is done with (a new request gets a new ID).
                val done = { draft.sent(); back() }
                Page(done, "Ask for leave") {
                    Notice(StatusKind.WAIT, Outbox.KEPT)
                    OutlineButton("Back to HR", done)
                }
            }
            else if (draft.unanswered) UnansweredView(facts, today, now, trouble, sending, asking, fingerprint, onBack = back, onRetry = { send(now) }, onDiscard = {
                // Taken by the outbox meanwhile (its own thread): it sends by itself; never discarded from here.
                if (server.discardUnsent(draft.requestId)) {
                    draft.discard()
                    back()
                } else {
                    draft.sent()
                    result = LeaveAnswer(true, Outbox.KEPT, kept = true)
                    page = HrPage.RESULT
                }
            })
            else LeaveFormView(facts, today, now, trouble, sending, asking, fingerprint, onForm = { if (!sending) draft.form = it }, onBack = back, onSend = { send(now) }, workFromHome = true)
        }
        page == HrPage.REQUEST && request != null && me != null -> {
            BackHandler(onBack = back)
            RequestView(request, me, onBack = back, onCancel = { trouble = null; page = HrPage.CANCEL }, mayCancel = settings.leaveApply && shown.leaveServer)
        }
        page == HrPage.CANCEL && request != null && me != null && MyHr.canCancel(request, me) && settings.leaveApply && shown.leaveServer -> {
            val toRequest = { trouble = null; page = HrPage.REQUEST }
            BackHandler(onBack = toRequest)
            CancelView(request, true, trouble, sending, fingerprint, false, onBack = toRequest, onCancel = { cancel(request) })
        }
        else -> HomePage(
            shown, settings, today, onLeave, onSlips = { page = HrPage.SLIPS }, onPay = { page = HrPage.PAY }, onAgain = again, asOf = asOf,
            onAsk = { trouble = null; page = HrPage.FORM }, onOpen = { openId = it; trouble = null; page = HrPage.REQUEST },
            older = older, olderTrouble = olderTrouble, onOlder = (if (paged) next else shown.older)?.takeIf { asOf == null }?.let { from -> { showOlder(from) } },
            readMonth = if (shown.leaveServer) server::month else null, unsent = draft.unanswered,
            onClaim = if (shown.fenceServer && settings.fenceTimes && asOf == null) ({ page = HrPage.CLAIM }) else null,
        )
    }
}

/** P370: the kept leave request cannot be read: said, and removed only after a question, as the site walk's page does. */
@Composable
private fun UnreadableDraftPage(onBack: () -> Unit, onRemove: () -> Unit) = Page(onBack, "Ask for leave") {
    var removing by remember { mutableStateOf(false) }
    Notice(StatusKind.BAD, ServerHr.DRAFT_UNREADABLE)
    if (removing) {
        Notice(StatusKind.WARN, "Remove the leave request from this phone? It may have arrived, so look at My requests first.")
        OutlineButton("Yes, remove it", onRemove, danger = true)
        OutlineButton("No, keep it", { removing = false })
    } else OutlineButton("Remove the leave request from this phone", { removing = true }, danger = true)
    OutlineButton("Back to HR", onBack)
}

/**
 * The form's and the overlap rule's view of the person (core `MyHr.refusal`). The balance is not checked on the phone:
 * HRMS's balance map does not say which kinds may go below zero, so the server decides that (it refuses with its own words).
 */
private fun factsOf(home: HrHome): HrFacts? {
    val me = home.me ?: return null
    return HrFacts(
        me = me,
        types = (home.balances as? Part.Shown)?.value?.map { it.copy(allowNegative = true) },
        requests = (home.requests as? Part.Shown)?.value,
        checkIns = null,
        holidays = (home.holidays as? Part.Shown)?.value,
        payslips = null,
        // Always yes, on purpose: without signal the form stays usable, because the request is kept and sent later (Outbox C51).
        online = true,
    )
}

@Composable
private fun HomePage(
    home: HrHome, settings: AppSettings, today: LocalDate, onLeave: () -> Unit, onSlips: () -> Unit, onPay: () -> Unit, onAgain: () -> Unit, asOf: Long? = null,
    onAsk: () -> Unit, onOpen: (String) -> Unit, older: List<LeaveRequest>, olderTrouble: String?, onOlder: (() -> Unit)?, readMonth: ((YearMonth) -> Part<List<OwnEntry>>)?, unsent: Boolean,
    onClaim: (() -> Unit)? = null,
) = Page(onLeave, "HR") {
    val boot = home.boot
    KeptCopy(asOf, onAgain) {
        when {
            boot is Part.Missing -> MissingRead(boot.why, onAgain)
            home.me == null -> Notice(StatusKind.INFO, "Your account has no employee record, so there is nothing of your own here. Ask HR if this is wrong.")
            else -> HomeParts(home, settings, today, onSlips, onPay, onAgain, onAsk, onOpen, older, olderTrouble, onOlder, readMonth, unsent, kept = asOf != null, onClaim = onClaim)
        }
    }
}

@Composable
private fun HomeParts(
    home: HrHome, settings: AppSettings, today: LocalDate, onSlips: () -> Unit, onPay: () -> Unit, onAgain: () -> Unit,
    onAsk: () -> Unit, onOpen: (String) -> Unit, older: List<LeaveRequest>, olderTrouble: String?, onOlder: (() -> Unit)?, readMonth: ((YearMonth) -> Part<List<OwnEntry>>)?, unsent: Boolean, kept: Boolean,
    onClaim: (() -> Unit)? = null,
) {
    val missing = home.parts.filterIsInstance<Part.Missing>()
    // b42: parts lost to the connection are read again by itself; a refusal among them keeps the "Try again" card.
    if (missing.isNotEmpty() && missing.all { Recovery.auto(it.why) }) {
        AutoRecover(true, onAgain)
        Notice(StatusKind.WARN, "Some parts could not be read. Each says why. ${byItselfNow(if (missing.any { it.why == Why.NO_CONNECTION }) Why.NO_CONNECTION else Why.SERVER_FAILED)}")
        QuietRetry(onAgain)
    } else if (missing.isNotEmpty()) ActionMessage(StatusKind.WARN, "Some parts could not be read. Each says why.", "Try again", onAgain)

    Eyebrow("My leave")
    Shown(home.balances) { types ->
        if (types.isEmpty()) Muted("No leave is allocated to you yet.")
        for (type in types) {
            val line = "${MyHr.days(type.balance)} left" + type.allocated?.let { " of ${MyHr.days(it)}" }.orEmpty() + "."
            RowCard(R.drawable.ic_today, type.name, line)
        }
        // R1, R2: asked in the app when the admin's setting allows it; a kept copy offers nothing to send (online only).
        when {
            // LS7: a server without the leave calls is told the same way as the setting off.
            !settings.leaveApply || !home.leaveServer -> Muted(LEAVE_OFF)
            unsent -> {
                Notice(StatusKind.WARN, UNSENT)
                MainButton("Open the request", onAsk, forward = true)
            }
            kept -> Muted("Asking for leave needs a connection.")
            types.isNotEmpty() -> MainButton("Ask for leave", onAsk, forward = true)
        }
    }

    Eyebrow("My requests")
    Shown(home.requests) { newest ->
        val requests = newest + older
        if (requests.isEmpty()) Muted("You have no leave requests.")
        for (row in requests) {
            val half = if (row.halfDay) " One half day${row.halfDayDate?.let { ": ${Format.date(it)}" }.orEmpty()}." else ""
            RowCard(R.drawable.ic_today, "${row.type}, ${MyHr.days(row.days)}", MyHr.span(row.from, row.to) + "." + half, pill = toneKind(row.state.tone) to row.state.word, onClick = { onOpen(row.id) })
        }
        // R5 (LS6): the server says older ones exist: the next page is read and added below.
        olderTrouble?.let { Status(StatusKind.BAD, it, report = true) }
        if (!kept && onOlder != null) OutlineButton("Show older requests", onOlder)
    }

    Eyebrow("My attendance")
    Shown(home.checkIns) { entries -> MonthPart(entries, today, settings, readMonth) }
    // P288: a day without a check-in, claimed with that day's site entry and exit times; the approver decides.
    onClaim?.let { RowCard(R.drawable.ic_timeline, "I was at the site but missed my check-in", "Send a reason. Your approver sees your site entry and exit times for that day and decides.", chevron = true, onClick = it) }

    Eyebrow("Holidays")
    Shown(home.holidays) { holidays ->
        val next = MyHr.upcoming(holidays, today, limit = 10)
        if (next.isEmpty()) Muted("No holidays ahead in your list.")
        else Panel { for (day in next) Text("${Format.date(day.date)}: ${day.name}", style = MaterialTheme.typography.bodyLarge) }
        Muted("Weekly days off are not listed.")
    }

    Eyebrow("My pay")
    if (settings.payslips) RowCard(R.drawable.ic_lock, "Payslips", "Read from the company system when you open them. Amounts stay hidden until you show them.", onClick = onSlips)
    RowCard(R.drawable.ic_lock, "Pay and bank details", "Your salary package and bank account, hidden until you show them.", onClick = onPay)
}

/** R2: what HR shows when the admin switched asking for leave in the app off (B32). No other way is pointed to. */
/** R3: how far back the month chips go when the months are read one by one. */
private const val EARLIEST_MONTHS = 24L

/** R3: a server without `my_attendance`'s `month`: older check-ins than its newest 100; no other way is pointed to. */
internal const val OLDER_NOT_SENT = "Older check-ins of this month are not sent to the phone yet. The company system sends your newest 100."

/**
 * R1: a leave request without an answer (also before the app stopped, or locked before it left) that cannot go by itself, as
 * when the phone's clock is not trusted, waits for the person on HR's page.
 */
internal const val UNSENT = "Leave request kept, maybe not sent. Open to send or discard."

internal const val LEAVE_OFF = LeaveSend.OFF

/** M1: my attendance by month, the months the server's list has and this month, one at a time. */
@Composable
private fun MonthPart(entries: List<OwnEntry>, today: LocalDate, settings: AppSettings, readMonth: ((YearMonth) -> Part<List<OwnEntry>>)?) {
    val listed = HrRead.months(entries, today)
    // R3: the newest 100 check-ins stopped inside the oldest month listed: that month and the earlier ones (up to
    // EARLIEST_MONTHS back) are read month by month (`my_attendance` with `month`).
    // A server without `month` (LS7): the newest 100 only, said as such.
    val full = entries.size >= HrRead.ATTENDANCE_MOST && readMonth != null
    val earliest = YearMonth.from(today).minusMonths(EARLIEST_MONTHS)
    val months = if (!full) listed else listed + generateSequence(listed.last().minusMonths(1)) { it.minusMonths(1) }.takeWhile { !it.isBefore(earliest) }
    var at by rememberSaveable { mutableIntStateOf(0) }
    val shownMonth = months[at.coerceIn(months.indices)]
    val byMonth = full && !shownMonth.isAfter(listed.last())
    var read by remember { mutableStateOf<Pair<YearMonth, Part<List<OwnEntry>>>?>(null) }
    var round by remember { mutableIntStateOf(0) }
    LaunchedEffect(shownMonth, byMonth, round) {
        if (byMonth && (read?.first != shownMonth || read?.second is Part.Missing)) {
            read = null
            read = shownMonth to withContext(Dispatchers.IO) { readMonth?.invoke(shownMonth) ?: Part.Missing(Why.NOT_THERE) }
        }
    }
    // Only a month that exists is offered: no button at either end that does nothing.
    MonthChips(months, at.coerceIn(months.indices), today, { at = it })
    val month = if (!byMonth) HrRead.month(entries, shownMonth) else when (val got = read?.takeIf { it.first == shownMonth }?.second) {
        null -> return Status(StatusKind.WAIT, "Reading ${MyHr.month(shownMonth)}.")
        // A server without `month` (before P237): the newest 100 only, said as such.
        is Part.Missing -> if (got.why == Why.NOT_THERE) HrRead.month(entries, shownMonth) else {
            // Not read again by itself (it is no part of the page's own reading), so it has the button.
            Status(if (got.why == Why.NO_CONNECTION) StatusKind.NONE else StatusKind.BAD, got.why.sentence, report = true)
            return SmallAction("Try again", { round++ })
        }
        is Part.Shown -> HrRead.month(got.value, shownMonth).copy(partial = false)
    }
    Panel {
        Text(MyHr.month(month.month), style = MaterialTheme.typography.titleMedium)
        if (month.days.isEmpty()) Text("No check-ins this month.", style = MaterialTheme.typography.bodyLarge)
        for (line in listOfNotNull(
            "Approved: ${month.approved}".takeIf { month.days.isNotEmpty() },
            "${HrRead.waitingWord(settings.attendanceUnapprovedWaiting)}: ${month.waiting}".takeIf { month.waiting > 0 },
            "Rejected: ${month.rejected}".takeIf { month.rejected > 0 },
            "In another state: ${month.other}".takeIf { month.other > 0 },
        )) Text(line, style = MaterialTheme.typography.bodyLarge)
        // R3: only on a server without `month`: the newest 100 check-ins, no other way pointed to.
        if (month.partial) Text(OLDER_NOT_SENT, style = MaterialTheme.typography.bodyMedium, color = Look.Muted)
    }
    for (day in month.days) {
        val state = EntryState.of(day.state)
        val word = if (state.tone == Tone.WAITING) HrRead.waitingWord(settings.attendanceUnapprovedWaiting) else state.word
        val times = listOfNotNull(day.checkInTime?.let { "In ${it.format(CLOCK)}" }, day.checkOutTime?.let { "out ${it.format(CLOCK)}" }).joinToString(", ").ifEmpty { "No time recorded" }
        RowCard(R.drawable.ic_fingerprint, Format.date(day.attendanceDate), "$times.", pill = toneKind(state.tone) to word)
        com.example.erp.core.ApprovedDays.ownLine(day)?.let { Text(it, style = MaterialTheme.typography.bodyLarge, color = Look.Ink) }
    }
}

/** P1: payslips, read when this page opens and forgotten when it is left; each net pay hidden until "Show". */
@Composable
private fun SlipsPage(server: ServerHr, me: String, onBack: () -> Unit) = Page(onBack, "Payslips") {
    KeepOffScreenshots()
    NoErrorPicture()
    var version by remember { mutableIntStateOf(0) }
    var slips by remember { mutableStateOf<Part<List<Slip>>?>(null) }
    var shown by remember { mutableStateOf(setOf<String>()) }
    // b80 (cleanup 3.44b a): a read that hangs ends after OfflineReads.LIMIT_MS with the no-connection words.
    LaunchedEffect(version) { slips = OfflineReads.within({ Part.Missing(Why.NO_CONNECTION) }) { server.slips(me) } }
    when (val read = slips) {
        null -> Status(StatusKind.WAIT, "Reading your payslips.")
        is Part.Missing -> MissingRead(read.why, { slips = null; version++ })
        is Part.Shown -> {
            Notice(StatusKind.INFO, "Amounts stay hidden until you show them. Nothing of them is kept on this phone.")
            if (read.value.isEmpty()) Muted("No payslips yet.")
            for (slip in read.value) {
                val month = MyHr.month(slip.start)
                Panel {
                    Text(month, style = MaterialTheme.typography.titleMedium)
                    val net = slip.net
                    when {
                        net == null -> Status(StatusKind.BAD, "The amount cannot be read on this phone.", report = true)
                        slip.id in shown -> {
                            Text("Net pay ${HrRead.money(net, slip.currency)}", style = MaterialTheme.typography.titleMedium)
                            SmallAction("Hide", { shown = shown - slip.id }, says = "Hide the net pay for $month")
                        }
                        else -> {
                            Muted("Net pay hidden")
                            SmallAction("Show", { shown = shown + slip.id }, says = "Show the net pay for $month")
                        }
                    }
                }
            }
        }
    }
}

/** P2, P3: pay and bank details, read when this page opens and forgotten when it is left; hidden until "Show". */
@Composable
private fun PayPage(server: ServerHr, onBack: () -> Unit) = Page(onBack, "Pay and bank details") {
    KeepOffScreenshots()
    NoErrorPicture()
    var version by remember { mutableIntStateOf(0) }
    var pay by remember { mutableStateOf<Part<List<PayRecord>>?>(null) }
    var shown by remember { mutableStateOf(setOf<String>()) }
    LaunchedEffect(version) { pay = OfflineReads.within({ Part.Missing(Why.NO_CONNECTION) }) { server.pay() } }
    when (val read = pay) {
        null -> Status(StatusKind.WAIT, "Reading your pay and bank details.")
        is Part.Missing -> MissingRead(read.why, { pay = null; version++ })

        is Part.Shown -> {
            Notice(StatusKind.INFO, "Only you see these here. They stay hidden until you show them, and nothing of them is kept on this phone. HR changes them.")
            if (read.value.isEmpty()) Muted("No pay details are recorded for you.")
            for (record in read.value) {
                val open = record.employee in shown
                Panel {
                    record.name?.let { Text(it, style = MaterialTheme.typography.titleMedium) }
                    val ctc = record.ctc
                    Text(
                        "Salary package (CTC): " + when {
                            ctc == null -> "not set"
                            open -> HrRead.money(ctc, record.currency)
                            else -> "hidden"
                        },
                        style = MaterialTheme.typography.bodyLarge,
                    )
                    Text("Paid by: ${record.mode ?: "not set"}", style = MaterialTheme.typography.bodyLarge)
                    Text("Bank: ${record.bank ?: "not set"}", style = MaterialTheme.typography.bodyLarge)
                    Text("Account: ${record.account?.let { if (open) it else HrRead.mask(it) } ?: "not set"}", style = MaterialTheme.typography.bodyLarge)
                    record.iban?.let { Text("IBAN: ${if (open) it else HrRead.mask(it)}", style = MaterialTheme.typography.bodyLarge) }
                    if (open) SmallAction("Hide", { shown = shown - record.employee }, says = "Hide the pay and bank details")
                    else SmallAction("Show", { shown = shown + record.employee }, says = "Show the pay and bank details")
                }
            }
        }
    }
}
