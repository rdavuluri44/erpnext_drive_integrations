package com.example.erp.core

/**
 * A whole attendance sheet approved in one signed step (`review_many`, API.md "review and review_many"; b72).
 *
 * Read live with `approvals` for one site, never from a kept copy; only online: a decision is never sent later
 * (Outbox C15, SendClass.NEVER). One request ID per sheet as the person saw it, so a resend after a lost answer is
 * carried out once. Behaviour follows the server's `code` and `rule`, never its sentence.
 *
 * Path table (one test each in SheetReviewTest):
 * | Row | Case                                                    | Rule                                                         |
 * |-----|---------------------------------------------------------|--------------------------------------------------------------|
 * | S1  | `approvals` rows                                        | read as the entry page is; a damaged row: the sheet is damaged |
 * | S2  | rows I may not decide, or without a revision            | shown, never counted, never sent                             |
 * | S3  | the call                                                | names as {name, revision}, decision Approve, the request ID  |
 * | S4  | the same sheet again                                    | the same ID key; another revision or entry: another key      |
 * | S5  | all done                                                | each `done` is approved; the summary counts them             |
 * | S6  | partial                                                 | per entry: done, or its refusal in plain words               |
 * | S7  | every refusal code and rule                             | `changed`, `not_allowed`, `refused` with `rule`; unknown too |
 * | S8  | no connection, lost answer, refusal at the top          | nothing claimed; a lost answer keeps the ID                  |
 * | S9  | a 2xx answer without a readable list, or entries missing | each sent entry without a result: "cannot tell"; never OK   |
 * | S10 | the warnings                                            | the entry page's own list; a field `approvals` lacks: not known |
 * | S11 | the sheet not read                                      | no connection, not allowed, damaged, refused: each its own words |
 * | S12 | warned entries (MD, 9 Dec, option A)                    | never in "Approve all" (also "not known"); decided one by one |
 * | S13 | P215 (S8): `skipped: true` or `review_one_by_one`       | "Approve this one on its own", kept with its Open button;    |
 * |     |                                                         | never counted as refused or approved; the zone words only     |
 * |     |                                                         | for `review_one_by_one`                                       |
 * | S14 | a known server without zones omits `outside_zones`      | not a missing warning; a zones or unknown server stays strict |
 * | S15 | a full answer ([MOST] rows; R14)                        | [MORE_WAIT] above the sheet; after deciding, read it again    |
 */
object SheetReview {
    const val APPROVALS = "erpnext_drive_integrations.custom_hr.api.approvals"
    const val METHOD = "erpnext_drive_integrations.custom_hr.api.review_many"

    /** The server takes at most this many in one call (`selection_size`); `approvals` answers at most as many. */
    const val MOST = 200

    /**
     * The fields the entry page's warnings ([Approvals.cautions]) are read from. `approvals` does not send all of
     * them today (cleanup row 3.52): an entry without one has warnings that are not known.
     */
    val WARNING_FIELDS = listOf(
        "verification_flagged", "location_missing", "face_chosen_by", "hand_photo_check", "captured_by_removed",
        "other_team_mark", "outside_fence", "checkout_outside_fence", "outside_zones",
    )

    /** One row of `approvals`, read as the entry page is. [warningsKnown]: every field of [WARNING_FIELDS] was sent. */
    data class Row(val page: EntryPage, val warningsKnown: Boolean) {
        val name get() = page.name
        val revision get() = page.revision
    }

    /**
     * One entry's answer: [done] by the server's `code`; [told] false when no readable answer came for it; [onItsOwn]
     * (S13): the server left it out of the batch, to be approved on its own page.
     */
    data class Result(val name: String, val done: Boolean, val sentence: String, val told: Boolean = true, val onItsOwn: Boolean = false)

    /** The sheet as read: [rows], or [trouble] in words; [again] when reading again by itself may help. */
    data class Read(val rows: List<Row>?, val trouble: String? = null, val again: Boolean = false)

    const val NO_CONNECTION = "No connection, or the company system did not answer. Nothing could be read."
    const val NOT_ALLOWED = "You may not see this site's sheet. Nothing was decided."
    const val DAMAGED = "The sheet came back damaged, so it is not shown. Nothing was decided."
    const val NOT_GIVEN = "The company system did not give the sheet. Nothing was decided."
    const val WARNINGS_NOT_KNOWN = "Its warnings could not all be read. Open it on its own to see them."
    const val NOT_TOLD = "No answer came for this one, so the app cannot tell whether it was approved. Read the sheet again."
    const val ON_ITS_OWN = "Approve this one on its own: it is outside every zone of the site."
    const val ON_ITS_OWN_PLAIN = "Approve this one on its own."

