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
import com.example.erp.core.DocList
import com.example.erp.core.DocLists
import com.example.erp.core.ListPage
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
 * which cards exist for the person, then each card's own call (GET) as the person. The counts are kept for reading
 * offline (b34, core OfflineCopies; Cockpit says their time), never a figure that can be an amount (OC13); nothing else is: a card's list (R20, core DocLists) is
 * read live and never kept. Blocks: off the main thread.
 */
class ServerCockpit(private val reader: Transport) {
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

    /** R20 (core DocLists L1 to L3): one page of a card's list from [start], read live as the person. */
    fun list(list: DocList, start: Int): Part<ListPage> = readList(reader, list, start)
}

/** DocLists L2: one page of [list] from [start] through `get_list` as the person; never kept on the phone. */
internal fun readList(reader: Transport, list: DocList, start: Int): Part<ListPage> {
    val reply = reader.call(DocLists.LIST, DocLists.args(list, start) { json(it) ?: "null" }, UUID.randomUUID().toString())
    HrRead.why(reply)?.let { return Part.Missing(it) }
    return DocLists.page(list, ServerAttendance.nested((reply as Reply.Answer).fields["value"]))?.let { Part.Shown(it) } ?: Part.Missing(Why.UNREADABLE)
}

private fun json(value: Any?): String? = when (value) {
    null -> null
    is String -> value
    is Map<*, *> -> JSONObject(value).toString()
    is List<*> -> JSONArray(value).toString()
    else -> value.toString()
}

/** N4: what a tap that should open a browser page (a mail's link) says when no browser on the phone takes it. */
const val NO_BROWSER = "No browser on this phone could open the web page. Turn on or install a browser, then try again."

/**
 * The person's figures, as a block for Cockpit's page: each card with its figure, read live, and the place it opens:
 * a place of the app this person has ([open], K6: Inbox for the attendance entries), else its own list in the app
 * ([onList], R20). One figure that cannot be read says so on its card and never blanks the others; a list that cannot
 * be read is never "nothing for you". [admin]: the skipped cards are listed with why (R22).
 */
