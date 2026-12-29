package com.example.erp.core

import java.time.LocalDateTime

/*
 * The project manager's and the admin's side of the phone sign-up (P82, the owner's API.md "Phone sign-up" at 91d5286,
 * contract 5ce39daadfb9): a request waits in their Inbox (`waiting`, doctype `Phone Sign-up Request`, reason
 * `verify`); its page is `detail`; the project manager confirms the identity (`confirm_identity`, the check code typed
 * from the person's phone, the document's type, the phone's list checked), the admin approves (`approve`), either
 * refuses (`refuse`, with a reason). Every decision is signed with the fingerprint and sent once per request ID. The
 * buttons are exactly the server's `actions`. These are the rules, free of Android.
 *
 * Path table (one test per row in SignupCheckTest; through the real connection in SignUpTest, on the screens in
 * AccessRequestsScreenTest):
 *
 * | #    | Way in                                                    | What happens                                                    |
 * |------|-----------------------------------------------------------|-----------------------------------------------------------------|
 * | SC1  | an Inbox row of doctype `Phone Sign-up Request`           | opens this page (not the web); its heading says what to do       |
 * | SC2  | `detail` read                                             | name, state, version and actions required; a damaged item is    |
 * |      |                                                           | unreadable, never empty; the photo only as a jpeg/png/webp data |
 * |      |                                                           | URL                                                             |
 * | SC3  | the buttons                                               | exactly the item's `actions` (confirm_identity, approve, refuse)|
 * | SC4  | confirm: the code, the document, the phone's list         | 6 digits, one of the six documents, the list ticked; otherwise  |
 * |      |                                                           | the problem is said and nothing is sent                         |
 * | SC5  | the fields of each call                                   | exactly API.md's, with `version` and `request_id`               |
 * | SC6  | the fingerprint question                                  | names the person and the decision                               |
 * | SC7  | `done`                                                    | the decision's own sentence; the list is read again             |
 * | SC7b | `approve` answered `enrolled` (P395; as the code, or as   | [ALREADY_SET_UP]: the person's phone has its key and no new     |
 * |      | the state `Enrolled` beside `done`)                       | link was made. A server without it answers as SC7               |
 * | SC8  | `check_code_wrong` refused                                | "not the code on their phone", type it again (a new request ID) |
 * | SC9  | `check_code_wrong` answered (the last allowed miss)        | the request is refused: said, the list read again               |
 * | SC10 | `busy` (409), `in_progress`, no answer                    | Try again with the same request ID                              |
 * | SC11 | `decided`, `changed`, `expired`                           | said; read it again                                             |
 * | SC12 | every other refusal code                                  | its own sentence                                                |
 * | SC13 | refuse without a reason, or one over 280 letters           | said; nothing sent; counted as the server counts (spaces run    |
 * |      |                                                           | together, signup_rules.reason): the sheet's counter, 0 / 280    |
 * | SC14 | `pending` read (AD1)                                      | each item as SC2; one damaged item makes the list unreadable,   |
 * |      |                                                           | never shorter; a time that is no server time, a yes/no that is  |
 * |      |                                                           | neither: damaged                                                |
 * | SC15 | the list's sections (AD1, the owner S-9: `pending` holds all)   | To approve (Identity confirmed), Approved, not on their phone   |
 * |      |                                                           | yet (Approved), Waiting for the identity check (Pending         |
 * |      |                                                           | identity), Re-keys (kind Re-key), Other requests (a state this  |
 * |      |                                                           | app does not know); by the server's fields, never by words;     |
 * |      |                                                           | empty sections left out; the server's order kept inside        |
 * | SC16 | a row's state and time                                    | mark and words by state and actions; "Runs out <when>", or "Has |
 * |      |                                                           | run out" once `expires_at` passed                               |
 * | SC17 | the checks before a decision (AD2)                        | who checked the identity (role), when, which document; the      |
 * |      |                                                           | reader's own check warned (`identity_by`, the owner: a user ID); a    |
 * |      |                                                           | Replacement; `number_verified` yes or no (round 8; none when    |
 * |      |                                                           | the server sends none); a re-key's reason, face and confirmer   |
 * | SC18 | the photo                                                 | kept only with `confirm_identity` in actions (the checker):     |
 * |      |                                                           | never for the admin, even when an answer carries one            |
 * | SC19 | a request opened from Access requests (AD2)               | heading by kind, actions and state; `number_verified` from the  |
 * |      |                                                           | list's item when `detail` sends none (round 8 documents it on   |
 * |      |                                                           | `pending` only); from the Inbox with neither: no line           |
 * | SC20 | a re-key with `confirm_rekey` (round 8 "The re-key" 4,    | "Confirm re-key" signed with the fingerprint: `name`, `version`,|
 * |      | b37 phase 2)                                              | `request_id` only; the straight photo kept for the confirmer;   |
 * |      |                                                           | who may confirm is said (the project manager; the line manager  |
 * |      |                                                           | or the HR Head when there is none or it waited too long)        |
 * | SC21 | `confirm_rekey` done                                      | said with the role the server recorded (`confirmer_role`)       |
 * | SC22 | `key_suspended` (403, before the version check; the owner RK-S4)| the reader's key, or at a new phone the person's: said whose    |
 * | SC23 | a new phone accepted at once, `undo` in actions (P217, S10)| "<name> moved to a new phone", "Undo possible until <when>"     |
 * |      |                                                           | (`undo_until`, wording only); the photo kept with `undo` too;   |
 * |      |                                                           | `has_photo` read when sent (P224)                               |
 * | SC24 | the Undo button                                           | whenever `undo` is in actions: the server decides the window,   |
 * |      |                                                           | never this phone's clock                                        |
 * | SC25 | Undo's reason                                             | as the server counts it (presence_rules: 5 visible to 1,000),   |
 * |      |                                                           | never cut; otherwise said and nothing sent                      |
 * | SC26 | `rekey_undo`'s fields                                     | `name`, `reason` (trimmed), `request_id` only (API.md; no       |
 * |      |                                                           | version: "never stale"); a signed decision, kept and sent again |
 * |      |                                                           | by itself (SD6)                                                 |
 * | SC27 | Undo's answers                                            | done; `undo_window_over`, `decided`, `not_allowed`, `phone_only`,|
 * |      |                                                           | `reason_needed`, `signin_service_*`, `signature_*`: own words   |
 * | SC28 | an Inbox row of a move (P230: `verify`, state Approved)    | "Moved to a new phone" (no name); opens this page as SC1; a row |
 * |      |                                                           | without `state` (the server's `waiting` sends none yet): SC1    |
 */

