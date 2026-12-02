// SPDX-License-Identifier: AGPL-3.0-or-later
// Reference implementation for ERP Mobile's own passkey (P82). Written by the owner's AI agent (Claude).
package com.example.erp.app.appkey

import android.content.Intent
import androidx.fragment.app.FragmentActivity
import com.example.erp.appkey.Enrolment
import com.example.erp.appkey.ErpService
import com.example.erp.appkey.InviteLink
import com.example.erp.appkey.KeyKind
import com.example.erp.appkey.KeyRecord
import com.example.erp.appkey.OAuthClient
import com.example.erp.appkey.OtherDeviceAssertion
import com.example.erp.appkey.OtherDeviceSigner
import com.example.erp.appkey.OwnSignIn
import com.example.erp.appkey.SignCounter
import com.example.erp.appkey.SignInService
import com.example.erp.appkey.SignupClient
import com.example.erp.appkey.TokenAnswer
import com.example.erp.appkey.UrlConnectionHttp

/**
 * The public values a build knows (set privately when the app is built, like `erpServer`; never in this repository):
 * the sign-in service's address, the ERP's address, the app's OpenID Connect client and its return App Link.
 */
class AppKeyConfig(val signIn: String, val erp: String, val clientId: String, val redirectUri: String)

/**
 * How the app would use the reference, in one place. Every call blocks (network and prompt): run it on a background
 * thread. Not wired into the app: the developer adapts it to the app's screens, its safe and its HttpTransport.
 */
class AppKeys(activity: FragmentActivity, config: AppKeyConfig) {
    private val http = UrlConnectionHttp()
    private val service = SignInService(config.signIn)
    private val erp = ErpService(config.erp)
    private val client = OAuthClient(config.clientId, config.redirectUri)
    private val authenticator = AndroidAuthenticator(activity)
    private val records = FileKeyRecords(activity)
    private val counter = SignCounter(records)

    val signup = SignupClient(http, erp)

    /**
     * The invitation App Link (`https://<ERP host>/erp-mobile-invite#itoken=...&flow=...`), from an intent or from
     * `status`'s `invitation_url`: enrol at once. A link of any other form is ignored (null).
     */
    fun enrolFrom(link: String): KeyRecord? {
        val invitation = InviteLink.parse(link, erp.host) ?: return null
        // On FlowStop.Denied the app acts on its code (RefusalCode.whatTheAppDoes); for APP_KEY_REFUSED Enrolment has
        // already deleted the new key, and the invitation is spent.
        return Enrolment(http, service, authenticator, records).run(invitation)
    }

    fun enrolFrom(intent: Intent): KeyRecord? = intent.dataString?.let { enrolFrom(it) }

    /** 3a: the app signs itself in (odd counter). FlowStop.Denied carries the code (APP_KEY_SIGNIN_REFUSED: offer enrolment). */
    fun signIn(username: String, kind: KeyKind = KeyKind.PHONE): TokenAnswer = try {
        OwnSignIn(http, service, client, authenticator, records, counter).run(username, kind)
    } catch (e: KeyInvalidated) {
        // A fingerprint was added: Android invalidated the key. It never works again; forget it and ask for a re-key.
        records.read(kind)?.let { authenticator.deleteKey(it.alias) }
        records.delete(kind)
        throw e
    }

    /** 3b: sign for another device (QR, or Android 14's passkey-provider route): even counter, phone key only. */
    fun signForOtherDevice(rpId: String, clientDataHash: ByteArray, allowCredentials: List<String>): OtherDeviceAssertion =
        OtherDeviceSigner(authenticator, records, counter).sign(rpId, clientDataHash, allowCredentials)
}
