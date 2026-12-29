package com.example.erp.core

import java.math.BigDecimal
import java.math.RoundingMode

/*
 * The site boundary walk's sending (P177; the owner's API.md "Site boundary", our server PR S5: NP-1, NP-2). The walk's
 * points are kept on the phone in walking order (1..n, the order the close signs); `add_points` sends them in batches
 * and `close` signs them once. These are the rules for what to send next after each answer, so nothing is sent twice
 * and nothing is left out, and nothing waits on a tap that the app can do by itself (MD, 9 Dec).
 *
 * Only a server whose contract is in [BoundaryWalk.SEQ_CONTRACTS] takes `seq` and names an open session: on any other
 * the app sends no `seq`, and a lost answer or an open session is told as before (never guessed).
 *
 * Path table (one test per row in BoundaryWalkTest, named by its number):
 *
 * | #   | Case                                                  | S5 server (`seq`)                                    | Older server                    |
 * |-----|-------------------------------------------------------|------------------------------------------------------|---------------------------------|
 * | W1  | `add_points`' arguments                               | session, points (JSON, walking order), `seq` = the   | no `seq`                        |
 * |     |                                                       | walking number of the batch's first point            |                                 |
 * | W2  | points kept (`ok`, `count`)                           | the rest from `count` + 1; all kept: close           | the next batch; all sent: close |
 * | W3  | `repeated: true`                                      | as W2, from `count` + 1                              | (not sent)                      |
 * | W4  | `seq_gap` with `count`                                | sent again from `count` + 1 by itself                | told                            |
 * | W5  | `seq_mismatch`                                        | told, the walk may be cancelled                      | told                            |
 * | W6  | `seq_invalid`                                         | told, the walk may be cancelled                      | told                            |
 * | W7  | `busy` (409)                                          | the same call again by itself                        | the same                        |
 * | W8  | no answer, or a server failure                        | the same batch again by itself (safe with `seq`)     | told: not known whether kept    |
 * | W9  | `start` refused `session_open`, `yours: true`         | resumed from `count` + 1 by itself; the phone holds  | told                            |
 * |     |                                                       | fewer points than kept: told, may be cancelled       |                                 |
 * | W10 | `session_open`, `yours: false`, `may_cancel: true`    | "A walk is still open here. Cancel it?"              | told                            |
 * | W11 | `session_open`, `yours: false`, no `may_cancel`       | told: someone else's walk is open                    | told                            |
 * | W12 | `too_many_tries`, `token_used`, `token_cancelled`,    | each told in its own words                           | the same                        |
 * |     | `session_closed` / `idle`, `point_inaccurate`         |                                                      |                                 |
 * | W13 | `start` taken                                         | the points from 1                                    | the same                        |
 * | W14 | `close` and `cancel`                                  | done in words; `busy`: again by itself               | the same                        |
 * | W15 | a damaged answer (no `count`, no `session`, a `count` | told, nothing guessed                                | the same                        |
 * |     | above what was sent)                                  |                                                      |                                 |
 * | W16 | `session_open` (own) for another walk than the one    | told, may be cancelled; never resumed (two walks are | told                            |
 * |     | the held points went to; none kept and none sent yet: | never mixed)                                         |                                 |
 * |     | that walk is taken                                    |                                                      |                                 |
 * | W17 | no point held yet                                     | waiting for points: nothing sent, nothing closed     | the same                        |
 * | W18 | a lost `close`                                        | `boundary` read: accepted there: done; not: the same | the same                        |
 * |     |                                                       | signed close again by itself (a close is refused,    |                                 |
 * |     |                                                       | never done twice); the read not allowed: close again |                                 |
 * | W19 | a close sent again (after a reading or unread) is     | "cannot tell" ([CLOSE_NOT_KNOWN]), never "walk       | the same                        |
 * |     | refused `session_closed` (cleanup 3.53 a)             | again": the first close may have been accepted        |                                 |
 * | W20 | a zone walk (P215, S8): `start` with `zone`; `close`  | `walk_open: true` with `zone_label_taken`,           | the same                        |
 * |     | refused for its name                                  | `zone_limit_reached`, `zone_label_invalid`: the walk |                                 |
 * |     |                                                       | is kept, a new name is asked, the same signed close  |                                 |
 * |     |                                                       | goes again with `zone`; without `walk_open`: told    |                                 |
 * | W21 | a zone walk's close lost                              | sent again unread (the site's `boundary` never holds |                                 |
 * |     |                                                       | a zone walk); `zone_status` in words when saved      | the same                        |
 * | W22 | a fix while walking (b91, the walk screen)            | kept when within `point_accuracy_m` (rounded up to   | the same                        |
 * |     |                                                       | 0.1 m, the place to 7 decimals) and [MIN_STEP_M] or  |                                 |
 * |     |                                                       | more from the last point; worse: not kept, said;     |                                 |
 * |     |                                                       | made up: not kept, said; nearer: not kept, quietly   |                                 |
 * | W23 | the distance so far                                   | the sum of the steps between the points, m or km     | the same                        |
 * | W24 | `start`'s `settings`                                  | `point_accuracy_m` and `max_points` read; missing or | the same                        |
 * |     |                                                       | damaged: null (the server's defaults are used)       |                                 |
 * | W25 | the signed walk (N16)                                 | `{user, site, session, points: [[seq, latitude,      | the same                        |
 * |     |                                                       | longitude, accuracy_m, device_captured_at]],         |                                 |
 * |     |                                                       | closed_at}` as base64url, values as `add_points` got |                                 |
 * | W26 | a zone walk's reason (b92, S8 owner review)           | typed: `reason` trimmed beside `zone`; blank: none;  | the same                        |
 * |     |                                                       | never on an edge walk (no `zone`)                    |                                 |
 * | W27 | the corner way offered (P302)                         | only on a [CORNER_CONTRACTS] server whose admin's    | not offered                     |
 * |     |                                                       | `boundary_corner_points` is yes ([cornerWay])        |                                 |
 * | W28 | a "This is a corner" tap                              | kept within `point_accuracy_m` (as W22); a stood-on  | -                               |
 * |     |                                                       | corner under [MIN_STEP_M] from the last: said, not   |                                 |
 * |     |                                                       | kept; worse or made up: said, never taken silently   |                                 |
 * | W29 | a typed corner (nobody can reach it)                  | the spot stood on, `offset_m` (1 decimal, 1 to the   | -                               |
 * |     |                                                       | admin's limit; by hand only to its own limit),       |                                 |
 * |     |                                                       | `offset_bearing` (whole degrees from true north) and |                                 |
 * |     |                                                       | `offset_by` (compass, hand) in `add_points` and the  |                                 |
 * |     |                                                       | signed row                                           |                                 |
 * | W30 | the direction                                         | the compass's magnetic heading plus the place's      | -                               |
 * |     |                                                       | declination ([trueBearing]); or one of [DIRECTIONS]  |                                 |
 * | W31 | `corner_points_off`, `way_invalid`                    | told in words                                        | -                               |
 * | W32 | `offset_too_far`, `offset_invalid` with `bad` (the    | [Next.Redo]: only those corners are taken off the    | -                               |
 * |     | corners' walking numbers) and `count`                 | phone and asked for again, each in its own words;    |                                 |
 * |     |                                                       | the rest kept; no `bad`, or one kept or not held:    |                                 |
 * |     |                                                       | damaged                                              |                                 |
 * | W33 | `session_open` (own) with `way` (Opus review)         | the phone goes on in the server's way ([resumedWay]); | -                               |
 * |     |                                                       | a typed corner refused `way_mismatch`: told, the     |                                 |
 * |     |                                                       | walk may be cancelled (never asked for again)        |                                 |
 * | W34 | corner walk, fewer corners stood on than the admin's  | "All corners are done" waits, with [stoodTooFew];     | -                               |
 * |     | `boundary_corner_min_stood` (#430); `close` refused   | a refused close is told and the walk goes on to tap  |                                 |
 * |     | `too_few_stood` with `least`                          | more corners ([Next.MoreCorners]), signed again       |                                 |
 */
