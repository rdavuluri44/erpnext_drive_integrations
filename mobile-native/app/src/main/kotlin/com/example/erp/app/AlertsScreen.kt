package com.example.erp.app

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
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalClipboardManager
import androidx.compose.ui.text.AnnotatedString
import androidx.compose.ui.unit.dp
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.compose.LifecycleEventEffect
import com.example.erp.core.Alerts
import com.example.erp.core.AppSettings
import com.example.erp.core.BATTERY_ASK
import com.example.erp.core.BATTERY_CARD_LATER
import com.example.erp.core.BATTERY_CARD_TEXT
import com.example.erp.core.BATTERY_CARD_TITLE

/**
 * What the phone had alerts for at one moment ([AlertCenter.waitingMarks]): the marks Inbox lists, the count of
 * arrivals up to then, and each mark's kept `seq`. Inbox takes it before a reading and hands back those not listed.
 */
data class KnownAlerts(
    val marks: Set<String> = emptySet(), val generation: Long = 0L, val seqs: Map<String, Long> = emptyMap(),
    /** P183: the mark of the Several alert, if it is shown; it goes when `phone_pending` reads empty. */
    val several: String? = null,
    /**
     * A1: every mark of a whole `waiting` reading (null: not one), for the background check to count from, each with the
     * highest `seq` of the record the person saw ([Alerts.seqOf]; null: its time could not be read).
     */
    val listed: Map<String, Long?>? = null,
)

/** Every tap on the Alerts screen. All are required. */
class AlertActions(
    /** Does the one thing that unblocks alerts: asks the phone's permission, or opens the right phone setting. */
    val fix: (Fix) -> Unit,
    /** Opens the phone's own switch for one kind of alert. */
    val openKind: (AlertKind) -> Unit,
    /** Makes a signal on the phone itself after a short wait, so the phone can be locked first. */
    val signal: (data: Map<String, String>) -> Unit,
    val removeAll: () -> Unit,
    /** "Remind me later" (B47), asked for inside the app. */
    /** b132: whether a reminder was set (the cap of two). */
    val remind: () -> Boolean,
    /** The person is looking at a place ("chat", "notice", "mail"): its alert has done its work and goes. */
    val seen: (what: String) -> Unit,
    /** The marks this phone has alerts for that Inbox lists ([AlertCenter.waitingMarks]). Blocks: off the main thread. */
    val waitingMarks: () -> KnownAlerts = { KnownAlerts() },
    /** Those Inbox's reading showed are no longer waiting: their alerts go ([AlertCenter.noLongerWaiting]). Blocks. */
    val noLongerWaiting: (KnownAlerts) -> Unit = {},
    /** "Try again": Google is asked for the address again if it gave none, and the server is told again. */
    val registerAgain: () -> Unit = {},
    /** b120: the phone's own settings read again (battery optimisation and the rest) each time the battery note is shown or comes back to the front. */
    val reread: () -> Unit = {},
    /** b129: each thing's own "Remind me later", for Inbox. */
    val reminders: Reminders = Reminders(),
    /** P334: the app's line before it was read: Android's own battery question now. */
    val askBattery: () -> Unit = {},
    /** P334: the battery card's two buttons: true opens this app's settings, false is "Not now". */
    val batteryCard: (settings: Boolean) -> Unit = {},
    /** P382: the app's own page about alerts was answered: true leads to the phone's question, false is "Not now". */
    val askAlerts: (allow: Boolean) -> Unit = {},
)

/** How long a test waits before it shows, so the person can lock the phone or close the app first. */
const val TEST_WAIT_SECONDS = 10

/**
 * Alerts (under More): whether alerts can reach this phone and why not, the kinds with the phone's own switch for
 * each, and a test every person can run on their own phone. Test builds add one button per kind of signal and the
 * phone's delivery address.
 */
