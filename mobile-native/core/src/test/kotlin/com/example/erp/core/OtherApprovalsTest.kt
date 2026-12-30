package com.example.erp.core

import java.math.BigDecimal
import java.time.LocalDateTime
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/** One test per row of the path table in OtherApprovals.kt (P rows). Items shaped from API.md `approvals` (P118). */
class OtherApprovalsTest {
    private val now = LocalDateTime.of(2026, 12, 2, 10, 0)
    private val id = "0123456789abcdef-req"

    private fun raw(vararg changes: Pair<String, Any?>): Map<String, Any?> = linkedMapOf<String, Any?>(
        "doctype" to "Payment Entry", "name" to "ACC-PAY-0001", "path" to "/desk/payment-entry/ACC-PAY-0001", "about" to "payment",
        "title" to "Cement supplier", "state" to "Pending", "version" to "2026-12-01 08:00:00.123456",
        "sent_by" to mapOf("user" to "eng@example.com", "name" to "A. Example"), "since" to "2026-12-02 08:00:00.000001",
        "amount" to "150000.00", "currency" to "INR", "actions" to listOf("Approve", "Reject"), "own" to false,
        "others" to listOf(mapOf("user" to "pm@example.com", "name" to "B. Example")), "mark" to "0123456789abcdef0123456789abcdef",
    ).apply { putAll(changes) }

    private fun item(vararg changes: Pair<String, Any?>) = OtherApprovals.item(raw(*changes))!!

    private fun result(outcome: Outcome, sentence: String = "x", vararg fields: Pair<String, String?>) = SaveResult(outcome, sentence, Trace("t", "a", 0L, emptyList()), mapOf(*fields))

    @Test
    fun p1_aPageIsReadStrictlyAndOneDamagedItemMakesItUnreadable() {
        val page = OtherApprovals.page(mapOf("items" to listOf(raw(), raw("name" to "ACC-PAY-0002")), "more" to "false", "next" to null))!!
        assertEquals(listOf("ACC-PAY-0001", "ACC-PAY-0002"), page.items.map { it.name })
        assertFalse(page.more)
        val one = page.items[0]
        assertEquals(About.PAYMENT, one.about)
        assertEquals("A. Example", one.sentBy?.shown)
        assertEquals(LocalDateTime.of(2026, 12, 2, 8, 0), one.since)
        assertEquals(listOf("Approve", "Reject"), one.actions)
        // b132 (review): `intents` are optional; sent, they name the actions; an unknown action or a non-word is left out (review of #552).
        assertEquals(emptyMap<String, String>(), one.intents)
        assertEquals(mapOf("Approve" to "positive", "Reject" to "negative"), item("intents" to mapOf("Approve" to "positive", "Reject" to "negative")).intents)
        assertEquals(mapOf("Reject" to "negative"), item("intents" to mapOf("Pay" to "positive", "Reject" to "negative")).intents)
        assertEquals(emptyMap<String, String>(), item("intents" to mapOf("Approve" to 1, 2 to "positive", "Reject" to "nega\u0007tive")).intents)
        // Never shorter: one damaged item, a missing field, a wrong type, a damaged mark or time.
        for (bad in listOf(raw("version" to null), raw("title" to ""), raw("actions" to "Approve"), raw("actions" to listOf(1)), raw("own" to "maybe"), raw("own" to null),
            raw("mark" to "XYZ"), raw("since" to "yesterday"), raw("sent_by" to "eng"), raw("others" to "B"), raw("name" to 7))) {
            assertNull(bad.toString(), OtherApprovals.page(mapOf("items" to listOf(raw(), bad), "more" to false, "next" to null)))
        }
        assertNull(OtherApprovals.page(mapOf("more" to false)))
        assertNull(OtherApprovals.page(mapOf("items" to "[]", "more" to false)))
        assertNull(OtherApprovals.page(mapOf("items" to emptyList<Any>(), "more" to "yes")))
        // Damaged = unreadable, never an empty list.
        assertEquals(emptyList<OtherItem>(), OtherApprovals.page(mapOf("items" to emptyList<Any>(), "more" to false, "next" to null))!!.items)
    }

    @Test
    fun p2_morePagesAreReadWithTheNextMarker() {
        val page = OtherApprovals.page(mapOf("items" to listOf(raw()), "more" to true, "next" to "2026-12-02 08:00:00.000001|NR-1"))!!
        assertTrue(page.more)
        assertEquals(mapOf("after" to "2026-12-02 08:00:00.000001|NR-1"), OtherApprovals.listArgs(page.next))
        assertEquals(emptyMap<String, String?>(), OtherApprovals.listArgs(null))
        // "More" without where it goes on: unreadable.
        assertNull(OtherApprovals.page(mapOf("items" to listOf(raw()), "more" to true, "next" to null)))
        assertEquals(10, OtherApprovals.MOST_PAGES)
    }

    private fun waiting(about: About?, doctype: String = "Payment Entry", reason: String = "approval") =
        WaitingItem("0123456789abcdef0123456789abcdef", reason, about, doctype, "X-1", null, null)

    @Test
    fun p3_everyKnownKindOpensOnThePhone() {
        for ((about, doctype) in listOf(About.PAYMENT to "Payment Entry", About.PURCHASE to "Purchase Order", About.LEAVE to "Leave Application",
            About.PETTY_CASH to "Expense Claim", About.STORE to "Stock Entry")) {
            assertTrue(doctype, OtherApprovals.opensHere(waiting(about, doctype)))
            val shown = item("about" to about.code, "doctype" to doctype)
            assertTrue(OtherApprovals.known(shown))
            assertTrue(OtherApprovals.question("Approve", shown).startsWith("Approve ${about.noun.lowercase()}"))
        }
        // Attendance, its exceptions and tasks are not these approvals.
        assertFalse(OtherApprovals.opensHere(waiting(About.ATTENDANCE, Approvals.ATTENDANCE)))
        assertFalse(OtherApprovals.opensHere(waiting(About.ATTENDANCE, Approvals.EXCEPTION, "verify")))
        assertFalse(OtherApprovals.opensHere(waiting(About.TASK, "Team Task")))
    }

