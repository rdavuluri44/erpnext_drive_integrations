package com.example.erp.core

import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

/** One test per row of [JsonDepth]'s table. */
class JsonDepthTest {
    private fun nested(levels: Int, open: String = "{\"a\":", close: String = "}") = open.repeat(levels) + "1" + close.repeat(levels)

    @Test
    fun d1_upToTheLimitIsRead() {
        assertFalse(JsonDepth.tooDeep(nested(JsonDepth.LIMIT)))
        assertFalse(JsonDepth.tooDeep("""{"message": {"rows": [[1, 2], {"x": null}]}}"""))
    }

    @Test
    fun d2_onePastTheLimitIsRefused() {
        assertTrue(JsonDepth.tooDeep(nested(JsonDepth.LIMIT + 1)))
        assertTrue(JsonDepth.tooDeep(nested(JsonDepth.LIMIT + 1, "[", "]")))
        assertTrue(JsonDepth.tooDeep("[".repeat(500_000)))
    }

    @Test
    fun d3_bracketsInAStringAreNotCounted() {
        assertFalse(JsonDepth.tooDeep("""{"a": "${"[{".repeat(200)}", "b": "x\"[[[[${"[".repeat(200)}"}"""))
        // An escaped backslash just before the closing quote ends the string: the brackets after it count.
        assertTrue(JsonDepth.tooDeep("{\"a\": \"x\\\\\", \"b\": " + "[".repeat(JsonDepth.LIMIT)))
    }

    @Test
    fun d4_aBrokenTextIsJudgedOnlyByDepth() {
        assertFalse(JsonDepth.tooDeep("{\"a\": [1, 2"))
        assertFalse(JsonDepth.tooDeep("]]]]{"))
        assertFalse(JsonDepth.tooDeep("<html>not json</html>"))
    }
}
