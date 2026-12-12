package com.example.erp.core

import java.io.ByteArrayInputStream
import java.io.ByteArrayOutputStream
import java.io.DataInputStream
import java.io.DataOutputStream
import java.io.IOException
import java.nio.ByteBuffer
import java.nio.ByteOrder

/*
 * The faces this phone holds ([FaceSet], P19) as the bytes that are sealed on the phone (cleanup 2.65 c, h): the face
 * numbers as plain little-endian numbers, 2,048 bytes a template, never as a JSON text. A phone of every site holds
 * thousands of templates; as JSON each one was a Base64 text in a tree, then the whole text, then its bytes, several
 * times the numbers themselves in memory. Only the format changes: the app seals, keeps and wipes these bytes exactly
 * as it did the JSON text.
 *
 * Path table (one test per row in HeldFacesTest):
 *
 * | #   | What is read                                                   | What the app does                                     |
 * |-----|----------------------------------------------------------------|-------------------------------------------------------|
 * | H1  | the bytes of a held set                                        | the same set back: version, model, every worker with  |
 * |     |                                                                | name and templates in order, every standing           |
 * | H2  | bytes of another format (another first word), or none          | unreadable (null): the phone downloads them again     |
 * | H3  | bytes cut short, or with anything after the end                | unreadable (null)                                     |
 * | H4  | a template number that is not finite                           | unreadable (null), as a download's (P14)              |
 * | H5  | the same worker twice, or a standing of a worker not held      | unreadable (null)                                     |
 * | H6  | a count that does not fit (below zero, more than the bytes)    | unreadable (null), never a huge allocation            |
 */
object HeldFaces {
    private const val FORMAT = "held-faces.v1"
    private const val FLOATS = FacePhone.TEMPLATE_BYTES / 4

    /** H1: [set] as bytes; [FacePhone.TEMPLATE_BYTES] per template, little-endian as the server sends them. */
    fun encode(set: FaceSet): ByteArray {
        val templates = set.workers.values.sumOf { it.registration.size + it.adaptive.size }
        val out = ByteArrayOutputStream(templates * FacePhone.TEMPLATE_BYTES + set.workers.size * 64 + set.standing.size * 160 + 256)
        val data = DataOutputStream(out)
        val one = ByteBuffer.allocate(FacePhone.TEMPLATE_BYTES).order(ByteOrder.LITTLE_ENDIAN)
        data.word(FORMAT)
        data.writeLong(set.version)
        data.word(set.modelId)
        data.writeInt(set.workers.size)
        for (w in set.workers.values) {
            data.word(w.employee)
            data.text(w.name)
            data.writeInt(w.registration.size)
            data.writeInt(w.adaptive.size)
            for (t in w.registration + w.adaptive) {
                require(t.size == FLOATS) { "a template is $FLOATS numbers" }
                one.clear()
                one.asFloatBuffer().put(t)
                data.write(one.array())
            }
        }
        data.writeInt(set.standing.size)
        for (s in set.standing.values) {
            data.word(s.employee)
            data.writeInt(s.attempts); data.writeInt(s.attemptsNeeded); data.writeBoolean(s.reregistrationOpen)
            data.text(s.nextCountsAt); data.number(s.nextCountsInMinutes); data.text(s.reregistrationEarliestAt); data.text(s.firstAttemptAt)
            data.writeInt(s.picks); data.writeInt(s.picksLimit); data.writeBoolean(s.pickBlocked)
            data.writeInt(s.failedChecksRecent); data.writeInt(s.failedChecksLimit); data.writeBoolean(s.markByHand)
            data.writeInt(s.handMarks); data.writeInt(s.handMarksLimit)
            data.writeBoolean(s.reregistrationByHandMarks); data.writeBoolean(s.reregistrationRequested)
        }
        data.flush()
        return out.toByteArray()
    }

    /** H1 to H6: the held set, or null when the bytes are not exactly one held set. */
    fun decode(bytes: ByteArray): FaceSet? = try {
        val data = DataInputStream(ByteArrayInputStream(bytes))
        fun count(most: Int): Int = data.readInt().also { if (it < 0 || it > most) throw IOException("a count that does not fit") }
        fun word(): String = data.word(bytes.size)
        fun text(): String? = if (data.readBoolean()) word() else null
        fun number(): Int? = if (data.readBoolean()) data.readInt() else null
        if (word() != FORMAT) throw IOException("another format")
        val version = data.readLong().also { if (it < 0) throw IOException("a version below zero") }
        val model = word().ifEmpty { throw IOException("no model") }
        val workers = LinkedHashMap<String, FaceWorker>()
        val raw = ByteArray(FacePhone.TEMPLATE_BYTES)
        fun template(): FloatArray {
            data.readFully(raw)
            val t = FloatArray(FLOATS)
            ByteBuffer.wrap(raw).order(ByteOrder.LITTLE_ENDIAN).asFloatBuffer().get(t)
            if (!t.all { it.isFinite() }) throw IOException("a number that is not finite")
            return t
        }
        repeat(count(bytes.size)) {
            val employee = word().ifEmpty { throw IOException("no employee") }
            val name = text()
            // Each template takes 2,048 bytes: more than the bytes can hold is damaged, never allocated (H6).
            val reg = count(bytes.size / FacePhone.TEMPLATE_BYTES)
            val ad = count(bytes.size / FacePhone.TEMPLATE_BYTES)
            val worker = FaceWorker(employee, name, List(reg) { template() }, List(ad) { template() })
            if (workers.put(employee, worker) != null) throw IOException("the same worker twice")
        }
        val standing = LinkedHashMap<String, Standing>()
        repeat(count(bytes.size)) {
            val s = Standing(
                employee = word(), attempts = data.readInt(), attemptsNeeded = data.readInt(), reregistrationOpen = data.readBoolean(),
                nextCountsAt = text(), nextCountsInMinutes = number(), reregistrationEarliestAt = text(), firstAttemptAt = text(),
                picks = data.readInt(), picksLimit = data.readInt(), pickBlocked = data.readBoolean(),
                failedChecksRecent = data.readInt(), failedChecksLimit = data.readInt(), markByHand = data.readBoolean(),
                handMarks = data.readInt(), handMarksLimit = data.readInt(),
                reregistrationByHandMarks = data.readBoolean(), reregistrationRequested = data.readBoolean(),
            )
            if (s.employee !in workers || standing.put(s.employee, s) != null) throw IOException("a standing that does not fit")
        }
        if (data.read() != -1) throw IOException("more after the end")
        FaceSet(version, model, workers, standing)
    } catch (e: IOException) {
        null // EOFException included: cut short or damaged
    }

    /** A text as its length and UTF-8 bytes: any length, so writing never fails on a long one. */
    private fun DataOutputStream.word(value: String) {
        val b = value.toByteArray(Charsets.UTF_8)
        writeInt(b.size)
        write(b)
    }

    /** H6: a length below zero or beyond [most] is damaged, never allocated. Malformed UTF-8 reads as replacement letters. */
    private fun DataInputStream.word(most: Int): String {
        val n = readInt()
        if (n < 0 || n > most) throw IOException("a length that does not fit")
        return String(ByteArray(n).also { readFully(it) }, Charsets.UTF_8)
    }

    private fun DataOutputStream.text(value: String?) {
        writeBoolean(value != null)
        if (value != null) word(value)
    }

    private fun DataOutputStream.number(value: Int?) {
        writeBoolean(value != null)
        if (value != null) writeInt(value)
    }

}
