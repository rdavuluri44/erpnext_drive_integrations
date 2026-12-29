package com.example.erp.core

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/** One test per row of the path table in AdminPhone.kt, named by the row; answers shaped as the owner's `admin_phone.py` makes them. */
class AdminPhoneTest {
    private fun userRow(vararg more: Pair<String, Any?>) = mapOf(
        "user" to "eng@example.com", "full_name" to "Engineer One", "enabled" to true, "roles" to listOf("Field Supervisor"), "admin" to false, "own" to false,
    ) + more

    private val roles = listOf("Field Supervisor", "HR User")

    private fun users(vararg rows: Map<String, Any?>) = AdminPhone.users(rows.toList(), "${rows.size}", "500", roles)!!

    private val person = users(userRow()).items.single()

    private fun item(vararg more: Pair<String, Any?>) = mapOf(
        "key" to "grace_minutes", "label" to "Grace minutes", "value" to 15, "default" to 10, "range" to "0 to 120", "owner_only" to false, "may_change" to true,
    ) + more

    private fun setting(vararg more: Pair<String, Any?>) = AdminPhone.settings(listOf(mapOf("page" to "app", "items" to listOf(item(*more)))))!!.single().items.single()

    private val form = SiteForm(
        siteName = "Site A", company = "Company A", project = "PRJ-1", dayShift = "Day Shift", nightShift = "Night Shift",
        latitude = "12.5", longitude = "77.25", radiusM = "150", members = listOf(SiteMember("sup@example.com", "Supervisor")),
    )

    @Test
    fun ap1TheServerHasThem() {
        assertTrue(AdminPhone.server("fa6ff30a58d0"))
        assertTrue("fa6ff30a58d0" in SignIn.KNOWN_CONTRACTS)
        assertTrue("newer: tried, the server decides", AdminPhone.server("ffffffffffff"))
        assertFalse(AdminPhone.server("2fcbbe845df8"))
        // b118 (14 Dec 2026): the owner's main after #362 has the admin's calls; after #364 and #360 (before #362) not.
        for (after in listOf("215c6c8cbc7d", "a3beb9083b9d")) assertTrue(after, AdminPhone.server(after) && after in AdminPhone.ADMIN_CONTRACTS)
        for (before in listOf("3d64c8d6d057", "29d3a1b6e527")) assertFalse(before, AdminPhone.server(before))
        assertTrue(SignIn.KNOWN_CONTRACTS.containsAll(AdminPhone.ADMIN_CONTRACTS))
        for (method in AdminPhone.CHANGES) assertTrue(method, SignedDecision.signs(method) && SignedDecision.resends(method))
        // b113: the receiver changes are guarded as approvals on the server, so they are signed too.
        for (method in listOf(AdminLists.RECEIVER_ADD, AdminLists.RECEIVER_REMOVE)) assertTrue(method, SignedDecision.signs(method))
        for (read in listOf(AdminPhone.USERS, AdminPhone.SETTINGS, AdminPhone.SETUP_OPTIONS)) assertFalse(read, SignedDecision.signs(read))
    }

    @Test
    fun ap2ThePeopleList() {
        val read = users(userRow(), userRow("user" to "me@example.com", "own" to true, "roles" to emptyList<String>(), "full_name" to null))
        assertEquals(listOf("Engineer One", "Name not known"), read.items.map { it.person })
        assertEquals(roles, read.assignable)
        assertEquals(500, read.limit)
        assertNull(AdminPhone.users(null, "0", "500", roles))
        assertNull(AdminPhone.users(listOf(userRow("user" to null)), "1", "500", roles))
        assertNull(AdminPhone.users(listOf(userRow("enabled" to "yes")), "1", "500", roles))
        assertNull(AdminPhone.users(listOf(userRow("roles" to listOf(1))), "1", "500", roles))
        assertNull(AdminPhone.users(listOf(userRow()), "1", "500", "HR User"))
    }

