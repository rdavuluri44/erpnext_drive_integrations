package com.example.erp.app

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.padding
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import com.example.erp.core.KeyLoss
import com.example.erp.core.RekeyReason
import com.example.erp.core.SignInFailure
import com.example.erp.core.Signup
import com.example.erp.core.SignupRecord
import com.example.erp.core.SignupState
import com.example.erp.core.Welcome
import com.example.erp.core.signedOut
import java.time.LocalDateTime
import java.time.ZoneOffset

/**
 * Test builds only: every Welcome screen with made-up data, so each can be seen and tapped without a server or a
 * key. Every button leads to the situation it would lead to for real. No key is made, no photo taken (the camera is
 * never started here) and nothing is sent. The real screens are reached from the door (cleanup list).
 */
enum class Situation(val label: String) {
    NEW("new here"),
    FORM("the form"),
    FORM_PROBLEMS("the form, problems"),
    WAITING("waiting, manager"),
    HALF("waiting, admin"),
    APPROVED("approved, no link"),
    LINK_LOST("approved, link lost"),
    MAKE_KEY("making the key"),
    OFFLINE("waiting, offline"),
    REFUSED("refused"),
    EXPIRED("ran out"),
    SIGN_IN("sign in"),
    SIGN_IN_STARTED("sign-in started"),
    SIGN_IN_ENDED("sign-in ended"),
    SIGN_IN_NO_COUNT("sign in, key lost its count"),
    WORKING("signing in"),
    STUCK("sign-in stuck"),
    UPDATE("update needed"),
    MAKE_LOCK("lock key"),
    WEAK_PHONE("weak phone"),
    UNLOCK("has a key"),
    MISS("after a miss"),
    UNLOCK_OFFLINE("key, offline"),
    GONE("key gone"),
    REKEY_FORM("new phone, the form"),
    FACE_NEEDED("new phone, face check"),
    FACE_MATCHED("new phone, face matched"),
}

@Composable
fun WelcomePreviewScreen(now: LocalDateTime = LocalDateTime.now()) {
    var situation by rememberSaveable { mutableStateOf(Situation.NEW) }
    val ends = now.plusDays(3).toInstant(ZoneOffset.UTC)
    fun asked(state: SignupState) = SignupRecord("x".repeat(48), "042517", state, ends)
    fun rekeyed(state: SignupState) = SignupRecord("x".repeat(48), null, state, ends)
    val record = when (situation) {
        Situation.FACE_NEEDED -> rekeyed(SignupState.FACE_NEEDED)
        Situation.FACE_MATCHED -> rekeyed(SignupState.FACE_MATCHED)
        Situation.WAITING, Situation.OFFLINE -> asked(SignupState.PENDING_IDENTITY)
        Situation.HALF -> asked(SignupState.IDENTITY_CONFIRMED)
        Situation.APPROVED, Situation.LINK_LOST -> asked(SignupState.APPROVED)
        Situation.REFUSED -> asked(SignupState.REFUSED)
        Situation.EXPIRED -> asked(SignupState.EXPIRED)
        else -> null
    }
    val facts = WelcomeFacts(
        account = "name@example.com",
        user = "name@example.com",
        now = now,
        triesLeft = if (situation == Situation.MISS) 3 else null,
        offlineHours = if (situation == Situation.UNLOCK_OFFLINE) 8 else null,
        keyProblem = if (situation == Situation.WEAK_PHONE) "it has no fingerprint sensor of the strong kind." else null,
        trouble = when (situation) {
            Situation.OFFLINE -> SignupDesk.CANNOT_CHECK
            Situation.SIGN_IN_NO_COUNT -> AppKey.NO_COUNT
            else -> null
        },
        newKey = situation == Situation.SIGN_IN_NO_COUNT,
        oldKey = situation == Situation.GONE,
        server = "erp.example.com",
        keyFor = "name@example.com",
        problems = if (situation == Situation.FORM_PROBLEMS) mapOf("email" to "Enter your work mail address, like name@example.com.", "photo" to "Take a photo of your face.") else emptyMap(),
        // The stand-in asks nothing by itself: "Check now" moves it on.
        pollMs = null,
    )
    val actions = WelcomeActions(
        requestAccess = { situation = Situation.FORM },
        send = { situation = Situation.WAITING },
        closeForm = { situation = Situation.NEW },
        // Never the camera here: the stand-in answers no photo.
        takePhoto = { done -> done(null) },
        checkAgain = {
            situation = when (situation) {
                Situation.WAITING -> Situation.HALF
                Situation.HALF -> Situation.MAKE_KEY
                else -> Situation.WAITING
            }
        },
        startAgain = { situation = Situation.FORM },
        requestAgain = { situation = Situation.NEW },
        makeKey = { situation = Situation.UNLOCK },
        makeAppKey = { situation = Situation.WORKING },
        unlock = { situation = if (situation == Situation.MISS) Situation.GONE else Situation.MISS },
        signIn = { situation = Situation.WORKING },
        signInBrowser = null,
        tryAgain = { situation = Situation.WORKING },
        signOut = { situation = Situation.SIGN_IN },
        rekey = { situation = Situation.REKEY_FORM },
        sendRekey = { situation = Situation.FACE_NEEDED },
        // Never the camera here: the stand-in's face check matches at once.
        faceCheck = { situation = Situation.FACE_MATCHED },
        sendPhotosAgain = { situation = Situation.FACE_MATCHED },
        setUpAgain = { situation = Situation.GONE },
    )
    val signIn = Welcome.NeedsSignIn()
    val welcome = when (situation) {
        Situation.SIGN_IN, Situation.SIGN_IN_NO_COUNT -> signIn
        Situation.SIGN_IN_STARTED -> Welcome.NeedsSignIn(started = true)
        Situation.SIGN_IN_ENDED -> Welcome.NeedsSignIn(SignInFailure.ENDED.sentence)
        Situation.WORKING -> Welcome.Working
        Situation.STUCK -> Welcome.Stuck(SignInFailure.NO_CONNECTION.sentence, retry = true)
        Situation.UPDATE -> Welcome.UpdateApp("0.1.0", "0.2.0")
        Situation.MAKE_LOCK, Situation.WEAK_PHONE -> Welcome.MakeKey
        Situation.UNLOCK, Situation.MISS, Situation.UNLOCK_OFFLINE -> Welcome.Unlock
        Situation.GONE -> Welcome.KeyGone(KeyLoss.MISSES)
        else -> signedOut(
            signIn, hasKey = false, signup = record, enrolling = situation == Situation.MAKE_KEY,
            form = situation == Situation.FORM || situation == Situation.FORM_PROBLEMS,
            words = if (situation == Situation.LINK_LOST) record?.let { Signup.words(it, linkLost = true) } else null,
            rekey = if (situation == Situation.REKEY_FORM) Welcome.ReKey(RekeyReason.LOST_KEY) else null,
        )
    }
    Column(Modifier.fillMaxSize()) {
        Column(Modifier.padding(horizontal = Look.Gap, vertical = 8.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
            Text("Welcome preview", style = MaterialTheme.typography.bodyMedium, color = Look.Ink)
            OutlineButton(
                "Situation: ${situation.label}",
                { situation = Situation.entries[(situation.ordinal + 1) % Situation.entries.size] },
            )
        }
        Box(Modifier.weight(1f)) { WelcomeScreen(welcome, facts, actions) }
    }
}