@Composable
fun AlertsScreen(view: AlertsView, testBuild: Boolean, actions: AlertActions, remindHours: Int = AppSettings.DEFAULTS.remindHours) {
    val remind = Alerts.remindLabel(remindHours)
    val every = if (remindHours == 1) "every hour" else "every $remindHours hours"
    val clipboard = LocalClipboardManager.current
    Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(Look.Gap)) {
        Column(Modifier.widthIn(max = 640.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) {
            Text("Alerts", style = MaterialTheme.typography.headlineMedium, color = Look.Ink)
            val fix = view.fix
            if (view.blocked != null && fix != null) {
                ActionMessage(StatusKind.BAD, "Alerts are blocked: ${view.blocked}", fix.label, { actions.fix(fix) }, report = false)
                NoPage(view, fix)
            } else Notice(StatusKind.OK, "Alerts can show on this phone.")
            if (view.blocked == null && !view.fullPage) {
                ActionMessage(StatusKind.WARN, "The full page over a locked screen is not allowed on this phone yet. Approvals still ring, as a banner.", Fix.FULL_PAGE.label, { actions.fix(Fix.FULL_PAGE) })
                NoPage(view, Fix.FULL_PAGE)
            }
            // While the phone is in use the phone itself shows only a banner; the full page there is the person's choice.
            if (view.blocked == null) when (view.onTop) {
                false -> {
                    ActionMessage(StatusKind.NONE, "While you use the phone, an approval comes as a banner at the top. To get the full page then too, allow this app to show over other apps: find this app in the list that opens and switch it on.", Fix.ON_TOP.label, { actions.fix(Fix.ON_TOP) })
                    NoPage(view, Fix.ON_TOP)
                }
                null -> Notice(StatusKind.NONE, "While you use this phone, an approval comes as a banner at the top. This phone cannot show the full page then.")
                true -> Notice(StatusKind.OK, "Allowed: the full page can also show while you use the phone. Not during a call.")
            }
            if (!view.connected) Notice(StatusKind.NONE, "This build is not connected to the alert service, so nothing arrives by itself. The test below still works.")
            // b11: whether the server took this phone for the person's alerts (never the address); only while signed in.
            // Google gave no address at all: its own words, whoever is signed in. Either way "Try again" asks once more.
            else if (view.noAddress) {
                Notice(StatusKind.BAD, NO_ADDRESS)
                OutlineButton("Try again", actions.registerAgain)
            } else when (view.registered) {
                true -> Notice(StatusKind.OK, REGISTERED)
                false -> {
                    Notice(StatusKind.NONE, NOT_REGISTERED)
                    OutlineButton("Try again", actions.registerAgain)
                }
                null -> Unit
            }
            ClosedApp(view, actions)
            // "Remind me" is in test builds only until the phone can ask what still waits before ringing again (4.13).
            val reminders = if (testBuild) "Reminders come $every, at any hour, while something waits." else "While something waits, you are reminded of it."
            Text(
                "Approvals ring at any time, unless your phone is on silent or on Do not disturb. $reminders An alert never shows a name or an amount; you see those after your fingerprint.",
                style = MaterialTheme.typography.bodyLarge, color = Look.Muted,
            )
            MainButton("Test my alerts", { actions.signal(mapOf("kind" to "test")) })
            val again = if (testBuild) " \"$remind\" on a real approval brings it back $every, at any hour, until nothing waits." else ""
            Text("It rings in about $TEST_WAIT_SECONDS seconds; the phone may take up to a minute. Lock the phone now, or close the app, to see the full page a real approval shows.$again", style = MaterialTheme.typography.bodyMedium, color = Look.Muted)

            Eyebrow("The kinds")
            for (kind in AlertKind.entries) RowCard(R.drawable.ic_bell, kind.title, kind.text + " Tap for the phone's own switch.", onClick = { actions.openKind(kind) })
            if (view.fix != Fix.KIND_SETTING) NoPage(view, Fix.KIND_SETTING)

            if (testBuild) {
                TestParts.AlertSignals(actions, remind, remindHours)

                Eyebrow("Delivery address (test builds)")
                val address = view.address
                if (address == null) {
                    Text(if (view.connected) "Google has not given this phone an address yet. Come back to this screen in a moment." else "None: this build is not connected to the alert service.", style = MaterialTheme.typography.bodyLarge, color = Look.Muted)
                } else {
                    Text("With this address the owner can send this one phone a test signal. It lets nobody read anything or sign in. Send it privately.", style = MaterialTheme.typography.bodyMedium, color = Look.Muted)
                    Panel { Text(address, style = MaterialTheme.typography.bodyMedium) }
                    OutlineButton("Copy the delivery address", { clipboard.setText(AnnotatedString(address)) })
                }
            }
        }
    }
}

