package com.example.erp.app

import android.content.Context
import android.util.Base64
import androidx.core.content.edit
import com.example.erp.app.fence.FenceWatch
import com.example.erp.core.ApprovedDays
import com.example.erp.core.Attendance
import com.example.erp.core.BackgroundSend
import com.example.erp.core.BoundaryWalk
import com.example.erp.core.CaptureAnswer
import com.example.erp.core.ClockMark
import com.example.erp.core.FenceTimes
import com.example.erp.core.Grant
import com.example.erp.core.JobAnswer
import com.example.erp.core.LeaveForm
import com.example.erp.core.LeaveSend
import com.example.erp.core.MarkRow
import com.example.erp.core.MyHr
import com.example.erp.core.Outbox
import com.example.erp.core.Outcome
import com.example.erp.core.Pending
import com.example.erp.core.PlaceRead
import com.example.erp.core.Reply
import com.example.erp.core.Requests
import com.example.erp.core.SendClass
import com.example.erp.core.SendToken
import com.example.erp.core.SignedDecision
import com.example.erp.core.Tasks
import com.example.erp.core.TeamMark
import com.example.erp.core.TeamOffline
import com.example.erp.core.TeamRequests
import com.example.erp.core.Tracer
import com.example.erp.core.Transport
import com.example.erp.face.PhoneFaces
import com.example.erp.face.TeamMarks
import java.io.File
import java.time.LocalDate
import java.time.LocalDateTime
import java.time.ZoneOffset
import kotlinx.coroutines.delay
import kotlinx.coroutines.runBlocking
import kotlinx.coroutines.withTimeout
import org.json.JSONArray
import org.json.JSONObject
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertThrows
import org.junit.Assert.assertTrue
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.RuntimeEnvironment
import org.robolectric.annotation.Config

/**
 * An app update keeps the unsent work: each sample in `src/test/resources/kept-work` is the phone's storage as one
 * released version wrote it (sealed values and files) with, in plain text, what was put in. Today's code must read all of
 * it and send it unchanged. A field that today's reader needs and an older version did not write, or one renamed in
 * writer and reader together, passes every round-trip test and fails here, with the item's name. How to add a sample:
 * the README beside them. Everything in a sample is made up; its keys are the tests' own.
 *
 * Only the outbox is sent here; the walk, the messages, the site events and the background copies are only read back.
 * Not covered: the phone's real key store (played here), and the app's storage itself, which Android keeps at an update.
 */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [35])
class KeptWorkTest {
    private val app: Context get() = RuntimeEnvironment.getApplication()

    @After
    fun close() {
        erase()
        Session.lock()
    }

    @Test
    fun workKeptByEveryReleasedVersionIsReadAndSentUnchanged() {
        val samples = File("src/test/resources/kept-work").listFiles { f -> f.extension == "json" }.orEmpty().sortedBy { it.name }
        assertTrue("no sample found", samples.isNotEmpty())
        val problems = samples.flatMap { file -> check(JSONObject(file.readText())).map { "${file.name}: $it" } }
        assertEquals("work an older version kept is lost by an update:\n" + problems.joinToString("\n"), 0, problems.size)
    }

    /** The writer of the samples, checked the same way, so it is ready at the next release; its sample is in the report. */
    @Test
    fun workKeptByThisVersionIsReadAndSentUnchanged() {
        val sample = write()
        assertEquals("", check(sample).joinToString("\n"))
        println("KEPT-WORK-SAMPLE $sample")
    }

    /** A new kind of kept save needs its line in [saves], so the next sample holds it. */
    @Test
    fun everyKindTheOutboxKeepsIsInTheSample() {
        val kinds = Outbox.ROUTES.filter { it.sendClass == SendClass.QUEUE && it.wired }.map { it.method to it.action }
        val written = saves().map { it.method to it.args["action"].takeIf { _ -> it.method == Tasks.ACT } } + (TeamOffline.SYNC to null)
        assertEquals("kinds without a line in saves()", emptyList<Any>(), kinds - written.toSet())
    }

    // ---------- the made-up work ----------

    private fun id(n: Int) = "kept-" + n.toString().padStart(12, '0')
    private fun photo(n: Int) = "data:image/jpeg;base64," + Base64.encodeToString("made-up photo $n".toByteArray(), Base64.NO_WRAP)

