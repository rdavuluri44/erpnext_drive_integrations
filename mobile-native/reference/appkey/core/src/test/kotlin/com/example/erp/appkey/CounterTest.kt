// SPDX-License-Identifier: AGPL-3.0-or-later
// Tests of the app-key reference (P82). Written by the owner's AI agent (Claude).
package com.example.erp.appkey

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertThrows
import org.junit.Assert.assertTrue
import org.junit.Test
import java.util.Collections
import java.util.Random

class CounterTest {
    private val own = Route.OWN_SIGN_IN
    private val other = Route.OTHER_DEVICE

    @Test
    fun `odd for the app's own sign-in, even for another device, always above the last`() {
        assertEquals(1L, CounterRule.next(0, own))
        assertEquals(2L, CounterRule.next(0, other))
        assertEquals(3L, CounterRule.next(1, own))
        assertEquals(2L, CounterRule.next(1, other))
        assertEquals(3L, CounterRule.next(2, own))
        assertEquals(4L, CounterRule.next(2, other))
        assertEquals(1001L, CounterRule.next(999, own))
        assertEquals(1000L, CounterRule.next(999, other))
    }

    @Test
    fun `the route is read back the way the service reads it`() {
        // app_keys.route_of: odd is "app", even (0 included) is "qr".
        assertEquals(own, CounterRule.routeOf(1))
        assertEquals(own, CounterRule.routeOf(1001))
        assertEquals(other, CounterRule.routeOf(0))
        assertEquals(other, CounterRule.routeOf(1000))
    }

    @Test
    fun `any mix of sign-ins grows strictly and keeps its parity`() {
        val random = Random(82)
        var last = 0L
        repeat(10_000) {
            val route = if (random.nextBoolean()) own else other
            val next = CounterRule.next(last, route)
            assertTrue(next > last)
            assertTrue(next - last <= 2)
            assertEquals(route, CounterRule.routeOf(next))
            last = next
        }
    }

    @Test
    fun `the end of the 32-bit counter`() {
        assertEquals(AuthData.MAX_COUNT, CounterRule.next(AuthData.MAX_COUNT - 1, own))
        assertEquals(AuthData.MAX_COUNT - 1, CounterRule.next(AuthData.MAX_COUNT - 2, other))
        assertThrows(CounterExhausted::class.java) { CounterRule.next(AuthData.MAX_COUNT - 1, other) }
        assertThrows(CounterExhausted::class.java) { CounterRule.next(AuthData.MAX_COUNT, own) }
        assertThrows(IllegalArgumentException::class.java) { CounterRule.next(-1, own) }
    }

    private fun record(kind: KeyKind, last: Long = 0) = KeyRecord(kind, "a-" + kind, "Y3JlZA", "dXNlcg", TEST_RP, last)

    @Test
    fun `the number is stored before it is handed out`() {
        val store = MemoryRecords()
        store.write(record(KeyKind.PHONE))
        val counter = SignCounter(store)
        assertEquals(1L, counter.reserve(KeyKind.PHONE, own))
        assertEquals(1L, store.writes.last().lastCount)
        assertEquals(2L, counter.reserve(KeyKind.PHONE, other))
        assertEquals(3L, counter.reserve(KeyKind.PHONE, own))
        assertEquals(3L, store.read(KeyKind.PHONE)!!.lastCount)
    }

    @Test
    fun `a tablet key is never used for another device`() {
        val store = MemoryRecords()
        store.write(record(KeyKind.TABLET, 4))
        val counter = SignCounter(store)
        assertThrows(TabletNotForOtherDevices::class.java) { counter.reserve(KeyKind.TABLET, other) }
        assertEquals(4L, store.read(KeyKind.TABLET)!!.lastCount) // nothing stepped
        assertEquals(5L, counter.reserve(KeyKind.TABLET, own))
    }

    @Test
    fun `no record, no number`() {
        val store = MemoryRecords()
        assertThrows(CounterMissing::class.java) { SignCounter(store).reserve(KeyKind.PHONE, own) }
        assertNull(store.read(KeyKind.PHONE))
    }

