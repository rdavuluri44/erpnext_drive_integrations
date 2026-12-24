package com.example.erp.core

/*
 * The admin's jobs on the key phone (needs 8, 9, 10 on the project thread; MD, 8 December 2026: every admin action on
 * the phone too; MD, 13 December 2026: everything in the app). The owner's API.md "The admin's jobs from the key phone":
 * People (`admin_users`, `admin_role_set`, `admin_user_enable`), Settings (`admin_settings`, `admin_setting_set`) and
 * Site setup (`setup_options`, `save_site`, `create_shifts` with `reason` and `request_id` from the key phone). Every
 * change is a signed decision (one fingerprint, `X-Signed-Decision`), with a reason of 5 to 1,000 characters, sent once
 * under one request ID; the server keeps each request ID (`request_log.once`), so a kept one is sent again unchanged.
 * Offered only to the admin (`manager` of the start answer) and only on a server whose contract has these calls
 * ([ADMIN_CONTRACTS]); the server decides again on every call. These rules only read its answers.
 *
 * Path table (one test per row in AdminPhoneTest, named by its number):
 *
 * | #    | Part                  | Valid row                                                  | Invalid row / edge                                   |
 * |------|-----------------------|------------------------------------------------------------|------------------------------------------------------|
 * | AP1  | the server has them   | a contract in [ADMIN_CONTRACTS], or one this app does not  | a known contract without them: nothing offered       |
 * |      |                       | know (newer)                                                |                                                      |
 * | AP2  | the people list       | items with user, enabled, roles; assignable; count, limit  | no list, a row without user or enabled, a role that  |
 * |      |                       |                                                            | is no text: unreadable                               |
 * | AP3  | a person's steps      | give each assignable role not held, take each held one;    | one's own account: none; Administrator's roles not   |
 * |      |                       | switch off when on, on when off                            | on the list: not offered                             |
 * | AP4  | what is sent          | user, role, action add/remove or enabled 0/1, reason       | a reason problem, a step not offered: not sent       |
 * |      |                       | (trimmed), request_id                                      |                                                      |
 * | AP5  | the answer            | done: the step's words; nothing_to_do: already so          | another code: "could not be read", never done        |
 * | AP6  | refusals              | each code of API.md its sentence                           | an unknown code: the signature or request-ID words   |
 * | AP7  | the settings pages    | pages with items: key, label, value, default, range,       | no pages, an item without key or label, a flag that  |
 * |      |                       | owner_only, may_change; values as text, lists line by line | is no true/false: unreadable                         |
 * | AP8  | a setting's change    | may_change: page, key, value (text; empty: the default),   | may_change false: read only with the owner's words;  |
 * |      |                       | reason, request_id                                         | the same value as now, a reason problem: not sent    |
 * | AP9  | setup options         | companies, projects, shifts, users, assets                 | a list missing or damaged: unreadable                |
 * | AP10 | a site read           | the Field Site with members (their `enabled`, verifier,    | no name, site name or `modified`, no `members` or    |
 * |      |                       | department) and assets, and its `modified`, as the form    | `assets` key: unreadable (never taken as empty)      |
 * | AP11 | the site's problems   | name, company, project, both shifts, at least one member,  | each missing one: its sentence; latitude past 90,    |
 * |      |                       | numbers where numbers go                                   | longitude past 180, a negative radius: its sentence  |
 * | AP12 | the payload           | every field `save_site` sets, members and assets whole,    | (save_site replaces members and assets: never a part;|
 * |      |                       | each member's `enabled`, the site's `modified` as read     | a site changed since: `stale_decision`)              |
 * | AP14 | the settings found    | by words in the label, meaning, example or topic; the      | "One site only" is not offered until the server says |
 * |      | (AD15)                | filters Changed, Owner only, One site only, together        | what a setting affects (`scope_type`)                |
 * | AP15 | the settings grouped  | by the server's `topic`, else by its page                  | (never guessed from a label)                         |
 * | AP13 | People: block         | "Block this person now" (`person_block`) for anyone but    | one's own: not offered                               |
 * |      |                       | oneself, next to switching off                             |                                                      |
 */

/** One desk user of `admin_users`. [user] is sent, never shown (a mail address). */
data class AdminUser(val user: String, val fullName: String?, val enabled: Boolean, val roles: List<String>, val admin: Boolean, val own: Boolean) {
    val person: String get() = Format.person(fullName, null) ?: "Name not known"
}