object BoundaryWalk {
    private const val API = "erpnext_drive_integrations.custom_hr.site_boundary_service."
    const val START = API + "start"
    const val ADD_POINTS = API + "add_points"
    const val CLOSE = API + "close"
    const val CANCEL = API + "cancel"
    const val BOUNDARY = API + "boundary"

    /**
     * The contracts whose walk takes `seq` and whose `start` names an open session: S4 with S5 (10 Dec 2026), and S1
     * to S5 with S7 merged together (`ca5cbfaaff58`, what the test ERPNext reports; b91).
     * Not `dc161e3d7a9a` (S8, P215, 11 Dec 2026): S8 is built on the owner's main without S5, so its walk takes no
     * `seq` and names no open session (cleanup 3.54 c). Its fingerprint goes here only once S8 is merged with S5 and
     * the walk part is checked to be S5's.
     * b92 (11 Dec 2026): `0290a0959b72` and `2f46d81a615b`, S5 renewed (the owner's review); seq contracts, not zone ones.
     * b96 (11 Dec 2026): the S4-S9 joins `d0428a2c64e4`, `669353f820fe` and `ec963aa6c1ef` (S8 merged with S5; their
     * `add_points` is S5's, checked line by line; `start` and `close` add only S8's `zone`): seq and zone contracts.
     * `1e27474ad5a5`: S10 at 95dd9505 with the owner's S4 and S5 (its `add_points` is S5's line by line); seq, not zones.
     * b100 (12 Dec 2026): `2fcbbe845df8`, S10 (dec96694) joined onto the owner's main 7bb79a40 (S5 and S8): seq and zones.
     * b118 (14 Dec 2026): the owner's main after merging #364 `3d64c8d6d057`, #360 `29d3a1b6e527`, #362 `215c6c8cbc7d`: seq and zones.
     * 15 Dec 2026: #383 (HR's writes) on that main `ca1b57b0b8a3`: seq and zones.
     * 17 Dec 2026: P299 (alert retries) on the owner's main 462bbf62 `4eb884e227ec` (the owner's main with P284, 18 Dec) and `3048e22cb2b4` (P299 on it; `70f315748538` after the P293-to-P299 renumber, 19 Dec): seq and zones.
     * P288 (site entry and exit times) `db4e6b1afd16` (the owner's main 28cdbc4b, after P284 `4eb884e227ec`), `8ae66ec98b64` (his mains 916d33b6 and 4304fa58) `3e67820e6eab` (his main d24a8c70, 19 Dec 2026) and `272004e00d84` (P288 on his main b3d1db70, 20 Dec 2026): seq and zones.
     */
    val SEQ_CONTRACTS = setOf("3b1c4c8c58ca", "ca5cbfaaff58", "0290a0959b72", "2f46d81a615b", "d0428a2c64e4", "669353f820fe", "ec963aa6c1ef", "1e27474ad5a5", "2fcbbe845df8", "bf73e5977e28", "11477f79132f", "b0a2a89e096e", "b584ec7f6d4e", "fa6ff30a58d0", "3d64c8d6d057", "29d3a1b6e527", "215c6c8cbc7d", "ca1b57b0b8a3", "a3beb9083b9d", "04853b047267", "e364eb40225b", "4eb884e227ec", "3048e22cb2b4", "70f315748538", "b00727192a23", "0a9857c26983", "fd05fb30087d", "d594da4ad1f9", "db4e6b1afd16", "8ae66ec98b64", "3e67820e6eab", "272004e00d84", "fedeecfdd66f", "ca564738c547", "84283ae39460", "fc2bda881496", "16a549d1e82a", "0fa4b2bb04ff", "2f58301064fe", "c6c9bc675119", "020a21ee72f5", "cd5d3d2ab7ee", "8e95269e8bd6", "2d87382645f9", "fe2180b24980", "1311a1388d16", "6798e23f5201", "490ec160f0ec", "b1d0ba18307e", "72a591ce189d", "b931936690b6", "cf96263c3e3f", "98e28489cc68", "45c1662f4a50", "6fb98e0d2abf", "274a0b14753c", "3318ed07602a", "1c7fd88a7909", "bfb2db5c9d8d", "dc89fc661a31", "e3f44921a022", "6dbc54010b83", "21970997e75f", "3140ae79b584", "18bc581c5304", "5612f99a564c", "95a2582b83b6", "29eb5338091d", "b71032abb88e", "132a8f3b2130", "253800c10e1c", "0286ab0788c0", "38d2e50222a1", "d9f69f66ef7c", "cbed8e6f3223", "a425e6c41bbe", "dd07727b38fe", "329b15b3ff9e", "89153dbb3a2b", "6b84afbca833", "015040a7ec2c", "e48a71ca195e", "43c4b34fe2cb", "0d1b73eaf3e8", "e793d4c20318", "670cb2b9816b", "af5aaa1d110a", "fc477f994ced", "adeba4b6ab75", "f23f9c9640d5", "6b6a70fde74a", "5d0e217dae26", "dae1d1feaab7", "2e05b45a4edb", "0bdd580b3682", "df1c4ee31634", "0782269b987a", "fa5cc7eaf751", "7adbca8070a2", "8539ce4842cd", "218973a33a16", "21a43dea1f24", "89ba94512a0b", "91c58d7ff20b", "4da59840d49b")

