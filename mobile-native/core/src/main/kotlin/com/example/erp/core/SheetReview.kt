package com.example.erp.core

/**
 * A whole attendance sheet decided in one signed step (`review_many`, API.md "review and review_many"; b72; P315,
 * owner and MD 20 Dec 2026 on #225: each worker approved or rejected in the same step).
 *
 * Read live with `approvals` for one site, never from a kept copy. Signed and sent, its answer lost or without signal, it
 * is kept and sent again by itself (core `SignedDecision` SD6), but not for hours like a decision on one entry: the call
 * names no single document, so the server carries it out only within `decision_signature_seconds` of the fingerprint (120
 * by default). After that it is never sent again (SD22): the app only asks `request_status` and says what became of it: done
 * by its results (S16), "Your change was not made: ..." when that is certain, or that it could not be checked. One request ID per sheet as the person saw it, so a resend is carried out once. Behaviour follows the server's `code` and `rule`, never its sentence.
 *
 * Path table (one test each in SheetReviewTest):
 * | Row | Case                                                    | Rule                                                         |
 * |-----|---------------------------------------------------------|--------------------------------------------------------------|
 * | S1  | `approvals` rows                                        | read as the entry page is; a damaged row: the sheet is damaged |
 * | S2  | rows I may not decide, or without a revision            | shown, never counted, never sent                             |
 * | S3  | the call (P315)                                         | names as {name, revision, decision}, no decision at the top  |
 * |     |                                                         | (an older server refuses the whole call: nothing decided)    |
 * | S4  | the same sheet again                                    | the same ID key; another revision, entry or choice: another  |
 * | S5  | all done                                                | each `done` is its decision; the summary counts both         |
 * | S6  | partial                                                 | per entry: done, or its refusal in plain words               |
 * | S7  | every refusal code and rule                             | `changed`, `not_allowed`, `refused` with `rule`; unknown too |
 * | S8  | no connection, lost answer, refusal at the top          | nothing claimed; a lost answer keeps the ID                  |
 * | S9  | a 2xx answer without a readable list, or entries missing | each sent entry without a result: "cannot tell"; never OK   |
 * | S10 | the warnings                                            | the entry page's own list; a field `approvals` lacks: not known |
 * | S11 | the sheet not read                                      | no connection, not allowed, damaged, refused: each its own words |
 * | S12 | the groups (P315, P332)                                 | ready: approved unless rejected; warned: Reject here, approved |
 * |     |                                                         | only on its own page, never sent as an approval; zones,      |
 * |     |                                                         | check-out away, warnings not known: own page                 |
 * | S13 | P215 (S8): `skipped: true` or `review_one_by_one`       | "Approve this one on its own", kept with its Open button;    |
 * |     |                                                         | never counted as refused or approved; the zone words only     |
 * |     |                                                         | P332: only when `warnings` is outside_zones alone |
 * | S14 | a known server without zones omits `outside_zones`      | not a missing warning; a zones or unknown server stays strict |
 * | S15 | a full answer ([MOST] rows; R14)                        | [MORE_WAIT] above the sheet; after deciding, read it again    |
 * | S16 | P319: a kept sheet the outbox sent, or that had arrived | [told], by each entry's own decision: "Approval sent." only  |
 * |     |                                                         | when every entry was approved; with a Reject in it the counts |
 * |     |                                                         | ("Done: ..."); else how many were not changed (P315), or that |
 * |     |                                                         | the app cannot tell                                          |
 * | S17 | P319: a lost answer the page finds had arrived          | [firstAnswer]: the results per entry, as if it had come       |
 * | S18 | a Reject is kept by entry name and revision             | it stays when the sheet is read again (a worker's own page    |
 * |     |                                                         | opened and left); the entry changed since: never approved in |
 * |     |                                                         | the step, [Approvals.CHANGED] on its row, rejected again or   |
 * |     |                                                         | decided on its own page                                      |
 * | S19 | entries left out of the step for their own page         | said in the answer with their Open button: the site is not   |
 * |     |                                                         | finished; a changed Reject says [Approvals.CHANGED] there,   |
 * |     |                                                         | never "approve", and counts as not decided                   |
 * | S20 | a rejected entry is no longer in the list               | someone else decided it: the worker's name and               |
 * |     |                                                         | [Approvals.CHANGED]; not said when the person's own decision |
 * |     |                                                         | settled it or may have (kept, no clear answer; a refused one |
 * |     |                                                         | settled nothing), at any later reading, nor under a full     |
 * |     |                                                         | answer (S15), where it may wait                              |
 * | S21 | a worker decided, or perhaps, on the own page            | with or without a Reject chosen before: that no longer       |
 * |     | ([ON_OWN_PAGE]), still in the list                      | counts, and the step never approves the worker: decided alone |
 * |     |                                                         | again or rejected again; not in the step at all while the    |
 * |     |                                                         | outbox keeps that decision, nor any worker of the site while |
 * |     |                                                         | it keeps the site's whole step (the sheet)                   |
 * | S22 | the look rule (owner, 20 Dec 2026)                      | sent only once the list was seen to its end; the reason in   |
 * |     |                                                         | words while it waits                                         |
 * | S23 | the fingerprint question                                | the site, both counts, each rejected worker (3, then "and N  |
 * |     |                                                         | more")                                                       |
 */