    @Test
    fun p3b_anyOtherWorkflowDocumentOpensAndIsDecidedHere() {
        // R12: a document without a kind code opens on the phone, the same generic calls.
        for (doctype in listOf("Journal Entry", "Sales Order", "Task", "Material Request")) assertTrue(doctype, OtherApprovals.opensHere(waiting(null, doctype)))
        // A kind code the app does not know is never taken for a document without one; and a generic row promises no fingerprint.
        assertFalse(OtherApprovals.opensHere(waiting(null, "Journal Entry").copy(aboutCode = "loan")))
        assertFalse(Approvals.signedHere(waiting(null, "Journal Entry")))
        assertTrue(Approvals.signedHere(waiting(About.PAYMENT, "Payment Entry")))
        // The app's own kinds keep their own pages, never this one.
        for (own in listOf(waiting(null, Approvals.PRESENCE), waiting(null, Approvals.NUMBER_CHECK), waiting(null, Approvals.ZONE), waiting(null, Approvals.EXCEPTION, "verify"),
            waiting(null, TeamDecisions.DOCTYPE), waiting(null, SignupChecks.DOCTYPE), waiting(null, Approvals.ATTENDANCE), waiting(null, "Sales Order", Approvals.RETURNED))) {
            assertFalse(own.doctype, OtherApprovals.opensHere(own))
        }
        // The server says it is no money document: decided without an amount.
        val plain = item("about" to null, "doctype" to "Task", "amount" to null, "currency" to null, "title" to "Paint the wall", "money" to false)
        assertTrue(OtherApprovals.known(plain))
        assertNull(OtherApprovals.notHere(plain))
        assertEquals("Task", OtherApprovals.kind(plain))
        assertNull(OtherApprovals.kind(item()))
        assertEquals("Approve task (no amount): Paint the wall", OtherApprovals.question("Approve", plain))
        // Opus review of 25f51599: a type on no list, without the server's word and without an amount, is blocked (fail closed).
        val unknownType = item("about" to null, "doctype" to "Asset Movement", "amount" to null, "currency" to null)
        assertEquals(OtherApprovals.AMOUNT_MISSING, OtherApprovals.notHere(unknownType))
        assertEquals("Amount hidden from you", OtherApprovals.amountLine(unknownType))
        assertFalse(Regex("(?i)web|computer|role").containsMatchIn(OtherApprovals.AMOUNT_MISSING))
        // A money type whose amount did not come: fail closed, never "no amount".
        val journal = item("about" to null, "doctype" to "Journal Entry", "amount" to null, "currency" to null)
        assertEquals(OtherApprovals.AMOUNT_MISSING, OtherApprovals.notHere(journal))
        assertEquals("Amount hidden from you", OtherApprovals.amountLine(journal))
        val sent = item("about" to null, "doctype" to "Journal Entry", "amount" to "2500.00", "currency" to null)
        assertEquals(OtherApprovals.CURRENCY_MISSING, OtherApprovals.notHere(sent))
        assertNull(OtherApprovals.notHere(item("about" to null, "doctype" to "Journal Entry", "amount" to "2500.00", "currency" to "INR")))
        assertEquals("Approve journal entry ₹2,500.00: Cement supplier", OtherApprovals.question("Approve", item("about" to null, "doctype" to "Journal Entry", "amount" to "2500.00", "currency" to "INR")))
    }

    /** P3c: a new kind of record (a reason this app does not know) is said to be not decidable here yet, never opened as an approval. */
    @Test
    fun aRecordWithAnUnknownReasonIsNeverOpenedAsAnApproval() {
        for (reason in listOf("hr_request", "verify", Approvals.HR_REASON, "Approval", Approvals.RETURNED)) {
            val row = waiting(null, "Some New Request", reason)
            assertFalse(reason, OtherApprovals.opensHere(row))
            assertFalse(reason, Approvals.signedHere(row))
        }
        val stays = "This kind of approval cannot be decided in the app yet. It stays in your list until the app can open it, or until someone else decides it."
        assertEquals(stays, Approvals.notHere(waiting(null, "Some New Request", "hr_request"), null))
        // Still opened: an own workflow document, and an old record without a reason.
        assertTrue(OtherApprovals.opensHere(waiting(null, "Some Own Document")))
        assertTrue(OtherApprovals.opensHere(waiting(null, "Some Own Document", "")))
        // The kinds with their own code stay as they are: a payment opens whatever its reason.
        for (reason in listOf("approval", "", "hr_request")) assertTrue(reason, OtherApprovals.opensHere(waiting(About.PAYMENT, reason = reason)))
    }

    @Test
    fun p4_anUnknownKindCodeIsNeverAGuessNorAWebPointer() {
        for (code in listOf("loan", "attendance")) {
            val shown = item("about" to code, "doctype" to "Journal Entry", "amount" to null)
            assertFalse(OtherApprovals.known(shown))
            assertEquals(OtherApprovals.NOT_KNOWN, OtherApprovals.notHere(shown))
            assertEquals(code, shown.aboutCode)
        }
        assertFalse(Regex("web|computer", RegexOption.IGNORE_CASE).containsMatchIn(OtherApprovals.NOT_KNOWN))
    }

    @Test
    fun p5_moneyIsExactAndIndian() {
        assertEquals("₹1,50,000.00", OtherApprovals.amount(item()))
        assertEquals("₹1,25,00,000.50", OtherApprovals.amount(item("amount" to "12500000.5")))
        assertEquals(BigDecimal("12500.50"), item("amount" to "12500.50").amount)
        assertEquals("₹0.10", OtherApprovals.amount(item("amount" to "0.10")))
        // P6b: a money amount without its currency is never shown as rupees (see p6b).
        assertNull(OtherApprovals.amount(item("currency" to null)))
        // R14: another currency keeps the decimals the server wrote (its own precision), never added or rounded.
        assertEquals("USD 1,250", OtherApprovals.amount(item("amount" to "1250", "currency" to "USD")))
        assertEquals("USD 1,250.00", OtherApprovals.amount(item("amount" to "1250.00", "currency" to "USD")))
        // The amount first: a title cannot push it away or pose as it.
        assertEquals("₹1,50,000.00 · Cement supplier · From A. Example · waiting 2 h", OtherApprovals.rowLine(item(), now))
        assertEquals("₹1,50,000.00 · Cement 50 bags ₹4,500.00 · From A. Example · waiting 2 h", OtherApprovals.rowLine(item("title" to "Cement 50 bags\n\n\u3164\n₹4,500.00"), now))
    }

