package com.example.erp.core

/*
 * The outbox: every save that is safe to send later is kept on the phone, sealed in the safe, with exactly what it
 * sends, until the server has answered it (idempotency plan of 1 December 2026, section 3, rules I1 to I8; CLAUDE.md
 * goal 3 and rules 7 and 12; MD, 6 December 2026: "when signal returns, send anything the app could send safely").
 * Decisions are never kept before they were signed and sent: they need a connection then (handbook 5.7, "nothing
 * decided offline"); a signed decision whose answer was lost, or that met no signal or a busy server, waits here with
 * its signature and is sent again unchanged (S10, core `SignedDecision` SD6). This file holds the rules; the app's
 * store and its sending are `OutboxStore` (app).
 *
 * Path table (one test per row in OutboxTest; the app's side in OutboxStoreTest and AttendanceScreensTest):
 *
 * | #    | Rule                                     | What the app does                                                     |
 * |------|------------------------------------------|-----------------------------------------------------------------------|
 * | I1   | one request ID per action, made when the | the item keeps the ID it was made with; keeping it twice keeps one    |
 * |      | person confirms                          |                                                                       |
 * | I2   | the item is kept until a final answer    | sealed in the safe with exactly what it sends (`args`); it survives   |
 * |      |                                          | closing the app and a restart; wiped with the safe (sign-out after    |
 * |      |                                          | the sign-out question listed it, key erase, another person, no_access)|
 * | I3   | a retry is the same ID, the same content | `args` are never rebuilt: what is sent again is what was kept. One    |
 * |      |                                          | accepted exception (Opus review, 6 Dec): a task write first sent now  |
 * |      |                                          | and kept after a lost answer adds `made_at` and `clock_offset_s`      |
 * |      |                                          | under the same ID, sent only after `request_status` said not received |
 * | I4   | ask before resending                     | an item that was sent once (`tried`) is first asked `request_status`: |
 * |      |                                          | done: told, cleared; in progress: waits; not received: sent unchanged |
 * | I5   | honest words                             | "Saved on this phone" is never "sent"; "sent" never "approved"        |
 * | I6   | what the person sees                     | "Saved on this phone, N waiting to send." and "Waiting to send" in    |
 * |      |                                          | the item's own screen; sent by itself when the signal returns         |
 * | I7   | order per document                       | the items of one document go in the order they were made; a waiting   |
 * |      |                                          | one holds the ones after it                                           |
 * | I8   | too old (on the corrected time: the      | past its limit (an offline own check-in or check-out: 1 day, OF-1,    |
 * |      | phone's + the offset then and now)       | shown as "Send by ..."; anything else: the server's `keep_days`) it   |
 * |      |                                          | is not sent; the person is told what to do                            |
 * | OB1  | another person's item                    | never sent and never shown                                            |
 * | OB2  | the answer: saved (or a repeat)          | told "Sent", cleared                                                  |
 * | OB3  | the answer: refused (a rule, 403) with a | told the refusal's own sentence, cleared; nothing is sent again       |
 * |      | lasting code the server named and this   |                                                                       |
 * |      | app knows ([lasting])                    |                                                                       |
 * | OB10 | refused without the server's code (a     | kept (as tried): asked `request_status` first at the next chance, not |
 * |      | gateway's 404 during a deploy, 408, 413, | again until the next start answer; told once (not cleared); cleared   |
 * |      | 425, a 403 page), or a code this app does| only by I8's age limit (opus B2, 8 Dec, as `TeamOffline.whole`)       |
 * |      | not know, or a passing one               |                                                                       |
 * | OB11 | a 429 (with or without a code)           | kept; the run stops; Retry-After holds the call (core `Spread` S6-S10)|
 * | OB4  | the answer: `in_progress`, a server      | kept (as tried); its document waits; asked again later                |
 * |      | failure, no answer after it left         |                                                                       |
 * | OB5  | no connection, or signed out / locked    | kept; the run stops; sent at the next chance                          |
 * | OB6  | a decision, or a save that is not QUEUE  | never kept: "Needs a connection." (a signed decision sent once: SD6)  |
 * | OB7  | a waiting own check-in                   | its `<signed>.<signature>` is the header `X-Unformat-Pending-Check-In`|
 * |      |                                          | (only text the header can carry)                                      |
 * | OB8  | an own check-in or check-out made online | kept only `location_max_age_minutes` (else 10), settled by            |
 * |      | whose answer was lost (no phone time)    | `request_status`; past it removed, its selfie with it: "Check in      |
 * |      |                                          | again"                                                                |
 * |      |                                          | `in_progress` past its minutes (surely, in one boot), or after a      |
 * |      |                                          | known restart (`busyPast`): closed, "may already be saved", so the    |
 * |      |                                          | day's next item goes; no boot count or unreadable: kept, asked again  |
 * | OB12 | an own online check-in or check-out held| sent at the latest [LAST_CALL_MS] before its minutes end, whatever the|
 * |      | (Retry-After) or parked (OB10)           | hold or the park says (b56 review B1), with its `request_status`; only|
 * |      |                                          | while the app is open (no background send yet). Refused again (a 429):|
 * |      |                                          | kept only until its minutes end, then OB8 ("Check in again"); never   |
 * |      |                                          | made an offline check-in                                              |
 * | OB13 | the "No answer yet" page of a lost own   | while the outbox holds it: "Check-in waiting. It will send by itself."|
 * |      | check-in or check-out (b75)              | ("waiting for signal" without signal), no Try again, no Discard; once |
 * |      |                                          | sent: "Check-in sent (made at 08:57)." on the time it was made; closed|
 * |      |                                          | with other words: those (check-out alike)                             |
 * | OB14 | My team's online mark (`save_capture`)   | b90: as OB8 under its `capture_id`: kept its place's minutes, asked   |
 * |      | whose answer was lost, or held by a pause| `request_status` first when tried, sent unchanged; told "Saved as a   |
 * |      | or a slow-down                           | draft" (never "sent"); past its minutes "Mark the worker again"       |
 * | OB9  | an offline check-in, the phone's clock   | refused on the phone when the wall clock moved against the time since |
 * |      | since the last start answer              | boot by more than 2 minutes, or the phone restarted                   |
 * | OB11 | an offline own check-in or check-out     | `in_progress` past its one day (I8, OF-1): closed, "may already be    |
 * |      | (b77)                                    | saved", so the day's next item goes                                   |
 * |      | a late save (b78)                        | the same past its `late_save_max_days`, in a task's own words         |
 * | L1   | a late save (cc5065183fe5): a task write | kept with `made_at` (the phone's clock, ISO with its zone) and        |
 * |      | (`add`, `act` but confirm and reopen),   | `clock_offset_s` (the last start answer's); limit `late_save_max_days`|
 * |      | `self_correct`                           | (B68), shown as "Send by ..."; nothing kept without a server time     |
 * | L2   | its refusals                             | `too_old_to_save`, `time_invalid`, `time_future`, `clock_invalid`,    |
 * |      |                                          | `online_only`: each its own sentence, told and cleared                |
 *
 * Every save of the app, classified (C rows).
 * QUEUE: safe to send later and kept here; NEVER: needs a
 * connection now; ASK: not kept until the MD says. OUT-1 (owner, 6 Dec; contract cc5065183fe5): `self_correct` and the
 * team tasks' `add` and `act` (but `confirm` and `reopen`) are late saves, and since P237 (13 Dec) the person's own
 * leave request and its cancel (C51, C52); every decision stays online only.
 */