object SheetReview {
    const val APPROVALS = "erpnext_drive_integrations.custom_hr.api.approvals"
    const val METHOD = "erpnext_drive_integrations.custom_hr.api.review_many"

    /** The server takes at most this many in one call (`selection_size`); `approvals` answers at most as many. */
    const val MOST = 200

    /**
     * The fields the entry page's warnings ([Approvals.cautions]) are read from. `approvals` sends all of them since
     * P313 (20 Dec 2026); from an older server an entry without one has warnings that are not known.
     */
    val WARNING_FIELDS = listOf(
        "verification_flagged", "location_missing", "face_chosen_by", "hand_photo_check", "captured_by_removed",
        "other_team_mark", "outside_fence", "checkout_outside_fence", "outside_zones",
    )

    /**
     * One row of `approvals`, read as the entry page is. [warningsKnown]: every field of [WARNING_FIELDS] was sent.
     * [hasPhoto]: the row's `has_photo` flag (P315; no thumbnails), or the entry's own `photo`.
     */
    data class Row(val page: EntryPage, val warningsKnown: Boolean, val hasPhoto: Boolean = page.hasPhoto) {
        val name get() = page.name
        val revision get() = page.revision
    }

    /**
     * One entry's answer: [done] by the server's `code`; [told] false when no readable answer came for it; [onItsOwn]
     * (S13): the server left it out of the batch, to be approved on its own page. [opens]: it has its Open button.
     */
    data class Result(
        val name: String, val done: Boolean, val sentence: String, val told: Boolean = true, val onItsOwn: Boolean = false,
        val verdict: Verdict = Verdict.APPROVE, val opens: Boolean = onItsOwn,
    )

    /** S12: where a row stands on the sheet. */
    enum class Group { WARNED, READY, OWN_PAGE, NOT_MINE }

    /** The sheet as read: [rows], or [trouble] in words; [again] when reading again by itself may help. */
    data class Read(val rows: List<Row>?, val trouble: String? = null, val again: Boolean = false)

    const val NO_CONNECTION = "No connection, or the company system did not answer. Nothing could be read."
    const val NOT_ALLOWED = "You may not see this site's sheet. Nothing was decided."
    const val DAMAGED = "The sheet came back damaged, so it is not shown. Nothing was decided."
    const val NOT_GIVEN = "The company system did not give the sheet. Nothing was decided."
    const val WARNINGS_NOT_KNOWN = "Its warnings could not all be read. Open it on its own to see them."
    const val NOT_TOLD = "No answer came for this one, so the app cannot tell whether it was approved. Read the sheet again."
    /** The same for a worker chosen to be rejected (the owner's agent, 20 Dec 2026; agreed: owner, 24 December 2026). */
    const val NOT_TOLD_REJECTED = "No answer came for this one, so the app cannot tell whether it was rejected. Read the sheet again."
    /** The server refused a list with workers of another site (`mixed_sites`); the owner's agent's words, agreed: owner, 24 December 2026. */
    const val MIXED_SITES = "This list has workers from another site. Nothing was sent. Read the sheet again."
    /** One worker moved to another site after the list was checked (`mixed_sites` on the entry); agreed: owner, 24 December 2026. */
    const val MOVED_SITE = "This worker moved to another site. Nothing was decided for this worker. Read the sheet again."

