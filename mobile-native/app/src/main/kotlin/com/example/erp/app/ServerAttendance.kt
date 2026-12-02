package com.example.erp.app

import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.padding
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import com.example.erp.core.AppSettings
import com.example.erp.core.Attendance
import com.example.erp.core.EntryPage
import com.example.erp.core.OwnFacts
import com.example.erp.core.RefusalCodes
import com.example.erp.core.Reply
import com.example.erp.core.SaveResult
import com.example.erp.core.Saver
import com.example.erp.core.TeamFacts
import com.example.erp.core.Tracer
import com.example.erp.core.Transport
import java.time.LocalDateTime
import java.util.UUID
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import org.json.JSONArray
import org.json.JSONException
import org.json.JSONObject

/**
 * Own and team attendance against the real server (`custom_hr.api`), through the signed-in connection: [reader] for
 * the reading calls (GET), [writer] for the saving calls. The answers go through the same readers of `core`
 * `Attendance` as the stand-in's, and the saves through the one [Saver] with its trace. Every function here blocks:
 * call it off the main thread.
 */
class ServerAttendance(private val reader: Transport, writer: Transport, tracer: Tracer, private val now: () -> LocalDateTime = LocalDateTime::now) {
    private val codes = RefusalCodes(writer)
    private val saver = Saver(tracer, codes)

    /**
     * One reading call: the answer's fields, each list or object in them read as plain values (a list answer is
     * under "value"); null when there is no readable answer (no connection, refused, signed out). Never a guess.
     */
    fun read(method: String, args: Map<String, String?> = emptyMap()): Map<String, Any?>? {
        val reply = reader.call(method, args, UUID.randomUUID().toString())
        if (reply !is Reply.Answer || reply.status !in 200..299) return null
        return reply.fields.mapValues { (name, value) -> if (name in LISTS) nested(value) else value }
    }

    fun own(): OwnFacts {
        val boot = read(BOOTSTRAP)
        val days = if (boot == null) null else read(MY_ATTENDANCE)?.get("value")
        // Without a start answer nothing is known, and the screen says there is no connection.
        return OwnFacts(boot?.get("employee") as? String, boot?.let(Attendance::checkInSites), Attendance.ownDays(days), boot?.let { Attendance.clockOffset(it, now()) } ?: 0, online = boot != null)
    }

    fun team(): TeamFacts {
        val boot = read(BOOTSTRAP)
        val sites = boot?.let(Attendance::teamSites)
        // Each site's team for the shift the server names now; a site without a shift now has no sheet to mark.
        val teams = sites.orEmpty().associate { site ->
            site.name to site.shiftNow?.let { shift -> read(TEAM, mapOf("site" to site.name, "shift" to shift))?.let(Attendance::teamSheet) }
        }
        val records = if (boot == null) null else read(MY_RECORDS)?.get("value")
        return TeamFacts(boot?.get("employee") as? String, sites, teams, Attendance.records(records), boot?.let { Attendance.clockOffset(it, now()) } ?: 0, online = boot != null)
    }

    fun entry(name: String): EntryPage? = read(ENTRY, mapOf("name" to name))?.let(Attendance::entryPage)

    /** One save, and the refusal's `code` when the server gave one. */
    fun save(id: String, action: String, method: String, args: Map<String, String?>): Pair<SaveResult, String?> =
        saver.save(id, action, method, args) to codes.take(id)