    @Test
    fun p6_aHiddenAmountSaysSoNeverZeroAndIsNotDecidedHere() {
        for (doctype in listOf("Payment Entry", "Purchase Order", "Purchase Invoice", "Expense Claim")) {
            val hidden = item("doctype" to doctype, "amount" to null)
            assertTrue(OtherApprovals.amountHidden(hidden))
            assertNull(OtherApprovals.amount(hidden))
            assertEquals("Amount hidden from you", OtherApprovals.amountLine(hidden))
            assertFalse(OtherApprovals.rowLine(hidden, now).contains("₹"))
            assertEquals(OtherApprovals.AMOUNT_MISSING, OtherApprovals.notHere(hidden))
        }
        // Payment and petty cash are money whatever the document type (fail closed): an unknown type too.
        for (about in listOf("payment", "petty_cash")) {
            val other = item("doctype" to "Some New Voucher", "about" to about, "amount" to null)
            assertTrue(about, OtherApprovals.amountHidden(other))
            assertEquals("Amount hidden from you", OtherApprovals.amountLine(other))
            assertEquals(OtherApprovals.AMOUNT_MISSING, OtherApprovals.notHere(other))
        }
        // A purchase is money too, whatever its type, but a Material Request, which has no amount: nothing is said hidden.
        assertTrue(OtherApprovals.amountHidden(item("doctype" to "Some New Order", "about" to "purchase", "amount" to null)))
        assertFalse(OtherApprovals.amountHidden(item("doctype" to "Material Request", "about" to "purchase", "amount" to null)))
        // A type without an amount (leave, a material request) shows none, and says nothing is hidden.
        val leave = item("doctype" to "Leave Application", "about" to "leave", "amount" to null, "currency" to null)
        assertFalse(OtherApprovals.amountHidden(leave))
        assertNull(OtherApprovals.amountLine(leave))
        assertNull(OtherApprovals.notHere(leave))
        assertEquals("Approve leave (no amount): Cement supplier", OtherApprovals.question("Approve", leave))
    }

    /** P6b (Opus, 13 Dec): the server leaves the currency out when the person may not read it: never rupees, never decided. */
    @Test
    fun p6b_aMoneyAmountWithoutItsCurrencyIsNeverRupeesAndNeverDecided() {
        val cases = listOf(
            item("currency" to null),                                                           // a type with an amount (Payment Entry)
            item("doctype" to "Some New Voucher", "about" to "petty_cash", "currency" to null),   // money by its kind
            item("doctype" to "Stock Entry", "about" to "store", "currency" to null, "money" to true), // money by the server's word
            item("currency" to "\u200B\u202E"),                                                // only hidden characters: missing
            item("currency" to "\u200B \u200B"),                                               // hidden characters and a space: missing
        )
        for (missing in cases) {
            assertTrue(OtherApprovals.currencyMissing(missing))
            assertNull(OtherApprovals.amount(missing))
            assertEquals("Currency not sent", OtherApprovals.amountLine(missing))
            assertFalse(OtherApprovals.rowLine(missing, now).contains("₹"))
            assertEquals(OtherApprovals.CURRENCY_MISSING, OtherApprovals.blocked(missing))
            assertEquals(OtherApprovals.CURRENCY_MISSING, OtherApprovals.notHere(missing))
            assertFalse(OtherApprovals.question("Approve", missing).contains("₹"))
        }
        // Not money: the number as sent, without a sign; nothing blocks it.
        val other = item("doctype" to "Leave Application", "about" to "leave", "amount" to "2.5", "currency" to null)
        assertFalse(OtherApprovals.currencyMissing(other))
        assertEquals("2.5", OtherApprovals.amount(other))
        assertNull(OtherApprovals.blocked(other))
    }

    /** R13 (P238): the server says which types are money; its amount, any currency, decides in the app; none is the last guard. */
    @Test
    fun p6_r13_theServerSaysWhatIsMoneyAndEveryCurrencyIsShown() {
        // Petty cash and the store, any type: sent with its amount, decided in the app.
        val store = item("doctype" to "Stock Entry", "about" to "store", "amount" to "12500.50", "currency" to "INR", "money" to true)
        assertEquals("₹12,500.50", OtherApprovals.amount(store))
        assertNull(OtherApprovals.notHere(store))
        assertTrue(OtherApprovals.question("Approve", store).contains(" ₹12,500.50: "))
        // Money by the server's word, the amount not sent: the last guard only.
        val missing = item("doctype" to "Stock Entry", "about" to "store", "amount" to null, "money" to "true")
        assertTrue(OtherApprovals.amountHidden(missing))
        assertEquals(OtherApprovals.AMOUNT_MISSING, OtherApprovals.blocked(missing))
        assertFalse(OtherApprovals.AMOUNT_MISSING.contains("web"))
        // Not money by the server's word, and not by ours: nothing hidden.
        assertFalse(OtherApprovals.amountHidden(item("doctype" to "Stock Entry", "about" to "store", "amount" to null, "money" to false)))
        // Our own fail-closed list still stands when the server says false.
        assertTrue(OtherApprovals.amountHidden(item("doctype" to "Payment Entry", "amount" to null, "money" to false)))
        // Another currency with its own decimals, never rounded; negative and zero as they are.
        assertEquals("USD 1,250.505", OtherApprovals.amount(item("amount" to "1250.505", "currency" to "USD")))
        assertEquals("JPY 1,500", OtherApprovals.amount(item("amount" to "1500", "currency" to "JPY")))
        assertEquals("-₹500.00", OtherApprovals.amount(item("amount" to "-500.00")))
        assertEquals("₹0.00", OtherApprovals.amount(item("amount" to "0.00")))
        // A damaged `money` is a damaged item.
        assertNull(OtherApprovals.item(raw("money" to "maybe")))
    }

    @Test
    fun p7_anAmountThatIsNotADecimalMakesTheItemUnreadable() {
        for (bad in listOf("12x", "1,50,000", "₹100", "1e5", "")) {
            if (bad.isEmpty()) continue // empty is no amount (`null`), as the server's null
            assertNull(bad, OtherApprovals.item(raw("amount" to bad)))
        }
        assertNull(OtherApprovals.item(raw("amount" to 150000.0)))
    }

