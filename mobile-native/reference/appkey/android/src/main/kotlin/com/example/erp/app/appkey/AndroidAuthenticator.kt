// SPDX-License-Identifier: AGPL-3.0-or-later
// Reference implementation for ERP Mobile's own passkey (P82). Written by the owner's AI agent (Claude); not built or
// run on a phone yet: adapt it into the app, then test it on the phones of the trial (see the README).
package com.example.erp.app.appkey

import android.content.pm.PackageManager
import android.os.Build
import android.os.Looper
import android.security.keystore.KeyGenParameterSpec
import android.security.keystore.KeyInfo
import android.security.keystore.KeyPermanentlyInvalidatedException
import android.security.keystore.KeyProperties
import android.security.keystore.StrongBoxUnavailableException
import androidx.biometric.BiometricManager.Authenticators.BIOMETRIC_STRONG
import androidx.biometric.BiometricPrompt
import androidx.core.content.ContextCompat
import androidx.fragment.app.FragmentActivity
import com.example.erp.appkey.Authenticator
import com.example.erp.appkey.B64Url
import com.example.erp.appkey.KeyKind
import com.example.erp.appkey.NewKey
import java.security.KeyFactory
import java.security.KeyPairGenerator
import java.security.KeyStore
import java.security.PrivateKey
import java.security.SecureRandom
import java.security.Signature
import java.security.interfaces.ECPublicKey
import java.security.spec.ECGenParameterSpec
import java.util.concurrent.CountDownLatch

/** The key is gone or can no longer be used (a fingerprint was added, so Android invalidated it): re-key. */
class KeyInvalidated : Exception("this phone's key can no longer be used; ask for a re-key")

/** The prompt ended without a match. [code] is BiometricPrompt's error code; [cancelled] when the person stopped it. */
class BiometricStopped(val code: Int, message: String) : Exception(message) {
    val cancelled: Boolean
        get() = code == BiometricPrompt.ERROR_USER_CANCELED || code == BiometricPrompt.ERROR_NEGATIVE_BUTTON || code == BiometricPrompt.ERROR_CANCELED
}

/** The key is not in secure hardware on this phone: the service would refuse it (`not-secure-hardware`). */
class NoSecureHardware : Exception("this phone cannot keep the key in its secure chip")

/**
 * ERP Mobile's key in Android Keystore (CONTRACT.md section 1):
 * - EC P-256, purpose SIGN only, digest SHA-256, generated on the phone (never imported);
 * - StrongBox when the phone has it, else the TEE;
 * - a strong biometric at every use: `setUserAuthenticationRequired(true)` with
 *   `setUserAuthenticationParameters(0, AUTH_BIOMETRIC_STRONG)` (Android 11 and newer; on 9 and 10 the validity -1,
 *   which there means "every use, biometric only"), and `setInvalidatedByBiometricEnrollment(true)`;
 * - the attestation challenge is SHA-256 of this registration's client data, so the attestation is bound to it.
 * Signing shows BiometricPrompt with a CryptoObject around the Signature, one prompt per signature.
 *
 * [sign] blocks until the person answers the prompt: call the flows from a background thread, never the main one.
 */
