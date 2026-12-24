package com.example.erp.core

/**
 * P349: the signed-in person's own registered face on their own phone, for an instant hint during their own check-in
 * only ("Looks like you", or nothing). The server's match stays the final and only decision (K6, D3): the hint never
 * refuses, blocks or delays a check-in, and never changes what is sent. MD 19 Dec 2026; the owner agreed in person.
 *
 * Path table (one test per row in `OwnFaceTest`):
 *
 * | Row  | Way in                                                        | Result                                              |
 * |:-----|:--------------------------------------------------------------|:----------------------------------------------------|
 * | OF1  | bootstrap without `own_face` (an older server)                | no offer: nothing asked, fetched or kept; no hint   |
 * | OF2  | `own_face` an object, with or without `consent_text`          | offered; the server's sentence, else [CONSENT]      |
 * | OF3  | `own_face` damaged (not an object, text not text)             | no offer                                            |
 * | OF4  | the answer names the signed-in user and its fields are whole  | [Answer.Got]: kept                                  |
 * | OF5  | the answer names another user, or no user                     | [Answer.Unreadable]: nothing kept (another person's |
 * |      |                                                               | data is never accepted)                             |
 * | OF6  | a template damaged, none, more than [MOST_TEMPLATES], a match | [Answer.Unreadable]                                 |
 * |      | line or days out of range                                     |                                                     |
 * | OF7  | `registered: false`                                           | [Answer.None]: the copy goes                        |
 * | OF8  | `unchanged: true` with the version held                       | [Answer.Unchanged]: kept, its time renewed          |
 * | OF9  | a version other than the one held (HR registered a new face)  | [Answer.Got]: the old copy is replaced              |
 * | OF10 | a match at or over the line, for the same employee            | [hint] true: "Looks like you"                       |
 * | OF11 | under the line, another employee, no reading, nothing held    | [hint] false: nothing shown; the check-in goes on   |
 * |      |                                                               | exactly as without the copy (never a refusal)       |
 * | OF12 | the proven time past `wipe_after_days`                        | [Keep.DELETE]                                       |
 * | OF13 | the time not trusted (a restart without network time)         | [Keep.LOCK]: not used, not deleted                  |
 * | OF14 | the time trusted and within the days                          | [Keep.USE]                                          |
 * | OF15 | the kept bytes read back, or damaged                          | [decode] the same, or null (then deleted)           |
 * | OF16 | the answer's or the copy's `model_id` is not [MODEL_ID]       | [Answer.OtherModel], [hint] false: never compared;  |
 * |      | (owner's agent, 22 Dec 2026)                                  | the copy and the yes go, nothing is said            |
 */
object OwnFace {
    /** The server's call (GET, as the signed-in person; answered only to this app's phone sign-in). */
    const val CALL = "erpnext_drive_integrations.custom_hr.face_api.own_face"

    // Every text of the hint, in one place (agreed by the owner, 23 December 2026; change them here).
    const val CONSENT_TITLE = "A quick face hint at check-in?"
    const val CONSENT_YES = "Yes, keep my face on this phone"
    const val CONSENT_NO = "No, thanks"
    /** The row that takes the yes back while a copy is kept. */
    const val REMOVE = "Remove my face from this phone"
    /** Beside that row while the removal is not finished: the phone's storage is full, or anything else. */
    const val NOT_REMOVED_FULL = "Not removed yet. This phone is full. Free some space; the app then removes it by itself."
    const val NOT_REMOVED = "Not removed yet. The app tries again when it is next opened."
    /** Said instead of "not registered on this phone" while the person's own copy is kept. */
    const val SENT_FOR_CHECK = "The photo is sent and the company system checks it."

    /** Our sentence when the server sends none (the server's `own_face.CONSENT_TEXT` is the same). */
    const val CONSENT = "Keep a protected copy of your own registered face on this phone? It only shows \"Looks like you\" " +
        "when you check in. The office's check stays final, and nothing else changes. The copy is deleted when you sign " +
        "out, when your face is registered again, or when the phone has been offline too long. You can say no: check-in " +
        "works the same."

    /** Shown after the selfie on a match only, beside a check mark. */
    const val LOOKS_LIKE_YOU = "Looks like you"
    /** The most days the copy may be kept without a good answer (the server's `days_without_contact_wipe` range). */
    const val MOST_DAYS = 30
    const val MOST_TEMPLATES = 20

    /**
     * The model this app reads a face with, as the server names it (`model_id` in deployment/face-models.json; the app
     * pins the same recogniser file by its SHA-256, `AURA_SHA256`; a repository test keeps the two equal). Numbers from
     * two models must never be compared (OF16). A new model in the app: change this and the pin together.
     */
    const val MODEL_ID = "auraface-v1-af6d057+yunet-2023mar-48b10fa+arcface-5pt"

    /** What bootstrap's `own_face` offers: the consent sentence to show and its version (sent back with the fetch). */
    data class Offer(val consentText: String, val consentVersion: String?)

    /** OF1-OF3. */
    fun offer(value: Any?): Offer? {
        val m = value as? Map<*, *> ?: return null
        val text = m["consent_text"]
        val version = m["consent_version"]
        if (text != null && text !is String) return null
        if (version != null && version !is String && version !is Number) return null
        return Offer((text as? String)?.trim()?.takeIf { it.isNotEmpty() && it.length <= 2000 } ?: CONSENT, version?.toString())
    }