    /** P315: servers that take a decision per entry and check `site` (0d1b73eaf3e8 on; 43c4b34fe2cb had no site check); an unknown, newer one is tried. */
    val CONTRACTS = setOf("0d1b73eaf3e8", "e793d4c20318", "670cb2b9816b", "af5aaa1d110a", "fc477f994ced", "adeba4b6ab75", "f23f9c9640d5", "5d0e217dae26", "dae1d1feaab7", "2e05b45a4edb", "0bdd580b3682", "df1c4ee31634", "0782269b987a", "fa5cc7eaf751", "21a43dea1f24", "602210afa813", "0481f82df58f", "e47a0cfbdc69", "bf3c7d35401e", "79986fef5eff", "4bddd07f33ff")

    /** The one-step sheet is offered only to a server that takes it; an older one keeps each entry's own page. */
    fun served(contract: String?): Boolean = contract != null && contract !in SignIn.KNOWN_CONTRACTS - CONTRACTS

    private fun notTold(verdict: Verdict) = if (verdict == Verdict.REJECT) NOT_TOLD_REJECTED else NOT_TOLD
    const val ON_ITS_OWN = "Approve this one on its own: it is outside every zone of the site."
    const val ON_ITS_OWN_PLAIN = "Approve this one on its own."

    /**
     * S15 (R14, MD 13 Dec: never "open it on the web"): `approvals` answers at most [MOST] and has no paging, so a full
     * answer may not be the whole sheet. Every entry shown is decided as shown; the rest come with the next reading.
     */
    const val MORE_WAIT = "Decide these 200 first. The rest come next."

    /** S22: the button waits until the list was seen to its end (a list that fits on the screen counts as seen). */
    const val SCROLL_FIRST = "Scroll to the end to see everyone first."

    /** Above the bar while a worker will be rejected. */
    const val REJECT_FINAL = "A rejected day cannot be changed later. HR is told about each one."

    /** Under the fingerprint's own reason when it was cancelled or failed. */
    const val CHOICES_KEPT = "Nothing was sent. Your choices are kept."

    /** S15: the answer was full, so more may wait. */
    fun mayHaveMore(rows: List<Row>): Boolean = rows.size >= MOST

    /**
     * S1: `approvals`' rows; null when the answer or any row cannot be read. [zones] false (a known server without S8,
     * [Zones.zonesServer]): `outside_zones` is not one of its fields, so its absence leaves the warnings known.
     */
    fun rows(answer: Any?, zones: Boolean = true): List<Row>? {
        val fields = if (zones) WARNING_FIELDS else WARNING_FIELDS - "outside_zones"
        return (answer as? List<*>)?.map { r ->
            val row = (r as? Map<*, *>)?.entries?.associate { it.key.toString() to it.value } ?: return null
            val page = Attendance.entryPage(row) ?: return null
            Row(page, fields.all { it in row }, page.hasPhoto || yes(row["has_photo"]))
        }
    }

    /** S11: what was read, from `approvals`' reply and its `value` (already read as a list). */
    fun read(reply: Reply, value: Any?, zones: Boolean = true): Read = when {
        reply is Reply.Unsafe -> Read(null, reply.sentence)
        reply is Reply.NoConnection -> Read(null, NO_CONNECTION, again = true)
        reply !is Reply.Answer -> Read(null, NO_CONNECTION, again = true)
        reply.status == 403 -> Read(null, NOT_ALLOWED)
        reply.status in 500..599 -> Read(null, NO_CONNECTION, again = true)
        reply.status !in 200..299 -> Read(null, NOT_GIVEN)
        else -> rows(value, zones)?.let { Read(it) } ?: Read(null, DAMAGED)
    }

    /** S10: the entry page's warnings, and that some could not be read. */
    fun warnings(row: Row, sites: List<TeamSite>): List<String> = Approvals.cautions(row.page, sites) + listOfNotNull(WARNINGS_NOT_KNOWN.takeUnless { row.warningsKnown })

    /**
     * S21: stands for a Reject's revision once the worker was decided on the own page (done, kept, or perhaps done): no
     * entry has it, so the row is neither rejected nor approved in the step, and it is not told as changed.
     */
    const val ON_OWN_PAGE = -1

    /**
     * S18: a Reject was chosen for this row and no longer counts: the entry changed since ([rejected]: entry name to the
     * revision it was chosen on), or it can no longer be rejected here. Said on the row, never dropped without a word.
     */
    fun changed(row: Row, sites: List<TeamSite>, rejected: Map<String, Int>): Boolean =
        rejected[row.name]?.takeIf { it != ON_OWN_PAGE }?.let { it != row.revision || group(row, sites) in setOf(Group.OWN_PAGE, Group.NOT_MINE) } ?: false

