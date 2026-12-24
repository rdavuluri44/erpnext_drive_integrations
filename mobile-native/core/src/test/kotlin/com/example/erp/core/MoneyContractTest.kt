package com.example.erp.core

import org.junit.Assert.assertTrue
import org.junit.Test

/**
 * #361 (P238) merged with the owner's main 462bbf62 reports 04853b047267, and the owner's main b75b0c49 serves e364eb40225b
 * (both additive): every feature treats them as known.
 */
class MoneyContractTest {
    @Test fun theMoneyMergeContractIsKnownEverywhere() {
        for (c in listOf("04853b047267", "e364eb40225b")) {
            assertTrue(c in SignIn.KNOWN_CONTRACTS)
            assertTrue(c in AdminPhone.ADMIN_CONTRACTS)
            assertTrue(c in BoundaryWalk.SEQ_CONTRACTS)
            assertTrue(c in Zones.ZONE_CONTRACTS)
            assertTrue(c in LeaveSend.CONTRACTS)
            assertTrue(c in HrWrites.CONTRACTS)
        }
    }
}
