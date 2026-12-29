package com.example.erp.core

import java.time.LocalDateTime
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/** One test per row of the path table in Installed.kt (IN rows). */
class InstalledTest {
    private val head: Map<String, Any?> = mapOf(
        "role" to "department_head", "user" to "priya@example.com", "full_name" to "Priya", "department" to "Accounts - X", "by" to "anita@example.com", "by_name" to "Anita",
        "at" to "2026-12-27T10:15:00", "enabled" to true, "owner" to false, "unknown" to false, "both_roles" to null, "until_handover" to false, "same_name" to false, "was_hr_head" to false,
    )
    private val hr = head + mapOf("role" to "hr_head", "user" to "meena@example.com", "full_name" to "Meena", "department" to null)
    private val admin = head + mapOf("role" to "administrator", "user" to "ravi@example.com", "full_name" to "Ravi", "department" to null)

    private val priya: Map<String, Any?> = mapOf("user" to "priya@example.com", "full_name" to "Priya", "department" to "Accounts - X", "sign_in_name" to "priya")
    private val asha: Map<String, Any?> = mapOf("user" to "asha@example.com", "full_name" to "Asha", "department" to null, "sign_in_name" to null)
    private val accounts = mapOf("name" to "Accounts - X", "label" to "Accounts")
    private val stores = mapOf("name" to "Stores - X", "label" to "Stores")

    private fun read(
        items: Any? = listOf(admin, hr, head), ended: Any? = emptyList<Any>(), people: Any? = listOf(asha, priya), departments: Any? = listOf(accounts, stores), merged: Any? = null, vararg fields: Pair<String, String?>,
    ) = Installed.read(mapOf("code" to "done", "mark" to "m1", "to_confirm" to "true", "no_hr_head" to "false", *fields), items, ended, people, departments, merged)

    private fun row(fields: Map<String, Any?>) = read(items = listOf(fields))!!.rows.single()

    /** Without the places where a long name may go on in the next line. */
    private fun String.plain() = replace("\u200B", "")

    @Test
    fun in1_theListIsReadStrictlyAndADamagedOneIsNeverConfirmed() {
        val all = read()!!
        assertEquals(listOf(InstalledRole.ADMINISTRATOR, InstalledRole.HR_HEAD, InstalledRole.HEAD), all.rows.map { it.role })
        assertTrue(all.confirmable)
        for (bad in listOf(
            "role" to "owner", "role" to null, "user" to null, "user" to " ", "full_name" to "", "department" to null, "at" to "yesterday", "enabled" to null, "enabled" to "true",
            "owner" to 1, "unknown" to null, "until_handover" to null, "same_name" to null, "was_hr_head" to "no",
        )) {
            val list = read(items = listOf(admin, head + bad))!!
            assertEquals("$bad: left out", listOf("Ravi"), list.rows.map { it.name })
            assertTrue("$bad: said", list.unread)
            assertFalse("$bad: the owner did not see everybody", list.confirmable)
        }
        assertTrue("a department belongs to a head only", read(items = listOf(admin + ("department" to "Accounts - X")))!!.unread)
        assertTrue(read(items = listOf("x", null))!!.unread)
        assertTrue(read(ended = listOf(mapOf("full_name" to "Ravi")))!!.unread)
        for (none in listOf(null, "", " ")) assertFalse("no mark, nothing to confirm", read(fields = arrayOf("mark" to none))!!.confirmable)
        for (no in listOf("false", null, "yes")) assertFalse("$no", read(fields = arrayOf("to_confirm" to no))!!.confirmable)
        assertNull(read(items = null))
        assertNull(read(people = null))
        assertNull(read(departments = "x"))
        // The server always sends `ended`: anything else may hide somebody.
        for (bad in listOf(null, "", "x", mapOf("full_name" to "Ravi"))) read(ended = bad)!!.let { list ->
            assertTrue("$bad: said", list.unread)
            assertFalse("$bad: never confirmed", list.confirmable)
            assertEquals("$bad: the rows stay readable", 3, list.rows.size)
        }
        assertNull(read()!!.setupLine)
        assertEquals("shown as it was sent", "During set-up, 3 mailboxes were opened.", read(fields = arrayOf("setup_line" to "During set-up, 3 mailboxes were opened."))!!.setupLine)
    }