/** `admin_users`' answer: [assignable] the roles the admin may give or take on the phone. */
data class AdminUsers(val items: List<AdminUser>, val count: Int, val limit: Int, val assignable: List<String>)

/** A change to one person: [role] for a role step, null for switching the account. */
data class PeopleStep(val kind: Kind, val role: String? = null) {
    enum class Kind(val method: String) { GIVE(AdminPhone.ROLE_SET), TAKE(AdminPhone.ROLE_SET), OFF(AdminPhone.USER_ENABLE), ON(AdminPhone.USER_ENABLE), BLOCK(AdminLists.BLOCK) }

    val button: String
        get() = when (kind) {
            Kind.GIVE -> "Give the role $role"
            Kind.TAKE -> "Take the role $role away"
            Kind.OFF -> "Turn off company system access"
            Kind.ON -> "Turn on company system access"
            Kind.BLOCK -> "Block this person now"
        }
}

/** One setting of `admin_settings`: [value] and [default] as text (a list one item per line; empty: the default applies). */
data class AdminSetting(
    val page: String, val key: String, val label: String, val value: String, val default: String, val range: String?,
    val ownerOnly: Boolean, val mayChange: Boolean, val list: Boolean,
    /** AD15: its meaning, an example, its plain topic and what it affects (`site`), once the server sends them; until then null. */
    val why: String? = null, val example: String? = null, val topic: String? = null, val scopeType: String? = null,
) {
    /** AP14: a value of its own that differs from the default (10 and 10.0 are the same, and so are 07:00 and 7:00:00). */
    val changed: Boolean
        get() {
            val (mine, usual) = value.trim() to default.trim()
            if (mine.isEmpty() || mine == usual) return false
            val (from, to) = seconds(mine) to seconds(usual)
            if (from != null && to != null) return from != to
            val (a, b) = mine.toBigDecimalOrNull() to usual.toBigDecimalOrNull()
            return a == null || b == null || a.compareTo(b) != 0
        }

    /** A time of day in seconds, however the server writes it ("07:00", "7:00:00"); null: no time. */
    private fun seconds(text: String): Int? =
        Regex("(\\d{1,2}):(\\d{2})(?::(\\d{2}))?").matchEntire(text)?.destructured?.let { (h, m, s) -> h.toInt() * 3600 + m.toInt() * 60 + (s.toIntOrNull() ?: 0) }

    /** The only values it takes, where the server lists them: the approvers of "Who approves what". Empty: typed. */
    val choices: List<String> get() = if (page == AdminPhone.APPROVALS) range?.split(",")?.map { it.trim() }?.filter { it.isNotEmpty() }.orEmpty() else emptyList()
}

/** AP14: the filters over the settings. */
enum class SettingFilter(val word: String, val takes: (AdminSetting) -> Boolean) {
    CHANGED("Changed", { it.changed }), OWNER("Owner only", { it.ownerOnly }), SITE("One site only", { it.scopeType == "site" }),
}

data class SettingsPage(val page: String, val items: List<AdminSetting>) {
    val title: String get() = AdminPhone.pageTitle(page)
}

/** A choice of `setup_options`: [name] is sent, [words] shown; [company] where the row has one. */
data class SetupChoice(val name: String, val words: String, val company: String? = null)

data class SetupOptions(val companies: List<SetupChoice>, val projects: List<SetupChoice>, val shifts: List<SetupChoice>, val users: List<SetupChoice>, val assets: List<SetupChoice>)

/** One member row of a site; [verifier] and [department] are kept as read (the computer's form sets them). */
data class SiteMember(val user: String, val teamRole: String, val verifier: String? = null, val department: String? = null, val enabled: Boolean = true)

/** A site as the phone edits it; the numbers as typed. [name] null: a new site. */
data class SiteForm(
    val name: String? = null, val siteName: String = "", val company: String = "", val project: String = "", val dayShift: String = "",
    val nightShift: String = "", val latitude: String = "", val longitude: String = "", val radiusM: String = "0",
    val maximumAccuracyM: String = "200", val engineerVerification: Boolean = false, val teamPhotoRequired: Boolean = true,
    val poorGpsSite: Boolean = false, val members: List<SiteMember> = emptyList(), val assets: List<String> = emptyList(),
    /** The site's `modified` as read: sent back, so a site changed since is refused (`stale_decision`). */
    val modified: String? = null,
)

