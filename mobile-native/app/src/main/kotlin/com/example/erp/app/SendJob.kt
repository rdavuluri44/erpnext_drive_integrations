package com.example.erp.app

import android.app.job.JobInfo
import android.app.job.JobParameters
import android.app.job.JobScheduler
import android.app.job.JobService
import android.content.ComponentName
import android.content.Context
import android.net.NetworkCapabilities
import android.net.NetworkRequest
import android.security.keystore.KeyPermanentlyInvalidatedException
import android.util.Base64
import android.util.Log
import com.example.erp.core.BackgroundSend
import com.example.erp.core.PassEnd
import com.example.erp.core.Reply
import com.example.erp.core.Requests
import com.example.erp.core.Transport
import java.security.KeyStore
import javax.crypto.Cipher
import javax.crypto.SecretKey
import javax.crypto.spec.GCMParameterSpec
import kotlin.concurrent.thread

/**
 * BG-1 (plan sections 5 to 7; core `BackgroundSend`): the platform's own job scheduler runs one send pass when a
 * validated network is there, with the phone locked or the app closed. One job, one ID ([ID]: planned again, it
 * replaces the one planned), kept across a restart, backoff 30 s doubling, **no extras**: the system's job file holds
 * the job's ID and its condition, never an entry, a token or a person. It sends only the outbox's own items, with the
 * send-only token alone, and only the calls the token takes; it shows, reads, downloads and decides nothing, posts no
 * notification, and touches neither the open app's session nor the fingerprint lock's clocks or misses.
 */
class SendJob : JobService() {
    override fun onStartJob(params: JobParameters): Boolean {
        val app = applicationContext
        thread(name = "send-job") {
            // b56 S3b: 0 to 60 s at random first, so the phones of one site do not all send in the same second when
            // signal returns (or one wake-up reaches them all).
            try {
                Thread.sleep(com.example.erp.core.Spread.SHARED.firstSend())
            } catch (e: InterruptedException) {
                Thread.currentThread().interrupt()
            }
            val end = runOnce(app)
            jobFinished(params, end == PassEnd.AGAIN)
        }
        return true
    }

    /** The phone took the network away (or the time ran out): planned again by the system, with its backoff. */
    override fun onStopJob(params: JobParameters): Boolean = true

