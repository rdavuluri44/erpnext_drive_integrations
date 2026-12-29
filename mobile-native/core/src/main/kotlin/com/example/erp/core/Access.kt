package com.example.erp.core

import java.time.LocalDateTime

/**
 * What a person sees in the app, worked out from the server's facts about them only (production plan, piece 2;
 * MD, 1 December 2026: "each and every screen according to their roles"). Never from a job title the app guesses.
 * Hiding is not security: the server refuses whatever a person may not do (CLAUDE.md rule 4); this only keeps the
 * screens a person cannot use out of their way. Modules the admin switched off (B43) are taken away afterwards.
 *
 * Path table (one test per row in AccessTest):
 *
 * | Row | Who (the server's facts)                          | Sees, besides Cockpit, Tasks, Inbox, Chat, More, Alerts, Display, This phone |
 * |:----|:--------------------------------------------------|:-------------------------------------------------------------------------------|
 * | R1  | staff: a check-in site, an employee record         | My attendance, My HR                                                           |
 * | R2  | site supervisor (`sites[].supervisor`)             | + My team; no Faces (P159: supervisors mark, they no longer register faces)    |
 * | R3  | engineer (`sites[].verifier`)                      | + My team; no Faces either (P159)                                              |
 * | R4  | project manager (`sites[].approver`)               | no My team and no Faces: a PM marks nobody and registers no face (#218 c27242c1, G1); approvals in Inbox |
 * | R5  | who registers faces: `sites[].may_register` at any | + Faces of the team with the face files (P159: the site's HR Exec, the HR Head |
 * |     | site (P159)                                        | or the admin; never a PM, never a supervisor or engineer as such)              |
 * | R6  | admin (`manager`)                                  | + My team, + Faces where `may_register`, + Data trace; an admin also a PM      |
 * |     |                                                    | keeps My team, read only: marks nobody (`TeamFacts.marks`). Kept for moving    |
 * |     |                                                    | workers, which the app has no action for yet (cleanup 2.57 f)                  |
 * | R7  | management, no site role and no check-in site      | the five places and the phone's own screens only (Cockpit shows what roles allow) |
 * | R8  | no employee record                                 | no My attendance and no My HR                                                  |
 * | R9  | a mailbox (`has_mailbox`)                          | + Mail; without one, no Mail (the mail server would refuse the sign-in). The   |
 * |     |                                                    | server's `bootstrap` does not send `has_mailbox` yet (our ask 3.3): no Mail.   |
 * |     |                                                    | `mailboxes` (b74): the addresses, for the mail sign-in's own check (J5)       |
 * | R10 | a supervisor without the face files                | My team, but nobody can be marked (always by face, P155); never Faces          |
 * | R12 | a project manager at ANY site, also a supervisor   | no face work and no marking anywhere: no Faces, no My team, at no site (MD, Q1;|
 * |     | or engineer elsewhere (the server sends `supervisor`| #218 c27242c1: `bootstrap` says `supervisor` and `verifier` false everywhere) |
 * |     | and `verifier` false for them everywhere)          |                                                                                |
 * | R13 | HR or the admin who is also a site's approver      | as R12: a PM anywhere is one everywhere, whatever else they are (G1; the server|
 * |     |                                                    | refuses `face_enrol` with `not_allowed`, "HR and admin included")              |
 * | R14 | removing a face                                    | nobody (P159: `face_withdraw` is refused `no_manual_removal`; a face goes only |
 * |     |                                                    | when the employee leaves, and `face_people` lists it in `removed[]`)           |
 * | R15 | face work withdrawn (no face work by these facts)  | the workers' face records on the phone are wiped ([faceWithdrawn])             |
 * | R16 | Access requests under More, group Admin (AD0)      | always: the admin (`manager`), a project manager (`approver` at any site) and HR |
 * |     |                                                    | (`hr`, `hr_head`: an HR Head is a recorded confirmer of a new phone, b104);     |
 * |     |                                                    | anyone else (a line manager) only while `pending` lists them a request: the app |
 * |     |                                                    | reads it when More is shown ([accessRequests]; app FrameState.accessAlways)  |
 * | R17 | Phones and Number-check receivers under More,      | the admin (`manager`) only: both lists are the admin's on the key phone (the owner's |
 * |     | group Admin (AD5, AD6)                             | API.md "The admin's phone"); not the HR Head, a PM or anyone else ([adminLists])|
 * | R18 | Attendance exceptions under More, group Work (AD3) | the admin, HR (the HR Head and an HR Exec) and a project manager, whom the     |
 * |     |                                                    | server lists them to; nobody else (the server answers others `not_allowed`)    |
 * |     |                                                    | ([exceptions]). Who reviews one is the server's `can_review`                   |
 * | R19 | Faces to check under More, group Work (piece 2)    | a project manager (`approver` at any site) only: never the admin as such, nor  |
 * |     |                                                    | HR (P159: the PM of the worker's site decides) ([faceChecks]). Who decides     |
 * |     |                                                    | each one is the server's (`may_decide`, `can_approve`)                         |
 * | R20 | Teams under More, group Work (A3)                  | who asks for team setups and changes at any site (`sites[].may_request_team`:  |
 * |     |                                                    | the site's HR Exec, the HR Head, the admin; never a PM) ([teams])              |
 * | R21 | People in HR under More, group Work (R29)          | HR (`hr`) and the HR Head (`hr_head`) only ([hrArea]); the server's permissions |
 * |     |                                                    | decide every row they read                                                     |
 * | R22 | Read one personal record under More, group Work    | only who the server names (`answers_personal_records`: the owner, an HR Head   |
 * |     |                                                    | who is no administrator); never worked out from a role here                    |
 * |     |                                                    | ([personalRecords]). The server checks every call again                        |
 * | R23 | Mailboxes under More, group Work                   | only who the server names (`decides_mailboxes`: an HR Head who is no           |
 * |     |                                                    | administrator, the owner); never worked out from a role here                   |
 * |     |                                                    | ([decidesMailboxes]). The server checks every call again                       |
 * | R24 | Heads and administrators under More, group Admin   | only who the server names (`chooses_heads`: the owner; before the handover     |
 * |     |                                                    | the first administrator); never worked out from a role here ([choosesHeads]).  |
 * |     |                                                    | The server checks every call again                                             |
 *
 * Faces of the team (FACES) has its own entry under More for everyone who may register faces (`sites[].may_register`,
 * P159); inside My team, "Mark by face" shows at a site where the person is the supervisor or the engineer, and "Faces
 * of the team" only where they may also register there, both only with the face files (`TeamScreen`).
 * | R11 | a damaged or missing answer                        | only the phone's own screens: nothing is guessed                               |
 */
