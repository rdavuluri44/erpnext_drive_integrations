package com.example.erp.core

/*
 * The total time limit of one call (b59, report "Phone side" P0): from the name lookup through writing the request
 * to the last byte of the answer. The per-read limit alone never ends a server that trickles bytes. When the limit
 * passes, the app's connection ends the call and it answers as "no answer" (`Reply.NoConnection`, `sent` when the
 * request had begun to go out), so every retry, `request_status` and outbox rule applies unchanged. The limit only
 * ends a call: certificates, redirects and `Reply.Unsafe` are as before.
 *
 * Path table (one test per row in CallLimitsTest, named by its number):
 *
 * | #  | Way in                                                         | Expected                                       |
 * |----|----------------------------------------------------------------|------------------------------------------------|
 * | L1 | a read (GET), a revoke or a step of the app's own sign-in (no  | [READ_MS] in all                               |
 * |    | method name)                                                   |                                                |
 * | L2 | a save (a POST of the app's own calls), with a photo or not    | [SAVE_MS] in all                               |
 * | L3 | the face download's pages (up to 32 MB), read or save          | none in all: each read keeps its own 30 s, as  |
 * |    |                                                                | the face files do (Range resume)               |
 * | L4 | the token endpoint (a code for tokens, a renewal)              | [SAVE_MS] in all: a renewal whose answer is    |
 * |    |                                                                | lost may cost the sign-in (review SF1)         |
 * | L5 | a mail request ([MAIL], b61): the session, a refresh, a mail   | [MAIL_MS] in all (a mail's text with "Show     |
 * |    | opened                                                         | all" may be up to 2 MiB)                       |
 * | L6 | a file streamed to the phone (a face or Drive file, an entry's | [fileMs] of its expected size in all: a server |
 * |    | picture, a mail attachment; b83)                               | dribbling bytes never holds the big lane; a    |
 * |    |                                                                | Drive file or mail attachment (no resume) at   |
 * |    |                                                                | the slower floor                               |
 */
object CallLimits {
    /**
     * Small answers. India's slow tail (about 2.3 s a round trip at the 99th percentile) fits several times over, and a
     * hung read frees the screen, the outbox and the token renewal soon.
     */
    const val READ_MS = 20_000L

    /** A save may carry a selfie of about 0.5 MB (base64 inside JSON) on a slow mobile link. */
    const val SAVE_MS = 60_000L

    /** Mail (b61): one JMAP request, up to 2 MiB of answer, as the screens' 40 s. */
    const val MAIL_MS = 40_000L

    /** A file (L6): this much in all for the connection, plus the time its bytes take at [FILE_BYTES_PER_S]. */
    const val FILE_BASE_MS = 30_000L

    /** The slowest link a file is waited for: about 2G at its worst (32 KiB a second). A face file resumes after it. */
    const val FILE_BYTES_PER_S = 32L * 1024

    /** A Drive file or a mail attachment starts again after a lost try: a slow site link still finishes (8 KiB a second). */
    const val SLOW_FILE_BYTES_PER_S = 8L * 1024

    /** Never longer than this for one file, whatever its size (a 32 MB face page takes about 17 minutes at the floor). */
    const val FILE_CAP_MS = 30 * 60_000L

    /** L6: the total limit of a file of [method] ([MAIL] for a mail attachment) and [bytes] (its expected size; the largest allowed when unknown). */
    fun fileMs(method: String, bytes: Long): Long {
        val floor = if (method == DriveFiles.FETCH || method == MAIL) SLOW_FILE_BYTES_PER_S else FILE_BYTES_PER_S
        return minOf(FILE_CAP_MS, FILE_BASE_MS + bytes.coerceAtLeast(0) / floor * 1000)
    }

    /**
     * b121: the name a key enrolment's step to the sign-in service is limited by (never a server method name): [SAVE_MS].
     * The invitation is used once at the service's first answer; an answer lost at [READ_MS] (Samsung, 16 Dec, twice)
     * spent it with its session cookie, and the retry was told "Invalid invite". To be tuned on the test sign-in service.
     */
    const val ENROL = "enrol-step"

    /** The name a mail request is limited by; never a server method name. */
    const val MAIL = "jmap"

    /** [save]: a POST of the app's own calls (not a sign-in form). Null: no total limit. */
    fun totalMs(method: String, save: Boolean): Long? = when {
        method == FacePhone.DOWNLOAD -> null
        method == MAIL -> MAIL_MS
        save || method == SignIn.TOKEN || method == ENROL -> SAVE_MS
        else -> READ_MS
    }
}