    @Test
    fun ap3APersonsSteps() {
        val steps = AdminPhone.steps(person, roles)
        assertEquals(
            listOf(PeopleStep(PeopleStep.Kind.TAKE, "Field Supervisor"), PeopleStep(PeopleStep.Kind.GIVE, "HR User"), PeopleStep(PeopleStep.Kind.OFF), PeopleStep(PeopleStep.Kind.BLOCK)),
            steps,
        )
        assertTrue(PeopleStep(PeopleStep.Kind.ON) in AdminPhone.steps(person.copy(enabled = false), roles))
        assertEquals(emptyList<PeopleStep>(), AdminPhone.steps(person.copy(own = true), roles))
        assertFalse("not on the allowed list", PeopleStep(PeopleStep.Kind.GIVE, "System Manager") in steps)
    }

    @Test
    fun ap4WhatIsSent() {
        assertEquals(
            mapOf("user" to "eng@example.com", "role" to "HR User", "action" to "add", "reason" to "New HR helper"),
            AdminPhone.peopleArgs(person, PeopleStep(PeopleStep.Kind.GIVE, "HR User"), roles, "  New HR helper "),
        )
        assertEquals("remove", AdminPhone.peopleArgs(person, PeopleStep(PeopleStep.Kind.TAKE, "Field Supervisor"), roles, "Left the site")!!["action"])
        assertEquals("0", AdminPhone.peopleArgs(person, PeopleStep(PeopleStep.Kind.OFF), roles, "Left the company")!!["enabled"])
        assertEquals("1", AdminPhone.peopleArgs(person.copy(enabled = false), PeopleStep(PeopleStep.Kind.ON), roles, "Came back")!!["enabled"])
        assertNull("reason too short", AdminPhone.peopleArgs(person, PeopleStep(PeopleStep.Kind.OFF), roles, "no"))
        assertNull("not offered", AdminPhone.peopleArgs(person, PeopleStep(PeopleStep.Kind.GIVE, "System Manager"), roles, "Make admin"))
        assertNull("own account", AdminPhone.peopleArgs(person.copy(own = true), PeopleStep(PeopleStep.Kind.OFF), roles, "Left the company"))
        assertEquals(
            AdminPhone.peopleKey(person, PeopleStep(PeopleStep.Kind.OFF), "Left "),
            AdminPhone.peopleKey(person, PeopleStep(PeopleStep.Kind.OFF), "Left"),
        )
    }

    @Test
    fun ap5TheAnswer() {
        assertEquals(true to "Given: HR User.", AdminPhone.peopleResult(PeopleStep(PeopleStep.Kind.GIVE, "HR User"), mapOf("code" to "done")))
        val off = AdminPhone.peopleResult(PeopleStep(PeopleStep.Kind.OFF), mapOf("code" to "done"))
        assertTrue(off.first && "mail and files still work" in off.second && "Company system access is off" in off.second)
        assertTrue(AdminPhone.peopleResult(PeopleStep(PeopleStep.Kind.ON), mapOf("code" to "nothing_to_do")).first)
        assertFalse(AdminPhone.peopleResult(PeopleStep(PeopleStep.Kind.ON), mapOf("code" to "other")).first)
        assertFalse(AdminPhone.peopleResult(PeopleStep(PeopleStep.Kind.ON), emptyMap()).first)
        assertTrue("block named in the off warning", "Block this person now" in AdminPhone.OFF_WARNING && "does NOT stop their sign-in, mail and files" in AdminPhone.OFF_WARNING)
    }

