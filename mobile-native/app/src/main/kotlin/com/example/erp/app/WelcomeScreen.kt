package com.example.erp.app

import androidx.activity.compose.BackHandler
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ColumnScope
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.mutableLongStateOf
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material3.OutlinedTextField
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberUpdatedState
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.input.KeyboardType
import com.example.erp.core.Format
import com.example.erp.core.RekeyForm
import com.example.erp.core.RekeyReason
import com.example.erp.core.SignInFailure
import com.example.erp.core.Signup
import com.example.erp.core.SignupForm
import com.example.erp.core.SignupState
import com.example.erp.core.StartWait
import com.example.erp.core.UpdateWords
import com.example.erp.core.Welcome
import java.time.LocalDateTime
import java.time.ZoneId
import kotlinx.coroutines.delay

/** Every tap on a Welcome screen. All are required, so no button can be drawn without somewhere to lead. */
class WelcomeActions(
    /** "Request access": the form. */
    val requestAccess: () -> Unit,
    /** The form, confirmed with the fingerprint and sent (P82 sign-up). */
    val send: (SignupForm) -> Unit,
    /** Back from the form. */
    val closeForm: () -> Unit,
    /** The in-app camera for the face photo; answers the photo as a data URL, or null. Never started in tests. */
    val takePhoto: (done: (String?) -> Unit) -> Unit,
    /** One `status` now (also every [WelcomeFacts.pollMs] while the waiting screen is open). */
    val checkAgain: () -> Unit,
    /** Forget this phone's request and fill the form again (asked once on a waiting request). */
    val startAgain: () -> Unit,
    /** "Your key is gone": read, and ask for a new one. */
    val requestAgain: () -> Unit,
    /** The fingerprint key of the lock, after a browser sign-in (test builds). */
    val makeKey: () -> Unit,
    /** The app's own sign-in key, again on the same invitation (after a cancelled fingerprint or a lost answer). */
    val makeAppKey: () -> Unit,
    val unlock: () -> Unit,
    /** The app's own sign-in with its key (P82, 3a). */
    val signIn: () -> Unit,
    /** Test builds only: the phone's browser, for a session made the old way (null in a real build). */
    val signInBrowser: (() -> Unit)?,
    val tryAgain: () -> Unit,
    val signOut: () -> Unit,
    /** The re-key's form (P172), with the reason the phone knows (null: the person picks). */
    val rekey: (RekeyReason?) -> Unit,
    /** The re-key's form, confirmed with the fingerprint and sent. */
    val sendRekey: (RekeyForm) -> Unit,
    /** "Take the face check": a new cue from the server, and the camera for it. Never started in tests. */
    val faceCheck: () -> Unit,
    /** RK8: the photos of a lost answer, sent again with the same request ID while their cue lives. */
    val sendPhotosAgain: () -> Unit,
    /** "Set up again" on the lock page, after its warning ([WelcomeFacts.offered]): what this phone keeps is erased. */
    val setUpAgain: () -> Unit,
)

/** What the Welcome screens show besides the situation itself. */
data class WelcomeFacts(
    /** Who the request or key belongs to: the person's name, else the sign-in address (MD hand test, 1 Dec). */
    val account: String,
    val now: LocalDateTime,
    /** Unlock: tries left after a miss, or null before any miss. */
    val triesLeft: Int? = null,
    /** Unlock: hours the app still opens without a connection, or null when online. */
    val offlineHours: Int? = null,
    /** Make your key: why this phone cannot protect a key fully, or null when it can. */
    val keyProblem: String? = null,
    /** Why the last step did not work, when it can be tried again. */
    val trouble: String? = null,
    /** Something is on its way (its words): the buttons wait. */
    val busy: String? = null,
    /** Sign in: false for a build that has no server or sign-in service. */
    val canSignIn: Boolean = true,
    /** Sign in: the server's name. */
    val server: String = "",
    /** The app's name in the titles (`AppName`; the build's private `erpAppName`). */
    val appName: String = com.example.erp.core.AppName.DEFAULT,
    /** Sign in: the user name the phone's key signs in as; Make the key: whom the invitation is for. */
    val keyFor: String? = null,
    /** The form: a problem per field (`Signup.problems`). */
    val problems: Map<String, String> = emptyMap(),
    /** Make the key: the user ID of another person whose data this phone holds and the key would erase. */
    val erases: String? = null,
    /** The waiting screen asks the server again after this long; null: never. */
    val pollMs: Long? = null,
    /** Make your key: a test build without a server, where nobody signs in and everything inside is made up. */
    val standIn: Boolean = false,
    /** Sign in: the key on this phone can never sign in again (its count or record is lost), so a new one is offered. */
    val newKey: Boolean = false,
    /** Working: a signed-in person with a key is checked with the server (after a restart, past the offline hours). */
    val checking: Boolean = false,
    /** Sign in: the signed-in user ID this phone's data belongs to, compared with [keyFor]; [account] may be the name. */
    val user: String = "",
    /** Your key is gone: a sign-in key the sign-in service had taken went with it (`PhoneLock.lostEnrolled`). */
    val oldKey: Boolean = false,
    /** Unlock: the lock's key is still not found after a restart of the phone (`PhoneLock.offered`), so "Set up again" is offered. */
    val offered: Boolean = false,
    /** RK11: the server said "too many face checks today"; the face check is not offered again today. */
    val faceLocked: Boolean = false,
    /** RK8: the photos of a lost answer wait to be sent again. */
    val photosWaiting: Boolean = false,
    /** P395: the sign-in with the key made for [keyFor] is offered, although no answer said that the login service took it. */
    val tryKey: Boolean = false,
    /** b133: the gate after a long time closed is waiting on the server (Working, or Stuck with its automatic tries). */
    val gate: GateView? = null,
    /** P384: "Update the app": the update itself; null: none can be offered. */
    val update: UpdateDesk? = null,
)