    /**
     * S20: the Rejects ([waiting]: entry name to the worker's name) whose entry the sheet no longer has, so it no longer
     * waits; under a full answer it may only stand further down (S15).
     */
    fun gone(rows: List<Row>, waiting: Map<String, String>): Map<String, String> =
        if (mayHaveMore(rows)) emptyMap() else waiting - rows.map { it.name }.toSet()

    /** S2: the rows I may decide, each with the revision I saw, at most [MOST]. */
    fun mine(rows: List<Row>): List<Row> = rows.filter { it.page.canReview && it.revision != null }.distinctBy { it.name }.take(MOST)

    /**
     * S12: a ready row is approved unless rejected. The server approves an entry with any warning only on its own (P215,
     * P313, P332): a warned row may be rejected here and is approved on its own page; an entry outside every zone, checked
     * out away from the site, or whose warnings are not all known is only opened there. S18: one rejected on another
     * revision ([rejected]) is looked at again like a warned one, so a Reject never turns into an approval.
     */
    fun group(row: Row, sites: List<TeamSite>, rejected: Map<String, Int> = emptyMap()): Group = when {
        !row.page.canReview || row.revision == null -> Group.NOT_MINE
        !row.warningsKnown || row.page.outsideZones || row.page.checkoutOutsideFence -> Group.OWN_PAGE
        warnings(row, sites).isNotEmpty() || (rejected[row.name] ?: row.revision) != row.revision -> Group.WARNED
        else -> Group.READY
    }

    /** S12, S18: what the step does with this row: Reject when chosen on this revision, else Approve only when ready; null: not sent. */
    fun choice(row: Row, sites: List<TeamSite>, rejected: Map<String, Int>): Verdict? = when (val g = group(row, sites, rejected)) {
        Group.READY, Group.WARNED -> if (rejected[row.name] == row.revision) Verdict.REJECT else Verdict.APPROVE.takeIf { g == Group.READY }
        else -> null
    }

    /** S12: what the step sends: each ready row (Approve unless rejected) and each warned row rejected; a warning is never approved here. */
    fun decided(rows: List<Row>, sites: List<TeamSite>, rejected: Map<String, Int>): List<Pair<Row, Verdict>> =
        mine(rows).mapNotNull { r -> choice(r, sites, rejected)?.let { r to it } }

    /** S19: the rows I may decide that the step did not send ([sent]): each still waits; a changed Reject (S18) is never told as an approval. */
    fun leftAlone(rows: List<Row>, sent: Collection<String>, sites: List<TeamSite>, rejected: Map<String, Int>): List<Result> =
        mine(rows).filter { it.name !in sent }.map {
            if (changed(it, sites, rejected)) Result(it.name, false, Approvals.CHANGED, verdict = Verdict.REJECT, opens = true)
            else Result(it.name, false, ON_ITS_OWN_PLAIN, onItsOwn = true)
        }

    /** S22: why the button waits, in words; null when it may be used. */
    fun waits(seenEnd: Boolean): String? = SCROLL_FIRST.takeIf { !seenEnd }

    /** The main button's words. */
    fun button(approve: Int, reject: Int): String = when {
        reject == 0 -> "Approve $approve with your fingerprint"
        approve == 0 -> "Reject $reject with your fingerprint"
        else -> "Approve $approve, reject $reject, with your fingerprint"
    }

    /** S23: what the fingerprint signs: the site, both counts and each rejected worker (3, then "and N more"). */
    fun question(site: String, approve: Int, rejected: List<String>): String {
        val names = rejected.take(3).joinToString(", ") { Inbox.short(it) } + if (rejected.size > 3) " and ${rejected.size - 3} more" else ""
        return "${Inbox.short(site)}: " + listOfNotNull(
            "approve $approve".takeIf { approve > 0 },
            "reject ${rejected.size} ($names)".takeIf { rejected.isNotEmpty() },
        ).joinToString(", ")
    }

    /** S3: the call's fields: a decision per entry, none at the top (an older server then refuses it all). */
    fun args(decided: List<Pair<Row, Verdict>>, requestId: String, site: String): Map<String, String?> = mapOf(
        "names" to decided.joinToString(",", "[", "]") { (r, v) -> Attendance.json(mapOf("name" to r.name, "revision" to r.revision, "decision" to v.server)) },
        "request_id" to requestId,
        // The server refuses the whole list when an entry is of another site (`mixed_sites`).
        "site" to site,
    )