    /** A damaged sentence is said; it neither takes the list away nor keeps it from being confirmed. */
    @Test
    fun in1_theMergedDepartments() {
        val line = "Stores is now part of Accounts. Its head was taken off. Please look at the list again."
        for (none in listOf(null, emptyList<String>())) read(merged = none)!!.let { assertTrue("$none", it.merged.isEmpty() && !it.mergedUnread) }
        read(merged = listOf(line, "Two\n\u202Elines"))!!.let { list ->
            assertEquals("cleaned like the other lines", listOf(line, Inbox.clean("Two\n\u202Elines")), list.merged)
            assertFalse(list.mergedUnread)
        }
        for (bad in listOf("x", mapOf("a" to line), listOf(null), listOf(7), listOf(" "))) read(merged = bad)!!.let { list ->
            assertTrue("$bad: said", list.mergedUnread && list.merged.isEmpty())
            assertTrue("$bad: the list is shown, but confirming would take an unread sentence away", !list.confirmable && list.rows.size == 3)
        }
        read(merged = listOf(line, null))!!.let { assertTrue("the good one stays", it.mergedUnread && it.merged == listOf(line)) }
    }

    @Test
    fun in1_beforeTheHandover() {
        assertTrue(read(fields = arrayOf("handover_done" to "false"))!!.beforeHandover)
        for (no in listOf("true", null)) assertFalse("$no", read(fields = arrayOf("handover_done" to no))!!.beforeHandover)
    }

    @Test
    fun in2_whomToChooseAndWhatTellsThemApart() {
        val lists = read()!!
        val (first, second) = lists.people
        assertEquals("Has not signed in yet.", Installed.personText(lists, first))
        assertEquals("Sign-in name: priya\nWorks in: Accounts", Installed.personText(lists, second))
        // Two of one name: the account only where the sign-in name and the department do not tell them apart.
        fun texts(vararg people: Map<String, Any?>, items: Any? = emptyList<Any>()) = read(items = items, people = people.toList())!!.let { all -> all.people.map { Installed.personText(all, it).plain() } }
        val other = priya + mapOf("user" to "priya2@example.com", "sign_in_name" to "priya.k")
        assertEquals(listOf("Sign-in name: priya\nWorks in: Accounts", "Sign-in name: priya.k\nWorks in: Accounts"), texts(priya, other))
        val new = priya + mapOf("user" to "priya3@example.com", "sign_in_name" to null)
        assertEquals(listOf("Sign-in name: priya\nWorks in: Accounts", "Has not signed in yet.\nWorks in: Accounts"), texts(priya, new))
        val twin = new + mapOf("user" to "priya4@example.com", "full_name" to "PRIYA")
        val never = "Has not signed in yet.\nWorks in: Accounts"
        assertEquals("neither signed in yet", listOf("Account: priya3@example.com\n$never", "Account: priya4@example.com\n$never"), texts(new, twin))
        assertEquals(listOf(never, "Has not signed in yet.\nWorks in: Stores"), texts(new, twin + ("department" to "Stores - X")))
        assertEquals(
            "a missing line tells nobody apart", listOf("Account: priya3@example.com\n$never", "Account: priya4@example.com\nHas not signed in yet."), texts(new, twin + ("department" to null)),
        )
        assertEquals("the other one stands on the list only, switched off", listOf("Account: priya3@example.com\n$never"), texts(new, items = listOf(admin + mapOf("user" to "x@example.com", "full_name" to "Priya", "enabled" to false))))
        assertEquals("the same person on the list", listOf(never), texts(new, items = listOf(head + ("user" to "PRIYA3@example.com"))))
        for (bad in listOf("user" to null, "full_name" to " ")) read(people = listOf(asha, priya + bad))!!.let { assertTrue("$bad", it.choicesUnread && it.people.size == 1 && it.confirmable) }
        for (bad in listOf("name" to null, "label" to "")) assertTrue("$bad", read(departments = listOf(accounts + bad))!!.choicesUnread)
        for ((typed, found) in listOf(" pri " to "Priya", "accou" to "Priya", "ASHA" to "Asha")) assertEquals(typed, listOf(found), Installed.findPerson(lists, typed).map { it.name })
        assertEquals("nothing typed: all", 2, Installed.findPerson(lists, " ").size)
        assertEquals(listOf("Stores"), Installed.findDepartment(lists, "sto").map { it.label })
    }