    companion object {
        const val ID = 4301
        private const val BACKOFF_MS = 30_000L
        private const val TAG = "SendJob"

        /** Plans the job (what waits goes when a network is there). Replaces the one planned. Not once a sign-out is due (P331). */
        fun plan(context: Context) {
            val app = context.applicationContext
            if (Account.signOutDue(app)) return
            val network = NetworkRequest.Builder()
                .addCapability(NetworkCapabilities.NET_CAPABILITY_INTERNET)
                .addCapability(NetworkCapabilities.NET_CAPABILITY_VALIDATED)
                .build()
            val job = JobInfo.Builder(ID, ComponentName(app, SendJob::class.java))
                .setRequiredNetwork(network)
                .setPersisted(true)
                .setBackoffCriteria(BACKOFF_MS, JobInfo.BACKOFF_POLICY_EXPONENTIAL)
                .build()
            app.getSystemService(JobScheduler::class.java)?.schedule(job)
        }

        /** At every wipe, and when nothing waits. */
        fun cancel(context: Context) {
            context.applicationContext.getSystemService(JobScheduler::class.java)?.cancel(ID)
        }

        /** The token's connection: the header alone, never `Authorization`; `request_status` and `waiting` (A1) as reads. Its second: [HttpTransport.callAs]'s `go`. */
        internal var connect: (String, () -> Boolean) -> Transport = { token, go ->
            if (BuildConfig.SERVER.isEmpty()) Transport { _, _, _ -> Reply.NoConnection("no server address is set in this build") }
            else HttpTransport(BuildConfig.SERVER).let { http ->
                Transport { method, args, trackingId -> http.callWithSendToken(token, method, args, trackingId, read = method == Requests.STATUS || method == com.example.erp.core.Approvals.WAITING, go = go) }
            }
        }

        /**
         * The lock's key, read without a fingerprint: true when it is there, false when the chip destroyed it (a new
         * fingerprint, no screen lock), null when the key store did not answer (a passing fault: nothing is decided).
         */
        internal var lockKey: (Context) -> Boolean? = ::lockKeyNow

        /** The phone's clocks now (the outbox's reading: wall time, time since boot, boot count); a test sets its own. */
        internal var clock: (Context) -> com.example.erp.core.ClockMark = { OutboxStore.of(it).phoneClock() }

        /**
         * One pass. K7: a lock key gone or destroyed (a fingerprint added, the screen lock removed, the key erased) sends
         * nothing and empties this safe; the open app shows why at its next opening. No token, nothing it may send: done.
         */
        internal fun runOnce(context: Context): PassEnd {
            // P331 (the owner's agent's review of a697b1608) and P323 (Opus re-review of a508a5c75, 2): a sign-out is asked for
            // or its wipe is not finished ([Account.signOutDue] asks both): the wipe takes what waits, unsent.
            if (Account.signOutDue(context)) return PassEnd.DONE
            val alive = if (PhoneLock.hasKey(context)) lockKey(context) else false
            if (alive == null) return PassEnd.AGAIN
            if (!alive) {
                SendSafe.wipe(context)
                return PassEnd.DONE
            }
            val token = SendBox.token(context) ?: return PassEnd.DONE
            PrivateLink.load(context) // b108 (PN20): this process may not have the open app's settings: the kept hold rule
            // b58 (Lanes L8): the server asked every call to wait (Retry-After): the job comes back later, with its backoff.
            // Each call's own hold answers at once in HttpTransport, as for the open app (b56 S10).
            if (APP_HOLDS.busyMs() > 0) return PassEnd.AGAIN
            if (!SendBox.sending.compareAndSet(false, true)) return PassEnd.AGAIN
            try {
                val box = SendBox.items(context) ?: return PassEnd.STOPPED
                // P331: read before every call too, for a sign-out asked for while this pass runs. The mark first, then the token
                // (the review of b33d59e38): the wipe takes the token and clears the mark last, so once it is done the token is gone.
                val goes = { !Account.signOutDue(context) && SendBox.token(context)?.token == token.token }
                val server = connect(token.token, goes) // asked again when a call that waited for its turn leaves (P333)
                val line = Transport { method, args, id -> if (goes()) server.call(method, args, id) else Reply.NoConnection("this sign-in is over") }
                var end = BackgroundSend.pass(
                    token.user, box.items, line, clock(context), SendBox.offset(context),
                    markTried = { SendBox.markTried(context, it.id) },
                    answer = { answer ->
                        SendBox.answer(context, answer)
                        // P336: the wait ended here; the open app only tells it later ([OutboxStore] adoptAnswers). After the answer is kept, and no fault of it goes on.
                        runCatching { box.items.firstOrNull { it.id == answer.id }?.let { Speed.waited(it, if (BackgroundSend.told(answer, it).ok) "done" else "refused", { clock(context) }, SendBox.offset(context)) } }
                    },
                    drop = { id, forGood -> SendBox.drop(context, id, forGood) },
                )
                // P288: then the site entries and exits waiting, with the same token.
                if (end != PassEnd.TOKEN_ENDED) when (com.example.erp.app.fence.FenceWatch.send(context, token.user, line)) {
                    com.example.erp.core.FenceTimes.Step.DONE -> Unit
                    com.example.erp.core.FenceTimes.Step.KEEP -> if (end == PassEnd.DONE) end = PassEnd.AGAIN
                    com.example.erp.core.FenceTimes.Step.TOKEN_ENDED -> end = PassEnd.TOKEN_ENDED
                }
                if (end == PassEnd.TOKEN_ENDED) SendBox.forgetToken(context)
                // Nothing left: it is not planned again until the open app keeps something.
                if (end == PassEnd.DONE && SendBox.ids(context)?.isEmpty() == true && !com.example.erp.app.fence.FenceWatch.waiting(context)) cancel(context)
                return end
            } finally {
                SendBox.sending.set(false)
                Speed.flush(waitMs = 5_000) // P336: this process may end right after
            }
        }

        /**
         * N1: at an unlocked start answer for [user], through [call] (the sign-in's own connection), a send-only token
         * when none is kept, it is another person's or a day old; sealed at once in the second safe, never anywhere
         * else. Nothing kept when the second safe cannot be made or the answer cannot be read: the next start asks again.
         * Then the job is planned when something waits. Blocks.
         */
        fun issue(context: Context, user: String, call: Transport, now: () -> Long = System::currentTimeMillis) {
            if (BackgroundSend.issueDue(SendBox.token(context), user, now()) && SendSafe.ready(context)) {
                val reply = call.call(BackgroundSend.ISSUE, emptyMap(), java.util.UUID.randomUUID().toString())
                val got = (reply as? Reply.Answer)?.takeIf { it.status in 200..299 }?.let { BackgroundSend.issued(it.fields, user, now()) }
                // B1: a refusal (`phone_only`, `key_suspended`, an unreadable answer) leaves no token and no copies; no
                // answer at all keeps what is held until the next start.
                if (got != null) SendBox.keepToken(context, got) else if (reply is Reply.Answer) SendBox.forgetToken(context)
                // A1: the background check of "what waits for me" only when the server lets the token read it.
                if (got != null) WaitCheck.follow(context, (reply as Reply.Answer).fields["calls"])
            }
            // Planned again at every start answer while something waits (a job the system dropped comes back).
            if (SendBox.token(context)?.user == user && (SendBox.items(context)?.items?.isNotEmpty() == true || com.example.erp.app.fence.FenceWatch.waiting(context))) plan(context)
        }

        private fun lockKeyNow(context: Context): Boolean? = try {
            val wrapped = PhoneLock.keyId(context)?.let { Base64.decode(it, Base64.NO_WRAP) }
            val key = KeyStore.getInstance(PhoneLock.STORE).apply { load(null) }.getKey(PhoneLock.ALIAS, null) as? SecretKey
            if (wrapped == null || wrapped.size <= PhoneLock.IV_BYTES || key == null) false
            else {
                // Opening for decryption needs no fingerprint; the chip refuses a key it destroyed.
                Cipher.getInstance(PhoneLock.AES_GCM).init(Cipher.DECRYPT_MODE, key, GCMParameterSpec(128, wrapped, 0, PhoneLock.IV_BYTES))
                true
            }
        } catch (e: KeyPermanentlyInvalidatedException) {
            false
        } catch (e: Exception) { // the phone's key store throws more kinds than it documents: not a destroyed key
            Log.e(TAG, "the lock's key did not answer", e)
            null
        }
    }
}
