package com.example.erp.app

import androidx.compose.foundation.layout.ColumnScope
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import com.example.erp.core.ComputerChanges
import com.example.erp.core.HrRead
import com.example.erp.core.Reply
import com.example.erp.core.SAVED_BEFORE
import com.example.erp.core.SignedDecision
import com.example.erp.core.TeamDecisions
import com.example.erp.core.Why
import kotlinx.coroutines.launch

/** Why [reply] gives no list, or null when it is one to read; [Why.NOT_THERE] only when the server itself said that it has no such call. [words]: the page's own refusals, by code and the server's sentence. */
internal fun <T> noList(reply: Reply, words: (code: String?, said: String?) -> String?): Listed<T>? {
    if (reply is Reply.Answer && TeamDecisions.noCall(reply)) return Listed(null, null, why = Why.NOT_THERE)
    val found = HrRead.why(reply) ?: return null
    val answer = reply as? Reply.Answer
    val code = answer?.fields?.get("code")
    val own = words(code, answer?.message)
    val why = when {
        code == "signin_service_error" || found == Why.NOT_THERE -> Why.SERVER_FAILED // read again by itself; a gateway's 404 says nothing about the call
        own != null -> Why.NOT_ALLOWED
        else -> found
    }
    return Listed(null, own ?: why.sentence, offline = why == Why.NO_CONNECTION, why = why)
}

/**
 * What the signed steps of one page share (Mailboxes; Heads and administrators). [list]: reads the page's list; [reading],
 * [askAgain]: the page's words; [stays]: the refusals that keep the step open. They lead [onBack] to the list as read,
 * [onFresh] to one read again, [onRefused] to that with the words over it.
 */
internal class SignedSteps<T>(
    val writes: ServerAdminLists, val sign: Sign, val list: () -> Listed<T>, val reading: String, val askAgain: String, val stays: (String?) -> Boolean,
    val onBack: () -> Unit, val onFresh: () -> Unit, val onRefused: (String) -> Unit, val onNotThere: () -> Unit,
)

/**
 * One signed step: the list is read once more before the fingerprint, and nothing is signed without signal or when [moved]
 * says that it is no longer as shown.
 */
@Composable
internal fun <T> SecondLookStep(
    steps: SignedSteps<T>, title: String, key: String, moved: (T) -> String?, result: (Map<String, String?>) -> Pair<Boolean, String>,
    refusal: (code: String?, said: String?) -> String, onBack: () -> Unit, doneLabel: String = "Back to the list",
    repeated: (Map<String, String?>) -> String = { SAVED_BEFORE },
    form: @Composable ColumnScope.(key: String, submit: (AdminChange?, String?) -> Unit) -> Unit,
) {
    val scope = rememberCoroutineScope()
    var looking by remember { mutableStateOf(false) }
    // One request ID for one opening of this page and one set of fields: "Try again" repeats with it; opened again it starts new,
    // so a new fingerprint never goes with the old signature.
    DisposableEffect(key) { onDispose { AdminListIds.forget(key) } }
    // The server takes the signature this long only; after that nothing is sent again from here.
    val until = remember { longArrayOf(0L) }
    val lookThenSign: Sign = { what, done ->
        looking = true
        scope.launch {
            val now = OfflineReads.within({ Listed<T>(null, ComputerChanges.NO_SIGNAL, offline = true) }) { steps.list() }
            looking = false
            val list = now.value
            val trouble = list?.let(moved)
            when {
                now.why == Why.NOT_THERE -> steps.onNotThere()
                now.refused -> steps.onRefused(now.problem ?: Why.NOT_ALLOWED.sentence)
                list == null -> done(false, if (now.offline) ComputerChanges.NO_SIGNAL else now.problem)
                trouble != null -> steps.onRefused(trouble)
                else -> steps.sign(what) { signed, why ->
                    if (signed) until[0] = Recover.clock() + SettingsInUse.windows.signalSeconds * 1000L
                    done(signed, why)
                }
            }
        }
    }
    ChangePage(
        steps.writes, lookThenSign, title, held = false, onBack = onBack, onFresh = steps.onFresh, result = result, refusal = refusal, doneLabel = doneLabel,
        onRefused = { code, words -> (!steps.stays(code)).also { if (it) steps.onRefused(words) } },
        askAgain = steps.askAgain, askedOut = SignedDecision.noAnswer(), asksItself = { Recover.clock() < until[0] }, leavesWhenOver = true, repeated = repeated, unsureWords = ComputerChanges.TOO_LATE,
    ) { submit ->
        if (looking) Status(StatusKind.WAIT, steps.reading) else form(key, submit)
    }
}