    /** Whether `seq` may be relied on for the server that sent [contract] in its start answer. */
    fun takesSeq(contract: String?): Boolean = contract in SEQ_CONTRACTS

    /**
     * P302: the contracts whose `start` takes `way=corners` and whose `add_points` keeps a typed corner. Only these: an
     * older server drops both silently, and would save the spots stood on as the corners.
     */
    val CORNER_CONTRACTS = setOf("2d87382645f9", "fe2180b24980", "1311a1388d16", "6798e23f5201", "72a591ce189d", "b931936690b6", "cf96263c3e3f", "98e28489cc68", "1c7fd88a7909", "bfb2db5c9d8d", "dc89fc661a31", "e3f44921a022", "6dbc54010b83", "21970997e75f", "3140ae79b584", "18bc581c5304", "5612f99a564c", "95a2582b83b6", "29eb5338091d", "b71032abb88e", "132a8f3b2130", "253800c10e1c", "0286ab0788c0", "38d2e50222a1", "d9f69f66ef7c", "cbed8e6f3223", "a425e6c41bbe", "dd07727b38fe", "329b15b3ff9e", "89153dbb3a2b", "6b84afbca833", "015040a7ec2c", "e793d4c20318", "670cb2b9816b", "af5aaa1d110a", "fc477f994ced", "adeba4b6ab75", "f23f9c9640d5", "6b6a70fde74a", "5d0e217dae26", "dae1d1feaab7", "2e05b45a4edb", "0bdd580b3682", "df1c4ee31634", "0782269b987a", "fa5cc7eaf751", "7adbca8070a2", "8539ce4842cd", "218973a33a16", "21a43dea1f24", "89ba94512a0b", "91c58d7ff20b", "4da59840d49b")

    /** W27: the longest typed distance (m) when the corner way is offered here; null: only the walk. */
    fun cornerWay(contract: String?, settings: AppSettings): CornerLimits? =
        CornerLimits(settings.boundaryCornerOffsetMaxM, minOf(settings.boundaryCornerOffsetManualMaxM, settings.boundaryCornerOffsetMaxM), settings.boundaryCornerMinStood)
            .takeIf { contract in CORNER_CONTRACTS && settings.boundaryCornerPoints }

    /** W27, W29: the admin's longest typed distance to a corner, with the compass and with a direction picked by hand; W34: the fewest corners stood on. */
    data class CornerLimits(val maxM: Int, val handMaxM: Int, val minStood: Int = 3)

    /**
     * One walked point as the server takes it; [capturedAt] the phone's time of the fix, as the close signs it. W29: a
     * typed corner is the spot stood on with [offsetM], [bearing] and [by] (`compass` or `hand`; all or none).
     */
    data class Point(val latitude: Double, val longitude: Double, val accuracyM: Double, val capturedAt: String, val offsetM: Double? = null, val bearing: Double? = null, val by: String? = null) {
        /** W29: the typed corner's distance, direction and their source, or none for a corner stood on. */
        val typed: Boolean get() = offsetM != null && bearing != null && by != null
    }

    /** What to do next. [session] is the server's recording; walking numbers count from 1. */
    sealed interface Next {
        /** Send the held points from walking number [from] (the next batch starts there). */
        data class Send(val session: String, val from: Int) : Next

        /** Every held point is kept: the walk may be closed (signed once). */
        data class Close(val session: String) : Next

        /** The server was busy, or (S5) the answer was lost: the same call again by itself, after the usual wait. */
        data object Again : Next

        /** The admin or the HR Head may end someone else's open walk ([CANCEL_QUESTION]). */
        data class AskCancel(val session: String) : Next

        /** Told in [sentence]; nothing more by itself. [cancel]: the open walk the person may cancel to walk again. */
        data class Stop(val sentence: String, val cancel: String? = null) : Next

        /** Finished, in [sentence]. */
        data class Done(val sentence: String) : Next

        /**
         * W32: these corners ([redo]: walking number and what to say) were refused and are taken off the phone; the rest
         * stays, [count] of them kept by the server. Each is recorded again in its place before anything more is sent.
         */
        data class Redo(val session: String, val count: Int, val redo: List<Pair<Int, String>>) : Next