/** b133 (core `StartWait`): how many tries failed at the gate, whether the phone has a network (null: not known), and whether the last try got no answer at all (`Door.Stuck.noAnswer`). */
data class GateView(val failed: Int, val online: Boolean?, val noAnswer: Boolean = false)

/**
 * The first screen of the app. Which one is shown is decided by [com.example.erp.core.welcomeFor], never by the
 * person. "How it works" opens from the help mark of every situation and leads back.
 */
@Composable
fun WelcomeScreen(welcome: Welcome, facts: WelcomeFacts, actions: WelcomeActions) {
    var help by rememberSaveable { mutableStateOf(false) }
    if (help) {
        BackHandler { help = false }
        HowItWorks(onBack = { help = false })
        return
    }
    val openHelp = { help = true }
    // b133: the seconds at the gate, counted while it is on screen (the count survives the switch between Working and Stuck,
    // and, P308, a turn of the phone); it starts again from nothing only when the gate is over.
    val gate = facts.gate
    var waitedMs by rememberSaveable { mutableLongStateOf(0L) }
    LaunchedEffect(gate != null) {
        if (gate == null) waitedMs = 0L
        while (gate != null) {
            delay(1_000L)
            waitedMs += 1_000L
        }
    }
    val gateLine = gate?.let { StartWait.line(waitedMs, it.failed, it.online, it.noAnswer) }
    when (welcome) {
        Welcome.RequestAccess -> RequestAccess(facts, actions, openHelp)
        Welcome.SignUp -> SignUpForm(facts, actions)
        is Welcome.ReKey -> ReKeyForm(welcome, facts, actions)
        is Welcome.Asked -> Asked(welcome, facts, actions, openHelp)
        Welcome.MakeAppKey -> MakeAppKey(facts, actions, openHelp)
        Welcome.MakeKey -> MakeKey(facts, actions, openHelp)
        Welcome.Unlock -> Unlock(facts, actions, openHelp)
        is Welcome.KeyGone -> KeyGone(welcome, facts, actions, openHelp)
        // The sign-in's own screens carry no "How it works": that page is about getting a key.
        is Welcome.NeedsSignIn -> NeedsSignIn(welcome, facts, actions)
        Welcome.Working -> Working(facts.checking, gateLine)
        is Welcome.Stuck -> Stuck(welcome, actions, gateLine)
        is Welcome.UpdateApp -> UpdateApp(facts.update)
    }
}

@Composable
private fun NeedsSignIn(welcome: Welcome.NeedsSignIn, facts: WelcomeFacts, actions: WelcomeActions) {
    var confirm by rememberSaveable { mutableStateOf(false) }
    // The offer went: the question is closed for good, so it cannot open by itself when an offer comes again.
    LaunchedEffect(facts.newKey) { if (!facts.newKey) confirm = false }
    Page(
        content = {
            TopBar()
            PageMark(R.drawable.ic_key, Modifier.align(Alignment.CenterHorizontally))
            Title(facts.appName, centre = true)
            Lead("Sign in with your fingerprint. This phone's key does it: no password.", centre = true)
            when {
                !facts.canSignIn -> Notice(StatusKind.BAD, SignInFailure.NOT_SET_UP.sentence)
                facts.busy != null -> Notice(StatusKind.WAIT, facts.busy)
                facts.trouble != null -> Notice(StatusKind.WARN, facts.trouble)
                welcome.why != null -> Notice(StatusKind.WARN, welcome.why.orEmpty())
                welcome.started -> Notice(StatusKind.INFO, "A sign-in was started. Start it again here.")
            }
            if (facts.keyFor != null) Small("This phone's key signs in as ${facts.keyFor}.")
            // By the user ID only: a display name that equals another person's user name must not hide this.
            if (facts.account.isNotBlank() && facts.keyFor?.let { Account.samePerson(facts.user, it) } != true) {
                Small("This phone holds the work of ${facts.account}. If someone else signs in, it is erased first.")
            }
        },
        buttons = {
            if (facts.canSignIn && facts.keyFor != null) MainButton("Sign in with fingerprint", actions.signIn, forward = true, enabled = facts.busy == null)
            // Only when this phone's key can never sign in again (facts.newKey), and only after the person said yes:
            // never after a failure the key survives (no connection, suspended), where giving it up locks them out.
            if (facts.canSignIn && facts.newKey && facts.busy == null) OutlineButton("Ask for a new key", { confirm = true }, danger = true)
            // A key that can never sign in again was a key the person had: the re-key, not the full sign-up (P172).
            if (confirm && facts.newKey) NewKeyDialog(onGiveUp = { confirm = false; actions.rekey(RekeyReason.LOST_KEY) }, onCancel = { confirm = false })
            actions.signInBrowser?.let { OutlineButton("Sign in in the browser (test builds)", it) }
            if (facts.canSignIn && facts.server.isNotBlank()) Small("You sign in to ${facts.server}.", centre = true)
        },
    )
}

