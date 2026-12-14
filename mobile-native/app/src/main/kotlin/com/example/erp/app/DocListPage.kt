package com.example.erp.app

import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import com.example.erp.core.DocList
import com.example.erp.core.DocLists
import com.example.erp.core.Inbox
import com.example.erp.core.ListPage
import com.example.erp.core.ListRow
import com.example.erp.core.NumberCard
import com.example.erp.core.Part
import com.example.erp.core.Transport
import com.example.erp.core.Why

/*
 * Lists of documents in the app (R20, R29; rules in core DocLists): a Cockpit card's list and HR's people, each read live
 * as the person, a page at a time with "Show more", and nothing kept on the phone. Every page is kept off screenshots.
 */

/** One paged list as read so far: the rows, where the next page starts (null: none), and why the last read failed. */
internal class Paged(val read: (Int) -> Part<ListPage>) {
    var rows by mutableStateOf(emptyList<ListRow>())
    var next by mutableStateOf<Int?>(0)
    var asked by mutableIntStateOf(0)
    var reading by mutableStateOf(true)
    var trouble by mutableStateOf<Why?>(null)
}

/** [read]'s pages for [key]; held where it is called, so a document opened from a row comes back to the same rows. */
@Composable
internal fun rememberPaged(key: Any?, read: (Int) -> Part<ListPage>): Paged {
    val paged = remember(key) { Paged(read) }
    LaunchedEffect(paged, paged.asked) {
        val start = paged.next ?: return@LaunchedEffect
        paged.reading = true
        paged.trouble = null
        when (val got = OfflineReads.within({ Part.Missing(Why.NO_CONNECTION) }) { paged.read(start) }) {
            is Part.Shown -> {
                paged.rows = paged.rows + got.value.rows
                paged.next = if (got.value.more) start + DocLists.PAGE else null
            }
            is Part.Missing -> paged.trouble = got.why
        }
        paged.reading = false
    }
    return paged
}

/** The rows read so far, then reading, why not, nothing found ([empty]) or "Show more". [onOpen] null: rows are not buttons. */
@Composable
internal fun PagedRows(paged: Paged, icon: Int, empty: String, onOpen: ((ListRow) -> Unit)? = null) {
    for (row in paged.rows) RowCard(icon, row.title, row.line, chevron = onOpen != null, onClick = onOpen?.let { open -> { open(row) } })
    val why = paged.trouble
    when {
        paged.reading -> Status(StatusKind.WAIT, "Reading.")
        why != null -> MissingRead(why, again = { paged.asked++ })
        paged.rows.isEmpty() -> Notice(StatusKind.INFO, empty)
        paged.next != null -> OutlineButton("Show more", { paged.asked++ })
    }
}

/**
 * R20: the list behind a Cockpit card, in the app: the card's document type with the card's own filters, newest change
 * first; a row opens the whole document ([DocumentPage], read live as the person). [documents] null: rows only.
 */
@Composable
internal fun CardListScreen(
    server: ServerCockpit, card: NumberCard, documents: ServerApprovals?, sign: (String, (Boolean, String?) -> Unit) -> Unit, onBack: () -> Unit,
) {
    val list = remember(card) { DocLists.card(card) }
    val paged = rememberPaged(card) { start -> list?.let { server.list(it, start) } ?: Part.Missing(Why.NOT_THERE) }
    var opened by remember(card) { mutableStateOf<ListRow?>(null) }
    val row = opened
    if (row != null && documents != null && list != null) return DocumentPage(documents, list.doctype, row.name, row.title, sign, onBack = { opened = null })
    AdminPage(onBack, Inbox.short(card.label)) {
        list?.let { Text(Inbox.short(it.doctype), style = MaterialTheme.typography.bodyLarge, color = Look.Muted) }
        PagedRows(paged, R.drawable.ic_doc, "Nothing in this list now.", onOpen = documents?.let { { opened = it } })
    }
}

/** R29: HR's reads as the signed-in person (core DocLists L4 to L6). Blocks: off the main thread. */
class ServerHrPeople(private val reader: Transport) {
    fun read(list: DocList, start: Int): Part<ListPage> = readList(reader, list, start)
}

/**
 * R29: HR's area (HR and the HR Head, core Access.hrArea): find a person (name or ID, paged), then their leave and their
 * attendance, read as HR (ERPNext's permissions decide). HR's decisions are the approvals already in Inbox
 * ([onInbox]) and the attendance exceptions ([onExceptions], where this person has them). HR's changes beyond those
 * decisions are not made here yet (cleanup list).
 */
@Composable
internal fun HrPeopleScreen(server: ServerHrPeople, onLeave: () -> Unit, onInbox: (() -> Unit)?, onExceptions: (() -> Unit)?) {
    var search by remember { mutableStateOf("") }
    var asked by remember { mutableStateOf("") }
    var round by remember { mutableIntStateOf(0) }
    val people = rememberPaged(asked to round) { start -> server.read(DocLists.people(asked), start) }
    var person by remember { mutableStateOf<ListRow?>(null) }
    val chosen = person
    val leave = rememberPaged(chosen?.name) { start -> chosen?.let { server.read(DocLists.leave(it.name), start) } ?: Part.Shown(ListPage(emptyList(), false)) }
    val days = rememberPaged(chosen?.name) { start -> chosen?.let { server.read(DocLists.attendance(it.name), start) } ?: Part.Shown(ListPage(emptyList(), false)) }
    if (chosen != null) {
        AdminPage({ person = null }, chosen.title) {
            Text(chosen.line, style = MaterialTheme.typography.bodyLarge, color = Look.Ink)
            SectionHeader("Leave")
            PagedRows(leave, R.drawable.ic_receipt, "No leave requests.")
            SectionHeader("Attendance")
            PagedRows(days, R.drawable.ic_schedule, "No attendance days.")
        }
        return
    }
    AdminPage(onLeave, "People in HR") {
        if (onInbox != null) OutlineButton("Approvals waiting for HR: Inbox", onInbox)
        if (onExceptions != null) OutlineButton("Attendance exceptions", onExceptions)
        Field("Search by name or ID", search, { search = it.take(DocLists.SEARCH_MAX) })
        MainButton("Search", { asked = search; round++ })
        PagedRows(people, R.drawable.ic_person, "Nobody found.", onOpen = { person = it })
    }
}