        /** W34: the close was refused: fewer than [least] corners stood on (the server's number); the walk goes on, to be signed again. */
        data class MoreCorners(val session: String, val least: Int) : Next {
            val sentence: String get() = stoodTooFew(least)
        }

        /** W17: no point is held yet; nothing is sent or closed until the walk has points. */
        data class WaitForPoints(val session: String) : Next

        /** W18: the close's answer was lost: read the site's `boundary` ([boundaryArgs]), then [afterCheck]. */
        data class CheckClose(val session: String) : Next

        /** W18: send the same signed close again by itself (no new fingerprint), then [afterClose] with [how]. */
        data class CloseAgain(val session: String, val how: CloseSend) : Next

        /**
         * W20: a zone walk kept open because its name cannot be used ([sentence] says why): ask for a new name, then
         * send the same signed close again with it ([closeArgs] with `zone`), or sign once more when the name was signed
         * with the zone's approval (Z14). Nothing walked is lost.
         */
        data class NewName(val session: String, val sentence: String) : Next
    }

    /** Which close an answer is for (W18). */
    enum class CloseSend {
        /** The first close. */
        FIRST,

        /** Sent again after `boundary` showed the walk not accepted. */
        NOT_ACCEPTED,

        /** Sent again without a reading (`boundary` was not allowed for this person). */
        UNCHECKED,
    }

    const val CANCEL_QUESTION = "A walk is still open here. Cancel it?"
    const val OTHER_OPEN = "Someone else's walk is still open at this site. It must be finished or cancelled first."
    const val OWN_OPEN = "Your walk at this site is still open. It must be finished or cancelled first."
    const val POINTS_LOST = "This phone no longer has all the points of your open walk. Cancel it and walk again."
    const val MISMATCH = "The points the company system kept differ from the ones on this phone. Cancel this walk and walk again."
    const val SEQ_INVALID = "The points could not be matched by the company system. Cancel this walk and walk again."
    const val NOT_KNOWN = "No answer came, so the app cannot tell whether the points were kept. Cancel this walk and walk again."
    const val START_NOT_KNOWN = "No answer came, so the app cannot tell whether the walk was started. Start it again; if it says your walk is still open, cancel that walk first."
    const val CLOSE_NOT_KNOWN = "The app cannot tell whether the boundary was saved. The project managers are told when it is; ask one of them before walking again."
    const val DAMAGED = "The answer came back damaged. Nothing more was sent."
    const val ZONE_CLOSE_NOT_KNOWN = "The app cannot tell whether the zone was saved. Look at the site's zones before walking again."
    const val ZONE_PROPOSED = "Saved. The new zone waits for approval."
    const val ZONE_APPROVED = "Saved. The new zone is in use now."
    const val ZONE_SAVED = "Saved. Look at the site's zones to see whether it is in use."
    const val CLOSED = "Saved. The site boundary is recorded."
    const val CANCELLED = "Cancelled. The walk can be started again."
    const val REFUSED = "The company system refused it."

    /** W12: each refusal code in plain words; an unknown one: [REFUSED]. */
    fun sentence(code: String?): String = when (code) {
        "too_many_tries" -> "This invitation has started 5 walks. Ask the admin for a new one."
        "token_used" -> "This invitation has already given an accepted boundary. Nothing more is needed."
        "token_cancelled" -> "The admin cancelled this invitation, so the walk cannot be saved."
        "session_closed", "idle" -> "The company system ended this walk: no new point for a long time, or it was cancelled. Start the walk again."
        "point_inaccurate" -> "A point was not accurate enough. Wait for a better signal and record it again."
        "too_many_points" -> "The walk has more points than a boundary may have."
        "not_allowed" -> "Only the admin, or someone the admin invited, may record this site's boundary."
        "boundary_locked" -> "This boundary was set a short time ago. Only the admin may change it now."
        "site_unknown" -> "This site is not known."
        // b91 review 3: the close's signature refusals (API.md N16); the walk may be cancelled and walked again.
        "signature_needed", "signature_invalid" -> "The walk's signature was not accepted. Cancel this walk and walk again."
        "signature_mismatch" -> "The signed points differ from the ones the company system kept. Cancel this walk and walk again."
        "signature_unavailable" -> "This phone's key is not set up on the company system for signing walks. Ask the admin."
        // W31 (P302): the corner way's codes.
        "corner_points_off" -> CORNERS_OFF
        "way_invalid" -> WAY_INVALID
        // P215 (S8): the zone walk's codes, in the same words as the zones screen.
        else -> Zones.refusal(code) ?: REFUSED
    }

    /** W20: the codes after which a zone walk is kept open for a new name (only with `walk_open: true`). */
    private val NAME_CODES = setOf("zone_label_taken", "zone_limit_reached", "zone_label_invalid")

    /**
     * `start`'s arguments; without [token] the person's own invitation for the site is used. W20: with [zone] (a name)
     * the walk records a new zone of the site and leaves its boundary as it is.
     */
    fun startArgs(site: String, token: String? = null, zone: String? = null, corners: Boolean = false): Map<String, String?> = mapOf("site" to site) +
        (token?.let { mapOf("token" to it) } ?: emptyMap()) + (zone?.let(Zones::label)?.takeIf { it.isNotEmpty() }?.let { mapOf("zone" to it) } ?: emptyMap()) +
        (if (corners) mapOf("way" to "corners") else emptyMap())

    /**
     * `close`'s arguments. The screen keeps [signed] and [signature] of the first close and sends exactly these again
     * (W18, W20; cleanup 3.53 c): the plain signature covers the points, never the zone's name, so a new [zone] needs no
     * new fingerprint. W26 (b92, S8 owner review): a zone walk's optional [reason] is sent as `reason` when typed. Signed
     * as the zone's approval too (Z14), the signature covers both: they are sent as signed, and a new name asks again.
     */
    fun closeArgs(session: String, signed: String, signature: String, zone: String? = null, reason: String = ""): Map<String, String?> =
        mapOf("session" to session, "signed" to signed, "signature" to signature) + (zone?.let(Zones::label)?.takeIf { it.isNotEmpty() }?.let { mapOf("zone" to it) + Zones.reasonField(reason) } ?: emptyMap())

