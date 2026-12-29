package com.example.erp.app

import android.app.job.JobInfo
import android.app.job.JobParameters
import android.app.job.JobScheduler
import android.app.job.JobService
import android.content.ComponentName
import android.content.Context
import android.net.NetworkCapabilities
import android.net.NetworkRequest
import com.example.erp.core.Alerts
import com.example.erp.core.Approvals
import com.example.erp.core.BackgroundSend
import com.example.erp.core.Reply
import com.example.erp.core.Spread
import java.util.UUID
import kotlin.concurrent.thread

/**
 * A1, A2 (approval alerts under server load, 17 Dec 2026): the backup for a lost push while the app is closed. Every
 * 15 minutes (P321) with a validated network (one that was missed while offline runs when the network is back), and
 * once after Google threw pushes away ([now]), the phone reads "what waits for me" (`waiting`) with the send-only token
 * ([SendJob]'s pattern: the platform's job scheduler, no extras in the job file). Something new without an alert gets
 * one alert that rings once, with the count only ([AlertCenter.checked]).
 *
 * Nothing runs signed out (no token) or once a sign-out was asked for ([Account.signOutDue]), for another person, past the offline hours ([Account.copiesHidden]), without the
 * lock's key, while the app is open (it reads Inbox itself), or while the server asks to wait. Planned only while the
 * server lists `waiting` among the token's calls (its answer to `send_token_issue`; listed since P297): taken off that
 * list, every phone's check stops at its next start.
 */
class WaitCheck : JobService() {
    override fun onStartJob(params: JobParameters): Boolean {
        val app = applicationContext
        thread(name = "wait-check") {
            val once = params.jobId == NOW_ID
            // The one check after lost pushes: 0 to 60 s at random, so the phones of one site do not all ask in the same
            // second when signal returns. The 15-minute job is spread by its flex window instead (no wake lock held waiting).
            if (once) {
                try {
                    Thread.sleep(Spread.SHARED.firstSend())
                } catch (e: InterruptedException) {
                    Thread.currentThread().interrupt()
                }
            }
            // P321: the 15-minute job never tries again early (a busy server gets no extra calls); the next round is near.
            jobFinished(params, runOnce(app) && once)
        }
        return true
    }

    override fun onStopJob(params: JobParameters): Boolean = true

    companion object {
        const val ID = 4302
        const val NOW_ID = 4303

        /** The call's name as the server lists it among the token's `calls`. */
        const val CALL = "waiting"
        /** P321 (MD, 21 Dec 2026: "every 15 min"): the platform's shortest period, with its shortest flex. */
        internal const val PERIOD_MS = 15 * 60_000L
        internal const val FLEX_MS = 5 * 60_000L
        private const val BACKOFF_MS = 5 * 60_000L

        private fun scheduler(context: Context) = context.applicationContext.getSystemService(JobScheduler::class.java)

        private fun job(context: Context, id: Int) = JobInfo.Builder(id, ComponentName(context.applicationContext, WaitCheck::class.java))
            .setRequiredNetwork(NetworkRequest.Builder().addCapability(NetworkCapabilities.NET_CAPABILITY_INTERNET).addCapability(NetworkCapabilities.NET_CAPABILITY_VALIDATED).build())
            .setBackoffCriteria(BACKOFF_MS, JobInfo.BACKOFF_POLICY_EXPONENTIAL)

        /**
         * At an unlocked start's new token ([SendJob.issue]): planned when the server's [calls] (its answer's `calls`)
         * list `waiting`, else none. One already planned keeps its time.
         */
        fun follow(context: Context, calls: String?) {
            if ((ServerAttendance.nested(calls) as? List<*>)?.contains(CALL) != true) return cancel(context)
            val scheduler = scheduler(context) ?: return
            if (scheduler.getPendingJob(ID) == null) scheduler.schedule(job(context, ID).setPersisted(true).setPeriodic(PERIOD_MS, FLEX_MS).build())
        }

        /** A2: one check as soon as a network is there; nothing when the check is not planned (the server does not take it). */
        fun now(context: Context) {
            val scheduler = scheduler(context) ?: return
            if (scheduler.getPendingJob(ID) != null) scheduler.schedule(job(context, NOW_ID).build())
        }

        /** At every wipe and when the token goes. */
        fun cancel(context: Context) {
            scheduler(context)?.apply { cancel(ID); cancel(NOW_ID) }
        }

        /** Past the offline hours: nothing is read or shown until the open app has the server's answer again. */
        internal var hidden: (Context) -> Boolean = { Account.of(it).copiesHidden() }

        /** Whose data this phone holds. */
        internal var person: (Context) -> String? = { Account.of(it).user }

        /** The site's time zone, in which the server counts `seq` (P321). */
        internal var zone: (Context) -> java.time.ZoneId? = { Account.of(it).siteZone() }

        /** The server's time as this phone expects it (P321): counted on from the last start answer; after a restart the phone's clock. */
        internal var expected: (Context) -> Long = { Account.of(it).serverNow() }

        /** One check. True: try again later (no answer, the server busy or asking to wait, the key store silent). */
        internal fun runOnce(context: Context): Boolean {
            if (Session.isOpen || !PhoneLock.hasKey(context) || Account.signOutDue(context)) return false
            // A key the chip destroyed: nothing here; the send job empties the safe (K7).
            if (!(SendJob.lockKey(context) ?: return true)) return false
            val kept = SendBox.look(context)
            if (kept.silent) return true
            val token = kept.sends ?: return false.also { cancel(context) }
            if (token.user != person(context) || hidden(context)) return false
            PrivateLink.load(context)
            if (APP_HOLDS.busyMs() > 0) return true
            val same = { SendBox.holds(context, token) }
            val goes = { !Account.signOutDue(context) && same() == true }
            val reply = SendJob.connect(token.token, goes).call(Approvals.WAITING, emptyMap(), UUID.randomUUID().toString())
            // Signed out during the call: its answer rings nothing, keeps nothing and ends no later sign-in's token.
            // While the key store does not answer nothing is decided on it: later.
            if (Account.signOutDue(context)) return false
            if (!(same() ?: return true)) return false
            if (reply !is Reply.Answer) return true
            // Only the ERP's own refusal of the token (its codes, J9) forgets it with its copies, which also ends this check
            // (review of c8c89ccc: it would otherwise ask 96 times a day without end). A redirect or a bare 401 is the
            // gateway, not the ERP (a gateway without the token's route sends it to the sign-in): never a reason to drop
            // the token the send job needs (owner's review of 700b175f, #473); the next round asks again.
            if (BackgroundSend.step(null, reply.fields["code"]) == BackgroundSend.Step.TOKEN_ENDED) {
                return SendBox.ifStill(same) { SendBox.forgetToken(context) } == null
            }
            // The server no longer lets the token read `waiting`: the check stops until a start answer lists it again.
            if (reply.fields["code"] == "send_only") return SendBox.ifStill(same) { cancel(context) } == null
            if (reply.status !in 200..299) return reply.status == 429 || reply.status >= 500
            // A damaged answer shows nothing and keeps nothing (fail closed); the next check reads again.
            // P321: under the token only the marks come (P297), so they are read alone, not as Inbox rows.
            val listed = Alerts.listedMarks(ServerAttendance.nested(reply.fields["items"])) ?: return false
            AlertCenter.checked(context, listed, Alerts.readAt(reply.serverMs, reply.tookMs, expected(context), zone(context)))
            return false
        }
    }
}
