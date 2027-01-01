package com.example.erp.app

import android.Manifest
import android.annotation.SuppressLint
import android.app.ActivityManager
import android.app.AlarmManager
import android.app.Application
import android.app.KeyguardManager
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.media.AudioAttributes
import android.media.AudioManager
import android.media.RingtoneManager
import android.os.Build
import android.os.PowerManager
import android.os.SystemClock
import android.provider.Settings
import androidx.core.app.NotificationCompat
import androidx.core.app.NotificationManagerCompat
import androidx.core.content.ContextCompat
import androidx.core.content.edit
import com.example.erp.core.About
import com.example.erp.core.AlertAction
import com.example.erp.core.AlertState
import com.example.erp.core.Alerts
import com.example.erp.core.Lead
import com.example.erp.core.Maker
import com.example.erp.core.Slot
import com.example.erp.core.Strength
import com.google.firebase.FirebaseApp
import com.google.firebase.FirebaseOptions
import com.google.firebase.messaging.FirebaseMessaging
import com.google.firebase.messaging.FirebaseMessagingService
import com.google.firebase.messaging.RemoteMessage

/** The kinds of alert the person can switch in the phone's own settings. The app keeps no second set of switches. */
enum class AlertKind(val id: String, val title: String, val text: String, val importance: Int, val rings: Boolean = false) {
    APPROVALS("approvals", "Approvals: ringing", "Something waits for your decision. Rings and shows a full page.", NotificationManager.IMPORTANCE_HIGH, rings = true),
    APPROVALS_LIST("approvals-list", "Approvals: in the list", "Stays in the list after the ringing stops. No sound.", NotificationManager.IMPORTANCE_LOW),
    REJECTED("rejected", "Rejected", "Something you sent was rejected. Normal sound.", NotificationManager.IMPORTANCE_DEFAULT),
    WORK("work", "Tasks", "Work given to you, or overdue. Normal sound.", NotificationManager.IMPORTANCE_DEFAULT),
    CHAT("chat", "Chat", "A message for you. Normal sound.", NotificationManager.IMPORTANCE_DEFAULT),
    /** P149: the mail sender says `normal` or `silent` for each mail, so this kind can sound; a quiet mail is shown silently. */
    MAIL("mail-sound", "Mail", "New mail. Normal sound, or no sound for a quiet one.", NotificationManager.IMPORTANCE_DEFAULT),
    NOTICES("notices", "Notices", "Information. No sound.", NotificationManager.IMPORTANCE_LOW),
}

/** What can be done about blocked alerts. */
enum class Fix(val label: String) {
    ALLOW("Allow alerts"),
    APP_SETTING("Open the phone's setting"),
    KIND_SETTING("Open the phone's setting"),
    FULL_PAGE("Allow the full page"),
    ON_TOP("Allow it over other apps"),

    /** The phone's own page for this app (battery, autostart), else the battery list, else Settings (b11). */
    BATTERY("Open this app's settings"),
}

/** Whether alerts can show on this phone. [blocked] says why not in plain words, with the one thing that fixes it. */
data class AlertsView(
    val blocked: String? = null,
    val fix: Fix? = null,
    /** False on a phone (Android 14 and newer) where the person has not allowed the full page over the locked screen. */
    val fullPage: Boolean = true,
    /**
     * The full page while the phone is in use: true when the person allowed this app to open over other apps, false
     * when not yet, null on a phone that does not have that setting. Without it an approval comes as a banner then.
     */
    val onTop: Boolean? = true,
    /** False when this build was made without the values for Google's messaging: it can show alerts, but receives none. */
    val connected: Boolean = false,
    /** The address Google delivers this phone's alerts to. Shown in test builds only, for one test signal from the owner. */
    val address: String? = null,
    /**
     * Whether the server took this phone for the signed-in person's alerts (`register_device`, Account); null when
     * nobody is signed in. Never the address itself.
     */
    val registered: Boolean? = null,
    /** The phone's maker, for the steps that keep its battery rules from stopping alerts of a closed app. */
    val maker: Maker = Maker.OTHER,
    /** Whether Android's battery optimisation leaves this app alone (`isIgnoringBatteryOptimizations`). */
    val batteryFree: Boolean = false,
    /** The part whose button opened none of its settings pages: the screen says, under it, where to go by hand. */
    val noPage: Fix? = null,
    /** Google gave this phone no delivery address: alerts cannot reach it (no Google Play services, or it failed). */
    val noAddress: Boolean = false,
    /** P382: whether the phone allows this app's alerts (Android 13 and newer ask; earlier: always). */
    val allowed: Boolean = true,
    /** P382: the kind "Approvals: ringing" is on but set to silent in the phone's settings. */
    val approvalsSilent: Boolean = false,
)

/**
 * Everything the app does with an alert on the phone. A signal comes in ([receive]), the rule in
 * [Alerts.handle] says what to show, and this shows or removes it. It works while the app is locked or closed and
 * touches nothing that is locked away: what it shows are the rule's fixed words, and what it remembers are short
 * fingerprints, never a reference or any content.
 *
 * A ringing alert is two entries, as in the earlier app: one that rings and opens the full page over a locked
 * screen and stops after [RING_MS], and a quiet one that stays in the list so the alert is not lost.
 */
object AlertCenter {
    const val OPEN_PLACE = "open-place"
    const val WORDS = "words"
    const val SLOT = "slot"
    const val ACTION_SHOW = "com.example.erp.app.ALERT_SHOW"
    const val ACTION_STOP = "com.example.erp.app.ALERT_STOP"

    /** P382: the phone's own test stops only its own ring. */
    const val ACTION_STOP_TEST = "com.example.erp.app.ALERT_STOP_TEST"
    const val ACTION_REMIND = "com.example.erp.app.ALERT_REMIND"
    const val ACTION_REMIND_DUE = "com.example.erp.app.ALERT_REMIND_DUE"

    /** b129: one thing's own reminder came due; its mark is the intent's data (one alarm per mark). */
    const val ACTION_SNOOZE_DUE = "com.example.erp.app.ALERT_SNOOZE_DUE"
    private const val SNOOZE_SCHEME = "snooze"
    const val OPEN_ITEM = "open-item"
    const val OPEN_START = "open-start"
    const val ITEM = "item"
    const val ABOUT = "about"
    private const val OPEN_ABOUT = "open-about"
    const val TEST = "test"
    const val RING_MS = 30_000L

    /** The alerts of a decision or of work, on which `bootstrap` `granted` is read again (contract round 6). */
    val REGRANT_KINDS = setOf("approval", "verify", "approve_on_phone", "returned", "given", "overdue")

    /**
     * "Remind me later": the person cannot choose, and it rings at every hour of the day (the developer's decision of
     * 28 November 2026). How many hours is a setting (B47, 2 by default). Test builds wait that many minutes instead,
     * so the repeat can be tried.
     */
    fun remindMs(hours: Int = SettingsInUse.now.remindHours): Long = if (BuildConfig.DEBUG) hours * 60_000L else hours * 60 * 60_000L

    /** A test build waits minutes, not hours ([remindMs]): its buttons and notes say so (walk F8). */
    fun remindShort(hours: Int = SettingsInUse.now.remindHours): String = if (BuildConfig.DEBUG) "Remind in ${minutes(hours)} (test)" else Alerts.remindShort(hours)

    /** The ring page's button: a test build says it waits minutes ("Remind in 2 minutes (test)"); a real build's words stay. */
    fun remindLabel(hours: Int = SettingsInUse.now.remindHours): String = if (BuildConfig.DEBUG) remindShort(hours) else Alerts.remindLabel(hours)

    fun remindNote(hours: Int): String = Alerts.remindNote(hours) + if (BuildConfig.DEBUG) " Test build: it comes back after ${minutes(hours)}." else ""