/**
 * One sign-up request as `detail` (or `pending`) gives it. [photo] only for the project manager while the check waits
 * (SC18). Times in the server's own time, as it sends them. [linkHanded], [numberVerified]: null when not sent.
 */
data class SignupItem(
    val name: String,
    val state: String,
    val version: String,
    val actions: Set<String>,
    val personName: String,
    val email: String?,
    val mobile: String?,
    val kind: String?,
    val requestedAt: LocalDateTime?,
    val expiresAt: LocalDateTime?,
    val checkerRole: String?,
    val photo: String?,
    val employee: String? = null,
    val employeeName: String? = null,
    val identityBy: String? = null,
    val identityAt: LocalDateTime? = null,
    val idDocument: String? = null,
    val approvedAt: LocalDateTime? = null,
    val linkHanded: Boolean? = null,
    val numberVerified: Boolean? = null,
    val rekeyReason: String? = null,
    val facePassedAt: LocalDateTime? = null,
    val rekeyConfirmerRole: String? = null,
    val rekeyConfirmedAt: LocalDateTime? = null,
    val undoUntil: LocalDateTime? = null,
    val hasPhoto: Boolean? = null,
) {
    override fun toString(): String = "SignupItem($name)" // a person's details: never printed
}

/** A decision on a sign-up request. [action] is the server's word in `actions`, [method] its call. */
enum class SignupDecision(val action: String, val method: String, val word: String) {
    CONFIRM("confirm_identity", SignupChecks.CONFIRM, "Confirm identity"),
    APPROVE("approve", SignupChecks.APPROVE, "Approve"),
    CONFIRM_REKEY("confirm_rekey", SignupChecks.CONFIRM_REKEY, "Confirm new phone"),
    UNDO("undo", SignupChecks.REKEY_UNDO, "Undo new phone"),
    REFUSE("refuse", SignupChecks.REFUSE, "Refuse"),
}

