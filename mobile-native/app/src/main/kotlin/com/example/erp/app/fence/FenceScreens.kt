package com.example.erp.app.fence

import android.Manifest
import android.content.Intent
import android.net.Uri
import android.os.Build
import android.provider.Settings
import androidx.activity.compose.BackHandler
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.unit.dp
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.compose.LifecycleEventEffect
import com.example.erp.app.Look
import com.example.erp.app.MainButton
import com.example.erp.app.Notice
import com.example.erp.app.OutlineButton
import com.example.erp.app.R
import com.example.erp.app.ReasonField
import com.example.erp.app.RowCard
import com.example.erp.app.StatusKind
import com.example.erp.app.TopBar
import com.example.erp.core.FenceTimes
import com.example.erp.core.Format
import com.example.erp.core.Tone
import java.time.LocalDate
import java.util.UUID
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

private fun kind(tone: Tone) = when (tone) {
    Tone.GOOD -> StatusKind.OK
    Tone.CARE -> StatusKind.WARN
    Tone.WRONG -> StatusKind.BAD
    Tone.PLAIN -> StatusKind.NONE
    Tone.WAITING -> StatusKind.WAIT
}

/**
 * F8 on This phone: drawn only for a person the feature applies to (a plan from the start answer). Off while location
 * "all the time" is not given, and it says so; the page before Android's question says exactly what is noted and why.
 * Asked only here, by the person's tap.
 */
@Composable
fun FenceCard() {
    val context = LocalContext.current
    var version by remember { mutableIntStateOf(0) }
    var shown by remember { mutableStateOf<Pair<FenceTimes.State, FenceTimes.Plan>?>(null) }
    LaunchedEffect(version) {
        // With a plan only: a permission given in the phone's settings registers the circles at once.
        shown = withContext(Dispatchers.IO) { FenceWatch.shown(context)?.also { FenceWatch.rewatch(context) } }
    }
    // Back from the phone's settings: what was allowed there counts at once.
    LifecycleEventEffect(Lifecycle.Event.ON_RESUME) { version++ }
    // Android 11 and newer: "all the time" is asked after the location while in use, on its own page.
    val askBackground = rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) { version++ }
    val askPlace = rememberLauncherForActivityResult(ActivityResultContracts.RequestMultiplePermissions()) { granted ->
        if (granted[Manifest.permission.ACCESS_FINE_LOCATION] == true && Build.VERSION.SDK_INT >= 30) askBackground.launch(Manifest.permission.ACCESS_BACKGROUND_LOCATION)
        version++
    }
    val (state, plan) = shown ?: return
    RowCard(R.drawable.ic_timeline, "Site entry and exit times", state.line, pill = kind(state.tone) to state.word)
    if (state != FenceTimes.State.NOT_ALLOWED) return
    Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
        for (line in FenceTimes.explanation(plan.marginMinutes, plan.keepDays)) Text(line, style = MaterialTheme.typography.bodyLarge, color = Look.Ink)
    }
    MainButton("Allow all the time", {
        val place = arrayOf(Manifest.permission.ACCESS_FINE_LOCATION, Manifest.permission.ACCESS_COARSE_LOCATION)
        when {
            Build.VERSION.SDK_INT == 29 -> askPlace.launch(place + Manifest.permission.ACCESS_BACKGROUND_LOCATION)
            Build.VERSION.SDK_INT >= 30 && FenceWatch.placeAllowed(context) -> askBackground.launch(Manifest.permission.ACCESS_BACKGROUND_LOCATION)
            else -> askPlace.launch(place)
        }
    })
    OutlineButton("Open the phone's settings", {
        context.startActivity(Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS, Uri.fromParts("package", context.packageName, null)))
    })
}

/** What became of a claim: [done] on the server's word; [answered] false: no answer (the same request ID again). */
data class ClaimAnswer(val done: Boolean, val lines: List<String>, val answered: Boolean)

/**
 * F9-F11: "I was at the site but missed my check-in", from HR's "My attendance". Online only; the same request ID until
 * an answer. The approver on record decides; nothing is accepted by itself.
 */
@Composable
fun FenceClaimPage(days: List<LocalDate>, onBack: () -> Unit, send: (LocalDate, String, String) -> ClaimAnswer) {
    BackHandler(onBack = onBack)
    var day by rememberSaveable { mutableStateOf(days.firstOrNull()?.toString()) }
    var reason by rememberSaveable { mutableStateOf("") }
    var requestId by rememberSaveable { mutableStateOf(UUID.randomUUID().toString()) }
    var sending by remember { mutableStateOf(false) }
    var answer by remember { mutableStateOf<ClaimAnswer?>(null) }
    var problem by remember { mutableStateOf<String?>(null) }
    val scope = rememberCoroutineScope()
    Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(Look.Gap)) {
        Column(Modifier.widthIn(max = 640.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) {
            TopBar(onBack = onBack)
            Text("Missed check-in", style = MaterialTheme.typography.headlineMedium, color = Look.Ink)
            val done = answer?.takeIf { it.done }
            if (done != null) {
                Notice(StatusKind.OK, FenceTimes.SENT)
                for (line in done.lines) Text(line, style = MaterialTheme.typography.bodyLarge, color = Look.Ink)
                OutlineButton("Back to HR", onBack)
                return@Column
            }
            Text("I was at the site but missed my check-in.", style = MaterialTheme.typography.bodyLarge, color = Look.Ink)
            Text("Your approver sees when your phone entered and left your site on that day, and decides.", style = MaterialTheme.typography.bodyLarge, color = Look.Muted)
            if (days.isEmpty()) {
                Notice(StatusKind.INFO, "You have a check-in on each of the last days, so there is nothing to claim here.")
                return@Column
            }
            for (d in days) RowCard(R.drawable.ic_today, Format.date(d), if (d.toString() == day) "Chosen" else "Tap to choose", selected = d.toString() == day, onClick = { if (!sending) day = d.toString() })
            ReasonField(reason, { if (!sending) reason = it }, "Why you missed the check-in")
            (problem ?: answer?.lines?.firstOrNull())?.let { Notice(StatusKind.WARN, it) }
            MainButton(if (sending) "Sending" else "Send", enabled = !sending, onClick = {
                val chosen = day?.let(LocalDate::parse) ?: return@MainButton
                problem = FenceTimes.reasonProblem(reason)
                if (problem != null) return@MainButton
                sending = true
                scope.launch {
                    val got = withContext(Dispatchers.IO) { send(chosen, reason, requestId) }
                    // A new ID only after an answer: no answer is the same request again (never a second claim).
                    if (got.answered) requestId = UUID.randomUUID().toString()
                    answer = got
                    sending = false
                }
            })
        }
    }
}