    private fun save(n: Int, method: String, what: String, args: Map<String, String?>) =
        Pending(id(n), method, args + ("request_id" to id(n)), what, "doc|$n", "key|$n", ME, T0 + n, 7 * Outbox.ONE_DAY_MS, offsetS = OFFSET_S)

    /** A late save's own fields, its signature with them (b97). */
    private val late = Outbox.lateFields(T0, ZoneOffset.UTC, OFFSET_S) + BackgroundSend.lateFields("eyJsYXRlIjoxfQ", byteArrayOf(1, 2, 3))

    /** One of every kind the outbox keeps (core `Outbox.ROUTES`); the team's mark is [mark], kept by its own store. */
    private fun saves(): List<Pending> = listOf(
        save(1, Attendance.CHECK_IN, "Check in at Site A, without signal", mapOf("payload" to """{"offline":true,"photo":"${photo(1)}","signed":"eyJ1Ijoi","signature":"AQID"}""")).copy(limitMs = Outbox.ONE_DAY_MS, header = "eyJ1Ijoi.AQID"),
        save(2, Attendance.CHECK_OUT, "Check out at Site A, without signal", mapOf("payload" to """{"offline":true,"photo":"${photo(2)}","late_signed":"eyJ4IjoxfQ","late_signature":"AQID"}""")).copy(limitMs = Outbox.ONE_DAY_MS),
        save(3, Attendance.CHECK_IN, "Check in at Site B", mapOf("payload" to """{"photo":"${photo(3)}"}""")).copy(limitMs = 600_000, tried = true, online = true, offsetS = null, mark = CLOCK),
        save(4, Attendance.SAVE_CAPTURE, "Mark Worker One present", mapOf("payload" to """{"photo":"${photo(4)}"}""")).copy(limitMs = 600_000, tried = true, online = true, offsetS = null, mark = CLOCK, refused = "Not on the list."),
        save(5, Tasks.ADD, "Add the task: Clean the store", late + mapOf("title" to "Clean the store", "responsible" to ME, "due" to null)).copy(tried = true),
        save(6, Tasks.ACT, "Start: Clean the store", late + mapOf("action" to "start", "name" to "TT-1", "revision" to "2")).copy(tried = true),
        save(7, Tasks.ACT, "Wait: Paint the gate", mapOf("action" to "wait", "name" to "TT-2", "reason" to "No paint, \"blue\"")),
        save(8, Tasks.ACT, "Done: Photograph the gate", late + mapOf("action" to "done", "name" to "TT-3", "photo" to photo(8))).copy(tried = true),
        save(9, Tasks.ACT, "Done: Photograph the store", mapOf("action" to "done", "name" to "TT-4", "photo" to photo(9))),
        save(10, MyHr.APPLY, "Leave request: Casual Leave, 2 Dec", mapOf("payload" to """{"leave_type":"Casual Leave"}""")).copy(tried = true),
        save(11, MyHr.CANCEL, "Cancel leave request: Casual Leave, 2 Dec", mapOf("name" to "LA-1", "modified" to "2026-12-01 10:00:00")).copy(tried = true),
        save(12, TeamRequests.REQUEST, "Team request: Worker One", mapOf("payload" to """{"site":"SITE-A","employee":"EMP-1"}""")).copy(tried = true, limitMs = null, offsetS = null),
        save(ANSWERED, Tasks.ACT, "Start: Paint the gate", late + mapOf("action" to "start", "name" to "TT-5")).copy(tried = true),
    )

    /** One signed decision of every kind that is sent again, each with its own signature. */
    private fun decisions(): List<Pending> = SignedDecision.METHODS.filter(SignedDecision::resends).sorted().mapIndexed { i, method ->
        val id = id(100 + i)
        Pending(
            id, method, mapOf("doctype" to "Leave Application", "name" to "LA-$i", "names" to "[\"LA-$i\"]", "remarks" to null, "request_id" to id),
            // P24 (CD9): a cancel is told by its own name. In words here, so another name on the phone fails too.
            if (method == ApprovedDays.CANCEL) "Cancel a day" else SignedDecision.WHAT, "decision|$id", "decision|$id", ME, T0 + 100 + i,
            if (method in SignedDecision.NO_LATE) 120_000 else SignedDecision.RESEND_MS, // SD20: only the signature's own seconds
            tried = true, offsetS = OFFSET_S, decision = "eyJ1Ijoi$i.MEUCIQ$i", mark = CLOCK,
        )
    }

