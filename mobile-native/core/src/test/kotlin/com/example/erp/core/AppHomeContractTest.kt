package com.example.erp.core

import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

/** P297 (#426) on the owner's main reports 0a9857c26983, merged with #418 fd05fb30087d, P310 45c1662f4a50 (additive) and P310 merged with the owner's mains 6fb98e0d2abf, 274a0b14753c and 3318ed07602a: every feature treats them as known, and so do P313's 490ec160f0ec, b1d0ba18307e and 72a591ce189d (additive); P331's cf96263c3e3f and 98e28489cc68 (21 Dec 2026) and e3f44921a022 (P331 merged with the owner's main 9fdbc5a1, 22 Dec 2026). */
class AppHomeContractTest {
    // P315 reports e48a71ca195e (on the owner's main a64b2fc5), 43c4b34fe2cb (on 399fd2dd) 0d1b73eaf3e8 (with `site`, on 08b55513) e793d4c20318 (merged with 8bcfa2bb, #447 + #452) 670cb2b9816b (the #457 review's docstring) af5aaa1d110a (merged with 6e64c2fc, #460) fc477f994ced (merged with a240569d, #464) and adeba4b6ab75 (merged with 2697ba4e, #475), additive: also known everywhere, and by face registration and site times.
    @Test fun theOneStepSheetContractIsKnownEverywhere() {
        for (c in listOf("e48a71ca195e", "43c4b34fe2cb", "0d1b73eaf3e8", "e793d4c20318", "670cb2b9816b", "af5aaa1d110a", "fc477f994ced", "adeba4b6ab75")) for (set in listOf(SignIn.KNOWN_CONTRACTS, AdminPhone.ADMIN_CONTRACTS, BoundaryWalk.SEQ_CONTRACTS, Zones.ZONE_CONTRACTS, LeaveSend.CONTRACTS, HrWrites.CONTRACTS, HrRequests.CONTRACTS, NewFaces.CONTRACTS, FenceTimes.CONTRACTS)) {
            assertTrue(c in set)
        }
        for (c in listOf("0d1b73eaf3e8", "e793d4c20318", "670cb2b9816b", "af5aaa1d110a", "fc477f994ced", "adeba4b6ab75")) for (set in listOf(SheetReview.CONTRACTS, SignIn.KNOWN_CONTRACTS)) {
            assertTrue(c in set)
        }
    }

