package com.example.erp.app

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.unit.dp
import com.example.erp.core.Signup

/**
 * b102, test builds only (src/debug; More → Test builds only): the sign-in key made from an administrator's
 * single-use first-enrolment invitation (sign-in service contract 5), so a phone can become a test account's key phone
 * on a test site where no administrator has a key phone to approve a sign-up. The link is pasted here or opened (the
 * app link brings it here); it is read with core `Signup.invitation` (https, this ERP host, the invite path, the
 * fragment only, the app's own flow) and held in memory only: `remember`, never the saved state, never shown, kept or
 * logged. The key is made by the sign-up's own steps ([SignupDesk.testInvitation]); the fingerprint question names
 * the account, and another person's data on this phone is named and wiped only on the tap. A real build has none of
 * this (TestParts in src/release draws nothing; checkReleaseContents).
 */
@Composable
internal fun InvitedKeyScreen(here: InviteHere?) {
    var pasted by remember { mutableStateOf("") }
    var wrong by remember { mutableStateOf(false) }
    Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(Look.Gap)) {
        Column(Modifier.widthIn(max = 640.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) {
            Text(Tool.INVITE.title, style = MaterialTheme.typography.headlineMedium, color = Look.Ink)
            Notice(StatusKind.INFO, "Test builds only. For a test site where no administrator has a key phone yet. Your administrator sends you an invitation link privately. It works once, for 24 hours.")
            if (here == null) {
                Notice(StatusKind.INFO, "This build has no login service, so no key can be made here.")
                return@Column
            }
            val desk = here.desk
            val offered = desk.offered
            // A phone that holds its key takes no second invitation (it would replace the confirmed key's record).
            val holds = desk.hasKey && !desk.enrolling
            when {
                holds -> Notice(StatusKind.OK, HOLDS_KEY)
                desk.enrolling -> desk.enrolName?.let { Text("The key is for $it.", style = MaterialTheme.typography.bodyLarge, color = Look.Ink) }
                offered != null -> Notice(StatusKind.INFO, "An invitation link opened the app. Tap Make my key to use it.")
                else -> OutlinedTextField(
                    pasted, { pasted = it; wrong = false }, Modifier.fillMaxWidth().keyField(), label = { Text("Invitation link (hidden)") },
                    singleLine = true, textStyle = MaterialTheme.typography.bodyLarge, shape = RoundedCornerShape(Look.Corner),
                    // Never learnt by the keyboard, never shown on the screen.
                    keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Password, autoCorrectEnabled = false),
                    visualTransformation = PasswordVisualTransformation(),
                )
            }
            if (wrong) Notice(StatusKind.WARN, NOT_AN_INVITATION)
            desk.erases?.let { Notice(StatusKind.WARN, "This phone holds the work of $it. The new key is for ${desk.enrolName ?: "another account"}. Making this key erases everything of $it on this phone, also anything not sent yet, and signs $it out. Go on only if that is right.") }
            if (desk.tryKey) Notice(StatusKind.INFO, tryKeyWords(desk.name.orEmpty()))
            desk.busyWords?.let { Notice(StatusKind.WAIT, it) }
            (desk.trouble ?: desk.words.takeIf { !desk.enrolling })?.let { Notice(StatusKind.WARN, it) }
            // P395: the key of an earlier link whose answer was lost, tried on the person's tap.
            if (desk.tryKey) MainButton("Sign in with fingerprint", { desk.signIn(here.keys) }, forward = true, enabled = desk.busy == null)
            if (!holds) MainButton("Make my key", {
                if (desk.enrolling) {
                    desk.makeAgain(here.keys)
                } else {
                    val given = offered ?: Signup.invitation(pasted.trim(), desk.erpHost)
                    if (given == null) {
                        wrong = true
                    } else {
                        pasted = ""
                        desk.testInvitation(given, here.keys)
                    }
                }
            }, forward = true, enabled = desk.busy == null)
        }
    }
}

internal const val NOT_AN_INVITATION = "That is not an invitation link for this company system. Copy the whole link from your administrator's message and paste it again."