    @Test
    fun ap6Refusals() {
        for (code in listOf(
            "own_request", "not_found", "action_invalid", "role_not_allowed", "last_admin", "role_profile", "owner_only", "not_desk_user",
            "signin_service_error", "phone_only", "not_allowed", "reason_needed", "no_check_in", "away_today", "key_suspended", "signature_needed",
            "signature_invalid", "pm_also_marks", "stale_decision", "self_added", "page_unknown", "setting_unknown", "in_progress",
        )) assertNotNull(code, AdminPhone.refusal(code))
        assertEquals("Your sign-in key is suspended. HR will contact you.", AdminPhone.refusal("key_suspended"))
        assertNull(AdminPhone.refusal("something_new"))
        assertTrue(AdminPhone.stale("not_found"))
        assertFalse(AdminPhone.stale("last_admin"))
        assertTrue("a site or setting changed since: read again", AdminPhone.stale("stale_decision"))
        // Recheck of #362: Frappe's own "changed" reads the same; the owner's account is blocked by the owner only.
        assertTrue(AdminPhone.stale("changed"))
        assertEquals(AdminPhone.refusal("stale_decision"), AdminPhone.refusal("changed"))
        assertEquals("This is the owner's account. Only the owner can block it.", AdminLists.blockRefusal("owner_only"))
    }

    @Test
    fun ap7TheSettingsPages() {
        val one = setting()
        assertEquals("15", one.value)
        assertEquals("10", one.default)
        assertEquals("Phone app", AdminPhone.settings(listOf(mapOf("page" to "app", "items" to listOf(item()))))!!.single().title)
        val list = setting("value" to listOf("HR User", "HR Manager"), "default" to null)
        assertTrue(list.list)
        assertEquals("HR User\nHR Manager", list.value)
        assertEquals("HR User, HR Manager", AdminPhone.valueWords(list))
        assertEquals("Default (10)", AdminPhone.valueWords(setting("value" to null)))
        assertEquals("1.5", setting("value" to 1.5).value)
        assertNull(AdminPhone.settings(null))
        assertNull(AdminPhone.settings(listOf(mapOf("page" to "app", "items" to listOf(item("key" to null))))))
        assertNull(AdminPhone.settings(listOf(mapOf("page" to "app", "items" to listOf(item("may_change" to "yes"))))))
        assertNull(AdminPhone.settings(listOf(mapOf("page" to "app", "items" to listOf(item("value" to mapOf("a" to 1)))))))
    }

    @Test
    fun ap8ASettingsChange() {
        val one = setting()
        // Review 3: the value as read goes as `before`.
        assertEquals(mapOf("page" to "app", "key" to "grace_minutes", "value" to "20", "before" to "15", "reason" to "Traffic in the rains"), AdminPhone.settingArgs(one, " 20 ", "Traffic in the rains"))
        assertEquals("empty: the default", "", AdminPhone.settingArgs(one, "", "Back to the default")!!["value"])
        assertNull("the same value", AdminPhone.settingArgs(one, "15", "Traffic in the rains"))
        assertNull(AdminPhone.settingArgs(one, "20", "no"))
        val owners = setting("owner_only" to true, "may_change" to false)
        assertEquals(AdminPhone.OWNER_ONLY, AdminPhone.settingProblem(owners, "20", "Traffic in the rains"))
        assertNull(AdminPhone.settingArgs(owners, "20", "Traffic in the rains"))
        val list = setting("value" to listOf("A"), "default" to null)
        assertEquals("A\nB", AdminPhone.settingArgs(list, "A\n\n B \n", "Add role B")!!["value"])
        assertTrue(AdminPhone.settingRefusal("setting_invalid", "Grace minutes must be 0 to 120.")!!.endsWith("Grace minutes must be 0 to 120."))
        assertEquals(true to "Saved. Grace minutes: 15 -> 20.", AdminPhone.settingResult(one, " 20 ", mapOf("code" to "done")))
        assertEquals("back to the default", "Saved. Grace minutes: 15 -> Default (10).", AdminPhone.settingResult(one, "", mapOf("code" to "done")).second)
        assertEquals(false, AdminPhone.settingResult(one, "20", emptyMap()).first)
        // What the server stored is said, not what was typed; a list, line by line; nothing stored: the default.
        assertEquals("Saved. Grace minutes: 15 -> 21.", AdminPhone.settingResult(one, "20.6", mapOf("code" to "done", "value" to "21")).second)
        assertEquals("Saved. Grace minutes: 15 -> a, b.", AdminPhone.settingResult(one, "a", mapOf("code" to "done", "value" to "[...]"), listOf("a", "b")).second)
        assertEquals("Saved. Grace minutes: 15 -> Default (10).", AdminPhone.settingResult(one, "", mapOf("code" to "done", "value" to null)).second)
        assertNull("another value: only the reason is missing", AdminPhone.valueProblem(one, "20"))
        assertEquals(AdminPhone.OWNER_ONLY, AdminPhone.valueProblem(owners, "20"))
    }

