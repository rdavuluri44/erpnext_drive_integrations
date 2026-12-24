package com.example.erp.app

import android.Manifest
import android.content.Context
import android.content.Intent
import android.net.Uri
import android.provider.Settings
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.ui.platform.LocalContext
import androidx.lifecycle.compose.LifecycleEventEffect
import android.content.pm.PackageManager
import android.os.BatteryManager
import android.os.Build
import android.security.keystore.KeyGenParameterSpec
import android.security.keystore.KeyInfo
import android.security.keystore.KeyProperties
import android.util.Log
import androidx.activity.compose.BackHandler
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
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.compose.LocalLifecycleOwner
import androidx.lifecycle.repeatOnLifecycle
import com.example.erp.core.Grant
import com.example.erp.core.Handed
import com.example.erp.core.NumberReceiver
import com.example.erp.core.ReceiverBeat
import com.example.erp.core.ReceiverNext
import com.example.erp.core.ReceiverSaid
import com.example.erp.core.Reply
import com.example.erp.core.Transport
import com.example.erp.core.Why
import java.security.GeneralSecurityException
import java.security.KeyFactory
import java.security.KeyPairGenerator
import java.security.KeyStore
import java.security.PrivateKey
import java.security.Signature
import java.security.spec.ECGenParameterSpec
import java.util.UUID
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.delay
import kotlinx.coroutines.withContext

/**
 * The number-check receiver's own key (S6, option A: MD, 10 December 2026): a second key, apart from the sign-in key,
 * the lock's key and the face key, under its own name. The real one is [ReceiverChip]; the tests use a software key.
 */
internal interface ReceiverKey {
    /** Makes a new key (an older one goes), with [challenge] inside its attestation; the chain, leaf first. Throws when the chip cannot. */
    fun make(challenge: ByteArray): List<ByteArray>

    /** ECDSA P-256 with SHA-256 over [bytes], DER as Android gives it; null when there is no key. Throws when the chip fails. */
    fun sign(bytes: ByteArray): ByteArray?

    fun delete()
}

/**
 * The real receiver key: EC P-256 for signing only, in StrongBox where the phone has it, else the phone's trusted
 * environment, never exported, and deliberately without a fingerprint (the MD's option A), so a locked receiver
 * phone still signs. A key the phone did not make in its chip is deleted at once. Deleted at sign-out, at a
 * different person and at the lock's erase ([forget]).
 */
internal class ReceiverChip(context: Context) : ReceiverKey {
    private val hasStrongBox = context.packageManager.hasSystemFeature(PackageManager.FEATURE_STRONGBOX_KEYSTORE)

    private fun store() = KeyStore.getInstance(PhoneLock.STORE).apply { load(null) }

    override fun make(challenge: ByteArray): List<ByteArray> {
        store().deleteEntry(ALIAS)
        val pair = ChipKey.preferStrongBox(hasStrongBox) { strongBox ->
            val spec = KeyGenParameterSpec.Builder(ALIAS, KeyProperties.PURPOSE_SIGN)
                .setAlgorithmParameterSpec(ECGenParameterSpec("secp256r1"))
                .setDigests(KeyProperties.DIGEST_SHA256)
                .setAttestationChallenge(challenge)
            if (strongBox) spec.setIsStrongBoxBacked(true)
            KeyPairGenerator.getInstance(KeyProperties.KEY_ALGORITHM_EC, PhoneLock.STORE).apply { initialize(spec.build()) }.generateKeyPair()
        }
        val store = store()
        val info = KeyFactory.getInstance(pair.private.algorithm, PhoneLock.STORE).getKeySpec(pair.private, KeyInfo::class.java)
        @Suppress("DEPRECATION")
        val inChip = if (Build.VERSION.SDK_INT >= 31) info.securityLevel.let {
            it == KeyProperties.SECURITY_LEVEL_TRUSTED_ENVIRONMENT || it == KeyProperties.SECURITY_LEVEL_STRONGBOX
        } else info.isInsideSecureHardware
        val chain = store.getCertificateChain(ALIAS)
        if (!inChip || chain.isNullOrEmpty() || !chain[0].publicKey.encoded.contentEquals(pair.public.encoded)) {
            store.deleteEntry(ALIAS)
            throw GeneralSecurityException("the phone did not make the receiver key in its chip")
        }
        return chain.map { it.encoded }
    }

    override fun sign(bytes: ByteArray): ByteArray? {
        val key = store().getKey(ALIAS, null) as? PrivateKey ?: return null
        return Signature.getInstance("SHA256withECDSA").apply { initSign(key); update(bytes) }.sign()
    }

    override fun delete() = store().deleteEntry(ALIAS)

