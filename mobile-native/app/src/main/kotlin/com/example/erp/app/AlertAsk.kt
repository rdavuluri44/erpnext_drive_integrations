package com.example.erp.app

import android.content.Context
import androidx.activity.compose.BackHandler
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.safeDrawingPadding
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.unit.dp
import androidx.core.content.edit

/**
 * P382: the app asks for alerts by itself, once per install: its own page, then the phone's question (Android 13 and
 * newer). What was asked is kept with the phone's display settings, as [BatteryAsk]'s: nothing about a person, so
 * sign-out leaves it.
 */
class AlertAsk(context: Context) {
    private val prefs = displaySettings(context)
    private var pageDone by mutableStateOf(prefs.getBoolean(PAGE_DONE, false))

    /** The phone's question about alerts is in front: the battery question (P334) waits for it. */
    var inFront by mutableStateOf(false)
        private set

    /** The app's own page is due: the phone does not allow alerts and the page was never answered here. */
    fun pageDue(alerts: AlertsView): Boolean = !alerts.allowed && !pageDone

    /** The page was answered: it never comes back. [ask] opens the phone's question ("Not now" does not use it up). */
    fun page(allow: Boolean, ask: () -> Unit) {
        done()
        if (allow) open(ask)
    }

    /** The person tapped "Allow alerts" on Cockpit or under Alerts: the phone's question once more, never a third time. */
    fun button(ask: () -> Unit) {
        prefs.edit { putBoolean(BUTTON_ASKED, true) }
        done() // asked now: the page has nothing left to ask
        open(ask)
    }

    /** What repairs [blocked]: the phone's question until the button asked it once, then the phone's settings. */
    fun fix(blocked: Fix?): Fix? = if (blocked == Fix.ALLOW && prefs.getBoolean(BUTTON_ASKED, false)) Fix.APP_SETTING else blocked

    /** The phone's question was answered or closed. */
    fun back() {
        inFront = false
    }

    private fun done() {
        prefs.edit { putBoolean(PAGE_DONE, true) }
        pageDone = true
    }

    private fun open(ask: () -> Unit) {
        inFront = true
        ask()
    }

    companion object {
        const val PAGE_DONE = "alerts-page-done"
        const val BUTTON_ASKED = "alerts-button-asked"
    }
}

const val ALERT_PAGE_TITLE = "Alerts on this phone"
const val ALERT_PAGE_WHY = "This phone rings when an approval waits for you. It also tells you when an entry comes back or you get a task. Without alerts nothing shows and nothing rings."
const val ALERT_PAGE_NEXT = "Next, the phone asks you. Tap Allow."
const val ALERT_PAGE_LATER = "Not now"

const val ALERTS_OFF = "Alerts are off on this phone. Nothing shows and nothing rings, not even an approval."
const val ALERTS_OFF_PAGE = "$ALERTS_OFF In the page that opens, switch on alerts for this app."
const val RINGING_OFF = "Approvals cannot ring on this phone: \"Approvals: ringing\" is switched off. Switch it on in the page that opens."
const val RINGING_SILENT = "Approvals cannot ring on this phone: \"Approvals: ringing\" is set to silent. Let it make a sound in the page that opens."

/**
 * P382: Cockpit's line while approvals cannot ring on this phone, with the button that repairs it; null while they can.
 * For everybody (the owner, 24 Dec 2026): the server does not name every approver.
 */
fun alertLine(view: AlertsView): Pair<String, Fix>? = when {
    view.fix == Fix.ALLOW -> ALERTS_OFF to Fix.ALLOW
    view.fix == Fix.APP_SETTING -> ALERTS_OFF_PAGE to Fix.APP_SETTING
    view.fix == Fix.KIND_SETTING -> RINGING_OFF to Fix.KIND_SETTING
    view.approvalsSilent -> RINGING_SILENT to Fix.KIND_SETTING
    else -> null
}

@Composable
fun AlertLine(line: Pair<String, Fix>, view: AlertsView, actions: AlertActions) {
    ActionMessage(StatusKind.WARN, line.first, line.second.label, { actions.fix(line.second) })
    NoPage(view, line.second)
}

/** P382: the app's own page before the phone's question; [onAnswer] true: "Allow alerts". Back is "Not now". */
@Composable
fun AlertAskPage(onAnswer: (allow: Boolean) -> Unit) {
    BackHandler { onAnswer(false) }
    Column(Modifier.fillMaxSize().background(Look.Ground).safeDrawingPadding().verticalScroll(rememberScrollState()).padding(Look.Gap)) {
        Column(Modifier.widthIn(max = 640.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) {
            Text(ALERT_PAGE_TITLE, Modifier.semantics { heading() }, style = MaterialTheme.typography.headlineMedium, color = Look.Ink)
            Text(ALERT_PAGE_WHY, style = MaterialTheme.typography.bodyLarge, color = Look.Ink)
            Text(ALERT_PAGE_NEXT, style = MaterialTheme.typography.bodyLarge, color = Look.Ink)
            MainButton(Fix.ALLOW.label, { onAnswer(true) })
            OutlineButton(ALERT_PAGE_LATER, { onAnswer(false) })
        }
    }
}