/** What may wait on the phone (C rows). */
enum class SendClass { QUEUE, NEVER, ASK }

/**
 * One save of the app and its class. [action]: for `team_tasks.api.act`, the action's wire word (the class depends on
 * it); null for every other call. [wired]: the app keeps it in the outbox today. [late]: what the server does with a
 * late copy, or why it is not kept.
 */
data class Route(val row: String, val method: String, val action: String?, val sendClass: SendClass, val wired: Boolean, val late: String)

/**
 * One save kept on the phone until the server answered it (I2). [args] are exactly what is sent (I3), [key] the
 * screen's own name for the action (an action made again on the same thing finds its ID), [doc] the document whose
 * items go in order (I7), [madeAt] the phone's clock when it was confirmed, [limitMs] how long the server takes it
 * (null: the server's `keep_days`), [tried] it left the phone at least once (I4), [header] a waiting own check-in's
 * `<signed>.<signature>` (OB7), [own] a task write on the person's own task (OB6: never a manager's on another's),
 * [offsetS] the server's clock minus the phone's when it was made (the limit runs on the corrected time, OF-1),
 * [online] made with a connection whose answer was lost (no phone time is sent: kept only minutes, OB8).
 */
data class Pending(
    val id: String,
    val method: String,
    val args: Map<String, String?>,
    val what: String,
    val doc: String,
    val key: String,
    val user: String,
    val madeAt: Long,
    val limitMs: Long? = null,
    val tried: Boolean = false,
    val header: String? = null,
    val own: Boolean = true,
    val offsetS: Long? = null,
    val online: Boolean = false,
    /** OB8: the phone's clocks when an online item was kept; its minutes run on the time since boot, not the wall clock. */
    val mark: ClockMark? = null,
    /** b90 (Opus): the server's sentence when it refused this with a code the app does not know (OB10), told at I8. */
    val refused: String? = null,
    /** S10 (core `SignedDecision`, SD6): a signed decision's `X-Signed-Decision`, sent again unchanged; null: not a decision. */
    val decision: String? = null,
    /** SD22: what a change of `SignedDecision.NO_LATE` does, for the screen inside the open app only (it names a person). */
    val about: String? = null,
    /** SD22: true while surely no send of it ever left the phone whole; false before any send of the outbox. */
    val unsent: Boolean = false,
)

/** The phone's clocks at one moment: the wall clock, the time since boot, and the boot count (-1: unknown). */
data class ClockMark(val wallMs: Long, val sinceBootMs: Long, val boot: Int)

/**
 * What the person is told once the server answered an item (or it was too old). [ok]: sent and taken. [method] and
 * [about] (SD22): the change it is about and what the "Open" button opens; null: only "OK".
 */
data class Told(val id: String, val sentence: String, val ok: Boolean, val method: String? = null, val about: String? = null)

/** What one send's answer means for the item kept (OB2 to OB5). */
sealed interface Settled {
    data class Done(val told: Told) : Settled

    /** Kept; its document waits ([stop]: nothing more can be sent this run; [soon]: asked again in this run). */
    data class Keep(val stop: Boolean, val soon: Boolean = true) : Settled

    /**
     * The item goes untold (its own screen tells the outcome: the team's rows), or is kept again as [next] with a new
     * request ID (`limit_reached` inside the answer, or a spent ID: TM-S2).
     */
    data class Replaced(val next: Pending?) : Settled
}

object Outbox {
    private const val HR = "erpnext_drive_integrations.custom_hr.api."
    private const val FACE = "erpnext_drive_integrations.custom_hr.face_api."

    /** An offline own check-in or check-out: the server takes its corrected time only within the last day (API.md "A time"). */
    const val ONE_DAY_MS = 86_400_000L

    /** OB11: the own check-in and check-out, whose one-day limit also closes one the server is still saving. */
    val OWN_DAY = setOf(Attendance.CHECK_IN, Attendance.CHECK_OUT)

    /** OB11 (b78): the late saves (L1), whose `late_save_max_days` closes one the server is still saving the same way. */
    val LATE_SAVES = setOf(Tasks.ADD, Tasks.ACT, HR + "self_correct", MyHr.APPLY, MyHr.CANCEL)

    /** I6. */
    const val WAITING = "Waiting to send"

    /** P216 (`client_revoked`): kept in the outbox while the server does not take this app (attendance, tasks). An own
     *  check-in kept online lives only for its place's minutes (OB12), so the sentence promises no more than that. */
    const val PAUSED_KEPT = "The company has paused this app for now. It is sent by itself if the pause ends in time; this page will say what happened."

    /** I5, I6: said when an item is kept. */
    const val KEPT = "Saved on this phone. It is sent by itself when there is signal, and done only once. It counts only when the company system answers."

    /** The safe could not take it: locked, or the phone's storage is full. */
    const val NOT_KEPT = "This could not be saved on this phone, so nothing was kept or sent. Try again when you have signal."

    /** What is saved on this phone to send later cannot be read (damaged): it is left as it is, and nothing new is added. */
    const val UNREADABLE = "What is saved on this phone to send later cannot be read, so nothing more can be saved now. Do it when you have signal."