    /** W1: `add_points`' arguments for [points], whose first is walking number [from]; `seq` only when [seq]. */
    fun addArgs(session: String, points: List<Point>, from: Int, seq: Boolean): Map<String, String?> {
        require(from >= 1 && points.isNotEmpty())
        // The phone's own time text: digits and its separators only, so it never needs escaping.
        require(points.all { p -> p.capturedAt.all { it.isLetterOrDigit() || it in " :.+-" } && (p.by == null || p.by in BY) })
        val list = points.joinToString(",", "[", "]") {
            "{\"latitude\":${num(it.latitude)},\"longitude\":${num(it.longitude)},\"accuracy_m\":${num(it.accuracyM)}," +
                (if (it.typed) "\"offset_m\":${num(it.offsetM!!)},\"offset_bearing\":${num(it.bearing!!)},\"offset_by\":\"${it.by}\"," else "") +
                "\"device_captured_at\":\"${it.capturedAt}\"}"
        }
        return mapOf("session" to session, "points" to list) + (if (seq) mapOf("seq" to from.toString()) else emptyMap())
    }

    fun cancelArgs(session: String): Map<String, String?> = mapOf("session" to session)

    /** W18: `boundary`'s arguments (GET), read after a lost close. */
    fun boundaryArgs(site: String): Map<String, String?> = mapOf("site" to site)

    private fun num(value: Double): String {
        require(value.isFinite())
        return BigDecimal(value.toString()).stripTrailingZeros().toPlainString()
    }

    private fun code(answer: Reply.Answer): String? = answer.fields["code"]

    private fun count(answer: Reply.Answer): Int? = answer.fields["count"]?.toIntOrNull()?.takeIf { it >= 0 }

    /** W8: a lost answer or a server failure. */
    private fun lost(reply: Reply): Boolean = reply is Reply.NoConnection || (reply is Reply.Answer && reply.status in 500..599)

    /** The points from [count] + 1, or the close once all [held] are kept; W17: nothing held, nothing to do yet. */
    private fun from(session: String, count: Int, held: Int): Next = when {
        held == 0 -> Next.WaitForPoints(session)
        count >= held -> Next.Close(session)
        else -> Next.Send(session, count + 1)
    }

    /**
     * W9-W13, W16, W17: after `start`. [held] is how many walked points the phone holds for this site's walk, and
     * [heldSession] the session they were sent under (null: none sent yet, a fresh walk).
     */
    fun afterStart(reply: Reply, seq: Boolean, held: Int, heldSession: String?): Next {
        if (reply is Reply.Unsafe) return Next.Stop(reply.sentence)
        // S5: a second `start` names the walk the first one opened (W9), so a lost answer is asked again.
        if (lost(reply)) return if (seq) Next.Again else Next.Stop(START_NOT_KNOWN)
        val answer = reply as Reply.Answer
        if (answer.status in 200..299) return answer.fields["session"]?.let { from(it, 0, held) } ?: Next.Stop(DAMAGED)
        return when (code(answer)) {
            "busy" -> Next.Again
            "session_open" -> if (seq) opened(answer, held, heldSession) else Next.Stop(if (answer.fields["yours"] == "true") OWN_OPEN else OTHER_OPEN)
            else -> Next.Stop(sentence(code(answer)))
        }
    }

    private fun opened(answer: Reply.Answer, held: Int, heldSession: String?): Next {
        val session = answer.fields["session"]
        return when {
            answer.fields["yours"] == "true" -> {
                session ?: return Next.Stop(DAMAGED)
                val count = count(answer) ?: return Next.Stop(DAMAGED, session)
                when {
                    // W9: the walk the held points went to.
                    session == heldSession -> if (count > held) Next.Stop(POINTS_LOST, session) else from(session, count, held)
                    // W16: a fresh walk whose first start's answer was lost: that walk keeps nothing, so nothing mixes.
                    heldSession == null && count == 0 -> from(session, 0, held)
                    // W16: another walk: two walks are never mixed.
                    else -> Next.Stop(POINTS_LOST, session)
                }
            }
            answer.fields["may_cancel"] == "true" && session != null -> Next.AskCancel(session)
            else -> Next.Stop(OTHER_OPEN)
        }
    }

    /** W2-W8, W15: after `add_points` sent [sent] points from walking number [sentFrom]; [held] in all. */
    fun afterAdd(reply: Reply, seq: Boolean, session: String, sentFrom: Int, sent: Int, held: Int): Next {
        if (reply is Reply.Unsafe) return Next.Stop(reply.sentence)
        if (lost(reply)) return if (seq) Next.Send(session, sentFrom) else Next.Stop(NOT_KNOWN, session)
        val answer = reply as Reply.Answer
        if (answer.status in 200..299) {
            if (!seq) return from(session, sentFrom - 1 + sent, held)
            val count = count(answer) ?: return Next.Stop(DAMAGED, session)
            // W15: more kept than this phone ever sent is not this walk's answer: never closed on it.
            return if (count > sentFrom - 1 + sent) Next.Stop(DAMAGED, session) else from(session, count, held)
        }
        return when (val code = code(answer)) {
            "busy" -> Next.Again
            "seq_gap" -> if (seq) count(answer)?.let { from(session, it, held) } ?: Next.Stop(DAMAGED, session) else Next.Stop(REFUSED)
            "seq_mismatch" -> Next.Stop(MISMATCH, session)
            "seq_invalid" -> Next.Stop(SEQ_INVALID, session)
            "point_inaccurate", "too_many_points" -> Next.Stop(sentence(code), session)
            "offset_too_far", "offset_invalid" -> redo(answer, session, code == "offset_too_far", held)
            "way_mismatch" -> Next.Stop(WAY_MISMATCH, session)
            else -> Next.Stop(sentence(code))
        }
    }