/** A site in the list (`frappe.client.get_list` on Field Site). */
data class SiteRow(val name: String, val siteName: String, val company: String?, val enabled: Boolean)

object AdminPhone {
    private const val HR = "erpnext_drive_integrations.custom_hr.api."
    const val USERS = HR + "admin_users"
    const val ROLE_SET = HR + "admin_role_set"
    const val USER_ENABLE = HR + "admin_user_enable"
    const val SETTINGS = HR + "admin_settings"
    const val SETTING_SET = HR + "admin_setting_set"
    const val SETUP_OPTIONS = HR + "setup_options"
    const val SAVE_SITE = HR + "save_site"
    const val CREATE_SHIFTS = HR + "create_shifts"
    const val SITE_DOCTYPE = "Field Site"

    /** The settings pages the start page opens on their own. */
    const val APPROVALS = "approvals"
    const val FACE = "face"

    /** The pages the settings version counts (`app_settings.record_version`: the phone app's and the face check's; no other). */
    private val VERSIONED = setOf("app", FACE)

    /** Which settings this phone works with, above the pages the number is about ([page] null: all of them); null: nothing to say (0: never changed). */
    fun versionLine(version: Int?, page: String?): String? =
        if (version == null || version <= 0 || (page != null && page !in VERSIONED)) null else "Phone app and face check settings on this phone: version $version."

    /** One site with its tables, read as the admin (ERPNext's permissions decide). */
    const val SITE_GET = "frappe.client.get"

    /** The signed changes of this file (core SignedDecision.METHODS). */
    val CHANGES = setOf(ROLE_SET, USER_ENABLE, SETTING_SET, SAVE_SITE, CREATE_SHIFTS)

    /** AP1: the contracts with the admin's phone calls: `fa6ff30a58d0` (needs 8, 9, 10 after the Opus review, 14 Dec 2026),
     *  and the owner's main after merging #362 `215c6c8cbc7d` (14 Dec 2026; #364's and #360's main did not have them),
     *  and #383 `ca1b57b0b8a3` (HR's writes on that main, 15 Dec 2026), and P299 `4eb884e227ec` (the owner's main with P284, 18 Dec) and `3048e22cb2b4` (P299 on it; `70f315748538` after the P293-to-P299 renumber, 19 Dec) (alert retries, 17 Dec 2026),
     *  and P288 (site entry and exit times) `db4e6b1afd16` (the owner's main 28cdbc4b, after P284 `4eb884e227ec`), `8ae66ec98b64` (his mains 916d33b6 and 4304fa58) `3e67820e6eab` (his main d24a8c70, 19 Dec 2026) and `272004e00d84` (P288 on his main b3d1db70, 20 Dec 2026),
     *  and #391 (HR's requests) `fedeecfdd66f`, `ca564738c547`, `84283ae39460`, `fc2bda881496`, `16a549d1e82a` (on the owner's main 83b6feab, 20 Dec 2026),
     *  and P291 (#419, the approver's role) on #391: `0fa4b2bb04ff`, `2f58301064fe`, `c6c9bc675119`, `020a21ee72f5`,
     *  and P298 (a zone drawn on the map) on P302 (#430 `2d87382645f9`): `6dbc54010b83`, `21970997e75f`; on the owner's main 6e7fe5b7 `3140ae79b584`, `18bc581c5304`, `5612f99a564c`. */
    val ADMIN_CONTRACTS = setOf("fa6ff30a58d0", "215c6c8cbc7d", "ca1b57b0b8a3", "a3beb9083b9d", "04853b047267", "e364eb40225b", "4eb884e227ec", "3048e22cb2b4", "70f315748538", "b00727192a23", "0a9857c26983", "fd05fb30087d", "d594da4ad1f9", "db4e6b1afd16", "8ae66ec98b64", "3e67820e6eab", "272004e00d84", "fedeecfdd66f", "ca564738c547", "84283ae39460", "fc2bda881496", "16a549d1e82a", "0fa4b2bb04ff", "2f58301064fe", "c6c9bc675119", "020a21ee72f5", "cd5d3d2ab7ee", "8e95269e8bd6", "2d87382645f9", "fe2180b24980", "1311a1388d16", "6798e23f5201", "490ec160f0ec", "b1d0ba18307e", "72a591ce189d", "b931936690b6", "cf96263c3e3f", "98e28489cc68", "45c1662f4a50", "6fb98e0d2abf", "274a0b14753c", "3318ed07602a", "1c7fd88a7909", "bfb2db5c9d8d", "dc89fc661a31", "e3f44921a022", "6dbc54010b83", "21970997e75f", "3140ae79b584", "18bc581c5304", "5612f99a564c", "95a2582b83b6", "29eb5338091d", "b71032abb88e", "132a8f3b2130", "253800c10e1c", "0286ab0788c0", "38d2e50222a1", "d9f69f66ef7c", "cbed8e6f3223", "a425e6c41bbe", "dd07727b38fe", "329b15b3ff9e", "89153dbb3a2b", "6b84afbca833", "015040a7ec2c", "e48a71ca195e", "43c4b34fe2cb", "0d1b73eaf3e8", "e793d4c20318", "670cb2b9816b", "af5aaa1d110a", "fc477f994ced", "adeba4b6ab75", "f23f9c9640d5", "dae1d1feaab7")