    /** P370: over the bottom of the open app while what is saved to send cannot be read (the background job may still send its own copies). */
    const val CANNOT_READ = "Some saved work cannot be read. Do not sign out. Tell your admin."

    /** P370: the sign-out question's sentence about the same. */
    const val CANNOT_READ_ERASED = "This phone cannot read what it saved to send later. Some of it may not have been sent. Signing out erases it."

    /** OB6. */
    const val NEEDS_CONNECTION = "Needs a connection."

    /** A save the app classifies: every write call of the app today, and the ones the contract names for later. */
    val ROUTES: List<Route> = listOf(
        Route("C1", Attendance.CHECK_IN, null, SendClass.QUEUE, true, "offline: `offline`, `device_captured_at`, `clock_offset_s`, the app's own step with passed or failed, signed; taken within a day, never approved without an approver; a second for the day is refused (`already_checked_in`)"),
        Route("C2", Attendance.CHECK_OUT, null, SendClass.QUEUE, true, "offline: the same time fields; a repeat answers the check-out already recorded; refused before the check-in or after the automatic check-out"),
        Route("C3", HR + "self_correct", null, SendClass.QUEUE, false, "a late save (cc5065183fe5): `made_at`, `clock_offset_s`, its place judged against when it was made; no screen calls it (P155: nothing is returned since 1 Dec)"),
        Route("C4", Tasks.ADD, null, SendClass.QUEUE, true, "a late save (OUT-1, owner 6 Dec; cc5065183fe5): once by its `request_id`, `made_at` and `clock_offset_s`, refused `too_old_to_save` past `late_save_max_days`"),
        Route("C5", Tasks.ACT, "start", SendClass.QUEUE, true, "as C4; on the person's own task, with the `revision` seen (`changed` when the task moved on)"),
        Route("C6", Tasks.ACT, "wait", SendClass.QUEUE, true, "as C5, with its reason"),
        Route("C7", Tasks.ACT, "done", SendClass.QUEUE, true, "as C5, by the task's own person"),
        Route("C8", SignIn.REGISTER_PHONE, null, SendClass.QUEUE, false, "sent again by itself at every start answer until taken (Account); never written to the phone: the alert address stays in memory"),
        Route("C9", CrashReport.METHOD, null, SendClass.QUEUE, false, "kept by Crashes for the next start with a connection, its own report ID"),
        // b90 (cleanup 3.55): only My team's online mark whose answer was lost, or that a pause or a slow-down held, kept
        // as an online item (OB8, under its `capture_id`); without signal the team marks go by `face_sync` (C12).
        Route("C10", Attendance.SAVE_CAPTURE, null, SendClass.QUEUE, true, "an online mark whose answer was lost, or held by a pause or a slow-down (b90): kept its place's minutes under its `capture_id`, asked `request_status` first, sent unchanged; without signal the team piece (`face_sync`, C12)"),
        Route("C11", Attendance.SUBMIT, null, SendClass.QUEUE, false, "the team piece, with C10"),
        Route("C12", FACE + "face_sync", null, SendClass.QUEUE, true, "team marks without signal (b38): one item per capture, the photo in its own sealed file (TeamMarks), its answer read per capture"),
        Route("C13", Approvals.REVIEW, null, SendClass.NEVER, false, "a decision (approve, reject)"),
        Route("C14", Approvals.VERIFY, null, SendClass.NEVER, false, "a decision (verify)"),
        Route("C15", SheetReview.METHOD, null, SendClass.NEVER, false, "decisions (a whole sheet, b72: only online, one request ID)"),
        Route("C16", Approvals.HR_CONFIRM, null, SendClass.NEVER, false, "a decision (HR's confirmation)"),
        Route("C17", HR + "attendance_exception_review", null, SendClass.NEVER, false, "a decision"),
        Route("C18", HR + "team_request_decide", null, SendClass.NEVER, false, "a decision"),
        Route("C19", OtherApprovals.DECIDE, null, SendClass.NEVER, false, "a decision, often money"),
        Route("C20", FaceRegistration.DECIDE, null, SendClass.NEVER, false, "a decision"),
        Route("C21", FaceQueue.RESOLVE, null, SendClass.NEVER, false, "a decision"),
        Route("C22", FaceQueue.REJECT, null, SendClass.NEVER, false, "a decision"),
        Route("C23", FaceRegistration.ENROL, null, SendClass.NEVER, false, "registration needs a connection (MD, 30 Nov)"),
        Route("C24", FaceRegistration.REREGISTRATION, null, SendClass.NEVER, false, "part of registration (MD, 30 Nov)"),
        Route("C25", FacePhone.CHALLENGE, null, SendClass.NEVER, false, "the phone's own registration, a challenge used once"),
        Route("C26", FacePhone.REGISTER, null, SendClass.NEVER, false, "the phone's own registration"),
        Route("C27", FACE + "face_phone_revoke", null, SendClass.NEVER, false, "an admin's decision"),
        Route("C28", FACE + "face_phone_lift", null, SendClass.NEVER, false, "an admin's decision"),
        Route("C29", FACE + "face_unblock", null, SendClass.NEVER, false, "an admin's decision"),
        Route("C30", FaceIdentify.METHOD, null, SendClass.NEVER, false, "the server's face check, now"),
        Route("C31", Attendance.CHECK_IN_CUE, null, SendClass.NEVER, false, "the server's step, used within seconds; offline the app's own step"),
        Route("C32", Presence.DECIDE, null, SendClass.NEVER, false, "a decision (suspend, clear, lift)"),
        Route("C33", Sessions.END, null, SendClass.NEVER, false, "ends other sign-ins now"),
        Route("C34", Sessions.TABLET_ALLOW, null, SendClass.NEVER, false, "an admin's decision"),
        Route("C35", AdminLists.BLOCK, null, SendClass.NEVER, false, "an admin's decision"),
        Route("C36", NumberCheck.START, null, SendClass.NEVER, false, "the text message is sent now, from the messaging app"),
        Route("C37", NumberCheck.IN_PERSON, null, SendClass.NEVER, false, "a manager's decision"),
        Route("C38", Signup.REQUEST, null, SendClass.NEVER, false, "sign-up needs a connection (MD, 30 Nov)"),
        Route("C39", SignupChecks.CONFIRM, null, SendClass.NEVER, false, "a sign-up decision"),
        Route("C40", SignupChecks.APPROVE, null, SendClass.NEVER, false, "a sign-up decision"),
        Route("C41", SignupChecks.REFUSE, null, SendClass.NEVER, false, "a sign-up decision"),
        Route("C42", Tasks.ACT, "confirm", SendClass.NEVER, false, "a decision on someone's work; refused `online_only` if sent late"),
        Route("C43", Tasks.ACT, "reopen", SendClass.NEVER, false, "a decision on someone's work; refused `online_only` if sent late"),
        Route("C44", Tasks.ACT, "cancel", SendClass.NEVER, false, "a decision on someone's work (the server would take it late: kept out as a decision)"),
        Route("C45", Tasks.ACT, "assign", SendClass.NEVER, false, "gives work to someone"),
        Route("C46", Tasks.ACT, "move_due", SendClass.NEVER, false, "moves someone's due date"),
        Route("C47", "erpnext_drive_integrations.team_tasks.inbox.read", null, SendClass.NEVER, false, "a mark that something was read: read again online, nothing to keep"),
        Route("C48", SignIn.FORGET_PHONE, null, SendClass.NEVER, false, "at sign-out, best effort; the phone is wiped"),
        Route("C49", Heartbeat.CALL, null, SendClass.NEVER, false, "says the phone is here now"),
        Route("C50", "delegation", null, SendClass.NEVER, false, "a decision (P110; no server call yet)"),
        Route("C56", ApprovalDocument.AMEND, null, SendClass.NEVER, false, "a corrected copy of a cancelled document (P238), signed like a decision: never queued as a save; a signed one whose answer was lost is kept with its signature and sent again by itself for up to 24 h with the same request ID and header (SD6; the server does it once per request ID)"),
        Route("C51", MyHr.APPLY, null, SendClass.QUEUE, true, "a late save (P237 with P145, contract b0a2a89e096e): the person's own leave request once by its `request_id`, `made_at` and `clock_offset_s` inside `payload`; Frappe HR's own refusals told in its words"),
        Route("C52", MyHr.CANCEL, null, SendClass.QUEUE, true, "as C51: the person's own Open draft to Cancelled, with the `modified` seen (`leave_changed` when it moved on)"),
        Route("C53", "chat.send", null, SendClass.ASK, false, "the person's own message with its client ID, but chat is a stand-in today (Raven not connected)"),
        Route("C54", "mail.send", null, SendClass.ASK, false, "a mail leaves the company; a stand-in today"),
        Route("C55", Tasks.ACT, "done-for-another", SendClass.ASK, false, "a manager marking someone else's task done: their own act, but on another person's work"),
        Route("C57", Exceptions.RECORD_DAY, null, SendClass.NEVER, false, "a signed decision (R18: HR records the worked day): never kept as a new item here; once sent, a lost answer is kept with its first signature and sent again unchanged by the decisions' own path (SD6)"),
        Route("C70", ApprovedDays.CANCEL, null, SendClass.NEVER, false, "a signed decision (P24: HR cancels an approved day, with the `revision` read): SD6 as C57"),
        // Q6 on #383: HR's requests for other people, each a signed decision: never kept as a new item here; once sent, a
        // lost answer is kept with its first signature and sent again unchanged by the decisions' own path (SD6).
        Route("C66", HrRequests.MAKE, null, SendClass.NEVER, false, "a signed decision (HR asks for a day off for holiday work, on-duty or work-from-home days or a shift for an employee): SD6 as C57"),
        Route("C67", HrRequests.DECIDE, null, SendClass.NEVER, false, "a signed decision (the approver on record, or HR, approves or rejects a request, with the `modified` read): SD6 as C57"),
        Route("C68", HrRequests.CANCEL, null, SendClass.NEVER, false, "a signed decision (HR withdraws or cancels a request, with the `modified` read): SD6 as C57"),
        Route("C58", TeamRequests.REQUEST, null, SendClass.QUEUE, true, "A3: a team request (not a signed decision) whose answer was lost or that had no signal: kept under its `request_id` (in the payload too), `request_status` first, sent again unchanged; the server does it once"),
        // b117 (R29 writes): HR's work for other people, each a signed decision: never kept as a new item here; once sent, a
        // lost answer is kept with its first signature and sent again unchanged by the decisions' own path (SD6).
        Route("C59", HrWrites.LEAVE_APPLY, null, SendClass.NEVER, false, "a signed decision (HR asks for leave for an employee): SD6 as C57"),
        Route("C60", HrWrites.LEAVE_CANCEL, null, SendClass.NEVER, false, "a signed decision (HR withdraws or cancels an employee's leave, with the `modified` read): SD6 as C57"),
        Route("C61", HrWrites.MARK, null, SendClass.NEVER, false, "a signed decision (HR marks an office employee's day): SD6 as C57"),
        Route("C62", HrWrites.CORRECT, null, SendClass.NEVER, false, "a signed decision (HR corrects a submitted day, with the `modified` read): SD6 as C57"),
        Route("C63", HrWrites.CONTACT_SAVE, null, SendClass.NEVER, false, "a signed decision (HR changes an employee's emergency contact and addresses, with the `modified` read): SD6 as C57"),
        Route("C64", HrWrites.ALLOCATE, null, SendClass.NEVER, false, "a signed decision (HR gives an employee leave days, a Leave Allocation; Q5 on #383): SD6 as C57"),
        Route("C65", HrWrites.DECIDE_ALLOCATION, null, SendClass.NEVER, false, "a signed decision (a second HR manager approves or rejects leave days, Q5): SD6 as C57"),
        Route("C69", HrWrites.RELINK, null, SendClass.NEVER, false, "a signed decision (the HR Head sets a staff record's link to its user again, with the `modified` read; #391): SD6 as C57"),
        // One personal record (core PersonalRecords): a person's data, answered now or not at all; only the open page asks again.
        Route("C71", PersonalRecords.DECIDE, null, SendClass.NEVER, false, "a signed decision (the HR Head lets an administrator read one record, or not): never kept, sent again only by its open page within the signature's seconds"),
        Route("C72", PersonalRecords.END, null, SendClass.NEVER, false, "ends the reading of one record now; sent again only by its open page"),
        // Who opens somebody else's mailbox (core Mailboxes): decided now or not at all; only the open page asks again.
        Route("C73", Mailboxes.OPEN, null, SendClass.NEVER, false, "a signed decision (a mailbox opens for another person): never kept, sent again only by its open page within the signature's seconds"),
        Route("C74", Mailboxes.CLOSE, null, SendClass.NEVER, false, "a signed decision (a mailbox closes for that person): as C73"),
        Route("C75", Mailboxes.EXTEND, null, SendClass.NEVER, false, "a signed decision (a leaver's mailbox stays open longer): as C73"),
        Route("C76", Mailboxes.SUCCESSOR, null, SendClass.NEVER, false, "a signed decision (whom to write to instead of somebody who has left): as C73"),
        // Who is HR Head, administrator or head of a department (core Installed): decided now or not at all; only the open page asks again.
        Route("C77", Installed.GIVE, null, SendClass.NEVER, false, "a signed decision (a person becomes HR Head, administrator or head of a department): never kept, sent again only by its open page within the signature's seconds"),
        Route("C78", Installed.TAKE, null, SendClass.NEVER, false, "a signed decision (a person is taken off again): as C77"),
        Route("C79", Installed.CONFIRM, null, SendClass.NEVER, false, "a signed decision (the new owner confirms the list that was shown): as C77"),
    )