    companion object {
        /** Its own name: never the lock's, the sign-in key's (`passkey-`) or the face key's (`face-phone`). */
        const val ALIAS = "number-receiver"

        /** Sign-out, a different person, the lock's erase: the receiver key goes too (rule 7), with the SMS listener and what waits. P323: false while the key is still in the chip or what waits is still kept. */
        fun forget(context: Context): Boolean {
            val inbox = runCatching { ReceiverInbox.forget(context) }
            val gone = ChipKey.gone(ALIAS) // whatever the inbox did
            return inbox.getOrThrow() && gone
        }
    }
}

/**
 * The receiver phone's calls (S6 / P213; rules in core `NumberReceiver`): [reader] for the key's challenge (GET),
 * [writer] for registering the key and the signed check-in, each under its own request ID, which is also the tracking
 * number. [serverNow] is the server's time in milliseconds (the phone's clock corrected to it); [battery] the level
 * and charging as the phone says them (null: not known). Every step goes on by itself where sending again is safe:
 * a key the server does not know is made and registered again once, a challenge that ran out is asked again once.
 * [signIn] is the sign-in's number ([Account.signInNumber]): a key made while the sign-in ended or changed is deleted
 * again. [reread] reads `bootstrap` again and says whether this phone is still a receiver. One call at a time (review
 * of c5bcc876): two check-ins never run together, so one can never replace the key the other is using.
 * Blocks: off the main thread.
 */