    private fun minutes(hours: Int) = if (hours == 1) "1 minute" else "$hours minutes"
    private const val REMIND_AT = "remind-at"
    private const val REMIND_ASKED = "remind-asked"
    /** b132 (review): how often the list's reminder was set, and for which set of waiting things. */
    private const val REMIND_TIMES = "remind-times"
    private const val REMIND_SET = "remind-set"
    private const val SNOOZES = "snoozes"

    /** b129: the one thing the approvals' ringing entry rings for now ("" for several, or none). */
    private const val RINGING = "ringing-item"
    private const val TOKEN = "token"
    private const val PAGE_AT = "page-at"
    private const val PAGE_GAP_MS = 60_000L
    private const val OPEN_TOKEN = "open-token"
    private const val PREFS = "alerts"
    internal const val OLD_MAIL_KIND = "mail"
    private const val FIELD = "signal:"
    private const val FLAGS = PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT
    private const val ARRIVED = "arrived"
    private const val LISTED = "listed"

    /**
     * P321: the last list read, each entry "mark=seq" ([Alerts.kept]) or the mark alone (no time known; also every entry an
     * earlier version kept). One value, so a removal, a sign-out and "Remove all alerts" take mark and time together.
     */
    private fun lastList(prefs: android.content.SharedPreferences): Map<String, Long?> =
        prefs.getStringSet(LISTED, emptySet()).orEmpty().associate { it.substringBefore('=') to it.substringAfter('=', "").toLongOrNull() }

    private fun keepListed(prefs: android.content.SharedPreferences, listed: Map<String, Long?>) =
        prefs.edit(commit = true) { putStringSet(LISTED, listed.map { (mark, seq) -> if (seq == null) mark else "$mark=$seq" }.toSet()) }

    /** P321: the site's time zone changed: the kept times are the old clock's, so they go; the marks stay (never a second ring). */
    @Synchronized
    fun forgetTimes(context: Context) {
        val prefs = context.getSharedPreferences(PREFS, Context.MODE_PRIVATE)
        if (prefs.contains(LISTED)) keepListed(prefs, lastList(prefs).mapValues { null })
    }

    /** A1: the phone's number for the quiet backup alert of the background check ([checked]). */
    const val MISSED_ID = 300

    private fun kind(slot: Slot) = when (slot) {
        Slot.DECIDE -> AlertKind.APPROVALS_LIST
        Slot.REJECTED -> AlertKind.REJECTED
        Slot.MESSAGE -> AlertKind.CHAT
        Slot.MAIL -> AlertKind.MAIL
        Slot.NOTICE -> AlertKind.NOTICES
        Slot.WORK -> AlertKind.WORK
        Slot.ACCESS -> AlertKind.NOTICES
    }

    /** The phone's number for the ringing entry of a slot; the quiet entry uses the slot's own number. */
    private fun ringId(slot: Slot) = 100 + slot.id

    /** P382: the phone's own test has its own two entries, so it never replaces or silences a real approval's. */
    internal const val TEST_ENTRY_ID = 900
    internal const val TEST_RING_ID = 901
    private fun entryId(alert: AlertAction.Show) = if (alert.test) TEST_ENTRY_ID else alert.slot.id
    private fun ringId(alert: AlertAction.Show) = if (alert.test) TEST_RING_ID else ringId(alert.slot)

    /** Makes the kinds known to the phone. Safe to call every time the app starts. */
    fun prepare(context: Context) {
        val manager = context.getSystemService(NotificationManager::class.java)
        // P149: a person who had switched the old mail kind off keeps it off on the new one.
        val mailOff = manager.getNotificationChannel(OLD_MAIL_KIND)?.importance == NotificationManager.IMPORTANCE_NONE
        for (kind in AlertKind.entries) {
            val importance = if (kind == AlertKind.MAIL && mailOff && manager.getNotificationChannel(kind.id) == null) NotificationManager.IMPORTANCE_NONE else kind.importance
            val channel = NotificationChannel(kind.id, kind.title, importance).apply { description = kind.text }
            if (kind.rings) {
                // Approvals sound like a call, not like a message. The phone's silent mode still wins: this kind
                // never asks to get past "Do not disturb".
                channel.setSound(
                    RingtoneManager.getDefaultUri(RingtoneManager.TYPE_RINGTONE),
                    AudioAttributes.Builder().setUsage(AudioAttributes.USAGE_NOTIFICATION_RINGTONE).setContentType(AudioAttributes.CONTENT_TYPE_SONIFICATION).build(),
                )
                channel.enableVibration(true)
            }
            manager.createNotificationChannel(channel)
        }
        // P149: the earlier mail kind could never sound, and the phone keeps a kind's sound once made: it goes.
        manager.deleteNotificationChannel(OLD_MAIL_KIND)
        noReminders(context) // a real build: a reminder alarm an older build left goes
    }

    internal fun allowed(context: Context) = // also DecisionReminder (P319)
        Build.VERSION.SDK_INT < 33 || ContextCompat.checkSelfPermission(context, Manifest.permission.POST_NOTIFICATIONS) == PackageManager.PERMISSION_GRANTED

