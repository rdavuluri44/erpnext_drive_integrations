package com.example.erp.app

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.unit.sp
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.unit.dp
import com.example.erp.core.Cockpit
import com.example.erp.core.CockpitList
import com.example.erp.core.HrRead
import com.example.erp.core.Lead
import com.example.erp.core.NumberCard
import com.example.erp.core.Part
import com.example.erp.core.Recovery
import com.example.erp.core.Reply
import com.example.erp.core.Transport
import com.example.erp.core.Why
import java.math.BigDecimal
import java.util.UUID
import org.json.JSONArray
import org.json.JSONObject

/**
 * Cockpit's figures against the real server (P150; rules and path table in core `Cockpit`): `cockpit_cards` (GET) for
 * which cards exist for the person, then each card's own call (GET) as the person. The figures are kept for reading
 * offline (b34, core OfflineCopies; Cockpit says their time); nothing else is. [openWeb] opens a path of the server in the phone's browser. Blocks: off the
 * main thread.
 */
class ServerCockpit(private val reader: Transport, val openWeb: (String) -> Boolean) {
    private fun call(method: String, args: Map<String, String?>): Pair<Map<String, String?>?, Why?> {
        val reply = reader.call(method, args, UUID.randomUUID().toString())
        return HrRead.why(reply)?.let { null to it } ?: ((reply as Reply.Answer).fields to null)
    }

    fun cards(): Part<CockpitList> {
        val (fields, why) = call(Cockpit.CARDS, emptyMap())
        if (why != null) return Part.Missing(why)
        val read = fields?.let { f -> Cockpit.list(f.mapValues { (_, v) -> ServerAttendance.nested(v) }) }
        return read?.let { Part.Shown(it) } ?: Part.Missing(Why.UNREADABLE)
    }

    /** One figure: the card's call with its arguments exactly as the server gave them, each as JSON. */
    fun figure(card: NumberCard): Part<BigDecimal> {
        // Defence in depth (second review N2): only ERPNext's own get_result is ever called, whatever a card names.
        if (!Cockpit.callable("Document Type", card.call)) return Part.Missing(Why.NOT_ALLOWED)
        val args = card.args.mapValues { (_, value) -> json(value) }
        val (fields, why) = call(Cockpit.GET_RESULT, args)
        if (why != null) return Part.Missing(why)
        return fields?.let(Cockpit::figure)?.let { Part.Shown(it) } ?: Part.Missing(Why.UNREADABLE)
    }

    private fun json(value: Any?): String? = when (value) {
        null -> null
        is String -> value
        is Map<*, *> -> JSONObject(value).toString()
        is List<*> -> JSONArray(value).toString()
        else -> value.toString()
    }
}

/** N4: what a tap that should open the web says when no browser on the phone takes it. */
const val NO_BROWSER = "No browser on this phone could open the web page. Turn on or install a browser, then try again."

/** A button that opens a page of the server in the browser; says [NO_BROWSER] when nothing opened. */
@Composable
internal fun OpenWebButton(open: () -> Boolean, label: String = "Open the web") {
    var failed by remember { mutableStateOf(false) }
    OutlineButton(label, { failed = !open() })
    if (failed) Notice(StatusKind.WARN, NO_BROWSER)
}

/**
 * The person's figures, as a block for Cockpit's page: each card with its figure, read live, and the place it opens:
 * a place of the app this person has ([open], K6: Inbox for the attendance entries), else its list on the web
 * ("Open this on the web for now."). One figure that cannot be read says so on its card and never blanks the others;
 * a list that cannot be read is never "nothing for you".
 */