    /** The number counts the phone app's and the face check's pages only; 0: nothing was ever changed. */
    @Test
    fun theSettingsVersionOnlyWhereItCounts() {
        val line = "Phone app and face check settings on this phone: version 42."
        for (page in listOf(null, "app", "face")) assertEquals(line, AdminPhone.versionLine(42, page))
        for (page in listOf("approvals", "signup", "exceptions", "crash", "notifications")) assertNull(page, AdminPhone.versionLine(42, page))
        assertNull(AdminPhone.versionLine(0, "app"))
        assertNull(AdminPhone.versionLine(null, null))
    }

    @Test
    fun ap14TheSettingsFound() {
        assertTrue(setting().changed)
        assertFalse("the default applies", setting("value" to null).changed)
        assertFalse("the same number", setting("value" to "10.0").changed)
        assertTrue("no default known", setting("default" to null).changed)
        assertFalse("the same time", setting("value" to "7:00:00", "default" to "07:00").changed)
        assertTrue("another time", setting("value" to "07:00:30", "default" to "07:00").changed)
        val pages = AdminPhone.settings(listOf(
            mapOf("page" to "app", "items" to listOf(item(), item("key" to "lock", "label" to "Away lock", "value" to null, "owner_only" to true, "may_change" to false))),
            mapOf("page" to "face", "items" to listOf(item("key" to "line", "label" to "Match line", "why" to "How alike two photos must be"))),
        ))!!
        assertEquals(mapOf("Phone app" to listOf("grace_minutes", "lock"), "Face check" to listOf("line")), AdminPhone.found(pages).mapValues { (_, items) -> items.map { it.key } })
        assertEquals(listOf("lock"), AdminPhone.found(pages, "LOCK").values.flatten().map { it.key })
        assertEquals("by its meaning", listOf("line"), AdminPhone.found(pages, "photos alike").values.flatten().map { it.key })
        assertEquals("by its page", listOf("line"), AdminPhone.found(pages, "face").values.flatten().map { it.key })
        assertEquals(listOf("lock"), AdminPhone.found(pages, filters = setOf(SettingFilter.OWNER)).values.flatten().map { it.key })
        assertTrue("both filters", AdminPhone.found(pages, filters = setOf(SettingFilter.OWNER, SettingFilter.CHANGED)).isEmpty())
        // By site only once the server says what a setting affects.
        assertEquals(listOf(SettingFilter.CHANGED, SettingFilter.OWNER), AdminPhone.filters(pages.flatMap { it.items }))
        assertEquals(SettingFilter.entries, AdminPhone.filters(listOf(setting("scope_type" to "company"))))
        assertNull("no text: not shown, nothing spoiled", setting("why" to mapOf("a" to 1)).why)
    }

    @Test
    fun ap15TheServersTopicBeforeItsPage() {
        val pages = AdminPhone.settings(listOf(mapOf("page" to "app", "items" to listOf(item("topic" to "Check-ins"), item("key" to "b")))))!!
        assertEquals(listOf("Check-ins", "Phone app"), AdminPhone.found(pages).keys.toList())
        // The approvers are chosen, never typed; any other setting is typed.
        val approver = AdminPhone.settings(listOf(mapOf("page" to "approvals", "items" to listOf(item("range" to "Project manager, HR Head, Either")))))!!.single().items.single()
        assertEquals(listOf("Project manager", "HR Head", "Either"), approver.choices)
        assertEquals(emptyList<String>(), setting("range" to "a, b").choices)
    }