    @Test
    fun p8_ownOrNoActionsGivesNoButton() {
        assertEquals("You sent this. Someone else must decide it.", OtherApprovals.notHere(item("own" to true, "actions" to emptyList<String>())))
        assertEquals("You cannot decide this one now. If you think you should, ask your admin.", OtherApprovals.notHere(item("actions" to emptyList<String>())))
        assertNull(OtherApprovals.notHere(item()))
        assertTrue(item("own" to "true").own)
    }

    @Test
    fun p8b_twoActionsThatReadTheSameMakeTheItemUnreadable() {
        for (pair in listOf(listOf("Approve", "Approve\u202E"), listOf("Approve", "Approve\n"), listOf("Approve", "Approve"), listOf("Pay", " Pay "))) {
            assertNull(pair.toString(), OtherApprovals.item(raw("actions" to pair)))
        }
        assertNotNull(OtherApprovals.item(raw("actions" to listOf("Approve", "Approve partly"))))
    }

    @Test
    fun p8c_aControlCharacterInWhatIsSentBackMakesTheItemUnreadable() {
        for (bad in listOf(raw("actions" to listOf("Approve\u0000x")), raw("name" to "ACC\nPAY"), raw("version" to "v\u00001"), raw("state" to "Pend\ting"), raw("doctype" to "Pay\rEntry"))) {
            assertNull(bad.toString(), OtherApprovals.item(bad))
        }
    }

    @Test
    fun theSendersTextIsOneShortLineOfWhatCanBeSeen() {
        // Every kind of space and blank-looking character is one space; hidden ones go; a cut never splits a character.
        assertEquals("a b c d e f g", Inbox.short("a\u3000b\u00A0c\u2800d\u115F\u1160e\uFFA0\u034Ff\u200Bg"))
        assertEquals("P a y", Inbox.short("P\uFE0Fa\u202Ey\u2066"))
        assertEquals("x", Inbox.short("x\uDB40\uDD00"))
        val cut = Inbox.short("a".repeat(79) + "\uD83D\uDE00" + "b")
        assertEquals("a".repeat(79), cut)
        assertFalse(Character.isHighSurrogate(cut.last()))
        assertEquals("😀" + "b".repeat(78), Inbox.short("😀" + "b".repeat(100)))
        // At most three combining marks after a character: a title cannot draw over the Amount line.
        assertEquals("e\u0301\u0302\u0303x", Inbox.short("e\u0301\u0302\u0303\u0304\u0305\u0306x"))
        assertEquals("a\u20DD\u20DE\u20DDb", Inbox.short("a\u20DD\u20DE\u20DD\u20DEb"))
        assertEquals("x", Inbox.short("\u0301\u0302x"))
        // Common Hindi stays whole: पढ़ें has three marks on one letter.
        assertEquals("\u092A\u0922\u093C\u0947\u0902", Inbox.short("\u092A\u0922\u093C\u0947\u0902"))
        // A lone surrogate is not a character.
        assertEquals("a b", Inbox.short("a\uD800b"))
    }

    /** Cleanup 3.30 (b77): joined characters in the fingerprint question's text join what is seen, and never hide, add or move text. */
    @Test
    fun aJoinerStaysOnlyAloneBetweenTwoSeenCharacters() {
        // Joined emoji and a Hindi half form stay whole.
        val family = "\uD83D\uDC68\u200D\uD83D\uDC69\u200D\uD83D\uDC67"
        assertEquals(family, Inbox.short(family))
        assertEquals("\u0915\u094D\u200D\u0937", Inbox.short("\u0915\u094D\u200D\u0937"))
        assertEquals("a\u200Cb", Inbox.short("a\u200Cb"))
        // Doubled, at either end, beside a space or before a mark: a gap (one space, or nothing at an end).
        assertEquals("a b", Inbox.short("a\u200D\u200Db"))
        assertEquals("a b", Inbox.short("a\u200D\u200Cb"))
        assertEquals("ab", Inbox.short("\u200Dab\u200D"))
        assertEquals("a b", Inbox.short("a \u200Db"))
        assertEquals("a b", Inbox.short("a\u200D b"))
        assertEquals("a", Inbox.short("a\u200D\u0301"))
        // Text-turning controls never stay, joined or not: what is shown is in the order it was written.
        assertEquals("Pay 100 x", Inbox.short("Pay 100\u200D\u202E\u200Dx"))
        for (c in listOf(0x200E, 0x200F, 0x061C, 0x202A, 0x202B, 0x202C, 0x202D, 0x202E, 0x2066, 0x2067, 0x2068, 0x2069)) {
            assertEquals(Integer.toHexString(c), "a b", Inbox.short("a" + String(Character.toChars(c)) + "b"))
        }
        // A cut never leaves a joiner at the end.
        assertEquals("a".repeat(79), Inbox.short("a".repeat(79) + "\u200Db"))
    }

    @Test
    fun p9_theButtonsAreExactlyTheServersActionsInOrder() {
        assertEquals(listOf("Send back", "Approve", "Reject"), item("actions" to listOf("Send back", "Approve", "Reject", " ")).actions)
    }

    @Test
    fun p10_theFingerprintQuestionNamesActionKindAmountAndTitle() {
        assertEquals("Approve payment ₹1,50,000.00: Cement supplier", OtherApprovals.question("Approve", item()))
        assertEquals("Reject purchase ₹1,50,000.00: Cement supplier", OtherApprovals.question("Reject", item("about" to "purchase")))
        // The title is the sender's: one short line, no invisible characters, after the amount.
        assertEquals("Approve payment ₹1,50,000.00: Tea 00.005", OtherApprovals.question("Approve", item("title" to "Tea\n‮00.005")))
        assertEquals("Approve payment ₹1,50,000.00: " + "T".repeat(80), OtherApprovals.question("Approve", item("title" to "T".repeat(300))))
    }