@Composable
fun CockpitFigures(server: ServerCockpit, onQuiet: (Boolean) -> Unit = {}, open: Set<Lead> = emptySet(), onLead: (Lead) -> Unit = {}, onAsOf: (Long?) -> Unit = {}) {
    var version by remember { mutableIntStateOf(0) }
    var list by remember { mutableStateOf<Part<CockpitList>?>(null) }
    var figures by remember { mutableStateOf<Map<String, Part<BigDecimal>>>(emptyMap()) }
    // b34: the cards or a figure from the copies kept on the phone (no connection): the oldest one's time.
    var asOf by remember { mutableStateOf<Long?>(null) }
    // b80 (cleanup 3.50 a): "Read the figures again" is the person's tap (lane 2); the automatic retry stays lane 3.
    var byTap by remember { mutableStateOf(false) }
    LaunchedEffect(version) {
        // b58: background reads (lane 3, core `Lanes`).
        val lane3 = !byTap
        byTap = false
        val kept = OfflineReads.background(lane3) { OfflineReads.read({ it is Part.Shown }) { server.cards() } }
        val read = kept.value
        list = read
        asOf = kept.asOf
        figures = emptyMap()
        for (card in (read as? Part.Shown)?.value?.cards.orEmpty()) {
            val one = OfflineReads.background(lane3) { OfflineReads.read({ it is Part.Shown }) { server.figure(card) } }
            one.asOf?.let { at -> asOf = minOf(asOf ?: at, at) }
            figures = figures + (card.name to one.value)
        }
    }
    val again: () -> Unit = { list = null; figures = emptyMap(); version++ }
    // Quiet: every figure was read now and there is none, nothing hidden; anything else keeps "nothing is waiting" unsaid.
    val known = list
    val quiet = known is Part.Shown && known.value.cards.isEmpty() && known.value.notShown == 0 && asOf == null
    LaunchedEffect(quiet) { onQuiet(quiet) }
    // b34: Cockpit says the copies' time once, in its one line at the top (ServerCockpitScreen).
    LaunchedEffect(asOf) { onAsOf(asOf) }
    // N4: a tap that no browser took is said, never dropped.
    var noBrowser by remember { mutableStateOf(false) }
    Column(verticalArrangement = Arrangement.spacedBy(12.dp)) {
        SectionHeader("My figures")
        when (val read = list) {
            null -> Status(StatusKind.WAIT, "Reading your figures.")
            is Part.Missing -> MissingRead(read.why, again, tap = { byTap = true; again() })
            is Part.Shown -> {
                val cards = read.value.cards
                if (cards.isEmpty()) Text("No figures are set up for you. Your admin chooses them on the web.", style = MaterialTheme.typography.bodyLarge, color = Look.Muted)
                if (noBrowser) Notice(StatusKind.WARN, NO_BROWSER)
                // The delta of 5 Dec: a figure of zero stays a row, in its place and with its route, but a quiet one.
                for (card in cards) {
                    val lead = Cockpit.inApp(card)?.takeIf { it in open }
                    Figure(card, figures[card.name], lead) { if (lead != null) onLead(lead) else noBrowser = !server.openWeb(Cockpit.webPath(card)) }
                }
                val missing = read.value.notShown
                if (missing > 0) {
                    Text(
                        (if (missing == 1) "1 of your cards cannot" else "$missing of your cards cannot") + " be shown on the phone. Your admin can see why on the web.",
                        style = MaterialTheme.typography.bodyMedium, color = Look.Muted,
                    )
                }
                // b42: a figure lost to the connection is read again by itself once all were read; a refusal keeps the button.
                val lost = figures.size == cards.size && figures.values.any { it is Part.Missing && Recovery.auto(it.why) }
                AutoRecover(lost, again)
                if (figures.values.any { it is Part.Missing } && (!lost || Recover.slow)) OutlineButton("Read the figures again", { byTap = true; again() })

            }
        }
    }
}

/**
 * One figure as a row (the delta of 5 Dec): a 44 dp tile with the card's own icon, chosen from the server's fields
 * only (`Cockpit.withEngineer`: an hourglass; other attendance entries: a ticked sheet; incidents: a person; anything
 * else: the Cockpit tiles), the bold count (20 sp), one line of words and a chevron. A row that opens a place of the app says
 * "Opens Inbox." to the screen reader only: the chevron shows it on the screen; a row that opens the web keeps the
 * words, since that is worth knowing before the tap. 64 dp or more, the whole row one tap.
 */