    /** AP1: a known contract without them offers nothing; an unknown one may be newer and is tried (the server decides). */
    fun server(contract: String?): Boolean = contract !in SignIn.KNOWN_CONTRACTS - ADMIN_CONTRACTS

    // P242 (owner's review): switching off also makes their phone delete the workers' faces and their unsent work (DA-1);
    // Block deletes nothing on the phone.
    // P242 (owner, 14 December 2026): "Company system access off" turns off the company system only, not the person's sign-in;
    // Block is the full cut-off.
    const val OFF_WARNING = "Turning off company system access signs them out of the company system and its app at once. " +
        "Their phone then deletes the workers' faces and anything they had not sent yet. " +
        "It does NOT stop their sign-in, mail and files: those still work. For a full cut-off, use \"Block this person now\" on their page instead; " +
        "blocking deletes nothing on their phone."
    const val OWNER_ONLY = "Only the owner can change this security setting."

    /** Under [OWNER_ONLY] on the setting's own page. */
    const val OWNER_ONLY_READ = "You can read it here."

    /**
     * SD6 for a setting, a person's roles and account, and a block (owner, 22 December 2026): no promise that it is sent by
     * itself, because the server takes a late one only within `decision_signature_seconds` (120 by default); it may also be
     * done already, only its answer lost.
     */
    const val KEPT = "No answer yet. This must reach the company system within 2 minutes. When there is a connection, open this again and look before you do it again."
    const val OWN_ACCOUNT = "You cannot change your own account. Another admin must do it."
    const val PROFILE_NOTE = "Roles from the list the owner allows can be given or taken here."

    /** Team roles of a site member, with their words (the Field Site Member's options). */
    val TEAM_ROLES = linkedMapOf("Supervisor" to "Supervisor", "Verifier" to "Engineer", "Approver" to "Project manager", "HR Exec" to "HR Exec", "Staff" to "Staff")

    fun roleWords(teamRole: String): String = TEAM_ROLES[teamRole] ?: teamRole

    private object BAD

    private fun Map<String, Any?>.text(key: String): Any? = when (val v = this[key]) {
        null -> null
        is String -> v.trim().takeIf { it.isNotEmpty() }
        is Int, is Long, is Double -> v.toString()
        else -> BAD
    }

    private fun rows(value: Any?): List<Map<String, Any?>>? = (value as? List<*>)?.map { row ->
        (row as? Map<*, *>)?.entries?.associate { it.key.toString() to it.value } ?: return null
    }

    private fun texts(value: Any?): List<String>? = (value as? List<*>)?.map { it as? String ?: return null }

    // ---------- people ----------

    /** AP2: `admin_users`' answer (the lists nested, the numbers as text); null when it cannot be read. */
    fun users(items: Any?, count: String?, limit: String?, assignable: Any?): AdminUsers? {
        val list = rows(items)?.map { row ->
            AdminUser(
                user = row.text("user") as? String ?: return null,
                fullName = row.text("full_name").let { if (it === BAD) return null else it as String? },
                enabled = row["enabled"] as? Boolean ?: return null,
                roles = if (row["roles"] == null) emptyList() else texts(row["roles"]) ?: return null,
                admin = row["admin"] as? Boolean ?: false,
                own = row["own"] as? Boolean ?: false,
            )
        } ?: return null
        val roles = if (assignable == null) emptyList() else texts(assignable) ?: return null
        return AdminUsers(list, count?.trim()?.toIntOrNull() ?: list.size, limit?.trim()?.toIntOrNull() ?: list.size, roles)
    }