class ServerReceiver internal constructor(
    private val reader: Transport,
    private val writer: Transport,
    private val key: ReceiverKey,
    private val serverNow: () -> Long,
    private val battery: () -> Pair<String?, String?>,
    private val signIn: () -> Int = { 0 },
    private val rereadGrants: () -> Boolean = { true },
    private val waiting: HeardQueue = HeardQueue.NONE,
) {
    /** The server's word from the last check-in answer: only SMS that begin with it are kept (RV-S2). */
    @Volatile
    var word: String = NumberReceiver.WORD
        private set

    /** `bootstrap` read again: whether the admin still has this phone on as a receiver. */
    fun reread(): Boolean = rereadGrants()

    private fun id() = UUID.randomUUID().toString()

    private fun ok(reply: Reply) = reply is Reply.Answer && reply.status in 200..299

    /** A new key made and registered with the server (signed in only); a challenge that ran out: once more by itself. */
    @Synchronized
    fun register(): ReceiverSaid {
        val mine = signIn()
        repeat(2) { attempt ->
            val asked = reader.call(NumberReceiver.CHALLENGE, emptyMap(), id())
            if (!ok(asked)) return NumberReceiver.refused(asked)
            val challenge = NumberReceiver.challenge((asked as Reply.Answer).fields) ?: return unreadable()
            val chain = try {
                key.make(challenge.challenge)
            } catch (e: Exception) { // the key store throws more kinds than it documents
                Log.e(TAG, "the receiver key could not be made", e)
                return ReceiverSaid(false, AppKey.CHIP, ReceiverNext.LATER)
            }
            // The sign-in ended or changed while the key was made: the new key goes, nothing is registered.
            if (signIn() != mine) {
                forgetKey()
                return ReceiverSaid(false, Why.SIGNED_OUT.sentence, ReceiverNext.REREAD)
            }
            val args = NumberReceiver.registerArgs(chain) ?: return ReceiverSaid(false, AppKey.CHIP, ReceiverNext.LATER)
            val answer = writer.call(NumberReceiver.REGISTER, args, id())
            if (ok(answer)) return if ((answer as Reply.Answer).fields["ok"] == "true") ReceiverSaid(true, NumberReceiver.TESTING, ReceiverNext.NONE) else unreadable()
            val said = NumberReceiver.refused(answer)
            if (said.next != ReceiverNext.REGISTER || attempt == 1) return said
        }
        return unreadable() // not reached: the loop returns on its second turn
    }

    /**
     * One signed check-in, with the key set up first where there is none. A key the server does not know (none
     * registered, or another one): made and registered again, then one more check-in, by itself.
     */
    @Synchronized
    fun beat(): Pair<ReceiverSaid, ReceiverBeat?> {
        repeat(2) { attempt ->
            val requestId = id()
            val sentAt = NumberReceiver.utc(serverNow())
            val (level, charging) = battery()
            val bytes = NumberReceiver.beatBytes(level, charging, requestId, sentAt) ?: return unreadable() to null
            val signed = try {
                key.sign(bytes)
            } catch (e: Exception) { // a key the chip lost or cannot use: a new one, as for an unknown key
                Log.e(TAG, "the receiver key did not sign", e)
                null
            }
            val reply = signed?.let { NumberReceiver.beatArgs(level, charging, requestId, sentAt, NumberReceiver.signature(it)) }
                ?.let { writer.call(NumberReceiver.BEAT, it, requestId) }
            val said = when {
                reply == null -> ReceiverSaid(false, NumberReceiver.KEY_AGAIN, ReceiverNext.REGISTER)
                ok(reply) -> {
                    val beat = NumberReceiver.beat((reply as Reply.Answer).fields) ?: return unreadable() to null
                    word = beat.word
                    waiting.answered(beat.keepMs) // P310: `keep_s`, kept with the waiting messages
                    handOver() // every check-in also hands over what waits, one call at a time
                    return ReceiverSaid(true, if (beat.state == "confirmed") NumberReceiver.ON else NumberReceiver.TESTING, ReceiverNext.NONE) to beat
                }
                else -> NumberReceiver.refused(reply)
            }
            if (said.next != ReceiverNext.REGISTER || attempt == 1) return said to null
            val again = register()
            if (!again.ok) return again to null
        }
        return unreadable() to null // not reached: the loop returns on its second turn
    }

    /**
     * NR12: every message that waits, oldest first, each signed over exactly what is sent and sent under its own
     * request ID (the same on every try, so the server counts it once). Kept after no answer; an unknown key is set up
     * again once and the same message sent again. One call at a time with the check-ins.
     */
    @Synchronized
    fun handOver() {
        var registered = false
        while (true) {
            val item = waiting.all().firstOrNull() ?: return
            val bytes = NumberReceiver.receiveBytes(item.sender, item.text, item.receivedAt, item.requestId)
            if (bytes == null) { // cannot be signed (the server would refuse it): it goes
                waiting.done(item)
                continue
            }
            val signed = try {
                key.sign(bytes)
            } catch (e: Exception) { // a key the chip lost or cannot use: set up again, as for an unknown key
                Log.e(TAG, "the receiver key did not sign", e)
                null
            }
            val reply = signed?.let { NumberReceiver.receiveArgs(item.sender, item.text, item.receivedAt, item.requestId, NumberReceiver.signature(it)) }
                ?.let { writer.call(NumberReceiver.RECEIVE, it, item.requestId) }
            when (if (reply == null) Handed.REGISTER else NumberReceiver.handed(reply)) {
                Handed.SENT, Handed.DROP -> waiting.done(item)
                Handed.KEEP, Handed.STOP -> return // kept, sent again by itself at the next check-in, message or opening
                Handed.REGISTER -> {
                    if (registered || !register().ok) return
                    registered = true
                }
            }
        }
    }

    private fun forgetKey() {
        try {
            key.delete()
        } catch (e: Exception) { // the key store throws more kinds than it documents; the next wipe tries again
            Log.e(TAG, "the receiver key could not be deleted", e)
        }
    }

    private fun unreadable() = ReceiverSaid(false, Why.UNREADABLE.sentence, ReceiverNext.STOP)

    companion object {
        private const val TAG = "ServerReceiver"

        @Volatile
        private var one: ServerReceiver? = null

        /**
         * The one receiver of the app (the page, the SMS listener and the start answers share it, so its calls never run
         * together), on the signed-in connection and the server's time.
         */
        fun of(context: Context): ServerReceiver = one ?: synchronized(this) {
            one ?: run {
                val app = context.applicationContext
                val account = Account.of(app)
                ServerReceiver(
                    account.reader, account.transport, ReceiverChip(app), account::serverNow, { battery(app) }, { account.signInNumber },
                    { account.regrant(); account.granted.any { it is Grant.NumberReceiver } }, ReceiverInbox,
                ).also { one = it }
            }
        }

        /** The battery's level and whether it charges, as text (the calls carry text); null where the phone does not say. */
        fun battery(context: Context): Pair<String?, String?> {
            val manager = context.getSystemService(Context.BATTERY_SERVICE) as? BatteryManager ?: return null to null
            val level = manager.getIntProperty(BatteryManager.BATTERY_PROPERTY_CAPACITY).takeIf { it in 0..100 }
            return level?.toString() to manager.isCharging.toString()
        }
    }
}

/**
 * "Receive number checks" under More, only while the admin has this person's phone on as a receiver (`granted`
 * `number_receiver`) and someone is signed in: on opening, the receiver key is set up where needed and the phone
 * checks in, then again by itself every `every_s` while the page is in front. What happened is said in plain words
 * with its mark; nothing to retry by hand where the app retries itself.
 * The SMS permission is asked only here, by a tap on "Allow messages", with Android 13's restricted-settings steps
 * while it is missing; how many messages wait is said, never which.
 * ponytail: check-ins only while this page is open, hand-overs only while the app is open (a message, a start answer,
 * a check-in); the background job, the send-only token and the wake-up message are cleanup row 3.58.
 */