    /** The rows of the list, the page of taking off and the question of the fingerprint. */
    @Test
    fun in2_twoOfOneNameOnTheList() {
        val one = admin + mapOf("user" to "ravi1@example.com", "same_name" to false)
        val two = admin + ("user" to "ravi2@example.com")
        val works: Map<String, Any?> = mapOf("user" to "ravi1@example.com", "full_name" to "Ravi", "department" to "Stores - X", "sign_in_name" to null)
        fun asked(vararg people: Map<String, Any?>, items: List<Map<String, Any?>> = listOf(one, two)): List<String> {
            val lists = read(items = items, people = people.toList())!!
            for (row in lists.rows) assertTrue(Installed.takeSigns(lists, row).endsWith(Installed.rowText(lists, row).plain()))
            return lists.rows.map { Installed.takeSigns(lists, it) }
        }
        val off = "Take Ravi off as administrator?"
        // Both switched off: the list of people to choose from does not know them.
        assertEquals(
            listOf("$off\nAccount: ravi1@example.com", "$off\nAccount: ravi2@example.com"), asked(items = listOf(one + ("enabled" to false), two + ("enabled" to false))),
        )
        // Two administrators: neither signed in yet; then told apart by the sign-in name, by the department.
        val same = "Has not signed in yet.\nWorks in: Stores"
        assertEquals(listOf("$off\nAccount: ravi1@example.com\n$same", "$off\nAccount: ravi2@example.com\n$same"), asked(works, works + ("user" to "ravi2@example.com")))
        assertEquals(
            listOf("$off\nSign-in name: ravi\nWorks in: Stores", "$off\nSign-in name: ravi.k\nWorks in: Stores"),
            asked(works + ("sign_in_name" to "ravi"), works + mapOf("user" to "ravi2@example.com", "sign_in_name" to "ravi.k")),
        )
        assertEquals(listOf("$off\n$same", "$off\nHas not signed in yet.\nWorks in: Accounts"), asked(works, works + mapOf("user" to "ravi2@example.com", "department" to "Accounts - X")))
        assertEquals("only one of them is known", listOf("$off\nAccount: ravi1@example.com\n$same", "$off\nAccount: ravi2@example.com"), asked(works))
        assertEquals("one person in two roles is one", listOf(off, "Take Ravi off as HR Head?"), asked(items = listOf(one, one + ("role" to "hr_head"))))
    }

    @Test
    fun in3_aDepartmentByItsLabelWhereItNamesOneOnly() {
        assertEquals("Accounts", Installed.department(read()!!, "Accounts - X"))
        val two = read(departments = listOf(accounts, mapOf("name" to "Accounts - Y", "label" to "Accounts")))!!
        assertEquals("Accounts - X", Installed.department(two, "Accounts - X"))
        assertEquals("Accounts - Y", Installed.department(two, "Accounts - Y"))
        assertEquals("not in the list any more", "Old - X", Installed.department(two, "Old - X"))
    }

    @Test
    fun in4_byWhomAndWhen() {
        assertEquals(LocalDateTime.of(2026, 12, 27, 10, 15), row(head).at)
        assertEquals(LocalDateTime.of(2026, 12, 27, 10, 15), row(head + ("at" to "2026-12-27 10:15:00")).at)
        assertEquals("Chosen by Anita on 27-Dec-26.", Installed.chosen(row(head)))
        assertEquals("by the server itself", "Chosen on 27-Dec-26.", Installed.chosen(row(head + ("by_name" to null))))
        assertEquals("Chosen before this list began.", Installed.chosen(row(head + mapOf("by_name" to null, "at" to null))))
        assertEquals("Was not chosen in the app. Choose this person again or take them off.", Installed.chosen(row(head + ("unknown" to true))))
    }

