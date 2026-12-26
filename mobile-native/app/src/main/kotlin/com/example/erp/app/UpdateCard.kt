package com.example.erp.app

import android.content.Context
import android.content.Intent
import android.os.SystemClock
import android.provider.Settings
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableLongStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.core.content.edit
import androidx.core.net.toUri
import com.example.erp.core.SelfUpdate
import com.example.erp.core.UpdateNews
import com.example.erp.core.UpdateOffer
import com.example.erp.core.UpdateSaid
import com.example.erp.core.UpdateStep
import com.example.erp.core.UpdateTap
import com.example.erp.core.UpdateWords
import com.example.erp.face.PhoneEnv
import java.time.LocalDate

/**
 * P384: what the person taps on the update's card and page, and what goes on by itself while the app is in front
 * ([goOn]). It opens nothing by itself: Android's settings page and Android's question come only after a tap. "Later" is
 * kept with the phone's display settings, as a day only.
 */
class UpdateDesk(
    private val context: Context,
    private val open: (List<Intent>) -> Boolean,
    private val today: () -> Long = { LocalDate.now().toEpochDay() },
    private val metered: () -> Boolean = { PhoneEnv.metered(context) },
    /** U40: asks the company system which release it names now; then, on the main thread, whether to go on with [news]. */
    private val ask: (then: (goOn: Boolean) -> Unit) -> Unit,
    private val begin: (UpdateOffer, mobileData: Boolean, anyway: Boolean) -> Unit,
) {
    private val prefs = displaySettings(context)

    /** The last start answer's word about updates; null before one. */
    var news by mutableStateOf<UpdateNews?>(null)
    private var later by mutableLongStateOf(prefs.getLong(LATER, -1))
    private var settingOpened by mutableStateOf(false)
    private var beganAt = 0L

    /** The app was updated since it was last opened: said until the person's OK. */
    var updated by mutableStateOf(prefs.getBoolean(AppUpdate.DONE, false))
        private set

    /** "Later" was tapped today. */
    val aside: Boolean get() = later == today()

    /** There is something to say at all: a release this app can install, or one just installed. */
    val shown: Boolean get() = updated || news?.offer != null

    /** Something to draw on the first page: not what the person put off until tomorrow, nor a release refused before. */
    fun onFirstPage(step: UpdateStep) = updated || (shown && stepOf(step) == step && !(aside && step in PUT_OFF))

    /** U41: in place of the offer of a release this phone refused before: why. */
    fun stepOf(step: UpdateStep): UpdateStep = if (step != UpdateStep.OFFER) step else news?.offer?.let { AppUpdate.refused(context, it) } ?: step

    fun said(now: UpdateNow): UpdateSaid? {
        if (updated) return UpdateSaid(UpdateWords.UPDATED, UpdateTap.OK)
        val offer = news?.offer ?: return null
        val step = stepOf(now.step)
        val all = UpdateWords.said(step, now.done, now.total, now.waiting, offer.required, settingOpened, AppUpdate.failures > 1, news?.address)
        return if (step != now.step) all.copy(taps = emptyList()) else if (aside) all.copy(taps = all.taps - UpdateTap.LATER) else all
    }

    fun tap(tap: UpdateTap) {
        when (tap) {
            UpdateTap.NOW -> go(anyway = AppUpdate.now.value.step == UpdateStep.UNSENT)
            UpdateTap.AGAIN -> if (AppUpdate.now.value.step == UpdateStep.NOT_THE_RELEASE) askFirst() else go()
            UpdateTap.GO_ON, UpdateTap.WAIT -> go()
            UpdateTap.MOBILE -> {
                AppUpdate.mobileFor = news?.offer?.sha256
                go()
            }
            UpdateTap.WIFI -> putOff()
            UpdateTap.LATER -> {
                putOff()
                stop()
            }
            UpdateTap.STOP -> stop()
            UpdateTap.OK ->
                if (updated) {
                    prefs.edit { remove(AppUpdate.DONE) }
                    updated = false
                } else {
                    putOff()
                    stop()
                }
            UpdateTap.SETTING -> {
                settingOpened = true
                open(listOf(Intent(Settings.ACTION_MANAGE_UNKNOWN_APP_SOURCES, "package:${context.packageName}".toUri()), Intent(Settings.ACTION_SECURITY_SETTINGS)))
            }
            UpdateTap.ANDROID -> AppUpdate.now.value.confirm?.let { if (!open(listOf(it))) AppUpdate.notOpened(context) }
        }
    }

    /** U40. Without an answer the row stays as it was, for another tap; a sign-out meanwhile ends it. */
    private fun askFirst() {
        val before = AppUpdate.now.value
        val asking = UpdateNow(UpdateStep.CHECKING)
        AppUpdate.now.value = asking
        ask { goOn ->
            if (AppUpdate.now.value === asking) {
                AppUpdate.now.value = if (goOn) UpdateNow(UpdateStep.OFFER) else before
                if (goOn) go()
            }
        }
    }

    private fun stop() {
        AppUpdate.mobileFor = null
        AppUpdate.stop(context)
    }

    private fun putOff() {
        later = today()
        prefs.edit { putLong(LATER, later) }
    }

    private fun go(anyway: Boolean = false) {
        val offer = news?.offer ?: return
        beganAt = SystemClock.elapsedRealtime()
        begin(offer, offer.sha256 == AppUpdate.mobileFor, anyway)
    }

    /** At every return to the front and once a minute while the app is there: an update the person began goes on (U11). */
    fun goOn() {
        updated = prefs.getBoolean(AppUpdate.DONE, false) // Android may tell it only after the app was opened again
        later = prefs.getLong(LATER, -1) // gone with a wipe
        // U34: Android has the file and says nothing.
        if (AppUpdate.now.value.step == UpdateStep.HANDED && !AppUpdate.busy && SystemClock.elapsedRealtime() - AppUpdate.handedAt >= SelfUpdate.ANSWER_MS) AppUpdate.stop(context)
        val offer = news?.offer ?: return
        val step = AppUpdate.now.value.step
        if (AppUpdate.busy || step !in SelfUpdate.BY_ITSELF || !AppUpdate.wanted(context, offer)) return
        if (Recover.online == false) return AppUpdate.unfinished(context, offer)
        if (step == UpdateStep.ASK_DATA && metered()) return
        // A signal that came back since the last try is a reason to try at once.
        val signalAgain = step == UpdateStep.LOST && (Recover.returnedAt ?: 0) > beganAt
        if (!signalAgain && SystemClock.elapsedRealtime() - beganAt < SelfUpdate.restMs(step)) return
        go()
    }

    companion object {
        const val LATER = "update-later"
        private val PUT_OFF = setOf(UpdateStep.OFFER, UpdateStep.ALLOW, UpdateStep.ASK_DATA)
    }
}