    /** S4: which request ID a retry uses: one per site and exactly these entries at these revisions with these choices. */
    fun idKey(site: String, decided: List<Pair<Row, Verdict>>): String =
        (listOf("review_many", site) + decided.map { (r, v) -> "${r.name}@${r.revision}:${v.server}" }.sorted()).joinToString("\n")

    /** S5 to S7, S9: one result per entry [sent]; an entry the answer does not tell about (or cannot be read) is not told. */
    fun results(answer: Any?, sent: List<Pair<String, Verdict>>): List<Result> {
        val verdicts = sent.toMap()
        val told = HashMap<String, Result>()
        for (r in answer as? List<*> ?: emptyList<Any?>()) {
            r as? Map<*, *> ?: continue
            val name = (r["name"] as? String)?.trim() ?: continue
            val code = (r["code"] as? String)?.trim()?.takeIf { it.isNotEmpty() } ?: continue
            val verdict = verdicts[name] ?: Verdict.APPROVE
            told[name] = when {
                // Done only as the server says the entry now stands; another state than the one asked for cannot be told.
                code == "done" && r["ok"] != false -> if ((r["state"] as? String)?.trim() == (if (verdict == Verdict.REJECT) "Rejected" else "Approved")) {
                    Result(name, true, if (verdict == Verdict.REJECT) "Rejected." else "Approved.", verdict = verdict)
                } else {
                    Result(name, false, notTold(verdict), told = false, verdict = verdict)
                }
                // S13 (P215): left out of the batch on purpose; its own page approves it. P332: a server that names the
                // entry's `warnings` keeps it out for any warning: the zone words only when outside every zone is the
                // one warning (it always carries `outside_fence` too, said once as on the entry page); otherwise, and
                // from an older server that names none, the plain ones.
                code == "review_one_by_one" -> Result(name, false, if (zoneOnly(r["warnings"])) ON_ITS_OWN else ON_ITS_OWN_PLAIN, onItsOwn = true)
                r["skipped"] == true -> Result(name, false, ON_ITS_OWN_PLAIN, onItsOwn = true)
                code == "changed" && decidedBy(r) != null -> Result(name, false, decidedBy(r)!!, verdict = verdict)
                else -> Result(name, false, entrySentence(code, (r["rule"] as? String)?.trim(), r["error"] as? String, verdict), verdict = verdict)
            }
        }
        return sent.map { (name, verdict) -> told[name] ?: Result(name, false, notTold(verdict), told = false, verdict = verdict) }
    }

    /** P315: someone else decided it first; who (`decided_by_name`) and, when it can be read, when. */
    private fun decidedBy(r: Map<*, *>): String? {
        val by = (r["decided_by_name"] as? String)?.trim()?.takeIf { it.isNotEmpty() } ?: return null
        val at = Attendance.time(r["decided_at"] as? String)?.let { " on ${Format.dayTime(it)}" }.orEmpty()
        return "Already decided by ${Inbox.short(by)}$at. Nothing was changed for this worker."
    }

    /** S13, P332: outside every zone is the only warning the server names. */
    private fun zoneOnly(warnings: Any?): Boolean =
        (warnings as? List<*>)?.map { it.toString() }?.minus("outside_fence") == listOf("outside_zones")

    private val NO_TRACE = Trace("", "", 0, emptyList())

    /** S7: one entry's refusal in plain words: the rule's own code first (P158), then the three codes; the same table as `review`. */
    fun entrySentence(code: String, rule: String?, error: String?, verdict: Verdict = Verdict.APPROVE): String {
        val refused = SaveResult(Outcome.REFUSED, readable(error) ?: "The company system did not accept this one, and gave no reason.", NO_TRACE)
        return Approvals.said(verdict, refused, rule?.takeIf { it.isNotEmpty() && it != "refused" } ?: code).sentence
    }

    /** All went through: only then is the summary good news (S9: never for an empty list). */
    fun allDone(results: List<Result>): Boolean = results.isNotEmpty() && results.all { it.done }