    /** Opens the app itself at a place; the fingerprint is asked there before anything is shown. */
    fun openApp(context: Context, slot: Slot, item: String? = null, start: InboxJump.Start = InboxJump.Start.ITEM, about: About? = null): Intent = Intent(context, MainActivity::class.java)
        .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_CLEAR_TOP or Intent.FLAG_ACTIVITY_SINGLE_TOP)
        .putExtra(OPEN_PLACE, slot.lead?.name) // P396: none: the app opens where it opens by itself
        // The place counts only with this app's own word (second review of b87ff11), like a shortcut.
        .putExtra(OPEN_TOKEN, token(context))
        // A shortcut names one thing, its sort and, at most, the screen to start on. It decides nothing by itself.
        .apply { if (item != null) putExtra(OPEN_ITEM, item).putExtra(OPEN_START, start.name).putExtra(OPEN_ABOUT, about?.code) }

    /** A random word only this app knows, kept with its alerts. It goes when they are cleared, with every old alert. */
    @Synchronized
    private fun token(context: Context): String {
        val prefs = context.getSharedPreferences(PREFS, Context.MODE_PRIVATE)
        return prefs.getString(TOKEN, null) ?: java.util.UUID.randomUUID().toString().also { prefs.edit(commit = true) { putString(TOKEN, it) } }
    }

    /**
     * The one thing an alert of this app asked to open, and the screen to start on; null for anything else. The
     * app's first screen can be started by any app, so the wish counts only with this app's own word in it.
     */
    fun asked(context: Context, intent: Intent?): InboxJump? {
        // Reopened from the list of recent apps: Android hands over the old alert's wish again. It was followed once.
        if (intent == null || intent.flags and Intent.FLAG_ACTIVITY_LAUNCHED_FROM_HISTORY != 0) return null
        val item = intent.getStringExtra(OPEN_ITEM)?.takeIf { it.isNotEmpty() && it.length <= 200 } ?: return null
        if (intent.getStringExtra(OPEN_TOKEN) != token(context)) return null
        return InboxJump(item, InboxJump.Start.entries.find { it.name == intent.getStringExtra(OPEN_START) } ?: InboxJump.Start.ITEM, About.of(intent.getStringExtra(OPEN_ABOUT)))
    }

    /**
     * The place an alert of this app asked to open; null for anything else. The app's first screen can be started by
     * any app, so the place counts only with this app's own word in it, and not again from the list of recent apps.
     */
    fun placeAsked(context: Context, intent: Intent?): Lead? {
        if (intent == null || intent.flags and Intent.FLAG_ACTIVITY_LAUNCHED_FROM_HISTORY != 0) return null
        val place = intent.getStringExtra(OPEN_PLACE) ?: return null
        if (intent.getStringExtra(OPEN_TOKEN) != token(context)) return null
        return Lead.entries.find { it.name == place }
    }

    /** A waiting approval's mark as the server sends it (signal shape v 2). */
    private val MARK = Regex("[0-9a-f]{32}")

    private fun state(context: Context): AlertState {
        val prefs = context.getSharedPreferences(PREFS, Context.MODE_PRIVATE)
        fun marks(name: String) = prefs.getStringSet(name, emptySet()).orEmpty().toSet()
        // Approvals are known by the server's 32-character mark since signal shape v 2; an older 16-character one can
        // never be removed by a signal, so it is dropped instead of ringing for ever (review, 30 Nov).
        fun serverMarks(name: String) = marks(name).filter { MARK.matches(it) }.toSet()
        // Each shown alert's `seq` as "mark=seq" (the owner's S5); an entry that cannot be read is no entry: its removal applies.
        val seqs = marks("seqs").mapNotNull { entry ->
            val mark = entry.substringBefore('=')
            (Alerts.seq(mapOf("seq" to entry.substringAfter('=', "")) ) as? Alerts.Seq.Of)?.takeIf { MARK.matches(mark) }?.let { mark to it.value }
        }.toMap()
        return AlertState(serverMarks("deciding"), serverMarks("rejected"), marks("chats"), prefs.getInt("mails", 0), prefs.getInt("notices", 0), serverMarks("work"), seqs, prefs.getString("several", null)?.takeIf { MARK.matches(it) })
    }

    /**
     * Set while the app is open on the screen and unlocked. What arrives then is shown inside the app instead of
     * over it: no banner and no full page; the entry goes to the phone's list without a sound.
     */
    @Volatile
    var inApp: ((AlertAction.Show) -> Unit)? = null

    /**
     * Also set while the app is open and unlocked: told, with no words and no sound, that a `remove` took away an
     * Inbox alert (decided elsewhere), so the frame reads Inbox's number again (b11, with b9's re-read).
     */
    @Volatile
    var inAppGone: (() -> Unit)? = null

    /**
     * S7 (BG-S9): set while the app's screen exists (also in the background): a `send_wake` runs the outbox's sending,
     * after the 0 to 60 s spread. It sends only while the app is unlocked ([Session.isOpen]); a closed or locked app sends
     * through the background job instead (BG-1, `SendJob`, planned by [AlertService] on the same wake-up).
     */
    @Volatile
    var sendWake: (() -> Unit)? = null

    /** BG-S9 and the number check's `receiver_wake` (RV-S4): content-free wake-ups, never shown, never counted. */
    val WAKE_KINDS = setOf(com.example.erp.core.Alerts.SEND_WAKE, com.example.erp.core.Alerts.RECEIVER_WAKE)

    /** b74: also set while the app is open and unlocked: a mail alert (new or read elsewhere) arrived, so Mail reads again. */
    @Volatile
    var inAppMail: (() -> Unit)? = null

    @SuppressLint("MissingPermission") // checked by allowed(), which the check tool does not follow
    /**
     * @param page whether this alert may open the full page over a phone in use: only something new, the person's
     *   own reminder or their own test. A repeated signal rings the banner and nothing more.
     */
    private fun show(context: Context, alert: AlertAction.Show, page: Boolean) {
        val manager = NotificationManagerCompat.from(context)
        val inside = inApp?.takeIf { Session.isOpen }
        if (inside != null) {
            // P396: the open app follows the change at once and says so itself ([Account.accessAlert]).
            if (alert.slot == Slot.ACCESS) return
            if (allowed(context)) manager.notify(entryId(alert), entry(context, alert).setSilent(true).build())
            // Something that waits for the person themselves gets a line in the app and one short sound; a chat or a
            // mail only changes its number.
            if (alert.strength != Strength.QUIET && alert.slot.lead == Lead.INBOX) {
                // The sound only where the person allows this app's alerts and the ringing kind; the line always.
                if (blocked(context) == null) runCatching { RingtoneManager.getRingtone(context, RingtoneManager.getDefaultUri(RingtoneManager.TYPE_NOTIFICATION))?.play() }
                inside(alert)
            }
            return
        }
        if (!allowed(context)) return
        // The quiet entry first: it is what stays in the list after the ringing stops.
        manager.notify(entryId(alert), entry(context, alert).build())
        if (alert.strength != Strength.RING) return
        // P382: the phone has one ringing sound: a test never takes it from a real approval that rings now, only its entry shows.
        if (alert.test && rings(context, alert.slot)) return
        manager.notify(ringId(alert), ring(context, alert).build())
        if (!alert.test && alert.slot == Slot.DECIDE) context.getSharedPreferences(PREFS, Context.MODE_PRIVATE).edit(commit = true) { putString(RINGING, alert.item.orEmpty()) }
        // A locked or dark phone gets the full page from the phone itself. A phone in use gets only the banner,
        // unless the person allowed this app to open over other apps: then the same page is opened here. A test does not
        // use up the minute between two pages ([pageDue]): a real approval right after it still opens its own.
        if (page && onTop(context) == true && inUse(context) && (alert.test || pageDue(context))) runCatching { context.startActivity(page(context, alert)) }
    }

    /**
     * A1: the background check read "what waits for me" ([listed], by mark). Something new that no shown alert stands
     * for rings once, with the count only ([Alerts.missed]), and leaves one entry in the list; a tap opens Inbox. The list
     * is kept for the next check, so the same thing never rings again (P321: no repeated ringing). Something new that
     * cannot ring now is not kept as seen: a later check rings for it, unless Inbox read it meanwhile. [readAt]: when the
     * server read the list, as `seq` counts ([Alerts.seqAt]); null when not known.
     */
    @SuppressLint("MissingPermission") // checked by allowed()
    @Synchronized
    fun checked(context: Context, listed: Set<String>, readAt: Long? = null) {
        // Signed out during the call: nothing is kept either (a later sign-in must not count it as read).
        if (!PhoneLock.hasKey(context) || SendBox.token(context) == null) return
        // The app opened meanwhile: nothing rings over it and nothing is kept. Only its Inbox says what the person saw, and
        // its reading may be newer than this list.
        if (Session.isOpen) return
        val prefs = context.getSharedPreferences(PREFS, Context.MODE_PRIVATE)
        val seen = lastList(prefs)
        val before = state(context)
        val words = Alerts.missed(listed, before, seen.keys)
        val canRing = allowed(context) && NotificationManagerCompat.from(context).areNotificationsEnabled()
        // The whole list is kept (marks are small): a cut list would ring for the same cut marks at every check. With the
        // app's alerts switched off, what is new is left out, so it rings at the first check after they are on again.
        keepListed(prefs, Alerts.kept(if (words == null || canRing) listed else listed intersect seen.keys, before, seen, readAt))
        // Nothing waits any more: a count left from an earlier check goes (its removals may have been lost too).
        if (listed.isEmpty()) NotificationManagerCompat.from(context).cancel(MISSED_ID)
        if (words == null || !canRing) return
        val alert = AlertAction.Show(Slot.DECIDE, words, Strength.RING)
        val manager = NotificationManagerCompat.from(context)
        manager.notify(MISSED_ID, entry(context, alert).build())
        manager.notify(ringId(Slot.DECIDE), ring(context, alert).build())
        prefs.edit(commit = true) { putString(RINGING, "") } // b129: it rings for no one thing: that thing's "Remind me" never stops it
    }

    /**
     * One signal: from Google while the app is closed, or a test made on the phone.
     *
     * @param once A4, a push from Google: a repeat of one already handled (a server retry after a lost answer) is
     *   dropped ([Alerts.repeatKey]); a push is remembered only once it was handled here, so one refused (no key) or
     *   cut short counts as new when it comes again. A push without a usable key always counts as new.
     */
    @Synchronized
    fun receive(context: Context, data: Map<String, String>, tell: Boolean = true, once: Boolean = false) {
        // A phone without its key (never made, or erased after five misses) shows nothing: there is nobody to show it to.
        if (!PhoneLock.hasKey(context)) return
        // P323, P331: nor one whose sign-out is asked for or not finished: until the wipe, and in one that hangs, the key is there.
        if (Account.signOutDue(context)) return
        if ("kind" !in data && !chatWanted(context)) return
        val prefs = context.getSharedPreferences(PREFS, Context.MODE_PRIVATE)
        val key = if (once) Alerts.repeatKey(data) else null
        val arrived = key?.let { prefs.getString(ARRIVED, null)?.split('\n')?.filter { it.isNotEmpty() }.orEmpty() }
        if (key != null && key in arrived!!) return
        val before = state(context)
        val (after, handled) = Alerts.handle(data, before)
        val listed = lastList(prefs)
        // P321: an approval the background check or Inbox already counted (a late Google alert) is shown quietly, once rung;
        // one sent here from a computer (`approve_on_phone`) and a document's next step (a higher `seq`) always ring.
        val action = Alerts.counted(handled, data, before, listed)
        // P321: a removal lets the same document ring again when it waits anew (a new record); with nothing left in the
        // last list read, the background check's count goes too.
        Alerts.unlisted(data, handled, before, listed)?.let { left ->
            keepListed(prefs, left)
            if (left.isEmpty()) NotificationManagerCompat.from(context).cancel(MISSED_ID)
        }
        // An alert arrived for a mark (anything but its removal): Inbox's reading under way must not take it away.
        data["mark"]?.let { mark ->
            if (mark !in after.deciding && mark !in after.rejected && mark !in after.work && mark != after.several) changedAt.remove(mark)
            else if (data["kind"] != "remove") changedAt[mark] = ++generation
        }
        // P183: the Several alert arrived, also one without a usable mark: a reading under way must not take it away.
        if (data["kind"] == "approve_on_phone" && data["about"] == "approvals") after.several?.let { changedAt[it] = ++generation }
        if (after != before) prefs.edit(commit = true) {
            putStringSet("deciding", after.deciding); putStringSet("rejected", after.rejected); putStringSet("chats", after.chats)
            putInt("mails", after.mails); putInt("notices", after.notices); putStringSet("work", after.work)
            putStringSet("seqs", after.seqs.map { (mark, seq) -> "$mark=$seq" }.toSet())
            putString("several", after.several)
        }
        // b129: a thing taken off what waits takes its own reminder with it.
        com.example.erp.core.Snoozes.endedBy(data, before, after)?.let { unsnooze(context, it) }
        val manager = NotificationManagerCompat.from(context)
        when (action) {
            is AlertAction.Remove -> {
                manager.cancel(action.slot.id)
                manager.cancel(ringId(action.slot))
                RingActivity.close(action.slot)
                if (action.slot == Slot.DECIDE) {
                    stopReminding(context) // nothing waits any more
                    manager.cancel(MISSED_ID) // A1: nor does the background check's count
                }
            }
            // Over a phone in use only for an approval the phone did not know yet, or the phone's own test.
            is AlertAction.Show -> show(context, action, page = action.test || after.deciding.size > before.deciding.size || (after.several != null && after.several != before.several))
            AlertAction.Ignore -> Unit
        }
        // A4: handled: a repeat of it is dropped from now on.
        if (key != null) Alerts.firstArrival(arrived!!, key)?.let { after -> prefs.edit(commit = true) { putString(ARRIVED, after.joinToString("\n")) } }
        // A removal of something in Inbox: the open app reads its number again. Not for Inbox's own reading ([tell]).
        val slot = (action as? AlertAction.Remove)?.slot ?: (action as? AlertAction.Show)?.slot
        if (tell && data["kind"] == "remove" && slot?.lead == Lead.INBOX && Session.isOpen) inAppGone?.invoke()
        // Cleanup 2.88 e: a mail alert, new or read elsewhere, makes the open Mail read again (never the app's own "seen").
        if (tell && slot == Slot.MAIL && Session.isOpen) inAppMail?.invoke()
    }

    /**
     * C26: a push of the chat server ([Alerts.chatPush]; the one kind of push without a `kind`) counts only while the
     * person is signed in here, to chat too, and no sign-out is due: the names in the safe say so, also while it is
     * locked. With Chat open on the screen nothing is added either: the message is there already.
     */
    private fun chatWanted(context: Context): Boolean =
        !Account.signOutDue(context) && Safe(context).names().containsAll(listOf(Account.TOKENS, ChatStore.SESSION)) &&
            !(ChatStore.inFront && inApp != null && Session.isOpen)

    /** The entry that stays in the list. Only the rule's fixed words: no second line, no name, no amount. */
    private fun entry(context: Context, alert: AlertAction.Show) = NotificationCompat.Builder(context, kind(alert.slot).id)
        .setSmallIcon(R.drawable.ic_bell)
        .setContentTitle(alert.words)
        .setContentIntent(open(context, alert))
        .setAutoCancel(true)
        // A ringing alert makes its sound through its ringing entry; a count that only goes down makes none.
        .setOnlyAlertOnce(alert.strength != Strength.ALERT)
        // Mail's and Chat's kinds can sound (P149, P73): what the sender marked quiet, or a count going down, is shown silently.
        .apply { if (alert.slot in setOf(Slot.MAIL, Slot.MESSAGE) && alert.strength == Strength.QUIET) setSilent(true) }
        .setCategory(NotificationCompat.CATEGORY_STATUS)
        // Safe to show in full on a locked phone, because it holds nothing private.
        .setVisibility(NotificationCompat.VISIBILITY_PUBLIC)

    /**
     * Opens the app at the alert's place; when exactly one thing waits, at that thing. Each different target has its
     * own number, because the phone tells such requests apart by number, not by what they carry.
     */
    private fun open(context: Context, alert: AlertAction.Show, start: InboxJump.Start = InboxJump.Start.ITEM): PendingIntent {
        // P382: the phone's own test says so, under its own number, so the app takes its two entries away ([stopTest]).
        val number = if (alert.test) TEST_ENTRY_ID else alert.slot.id + if (alert.item == null) 0 else 200 + 100 * start.ordinal
        return PendingIntent.getActivity(context, number, openApp(context, alert.slot, alert.item, start, alert.about).apply { if (alert.test) putExtra(TEST, true) }, FLAGS)
    }

    /** The full page of a ringing alert: its fixed words and what it may lead to. */
    private fun page(context: Context, alert: AlertAction.Show): Intent =
        Intent(context, RingActivity::class.java).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_NO_USER_ACTION)
            .putExtra(WORDS, alert.words).putExtra(SLOT, alert.slot.name).putExtra(ITEM, alert.item).putExtra(ABOUT, alert.about?.code).putExtra(TEST, alert.test)

    /** The screen is on and the phone is unlocked: the person is doing something else on it. Never during a call. */
    private fun inUse(context: Context): Boolean =
        context.getSystemService(PowerManager::class.java).isInteractive && !context.getSystemService(KeyguardManager::class.java).isKeyguardLocked &&
            context.getSystemService(AudioManager::class.java).mode == AudioManager.MODE_NORMAL

    /** The page is not thrown over the person's work again and again: at most once in [PAGE_GAP_MS]. */
    private fun pageDue(context: Context): Boolean {
        val prefs = context.getSharedPreferences(PREFS, Context.MODE_PRIVATE)
        val now = SystemClock.elapsedRealtime()
        val last = prefs.getLong(PAGE_AT, 0L)
        if (last in 1..now && now - last < PAGE_GAP_MS) return false
        prefs.edit(commit = true) { putLong(PAGE_AT, now) }
        return true
    }

    /**
     * Whether this app may open its full page over other apps: the person's own switch in the phone's settings.
     * Null on a phone that has no such switch (phones with little memory do not).
     */
    fun onTop(context: Context): Boolean? = when {
        context.getSystemService(ActivityManager::class.java).isLowRamDevice -> null
        else -> Settings.canDrawOverlays(context)
    }

    /**
     * The entry that rings: on a locked phone it opens the full page ([RingActivity]); on a phone in use it is a
     * banner with the same choices. No choice decides anything: "Approve", "Reject" and "Open" lead to the app and
     * its fingerprint, where the person sees the thing first; "Remind in 2 hours" (the set hours) only stops the ringing for now.
     */
    private fun ring(context: Context, alert: AlertAction.Show): NotificationCompat.Builder {
        val id = ringId(alert)
        val page = PendingIntent.getActivity(context, id, page(context, alert), FLAGS)
        // b129: "Remind" carries the one thing that rang (none when several did), so it is reminded of on its own.
        fun tap(action: String) = PendingIntent.getBroadcast(context, id, Intent(context, AlertReceiver::class.java).setAction(action).putExtra(SLOT, alert.slot.name).putExtra(ITEM, alert.item).putExtra(ABOUT, alert.about?.code), FLAGS)
        val builder = NotificationCompat.Builder(context, AlertKind.APPROVALS.id)
            .setSmallIcon(R.drawable.ic_bell)
            .setContentTitle(alert.words)
            .setCategory(NotificationCompat.CATEGORY_REMINDER)
            .setVisibility(NotificationCompat.VISIBILITY_PUBLIC)
            .setFullScreenIntent(page, true)
            .setContentIntent(page)
            .setAutoCancel(true)
            .setTimeoutAfter(RING_MS)
        // b132 (review of 628e1cdd): a thing whose two reminders rang gets "Stop", never a third "Remind".
        val remind = remindOffered() && (if (alert.item == null) listMayRemind(context) else mayRemind(context, alert.item))
        return when {
            alert.test -> builder.addAction(0, "Stop", tap(ACTION_STOP_TEST)).addAction(0, "Open", open(context, alert))
            // The phone shows three choices on a banner at most; "Delegate" is on the full page and in the thing itself.
            // Only the test build's stand-in has these shortcuts. The real Inbox opens the thing at its detail view,
            // where its own buttons (Approve and Reject, or Verify and Flag) are: here "Approve" would promise too much.
            alert.item != null && standInShortcuts() -> builder.addAction(0, "Approve", open(context, alert)).addAction(0, "Reject", open(context, alert, InboxJump.Start.REJECT)).addAction(0, if (remind) remindShort() else "Stop", tap(if (remind) ACTION_REMIND else ACTION_STOP))
            remind -> builder.addAction(0, "Open", open(context, alert)).addAction(0, remindShort(), tap(ACTION_REMIND))
            else -> builder.addAction(0, "Open", open(context, alert)).addAction(0, "Stop", tap(ACTION_STOP))
        }
    }

    /**
     * Whether "Remind me later" is offered. b132 (MD, 18 Dec 2026): in real builds too, since Inbox reads "what waits for
     * me" and ends the reminder of a thing no longer listed (b129), and each thing has at most two reminders (core
     * `Snoozes.MAX_TIMES`): a lost removal cannot ring on for ever.
     */
    fun remindOffered(): Boolean = offerRemind

    /** [remindOffered]'s value; a test sets it off to play a build without reminders. */
    @Volatile
    internal var offerRemind = true

    /**
     * A real build sets no reminder and keeps none: one an older build left behind would ring every 2 hours with no
     * button to stop it (second review of b87ff11). True when reminders are not offered (and any was dropped).
     */
    private fun noReminders(context: Context): Boolean {
        if (remindOffered()) return false
        stopReminding(context)
        for (mark in snoozed(context).keys) unsnooze(context, mark)
        return true
    }

    /**
     * Opens the first of [pages] that [start] can open. A maker may leave a page out or refuse it to other apps: that
     * is written to the log (its kind only) and the next one is tried. False when none opened.
     */
    fun openFirst(pages: List<Intent>, start: (Intent) -> Unit): Boolean {
        for (page in pages) {
            try {
                start(page)
                return true
            } catch (e: android.content.ActivityNotFoundException) {
                android.util.Log.w("Alerts", "no such settings page: ${page.action}")
            } catch (e: SecurityException) {
                android.util.Log.w("Alerts", "settings page refused: ${page.action}")
            }
        }
        return false
    }

    /**
     * Goes up with every arriving alert that has a mark; [changedAt] is the number of each shown mark's last arrival.
     * In memory only: a reading of Inbox does not outlive the app's process. Never the server's `seq`.
     */
    private var generation = 0L
    private val changedAt = HashMap<String, Long>()

    /**
     * The marks of what this phone has an alert for that "what waits for me" lists (decisions and what came back),
     * with the count of arrivals and the kept `seq`s at this moment, for [noLongerWaiting].
     */
    @Synchronized
    fun waitingMarks(context: Context): KnownAlerts = state(context).let { KnownAlerts(it.deciding + it.rejected, generation, it.seqs, it.several) }

    /**
     * Inbox read "what waits for me" and these marks, which the phone had alerts for before that reading began, were
     * not in it: decided elsewhere, and their removal was lost. Each goes as its removal would (the owner's answer to
     * a lost removal, cleanup 2.33c), so counts and taps stay right. A mark whose alert arrived again after the reading
     * began is skipped: that alert is newer than the list (second review, 5 Dec). The removal carries the `seq` kept
     * when the reading began, so the ordering rule applies to it too.
     */
    @Synchronized // with receive(): no alert can arrive between the check and the removal
    fun noLongerWaiting(context: Context, known: KnownAlerts) {
        // A1: the person saw the whole list: the background check counts from it, and its backup alert has done its work.
        known.listed?.let { listed ->
            keepListed(context.getSharedPreferences(PREFS, Context.MODE_PRIVATE), listed)
            NotificationManagerCompat.from(context).cancel(MISSED_ID)
        }
        val now = state(context)
        for (mark in known.marks) {
            if ((changedAt[mark] ?: 0L) > known.generation) continue
            // N30 (the owner, 5 Dec): the list holds only `decide` records, and a `work` alert may carry a decision's mark (N29):
            // a mark whose decide alert is gone already must never take that work alert away.
            if (mark !in now.deciding && mark !in now.rejected && mark != now.several) continue
            receive(context, listOfNotNull("kind" to "remove", "mark" to mark, known.seqs[mark]?.let { "seq" to it.toString() }).toMap(), tell = false)
        }
    }

    /** Whether Android's battery optimisation leaves this app alone, so a closed app can be woken for an alert. */
    fun batteryFree(context: Context): Boolean = context.getSystemService(PowerManager::class.java).isIgnoringBatteryOptimizations(context.packageName)

    /**
     * Whether the ring page and the banner offer Approve, Reject and Delegate: only in a test build without a server,
     * whose stand-in Inbox has them. A real build, and a test build signed in to a server, offer "Open".
     */
    fun standInShortcuts(): Boolean =
        BuildConfig.DEBUG && !com.example.erp.core.SignInConfig(BuildConfig.SERVER, BuildConfig.CLIENT_ID, BuildConfig.APP_LINK_HOST, BuildConfig.APP_LINK_PATH).ready

    /** P396: the app shows what the person may do now: the alert that it changed has done its work. */
    fun accessShown(context: Context) = NotificationManagerCompat.from(context).cancel(Slot.ACCESS.id)

    /** A choice was made, or the full page closed: the ringing stops. The quiet entry stays in the list. */
    fun stopRing(context: Context, slot: Slot) = NotificationManagerCompat.from(context).cancel(ringId(slot))

    /** Whether a real alert of [slot] rings now (its ringing entry goes with "Stop", or by itself after [RING_MS]). */
    private fun rings(context: Context, slot: Slot) =
        context.getSystemService(NotificationManager::class.java).activeNotifications.any { it.id == ringId(slot) }

    /** P382: "Stop" or "Open" on the phone's own test: its ring and its entry in the list, never a real approval's. */
    fun stopTest(context: Context) = NotificationManagerCompat.from(context).run { cancel(TEST_RING_ID); cancel(TEST_ENTRY_ID) }

    private fun reminder(context: Context) =
        PendingIntent.getBroadcast(context, 400, Intent(context, AlertReceiver::class.java).setAction(ACTION_REMIND_DUE), FLAGS)

    /** Kept by the phone's alarm service, so it comes when the app is closed; its time is written down for a restart. */
    private fun setReminder(context: Context, at: Long, count: Boolean = true) {
        val prefs = context.getSharedPreferences(PREFS, Context.MODE_PRIVATE)
        prefs.edit(commit = true) { putLong(REMIND_AT, at); if (count) putInt(REMIND_TIMES, prefs.getInt(REMIND_TIMES, 0) + 1) }
        context.getSystemService(AlarmManager::class.java).setAndAllowWhileIdle(AlarmManager.RTC_WAKEUP, at, reminder(context))
    }

    /** [forget] false (the cap was reached): the count and its set stay, so the same waiting things get no third reminder. */
    private fun stopReminding(context: Context, forget: Boolean = true) {
        context.getSystemService(AlarmManager::class.java).cancel(reminder(context))
        context.getSharedPreferences(PREFS, Context.MODE_PRIVATE).edit(commit = true) { remove(REMIND_AT); remove(REMIND_ASKED); if (forget) { remove(REMIND_TIMES); remove(REMIND_SET) } }
    }

    /**
     * b132 (review of 628e1cdd): the list's reminder has the same cap of two as one thing's (MD, 18 Dec). How often it
     * was set is counted beside [REMIND_AT]; the count starts again only when what waits is a new set of things.
     */
    private fun listTimes(context: Context, waiting: AlertState): Int {
        val prefs = context.getSharedPreferences(PREFS, Context.MODE_PRIVATE)
        val set = waiting.deciding + listOfNotNull(waiting.several)
        if (prefs.getStringSet(REMIND_SET, null) == set) return prefs.getInt(REMIND_TIMES, 0)
        prefs.edit(commit = true) { putStringSet(REMIND_SET, set); putInt(REMIND_TIMES, 0) }
        return 0
    }

    /**
     * "Remind me later" (B47): the ringing stops now and comes back, again and again, until nothing waits. b129: when
     * one thing rang ([item], the server's mark), it is reminded of on its own and its reminder opens it; several
     * (no [item]), or more than [com.example.erp.core.Snoozes.MAX] kept already: the list's one reminder, as before.
     */
    @Synchronized
    fun remindLater(context: Context, slot: Slot, asked: Boolean = false, item: String? = null, about: About? = null): Boolean {
        // b129: a reminder of one thing stops only that thing's ringing: a newer alert ringing now keeps ringing.
        if (item == null || context.getSharedPreferences(PREFS, Context.MODE_PRIVATE).getString(RINGING, null) == item) stopRing(context, slot)
        if (noReminders(context)) return false
        val now = System.currentTimeMillis()
        if (slot == Slot.DECIDE && item != null) {
            // b132 (review of 628e1cdd): a thing whose two reminders rang only has its ringing stopped: no third, and
            // never the list's reminder in its place.
            if (!com.example.erp.core.Snoozes.mayRemind(snoozed(context)[item], now)) return false
            if (snooze(context, item, about)) return true
        }
        if (listTimes(context, state(context)) >= com.example.erp.core.Snoozes.MAX_TIMES) return false
        if (asked) context.getSharedPreferences(PREFS, Context.MODE_PRIVATE).edit(commit = true) { putBoolean(REMIND_ASKED, true) }
        setReminder(context, now + remindMs())
        return true
    }

    /** b132 (review): whether the list's reminder may still be set (fewer than two for the same waiting things). Locked with the setting: no third ring by a race. */
    @Synchronized
    fun listMayRemind(context: Context): Boolean = remindOffered() && listTimes(context, state(context)) < com.example.erp.core.Snoozes.MAX_TIMES

    /** The reminder's time has come: ring again and set the next one, or end when nothing waits any more. */
    @Synchronized
    fun remindDue(context: Context) {
        if (noReminders(context)) return
        // b132 (review): no reminder is set (its cap was reached, or it ended): an alarm that comes anyway rings nothing.
        if (context.getSharedPreferences(PREFS, Context.MODE_PRIVATE).getLong(REMIND_AT, 0L) == 0L) return
        val waiting = state(context)
        val alert = Alerts.remind(waiting, asked = context.getSharedPreferences(PREFS, Context.MODE_PRIVATE).getBoolean(REMIND_ASKED, false))
        if (!PhoneLock.hasKey(context) || Account.signOutDue(context) || alert !is AlertAction.Show) return stopReminding(context)
        show(context, alert, page = true) // the person asked for this reminder
        // What the phone knows to be waiting is reminded of again and again. A reminder asked for inside the app for
        // something the phone had no alert for comes once: the phone cannot learn when that thing is decided.
        // b132 (review): and at most twice for the same set of waiting things, so a lost removal cannot ring for ever.
        when {
            waiting.deciding.isEmpty() && waiting.several == null -> stopReminding(context)
            listTimes(context, waiting) >= com.example.erp.core.Snoozes.MAX_TIMES -> stopReminding(context, forget = false)
            else -> setReminder(context, com.example.erp.core.Snoozes.inDay(System.currentTimeMillis() + remindMs())) // P320: by day only
        }
    }

    /** The phone forgets its alarms when it restarts: a reminder that was running is set again, and each thing's own. */
    @Synchronized
    fun afterRestart(context: Context) {
        if (noReminders(context)) return
        val prefs = context.getSharedPreferences(PREFS, Context.MODE_PRIVATE)
        val at = prefs.getLong(REMIND_AT, 0L)
        val now = System.currentTimeMillis()
        // P320: an automatic reminder (the list's after it rang once; a thing's second) keeps 07:00-21:00 after a restart too.
        val max = com.example.erp.core.Snoozes.MAX_TIMES
        fun byDay(time: Long, automatic: Boolean) = if (automatic) com.example.erp.core.Snoozes.inDay(time) else time
        if (at > 0L) setReminder(context, byDay(maxOf(at, now + 60_000L), prefs.getInt(REMIND_TIMES, 0) >= max), count = false)
        // b132 (review): a thing whose two reminders rang is not rung a third time by a restart.
        for (one in snoozed(context).values) if (!com.example.erp.core.Snoozes.spent(one, now)) alarm(context, one.mark, byDay(maxOf(one.at, now + 60_000L), one.times >= max))
    }

    /** b129: the things reminded of one by one, by their mark ([com.example.erp.core.Snoozes]). */
    @Synchronized
    fun snoozed(context: Context): Map<String, com.example.erp.core.Snooze> =
        com.example.erp.core.Snoozes.read(context.getSharedPreferences(PREFS, Context.MODE_PRIVATE).getStringSet(SNOOZES, emptySet()).orEmpty(), System.currentTimeMillis())

    private fun keepSnoozes(context: Context, kept: Map<String, com.example.erp.core.Snooze>) =
        context.getSharedPreferences(PREFS, Context.MODE_PRIVATE).edit(commit = true) { putStringSet(SNOOZES, kept.values.map(com.example.erp.core.Snoozes::write).toSet()) }

    /** One alarm per mark: the phone tells them apart by the intent's data. */
    private fun snoozeAlarm(context: Context, mark: String) =
        PendingIntent.getBroadcast(context, 401, Intent(context, AlertReceiver::class.java).setAction(ACTION_SNOOZE_DUE).setData(android.net.Uri.fromParts(SNOOZE_SCHEME, mark, null)), FLAGS)

    private fun alarm(context: Context, mark: String, at: Long) =
        context.getSystemService(AlarmManager::class.java).setAndAllowWhileIdle(AlarmManager.RTC_WAKEUP, at, snoozeAlarm(context, mark))

    /**
     * b129: [mark] rings again after the set hours (minutes in a test build); false when it cannot be kept on its own.
     * b132: false too when the thing has had its two reminders (core `Snoozes.MAX_TIMES`): it stays in Inbox as overdue.
     */
    @Synchronized
    fun snooze(context: Context, mark: String?, about: About?): Boolean {
        if (!remindOffered() || mark == null) return false
        val now = System.currentTimeMillis()
        val at = now + remindMs()
        val kept = com.example.erp.core.Snoozes.add(snoozed(context), mark, at, about, now) ?: return false
        keepSnoozes(context, kept)
        alarm(context, mark, at)
        return true
    }

    /** b132: whether "Remind me" may still be offered for [mark] (none kept, or fewer than two reminders had). */
    fun mayRemind(context: Context, mark: String?): Boolean =
        remindOffered() && com.example.erp.core.Snoozes.ok(mark) && com.example.erp.core.Snoozes.mayRemind(snoozed(context)[mark], System.currentTimeMillis())

    /** b129: [mark] is decided or no longer waits: its own reminder goes. */
    @Synchronized
    fun unsnooze(context: Context, mark: String) {
        val kept = snoozed(context)
        context.getSystemService(AlarmManager::class.java).cancel(snoozeAlarm(context, mark))
        if (mark in kept) keepSnoozes(context, kept - mark)
    }

    /**
     * b129: Inbox read the whole list now: a reminder of a thing not in it goes (decided elsewhere, its removal lost).
     * Only one already set, at the same time, when the reading began ([before]): one set or moved since may be newer.
     */
    @Synchronized
    fun keepSnoozedOnly(context: Context, before: Map<String, com.example.erp.core.Snooze>, listed: Set<String>) {
        for ((mark, one) in snoozed(context)) if (mark !in listed && before[mark]?.at == one.at) unsnooze(context, mark)
    }

    /**
     * b129: one thing's reminder came due: it rings for that thing (its tap opens it). As [remindDue]: a thing the phone
     * knows to be waiting (an alert came for it, no removal since) is reminded of again and again; one asked for inside
     * the app that the phone has no alert for rings once and ends, since the phone cannot learn when it is decided.
     */
    @Synchronized
    fun snoozeDue(context: Context, mark: String?) {
        if (noReminders(context) || mark == null) return
        val one = snoozed(context)[mark] ?: return
        if (!PhoneLock.hasKey(context) || Account.signOutDue(context)) return unsnooze(context, mark) // as [remindDue] (P323, P331)
        val now = System.currentTimeMillis()
        if (com.example.erp.core.Snoozes.spent(one, now)) return // b132 (review): its two reminders rang; a stray alarm rings nothing
        show(context, com.example.erp.core.Snoozes.due(one), page = true) // the person asked for this reminder
        // Also for a thing the phone has no alert for (review of #552): forgotten here, it could be put off without end.
        // b132 (MD, 18 Dec): at most two reminders. After the second the entry is kept as rung: Inbox shows the thing as
        // overdue under "Needs you now" and offers no reminder; it goes when the thing is decided or leaves the list.
        val again = com.example.erp.core.Snoozes.rang(one, com.example.erp.core.Snoozes.inDay(now + remindMs())) // P320: by day only
        if (again == null) { // kept as rung now: overdue. Its alarm (fired) is cancelled so none stays registered.
            context.getSystemService(AlarmManager::class.java).cancel(snoozeAlarm(context, mark))
            return keepSnoozes(context, snoozed(context) + (mark to one.copy(at = now)))
        }
        keepSnoozes(context, snoozed(context) + (mark to again))
        alarm(context, mark, again.at)
    }

    /** Sign-out and a lost key: every alert goes, and what was remembered about them. */
    @Synchronized // with receive(), so a signal being handled cannot write back what is cleared here
    @android.annotation.SuppressLint("UseKtx") // the suggested form hides whether the file was emptied
    fun clear(context: Context): Boolean {
        RingActivity.close(null)
        context.getSystemService(AlarmManager::class.java).cancel(reminder(context))
        for (mark in snoozed(context).keys) context.getSystemService(AlarmManager::class.java).cancel(snoozeAlarm(context, mark))
        NotificationManagerCompat.from(context).cancelAll()
        val emptied = context.getSharedPreferences(PREFS, Context.MODE_PRIVATE).edit().clear().commit() // P323
        changedAt.clear()
        return emptied
    }

    /**
     * Makes a signal arrive after [seconds], also when the app is closed in between: the phone's alarm service
     * keeps it, not the app. Not exact (that would need a special permission): the phone may deliver it up to
     * about a minute late. Used for the tests on the Alerts screen.
     */
    fun schedule(context: Context, data: Map<String, String>, seconds: Int) {
        val show = Intent(context, AlertReceiver::class.java).setAction(ACTION_SHOW)
        for ((name, value) in data) show.putExtra(FIELD + name, value)
        val pending = PendingIntent.getBroadcast(context, data.hashCode(), show, FLAGS)
        context.getSystemService(AlarmManager::class.java).setAndAllowWhileIdle(AlarmManager.RTC_WAKEUP, System.currentTimeMillis() + seconds * 1000L, pending)
    }

    /** The signal a scheduled alarm carries. */
    fun scheduled(intent: Intent): Map<String, String> =
        intent.extras?.let { extras -> extras.keySet().filter { it.startsWith(FIELD) }.associate { it.removePrefix(FIELD) to extras.getString(it).orEmpty() } }.orEmpty()

    /** Why alerts cannot show right now, and what fixes it; null when they can. */
    fun blocked(context: Context): Pair<String, Fix>? {
        val manager = NotificationManagerCompat.from(context)
        return when {
            !allowed(context) -> "the phone has not been allowed to show this app's alerts." to Fix.ALLOW
            !manager.areNotificationsEnabled() -> "alerts for this app are switched off in the phone's settings." to Fix.APP_SETTING
            manager.getNotificationChannel(AlertKind.APPROVALS.id)?.importance == NotificationManager.IMPORTANCE_NONE ->
                "the kind \"Approvals: ringing\" is switched off in the phone's settings." to Fix.KIND_SETTING
            else -> null
        }
    }

    /** P382: the kind "Approvals: ringing" was set to silent (lowered, or its sound taken away), not switched off ([blocked]). */
    fun approvalsSilent(context: Context): Boolean {
        val kind = NotificationManagerCompat.from(context).getNotificationChannel(AlertKind.APPROVALS.id) ?: return false
        return kind.importance != NotificationManager.IMPORTANCE_NONE && (kind.importance < NotificationManager.IMPORTANCE_DEFAULT || kind.sound?.toString().isNullOrEmpty())
    }

    /** Android 14 and newer: whether the person allowed this app's full page over the locked screen. Earlier: always. */
    fun fullPageAllowed(context: Context): Boolean =
        Build.VERSION.SDK_INT < 34 || context.getSystemService(NotificationManager::class.java).canUseFullScreenIntent()

    /**
     * Tells Google's messaging which app this is, from the values set privately for the build. There is no
     * settings file in the project. False when the build has no values: it then receives nothing.
     */
    fun connect(context: Context): Boolean {
        val values = listOf(BuildConfig.ALERTS_APP, BuildConfig.ALERTS_KEY, BuildConfig.ALERTS_PROJECT, BuildConfig.ALERTS_SENDER)
        if (values.any { it.isEmpty() }) return false
        if (FirebaseApp.getApps(context).isEmpty()) {
            FirebaseApp.initializeApp(
                context,
                FirebaseOptions.Builder().setApplicationId(BuildConfig.ALERTS_APP).setApiKey(BuildConfig.ALERTS_KEY)
                    .setProjectId(BuildConfig.ALERTS_PROJECT).setGcmSenderId(BuildConfig.ALERTS_SENDER).build(),
            )
        }
        return true
    }

    /** Asks Google for this phone's delivery address; the account tells the server once someone is signed in. */
    fun address(done: (String?) -> Unit) {
        FirebaseMessaging.getInstance().token.addOnCompleteListener { task -> done(if (task.isSuccessful) task.result else null) }
    }

    /** The same, waiting at most [seconds]; null when Google gives none in time. Blocks: off the main thread only. */
    fun addressNow(seconds: Long = 5): String? =
        runCatching { com.google.android.gms.tasks.Tasks.await(FirebaseMessaging.getInstance().token, seconds, java.util.concurrent.TimeUnit.SECONDS) }.getOrNull()
}