/** The card on the first page and on This phone: an ordinary card of the page, over nothing. */
@Composable
fun UpdateCard(desk: UpdateDesk) {
    val now by AppUpdate.now.collectAsState()
    desk.said(now)?.let { Panel { UpdateWordsOf(desk.stepOf(now.step), it, desk.updated); UpdateButtons(it, desk) } }
}

/** The same card among Cockpit's cards, gone until tomorrow after "Later". */
@Composable
fun UpdateNoticeCard(desk: UpdateDesk) {
    val now by AppUpdate.now.collectAsState()
    if (desk.onFirstPage(now.step)) UpdateCard(desk)
}

/** The mark and the sentences. The words may name a tap, so they are plain ink beside the mark, as in a notice. */
@Composable
internal fun UpdateWordsOf(step: UpdateStep, said: UpdateSaid, updated: Boolean = false) {
    val kind = if (updated) StatusKind.OK else kindOf(step)
    Row(horizontalArrangement = Arrangement.spacedBy(12.dp), verticalAlignment = Alignment.Top) {
        Text(kind.mark, color = kind.color(), fontWeight = FontWeight.Bold, style = MaterialTheme.typography.bodyLarge)
        Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
            for (line in said.lines) Text(line, color = Look.Ink, style = MaterialTheme.typography.bodyLarge)
        }
    }
}

@Composable
internal fun UpdateButtons(said: UpdateSaid, desk: UpdateDesk) =
    said.taps.forEachIndexed { n, tap -> if (n == 0) MainButton(tap.label, { desk.tap(tap) }) else OutlineButton(tap.label, { desk.tap(tap) }) }

private fun kindOf(step: UpdateStep) = when (step) {
    UpdateStep.OFFER -> StatusKind.INFO
    UpdateStep.DOWNLOADING, UpdateStep.WAITING, UpdateStep.CHECKING, UpdateStep.HANDED, UpdateStep.SENDING, UpdateStep.LOST,
    UpdateStep.SERVER, UpdateStep.TOO_MANY, UpdateStep.REDIRECTED, UpdateStep.TOO_BIG -> StatusKind.WAIT
    UpdateStep.ALLOW, UpdateStep.ASK_DATA, UpdateStep.UNSENT, UpdateStep.ASKED, UpdateStep.NO_ROOM, UpdateStep.CANCELLED -> StatusKind.WARN
    else -> StatusKind.BAD
}