/** SC15: the sections of the Access requests list, in the design's order (words approved by the MD, 8 Dec). */
enum class RequestSection(val heading: String) {
    TO_APPROVE("To approve"),
    APPROVED("Approved, not on their phone yet"),
    WAITING("Waiting for the identity check"),
    REKEYS("New phones"),
    OTHER("Other requests"),
}

/** SC17: one line of the checks: [warning] is drawn as the warning block; [document]: the identity document's icon. */
data class CheckLine(val tone: Tone, val words: String, val warning: Boolean = false, val document: Boolean = false)

/** What the page says after a decision; [keepId]: Try again is the same request; [reread]: read the request again. */
/** [kept] (S10, SD6): a signed decision kept on the phone, sent by itself: its ID stays, and no Try again is offered. */
data class SignupSaid(val sentence: String, val done: Boolean = false, val keepId: Boolean = false, val reread: Boolean = false, val kept: Boolean = false)

object SignupChecks {
    const val DOCTYPE = "Phone Sign-up Request"
    private const val API = "erpnext_drive_integrations.phone_app.mobile_signup."
    const val PENDING = API + "pending"
    const val DETAIL = API + "detail"
    const val CONFIRM = API + "confirm_identity"
    const val APPROVE = API + "approve"
    const val REFUSE = API + "refuse"
    const val CONFIRM_REKEY = API + "confirm_rekey"
    const val REKEY_UNDO = API + "rekey_undo"

    /** SC23: the server's word for a new phone accepted at once (signup_rules.AUTO). */
    const val AUTO = "auto"

    /** The server's states (signup_rules: PENDING, CONFIRMED, APPROVED, ENROLLED) and the re-key's kind. */
    const val PENDING_IDENTITY = "Pending identity"
    const val CONFIRMED = "Identity confirmed"
    const val APPROVED = "Approved"
    const val ENROLLED = "Enrolled"
    const val REKEY = "Re-key"
    const val REPLACEMENT = "Replacement"

    /** The documents a project manager may check (API.md); the type only, never the number. */
    val DOCUMENTS = listOf("Aadhaar", "PAN card", "Driving licence", "Voter ID", "Passport", "Company ID card")
    const val REASON_MAX = 280

    /** SC1. */
    fun isSignup(item: WaitingItem): Boolean = item.doctype == DOCTYPE

    /** SC1; SC28: a move told to its confirmers (P230: reason `verify`, state Approved) is worded as its page. */
    fun heading(item: WaitingItem): String = when {
        item.reason != "verify" -> "Phone sign-up waiting"
        item.state == APPROVED -> "Moved to a new phone"
        else -> "Phone sign-up to check"
    }

    /** SC19: a request's page heading, by the server's fields. */
    fun heading(item: SignupItem): String = when {
        "undo" in item.actions -> "Moved to a new phone"
        item.kind == REKEY -> "New phone request"
        "confirm_identity" in item.actions -> "Phone sign-up to check"
        item.state == CONFIRMED -> if ("approve" in item.actions) "Phone sign-up to approve" else "Phone sign-up waiting for the admin"
        item.state == APPROVED -> "Phone sign-up approved"
        item.state == PENDING_IDENTITY -> "Phone sign-up waiting for the identity check"
        else -> "Phone sign-up waiting"
    }