    @Test
    fun p11_theFieldsSent() {
        assertEquals(
            mapOf("doctype" to "Payment Entry", "name" to "ACC-PAY-0001", "action" to "Approve", "version" to "2026-12-01 08:00:00.123456", "request_id" to id, "state" to "Pending"),
            OtherApprovals.args(item(), "Approve", id),
        )
        assertTrue("SD11: the revision shown is in the signed body", "\"version\":\"2026-12-01 08:00:00.123456\"" in SignedDecision.body(OtherApprovals.args(item(), "Approve", id)))
        assertFalse(OtherApprovals.args(item("state" to null), "Approve", id).containsKey("state"))
        // What is sent is kept in its key and found again whatever the version (P18c).
        val d = OtherApprovals.decision(item(), "Approve")
        assertEquals(d, OtherApprovals.decisionOf(OtherApprovals.key(d)))
        assertEquals(d.copy(state = null), OtherApprovals.decisionOf(OtherApprovals.key(d.copy(state = null))))
        assertEquals(OtherApprovals.args(item(), "Approve", id), OtherApprovals.args(OtherApprovals.decisionOf(OtherApprovals.key(d))!!, id))
        assertTrue(OtherApprovals.key(d).startsWith(OtherApprovals.keyPrefix("Payment Entry", "ACC-PAY-0001")))
        assertTrue(OtherApprovals.key(d.copy(version = "v9")).startsWith(OtherApprovals.keyPrefix("Payment Entry", "ACC-PAY-0001")))
        assertFalse(OtherApprovals.key(d).startsWith(OtherApprovals.keyPrefix("Payment Entry", "ACC-PAY-000")))
        assertNull(OtherApprovals.decisionOf("hr:FAE-1"))
        // One ID per document, version and action.
        assertEquals(OtherApprovals.idKey(item(), "Approve"), OtherApprovals.idKey(item(), "Approve"))
        assertTrue(OtherApprovals.idKey(item(), "Approve") != OtherApprovals.idKey(item(), "Reject"))
        assertTrue(OtherApprovals.idKey(item(), "Approve") != OtherApprovals.idKey(item("version" to "2026-12-01 09:00:00"), "Approve"))
    }

    @Test
    fun p12_doneSaysTheNewStateAndSpendsTheId() {
        val said = OtherApprovals.said("Approve", result(Outcome.SAVED, "Saved.", "code" to "done", "state" to "Approved", "version" to "v2"), null, null, now)
        assertEquals("Done: Approve. It is now “Approved”.", said.sentence)
        assertTrue(said.done)
        assertFalse(said.keepId)
        assertTrue(said.reread)
        // A repeat is the first answer.
        assertEquals(said, OtherApprovals.said("Approve", result(Outcome.SAVED, SAVED_BEFORE, "code" to "done", "state" to "Approved", "repeated" to "true"), null, null, now))
    }

    @Test
    fun p13_queuedSaysWhatHappensNext() {
        val said = OtherApprovals.said("Approve", result(Outcome.SAVED, "Saved.", "code" to "queued", "state" to "Pending", "next_state" to "Approved"), null, null, now)
        assertEquals("Done: Approve. ERPNext finishes it in the background, and then it becomes “Approved”. This takes a few minutes; read the list again later.", said.sentence)
        assertTrue(said.done)
    }

    @Test
    fun p14_decidedSaysWhoAndWhenAndTheListIsReadAgain() {
        val now0 = mapOf("state" to "Approved", "version" to "v9", "decided_by" to mapOf("user" to "md@example.com", "name" to "C. Example"), "decided_at" to "2026-12-02 09:30:00.000000")
        val said = OtherApprovals.said("Approve", result(Outcome.REFUSED), "decided", now0, now)
        assertEquals("Someone else decided this first (C. Example, today, 09:30). It is now “Approved”. Nothing was decided by you.", said.sentence)
        assertTrue(said.reread)
        assertFalse(said.keepId)
        // Without a readable `now`, only what is sure; never the user ID.
        assertEquals("Someone else decided this first. Nothing was decided by you.", OtherApprovals.said("Approve", result(Outcome.REFUSED), "decided", null, now).sentence)
        assertEquals("Someone else decided this first. Nothing was decided by you.", OtherApprovals.decidedLine(mapOf("decided_by" to mapOf("user" to "x@example.com", "name" to "x@example.com"), "state" to 5), now))
    }

    @Test
    fun p15_changedIsReadAgainAndAskedAgain() {
        val said = OtherApprovals.said("Approve", result(Outcome.REFUSED), "changed", mapOf("state" to "Pending"), now)
        assertTrue(said.lookAgain)
        assertFalse(said.keepId)
        assertEquals("This changed after you opened it. Nothing was decided. It has been read again: look at it, then decide.", said.sentence)
    }

    @Test
    fun p16_busyAndStillRunningKeepTheSameId() {
        for (code in listOf("busy", "in_progress")) {
            val said = OtherApprovals.said("Approve", result(Outcome.REFUSED), code, null, now)
            assertTrue(code, said.keepId)
            assertFalse(said.done)
        }
        assertEquals("Someone else is deciding this right now. Nothing was decided by you yet. Keep this page open: the app sends it again by itself. It is the same request, so it happens once.",
            OtherApprovals.said("Approve", result(Outcome.REFUSED), "busy", null, now).sentence)
        assertTrue("P319: the page sends it again by itself", OtherApprovals.said("Approve", result(Outcome.REFUSED), "busy", null, now).busy)
        // P319 (owner's review): a payment still busy and not kept: its own words, nothing decided; read again to decide again,
        // never sent again by itself (not `busy`), and a new request (its ID is not kept).
        assertEquals(Said(SignedDecision.BUSY_NOT_KEPT, false, lookAgain = true), OtherApprovals.refusalSaid(SignedDecision.BUSY_NOT_KEPT_CODE))
        assertTrue("b137: checked by itself when the outbox could not keep it", OtherApprovals.said("Approve", result(Outcome.REFUSED), "busy", null, now).unknown)
    }