    companion object {
        private const val API = "erpnext_drive_integrations.custom_hr.api."
        const val BOOTSTRAP = API + "bootstrap"
        const val MY_ATTENDANCE = API + "my_attendance"
        const val TEAM = API + "team"
        const val MY_RECORDS = API + "my_records"
        const val ENTRY = API + "entry"

        /**
         * The fields that are lists in these answers; every other field stays text, so a remark that happens to
         * start with "[" is never read as a list (review, 30 Nov).
         */
        private val LISTS = setOf("check_in_sites", "sites", "workers", "value")

        /** A field as the connection read it: a JSON list or object as plain values, anything else as it is. */
        internal fun nested(value: String?): Any? {
            val text = value?.trim() ?: return null
            return try {
                when {
                    text.startsWith("[") -> settingsMap(JSONObject().put("x", JSONArray(text)))["x"]
                    text.startsWith("{") -> settingsMap(JSONObject(text))
                    else -> value
                }
            } catch (e: JSONException) {
                value
            }
        }
    }
}

/** The unsent attendance of the person signed in, with its request IDs; wiped at sign-out. In memory only. */
internal val ServerOwnDraft = AttendanceDraft()
internal val ServerTeamDraft = AttendanceDraft()

/** Sign-out, and a different person signing in: every unsent attendance request and its ID go. */
internal fun forgetAttendanceDrafts() {
    ServerOwnDraft.clear()
    ServerTeamDraft.clear()
    forgetStandInAttendanceDrafts()
}

/** The screens' actions against the server: saves run off the main thread and answer on it. */
@Composable
private fun serverActions(server: ServerAttendance, sign: (String, (Boolean, String?) -> Unit) -> Unit, senses: PhoneSenses, refresh: () -> Unit): AttendanceActions {
    val scope = rememberCoroutineScope()
    return AttendanceActions(
        sign = sign,
        save = { id, action, method, args, done ->
            // Leaving the screen while a save is on its way loses only the answer: the draft keeps the request ID,
            // so the next try is the same request and the server answers it once.
            scope.launch {
                val (result, code) = withContext(Dispatchers.IO) { server.save(id, action, method, args) }
                done(result, code)
            }
        },
        place = senses.place,
        photo = senses.photo,
        refresh = refresh,
        phoneSettings = senses.settings,
    )
}

/** What a screen shows while the server is first asked. */
@Composable
private fun Reading(what: String) = Column(Modifier.fillMaxSize().padding(Look.Gap)) { Status(StatusKind.WAIT, "Reading $what from the server.") }

/** My attendance, from the server. */
@Composable
fun ServerAttendanceScreen(server: ServerAttendance, sign: (String, (Boolean, String?) -> Unit) -> Unit, onLeave: () -> Unit, settings: AppSettings) {
    var version by remember { mutableIntStateOf(0) }
    var facts by remember { mutableStateOf<OwnFacts?>(null) }
    LaunchedEffect(version) { facts = withContext(Dispatchers.IO) { server.own() } }
    val actions = serverActions(server, sign, rememberPhoneSenses(), refresh = { version++ })
    when (val shown = facts) {
        null -> Reading("your attendance")
        else -> AttendanceScreen(shown, actions, onLeave, ServerOwnDraft, settings)
    }
}

/** My team's attendance, from the server. */
@Composable
fun ServerTeamScreen(server: ServerAttendance, sign: (String, (Boolean, String?) -> Unit) -> Unit, onLeave: () -> Unit) {
    var version by remember { mutableIntStateOf(0) }
    var facts by remember { mutableStateOf<TeamFacts?>(null) }
    LaunchedEffect(version) { facts = withContext(Dispatchers.IO) { server.team() } }
    val actions = serverActions(server, sign, rememberPhoneSenses(), refresh = { version++ })
    val scope = rememberCoroutineScope()
    val pages = EntryPages(
        entry = { name, done -> scope.launch { done(withContext(Dispatchers.IO) { server.entry(name) }) } },
        // ponytail: the photo is a GET download of an image, which the connection does not read yet; the page says
        // it cannot be shown. Read `entry_photo`'s bytes when supervisors need it on the phone (README, "Not yet").
        photo = { _, done -> done(null) },
    )
    when (val shown = facts) {
        null -> Reading("your team")
        else -> TeamScreen(shown, actions, pages, onLeave, ServerTeamDraft)
    }
}