    /**
     * W12, W14, W18: after `close` of [session], sent as [how]. A close is safe to send again: the server's `close`
     * locks the walk and refuses one that is no longer open (`session_closed`), so it is never done twice; but that
     * refusal alone does not say whether the walk was accepted, so a lost answer is settled by reading `boundary`.
     */
    fun afterClose(reply: Reply, session: String, how: CloseSend = CloseSend.FIRST, zoneWalk: Boolean = false, corners: Boolean = false): Next {
        if (reply is Reply.Unsafe) return Next.Stop(reply.sentence)
        // W21: the site's `boundary` never lists a zone walk, so its lost close is sent again unread.
        if (lost(reply)) return if (zoneWalk) Next.CloseAgain(session, CloseSend.UNCHECKED) else Next.CheckClose(session)
        val answer = reply as Reply.Answer
        if (answer.status in 200..299) return Next.Done(
            when (answer.fields["zone_status"]) {
                "Approved" -> ZONE_APPROVED
                "Proposed" -> Zones.approveIt("Proposed", answer.fields["may_decide"]) ?: ZONE_PROPOSED
                else -> if (zoneWalk) ZONE_SAVED else CLOSED
            },
        )
        val code = code(answer)
        return when {
            code == "busy" -> Next.Again
            // W34: the server's own number of corners to stand on, said in the app's words.
            code == "too_few_stood" -> Next.MoreCorners(session, answer.fields["least"]?.toIntOrNull() ?: 3)
            // W20: kept open only when the server says so; otherwise it is told.
            code in NAME_CODES && answer.fields["walk_open"] == "true" -> Next.NewName(session, sentence(code))
            // W19 (3.53 a): any close sent again may have been accepted the first time; the app cannot tell.
            // P302 (#430): a corner walk whose corners cross, in its own words.
            code == "boundary_crosses" && corners -> Next.Stop(CORNERS_CROSS)
            code == "session_closed" && how != CloseSend.FIRST -> Next.Stop(if (zoneWalk) ZONE_CLOSE_NOT_KNOWN else CLOSE_NOT_KNOWN)
            else -> Next.Stop(sentence(code))
        }
    }

    /**
     * W18: after reading `boundary` for a close whose answer was lost; [history] is the answer's `history` as plain
     * values (accepted walks, newest first, each with its `name`).
     */
    fun afterCheck(reply: Reply, history: Any?, session: String): Next {
        if (reply is Reply.Unsafe) return Next.Stop(reply.sentence)
        if (lost(reply)) return Next.Again
        val answer = reply as Reply.Answer
        // Not allowed to read it (an invited person who is no member of the site), or not given: close again unread.
        if (answer.status !in 200..299) return Next.CloseAgain(session, CloseSend.UNCHECKED)
        val names = (history as? List<*>)?.map { ((it as? Map<*, *>)?.get("name") as? String) ?: return Next.Stop(CLOSE_NOT_KNOWN) }
            ?: return Next.Stop(CLOSE_NOT_KNOWN)
        return if (session in names) Next.Done(CLOSED) else Next.CloseAgain(session, CloseSend.NOT_ACCEPTED)
    }

    /** W32: the corners named in `bad` (walking numbers after the `count` kept, within the [held] ones), each to record again. */
    private fun redo(answer: Reply.Answer, session: String, far: Boolean, held: Int): Next {
        val count = count(answer) ?: return Next.Stop(DAMAGED, session)
        val bad = answer.fields["bad"]?.trim()?.removePrefix("[")?.removeSuffix("]")?.split(',')?.map { it.trim().toIntOrNull() ?: return Next.Stop(DAMAGED, session) }
            ?.toSortedSet()?.toList()
        if (bad.isNullOrEmpty() || bad.any { it <= count || it > held }) return Next.Stop(DAMAGED, session)
        return Next.Redo(session, count, bad.map { it to if (far) "Corner $it is now too far for the admin's limit. Record it again." else "Corner $it could not be read. Record it again." })
    }

    /** W10, W14: after `cancel`; a walk already ended is ended. */
    fun afterCancel(reply: Reply): Next {
        if (reply is Reply.Unsafe) return Next.Stop(reply.sentence)
        if (lost(reply)) return Next.Again
        val answer = reply as Reply.Answer
        if (answer.status in 200..299 || code(answer) == "session_closed") return Next.Done(CANCELLED)
        return if (code(answer) == "busy") Next.Again else Next.Stop(sentence(code(answer)))
    }

    // ---- Recording on the phone (b91, the walk screen; W22-W25).

    /** W22: a new point only this far from the last one, so standing still never fills the walk. */
    const val MIN_STEP_M = 5.0

    /** Points sent in one `add_points`. */
    const val BATCH = 50

    /** The server's limits for a walk (`start`'s `settings`). */
    data class Limits(val accuracyM: Double, val maxPoints: Int)

    /** The server's defaults (site_boundary.py), used only when the start's own answer was lost (W16, W9 after a stop). */
    val DEFAULT_LIMITS = Limits(20.0, 500)

    const val MADE_UP = "This place comes from an app that makes up places, so it is not used."
    const val NO_ACCURACY = "This phone did not say how exact its place is, so the point is not used."
    const val FULL = "The walk has as many points as a boundary may have. Finish it now."

    /** What one fix from the phone gave (W22). */
    sealed interface Heard {
        data class Kept(val point: Point) : Heard

        /** Not kept, in [sentence]. */
        data class Left(val sentence: String) : Heard

        /** Not kept: too near the last point (the person stands still). */
        data object Near : Heard
    }