    /** SC19: [detail] with the list's `number_verified` when it sends none itself; [listed] only when it is the same request. */
    fun withList(detail: SignupItem, listed: SignupItem?): SignupItem =
        if (detail.numberVerified == null && listed?.name == detail.name) detail.copy(numberVerified = listed.numberVerified) else detail

    private fun Map<*, *>.text(key: String): String? = (this[key] as? String)?.trim()?.takeIf { it.isNotEmpty() }

    /**
     * SC2, SC14, SC18: one item as plain values (lists may come as a list or as JSON text already read by the app; a
     * yes/no as `true`/`false` or as those words). A time that is not a server time, or a yes/no that is neither, makes
     * the item unreadable. The photo is kept only for the one who checks the identity.
     */
    fun item(row: Map<*, *>?): SignupItem? {
        row ?: return null
        val name = row.text("name") ?: return null
        val state = row.text("state") ?: return null
        val version = row.text("version") ?: return null
        val actions = (row["actions"] as? List<*>)?.map { it as? String ?: return null }?.toSet() ?: return null
        val person = row.text("person_name") ?: listOfNotNull(row.text("first_name"), row.text("surname")).joinToString(" ").ifEmpty { return null }
        val photo = row.text("photo")?.takeIf { p -> ("confirm_identity" in actions || "confirm_rekey" in actions || "undo" in actions) && listOf("data:image/jpeg;base64,", "data:image/png;base64,", "data:image/webp;base64,").any { p.startsWith(it) } }
        val times = listOf("requested_at", "expires_at", "identity_at", "approved_at", "face_passed_at", "rekey_confirmed_at", "undo_until").associateWith { key ->
            row.text(key)?.let { Attendance.time(it) ?: return null }
        }
        val flags = listOf("link_handed", "number_verified", "has_photo").associateWith { key ->
            when (row[key]) {
                null -> null
                true, "true" -> true
                false, "false" -> false
                else -> return null
            }
        }
        return SignupItem(
            name, state, version, actions, person, row.text("email"), row.text("mobile"), row.text("kind"), times["requested_at"], times["expires_at"], row.text("checker_role"), photo,
            employee = row.text("employee"), employeeName = row.text("employee_name"), identityBy = row.text("identity_by"), identityAt = times["identity_at"],
            idDocument = row.text("id_document"), approvedAt = times["approved_at"], linkHanded = flags["link_handed"], numberVerified = flags["number_verified"],
            rekeyReason = row.text("rekey_reason"), facePassedAt = times["face_passed_at"], rekeyConfirmerRole = row.text("rekey_confirmer_role"),
            rekeyConfirmedAt = times["rekey_confirmed_at"], undoUntil = times["undo_until"], hasPhoto = flags["has_photo"],
        )
    }

    /** SC14: `pending`'s `items`; null when the list or any one item cannot be read (never a shorter list). */
    fun pending(value: Any?): List<SignupItem>? = (value as? List<*>)?.map { item(it as? Map<*, *>) ?: return null }

    /** SC15: the item's section, by the server's fields. */
    fun section(item: SignupItem): RequestSection = when {
        item.kind == REKEY -> RequestSection.REKEYS
        item.state == CONFIRMED -> RequestSection.TO_APPROVE
        item.state == APPROVED -> RequestSection.APPROVED
        item.state == PENDING_IDENTITY -> RequestSection.WAITING
        else -> RequestSection.OTHER
    }

    /** SC15: the sections that have items, in order, each in the server's order. */
    fun sections(items: List<SignupItem>): List<Pair<RequestSection, List<SignupItem>>> =
        RequestSection.entries.mapNotNull { section -> items.filter { section(it) == section }.takeIf { it.isNotEmpty() }?.let { section to it } }

    /**
     * The admin's start page (owner, 22 December 2026): only what this admin must approve now. Not one approved already (its
     * `approve` makes a new link), one that waits for the identity check, one another admin approves, or a new phone.
     */
    fun toApproveNow(item: SignupItem): Boolean = item.state == CONFIRMED && "approve" in item.actions