    @Test
    fun in5_theMarksOfARow() {
        assertEquals(emptyList<String>(), Installed.marks(row(admin)))
        assertEquals(listOf("Cannot sign in at the moment."), Installed.marks(row(admin + ("enabled" to false))))
        val both = admin + mapOf("both_roles" to "ravi@example.com", "same_name" to true)
        assertEquals(listOf("The same person is administrator and HR Head. Take one off."), Installed.marks(row(both)))
        assertEquals("allowed while the site is set up", listOf("Until the handover only."), Installed.marks(row(both + ("until_handover" to true))))
        assertEquals(listOf("Another person on this list has the same name."), Installed.marks(row(admin + ("same_name" to true))))
        assertEquals(listOf("Was the HR Head before. One person cannot be both."), Installed.marks(row(admin + ("was_hr_head" to true))))
        val lists = read(ended = listOf(mapOf("user" to "ravi@example.com", "full_name" to "Ravi", "department" to "Stores - X", "at" to "2026-12-27T10:15:00")))!!
        assertEquals("Ravi is no longer the head of Stores. It ended at the handover.", Installed.endedLine(lists, lists.ended.single()))
        // Nobody looks like another one here: no account is said, that in the other role neither.
        val words = lists.rows.flatMap { listOf(Installed.rowTitle(lists, it), Installed.rowText(lists, it), Installed.chosen(it), Installed.takeQuestion(lists, it)) } + Installed.marks(row(both))
        assertFalse("$words", words.any { '@' in it })
    }

    /** Once above the list; never where the two are known to be one person. */
    @Test
    fun in5_anAdministratorAndAnHrHeadOfOneName() {
        val alike = "same_name" to true
        assertTrue(read(items = listOf(admin + alike, hr + ("full_name" to "Ravi") + alike))!!.alikeRoles)
        assertFalse(read()!!.alikeRoles)
        assertFalse("one person", read(items = listOf(admin + alike + ("both_roles" to "meena@example.com"), hr + alike + ("both_roles" to "ravi@example.com")))!!.alikeRoles)
    }

    /** As the server's `_ends`: an administrator who is a head ends at the handover, whoever they are; what an owner chose stays. */
    @Test
    fun in6_theServerSaysWhoIsAHeadUntilTheHandoverOnly() {
        // Whoever the server names, an administrator here or not; nobody else, the caller neither.
        val ravi = priya + mapOf("user" to "Ravi@example.com", "full_name" to "Ravi", "head_until_handover" to true)
        val lists = read(people = listOf(ravi, priya + ("head_until_handover" to false), priya + ("user" to "anita@example.com")), fields = arrayOf("both_until_handover" to "anita@example.com"))!!
        val (ends, stays, self) = lists.people
        assertEquals("Until the handover only.", Installed.untilHandover(lists, ends, InstalledRole.HEAD))
        assertTrue(Installed.signs(lists, ends, InstalledRole.HEAD, "Accounts - X").endsWith("\nUntil the handover only."))
        for (role in listOf(InstalledRole.HR_HEAD, InstalledRole.ADMINISTRATOR)) assertNull("$role", Installed.untilHandover(lists, ends, role))
        for (person in listOf(stays, self)) assertNull(person.user, Installed.untilHandover(lists, person, InstalledRole.HEAD))
        assertEquals("Until the handover only.", Installed.untilHandover(lists, self, InstalledRole.HR_HEAD))
    }