    /** AP3: what the admin may do with [person]: each allowed role given or taken, the account on or off. Never one's own. */
    fun steps(person: AdminUser, assignable: List<String>): List<PeopleStep> {
        if (person.own) return emptyList()
        val roles = assignable.map { role -> PeopleStep(if (role in person.roles) PeopleStep.Kind.TAKE else PeopleStep.Kind.GIVE, role) }
        return roles + PeopleStep(if (person.enabled) PeopleStep.Kind.OFF else PeopleStep.Kind.ON) + PeopleStep(PeopleStep.Kind.BLOCK)
    }

    /** AP4: the fields of one step, or null when it may not be sent (the request ID is added once signed). */
    fun peopleArgs(person: AdminUser, step: PeopleStep, assignable: List<String>, reason: String): Map<String, String?>? {
        if (step !in steps(person, assignable) || Presence.reasonProblem(reason) != null) return null
        return when (step.kind) {
            PeopleStep.Kind.GIVE, PeopleStep.Kind.TAKE ->
                mapOf("user" to person.user, "role" to step.role, "action" to if (step.kind == PeopleStep.Kind.GIVE) "add" else "remove", "reason" to reason.trim())
            PeopleStep.Kind.OFF, PeopleStep.Kind.ON -> mapOf("user" to person.user, "enabled" to if (step.kind == PeopleStep.Kind.ON) "1" else "0", "reason" to reason.trim())
            PeopleStep.Kind.BLOCK -> mapOf("user" to person.user, "reason" to reason.trim())
        }
    }

    /** One request ID per person, step and reason: a retry is the same request. */
    fun peopleKey(person: AdminUser, step: PeopleStep, reason: String): String = listOf("people", person.user, step.kind.name, step.role.orEmpty(), reason.trim()).joinToString("\n")

    /** AP5: the answer in words; [ok] false when it cannot be read as done. */
    fun peopleResult(step: PeopleStep, fields: Map<String, String?>): Pair<Boolean, String> = when (fields["code"]) {
        "done" -> true to when (step.kind) {
            PeopleStep.Kind.GIVE -> "Given: ${step.role}."
            PeopleStep.Kind.TAKE -> "Taken away: ${step.role}."
            PeopleStep.Kind.OFF -> "Company system access is off. They are signed out of the company system. Their sign-in, mail and files still work."
            PeopleStep.Kind.ON -> "Company system access is on. They can use the company system again."
            PeopleStep.Kind.BLOCK -> "Blocked."
        }
        "nothing_to_do" -> true to when (step.kind) {
            PeopleStep.Kind.GIVE -> "They already had this role. Nothing was changed."
            PeopleStep.Kind.TAKE -> "They did not have this role. Nothing was changed."
            PeopleStep.Kind.OFF -> "Company system access was already off. Nothing was changed."
            PeopleStep.Kind.ON -> "Company system access was already on. Nothing was changed."
            PeopleStep.Kind.BLOCK -> "Nothing was left to block."
        }
        else -> false to "The answer could not be read. Read the list again."
    }

    /** AP6: the plain sentence of a refusal of any change here; null for a code this app does not know. */
    fun refusal(code: String?): String? = when (code) {
        "not_allowed" -> "Only the admin can do this."
        "own_request" -> OWN_ACCOUNT
        "reason_needed" -> Presence.REASON_SHORT
        "not_found" -> "This person was not found. Read the list again."
        "action_invalid" -> "This step is not known to the company system. Update the app."
        "role_not_allowed" -> "This role cannot be given or taken on the phone."
        "last_admin" -> "They are the last admin. Make someone else an admin first."
        "role_profile" -> "This account takes its roles from a role profile, so its roles cannot be changed one by one. Change the profile, or ask the owner."
        // P242: say why: the owner's accounts, and roles the admin may not give, are the owner's (the server's words).
        "owner_only" -> "Only the owner can do this. It touches the owner's account or rights only the owner gives."
        // P242: a rule of the system refused the account change; the server's own sentence says which (null: shown as sent).
        "account_rule" -> null
        "not_desk_user" -> "Roles are changed only for staff accounts of the company system."
        "signin_service_error" -> "The login service could not be checked, so nothing was changed. Try again later."
        "page_unknown", "setting_unknown" -> "This setting is not known to the company system. Read the settings again."
        "stale_decision", "changed" -> "It was changed by someone else since you opened it, so nothing was saved. Open it again and decide again."
        "pm_also_marks" -> "One person cannot be the project manager and also a supervisor, engineer or HR Exec of the site."
        "self_added" -> "You cannot add yourself to a site. Another admin must do it."
        "phone_only", "apple_pay_limit" -> "Do this on your key phone."
        "no_check_in" -> "Check in for today first, then do this."
        "away_today" -> "You are absent or on leave today, so you cannot do this."
        "key_suspended" -> "Your own key is suspended. Ask HR or the admin."
        else -> SignedDecision.sentence(code) ?: Requests.sentence(code)
    }