    /**
     * S15 (R14, MD 13 Dec: never "open it on the web"): `approvals` answers at most [MOST] and has no paging, so a full
     * answer may not be the whole sheet. Every entry shown is decided as shown; the rest come with the next reading.
     */
    const val MORE_WAIT = "More entries may wait at this site: the company system sends 200 at a time. Decide these, then read the sheet again for the rest."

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
            Row(Attendance.entryPage(row) ?: return null, fields.all { it in row })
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

    /** S2: the rows this step decides: mine, each with the revision I saw, at most [MOST]. */
    fun mine(rows: List<Row>): List<Row> = rows.filter { it.page.canReview && it.revision != null }.distinctBy { it.name }.take(MOST)

    /**
     * S12 (MD, 9 Dec 2026, option A): "Approve all" takes only the entries with no warning at all. An entry whose
     * warnings are not known counts as warned.
     */
    fun clean(rows: List<Row>, sites: List<TeamSite>): List<Row> = mine(rows).filter { warnings(it, sites).isEmpty() }

    /** S12: the entries I may decide that carry a warning: each opens on its own page, with all its warnings. */
    fun oneByOne(rows: List<Row>, sites: List<TeamSite>): List<Row> =
        rows.filter { it.page.canReview && it.revision != null && warnings(it, sites).isNotEmpty() }.distinctBy { it.name }

    /** What the fingerprint signs: how many, at which site. */
    fun question(count: Int, site: String): String = "Approve $count attendance ${if (count == 1) "entry" else "entries"}: ${Inbox.short(site)}"

    /** S3: the call's fields. */
    fun args(rows: List<Row>, requestId: String): Map<String, String?> = mapOf(
        "names" to rows.joinToString(",", "[", "]") { Attendance.json(mapOf("name" to it.name, "revision" to it.revision)) },
        "decision" to Verdict.APPROVE.server,
        "request_id" to requestId,
    )

    /** S4: which request ID a retry uses: one per site and exactly these entries at these revisions. */
    fun idKey(site: String, rows: List<Row>): String = (listOf("review_many", site) + rows.map { "${it.name}@${it.revision}" }.sorted()).joinToString("\n")

    /** S5 to S7, S9: one result per entry [sent]; an entry the answer does not tell about (or cannot be read) is not told. */
    fun results(answer: Any?, sent: List<String>): List<Result> {
        val told = HashMap<String, Result>()
        for (r in answer as? List<*> ?: emptyList<Any?>()) {
            r as? Map<*, *> ?: continue
            val name = (r["name"] as? String)?.trim() ?: continue
            val code = (r["code"] as? String)?.trim()?.takeIf { it.isNotEmpty() } ?: continue
            told[name] = when {
                code == "done" && r["ok"] != false -> Result(name, true, "Approved.")
                // S13 (P215): left out of the batch on purpose; its own page approves it.
                code == "review_one_by_one" -> Result(name, false, ON_ITS_OWN, onItsOwn = true)
                r["skipped"] == true -> Result(name, false, ON_ITS_OWN_PLAIN, onItsOwn = true)
                else -> Result(name, false, entrySentence(code, (r["rule"] as? String)?.trim(), r["error"] as? String))
            }
        }
        return sent.map { told[it] ?: Result(it, false, NOT_TOLD, told = false) }
    }

    private val NO_TRACE = Trace("", "", 0, emptyList())

    /** S7: one entry's refusal in plain words: the rule's own code first (P158), then the three codes; the same table as `review`. */
    fun entrySentence(code: String, rule: String?, error: String?): String {
        val refused = SaveResult(Outcome.REFUSED, readable(error) ?: "The company system did not accept this one, and gave no reason.", NO_TRACE)
        return Approvals.said(Verdict.APPROVE, refused, rule?.takeIf { it.isNotEmpty() && it != "refused" } ?: code).sentence
    }

    /** All went through: only then is the summary good news (S9: never for an empty list). */
    fun allDone(results: List<Result>): Boolean = results.isNotEmpty() && results.all { it.done }

    /** S5, S6, S9: the summary over the entries. */
    fun summary(results: List<Result>): String {
        val done = results.count { it.done }
        val own = results.count { it.onItsOwn }
        val not = results.count { !it.done && it.told && !it.onItsOwn }
        val unknown = results.count { !it.told }
        return listOfNotNull(
            "$done approved.".takeIf { done > 0 },
            "$not not approved: see why below.".takeIf { not > 0 },
            "$own to approve on ${if (own == 1) "its" else "their"} own: open ${if (own == 1) "it" else "each"} below.".takeIf { own > 0 },
            // b77: plain words, right for one and for many.
            "$unknown with no answer: the app cannot tell whether ${if (unknown == 1) "it was" else "they were"} approved. Read the sheet again.".takeIf { unknown > 0 },
        ).joinToString(" ").ifEmpty { "Nothing was approved." }
    }

    /** S8: the whole call failed or was refused at the top: the same table as one decision. */
    fun whole(result: SaveResult, code: String?): Said = Approvals.said(Verdict.APPROVE, result, code)
}