    /**
     * C rows, OB6: the class of one save. [action] for a task's `act` (with [ownTask]: the task's person is the one
     * signed in); anything not in the table needs a connection.
     */
    fun classOf(method: String, action: String? = null, ownTask: Boolean = true): SendClass = route(method, action, ownTask)?.sendClass ?: SendClass.NEVER

    /** True when the save is kept here today (QUEUE and wired). */
    fun keeps(method: String, action: String? = null, ownTask: Boolean = true): Boolean = route(method, action, ownTask)?.let { it.sendClass == SendClass.QUEUE && it.wired } == true

    private fun route(method: String, action: String?, ownTask: Boolean): Route? {
        // OB6: a step on another person's task is never kept (done: the owner's question, C55; start or wait: no route).
        val wire = if (method != Tasks.ACT) null else if (!ownTask && action in OWN_STEPS) "$action-for-another" else action
        return ROUTES.firstOrNull { it.method == method && it.action == wire }
    }

    private val OWN_STEPS = setOf("start", "wait", "done")

    /** I6. */
    fun line(waiting: Int): String = "Saved on this phone, $waiting waiting to send."

    /** I7, OB1: the person's own items in the order they were made (the sending holds a document's later items while one waits). */
    fun order(items: List<Pending>, user: String?): List<Pending> = items.filter { it.user == user }.sortedBy { it.madeAt }