    /** After these what is on screen is out of date: only reading the list again helps. */
    fun stale(code: String?): Boolean = code in setOf("not_found", "page_unknown", "setting_unknown", "stale_decision", "changed")

    // ---------- settings ----------

    private val PAGE_TITLES = linkedMapOf(
        "app" to "Phone app", "face" to "Face check", "signup" to "Phone sign-up", "approvals" to "Who approves what",
        "exceptions" to "Attendance problems", "crash" to "Crash reports", "notifications" to "Reminders and notices",
    )

    fun pageTitle(page: String): String = PAGE_TITLES[page] ?: page.replace('_', ' ').replaceFirstChar { it.uppercase() }

    /** A value as text: a list one item per line; null nothing. [BAD] for a map. */
    private fun shown(value: Any?): Any? = when (value) {
        null -> ""
        is String -> value
        is Boolean -> if (value) "1" else "0"
        is Int, is Long -> value.toString()
        is Double -> if (value % 1.0 == 0.0 && kotlin.math.abs(value) < 1e15) value.toLong().toString() else value.toString()
        is List<*> -> value.joinToString("\n") { it?.toString().orEmpty() }
        else -> BAD
    }

    /** AP7: `admin_settings`' `pages`; null when they cannot be read. */
    fun settings(pages: Any?): List<SettingsPage>? = rows(pages)?.map { page ->
        val name = page.text("page") as? String ?: return null
        SettingsPage(
            name,
            rows(page["items"])?.map { item ->
                val value = shown(item["value"])
                val default = shown(item["default"])
                if (value === BAD || default === BAD) return null
                val range = item.text("range")
                if (range === BAD) return null
                AdminSetting(
                    page = name, key = item.text("key") as? String ?: return null, label = item.text("label") as? String ?: return null,
                    value = value as String, default = default as String, range = range as String?,
                    ownerOnly = item["owner_only"] as? Boolean ?: return null, mayChange = item["may_change"] as? Boolean ?: return null,
                    list = item["value"] is List<*> || item["default"] is List<*>,
                    // Words only: something that is no text is not shown, and spoils nothing else.
                    why = item.text("why") as? String, example = item.text("example") as? String, topic = item.text("topic") as? String, scopeType = item.text("scope_type") as? String,
                )
            } ?: return null,
        )
    }

    /** AP14: the filters that make sense for [items]: by site only once the server says what a setting affects. */
    fun filters(items: List<AdminSetting>): List<SettingFilter> = SettingFilter.entries.filter { it != SettingFilter.SITE || items.any { item -> item.scopeType != null } }

    /** AP14, AP15: the settings found by [typed] and all of [filters], under their topic (else their page), as the server orders them. */
    fun found(pages: List<SettingsPage>, typed: String = "", filters: Set<SettingFilter> = emptySet()): Map<String, List<AdminSetting>> = pages
        .flatMap { page -> page.items.map { (it.topic ?: page.title) to it } }
        .filter { (heading, item) -> filters.all { it.takes(item) } && AdminConsole.hasWords(typed, item.label, item.why, item.example, heading) }
        .groupBy({ it.first }, { it.second })

    /** The value in a line: "Default (7)" when empty. [value]: another one than the setting's own (what it is changed to). */
    fun valueWords(item: AdminSetting, value: String = item.value): String = when {
        value.isNotBlank() -> value.lines().map { it.trim() }.filter { it.isNotEmpty() }.joinToString(", ")
        item.default.isNotEmpty() -> "Default (${item.default.replace("\n", ", ")})"
        else -> "Not set"
    }

    /** AP8: why [value] cannot be the new one, or null. */
    fun valueProblem(item: AdminSetting, value: String): String? = when {
        !item.mayChange -> OWNER_ONLY
        value.trim() == item.value.trim() -> "This is the value now. Change it first."
        else -> null
    }

