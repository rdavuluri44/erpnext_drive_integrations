package com.example.erp.app

import com.example.erp.core.AppSettings
import com.example.erp.core.Door
import com.example.erp.core.Heartbeat
import com.example.erp.core.Reply
import com.example.erp.core.SignedIn
import com.example.erp.core.Transport
import java.util.concurrent.ConcurrentLinkedQueue
import java.util.concurrent.CopyOnWriteArrayList
import java.util.concurrent.Semaphore
import java.util.concurrent.TimeUnit
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/**
 * The network rule's heartbeat against a pretend server: sent when the rule is on, on the key phone, signed in; never
 * when the rule is off or on a phone that is not the key phone; stopped by `phone_only` until the next start answer.
 */
class PhoneBeatTest {
    private val sent = CopyOnWriteArrayList<Pair<String, Map<String, String?>>>()
    private val answers = ConcurrentLinkedQueue<Reply>()
    private val arrived = Semaphore(0)
    private val server = Transport { method, args, _ ->
        sent += method to args
        arrived.release()
        answers.poll() ?: Reply.Answer(200, fields = mapOf("rule_on" to "true", "check_minutes" to "20", "ended" to "0"))
    }
    private val ruleOn = AppSettings.DEFAULTS.with(AppSettings.SAME_NETWORK_RULE, true)!!
    private var keyPhone = true
    private var settings = ruleOn
    private var open = true
    private var door: Door = signedIn()
    private val beat = PhoneBeat(server, keyPhone = { keyPhone }, signedIn = { PhoneBeat.signedIn(open, door) }, settings = { settings })

    /** One minute is 10 ms here: the 20 minutes the pretend server answers are 200 ms. */
    private val quick = PhoneBeat(server, keyPhone = { true }, signedIn = { true }, settings = { settings }, minuteMs = 10)

    private fun signedIn(user: String = "someone@example.com") = Door.In(SignedIn(user, "Someone", false, emptyList(), emptyList()))

    @After
    fun stop() {
        beat.follow(Door.Out())
        quick.follow(Door.Out())
    }

    @Test
    fun lockedOrNotSignedInSendsNothing() {
        open = false
        assertNull(beat.beat())
        open = true
        door = Door.Busy
        assertNull(beat.beat())
        door = Door.Out()
        assertNull(beat.beat())
        assertEquals(0, sent.size)
        door = signedIn()
        assertEquals(20, beat.beat())
        assertEquals(1, sent.size)
    }

    @Test
    fun signedOutCancelsTheLoopWithNoLaterSend() {
        quick.follow(signedIn())
        assertTrue(arrived.tryAcquire(10, TimeUnit.SECONDS))
        quick.follow(Door.Out())
        Thread.sleep(600)
        assertEquals(1, sent.size)
    }

    /** Finding 1: on a slow network a second loop waits for the send on its way; never a second one beside it. */
    @Test
    fun aSendOnItsWayIsNeverDoubled() {
        val answer = java.util.concurrent.CountDownLatch(1)
        val slow = PhoneBeat(
            { method, args, _ ->
                sent += method to args
                arrived.release()
                answer.await(10, TimeUnit.SECONDS)
                Reply.Answer(200, fields = mapOf("rule_on" to "true", "check_minutes" to "20", "ended" to "0"))
            },
            keyPhone = { true }, signedIn = { true }, settings = { settings },
        )
        try {
            slow.run()
            assertTrue(arrived.tryAcquire(10, TimeUnit.SECONDS))
            assertEquals("a direct beat while one is on its way sends nothing", 0, slow.beat())
            slow.run()
            slow.run()
            Thread.sleep(400)
            answer.countDown()
            Thread.sleep(600)
            assertEquals(1, sent.size)
        } finally {
            answer.countDown()
            slow.follow(Door.Out())
        }
    }

    /** Follow-up 1: the answer is written before the in-flight mark is cleared, so nothing can send in between. */
    @Test
    fun theAnswerIsWrittenBeforeTheMarkIsCleared() {
        lateinit var ordered: PhoneBeat
        var inBetween: Int? = -1
        ordered = PhoneBeat(server, keyPhone = { true }, signedIn = { true }, settings = { settings }, clock = {
            // Called while the answer is written: a beat now must still find the send on its way.
            if (inBetween == -1) inBetween = ordered.beat()
            0L
        })
        assertEquals(20, ordered.beat())
        assertEquals(0, inBetween)
        assertEquals(1, sent.size)
    }