    /**
     * I8, OF-1: the phone-clock time by which [item] must reach the server, or null without a limit. The server judges
     * the corrected time (`made` + the offset then) against its own clock (the phone's + [offsetNowS], the latest start
     * answer's), so a phone clock changed meanwhile moves the line with it.
     */
    fun deadline(item: Pending, offsetNowS: Long?): Long? = item.limitMs?.let { limit ->
        val then = item.offsetS ?: offsetNowS ?: 0
        item.madeAt + (then - (offsetNowS ?: then)) * 1000 + limit
    }

    /** I8: past its limit at [nowMs] (the phone's clock), or past the server's `keep_days`. */
    fun tooOld(item: Pending, nowMs: Long, keepDays: Int, offsetNowS: Long? = null): Boolean {
        val by = deadline(item, offsetNowS)
        return (by != null && nowMs >= by) || nowMs - item.madeAt >= keepDays * ONE_DAY_MS
    }

    /**
     * I6, OF-1 (the owner, 6 Dec): the line on the item's own screen. An item with a limit (an offline own check-in: the
     * server refuses `offline_too_old` past capture + 24 h; a late save: `late_save_max_days`) says by when it must reach
     * the server, on the phone's clock.
     */
    fun waitingWords(item: Pending, zone: java.time.ZoneId, now: java.time.LocalDateTime, offsetNowS: Long? = null): String {
        val by = deadline(item, offsetNowS)?.let { java.time.LocalDateTime.ofInstant(java.time.Instant.ofEpochMilli(it), zone) }
        return "$WAITING: ${item.what}." + (by?.let { " Send by ${Format.dateTime(it, now)}." } ?: "")
    }

    /** I8, OB8: what the person is told about an item too old to send. */
    fun tooOldWords(item: Pending): String = when {
        // SD7: the only case a person acts again.
        item.decision != null -> decisionClosed(item, SignedDecision.EXPIRED_CODE)
        // Made with a connection, its answer lost, and no answer in the minutes its place and step are good for.
        item.online && item.method == Attendance.CHECK_IN -> "${item.what}: no answer came in time, so it was not sent again. Check in again."
        item.online && item.method == Attendance.CHECK_OUT -> "${item.what}: no answer came in time, so it was not sent again. Check out again."
        item.method == Attendance.CHECK_IN || item.method == Attendance.CHECK_OUT -> "${item.what}: saved on this phone too long ago, so it was not sent. Ask your approver to record the day."
        // b90: a team mark made online: no answer within its place's minutes.
        // b90 (Opus): an answer did come, with a code this app does not know: the server's own words.
        item.method == Attendance.SAVE_CAPTURE && item.refused != null -> "${item.what}: the company system did not take it: ${item.refused} Mark the worker again."
        item.online && item.method == Attendance.SAVE_CAPTURE && item.tried -> "${item.what}: no answer came in time, so it was not tried again. Mark the worker again."
        // Never left the phone (a pause, or the company system asked it to wait).
        item.online && item.method == Attendance.SAVE_CAPTURE -> "${item.what}: the company had paused this app or was busy, so it was not taken in time. Mark the worker again."
        item.method == TeamOffline.SYNC -> "${item.what}: saved on this phone too long ago, so it was not sent. Ask your project manager to record the day."
        else -> "${item.what}: saved on this phone too long ago, so it was not sent. Do it again."
    }

    /**
     * OB8: an own check-in or check-out made with a connection whose answer was lost carries no phone time, so it is
     * kept only as long as its place is good for (`location_max_age_minutes`), and settled by `request_status`.
     */
    fun onlineLimitMs(locationMaxAgeMinutes: Int?): Long = (locationMaxAgeMinutes ?: 10) * 60_000L

