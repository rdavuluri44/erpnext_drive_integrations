package com.example.erp.app

import android.annotation.SuppressLint
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.app.job.JobInfo
import android.app.job.JobParameters
import android.app.job.JobScheduler
import android.app.job.JobService
import android.content.ComponentName
import android.content.Context
import android.content.Intent
import android.net.ConnectivityManager
import android.net.NetworkCapabilities
import android.net.NetworkRequest
import androidx.core.app.NotificationCompat
import androidx.core.app.NotificationManagerCompat
import androidx.core.content.edit
import com.example.erp.core.SignedDecision

/**
 * b137 (G2, core `SignedDecision` SD19): decisions the outbox keeps send only while the app is open (SD10). When the
 * app leaves the front with such decisions waiting, one ordinary entry says how many ("1 decision is waiting to send.
 * Open the app to send it."): no document, name or amount (rule 6). It comes again when a network returns (a job with
 * a network need, planned when the phone had none) and once before each one's resend window ends
 * ([SignedDecision.nextReminder]; each run plans the next). At night a job's entry is silent. A tap opens the app, which
 * sends at its unlock. The jobs never send or read anything. A change of SD20 (the server takes it only within its first
 * minutes) is never counted: it does not wait to be sent; the open app says what became of it (SD22).
 *
 * Kept outside the safe: each kept decision's window end, and the ends already reminded of (times only, no content), so
 * a locked or closed app can remind. Every wipe that takes the outbox takes them and the entry ([SendSafe.wipe]); the
 * open app's return takes the entry. When a window ends, a silent job says the entry's count again without it; when all
 * ended, that they ran out ([SignedDecision.awayWords]). An idle phone may run that job late.
 *
 * ponytail: the network job is planned only when the phone had no network as the app left; a signal lost and found later
 * gives no new entry (the one before the window ends still comes). A connectivity listener would cover it if testers miss it.
 */
class DecisionReminder : JobService() {
    override fun onStartJob(params: JobParameters): Boolean {
        if (params.jobId == END_ID) recount(applicationContext) else remind(applicationContext, late = params.jobId == LATE_ID)
        return false
    }

    override fun onStopJob(params: JobParameters): Boolean = false