    /** SC16: the item's state as a mark's tone and words. */
    fun status(item: SignupItem): Pair<Tone, String> = when {
        "undo" in item.actions -> Tone.CARE to "Moved to a new phone"
        item.kind == REKEY -> Tone.CARE to "New phone check"
        toApproveNow(item) -> Tone.GOOD to "Identity checked, waiting for you"
        item.state == CONFIRMED -> Tone.CARE to "Another admin approves"
        item.state == APPROVED -> Tone.WAITING to "Approved"
        item.state == PENDING_IDENTITY -> Tone.WAITING to "Waiting"
        else -> Tone.PLAIN to item.state
    }

    /** SC16: how long it stays open; the first value: it has run out. Null when the server gave no end. */
    fun timeLeft(item: SignupItem, now: LocalDateTime): Pair<Boolean, String>? = if ("undo" in item.actions) undoLeft(item) else item.expiresAt?.let { end ->
        if (end.isAfter(now)) false to "Runs out ${Format.inSentence(end, now)}" else true to "Has run out"
    }

    /**
     * SC23: until when the new phone may be undone, in words (`undo_until`); null without it. Never judged by this phone's
     * clock: while the server lists `undo` the window is open (SC24).
     */
    fun undoLeft(item: SignupItem): Pair<Boolean, String>? =
        item.undoUntil?.let { end -> false to "Undo possible until ${Format.time(end)}, ${Format.date(end.toLocalDate())}" }

    /** The list's count in words for More (never a bare number). */
    fun waitingWords(count: Int): String = if (count == 0) "None" else "$count waiting"

    private val KNOWN_ROLES = setOf("project_manager", "hr_head", "line_manager")

    /** Who checked or confirmed, by the role the server names; never their user ID. */
    fun roleWords(role: String?): String = when (role) {
        "project_manager" -> "the project manager"
        "hr_head" -> "the HR Head"
        "line_manager" -> "the line manager"
        else -> "the checker"
    }

    /** The kind as the person reads it: the server's `Re-key` is a "New phone" (MD, 8 Dec); others as sent. */
    fun kindWords(kind: String): String = if (kind == REKEY) "New phone" else kind

    /** The re-key's reason in the server's own words (signup_rules.REKEY_REASONS); one it does not list as sent. */
    private fun rekeyWords(reason: String): String = when (reason) {
        "fingerprint_added" -> "A fingerprint was added"
        "new_phone" -> "A new phone"
        "lost_key" -> "A lost key"
        else -> reason
    }

    /** SC17: the checks done, as lines, for the one reading ([me], `bootstrap.user`; null: not known, nothing is claimed). */
    fun checklist(item: SignupItem, me: String?, now: LocalDateTime): List<CheckLine> = buildList {
        item.identityAt?.let { at ->
            add(CheckLine(Tone.GOOD, "Identity checked by ${roleWords(item.checkerRole)} (${Format.inSentence(at, now)})." + (item.idDocument?.let { " Document seen: $it." } ?: ""), document = true))
        }
        if (item.kind != REKEY && me != null && item.identityBy == me) add(CheckLine(Tone.CARE, "You confirmed this person's identity, so another admin approves.", warning = true))
        if (item.kind == REPLACEMENT) add(CheckLine(Tone.PLAIN, "Kind: Replacement. Their old app key stops when the new one is made."))
        item.numberVerified?.let { add(if (it) CheckLine(Tone.GOOD, "Their number is verified.") else CheckLine(Tone.CARE, "Their number is not verified yet.")) }
        if (item.kind != REKEY && item.employee != null) add(CheckLine(Tone.GOOD, "Mail and mobile matched one person on record."))
        if ("undo" in item.actions) add(CheckLine(Tone.GOOD, "${item.personName} moved to a new phone. Their passkey sign-in and face check passed, so it was accepted at once."))
        if (item.kind == REKEY) {
            item.rekeyReason?.let { add(CheckLine(Tone.PLAIN, "Reason: ${rekeyWords(it)}.")) }
            item.facePassedAt?.let { add(CheckLine(Tone.GOOD, "Face check passed (${Format.inSentence(it, now)}).")) }
            item.rekeyConfirmedAt?.let { add(CheckLine(Tone.GOOD, if (item.rekeyConfirmerRole == AUTO) "Accepted at once (${Format.inSentence(it, now)})." else "Confirmed by ${roleWords(item.rekeyConfirmerRole)} (${Format.inSentence(it, now)}).")) }
            if (item.rekeyConfirmedAt == null) add(CheckLine(Tone.PLAIN, WHO_CONFIRMS))
        }
    }