    /** Follow-up 2: a late answer of an earlier person never counts for the next one. */
    @Test
    fun aLateAnswerOfAnEarlierPersonIsDropped() {
        lateinit var changing: PhoneBeat
        var first = true
        val second = Semaphore(0)
        changing = PhoneBeat(
            { method, args, _ ->
                sent += method to args
                if (first) {
                    first = false
                    // Another person signs in while this person's heartbeat is on its way.
                    changing.follow(signedIn("another@example.com"))
                    Reply.Answer(200, fields = mapOf("rule_on" to "false", "ended" to "2"))
                } else {
                    second.release()
                    Reply.Answer(200, fields = mapOf("rule_on" to "true", "check_minutes" to "20", "ended" to "0"))
                }
            },
            keyPhone = { true }, signedIn = { true }, settings = { settings },
        )
        try {
            changing.follow(signedIn("someone@example.com"))
            // The new person's loop sends only after the earlier answer was handled, and only if it did not stop it.
            assertTrue("the earlier rule_on false did not stop the new person's heartbeat", second.tryAcquire(10, TimeUnit.SECONDS))
            assertEquals("the earlier person's ended is not counted", 0, changing.ended)
        } finally {
            changing.follow(Door.Out())
        }
    }

    /** Follow-up 2 (2): a newer start answer of the same person wins over an older heartbeat's stop. */
    @Test
    fun aNewerStartAnswerOfTheSamePersonWinsOverAnOlderStop() {
        lateinit var renewed: PhoneBeat
        var first = true
        val second = Semaphore(0)
        var rules = AppSettings.DEFAULTS
        val offRead = Semaphore(0)
        renewed = PhoneBeat(
            { method, args, _ ->
                sent += method to args
                if (first) {
                    first = false
                    // A newer start answer of the same person arrives while the older heartbeat is on its way.
                    renewed.follow(signedIn("someone@example.com"))
                    Reply.Answer(403, "Only your phone sends this.", mapOf("code" to "phone_only"))
                } else {
                    second.release()
                    Reply.Answer(200, fields = mapOf("rule_on" to "true", "check_minutes" to "20", "ended" to "0"))
                }
            },
            keyPhone = { true }, signedIn = { true }, settings = { rules.also { if (!it.sameNetworkRule) offRead.release() } },
        )
        try {
            // Signed in with the rule off (nothing sent), then the rule is on and a heartbeat goes.
            renewed.follow(signedIn("someone@example.com"))
            assertTrue(offRead.tryAcquire(10, TimeUnit.SECONDS))
            rules = settings
            assertNull("the older answer is dropped", renewed.beat())
            assertTrue("not stopped: the newer start answer's loop sends", second.tryAcquire(10, TimeUnit.SECONDS))
        } finally {
            renewed.follow(Door.Out())
        }
    }

    /** Follow-up 2 (1): the lock is never held during the call: a sign-out on another thread is never held up by it. */
    @Test
    fun theLockIsNotHeldDuringTheCall() {
        lateinit var held: PhoneBeat
        var signedOut = false
        held = PhoneBeat(
            { method, args, _ ->
                sent += method to args
                val other = Thread { held.follow(Door.Out()) }
                other.start()
                other.join(10_000)
                signedOut = !other.isAlive
                Reply.Answer(200, fields = mapOf("rule_on" to "true", "check_minutes" to "20", "ended" to "3"))
            },
            keyPhone = { true }, signedIn = { true }, settings = { settings },
        )
        assertNull("signed out meanwhile: the answer is dropped", held.beat())
        assertTrue(signedOut)
        assertEquals(0, held.ended)
    }

    /** Follow-up 3: the answer is written under the lock, so a sign-out waits for the write to end, never cuts into it. */
    @Test
    fun aSignOutWaitsForTheAnswerToBeWritten() {
        lateinit var locked: PhoneBeat
        var other: Thread? = null
        var stateDuringWrite: Thread.State? = null
        locked = PhoneBeat(server, keyPhone = { true }, signedIn = { true }, settings = { settings }, clock = {
            // Called while the answer is written: a sign-out on another thread must wait on the lock.
            if (other == null) {
                other = Thread { locked.follow(Door.Out()) }.also { it.start() }
                val until = System.currentTimeMillis() + 10_000
                while (other!!.state != Thread.State.BLOCKED && other!!.state != Thread.State.TERMINATED && System.currentTimeMillis() < until) Thread.sleep(5)
                stateDuringWrite = other!!.state
            }
            0L
        })
        assertEquals(20, locked.beat())
        assertEquals(Thread.State.BLOCKED, stateDuringWrite)
        other!!.join(10_000)
        assertEquals("the sign-out ran once the write ended", Thread.State.TERMINATED, other!!.state)
    }