    private fun mark(n: Int, hand: Boolean = false) = TeamMark(
        "capture-" + n.toString().padStart(12, '0'), id(200 + n), ME, "EMP-$n", "Worker $n", "SITE-A", "SHIFT-DAY", LocalDate.of(2026, 12, 22), T0, hand,
        """[{"capture_id":"capture-$n","photo":"${photo(200 + n)}"}]""", if (hand) """[{"attempt_id":"attempt-$n"}]""" else "[]",
    )

    private val form = LeaveForm("Casual Leave", LocalDate.of(2026, 12, 2), LocalDate.of(2026, 12, 4), halfDay = true, halfDayDate = LocalDate.of(2026, 12, 3), reason = "Family", workFromHome = true)

    private val event = FenceTimes.Event(id(400), ME, "SITE-A", true, "2026-12-22 09:00:00", OFFSET_S, 12.5, T0)

    // ---------- the phone ----------

    private fun prefs(file: String) = app.getSharedPreferences(file, Context.MODE_PRIVATE)

    /** Nothing kept, a new process, the app open (the fingerprint played by the tests' data key). */
    private fun erase() {
        ReceiverInbox.forget(app)
        OutboxStoreTest.newStore()
        for (file in FILES) prefs(file).edit(commit = true) { clear() }
        for (dir in DIRS) File(app.noBackupFilesDir, dir).deleteRecursively()
        SendSafe.chip = PlayedChip()
        Session.open(ByteArray(32) { 7 })
        ReceiverInbox.canSend = { false }
        ReceiverInbox.now = { T0 }
        ReceiverInbox.word = { "VERIFY" }
    }

    private fun box(): OutboxStore = OutboxStore.of(app).also {
        it.user = { ME }
        it.phoneClock = { CLOCK }
        it.senders = mapOf(TeamOffline.SYNC to TeamMarks.Sender(app))
    }

    private fun hr(writer: Transport) = ServerHr(
        writer, writer, Tracer(), box(), lateDays = { 7 }, clock = { T0 }, loadDraft = { Safe(app).read(ServerHr.DRAFT) },
        saveDraft = { text -> if (text == null) true.also { Safe(app).remove(ServerHr.DRAFT) } else Safe(app).put(ServerHr.DRAFT, text) },
    )

    private fun walk(writer: Transport) = ServerWalk(
        { _, _, _ -> Reply.Answer(200, fields = mapOf("user" to ME, "contract" to "none")) }, writer, Tracer(), user = { ME }, grants = { emptyList() },
        load = { Safe(app).get(ServerWalk.KEPT) },
        save = { text -> if (text == null) true.also { Safe(app).remove(ServerWalk.KEPT) } else Safe(app).put(ServerWalk.KEPT, text) },
        sign = { _, _, done -> done(KeyOutcome.Done(byteArrayOf(1, 2, 3))) },
    )

    // ---------- writing a sample, by the app's own code ----------