data class Facts(
    val employee: Boolean = false,
    val checkIn: Boolean = false,
    val supervises: Boolean = false,
    val verifies: Boolean = false,
    val approves: Boolean = false,
    val hr: Boolean = false,
    val manager: Boolean = false,
    val mailbox: Boolean = false,
    /** `bootstrap` `mailboxes`: every mailbox address the person reaches (J5: the mail sign-in must be one of them). */
    val mailboxes: List<String> = emptyList(),
    /** `sites[].may_register` at any site (P159): the site's HR Exec, the HR Head or the admin. */
    val registers: Boolean = false,
    /** `bootstrap` `hr_head` (P159): the HR Head, who by default confirms a project manager's day away from the site. */
    val hrHead: Boolean = false,
    /** R20: `sites[].may_request_team` at any site (P159): asks for team setups and changes. */
    val requestsTeam: Boolean = false,
    /** R22: `answers_personal_records`: answers an administrator's question about one personal record. */
    val answersRecords: Boolean = false,
    /** R23: `decides_mailboxes`: decides who opens a mailbox that is not their own. */
    val decidesMailboxes: Boolean = false,
    /** R24: `chooses_heads`: chooses the HR Head, the administrators and the heads of the departments. */
    val choosesHeads: Boolean = false,
)

/**
 * One item of `bootstrap` `granted` (contract round 6, "What the admin gave this app"): something the admin gave this
 * person beyond their roles' modules. It is shown only while it is in the list, and it gives no permission: every
 * call checks for itself. Nothing shows it yet (the receiver module and the site-boundary screen come later).
 *
 * | Row | `granted`                                                     | The app                                               |
 * |:----|:--------------------------------------------------------------|:------------------------------------------------------|
 * | G1  | `{module: number_receiver, state: testing or confirmed}`      | [Grant.NumberReceiver]                                |
 * | G2  | `{module: site_boundary, site, site_label, expires_at, expires_in_s}` | [Grant.SiteBoundary]; `site_label` null: none |
 * | G3  | a module this app does not know                               | left out, the rest stays                              |
 * | G4  | not a list, an item or a field that cannot be read            | the whole list is empty: never treated as granted     |
 * | G5  | from a start answer kept on the phone, or after sign-out      | none: only the server's last answer, in memory        |
 */
