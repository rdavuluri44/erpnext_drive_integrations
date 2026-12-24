package com.example.erp.app

import java.io.InputStream
import java.io.OutputStream
import java.security.Key
import java.security.KeyStoreException
import java.security.KeyStoreSpi
import java.security.Provider
import java.security.Security
import java.security.cert.Certificate
import java.util.Collections
import java.util.Date
import java.util.Enumeration

/**
 * P323: the test computer has no Android key store, and a wipe now asks it whether the keys are gone. This one only
 * deletes and lists names ([names]); everything else it refuses, as the missing key store did before, so no other test
 * changes. Played: [silent] (the chip does not answer for these names), [stays] (it says yes, but keeps them)
 * and [blind] (its list is empty whatever it holds, as Android's when it cannot list).
 */
internal object PlayedKeys {
    val names: MutableSet<String> = Collections.synchronizedSet(mutableSetOf())
    @Volatile var silent: Set<String> = emptySet()
    @Volatile var stays: Set<String> = emptySet()
    @Volatile var blind = false

    /** A new phone for every test ([TestErpApp]). */
    fun fresh() {
        names.clear()
        silent = emptySet()
        stays = emptySet()
        blind = false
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

        override fun engineContainsAlias(alias: String?): Boolean = no()
        override fun engineGetKey(alias: String?, password: CharArray?): Key = no()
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

/** The app of every test: Robolectric takes the class named Test + the app's own name by itself. */
internal class TestErpApp : ErpApp() {
    init {
        PlayedKeys.fresh() // before onCreate, which may finish a wipe
    }
}