    /** The request's history (label, value), what the server sent of it. */
    fun history(item: SignupItem, now: LocalDateTime): List<Pair<String, String>> = buildList {
        item.requestedAt?.let { add("Requested at" to Format.dateTime(it, now)) }
        item.identityAt?.let { add("Identity checked at" to Format.dateTime(it, now)) }
        item.approvedAt?.let { add("Approved at" to Format.dateTime(it, now)) }
        if (item.state == APPROVED) item.linkHanded?.let { add("Link handed" to if (it) "Yes" else "No") }
    }

    /** SC13: the reason's length as the server counts it: the words with one space between them. */
    fun reasonLength(reason: String): Int {
        var count = 0
        var gap = false
        for (c in reason.trim()) {
            if (c.isWhitespace()) {
                gap = true
            } else {
                if (gap) count++
                gap = false
                count++
            }
        }
        return count
    }

    /** SC3: the decisions this person may make on it, in the page's order. */
    fun choices(item: SignupItem): List<SignupDecision> = SignupDecision.entries.filter { it.action in item.actions }

    /** SC4, SC13: the problem with what was typed, or null. */
    fun problem(decision: SignupDecision, code: String, document: String?, listSeen: Boolean, reason: String): String? = when (decision) {
        SignupDecision.CONFIRM -> when {
            code.trim().length != 6 || !code.trim().all { it in '0'..'9' } -> "Type the 6 digits shown on the person's phone."
            document !in DOCUMENTS -> "Choose the original document you checked."
            !listSeen -> "Check the phone's fingerprints and faces with the person first, and tick that only theirs are left."
            else -> null
        }
        SignupDecision.APPROVE, SignupDecision.CONFIRM_REKEY -> null
        SignupDecision.UNDO -> Presence.reasonProblem(reason)
        SignupDecision.REFUSE -> when {
            reasonLength(reason) == 0 -> "Say why the request is refused."
            reasonLength(reason) > REASON_MAX -> "Say it in at most $REASON_MAX letters."
            else -> null
        }
    }

    /** SC5: the call's fields, exactly API.md's. */
    fun args(decision: SignupDecision, item: SignupItem, code: String, document: String?, reason: String, requestId: String): Map<String, String?> = when (decision) {
        SignupDecision.CONFIRM -> linkedMapOf(
            "name" to item.name, "check_code" to code.trim(), "id_document" to document, "phone_list_seen" to "1", "version" to item.version, "request_id" to requestId,
        )
        SignupDecision.APPROVE, SignupDecision.CONFIRM_REKEY -> linkedMapOf("name" to item.name, "version" to item.version, "request_id" to requestId)
        SignupDecision.REFUSE -> linkedMapOf("name" to item.name, "reason" to reason.trim(), "version" to item.version, "request_id" to requestId)
        SignupDecision.UNDO -> linkedMapOf("name" to item.name, "reason" to reason.trim(), "request_id" to requestId)
    }

    /** The key a decision's request ID is kept under: the same content is the same request (Try again). */
    fun idKey(decision: SignupDecision, item: SignupItem, code: String, document: String?, reason: String): String =
        listOf("signup", item.name, item.version, decision.action, code.trim(), document.orEmpty(), reason.trim()).joinToString("\u0000")