    private fun write(): JSONObject {
        erase()
        assertTrue(SendSafe.ready(app))
        assertTrue(SendBox.keepToken(app, SendToken("A".repeat(43), ME, T0)))
        val box = box()
        box.keepClock(OFFSET_S)

        // First what was answered already: a line still to be told, a mark being checked, a mark that can never go.
        val sent = save(300, MyHr.CANCEL, "Cancel leave request: Sick Leave, 1 Dec", mapOf("name" to "LA-0"))
        val (checking, never, waiting) = Triple(mark(1), mark(2), mark(3, hand = true))
        assertTrue(box.keep(sent))
        for (m in listOf(checking, never)) assertTrue(TeamMarks.keep(app, m, PhoneFaces.wipeToken(), 3))
        TeamMarks.settle(app, listOf(CaptureAnswer(checking.captureId, "FC-1", "created", "Checking", null, null, null, null)), PhoneFaces.wipeToken(), null)
        box.remove(checking.requestId)
        flush(box) { method, _, _ -> if (method == TeamOffline.SYNC) Reply.Answer(403, "x", mapOf("code" to "phone_not_attested", "marks_final" to "true")) else OK }
        assertTrue("only told lines are left", box.waiting.isEmpty())

        for (item in saves()) assertTrue(item.what, box.keep(item))
        for (d in decisions()) assertTrue(d.method, box.keepDecision(d.method, d.args, d.id, d.decision!!, CLOCK, d.madeAt))
        assertTrue(TeamMarks.keep(app, waiting, PhoneFaces.wipeToken(), 3))
        val sync = Pending(waiting.requestId, TeamOffline.SYNC, TeamOffline.syncArgs("device-1", waiting), "", waiting.key, waiting.key, ME, T0, 3 * TeamOffline.DAY, mark = CLOCK)
        assertTrue(SendBox.keep(app, sync))
        val answer = JobAnswer(id(ANSWERED), JobAnswer.Kind.ANSWERED, Outcome.SAVED, "none")
        assertTrue(SendBox.answer(app, answer))
        assertTrue(FenceWatch.keep(app, event))
        // The app stopped while a leave request was on its way; a signed walk whose answer was lost; an SMS to hand over.
        assertThrows(AssertionError::class.java) { hr { _, _, _ -> throw AssertionError("the app stopped") }.ask(form, DRAFT_ID, "EMP-A") }
        val walked = writeWalk()
        ReceiverInbox.follow(app, listOf(Grant.NumberReceiver("testing")))
        ReceiverInbox.heard(app, "+910000000000", listOf("VERIFY ABCD2345"))

        val copies = saves().filter { it.id != id(ANSWERED) && BackgroundSend.may(it, ME) }.map { it.copy(what = "", mark = CLOCK) } + sync
        val expect = JSONObject()
            .put("outbox", byId(saves() + decisions(), { it.id }) { described(it) }.put(waiting.requestId, described(
                Pending(waiting.requestId, TeamOffline.SYNC, mapOf("capture_id" to waiting.captureId), TeamOffline.what(waiting.name), waiting.key, waiting.key, ME, 0, 3 * TeamOffline.DAY),
            ).apply { remove("made_at") })) // its own store stamps it with the real clock
            .put("told", JSONObject().put(sent.id, "true Sent: ${sent.what}.").put(never.requestId, "false " + TeamOffline.finalWords(never.name)))
            .put("clock", JSONObject().put("offset_s", OFFSET_S).put("trusted", true))
            .put("copies", byId(copies, { it.id }) { described(it) })
            .put("copies tried", byId(saves().filter { it.tried && BackgroundSend.may(it, ME) }, { it.id }) { true })
            .put("job answers", JSONObject().put(answer.id, described(answer)))
            .put("send token", JSONObject().put("token", "A".repeat(43)).put("user", ME).put("issued_at", T0).put("offset_s", OFFSET_S))
            .put("marks", JSONObject().put(waiting.captureId, JSONObject(TeamOffline.text(waiting))))
            .put("mark rows", JSONObject().put(checking.captureId, "EMP-1 Worker 1 SITE-A SHIFT-DAY 2026-12-22 $T0 CHECKING ${TeamOffline.CHECKING}"))
            .put("final marks", JSONObject().put(never.captureId, JSONObject(TeamOffline.text(never))))
            .put("site events", JSONObject().put(event.id, described(event)))
            .put("leave on its way", JSONObject().put(DRAFT_ID, JSONObject(LeaveSend.applyArgs(form, DRAFT_ID).getValue("payload")!!)))
            .put("walk", walked)
            .put("messages", byId(ReceiverInbox.all(), { it.requestId }) { "${it.sender} ${it.text} ${it.receivedAt} ${it.heardMs}" })
        val stored = JSONObject()
        for (file in FILES) stored.put(file, JSONObject(prefs(file).all))
        val files = JSONObject()
        for (dir in DIRS) File(app.noBackupFilesDir, dir).walkTopDown().filter { it.isFile }.sorted()
            .forEach { files.put("$dir/${it.name}", Base64.encodeToString(it.readBytes(), Base64.NO_WRAP)) }
        // Through text once, as a sample read from its file.
        return JSONObject(JSONObject().put("expect", expect).put("stored", stored).put("files", files).toString())
    }