    /**
     * OB8: an online item past its minutes at [now], counted on the time since boot from its [Pending.mark], so a wall
     * clock moved back keeps nothing longer. No mark, a restart or a time since boot that went back: past (it was asked
     * about with `request_status` first, and is not kept longer).
     */
    fun onlinePast(item: Pending, now: ClockMark): Boolean {
        val at = item.mark ?: return true
        val limit = item.limitMs ?: return true
        return at.boot < 0 || now.boot != at.boot || now.sinceBootMs < at.sinceBootMs || now.sinceBootMs - at.sinceBootMs >= limit
    }

    /** OB8, OB12: the saves kept online after a lost answer, a pause or a hold: one's own check-in and check-out, a team mark (b90). */
    val ONLINE_KEPT = setOf(Attendance.CHECK_IN, Attendance.CHECK_OUT, Attendance.SAVE_CAPTURE)

    /** OB12: how long before an online item's minutes end it is sent whatever a hold or a park says. */
    const val LAST_CALL_MS = 60_000L

    /**
     * OB12: the time until an own online check-in or check-out must go (0: now), on the time since boot; null for any
     * other item, or one already past its minutes (OB8 settles it).
     */
    fun lastCallInMs(item: Pending, now: ClockMark): Long? {
        if (!item.online || item.method !in ONLINE_KEPT || onlinePast(item, now)) return null
        val left = item.limitMs!! - (now.sinceBootMs - item.mark!!.sinceBootMs)
        return maxOf(0L, left - LAST_CALL_MS)
    }

    /**
     * OB8 with `in_progress` (reviews of dc4cfe4d and dc50d42e): the server is still saving a lost online item. It is
     * closed when its minutes have surely run out within the same boot, on the time since boot, or when the phone is
     * known to have restarted since (both boot counts known and different), so it never holds that day's next item
     * (I7) for the server's keep days. A missing boot count is not a restart: it keeps waiting, as do no mark and a
     * time since boot that went back, so a late answer still counts.
     */
    fun busyPast(item: Pending, now: ClockMark): Boolean {
        val at = item.mark ?: return false
        val limit = item.limitMs ?: return false
        if (at.boot >= 0 && now.boot >= 0 && now.boot != at.boot) return true
        // Belt and braces: within one boot the time since boot never goes back; if it does, nothing is judged from it.
        if (now.sinceBootMs < at.sinceBootMs) return false
        return now.sinceBootMs - at.sinceBootMs >= limit
    }

    /** OB8 with `in_progress`, closed past its minutes: it may already be saved, so the person looks before doing it again. */
    fun maybeSavedWords(item: Pending): String = when (item.method) {
        Attendance.CHECK_OUT -> "This check-out may already be saved. Look at My days before you check out again."
        Attendance.CHECK_IN -> "This check-in may already be saved. Look at My days before you check in again."
        Attendance.SAVE_CAPTURE -> "${item.what}: it may already be saved. Look at the team list before you mark again."
        HR + "self_correct" -> "${item.what}: it may already be saved. Look at My days before you do it again."
        else -> "${item.what}: it may already be saved. Look at the task before you do it again."
    }

    /**
     * OB9: an offline check-in is refused on the phone when its clock cannot be trusted since the last start answer
     * ([at]): the wall clock moved against the time since boot by more than 2 minutes, or the phone restarted (the time
     * since boot then says nothing). Null: the clock is good.
     */
    fun clockTrouble(at: ClockMark?, now: ClockMark, changed: String = CLOCK_CHANGED, restarted: String = CLOCK_RESTARTED): String? = when {
        // No mark of the last start answer: nothing to check against, so the clock is not trusted (fail closed).
        at == null -> restarted
        at.boot < 0 || now.boot != at.boot || now.sinceBootMs < at.sinceBootMs -> restarted
        kotlin.math.abs((now.wallMs - at.wallMs) - (now.sinceBootMs - at.sinceBootMs)) > CLOCK_SLACK_MS -> changed
        else -> null
    }

    const val CLOCK_CHANGED = "The phone's clock was changed. Check in or out when you have signal."
    const val CLOCK_RESTARTED = "The phone restarted since its last connection, so its clock cannot be checked. Check in or out when you have signal."
    /** The same two checks for a task step kept to send later: a task is not a check-in, so its own words. */
    const val TASK_CLOCK_CHANGED = "The phone's clock was changed, so this step was not kept to send later. Try again when you have signal."
    const val TASK_CLOCK_RESTARTED = "The phone was restarted, so this step was not kept to send later. Try again when you have signal."
    private const val CLOCK_SLACK_MS = 120_000L

    /** `no_access`: what the Stuck page adds when unsent items were erased with the account's access. */
    fun erasedWords(count: Int): String = when (count) {
        UNCOUNTED -> "What this phone had saved to send later could not be read and was erased. Some of it may not have been sent."
        1 -> "1 thing saved on this phone and not sent was erased."
        else -> "$count things saved on this phone and not sent were erased."
    }

    /** P370: [erasedWords] of an outbox that could not be read, so not counted. */
    const val UNCOUNTED = -1

    /**
     * L1 (contract cc5065183fe5, "A late save"): what a late save carries besides its own arguments: when the person made
     * it, on the phone's clock with its zone, and the server's clock minus the phone's at the last start answer.
     */
    fun lateFields(madeAtMs: Long, zone: java.time.ZoneId, clockOffsetS: Long): Map<String, String> = mapOf(
        "made_at" to java.time.format.DateTimeFormatter.ISO_OFFSET_DATE_TIME.format(
            java.time.OffsetDateTime.ofInstant(java.time.Instant.ofEpochMilli(madeAtMs), zone).truncatedTo(java.time.temporal.ChronoUnit.SECONDS),
        ),
        "clock_offset_s" to clockOffsetS.toString(),
    )

    /** L2: a late save's refusals (API.md "A late save"); null for any other code. */
    fun lateRefusal(code: String?): String? = when (code) {
        "too_old_to_save" -> "It waited on this phone longer than the company system takes late saves, so it was not done. Do it again."
        "time_invalid" -> "The company system could not read when it was made, so it was not done. Do it again."
        "time_future", "clock_invalid" -> "The phone's clock is wrong, so it was not done. Set the phone to automatic time and do it again."
        "online_only" -> "A decision is made only with a connection, so it was not done. Do it again with signal."
        else -> null
    }