    @Test
    fun in6_theQuestionBeforeTheFingerprint() {
        val lists = read(fields = arrayOf("both_until_handover" to "Asha@example.com"))!!
        val (self, who) = lists.people
        assertEquals("What should Priya be?", Installed.whatShouldBe(who))
        assertEquals("Which department does Priya head?", Installed.whichDepartment(who))
        assertEquals("Priya will be the head of Accounts.", Installed.question(lists, who, InstalledRole.HEAD, "Accounts - X"))
        assertEquals("Priya will be the HR Head.", Installed.question(lists, who, InstalledRole.HR_HEAD, null))
        assertEquals(listOf("This person sees everybody's pay and personal records.", "This person can change settings and accounts.", null), InstalledRole.entries.map(Installed::explained))
        for (role in InstalledRole.entries) assertNull("nobody but the caller", Installed.untilHandover(lists, who, role))
        assertEquals("Until the handover only.", Installed.untilHandover(lists, self, InstalledRole.HR_HEAD))
        assertNull(Installed.untilHandover(lists, self, InstalledRole.ADMINISTRATOR))
        assertNull("after the handover", Installed.untilHandover(read()!!, self, InstalledRole.HR_HEAD))
        // The fingerprint's line says all that the page says.
        assertEquals("Priya will be the head of Accounts.\nSign-in name: priya\nWorks in: Accounts", Installed.signs(lists, who, InstalledRole.HEAD, "Accounts - X"))
        assertEquals(
            "Asha will be the HR Head.\nHas not signed in yet.\nThis person sees everybody's pay and personal records.\nUntil the handover only.", Installed.signs(lists, self, InstalledRole.HR_HEAD, null),
        )
        assertEquals("Take Priya off as head of Accounts?", Installed.takeQuestion(lists, row(head)))
        assertEquals("Take Priya off as head of Accounts?\nSign-in name: priya\nWorks in: Accounts", Installed.takeSigns(lists, row(head)))
        assertEquals("Take Meena off as HR Head?", Installed.takeSigns(lists, row(hr)))
        assertEquals("a name that would hide the line", "Priya Rao will be an administrator.", Installed.question(lists, who.copy(name = "Priya\n\u202E\u0007Rao"), InstalledRole.ADMINISTRATOR, null))
    }

    /** Some phones (Android 9) cut the fingerprint's question after four lines and say nothing of it: what tells two apart stands in them. */
    @Test
    fun in6_whatTellsTwoApartStandsBeforeTheExplanation() {
        val new = priya + ("sign_in_name" to null)
        val lists = read(people = listOf(new, new + mapOf("user" to "priya2@example.com", "head_until_handover" to true)), fields = arrayOf("both_until_handover" to "priya2@example.com"))!!
        val who = listOf("Account: priya2@example.com", "Has not signed in yet.", "Works in: Accounts")
        fun asked(role: InstalledRole) = Installed.signs(lists, lists.people[1], role, "Accounts - X").split("\n")
        assertEquals(listOf("Priya will be the HR Head.") + who + "This person sees everybody's pay and personal records." + "Until the handover only.", asked(InstalledRole.HR_HEAD))
        assertEquals(listOf("Priya will be an administrator.") + who + "This person can change settings and accounts.", asked(InstalledRole.ADMINISTRATOR))
        assertEquals(listOf("Priya will be the head of Accounts.") + who + "Until the handover only.", asked(InstalledRole.HEAD))
    }

    /** Two names that read the same are the same, however they are written; what is shown stays as it was sent. */
    @Test
    fun in2_namesThatReadTheSame() {
        val new = priya + ("sign_in_name" to null)
        for (like in listOf("Pri\u200Dya", "Pri\u200Cya", "Priya\u2060", "\uFF30riya", "Priya\u3164", "Priya\uFE0F", "\u00A0PRIYA", "Priya\uDB40\uDD00")) {
            val lists = read(items = emptyList<Any>(), people = listOf(new, new + mapOf("user" to "priya2@example.com", "full_name" to like)))!!
            for (person in lists.people) assertTrue(like, Installed.personText(lists, person).plain().startsWith("Account: ${person.user}\n"))
        }
        assertEquals("composed or not", Installed.sameName("Jos\u00E9"), Installed.sameName("Jose\u0301"))
        assertFalse(Installed.sameName("Priya") == Installed.sameName("Priyaa"))
        val label = read(departments = listOf(accounts, mapOf("name" to "Accounts - Y", "label" to "Acc\u200Dounts")))!!
        for (record in listOf("Accounts - X", "Accounts - Y")) assertEquals("two labels that read the same", record, Installed.department(label, record))
        assertEquals("a label that cannot be seen", "Accounts - X", Installed.department(read(departments = listOf(accounts + ("label" to "\u200B")))!!, "Accounts - X"))
    }

