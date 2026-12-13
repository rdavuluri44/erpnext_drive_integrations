package com.example.erp.app

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.VerticalDivider
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.movableContentOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberUpdatedState
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.platform.LocalWindowInfo
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.unit.dp
import com.example.erp.core.Part
import com.example.erp.core.SignupChecks
import com.example.erp.core.SignupItem
import com.example.erp.core.Why
import java.time.LocalDateTime

/**
 * Access requests (AD1), under More's Admin group for the admin and a project manager: the server's `pending` list in
 * the design's sections (core SC15), each request with its kind, its state in mark and words and how long it stays
 * open; a tap opens the request (AD2). From 840 dp of width the list stays at the left (40 %) and the request at the
 * right (60 %). Nothing of it is kept on the phone; no screenshot in any build.
 */
@Composable
fun AccessRequestsScreen(server: ServerSignups, sign: (String, (Boolean, String?) -> Unit) -> Unit, onLeave: () -> Unit) = CockpitType {
    KeepOffScreenshots()
    var version by remember { mutableIntStateOf(0) }
    var read by remember { mutableStateOf<Part<List<SignupItem>>?>(null) }
    var open by rememberSaveable { mutableStateOf<String?>(null) }
    var now by remember { mutableStateOf(LocalDateTime.now()) }
    // While the open request's decision is asked or on its way, no other request opens and the list's Back waits, so its
    // answer is shown on its own page. The bar's places still lead away: the decision is still sent, and the list is read
    // again on the way back.
    var sending by remember { mutableStateOf(false) }
    val currentSign by rememberUpdatedState(sign)
    LaunchedEffect(version) {
        // b80 (cleanup 3.44b a): a read that hangs ends after OfflineReads.LIMIT_MS with the no-connection words.
        read = OfflineReads.within({ Part.Missing(Why.NO_CONNECTION) }) { server.pending() }
        now = LocalDateTime.now()
    }
    // Every return to the list, and every decision, reads it again.
    val again: () -> Unit = {
        read = null
        version++
    }
    // A tablet by the window's width (840 dp and wider), as the design's window classes.
    val wide = with(LocalDensity.current) { LocalWindowInfo.current.containerSize.width.toDp() } >= 840.dp
    Box(Modifier.fillMaxSize()) {
        val list = @Composable {
            Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(if (wide) 20.dp else Look.Gap)) {
                Column(Modifier.widthIn(max = 640.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) {
                    TopBar(onBack = { if (!sending) onLeave() })
                    Text("Access requests", style = MaterialTheme.typography.headlineMedium, color = Look.Ink)
                    when (val shown = read) {
                        null -> Status(StatusKind.WAIT, "Reading the requests.")
                        is Part.Missing -> ActionMessage(if (shown.why == Why.NO_CONNECTION) StatusKind.NONE else StatusKind.BAD, shown.why.sentence, "Try again", onAct = again)
                        is Part.Shown -> {
                            if (shown.value.isEmpty()) Notice(StatusKind.OK, "No access requests wait for you.")
                            for ((section, rows) in SignupChecks.sections(shown.value)) {
                                Column(verticalArrangement = Arrangement.spacedBy(12.dp)) {
                                    SectionHeader(section.heading, bucket = true)
                                    for (row in rows) RequestCard(row, now, selected = wide && row.name == open, enabled = !sending) { open = row.name }
                                }
                            }
                            ReadAgain(null, again)
                        }
                    }
                }
            }
        }
        val name = open
        val listed = (read as? Part.Shown)?.value?.firstOrNull { row -> row.name == name }
        // One page for both widths: a resize, a rotation or split screen during a send keeps it (its scope, its answer).
        val page = remember(name) {
            name?.let { n ->
                movableContentOf { from: SignupItem? ->
                    SignupRequestPage(
                        server, n, null, n, { what, done -> currentSign(what, done) }, onBack = { open = null; again() }, onDecided = again,
                        listed = from, onSending = { busy -> sending = busy },
                    )
                }
            }
        }
        if (wide) {
            Row(Modifier.fillMaxSize()) {
                Box(Modifier.weight(0.4f).fillMaxHeight()) { list() }
                VerticalDivider(color = Look.Line, thickness = Look.LineWidth)
                Box(Modifier.weight(0.6f).fillMaxHeight(), contentAlignment = if (page == null) Alignment.Center else Alignment.TopStart) {
                    if (page != null) {
                        page(listed)
                    } else {
                        Panel(Modifier.widthIn(max = 420.dp).padding(20.dp)) {
                            IconTile(R.drawable.ic_shield)
                            Text("A request you open is shown here.", style = MaterialTheme.typography.bodyLarge, color = Look.Muted)
                        }
                    }
                }
            }
        } else if (page != null) {
            page(listed)
        } else {
            list()
        }
    }
}

/** One request in the list (the design's card): the person and the kind, the state in mark and words, the time left. One tap target. */
@Composable
private fun RequestCard(item: SignupItem, now: LocalDateTime, selected: Boolean, enabled: Boolean, onOpen: () -> Unit) {
    Surface(
        onOpen, Modifier.fillMaxWidth().heightIn(min = 84.dp), enabled = enabled, shape = RoundedCornerShape(Look.Corner),
        border = BorderStroke(if (selected) 2.dp else Look.LineWidth, if (selected) Look.Accent else Look.Line), color = Look.Surface, contentColor = Look.Ink,
        shadowElevation = Look.Shadow,
    ) {
        Row(Modifier.padding(Look.Gap), horizontalArrangement = Arrangement.spacedBy(12.dp), verticalAlignment = Alignment.Top) {
            IconTile(R.drawable.ic_access_key_person)
            Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(6.dp)) {
                Text(item.personName, style = MaterialTheme.typography.titleMedium, color = Look.Ink)
                RequestMarks(item)
                RequestTime(item, now)
            }
        }
    }
}

/** The admin's note under the Admin group (AD0): what is done on a computer. Recessed, no shadow, no chevron, no button: nothing to tap. */
@Composable
internal fun ComputerNote() {
    Surface(Modifier.fillMaxWidth(), shape = RoundedCornerShape(16.dp), color = Look.Track, contentColor = Look.Muted, border = BorderStroke(Look.LineWidth, Look.Line)) {
        Row(Modifier.padding(14.dp), horizontalArrangement = Arrangement.spacedBy(12.dp), verticalAlignment = Alignment.CenterVertically) {
            Icon(painterResource(R.drawable.ic_computer), contentDescription = null, modifier = Modifier.size(22.dp), tint = Look.Muted)
            Text(COMPUTER_NOTE, style = MaterialTheme.typography.bodyMedium, color = Look.Muted)
        }
    }
}

/** The admin's jobs that stay on a computer (plan of 6 Dec, section 2). */
internal const val COMPUTER_NOTE = "Done on a computer: users and roles, sites and teams, settings, receivers (add or remove)."