    /** AP8: why the change cannot go yet, or null. */
    fun settingProblem(item: AdminSetting, value: String, reason: String): String? = valueProblem(item, value) ?: Presence.reasonProblem(reason)

    /** AP8: the fields of one change, or null when it may not be sent. Empty: the default applies. */
    fun settingArgs(item: AdminSetting, value: String, reason: String): Map<String, String?>? {
        if (settingProblem(item, value, reason) != null) return null
        val sent = if (item.list) value.lines().map { it.trim() }.filter { it.isNotEmpty() }.joinToString("\n") else value.trim()
        // Review 3: the value as read goes too, so a change made since is refused (`stale_decision`), never overwritten.
        return mapOf("page" to item.page, "key" to item.key, "value" to sent, "before" to item.value, "reason" to reason.trim())
    }

    fun settingKey(item: AdminSetting, value: String, reason: String): String = listOf("setting", item.page, item.key, value.trim(), reason.trim()).joinToString("\n")

    /**
     * What was saved, old and new: the new one as the server stored it ([stored], its answer's `value`), else as sent
     * ([value]); never a version number, which the answer does not give.
     */
    fun settingResult(item: AdminSetting, value: String, fields: Map<String, String?>, stored: Any? = fields["value"]): Pair<Boolean, String> =
        if (fields["code"] == "done") true to "Saved. ${change(item, if ("value" in fields) shown(stored) as? String ?: value else value)}." else false to "The answer could not be read. Read the settings again."

    /** "Grace minutes: 15 -> 20". */
    fun change(item: AdminSetting, value: String): String = "${item.label}: ${valueWords(item)} -> ${valueWords(item, value)}"

    /** `setting_invalid` carries the page's own sentence; shown as the server wrote it. */
    fun settingRefusal(code: String?, message: String?): String? =
        if (code == "setting_invalid") (message?.takeIf { it.isNotBlank() }?.let { "Not saved: $it" } ?: "This value is not accepted. Check the allowed values.") else refusal(code)

    // ---------- site setup ----------

    private fun choices(value: Any?, words: String, company: Boolean = false): List<SetupChoice>? = rows(value)?.map { row ->
        val name = row.text("name") as? String ?: return null
        val shown = row.text(words).let { if (it === BAD) return null else it as String? }
        // Review 4: a login (a mail address) is never shown; a person without a name is "Name not known".
        val label = listOf(shown, name).firstOrNull { it != null && '@' !in it } ?: "Name not known"
        SetupChoice(name, label, if (company) (row.text("company") as? String) else null)
    }

    /** AP9: `setup_options`' answer (the lists nested); null when it cannot be read. */
    fun options(companies: Any?, projects: Any?, shifts: Any?, users: Any?, assets: Any?): SetupOptions? {
        return SetupOptions(
            choices(companies, "name") ?: return null,
            choices(projects, "project_name", company = true) ?: return null,
            choices(shifts, "name") ?: return null,
            choices(users, "full_name") ?: return null,
            choices(assets, "asset_name", company = true) ?: return null,
        )
    }

    /** The site list (`frappe.client.get_list`); null when it cannot be read. */
    fun sites(value: Any?): List<SiteRow>? = rows(value)?.map { row ->
        val name = row.text("name") as? String ?: return null
        SiteRow(name, row.text("site_name") as? String ?: name, row.text("company") as? String, row["enabled"].let { it == null || it == 1 || it == 1L || it == true })
    }

    /** The site list's arguments. */
    val SITE_LIST_ARGS = mapOf(
        "doctype" to SITE_DOCTYPE, "fields" to """["name","site_name","company","enabled"]""", "order_by" to "site_name asc", "limit_page_length" to "500",
    )

    private fun number(value: Any?): String = when (val v = shown(value)) {
        is String -> v
        else -> ""
    }