sealed interface Grant {
    /** The admin has this person's phone on as a number-check receiver; [state] `testing` or `confirmed`. */
    data class NumberReceiver(val state: String) : Grant

    /** An open invitation to record [site]'s boundary once; [expiresAt] in the site's time, [expiresInS] from the answer. */
    data class SiteBoundary(val site: String, val siteLabel: String?, val expiresAt: LocalDateTime, val expiresInS: Long) : Grant
}

/** The places on the bar and the screens under More that a person may be shown. */
enum class Screen { COCKPIT, TASKS, INBOX, CHAT, MORE, MY_ATTENDANCE, MY_TEAM, FACES, MY_HR, MAIL, ALERTS, DISPLAY, PHONE, TRACE }

object Access {
    /** The phone's own screens: always there, also when nothing is known about the person. */
    val PHONE_ONLY: Set<Screen> = setOf(Screen.MORE, Screen.ALERTS, Screen.DISPLAY, Screen.PHONE)

    private val HR_ROLES = setOf("HR User", "HR Manager")

    /** The server's `bootstrap` answer as plain values; null when it does not say who the person is (R11). */
    fun facts(answer: Map<String, Any?>): Facts? {
        if (SignIn.who(answer) == null) return null
        val sites = (answer["sites"] as? List<*>).orEmpty().mapNotNull { it as? Map<*, *> }
        fun any(flag: String) = sites.any { it[flag] == true }
        val roles = (answer["roles"] as? List<*>).orEmpty().mapNotNull { it as? String }
        return Facts(
            employee = (answer["employee"] as? String)?.isNotBlank() == true,
            checkIn = (answer["check_in_sites"] as? List<*>).orEmpty().isNotEmpty(),
            supervises = any("supervisor"), verifies = any("verifier"), approves = any("approver"),
            // `bootstrap` sends `hr` (true for HR Manager, HR User; P158), and then it decides alone; `roles` only in an
            // older answer without `hr`.
            hr = if ("hr" in answer) answer["hr"] == true else roles.any { it in HR_ROLES }, manager = answer["manager"] == true,
            mailbox = answer["has_mailbox"] == true,
            mailboxes = (answer["mailboxes"] as? List<*>).orEmpty().filterIsInstance<String>().filter { it.isNotBlank() },
            registers = any("may_register"), hrHead = answer["hr_head"] == true, requestsTeam = any("may_request_team"),
            answersRecords = answer["answers_personal_records"] == true,
            decidesMailboxes = answer["decides_mailboxes"] == true,
            choosesHeads = answer["chooses_heads"] == true,
        )
    }

    /**
     * Who does face work (marks the team by face, registers faces): supervisors, engineers, the HR Exec, the HR Head and
 * the admin (6fb435cb); never a
     * project manager. A project manager at any site is one everywhere (MD, Q1; #218 c27242c1, G1): no face work at any
     * site, also where they supervise (R12), and also when they are HR or the admin (R13).
     */
    fun faceWork(facts: Facts): Boolean =
        // 6fb435cb (owner's decision 11): face files only for supervisors, engineers, HR Execs (who register at their
        // project's sites), the HR Head and the admin; not for every HR user.
        !facts.approves && (facts.hrHead || facts.manager || facts.supervises || facts.verifies || facts.registers)

    private val RECEIVER_STATES = setOf("testing", "confirmed")

    /** G1 to G4: `bootstrap` `granted` (plain values), read strictly; anything damaged makes it empty. */
    fun granted(value: Any?): List<Grant> {
        val rows = value as? List<*> ?: return emptyList()
        return rows.mapNotNull { row ->
            val item = row as? Map<*, *> ?: return emptyList()
            fun text(key: String): String? {
                val v = item[key] ?: return null
                if (v !is String) return null
                return v.trim().takeIf { it.isNotEmpty() && it.none(Char::isISOControl) }
            }
            when (item["module"]) {
                "number_receiver" -> Grant.NumberReceiver(text("state")?.takeIf { it in RECEIVER_STATES } ?: return emptyList())
                "site_boundary" -> {
                    if (item["site_label"].let { it != null && text("site_label") == null }) return emptyList()
                    val seconds = (item["expires_in_s"] as? Number)?.takeIf { it is Int || it is Long }?.toLong()?.takeIf { it >= 0 } ?: return emptyList()
                    Grant.SiteBoundary(text("site") ?: return emptyList(), text("site_label"), Attendance.time(text("expires_at")) ?: return emptyList(), seconds)
                }
                is String -> null // G3: a newer server's module: not shown, never guessed
                else -> return emptyList()
            }
        }
    }

