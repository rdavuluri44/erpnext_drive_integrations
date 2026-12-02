// SPDX-License-Identifier: AGPL-3.0-or-later
// Reference implementation for ERP Mobile's own passkey (P82). Written by the owner's AI agent (Claude).
package com.example.erp.appkey

/*
 * The signature counter that tells the sign-in service which route a sign-in took (P173; CONTRACT.md section 3):
 *   odd  - the app signs itself in on this device (3a);
 *   even - the app signs another device in: a computer by QR, or a browser through Android's passkey-provider route,
 *          also a browser on this same phone (3b).
 * Every assertion carries a number above the last one sent with that key (the service refuses one that does not
 * grow), so the app keeps the last number per key in its private storage and steps to the next odd or even one.
 * A tablet key only ever signs in its own tablet: odd always; the app refuses to make an even one.
 */

/** Which route a sign-in takes. */
enum class Route { OWN_SIGN_IN, OTHER_DEVICE }

/** The two kinds of enrolled key (CONTRACT.md sections 8.1 and 9). */
enum class KeyKind { PHONE, TABLET }

object CounterRule {
    /**
     * The smallest number above [last] whose parity names [route]: odd for [Route.OWN_SIGN_IN], even for
     * [Route.OTHER_DEVICE]. 0 is never sent (it is the count at enrolment, and the service never takes 0 for the phone).
     */
    fun next(last: Long, route: Route): Long {
        require(last in 0..AuthData.MAX_COUNT) { "a stored counter is 0 to 2^32 - 1" }
        var n = last + 1
        if (routeOf(n) != route) n += 1
        if (n > AuthData.MAX_COUNT) throw CounterExhausted()
        return n
    }

    /** The route a counter names, as the service reads it (`route_of` in app_keys.py). */
    fun routeOf(count: Long): Route = if (count % 2 == 1L) Route.OWN_SIGN_IN else Route.OTHER_DEVICE
}

/** 2^32 sign-ins with one key: the key is used up; re-key (CONTRACT.md section 9). Not reachable in practice. */
class CounterExhausted : Exception("this key's signature counter is used up; make a new key (re-key)")

/** No record for this key on the phone, so the next number cannot be known: never guess, make a new key. */
class CounterMissing : Exception("this phone has no counter for the key; make a new key (re-key)")

/** A tablet key signs in only its own tablet (`tablet-not-for-qr`); the app refuses before it signs. */
class TabletNotForOtherDevices : Exception("a tablet key signs in only this tablet")

/**
 * What the app keeps about its enrolled key, in its private storage (never in a backup: a restored, older counter
 * would make every sign-in fail until a re-key). [lastCount] is the last signature counter sent.
 */
data class KeyRecord(
    val kind: KeyKind,
    /** The Keystore alias of the private key. */
    val alias: String,
    /** base64url, as sent in `id` and `rawId`. */
    val credentialId: String,
    /** The `user.id` of the enrolment's creation options (base64url), sent back as `userHandle`. */
    val userHandle: String,
    /** The relying party ID the key was made for (the sign-in host). */
    val rpId: String,
    val lastCount: Long,
) {
    init {
        require(B64Url.isBare(credentialId) && B64Url.isBare(userHandle)) { "credential ID and user handle are base64url" }
        require(lastCount in 0..AuthData.MAX_COUNT)
    }
}

/** Where the app keeps its key records. The app's version writes atomically to private, non-backed-up storage. */
interface KeyRecordStore {
    fun read(kind: KeyKind): KeyRecord?

    /** Replaces the record of [record]'s kind; returns only once it is durably written. */
    fun write(record: KeyRecord)

    fun delete(kind: KeyKind)
}

/** The counter, stepped and stored before the number is used (a crash afterwards only leaves a gap, never a repeat). */
class SignCounter(private val store: KeyRecordStore) {
    /** The number for the next assertion of the [kind] key on [route]. Written before it is returned. */
    @Synchronized
    fun reserve(kind: KeyKind, route: Route): Long {
        if (kind == KeyKind.TABLET && route != Route.OWN_SIGN_IN) throw TabletNotForOtherDevices()
        val record = store.read(kind) ?: throw CounterMissing()
        val next = CounterRule.next(record.lastCount, route)
        store.write(record.copy(lastCount = next))
        if (store.read(kind)?.lastCount != next) throw IllegalStateException("the counter could not be stored")
        return next
    }
}