@Composable
fun CockpitFigures(
    server: ServerCockpit, onQuiet: (Boolean) -> Unit = {}, open: Set<Lead> = emptySet(), onLead: (Lead) -> Unit = {}, onAsOf: (Long?) -> Unit = {},
    onList: (NumberCard) -> Unit = {}, admin: Boolean = false,
) {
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
    Column(verticalArrangement = Arrangement.spacedBy(12.dp)) {
        SectionHeader("My figures")
        when (val read = list) {
            null -> Status(StatusKind.WAIT, "Reading your figures.")
            is Part.Missing -> MissingRead(read.why, again, tap = { byTap = true; again() })
            is Part.Shown -> {
                val cards = read.value.cards
                // R21: plain words, no web pointer (the admin's choice per role is a server setting; see the plan's A4).
                if (cards.isEmpty()) Text("No figures are set up for you. Ask your admin.", style = MaterialTheme.typography.bodyLarge, color = Look.Muted)
                // The delta of 5 Dec: a figure of zero stays a row, in its place and with its route, but a quiet one.
                for (card in cards) {
                    val lead = Cockpit.inApp(card)?.takeIf { it in open }
                    Figure(card, figures[card.name], lead) { if (lead != null) onLead(lead) else if (Cockpit.listable(card)) onList(card) }
                }
                val missing = read.value.notShown
                if (missing > 0) {
                    Text(
                        (if (missing == 1) "1 of your cards cannot" else "$missing of your cards cannot") + " be shown on the phone." + if (admin) " Why:" else " Your admin can see why.",
                        style = MaterialTheme.typography.bodyMedium, color = Look.Muted,
                    )
                    // R22: for the admin, each skipped card with the server's reason in words.
                    if (admin) for (skipped in read.value.skipped) Text(Cockpit.skippedLine(skipped), style = MaterialTheme.typography.bodyMedium, color = Look.Ink)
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
 * "Opens Inbox." (or "Opens its list.") to the screen reader only: the chevron shows it on the screen; a row with no list
 * keeps the words and is no button. 64 dp or more, the whole row one tap.
 */
@Composable
internal fun Figure(card: NumberCard, figure: Part<BigDecimal>?, lead: Lead?, onOpen: () -> Unit) {
    // The admin chooses the card, so any figure but a count may be pay. Not by `money`: a sum without a currency has none.
    if (card.function != Cockpit.COUNT && figure is Part.Shown) NoErrorPicture()
    val (count, pill) = when (figure) {
        null -> "Reading…" to null
        is Part.Shown -> Cockpit.shown(card, figure.value) to null
        is Part.Missing -> "Not read" to ((if (figure.why == Why.NO_CONNECTION) StatusKind.NONE else StatusKind.BAD) to "Not read")
    }
    val why = (figure as? Part.Missing)?.why?.sentence?.let { " $it" }.orEmpty()
    // R20: a card without a screen of its own opens its list in the app; one without a list says so in words.
    val listable = Cockpit.listable(card)
    val where = when {
        lead == Lead.INBOX -> "Opens Inbox."
        lead == Lead.PRESENCE -> "Opens Away-day incidents."
        lead == Lead.NUMBER -> "Opens Verify my number."
        lead == Lead.EXCEPTIONS -> "Opens Attendance problems."
        lead == Lead.ZONES -> "Opens Site zones."
        lead == Lead.FACE_CHECKS -> "Opens Faces to check."
        listable -> "Opens its list."
        else -> Cockpit.NO_LIST
    }
    // Checklist 2.4: a card with nowhere to go is no button and has no chevron; its words say why.
    val goes = lead != null || listable
    val words = "${card.label}.$why" + if (!goes) " $where" else ""
    // A zero: one quiet row of 48 dp in the muted ink, "<the admin's label>: 0" (money as money), the same tap as any
    // row and its chevron; one with no list says so in words, as a full row does.
    if (figure is Part.Shown && figure.value.signum() == 0) {
        val zero = "${card.label}: $count"
        Surface(onOpen, Modifier.fillMaxWidth().heightIn(min = Look.Tap).semantics { contentDescription = "$zero. $where" }, enabled = goes, shape = RoundedCornerShape(Look.Control), color = Look.Ground, contentColor = Look.Muted) {
            Row(Modifier.padding(horizontal = Look.Gap, vertical = 8.dp), verticalAlignment = Alignment.CenterVertically) {
                Text(if (!goes) "$zero. $where" else zero, Modifier.weight(1f), style = MaterialTheme.typography.bodyMedium)
                if (goes) Icon(painterResource(R.drawable.ic_chevron), null, Modifier.size(24.dp))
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
        onOpen, Modifier.fillMaxWidth().heightIn(min = 64.dp).semantics { contentDescription = if (goes) "$count. $words $where" else "$count. $words" }, enabled = goes,
        shape = RoundedCornerShape(Look.Corner), border = BorderStroke(Look.LineWidth, Look.Line), color = Look.Surface, contentColor = Look.Ink, shadowElevation = Look.Shadow,
    ) {
        Row(Modifier.padding(horizontal = Look.Gap, vertical = 10.dp), horizontalArrangement = Arrangement.spacedBy(12.dp), verticalAlignment = Alignment.CenterVertically) {
            IconTile(icon)
            Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(2.dp)) {
                Text(count, style = bold)
                Text(words, style = MaterialTheme.typography.bodyMedium, color = Look.Muted)
                if (pill != null) Pill(pill.first, pill.second, Modifier.reportError(pill.first, why.trim())) // P388: the reason only, so one fault of all cards is one report
            }
            if (goes) Icon(painterResource(R.drawable.ic_chevron), contentDescription = null, Modifier.size(24.dp), tint = Look.Muted)
        }
    }
}