/** Starts with the app's process, also when Google wakes the closed app for a signal. */
open class ErpApp : Application() {
    override fun onCreate() {
        super.onCreate()
        // First: a crash anywhere after this is written down for the next start (P150, `Crashes`).
        Crashes.install(this)
        // P331: phone reports (the screen part needs to know which screen is in front).
        PhoneReports.install(this)
        // ponytail: until 31 Jan 2027 only: a photo the camera-app path of the #212 build may have left behind
        // (the app ended while the camera app was open). The in-app camera writes no file (cleanup list).
        java.io.File(cacheDir, "photos").deleteRecursively()
        // b83 (DF14): opened files left by an earlier run go at every start, also one by a push alone (no screen).
        DriveOpen.sweep(this)
        AlertCenter.prepare(this)
        AlertCenter.connect(this)
        // P323 (owner's condition 2): a sign-out wipe stopped half-way, or a sign-out the app was closed in (P331), is finished
        // here, before any screen, the send job, an alert or a receiver of this process runs (Android starts none of them
        // before this returns). From the fourth start on a wipe that hangs may still run when this returns: whatever can run
        // without a screen asks `wipeDue` first.
        Account.finishWipe(this)
        // P349: the person's own face past its days goes also on a phone without signal, locked or signed out.
        if (!Account.wipeDue(this)) com.example.erp.face.OwnFaceKeep.check(this)
    }
}