    /** A name of which nothing can be seen: the account stands in its place. */
    @Test
    fun in2_aNameThatCannotBeSeen() {
        for (none in listOf("\u200B", "\u200D\u200C", "\u202E\u2060", "\u3164")) {
            val lists = read(items = listOf(admin + ("full_name" to none)), people = listOf(priya + ("full_name" to none)))!!
            assertEquals("ravi@example.com", Installed.rowTitle(lists, lists.rows.single()).plain())
            assertTrue(Installed.takeSigns(lists, lists.rows.single()).startsWith("Take ravi@example.com off as administrator?"))
            assertEquals("priya@example.com", Installed.personTitle(lists.people.single()).plain())
            assertTrue(Installed.signs(lists, lists.people.single(), InstalledRole.HR_HEAD, null).startsWith("priya@example.com will be the HR Head.\n"))
        }
    }

    @Test
    fun in7_whatIsSent() {
        val give = Installed.args("priya@example.com", InstalledRole.HEAD, "Accounts - X")
        assertEquals(mapOf("user" to "priya@example.com", "role" to "department_head", "department" to "Accounts - X"), give)
        assertEquals("never a department beside another role", mapOf("user" to "priya@example.com", "role" to "hr_head"), Installed.args("priya@example.com", InstalledRole.HR_HEAD, "Accounts - X"))
        assertEquals("administrator", Installed.args("a", InstalledRole.ADMINISTRATOR, null)["role"])
        assertEquals(mapOf("mark" to "m1"), Installed.confirmArgs(read()!!))
        val keys = listOf(
            give, Installed.args("asha@example.com", InstalledRole.HEAD, "Accounts - X"), Installed.args("priya@example.com", InstalledRole.HEAD, "Stores - X"), Installed.args("priya@example.com", InstalledRole.HR_HEAD, null),
        ).map { Installed.key(Installed.GIVE, it) } + Installed.key(Installed.TAKE, give)
        assertEquals("one request ID for one decision", 5, keys.toSet().size)
    }

    @Test
    fun in8_everyRefusalIsAPlainSentence() {
        for (code in Installed.SAID) {
            assertEquals("$code: the agreed sentence", "This is agreed. Nothing was changed.", Installed.refusal(code, "This is agreed. Nothing was changed."))
            for (bare in listOf(code, null)) Installed.refusal(code, bare).let { assertTrue("$code: $it", ' ' in it && '_' !in it) }
        }
        assertEquals("One person cannot be administrator and HR Head. Choose another person. Nothing was changed.", Installed.refusal("two_roles", "two_roles"))
        // Agreed for the same situation: said also when the server sends the code alone.
        for (code in listOf("already_admin", "not_admin", "already_paused")) assertEquals("This is already done. Nothing was changed.", Installed.refusal(code, code))
        for (code in listOf("person_inactive", "not_found")) assertEquals("This person was not found or cannot sign in. Nothing was changed.", Installed.refusal(code, null))
        assertEquals("This request is too old. Start again. Nothing was changed.", Installed.refusal("request_too_old", null))
        val changed = "The list has changed. Please look again. Nothing was changed."
        for (said in listOf(changed, "request_too_old", null)) assertEquals("of the confirmation", changed, Installed.confirmRefusal("request_too_old", said))
        assertEquals("any other as everywhere", Installed.refusal("owner_only", null), Installed.confirmRefusal("owner_only", null))
        assertEquals("This could not be done. Nothing was changed.", Installed.refusal("last_admin", null))
        // A sentence of the system itself may hold a name: it is not shown.
        for (code in listOf("account_rule", "strange_code", null)) assertEquals("$code", Installed.NOT_DONE, Installed.refusal(code, "User priya@example.com is not allowed"))
        for (code in listOf("no_check_in", "away_today", "key_suspended", "signin_service_error", "signature_invalid", "request_id_used")) Installed.refusal(code, code).let { assertTrue("$code: $it", ' ' in it && '_' !in it) }
        for (code in listOf("decision_too_old", "stale_decision", "signature_expired")) assertEquals("an earlier try may stand", Installed.TOO_LATE, Installed.refusal(code, "Nothing was decided. Late."))
        assertFalse("Nothing" in Installed.TOO_LATE)
        val clock = "The phone's clock is ahead. Check the date and time, then do it again."
        for (method in listOf(Installed.GIVE, Installed.TAKE, Installed.CONFIRM)) {
            val ahead = ApprovedDays.clockAhead(method, Reply.Answer(417, clock, mapOf("code" to "signature_expired", "reason" to "clock_ahead"))) as Reply.Answer
            assertEquals("the phone's clock", clock, Installed.refusal(ahead.fields["code"], ahead.message))
        }
        assertEquals(listOf("signin_service_error"), (Installed.SAID + "signin_service_error" + "strange_code").filter(Installed::stays))
        // The list itself.
        assertEquals("Only the owner can do this.", Installed.listRefusal("owner_only", "Only the owner can do this. Nothing was changed."))
        assertEquals("This could not be done.", Installed.listRefusal("admin_paused", "admin_paused"))
        assertEquals("Open this on your key phone.", Installed.listRefusal("phone_only", null))
        for (code in listOf(null, "strange_code")) assertNull(Installed.listRefusal(code, "Some words"))
    }