    @Test
    fun `a store that does not keep the number stops the sign-in`() {
        val forgetful = object : KeyRecordStore {
            override fun read(kind: KeyKind) = record(kind)
            override fun write(record: KeyRecord) = Unit
            override fun delete(kind: KeyKind) = Unit
        }
        assertThrows(IllegalStateException::class.java) { SignCounter(forgetful).reserve(KeyKind.PHONE, own) }
    }

    @Test
    fun `sign-ins at the same moment never get the same number`() {
        val store = MemoryRecords()
        store.write(record(KeyKind.PHONE))
        val counter = SignCounter(store)
        val got = Collections.synchronizedList(ArrayList<Long>())
        val threads = (1..8).map { t ->
            Thread { repeat(200) { got.add(counter.reserve(KeyKind.PHONE, if ((t + it) % 2 == 0) own else other)) } }
        }
        threads.forEach { it.start() }
        threads.forEach { it.join() }
        assertEquals(got.size, got.toSet().size)
        assertNotNull(store.read(KeyKind.PHONE))
        assertEquals(got.max(), store.read(KeyKind.PHONE)!!.lastCount)
    }
}

class InviteLinkTest {
    private val host = "erp.example.test"
    private val token = "0b6a3c1e-8d2f-4f5a-9e7b-1c2d3e4f5a6b"

    @Test
    fun `the ERP's App Link gives the token and the flow`() {
        val phone = InviteLink.parse("https://$host/erp-mobile-invite#itoken=$token&flow=erp-mobile-enrollment", host)!!
        assertEquals(token, phone.token)
        assertEquals(EnrolmentFlow.PHONE, phone.flow)
        val tablet = InviteLink.parse("https://$host/erp-mobile-invite#flow=erp-tablet-enrollment&itoken=$token", host)!!
        assertEquals(EnrolmentFlow.TABLET, tablet.flow)
        assertEquals(KeyKind.TABLET, tablet.flow.kind)
        assertEquals("Invitation(erp-mobile-enrollment)", phone.toString())
    }

    @Test
    fun `any other link is ignored`() {
        val bad = listOf(
            "http://$host/erp-mobile-invite#itoken=$token&flow=erp-mobile-enrollment",
            "${HTTPS}evil.example.test/erp-mobile-invite#itoken=$token&flow=erp-mobile-enrollment",
            "https://$host.evil.example.test/erp-mobile-invite#itoken=$token&flow=erp-mobile-enrollment",
            "https://$host:8443/erp-mobile-invite#itoken=$token&flow=erp-mobile-enrollment",
            "${HTTPS}u@$host/erp-mobile-invite#itoken=$token&flow=erp-mobile-enrollment",
            "https://$host/erp-mobile-invite/#itoken=$token&flow=erp-mobile-enrollment",
            "https://$host/other#itoken=$token&flow=erp-mobile-enrollment",
            "https://$host/erp-mobile-invite?itoken=$token&flow=erp-mobile-enrollment",
            "https://$host/erp-mobile-invite?x=1#itoken=$token&flow=erp-mobile-enrollment",
            "https://$host/erp-mobile-invite#itoken=$token",
            "https://$host/erp-mobile-invite#itoken=$token&flow=erp-mobile-enrollment&next=${HTTPS}evil.example.test",
            "https://$host/erp-mobile-invite#itoken=$token&itoken=$token&flow=erp-mobile-enrollment",
            "https://$host/erp-mobile-invite#itoken=$token&flow=default-authentication-flow",
            "https://$host/erp-mobile-invite#itoken=short&flow=erp-mobile-enrollment",
            "https://$host/erp-mobile-invite#itoken=a%2Fb%2Fc%2Fd%2Fe&flow=erp-mobile-enrollment",
            "https://$host/erp-mobile-invite",
            "not a link",
        )
        for (link in bad) assertNull(link, InviteLink.parse(link, host))
    }
}
