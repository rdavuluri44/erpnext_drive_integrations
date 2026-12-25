package com.example.erp.app

import android.app.KeyguardManager
import android.content.Intent
import android.os.Bundle
import android.os.Handler
import android.os.Looper
import android.os.SystemClock
import android.view.WindowManager
import androidx.activity.ComponentActivity
import androidx.activity.compose.BackHandler
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.compose.foundation.background
import androidx.compose.foundation.isSystemInDarkTheme
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.safeDrawingPadding
import androidx.compose.ui.res.painterResource
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.border
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.RowScope
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.OutlinedButton
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.unit.sp
import com.example.erp.core.Snoozes
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import com.example.erp.core.Alerts
import com.example.erp.core.Palettes
import com.example.erp.core.Slot
import java.lang.ref.WeakReference

/**
 * The full page over a locked screen when an approval rings, as in the earlier app (the look of an incoming
 * call): the app's mark, the alert's fixed words, and large buttons.
 *
 * It shows nothing private and decides nothing: nothing is done on the lock screen. "Open" (and, in the test build's
 * stand-in only, "Approve", "Reject" and "Delegate") are ways in: each asks the phone to unlock and then opens the app, whose own fingerprint lock comes before any
 * detail, and the person sees the thing before deciding and signs the decision there. In a test build "Remind me in
 * 2 hours" (the set hours, B47) stops the ringing and brings it back, every so many hours, until nothing waits; a real
 * build offers "Stop", which only stops the ringing (the alert stays in the list).
 */
class RingActivity : ComponentActivity() {
    private var words by mutableStateOf("")
    private var item by mutableStateOf<String?>(null)
    private var about: com.example.erp.core.About? = null
    private var test by mutableStateOf(false)

    /** b132: after "Remind me": the line "Will ring again at 15:40" shown for three seconds, then the page closes. */
    private var ringsAgain by mutableStateOf<String?>(null)

    /**
     * The page can appear over what the person is doing. A tap that was on its way to the other app is not taken as
     * a choice: the buttons answer only after the page has been there for a moment.
     */
    private var shownAt = 0L
    private fun settled() = SystemClock.elapsedRealtime() - shownAt >= SETTLE_MS
    private val slot get() = Slot.entries.find { it.name == intent.getStringExtra(AlertCenter.SLOT) } ?: Slot.DECIDE

    /** The words come from this app's own alert (the page cannot be started by another app). */
    private fun read() {
        words = intent.getStringExtra(AlertCenter.WORDS)?.takeIf { it.isNotEmpty() } ?: Alerts.waitingWords(1)
        item = intent.getStringExtra(AlertCenter.ITEM)
        about = com.example.erp.core.About.of(intent.getStringExtra(AlertCenter.ABOUT))
        test = intent.getBooleanExtra(AlertCenter.TEST, false)
        ringsAgain = null
        shownAt = SystemClock.elapsedRealtime()
        // The page ends with the ringing, so a phone in a pocket does not stay lit. The quiet entry stays in the list.
        timer.removeCallbacks(end)
        timer.postDelayed(end, AlertCenter.RING_MS)
    }

    private val timer = Handler(Looper.getMainLooper())
    private val end = Runnable { finish() }

    override fun onDestroy() {
        timer.removeCallbacks(end)
        if (showing.get() === this) showing.clear()
        super.onDestroy()
    }