/**
 * The words of the one question before an enrolled key is given up (second review, B1). True also beside the service's
 * "no key" refusal, which says the account has none: the question does not claim the account still holds the old key.
 */
const val NEW_KEY_QUESTION = "Ask for a new key? The key on this phone is given up and cannot be brought back. " +
    "You then prove it's you with your face, and your project manager confirms. Until then you cannot sign in on this phone."

/** The one question before "Ask for a new key": Cancel, Back or a tap beside it change nothing (as [SignOutDialog]). */
@Composable
private fun NewKeyDialog(onGiveUp: () -> Unit, onCancel: () -> Unit) {
    AppAlertDialog(
        onDismissRequest = onCancel,
        text = { Text(NEW_KEY_QUESTION, style = MaterialTheme.typography.bodyLarge, color = Look.Ink) },
        confirmButton = { SmallAction("Give up this key", onGiveUp, danger = true) },
        dismissButton = { SmallAction("Keep my key", onCancel) },
    )
}

/** P323: the erase page's words, in one place (the owner's table of 22 Dec 2026). */
object EraseWords {
    const val LEAD = "This phone could not be cleared after sign-out. Nobody can sign in on it until that is done. " +
        "You can erase everything this app keeps on this phone. Work that was not sent yet is lost. Other apps and photos stay."
    const val BUTTON = "Erase this app's data"
    const val QUESTION = "Erase everything this app keeps on this phone? This cannot be undone."
    const val YES = "Erase"
    const val NO = "Not now"
    const val REFUSED = "This phone could not erase the app's data. Remove the app and install it again."
}

/**
 * P323: in place of every other screen once the wipe after a sign-out failed at three starts ([Account.eraseOffered]).
 * It is given nothing of the earlier person. The question is not kept over a restart, so it always takes two taps.
 * [onErase] answers false when the phone refused: the button is then gone while this screen lives.
 */
@Composable
fun EraseScreen(onErase: () -> Boolean) {
    var confirm by remember { mutableStateOf(false) }
    var refused by remember { mutableStateOf(false) }
    Page(
        content = {
            TopBar()
            PageMark(R.drawable.ic_key, Modifier.align(Alignment.CenterHorizontally))
            Notice(StatusKind.BAD, if (refused) EraseWords.REFUSED else EraseWords.LEAD)
        },
        buttons = { if (!refused) OutlineButton(EraseWords.BUTTON, { confirm = true }, danger = true) },
    )
    if (confirm) AppAlertDialog(
        onDismissRequest = { confirm = false },
        text = {
            // The question is a window of its own: no tap through another app's window here either (as [EraseActivity]).
            val window = (androidx.compose.ui.platform.LocalView.current.parent as? androidx.compose.ui.window.DialogWindowProvider)?.window
            androidx.compose.runtime.SideEffect { window?.decorView?.filterTouchesWhenObscured = true }
            Text(EraseWords.QUESTION, style = MaterialTheme.typography.bodyLarge, color = Look.Ink)
        },
        confirmButton = { SmallAction(EraseWords.YES, { confirm = false; refused = !onErase() }, danger = true) },
        dismissButton = { SmallAction(EraseWords.NO, { confirm = false }) },
    )
}

@Composable
private fun Working(checking: Boolean, gateLine: String?) {
    Page(
        content = {
            TopBar()
            PageMark(R.drawable.ic_key, Modifier.align(Alignment.CenterHorizontally))
            // A signed-in person opening the app (after a restart, past the offline hours) is checked, not signed in.
            Title(if (checking) "Checking who you are…" else "Signing you in", centre = true)
            Lead("The company system is asked who you are and what you may do. This takes a few seconds.", centre = true)
            // b133: a slow or silent server is said, with the seconds; the tries go on by themselves.
            if (gateLine != null) Notice(StatusKind.WAIT, gateLine)
        },
        buttons = {},
    )
}