    @Test
    fun ap9SetupOptions() {
        val options = AdminPhone.options(
            listOf(mapOf("name" to "Company A")), listOf(mapOf("name" to "PRJ-1", "project_name" to "Tower", "company" to "Company A")),
            listOf(mapOf("name" to "Day Shift", "start_time" to "07:00:00")), listOf(mapOf("name" to "sup@example.com", "full_name" to "Supervisor One")),
            emptyList<Any>(),
        )!!
        assertEquals("Tower", options.projects.single().words)
        assertEquals("Company A", options.projects.single().company)
        assertEquals("Supervisor One", options.users.single().words)
        // Review 4: a login is never shown.
        val nameless = AdminPhone.options(emptyList<Any>(), emptyList<Any>(), emptyList<Any>(), listOf(mapOf("name" to "x@example.com", "full_name" to null), mapOf("name" to "y@example.com", "full_name" to "z@example.com")), emptyList<Any>())!!
        assertEquals(listOf("Name not known", "Name not known"), nameless.users.map { it.words })
        assertNull(AdminPhone.options(null, emptyList<Any>(), emptyList<Any>(), emptyList<Any>(), emptyList<Any>()))
        assertNull(AdminPhone.options(listOf(mapOf("x" to 1)), emptyList<Any>(), emptyList<Any>(), emptyList<Any>(), emptyList<Any>()))
    }

    @Test
    fun ap10ASiteRead() {
        val site = AdminPhone.site(
            mapOf(
                "name" to "abc123", "site_name" to "Site A", "company" to "Company A", "project" to "PRJ-1", "day_shift" to "Day Shift", "night_shift" to "Night Shift",
                "latitude" to "12.5", "longitude" to "77.25", "radius_m" to "150.0", "maximum_accuracy_m" to "200", "engineer_verification" to "1", "team_photo_required" to "0",
                "members" to listOf(mapOf("user" to "sup@example.com", "team_role" to "Supervisor", "department" to "Civil", "enabled" to 0), mapOf("user" to "eng@example.com", "team_role" to "Verifier", "verifier" to "pm@example.com", "enabled" to 1)),
                "assets" to listOf(mapOf("asset" to "AST-1")), "modified" to "2026-12-13 10:00:00.000001",
            ),
        )!!
        assertEquals("2026-12-13 10:00:00.000001", site.modified)
        assertEquals(listOf(false, true), site.members.map { it.enabled })
        assertEquals("pm@example.com", site.members[1].verifier)
        // Review 1: a missing table or `modified` is unreadable, never empty.
        val whole = mapOf("name" to "abc123", "site_name" to "A", "members" to emptyList<Any>(), "assets" to emptyList<Any>(), "modified" to "2026-12-13 10:00:00")
        assertNotNull(AdminPhone.site(whole))
        for (key in listOf("members", "assets", "modified")) assertNull(key, AdminPhone.site(whole - key))
        assertEquals("150.0", site.radiusM)
        assertTrue(site.engineerVerification)
        assertFalse(site.teamPhotoRequired)
        assertEquals("Civil", site.members.first().department)
        assertEquals(listOf("AST-1"), site.assets)
        assertNull(AdminPhone.site(mapOf("name" to "abc123")))
        assertNull(AdminPhone.site(mapOf("name" to "abc123", "site_name" to "A", "members" to listOf(mapOf("user" to "x")))))
        assertEquals(listOf(SiteRow("abc123", "Site A", "Company A", true)), AdminPhone.sites(listOf(mapOf("name" to "abc123", "site_name" to "Site A", "company" to "Company A", "enabled" to 1))))
    }