    companion object {
        private const val UNLOCK_MS = 120_000L
        private const val SETTLE_MS = 700L
        private const val CONFIRM_MS = 3_000L
        private var showing = WeakReference<RingActivity>(null)

        /** The alert of [slot] is gone (decided elsewhere; null: every alert, as after a lost key): its page goes too, but not the phone's own test's (P382). */
        fun close(slot: Slot?) {
            val page = showing.get() ?: return
            page.runOnUiThread { if (slot == null || !page.test && page.slot == slot) page.finish() }
        }
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        enableEdgeToEdge()
        setShowWhenLocked(true)
        setTurnScreenOn(true)
        // No screenshots and a blank card in the app switcher, as for the app itself (MD, 1 Dec: blocked everywhere).
        if (!BuildConfig.DEBUG) window.setFlags(WindowManager.LayoutParams.FLAG_SECURE, WindowManager.LayoutParams.FLAG_SECURE)
        window.addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON) // for the 30 seconds of ringing only: see read()
        showing = WeakReference(this)
        read()
        // b132: the Outdoor look the person switched on by hand holds here too (the light sensor is not read on the lock screen).
        val outdoor = getSharedPreferences("display", MODE_PRIVATE).getBoolean("outdoor-forced", false)
        setContent {
            // P317: the text size picked on Display, as in the app itself.
            val textSize = keptTextSize(this)
            ErpTheme(Palettes.pick(phoneIsDark = isSystemInDarkTheme(), outdoor = outdoor), textSize) {
                BackHandler(onBack = ::stop) // Back only stops the ringing; the alert stays in the list
                Box(Modifier.fillMaxSize().background(Look.VaultBottom)) {
                    RingPage(
                        // The shortcuts belong to the stand-in only; the real Inbox opens the thing at its detail view.
                        words, oneThing = item != null && AlertCenter.standInShortcuts(), test = test, onOpen = { if (settled()) open(InboxJump.Start.ITEM) }, onReject = { if (settled()) open(InboxJump.Start.REJECT) },
                        onDelegate = { if (settled()) open(InboxJump.Start.DELEGATE) }, onRemind = { if (settled()) remind() }, ringsAgain = ringsAgain,
                        // b132 (review): a thing whose two reminders rang reads "Stop", not a third "Remind me".
                        remind = AlertCenter.remindOffered() && (if (item == null) AlertCenter.listMayRemind(this@RingActivity) else AlertCenter.mayRemind(this@RingActivity, item)),
                    )
                }
            }
        }
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        // P382: a real approval's page stays in front of the phone's own test, which rings on in its own entry.
        if (!test && intent.getBooleanExtra(AlertCenter.TEST, false)) return
        setIntent(intent)
        read() // a newer alert replaces the page
    }

    private fun stop() {
        silence()
        finish()
    }

    /** P382: the phone's own test stops only its own ring, never a real approval's. */
    private fun silence() = if (test) AlertCenter.stopTest(this) else AlertCenter.stopRing(this, slot)

    private fun remind() {
        // A test is not something to be reminded of; where reminders are switched off the button only stops the ringing.
        if (test || !AlertCenter.remindOffered() || ringsAgain != null) return stop()
        // b129: one thing rang: it is reminded of on its own, and its reminder opens it; several: the list's reminder.
        // b132: a thing that had its two reminders is not reminded of again (the list's reminder is not set for it either):
        // the ringing stops and it waits in Inbox as overdue.
        val may = if (item == null) AlertCenter.listMayRemind(this) else AlertCenter.mayRemind(this, item)
        if (!may || !AlertCenter.remindLater(this, slot, asked = true, item = item, about = about)) return stop()
        // b132: the designer's three-second confirmation (only when a reminder was set), then the page closes by itself.
        val now = java.time.LocalDateTime.now()
        ringsAgain = Snoozes.willRingAgain(now.plusSeconds(AlertCenter.remindMs() / 1000), now)
        timer.removeCallbacks(end)
        timer.postDelayed(end, CONFIRM_MS)
    }

    /** Where a tap on this page leads: the app, at this alert's one thing and its sort, with the app's own word. */
    internal fun openIntent(start: InboxJump.Start): Intent = AlertCenter.openApp(this, slot, item, start, about)

    private fun open(start: InboxJump.Start) {
        silence()
        val keyguard = getSystemService(KeyguardManager::class.java)
        val go = {
            startActivity(openIntent(start))
            finish()
        }
        if (keyguard.isKeyguardLocked) {
            // Unlocking the phone may take longer than the ringing: the page waits for it, but not without end.
            timer.removeCallbacks(end)
            timer.postDelayed(end, UNLOCK_MS)
            keyguard.requestDismissKeyguard(this, object : KeyguardManager.KeyguardDismissCallback() {
                override fun onDismissSucceeded() = go()
                override fun onDismissCancelled() = finish()
                override fun onDismissError() = finish()
            })
        } else {
            go()
        }
    }
}

/**
 * The page itself, apart from the phone, so it can be drawn and measured in a test. b132: the designer's H7: the vault's
 * gradient as the canvas, a small plain bell (32 dp, P386), the fixed words (24 sp), one quiet line, and at the foot
 * "Open it" (56 dp, the vault's button) and "Remind me in 2 hours" (56 dp, outlined in the vault's words). After
 * "Remind me" ([ringsAgain] set) the buttons give way to one pill, "Will ring again at 15:40", for three seconds.
 */
