package com.example.erp.app

import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.junit4.v2.createComposeRule
import androidx.compose.ui.test.onAllNodesWithText
import androidx.compose.ui.test.onNodeWithText
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.RuntimeEnvironment
import org.robolectric.annotation.Config
import org.robolectric.annotation.GraphicsMode

/** More → Licences shows the bundled notices (THIRD-PARTY-NOTICES.md, copied into the assets by copyNotices). */
@RunWith(RobolectricTestRunner::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
@Config(sdk = [35])
class LicencesScreenTest {
    @get:Rule
    val compose = createComposeRule()

    @Test
    fun theNoticesLoadAndTheFirstPartShows() {
        val parts = noticeParts(RuntimeEnvironment.getApplication())
        assertEquals(NoticePart("Open-source notices of the native app", heading = 1), parts.first())
        assertTrue("the notices are split into many parts: ${parts.size}", parts.size > 1000)
        // Walk F17: no Markdown marks on screen outside the licence texts themselves.
        assertTrue(parts.filter { !it.code }.none { it.text.startsWith("#") })
        compose.setContent { LicencesScreen() }
        compose.waitUntil(20_000) { compose.onAllNodesWithText(parts.first().text).fetchSemanticsNodes().isNotEmpty() }
        compose.onNodeWithText(parts.first().text).assertIsDisplayed()
        compose.onNodeWithText("Licences").assertIsDisplayed()
    }

    /** Walk F17: headings, bold and code become text styles; a fenced licence text stays word for word. */
    @Test
    fun theMarkdownMarksBecomeTextStyles() {
        val parts = parseNotices("# Title\n\n## Part\nSome **bold** and `code`.\n\n```\nraw **as written**\n\nsecond\n```\n### Small")
        assertEquals(
            listOf(
                NoticePart("Title", heading = 1), NoticePart("Part", heading = 2), NoticePart("Some **bold** and `code`."),
                NoticePart("raw **as written**", code = true), NoticePart("second", code = true), NoticePart("Small", heading = 3),
            ),
            parts,
        )
        val styled = inlineStyles("Some **bold** and `code`.")
        assertEquals("Some bold and code.", styled.text)
        assertEquals(2, styled.spanStyles.size)
        compose.setContent { androidx.compose.material3.Text(styled) }
        compose.onNodeWithText("Some bold and code.").assertIsDisplayed()
    }
}