    @Test
    fun p17_everyRefusalCodeHasItsPlainSentenceAndSpendsTheId() {
        val expected = mapOf(
            "own_document" to "This is your own document. Someone else must decide it. Nothing was decided.",
            "raised_by_you" to "You asked for this leave for them, so someone else decides it. Nothing was decided.",
            "not_allowed" to "You may not take this action on it now. Nothing was decided.",
            "not_through_workflow" to "This can only be moved through its approval steps. Nothing was decided.",
            "own_screen" to "This is decided in its own screen, not here. Nothing was decided.",
            "no_workflow" to "This has no approval steps any more. Nothing was decided.",
            "not_found" to "This could not be found. It may be gone. Nothing was decided.",
            "action_missing" to "This copy of the app sent the decision without what the company system needs. Nothing was decided. Update the app.",
            "version_needed" to "This copy of the app sent the decision without what the company system needs. Nothing was decided. Update the app.",
            "request_id_needed" to Requests.sentence("request_id_needed"),
            "request_id_mismatch" to Requests.sentence("request_id_mismatch"),
            "request_id_used" to Requests.sentence("request_id_used"),
            "request_id_invalid" to Requests.sentence("request_id_invalid"),
            "refused" to "The budget for this month is used up. Nothing was decided.",
        )
        for ((code, sentence) in expected) {
            val said = OtherApprovals.said("Approve", result(if (code.startsWith("own_d") || code == "not_allowed") Outcome.NOT_ALLOWED else Outcome.REFUSED, "The budget for this month is used up."), code, null, now)
            assertEquals(code, sentence, said.sentence)
            assertFalse(code, said.keepId)
            assertFalse(code, said.done)
        }
        // A 403 without a code is "not allowed"; a refusal without a code is the server's readable sentence.
        assertEquals(expected["not_allowed"], OtherApprovals.said("Approve", result(Outcome.NOT_ALLOWED), null, null, now).sentence)
        assertEquals("The company system did not accept this, and gave no reason. Nothing was decided.", OtherApprovals.said("Approve", result(Outcome.REFUSED, "The company system did not accept this, and gave no reason."), null, null, now).sentence)
    }

    @Test
    fun p18_aLostOrDamagedAnswerKeepsTheId() {
        for (outcome in listOf(Outcome.NO_CONNECTION, Outcome.SERVER_FAILED)) {
            val said = OtherApprovals.said("Approve", result(outcome, NO_ANSWER), null, null, now)
            assertTrue(said.keepId)
            assertEquals(NO_ANSWER, said.sentence)
        }
        // The same document reopened: the line before the buttons are offered again.
        assertEquals("Your earlier decision (Approve) did not reach the company system, or its answer was lost. Decide again: the same choice is the same request, so it is done only once.",
            OtherApprovals.resumed("Approve\n"))
        // A 200 that is neither `done` nor `queued` is damaged: it may have been done.
        for (fields in listOf(arrayOf("state" to "Approved"), arrayOf("code" to "ok"))) {
            val said = OtherApprovals.said("Approve", result(Outcome.SAVED, "Saved.", *fields), null, null, now)
            assertEquals(OtherApprovals.NO_ANSWER_READ, said.sentence)
            assertTrue("b137: checked by itself, never a button first", said.unknown)
            assertTrue(said.keepId)
            assertFalse(said.done)
        }
    }

    @Test
    fun p18b_signedOutSaysSignInAgainWithoutTryAgain() {
        // One wording, for a decision and for reading an item.
        val said = OtherApprovals.said("Approve", result(Outcome.NOT_SIGNED_IN, "You are signed out. Sign in again; nothing was saved."), null, null, now)
        assertEquals(OtherApprovals.SIGNED_OUT, said.sentence)
        assertFalse(said.keepId)
        assertFalse(said.done)
        for (status in listOf(401, 302, 303)) assertEquals(OtherOpen.Refused(OtherApprovals.SIGNED_OUT, document = false), OtherApprovals.refusal(status, null))
    }

    @Test
    fun p18c_aRefusalSaidLaterIsInThePastAndAsksNothing() {
        val away = OtherApprovals.resumedAnew("Reject", "away_today")
        assertEquals("Your earlier decision (Reject) was refused at the time: you were marked absent or on leave. Nothing was decided. Decide again.", away)
        assertFalse(away.contains("Sign out"))
        // Every code said later: no order to the person, and nothing of that day said as if it were now.
        for (code in listOf(
            "own_document", "raised_by_you", "not_allowed", "not_through_workflow", "own_screen", "phone_only", "apple_pay_limit", "no_check_in", "away_today", "key_suspended",
            "no_workflow", "not_found", "action_missing", "version_needed", "request_id_needed", "request_id_invalid", "request_id_mismatch", "request_id_used", "refused",
        )) {
            val line = OtherApprovals.resumedAnew("Approve", code)
            for (order in listOf("Sign out", "Update the app", "Check in first", "Start it again", "ask HR")) assertFalse("$code: $order", line.contains(order))
            assertTrue(code, line.endsWith(". Nothing was decided. Decide again."))
        }
        assertEquals("the app was out of date", OtherApprovals.refusalReason("version_needed"))
        assertEquals("you had asked for that leave for them", OtherApprovals.refusalReason("raised_by_you"))
        assertEquals("the company system refused it", OtherApprovals.refusalReason("refused"))
    }