    /** SC6. */
    fun question(decision: SignupDecision, item: SignupItem, document: String?, appName: String): String = when (decision) {
        SignupDecision.CONFIRM -> "Confirm that you met ${item.personName} in person, checked their original ${document ?: "document"}, and that only their fingerprints and face are on their phone."
        SignupDecision.APPROVE -> "Approve $appName for ${item.personName} on the phone they asked from."
        SignupDecision.CONFIRM_REKEY -> "Confirm the new key for ${item.personName}: you spoke with them and they asked for it. Their face matched the face registered for them."
        SignupDecision.REFUSE -> "Refuse the phone sign-up of ${item.personName}."
        SignupDecision.UNDO -> "Undo the new phone of ${item.personName}. Its key is removed and they are signed out everywhere."
    }

    /** SC23: said above "Undo new phone". */
    const val UNDO_WHAT = "Undo only if this move was not theirs. Their new phone stops working, they are signed out, and HR is told. Their old phone does not come back."

    /** SD6 for an Undo: kept with its signature and sent by itself. */
    const val UNDO_KEPT = "Undo saved on this phone. It will send by itself."

    /**
     * R16 (MD, 13 Dec: no web pointer): the request was read again and the server gives this person no action on it now:
     * someone else decides it, or it was decided meanwhile. "Read it again" reads `detail` once more.
     */
    const val NOTHING_FOR_YOU = "Nothing waits for you on this request now: someone else decides it, or it was decided meanwhile. Read it again to see the latest."

    /** SC20: who may confirm a re-key (round 8 "The re-key" 4), said on its page until it is confirmed. */
    const val WHO_CONFIRMS = "Their project manager confirms. If they have none, or the project manager does not answer in time, their line manager or the HR Head confirms."

    /** SC20: said above "Confirm re-key"; fits a call and a meeting alike. */
    const val SPEAK_FIRST = "Confirm only after you have talked to this person."

    /** SC7b, P395 (agreed: owner, 25 December 2026). */
    const val ALREADY_SET_UP = "This person's phone is set up already. Nothing more to do."