    private fun writeWalk(): JSONObject = runBlocking {
        val writer = Transport { method, _, _ ->
            when (method) {
                BoundaryWalk.START -> Reply.Answer(200, fields = mapOf("ok" to "true", "session" to "FSBS-1", "settings" to """{"point_accuracy_m": 15.0, "max_points": 400}"""))
                BoundaryWalk.ADD_POINTS -> Reply.Answer(200, fields = mapOf("ok" to "true"))
                else -> Reply.NoConnection("lost", sent = true)
            }
        }
        val run = WalkRun(walk(writer), this, "SITE-A", "Site A", zoneWalk = false)
        fun fix(n: Int) = PlaceRead.Fix(12.9 + n * 0.0001, 77.5, 5.0, LocalDateTime.of(2026, 12, 22, 9, 0, n), false)
        run.corners = true
        run.begin()
        run.zone = "Camp"
        for (n in 0..2) assertTrue(run.tapping() && run.corner(fix(n)))
        assertTrue(run.tapping() && run.corner(fix(3), 2.5, BoundaryWalk.COMPASS) { _, _ -> 90.0 })
        withTimeout(10_000) { while (!run.allSent || run.busy) delay(5) }
        run.reason = "The camp moved"
        run.finish()
        run.signAndClose(null)
        withTimeout(10_000) { while (run.busy) delay(5) }
        assertTrue("signed and kept", run.signedClose)
        described(run)
    }

    // ---------- reading a sample with today's code ----------

    /** What [sample]'s work lost: read back, then sent. Each line names the item and its field. */
    private fun check(sample: JSONObject): List<String> {
        erase()
        val stored = sample.getJSONObject("stored")
        for (file in stored.keys()) prefs(file).edit(commit = true) { stored.getJSONObject(file).let { for (name in it.keys()) putString(name, it.getString(name)) } }
        val files = sample.getJSONObject("files")
        for (name in files.keys()) File(app.noBackupFilesDir, name).apply { parentFile!!.mkdirs() }.writeBytes(Base64.decode(files.getString(name), Base64.NO_WRAP))
        SendSafe.chip = PlayedChip().apply { made = true }

        val expect = sample.getJSONObject("expect")
        val lost = missing("", expect, read()).toMutableList()
        if (box().unreadable) lost += blamed()

        // Sent: each item once, with exactly what was kept and its signature; what the job had answered is not sent again.
        val leave = expect.getJSONObject("leave on its way").keys().next()
        val sends = JSONObject()
        val box = box()
        val leaveArgs = box.waiting.firstOrNull { it.id == leave }?.let { plain(it.args) } ?: JSONObject()
        flush(box) { method, args, id ->
            if (sends.has(id) && method != TeamOffline.SYNC) lost += "sent / $id (${method.substringAfterLast('.')}): sent twice"
            sends.put(id, JSONObject().put("method", method).put("args", plain(args)).put("decision", box.decisionHeader(id) ?: JSONObject.NULL))
            if (method == TeamOffline.SYNC) Reply.Answer(403) else OK // a gateway's page: the mark stays kept and is tried again
        }
        val answered = expect.getJSONObject("job answers")
        val outbox = expect.getJSONObject("outbox")
        val due = JSONObject()
        for (id in outbox.keys()) {
            val item = outbox.getJSONObject(id)
            if (answered.has(id)) continue
            val args = item.getJSONObject("args")
            val mark = expect.getJSONObject("marks").optJSONObject(args.optString("capture_id"))
            due.put(id, JSONObject().put("method", item.getString("method")).put("decision", item.get("decision")).put("args", if (mark == null) args else JSONObject().put("captures", mark.get("captures")).put("attempts", mark.get("attempts"))))
        }
        due.put(leave, JSONObject().put("method", MyHr.APPLY).put("args", leaveArgs)) // its payload was compared in [read]
        lost += missing("sent", due, sends)
        for (id in answered.keys()) if (sends.has(id)) lost += "sent / $id: sent again after its answer"
        // An argument added while sending breaks a kept signature, which is over all of them. A team mark's are made at its send.
        for (id in due.keys()) {
            val send = sends.optJSONObject(id)?.takeIf { it.getString("method") != TeamOffline.SYNC } ?: continue
            val args = due.getJSONObject(id).getJSONObject("args")
            for (name in send.getJSONObject("args").keys()) if (!args.has(name)) lost += "sent / $id (${send.getString("method").substringAfterLast('.')}) / args / $name: added while sending"
        }
        for (item in box.waiting) if (item.method != TeamOffline.SYNC) lost += "sent / ${item.id}: still waiting"
        return lost
    }