/**
 * Receives signals from Google. Only the signal's own short fields are read. The server must send data-only signals:
 * one that carries a ready-made notification text is shown by Google's library itself while the app is in the
 * background, without coming here.
 */
class AlertService : FirebaseMessagingService() {
    override fun onMessageReceived(message: RemoteMessage) {
        // A test is the phone's own: one that comes from outside is dropped.
        if (message.data["kind"] == "test") return
        // P331: a request for a phone report (one fixed, read-only action; nothing else in it is read).
        if (PhoneReports.onPush(this, message.data)) return
        // S7 (BG-S9): a wake-up shows nothing and is not an alert; `send_wake` only runs the sending (this app has no
        // receiver module, so `receiver_wake` is dropped).
        if (message.data["kind"] in AlertCenter.WAKE_KINDS) {
            if (message.data["kind"] == com.example.erp.core.Alerts.SEND_WAKE) {
                AlertCenter.sendWake?.invoke()
                // BG-1: also with the app closed or locked: the job sends the send copies with the send-only token once a
                // network is there. Without Google's services this never comes; the job still runs at a network's return.
                // P323 (Opus re-review of a508a5c75, 2): nothing for a person whose sign-out is not finished; `plan` asks that.
                SendJob.plan(this)
            }
            return
        }
        if (Account.signOutDue(this)) return // P323, P331: nobody's alert, and the account may be held by the wipe
        // A4: a repeat of a push already handled (a server retry) is dropped. The plain entry is shown at once, from the
        // push alone: nothing is fetched before it (the regrant below runs after it, and only while the app is open).
        AlertCenter.receive(this, message.data, once = true)
        // Contract round 6: `bootstrap` `granted` is read again on a decision's or work's alert (only while the app is
        // open; Account), off this thread; never for chat, mail, `read` or `remove`.
        if (message.data["kind"] in AlertCenter.REGRANT_KINDS) Account.of(this).regrantSoon()
        // P396: only a hint: the start answer is read again (the open app at once, else at its next opening) and decides.
        if (message.data["kind"] == Alerts.ACCESS_CHANGED) Account.of(this).accessAlert()
    }