    @Test fun theAppHomeContractIsKnownEverywhere() {
        // P302 (#430): 2d87382645f9, the corner points on that main; fe2180b24980 on the owner's main 399fd2dd; and 1311a1388d16 with the crossing sentence on e91e0b61; 6798e23f5201 and b931936690b6, P316 merged with the owner's mains 02b4f654 and 8bcfa2bb; 6dbc54010b83 and 21970997e75f, P298 on P302, and 3140ae79b584, P298 merged with the owner's main 6e7fe5b7, and 18bc581c5304 with the map download's headers, 5612f99a564c with the upload only from the private side; a merge that drops one from a set fails here.
        for (c in listOf("0a9857c26983", "fd05fb30087d", "45c1662f4a50", "6fb98e0d2abf", "274a0b14753c", "3318ed07602a", "2d87382645f9", "fe2180b24980", "1311a1388d16", "1c7fd88a7909", "490ec160f0ec", "b1d0ba18307e", "72a591ce189d", "bfb2db5c9d8d", "6798e23f5201", "b931936690b6", "dc89fc661a31", "cf96263c3e3f", "98e28489cc68", "e3f44921a022", "6dbc54010b83", "21970997e75f", "3140ae79b584", "18bc581c5304", "5612f99a564c", "95a2582b83b6", "29eb5338091d", "b71032abb88e", "132a8f3b2130", "253800c10e1c", "0286ab0788c0", "38d2e50222a1", "d9f69f66ef7c", "cbed8e6f3223", "a425e6c41bbe", "dd07727b38fe", "329b15b3ff9e", "89153dbb3a2b", "6b84afbca833", "015040a7ec2c", "af5aaa1d110a", "fc477f994ced", "adeba4b6ab75", "f23f9c9640d5", "6b6a70fde74a", "5d0e217dae26", "dae1d1feaab7", "2e05b45a4edb", "0782269b987a")) {
            assertTrue(c in SignIn.KNOWN_CONTRACTS)
            assertTrue(c in AdminPhone.ADMIN_CONTRACTS)
            assertTrue(c in BoundaryWalk.SEQ_CONTRACTS)
            assertTrue(c in Zones.ZONE_CONTRACTS)
            assertTrue(c in LeaveSend.CONTRACTS)
            assertTrue(c in HrWrites.CONTRACTS)
        }
        assertTrue(NewFaces.server("6fb98e0d2abf")) // P290's list is on the merged main
        assertTrue("6fb98e0d2abf" in NewFaces.CONTRACTS)
        assertTrue(NewFaces.server("274a0b14753c") && FenceTimes.server("274a0b14753c"))
        assertTrue(NewFaces.server("3318ed07602a") && FenceTimes.server("3318ed07602a") && HrRequests.server("3318ed07602a")) // and #391's HR requests on 399fd2dd // P290's list and P288's fence calls are on 83b6feab
        assertTrue("2d87382645f9" in BoundaryWalk.CORNER_CONTRACTS)
        // P298 on P302: 6dbc54010b83 carries the corner points too.
        assertTrue("6dbc54010b83" in BoundaryWalk.CORNER_CONTRACTS)
        assertTrue("21970997e75f" in BoundaryWalk.CORNER_CONTRACTS)
        assertTrue("fe2180b24980" in BoundaryWalk.CORNER_CONTRACTS)
        assertTrue("1311a1388d16" in BoundaryWalk.CORNER_CONTRACTS)
        assertTrue("1c7fd88a7909" in BoundaryWalk.CORNER_CONTRACTS) // P310 merged with the owner's main e72aa193
        assertTrue(NewFaces.server("1c7fd88a7909") && FenceTimes.server("1c7fd88a7909") && HrRequests.server("1c7fd88a7909"))
        assertTrue("1c7fd88a7909" in NewFaces.CONTRACTS && "1c7fd88a7909" in FenceTimes.CONTRACTS && "1c7fd88a7909" in HrRequests.CONTRACTS)
        assertTrue("72a591ce189d" in BoundaryWalk.CORNER_CONTRACTS)
        assertTrue("bfb2db5c9d8d" in BoundaryWalk.CORNER_CONTRACTS) // P310 merged with the owner's main 8bcfa2bb
        assertTrue(NewFaces.server("bfb2db5c9d8d") && FenceTimes.server("bfb2db5c9d8d") && HrRequests.server("bfb2db5c9d8d"))
        assertTrue("bfb2db5c9d8d" in NewFaces.CONTRACTS && "bfb2db5c9d8d" in FenceTimes.CONTRACTS && "bfb2db5c9d8d" in HrRequests.CONTRACTS)
        assertTrue("6798e23f5201" in BoundaryWalk.CORNER_CONTRACTS)
        assertTrue("b931936690b6" in BoundaryWalk.CORNER_CONTRACTS)
        assertTrue("cf96263c3e3f" in BoundaryWalk.CORNER_CONTRACTS)
        assertTrue("98e28489cc68" in BoundaryWalk.CORNER_CONTRACTS)
        assertTrue("6798e23f5201" in Exceptions.CAUSE_CONTRACTS)
        assertTrue("b931936690b6" in Exceptions.CAUSE_CONTRACTS)
        // cf96263c3e3f is P331 on 8bcfa2bb, without P316: its review() takes no `cause`, so it never counts as a cause server.
        assertFalse("cf96263c3e3f" in Exceptions.CAUSE_CONTRACTS)
        assertTrue("98e28489cc68" in Exceptions.CAUSE_CONTRACTS)
        assertTrue("3140ae79b584" in BoundaryWalk.CORNER_CONTRACTS)
        assertTrue("3140ae79b584" in Exceptions.CAUSE_CONTRACTS)
        assertTrue("18bc581c5304" in BoundaryWalk.CORNER_CONTRACTS)
        assertTrue("18bc581c5304" in Exceptions.CAUSE_CONTRACTS)
        assertTrue("5612f99a564c" in BoundaryWalk.CORNER_CONTRACTS)
        assertTrue("5612f99a564c" in Exceptions.CAUSE_CONTRACTS)
        assertTrue("dc89fc661a31" in BoundaryWalk.CORNER_CONTRACTS && "dc89fc661a31" in Exceptions.CAUSE_CONTRACTS) // P310 merged with the owner's main 6e64c2fc
        assertTrue(NewFaces.server("dc89fc661a31") && FenceTimes.server("dc89fc661a31") && HrRequests.server("dc89fc661a31"))
        assertTrue("e3f44921a022" in BoundaryWalk.CORNER_CONTRACTS && "e3f44921a022" in Exceptions.CAUSE_CONTRACTS) // P331 merged with the owner's main 9fdbc5a1
        assertTrue(NewFaces.server("e3f44921a022") && FenceTimes.server("e3f44921a022") && HrRequests.server("e3f44921a022"))
        assertTrue("95a2582b83b6" in BoundaryWalk.CORNER_CONTRACTS && "95a2582b83b6" in Exceptions.CAUSE_CONTRACTS) // P298 merged with the owner's main 9fdbc5a1
        assertTrue("29eb5338091d" in BoundaryWalk.CORNER_CONTRACTS && "29eb5338091d" in Exceptions.CAUSE_CONTRACTS) // P298: the drawing's corner cap before the request log
        assertTrue("b71032abb88e" in BoundaryWalk.CORNER_CONTRACTS && "b71032abb88e" in Exceptions.CAUSE_CONTRACTS) // P298: a non-list drawing refused before the request log
        assertTrue("132a8f3b2130" in BoundaryWalk.CORNER_CONTRACTS && "132a8f3b2130" in Exceptions.CAUSE_CONTRACTS) // P298 merged with the owner's main a240569d
        assertTrue("253800c10e1c" in BoundaryWalk.CORNER_CONTRACTS && "253800c10e1c" in Exceptions.CAUSE_CONTRACTS) // P298: corners nested too deep refused, a drawing's own largest area
        // P349: cbed8e6f3223, `own_face` and bootstrap's offer on the owner's main 33a98440 (additive); every set keeps it.
        assertTrue("cbed8e6f3223" in BoundaryWalk.CORNER_CONTRACTS)
        assertTrue("cbed8e6f3223" in Exceptions.CAUSE_CONTRACTS)
        assertTrue("a425e6c41bbe" in BoundaryWalk.CORNER_CONTRACTS && "a425e6c41bbe" in Exceptions.CAUSE_CONTRACTS) // P349 merged with the owner's main a240569d
        assertTrue("e793d4c20318" in BoundaryWalk.CORNER_CONTRACTS)
        assertTrue("670cb2b9816b" in BoundaryWalk.CORNER_CONTRACTS)
        assertTrue("af5aaa1d110a" in BoundaryWalk.CORNER_CONTRACTS)
        assertTrue("fc477f994ced" in BoundaryWalk.CORNER_CONTRACTS)
        // The servers that take `cause` with Reject (P316), and the merges with P315.
        for (c in listOf("6798e23f5201", "b931936690b6", "af5aaa1d110a", "fc477f994ced")) assertTrue(c in Exceptions.CAUSE_CONTRACTS)
        // P352/P353 (21 Dec 2026, additive): 0286ab0788c0, `register_device` answers `waiting`.
        assertTrue("0286ab0788c0" in BoundaryWalk.CORNER_CONTRACTS)
        assertTrue("0286ab0788c0" in Exceptions.CAUSE_CONTRACTS)
        assertTrue("38d2e50222a1" in BoundaryWalk.CORNER_CONTRACTS && "38d2e50222a1" in Exceptions.CAUSE_CONTRACTS) // P352/P353 merged with the owner's main a240569d
        assertTrue(NewFaces.server("38d2e50222a1") && FenceTimes.server("38d2e50222a1") && HrRequests.server("38d2e50222a1"))
        assertTrue("d9f69f66ef7c" in BoundaryWalk.CORNER_CONTRACTS && "d9f69f66ef7c" in Exceptions.CAUSE_CONTRACTS) // P298 merged with the owner's main 73357ddca (P352/P353)
        assertTrue("dd07727b38fe" in BoundaryWalk.CORNER_CONTRACTS && "dd07727b38fe" in Exceptions.CAUSE_CONTRACTS) // P349 merged with the owner's main cca79145
        assertTrue(NewFaces.server("dd07727b38fe") && FenceTimes.server("dd07727b38fe") && HrRequests.server("dd07727b38fe"))
        assertTrue("329b15b3ff9e" in BoundaryWalk.CORNER_CONTRACTS && "329b15b3ff9e" in Exceptions.CAUSE_CONTRACTS) // P349 merged with P298 (#476)
        assertTrue(NewFaces.server("329b15b3ff9e") && FenceTimes.server("329b15b3ff9e") && HrRequests.server("329b15b3ff9e"))
        assertTrue("89153dbb3a2b" in BoundaryWalk.CORNER_CONTRACTS && "89153dbb3a2b" in Exceptions.CAUSE_CONTRACTS) // P364's server part
        assertTrue(NewFaces.server("89153dbb3a2b") && FenceTimes.server("89153dbb3a2b") && HrRequests.server("89153dbb3a2b"))
        assertTrue("6b84afbca833" in BoundaryWalk.CORNER_CONTRACTS && "6b84afbca833" in Exceptions.CAUSE_CONTRACTS) // P364 merged with the owner's main 1385ee8a
        assertTrue(NewFaces.server("6b84afbca833") && FenceTimes.server("6b84afbca833") && HrRequests.server("6b84afbca833"))
        assertTrue("015040a7ec2c" in BoundaryWalk.CORNER_CONTRACTS && "015040a7ec2c" in Exceptions.CAUSE_CONTRACTS) // P364 merged with P349 on P298 (#482 on #476)
        assertTrue(NewFaces.server("015040a7ec2c") && FenceTimes.server("015040a7ec2c") && HrRequests.server("015040a7ec2c"))
        assertTrue("adeba4b6ab75" in BoundaryWalk.CORNER_CONTRACTS && "adeba4b6ab75" in Exceptions.CAUSE_CONTRACTS) // P315 merged with the owner's main 2697ba4e
        assertTrue("f23f9c9640d5" in BoundaryWalk.CORNER_CONTRACTS && "f23f9c9640d5" in Exceptions.CAUSE_CONTRACTS) // P315 merged with P364 on P349 and P298 (#496)
        assertTrue(NewFaces.server("f23f9c9640d5") && FenceTimes.server("f23f9c9640d5") && HrRequests.server("f23f9c9640d5"))
        // The servers that take a decision per worker in one step: P315's own and this merge, never the row before it.
        assertTrue(SheetReview.served("f23f9c9640d5"))
        assertTrue("dae1d1feaab7" in BoundaryWalk.CORNER_CONTRACTS && "dae1d1feaab7" in Exceptions.CAUSE_CONTRACTS && SheetReview.served("dae1d1feaab7")) // #225: one fingerprint for a new zone and its approval
        assertTrue(NewFaces.server("dae1d1feaab7") && FenceTimes.server("dae1d1feaab7") && HrRequests.server("dae1d1feaab7"))
        assertFalse(SheetReview.served("015040a7ec2c"))
        assertTrue("6b6a70fde74a" in BoundaryWalk.CORNER_CONTRACTS && "6b6a70fde74a" in Exceptions.CAUSE_CONTRACTS) // P24, additive
        assertTrue(NewFaces.server("6b6a70fde74a") && FenceTimes.server("6b6a70fde74a") && HrRequests.server("6b6a70fde74a"))
        assertTrue("5d0e217dae26" in BoundaryWalk.CORNER_CONTRACTS && "5d0e217dae26" in Exceptions.CAUSE_CONTRACTS) // P24 merged with P315 (#457)
        assertTrue(NewFaces.server("5d0e217dae26") && FenceTimes.server("5d0e217dae26") && HrRequests.server("5d0e217dae26"))
        // The one step came with P315: this merge has it, P24's own server had not.
        assertTrue(SheetReview.served("5d0e217dae26"))
        assertFalse(SheetReview.served("6b6a70fde74a"))
        assertTrue("2e05b45a4edb" in BoundaryWalk.CORNER_CONTRACTS && "2e05b45a4edb" in Exceptions.CAUSE_CONTRACTS && SheetReview.served("2e05b45a4edb")) // P24 merged with #225's one fingerprint for a new zone
        assertTrue(NewFaces.server("2e05b45a4edb") && FenceTimes.server("2e05b45a4edb") && HrRequests.server("2e05b45a4edb"))
        assertTrue("0782269b987a" in BoundaryWalk.CORNER_CONTRACTS && "0782269b987a" in Exceptions.CAUSE_CONTRACTS && SheetReview.served("0782269b987a")) // P390: more is covered, no call changed
        assertTrue(NewFaces.server("0782269b987a") && FenceTimes.server("0782269b987a") && HrRequests.server("0782269b987a"))
        // The sets that start later (from fe2180b24980): new faces, fence times and HR requests keep every value since.
        for (c in listOf("fe2180b24980", "1311a1388d16", "6798e23f5201", "490ec160f0ec", "b1d0ba18307e", "72a591ce189d", "b931936690b6", "cf96263c3e3f", "98e28489cc68", "dc89fc661a31", "e3f44921a022", "3140ae79b584", "18bc581c5304", "5612f99a564c", "95a2582b83b6", "29eb5338091d", "b71032abb88e", "132a8f3b2130", "253800c10e1c", "0286ab0788c0", "38d2e50222a1", "d9f69f66ef7c", "cbed8e6f3223", "a425e6c41bbe", "dd07727b38fe", "329b15b3ff9e", "89153dbb3a2b", "6b84afbca833", "015040a7ec2c", "e793d4c20318", "670cb2b9816b", "af5aaa1d110a", "fc477f994ced", "adeba4b6ab75", "f23f9c9640d5", "6b6a70fde74a", "5d0e217dae26", "dae1d1feaab7", "2e05b45a4edb", "0782269b987a")) {
            assertTrue(c in NewFaces.CONTRACTS)
            assertTrue(c in FenceTimes.CONTRACTS)
            assertTrue(c in HrRequests.CONTRACTS)
        }
    }
}