    /**
     * SC7 to SC12, SC21, SC22: what an answer means. [code] is the refusal's code, or the answered `code` of a saved call;
     * [role]: a confirmed re-key's `confirmer_role`; [state]: the request's state in a saved call's answer (SC7b).
     */
    fun said(decision: SignupDecision, outcome: Outcome, code: String?, fallback: String, role: String? = null, state: String? = null): SignupSaid {
        if (outcome == Outcome.SAVED || outcome == Outcome.STORED_DIFFERENTLY) return when (code) {
            "check_code_wrong" -> SignupSaid("That was the last wrong code allowed, so the request is refused. The person asks again from their phone.", done = true, reread = true)
            // Stored differently: the Saver's own warning ("...Please check it."), never a plain "done" sentence.
            else -> SignupSaid(
                if (outcome == Outcome.STORED_DIFFERENTLY) fallback else when (decision) {
                    SignupDecision.CONFIRM -> "Identity confirmed. An admin approves next."
                    SignupDecision.APPROVE -> if (code == "enrolled" || state == ENROLLED) ALREADY_SET_UP else "Approved. The person's phone makes its key the next time the app is open."
                    // A role the app does not know: no "as ..." part (never "as checker").
                    SignupDecision.CONFIRM_REKEY -> "You confirmed the new phone" +
                        (role?.takeIf { it in KNOWN_ROLES }?.let { " as ${roleWords(it).removePrefix("the ")}" } ?: "") + "."
                    SignupDecision.REFUSE -> "Refused. The person is told."
                    SignupDecision.UNDO -> "Undo sent. The new phone is stopped and the person is signed out. HR is told."
                },
                done = true, reread = true,
            )
        }
        if (decision == SignupDecision.UNDO) when (code) {
            "undo_window_over" -> return SignupSaid("The time to undo this new phone is over. HR can still stop their key.", reread = true)
            "decided" -> return SignupSaid("This new phone was undone already, or it moved on. Read it again.", reread = true)
            "not_allowed" -> return SignupSaid("You cannot undo this new phone. Their project manager, line manager or the HR Head can.")
            "reason_needed" -> return SignupSaid(Presence.REASON_SHORT)
            // Not sent again by itself (cleanup 3.70): the person opens it again and undoes once more, with a new fingerprint.
            "signin_service_error" -> return SignupSaid("The login service did not answer, so the new phone was not undone yet. Open it again and undo once more.", reread = true)
            "signin_service_not_configured" -> return SignupSaid("The login service is not set up for this. Tell the operator. Nothing was undone.")
        }
        return when (code) {
            "busy", "in_progress" -> SignupSaid("Nothing was done yet: the company system was busy with this request. Tap Try again: it is the same request, so it is done once.", keepId = true)
            "check_code_wrong" -> SignupSaid("That is not the code on the person's phone. Read it again from their screen and type it again.")
            "decided" -> SignupSaid("This request was decided already, or it moved on. Read it again.", reread = true)
            "changed" -> SignupSaid("This request changed since you opened it. Read it again.", reread = true)
            "expired" -> SignupSaid("This request waited too long and has run out. The person asks again.", reread = true)
            "person_inactive" -> SignupSaid("This person left or their account is switched off, so nothing was done.")
            "own_request" -> SignupSaid("This is your own request. Someone else decides it.")
            "not_allowed" -> SignupSaid(
                if (decision == SignupDecision.CONFIRM_REKEY) "You cannot confirm this new phone. $WHO_CONFIRMS"
                else "This request is not for you to decide.",
            )
            // SC22: at a new phone a 403 is the key of the person asking, said by the server's sentence; one's own key comes as a 401.
            "key_suspended" -> SignupSaid(fallback.takeIf { decision == SignupDecision.CONFIRM_REKEY && outcome == Outcome.NOT_ALLOWED && ' ' in it.trim() } ?: OtherApprovals.KEY_SUSPENDED)
            "phone_only" -> SignupSaid("Do this in the app on your key phone. Nothing was decided.")
            "not_found" -> SignupSaid("This request is no longer there.", reread = true)
            "id_document_needed" -> SignupSaid("Choose the original document you checked.")
            "phone_list_needed" -> SignupSaid("Tick that the phone's fingerprints and faces were checked.")
            "reason_needed" -> SignupSaid("Say why the request is refused.")
            "version_needed" -> SignupSaid("This copy of the app sent the decision without the request's version. Update the app.")
            "second_approver_needed" -> SignupSaid("You confirmed this person's identity, so another admin approves.")
            "no_erp_user" -> SignupSaid("The person has no user in the company system yet. Make it with their full mail address, then approve.")
            "account_changed" -> SignupSaid("The person's account is not the one fixed at the identity check. Ask the admin to check it.")
            "no_signin_account" -> SignupSaid("The person has no account in the login service yet. Add it there first, then approve.")
            "signin_admin_account" -> SignupSaid("The person is a sign-in administrator: their key is issued by a sign-in administrator, not here.")
            "signin_service_not_configured" -> SignupSaid("The login service is not set up for phone sign-up. Tell the operator. Nothing was approved.")
            "signin_service_error" -> SignupSaid("The login service did not answer or refused. Nothing was approved. Try again later.")
            "not_available" -> SignupSaid("Phone sign-up is switched off in the company system.")
            null -> SignupSaid(fallback, keepId = outcome == Outcome.NO_CONNECTION || outcome == Outcome.SERVER_FAILED)
            else -> Requests.sentence(code)?.let { SignupSaid(it, keepId = code == "in_progress") } ?: SignedDecision.sentence(code)?.let { SignupSaid(it) }
                ?: SignupSaid("The company system did not take this. Ask your admin.")
        }
    }
}