    /** AP10: one site as `frappe.client.get` answers (the tables nested); null when it cannot be read. */
    fun site(fields: Map<String, Any?>): SiteForm? {
        val name = fields.text("name") as? String ?: return null
        fun flag(key: String, default: Boolean) = when (val v = fields[key]) {
            null -> default
            is Boolean -> v
            is Number -> v.toInt() != 0
            is String -> v.trim() == "1"
            else -> default
        }
        return SiteForm(
            name = name, siteName = fields.text("site_name") as? String ?: return null,
            company = fields.text("company") as? String ?: "", project = fields.text("project") as? String ?: "",
            dayShift = fields.text("day_shift") as? String ?: "", nightShift = fields.text("night_shift") as? String ?: "",
            latitude = number(fields["latitude"]), longitude = number(fields["longitude"]),
            radiusM = number(fields["radius_m"]), maximumAccuracyM = number(fields["maximum_accuracy_m"]),
            engineerVerification = flag("engineer_verification", false), teamPhotoRequired = flag("team_photo_required", true),
            poorGpsSite = flag("poor_gps_site", false),
            // Review 1: a missing table is unreadable, never empty (saving would wipe it).
            members = (rows(fields["members"]) ?: return null).map { row ->
                SiteMember(
                    row.text("user") as? String ?: return null, row.text("team_role") as? String ?: return null, row.text("verifier") as? String,
                    row.text("department") as? String, enabled = row["enabled"].let { it == null || it == true || it == 1 || it == 1L || it == "1" },
                )
            },
            assets = (rows(fields["assets"]) ?: return null).map { it.text("asset") as? String ?: return null },
            modified = fields.text("modified") as? String ?: return null,
        )
    }

    private fun decimal(text: String): Double? = text.trim().takeIf { it.isNotEmpty() }?.toDoubleOrNull()

    /** AP11: why the site cannot be saved yet (the first problem), or null. */
    fun siteProblem(form: SiteForm, reason: String): String? = when {
        form.siteName.isBlank() -> "Give the site a name."
        form.company.isBlank() -> "Choose the company."
        form.project.isBlank() -> "Choose the project."
        form.dayShift.isBlank() || form.nightShift.isBlank() -> "Choose the day shift and the night shift."
        form.latitude.isNotBlank() && decimal(form.latitude)?.let { it in -90.0..90.0 } != true -> "The latitude is a number from -90 to 90."
        form.longitude.isNotBlank() && decimal(form.longitude)?.let { it in -180.0..180.0 } != true -> "The longitude is a number from -180 to 180."
        decimal(form.radiusM)?.let { it >= 0 } != true -> "The radius is a number of metres, 0 or more."
        decimal(form.maximumAccuracyM)?.let { it > 0 } != true -> "The most allowed place error is a number of metres above 0."
        form.members.isEmpty() -> "Add at least one person to the site."
        form.name != null && form.modified == null -> "Read the site again before you save it."
        else -> Presence.reasonProblem(reason)
    }

    /** AP12: `save_site`'s payload: every field it sets, the members and assets whole (it replaces them). */
    fun payload(form: SiteForm): String = Attendance.json(
        linkedMapOf<String, Any?>(
            "name" to form.name, "modified" to form.modified?.takeIf { form.name != null }, "site_name" to form.siteName.trim(), "company" to form.company, "project" to form.project,
            "day_shift" to form.dayShift, "night_shift" to form.nightShift, "latitude" to decimal(form.latitude),
            "longitude" to decimal(form.longitude), "radius_m" to decimal(form.radiusM), "maximum_accuracy_m" to decimal(form.maximumAccuracyM),
            "engineer_verification" to if (form.engineerVerification) 1 else 0, "team_photo_required" to if (form.teamPhotoRequired) 1 else 0,
            "poor_gps_site" to if (form.poorGpsSite) 1 else 0,
            "members" to form.members.map { linkedMapOf("user" to it.user, "team_role" to it.teamRole, "verifier" to it.verifier, "department" to it.department, "enabled" to if (it.enabled) 1 else 0) },
            "assets" to form.assets,
        ).filterValues { it != null },
    )

    fun siteArgs(form: SiteForm, reason: String): Map<String, String?>? =
        if (siteProblem(form, reason) != null) null else mapOf("payload" to payload(form), "reason" to reason.trim())

    fun siteKey(form: SiteForm, reason: String): String = listOf("site", payload(form), reason.trim()).joinToString("\n")

    fun shiftsArgs(reason: String): Map<String, String?>? = if (Presence.reasonProblem(reason) != null) null else mapOf("reason" to reason.trim())

    fun shiftsKey(reason: String): String = "shifts\n" + reason.trim()

    fun siteResult(fields: Map<String, String?>): Pair<Boolean, String> = when {
        fields["name"] != null -> true to "Saved. The site is set up."
        fields["created_or_existing"] != null -> true to "The day shift (07:00 to 19:00) and the night shift (19:00 to 07:00) are there."
        else -> false to "The answer could not be read. Read the sites again."
    }
}