    /** I4: what `request_status` said `done` means. */
    fun doneWords(item: Pending): String = if (item.decision != null) decisionSent(item) else if (item.method == Attendance.SAVE_CAPTURE) "${draftWords(item)} The company system already had it." else "Sent: ${item.what}. The company system already had it."

    /** SD6: a kept decision carried out; an HR write for someone says when it was made offline (core HrWrites HW17). */
    private fun decisionSent(item: Pending): String = if (item.method in HrWrites.CHANGES || item.method == ApprovedDays.CANCEL) HrWrites.sent(item) else SignedDecision.SENT

    /** SD7, SD11, SD12: a kept decision that ended without being taken; a cancel of an approved day never says "approve again" (P24, CD9). */
    private fun decisionClosed(item: Pending, code: String): String =
        if (item.method == ApprovedDays.CANCEL) ApprovedDays.told(item, code) else SignedDecision.sentence(code)!!

    /** b90 (I5): a team mark is a draft once saved; "sent" is kept for sending it for approval. */
    private fun draftWords(item: Pending) = "Saved as a draft: ${item.what}. Not sent for approval yet."

    /**
     * SD22: one send's result for a change of `SignedDecision.NO_LATE`: taken (N2: [partly]), or refused as too late,
     * where only one that had never left the phone before this send ([Pending.unsent]) is surely not made; SD23: refused
     * as changed meanwhile; null: as any other item.
     */
    private fun settleLate(item: Pending, result: SaveResult, code: String?, partly: Boolean?): Told? = when {
        !SignedDecision.late(item) -> null
        result.outcome == Outcome.SAVED || result.outcome == Outcome.STORED_DIFFERENTLY -> SignedDecision.lateMade(item, partly)
        result.outcome == Outcome.REFUSED && SignedDecision.clockAhead(result.fields) -> SignedDecision.lateClock(item, result.sentence)
        result.outcome == Outcome.REFUSED && (code == SignedDecision.EXPIRED_CODE || code == SignedDecision.TOO_OLD_CODE) ->
            if (item.unsent) SignedDecision.lateNotMade(item) else SignedDecision.lateUnknown(item)
        result.outcome == Outcome.REFUSED && code in SignedDecision.STALE_CODES -> SignedDecision.lateStale(item)
        else -> null
    }

    /** OB2 to OB5: one send's result, with the refusal's [code]; a refusal in the words of the item's own screen. */
    fun settle(item: Pending, result: SaveResult, code: String?, partly: Boolean? = null): Settled = settleLate(item, result, code, partly)?.let { Settled.Done(it) } ?: when (result.outcome) {
        Outcome.SAVED, Outcome.STORED_DIFFERENTLY -> Settled.Done(Told(item.id, if (item.decision != null) decisionSent(item) else if (item.method == Attendance.SAVE_CAPTURE) draftWords(item) else "Sent: ${item.what}.", ok = true))
        // OB11 (b56): asked to slow down (any 429): kept, never cleared, and nothing more this run.
        Outcome.REFUSED -> when {
            result.slowDown -> Settled.Keep(stop = true)
            // SD17 (b137): `busy` is never final (the server kept nothing under the ID): kept and sent again like `in_progress`.
            code == "in_progress" || code == SignedDecision.BUSY -> Settled.Keep(stop = false)
            // P311: the phone's clock is ahead: the server's own sentence, for an approval sent later too.
            item.decision != null && SignedDecision.clockAhead(result.fields) -> Settled.Done(Told(item.id, "Not accepted: ${named(item)}. ${result.sentence}", ok = false))
            // SD7: the server no longer takes the first signature: told to approve again. SD9: still being carried out,
            // or carried out: `request_status` is asked first at the next round (the item was sent, so it is "tried").
            // SD12: `signature_used` while the request never arrived: it can never pass, so it is closed once.
            item.decision != null && (code == SignedDecision.EXPIRED_CODE || code in SignedDecision.STALE_CODES || code == SignedDecision.USED_LOST_CODE) ->
                Settled.Done(Told(item.id, decisionClosed(item, code!!), ok = false))
            item.decision != null && code == SignedDecision.USED -> Settled.Keep(stop = false)
            // b137 (G14): decided first by another approver: the line names the document it was sent for.
            item.decision != null && code in SignedDecision.DECIDED_CODES -> Settled.Done(Told(item.id, SignedDecision.decidedFirst(item.args), ok = false))
            // OB10: only a lasting refusal the server named clears the item; anything else waits.
            !lasting(item.method, code, result.framed) -> Settled.Keep(stop = false, soon = false)
            else -> Settled.Done(Told(item.id, "Not accepted: ${named(item)}. " + refusalWords(item.method, code, result.sentence, notPicture = proofNotPicture(item)), ok = false))
        }
        // b107: in the item's own screen's words too (a kept check-in refused `phone_only`: "... Nothing was recorded.").
        Outcome.NOT_ALLOWED -> if (lasting(item.method, code, result.framed)) Settled.Done(Told(item.id, "Not accepted: ${named(item)}. " + refusalWords(item.method, code, result.sentence, notPicture = proofNotPicture(item)), ok = false)) else Settled.Keep(stop = false, soon = false)
        // Refused as not safe, or the app paused by the server (P216): every other item would be refused the same way, so
        // the pass stops there (one request per pass, not one per item).
        Outcome.SERVER_FAILED -> Settled.Keep(stop = result.unsafe || result.paused)
        Outcome.NO_CONNECTION, Outcome.NOT_SIGNED_IN -> Settled.Keep(stop = true)
    }

    /**
     * b137 (G14): a kept decision is named by its change (SD22, [Pending.about]) or its document (the arguments it was sent
     * with), else by its [Pending.what]. A cancel of an approved day keeps its own name (P24, CD9): it is sent with the
     * entry's number alone.
     */
    private fun named(item: Pending): String =
        item.about ?: item.decision?.takeIf { item.method != ApprovedDays.CANCEL }?.let { SignedDecision.document(item.args) } ?: item.what

    /** OB10: told once, the first time an item is kept for a refusal without a lasting code (it is not cleared). */
    fun notTakenYet(item: Pending): Told = Told(item.id, "Not sent yet: ${item.what}. $NOT_TAKEN_YET", ok = false)