    /** W22: a fix at [at] (the phone's time of the fix, as the server's text) against [last] and the server's [limits]. */
    fun take(latitude: Double, longitude: Double, accuracyM: Double, mock: Boolean, at: String, last: Point?, limits: Limits): Heard {
        if (mock) return Heard.Left(MADE_UP)
        if (!latitude.isFinite() || !longitude.isFinite() || !accuracyM.isFinite() || accuracyM <= 0.0) return Heard.Left(NO_ACCURACY)
        // Rounded up, never down: a point never claims to be better than the phone said. The server keeps the
        // accuracy with no fixed decimals, so it goes with one; the place with 7 (its fields keep 8).
        val accuracy = roundedUp(accuracyM)
        if (accuracy > limits.accuracyM) return Heard.Left(tooRough(accuracy, limits.accuracyM))
        val point = Point(round7(latitude), round7(longitude), accuracy, at)
        if (last != null && metres(last, point) < MIN_STEP_M) return Heard.Near
        return Heard.Kept(point)
    }

    private fun tooRough(accuracy: Double, limit: Double) =
        "This phone's place is known only within ${kotlin.math.ceil(accuracy).toInt()} m; a point must be within ${limit.toInt()} m. " +
            "It is not used. Keep to open sky and wait for a better signal."

    private fun roundedUp(accuracyM: Double): Double = BigDecimal(accuracyM.toString()).setScale(1, RoundingMode.CEILING).toDouble()

    private fun round7(value: Double): Double = BigDecimal(value.toString()).setScale(7, RoundingMode.HALF_UP).toDouble()

    /** W23: metres between two points (the great circle on the mean earth). */
    fun metres(a: Point, b: Point): Double {
        val p1 = Math.toRadians(a.latitude)
        val p2 = Math.toRadians(b.latitude)
        val sinLat = kotlin.math.sin((p2 - p1) / 2)
        val sinLon = kotlin.math.sin(Math.toRadians(b.longitude - a.longitude) / 2)
        val h = sinLat * sinLat + kotlin.math.cos(p1) * kotlin.math.cos(p2) * sinLon * sinLon
        return 2 * 6_371_008.8 * kotlin.math.asin(kotlin.math.sqrt(h.coerceIn(0.0, 1.0)))
    }

    /** W23: the distance walked so far, in words ("340 m", "1.2 km"). */
    fun distance(points: List<Point>): String {
        val m = points.zipWithNext { a, b -> metres(a, b) }.sum()
        return if (m < 1000) "${m.toInt()} m" else BigDecimal(m / 1000).setScale(1, RoundingMode.HALF_UP).toPlainString() + " km"
    }

    /** W24: `start`'s `settings` (plain values); null when either limit is missing or not a number above 0. */
    fun limits(settings: Any?): Limits? {
        val map = settings as? Map<*, *> ?: return null
        fun number(key: String): BigDecimal? = map[key]?.toString()?.trim()?.toBigDecimalOrNull()?.takeIf { it.signum() > 0 }
        val accuracy = number("point_accuracy_m") ?: return null
        val max = number("max_points")?.toInt() ?: return null
        return Limits(accuracy.toDouble(), max)
    }

    /**
     * W25 (N16): `signed` for [session]: base64url without padding of the UTF-8 JSON `{user, site, session, points:
     * [[seq, latitude, longitude, accuracy_m, device_captured_at], ...], closed_at}`, `seq` 1..n in walking order and
     * each value as `add_points` sent it. [user] is the sign-in ID (`bootstrap` `user`). With [approval] (Z14, a new
     * zone's walk, signed under its own first line) the fields of the zone's approval follow, its name among them.
     */
    fun signed(user: String, site: String, session: String, points: List<Point>, closedAt: String, approval: ZoneApproval? = null): String {
        // W29: a typed corner's row carries its distance and direction too, as `add_points` sent them.
        val rows = points.mapIndexed { i, p -> listOf(i + 1, p.latitude, p.longitude, p.accuracyM, p.capturedAt) + if (p.typed) listOf(p.offsetM!!, p.bearing!!, p.by!!) else emptyList() }
        val json = Attendance.json(mapOf("user" to user, "site" to site, "session" to session, "points" to rows, "closed_at" to closedAt) + approval?.fields.orEmpty())
        return java.util.Base64.getUrlEncoder().withoutPadding().encodeToString(json.toByteArray(Charsets.UTF_8))
    }

    // ---- Corner points (P302; W27-W31).

    /** The server's default longest typed distances, used only while `bootstrap` could not be read. */
    val DEFAULT_CORNER_LIMITS = CornerLimits(50, 15)

    /** W34: why a corner walk may not finish yet (typed corners do not count). */
    fun stoodTooFew(least: Int) = "Stand on at least $least corners. Type a corner only when you cannot reach it."

    /**
     * W34 (#430, as the server counts): the corners stood on that count, in walking order; one counts only when it is at
     * least [MIN_STEP_M] from every one counted before it, so standing on one spot again and again counts once.
     */
    fun stoodCorners(points: List<Point>): Int {
        val counted = mutableListOf<Point>()
        for (p in points) if (!p.typed && counted.all { metres(it, p) >= MIN_STEP_M }) counted += p
        return counted.size
    }

    /** W34: enough corners stood on (not typed, [stoodCorners]) for the admin's fewest. */
    fun enoughStood(points: List<Point>, least: Int) = stoodCorners(points) >= least

    const val WAY_MISMATCH = "This walk was started along the edge, so a corner typed from a distance cannot be added. Cancel this walk and start again with \"Tap the corners\"."

    /** W33: the way of the person's own open walk named by `start` (true: the corners), or null when not named. */
    fun resumedWay(reply: Reply): Boolean? {
        val answer = reply as? Reply.Answer ?: return null
        if (answer.fields["code"] != "session_open" || answer.fields["yours"] != "true") return null
        return when (answer.fields["way"]) {
            "corners" -> true
            "walk" -> false
            else -> null
        }
    }