    @Test
    fun in8_theAnswers() {
        val lists = read()!!
        val who = lists.people[1]
        val done = mapOf<String, String?>("code" to "done")
        assertEquals(true to "Priya is now the head of Accounts.", Installed.given(lists, who, InstalledRole.HEAD, "Accounts - X", "anita@example.com", done))
        assertEquals(true to "Priya is now the HR Head.", Installed.given(lists, who, InstalledRole.HR_HEAD, null, null, done))
        for (me in listOf(null, "anita@example.com")) assertEquals(true to "Priya is now an administrator.", Installed.given(lists, who, InstalledRole.ADMINISTRATOR, null, me, done))
        assertEquals("the owner chose themselves", true to "You are now an administrator.", Installed.given(lists, who, InstalledRole.ADMINISTRATOR, null, "PRIYA@example.com", done))
        assertEquals(true to "Priya is now the HR Head.", Installed.given(lists, who, InstalledRole.HR_HEAD, null, "priya@example.com", done))
        assertEquals(true to "Priya is no longer the head of Accounts.", Installed.taken(lists, row(head), done))
        assertEquals(true to "Ravi is no longer an administrator.", Installed.taken(lists, row(admin), done + ("owner_is_administrator" to "false")))
        assertEquals(
            true to "Ravi is no longer an administrator. You are now the administrator, because the last one left.", Installed.taken(lists, row(admin), done + ("owner_is_administrator" to "true")),
        )
        assertEquals(
            "after a lost answer", "Saved. The company system already had this request, so it was done only once. You are now the administrator, because the last one left.",
            Installed.takenBefore(done + mapOf("repeated" to "true", "owner_is_administrator" to "true")),
        )
        for (no in listOf(null, "false")) assertEquals(SAVED_BEFORE, Installed.takenBefore(done + ("owner_is_administrator" to no)))
        assertEquals(true to "The list is confirmed.", Installed.confirmed(done))
        for (answer in listOf(Installed.given(lists, who, InstalledRole.HR_HEAD, null, null, emptyMap()), Installed.taken(lists, row(hr), emptyMap()), Installed.confirmed(emptyMap()))) assertFalse(answer.first)
    }