    /**
     * OB13 (b75): the "No answer yet" page while the outbox holds a lost own check-in or check-out and sends it by itself;
     * "for signal" only while the phone has none.
     */
    fun lostWaitingWords(method: String, online: Boolean): String = "${ownWord(method)} waiting${if (online) "" else " for signal"}. It will send by itself."

    /** OB13: the same page once the outbox sent it, with the time the person made it. */
    fun lostSentWords(method: String, madeAt: java.time.LocalDateTime): String = "${ownWord(method)} sent (made at ${Format.time(madeAt)})."

    private fun ownWord(method: String) = if (method == Attendance.CHECK_OUT) "Check-out" else "Check-in"

    /** OB12: said on the screen when an own online check-in or check-out is kept for a hold (it has only minutes). */
    const val KEPT_ONLINE = "Saved on this phone. It is sent in the next few minutes while the app is open."

    /** OB10: why an item still waits after such a refusal; also said on the screen where it was tapped. */
    const val NOT_TAKEN_YET = "The company system did not take this yet. It is kept and tried again."

    /** Codes that pass: sending the same again later may be taken (never a reason to clear an item). */
    private val PASSING = setOf("in_progress", SignedDecision.BUSY, "rate_limited", "limit_reached", "key_check_unavailable", "engine_off", "engine_failed", "not_signed_in")

    /**
     * OB3, OB10: whether [code], from the server's own answer to [method], is a lasting refusal: one this app knows
     * (the item's own screen has words for it, or it is about the request ID, a late save or `not_allowed`) and not a
     * passing one. No code (a gateway's answer) or an unknown one: not lasting, the item waits.
     */
    fun lasting(method: String, code: String?, framed: Boolean = false): Boolean {
        // b90 (Opus): `save_capture` refuses most rules with a plain message and no code (a 417 or a 403 from
        // `service.capture`): final, told in the server's words, never tried again.
        // Leave (C51, C52): Frappe HR's own refusals (balance, overlap, blocked days) carry no code: final, in its words.
        // b110 (Opus): only a refusal in Frappe's own frame ([framed]: a 403, 404, 409 or 417 with `exc_type` or
        // `_server_messages`); a gateway's page, a proxy's 400/408/413 or a code-less 409 outside that frame keeps the item.
        if (code == null) return framed && (method == Attendance.SAVE_CAPTURE || method == MyHr.APPLY || method == MyHr.CANCEL)
        if (code in PASSING) return false
        // SD6: a decision refused with a code the server named is refused for good (the server rolled it back).
        if (SignedDecision.resends(method)) return code != SignedDecision.USED
        if (code == "not_allowed" || Requests.sentence(code) != null || lateRefusal(code) != null) return true
        return when (method) {
            // Attendance's own refusal falls back to the server's sentence only for a code it does not know.
            Attendance.CHECK_IN, Attendance.CHECK_OUT, Attendance.SAVE_CAPTURE -> Attendance.refusal(code, "").sentence.isNotEmpty()
            Tasks.ADD, Tasks.ACT -> Tasks.refusal(code).code != RefusalCode.UNKNOWN
            TeamRequests.REQUEST -> TeamRequests.refusal(code) != null
            // b110 (Opus): any code the server named for leave is final (its words, or the server's sentence).
            MyHr.APPLY, MyHr.CANCEL -> true
            else -> false
        }
    }

    /** OB3: the sentence its own screen gives a refusal (attendance's, tasks'); the Saver's otherwise. */
    fun refusalWords(method: String, code: String?, sentence: String, notPicture: Boolean = false): String = when {
        // R92: a kept proof that is no JPEG, PNG or WebP, refused as `bad_value` by today's server (pictures only); a
        // picture's `bad_value` keeps the normal words, as Tasks.fileRefused does.
        method == Tasks.ACT && notPicture && code == "bad_value" -> Tasks.FILE_NOT_TAKEN
        method == TeamRequests.REQUEST -> TeamRequests.refusal(code) ?: sentence
        else -> refusalWordsOf(method, code, sentence)
    }

    private fun refusalWordsOf(method: String, code: String?, sentence: String): String = when (method) {
        Attendance.CHECK_IN -> Attendance.refusal(code, sentence).sentence
        Attendance.CHECK_OUT -> Attendance.refusal(code, sentence, doing = Doing.CHECK_OUT).sentence
        Attendance.SAVE_CAPTURE -> Attendance.refusal(code, sentence, doing = Doing.MARK).sentence
        Tasks.ADD, Tasks.ACT -> lateRefusal(code) ?: Requests.sentence(code) ?: if (code == null) sentence else Tasks.refusal(code).sentence
        MyHr.APPLY, MyHr.CANCEL -> LeaveSend.refusal(code) ?: if (code == null && LeaveSend.noMethod(sentence)) LeaveSend.OFF else sentence
        ApprovedDays.CANCEL -> lateRefusal(code) ?: ApprovedDays.refusal(code) ?: sentence
        else -> lateRefusal(code) ?: sentence
    }

    /**
     * R92: the item's proof is a data URL that is no JPEG, PNG or WebP. A proof in its sealed file (the app's
     * ProofPhotos, a photo taken here or a picture chosen) is always a picture: false.
     */
    private fun proofNotPicture(item: Pending): Boolean = item.args["photo"]?.let { !Tasks.picture(it) } == true

    /** OB7: the header's value, only when [signed] and [signature] are base64url text (nothing else goes into a header). */
    fun pendingHeader(signed: String?, signature: String?): String? {
        if (signed.isNullOrEmpty() || signature.isNullOrEmpty()) return null
        val plain = { s: String -> s.all { it in 'A'..'Z' || it in 'a'..'z' || it in '0'..'9' || it == '-' || it == '_' } }
        return if (plain(signed) && plain(signature) && signed.length + signature.length < 8_000) "$signed.$signature" else null
    }

    /** I7: the document of an own check-in or check-out: the site and the day it counts for. */
    fun ownDoc(site: String, day: java.time.LocalDate): String = "own|$site|$day"

    /** I7: the document of a leave request: a new one by its request ID, an existing one by its name. */
    fun leaveDoc(name: String): String = "leave|$name"

    /** I7: the document of a task. */
    fun taskDoc(name: String): String = "task|$name"
}