    /** R16: the Access requests list (AD0, AD1) under More always: the admin, a project manager, HR. The server decides each item. */
    fun accessRequests(facts: Facts?): Boolean = facts != null && (facts.manager || facts.approves || facts.hr || facts.hrHead)

    /** R17: Phones and Number-check receivers under More (AD5, AD6): the admin only. The server decides each call. */
    fun adminLists(facts: Facts?): Boolean = facts?.manager == true

    /** P215 (S8, b86): Site zones under More: the admin and a project manager. The server decides each call (`may_decide`). */
    fun zones(facts: Facts?): Boolean = facts != null && (facts.manager || facts.approves)

    /** R18: Attendance exceptions (AD3) under More: the admin, HR and a project manager. The server decides who reviews each one. */
    fun exceptions(facts: Facts?): Boolean = facts != null && (facts.manager || facts.hrHead || facts.hr || facts.approves)

    /** R20: Teams (A3): who asks for team setups and changes somewhere. The server decides each request. */
    fun teams(facts: Facts?): Boolean = facts?.requestsTeam == true

    /** R21 (R29 of the web-only gaps plan, DocLists L7): the HR area (people, their leave and attendance): HR and the HR Head. The server decides each read. */
    fun hrArea(facts: Facts?): Boolean = facts != null && (facts.hr || facts.hrHead)

    /** R22: the questions about one personal record (core PersonalRecords): only a clear yes of the server. */
    fun personalRecords(facts: Facts?): Boolean = facts?.answersRecords == true

    /** R23: who opens a mailbox that is not their own (core Mailboxes): only a clear yes of the server. */
    fun decidesMailboxes(facts: Facts?): Boolean = facts?.decidesMailboxes == true

    /** R24: who is HR Head, administrator or head of a department (core Installed): only a clear yes of the server. */
    fun choosesHeads(facts: Facts?): Boolean = facts?.choosesHeads == true

    /**
     * R19: Faces to check (piece 2): a project manager; and the HR Head (P290: the first face of a site's only project
     * manager is theirs to decide). The server decides each item.
     */
    fun faceChecks(facts: Facts?): Boolean = facts?.approves == true || facts?.hrHead == true

    /** R15: the person is known and has no face work: any face records of workers on this phone go. */
    fun faceWithdrawn(facts: Facts?): Boolean = facts != null && !faceWork(facts)

    /** What the person sees. [faceFiles]: the face files are on this phone and checked. [modules]: switched on (B43). */
    fun screens(facts: Facts?, faceFiles: Boolean, modules: Set<String>): Set<Screen> {
        if (facts == null) return PHONE_ONLY
        val out = (PHONE_ONLY + setOf(Screen.COCKPIT, Screen.TASKS, Screen.INBOX, Screen.CHAT)).toMutableSet()
        if (facts.employee && facts.checkIn) out += Screen.MY_ATTENDANCE
        if (facts.employee) out += Screen.MY_HR
        // R4, R12: a project manager anywhere marks nobody, so My team is not offered (they approve in Inbox). R6: the
        // admin keeps it (moving workers), and marks nobody there when also a PM.
        val team = facts.manager || (!facts.approves && (facts.supervises || facts.verifies))
        if (team) out += Screen.MY_TEAM
        // R5 (P159): only who may register at some site; R4, R12: never a project manager.
        if (faceFiles && facts.registers && !facts.approves) out += Screen.FACES
        if (facts.mailbox) out += Screen.MAIL
        if (facts.manager) out += Screen.TRACE
        // A module the admin switched off is not shown (B43); the phone's own screens stay.
        val module = mapOf(
            Screen.COCKPIT to "cockpit", Screen.TASKS to "tasks", Screen.INBOX to "inbox", Screen.CHAT to "chat", Screen.MAIL to "mail",
            Screen.MY_ATTENDANCE to "hr", Screen.MY_TEAM to "hr", Screen.FACES to "hr", Screen.MY_HR to "hr",
        )
        return out.filterTo(mutableSetOf()) { s -> module[s]?.let { it in modules } ?: true }
    }
}