    /** Everything kept, read by the app's own readers, in the shape of a sample's `expect`. */
    private fun read(): JSONObject {
        val box = box()
        val token = PhoneFaces.wipeToken()
        val now = JSONObject()
            .put("outbox", byId(box.waiting, { it.id }) { described(whole(it)) })
            .put("told", byId(box.told, { it.id }) { "${it.ok} ${it.sentence}" })
            .put("clock", JSONObject().put("offset_s", box.clockOffsetS ?: JSONObject.NULL).put("trusted", box.trustedNowMs() != null))
            .put("copies", byId(SendBox.items(app)?.items.orEmpty(), { it.id }) { described(it) })
            .put("copies tried", byId(SendBox.tried(app).orEmpty(), { it }) { true })
            .put("job answers", byId(SendBox.answers(app).orEmpty(), { it.id }) { described(it) })
            .put("send token", JSONObject().put("token", SendBox.token(app)?.token).put("user", SendBox.token(app)?.user).put("issued_at", SendBox.token(app)?.issuedAtMs).put("offset_s", SendBox.offset(app)))
            .put("marks", byId((marks("storedMarks", app) as Pair<*, *>).first as List<*>, { (it as TeamMark).captureId }) { JSONObject(TeamOffline.text(it as TeamMark)) })
            .put("mark rows", byId(marks("storedRows", app) as List<*>, { (it as MarkRow).captureId }) { (it as MarkRow).run { "$employee $name $site $shift $day $takenAtMs $state $words" } })
            .put("final marks", byId(marks("finals", app, token) as List<*>, { (it as TeamMark).captureId }) { JSONObject(TeamOffline.text(it as TeamMark)) })
            .put("site events", byId(FenceWatch.events(app).orEmpty(), { it.id }) { described(it) })
        runBlocking { now.put("walk", described(WalkRun(walk { _, _, _ -> Reply.NoConnection("off") }, this, "SITE-A", "Site A", zoneWalk = false))) }
        ReceiverInbox.follow(app, listOf(Grant.NumberReceiver("testing")))
        now.put("messages", byId(ReceiverInbox.all(), { it.requestId }) { "${it.sender} ${it.text} ${it.receivedAt} ${it.heardMs}" })
        // As at every start: a leave request sealed on its way goes into the outbox.
        hr { _, _, _ -> Reply.NoConnection("off") }.adoptUnsent()
        val leave = box.waiting.filter { it.method == MyHr.APPLY && it.doc.startsWith("leave|new|") }
        return JSONObject(now.put("leave on its way", byId(leave, { it.id }) { JSONObject(it.args.getValue("payload")!!) }).toString())
    }

    /** The outbox is one value: when it does not open as a whole, each of its items is tried alone. */
    private fun blamed(): List<String> {
        val whole = Safe(app).get(OutboxStore.NAME) ?: return listOf("outbox: not sealed as today's safe reads it")
        val items = JSONObject(whole).optJSONArray("items") ?: return listOf("outbox: its list of items is not found")
        val bad = (0 until items.length()).map(items::getJSONObject).filter {
            Safe(app).put(OutboxStore.NAME, JSONObject(whole).put("items", JSONArray().put(it)).toString())
            box().unreadable
        }
        Safe(app).put(OutboxStore.NAME, whole)
        return if (bad.isEmpty()) listOf("outbox: the value around the items cannot be read") else bad.map { "outbox / ${it.optString("id")} (${it.optString("method").substringAfterLast('.')}): this item cannot be read, so the whole outbox cannot" }
    }

    /** The team marks' own readers are private to their store. */
    private fun marks(name: String, vararg args: Any): Any? =
        TeamMarks::class.java.declaredMethods.single { it.name == name && it.parameterCount == args.size }.apply { isAccessible = true }.invoke(TeamMarks, *args)

