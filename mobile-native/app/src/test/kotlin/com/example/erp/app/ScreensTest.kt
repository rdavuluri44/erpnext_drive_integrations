package com.example.erp.app

import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.compose.ui.semantics.SemanticsProperties
import androidx.compose.ui.semantics.getOrNull
import androidx.compose.ui.test.SemanticsMatcher
import androidx.compose.ui.test.assertCountEquals
import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.assertIsSelected
import androidx.compose.material3.adaptive.navigationsuite.NavigationSuiteType
import androidx.compose.ui.test.hasClickAction
import androidx.compose.ui.test.hasText
import androidx.compose.ui.test.junit4.v2.createComposeRule
import androidx.compose.ui.test.onAllNodesWithText
import androidx.compose.ui.test.onAllNodesWithContentDescription
import androidx.compose.ui.test.onLast
import androidx.compose.ui.test.onNodeWithContentDescription
import androidx.compose.ui.test.onNodeWithTag
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.onRoot
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performScrollTo
import androidx.compose.ui.test.performTextInput
import androidx.compose.ui.unit.dp
import com.example.erp.core.AppSettings
import com.example.erp.core.Palette
import com.example.erp.core.Palettes
import com.example.erp.core.Tracer
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config
import org.robolectric.annotation.GraphicsMode

/**
 * The robot that walks every link. In every look, at phone and tablet width, at normal and double font size, it
 * opens every place in the frame and every item on it, and fails when a destination is missing, when anything
 * that can be tapped is smaller than a finger, or when text runs off the side of the screen.
 */