    /** W31 (#430): the server could not read the way of recording. */
    const val WAY_INVALID = "This walk could not be read. Start it again."

    const val CORNERS_OFF = "The admin has switched off tapping the corners. Walk along the edge instead."
    /** P302 (owner, 21 December 2026, #430): a corner walk refused `boundary_crosses`. */
    const val CORNERS_CROSS = "The corners cross over each other. Tap them in order around the site."
    const val CORNERS_WHAT = "Or stand at each corner and tap \"This is a corner\". Only those taps become points."
    const val CORNER_STAND = "Stand at a corner, then tap \"This is a corner\"."
    const val CORNER_FINDING = "Finding this phone's place. Hold still."
    const val CORNER_NEAR = "This is less than 5 m from the last corner, so it is not used. Go to the next corner and tap again."
    const val CORNER_TYPED_WHAT = "Stand at the nearest spot you can reach. Type how far the corner is from you, then hold the phone flat with its top pointing at the corner."
    const val COMPASS_UNSTEADY = "The compass is not steady. Move the phone in a figure of eight, away from steel and vehicles, or choose the direction yourself."
    const val NO_COMPASS = "This phone has no compass. Choose the direction of the corner."

    /** W30: the eight directions a person may pick, with their degrees from true north. */
    val DIRECTIONS = listOf("North" to 0.0, "North-east" to 45.0, "East" to 90.0, "South-east" to 135.0, "South" to 180.0, "South-west" to 225.0, "West" to 270.0, "North-west" to 315.0)

    /** W30: the direction's word, as said in a sentence ("south-west"). */
    fun direction(bearing: Double): String = DIRECTIONS[(((bearing % 360 + 360) % 360 + 22.5) / 45).toInt() % 8].first.lowercase()

    /** W30: a compass heading from magnetic north plus the place's declination (east positive), in whole degrees 0..359. */
    fun trueBearing(magnetic: Double, declination: Double): Double = Math.round(((magnetic + declination) % 360 + 360) % 360).toDouble() % 360

    fun compassLine(bearing: Double): String = "Direction: ${bearing.toInt()}°, ${direction(bearing)}, from the phone's compass."

    fun chosenLine(bearing: Double): String = "Direction: ${direction(bearing)}, chosen by you."

    /** W29: where a typed corner's direction came from: the phone's compass, or picked by hand. */
    const val COMPASS = "compass"
    const val HAND = "hand"
    private val BY = setOf(COMPASS, HAND)

    /** W29: the longest typed distance for a direction [byHand] or from the compass. */
    private fun longest(limits: CornerLimits, byHand: Boolean): Int = if (byHand) limits.handMaxM else limits.maxM

    /** W29: the typed distance in metres (to 0.1 m), or null when it is not a number from 1 to the limit. */
    fun typedDistance(text: String, limits: CornerLimits, byHand: Boolean): Double? =
        text.trim().replace(',', '.').toBigDecimalOrNull()?.setScale(1, RoundingMode.HALF_UP)?.toDouble()?.takeIf { it >= 1.0 && it <= longest(limits, byHand) }

    /** W29: what is wrong with the typed distance, or null when it can be used. [byHand]: no steady compass, or picked. */
    fun distanceProblem(text: String, limits: CornerLimits, byHand: Boolean): String? {
        val metres = text.trim().replace(',', '.').toBigDecimalOrNull()
        return when {
            metres != null && metres > BigDecimal(limits.maxM) -> "A corner may be at most ${limits.maxM} m from where you stand. Go nearer and try again."
            metres != null && byHand && metres > BigDecimal(limits.handMaxM) -> "Without the compass, a corner may be at most ${limits.handMaxM} m away. Go nearer and try again."
            typedDistance(text, limits, byHand) == null -> "Type a distance from 1 to ${longest(limits, byHand)} m."
            else -> null
        }
    }

    /**
     * W28, W29: a "This is a corner" tap (or a typed corner's spot, with [offsetM] and [bearing]) against the last
     * corner and the server's [limits]. A typed corner may be typed from where the last one was stood on.
     */
    fun tapCorner(latitude: Double, longitude: Double, accuracyM: Double, mock: Boolean, at: String, last: Point?, limits: Limits, offsetM: Double? = null, bearing: Double? = null, by: String? = null): Heard {
        if (mock) return Heard.Left(MADE_UP)
        if (!latitude.isFinite() || !longitude.isFinite() || !accuracyM.isFinite() || accuracyM <= 0.0) return Heard.Left(NO_ACCURACY)
        val accuracy = roundedUp(accuracyM)
        if (accuracy > limits.accuracyM) return Heard.Left(cornerTooRough(accuracy, limits.accuracyM))
        val point = Point(round7(latitude), round7(longitude), accuracy, at, offsetM, bearing, by)
        if (offsetM == null && last != null && last.offsetM == null && metres(last, point) < MIN_STEP_M) return Heard.Left(CORNER_NEAR)
        return Heard.Kept(point)
    }

    private fun cornerTooRough(accuracy: Double, limit: Double) =
        "This phone's place is known only within ${kotlin.math.ceil(accuracy).toInt()} m; " +
            "a corner needs ${limit.toInt()} m. Not used. Step into the open, away from walls and trees, and tap again."

    /** W28, W29: a kept corner in words. */
    fun cornerKept(number: Int, point: Point): String {
        val within = "within ${kotlin.math.ceil(point.accuracyM).toInt()} m."
        val offset = point.offsetM ?: return "Corner $number recorded, $within"
        val metres = BigDecimal(offset.toString()).stripTrailingZeros().toPlainString()
        // #430: a typed corner is only as good as the typed distance and direction: "about".
        return "Corner $number recorded: about $metres m to the ${direction(point.bearing ?: 0.0)} of where you stood. Your place was known $within"
    }
}