/**
 * P331: from the person's "Sign out" to the end of the wipe (at most 5 s while phone reports are sent): nothing to tap,
 * and Back does nothing (on Android 9 to 11 it would end the screen).
 */
@Composable
internal fun SigningOut() {
    BackHandler {}
    Page(
        content = {
            TopBar()
            PageMark(R.drawable.ic_key, Modifier.align(Alignment.CenterHorizontally))
            Title("Signing you out…", centre = true)
        },
        buttons = {},
    )
}

/**
 * P331: said once to each person signed in on this phone, before the app's screens, wherever reports are switched on (the
 * owner, 22 Dec 2026). The words are the owner's, exactly; [test]: a test build. [contact]: the build's private
 * `erpReportsContact`.
 */
@Composable
internal fun ReportsNotice(test: Boolean, contact: String, onOk: () -> Unit) = Page(
    content = {
        TopBar()
        Title(if (test) "This is a test app" else "This app sends reports to the app team")
        for (line in REPORTS_NOTICE + "Questions? Ask $contact.") Text(line, style = MaterialTheme.typography.bodyLarge, color = Look.Ink)
    },
    buttons = { MainButton("OK", onOk) },
)

internal val REPORTS_NOTICE = listOf(
    "During the test, this app sends its own log and pictures of its own screens to the app team. It does this after a problem, when the app team asks, and when you sign out.",
    "Once a day it also sends how fast the app worked: which parts of the app you used, when, how long they took, how much data they used and if they failed. Your phone's model and the kind and strength of its network go with it. It is kept under your account. No names of other people, no places and no amounts of money are in it.", // P336, 23 Dec 2026: docs/decisions.md
    "Passwords, invitation links and codes are blacked out.",
    "Mail and chat screens can be in the pictures. Face photos and bank details can be in them too.",
    "The app never sends pictures of other apps.",
    "The app team deletes the reports after 14 days.",
)

@Composable
private fun Stuck(stuck: Welcome.Stuck, actions: WelcomeActions, gateLine: String?) {
    var confirm by rememberSaveable { mutableStateOf(false) }
    Page(
        content = {
            TopBar()
            Eyebrow("Sign-in")
            Title("Not finished")
            Notice(StatusKind.BAD, stuck.sentence)
            // b133: the app keeps trying by itself; "Try again" below is an extra, never the only way.
            if (gateLine != null) Notice(StatusKind.WAIT, gateLine)
        },
        buttons = {
            if (stuck.retry) MainButton("Try again", actions.tryAgain)
            OutlineButton("Sign out", { confirm = true }, danger = true)
            // Outside the open app (past the offline hours too): how many wait, never what (rule 7).
            if (confirm) SignOutDialog(onSignOut = { confirm = false; actions.signOut() }, onCancel = { confirm = false }, list = false)
        },
    )
}

/**
 * The server accepts only a newer app. Nothing else is offered here: no way into the app, and no way around. The update
 * itself (P384); without a release the app can check, today's line with the page's address; without a newer one, so said.
 */
@Composable
private fun UpdateApp(desk: UpdateDesk?) {
    val now by AppUpdate.now.collectAsState()
    val said = desk?.said(now)
    Page(
        content = {
            TopBar()
            Eyebrow("This app")
            Title("Update the app")
            if (said != null) UpdateWordsOf(desk.stepOf(now.step), said) else Notice(StatusKind.BAD, desk?.news?.line ?: UpdateWords.NOT_READY)
        },
        buttons = { if (said != null) UpdateButtons(said, desk) },
    )
}

/**
 * The frame of every Welcome screen: the buttons sit at the bottom when there is room, and the whole page scrolls
 * when there is not (a small phone with large text), so a button is never squeezed or cut off. On a tablet it is
 * one centred column so lines stay readable.
 */
@Composable
private fun Page(content: @Composable ColumnScope.() -> Unit, buttons: @Composable ColumnScope.() -> Unit) {
    BoxWithConstraints(Modifier.fillMaxSize().padding(horizontal = 20.dp, vertical = 12.dp), contentAlignment = Alignment.TopCenter) {
        Column(
            Modifier.widthIn(max = 480.dp).fillMaxWidth().verticalScroll(rememberScrollState()).heightIn(min = maxHeight),
            verticalArrangement = Arrangement.SpaceBetween,
        ) {
            Column(verticalArrangement = Arrangement.spacedBy(13.dp), content = content)
            Column(Modifier.padding(top = 12.dp), verticalArrangement = Arrangement.spacedBy(10.dp), content = buttons)
        }
    }
}

@Composable
private fun Title(text: String, centre: Boolean = false) {
    Text(text, Modifier.fillMaxWidth(), style = MaterialTheme.typography.headlineMedium, color = Look.Ink, textAlign = if (centre) TextAlign.Center else TextAlign.Start)
}