    @Test
    fun p18c_aReopenedDocumentAsksAboutEveryKeptDecision() {
        val approve = OtherApprovals.decision(item(), "Approve")
        val reject = OtherApprovals.decision(item(), "Reject")
        val none = RequestStatus(false, RequestProgress.NOT_RECEIVED, 90) to null
        val running = RequestStatus(true, RequestProgress.IN_PROGRESS, 90) to null
        val doneIt = RequestStatus(true, RequestProgress.DONE, 90) to mapOf("code" to "done", "state" to "Approved")
        assertNull(OtherApprovals.reopened(emptyList()))
        // Done wins, and names the action that went through (not the first kept).
        val found = OtherApprovals.reopened(listOf(reject to none, approve to doneIt))!!
        assertEquals(approve, found.decision)
        assertEquals("Done: Approve. It is now “Approved”.", found.said!!.sentence)
        assertEquals(Requests.sentence("in_progress"), OtherApprovals.reopened(listOf(reject to none, approve to running))!!.said!!.sentence)
        // Could not be checked: never "did not reach the server"; Try again on the same ID.
        val damagedDone = RequestStatus(true, RequestProgress.DONE, 90) to mapOf("code" to "don e?", "state" to listOf(1))
        for (unknown in listOf(null to null, RequestStatus(true, RequestProgress.DONE, 90) to null, damagedDone)) {
            val r = OtherApprovals.reopened(listOf(approve to unknown))!!
            assertEquals(OtherApprovals.CHECK_FAILED, r.said!!.sentence)
            assertTrue("b137: checked by itself", r.said!!.unknown)
            assertTrue(r.said!!.keepId)
        }
        // Done, but refused first with a known code: known not decided, by that code; never "could not check".
        val refused = RequestStatus(true, RequestProgress.DONE, 90) to mapOf("code" to "no_check_in")
        val refusedFirst = OtherApprovals.reopened(listOf(approve to refused))!!
        assertEquals("no_check_in", refusedFirst.refused)
        assertNull(refusedFirst.said)
        // S2: every refused kept decision is named, so each ID is spent.
        val away = RequestStatus(true, RequestProgress.DONE, 90) to mapOf("code" to "away_today")
        assertEquals(listOf(approve, reject), OtherApprovals.reopened(listOf(approve to refused, OtherApprovals.decision(item(), "Hold") to none, reject to away))!!.spent)
        // N1: in_progress as a first answer is no refusal: it may yet be done, and the ID is kept.
        OtherApprovals.reopened(listOf(approve to (RequestStatus(true, RequestProgress.DONE, 90) to mapOf("code" to "in_progress"))))!!.let {
            assertEquals(OtherApprovals.CHECK_FAILED, it.said!!.sentence)
            assertTrue(it.said!!.keepId)
        }
        // A known refusal next to one that could not be checked: could not be checked wins.
        assertEquals(OtherApprovals.CHECK_FAILED, OtherApprovals.reopened(listOf(approve to refused, reject to (null to null)))!!.said!!.sentence)
        // A code this app does not know is not a refusal: it may have been done.
        assertEquals(OtherApprovals.CHECK_FAILED, OtherApprovals.reopened(listOf(approve to (RequestStatus(true, RequestProgress.DONE, 90) to mapOf("code" to "approved_later"))))!!.said!!.sentence)
        assertEquals("Your earlier decision (Approve) was refused at the time: you had not checked in. Nothing was decided. Decide again.", OtherApprovals.resumedAnew("Approve", "no_check_in"))
        assertEquals("Your earlier decision (Approve) did not reach the company system. Nothing was decided. Decide again.", OtherApprovals.resumedAnew("Approve", null))
        // Never received: decide again.
        val never = OtherApprovals.reopened(listOf(approve to none))!!
        assertNull(never.said)
        assertEquals(approve, never.decision)
    }

    private val done = RequestStatus(true, RequestProgress.DONE, 90)

    @Test
    fun p19_requestStatusDoneGivesTheFirstAnswer() {
        val found = listOf(mapOf("what" to "call", "method" to "approval_decide", "answer" to mapOf("code" to "done", "state" to "Approved", "request_id" to id)))
        val first = OtherApprovals.firstAnswer(done, found)
        assertNotNull(first)
        assertEquals("Done: Approve. It is now “Approved”.", OtherApprovals.accepted("Approve", first!!)!!.sentence)
    }

    @Test
    fun p20_anythingElseSendsTheSameCallAgain() {
        val found = listOf(mapOf("what" to "call", "method" to "approval_decide", "answer" to mapOf("code" to "done")))
        assertNull(OtherApprovals.firstAnswer(RequestStatus(false, RequestProgress.NOT_RECEIVED, 90), emptyList<Any>()))
        assertNull(OtherApprovals.firstAnswer(RequestStatus(true, RequestProgress.IN_PROGRESS, 90), found))
        assertNull(OtherApprovals.firstAnswer(null, found))
        assertNull(OtherApprovals.firstAnswer(done, "[]"))
        assertNull(OtherApprovals.firstAnswer(done, listOf(mapOf("what" to "call", "method" to "review", "answer" to mapOf("code" to "done")))))
        // A first answer that is not one of ours is not taken for done.
        assertNull(OtherApprovals.accepted("Approve", mapOf("code" to "busy")))
    }

    @Test
    fun p21_anItemTheServerWillNotShow() {
        assertEquals(OtherOpen.Refused("This is decided in its own screen, not here.", document = false), OtherApprovals.refusal(417, "own_screen"))
        assertEquals(OtherOpen.Refused("This has no approval steps now, so there is nothing to decide here.", document = false), OtherApprovals.refusal(417, "no_workflow"))
        for ((status, code) in listOf(403 to "not_allowed", 417 to "not_found", 403 to null, 404 to null)) {
            assertEquals(OtherOpen.Refused("You may not open this, or it no longer waits. It may be decided already.", document = false), OtherApprovals.refusal(status, code))
        }
        assertEquals(OtherOpen.Unreadable(OtherApprovals.UNREADABLE), OtherApprovals.refusal(500, null))
    }

    @Test
    fun p23_p26_decisionsAreTheKeyPhonesOnADayWithACheckIn() {
        fun said(code: String) = OtherApprovals.said("Approve", result(Outcome.NOT_ALLOWED, "x"), code, null, now)
        // P23: not this phone; nothing to try again.
        for (code in listOf("phone_only", "apple_pay_limit")) {
            assertTrue(code, said(code).sentence.contains("phone that holds your key"))
            assertFalse(said(code).keepId)
            assertNull(OtherApprovals.next(code))
        }
        assertEquals(OtherApprovals.PHONE_ONLY, said("phone_only").sentence)
        // P24: check in first, with the way to it.
        assertEquals("Check in first: a decision needs today's check-in. Nothing was decided.", said("no_check_in").sentence)
        assertEquals(ThenStep.CHECK_IN, OtherApprovals.next("no_check_in"))
        // P25: the sessions end: said, and signing out, for a decision and for a reading.
        assertEquals(OtherApprovals.AWAY_TODAY, said("away_today").sentence)
        assertEquals(OtherApprovals.KEY_SUSPENDED, said("key_suspended").sentence)
        for (code in listOf("away_today", "key_suspended")) {
            assertEquals(ThenStep.SIGN_OUT, OtherApprovals.next(code))
            assertFalse(said(code).keepId)
            assertEquals(ThenStep.SIGN_OUT, (OtherApprovals.refusal(403, code) as OtherOpen.Refused).next)
        }
        assertNull(OtherApprovals.next("refused"))
        // P26: no sentence sends anyone to the web to decide.
        val sentences = listOf("own_screen", "not_through_workflow", "no_workflow", "refused", "phone_only").map { said(it).sentence } +
            listOf(item("about" to null), item("amount" to null), item("actions" to emptyList<String>())).mapNotNull(OtherApprovals::notHere) +
            listOf(OtherApprovals.refusal(417, "own_screen"), OtherApprovals.refusal(417, "no_workflow")).map { (it as OtherOpen.Refused).sentence }
        for (s in sentences) assertFalse(s, s.contains("web"))
    }