@RunWith(RobolectricTestRunner::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
@Config(sdk = [35])
class ScreensTest {
    @get:Rule
    val compose = createComposeRule()

    private val phone = PhoneCheck(
        listOf(
            PhoneLine(StatusKind.OK, R.drawable.ic_fingerprint, "Fingerprint sensor", "Ready to use."),
            PhoneLine(StatusKind.WARN, R.drawable.ic_phone, "Android 15", "Supported."),
        ),
        usable = true,
    )

    /** What the fingerprint question was asked to sign, in order; and whether the pretend finger matches. */
    private val signed = mutableListOf<String>()
    private var fingerprintMatches = true

    /** What the Alerts screen asked for, in order. */
    private val alertCalls = mutableListOf<String>()

    /** The places whose alert was told to go because the person looked at them. */
    private val seenCalls = mutableListOf<String>()
    private var lineAnswers = mutableListOf<Boolean>()

    // A test build starts from the stand-in server's settings, as on the phone.
    private var signOuts = 0

    /** P317: what Display handed on to be kept, in order; and the font scale the screens were last drawn with. */
    private val keptSizes = mutableListOf<TextSize>()
    private var drawnScale = 0f

    // The phone's own Back, as the frame hears it (walk R8).
    private var backs: androidx.activity.OnBackPressedDispatcher? = null
    private fun phoneBack() = compose.runOnUiThread { backs!!.onBackPressed() }

    private fun show(palette: Palette, testBuild: Boolean = true, withTraces: Boolean = true, alerts: AlertsView = AlertsView(connected = true, address = "delivery-address-for-tests"), goTo: Place? = null, goTool: Tool? = null, goItem: InboxJump? = null, line: String? = null, settings: AppSettings = STAND_IN_SETTINGS.settings, signedIn: String? = null, newerServer: Boolean = false, updateNotice: String? = null, startSize: TextSize = TextSize.PHONE) {
        val tracer = Tracer()
        if (withTraces) TestParts.sampleTraces(tracer)
        compose.setContent {
            var traces by androidx.compose.runtime.remember { mutableStateOf(tracer.all()) }
            var automatic by androidx.compose.runtime.remember { mutableStateOf(true) }
            var forced by androidx.compose.runtime.remember { mutableStateOf(false) }
            var textSize by androidx.compose.runtime.remember { mutableStateOf(startSize) }
            backs = androidx.activity.compose.LocalOnBackPressedDispatcherOwner.current?.onBackPressedDispatcher
            ErpTheme(if (forced) Palettes.OUTDOOR else palette, textSize) {
                drawnScale = androidx.compose.ui.platform.LocalDensity.current.fontScale
                AppFrame(
                    FrameState(if (forced) Palettes.OUTDOOR else palette, testBuild, traces, phone, "Test Phone", "0.1.0", hasLightSensor = true, automaticOutdoor = automatic, forcedOutdoor = forced, lux = 24f, alerts = alerts, settings = settings, signedIn = signedIn, newerServer = newerServer, updateNotice = updateNotice, textSize = textSize),
                    alertActions = AlertActions(
                        fix = { alertCalls += "fix ${it.name}" },
                        openKind = { alertCalls += "kind ${it.id}" },
                        signal = { alertCalls += "signal ${it["kind"]}" },
                        removeAll = { alertCalls += "remove all" },
                        remind = { alertCalls += "remind"; true },
                        seen = { seenCalls += it },
                        registerAgain = { alertCalls += "register again" },
                    ),
                    goTo = goTo,
                    goTool = goTool,
                    goItem = goItem,
                    line = line,
                    onLine = { lineAnswers += it },
                    sign = { what, done -> signed += what; done(fingerprintMatches, if (fingerprintMatches) null else com.example.erp.core.LockRules.missWords(1)) },
                    onAddSample = { TestParts.sampleTraces(tracer); traces = tracer.all() },
                    onAutomaticOutdoor = { automatic = it },
                    onForcedOutdoor = { forced = it },
                    onTextSize = { textSize = it; keptSizes += it },
                    onSignOut = if (signedIn != null) ({ signOuts++ }) else null,
                )
            }
        }
    }

    /** A place in the bar (or rail). A card on Today can carry the same word, so the bar's own kind of button is asked for. */
    private fun place(place: Place) = compose.onNode(hasText(place.label) and androidx.compose.ui.test.isSelectable())

    /** Opens one of the screens behind More, from wherever the app is. */
    private fun tool(tool: Tool) {
        place(Place.MORE).performClick()
        tap(tool.title)
    }

    /** Everything that can be tapped is at least 48 dp tall, and no text reaches past the screen's side. */
    private fun checkLayout(where: String) {
        val root = compose.onRoot().fetchSemanticsNode()
        val density = root.layoutInfo.density
        val min = with(density) { 48.dp.toPx() }
        val tappable = SemanticsMatcher("can be tapped") { it.config.getOrNull(androidx.compose.ui.semantics.SemanticsActions.OnClick) != null }
        for (node in compose.onAllNodes(tappable).fetchSemanticsNodes()) {
            assertTrue("$where: a tap target is only ${node.size.height} px tall (needs $min)", node.size.height >= min - 1)
        }
        val text = SemanticsMatcher("has text") { it.config.getOrNull(SemanticsProperties.Text) != null }
        for (node in compose.onAllNodes(text).fetchSemanticsNodes()) {
            val words = node.config[SemanticsProperties.Text].joinToString()
            assertTrue("$where: \"$words\" has no size", node.size.width > 0 && node.size.height > 0)
            assertTrue("$where: \"$words\" runs off the side", node.boundsInRoot.left >= -1 && node.boundsInRoot.right <= root.size.width + 1)
        }
    }

    private fun walk(palette: Palette, wide: Boolean, size: TextSize = TextSize.PHONE) {
        show(palette, startSize = size)
        val name = "${palette.name}${if (wide) " wide" else ""}"
        // Every place in the bar opens its own screen.
        for (place in Place.entries) {
            place(place).performClick()
            compose.onNode(hasText(place.title) and !hasClickAction()).assertIsDisplayed()
            checkLayout("$name / ${place.label}")
        }
        // Every made-up day on Today: each role and each situation.
        place(Place.COCKPIT).performClick()
        for (day in Day.entries) {
            role(day).performClick()
            role(day).assertIsSelected()
            checkLayout("$name / today, ${day.label}")
        }
        role(Day.SUPERVISOR).performClick()
        // Inbox: the three views; every waiting item opens, and so do "Reject" and "Decide later"; all lead back.
        place(Place.INBOX).performClick()
        for (view in listOf("Done", "Sent", "Waiting")) {
            inboxView(view)
            checkLayout("$name / inbox, $view")
        }
        for (item in listOf("Attendance, Site A, 6 workers", "Payment to a supplier", "Purchase request: steel", "Leave, 3 days")) {
            tap(item)
            reach(compose.onNode(hasText(item) and !hasClickAction())).assertIsDisplayed()
            checkLayout("$name / inbox item $item")
            reach(compose.onNodeWithContentDescription("Back")).performClick()
        }
        // Walk F12: what I sent opens its own page.
        tap("Sent")
        for (item in listOf("Purchase request: cement", "Advance for site expenses")) {
            tap(item)
            reach(compose.onNode(hasText(item) and !hasClickAction())).assertIsDisplayed()
            checkLayout("$name / inbox sent $item")
            reach(compose.onNodeWithContentDescription("Back")).performClick()
        }
        inboxView("Waiting")
        tap("Payment to a supplier")
        tap("Reject")
        shown("Accounts, S. Example is told. A reason is not required")
        checkLayout("$name / inbox reject")
        tap("Do not reject")
        reach(compose.onNodeWithContentDescription("Back")).performClick()
        tap("Done")
        tap("Purchase request: sand")
        shown("A decision is never undone.")
        checkLayout("$name / inbox, a past decision")
        reach(compose.onNodeWithContentDescription("Back")).performClick()
        // Everything behind More opens its own screen and leads back to More.
        // Faces of the team is listed under More for HR and the admin only (walk F1); a test build has neither.
        // Away-day incidents is listed only with the server's answer for HR or a manager (P173); Verify my number and
        // Sign out other devices only signed in (P184, P183).
        // Sign in on a computer is reached through its own test (hybrid/ComputerSignInScreenTest.kt); Access requests
        // only with the server's part for the admin or a project manager (AccessRequestsScreenTest.kt); Faces to check only
        // with the server's part for a project manager (FaceChecksScreenTest.kt).
        for (tool in Tool.entries - Tool.FACES - Tool.PRESENCE - Tool.FACE_CHECKS - Tool.NUMBER - Tool.RECEIVER - Tool.SESSIONS - Tool.COMPUTER - Tool.FILES - Tool.ADMIN_HOME - Tool.ACCESS - Tool.PHONES - Tool.RECEIVERS - Tool.PEOPLE - Tool.ADMIN_SETTINGS - Tool.COMPUTER_CHANGE - Tool.SITES - Tool.ZONES - Tool.WALK - Tool.EXCEPTIONS - Tool.TEAMS - Tool.HR_PEOPLE) {
            tool(tool)
            reach(compose.onNode(hasText(tool.title) and !hasClickAction())).assertIsDisplayed()
            checkLayout("$name / ${tool.title}")
            compose.onNodeWithContentDescription("Back").performClick()
            compose.onNode(hasText("More") and !hasClickAction()).assertIsDisplayed()
        }
        // Every item on Data trace opens its detail, and the way back works.
        tool(Tool.TRACE)
        for (action in listOf("Sample: check-out refused", "Sample: check-in saved")) {
            compose.onNode(hasText(action, substring = true) and hasClickAction()).performScrollTo().performClick()
            compose.onNodeWithText("1. Screen: OK").assertIsDisplayed()
            compose.onNodeWithText("Copy this trace").performScrollTo().assertIsDisplayed()
            checkLayout("$name / trace detail")
            if (!wide) compose.onNodeWithText("Back to the list").performScrollTo().performClick()
            compose.onNode(hasText("Data trace") and !hasClickAction()).assertIsDisplayed()
        }
        // Every situation of the Welcome screens, and the help screen behind each one and the way back.
        tool(Tool.WELCOME)
        for (situation in Situation.entries) {
            compose.onNodeWithText("Situation: ${situation.label}").assertIsDisplayed()
            checkLayout("$name / welcome, ${situation.label}")
            // The sign-in's own screens carry no help: "How it works" describes the access request, which is not live.
            val signInScreen = situation in setOf(Situation.SIGN_IN, Situation.SIGN_IN_STARTED, Situation.SIGN_IN_ENDED, Situation.SIGN_IN_NO_COUNT, Situation.WORKING, Situation.STUCK, Situation.UPDATE, Situation.FORM, Situation.FORM_PROBLEMS, Situation.REKEY_FORM)
            assertEquals("help on ${situation.label}", if (signInScreen) 0 else 1, compose.onAllNodes(androidx.compose.ui.test.hasContentDescription("Help")).fetchSemanticsNodes().size)
            if (!signInScreen) {
                compose.onNodeWithContentDescription("Help").performClick()
                shown("How it works")
                checkLayout("$name / how it works")
                compose.onNodeWithText("Back").performScrollTo().performClick()
            }
            compose.onNodeWithText("Situation: ${situation.label}").performClick()
        }
        compose.onNodeWithText("Situation: ${Situation.NEW.label}").assertIsDisplayed()
        // Chat inside the frame: a space, a room and a conversation open and lead back (every link: ChatScreensTest).
        place(Place.CHAT).performClick()
        tap("Project 1")
        tap("Site A")
        reach(compose.onNode(hasText("Site A") and !hasClickAction())).assertIsDisplayed()
        checkLayout("$name / chat room Site A")
        tap("The concrete arrives at 11:00, keep the east gate free.")
        checkLayout("$name / chat conversation")
        if (!wide) reach(compose.onNodeWithContentDescription("Back")).performClick()
        reach(compose.onNodeWithContentDescription("Back")).performClick()
        reach(compose.onNodeWithContentDescription("Back")).performClick()
        compose.onNode(hasText("Chat") and !hasClickAction()).assertIsDisplayed()
        // Every mail conversation opens and leads back; so do the folders, a new mail and an attachment.
        tool(Tool.MAIL)
        for (sender in listOf("Project manager", "Supplier accounts", "IT Support", "HR (2)")) {
            tap(sender)
            reach(compose.onNode(hasText("Reply") and hasClickAction())).assertIsDisplayed()
            checkLayout("$name / mail from $sender")
            if (!wide) reach(compose.onNodeWithContentDescription("Back")).performClick()
        }
        tap("Folder: Received")
        shown("Folders")
        checkLayout("$name / mail folders")
        tap("Sent")
        shown("Folder: Sent")
        tap("Write a mail")
        shown("New mail")
        checkLayout("$name / new mail")
        tap("Discard this mail")
        tap("Folder: Sent")
        tap("Received")
        tap("Project manager")
        // Walk F12: an attachment that cannot open says so on its row and is no silent button.
        shown(com.example.erp.core.DriveFiles.NOT_SHOWN)
        assertEquals(0, compose.onAllNodes(hasText("pour-checklist.pdf") and hasClickAction()).fetchSemanticsNodes().size)
        reach(compose.onNode(hasText("Reply") and hasClickAction())).assertIsDisplayed()
    }

    private fun type(label: String, text: String) = reach(compose.onNode(androidx.compose.ui.test.hasSetTextAction() and hasText(label))).performTextInput(text)

    private fun absent(text: String) = assertEquals(text, 0, compose.onAllNodesWithText(text, substring = true).fetchSemanticsNodes().size)

    @Test
    fun mailFromOutsideSaysSoAndALinkShowsWhereItLeadsBeforeItOpens() {
        show(Palettes.LIGHT)
        tool(Tool.MAIL)
        // Unread is said in words; an outside sender too.
        reach(compose.onNode(hasText("Project manager") and hasText("New") and hasClickAction())).assertIsDisplayed()
        reach(compose.onNode(hasText("IT Support") and hasText("Outside") and hasClickAction())).assertIsDisplayed()
        tap("Supplier accounts")
        shown("This sender is not in the company.")
        // Pictures from the internet wait for a tap.
        shown("2 pictures from the internet are not loaded")
        tap("Show pictures")
        shown("2 pictures from the internet shown.")
        // The link says where it leads, asks, and "do not open" opens nothing.
        tap("Link to portal.supplier-example.net")
        shown("It leads to portal.supplier-example.net.")
        // Walk F13: the question is a dialog, on screen wherever the link was.
        inDialog("Do not open").performClick()
        shown("Stand-in: nothing is sent.")
        tap("Link to portal.supplier-example.net")
        inDialog("Open portal.supplier-example.net").performClick()
        shown("the browser would open portal.supplier-example.net")
        reach(compose.onNodeWithContentDescription("Back")).performClick()
        // Opening read it. The company's name in front of another domain is shown as what it is.
        tap("IT Support")
        shown("Link to example.com.account-check.net")
        reach(compose.onNodeWithContentDescription("Back")).performClick()
        assertEquals(0, compose.onAllNodes(hasText("Supplier accounts") and hasText("New")).fetchSemanticsNodes().size)
        // A sender inside the company carries no warning.
        tap("Project manager")
        absent("This sender is not in the company.")
    }

    @Test
    fun aReplyIsFilledInWarnsBeforeLeavingTheCompanyAndLandsInSent() {
        show(Palettes.LIGHT)
        tool(Tool.MAIL)
        tap("Project manager")
        tap("Reply to all") // the sender and the engineer in copy, not me
        shown("pm@example.com, engineer@example.com")
        shown("Re: Pour checklist for Friday")
        shown("Project manager wrote:")
        absent("goes outside the company")
        tap("Send")
        shown("Stand-in: put in Sent, not sent.")
        tap("Folder: Received")
        tap("Sent")
        reach(compose.onNode(hasText("To: pm@example.com, engineer@example.com") and hasClickAction())).assertIsDisplayed()
        // A new mail: no Send until it can be sent, an unreadable address is named, an outside one is warned about.
        tap("Write a mail")
        assertEquals(0, compose.onAllNodes(hasText("Send") and hasClickAction()).fetchSemanticsNodes().size)
        type("To", "engineer")
        type("Subject", "Tomorrow")
        shown("Not a mail address: engineer.")
        assertEquals(0, compose.onAllNodes(hasText("Send") and hasClickAction()).fetchSemanticsNodes().size)
        type("To", "@supplier-example.net")
        shown("This mail goes outside the company: engineer@supplier-example.net")
        tap("Send")
        reach(compose.onNode(hasText("To: engineer@supplier-example.net") and hasClickAction())).assertIsDisplayed()
        // Back from a new mail leads to the list, never into a mail read earlier.
        tap("Folder: Sent")
        tap("Received")
        tap("HR (2)")
        reach(compose.onNodeWithContentDescription("Back")).performClick()
        tap("Write a mail")
        tap("Discard this mail")
        shown("Folder: Received")
        assertEquals(0, compose.onAllNodes(hasText("Reply") and hasClickAction()).fetchSemanticsNodes().size)
        // Also straight after a reply was sent: a new mail then leads back to the list, not into that conversation.
        tap("HR (2)")
        tap("Reply")
        tap("Send")
        tap("Write a mail")
        type("Subject", "One\nline")
        shown("One line")
        tap("Discard this mail")
        shown("Folder: Received")
        assertEquals(0, compose.onAllNodes(hasText("Reply") and hasClickAction()).fetchSemanticsNodes().size)
    }

    /** Scrolled to as a person would; something outside any scrolling area is simply where it is. */
    private fun reach(node: androidx.compose.ui.test.SemanticsNodeInteraction) = node.also { runCatching { it.performScrollTo() } }

    private fun tap(label: String) = reach(compose.onNode(hasText(label) and hasClickAction())).performClick()

    /** A button of the open dialog (the page behind it may have a button with the same word). */
    private fun inDialog(label: String) = compose.onNode(hasText(label) and hasClickAction() and androidx.compose.ui.test.hasAnyAncestor(androidx.compose.ui.test.isDialog()))

    /** The dialog's "Sign out", once it has read what waits. */
    private fun signOutInDialog() {
        val button = hasText("Sign out") and androidx.compose.ui.test.isEnabled() and hasClickAction() and androidx.compose.ui.test.hasAnyAncestor(androidx.compose.ui.test.isDialog())
        compose.waitUntil(30_000) { compose.onAllNodes(button).fetchSemanticsNodes().isNotEmpty() }
        compose.onNode(button).performClick()
    }

    /** Every button of the open dialog is at least 48 dp tall. */
    private fun checkTargets(where: String) {
        val dialog = androidx.compose.ui.test.hasAnyAncestor(androidx.compose.ui.test.isDialog())
        val nodes = compose.onAllNodes(hasClickAction() and dialog).fetchSemanticsNodes()
        assertTrue("$where: no buttons", nodes.isNotEmpty())
        for (node in nodes) assertTrue("$where: a tap target is only ${node.size.height} px tall", node.size.height >= with(node.layoutInfo.density) { 48.dp.toPx() } - 1)
    }

    private fun shown(text: String) = reach(compose.onNodeWithText(text, substring = true)).assertIsDisplayed()

    /** One part of Inbox's segmented bar, read out as a tab (a Sent row can carry the same word as its pill). */
    private fun inboxView(label: String) = reach(compose.onNode(hasText(label) and hasClickAction() and androidx.compose.ui.test.SemanticsMatcher.expectValue(androidx.compose.ui.semantics.SemanticsProperties.Role, androidx.compose.ui.semantics.Role.Tab))).performClick()

    private fun heading(text: String) = reach(compose.onNode(hasText(text) and !hasClickAction())).assertIsDisplayed()

    /** Every button of the Welcome screens leads to the situation it names; none is a dead end. */
    @Test
    fun everyWelcomeButtonLeadsSomewhere() {
        show(Palettes.LIGHT)
        tool(Tool.WELCOME)
        fun go(to: Situation) {
            while (compose.onAllNodesWithText("Situation: ${to.label}").fetchSemanticsNodes().isEmpty()) compose.onNodeWithText("Situation:", substring = true).performClick()
        }
        shown("Your phone becomes your key.")
        tap("Request access")
        shown("Who you are")
        shown("I confirm that the only fingerprints and face enrolled on this phone are my own")
        tap("Open the camera") // the stand-in starts no camera and answers no photo
        shown("Only your project manager sees it, and it is deleted after the check.")
        tap("Confirm with fingerprint and send")
        shown("Show this code to your project manager")
        shown("042 517")
        // Starting again asks once more, and "keep" really keeps.
        tap("Start again")
        shown("Start again?")
        tap("Keep my request")
        shown("Request sent")
        tap("Check now") // the project manager confirmed
        shown("Your project manager confirmed who you are.")
        tap("Check now") // the admin approved and the link came
        shown("Make your sign-in key")
        shown("The key is for name@example.com.")
        // P386: the button and the phone's own box are named; nobody is told to touch a sensor before the box is there.
        shown("1. Tap \"Make my key\" below.")
        shown("Confirm with your finger. It opens a second time to sign you in.")
        shown("Your key stays inside this phone and never leaves it.")
        absent("sensor")
        tap("Make my key")
        shown("Signing you in")
        go(Situation.WAITING)
        tap("Start again")
        tap("Yes, start again")
        shown("Who you are")
        // The form's own Back (the preview's frame has one too, above it).
        compose.onAllNodesWithContentDescription("Back").onLast().performClick()
        shown("Your phone becomes your key.")
        go(Situation.MAKE_LOCK)
        shown("1. Tap \"Make my key\" below.")
        shown("2. Your phone's fingerprint box will then pop up. Confirm once with your finger.")
        absent("Touch the")
        tap("Make my key")
        shown("Welcome back")
        shown("Tap \"Open with fingerprint\" below. Your phone's fingerprint box will then pop up.")
        shown("This phone's key belongs to name@example.com.")
        tap("Open with fingerprint") // the stand-in answers with a miss
        shown("3 tries left")
        tap("Open with fingerprint") // and then with the last one
        shown("not recognised too many times in a row")
    }

    /** The sign-in's screens: every button leads on, "update the app" offers nothing, and sign-out asks once more. */
    @Test
    fun everySignInButtonLeadsSomewhereAndUpdateOffersNothing() {
        show(Palettes.LIGHT)
        tool(Tool.WELCOME)
        fun go(to: Situation) {
            while (compose.onAllNodesWithText("Situation: ${to.label}").fetchSemanticsNodes().isEmpty()) compose.onNodeWithText("Situation:", substring = true).performClick()
        }
        fun buttons() = compose.onAllNodes(hasClickAction()).fetchSemanticsNodes().size
        go(Situation.SIGN_IN)
        shown("Sign in with your fingerprint. This phone's key does it: no password.")
        shown("You sign in to erp.example.com.")
        shown("This phone's key signs in as name@example.com.")
        // Everything else that can be tapped (the bar, the preview's own switch) is the same on every situation.
        val around = buttons() - 1
        tap("Sign in with fingerprint")
        shown("Signing you in")
        assertEquals("nothing to tap while the server is asked", around, buttons())
        go(Situation.SIGN_IN_STARTED)
        shown("A sign-in was started.")
        tap("Sign in with fingerprint")
        shown("Signing you in")
        go(Situation.SIGN_IN_ENDED)
        shown("The company system ended your sign-in on this phone.")
        tap("Sign in with fingerprint")
        shown("Signing you in")
        go(Situation.STUCK)
        shown("No connection, so the sign-in could not be finished.")
        tap("Try again")
        shown("Signing you in")
        // Sign-out asks once, in a dialog, and "Cancel" really stays.
        go(Situation.STUCK)
        tap("Sign out")
        shown(SIGN_OUT_QUESTION)
        inDialog("Cancel").performClick()
        absent(SIGN_OUT_QUESTION)
        shown("Not finished")
        tap("Sign out")
        signOutInDialog()
        shown("Sign in with your fingerprint.")
        go(Situation.UPDATE)
        shown("Update the app")
        shown("This version of the app is too old, and the new one is not ready yet. Please ask your admin.")
        assertEquals("update offers nothing", around, buttons())
    }

    /** More, This phone: who is signed in and to which server; sign-out asks once more. */
    @Test
    fun thisPhoneSaysWhoIsSignedInAndSignOutAsksOnceMore() {
        // P142: the role line, never the user ID; P143: the newer release's address as text, never a link the app opens.
        val update = "A newer version of the app is ready (0.2.0). Download it in the phone's browser from " + "https" + "://erp.example.com/app-download"
        show(Palettes.LIGHT, signedIn = "Person A (Supervisor), on erp.example.com", newerServer = true, updateNotice = update)
        tool(Tool.PHONE)
        shown("Signed in")
        shown("Person A (Supervisor), on erp.example.com")
        shown("The company system is newer than this app.")
        shown(update)
        assertEquals("the address is text, never a button", 0, compose.onAllNodes(hasText(update, substring = true) and hasClickAction()).fetchSemanticsNodes().size)
        tap("Sign out")
        shown(SIGN_OUT_QUESTION)
        inDialog("Cancel").performClick()
        assertEquals("Cancel changes nothing", 0, signOuts)
        absent(SIGN_OUT_QUESTION)
        shown("Person A (Supervisor), on erp.example.com")
        // Back closes it and changes nothing.
        tap("Sign out")
        shown(SIGN_OUT_QUESTION)
        (org.robolectric.shadows.ShadowDialog.getLatestDialog() as androidx.activity.ComponentDialog).onBackPressedDispatcher.onBackPressed()
        compose.waitForIdle()
        assertEquals("Back changes nothing", 0, signOuts)
        absent(SIGN_OUT_QUESTION)
        // So does a tap beside it.
        tap("Sign out")
        shown(SIGN_OUT_QUESTION)
        val beside = org.robolectric.shadows.ShadowDialog.getLatestDialog()
        val at = android.os.SystemClock.uptimeMillis()
        for (action in listOf(android.view.MotionEvent.ACTION_DOWN, android.view.MotionEvent.ACTION_UP)) {
            beside.dispatchTouchEvent(android.view.MotionEvent.obtain(at, at, action, -500f, -500f, 0))
        }
        compose.waitForIdle()
        assertEquals("a tap beside it changes nothing", 0, signOuts)
        absent(SIGN_OUT_QUESTION)
        shown("Person A (Supervisor), on erp.example.com")
        tap("Sign out")
        compose.onNode(androidx.compose.ui.test.isDialog()).assertExists()
        checkTargets("the sign-out dialog")
        signOutInDialog()
        assertEquals(1, signOuts)
        absent(SIGN_OUT_QUESTION)
    }

    @Test
    fun aTestBuildWithoutAServerSaysThatNobodyIsSignedInAndOffersNoSignOut() {
        show(Palettes.LIGHT)
        tool(Tool.PHONE)
        shown("Nobody: this test build has nothing to sign in to")
        absent("Sign out")
        absent("The company system is newer")
    }

    @Test
    fun refusedRanOutAndKeyGoneSayWhyAndLeadToANewRequest() {
        show(Palettes.LIGHT)
        tool(Tool.WELCOME)
        fun go(to: Situation) {
            while (compose.onAllNodesWithText("Situation: ${to.label}").fetchSemanticsNodes().isEmpty()) compose.onNodeWithText("Situation:", substring = true).performClick()
        }
        go(Situation.APPROVED)
        shown("Approved. The app makes your sign-in key now.")
        go(Situation.LINK_LOST)
        shown("Ask your admin to approve your request again.")
        go(Situation.OFFLINE)
        shown("Cannot check right now: no connection.")
        go(Situation.REFUSED)
        shown("refused after the identity check")
        assertEquals("no code once it is closed", 0, compose.onAllNodesWithText("042 517").fetchSemanticsNodes().size)
        tap("Ask again")
        shown("Who you are")
        go(Situation.EXPIRED)
        shown("This request ran out")
        tap("Ask again")
        shown("Who you are")
        go(Situation.FORM_PROBLEMS)
        shown("Enter your work mail address, like name@example.com.")
        shown("Take a photo of your face.")
        go(Situation.WEAK_PHONE)
        shown("No key was made.")
        absent("Make my key") // neither the button nor a step that names it
        // B1: a new key is offered only when this phone's key can never sign in again, and given up only after a yes.
        go(Situation.SIGN_IN_ENDED)
        absent("Ask for a new key")
        go(Situation.SIGN_IN_NO_COUNT)
        shown(AppKey.NO_COUNT)
        tap("Ask for a new key")
        shown(NEW_KEY_QUESTION)
        inDialog("Keep my key").performClick()
        absent(NEW_KEY_QUESTION)
        shown("Sign in with fingerprint")
        tap("Ask for a new key")
        inDialog("Give up this key").performClick()
        // P172: a key the person had leads to the re-key, its reason known.
        shown("Prove it's you")
        shown("Why you need a new key")
        go(Situation.GONE)
        shown("not recognised too many times in a row")
        shown(KEY_GONE_OLD_KEY)
        tap("Ask for a new key")
        shown("Your phone becomes your key.")
        shown(HAD_THE_APP)
        tap("I had the app before")
        shown("Prove it's you")
        go(Situation.GONE)
        tap("Prove it's you with your face")
        shown("Prove it's you")
        tap("Confirm with fingerprint and send")
        // The re-key waits for its face check: no check code, the face check offered.
        shown(com.example.erp.core.SignupState.FACE_NEEDED.words)
        absent("Show this code to your project manager")
        tap("Take the face check")
        shown(com.example.erp.core.SignupState.FACE_MATCHED.words)
        tap("Check now")
    }

    /** The erase warning on the sign-in screen compares user IDs only, never the shown name; the dialog needs [WelcomeFacts.newKey]. */
    @Test
    fun theSignInScreenWarnsOfTheEraseOnlyForADifferentPerson() {
        val same = WelcomeFacts(account = "Person A", user = "a@example.com", keyFor = "a@example.com", now = java.time.LocalDateTime.of(2026, 12, 5, 9, 0), newKey = true)
        var facts by mutableStateOf(same)
        val nothing = {}
        val actions = WelcomeActions(nothing, {}, nothing, {}, nothing, nothing, nothing, nothing, nothing, nothing, nothing, null, nothing, nothing, {}, {}, nothing, nothing, nothing)
        compose.setContent { ErpTheme(Palettes.LIGHT) { WelcomeScreen(com.example.erp.core.Welcome.NeedsSignIn(), facts, actions) } }
        // The same person, shown by a name that differs from the address: nothing of theirs would be erased.
        shown("This phone's key signs in as a@example.com.")
        absent("it is erased first")
        // A different person whose shown name equals the key's user name: the warning is not hidden by the name.
        facts = same.copy(account = "a@example.com", user = "b@example.com")
        compose.waitForIdle()
        shown("This phone holds the work of a@example.com. If someone else signs in, it is erased first.")
        // The question is open, then the key turns out usable after all (newKey is memory only): the question goes.
        tap("Ask for a new key")
        shown(NEW_KEY_QUESTION)
        facts = facts.copy(newKey = false)
        compose.waitForIdle()
        absent(NEW_KEY_QUESTION)
        absent("Ask for a new key")
        // The offer comes again: the question does not open by itself.
        facts = facts.copy(newKey = true)
        compose.waitForIdle()
        absent(NEW_KEY_QUESTION)
        shown("Ask for a new key")
        // Shown beside the service's "no key" refusal too: it does not say the account still holds the old key; it names the re-key.
        assertFalse(NEW_KEY_QUESTION.contains("still has the old key"))
        assertTrue(NEW_KEY_QUESTION.contains("You then prove it's you with your face, and your project manager confirms."))
    }

    /** P395: the offered key: its account named, one button for it, and the page's own ways stay; without the offer nothing of it. */
    @Test
    fun theKeyOfALostAnswerIsOfferedByNameOnBothSignedOutPages() {
        val asked = com.example.erp.core.SignupRecord("S".repeat(48), "042517", com.example.erp.core.SignupState.APPROVED, java.time.Instant.parse("2026-12-26T10:00:00Z"))
        val none = WelcomeFacts(account = "", keyFor = "a@example.com", now = java.time.LocalDateTime.of(2026, 12, 25, 9, 0))
        var facts by mutableStateOf(none)
        var front by mutableStateOf<com.example.erp.core.Welcome>(com.example.erp.core.Welcome.RequestAccess)
        var signIns = 0
        val nothing = {}
        val actions = WelcomeActions(nothing, {}, nothing, {}, nothing, nothing, nothing, nothing, nothing, nothing, { signIns++ }, null, nothing, nothing, {}, {}, nothing, nothing, nothing)
        compose.setContent { ErpTheme(Palettes.LIGHT) { WelcomeScreen(front, facts, actions) } }
        for ((page, own) in listOf(com.example.erp.core.Welcome.RequestAccess to "Request access", com.example.erp.core.Welcome.Asked(asked, "words") to "Check now")) {
            front = page
            facts = none
            compose.waitForIdle()
            absent("a@example.com")
            absent("Sign in with fingerprint")
            facts = none.copy(tryKey = true)
            compose.waitForIdle()
            shown("This phone made a key for a@example.com, but the app does not know if the login service took it. To try this key, tap Sign in with fingerprint.")
            shown(own)
            val before = signIns
            compose.onNode(hasText("Sign in with fingerprint") and hasClickAction()).performScrollTo().performClick()
            assertEquals("the person's tap", before + 1, signIns)
        }
        // While it signs in, "Request access" and the new-phone check, which would do nothing, are not drawn.
        front = com.example.erp.core.Welcome.RequestAccess
        facts = none.copy(tryKey = true, busy = SignupDesk.WORKING)
        compose.waitForIdle()
        shown(SignupDesk.WORKING)
        absent("Request access")
        absent("I had the app before")
    }

    /** P395: the long wait's two lines, whole on every page that shows the wait, in each look. */
    private fun theLongWaitIsReadable() {
        val asked = com.example.erp.core.SignupRecord("S".repeat(48), "042517", com.example.erp.core.SignupState.APPROVED, java.time.Instant.parse("2026-12-26T10:00:00Z"))
        val words = "Talking to the login service…\nNo answer yet. The app keeps trying for a few minutes. Please keep it open."
        assertEquals(words, SignupDesk.WORKING + "\n" + SignupDesk.STILL_TRYING)
        var palette by mutableStateOf(Palettes.LIGHT)
        var front by mutableStateOf<com.example.erp.core.Welcome>(com.example.erp.core.Welcome.MakeAppKey)
        val facts = WelcomeFacts(account = "", keyFor = "a@example.com", now = java.time.LocalDateTime.of(2026, 12, 25, 9, 0), busy = words)
        val nothing = {}
        val actions = WelcomeActions(nothing, {}, nothing, {}, nothing, nothing, nothing, nothing, nothing, nothing, nothing, null, nothing, nothing, {}, {}, nothing, nothing, nothing)
        compose.setContent { ErpTheme(palette) { WelcomeScreen(front, facts, actions) } }
        for (look in Palettes.all) for (page in listOf(com.example.erp.core.Welcome.MakeAppKey, com.example.erp.core.Welcome.RequestAccess, com.example.erp.core.Welcome.Asked(asked, "words"), com.example.erp.core.Welcome.NeedsSignIn())) {
            palette = look
            front = page
            compose.waitForIdle()
            compose.onNodeWithText(words).performScrollTo().assertIsDisplayed()
            val layouts = mutableListOf<androidx.compose.ui.text.TextLayoutResult>()
            compose.onNodeWithText(words).fetchSemanticsNode().config[androidx.compose.ui.semantics.SemanticsActions.GetTextLayoutResult].action!!(layouts)
            assertFalse("${look.name}: cut", layouts.single().hasVisualOverflow)
            assertTrue("${look.name}: at least 15 sp", layouts.single().layoutInput.style.fontSize.value >= 15f)
        }
    }

    @Test fun p395_theLongWaitInEveryLook() = theLongWaitIsReadable()

    @Test @Config(fontScale = 2.0f) fun p395_theLongWaitInEveryLookAtDoubleFontSize() = theLongWaitIsReadable()

    /** P331: the reports' notice, word for word as the owner agreed on 22 Dec 2026; its second sentence (P336): docs/decisions.md, 23 Dec 2026; only the title differs between builds. */
    @Test
    fun theReportsNoticeSaysTheOwnersWordsAndHasOneButton() {
        var test by mutableStateOf(true)
        var oks = 0
        compose.setContent { ErpTheme(Palettes.LIGHT) { ReportsNotice(test, "A Person, 00000 00000") { oks++ } } }
        val words = listOf(
            "During the test, this app sends its own log and pictures of its own screens to the app team. It does this after a problem, when the app team asks, and when you sign out.",
            "Once a day it also sends how fast the app worked: which parts of the app you used, when, how long they took, how much data they used and if they failed. Your phone's model and the kind and strength of its network go with it. It is kept under your account. No names of other people, no places and no amounts of money are in it.",
            "Passwords, invitation links and codes are blacked out.",
            "Mail and chat screens can be in the pictures. Face photos and bank details can be in them too.",
            "The app never sends pictures of other apps.",
            "The app team deletes the reports after 14 days.",
            "Questions? Ask A Person, 00000 00000.",
        )
        for ((build, title, other) in listOf(
            Triple(true, "This is a test app", "This app sends reports to the app team"),
            Triple(false, "This app sends reports to the app team", "This is a test app"),
        )) {
            test = build
            compose.waitForIdle()
            for (line in words + title) compose.onNodeWithText(line).performScrollTo().assertIsDisplayed()
            assertEquals(0, compose.onAllNodesWithText(other).fetchSemanticsNodes().size)
        }
        assertEquals("one button", 1, compose.onAllNodes(androidx.compose.ui.test.hasClickAction()).fetchSemanticsNodes().size)
        compose.onNodeWithText("OK").performScrollTo().performClick()
        assertEquals(1, oks)
    }

    /** b63: the titles show the build's app name (private `erpAppName`), the neutral default when it is not set. */
    @Test
    fun theWelcomeTitlesShowTheAppName_theDefaultWhenNotSet() {
        var facts by mutableStateOf(WelcomeFacts(account = "", now = java.time.LocalDateTime.of(2026, 12, 5, 9, 0)))
        var front by mutableStateOf<com.example.erp.core.Welcome>(com.example.erp.core.Welcome.RequestAccess)
        val nothing = {}
        val actions = WelcomeActions(nothing, {}, nothing, {}, nothing, nothing, nothing, nothing, nothing, nothing, nothing, null, nothing, nothing, {}, {}, nothing, nothing, nothing)
        compose.setContent { ErpTheme(Palettes.LIGHT) { WelcomeScreen(front, facts, actions) } }
        compose.onNodeWithText(com.example.erp.core.AppName.DEFAULT).assertIsDisplayed()
        facts = facts.copy(appName = com.example.erp.core.AppName.shown("Example Works"))
        compose.waitForIdle()
        compose.onNodeWithText("Example Works").assertIsDisplayed()
        front = com.example.erp.core.Welcome.NeedsSignIn()
        compose.waitForIdle()
        compose.onNodeWithText("Example Works").assertIsDisplayed()
        assertEquals(0, compose.onAllNodesWithText(com.example.erp.core.AppName.DEFAULT).fetchSemanticsNodes().size)
    }

    /**
     * b133 (core StartWait): the gate after a long time closed says a slow server after 5 s with the seconds, keeps
     * counting across Working and Stuck (a failed try is said, "Try again" stays as an extra), says no signal in plain
     * words, and the line goes the moment an answer ends the gate.
     */
    @Test
    fun theGateSaysASlowServerAfterFiveSecondsAndTheLineGoesWithTheAnswer() {
        var facts by mutableStateOf(WelcomeFacts(account = "", now = java.time.LocalDateTime.of(2026, 12, 18, 14, 38), checking = true, gate = GateView(0, true)))
        var front by mutableStateOf<com.example.erp.core.Welcome>(com.example.erp.core.Welcome.Working)
        val nothing = {}
        val actions = WelcomeActions(nothing, {}, nothing, {}, nothing, nothing, nothing, nothing, nothing, nothing, nothing, null, nothing, nothing, {}, {}, nothing, nothing, nothing)
        compose.setContent { ErpTheme(Palettes.LIGHT) { WelcomeScreen(front, facts, actions) } }
        compose.waitForIdle()
        shown("Checking who you are")
        compose.mainClock.advanceTimeBy(4_500)
        compose.waitForIdle()
        absent("is slow")
        compose.mainClock.advanceTimeBy(1_000)
        compose.waitForIdle()
        shown("The company system is slow. Still trying… 5 s")
        compose.mainClock.advanceTimeBy(2_000)
        compose.waitForIdle()
        shown("The company system is slow. Still trying… 7 s")
        // A try failed: the door is Stuck with its "Try again", the count goes on, the tries go on by themselves.
        front = com.example.erp.core.Welcome.Stuck(com.example.erp.core.SignInFailure.OFFLINE_TOO_LONG.sentence, retry = true)
        facts = facts.copy(gate = GateView(1, true, noAnswer = true))
        compose.mainClock.advanceTimeBy(1_000)
        compose.waitForIdle()
        shown("No answer from the company system yet. Trying again by itself… 8 s")
        shown("Try again")
        // No signal: said in plain words.
        facts = facts.copy(gate = GateView(1, false, noAnswer = true))
        compose.mainClock.advanceTimeBy(100)
        compose.waitForIdle()
        shown(com.example.erp.core.StartWait.NO_SIGNAL)
        // The next try runs (Working again): the count is kept.
        front = com.example.erp.core.Welcome.Working
        // The server answered (try later): the neutral line, never "no answer".
        facts = facts.copy(gate = GateView(1, true, noAnswer = false))
        compose.mainClock.advanceTimeBy(1_000)
        compose.waitForIdle()
        shown("Trying again by itself… 9 s")
        absent("No answer from")
        // The answer came: the gate is over; a later gate starts its count from nothing.
        facts = facts.copy(gate = null)
        compose.mainClock.advanceTimeBy(100)
        compose.waitForIdle()
        absent("Still trying")
        absent("Trying again by itself")
        facts = facts.copy(gate = GateView(0, true))
        compose.mainClock.advanceTimeBy(2_000)
        compose.waitForIdle()
        absent("is slow")
    }

    /** The lock page while the key is still not found after a restart: "Set up again" in sight, two taps with its warning, and "Cancel" changes nothing. */
    @Test
    fun theLockPageOffersSetUpAgainOnlyWhenItIsOffered() {
        val plain = WelcomeFacts(account = "", now = java.time.LocalDateTime.of(2026, 12, 30, 9, 0))
        var facts by mutableStateOf(plain)
        var again = 0
        val nothing = {}
        val actions = WelcomeActions(nothing, {}, nothing, {}, nothing, nothing, nothing, nothing, nothing, nothing, nothing, null, nothing, nothing, {}, {}, nothing, nothing, { again++ })
        compose.setContent { ErpTheme(Palettes.LIGHT) { WelcomeScreen(com.example.erp.core.Welcome.Unlock, facts, actions) } }
        absent("Set up again")
        facts = plain.copy(trouble = AppKey.CHIP)
        compose.waitForIdle()
        shown("Restart your phone.")
        absent("Set up again") // not before the phone was started again
        facts = plain.copy(trouble = AppKey.CHIP, offered = true)
        compose.waitForIdle()
        shown("Restart your phone.")
        val button = compose.onNode(hasText("Set up again") and hasClickAction())
        button.performScrollTo().performClick()
        compose.onNodeWithText("Setting up again loses unsent work.").assertIsDisplayed()
        assertTrue("no tap through another app's window", org.robolectric.shadows.ShadowDialog.getLatestDialog().window!!.decorView.filterTouchesWhenObscured)
        checkTargets("the set up again question")
        compose.onNodeWithText("Cancel").performClick()
        compose.waitForIdle()
        absent("Setting up again loses unsent work.")
        assertEquals("nothing yet", 0, again)
        button.performClick()
        compose.waitForIdle()
        compose.onAllNodes(hasText("Set up again") and hasClickAction())[1].performClick()
        compose.waitForIdle()
        assertEquals(1, again)
        // The key store answers while the question is open: the question goes with the offer.
        button.performClick()
        facts = plain
        compose.waitForIdle()
        absent("Set up again")
        // Offered once more: the button, never the old question.
        facts = plain.copy(trouble = AppKey.CHIP, offered = true)
        compose.waitForIdle()
        shown("Set up again")
        absent("Setting up again loses unsent work.")
    }

    /** SF2: the administrator's sentence only when an enrolled sign-in key went with the lock's key. */
    @Test
    fun theKeyGoneScreenNamesTheAdministratorOnlyWhenAnEnrolledKeyWasLost() {
        var facts by mutableStateOf(WelcomeFacts(account = "", now = java.time.LocalDateTime.of(2026, 12, 5, 9, 0)))
        val nothing = {}
        val actions = WelcomeActions(nothing, {}, nothing, {}, nothing, nothing, nothing, nothing, nothing, nothing, nothing, null, nothing, nothing, {}, {}, nothing, nothing, nothing)
        compose.setContent { ErpTheme(Palettes.LIGHT) { WelcomeScreen(com.example.erp.core.Welcome.KeyGone(com.example.erp.core.KeyLoss.MISSES), facts, actions) } }
        shown(KEY_GONE_LEAD)
        absent("administrator")
        absent("Prove it's you with your face")
        facts = facts.copy(oldKey = true)
        compose.waitForIdle()
        shown(KEY_GONE_OLD_KEY)
        shown("Prove it's you with your face")
    }

    /** P323: the erase page in one look: two taps, "Not now" changes nothing, and a refusal shows its own words and no button. */
    private fun erasePage(palette: Palette) {
        var asked = 0
        compose.setContent { ErpTheme(palette) { EraseScreen { asked++; false } } }
        val button = compose.onNode(hasText("Erase this app's data") and hasClickAction())
        shown("This phone could not be cleared after sign-out. Nobody can sign in on it until that is done. You can erase everything this app keeps on this phone. Work that was not sent yet is lost. Other apps and photos stay.")
        button.performScrollTo().assertIsDisplayed()
        val tall = button.fetchSemanticsNode().let { it.size.height to with(it.layoutInfo.density) { 48.dp.toPx() } }
        assertTrue("the button is ${tall.first} px tall", tall.first >= tall.second - 1)
        compose.onAllNodes(hasClickAction()).assertCountEquals(1) // one button, nothing else to tap
        button.performClick()
        compose.onNodeWithText("Erase everything this app keeps on this phone? This cannot be undone.").assertIsDisplayed()
        checkTargets("the erase question")
        assertEquals("one tap erases nothing", 0, asked)
        inDialog("Not now").performClick()
        absent("This cannot be undone")
        assertEquals(0, asked)
        button.performScrollTo().performClick()
        inDialog("Erase").performClick()
        assertEquals(1, asked)
        shown("This phone could not erase the app's data. Remove the app and install it again.")
        compose.onAllNodes(hasClickAction()).assertCountEquals(0)
    }

    @Test fun p323_erasePageLight() = erasePage(Palettes.LIGHT)

    @Test fun p323_erasePageDark() = erasePage(Palettes.DARK)

    @Test fun p323_erasePageOutdoor() = erasePage(Palettes.OUTDOOR)

    @Test @Config(fontScale = 2.0f) fun p323_erasePageAtDoubleFontSize() = erasePage(Palettes.OUTDOOR)

    @Test fun everyLinkLight() = walk(Palettes.LIGHT, wide = false)

    @Test fun everyLinkDark() = walk(Palettes.DARK, wide = false)

    @Test fun everyLinkOutdoor() = walk(Palettes.OUTDOOR, wide = false)

    @Test @Config(qualifiers = "w1100dp-h800dp") fun everyLinkOnATablet() = walk(Palettes.LIGHT, wide = true)

    @Test @Config(qualifiers = "w1100dp-h800dp") fun everyLinkOnATabletInTheDark() = walk(Palettes.DARK, wide = true)

    @Test @Config(fontScale = 2.0f) fun everyLinkAtDoubleFontSize() = walk(Palettes.LIGHT, wide = false)

    @Test @Config(fontScale = 2.0f) fun everyLinkOutdoorAtDoubleFontSize() = walk(Palettes.OUTDOOR, wide = false)

    @Test
    fun aFailedTraceNamesItsPointAndKeepsValuesToTestBuilds() {
        show(Palettes.LIGHT, testBuild = true)
        tool(Tool.TRACE)
        // The row card says the state in words (a pill) and where it stopped, before anything is opened.
        compose.onNode(hasText("Sample: check-out refused", substring = true) and hasText("Failed") and hasText("Stopped at 5. Company system") and hasClickAction()).assertIsDisplayed()
        compose.onNode(hasText("Sample: check-in saved", substring = true) and hasText("Saved") and hasClickAction()).performScrollTo().assertIsDisplayed()
        compose.onNode(hasText("Sample: check-out refused", substring = true) and hasClickAction()).performScrollTo().performClick()
        compose.onNodeWithText("5. Company system: Failed").assertIsDisplayed()
        compose.onNodeWithText("Usually means: a rule of the company system said no, or it failed.").performScrollTo().assertIsDisplayed()
        compose.onNodeWithText("6. Read-back: Not reached").performScrollTo().assertIsDisplayed() // below the first screenful: scrolled to, as a person would
        assertEquals(1, compose.onAllNodesWithText("sample values", substring = true).fetchSemanticsNodes().size)
    }

    @Test
    fun theRealAppShowsNoValuesAndNoSampleButton() {
        val tracer = Tracer()
        TestParts.sampleTraces(tracer)
        compose.setContent {
            ErpTheme(Palettes.LIGHT) {
                AppFrame(FrameState(Palettes.LIGHT, testBuild = false, tracer.all(), phone, "Test Phone", "0.1.0", true, true, false, lux = 24f), { _, done -> done(true, null) }, AlertActions({}, {}, {}, {}, { false }, {}), {}, {}, {})
            }
        }
        // The real app opens on More, its only finished place; no unfinished place and no stand-in can be reached.
        compose.onNode(hasText("More") and !hasClickAction()).assertIsDisplayed()
        for (unfinished in listOf(Place.COCKPIT, Place.TASKS, Place.INBOX, Place.CHAT)) {
            assertEquals("${unfinished.label} is not in the real app", 0, compose.onAllNodesWithText(unfinished.label).fetchSemanticsNodes().size)
        }
        for (unfinished in listOf(Tool.MAIL, Tool.HR)) {
            assertEquals("${unfinished.title} is not in the real app", 0, compose.onAllNodesWithText(unfinished.title).fetchSemanticsNodes().size)
        }
        assertEquals("the Welcome stand-in is not in the real app", 0, compose.onAllNodesWithText(Tool.WELCOME.title).fetchSemanticsNodes().size)
        // b102: no key from an administrator's invitation in a real build.
        absent(Tool.INVITE.title)
        absent(Group.TEST.title)
        // No made-up number on the bar of a real build (review, 30 Nov).
        assertEquals("no stand-in count on the bar", 0, compose.onAllNodesWithContentDescription(":", substring = true, useUnmergedTree = true).fetchSemanticsNodes().size)
        tool(Tool.TRACE)
        assertEquals(0, compose.onAllNodesWithText("Add a sample trace", substring = true).fetchSemanticsNodes().size)
        assertEquals(0, compose.onAllNodesWithText("Try the connection", substring = true).fetchSemanticsNodes().size)
        compose.onNode(hasText("Sample: check-out refused", substring = true) and hasClickAction()).performClick()
        assertEquals(0, compose.onAllNodesWithText("sample values", substring = true).fetchSemanticsNodes().size)
        tool(Tool.ALERTS)
        shown("Test my alerts")
        absent("Signal:")
        absent("Delivery address")
        tool(Tool.PHONE)
        assertEquals(0, compose.onAllNodesWithText("Safe", substring = true).fetchSemanticsNodes().size)
        shown(NO_KEY_YET)
        tool(Tool.DISPLAY)
        assertEquals(0, compose.onAllNodesWithText("lux", substring = true).fetchSemanticsNodes().size)
    }

    @Test
    fun theBarHasTheFivePlacesAndMoreAlwaysLeadsBackToItsList() {
        show(Palettes.LIGHT)
        // The app opens on Cockpit (owner, 29 Nov), and the bar has the owner's five places in his order.
        compose.onNode(hasText("Cockpit") and !hasClickAction()).assertIsDisplayed()
        assertEquals(listOf("Cockpit", "Tasks", "Inbox", "Chat", "More"), Place.entries.map { it.label })
        // More in three groups; Mail and HR are under Work, and More says how much mail is unread.
        place(Place.MORE).performClick()
        // Headings in words, never in capitals (the delta of 5 Dec); Admin only with a row in it (AD0).
        for (group in Group.entries - Group.ADMIN) shown(group.title)
        absent(Group.ADMIN.title)
        shown("2 unread. Your mail.")
        // A tap on More shows More's list, also from inside one of its screens.
        tool(Tool.DISPLAY)
        place(Place.MORE).performClick()
        compose.onNode(hasText("More") and !hasClickAction()).assertIsDisplayed()
        for (item in Tool.entries - Tool.FACES - Tool.PRESENCE - Tool.FACE_CHECKS - Tool.NUMBER - Tool.RECEIVER - Tool.SESSIONS - Tool.COMPUTER - Tool.FILES - Tool.ADMIN_HOME - Tool.ACCESS - Tool.PHONES - Tool.RECEIVERS - Tool.PEOPLE - Tool.ADMIN_SETTINGS - Tool.COMPUTER_CHANGE - Tool.SITES - Tool.ZONES - Tool.WALK - Tool.EXCEPTIONS - Tool.TEAMS - Tool.HR_PEOPLE) reach(compose.onNode(hasText(item.title) and hasClickAction())).assertIsDisplayed()
        // Access requests is not listed without the server's part for the admin or a project manager (state.accessRequests).
        absent(Tool.ACCESS.title)
        absent(Tool.EXCEPTIONS.title)
        // R29: People in HR only with the server's part for HR (state.hrPeople).
        absent(Tool.HR_PEOPLE.title)
        absent(Tool.FACES.title)
        // Sign out other devices (P183) is listed only while someone is signed in (state.sessions).
        absent(Tool.SESSIONS.title)
        // b113: People and Site setup only for the admin, with the server's part (state.adminLists, state.adminPhone).
        absent(Tool.PEOPLE.title)
        absent(Tool.ADMIN_HOME.title)
        absent(Tool.SITES.title)
        // "Settings" (the admin's) is a whole row of its own; the test builds' "Settings preview" is another.
        assertEquals(0, compose.onAllNodes(hasText(Tool.ADMIN_SETTINGS.title) and hasClickAction()).fetchSemanticsNodes().size)
        // Away-day incidents is not listed without the server's answer for HR or a manager (state.presence).
        absent(Tool.PRESENCE.title)
        // Faces to check is not listed without the server's part for a project manager (state.faceChecks, FaceChecksScreenTest.kt).
        absent(Tool.FACE_CHECKS.title)
        // Verify my number is not listed without the server's part (state.numberCheck).
        absent(Tool.NUMBER.title)
        // Receive number checks is not listed unless the admin made this phone a receiver (state.receiver, ReceiverScreenTest.kt).
        absent(Tool.RECEIVER.title)
        absent(Tool.COMPUTER.title)
    }

    @Test
    fun approvingNeedsTheEvidenceSeenAndTheFingerprintAndSaysWhatIsSigned() {
        show(Palettes.LIGHT)
        place(Place.INBOX).performClick()
        // What is due today comes before the rest; what came back to me is under Sent (walk F6).
        absent("REJECTED (")
        shown("DUE TODAY (1)")
        tap("Payment to a supplier")
        shown("₹1,50,000.00")
        shown("Prepared by Accounts, S. Example")
        // No Approve until the person says they have looked at it.
        assertEquals(0, compose.onAllNodes(hasText("Approve with your fingerprint") and hasClickAction()).fetchSemanticsNodes().size)
        reach(compose.onNode(hasText("I have looked at everything above", substring = true) and hasClickAction())).performClick()
        // A finger that does not match decides nothing and says so.
        fingerprintMatches = false
        tap("Approve with your fingerprint")
        shown("Not signed. 4 tries left. After 5 misses in a row the key is erased.")
        assertEquals(listOf("Approve ₹1,50,000.00: Payment to a supplier"), signed)
        fingerprintMatches = true
        tap("Approve with your fingerprint")
        shown("Approved. It moves on to the next step.")
        tap("Back to the list")
        absent("Payment to a supplier")
        tap("Done")
        reach(compose.onNode(hasText("Payment to a supplier") and hasText("Approved") and hasClickAction())).assertIsDisplayed()
    }

    @Test
    fun rejectingNeedsNoReasonAndTheSenderIsTold() {
        show(Palettes.LIGHT)
        place(Place.INBOX).performClick()
        tap("Leave, 3 days")
        tap("Reject")
        shown("A reason is not required")
        tap("Reject with your fingerprint") // without any reason
        assertEquals(listOf("Reject: Leave, 3 days"), signed)
        shown("Rejected. Site supervisor, K. Example is told.")
        reach(compose.onNode(hasText("Open the next one", substring = true) and hasClickAction())).performClick() // leads on
        reach(compose.onNodeWithContentDescription("Back")).performClick()
        // With a quick reason and own words.
        tap("Payment to a supplier")
        tap("Reject")
        // The reasons fit a payment: nothing about photos here.
        absent("Photo not clear")
        tap("Amount is wrong")
        type("In your own words (optional)", "Invoice says less")
        tap("Reject with your fingerprint")
        tap("Back to the list")
        tap("Done")
        tap("Payment to a supplier")
        shown("Rejected by you")
        shown("Reason: Amount is wrong: Invoice says less")
        // Walk F3: a rejected one presented again and approved shows its last state, not "Rejected".
        reach(compose.onNodeWithContentDescription("Back")).performClick()
        reach(compose.onNode(hasText("Purchase request: sand") and hasText("Approved") and hasClickAction())).assertIsDisplayed()
        // Walk F6: what was rejected back to me is not "Waiting for me"; it is under Sent, says by whom and why, what to
        // do next in plain words, and offers no decision.
        inboxView("Waiting")
        absent("Purchase request: cement")
        absent("Advance for site expenses")
        tap("Sent")
        tap("Purchase request: cement")
        shown("Rejected by Management, R. Example")
        shown("Rejected. Make a new request if it is still needed.")
        absent("orrect")
        assertEquals(0, compose.onAllNodes(hasText("Reject") and hasClickAction()).fetchSemanticsNodes().size)
        assertEquals(0, compose.onAllNodes(hasText("Decide later") and hasClickAction()).fetchSemanticsNodes().size)
    }

    @Test
    fun whoDoesNotDecideNowIsRemindedInTwoHoursAndThereIsNoDecideLater() {
        show(Palettes.LIGHT)
        place(Place.INBOX).performClick()
        tap("Leave, 3 days")
        // The four ways, and no fifth.
        for (way in listOf("Reject", "Delegate", "Remind me in 2 hours")) reach(compose.onNode(hasText(way) and hasClickAction())).assertIsDisplayed()
        absent("Decide later")
        tap("Remind me in 2 hours")
        assertEquals(listOf("remind"), alertCalls)
        assertEquals("a reminder decides nothing and needs no fingerprint", emptyList<String>(), signed)
        shown("You will be reminded in 2 hours, and again every 2 hours while it waits.")
        // It is still there to decide.
        tap("Leave, 3 days")
        shown("I have looked at everything above")
    }

    private fun switch(label: String) = reach(compose.onNode(hasText(label, substring = true) and hasClickAction())).performClick()

    private fun button(label: String) = compose.onAllNodes(hasText(label) and hasClickAction()).fetchSemanticsNodes().size

    @Test
    fun anAttendanceSheetIsReviewedWorkerByWorkerAndOneFingerprintSignsBothSides() {
        show(Palettes.LIGHT)
        place(Place.INBOX).performClick()
        tap("Attendance, Site A, 6 workers")
        shown("Outside the site by 140 m")
        // What I marked myself is shown, and is not mine to review.
        shown("You marked this worker yourself, so someone else reviews this one.")
        assertEquals(0, compose.onAllNodes(hasText("Reject Worker 6", substring = true)).fetchSemanticsNodes().size)
        // Nothing can be sent before the person has looked.
        assertEquals(0, button("Approve 5 with your fingerprint"))
        switch("I have looked at everything above")
        assertEquals(1, button("Approve 5 with your fingerprint"))
        // One worker is rejected: no reason is asked for, and the rejection is final (P155).
        switch("Reject Worker 3")
        shown("Rejected. The project manager reviews it.")
        absent("Choose why")
        absent("Not at this site")
        assertEquals(1, button("Approve 4, reject 1 with your fingerprint"))
        fingerprintMatches = false
        tap("Approve 4, reject 1 with your fingerprint")
        shown("Not signed. 4 tries left.")
        fingerprintMatches = true
        tap("Approve 4, reject 1 with your fingerprint")
        assertEquals(List(2) { "Approve 4, reject 1: Attendance, Site A, 6 workers" }, signed)
        shown("4 approved. 1 rejected. The project manager reviews it.")
        tap("Back to the list")
        absent("Attendance, Site A, 6 workers")
    }

    @Test
    fun theSheetCanBeNarrowedToWhatNeedsALookAndEveryWorkerCanBeRejected() {
        show(Palettes.LIGHT)
        place(Place.INBOX).performClick()
        tap("Attendance, Site A, 6 workers")
        switch("I have looked at everything above")
        tap("To look at closely (2)")
        absent("Worker 1")
        shown("Time changed by hand")
        // Nothing is signed from a narrowed list, and "I have looked" is taken back.
        shown("Showing 2 of 6. Go back to All to approve or reject.")
        assertEquals(0, button("Approve 5 with your fingerprint"))
        reach(compose.onNodeWithContentDescription("Show the photo of Worker 5")).performClick()
        shown("No photo in the made-up data.")
        checkLayout("attendance, to look at closely")
        tap("All (6)")
        assertEquals("looked is asked again after narrowing", 0, button("Approve 5 with your fingerprint"))
        // No reason is asked for any of them (P155).
        for (n in 1..5) switch("Reject Worker $n")
        absent("Was not present")
        // Nothing is approved, so "I have looked" is not asked for.
        tap("Reject 5 with your fingerprint")
        assertEquals(listOf("Reject 5: Attendance, Site A, 6 workers"), signed)
        shown("5 rejected. The project manager reviews them.")
    }

    @Test
    fun rejectingAllWorkersNeedsNoReasonAndCoversOnlyWhatIsMine() {
        show(Palettes.LIGHT)
        place(Place.INBOX).performClick()
        tap("Attendance, Site A, 6 workers")
        // Six on the sheet, five of them mine: the sixth I marked myself.
        tap("Reject all 5")
        // No reason is asked for (P155): the rejection is final and HR and the admin review it.
        shown("A rejection is final. The project manager reviews them.")
        absent("Choose why")
        absent("Was not present")
        // The single switches are away while all are rejected.
        assertEquals(0, compose.onAllNodes(hasText("Reject Worker 1", substring = true)).fetchSemanticsNodes().size)
        tap("Reject 5 with your fingerprint")
        assertEquals(listOf("Reject 5: Attendance, Site A, 6 workers"), signed)
        shown("5 rejected. The project manager reviews them.")
    }

    @Test
    fun rejectOnAnAlertForAnAttendanceSheetOpensTheSheetNotAWholeReject() {
        show(Palettes.LIGHT, goTo = Place.INBOX, goItem = InboxJump("attendance-a", InboxJump.Start.REJECT))
        shown("THE WORKERS")
        absent("Reject with your fingerprint")
        absent("A reason is not required")
    }

    @Test
    fun nothingIsDecidedWhenItChangedWasTakenIsMineOrThereIsNoConnection() {
        show(Palettes.LIGHT)
        place(Place.INBOX).performClick()
        tap("Purchase request: steel")
        // This one changes under the person, who must look again.
        reach(compose.onNode(hasText("I have looked at everything above", substring = true) and hasClickAction())).performClick()
        tap("Approve with your fingerprint")
        shown("This was changed after you opened it. Nothing was decided.")
        tap("Look at it again")
        // Walk F7: the body shows the new values, and what changed.
        shown("Steel bars, 25.5 t, for Site B.")
        shown("Changed after you opened it: it was 25 t.")
        assertEquals(0, compose.onAllNodes(hasText("Approve with your fingerprint") and hasClickAction()).fetchSemanticsNodes().size)
        reach(compose.onNodeWithContentDescription("Back")).performClick()
        // Someone else was faster.
        tap("Attendance, Site B, 3 workers")
        reach(compose.onNode(hasText("I have looked at everything above", substring = true) and hasClickAction())).performClick()
        tap("Approve 3 with your fingerprint")
        shown("Already approved by Admin, P. Example")
        tap("Back to the list")
        // I do not decide what I sent myself: it is not in "Waiting for me" at all (walk F6).
        absent("Advance for site expenses")
        // Without a connection the item can be read and nothing can be decided.
        tap("Signal: on (stand-in)")
        shown("Deciding needs a connection.")
        tap("Leave, 3 days")
        shown("Needs a connection. Nothing can be decided now.")
        assertEquals(0, compose.onAllNodes(hasText("Reject") and hasClickAction()).fetchSemanticsNodes().size)
        reach(compose.onNodeWithContentDescription("Back")).performClick()
        // What I sent: who has it, since when, the rejected one first. The Inbox tab itself (a row can carry the word
        // too), and the row waited for and scrolled to before it is checked (a failed scroll is never swallowed here).
        inboxView("Sent")
        val row = "With Management, R. Example for 2 h."
        compose.waitUntil(10_000) { compose.onAllNodesWithText(row, substring = true).fetchSemanticsNodes().size == 1 }
        compose.onNodeWithText(row, substring = true).performScrollTo().assertIsDisplayed()
    }

    @Test
    fun theAlertsScreenSaysWhetherAlertsWorkAndLetsEveryoneTestTheirPhone() {
        show(Palettes.LIGHT)
        tool(Tool.ALERTS)
        shown("Alerts can show on this phone.")
        shown("An alert never shows a name or an amount")
        tap("Test my alerts")
        // Each kind leads to the phone's own switch for it.
        reach(compose.onNode(hasText("Approvals: ringing") and hasClickAction())).performClick()
        // Test builds: one button per kind of signal, and the delivery address for the owner's test.
        tap("Signal: reminder, 3 waiting, 8 hours")
        tap("Signal: with a name and an amount in it")
        shown("delivery-address-for-tests")
        tap("Remove every alert now")
        assertEquals(listOf("signal test", "kind approvals", "signal reminder", "signal approval", "remove all"), alertCalls)
    }

    @Test
    fun aPaymentWhoseAmountIsMissingOrUnreadableCannotBeDecided() {
        val now = java.time.LocalDateTime.of(2026, 11, 28, 9, 15)
        fun payment(id: String, amount: String?) = com.example.erp.core.Item(id, com.example.erp.core.ItemKind.PAYMENT, "50,000.00 cement $id", "Accounts, S. Example", now.minusHours(1), amount = amount)
        val calls = mutableListOf<String>()
        val actions = InboxActions(sign = { what, done -> calls += what; done(true, null) }, decide = { id, _, _, _ -> calls += id; com.example.erp.core.DecisionResult.NotAllowed }, review = { id, _, _, _ -> calls += id; com.example.erp.core.DecisionResult.NotAllowed }, remind = { calls += "remind"; true },
            delegate = { id, _, _, _ -> calls += id; com.example.erp.core.DecisionResult.NotAllowed }, delegateAll = { _, _ -> calls += "all"; com.example.erp.core.DecisionResult.NotAllowed })
        compose.setContent {
            ErpTheme(Palettes.LIGHT) { InboxScreen(listOf(payment("one", null), payment("two", "12x")), emptyList(), emptyList(), now, online = true, actions = actions) }
        }
        for (id in listOf("one", "two")) {
            reach(compose.onNode(hasText("50,000.00 cement $id") and hasClickAction())).performClick()
            shown("The company system sent no amount that can be read, so this cannot be decided.")
            absent("on the web")
            absent("I have looked at everything above")
            absent("Reject")
            absent("Decide later")
            absent("Delegate")
            reach(compose.onNodeWithContentDescription("Back")).performClick()
            compose.waitForIdle()
        }
        assertEquals(emptyList<String>(), calls)
    }

    /** Review, 30 Nov: two taps on Approve before the screen redraws ask the fingerprint once and decide once. */
    @Test
    fun aDoubleTapOnApproveAsksTheFingerprintOnce() {
        val now = java.time.LocalDateTime.of(2026, 11, 28, 9, 15)
        val item = com.example.erp.core.Item("one", com.example.erp.core.ItemKind.PAYMENT, "50,000.00 cement one", "Accounts, S. Example", now.minusHours(1), amount = "50000.00")
        val calls = mutableListOf<String>()
        var answer: ((Boolean, String?) -> Unit)? = null
        val actions = InboxActions(sign = { what, done -> calls += what; answer = done }, decide = { id, _, _, _ -> calls += id; com.example.erp.core.DecisionResult.Done("Approved.") }, review = { id, _, _, _ -> calls += id; com.example.erp.core.DecisionResult.NotAllowed }, remind = { calls += "remind"; true },
            delegate = { id, _, _, _ -> calls += id; com.example.erp.core.DecisionResult.NotAllowed }, delegateAll = { _, _ -> calls += "all"; com.example.erp.core.DecisionResult.NotAllowed })
        compose.setContent { ErpTheme(Palettes.LIGHT) { InboxScreen(listOf(item), emptyList(), emptyList(), now, online = true, actions = actions) } }
        reach(compose.onNode(hasText("50,000.00 cement one") and hasClickAction())).performClick()
        tap("I have looked at everything above")
        val approve = reach(compose.onNode(hasText("Approve with your fingerprint") and hasClickAction())).fetchSemanticsNode().config[androidx.compose.ui.semantics.SemanticsActions.OnClick].action!!
        compose.runOnUiThread { repeat(2) { approve() } }
        compose.waitForIdle()
        assertEquals("one fingerprint question", 1, calls.size)
        compose.runOnUiThread { answer!!(true, null) }
        compose.waitForIdle()
        assertEquals("decided once", listOf(calls[0], "one"), calls)
    }

    @Test
    fun theFullPageForSeveralWaitingThingsOnlyLeadsToTheListOrRemindsLater() {
        val taps = mutableListOf<String>()
        compose.setContent {
            ErpTheme(Palettes.LIGHT) { RingPage("3 approvals waiting", onOpen = { taps += "open" }, onReject = { taps += "reject" }, onRemind = { taps += "remind" }) }
        }
        shown("3 approvals waiting")
        shown("Open the app to see it, behind its lock.")
        checkLayout("ring page")
        tap("Remind in 2 minutes (test)")  // b129: a test build waits minutes, and its page says so
        tap("Open it")
        assertEquals(listOf("remind", "open"), taps)
        // The page cannot know which of the three is meant.
        absent("Approve")
        absent("Reject")
        absent("Later")
    }

    @Test
    fun theFullPageForOneWaitingThingOffersTheWaysInAndSaysThatNothingIsDecidedHere() {
        val taps = mutableListOf<String>()
        compose.setContent {
            ErpTheme(Palettes.LIGHT) { RingPage("Payment waiting", oneThing = true, onOpen = { taps += "approve" }, onReject = { taps += "reject" }, onDelegate = { taps += "delegate" }, onRemind = { taps += "remind" }) }
        }
        shown("Payment waiting")
        shown("Approve, Reject and Delegate open it in the app, behind its lock. You see it before you decide.")
        checkLayout("ring page, one thing")
        tap("Approve")
        tap("Reject")
        tap("Delegate")
        tap("Remind in 2 minutes (test)")
        assertEquals(listOf("approve", "reject", "delegate", "remind"), taps)
        absent("Open it")
    }

    @Test
    fun theFullPageOfATestCanOnlyBeOpenedOrStopped() {
        compose.setContent { ErpTheme(Palettes.DARK) { RingPage("Test alert. This is how an approval rings.", test = true, onOpen = {}, onRemind = {}) } }
        shown("Stop")
        absent("Remind")
        absent("Approve")
        checkLayout("ring page, test")
    }

    @Test
    fun approveOnAnAlertOpensThatThingAndStillNeedsTheLookAndTheFingerprint() {
        show(Palettes.LIGHT, goTo = Place.INBOX, goItem = InboxJump("payment"))
        shown("Payment to a supplier")
        shown("I have looked at everything above")
        absent("Approve with your fingerprint")
        assertEquals(emptyList<String>(), signed)
    }

    @Test
    fun anAlertFindsItsThingByTheServersMark() {
        show(Palettes.LIGHT, goTo = Place.INBOX, goItem = InboxJump(STAND_IN_PAYMENT, InboxJump.Start.REJECT))
        shown("Payment to a supplier")
        shown("Reject with your fingerprint")
        assertEquals(emptyList<String>(), signed)
    }

    @Test
    fun rejectOnAnAlertOpensTheRejectScreenOfThatThingAndSignsNothingByItself() {
        show(Palettes.LIGHT, goTo = Place.INBOX, goItem = InboxJump("leave", InboxJump.Start.REJECT))
        shown("Leave, 3 days")
        shown("Reject with your fingerprint")
        assertEquals(emptyList<String>(), signed)
    }

    @Test
    fun aShortcutToSomethingThatIsNotMineToDecideOrNotThereDecidesNothing() {
        // What I sent myself: the item is shown, without Reject.
        show(Palettes.LIGHT, goTo = Place.INBOX, goItem = InboxJump("advance", InboxJump.Start.REJECT))
        shown("You sent this. Someone else must decide it.")
        absent("Reject with your fingerprint")
    }

    private fun delegateButtons() = compose.onAllNodes(hasText("Delegate") and hasClickAction()).fetchSemanticsNodes().size

    @Test
    fun delegatingOneThingIsSignedGoesToAChosenPersonAndICanStillDecideIt() {
        show(Palettes.LIGHT)
        place(Place.INBOX).performClick()
        tap("Leave, 3 days")
        tap("Delegate")
        shown("Only this one")
        shown("All my approvals until a date")
        // Nothing can be sent before a person is chosen.
        shown("Choose a person first.")
        assertEquals(0, compose.onAllNodes(hasText("Delegate with your fingerprint") and hasClickAction()).fetchSemanticsNodes().size)
        // One thing can also go to the higher official.
        shown("Management, R. Example")
        tap("Deputy manager, D. Example")
        // A finger that does not match delegates nothing.
        fingerprintMatches = false
        tap("Delegate with your fingerprint")
        shown("Not signed. 4 tries left.")
        fingerprintMatches = true
        tap("Delegate with your fingerprint")
        assertEquals(List(2) { "Delegate to Deputy manager, D. Example: Leave, 3 days" }, signed)
        shown("Delegated to Deputy manager, D. Example. You can still decide it yourself.")
        tap("Back to the list")
        shown("DELEGATED BY YOU (1)")
        tap("Leave, 3 days")
        shown("You delegated this to Deputy manager, D. Example.")
        // I can still decide it; I cannot delegate it a second time.
        shown("I have looked at everything above")
        assertEquals(0, delegateButtons())
    }

    @Test
    fun whatWasDelegatedToMeIsMineToDecideButNotToPassOn() {
        show(Palettes.LIGHT)
        place(Place.INBOX).performClick()
        tap("Machinery working, Site B, 2 days")
        shown("Delegated to you by Project manager, P. Example. Travelling. You decide it with your own fingerprint.")
        reach(compose.onNode(hasText("Reject") and hasClickAction())).assertIsDisplayed()
        assertEquals(0, delegateButtons())
    }

    @Test
    fun everythingIsDelegatedFromTheApprovalOnlyToTheDeputyOrAPeerAndInsideTheLeave() {
        show(Palettes.LIGHT)
        place(Place.INBOX).performClick()
        tap("Leave, 3 days")
        tap("Delegate")
        tap("All my approvals until a date")
        shown("Your approved leave:")
        // Never the higher official, and nobody who is on leave too.
        absent("Management, R. Example")
        absent("Project manager, V. Example")
        // P314: the stand-in's leave runs from today to today + 4 at 18:00; a day after it cannot be picked, an earlier one can.
        val now = java.time.LocalDateTime.now()
        val today = now.toLocalDate()
        val last = today.plusDays(4)
        tap(com.example.erp.core.DayWords.UNTIL_LEAVE_ENDS)
        compose.openCalendar()
        compose.assertBlocked(last.plusDays(1), last, today)
        compose.closeCalendar()
        compose.pickDays(today, today.plusDays(2))
        tap("Project manager, P. Example")
        tap("Delegate with your fingerprint")
        // The picked day keeps the leave's end time, and the touch signs exactly it.
        assertEquals(listOf("Delegate all approvals until ${com.example.erp.core.Format.dateTime(today.plusDays(2).atTime(18, 0), now)} to Project manager, P. Example"), signed)
        shown("Delegated. Your approvals go to Project manager, P. Example until")
        tap("Back to the list")
        shown("End it under More, Delegation.")
        // A second one cannot be set while one runs.
        tap("Attendance, Site A, 6 workers")
        tap("Delegate")
        shown("A delegation is already set. End it first, under More, Delegation.")
    }

    @Test
    fun delegationUnderMoreSetsItBeforeLeaveEndsItAndNeedsApprovedLeave() {
        show(Palettes.LIGHT)
        tool(Tool.DELEGATION)
        shown("Nothing is delegated. Your approvals come to you.")
        shown("Project manager, P. Example delegated one approval to you.")
        tap("Delegate my approvals")
        absent("Management, R. Example")
        absent("Only this one")
        tap("Deputy manager, D. Example")
        tap("Delegate with your fingerprint")
        assertEquals(true, signed.single().endsWith("to Deputy manager, D. Example"))
        shown("Your approvals go to Deputy manager, D. Example until")
        checkLayout("delegation, set")
        tap("End it now")
        shown("Nothing is delegated. Your approvals come to you.")
        // Without approved leave everything cannot be delegated, and the screen says why.
        tap("Leave: approved (stand-in)")
        tap("Delegate my approvals")
        shown("You can delegate everything only while you are on approved leave. No approved leave is recorded for you.")
        assertEquals(1, signed.size)
    }

    @Test
    fun delegateOnAnAlertOpensTheDelegateScreenOfThatThingAndSignsNothingByItself() {
        show(Palettes.LIGHT, goTo = Place.INBOX, goItem = InboxJump("payment", InboxJump.Start.DELEGATE))
        shown("Payment to a supplier · ₹1,50,000.00")
        shown("Only this one")
        checkLayout("delegate, from an alert")
        assertEquals(emptyList<String>(), signed)
    }

    @Test
    fun anAlertForOneChatOrOneMailOpensExactlyThatAndItsAlertGoesWhenThePlaceIsLookedAt() {
        show(Palettes.LIGHT, goTo = Place.CHAT, goItem = InboxJump("p1-site-a"))
        // The room itself, not the list of spaces.
        reach(compose.onNodeWithContentDescription("Back")).assertIsDisplayed()
        absent("Head office")
        assertEquals(listOf("chat", "notice"), seenCalls)
        tool(Tool.MAIL)
        compose.waitForIdle()
        assertEquals(listOf("chat", "notice", "mail"), seenCalls)
        // Looking at Inbox removes no approval alert: only a decision does.
        place(Place.INBOX).performClick()
        compose.waitForIdle()
        assertEquals(3, seenCalls.size)
    }

    @Test
    fun anAlertForOneMailOpensThatConversation() {
        show(Palettes.LIGHT, goTo = Place.MORE, goTool = Tool.MAIL, goItem = InboxJump("t4"))
        shown("Re: Leave plan for December")
        reach(compose.onNodeWithContentDescription("Back")).assertIsDisplayed()
    }

    @Test
    fun thePlacesShowHowMuchWaitsAndTheNumberFollowsWhatIsDone() {
        show(Palettes.LIGHT)
        // Made-up numbers of the stand-ins: the 6 that "Waiting for me" lists (walk F6), 2 unread messages, 2 unread mails.
        for (badge in listOf("Inbox: 6", "Chat: 2", "More: 2")) compose.onNodeWithContentDescription(badge, useUnmergedTree = true).assertExists()
        place(Place.INBOX).performClick()
        tap("Leave, 3 days")
        tap("Reject")
        tap("Reject with your fingerprint")
        compose.waitForIdle()
        compose.onNodeWithContentDescription("Inbox: 5", useUnmergedTree = true).assertExists()
    }

    @Test
    fun anApprovalArrivingWhileTheAppIsOpenShowsOneLineThatLeadsToIt() {
        show(Palettes.LIGHT, line = "Payment waiting")
        shown("Payment waiting")
        checkLayout("line of an alert in the open app")
        tap("Open")
        assertEquals(listOf(true), lineAnswers)
    }

    @Test
    fun aShortcutToSomethingUnknownLeavesTheList() {
        show(Palettes.LIGHT, goTo = Place.INBOX, goItem = InboxJump("Pay A. Example 1,50,000.00", InboxJump.Start.DELEGATE))
        shown("Waiting for me")
        shown("That one is already decided, or no longer waits for you.")
        absent("Reject with your fingerprint")
        absent("Pay A. Example 1,50,000.00")
    }

    @Test @Config(fontScale = 2.0f)
    fun theFullPageHoldsAtDoubleFontSize() {
        compose.setContent {
            ErpTheme(Palettes.OUTDOOR) { RingPage("Machinery working waiting", oneThing = true, onOpen = {}, onRemind = {}) }
        }
        shown("Machinery working waiting")
        checkLayout("ring page, outdoor, double font")
        reach(compose.onNode(hasText("Remind in 2 minutes (test)") and hasClickAction())).assertIsDisplayed()
    }

    /** Where reminders are switched off (b132: real builds have them; a test plays a build without), the full page stops the ringing instead. */
    @Test
    fun theFullPageWithoutRemindersOffersOpenAndStop() {
        val taps = mutableListOf<String>()
        compose.setContent { ErpTheme(Palettes.LIGHT) { RingPage("Attendance waiting", remind = false, onOpen = { taps += "open" }, onRemind = { taps += "stop" }) } }
        shown("Attendance waiting")
        absent("Remind me")
        absent("Approve")
        tap("Stop")
        tap("Open it")
        assertEquals(listOf("stop", "open"), taps)
        checkLayout("ring page, without reminders")
    }

    /** b132 (the designer's H7): after "Remind me" the buttons give way to "Will ring again at 15:40"; the page holds in every look. */
    @Test
    fun theFullPageAfterRemindShowsWhenItRingsAgainAndNoButtons() {
        val look = androidx.compose.runtime.mutableStateOf(Palettes.all.first())
        compose.setContent { ErpTheme(look.value) { RingPage("Attendance waiting", onOpen = {}, onRemind = {}, ringsAgain = "Will ring again at 15:40") } }
        for (next in Palettes.all) {
            look.value = next
            compose.waitForIdle()
            shown("Will ring again at 15:40")
            absent("Open it")
            absent("Remind")
            checkLayout("ring page after remind, ${next.name}")
        }
    }

    /**
     * Look pass S2 (the design's tokens of 6 Dec, MD "follow designer"): on a page outside Cockpit the page title is 24,
     * a card's title 17, normal text 16, button words 15; Outdoor two more.
     */
    private fun theDesignsTypeSizes(palette: Palette) {
        show(palette)
        tool(Tool.ALERTS)
        fun size(node: SemanticsMatcher): Float {
            val layouts = mutableListOf<androidx.compose.ui.text.TextLayoutResult>()
            reach(compose.onNode(node, useUnmergedTree = true)).fetchSemanticsNode().config[androidx.compose.ui.semantics.SemanticsActions.GetTextLayoutResult].action!!(layouts)
            return layouts.single().layoutInput.style.fontSize.value
        }
        val more = if (palette == Palettes.OUTDOOR) 2f else 0f
        assertEquals("page title", 24f + more, size(hasText("Alerts") and !hasClickAction()), 0.01f)
        assertEquals("card title", 17f + more, size(hasText(AlertKind.APPROVALS.title)), 0.01f)
        assertEquals("normal text", 16f + more, size(hasText("Approvals ring at any time", substring = true)), 0.01f)
        assertEquals("button words", 15f + more, size(hasText("Test my alerts")), 0.01f)
    }

    @Test fun theDesignsTypeSizesInTheDay() = theDesignsTypeSizes(Palettes.LIGHT)

    @Test fun theDesignsTypeSizesAtNight() = theDesignsTypeSizes(Palettes.DARK)

    @Test fun theDesignsTypeSizesOutdoors() = theDesignsTypeSizes(Palettes.OUTDOOR)

    /** Every one of Material's 15 type styles, as the theme gives it in every look, is 15 sp or more (none of its own defaults). */
    @Test
    fun everyTypeStyleIsAtLeast15InEveryLook() {
        val seen = mutableMapOf<String, androidx.compose.material3.Typography>()
        compose.setContent { for (palette in Palettes.all) ErpTheme(palette) { seen[palette.name] = androidx.compose.material3.MaterialTheme.typography } }
        compose.waitForIdle()
        assertEquals(Palettes.all.map { it.name }.toSet(), seen.keys)
        for ((look, type) in seen) {
            val styles = with(type) {
                mapOf(
                    "displayLarge" to displayLarge, "displayMedium" to displayMedium, "displaySmall" to displaySmall,
                    "headlineLarge" to headlineLarge, "headlineMedium" to headlineMedium, "headlineSmall" to headlineSmall,
                    "titleLarge" to titleLarge, "titleMedium" to titleMedium, "titleSmall" to titleSmall,
                    "bodyLarge" to bodyLarge, "bodyMedium" to bodyMedium, "bodySmall" to bodySmall,
                    "labelLarge" to labelLarge, "labelMedium" to labelMedium, "labelSmall" to labelSmall,
                )
            }
            for ((name, style) in styles) assertTrue("$look: $name is ${style.fontSize}", style.fontSize.value >= 15f)
        }
    }

    /** b11: whether the server took this phone for the person's alerts; never the address. */
    @Test
    fun aRealBuildsAlertsScreenSaysThisPhoneIsNotRegisteredYetAndNeverShowsTheAddress() {
        show(Palettes.LIGHT, testBuild = false, alerts = AlertsView(connected = true, address = "delivery-address-for-tests", registered = false))
        tool(Tool.ALERTS)
        shown(NOT_REGISTERED)
        absent(REGISTERED)
        absent("delivery-address-for-tests")
        // No "Remind me" in a real build yet, so the screen promises none.
        absent("Remind me")
        shown("While something waits, you are reminded of it.")
        checkLayout("alerts, real build, not registered")
    }

    @Test
    fun notRegisteredYetOffersTryAgain() {
        show(Palettes.LIGHT, testBuild = false, alerts = AlertsView(connected = true, address = "delivery-address-for-tests", registered = false))
        tool(Tool.ALERTS)
        tap("Try again")
        assertEquals(listOf("register again"), alertCalls)
    }

    /** Second review of b87ff11: Google gave no address at all: its own words, and "Try again" asks once more. */
    @Test
    fun aPhoneThatGetsNoAlertAddressFromGoogleSaysSoAndOffersTryAgain() {
        show(Palettes.LIGHT, testBuild = false, alerts = AlertsView(connected = true, registered = false, noAddress = true))
        tool(Tool.ALERTS)
        shown(NO_ADDRESS)
        absent(NOT_REGISTERED)
        absent(REGISTERED)
        tap("Try again")
        assertEquals(listOf("register again"), alertCalls)
        checkLayout("alerts, no address from Google")
    }

    /** A settings page that did not open is said under the part whose button it was, nowhere else. */
    @Test
    fun aSettingsPageThatDidNotOpenIsSaidUnderItsOwnPart() {
        show(Palettes.LIGHT, alerts = AlertsView(connected = true, onTop = false, noPage = Fix.ON_TOP))
        tool(Tool.ALERTS)
        compose.onAllNodesWithText("did not open a settings page", substring = true).assertCountEquals(1)
    }

    /** The note belongs to its part: where that part is not shown, neither is the note. */
    @Test
    fun aSettingsPageNoteGoesWithItsPart() {
        show(Palettes.LIGHT, alerts = AlertsView(connected = true, onTop = true, noPage = Fix.ON_TOP))
        tool(Tool.ALERTS)
        absent("did not open a settings page")
    }

    @Test
    fun theAlertsScreenSaysThisPhoneGetsTheAlertsOnceRegistered() {
        show(Palettes.LIGHT, testBuild = false, alerts = AlertsView(connected = true, registered = true))
        tool(Tool.ALERTS)
        shown(REGISTERED)
        absent(NOT_REGISTERED)
    }

    /** Nobody signed in: neither line (a build without the alert service already says it is not connected). */
    @Test
    fun theAlertsScreenSaysNothingOfRegistrationWhileNobodyIsSignedIn() {
        show(Palettes.LIGHT, testBuild = false, alerts = AlertsView(connected = true, registered = null))
        tool(Tool.ALERTS)
        absent(REGISTERED)
        absent(NOT_REGISTERED)
    }

    /** b11: the maker's own battery rules: its steps, whether optimisation is on, and the closest settings page. */
    @Test
    fun theAlertsScreenGivesASamsungItsStepsForAClosedAppAndTheBatteryState() {
        show(Palettes.LIGHT, alerts = AlertsView(connected = true, maker = com.example.erp.core.Maker.SAMSUNG, batteryFree = false))
        tool(Tool.ALERTS)
        shown("WHEN THE APP IS CLOSED")
        shown("\"Deep sleeping apps\"")
        shown("Battery: Android's battery optimisation is on for this app.")
        absent("Autostart")
        tap("Open this app's settings")
        assertEquals(listOf("fix BATTERY"), alertCalls)
        absent("did not open a settings page")
        // Never a promise that alerts will arrive.
        absent("will work")
        checkLayout("alerts, Samsung, battery optimised")
    }

    /**
     * b120 (Samsung, 15 Dec): the battery setting changed while the app stayed open (adb, or another screen): the Alerts
     * screen reads the phone again when it opens and at every resume, so the note follows the phone, never the start.
     */
    @Test
    fun b120_theAlertsScreenReadsTheBatteryAgainOnOpeningAndAtEveryResume() {
        val owner = object : androidx.lifecycle.LifecycleOwner {
            val registry = androidx.lifecycle.LifecycleRegistry.createUnsafe(this).apply { currentState = androidx.lifecycle.Lifecycle.State.RESUMED }
            override val lifecycle: androidx.lifecycle.Lifecycle get() = registry
        }
        // What the phone says now; MainActivity's readAlerts copies it into the view, as `reread` does here.
        var phoneFree = false
        var reads = 0
        var view by mutableStateOf(AlertsView(connected = true, maker = com.example.erp.core.Maker.SAMSUNG, batteryFree = false))
        val actions = AlertActions({}, {}, {}, {}, { false }, {}, reread = { reads++; view = view.copy(batteryFree = phoneFree) })
        compose.setContent {
            androidx.compose.runtime.CompositionLocalProvider(androidx.lifecycle.compose.LocalLifecycleOwner provides owner) {
                ErpTheme(Palettes.LIGHT) { AlertsScreen(view, testBuild = false, actions = actions) }
            }
        }
        compose.waitForIdle()
        assertEquals("read on opening", 1, reads)
        shown("Battery: Android's battery optimisation is on for this app.")
        // Set to run without battery limits while the app is in the background; it comes back to the front.
        compose.runOnIdle {
            phoneFree = true
            owner.registry.currentState = androidx.lifecycle.Lifecycle.State.STARTED
            owner.registry.currentState = androidx.lifecycle.Lifecycle.State.RESUMED
        }
        compose.waitForIdle()
        assertEquals("read again at the resume", 2, reads)
        shown("Battery: Android's battery optimisation is off for this app.")
        absent("Battery: Android's battery optimisation is on for this app.")
    }

    @Test
    fun theAlertsScreenGivesAXiaomiItsStepsAndSaysWhenNoSettingsPageOpened() {
        show(Palettes.LIGHT, alerts = AlertsView(connected = true, maker = com.example.erp.core.Maker.XIAOMI, batteryFree = true, noPage = Fix.BATTERY))
        tool(Tool.ALERTS)
        shown("switch Autostart on")
        shown("Battery: Android's battery optimisation is off for this app.")
        shown("This phone did not open a settings page. Open Settings, then Apps, then this app, by hand.")
        absent("Deep sleeping apps")
    }

    @Test
    fun aPhoneThatHasNotAllowedTheFullPageSaysSoAndLeadsToTheSetting() {
        show(Palettes.LIGHT, alerts = AlertsView(fullPage = false, connected = true))
        tool(Tool.ALERTS)
        shown("The full page over a locked screen is not allowed on this phone yet.")
        tap("Allow the full page")
        assertEquals(listOf("fix FULL_PAGE"), alertCalls)
    }

    @Test
    fun theFullPageWhileThePhoneIsInUseIsThePersonsChoiceAndSomePhonesCannot() {
        show(Palettes.LIGHT, alerts = AlertsView(onTop = false, connected = true))
        tool(Tool.ALERTS)
        shown("While you use the phone, an approval comes as a banner at the top.")
        tap("Allow it over other apps")
        assertEquals(listOf("fix ON_TOP"), alertCalls)
        checkLayout("alerts, full page over other apps not allowed yet")
    }

    @Test
    fun aPhoneWithoutTheSettingSaysThatApprovalsComeAsABannerWhileItIsInUse() {
        show(Palettes.LIGHT, alerts = AlertsView(onTop = null, connected = true))
        tool(Tool.ALERTS)
        shown("This phone cannot show the full page then.")
        absent("Allow it over other apps")
    }

    @Test
    fun blockedAlertsSayWhyAndOfferTheOneFix() {
        show(Palettes.LIGHT, alerts = AlertsView(blocked = "the phone has not been allowed to show this app's alerts.", fix = Fix.ALLOW, connected = false))
        tool(Tool.ALERTS)
        shown("Alerts are blocked: the phone has not been allowed to show this app's alerts.")
        absent("Alerts can show on this phone.")
        shown("This build is not connected to the alert service")
        shown("None: this build is not connected to the alert service.")
        tap("Allow alerts")
        assertEquals(listOf("fix ALLOW"), alertCalls)
        checkLayout("alerts, blocked")
    }

    @Test
    fun aTappedAlertOpensItsPlaceAndNeverAPlaceTheBuildDoesNotShow() {
        show(Palettes.LIGHT, goTo = Place.INBOX)
        compose.onNode(hasText("Inbox") and !hasClickAction()).assertIsDisplayed()
        shown("Waiting for me")
    }

    @Test
    fun inARealBuildATappedAlertCannotOpenAnUnfinishedPlaceAndSaysWhereToGoInstead() {
        // What every tap of an alert becomes in the frame: the list entry, the in-app line's "Open" and the full page's
        // buttons all ask for Inbox with the thing; a chat alert for Chat; a mail alert for More, Mail.
        val asked = listOf(Triple(Place.INBOX, null, InboxJump("0123456789abcdef0123456789abcdef")), Triple(Place.INBOX, null, null), Triple(Place.CHAT, null, InboxJump("room-1")), Triple(Place.MORE, Tool.MAIL, null))
        var goTo by mutableStateOf<Place?>(null)
        var goTool by mutableStateOf<Tool?>(null)
        var goItem by mutableStateOf<InboxJump?>(null)
        compose.setContent {
            ErpTheme(Palettes.LIGHT) {
                AppFrame(
                    FrameState(Palettes.LIGHT, testBuild = false, emptyList(), phone, "Test Phone", "0.1.0", true, true, false, lux = 24f), { _, done -> done(true, null) }, AlertActions({}, {}, {}, {}, { false }, {}), {}, {}, {},
                    goTo = goTo, goTool = goTool, goItem = goItem, onWent = { goTo = null; goTool = null; goItem = null },
                )
            }
        }
        for ((place, tool, item) in asked) {
            goTo = place; goTool = tool; goItem = item
            compose.waitForIdle()
            compose.onNode(hasText("More") and !hasClickAction()).assertIsDisplayed()
            absent("Waiting for me")
            // Never dropped without a word: one line says it is not in this version, never the web.
            shown(NOT_IN_THIS_VERSION)
            absent(NOT_FOR_YOU)
            checkLayout("real build, the line after a tapped alert for $place")
            tap("OK")
            absent(NOT_IN_THIS_VERSION)
        }
        // MD, 13 Dec: never a pointer to the web, not even as the line's second button.
        goTo = Place.INBOX
        compose.waitForIdle()
        absent("Open the web")
        absent("on the web")
        tap("OK")
        // The line goes by itself too, like the line of an alert; a second tap shows it for the full time again.
        goTo = Place.INBOX
        compose.waitForIdle()
        compose.mainClock.advanceTimeBy(10_000)
        goTo = Place.INBOX
        compose.waitForIdle()
        compose.mainClock.advanceTimeBy(10_000)
        compose.waitForIdle()
        shown(NOT_IN_THIS_VERSION)
        compose.mainClock.advanceTimeBy(6_000)
        compose.waitForIdle()
        absent(NOT_IN_THIS_VERSION)
    }

    @Test
    fun aTappedAlertForAPlaceThePersonMayNotUseSaysSoAndOffersNoWeb() {
        var goTo by mutableStateOf<Place?>(null)
        compose.setContent {
            ErpTheme(Palettes.LIGHT) {
                // A test build has Inbox, but this person's roles do not include it.
                AppFrame(
                    FrameState(Palettes.LIGHT, testBuild = true, emptyList(), phone, "Test Phone", "0.1.0", true, true, false, lux = 24f, screens = setOf(com.example.erp.core.Screen.MORE, com.example.erp.core.Screen.ALERTS)),
                    { _, done -> done(true, null) }, AlertActions({}, {}, {}, {}, { false }, {}), {}, {}, {},
                    goTo = goTo, onWent = { goTo = null },
                )
            }
        }
        goTo = Place.INBOX
        compose.waitForIdle()
        shown(NOT_FOR_YOU)
        absent(NOT_IN_THIS_VERSION)
        absent("Open the web")
        absent("Waiting for me")
        tap("OK")
        absent(NOT_FOR_YOU)
    }

    /** P319 (Opus): "Your decision reached the company system" is good news: information, never a refusal's buzz. */
    @Test
    fun aDecisionThatArrivedIsInformationAndOnlyARefusalBuzzes() {
        org.robolectric.RuntimeEnvironment.getApplication().getSystemService(android.media.AudioManager::class.java).ringerMode = android.media.AudioManager.RINGER_MODE_NORMAL
        var view: android.view.View? = null
        val words = androidx.compose.runtime.mutableStateOf(com.example.erp.core.Approvals.HAS_ARRIVED)
        compose.setContent {
            view = androidx.compose.ui.platform.LocalView.current
            ErpTheme(Palettes.LIGHT) { DecisionAnswer(words.value) }
        }
        shown(com.example.erp.core.Approvals.ARRIVED)
        compose.waitForIdle()
        val reject = android.view.HapticFeedbackConstants.REJECT
        assertTrue("no buzz", org.robolectric.Shadows.shadowOf(view!!).lastHapticFeedbackPerformed() != reject)
        words.value = com.example.erp.core.Said("You may not decide this one.", false)
        compose.waitForIdle()
        assertEquals("a refusal does", reject, org.robolectric.Shadows.shadowOf(view!!).lastHapticFeedbackPerformed())
    }

    @Test
    fun aRefusalBuzzesOnlyOnceAlsoWhenTheScreenIsMadeAgain() {
        org.robolectric.RuntimeEnvironment.getApplication().getSystemService(android.media.AudioManager::class.java).ringerMode = android.media.AudioManager.RINGER_MODE_NORMAL
        val restore = androidx.compose.ui.test.junit4.StateRestorationTester(compose)
        var view: android.view.View? = null
        restore.setContent {
            view = androidx.compose.ui.platform.LocalView.current
            ErpTheme(Palettes.LIGHT) { RefusalNotice("Not sent. Ask your admin.") }
        }
        compose.waitForIdle()
        assertEquals(android.view.HapticFeedbackConstants.REJECT, org.robolectric.Shadows.shadowOf(view!!).lastHapticFeedbackPerformed())
        view!!.performHapticFeedback(android.view.HapticFeedbackConstants.CLOCK_TICK) // any other feel, to see whether a second buzz comes
        restore.emulateSavedInstanceStateRestore() // the phone turned: the screen is made again
        compose.waitForIdle()
        shown("Not sent. Ask your admin.")
        assertEquals("not a second buzz for the same refusal", android.view.HapticFeedbackConstants.CLOCK_TICK, org.robolectric.Shadows.shadowOf(view!!).lastHapticFeedbackPerformed())
    }

    @Test
    fun aRefusalBuzzesOnceWhenItShowsAndNotOnASilentPhone() {
        val audio = org.robolectric.RuntimeEnvironment.getApplication().getSystemService(android.media.AudioManager::class.java)
        audio.ringerMode = android.media.AudioManager.RINGER_MODE_NORMAL
        var view: android.view.View? = null
        compose.setContent {
            view = androidx.compose.ui.platform.LocalView.current
            ErpTheme(Palettes.LIGHT) { RefusalNotice("Not sent. Ask your admin.") }
        }
        shown("Not sent. Ask your admin.")
        assertEquals(android.view.HapticFeedbackConstants.REJECT, org.robolectric.Shadows.shadowOf(view!!).lastHapticFeedbackPerformed())
        audio.ringerMode = android.media.AudioManager.RINGER_MODE_VIBRATE
        assertTrue("on vibrate it still buzzes", buzzNo(view!!))
        audio.ringerMode = android.media.AudioManager.RINGER_MODE_SILENT
        assertFalse("silent without vibration: no buzz", buzzNo(view!!))
        audio.ringerMode = android.media.AudioManager.RINGER_MODE_NORMAL
    }

    /** One capsule of the stand-in's strip of roles and situations. */
    private fun role(day: Day) = reach(compose.onNode(hasText(day.label) and androidx.compose.ui.test.isSelectable()))

    private fun day(day: Day) {
        place(Place.COCKPIT).performClick()
        role(day).performClick()
    }

    /** The engineer's deadline in words, at a fixed time: the frame's own test runs at whatever time it is. */
    @Test
    fun theEngineersDeadlineSaysItsTimeToday() {
        compose.setContent { ErpTheme(Palettes.LIGHT) { TodayPreviewScreen(onOpen = {}, now = java.time.LocalDateTime.of(2026, 11, 30, 9, 0)) } }
        role(Day.ENGINEER).performClick()
        // On the vault card: the count, the line of its kind with the deadline, and how many are urgent.
        heading("12 waiting")
        shown("12 to verify, due 23:30")
        shown("12 urgent")
    }

    @Test
    fun todayShowsEachRoleItsOwnDayInCountsOnly() {
        show(Palettes.LIGHT)
        // The supervisor: own attendance, the team, what came back, as the attendance stand-in has them (walk F16).
        shown("Site supervisor · Site A")
        shown("Up to date.")
        // b125 (P159): the team's rejected entries ask nothing of the supervisor: not on the green card, nor elsewhere on the page.
        absent("rejected to correct")
        absent("entries were rejected")
        shown("Waiting for fingerprint")
        absent("To approve")
        // Walk F5: every card opens its place. My team today says what My team says.
        // The card has the figure once ("1 / 3"), and a line that says what it counts.
        val crew = compose.onNode(hasText("Crew Attendance") and hasClickAction()).fetchSemanticsNode().config.toString()
        val marked = Regex("(\\d+) / (\\d+)").find(crew)!!.destructured.let { (done, of) -> "Marked $done of $of" }
        assertTrue(crew, "Marked so far. " in crew && !Regex("Marked \\d").containsMatchIn(crew))
        tap("Crew Attendance")
        shown(marked)
        heading("My team")
        // Walk R8: opened from a card, the bar stays on Cockpit, and Back (on the screen or the phone's) returns to it.
        place(Place.COCKPIT).assertIsSelected()
        reach(compose.onNodeWithContentDescription("Back")).performClick()
        heading("Cockpit")
        role(Day.SUPERVISOR).assertIsSelected()
        // No chip for the rejected (b125): they are in My team's sent records, as information.
        absent("2 rejected")
        tap("Crew Attendance")
        tap("My sent records")
        heading("My sent records")
        place(Place.COCKPIT).assertIsSelected()
        phoneBack()
        heading("My team")
        phoneBack()
        heading("Cockpit")
        tap("My attendance")
        heading("My attendance")
        phoneBack()
        heading("Cockpit")
        // Walk R4: a supervisor has no Faces screen (P159), so no Faces card at all.
        absent("Faces missing")
        // Walk R12: the Chat card says the bar's number.
        val chat = compose.onNode(hasText("Chat") and hasText("unread", substring = true) and hasClickAction()).fetchSemanticsNode().config.toString()
        assertTrue(chat, "${standInUnreadChats(java.time.LocalDateTime.now())} unread." in chat)
        reach(compose.onNode(hasText("Chat") and hasText("unread", substring = true) and hasClickAction())).performClick()
        place(Place.CHAT).assertIsSelected()
        phoneBack()
        heading("Cockpit")
        place(Place.COCKPIT).assertIsSelected()
        day(Day.SUPERVISOR)
        // The engineer: what has a deadline today is first and says its time; it leads to Inbox.
        day(Day.ENGINEER)
        // The deadline's words depend on the clock (after 23:30 it is past): only the count here; the words are
        // checked at a fixed time (theEngineersDeadlineSaysItsTimeToday).
        shown("12 to verify, ")
        absent("Crew Attendance")
        // The vault card's one button opens Inbox; nothing is signed by it.
        tap("Open Inbox")
        assertEquals(emptyList<String>(), signed)
        compose.onNode(hasText("Inbox") and !hasClickAction()).assertIsDisplayed()
        shown("Waiting for me")
        // The project manager: what waits, by count; the unread counts lead to Chat and Mail.
        day(Day.PROJECT_MANAGER)
        shown("8 to decide, the oldest 2 h")
        shown("3 sites: 1 approved, 1 verified, 1 not sent yet.")
        // No face queue or access request card: Inbox holds neither (walk F5).
        absent("Face queue")
        absent("Access requests")
        reach(compose.onNode(hasText("Mail") and hasText("${standInUnreadMails(java.time.LocalDateTime.now())} unread.") and hasClickAction())).performClick()
        shown("Folder: Received")
        day(Day.PROJECT_MANAGER)
        reach(compose.onNode(hasText("Chat") and hasText("${standInUnreadChats(java.time.LocalDateTime.now())} unread.") and hasClickAction())).performClick()
        shown("Company chat is not private")
        // Staff see their own day and nothing of anyone else's.
        day(Day.STAFF)
        shown("Not checked in yet. You are outside the site.")
        shown("Leave: waiting for approval.")
        absent("To approve")
        absent("My sites today")
        // Nothing to act on: no green card at all.
        absent("Needs you now")
        absent("Waiting for fingerprint")
        absent("Correct rejected")
    }

    @Test
    fun todaySaysPlainlyWhenThereIsNothingOrWhenItCouldNotCheck() {
        show(Palettes.LIGHT)
        day(Day.NEW_PERSON)
        shown("You are set up. Your site and your team appear here")
        day(Day.HOLIDAY)
        shown("Today is a holiday for your site.")
        absent("My attendance")
        day(Day.OFFLINE)
        shown("No connection: 3 things wait to be sent.")
        absent("Nothing is waiting")
        shown("Without a connection the app opens for 3 more hours.")
        shown("3 things are saved on this phone and not sent yet.")
        day(Day.QUIET)
        shown("Your phone's clock is 12 minutes behind.")
        shown("Nothing is waiting for you today.")
        // A failed check is named and never hidden behind "nothing waiting"; "Try again" leads somewhere.
        day(Day.FAILED)
        shown("Could not check: purchases, leave.")
        absent("Up to date.")
        absent("Nothing is waiting")
        tap("Try again") // the same day again, now with every check answered
        role(Day.FAILED).assertIsSelected()
        absent("Could not check")
        shown("8 to decide, the oldest 2 h")
    }

    @Test
    fun anEmptyTraceListSaysWhatWillAppear() {
        show(Palettes.LIGHT, withTraces = false)
        tool(Tool.TRACE)
        compose.onNodeWithText("No actions yet", substring = true).assertIsDisplayed()
        compose.onNodeWithText("Add a sample trace (test builds)").performClick()
        compose.onNode(hasText("Sample: check-in saved", substring = true) and hasClickAction()).assertIsDisplayed()
    }

    /** P317: Follow the phone at first; a pick is handed on to be kept and draws every screen at its size. */
    @Test
    fun textSizeFollowsThePhoneUntilPickedThenIsKeptAndApplied() {
        show(Palettes.LIGHT)
        tool(Tool.DISPLAY)
        assertEquals(1.0f, drawnScale)
        reach(compose.onNode(hasText("Follow the phone") and androidx.compose.ui.test.isSelectable())).assertIsSelected()
        reach(compose.onNode(hasText("Large") and androidx.compose.ui.test.isSelectable())).performClick()
        assertEquals(listOf(TextSize.LARGE), keptSizes)
        compose.waitForIdle()
        assertEquals(1.3f, drawnScale)
        reach(compose.onNode(hasText("Large") and androidx.compose.ui.test.isSelectable())).assertIsSelected()
        reach(compose.onNode(hasText("Follow the phone") and androidx.compose.ui.test.isSelectable())).performClick()
        compose.waitForIdle()
        assertEquals(1.0f, drawnScale)
        assertEquals(listOf(TextSize.LARGE, TextSize.PHONE), keptSizes)
    }

    /** P317: what is kept reads back the same; nothing kept, or something unknown, follows the phone. */
    @Test
    fun textSizeIsKeptByName() {
        for (size in TextSize.entries) assertEquals(size, TextSize.from(size.name))
        assertEquals(TextSize.PHONE, TextSize.from(null))
        assertEquals(TextSize.PHONE, TextSize.from("HUGE"))
        assertEquals(listOf(null, 1.0f, 1.3f, 1.6f), TextSize.entries.map { it.scale })
    }

    /** P317: never past double, also the phone's own size; with Outdoor's step on the smallest (15 sp) text too. */
    @Test
    fun textSizeNeverGoesPastDouble() {
        val outdoorStep = 17f / 15f
        assertEquals(2.0f, textScale(TextSize.PHONE, 3.0f, outdoor = false))
        assertEquals(2.0f, textScale(TextSize.PHONE, 2.0f, outdoor = false))
        assertEquals(1.15f, textScale(TextSize.PHONE, 1.15f, outdoor = false))
        assertEquals(1.6f, textScale(TextSize.LARGER, 3.0f, outdoor = false))
        assertEquals(1.0f, textScale(TextSize.NORMAL, 2.0f, outdoor = false))
        for (size in TextSize.entries) for (phone in listOf(0.85f, 1.0f, 1.3f, 2.0f, 3.0f)) {
            assertTrue("$size at $phone", textScale(size, phone, outdoor = false) <= MOST_TEXT_SCALE)
            assertTrue("$size at $phone outdoors", textScale(size, phone, outdoor = true) * outdoorStep <= MOST_TEXT_SCALE + 1e-4f)
        }
    }

    /**
     * P317: a dialog is a window of its own and would take the phone's size again; the QR button's notice is drawn at
     * Larger (1.6), and its own switch at 1.5 (Close as wide as the card) follows it.
     */
    @Test
    fun aDialogIsDrawnAtTheChosenTextSize() {
        show(Palettes.LIGHT, startSize = TextSize.LARGER)
        compose.onNodeWithContentDescription(COMPUTER_TITLE).performClick()
        val why = com.example.erp.app.hybrid.HybridRoute.why(org.robolectric.RuntimeEnvironment.getApplication())!!
        val note = compose.onNodeWithText(why, useUnmergedTree = true).fetchSemanticsNode()
        val layouts = mutableListOf<androidx.compose.ui.text.TextLayoutResult>()
        note.config[androidx.compose.ui.semantics.SemanticsActions.GetTextLayoutResult].action!!(layouts)
        assertEquals(1.6f, layouts.single().layoutInput.density.fontScale)
        val close = compose.onNode(hasText("Close") and hasClickAction()).fetchSemanticsNode().boundsInRoot
        assertTrue("Close is as wide as the card at 1.6", close.width >= note.boundsInRoot.width - 1f)
    }

    /** P317: Larger with Outdoor is drawn at under double in total. */
    @Test
    fun largerOutdoorsStaysUnderDouble() {
        show(Palettes.OUTDOOR, startSize = TextSize.LARGER)
        compose.waitForIdle()
        assertTrue("drawn at $drawnScale", drawnScale * 17f / 15f <= MOST_TEXT_SCALE)
        assertEquals(1.6f, drawnScale)
    }

    /** P317: at double, Follow the phone outdoors is held so the total stays at double. */
    @Test @Config(fontScale = 2.0f)
    fun followThePhoneOutdoorsAtDoubleIsHeld() {
        show(Palettes.OUTDOOR)
        compose.waitForIdle()
        assertTrue("drawn at $drawnScale", drawnScale * 17f / 15f <= MOST_TEXT_SCALE + 1e-4f)
    }

    /** P317: every place and link at Larger (1.6), outdoors, the busiest look: no cut text, every target 48 dp. */
    @Test fun everyLinkOutdoorAtLargerTextSize() = walk(Palettes.OUTDOOR, wide = false, size = TextSize.LARGER)

    @Test
    fun theOutdoorSwitchChangesTheLookAndSaysSo() {
        show(Palettes.DARK)
        tool(Tool.DISPLAY)
        compose.onNodeWithText("Dark: follows your phone's night mode").assertIsDisplayed()
        compose.onNode(hasText("Outdoor mode now", substring = true) and hasClickAction()).performClick()
        compose.onNodeWithText("Outdoor: strongest contrast, larger text").assertIsDisplayed()
        compose.onNode(hasText("Outdoor mode now", substring = true) and hasClickAction()).performClick()
        compose.onNodeWithText("Dark: follows your phone's night mode").assertIsDisplayed()
    }

    // --- Settings (bootstrap.settings; the register of 30 November 2026, Part B) ---------------------------------

    private val standIn = STAND_IN_SETTINGS.settings

    private fun inBar(place: Place) = compose.onAllNodes(hasText(place.label) and androidx.compose.ui.test.isSelectable()).fetchSemanticsNodes().size

    @Test
    fun aModuleTheServerSwitchedOffIsNotInTheBarNorUnderMore() {
        show(Palettes.LIGHT, settings = standIn.with(AppSettings.MODULES, listOf("inbox", "chat", "mail"))!!)
        assertEquals(0, inBar(Place.COCKPIT))
        assertEquals(0, inBar(Place.TASKS))
        // The first place that is on opens; More always stays, with its own screens.
        compose.onNode(hasText(Place.INBOX.title) and !hasClickAction()).assertIsDisplayed()
        place(Place.MORE).performClick()
        assertEquals(0, compose.onAllNodes(hasText(Tool.HR.title) and hasClickAction()).fetchSemanticsNodes().size)
        for (stays in listOf(Tool.MAIL, Tool.ALERTS, Tool.DISPLAY, Tool.PHONE, Tool.TRACE)) reach(compose.onNode(hasText(stays.title) and hasClickAction())).assertIsDisplayed()
    }

    @Test
    fun theSettingsPreviewShowsEverySettingAndTheScreensFollowAChange() {
        show(Palettes.LIGHT)
        tool(Tool.SETTINGS)
        checkLayout("settings preview")
        for (setting in AppSettings.ALL) shown(setting.title)
        // The stand-in server sent the mail domains; everything else is the default.
        shown("Now: example.com. From: company system.")
        shown("Now: 3 minutes. From: default.")
        // B46 (offline lock) and B61 (`auto_check_out_hours`) both read "12 hours" by default.
        assertEquals(2, compose.onAllNodesWithText("Now: 12 hours. From: default.", substring = true).fetchSemanticsNodes().size)
        // One-to-one chats on: Chat offers a new chat with a colleague.
        tap(AppSettings.CHAT_ONE_TO_ONE.title)
        shown("B36. Now: yes. From: changed on this phone (test build).")
        place(Place.CHAT).performClick()
        tap("New chat with a colleague")
        // A module off on this phone: it leaves the bar.
        tool(Tool.SETTINGS)
        tap("tasks")
        assertEquals(0, inBar(Place.TASKS))
        // A whole number steps one at a time (the first is the archive hours, B39).
        repeat(3) { reach(compose.onAllNodes(hasText("1 more") and hasClickAction())[0]).performClick() }
        shown("Now: 75 hours. From: changed on this phone")
    }

    @Test
    fun aRealBuildHasNoSettingsPreview() {
        compose.setContent {
            ErpTheme(Palettes.LIGHT) {
                AppFrame(FrameState(Palettes.LIGHT, testBuild = false, emptyList(), phone, "Test Phone", "0.1.0", true, true, false, lux = 24f), { _, done -> done(true, null) }, AlertActions({}, {}, {}, {}, { false }, {}), {}, {}, {})
            }
        }
        assertEquals(0, compose.onAllNodesWithText(Tool.SETTINGS.title).fetchSemanticsNodes().size)
    }

    /** Piece 2: a signed-in person sees only the screens their roles allow (core Access): staff no team, a supervisor the team. */
    @Test
    fun aRealBuildShowsEachPersonOnlyTheScreensTheirRolesAllow() {
        val server = ServerAttendance(com.example.erp.core.Transport { _, _, _ -> com.example.erp.core.Reply.NoConnection("test") }, com.example.erp.core.Transport { _, _, _ -> com.example.erp.core.Reply.NoConnection("test") }, Tracer())
        fun screens(vararg answer: Pair<String, Any?>) = com.example.erp.core.Access.screens(com.example.erp.core.Access.facts(mapOf("user" to "a@example.com", *answer)), faceFiles = false, modules = AppSettings.DEFAULTS.modules.toSet())
        val staff = screens("employee" to "E1", "check_in_sites" to listOf(mapOf("name" to "S1")))
        val supervisor = screens("employee" to "E2", "sites" to listOf(mapOf("name" to "S1", "supervisor" to true)))
        var shown by mutableStateOf(staff)
        compose.setContent {
            ErpTheme(Palettes.LIGHT) {
                AppFrame(FrameState(Palettes.LIGHT, testBuild = false, emptyList(), phone, "Test Phone", "0.1.0", true, true, false, lux = 24f, attendance = server, screens = shown), { _, done -> done(true, null) }, AlertActions({}, {}, {}, {}, { false }, {}), {}, {}, {})
            }
        }
        compose.waitForIdle()
        // Staff: their own attendance, no team, and no data trace (admins only).
        assertEquals(1, compose.onAllNodesWithText(Tool.ATTENDANCE.title).fetchSemanticsNodes().size)
        assertEquals(0, compose.onAllNodesWithText(Tool.TEAM.title).fetchSemanticsNodes().size)
        assertEquals(0, compose.onAllNodesWithText(Tool.TRACE.title).fetchSemanticsNodes().size)
        // A supervisor without a check-in site: the team, not "My attendance".
        shown = supervisor
        compose.waitForIdle()
        assertEquals(1, compose.onAllNodesWithText(Tool.TEAM.title).fetchSemanticsNodes().size)
        assertEquals(0, compose.onAllNodesWithText(Tool.ATTENDANCE.title).fetchSemanticsNodes().size)
        // Nothing known about the person: only the phone's own screens.
        shown = com.example.erp.core.Access.PHONE_ONLY
        compose.waitForIdle()
        assertEquals(0, compose.onAllNodesWithText(Tool.TEAM.title).fetchSemanticsNodes().size)
        assertEquals(1, compose.onAllNodesWithText(Tool.ALERTS.title).fetchSemanticsNodes().size)
    }

    /**
     * Rule 5 (P155, P159): who may register (HR, who has no team; the list comes from `face_people`) reaches Faces of
     * the team under More; a supervisor no longer registers; a project manager never, also one who supervises elsewhere (R12).
     */
    @Test
    fun facesOfTheTeamUnderMore_forASupervisorAndHr_neverForAProjectManager() {
        fun screens(vararg answer: Pair<String, Any?>) = com.example.erp.core.Access.screens(com.example.erp.core.Access.facts(mapOf("user" to "a@example.com", *answer)), faceFiles = true, modules = AppSettings.DEFAULTS.modules.toSet())
        val supervisor = screens("employee" to "E2", "sites" to listOf(mapOf("name" to "S1", "supervisor" to true)))
        // As the server sends it at P159: the yes/no fields `hr` and `hr_head`, and `may_register` on the HR Head's sites.
        val hr = screens("employee" to "E3", "hr" to true, "hr_head" to true, "sites" to listOf(mapOf("name" to "S1", "may_register" to true)))
        val pm = screens("employee" to "E4", "sites" to listOf(mapOf("name" to "S1", "supervisor" to true), mapOf("name" to "S2", "approver" to true)))
        var who by mutableStateOf(supervisor)
        var everywhere by mutableStateOf(false)
        compose.setContent {
            ErpTheme(Palettes.LIGHT) {
                AppFrame(FrameState(Palettes.LIGHT, testBuild = false, emptyList(), phone, "Test Phone", "0.1.0", true, true, false, lux = 24f, screens = who, faceEverywhere = everywhere), { _, done -> done(true, null) }, AlertActions({}, {}, {}, {}, { false }, {}), {}, {}, {})
            }
        }
        compose.waitForIdle()
        // Walk F1: a supervisor reaches Faces of the team from My team, not from More's list.
        assertEquals(0, compose.onAllNodesWithText(Tool.FACES.title).fetchSemanticsNodes().size)
        who = hr
        everywhere = true
        compose.waitForIdle()
        tap(Tool.FACES.title)
        // Nobody signed in to a server here: the list is the server's, and the screen says so.
        shown("Not available yet.")
        compose.onNodeWithContentDescription("Back").performClick()
        assertEquals("HR registers staff at the office", 1, compose.onAllNodesWithText(Tool.FACES.title).fetchSemanticsNodes().size)
        assertEquals("HR has no Team entry", 0, compose.onAllNodesWithText(Tool.TEAM.title).fetchSemanticsNodes().size)
        who = pm
        everywhere = false
        compose.waitForIdle()
        assertEquals(0, compose.onAllNodesWithText(Tool.FACES.title).fetchSemanticsNodes().size)
        // A PM anywhere marks nobody (#218 c27242c1, G1): no My team either.
        assertEquals(0, compose.onAllNodesWithText(Tool.TEAM.title).fetchSemanticsNodes().size)
    }

    /** A real build offers attendance only while someone is signed in, and then the server's screens, never the stand-in's. */
    @Test
    fun aRealBuildShowsAttendanceOnlyWhenSignedIn() {
        val asked = mutableListOf<String>()
        val server = ServerAttendance(com.example.erp.core.Transport { method, _, _ -> asked += method.substringAfterLast('.'); com.example.erp.core.Reply.NoConnection("test") }, com.example.erp.core.Transport { _, _, _ -> com.example.erp.core.Reply.NoConnection("test") }, Tracer())
        var signedIn by mutableStateOf<ServerAttendance?>(null)
        compose.setContent {
            ErpTheme(Palettes.LIGHT) {
                AppFrame(FrameState(Palettes.LIGHT, testBuild = false, emptyList(), phone, "Test Phone", "0.1.0", true, true, false, lux = 24f, attendance = signedIn), { _, done -> done(true, null) }, AlertActions({}, {}, {}, {}, { false }, {}), {}, {}, {})
            }
        }
        assertEquals(0, compose.onAllNodesWithText(Tool.ATTENDANCE.title).fetchSemanticsNodes().size)
        assertEquals(0, compose.onAllNodesWithText(Tool.TEAM.title).fetchSemanticsNodes().size)
        signedIn = server
        compose.waitForIdle()
        tap(Tool.ATTENDANCE.title)
        compose.waitForIdle()
        compose.waitUntil(5_000) { asked.isNotEmpty() }
        compose.waitUntil(5_000) { compose.onAllNodesWithText("No connection", substring = true).fetchSemanticsNodes().isNotEmpty() }
        // The server was asked; the stand-in's play buttons are not there.
        assertEquals("bootstrap", asked.first())
        absent("(stand-in)")
    }

    @Test
    fun theReminderUsesTheSetHours() {
        show(Palettes.LIGHT, settings = standIn.with(AppSettings.REMIND_HOURS, 4)!!)
        place(Place.INBOX).performClick()
        tap("Leave, 3 days")
        absent("Remind me in 2 hours")
        tap("Remind me in 4 hours")
        assertEquals(listOf("remind"), alertCalls)
        shown("You will be reminded in 4 hours, and again every 4 hours while it waits.")
        tool(Tool.ALERTS)
        shown("\"Remind me in 4 hours\" on a real approval brings it back every 4 hours")
        // The sentence above it says the same set hours, and no fixed times of day.
        shown("Reminders come every 4 hours, at any hour, while something waits.")
        absent("07:00")
    }

    @Test
    fun mailFollowsTheCompanyDomainsAndTheSaveSetting() {
        // Without the server's domains every sender is outside: the careful way round.
        show(Palettes.LIGHT, settings = AppSettings.DEFAULTS.with(AppSettings.MAIL_SAVE_ATTACHMENTS, true)!!)
        tool(Tool.MAIL)
        tap("Project manager")
        shown("This sender is not in the company.")
        tap("pour-checklist.pdf")
        absent("Saving to the phone is switched off.")
        tap("Save to the phone")
        shown("pour-checklist.pdf would be saved to the phone.")
    }

    @Test
    fun aCockpitCardDoesNotLeadToAModuleThatIsOffAndMoreSaysNoMailWhenMailIsOff() {
        show(Palettes.LIGHT, settings = standIn.with(AppSettings.MODULES, listOf("cockpit", "inbox"))!!)
        // The supervisor's day has a Chat card; with Chat off it is not shown at all (walk F5, R4: a card opens its place or is not shown).
        shown("Up to date.")
        absent("Crew Attendance") // the hr module is off too
        // Tasks is off: no tasks card; Inbox is on: the vault card says the bar's number.
        absent("Tasks Today")
        heading("${standInWaiting(java.time.LocalDateTime.now())} waiting")
        absent("unread.")
        // No made-up mail count on More, as a number or in words.
        assertEquals(0, compose.onAllNodesWithContentDescription("More:", substring = true, useUnmergedTree = true).fetchSemanticsNodes().size)
        place(Place.MORE).performClick()
        absent("unread")
        assertEquals(0, compose.onAllNodes(hasText(Tool.MAIL.title) and hasClickAction()).fetchSemanticsNodes().size)
    }

    /**
     * Walk F1: My team's "Faces of the team" opens the server's Faces screen (the one More opens for HR), and Back
     * returns to My team; the on-phone test screen is under the test builds as "Face test (this phone only)".
     */
    @Test
    fun facesOfTheTeamIsNotListedForASupervisor_andTheOnPhoneTestIsUnderTestBuilds() {
        show(Palettes.LIGHT)
        place(Place.MORE).performClick()
        absent(Tool.FACES.title)
        // (My team's button itself: AttendanceScreensTest; here the phone has no face files, so My team offers none.)
        // The on-phone test screen keeps its own data and says what it is.
        tap(Tool.FACE_PHONE.title)
        heading(Tool.FACE_PHONE.title)
    }

    /** Walk F8: an alert's line never moves what is under a finger. */
    @Test
    fun anAlertLineDoesNotMoveTheScreen() {
        var line by mutableStateOf<String?>(null)
        compose.setContent {
            ErpTheme(Palettes.LIGHT) {
                AppFrame(FrameState(Palettes.LIGHT, testBuild = true, emptyList(), phone, "Test Phone", "0.1.0", true, true, false, lux = 24f), { _, done -> done(true, null) }, AlertActions({}, {}, {}, {}, { false }, {}), {}, {}, {}, line = line)
            }
        }
        val role = compose.onNode(hasText(Day.SUPERVISOR.label) and androidx.compose.ui.test.isSelectable())
        val before = role.fetchSemanticsNode().boundsInRoot
        line = "An approval waits for you."
        compose.waitForIdle()
        shown("An approval waits for you.")
        assertEquals(before, role.fetchSemanticsNode().boundsInRoot)
    }

    /** Walk F11: no status is marked with a dash, which reads as a minus. */
    @Test
    fun noStatusMarkIsADash() {
        for (kind in StatusKind.entries) assertTrue(kind.name, kind.mark.none { it == '-' || it == '\u2013' || it == '\u2014' })
    }

    /** Walk F15: without a light sensor there is no automatic Outdoor switch, and the page says why. */
    @Test
    fun withoutALightSensorThereIsNoAutomaticOutdoorSwitch() {
        compose.setContent { ErpTheme(Palettes.OUTDOOR) { DisplayScreen(Palettes.OUTDOOR, hasLightSensor = false, automatic = true, forced = true, lux = null, onAutomatic = {}, onForced = {}) } }
        absent("Outdoor mode in bright light")
        shown("This phone has no light sensor")
        reach(compose.onNode(hasText("Outdoor mode now") and hasClickAction())).assertIsDisplayed()
    }

    /**
     * Second review, blocking 1: a server-shaped supervisor (P159, `may_register` false) with the face files still marks
     * by face: My team's face marking follows face work, not the Faces screen. (The face files cannot be inside a
     * computer test, so the frame's decision is checked; "Mark by face" itself is AttendanceScreensTest's.)
     */
    @Test
    fun aSupervisorWhoDoesNotRegisterStillMarksByFace() {
        val site = mapOf("name" to "S1", "label" to "Site A", "supervisor" to true, "approver" to false, "verifier" to false, "hr_exec" to false,
            "may_register" to false, "may_request_team" to false, "may_approve_team" to false, "departments" to listOf("Civil"))
        val facts = com.example.erp.core.Access.facts(mapOf("user" to "sup@example.com", "employee" to "E2", "hr" to false, "hr_head" to false, "manager" to false,
            "sites" to listOf(site), "check_in_sites" to emptyList<Any>(), "contract" to "a6edef44805b"))!!
        val screens = com.example.erp.core.Access.screens(facts, faceFiles = true, modules = AppSettings.DEFAULTS.modules.toSet())
        // The activity's own decision (MainActivity hands `markByFace(door)` to the frame).
        val door = com.example.erp.core.Door.In(com.example.erp.core.SignedIn("sup@example.com", "Supervisor A", false, emptyList(), listOf("Site A")), facts = facts)
        val state = FrameState(Palettes.LIGHT, testBuild = false, emptyList(), phone, "Test Phone", "0.1.0", true, true, false, lux = 24f, screens = screens,
            markByFace = markByFace(door))
        assertEquals("nobody signed in: no face marking", false, markByFace(com.example.erp.core.Door.Busy))
        assertEquals(false, com.example.erp.core.Screen.FACES in screens)
        assertEquals(true, com.example.erp.core.Screen.MY_TEAM in screens)
        assertEquals(true, teamFacesAllowed(state))
        // An HR user who is neither the HR Head nor an HR Exec has no face files (6fb435cb).
        val hr = com.example.erp.core.Access.facts(mapOf("user" to "hr@example.com", "hr" to true, "hr_head" to false, "sites" to emptyList<Any>()))!!
        assertEquals(false, com.example.erp.core.Access.faceWork(hr))
    }

    /** b102: This phone says whether it holds the person's sign-in key, in plain words, in every build. */
    @Test
    fun thisPhoneSaysWhetherItHoldsTheSignInKey() {
        var holds by mutableStateOf(false)
        compose.setContent { ErpTheme(Palettes.LIGHT) { PhoneScreen(phone, "Test Phone", "0.1.0", holdsKey = holds) } }
        shown(NO_KEY_YET)
        absent(HOLDS_KEY)
        holds = true
        compose.waitForIdle()
        shown(HOLDS_KEY)
        absent(NO_KEY_YET)
    }

    /** b108: This phone's "Company network" row (mark and words) and the maker's background steps with their button. */
    @Test
    fun thisPhoneShowsTheCompanyNetworkAndBackgroundRunning() {
        var network by mutableStateOf(com.example.erp.core.PrivateNetwork.Status.OFF to com.example.erp.core.PrivateNetwork.OFF_LINE)
        var opened = 0
        var joined = 0
        var join by mutableStateOf<(() -> Unit)?>(null)
        val actions = AlertActions(fix = { if (it == Fix.BATTERY) opened++ }, openKind = {}, signal = {}, removeAll = {}, remind = { true }, seen = {})
        compose.setContent {
            ErpTheme(Palettes.LIGHT) {
                PhoneScreen(phone, "Test Phone", "0.1.0", companyNetwork = network, join = join, background = { BackgroundRunning(AlertsView(maker = com.example.erp.core.Maker.XIAOMI), actions) })
            }
        }
        shown("Company network")
        shown("Off")
        shown(com.example.erp.core.PrivateNetwork.OFF_LINE)
        val held = com.example.erp.core.PrivateNetwork.line(com.example.erp.core.PrivateNetwork.Status.NOT_JOINED, null, fallback = false)
        network = com.example.erp.core.PrivateNetwork.Status.NOT_JOINED to held
        compose.waitForIdle()
        shown("Not joined")
        shown(held)
        assertEquals("no Join unless offered", 0, compose.onAllNodes(hasText("Join") and hasClickAction()).fetchSemanticsNodes().size)
        join = { joined++ }
        compose.waitForIdle()
        compose.onNode(hasText("Join") and hasClickAction()).performScrollTo().performClick()
        assertEquals(1, joined)
        shown("BACKGROUND RUNNING")
        shown("1. " + com.example.erp.core.Maker.XIAOMI.steps[0])
        compose.onNode(hasText(Fix.BATTERY.label) and hasClickAction()).performScrollTo().performClick()
        assertEquals(1, opened)
    }

    /** b102: the test page without a login service says so and offers nothing to tap but Back. */
    @Test
    fun theInvitationPageWithoutALoginServiceMakesNothing() {
        show(Palettes.LIGHT)
        tool(Tool.INVITE)
        shown("This build has no login service")
        assertEquals(0, compose.onAllNodes(hasText("Make my key") and hasClickAction()).fetchSemanticsNodes().size)
    }

    /** Second review, fix 6: while the alert line shows, the screen ends above it, so it covers no bottom button. */
    @Test
    fun theAlertLineCoversNoBottomButton() {
        show(Palettes.LIGHT, line = "An approval waits for you.")
        place(Place.MORE).performClick()
        val last = compose.onNode(hasText(Tool.SETTINGS.title) and hasClickAction())
        reach(last)
        val lineTop = compose.onNode(hasText("An approval waits for you.")).fetchSemanticsNode().boundsInRoot.top
        assertTrue("the last row, scrolled to, ends above the line", last.fetchSemanticsNode().boundsInRoot.bottom <= lineTop + 0.5f)
    }

    /**
     * Walk R2, R3: signed in to a server, Cockpit's attendance cards are the server's (the numbers My team and My sent
     * records show), the Inbox number is the server's list, and every stand-in beside them says it is made up.
     */
    /**
     * b125: an Inbox row returned before 1 December that is also the team's one returned record asks nothing of the
     * person: no green card, no number on Inbox; Inbox lists it with its state word, never "Needs fix".
     */
    @Test
    fun signedInAnOldReturnedEntryIsListedButNotCounted() {
        val reader = com.example.erp.core.Transport { method, _, _ ->
            when (method.substringAfterLast('.')) {
                "bootstrap" -> com.example.erp.core.Reply.Answer(200, fields = mapOf("user" to "sup@example.com", "employee" to "ME", "check_in_sites" to "[]", "sites" to """[{"name": "S1", "label": "Site One", "supervisor": true, "shifts": [], "assets": []}]"""))
                "my_attendance" -> com.example.erp.core.Reply.Answer(200, fields = mapOf("value" to "[]"))
                "my_records" -> com.example.erp.core.Reply.Answer(200, fields = mapOf("value" to
                    """[{"name": "R1", "employee": "W3", "employee_name": "fake-staff3", "site": "S1", "shift": "NIGHT", "attendance_date": "2026-11-28", "state": "Returned"}]"""))
                "waiting" -> com.example.erp.core.Reply.Answer(200, fields = mapOf("items" to
                    """[{"mark": "0123456789abcdef0123456789abcdef", "reason": "returned", "about": "attendance", "doctype": "Field Attendance Entry", "docname": "R1", "waiting_since": "2026-11-28 21:20:00"}]"""))
                // R8 (b114): Inbox's list reads team requests beside `waiting`.
                "team_requests" -> com.example.erp.core.Reply.Answer(200, fields = mapOf("value" to "[]"))
                else -> com.example.erp.core.Reply.NoConnection("test")
            }
        }
        val none = com.example.erp.core.Transport { _, _, _ -> com.example.erp.core.Reply.NoConnection("test") }
        compose.setContent {
            ErpTheme(Palettes.LIGHT) {
                AppFrame(FrameState(Palettes.LIGHT, testBuild = true, emptyList(), phone, "Test Phone", "0.1.0", true, true, false, lux = 24f, attendance = ServerAttendance(reader, none, Tracer()), inbox = ServerInbox(reader, none, Tracer()) { null }), { _, done -> done(true, null) }, AlertActions({}, {}, {}, {}, { false }, {}), {}, {}, {})
            }
        }
        place(Place.INBOX).performClick()
        compose.waitUntil(5_000) { compose.onAllNodesWithText(com.example.erp.core.Approvals.RETURNED_HEADING).fetchSemanticsNodes().isNotEmpty() }
        shown(com.example.erp.core.Approvals.RETURNED_WORD)
        absent("Needs fix")
        assertEquals(0, compose.onAllNodesWithContentDescription("Inbox:", substring = true, useUnmergedTree = true).fetchSemanticsNodes().size)
        place(Place.COCKPIT).performClick()
        compose.waitForIdle()
        for (word in listOf("need you", "needs you", "rejected to correct", "Open Inbox", "Correct rejected", "Needs you now", "Waiting for fingerprint")) absent(word)
    }

    @Test
    fun signedInTheCockpitAndTheInboxNumberAreTheServersAndStandInsSaySo() {
        val shift = """[{"name": "NIGHT", "label": "Night", "start": "19:00", "end": "07:00", "attendance_date": "2026-12-01"}]"""
        val workers = (1..10).joinToString(",", "[", "]") { """{"employee": "W$it", "employee_name": "fake-staff$it", "state": "Not recorded", "can_capture": true}""" }
        val teamLateMs = java.util.concurrent.atomic.AtomicLong()
        val reader = com.example.erp.core.Transport { method, _, _ ->
            if (method.endsWith(".team")) Thread.sleep(teamLateMs.get())
            when (method.substringAfterLast('.')) {
                "bootstrap" -> com.example.erp.core.Reply.Answer(200, fields = mapOf(
                    "user" to "sup@example.com", "employee" to "ME",
                    "check_in_sites" to """[{"name": "S1", "label": "Mobile Attendance QA", "shifts": $shift, "shift_now": "NIGHT"}]""",
                    "sites" to """[{"name": "S1", "label": "Mobile Attendance QA", "supervisor": true, "shifts": $shift, "shift_now": "NIGHT", "assets": []}]""",
                ))
                "my_attendance" -> com.example.erp.core.Reply.Answer(200, fields = mapOf("value" to "[]"))
                "team" -> com.example.erp.core.Reply.Answer(200, fields = mapOf("workers" to workers, "total" to "10", "missing" to "10", "attendance_date" to "2026-12-01"))
                "my_records" -> com.example.erp.core.Reply.Answer(200, fields = mapOf("value" to
                    """[{"name": "R1", "employee": "W3", "employee_name": "fake-staff3", "site": "S1", "shift": "NIGHT", "attendance_date": "2026-11-28", "state": "Rejected"},
                       {"name": "R2", "employee": "ME", "employee_name": "Own Person", "site": "S1", "shift": "NIGHT", "attendance_date": "2026-11-26", "state": "Rejected"}]"""))
                "waiting" -> com.example.erp.core.Reply.Answer(200, fields = mapOf("items" to
                    """[{"mark": "0123456789abcdef0123456789abcdef", "reason": "returned", "about": "attendance", "doctype": "Field Attendance Entry", "docname": "cqfqk7cvid", "waiting_since": "2026-11-28 21:20:00"}]"""))
                // R8 (b114): Inbox's list reads team requests beside `waiting`.
                "team_requests" -> com.example.erp.core.Reply.Answer(200, fields = mapOf("value" to "[]"))
                else -> com.example.erp.core.Reply.NoConnection("test")
            }
        }
        val none = com.example.erp.core.Transport { _, _, _ -> com.example.erp.core.Reply.NoConnection("test") }
        val attendance = ServerAttendance(reader, none, Tracer())
        val inbox = ServerInbox(reader, none, Tracer()) { null }
        compose.setContent {
            ErpTheme(Palettes.LIGHT) {
                AppFrame(FrameState(Palettes.LIGHT, testBuild = true, emptyList(), phone, "Test Phone", "0.1.0", true, true, false, lux = 24f, attendance = attendance, inbox = inbox), { _, done -> done(true, null) }, AlertActions({}, {}, {}, {}, { false }, {}), {}, {}, {})
            }
        }
        compose.waitUntil(5_000) { compose.onAllNodesWithText("Marked so far. Not sent yet.").fetchSemanticsNodes().isNotEmpty() }
        shown("0 / 10")
        shown("Mobile Attendance QA")
        // The team's one rejected entry is in My sent records only (P159, b125); the person's own rejected check-in is in My attendance (walk R9).
        shown("Not checked in yet.")
        absent("Test build data")
        absent("Faces missing")
        // The vault card counts what the bar's Inbox number counts; the stand-in Tasks gives no tasks card. The server's
        // one Inbox item was returned before 1 December and the team's one entry was rejected: nothing to act on (b125),
        // so no green card and no number on Inbox, never the stand-in's (walk R2).
        for (word in listOf("need you", "rejected to correct", "Needs you now", "Waiting for fingerprint", "Open Inbox", "1 rejected", "1 entry was rejected.")) absent(word)
        absent("urgent")
        absent("Tasks Today")
        absent("Site A")
        assertEquals(0, compose.onAllNodesWithContentDescription("Inbox:", substring = true, useUnmergedTree = true).fetchSemanticsNodes().size)
        // The left-over item: no record name, no "returned" (walk R1).
        place(Place.INBOX).performClick()
        compose.waitUntil(5_000) { compose.onAllNodesWithText(com.example.erp.core.Approvals.RETURNED_HEADING).fetchSemanticsNodes().isNotEmpty() }
        tap(com.example.erp.core.Approvals.RETURNED_HEADING)
        shown(com.example.erp.core.Approvals.RETURNED_OLD)
        assertEquals(0, compose.onAllNodesWithText("web", substring = true).fetchSemanticsNodes().size)
        absent("cqfqk7cvid")
        // Stand-ins beside the real screens say they are made up (walk R3).
        place(Place.TASKS).performClick()
        shown(MADE_UP)
        place(Place.CHAT).performClick()
        shown(MADE_UP)
        tool(Tool.HR)
        shown(MADE_UP)
        tool(Tool.MAIL)
        shown(MADE_UP)
        tool(Tool.DELEGATION)
        shown(MADE_UP)
        // Inbox is the server's here, which has no made-up delegated item (walk R14).
        shown("delegated one approval to you.")
        absent("It is in Inbox.")
        // My sent records hold the team's rejected entry only, as information (walk R8, R9, b125).
        place(Place.COCKPIT).performClick()
        compose.waitUntil(30_000) { compose.onAllNodes(hasText("Crew Attendance") and hasClickAction()).fetchSemanticsNodes().isNotEmpty() } // Cockpit reads its cards again
        teamLateMs.set(500)
        reach(compose.onNode(hasText("Crew Attendance") and hasClickAction())).performClick()
        compose.waitUntil(30_000) { compose.onAllNodes(hasText("My sent records") and hasClickAction()).fetchSemanticsNodes().isNotEmpty() } // My team is read first, beside the screen
        tap("My sent records")
        compose.waitUntil(5_000) { compose.onAllNodesWithText("fake-staff3", substring = true).fetchSemanticsNodes().isNotEmpty() }
        absent("Own Person")
    }

    /**
     * Design stage 2, the bar at double font size: each label stays on one line and is not cut, and a place's number
     * sits at its icon's corner, clear of the icon's centre.
     */
    private fun theBarHoldsAtDoubleFont(palette: Palette) {
        show(palette)
        for (item in Place.entries) {
            val label = compose.onNode(hasText(item.label) and androidx.compose.ui.test.hasAnyAncestor(androidx.compose.ui.test.isSelectable()), useUnmergedTree = true).fetchSemanticsNode()
            val layouts = mutableListOf<androidx.compose.ui.text.TextLayoutResult>()
            label.config[androidx.compose.ui.semantics.SemanticsActions.GetTextLayoutResult].action!!(layouts)
            assertEquals("${palette.name}: ${item.label} is one line", 1, layouts.single().lineCount)
            assertFalse("${palette.name}: ${item.label} is cut", layouts.single().hasVisualOverflow)
        }
        for (item in listOf(Place.INBOX, Place.CHAT, Place.MORE)) {
            val icon = compose.onNodeWithTag("bar-icon-${item.name}", useUnmergedTree = true).fetchSemanticsNode().boundsInRoot
            val badge = compose.onNode(androidx.compose.ui.test.hasContentDescription("${item.label}:", substring = true), useUnmergedTree = true).fetchSemanticsNode().boundsInRoot
            assertFalse("${palette.name}: the number covers the centre of ${item.label}'s icon", badge.contains(icon.center))
            // It touches the icon's top-right corner, and no more than a third of the icon.
            val over = badge.intersect(icon)
            assertTrue("${palette.name}: ${item.label}'s number is at its icon's corner", over.width > 0 && over.height > 0 && over.right == icon.right && over.top == icon.top)
            assertTrue("${palette.name}: ${item.label}'s number covers too much of the icon", over.width * over.height <= icon.width * icon.height / 3)
        }
    }

    @Test @Config(fontScale = 2.0f) fun theBarHoldsAtDoubleFontSize() = theBarHoldsAtDoubleFont(Palettes.LIGHT)

    @Test @Config(fontScale = 2.0f) fun theBarHoldsOutdoorAtDoubleFontSize() = theBarHoldsAtDoubleFont(Palettes.OUTDOOR)

    /** Design stage 2: the selected place is told by more than colour (a filled icon, a bold label), and is read out as selected. */
    @Test
    fun theSelectedPlaceIsBoldAndTheOthersAreNot() {
        show(Palettes.LIGHT)
        fun weight(item: Place): androidx.compose.ui.text.font.FontWeight? {
            val layouts = mutableListOf<androidx.compose.ui.text.TextLayoutResult>()
            compose.onNode(hasText(item.label) and androidx.compose.ui.test.hasAnyAncestor(androidx.compose.ui.test.isSelectable()), useUnmergedTree = true).fetchSemanticsNode()
                .config[androidx.compose.ui.semantics.SemanticsActions.GetTextLayoutResult].action!!(layouts)
            return layouts.single().layoutInput.style.fontWeight
        }
        assertEquals(androidx.compose.ui.text.font.FontWeight.Bold, weight(Place.COCKPIT))
        assertEquals(androidx.compose.ui.text.font.FontWeight.Medium, weight(Place.INBOX))
        place(Place.INBOX).performClick()
        assertEquals(androidx.compose.ui.text.font.FontWeight.Bold, weight(Place.INBOX))
        assertEquals(androidx.compose.ui.text.font.FontWeight.Medium, weight(Place.COCKPIT))
    }

    /** Design stage 2: the vault card in each state, in counts only; and the tasks card in counts by kind. */
    @Test
    fun theVaultCardSaysCountsOnlyInEveryStateAndTheTasksCardLeadsToTasks() {
        show(Palettes.DARK)
        // The supervisor's card: the bar's Inbox number (the stand-in's list); the team's rejected entries are not counted (b125).
        shown("Waiting for fingerprint")
        heading("${standInWaiting(java.time.LocalDateTime.now())} waiting")
        shown("${standInWaiting(java.time.LocalDateTime.now())} to decide")
        absent("rejected to correct")
        // The engineer: verifying alone, every one of them a fingerprint decision.
        day(Day.ENGINEER)
        shown("Waiting for fingerprint")
        heading("12 waiting")
        // Staff decide nothing: no vault card at all (design C1: only when approvals are pending); "Up to date." covers it.
        day(Day.STAFF)
        shown("Up to date.")
        absent("Waiting for fingerprint")
        absent("Nothing waits for your decision.")
        absent("Open Inbox")
        // Only the stand-in's capsule of that name is left.
        assertEquals(0, compose.onAllNodes(hasText("Nothing waiting") and !androidx.compose.ui.test.isSelectable()).fetchSemanticsNodes().size)
        // Something waits: the count, its kind, the button. Never an amount (the Inbox stand-in has payments).
        day(Day.PROJECT_MANAGER)
        heading("8 waiting")
        shown("8 to decide, the oldest 2 h")
        absent("₹")
        absent("Sign")
        // No connection while a count is held (the bar still shows it): the same count, said as last read, nothing newer claimed.
        day(Day.OFFLINE)
        val kept = standInWaiting(java.time.LocalDateTime.now())
        heading("$kept waiting")
        shown("$kept to decide")
        shown(" · no connection, as last read")
        shown("Offline")
        absent("Not known")
        assertEquals("Inbox: $kept", compose.onAllNodesWithContentDescription("Inbox:", substring = true, useUnmergedTree = true).fetchSemanticsNodes().single().config[SemanticsProperties.ContentDescription].first())
        assertEquals(1, compose.onAllNodes(hasText("Open Inbox") and hasClickAction()).fetchSemanticsNodes().size)
        // The tasks card: its own title with the bar's number at its right, and one tap to Tasks; Back returns to Cockpit.
        day(Day.SUPERVISOR)
        shown("Online")
        reach(compose.onNode(hasText("Tasks Today") and hasClickAction())).assertIsDisplayed()
        tap("Open all tasks")
        place(Place.TASKS).assertIsSelected()
        phoneBack()
        heading("Cockpit")
    }

    /**
     * The first row as the owner's picture has it: the site and the date over the title "Cockpit", and the round
     * buttons at the right. The account button opens More. The button for signing in on a computer: where the route
     * cannot run (this test computer has no Bluetooth advertising) its tap says why.
     */
    @Test
    fun theFirstRowIsTheSiteAndDateOverTheTitleWithTheRoundButtons() {
        show(Palettes.LIGHT)
        heading("Cockpit")
        shown("Site supervisor · Site A")
        shown(unbrokenDate(java.time.LocalDate.now()))
        absent("Good ")
        compose.onNodeWithContentDescription(COMPUTER_TITLE).performClick()
        shown(com.example.erp.app.hybrid.HybridRoute.why(org.robolectric.RuntimeEnvironment.getApplication())!!)
        place(Place.COCKPIT).assertIsSelected()
        compose.onNodeWithContentDescription("Your account, $STAND_IN_PERSON").performClick()
        place(Place.MORE).assertIsSelected()
        heading("More")
    }

    /** P298: while a fence is drawn on the map the bottom bar is away, and it is back when the page is left. */
    @Test
    fun theBottomBarGoesWhileAFenceIsDrawn() {
        show(Palettes.LIGHT)
        place(Place.MORE).assertIsDisplayed()
        try {
            compose.runOnIdle { MapRoom.pages++ }
            compose.waitForIdle()
            place(Place.MORE).assertDoesNotExist()
            heading("Cockpit")
        } finally {
            compose.runOnIdle { MapRoom.pages-- }
        }
        compose.waitForIdle()
        place(Place.MORE).assertIsDisplayed()
    }

    /** Walk R12: with the keyboard open on a phone the bottom bar goes, so the screen keeps its room; a rail stays. */
    @Test
    fun theBottomBarGoesWhileTypingOnAPhoneOnly() {
        assertEquals(NavigationSuiteType.None, barWhileTyping(true, NavigationSuiteType.NavigationBar))
        assertEquals(NavigationSuiteType.None, barWhileTyping(true, NavigationSuiteType.ShortNavigationBarCompact))
        assertEquals(NavigationSuiteType.NavigationBar, barWhileTyping(false, NavigationSuiteType.NavigationBar))
        assertEquals(NavigationSuiteType.NavigationRail, barWhileTyping(true, NavigationSuiteType.NavigationRail))
    }
}