@Composable
private fun Lead(text: String, centre: Boolean = false) {
    Text(text, Modifier.fillMaxWidth(), style = MaterialTheme.typography.bodyLarge, color = Look.Muted, textAlign = if (centre) TextAlign.Center else TextAlign.Start)
}

@Composable
private fun Small(text: String, centre: Boolean = false) {
    Text(text, Modifier.fillMaxWidth(), style = MaterialTheme.typography.bodyMedium, color = Look.Muted, textAlign = if (centre) TextAlign.Center else TextAlign.Start)
}

/** P395: names the account first; the button under it is the only way it starts, and the fingerprint is asked after the tap. */
fun tryKeyWords(account: String) = "This phone made a key for $account, but the app does not know if the login service took it. " +
    "To try this key, tap Sign in with fingerprint."

@Composable
private fun RequestAccess(facts: WelcomeFacts, actions: WelcomeActions, onHelp: () -> Unit) {
    Page(
        content = {
            TopBar(onHelp = onHelp)
            PageMark(R.drawable.ic_key, Modifier.align(Alignment.CenterHorizontally))
            Title(facts.appName, centre = true)
            Lead("Your phone becomes your key.", centre = true)
            RowCard(R.drawable.ic_fingerprint, "Opens with your fingerprint", "No password to remember or share.")
            RowCard(R.drawable.ic_computer, "Opens your computer too", "Scan a code on the screen with this phone.")
            Notice(StatusKind.INFO, "To start you need: this phone, your ID, and a meeting with your project manager.")
            if (!facts.canSignIn) Notice(StatusKind.BAD, SignInFailure.NOT_SET_UP.sentence)
            if (facts.tryKey) Notice(StatusKind.INFO, tryKeyWords(facts.keyFor.orEmpty()))
            facts.busy?.let { Notice(StatusKind.WAIT, it) }
            facts.trouble?.let { Notice(StatusKind.WARN, it) }
        },
        buttons = {
            if (facts.tryKey) MainButton("Sign in with fingerprint", actions.signIn, forward = true, enabled = facts.busy == null)
            // While the offered key signs in, the ways that would start something else are away (as "Ask for a new key").
            val ways = facts.canSignIn && facts.busy == null
            if (ways && facts.tryKey) OutlineButton("Request access", actions.requestAccess)
            else if (ways) MainButton("Request access", actions.requestAccess, forward = true)
            // RK-S3 (the owner, 6 Dec): the full sign-up stays open to people who had a key (the stricter way); the re-key beside it.
            if (ways) OutlineButton("I had the app before", { actions.rekey(null) })
            Small(HAD_THE_APP, centre = true)
            actions.signInBrowser?.let { OutlineButton("Sign in in the browser (test builds)", it) }
        },
    )
}

/** The sign-up's form (P82): mail, mobile, name as on the ID, a face photo, and the confirmation with the fingerprint. */
@Composable
private fun SignUpForm(facts: WelcomeFacts, actions: WelcomeActions) {
    // What the person types and the photo stay in memory only: never written with the screen's saved state.
    var email by remember { mutableStateOf("") }
    var mobile by remember { mutableStateOf("") }
    var first by remember { mutableStateOf("") }
    var surname by remember { mutableStateOf("") }
    var photo by remember { mutableStateOf<String?>(null) }
    BackHandler(onBack = actions.closeForm)
    Page(
        content = {
            TopBar(onBack = actions.closeForm)
            Eyebrow("Request access")
            Title("Who you are")
            Lead("Your project manager checks these against your ID when you meet.")
            Field("Work mail address", email, { email = it }, facts.problems["email"], KeyboardType.Email)
            Field("Mobile number", mobile, { mobile = it }, facts.problems["mobile"], KeyboardType.Phone)
            Field("First name, as on your ID", first, { first = it }, facts.problems["first_name"], hint = Signup.NAME_HINT)
            Field("Surname, as on your ID (if you have one)", surname, { surname = it }, facts.problems["surname"], hint = Signup.NAME_HINT)
            if (photo == null) RowCard(R.drawable.ic_person, "Photo of your face", "Only your project manager sees it, and it is deleted after the check.")
            else RowCard(R.drawable.ic_person, "Photo of your face", "Taken. Only your project manager sees it.", pill = StatusKind.OK to "Taken")
            facts.problems["photo"]?.let { Notice(StatusKind.WARN, it) }
            OutlineButton(if (photo == null) "Open the camera" else "Take it again", { actions.takePhoto { taken -> if (taken != null) photo = taken } })
            Notice(StatusKind.INFO, Signup.CONFIRMATION)
            facts.busy?.let { Notice(StatusKind.WAIT, it) }
            facts.trouble?.let { Notice(StatusKind.WARN, it) }
        },
        buttons = {
            MainButton(CONFIRM_AND_SEND, { actions.send(SignupForm(email, mobile, first, surname, photo)) }, forward = true, enabled = facts.busy == null)
        },
    )
}