    /** What each new line says of an item that names these: the project line, the row's line, the lines of the page's card. */
    private fun said(vararg changes: Pair<String, Any?>) = item(*changes).let { Triple(OtherApprovals.projectLine(it), OtherApprovals.contextLine(it), OtherApprovals.contextLines(it)) }

    @Test
    fun p27_oneProjectIsNamedAndSeveralAreCountedNeverOnlyTheFirst() {
        assertEquals(Triple("Bypass", "Bypass", emptyList<String>()), said("project" to "PRJ-1", "project_label" to "Bypass", "project_count" to 1, "project_labels" to emptyList<String>()))
        // One item comes as text ("2"), an item of the list as a number: both are read.
        for (count in listOf<Any>(3, 3L, "3")) {
            assertEquals(Triple("Multiple projects (3)", "Multiple projects (3)", listOf("Project: Bypass", "Project: Canal")),
                said("project_count" to count, "project_labels" to listOf("Bypass", "Canal")))
        }
    }

    @Test
    fun p28_notTiedToAProjectOnlyWhenTheServerCountedNone() {
        assertEquals("Not tied to a project", said("project_count" to 0).first)
        assertEquals("Not tied to a project", said("project_count" to "0").second)
        val nothing = Triple<String?, String?, List<String>>(null, null, emptyList())
        assertEquals("one this person may not see", nothing, said("project_count" to 1, "project_label" to null))
        assertEquals("a type with no place for a project (leave), or nothing to say", nothing, said("project_count" to null, "project_label" to null, "project_labels" to emptyList<String>()))
        assertEquals("an older server", nothing, said())
        // The words of a label decide nothing: a project of that name is one project.
        assertEquals("Not tied to a project", said("project_count" to 1, "project_label" to "Not tied to a project").first)
        assertEquals(emptyList<String>(), said("project_count" to 1, "project_label" to "Multiple projects (3)", "project_labels" to listOf("Bypass")).third)
    }

    @Test
    fun p29_departmentCostCentreAndPartyByTheirNames() {
        val all = arrayOf<Pair<String, Any?>>("project_count" to 1, "project_label" to "Bypass", "department" to "Stores", "cost_center" to "Plant", "party_label" to "Road Office", "site_label" to "Site A")
        assertEquals(Triple("Bypass", "Bypass · Stores · Road Office", listOf("Department: Stores", "Cost centre: Plant", "Party: Road Office")), said(*all))
        assertEquals("Site A", item(*all).siteLabel)
        // The party the title already says is not said twice in the row; the page still names it.
        val same = said("party_label" to " Cement supplier ")
        assertNull(same.second)
        assertEquals(listOf("Party: Cement supplier"), same.third)
        // A hidden project leaves only its own part out.
        assertEquals("Stores", said("project_count" to 1, "department" to "Stores").second)
    }

    @Test
    fun p29b_aNameThatIsNotForEveryLineSaysSo() {
        for (yes in listOf<Any>(true, "true")) {
            val partly = arrayOf<Pair<String, Any?>>("project_count" to 1, "project_label" to "Bypass", "project_partial" to yes, "cost_center" to "Plant", "cost_center_partial" to yes)
            assertEquals(Triple("Bypass (some lines)", "Bypass (some lines)", listOf("Cost centre: Plant (some lines)")), said(*partly))
        }
        // A long name is shortened before the words, never the words.
        assertTrue(said("project_count" to 1, "project_label" to "long ".repeat(40), "project_partial" to true).first!!.endsWith(" (some lines)"))
        for (no in listOf<Any?>(false, "false", null, "maybe", 1, listOf(true))) {
            assertEquals("$no", Triple("Bypass", "Bypass", listOf("Cost centre: Plant")),
                said("project_count" to 1, "project_label" to "Bypass", "project_partial" to no, "cost_center" to "Plant", "cost_center_partial" to no))
        }
        // Never beside a hidden name, several projects or none.
        assertEquals(Triple<String?, String?, List<String>>(null, null, emptyList()), said("project_count" to 1, "project_partial" to true, "cost_center_partial" to true))
        assertEquals("Multiple projects (2)", said("project_count" to 2, "project_partial" to true).first)
        assertEquals("Not tied to a project", said("project_count" to 0, "project_partial" to true).first)
    }

    @Test
    fun p30_aDamagedNewFieldIsNotSentAndNeverMakesTheItemUnreadable() {
        val whole = item()
        for (bad in listOf<Any?>(7, true, listOf("x"), mapOf("a" to "b"), "", "  ", "\u200B\u202E", null)) {
            for (field in listOf("project_label", "site_label", "department", "cost_center", "party_label")) assertEquals("$field = $bad", whole, item(field to bad))
        }
        for (bad in listOf<Any?>("many", "", -1, "-1", 1.5, true, listOf(1), null)) assertEquals("project_count = $bad", whole, item("project_count" to bad))
        for (bad in listOf<Any?>("Bypass", 7, mapOf("a" to "b"), null, listOf(null, 3, "", listOf("x")))) assertEquals("project_labels = $bad", whole, item("project_labels" to bad))
        assertNotNull(OtherApprovals.page(mapOf("items" to listOf(raw("project_count" to "many", "project_labels" to 3, "party_label" to 7)), "more" to false, "next" to null)))
        // A name someone typed: one short line of what can be seen; and none of it is in what the fingerprint signs or what is sent.
        val typed = item("project_count" to 1, "project_label" to "Bypass\n\n\u202E₹4,500.00", "party_label" to "Road\nOffice")
        assertEquals("Bypass ₹4,500.00 · Road Office", OtherApprovals.contextLine(typed))
        assertEquals(OtherApprovals.question("Approve", whole), OtherApprovals.question("Approve", typed))
        assertEquals(OtherApprovals.args(whole, "Approve", id), OtherApprovals.args(typed, "Approve", id))
        assertEquals(OtherApprovals.idKey(whole, "Approve"), OtherApprovals.idKey(typed, "Approve"))
    }

    @Test
    fun p22_whoElseItWaitsForByNameOnly() {
        assertEquals("Also waiting for: B. Example", OtherApprovals.othersLine(item()))
        assertNull(OtherApprovals.othersLine(item("others" to listOf(mapOf("user" to "x@example.com", "name" to null)))))
        assertNull(OtherApprovals.othersLine(item("others" to null)))
    }
}