class AndroidAuthenticator(
    private val activity: FragmentActivity,
    private val promptTitle: String = "Confirm with your fingerprint",
) : Authenticator {
    private val hasStrongBox = activity.packageManager.hasSystemFeature(PackageManager.FEATURE_STRONGBOX_KEYSTORE)

    private fun store() = KeyStore.getInstance(STORE).apply { load(null) }

    override fun createKey(kind: KeyKind, attestationChallenge: ByteArray): NewKey {
        val alias = "appkey-" + kind.name.lowercase() + "-" + B64Url.encode(ByteArray(9).also { SecureRandom().nextBytes(it) })
        try {
            generate(alias, attestationChallenge, hasStrongBox)
        } catch (e: StrongBoxUnavailableException) {
            generate(alias, attestationChallenge, false)
        }
        // Read back what the phone really did; the service checks the attestation anyway, this only fails early
        // with a clear message instead of a spent invitation.
        val private = store().getKey(alias, null) as PrivateKey
        val info = KeyFactory.getInstance(private.algorithm, STORE).getKeySpec(private, KeyInfo::class.java)
        @Suppress("DEPRECATION")
        val inChip = if (Build.VERSION.SDK_INT >= 31) {
            info.securityLevel == KeyProperties.SECURITY_LEVEL_TRUSTED_ENVIRONMENT || info.securityLevel == KeyProperties.SECURITY_LEVEL_STRONGBOX
        } else {
            info.isInsideSecureHardware
        }
        if (!inChip) {
            deleteKey(alias)
            throw NoSecureHardware()
        }
        val chain = store().getCertificateChain(alias)?.map { it.encoded }.orEmpty()
        val public = store().getCertificate(alias).publicKey as ECPublicKey
        return NewKey(alias, public, chain)
    }

    private fun generate(alias: String, challenge: ByteArray, strongBox: Boolean) {
        val spec = KeyGenParameterSpec.Builder(alias, KeyProperties.PURPOSE_SIGN)
            .setAlgorithmParameterSpec(ECGenParameterSpec("secp256r1"))
            .setDigests(KeyProperties.DIGEST_SHA256)
            .setUserAuthenticationRequired(true)
            .setInvalidatedByBiometricEnrollment(true)
            .setAttestationChallenge(challenge)
        if (Build.VERSION.SDK_INT >= 30) {
            spec.setUserAuthenticationParameters(0, KeyProperties.AUTH_BIOMETRIC_STRONG)
        } else {
            @Suppress("DEPRECATION")
            spec.setUserAuthenticationValidityDurationSeconds(-1)
        }
        if (strongBox) spec.setIsStrongBoxBacked(true)
        KeyPairGenerator.getInstance(KeyProperties.KEY_ALGORITHM_EC, STORE).apply { initialize(spec.build()) }.generateKeyPair()
    }

    override fun sign(alias: String, data: ByteArray): ByteArray {
        check(Looper.myLooper() != Looper.getMainLooper()) { "sign blocks for the prompt: call it off the main thread" }
        val key = store().getKey(alias, null) as? PrivateKey ?: throw KeyInvalidated()
        val signature = Signature.getInstance("SHA256withECDSA")
        try {
            signature.initSign(key)
        } catch (e: KeyPermanentlyInvalidatedException) {
            throw KeyInvalidated()
        }
        val done = CountDownLatch(1)
        var authorised: Signature? = null
        var stopped: Exception? = null
        activity.runOnUiThread {
            val prompt = BiometricPrompt(
                activity,
                ContextCompat.getMainExecutor(activity),
                object : BiometricPrompt.AuthenticationCallback() {
                    override fun onAuthenticationSucceeded(result: BiometricPrompt.AuthenticationResult) {
                        authorised = result.cryptoObject?.signature
                        done.countDown()
                    }

                    override fun onAuthenticationError(errorCode: Int, errString: CharSequence) {
                        stopped = BiometricStopped(errorCode, errString.toString())
                        done.countDown()
                    }
                    // onAuthenticationFailed: a miss; the prompt stays open and the person tries again.
                },
            )
            val info = BiometricPrompt.PromptInfo.Builder()
                .setTitle(promptTitle)
                .setNegativeButtonText("Cancel")
                // Strong biometric only: never the device PIN (the key would not open with it anyway).
                .setAllowedAuthenticators(BIOMETRIC_STRONG)
                .build()
            prompt.authenticate(info, BiometricPrompt.CryptoObject(signature))
        }
        done.await()
        stopped?.let { throw it }
        val ready = authorised ?: throw BiometricStopped(BiometricPrompt.ERROR_CANCELED, "no signature")
        ready.update(data)
        return ready.sign() // DER-encoded ECDSA, as WebAuthn wants for ES256
    }

    override fun deleteKey(alias: String) {
        runCatching { store().deleteEntry(alias) }
    }

    private companion object {
        const val STORE = "AndroidKeyStore"
    }
}