/** Under "I had the app before" (P172). */
const val HAD_THE_APP = "New phone, or your key was lost? Prove it's you with your face instead. Your old key is removed when the new one is made."

/** The re-key's form (P172): mail, mobile, why, and the confirmation with the fingerprint. */
@Composable
private fun ReKeyForm(rekey: Welcome.ReKey, facts: WelcomeFacts, actions: WelcomeActions) {
    // In memory only, as the sign-up's form.
    var email by remember { mutableStateOf("") }
    var mobile by remember { mutableStateOf("") }
    var reason by remember(rekey.preset) { mutableStateOf(rekey.preset) }
    BackHandler(onBack = actions.closeForm)
    Page(
        content = {
            TopBar(onBack = actions.closeForm)
            Eyebrow("New key")
            Title("Prove it's you")
            Lead("For people who had the app before. Enter the mail address and mobile number on your record. Then you take a face check, and your project manager confirms.")
            Field("Work mail address", email, { email = it }, facts.problems["email"], KeyboardType.Email)
            Field("Mobile number", mobile, { mobile = it }, facts.problems["mobile"], KeyboardType.Phone)
            Text("Why you need a new key", Modifier.fillMaxWidth(), style = MaterialTheme.typography.titleMedium, color = Look.Ink)
            for (each in RekeyReason.entries) Choice(each.words, reason == each, { reason = each })
            facts.problems["reason"]?.let { Notice(StatusKind.WARN, it) }
            Notice(StatusKind.INFO, Signup.CONFIRMATION)
            facts.busy?.let { Notice(StatusKind.WAIT, it) }
            facts.trouble?.let { Notice(StatusKind.WARN, it) }
        },
        buttons = {
            MainButton(CONFIRM_AND_SEND, { actions.sendRekey(RekeyForm(email, mobile, reason)) }, forward = true, enabled = facts.busy == null)
        },
    )
}

@Composable
private fun Field(label: String, value: String, onChange: (String) -> Unit, problem: String?, keyboard: KeyboardType = KeyboardType.Text, hint: String? = null) {
    OutlinedTextField(
        value, onChange, Modifier.fillMaxWidth(), label = { Text(label) }, singleLine = true, isError = problem != null,
        // N20: the field's hint shows until a problem takes its place.
        supportingText = (problem ?: hint)?.let { { Text(it) } }, keyboardOptions = KeyboardOptions(keyboardType = keyboard),
        textStyle = MaterialTheme.typography.bodyLarge, shape = RoundedCornerShape(Look.Corner),
    )
}

