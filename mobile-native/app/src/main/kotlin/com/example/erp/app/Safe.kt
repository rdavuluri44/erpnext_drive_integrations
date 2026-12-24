package com.example.erp.app

import android.annotation.SuppressLint
import android.content.Context
import android.util.Base64
import androidx.core.content.edit
import com.example.erp.core.Seal

/**
 * The app's safe: the one place where anything secret is kept on the phone (the sign-in tokens first). Every value
 * is locked with the data key that only a fingerprint match releases ([Session]), so while the app is locked the
 * stored file is unreadable, also to the app itself. Nothing here is in a backup (the app has none). It is emptied
 * when the key is erased or made anew ([PhoneLock]) and on sign-out. [file]: [FILE], or [COPIES] for the kept copies.
 */
class Safe(context: Context, file: String = FILE) {
    private val prefs = context.applicationContext.getSharedPreferences(file, Context.MODE_PRIVATE)

    /**
     * [values] written and [removed] gone in one write, all or none (b34: a kept copy with its list). False when the
     * app is locked: nothing is written, and never in the clear.
     */
    @SuppressLint("UseKtx") // the suggested form hides whether the write succeeded
    fun put(values: Map<String, String>, removed: Collection<String> = emptyList()): Boolean {
        val edit = prefs.edit()
        for ((name, value) in values) {
            val sealed = Session.withKey { Seal.seal(it, name, value.toByteArray()) } ?: return false
            edit.putString(name, Base64.encodeToString(sealed, Base64.NO_WRAP))
        }
        removed.forEach { edit.remove(it) }
        // False too when the phone could not write it (storage full): the caller must not believe it is kept.
        return edit.commit()
    }

    /** One value; false when the app is locked or the phone could not write it. */
    fun put(name: String, value: String): Boolean = put(mapOf(name to value))

    /** The names stored (b34: to find a kept copy outside the copies' list); works while locked. */
    fun names(): Set<String> = prefs.all.keys

    /** Null when the app is locked, when nothing is stored, or when what is stored was not locked with this key. */
    fun get(name: String): String? {
        val sealed = prefs.getString(name, null)?.let { runCatching { Base64.decode(it, Base64.NO_WRAP) }.getOrNull() } ?: return null
        return Session.withKey { Seal.open(it, name, sealed) }?.toString(Charsets.UTF_8)
    }

    /**
     * As [get], but what is stored and does not open with the open key (damaged) reads as "", which no kept value is: so
     * null is only "nothing stored" or "the app is locked", and a locked app is never taken for damage (P370).
     */
    fun read(name: String): String? {
        val sealed = prefs.getString(name, null) ?: return null
        val opened = Session.withKey { key ->
            runCatching { Base64.decode(sealed, Base64.NO_WRAP) }.getOrNull()?.let { Seal.open(key, name, it) } ?: ByteArray(0)
        }
        return opened?.toString(Charsets.UTF_8)
    }

    /** One value goes (the tokens when the server ended the sign-in). Works while locked: removing needs no key. */
    fun remove(name: String) = prefs.edit(commit = true) { remove(name) }

    /** The sealed text kept under [name], never opened: only to tell whether it changed (the outbox's memory). */
    fun sealed(name: String): String? = prefs.getString(name, null)

    companion object {
        const val FILE = "safe"

        /** b34: the copies kept for reading offline ([KeptCopies]), sealed the same way in their own file, wiped with the safe. */
        const val COPIES = "safe-copies"

        /** b61: mail's own sealed file (its sign-in, its session, the recent mail kept: [MailLink]), wiped with the safe. */
        const val MAIL = "safe-mail"

        /** P323: runs in [wipe] after its first part; replaced in tests only, to play a wipe that stops half-way with an error. */
        internal var wipeFault: () -> Unit = {}

        /**
         * Works while locked too: emptying needs no key. The kept copies and the private-network node (b94) go with it.
         * P323: false when the safe's file, or one of the parts that go with it, could not be emptied.
         */
        fun wipe(context: Context): Boolean {
            val node = PrivateLink.wipe(context) // b94: the private-network node leaves; its sealed state and folder go
            wipeFault() // P323: nothing outside tests
            val emptied = clear(context, FILE)
            DrawnWaiting.count = 0 // P298: the drawn fences that wait were in it (a key erase ends here too)
            val photos = ProofPhotos.wipe(context) // the outbox's proof photos, each in its own sealed file, go with it
            val copies = KeptCopies.wipe(context) // under its lock: never between a copy's check and its write; the lanes' hold too (b58)
            val mail = MailLink.wipe(context) // under its lock: a mail call on its way writes nothing afterwards
            val maps = ServerSiteMaps.wipe(context) // b144: the kept site maps and their open copies
            val ownFace = com.example.erp.face.OwnFaceKeep.wipe(context) // P349: the person's own face copy goes with the safe (its consent is in it)
            return emptied && node && photos && copies && mail && maps && ownFace // P323: each part reports whether it was done
        }

        /** P323: false when the file could not be emptied. */
        @SuppressLint("UseKtx") // the suggested form hides whether the file was emptied
        fun clear(context: Context, file: String): Boolean = context.applicationContext.getSharedPreferences(file, Context.MODE_PRIVATE).edit().clear().commit()
    }
}
