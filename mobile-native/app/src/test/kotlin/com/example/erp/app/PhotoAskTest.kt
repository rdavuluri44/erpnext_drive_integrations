package com.example.erp.app

import androidx.compose.runtime.mutableStateOf
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

/** Review, 30 Nov: a photo that arrives after Back (or Back after a photo) is never a second answer. */
class PhotoAskTest {
    @Test
    fun aPhotoAskIsAnsweredOnceAndOnlyWhileItIsOpen() {
        val answers = mutableListOf<String?>()
        val ask = PhoneSenses.Ask(selfie = true) { answers += it?.photo }
        val asking = mutableStateOf<PhoneSenses.Ask?>(ask)
        answerOnce(asking, ask, null) // Back
        answerOnce(asking, ask, FaceShot("data:image/jpeg;base64,late")) // the capture that was on its way
        assertEquals(listOf<String?>(null), answers)
        assertNull(asking.value)
        // A new ask is answered; an answer meant for the old one is not taken as the new one's.
        val next = PhoneSenses.Ask(selfie = false) { answers += it?.photo }
        asking.value = next
        answerOnce(asking, ask, FaceShot("data:image/jpeg;base64,old"))
        answerOnce(asking, next, FaceShot("data:image/jpeg;base64,new"))
        assertEquals(listOf(null, "data:image/jpeg;base64,new"), answers)
    }
}