@Composable
fun RingPage(
    words: String, oneThing: Boolean = false, test: Boolean = false, onOpen: () -> Unit, onReject: () -> Unit = {}, onDelegate: () -> Unit = {}, onRemind: () -> Unit,
    remindHours: Int = SettingsInUse.now.remindHours, remind: Boolean = AlertCenter.remindOffered(), ringsAgain: String? = null,
) {
    val gradient = Brush.verticalGradient(listOf(Look.VaultTop, Look.VaultBottom))
    BoxWithConstraints(Modifier.fillMaxSize().background(gradient).border(Look.LineWidth, Look.VaultLine).safeDrawingPadding().padding(horizontal = 16.dp, vertical = 20.dp), contentAlignment = Alignment.TopCenter) {
        // The buttons sit at the bottom when there is room; with large text the whole page scrolls instead.
        Column(
            Modifier.widthIn(max = 480.dp).fillMaxWidth().verticalScroll(rememberScrollState()).heightIn(min = maxHeight),
            verticalArrangement = Arrangement.SpaceBetween,
            horizontalAlignment = Alignment.CenterHorizontally,
        ) {
            Column(Modifier.padding(top = 32.dp), verticalArrangement = Arrangement.spacedBy(16.dp), horizontalAlignment = Alignment.CenterHorizontally) {
                Icon(painterResource(R.drawable.ic_bell_ring), contentDescription = null, modifier = Modifier.size(32.dp), tint = Look.OnVault) // P386: small and plain, no button
                Text(words, Modifier.fillMaxWidth(), style = MaterialTheme.typography.headlineMedium, color = Look.OnVault, textAlign = TextAlign.Center)
                val how = if (oneThing) "Approve, Reject and Delegate open it in the app, behind its lock. You see it before you decide." else "Open the app to see it, behind its lock."
                Text(how, Modifier.fillMaxWidth(), style = MaterialTheme.typography.bodyMedium, color = Look.OnVaultMuted, textAlign = TextAlign.Center)
            }
            if (ringsAgain != null) {
                // b132: the three-second confirmation: the bell and the time, in the vault's chip colours.
                Box(Modifier.padding(top = 24.dp).background(Look.VaultChip, RoundedCornerShape(20.dp)).border(Look.LineWidth, Look.OnVaultChip, RoundedCornerShape(20.dp)).padding(18.dp)) {
                    Row(horizontalArrangement = Arrangement.spacedBy(10.dp), verticalAlignment = Alignment.CenterVertically) {
                        Icon(painterResource(R.drawable.ic_bell_ring), contentDescription = null, modifier = Modifier.size(24.dp), tint = Look.OnVaultChip)
                        Text(ringsAgain, style = MaterialTheme.typography.titleMedium, color = Look.OnVaultChip)
                    }
                }
            } else {
                Column(Modifier.padding(top = 24.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) {
                    // Several things waiting: the page cannot know which one is meant, so it only leads to the list.
                    if (oneThing) {
                        VaultButton("Approve", onOpen, filled = true)
                        VaultButton("Reject", onReject)
                        VaultButton("Delegate", onDelegate)
                    } else {
                        VaultButton("Open it", onOpen, filled = true)
                    }
                    // b129: a test build waits minutes and says so ("Remind in 2 minutes (test)"); a real build's words stay.
                    VaultButton(if (test || !remind) "Stop" else AlertCenter.remindLabel(remindHours), onRemind, icon = if (test || !remind) null else R.drawable.ic_bell_ring)
                }
            }
        }
    }
}

/** A 56 dp capsule on the vault: [filled] in the vault's button colours, else outlined in the vault's words. */
@Composable
private fun VaultButton(label: String, onClick: () -> Unit, filled: Boolean = false, icon: Int? = null) {
    val shape = RoundedCornerShape(50)
    val inside: @Composable RowScope.() -> Unit = {
        if (icon != null) Icon(painterResource(icon), contentDescription = null, modifier = Modifier.padding(end = 8.dp).size(with(LocalDensity.current) { 20.sp.toDp() }))
        Text(label, style = MaterialTheme.typography.labelLarge)
    }
    if (filled) Button(onClick, Modifier.fillMaxWidth().heightIn(min = Look.Touch), shape = shape, colors = ButtonDefaults.buttonColors(containerColor = Look.VaultAction, contentColor = Look.OnVaultAction), content = inside)
    else OutlinedButton(onClick, Modifier.fillMaxWidth().heightIn(min = Look.Touch), shape = shape, border = BorderStroke(if (Look.LineWidth > 1.dp) 2.dp else 1.5.dp, Look.OnVaultMuted), colors = ButtonDefaults.outlinedButtonColors(contentColor = Look.OnVault), content = inside)
}