/** A request this phone sent (P82): its state in plain words, the check code while it waits, and asking again. */
@Composable
private fun Asked(asked: Welcome.Asked, facts: WelcomeFacts, actions: WelcomeActions, onHelp: () -> Unit) {
    var confirm by rememberSaveable { mutableStateOf(false) }
    val record = asked.signup
    val closed = record.state.closed
    val faceNeeded = record.rekey && record.state == SignupState.FACE_NEEDED
    // SU15: asked again only while this screen is open and in front.
    val lifecycle = androidx.lifecycle.compose.LocalLifecycleOwner.current.lifecycle
    val gap by rememberUpdatedState(facts.pollMs)
    val check by rememberUpdatedState(actions.checkAgain)
    // Started again when asking begins or ends (a re-key waits for the person while its face check is open, RK14).
    LaunchedEffect(record.signupId, closed, facts.pollMs == null) {
        while (!closed) {
            val wait = gap ?: break // nothing to ask (the stand-in, a refusal that ends it)
            if (lifecycle.currentState.isAtLeast(androidx.lifecycle.Lifecycle.State.RESUMED)) check()
            // b57: the gap +-20 % (core PollSpread), so phones that sent their requests together do not ask together.
            delay(com.example.erp.core.PollSpread.of(wait, kotlin.random.Random.nextDouble()))
        }
    }
    Page(
        content = {
            TopBar(onHelp = onHelp)
            Eyebrow(if (record.rekey) "New key" else "Access request")
            Title(
                when {
                    closed -> "Request closed"
                    faceNeeded -> "Prove it's you"
                    else -> "Request sent"
                },
            )
            val code = record.checkCode
            if (record.state == SignupState.PENDING_IDENTITY && code != null) {
                Small("Show this code to your project manager", centre = true)
                Text(
                    code.chunked(3).joinToString(" "), Modifier.fillMaxWidth().keyField().semantics { contentDescription = "Check code ${code.toList().joinToString(" ")}" },
                    style = MaterialTheme.typography.displayMedium, color = Look.Ink, textAlign = TextAlign.Center,
                )
            }
            Notice(
                when (record.state) {
                    SignupState.REFUSED -> StatusKind.BAD
                    SignupState.EXPIRED, SignupState.ENROLLED -> StatusKind.WARN
                    else -> StatusKind.WAIT
                },
                asked.words,
            )
            if (!closed) Small("Open until ${Format.dateTime(LocalDateTime.ofInstant(record.expiresAt, ZoneId.systemDefault()), facts.now)}." + if (faceNeeded) "" else " The app asks again by itself while this screen is open.")
            if (facts.tryKey) Notice(StatusKind.INFO, tryKeyWords(facts.keyFor.orEmpty()))
            facts.busy?.let { Notice(StatusKind.WAIT, it) }
            facts.trouble?.let { Notice(StatusKind.NONE, it) }
        },
        buttons = {
            if (facts.tryKey && !confirm) MainButton("Sign in with fingerprint", actions.signIn, forward = true, enabled = facts.busy == null)
            when {
                closed -> MainButton("Ask again", actions.startAgain, forward = true)
                confirm -> {
                    Notice(
                        StatusKind.WARN,
                        if (record.rekey) "Start again? This request is forgotten on this phone, and you take the face check again on a new request."
                        else "Start again? This request is forgotten on this phone, and you meet your project manager again with a new code.",
                    )
                    OutlineButton("Yes, start again", { confirm = false; actions.startAgain() }, danger = true)
                    MainButton("Keep my request", { confirm = false })
                }
                faceNeeded -> {
                    if (facts.photosWaiting) MainButton("Send the photos again", actions.sendPhotosAgain, enabled = facts.busy == null)
                    // RK11: not again today once the server said too many.
                    else if (!facts.faceLocked) MainButton("Take the face check", actions.faceCheck, forward = true, enabled = facts.busy == null)
                    OutlineButton("Check now", actions.checkAgain)
                    OutlineButton("Start again", { confirm = true }, danger = true)
                }
                else -> {
                    if (facts.tryKey) OutlineButton("Check now", actions.checkAgain) else MainButton("Check now", actions.checkAgain)
                    OutlineButton("Start again", { confirm = true }, danger = true)
                }
            }
        },
    )
}

private const val TAP_MAKE_MY_KEY = "1. Tap \"Make my key\" below."

/** Approved: the app makes its sign-in key on the invitation (P82 enrolment). */
@Composable
private fun MakeAppKey(facts: WelcomeFacts, actions: WelcomeActions, onHelp: () -> Unit) {
    Page(
        content = {
            TopBar(onHelp = onHelp)
            Eyebrow("Approved")
            Title("Make your sign-in key")
            Lead(TAP_MAKE_MY_KEY)
            // Twice: once for the key, once to sign in with it (SignUp.kt, KeyFlow.Step.Enrolled).
            Lead("2. Your phone's fingerprint box will then pop up. Confirm with your finger. It opens a second time to sign you in.")
            Small("Your key stays inside this phone and never leaves it.")
            facts.keyFor?.let { Small("The key is for $it.") }
            facts.erases?.let { Notice(StatusKind.WARN, "This phone holds the work of $it. The new key is for ${facts.keyFor ?: "another account"}. Making this key erases everything of $it on this phone, also anything not sent yet. Go on only if that is right.") }
            facts.busy?.let { Notice(StatusKind.WAIT, it) }
            facts.trouble?.let { Notice(StatusKind.WARN, it) }
        },
        buttons = { MainButton("Make my key", actions.makeAppKey, forward = true, enabled = facts.busy == null) },
    )
}

@Composable
private fun MakeKey(facts: WelcomeFacts, actions: WelcomeActions, onHelp: () -> Unit) {
    Page(
        content = {
            TopBar(onHelp = onHelp)
            Eyebrow("This phone")
            Title("Make your key")
            if (facts.keyProblem == null) { // else no button is shown: the notice below says why
                Lead(TAP_MAKE_MY_KEY)
                Lead("2. Your phone's fingerprint box will then pop up. Confirm once with your finger.")
            }
            RowCard(R.drawable.ic_lock, "Stays in this phone", "It cannot be copied, backed up or moved.")
            if (facts.standIn) Notice(StatusKind.INFO, "Test build without the company system: nobody signs in, and everything inside is made up.")
            else if (facts.account.isNotBlank()) Small("Signed in as ${facts.account}.")
            if (facts.keyProblem != null) Notice(StatusKind.BAD, "This phone cannot protect a key: ${facts.keyProblem} No key was made.")
            else if (facts.trouble != null) Notice(StatusKind.WARN, facts.trouble)
        },
        buttons = { if (facts.keyProblem == null) MainButton("Make my key", actions.makeKey, forward = true) },
    )
}