    @Test
    fun in9_theSecondLook() {
        val was = read(fields = arrayOf("both_until_handover" to "priya@example.com"))!!
        val who = was.people[1]
        fun give(now: InstalledLists, role: InstalledRole = InstalledRole.HEAD) = Installed.giveMoved(was, now, who, role, "Accounts - X".takeIf { role == InstalledRole.HEAD })
        fun same(items: Any? = listOf(admin, hr, head), people: Any? = listOf(asha, priya), departments: Any? = listOf(accounts, stores)) =
            read(items = items, people = people, departments = departments, fields = arrayOf("both_until_handover" to "priya@example.com"))!!
        assertNull(give(same()))
        assertNull(give(same(), InstalledRole.HR_HEAD))
        assertEquals("cannot be chosen any more", Installed.NOT_FOUND, give(same(people = listOf(asha))))
        assertEquals("or only not read", Installed.CHANGED, give(same(people = listOf(asha, "x"))))
        assertEquals("works elsewhere now", Installed.CHANGED, give(same(people = listOf(asha, priya + ("department" to "Stores - X")))))
        assertEquals("one who looks the same came", Installed.CHANGED, give(same(people = listOf(asha, priya, priya + ("user" to "priya2@example.com")))))
        assertEquals("another name", Installed.CHANGED, give(same(people = listOf(priya + ("full_name" to "Priya K")))))
        assertEquals("the department is gone", Installed.CHANGED, give(same(departments = listOf(stores))))
        assertEquals("the department has another label", Installed.CHANGED, give(same(departments = listOf(accounts + ("label" to "Finance")))))
        assertEquals("the handover came meanwhile", Installed.CHANGED, give(read()!!, InstalledRole.HR_HEAD))
        val row = was.rows[2]
        assertNull(Installed.takeMoved(was, same(items = listOf(head)), row))
        assertEquals("taken off by somebody else", Installed.DONE_ALREADY, Installed.takeMoved(was, same(items = listOf(admin)), row))
        assertEquals("or only not read", Installed.CHANGED, Installed.takeMoved(was, same(items = listOf(admin, "x")), row))
        assertEquals("head of another department only", Installed.DONE_ALREADY, Installed.takeMoved(was, same(items = listOf(head + ("department" to "Stores - X"))), row))
        val renamed = mapOf("name" to "Finance - X", "label" to "Finance")
        assertEquals("the department has another name", Installed.CHANGED, Installed.takeMoved(was, same(items = listOf(head + ("department" to "Finance - X")), departments = listOf(renamed, stores)), row))
        assertEquals("or is gone", Installed.CHANGED, Installed.takeMoved(was, same(items = listOf(admin), departments = listOf(stores)), row))
        assertEquals(Installed.CHANGED, Installed.takeMoved(was, same(items = listOf(head + ("enabled" to false))), row))
        assertNull(Installed.confirmMoved(was, same()))
        assertEquals("somebody came", "The list has changed. Please look again. Nothing was changed.", Installed.confirmMoved(was, read(fields = arrayOf("mark" to "m2"))!!))
        assertEquals("another sign-in name beside a name", Installed.LIST_CHANGED, Installed.confirmMoved(was, same(people = listOf(asha, priya + ("sign_in_name" to "priya.k")))))
        assertEquals("a row could not be read this time", Installed.LIST_CHANGED, Installed.confirmMoved(was, same(items = listOf(admin, hr, head, "x"))))
        for (merged in listOf(listOf("Stores is now part of Accounts."), "x")) assertEquals("a department was merged meanwhile", Installed.LIST_CHANGED, Installed.confirmMoved(was, read(merged = merged)!!))
        assertEquals("confirmed already", Installed.DONE_ALREADY, Installed.confirmMoved(was, read(fields = arrayOf("to_confirm" to "false"))!!))
    }

    @Test
    fun in10_signedAndNeverKept() {
        val steps = listOf(Installed.GIVE, Installed.TAKE, Installed.CONFIRM)
        for (method in steps) {
            assertTrue(method, SignedDecision.signs(method))
            assertFalse("$method: only its open page sends it again", SignedDecision.resends(method))
        }
        assertEquals(listOf("C77", "C78", "C79"), Outbox.ROUTES.filter { it.method in steps }.map { it.row })
        for (method in listOf(Installed.LIST, Installed.CHOICES)) assertFalse("$method only reads", SignedDecision.signs(method))
        for (method in steps + Installed.LIST + Installed.CHOICES) {
            assertFalse(method, Outbox.keeps(method))
            assertFalse(method, OfflineCopies.keeps(method, emptyMap()))
        }
    }

    /** A long account name used as the name (the server sends it for an account without one) goes on in the next line, and is the same text. */
    @Test
    fun aLongNameIsWhole() = assertEquals("What should priya.kumar@site.example.com be?", Installed.whatShouldBe(read(people = listOf(priya + ("full_name" to "priya.kumar@site.example.com")))!!.people.single()).plain())
}