    /** [item] as it is sent: its proof photo in place of its file's name, as `OutboxStore.once` does. */
    private fun whole(item: Pending): Pending {
        val file = item.args[ProofPhotos.FILE] ?: return item
        val photo = (ProofPhotos.read(app, file, item.args[ProofPhotos.SHA]) as? ProofPhotos.Read.Photo)?.photo
        return item.copy(args = item.args - ProofPhotos.FILE - ProofPhotos.SHA + ("photo" to photo))
    }

    private fun plain(args: Map<String, String?>) = JSONObject().apply { for ((name, value) in args) put(name, value ?: JSONObject.NULL) }

    // Named fields, never a class's own text: a field added later says nothing about older work.
    private fun described(p: Pending) = JSONObject().put("method", p.method).put("args", plain(p.args)).put("what", p.what).put("doc", p.doc).put("key", p.key)
        .put("user", p.user).put("made_at", p.madeAt).put("limit_ms", p.limitMs ?: JSONObject.NULL).put("tried", p.tried).put("header", p.header ?: JSONObject.NULL)
        .put("own", p.own).put("offset_s", p.offsetS ?: JSONObject.NULL).put("online", p.online).put("mark", p.mark?.run { "$wallMs $sinceBootMs $boot" } ?: JSONObject.NULL)
        .put("refused", p.refused ?: JSONObject.NULL).put("decision", p.decision ?: JSONObject.NULL)

    private fun described(a: JobAnswer) = "${a.kind} ${a.outcome} ${a.code}"
    private fun described(e: FenceTimes.Event) = "${e.user} ${e.site} ${e.entered} ${e.at} ${e.offsetS} ${e.accuracyM} ${e.madeMs}"
    private fun described(run: WalkRun) = JSONObject().put("session", run.openWalk ?: JSONObject.NULL).put("zone", run.zone ?: JSONObject.NULL).put("reason", run.reason)
        .put("corners", run.corners).put("accuracy_m", run.limits.accuracyM).put("max_points", run.limits.maxPoints)
        .put("points", byId(run.points.withIndex(), { "${it.index + 1}" }) { with(it.value) { "$latitude $longitude $accuracyM $capturedAt $offsetM $bearing $by" } })
        .put("signature", WalkRun::class.java.getDeclaredField("closing").apply { isAccessible = true }.get(run)?.let { (it as Pair<*, *>).run { "$first.$second" } } ?: JSONObject.NULL)

    private fun <T> byId(all: Iterable<T>, id: (T) -> String, value: (T) -> Any) = JSONObject().apply { for (each in all) put(id(each), value(each)) }

    /** Every value of [expected] that [actual] does not hold; a value only in [actual] (a newer field) is no loss. */
    private fun missing(where: String, expected: JSONObject, actual: JSONObject?): List<String> = expected.keys().asSequence().toList().flatMap { name ->
        val path = if (where.isEmpty()) name else "$where / $name"
        val value = expected.get(name)
        val found = actual?.opt(name)
        when {
            found == null -> listOf("$path (${(value as? JSONObject)?.optString("method").orEmpty().substringAfterLast('.')}): not there")
            value is JSONObject -> missing(path, value, found as? JSONObject)
            value.toString() != found.toString() -> listOf("$path: kept $value, now $found")
            else -> emptyList()
        }
    }

    private fun flush(box: OutboxStore, writer: Transport) {
        val notReceived = Transport { method, _, _ ->
            if (method == Requests.STATUS) Reply.Answer(200, fields = mapOf("received" to "false", "state" to "not_received", "keep_days" to "90")) else Reply.Answer(404)
        }
        box.flush(writer, notReceived, Tracer(), now = { T0 + 1_000 }, pause = {})
    }

    private companion object {
        const val ME = "a@example.com"
        const val T0 = 1_800_000_000_000L
        const val OFFSET_S = -3L
        const val ANSWERED = 13
        const val DRAFT_ID = "kept-draft-000000000001"
        val CLOCK = ClockMark(T0, 50_000, 3)
        val OK = Reply.Answer(200, fields = mapOf("ok" to "true"))
        /** The sealed values and files that hold unsent work: the safe, the second safe, the number check's messages; photos, marks, copies. */
        val FILES = listOf(Safe.FILE, SendSafe.FILE, "safe-receiver")
        val DIRS = listOf("proof-photos", "team-marks", "send-items")
    }
}
