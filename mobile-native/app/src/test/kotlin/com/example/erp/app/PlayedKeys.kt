package com.example.erp.app

import android.os.SystemClock
import java.io.InputStream
import java.io.OutputStream
import java.security.Key
import java.security.KeyStoreException
import java.security.KeyStoreSpi
import java.security.Provider
import java.security.Security
import java.security.UnrecoverableKeyException
import java.security.cert.Certificate
import java.util.Collections
import java.util.Date
import java.util.Enumeration
import org.robolectric.util.ReflectionHelpers

/**
 * P323: the test computer has no Android key store, and a wipe now asks it whether the keys are gone. This one only
 * deletes and lists names ([names]); everything else it refuses, as the missing key store did before, so no other test
 * changes. Played: [silent] (the chip does not answer for these names), [stays] (it says yes, but keeps them)
 * and [blind] (its list is empty whatever it holds, as Android's when it cannot list). With [holds] it also gives keys
 * out, and fails as Android's own store does (read in its source for 12, 14 and 15).
 */
internal object PlayedKeys {
    val names: MutableSet<String> = Collections.synchronizedSet(mutableSetOf())
    @Volatile var silent: Set<String> = emptySet()
    @Volatile var stays: Set<String> = emptySet()
    @Volatile var blind = false

    /** What asking for a key gives: the key, null (not found), or what is thrown ([fault], [destroyed]). Null: the store refuses, as ever. */
    @Volatile var holds: ((alias: String) -> Key?)? = null

    /** Android's KM_ERROR_SECURE_HW_COMMUNICATION_FAILED. */
    const val NO_CHIP = -49

    /** Android's response code VALUE_CORRUPTED, which the app reads as `ERROR_KEY_CORRUPTED`. */
    const val DAMAGED = 8

    /** The store's error with the cause Android gives ([code]: 4, a system error; [NO_CHIP], the chip could not be reached; [DAMAGED], not a passing one). */
    fun fault(code: Int = 4): Throwable = UnrecoverableKeyException("Failed to obtain information about key").initCause(
        ReflectionHelpers.callConstructor(
            android.security.KeyStoreException::class.java,
            ReflectionHelpers.ClassParameter.from(Int::class.javaPrimitiveType, code), ReflectionHelpers.ClassParameter.from(String::class.java, "no answer"),
        ),
    )

    /** The chip destroyed the key: the same exception, without a cause. */
    fun destroyed(): Throwable = UnrecoverableKeyException("User changed or deleted their auth credentials")

    /**
     * The moments a key's use was asked for, by the phone's played clock, which stands still while one look tries several
     * providers and moves only in a pause: [now] is the number of the look going on (1, 2, ...).
     */
    class Looks {
        private val moments = Collections.synchronizedSet(linkedSetOf<Long>())
        val count: Int get() = moments.size

        fun now(): Int {
            moments += SystemClock.elapsedRealtime()
            return count
        }
    }

    /** A new phone for every test ([TestErpApp]). */
    fun fresh() {
        names.clear()
        silent = emptySet()
        stays = emptySet()
        blind = false
        holds = null
        Security.removeProvider(PhoneLock.STORE)
        Security.addProvider(Played)
    }

    @Suppress("DEPRECATION") // the newer constructor is not on every Android this app runs on
    private object Played : Provider(PhoneLock.STORE, 1.0, "the tests' key store") {
        init {
            putService(object : Service(this, "KeyStore", PhoneLock.STORE, Names::class.java.name, null, null) {
                override fun newInstance(constructorParameter: Any?): Any = Names()
            })
        }
    }

    private class Names : KeyStoreSpi() {
        private fun no(): Nothing = throw KeyStoreException("the test computer has no key store")

        override fun engineLoad(stream: InputStream?, password: CharArray?) = Unit
        override fun engineDeleteEntry(alias: String) {
            if (alias in silent) throw KeyStoreException("the chip did not answer")
            if (alias !in stays) names -= alias
        }
        override fun engineAliases(): Enumeration<String> = Collections.enumeration(if (blind) emptyList() else names.toList())

        /** As Android's: false for every error, never thrown. */
        override fun engineContainsAlias(alias: String): Boolean = (holds ?: no()).let { runCatching { it(alias) }.getOrNull() != null }
        override fun engineGetKey(alias: String, password: CharArray?): Key? = (holds ?: no())(alias)
        override fun engineGetCertificateChain(alias: String?): Array<Certificate> = no()
        override fun engineGetCertificate(alias: String?): Certificate = no()
        override fun engineGetCertificateAlias(cert: Certificate?): String = no()
        override fun engineGetCreationDate(alias: String?): Date = no()
        override fun engineIsKeyEntry(alias: String?): Boolean = no()
        override fun engineIsCertificateEntry(alias: String?): Boolean = no()
        override fun engineSize(): Int = no()
        override fun engineSetKeyEntry(alias: String?, key: Key?, password: CharArray?, chain: Array<out Certificate>?) { no() }
        override fun engineSetKeyEntry(alias: String?, key: ByteArray?, chain: Array<out Certificate>?) { no() }
        override fun engineSetCertificateEntry(alias: String?, cert: Certificate?) { no() }
        override fun engineStore(stream: OutputStream?, password: CharArray?) { no() }
    }
}

/** [act] on a phone that says it has Android's [sdk]. */
internal fun onAndroid(sdk: Int, act: () -> Unit) {
    val before = android.os.Build.VERSION.SDK_INT
    fun says(level: Int) = org.robolectric.util.ReflectionHelpers.setStaticField(android.os.Build.VERSION::class.java, "SDK_INT", level)
    says(sdk)
    try {
        act()
    } finally {
        says(before)
    }
}

/** The app of every test: Robolectric takes the class named Test + the app's own name by itself. */
internal class TestErpApp : ErpApp() {
    init {
        PlayedKeys.fresh() // before onCreate, which may finish a wipe
    }
}