    /** The fetch's arguments: the version held (the server answers `unchanged`), and the consent version agreed. */
    fun args(heldVersion: String?, consentVersion: String?): Map<String, String?> =
        mapOf("version" to heldVersion, "consent_version" to consentVersion).filterValues { it != null }

    class Data(
        val user: String,
        val employee: String,
        val version: String,
        val modelId: String,
        val templates: List<FloatArray>,
        val matchLine: Double,
        val wipeAfterDays: Int,
    )

    sealed interface Answer {
        data object None : Answer
        data class Unchanged(val wipeAfterDays: Int, val serverNowUtc: String?) : Answer
        class Got(val data: Data, val serverNowUtc: String?) : Answer
        /** OF16: the server's faces are made with another model; nothing of this answer is kept. */
        data object OtherModel : Answer
        data object Unreadable : Answer
    }

    /**
     * OF4-OF9, OF16: the answer's top-level fields as the connection hands them on (text; [json] reads the templates' list).
     * [user]: the signed-in person; [heldVersion]: the version kept now.
     */
    fun read(fields: Map<String, String?>, user: String, heldVersion: String?, json: (String) -> Any?): Answer {
        if (fields["user"] != user) return Answer.Unreadable
        when (fields["registered"]) {
            "false" -> return Answer.None
            "true" -> Unit
            else -> return Answer.Unreadable
        }
        // Before the rest: another model's templates may not even have this app's shape.
        if (fields["model_id"]?.let { it.isNotEmpty() && it != MODEL_ID } == true) return Answer.OtherModel
        val days = fields["wipe_after_days"]?.toIntOrNull()?.takeIf { it in 1..MOST_DAYS } ?: return Answer.Unreadable
        val utc = fields["server_now_utc"]
        val version = fields["version"]?.takeIf { it.isNotEmpty() && it.length <= 140 } ?: return Answer.Unreadable
        if (fields["unchanged"] == "true") return if (version == heldVersion) Answer.Unchanged(days, utc) else Answer.Unreadable
        val employee = fields["employee"]?.takeIf { it.isNotEmpty() && it.length <= FacePhone.NAME_MOST } ?: return Answer.Unreadable
        val model = fields["model_id"]?.takeIf { it.isNotEmpty() } ?: return Answer.Unreadable
        val line = fields["match_line"]?.toDoubleOrNull()?.takeIf { it.isFinite() && it > 0.0 && it <= 1.0 } ?: return Answer.Unreadable
        val list = fields["templates"]?.let(json) as? List<*> ?: return Answer.Unreadable
        if (list.isEmpty() || list.size > MOST_TEMPLATES) return Answer.Unreadable
        val templates = list.map { FacePhone.template(it)?.takeIf(TeamOffline::usable) ?: return Answer.Unreadable }
        return Answer.Got(Data(user, employee, version, model, templates, line, days), utc)
    }

    /** OF10, OF11, OF16: true only for a match of [employee]'s own copy of this app's model; anything else is "show nothing", never a refusal. */
    fun hint(face: FloatArray?, data: Data?, employee: String): Boolean {
        if (face == null || data == null || data.employee != employee || data.modelId != MODEL_ID || !TeamOffline.usable(face)) return false
        val a = TeamOffline.unit(face)
        return data.templates.maxOf { TeamOffline.cosine(a, TeamOffline.unit(it)) } >= data.matchLine
    }

    enum class Keep { USE, LOCK, DELETE }

    /**
     * OF12-OF14 (CLAUDE.md rule 7): past the days by a proven time the copy is deleted; a time that cannot be trusted
     * locks it (not used, not deleted). [since] is [FacePhone.sinceAnswer]'s, against the last good answer.
     */
    fun keep(since: FacePhone.Since, days: Int): Keep = when {
        FacePhone.contactTooOld(since.ms, days) -> Keep.DELETE
        since.locked -> Keep.LOCK
        else -> Keep.USE
    }

    // ---------- OF15: the kept bytes (sealed by the app) ----------

    fun encode(d: Data): ByteArray {
        val out = java.io.ByteArrayOutputStream()
        java.io.DataOutputStream(out).use { o ->
            o.writeInt(1)
            for (s in listOf(d.user, d.employee, d.version, d.modelId)) o.writeUTF(s)
            o.writeDouble(d.matchLine)
            o.writeInt(d.wipeAfterDays)
            o.writeInt(d.templates.size)
            for (t in d.templates) { o.writeInt(t.size); t.forEach(o::writeFloat) }
        }
        return out.toByteArray()
    }

    fun decode(bytes: ByteArray): Data? = try {
        java.io.DataInputStream(bytes.inputStream()).use { i ->
            if (i.readInt() != 1) return null
            val user = i.readUTF(); val employee = i.readUTF(); val version = i.readUTF(); val model = i.readUTF()
            val line = i.readDouble(); val days = i.readInt()
            val n = i.readInt().takeIf { it in 1..MOST_TEMPLATES } ?: return null
            val templates = List(n) { FloatArray(i.readInt().takeIf { it == 512 } ?: return null) { i.readFloat() } }
            if (i.read() != -1) return null
            Data(user, employee, version, model, templates, line, days)
        }
    } catch (e: java.io.IOException) {
        null
    }
}