    /** Follow-up 3: a sign-out between the checks and the call drops the answer. */
    @Test
    fun aSignOutBeforeTheCallDropsTheAnswer() {
        lateinit var early: PhoneBeat
        var first = true
        early = PhoneBeat(server, keyPhone = { true }, signedIn = {
            // The last check before the call: a sign-out lands right here.
            if (first) {
                first = false
                early.follow(Door.Out())
            }
            true
        }, settings = { settings })
        answers += Reply.Answer(200, fields = mapOf("rule_on" to "true", "check_minutes" to "20", "ended" to "4"))
        assertNull(early.beat())
        assertEquals(0, early.ended)
    }

    /** Finding 2: a send that never reached the server keeps its retry, but a resume may send at once. */
    @Test
    fun aSendThatNeverArrivedDoesNotCountForTheSpacing() {
        answers += Reply.NoConnection("no signal")
        assertEquals("tried again after the setting's minutes", 15, beat.beat())
        arrived.drainPermits()
        beat.run()
        assertTrue(arrived.tryAcquire(10, TimeUnit.SECONDS))
        assertEquals(2, sent.size)
    }

    /** Finding 4: another person signed in is never held back by the last person's heartbeat. */
    @Test
    fun anotherPersonSendsAtOnce() {
        beat.follow(signedIn("someone@example.com"))
        assertTrue(arrived.tryAcquire(10, TimeUnit.SECONDS))
        Thread.sleep(200) // the answer is read after the pretend server let the test go on
        beat.follow(signedIn("another@example.com"))
        assertTrue(arrived.tryAcquire(10, TimeUnit.SECONDS))
        assertEquals(2, sent.size)
    }

    @Test
    fun twoRunsSendOncePerInterval() {
        beat.run()
        assertTrue(arrived.tryAcquire(10, TimeUnit.SECONDS))
        Thread.sleep(200) // the answer is read after the pretend server let the test go on
        beat.run()
        beat.run()
        Thread.sleep(500)
        assertEquals("the second and third run fall within a minute of the first", 1, sent.size)
    }

    @Test
    fun sentWhenTheRuleIsOnWithNoFields() {
        assertEquals(20, beat.beat())
        assertEquals(listOf(Heartbeat.CALL to emptyMap<String, String?>()), sent.toList())
    }

    @Test
    fun neverWhenTheRuleIsOff() {
        settings = AppSettings.DEFAULTS
        assertNull(beat.beat())
        assertEquals(0, sent.size)
    }

    @Test
    fun neverOnAPhoneThatIsNotTheKeyPhone() {
        keyPhone = false
        assertNull(beat.beat())
        assertEquals(0, sent.size)
    }

    @Test
    fun phoneOnlyStopsUntilTheNextStartAnswer() {
        answers += Reply.Answer(403, "Only your phone sends this.", mapOf("code" to "phone_only"))
        assertNull(beat.beat())
        assertNull(beat.beat())
        assertEquals(1, sent.size)
        arrived.drainPermits()
        // A new start answer lifts the stop and sends at once.
        beat.follow(signedIn())
        assertTrue(arrived.tryAcquire(10, TimeUnit.SECONDS))
        assertEquals(2, sent.size)
    }

    @Test
    fun endedOtherSignInsAreCountedForTheSessionsScreen() {
        answers += Reply.Answer(200, fields = mapOf("rule_on" to "true", "check_minutes" to "15", "ended" to "2"))
        assertEquals(15, beat.beat())
        assertEquals(2, beat.ended)
        // Busy and Stuck keep it; signed out, or another person, forgets it.
        beat.follow(Door.Busy)
        beat.follow(Door.Stuck("x", retry = true))
        assertEquals(2, beat.ended)
        beat.follow(Door.Out())
        assertEquals(0, beat.ended)
        // Signed in again: the start answer sends at once; a later start answer of the same person keeps the count.
        answers += Reply.Answer(200, fields = mapOf("rule_on" to "true", "ended" to "1"))
        arrived.drainPermits()
        beat.follow(signedIn("someone@example.com"))
        assertTrue(arrived.tryAcquire(10, TimeUnit.SECONDS))
        Thread.sleep(200) // the answer is read after the pretend server let the test go on
        assertEquals(1, beat.ended)
        beat.follow(signedIn("someone@example.com"))
        assertEquals(1, beat.ended)
        beat.follow(signedIn("another@example.com"))
        assertEquals(0, beat.ended)
    }
}