@Composable
private fun Figure(card: NumberCard, figure: Part<BigDecimal>?, lead: Lead?, onOpen: () -> Unit) {
    val (count, pill) = when (figure) {
        null -> "Reading…" to null
        is Part.Shown -> Cockpit.shown(card, figure.value) to null
        is Part.Missing -> "Not read" to ((if (figure.why == Why.NO_CONNECTION) StatusKind.NONE else StatusKind.BAD) to "Not read")
    }
    val why = (figure as? Part.Missing)?.why?.sentence?.let { " $it" }.orEmpty()
    // N2: a list on the web that cannot carry the card's filters shows more than the figure counts, and says so.
    val where = when {
        lead == Lead.INBOX -> "Opens Inbox."
        lead == Lead.PRESENCE -> "Opens Away-day incidents."
        lead == Lead.NUMBER -> "Opens Verify my number."
        lead == Lead.EXCEPTIONS -> "Opens Attendance exceptions."
        lead == Lead.ZONES -> "Opens Site zones."
        Cockpit.opensFullList(card) -> "$WEB_FOR_NOW Opens the full list."
        else -> WEB_FOR_NOW
    }
    val words = "${card.label}.$why" + if (lead == null) " $where" else ""
    // A zero: one quiet row of 48 dp in the muted ink, "<the admin's label>: 0" (money as money), the same tap as any
    // row and its chevron; one that opens the web says so in words, as a full row does.
    if (figure is Part.Shown && figure.value.signum() == 0) {
        val zero = "${card.label}: $count"
        Surface(onOpen, Modifier.fillMaxWidth().heightIn(min = Look.Tap).semantics { contentDescription = "$zero. $where" }, shape = RoundedCornerShape(Look.Control), color = Look.Ground, contentColor = Look.Muted) {
            Row(Modifier.padding(horizontal = Look.Gap, vertical = 8.dp), verticalAlignment = Alignment.CenterVertically) {
                Text(if (lead == null) "$zero. $where" else zero, Modifier.weight(1f), style = MaterialTheme.typography.bodyMedium)
                Icon(painterResource(R.drawable.ic_chevron), null, Modifier.size(24.dp))
            }
        }
        return
    }
    val icon = when {
        lead == Lead.INBOX && Cockpit.withEngineer(card) -> R.drawable.ic_hourglass
        lead == Lead.INBOX -> R.drawable.ic_fact_check
        lead == Lead.PRESENCE -> R.drawable.ic_person
        else -> R.drawable.ic_cockpit
    }
    val bold = MaterialTheme.typography.labelLarge.let { it.copy(fontSize = (it.fontSize.value + 2).sp, lineHeight = (it.lineHeight.value + 2).sp) }
    Surface(
        onOpen, Modifier.fillMaxWidth().heightIn(min = 64.dp).semantics { contentDescription = if (lead != null) "$count. $words $where" else "$count. $words" },
        shape = RoundedCornerShape(Look.Corner), border = BorderStroke(Look.LineWidth, Look.Line), color = Look.Surface, contentColor = Look.Ink, shadowElevation = Look.Shadow,
    ) {
        Row(Modifier.padding(horizontal = Look.Gap, vertical = 10.dp), horizontalArrangement = Arrangement.spacedBy(12.dp), verticalAlignment = Alignment.CenterVertically) {
            IconTile(icon)
            Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(2.dp)) {
                Text(count, style = bold)
                Text(words, style = MaterialTheme.typography.bodyMedium, color = Look.Muted)
                if (pill != null) Pill(pill.first, pill.second)
            }
            Icon(painterResource(R.drawable.ic_chevron), contentDescription = null, Modifier.size(24.dp), tint = Look.Muted)
        }
    }
}
