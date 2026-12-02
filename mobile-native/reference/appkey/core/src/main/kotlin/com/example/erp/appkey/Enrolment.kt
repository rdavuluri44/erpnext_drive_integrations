// SPDX-License-Identifier: AGPL-3.0-or-later
// Reference implementation for ERP Mobile's own passkey (P82). Written by the owner's AI agent (Claude).
package com.example.erp.appkey

import java.security.interfaces.ECPublicKey

/** A key just made in secure hardware: its alias, public key and attestation chain (leaf first, DER). */
class NewKey(val alias: String, val publicKey: ECPublicKey, val chain: List<ByteArray>)

/**
 * The phone's half: Android Keystore and the biometric prompt (android/…/AppKeyStore.kt and BiometricSigner.kt).
 * Blocking: the flows run on a background thread, and [sign] waits while the prompt is shown on the main thread.
 */
interface Authenticator {
    /** A new EC P-256 signing key in StrongBox or the TEE, its attestation challenge [attestationChallenge]. */
    fun createKey(kind: KeyKind, attestationChallenge: ByteArray): NewKey

    /** ECDSA SHA-256 over [data] (DER signature) with the key [alias], after the person's strong biometric. */
    fun sign(alias: String, data: ByteArray): ByteArray

    fun deleteKey(alias: String)
}

/** The two enrolment flows and the kind of key each makes (CONTRACT.md sections 2 and 9). */
enum class EnrolmentFlow(val slug: String, val kind: KeyKind) {
    PHONE("erp-mobile-enrollment", KeyKind.PHONE),
    TABLET("erp-tablet-enrollment", KeyKind.TABLET),
    ;

    companion object {
        fun of(slug: String): EnrolmentFlow? = entries.firstOrNull { it.slug == slug }
    }
}

/**
 * The enrolment (CONTRACT.md section 2): open the invitation, make the key for this registration's challenge, send
 * the attestation, send it a second time to the prompt step, done. The flow does not sign the app in.
 *
 * Runs against [service], the app's configured sign-in service, never an address from the invitation link.
 */
class Enrolment(
    private val http: Http,
    private val service: SignInService,
    private val authenticator: Authenticator,
    private val records: KeyRecordStore,
) {
    fun run(invitation: Invitation): KeyRecord {
        val flow = FlowExecutor(http, service, invitation.flow.slug, "itoken=" + invitation.token, CookieJar())

        // 1. Open the invitation: the standard creation options.
        val first = flow.get()
        if (first.text("component") != "ak-stage-authenticator-webauthn") throw FlowStop.Unexpected(first.text("component"))
        val options = first.objOrNull("registration") ?: throw FlowStop.Unexpected("no registration options")
        val rpId = options.objOrNull("rp")?.text("id")
        if (rpId != service.rpId) throw FlowStop.Refused("the registration names another relying party ID")
        val challenge = options.text("challenge")?.takeIf { B64Url.isBare(it) } ?: throw FlowStop.Unexpected("no challenge")
        val userHandle = options.objOrNull("user")?.text("id")?.takeIf { B64Url.isBare(it) } ?: throw FlowStop.Unexpected("no user.id")
        val algs = options.list("pubKeyCredParams").mapNotNull { (it as? Map<*, *>)?.get("alg") as? Long }
        if (algs.isNotEmpty() && COSE_ES256.toLong() !in algs) throw FlowStop.Refused("the service does not take ES256")

        // 2. The client data first: its hash is the key's attestation challenge, so the key is made for this
        //    registration only.
        val clientData = ClientData.create(challenge, service.origin)
        val key = authenticator.createKey(invitation.flow.kind, ClientData.hash(clientData))
        try {
            val credentialId = Registration.newCredentialId()
            val authData = AuthData.registration(service.rpId, credentialId, CoseKey.ec2(key.publicKey))
            val signature = authenticator.sign(key.alias, Registration.toSign(authData, clientData))
            val attestation = Registration.attestationObject(authData, signature, key.chain)

            val second = flow.post(Registration.answer(credentialId, clientData, attestation))
            when (second.text("component")) {
                "ak-stage-prompt" -> Unit
                "ak-stage-authenticator-webauthn" -> throw FlowStop.AskedAgain("ak-stage-authenticator-webauthn", FlowExecutor.errors(second))
                else -> throw FlowStop.Unexpected(second.text("component"))
            }
            val fields = second.list("fields").mapNotNull { (it as? Map<*, *>)?.get("field_key") }
            if (fields.isNotEmpty() && !fields.containsAll(listOf("app_key_attestation_object", "app_key_client_data"))) {
                throw FlowStop.Unexpected("a prompt without the attestation fields")
            }

            // 3. The same attestation again, for the service's full check.
            val third = flow.post(Registration.secondAnswer(clientData, attestation))
            if (third.text("component") != "xak-flow-redirect") {
                if (third.text("component") == "ak-stage-prompt") throw FlowStop.AskedAgain("ak-stage-prompt", FlowExecutor.errors(third))
                throw FlowStop.Unexpected(third.text("component"))
            }

            // 4. Done: keep the record (counter 0), then remove this kind's previous key from the phone. The service
            //    removed its copy of the previous phone key in the same step.
            val previous = records.read(invitation.flow.kind)
            val record = KeyRecord(invitation.flow.kind, key.alias, B64Url.encode(credentialId), userHandle, service.rpId, 0)
            records.write(record)
            if (previous != null && previous.alias != key.alias) authenticator.deleteKey(previous.alias)
            return record
        } catch (e: Exception) {
            // Any stop after the key was made: the key never serves. For APP_KEY_REFUSED the service deleted its
            // copy; an unfinished attempt's copy is removed by the service when the next invitation is opened.
            authenticator.deleteKey(key.alias)
            throw e
        }
    }
}