    @Test
    fun ap11TheSitesProblems() {
        assertNull(AdminPhone.siteProblem(form, "New tower site"))
        assertEquals("Give the site a name.", AdminPhone.siteProblem(form.copy(siteName = " "), "New tower site"))
        assertEquals("Choose the project.", AdminPhone.siteProblem(form.copy(project = ""), "New tower site"))
        assertNotNull(AdminPhone.siteProblem(form.copy(nightShift = ""), "New tower site"))
        assertNotNull(AdminPhone.siteProblem(form.copy(latitude = "91"), "New tower site"))
        assertNotNull(AdminPhone.siteProblem(form.copy(longitude = "east"), "New tower site"))
        assertNotNull(AdminPhone.siteProblem(form.copy(radiusM = "-1"), "New tower site"))
        assertNotNull(AdminPhone.siteProblem(form.copy(members = emptyList()), "New tower site"))
        assertEquals(Presence.REASON_SHORT, AdminPhone.siteProblem(form, "no"))
        assertNull(AdminPhone.siteArgs(form, "no"))
        assertNull(AdminPhone.siteProblem(form.copy(latitude = "", longitude = ""), "New tower site"))
    }

    @Test
    fun ap12ThePayload() {
        val sent = AdminPhone.payload(form.copy(assets = listOf("AST-1")))
        assertFalse("a new site has no name", "\"name\":" in sent.replace("\"site_name\"", ""))
        assertTrue("\"latitude\":12.5" in sent && "\"radius_m\":150.0" in sent)
        assertTrue(sent, "\"members\":[{\"user\":\"sup@example.com\",\"team_role\":\"Supervisor\",\"verifier\":null,\"department\":null,\"enabled\":1}]" in sent)
        assertFalse("a new site sends no modified", "\"modified\"" in sent)
        val edit = AdminPhone.payload(form.copy(name = "abc123", modified = "2026-12-13 10:00:00", members = listOf(SiteMember("sup@example.com", "Supervisor", "pm@example.com", "Civil", enabled = false))))
        assertTrue(edit, "\"modified\":\"2026-12-13 10:00:00\"" in edit && "\"verifier\":\"pm@example.com\",\"department\":\"Civil\",\"enabled\":0" in edit)
        assertFalse("the site's own switch is never sent", "\"enabled\":1," in edit.substringBefore("\"members\""))
        assertNotNull("an edit read without modified is not saved", AdminPhone.siteProblem(form.copy(name = "abc123"), "New tower site"))
        assertTrue("\"assets\":[\"AST-1\"]" in sent && "\"team_photo_required\":1" in sent)
        assertTrue("\"name\":\"abc123\"" in AdminPhone.payload(form.copy(name = "abc123")))
        assertEquals(mapOf("payload" to AdminPhone.payload(form), "reason" to "New tower site"), AdminPhone.siteArgs(form, "New tower site "))
        assertEquals(mapOf("reason" to "Set up shifts"), AdminPhone.shiftsArgs("Set up shifts"))
        assertTrue(AdminPhone.siteResult(mapOf("name" to "abc123")).first)
        // AP13: block from People, for anyone but oneself.
        assertEquals(mapOf("user" to "eng@example.com", "reason" to "Left with the keys"), AdminPhone.peopleArgs(person, PeopleStep(PeopleStep.Kind.BLOCK), roles, "Left with the keys"))
        assertEquals(AdminLists.BLOCK, PeopleStep.Kind.BLOCK.method)
        assertFalse(PeopleStep(PeopleStep.Kind.BLOCK) in AdminPhone.steps(person.copy(own = true), roles))
        assertTrue("the off words point to a button that is there", "on their page" in AdminPhone.OFF_WARNING)
        // P242 (owner's review): switching off wipes the phone's faces and unsent work (DA-1); Block wipes nothing.
        assertTrue("deletes the workers' faces and anything they had not sent yet" in AdminPhone.OFF_WARNING && "blocking deletes nothing" in AdminPhone.OFF_WARNING)
        assertNull("the server's own sentence is shown", AdminPhone.refusal("account_rule"))
        assertTrue(AdminPhone.siteResult(mapOf("created_or_existing" to "[\"Day Shift\",\"Night Shift\"]")).first)
        assertFalse(AdminPhone.siteResult(emptyMap()).first)
    }
}