    companion object {
        const val NETWORK_ID = 4304
        const val LATE_ID = 4305
        const val END_ID = 4306

        /** The phone's number for the entry. */
        const val ENTRY_ID = 310
        const val CHANNEL = "decisions-waiting"
        private const val PREFS = "decision-reminder"
        /** Each kept decision's own window end, comma-separated (0: none): times only, never content. */
        private const val ENDS = "ends"
        /** The ends a sounding entry already reminded of, the same way: one reminder per window. */
        private const val REMINDED = "reminded"
        private const val FLAGS = PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT

        /**
         * Opus P319: whether the app is in front (between `onStart` and `onStop`). A job is held back only then, never
         * by [Session.isOpen]: the session stays open for a while after leaving, and a job that ran then is not planned
         * again, so its sounding entry would be lost.
         */
        internal val inFront: Boolean get() = started.get() > 0

        /** Opus P319: copies of the app started and not yet stopped, so an old copy stopping late never clears it. */
        internal val started = java.util.concurrent.atomic.AtomicInteger(0)

        /** A test sets the clock and whether the phone has a network. */
        internal var now: () -> Long = System::currentTimeMillis
        internal var zone: () -> java.time.ZoneId = java.time.ZoneId::systemDefault
        internal var online: (Context) -> Boolean = { context ->
            context.getSystemService(ConnectivityManager::class.java)?.let { it.getNetworkCapabilities(it.activeNetwork) }
                ?.hasCapability(NetworkCapabilities.NET_CAPABILITY_VALIDATED) == true
        }

        /**
         * One at a time, also with the outbox's own changes: on the outbox's lock, never a second one, so two threads never
         * wait on each other. [cancel] takes none (a wipe calls it under its own).
         */
        private inline fun <T> alone(context: Context, run: () -> T): T = synchronized(OutboxStore.of(context)) { run() }

        private fun prefs(context: Context) = context.getSharedPreferences(PREFS, Context.MODE_PRIVATE)
        private fun times(context: Context, name: String): List<Long> = prefs(context).getString(name, null).orEmpty().split(',').mapNotNull { it.toLongOrNull() }
        private fun scheduler(context: Context) = context.getSystemService(JobScheduler::class.java)
        private fun job(context: Context, id: Int) = JobInfo.Builder(id, ComponentName(context, DecisionReminder::class.java)).setPersisted(true)

        /**
         * The app left the front (`MainActivity.onStop`). Open: the outbox's kept decisions counted and kept; locked: the
         * count kept at the last open leave stands. Then the entry, and the jobs that bring it again.
         */
        fun left(context: Context) {
            val app = context.applicationContext
            started.updateAndGet { maxOf(0, it - 1) }
            alone(app) { if (!Session.isOpen || refresh(app) != null) away(app) }
        }

        /** While the app is away: the next window's job, the silent entry, and the job for the network's return. */
        private fun away(app: Context) {
            plan(app)
            // Opus b137: the person just left the app; only the jobs' entry may sound.
            if (!post(app, silent = true)) return
            if (!online(app)) {
                val network = NetworkRequest.Builder().addCapability(NetworkCapabilities.NET_CAPABILITY_INTERNET).addCapability(NetworkCapabilities.NET_CAPABILITY_VALIDATED).build()
                scheduler(app)?.schedule(job(app, NETWORK_ID).setRequiredNetwork(network).build())
            }
        }

        /**
         * Opus P319: the open outbox took a decision in ([kept]), or one of them settled. In front: only the count and the
         * jobs (a crash or an empty battery there never calls [left]; a job does nothing while the app is open). Away
         * (its answer was still awaited when the person left): a decision newly kept brings what [left] would have, and
         * a settled one leaves an entry that is shown with the right count, never a new one.
         */
        internal fun changed(context: Context, store: OutboxStore, kept: Boolean) {
            val app = context.applicationContext
            alone(app) {
                if (refresh(app, store) == null) return
                if (!inFront && (kept || shown(app))) away(app) else plan(app)
                // The person came back meanwhile: [back] may have taken the entry before this one was posted.
                if (inFront) NotificationManagerCompat.from(app).cancel(ENTRY_ID)
            }
        }

        private fun shown(app: Context) = app.getSystemService(NotificationManager::class.java).activeNotifications.any { it.id == ENTRY_ID }

        /**
         * A window ended ([END_ID]): the entry, if it is still shown, says the count without it, silently (owner's review: an
         * ended one is never counted). One the person swiped away does not return.
         */
        internal fun recount(context: Context) {
            val app = context.applicationContext
            alone(app) {
                if (shown(app)) post(app, silent = true)
                plan(app)
            }
        }

        /** The jobs, from the stored ends (also locked): the next window's reminder and the next window's end; each none: no job. */
        private fun plan(app: Context) {
            at(app, LATE_ID, SignedDecision.nextReminder(times(app, ENDS), times(app, REMINDED), now(), zone()))
            at(app, END_ID, SignedDecision.nextEnd(times(app, ENDS), now()))
        }

        private fun at(app: Context, id: Int, time: Long?) {
            if (time == null) scheduler(app)?.cancel(id)
            else scheduler(app)?.schedule(job(app, id).setMinimumLatency(maxOf(0L, time - now())).build())
        }

        /** Back in front (`MainActivity.onStart`): the entry goes, the count follows the outbox while open; the app sends what waits at its unlock. */
        fun back(context: Context) {
            started.incrementAndGet()
            NotificationManagerCompat.from(context).cancel(ENTRY_ID)
            if (Session.isOpen) refresh(context.applicationContext)
        }

        /**
         * Opus b137: the kept count follows the outbox (a kept decision settled or taken, the app back in front), so a job
         * never says a stale number; none left: [cancel]. Only while open (the outbox is read); null when nothing is kept.
         */
        internal fun refresh(context: Context, store: OutboxStore = OutboxStore.of(context)): SignedDecision.Waiting? {
            val app = context.applicationContext
            return alone(app) {
                if (!Session.isOpen) return null
                val waiting = SignedDecision.waiting(store.waiting, store.clockOffsetS, now())
                if (waiting.ends.isEmpty()) return null.also { cancel(app) }
                prefs(app).edit(commit = true) { putString(ENDS, waiting.ends.joinToString(",")) }
                waiting
            }
        }

        /** Every wipe that takes the outbox, and nothing left kept: the entry, the jobs and the count go. */
        fun cancel(context: Context) {
            val app = context.applicationContext
            scheduler(app)?.apply { cancel(NETWORK_ID); cancel(LATE_ID); cancel(END_ID) }
            prefs(app).edit(commit = true) { clear() }
            NotificationManagerCompat.from(app).cancel(ENTRY_ID)
        }

        /**
         * A job ran: the entry again, unless the app is in front and open (it sends then, and [left] plans again). In
         * front but locked it comes too (Opus P319): the person may leave without unlocking. Then the next window's
         * reminder is planned, so a second decision never runs out unsaid. At night: silent, and the reminder still owed.
         * Every window ended: silent too (there is nothing left to send). [late]: the job of a window's own reminder.
         */
        internal fun remind(context: Context, late: Boolean = false) {
            val app = context.applicationContext
            alone(app) { remindAlone(app, late) }
        }

        private fun remindAlone(app: Context, late: Boolean) {
            // Planned again all the same: a crash after this never calls [left].
            if (inFront && Session.isOpen) return plan(app)
            val sounds = SignedDecision.daytime(now(), zone()) && SignedDecision.stillWaiting(times(app, ENDS), now()) > 0
            // Opus b137: the silent entry from leaving goes first, so this one sounds (only-alert-once would hush it).
            if (sounds) NotificationManagerCompat.from(app).cancel(ENTRY_ID)
            if (!post(app, silent = !sounds)) return
            if (sounds) {
                val before = times(app, REMINDED).filter { it > now() }
                val reminded = before + SignedDecision.remindedNow(times(app, ENDS), before, now(), zone(), late)
                prefs(app).edit(commit = true) { putString(REMINDED, reminded.distinct().joinToString(",")) }
            }
            plan(app)
        }

        /** The entry with the kept count; false when none is shown (nothing is kept, no key, alerts blocked, a sign-out due). */
        @SuppressLint("MissingPermission") // checked by AlertCenter.allowed()
        private fun post(app: Context, silent: Boolean): Boolean {
            // P331, P323: from the tap on "Sign out" to the end of its wipe what waits is to be erased: nothing is said and the
            // entry shown goes. Every entry passes here. Asked without a lock: a wipe that hangs never holds this up.
            if (Account.signOutDue(app)) return false.also { cancel(app) }
            // Owner's review of P319: decisions whose own window ended are left out of the count.
            val words = SignedDecision.awayWords(times(app, ENDS), now()) ?: return false.also { cancel(app) }
            if (!PhoneLock.hasKey(app) || !AlertCenter.allowed(app)) return false
            app.getSystemService(NotificationManager::class.java).createNotificationChannel(
                NotificationChannel(CHANNEL, "Approvals: waiting to send", NotificationManager.IMPORTANCE_DEFAULT).apply {
                    description = "A decision saved on this phone waits to be sent. Normal sound."
                },
            )
            val open = Intent(app, MainActivity::class.java).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_CLEAR_TOP or Intent.FLAG_ACTIVITY_SINGLE_TOP)
            val entry = NotificationCompat.Builder(app, CHANNEL)
                .setSmallIcon(R.drawable.ic_bell)
                .setContentTitle(words)
                .setContentIntent(PendingIntent.getActivity(app, ENTRY_ID, open, FLAGS))
                .setAutoCancel(true)
                .setOnlyAlertOnce(true)
                .setSilent(silent)
                .setCategory(NotificationCompat.CATEGORY_REMINDER)
                // Safe to show in full on a locked phone: it holds nothing but a count.
                .setVisibility(NotificationCompat.VISIBILITY_PUBLIC)
            NotificationManagerCompat.from(app).notify(ENTRY_ID, entry.build())
            return true
        }
    }
}