@Composable
fun ReceiverScreen(server: ServerReceiver, onLeave: () -> Unit, allowedNow: (Context) -> Boolean = ::smsAllowed) {
    val context = LocalContext.current
    var allowed by remember { mutableStateOf(allowedNow(context)) }
    // Back from the phone's settings: what was allowed there counts here at once.
    LifecycleEventEffect(Lifecycle.Event.ON_RESUME) { allowed = allowedNow(context) }
    // Asked only here, by the person's tap (plan section 3): never at install or start.
    val ask = rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) { yes -> allowed = yes }
    var said by remember { mutableStateOf<ReceiverSaid?>(null) }
    var version by remember { mutableIntStateOf(0) }
    val lifecycle = LocalLifecycleOwner.current.lifecycle
    LaunchedEffect(version) {
        lifecycle.repeatOnLifecycle(Lifecycle.State.STARTED) {
            // "Check again" reads `bootstrap` again first: a phone that is no longer a receiver leaves the page.
            if (version > 0 && !withContext(Dispatchers.IO) { server.reread() }) return@repeatOnLifecycle onLeave()
            while (true) {
                val (now, beat) = withContext(Dispatchers.IO) { server.beat() }
                said = now
                // Not a receiver now (or signed out): `bootstrap` is read again by itself, so the tool goes when the admin
                // switched this phone off; the page stays only while it is still a receiver.
                if (now.next == ReceiverNext.REREAD) {
                    if (!withContext(Dispatchers.IO) { server.reread() }) return@repeatOnLifecycle onLeave()
                    break
                }
                if (now.next == ReceiverNext.STOP) break
                // NONE, LATER and REGISTER (a key set up again that is still not known): again by itself after a while.
                // On the real clock, off the screen's own: the page stays still between check-ins.
                withContext(Dispatchers.IO) { delay((beat?.everyS ?: RETRY_S) * 1_000) }
            }
        }
    }
    BackHandler(onBack = onLeave)
    Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(Look.Gap)) {
        Column(Modifier.widthIn(max = 640.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) {
            TopBar(onBack = onLeave)
            Text(RECEIVER_TITLE, style = MaterialTheme.typography.headlineMedium, color = Look.Ink)
            Text(
                "The admin chose this phone to receive the company's number-check messages. The app hands over only those " +
                    "messages, signed by this phone's own key; your other messages never leave the phone.",
                style = MaterialTheme.typography.bodyMedium, color = Look.Muted,
            )
            when (val now = said) {
                null -> Status(StatusKind.WAIT, "Checking in.")
                else -> {
                    Status(if (now.ok) StatusKind.OK else if (now.next == ReceiverNext.LATER || now.next == ReceiverNext.REGISTER) StatusKind.WAIT else StatusKind.BAD, now.words)
                    if (now.next == ReceiverNext.STOP || now.next == ReceiverNext.REREAD) OutlineButton("Check again", onClick = { said = null; version++ })
                }
            }
            NumberReceiver.waitingWords(ReceiverInbox.count)?.let { Status(StatusKind.WAIT, it) }
            if (ReceiverInbox.unreadable) {
                var removing by remember { mutableStateOf(false) }
                Notice(StatusKind.WARN, if (removing) NumberReceiver.REMOVE_UNREADABLE else NumberReceiver.unreadableWords(allowed))
                if (removing) {
                    OutlineButton("Yes, remove them", { removing = false; ReceiverInbox.dropUnreadable(context) }, danger = true)
                    OutlineButton("No, keep them", { removing = false })
                } else OutlineButton("Remove them from this phone", { removing = true }, danger = true)
            }
            if (!allowed) {
                Status(StatusKind.BAD, NumberReceiver.NOT_ALLOWED)
                Text(NumberReceiver.ANDROID_WORDS, style = MaterialTheme.typography.bodyMedium, color = Look.Muted)
                MainButton(NumberReceiver.ALLOW, { ask.launch(Manifest.permission.RECEIVE_SMS) })
                // Android 13 and newer, an app from the download page: the question is refused until restricted
                // settings are allowed (plan section 3a). The app cannot tell that from a refusal, so the steps stay.
                Panel {
                    Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                        Text(NumberReceiver.RESTRICTED_TITLE, style = MaterialTheme.typography.titleMedium, color = Look.Ink)
                        NumberReceiver.RESTRICTED_STEPS.forEachIndexed { i, step -> Text("${i + 1}. $step", style = MaterialTheme.typography.bodyMedium, color = Look.Ink) }
                        OutlineButton(NumberReceiver.OPEN_SETTINGS, onClick = {
                            context.startActivity(Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS, Uri.fromParts("package", context.packageName, null)))
                        })
                    }
                }
            }
        }
    }
}

const val RECEIVER_TITLE = "Receive number checks"

/** Seconds until the page checks in again after no answer (the server's own default gap). */
private const val RETRY_S = 300L