/** The Alerts screen's line when the server took this phone for the person's alerts. */
const val REGISTERED = "This phone gets your alerts."

/** ... and when it has not yet: the start answer registers it while connected. */
const val NOT_REGISTERED = "Not registered yet: open the app while connected."

/** ... and when Google gave this phone no address to deliver to (second review of b87ff11). */
const val NO_ADDRESS = "This phone gets no alert address from Google. Alerts cannot reach it; check Google Play services."

/** Under the part whose button opened no settings page ([AlertsView.noPage]); any later button clears it. */
@Composable
internal fun NoPage(view: AlertsView, part: Fix) {
    if (view.noPage == part) Notice(StatusKind.NONE, "This phone did not open a settings page. Open Settings, then Apps, then this app, by hand.")
}

/**
 * b11: what the phone's maker may do to the alerts of a closed app, the steps for this maker, whether Android's battery
 * optimisation is on for the app, and a button to the closest settings page. It says what to set, never that alerts
 * will then arrive.
 */
@Composable
private fun ClosedApp(view: AlertsView, actions: AlertActions) {
    Eyebrow("When the app is closed")
    MakerSteps(view, actions, "Some phones stop a closed app to save battery, and its alerts then come late or not at all. Set these on this phone:")
}

/**
 * b108: the same steps under This phone, "Background running" (#225 3g): the maker's steps and the button to the closest
 * settings page. Only shown, never asked for: the app works without it. What comes once by itself is [BatteryCard].
 */
@Composable
fun BackgroundRunning(view: AlertsView, actions: AlertActions) {
    Eyebrow("Background running")
    MakerSteps(
        view, actions,
        "Some phones stop a closed app to save battery. Then alerts come late, and unsent work waits until you open the app. Set these on this phone:",
    )
}

@Composable
private fun MakerSteps(view: AlertsView, actions: AlertActions, intro: String) {
    // b120 (Samsung, 15 Dec): the battery setting can change while the app stays open (another screen, adb); read again
    // on opening and at every resume, never only at the app's start.
    LifecycleEventEffect(Lifecycle.Event.ON_RESUME) { actions.reread() }
    Text(intro, style = MaterialTheme.typography.bodyLarge, color = Look.Muted)
    Steps(view)
    if (view.batteryFree) Notice(StatusKind.OK, "Battery: Android's battery optimisation is off for this app.")
    else Notice(StatusKind.WARN, "Battery: Android's battery optimisation is on for this app. It may hold back alerts while the app is closed.")
    OutlineButton(Fix.BATTERY.label, { actions.fix(Fix.BATTERY) })
    NoPage(view, Fix.BATTERY)
}

@Composable
private fun Steps(view: AlertsView) =
    view.maker.steps.forEachIndexed { n, step -> Text("${n + 1}. $step", style = MaterialTheme.typography.bodyLarge, color = Look.Ink) }

/** P334: the app's line, then Android's own question. Any way of closing it leads there: "Don't allow" is Android's to offer. */
@Composable
fun BatteryQuestion(actions: AlertActions) = AppAlertDialog(
    onDismissRequest = actions.askBattery,
    text = { Text(BATTERY_ASK, style = MaterialTheme.typography.bodyLarge, color = Look.Ink) },
    confirmButton = { SmallAction("OK", actions.askBattery) },
    dismissButton = {},
)

/** P334: once per install on the makers with a switch of their own (core `batteryStep`), among Cockpit's cards. */
@Composable
fun BatteryCard(view: AlertsView, actions: AlertActions) = Panel {
    Status(StatusKind.WARN, BATTERY_CARD_TITLE, style = MaterialTheme.typography.titleMedium)
    Text(BATTERY_CARD_TEXT, style = MaterialTheme.typography.bodyLarge, color = Look.Ink)
    Steps(view)
    MainButton(Fix.BATTERY.label, { actions.batteryCard(true) })
    NoPage(view, Fix.BATTERY)
    SmallAction(BATTERY_CARD_LATER, { actions.batteryCard(false) })
}