@Composable
private fun Unlock(facts: WelcomeFacts, actions: WelcomeActions, onHelp: () -> Unit) {
    var confirm by remember { mutableStateOf(false) }
    LaunchedEffect(facts.offered) { if (!facts.offered) confirm = false } // a later offer never opens with an old question
    Page(
        content = {
            TopBar(onHelp = onHelp)
            Title("Welcome back", centre = true)
            Lead("Tap \"Open with fingerprint\" below. Your phone's fingerprint box will then pop up.", centre = true)
            if (facts.triesLeft != null) {
                val tries = if (facts.triesLeft == 1) "1 try left" else "${facts.triesLeft} tries left"
                Notice(StatusKind.WARN, "Not recognised. $tries. Dry your finger and the sensor. After 5 misses in a row the key is erased.")
            }
            if (facts.trouble != null) Notice(StatusKind.WARN, facts.trouble)
            if (facts.offlineHours != null) {
                Notice(StatusKind.NONE, "No connection. What can be saved on this phone is sent by itself when you are back online. The app opens without a connection for ${facts.offlineHours} more hours.")
            }
        },
        buttons = {
            MainButton("Open with fingerprint", actions.unlock)
            if (facts.offered) OutlineButton(SET_UP_AGAIN, { confirm = true }, danger = true)
            if (facts.account.isNotBlank()) Small("Not you? This phone's key belongs to ${facts.account}.", centre = true)
        },
    )
    // Gone with the offer: a key store that answers meanwhile closes the question.
    if (confirm && facts.offered) AppAlertDialog(
        onDismissRequest = { confirm = false },
        text = {
            // A window of its own: no tap through another app's window (as [EraseScreen]).
            val window = (androidx.compose.ui.platform.LocalView.current.parent as? androidx.compose.ui.window.DialogWindowProvider)?.window
            androidx.compose.runtime.SideEffect { window?.decorView?.filterTouchesWhenObscured = true }
            Text(SET_UP_AGAIN_WARNING, style = MaterialTheme.typography.bodyLarge, color = Look.Ink)
        },
        confirmButton = { SmallAction(SET_UP_AGAIN, { confirm = false; actions.setUpAgain() }, danger = true) },
        dismissButton = { SmallAction("Cancel", { confirm = false }) },
    )
}

/** The way out of the lock page while the lock's key is still not found after a restart, and its warning. */
internal const val SET_UP_AGAIN = "Set up again"
internal const val SET_UP_AGAIN_WARNING = "Setting up again loses unsent work."

/** The button of the access request and of the request for a new key. */
internal const val CONFIRM_AND_SEND = "Confirm with fingerprint and send"

const val KEY_GONE_LEAD = "What you already sent is safe in the company system. To use the app on this phone again, ask for a new key."
const val KEY_GONE_OLD_KEY = "To use a new phone, show your face to the camera and your manager will confirm."

@Composable
private fun KeyGone(gone: Welcome.KeyGone, facts: WelcomeFacts, actions: WelcomeActions, onHelp: () -> Unit) {
    Page(
        content = {
            TopBar(onHelp = onHelp)
            Eyebrow("This phone")
            Title("Your key is gone")
            if (gone.why.sentence.isNotEmpty()) Notice(StatusKind.BAD, gone.why.sentence) // none after the person's own "Set up again"
            // The re-key only when a sign-in key was enrolled: before that the account had no key, and the server
            // re-keys only a person who had one.
            Lead(KEY_GONE_LEAD + if (facts.oldKey) " $KEY_GONE_OLD_KEY" else "")
        },
        buttons = {
            if (facts.oldKey) {
                MainButton("Prove it's you with your face", { actions.rekey(RekeyReason.of(gone.why)) }, forward = true)
                OutlineButton("Ask for a new key", actions.requestAgain)
            } else {
                MainButton("Ask for a new key", actions.requestAgain, forward = true)
            }
        },
    )
}

@Composable
private fun HowItWorks(onBack: () -> Unit) {
    Page(
        content = {
            TopBar(onBack = onBack)
            Title("How it works")
            Lead("Five steps, once per phone.")
            RowCard(R.drawable.ic_phone, "1. Phone check", "The app checks the fingerprint sensor and the secure chip.")
            RowCard(R.drawable.ic_fingerprint, "2. Only your fingerprints", "Nobody else's fingerprint may be saved on this phone.")
            RowCard(R.drawable.ic_person, "3. Request access", "You send your mail address, mobile number, name and a photo of your face.")
            RowCard(R.drawable.ic_shield, "4. Two approvals", "Your project manager meets you with your ID and types in your code, then an admin approves.")
            RowCard(R.drawable.ic_key, "5. Your key", "The app makes the key in this phone, and one touch signs you in.")
            Notice(StatusKind.INFO, "Keeping the key: use the app at least once every 7 days. 5 misses in a row erase the key. Adding a new fingerprint to the phone destroys it.")
        },
        buttons = { MainButton("Back", onBack) },
    )
}