    /**
     * A2: Google threw away pushes kept for this phone (too many while it was offline, or too old). Firebase's answer:
     * read the server again. The background check runs once a network is there; an open app reads Inbox's number again.
     */
    override fun onDeletedMessages() {
        WaitCheck.now(this)
        if (Session.isOpen) AlertCenter.inAppGone?.invoke()
    }

    /** Google replaced this phone's address: the server is told, for the person signed in (never logged). */
    override fun onNewToken(token: String) {
        if (!Account.wipeDue(this)) Account.of(this).alertsAt(token) // P323: nobody is signed in while a wipe is due
    }
}

/**
 * A scheduled test signal arriving, the "Stop" and "Remind in 2 hours" buttons of a ringing alert, the reminder
 * coming due, and the phone having restarted. Not open to other apps: only this app and the phone itself reach it.
 */
class AlertReceiver : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent) {
        val slot = Slot.entries.find { it.name == intent.getStringExtra(AlertCenter.SLOT) }
        when (intent.action) {
            AlertCenter.ACTION_SHOW -> AlertCenter.receive(context, AlertCenter.scheduled(intent))
            AlertCenter.ACTION_STOP_TEST -> AlertCenter.stopTest(context)
            AlertCenter.ACTION_STOP -> slot?.let { AlertCenter.stopRing(context, it) }
            AlertCenter.ACTION_REMIND -> slot?.let { AlertCenter.remindLater(context, it, asked = true, intent.getStringExtra(AlertCenter.ITEM), About.of(intent.getStringExtra(AlertCenter.ABOUT))) }
            AlertCenter.ACTION_REMIND_DUE -> AlertCenter.remindDue(context)
            AlertCenter.ACTION_SNOOZE_DUE -> AlertCenter.snoozeDue(context, intent.data?.schemeSpecificPart)
            Intent.ACTION_BOOT_COMPLETED -> AlertCenter.afterRestart(context)
        }
    }
}

/**
 * S7 (BG-S9): one send after a `send_wake`, [delay] later (the 0 to 60 s spread). A send already waiting is kept, so
 * wakes in a row never put it off. On one thread only (the main one).
 */
internal class WakeSend(
    private val post: (Runnable, Long) -> Unit, private val unpost: (Runnable) -> Unit, private val delay: () -> Long, private val send: () -> Unit,
) {
    private var waiting = false
    private val run = Runnable { waiting = false; send() }

    fun ask() {
        if (waiting) return
        waiting = true
        post(run, delay())
    }

    fun cancel() {
        unpost(run)
        waiting = false
    }
}