    /** S5, S6, S9: the summary over the entries. */
    fun summary(results: List<Result>): String {
        val approved = results.count { it.done && it.verdict != Verdict.REJECT }
        val rejected = results.count { it.done && it.verdict == Verdict.REJECT }
        if (results.isEmpty()) return "Nothing was approved."
        // The texts table (QS20, QS21): "Done:" with the counts when anything was decided, then a line of its own for the rest.
        val counts = listOfNotNull("$approved approved".takeIf { approved > 0 || rejected == 0 }, "$rejected rejected".takeIf { rejected > 0 }).joinToString(", ")
        val own = results.count { it.onItsOwn }
        val not = results.count { !it.done && it.told && !it.onItsOwn }
        val unknown = results.filter { !it.told }
        // Worded from what was chosen: a worker chosen to be rejected is never "cannot tell whether it was approved".
        val one = unknown.size == 1
        val asked = when (unknown.map { it.verdict == Verdict.REJECT }.toSet()) {
            setOf(true) -> if (one) "it was rejected" else "they were rejected"
            setOf(false) -> if (one) "it was approved" else "they were approved"
            else -> "they were decided as you chose"
        }
        return listOfNotNull(
            "Done: $counts.".takeIf { approved + rejected > 0 },
            "$not not decided: see why below.".takeIf { not > 0 },
            "$own to approve on ${if (own == 1) "its" else "their"} own: open ${if (own == 1) "it" else "each"} below.".takeIf { own > 0 },
            // b77: plain words, right for one and for many.
            "${unknown.size} with no answer: the app cannot tell whether $asked. Read the sheet again.".takeIf { unknown.isNotEmpty() },
        ).joinToString("\n")
    }

    private fun yes(v: Any?): Boolean = when (v) {
        is Boolean -> v
        is Number -> v.toInt() != 0
        else -> v?.toString()?.trim() in setOf("1", "true")
    }

    /** S17: the results per entry in `request_status`'s `found[]` (plain values), from this call's first answer; null: none that can be read. */
    fun firstAnswer(found: Any?): List<*>? = (found as? List<*>)?.firstNotNullOfOrNull { row ->
        // The server keeps `review_many`'s answer as the bare list; the call itself answers it under `results`.
        (row as? Map<*, *>)?.takeIf { it["what"] == "call" && it["method"] == "review_many" }?.get("answer")
            ?.let { (it as? Map<*, *>)?.get("results") ?: it } as? List<*>
    }

    /**
     * S16: what the outbox says of a kept sheet once the server took it: [names] as the call sent them, [answer] the
     * results per entry. A sheet's answer is a 200 even when the server left entries out, so it is never only "sent".
     */
    fun told(id: String, names: Any?, answer: Any?): Told {
        // P315: each entry by its own decision; a sheet kept before P315 has none, and only ever approved.
        val sent = (names as? List<*>).orEmpty().filterIsInstance<Map<*, *>>().mapNotNull { e ->
            (e["name"] as? String)?.let { it.trim() to if (e["decision"] == Verdict.REJECT.server) Verdict.REJECT else Verdict.APPROVE }
        }
        val results = results(answer, sent)
        // With a Reject in it, "approved" alone would be untrue: the counts as the page says them, or the other line.
        val rejects = sent.any { it.second == Verdict.REJECT }
        if (allDone(results)) return Told(id, if (rejects) summary(results) else SignedDecision.SENT, ok = true)
        if (results.isEmpty() || results.any { !it.told }) return Told(id, if (rejects) SENT_NOT_KNOWN_REJECTS else SENT_NOT_KNOWN, ok = false)
        // P315 (owner, 23 Dec 2026): the count only, never a name; "changed" is true for an approval and a rejection alike.
        val not = results.count { !it.done }
        return Told(id, "Sent. ${if (not == 1) "1 worker was" else "$not workers were"} not changed. Read the sheet again.", ok = false)
    }

    const val SENT_NOT_KNOWN = "Attendance sheet sent, but the app cannot tell whether every entry was approved. Open the sheet again to look at what is left."

    /** The same for a sheet with a Reject in it (P315; agreed: owner, 24 December 2026). */
    const val SENT_NOT_KNOWN_REJECTS = "Attendance sheet sent, but the app cannot tell whether every entry was decided as you chose. Open the sheet again to look at what is left."

    /** S8: the whole call failed or was refused at the top: the same table as one decision. */
    fun whole(result: SaveResult, code: String?, rejectOnly: Boolean = false): Said = when {
        code == "mixed_sites" && !result.kept -> Said(MIXED_SITES, false, reread = true)
        // Worded from what was sent: a list of rejections only never reads as approved.
        else -> Approvals.said(if (rejectOnly) Verdict.REJECT else Verdict.APPROVE, result, code)
    }
}
