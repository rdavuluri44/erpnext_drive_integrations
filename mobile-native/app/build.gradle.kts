import java.net.URI
import java.net.URISyntaxException
import java.nio.ByteBuffer
import java.security.MessageDigest
import java.nio.ByteOrder
import java.util.zip.ZipEntry
import java.util.zip.ZipFile
import java.util.zip.ZipInputStream
import java.util.zip.ZipOutputStream

plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.plugin.compose")
}

// The face models (the face add-on: AuraFace, MiniFASNet, the strangers, the ICT face, Kokoro's voice and its
// dictionaries) are never in this repository: a field test build takes them from a folder on the building PC
// (erpFaceModels=... in the user's own gradle.properties; MD, 1 Dec 2026, question 1 of the port plan). Such a build is
// for 64-bit phones only, as the face trial is (question 5). Without it the regular app is built: no recognition model,
// no voice files, and the face screens say the add-on is not on the phone.
val faceModels: String = providers.gradleProperty("erpFaceModels").getOrElse("")
// A folder that is not there (a shared folder offline) must stop the build, never give a build without the models.
require(faceModels.isEmpty() || listOf("auraface_glintr100.onnx", "MiniFASNetV2_float32.tflite", "MiniFASNetV1SE_float32.tflite").all { file("$faceModels/$it").isFile }) {
    "erpFaceModels names a folder without the face models: $faceModels"
}

// P312 (MD, 20 Dec 2026): Robolectric's Android jars are placed on each build machine once and pinned by SHA-256 in
// gradle/robolectric-jars.sha256 (the hashes Maven Central publishes). With erpRobolectricJars=<folder> in the machine's own
// gradle.properties the screen tests run offline from that folder and stop when a jar is missing or its hash differs.
// Not set: Robolectric downloads them itself, as before.
val robolectricPins = rootProject.file("gradle/robolectric-jars.sha256")
// One subfolder per pin set (named by the SHA-256 of the pin file, line ends ignored), filled by the machines'
// place-robolectric-jars.sh, so branches on different Robolectric versions never block each other.
val robolectricJars: String = providers.gradleProperty("erpRobolectricJars").getOrElse("").let { base ->
    if (base.isEmpty()) "" else "$base/" + MessageDigest.getInstance("SHA-256").digest(robolectricPins.readText().replace("\r", "").toByteArray()).joinToString("") { "%02x".format(it) }
}

// b98: the private network's node library (the gomobile binding of mobile-native/pn) is never in this repository: it is
// built from the pinned source by pn/build-aar.sh on a build machine (or CI) and checked here against pn/pn-aar.sha256
// (checkPnLibrary, before every build). Absent: the app is built without it and PrivateLink.library stays null.
// -PpnAar=<path, from mobile-native> names another place for it. It is built in only when asked with -PpnShip=true
// (review of b98: not merely because a file is there), and a release with it needs every module of pn/go.mod in the
// notices (checkReleaseContents; cleanup 3.63 b).
val pnAar: File = rootProject.file(providers.gradleProperty("pnAar").getOrElse("pn/out/pn.aar"))
val pnShip = providers.gradleProperty("pnShip").getOrElse("") == "true"
if (pnShip && !pnAar.isFile) throw GradleException("-PpnShip=true but there is no node library at $pnAar: build it with pn/build-aar.sh")
val pnInBuild = pnShip

/** The modules of pn/go.mod ("path version") that the notices' section 7 does not name. */
fun pnNoticesMissing(goMod: String, notices: String): List<String> {
    val section = notices.substringAfterLast("\n## 7. ", "")
    return Regex("""^\s*(?:require\s+)?([\w.\-]+(?:/[\w.\-~]+)+|[\w\-]+\.[\w.\-]+)\s+(v[\w.\-+]+)""", RegexOption.MULTILINE).findAll(goMod)
        .map { "${it.groupValues[1]} ${it.groupValues[2]}" }.filter { it !in section }.toList()
}

fun sha256Of(f: File): String = MessageDigest.getInstance("SHA-256").digest(f.readBytes()).joinToString("") { "%02x".format(it) }

/** Why the node library [aar] must not be built in, or null (also when there is none: then the app is built without it). */
fun pnLibraryProblem(aar: File, pin: File): String? {
    if (!aar.isFile) return null
    val want = pin.takeIf { it.isFile }?.readLines()?.map { it.trim() }?.firstOrNull { it.isNotEmpty() && !it.startsWith("#") }
        ?.substringBefore(' ')?.lowercase()?.takeIf { Regex("[0-9a-f]{64}").matches(it) }
        ?: return "pn/pn-aar.sha256 holds no SHA-256, so ${aar.name} cannot be checked: it is not built in"
    val got = sha256Of(aar)
    return if (got == want) null else "${aar.name} is not the pinned node library (SHA-256 $got, pinned $want): build it with pn/build-aar.sh from the pinned source, or remove it"
}

// A release for the download page (release plan, step 5) is built with -PerpProduction=true (RC5, RC16). It refuses to
// build without every private value, when a host it talks to or links to is the test site's (erpTestServer, also
// private: the test site's address, compared by host) and with the face models inside. Any other build says "-test"
// after its version, so a file without it went through these checks. The messages name the settings, never values.
val production = providers.gradleProperty("erpProduction").getOrElse("") == "true"

// A test build's own number (agreed with the owner, 21 Dec 2026): -PerpVersionCode=<digits> gives a debug build that
// versionCode and the name "1.0.0-test.<code>", so each test build installs over the one before. The caller computes it
// (100000000 + minutes since 1 Jan 2026 UTC, rule of 17 Dec); the build only checks it. Not set: the fixed 10000 and
// "1.0.0-test". P387 (the owner, 24 Dec 2026): a release that is not a production release takes it too, for the phone
// test: the real build (R8, not debuggable) with its own number, name and icon ([testRelease]). A production release never
// reads it; checkReleaseContents checks name and number of both.
val testVersionCode: Int? = providers.gradleProperty("erpVersionCode").orNull?.let { value ->
    require(Regex("[0-9]{1,10}").matches(value) && value.toLong() in 10001..2100000000) { "erpVersionCode must be digits only, greater than 10000 and at most 2100000000" }
    value.toInt()
}
val testSuffix = if (testVersionCode == null) "-test" else "-test.$testVersionCode"

/** P387: the release file for the phone test: a release with a test build's number, never a production release. */
val testRelease = !production && testVersionCode != null
require(!production || testVersionCode == null) { "erpVersionCode is for test builds only: never together with erpProduction" }

/** A host as an address reader sees it: any letter case, a port, a path or a final dot ignored; null when it has none. */
fun hostOf(address: String): String? = try {
    URI(if ("://" in address) address else "https://$address").host?.lowercase()?.removeSuffix(".")?.ifEmpty { null }
} catch (e: URISyntaxException) { null }

/**
 * Why a production release must not be built with these private values (read through [value], trimmed), or null.
 * Every host the app talks to or links to (erpServer, erpSignInHost, erpAppLinkHost, which is erpServer's when not set)
 * is compared with the test site's hosts. checkProductionGuard runs it over made-up cases.
 */
fun productionProblem(value: (String) -> String, faceModels: String): String? {
    val needed = listOf("erpAppId", "erpServer", "erpClientId", "erpSignInHost", "erpAlertsApp", "erpAlertsKey", "erpAlertsProject", "erpAlertsSender", "erpTestServer")
    val empty = needed.filter { value(it).isEmpty() }
    if (empty.isNotEmpty()) return "A production release needs these private settings, empty now: $empty"
    val hosts = mapOf(
        "erpServer" to hostOf(value("erpServer")),
        "erpSignInHost" to hostOf(value("erpSignInHost")),
        "erpAppLinkHost" to hostOf(value("erpAppLinkHost").ifEmpty { value("erpServer") }),
    )
    // The test site's hosts: its ERP host, and its sign-in host when set (erpTestSignInHost, private and optional).
    val tests = mapOf("erpTestServer" to hostOf(value("erpTestServer"))) +
        (if (value("erpTestSignInHost").isEmpty()) emptyMap() else mapOf("erpTestSignInHost" to hostOf(value("erpTestSignInHost"))))
    val missing = (hosts + tests).filterValues { it == null }.keys
    if (missing.isNotEmpty()) return "A production release needs a host name in these settings: $missing"
    val onTest = hosts.filterValues { it in tests.values }.keys
    if (onTest.isNotEmpty()) return "A production release must not talk to the test site: these settings have its host: $onTest"
    if (faceModels.isNotEmpty()) return "A production release is the regular app: erpFaceModels must not be set"
    // Owner's K11 review (17 Dec 2026): the QR route is for test builds only until the owner decides.
    if (value("erpQrRoute") == "on") return "A production release must not have the QR route on (erpQrRoute) until the owner decides"
    return null
}

if (production) productionProblem({ providers.gradleProperty(it).getOrElse("").trim() }, faceModels)?.let { error(it) }

/**
 * Why this build must not have the QR route on, or null (owner's agent, review of P322, 22 Dec 2026): erpQrRoute=on only
 * in a build whose server is the test site (erpServer's host is erpTestServer's). checkProductionGuard runs it too.
 */
fun qrRouteProblem(value: (String) -> String): String? {
    if (value("erpQrRoute") != "on") return null
    val server = hostOf(value("erpServer"))
    if (server == null || server != hostOf(value("erpTestServer"))) {
        return "The QR route (erpQrRoute=on) is for test builds only: erpServer must be the test site (erpTestServer)"
    }
    // The QR sign-in's key is for erpSignInHost. With erpTestSignInHost set it must be that host; with none set the
    // build cannot tell the sign-in service apart (the test site shares it).
    if (value("erpTestSignInHost").isNotEmpty() && hostOf(value("erpSignInHost")).let { it == null || it != hostOf(value("erpTestSignInHost")) }) {
        return "The QR route (erpQrRoute=on) is for test builds only: erpSignInHost must be the test sign-in host (erpTestSignInHost)"
    }
    return null
}

qrRouteProblem({ providers.gradleProperty(it).getOrElse("").trim() })?.let { error(it) }

/**
 * Why a test build with its own number must not be made, or null (P387; the owner, 24 Dec 2026). Such a build goes to
 * people's phones, so with a server set it also has chat, mail and alerts: one was handed out without them, and Chat and
 * Mail could not open. Its server is the test site's (erpTestServer, compared by host, as for the QR route), never
 * production's, and so is every other address in it: each host is erpTestServer's or stands in erpTestHosts (private: the
 * test site's hosts, spaces or commas between them), so no production address left behind opens production's mail or chat
 * (the owner's agent, 24 Dec 2026). A build without a number (the checks) or without a server needs none. Names settings,
 * never values.
 */
fun testBuildProblem(numbered: Boolean, value: (String) -> String): String? {
    if (!numbered || value("erpServer").isEmpty()) return null
    val empty = listOf(
        "erpAppId", "erpClientId", "erpSignInHost", "erpChatServer", "erpChatIssuer", "erpChatClientId", "erpChatAlertsUrl", "erpChatAlertsApp",
        "erpMailClientId", "erpMailSession", "erpAlertsApp", "erpAlertsKey", "erpAlertsProject", "erpAlertsSender", "erpTestServer", "erpTestHosts",
    ).filter { value(it).isEmpty() }
    if (empty.isNotEmpty()) return "A test build with its own number (erpVersionCode) goes to people's phones and needs these private settings, empty now: $empty"
    val site = hostOf(value("erpTestServer"))
    if (site == null || hostOf(value("erpServer")) != site) return "A test build with its own number (erpVersionCode) is for the test site only: erpServer must be the test site (erpTestServer)"
    val hosts = value("erpTestHosts").split(' ', ',').filter { it.isNotEmpty() }.map(::hostOf).toSet() + site
    val elsewhere = listOf("erpSignInHost", "erpAppLinkHost", "erpChatServer", "erpChatIssuer", "erpChatAlertsUrl", "erpMailSession")
        .filter { hostOf(value(it).ifEmpty { value("erpServer") }).let { host -> host == null || host !in hosts } } // only erpAppLinkHost may be empty here: the server's
    return if (elsewhere.isEmpty()) null else "A test build with its own number (erpVersionCode) is for the test site only: the host in these settings is not one of the test site's (erpTestHosts): $elsewhere"
}

testBuildProblem(testVersionCode != null) { providers.gradleProperty(it).getOrElse("").trim() }?.let { error(it) }

/**
 * Why this build must not be made, or null (P331; the owner, 22 Dec 2026): a build with a server ([server]) sends phone
 * reports, and its notice names whom to ask: a name and a phone number (erpReportsContact, private). A build without a
 * server signs in nowhere and sends none, so it needs none. The message names the setting, never its value.
 */
fun reportsContactProblem(server: String, contact: String): String? = when {
    server.isBlank() -> null
    contact.any { it.isLetter() } && contact.count { it.isDigit() } >= 10 -> null
    else -> "This build sends phone reports, but its notice has nobody to ask. Set erpReportsContact=<name, phone number> (at least 10 digits) in your own gradle.properties (never in this repository, nor on the command line), then build again."
}

// The guard run over made-up values (example.com only), as the production build reads them (trimmed): part of checkAll.
tasks.register("checkProductionGuard") {
    group = "verification"
    description = "Runs the production release guard (RC5) over made-up cases."
    doLast {
        // Addresses written in two parts, so no address appears in the source.
        fun web(rest: String, scheme: String = "https") = scheme + "://" + rest
        val good = mapOf(
            "erpAppId" to "com.example.erp.next", "erpServer" to web("erp.example.com"), "erpClientId" to "client",
            "erpSignInHost" to "sso.example.com", "erpAlertsApp" to "app", "erpAlertsKey" to "key", "erpAlertsProject" to "project",
            "erpAlertsSender" to "1", "erpTestServer" to web("test.example.com"),
        )
        val empty = "needs these private settings"
        val test = "must not talk to the test site"
        val noHost = "needs a host name"
        val cases = listOf(
            Triple("all set", good, null),
            Triple("nothing set", emptyMap(), empty),
            Triple("a value of spaces only", good + ("erpClientId" to "   "), empty),
            Triple("test site in capitals with port and path", good + ("erpTestServer" to web("ERP.EXAMPLE.COM:443/x", "HTTPS")), test),
            Triple("test site with a final dot", good + ("erpTestServer" to web("erp.example.com.")), test),
            Triple("server with a final dot", good + ("erpServer" to web("test.example.com.")), test),
            Triple("sign-in host on the test site", good + ("erpSignInHost" to "TEST.example.com"), test),
            Triple("link host on the test site", good + ("erpAppLinkHost" to "test.example.com"), test),
            Triple("link host set elsewhere", good + ("erpAppLinkHost" to "link.example.com"), null),
            Triple("test site without a host", good + ("erpTestServer" to web("/x")), noHost),
            Triple("test site that is no address", good + ("erpTestServer" to web("")), noHost),
            Triple("sign-in host on the test sign-in host", good + ("erpTestSignInHost" to "SSO.example.com."), test),
            Triple("test sign-in host elsewhere", good + ("erpTestSignInHost" to "test-sso.example.com"), null),
            Triple("test sign-in host without a host", good + ("erpTestSignInHost" to web("/x")), noHost),
            Triple("QR route on", good + ("erpQrRoute" to "on"), "QR route"),
            Triple("QR route off", good + ("erpQrRoute" to "off"), null),
        )
        for ((name, values, want) in cases) {
            val got = productionProblem({ values[it].orEmpty().trim() }, "")
            check(if (want == null) got == null else got?.contains(want) == true) { "Production guard, case \"$name\": wanted ${want ?: "no refusal"}, got ${got ?: "no refusal"}" }
        }
        check(productionProblem({ good[it].orEmpty() }, "models")?.contains("regular app") == true) { "Production guard: face models must be refused" }
        // The QR route: on only in a build whose server is the test site.
        val onTest = mapOf("erpQrRoute" to "on", "erpServer" to web("test.example.com"), "erpTestServer" to web("TEST.example.com:443/x"))
        val qrCases = listOf(
            "on, server is the test site" to (onTest to false),
            "on, server elsewhere" to (onTest + ("erpServer" to web("erp.example.com")) to true),
            "on, no test site set" to (onTest - "erpTestServer" to true),
            "on, no server set" to (onTest - "erpServer" to true),
            "off, server elsewhere" to (onTest + ("erpQrRoute" to "off") + ("erpServer" to web("erp.example.com")) to false),
            "not set, nothing else" to (emptyMap<String, String>() to false),
            "on, sign-in host is the test sign-in host" to (onTest + ("erpSignInHost" to "test-sso.example.com") + ("erpTestSignInHost" to "TEST-SSO.example.com.") to false),
            "on, sign-in host elsewhere" to (onTest + ("erpSignInHost" to "sso.example.com") + ("erpTestSignInHost" to "test-sso.example.com") to true),
            "on, test sign-in host set, no sign-in host" to (onTest + ("erpTestSignInHost" to "test-sso.example.com") to true),
        )
        for ((name, case) in qrCases) {
            val got = qrRouteProblem { case.first[it].orEmpty().trim() }
            check((got != null) == case.second) { "QR route guard, case \"$name\": wanted ${if (case.second) "a refusal" else "no refusal"}, got ${got ?: "no refusal"}" }
        }
        // P387: a numbered test build with a server and an empty chat, mail or alert value is refused, naming the setting only.
        val phoneTest = listOf(
            "erpServer", "erpAppId", "erpClientId", "erpSignInHost", "erpChatServer", "erpChatIssuer", "erpChatClientId", "erpChatAlertsUrl",
            "erpChatAlertsApp", "erpMailClientId", "erpMailSession", "erpAlertsApp", "erpAlertsKey", "erpAlertsProject", "erpAlertsSender", "erpTestServer", "erpTestHosts",
        ).associateWith { "set" }
        check(testBuildProblem(true) { phoneTest[it].orEmpty() } == null) { "Test build guard: complete values are enough" }
        check(testBuildProblem(true) { "" } == null && testBuildProblem(false) { if (it == "erpServer") "set" else "" } == null) { "Test build guard: without a server or a number none is needed" }
        for (left in phoneTest.keys - "erpServer") {
            val got = testBuildProblem(true) { if (it == left) "" else phoneTest[it].orEmpty() }
            check(got != null && got.endsWith("empty now: [$left]")) { "Test build guard: an empty $left must be refused by name" }
        }
        check(testBuildProblem(true) { if (it == "erpServer") "elsewhere" else phoneTest[it].orEmpty() }?.contains("test site only") == true) { "Test build guard: a server that is not the test site must be refused" }
        // Every other address too: one that production has, or none at all, is refused by the setting's name alone.
        val testSite = phoneTest + mapOf(
            "erpServer" to web("test.example.com"), "erpTestServer" to web("TEST.example.com:443/x"), "erpSignInHost" to "test-sso.example.com",
            "erpChatServer" to web("test-chat.example.com"), "erpChatIssuer" to web("test-chat-sso.example.com/a/"), "erpChatAlertsUrl" to web("alerts:5000/b", "http"),
            "erpMailSession" to web("test-mail.example.com/c"), "erpTestHosts" to "test-sso.example.com, Test-Chat.example.com. test-chat-sso.example.com,alerts test-mail.example.com a_b.example.com", // the last is no host (null): an address without one stays refused
        )
        check(testBuildProblem(true) { testSite[it].orEmpty() } == null) { "Test build guard: every address of the test site is accepted" }
        check(testBuildProblem(true) { (testSite + ("erpAppLinkHost" to "test.example.com"))[it].orEmpty() } == null) { "Test build guard: the test site as link host is accepted" }
        for (address in listOf("erpSignInHost", "erpAppLinkHost", "erpChatServer", "erpChatIssuer", "erpChatAlertsUrl", "erpMailSession")) {
            for (bad in listOf("live.example.com", web("live.example.com/test.example.com"), web("x.test.example.com"), web("/x"))) {
                val got = testBuildProblem(true) { (testSite + (address to bad))[it].orEmpty() }
                check(got != null && got.endsWith("(erpTestHosts): [$address]") && "live" !in got) { "Test build guard: $address with a host that is not the test site's must be refused by name" }
            }
        }
        // The reports' contact: needed by every build with a server, by no other; its value is never repeated.
        val server = web("erp.example.com")
        check(reportsContactProblem("", "") == null) { "Reports contact: a build without a server needs none" }
        check(reportsContactProblem(server, "A Person, +00 00000 00000") == null) { "Reports contact: a name and a number are enough" }
        for (contact in listOf("", "  ", "A Person", "+00 00000 00000", "A Person, 12345")) {
            val got = reportsContactProblem(server, contact)
            check(got != null && "erpReportsContact" in got && (contact.isBlank() || contact !in got)) { "Reports contact: an incomplete one must be refused, without repeating it" }
        }
    }
}

/** Copies mobile-native/THIRD-PARTY-NOTICES.md into a generated assets folder: the app shows it under More → Licences. */
abstract class CopyNotices : DefaultTask() {
    @get:InputFile
    abstract val notices: RegularFileProperty

    @get:OutputDirectory
    abstract val outputDir: DirectoryProperty

    @TaskAction
    fun copy() {
        val dir = outputDir.get().asFile
        dir.deleteRecursively()
        dir.mkdirs()
        notices.get().asFile.copyTo(File(dir, "THIRD-PARTY-NOTICES.md"))
    }
}

val copyNotices = tasks.register<CopyNotices>("copyNotices") {
    notices.set(rootProject.file("THIRD-PARTY-NOTICES.md"))
    outputDir.set(layout.buildDirectory.dir("generated/notices"))
}
androidComponents { onVariants { variant -> variant.sources.assets?.addGeneratedSourceDirectory(copyNotices, CopyNotices::outputDir) } }

android {
    namespace = "com.example.erp.app"
    compileSdk = 37
    defaultConfig {
        // Neutral default; a deployment sets its own ID in its private gradle.properties (erpAppId=...).
        applicationId = providers.gradleProperty("erpAppId").getOrElse("com.example.erp.next")
        minSdk = 28 // Android 9
        // Phones only (64-bit and older 32-bit ones): the face finder's engine is about 15 MB for each kind, and no
        // phone runs the computer kinds (x86); the screen tests run on the computer without it.
        ndk { abiFilters += if (faceModels.isEmpty()) setOf("arm64-v8a", "armeabi-v7a") else setOf("arm64-v8a") }
        targetSdk = 36
        // Release plan section 1: MAJOR.MINOR.PATCH, digits only (the server compares number.number.number), and
        // versionCode = MAJOR*10000 + MINOR*100 + PATCH, never reused, never lowered (Android refuses a lower one
        // without an uninstall, which loses unsent work): a way back is a new, higher version with the old code.
        // checkReleaseContents checks that the two agree.
        versionCode = 10000
        versionName = "1.0.0"
        // The one server this build talks to. Set privately (erpServer=... in the user's own gradle.properties),
        // never in this repository. Empty: the build reaches no server.
        val server = providers.gradleProperty("erpServer").getOrElse("")
        require(server.isEmpty() || Regex("https://[A-Za-z0-9-]+(\\.[A-Za-z0-9-]+)*(:\\d{1,5})?").matches(server)) { "erpServer must be https, a host (no empty part, no final dot) and nothing else" }
        buildConfigField("String", "SERVER", "\"$server\"")
        // The app's name as people see it (launcher, Welcome, sign-up approval). Set privately (erpAppName=... in the
        // user's own gradle.properties), never in this repository: it is the company's name. Not set: the neutral "ERP".
        val appName = providers.gradleProperty("erpAppName").getOrElse("").trim()
        require(Regex("[\\p{L}\\p{N} .-]{0,40}").matches(appName)) { "erpAppName may hold letters, digits, spaces, dots and dashes only, at most 40" }
        resValue("string", "app_name", appName.ifEmpty { "ERP" })
        buildConfigField("String", "APP_NAME", "\"$appName\"")
        // P331: whom the reports' notice names (a name and a phone number). Set privately (erpReportsContact=... in the
        // user's own gradle.properties), never in this repository. Empty: a build without a server, which shows no notice.
        val reportsContact = providers.gradleProperty("erpReportsContact").getOrElse("").trim()
        require(Regex("[\\p{L}\\p{N} .,()+-]{0,80}").matches(reportsContact)) { "erpReportsContact may hold letters, digits, spaces and . , ( ) + - only, at most 80" }
        buildConfigField("String", "REPORTS_CONTACT", "\"$reportsContact\"")
        // Sign-in: the server's public client ID for this app, and the https App Link through which the browser
        // hands the person back (its host and path, as registered on the server for that client). Set privately like
        // the server address (erpClientId, erpAppLinkHost, erpAppLinkPath), never in this repository. Without a
        // client ID the build signs in nowhere. The link's host is the server's own unless set otherwise.
        val client = providers.gradleProperty("erpClientId").getOrElse("")
        require(Regex("[A-Za-z0-9_-]*").matches(client)) { "erpClientId holds a character that does not belong in it" }
        buildConfigField("String", "CLIENT_ID", "\"$client\"")
        val linkHost = providers.gradleProperty("erpAppLinkHost").getOrElse(server.removePrefix("https://").substringBefore(":").ifEmpty { "app.invalid" })
        require(Regex("[a-z0-9]([a-z0-9.-]*[a-z0-9])?").matches(linkHost)) { "erpAppLinkHost must be a host name in small letters and nothing else" }
        // The return path is `/signed-in` (the owner, #225, 1 Dec 2026, contract 64089e43b406: `/app/signed-in` is refused once
        // the test site runs that deploy). The App Link filter in the manifest takes the same value (appLinkPath).
        val linkPath = providers.gradleProperty("erpAppLinkPath").getOrElse("/signed-in")
        require(Regex("(/[A-Za-z0-9._-]+)+").matches(linkPath)) { "erpAppLinkPath must be a plain path" }
        buildConfigField("String", "APP_LINK_HOST", "\"$linkHost\"")
        buildConfigField("String", "APP_LINK_PATH", "\"$linkPath\"")
        // The chat sign-in's return (the owner, C2, 6 Dec 2026), as registered for its client: an https address on the same host,
        // path `/chat-signed-in` by default. The app reads it inside its own round; no link opens the app for it (P392).
        val chatLinkPath = providers.gradleProperty("erpChatLinkPath").getOrElse("/chat-signed-in")
        require(Regex("(/[A-Za-z0-9._-]+)+").matches(chatLinkPath) && chatLinkPath != linkPath) { "erpChatLinkPath must be a plain path of its own" }
        buildConfigField("String", "CHAT_LINK_PATH", "\"$chatLinkPath\"")
        // The chat server, the chat sign-in service (its issuer) and this app's public client ID there. Set privately
        // (erpChatServer, erpChatIssuer, erpChatClientId), never in this repository. Any of them empty: chat stays shut
        // (the Chat place says "Open this on the web for now.").
        for ((field, property) in listOf("CHAT_SERVER" to "erpChatServer", "CHAT_ISSUER" to "erpChatIssuer")) {
            val value = providers.gradleProperty(property).getOrElse("")
            require(value.isEmpty() || Regex("https://[A-Za-z0-9.-]+(:\\d{1,5})?(/[A-Za-z0-9._~/-]*)?").matches(value)) { "$property must be https, a host and at most a plain path" }
            buildConfigField("String", field, "\"$value\"")
        }
        val chatClient = providers.gradleProperty("erpChatClientId").getOrElse("")
        require(Regex("[A-Za-z0-9_-]*").matches(chatClient)) { "erpChatClientId holds a character that does not belong in it" }
        buildConfigField("String", "CHAT_CLIENT_ID", "\"$chatClient\"")
        // P73, chat phase 4: the alert gateway the chat server sends this phone's alerts to, and this app's ID there. Set
        // privately (erpChatAlertsUrl, erpChatAlertsApp), never in this repository. The chat server calls that address, the
        // phone never does, so it may be plain http inside the chat stack. Either of them empty: no chat alerts.
        val chatAlertsUrl = providers.gradleProperty("erpChatAlertsUrl").getOrElse("")
        require(chatAlertsUrl.isEmpty() || Regex("https?://[A-Za-z0-9.-]+(:\\d{1,5})?/_matrix/push/v1/notify").matches(chatAlertsUrl)) { "erpChatAlertsUrl must be a host and the path /_matrix/push/v1/notify" }
        buildConfigField("String", "CHAT_ALERTS_URL", "\"$chatAlertsUrl\"")
        val chatAlertsApp = providers.gradleProperty("erpChatAlertsApp").getOrElse("")
        require(chatAlertsApp.length <= 64 && Regex("([A-Za-z][A-Za-z0-9_]*(\\.[A-Za-z][A-Za-z0-9_]*)+)?").matches(chatAlertsApp)) { "erpChatAlertsApp must be an app ID such as com.example.app" }
        buildConfigField("String", "CHAT_ALERTS_APP", "\"$chatAlertsApp\"")
        // The app's own sign-in key (P82): the one relying party its keys are for, this deployment's sign-in host. Set
        // privately (erpSignInHost), never in this repository. Empty: no sign-in key is made or used.
        val signInHost = providers.gradleProperty("erpSignInHost").getOrElse("")
        // The same rule as the relying-party check (core WebAuthn.rpIdOk): labels of 1 to 63 small letters, digits and
        // hyphens, no hyphen at either end, at least one dot, a letter in the last label, at most 253 characters.
        require(signInHost.length <= 253 && Regex("(([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?\\.)+(?=[a-z0-9-]*[a-z])[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?)?").matches(signInHost)) {
            "erpSignInHost must be empty or the sign-in host name in small letters, and nothing else"
        }
        buildConfigField("String", "SIGN_IN_HOST", "\"$signInHost\"")
        // The own QR route ("Sign in on a computer", owner's K11 review, 17 Dec 2026): off in every build unless this
        // build is made with -PerpQrRoute=on (a test build only, until the owner decides for production).
        val qrRoute = providers.gradleProperty("erpQrRoute").getOrElse("off")
        require(qrRoute == "on" || qrRoute == "off") { "erpQrRoute must be on or off" }
        buildConfigField("boolean", "QR_ROUTE", (qrRoute == "on").toString())
        manifestPlaceholders["appLinkHost"] = linkHost
        manifestPlaceholders["appLinkPath"] = linkPath
        // Mail (b61; plan #226): the mail sign-in's return, an https address on the same host, `/mail-signed-in` by
        // default, read inside the app too (P392); the webmail's own client at the sign-in service (erpMailClientId) and the JMAP session address
        // (erpMailSession), both set privately, never in this repository. Either empty: Mail says "Open this on the web for now."
        val mailLinkPath = providers.gradleProperty("erpMailLinkPath").getOrElse("/mail-signed-in")
        require(Regex("(/[A-Za-z0-9._-]+)+").matches(mailLinkPath) && mailLinkPath != linkPath && mailLinkPath != chatLinkPath && mailLinkPath != "/erp-mobile-invite") { "erpMailLinkPath must be a plain path of its own" }
        buildConfigField("String", "MAIL_LINK_PATH", "\"$mailLinkPath\"")
        val mailClient = providers.gradleProperty("erpMailClientId").getOrElse("")
        require(Regex("[A-Za-z0-9_-]*").matches(mailClient)) { "erpMailClientId holds a character that does not belong in it" }
        buildConfigField("String", "MAIL_CLIENT_ID", "\"$mailClient\"")
        val mailSession = providers.gradleProperty("erpMailSession").getOrElse("")
        require(mailSession.isEmpty() || Regex("https://[A-Za-z0-9.-]+(:[0-9]{1,5})?(/[A-Za-z0-9._~/-]*)?").matches(mailSession)) { "erpMailSession must be https, a host and at most a plain path" }
        buildConfigField("String", "MAIL_SESSION", "\"$mailSession\"")
        // P387: whether this build shows the real Chat and Mail: a test build and the phone test's release ([testRelease]),
        // never a production release, nor a release without a number.
        buildConfigField("boolean", "CHAT_AND_MAIL", "false")
        // Alerts: the four values Google's messaging needs to know this app. Set privately like the server address
        // (erpAlertsApp, erpAlertsKey, erpAlertsProject, erpAlertsSender), never in this repository; there is no
        // settings file in the project and no build plug-in for it. Empty: the build receives no alerts.
        for ((field, property) in listOf("ALERTS_APP" to "erpAlertsApp", "ALERTS_KEY" to "erpAlertsKey", "ALERTS_PROJECT" to "erpAlertsProject", "ALERTS_SENDER" to "erpAlertsSender")) {
            val value = providers.gradleProperty(property).getOrElse("")
            require(Regex("[A-Za-z0-9:_.-]*").matches(value)) { "$property holds a character that does not belong in it" }
            buildConfigField("String", field, "\"$value\"")
        }
    }
    buildTypes {
        debug {
            versionNameSuffix = testSuffix
            buildConfigField("boolean", "CHAT_AND_MAIL", "true")
            val name = defaultConfig.versionName + versionNameSuffix
            require(name.length <= 40 && Regex("[0-9A-Za-z.+-]+").matches(name)) { "The test version name must be letters, digits, dots, plus and minus, at most 40" }
        }
        // The real build. The test material lives in src/debug and is not in it (production plan, piece 1).
        release {
            // Unsigned (RC1): the key holder signs it with apksigner and the file comes back for checkSignedApk.
            signingConfig = null
            // R8 shrinks code and resources but renames nothing (RC2; proguard-rules.pro).
            isMinifyEnabled = true
            isShrinkResources = true
            proguardFiles(getDefaultProguardFile("proguard-android-optimize.txt"), "proguard-rules.pro")
            if (!production) versionNameSuffix = testSuffix
            // P387: nobody takes the phone test's app for the real one: "TEST" in its name and on its icon.
            if (testRelease) {
                val testName = providers.gradleProperty("erpAppName").getOrElse("").trim().ifEmpty { "ERP" } + " TEST"
                resValue("string", "app_name", testName)
                buildConfigField("String", "APP_NAME", "\"$testName\"")
                buildConfigField("boolean", "CHAT_AND_MAIL", "true")
            }
        }
    }
    if (testRelease) sourceSets["release"].res.srcDir("src/testRelease/res") // the icon with TEST under the key
    if (faceModels.isNotEmpty()) sourceSets["main"].assets.srcDir(faceModels)
    // The real binding only with the library (PnBinding.kt in src/pn); without it the empty one (src/nopn).
    sourceSets["main"].kotlin.srcDir(if (pnInBuild) "src/pn/kotlin" else "src/nopn/kotlin")
    // Chat's library is for 64-bit ARM only (plan, Q4: 32-bit phones are left out first; core ChatConnect.ABI): its
    // 32-bit part (35 MB) is not packed, so a 32-bit phone has no chat engine and its Chat place says so.
    packaging { jniLibs { excludes += setOf("lib/armeabi-v7a/libmatrix_sdk_ffi.so", "lib/armeabi-v7a/libjnidispatch.so") } }
    // The models are read straight from the APK: never squeezed.
    androidResources {
        noCompress += listOf("task", "onnx", "bin", "tflite")
        // P324: one liveness format in the APK. The app runs MiniFASNet as float32 LiteRT (Trial.kt FAS_MODELS); the
        // .onnx pair in the models folder (the server's, and the source of our .tflite) stays out (about 3.4 MB).
        // Setting any pattern replaces AGP's defaults, so they are repeated first.
        ignoreAssetsPatterns += listOf("!.svn", "!.git", "!.ds_store", "!*.scc", ".*", "<dir>_*", "!CVS", "!thumbs.db",
            "!picasa.ini", "!*~", "!MiniFASNetV2.onnx", "!MiniFASNetV1SE.onnx")
    }
    buildFeatures {
        compose = true
        buildConfig = true
        resValues = true // app_name from the private erpAppName
    }
    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
    testOptions {
        // Screen tests run on the computer (Robolectric), with the app's real resources.
        unitTests {
            isIncludeAndroidResources = true
            // The face rules' test (RulesTest) reads the strangers from a models folder: -PerpFaceModelsForTests=<folder>
            // (P309) gives it to the tests only, so the app under test stays the regular one; a field build's
            // erpFaceModels is used when it is not set. Neither set: the run on the real strangers is skipped,
            // and says so (allowed-skips.txt); the same cases on made-up strangers always run.
            all {
                val faceModelsForTests = providers.gradleProperty("erpFaceModelsForTests").getOrElse(faceModels)
                it.systemProperty("erpFaceModelsForTests", faceModelsForTests)
                // P312's build cache keys tests on the folder's path only: strangers.bin (the one file RulesTest reads; its pin is
                // in the app's source) is an input, so a changed file reruns the test instead of reusing a cached pass. The big
                // model files are not inputs: hashing about 500 MB on every run would cost more than the cache saves.
                if (faceModelsForTests.isNotEmpty()) {
                    it.inputs.file("$faceModelsForTests/strangers.bin").optional().withPathSensitivity(PathSensitivity.NONE).withPropertyName("faceStrangers")
                }
                // P312: screen tests in parallel test JVMs, sized per machine (erpTestForks in the machine's own
                // gradle.properties, by its memory and cores); 1 when not set, as before.
                it.maxParallelForks = providers.gradleProperty("erpTestForks").getOrElse("1").toInt()
                if (robolectricJars.isNotEmpty()) {
                    it.systemProperty("robolectric.offline", "true")
                    it.systemProperty("robolectric.dependency.dir", robolectricJars)
                    it.inputs.file(robolectricPins)
                    it.doFirst {
                        val pinned = robolectricPins.readLines().map { line -> line.trim() }.filter { line -> line.isNotEmpty() && !line.startsWith("#") }
                        // A jar in the folder without a pin would be one Robolectric could take unchecked: stop.
                        val unpinned = File(robolectricJars).listFiles { f -> f.name.startsWith("android-all") && f.name.endsWith(".jar") }.orEmpty().map { f -> f.name }
                            .filter { jar -> pinned.none { line -> line.endsWith(" $jar") } }
                        check(unpinned.isEmpty()) { "Robolectric jars in $robolectricJars without a pin in gradle/robolectric-jars.sha256: $unpinned" }
                        pinned.forEach { line ->
                            val (want, name) = line.split(Regex("\\s+"), limit = 2)
                            val jar = File(robolectricJars, name)
                            check(jar.isFile) { "Robolectric jar $name is not in $robolectricJars (erpRobolectricJars; place-robolectric-jars.sh fills it)" }
                            // Streamed: the jars are 100-200 MB each.
                            val digest = MessageDigest.getInstance("SHA-256")
                            jar.inputStream().buffered().use { input ->
                                val buffer = ByteArray(1 shl 16)
                                while (true) { val n = input.read(buffer); if (n < 0) break; digest.update(buffer, 0, n) }
                            }
                            check(digest.digest().joinToString("") { b -> "%02x".format(b) } == want) { "Robolectric jar $name does not match its pinned SHA-256 (gradle/robolectric-jars.sha256)" }
                        }
                    }
                } else {
                    it.doFirst { logger.lifecycle("Robolectric jars: erpRobolectricJars is not set on this machine, so Robolectric downloads them itself, unchecked by our pins.") }
                }
            }
        }
    }
    lint {
        // One narrow exception, for the test builds' OpenCV only (lint.xml); the 16 KB check stays on for the rest.
        lintConfig = file("lint.xml")
        abortOnError = true
        warningsAsErrors = true
        // Version nags are handled by the dependency review, not by lint.
        disable += setOf("GradleDependency", "NewerVersionAvailable", "AndroidGradlePluginVersion", "OldTargetApi")
        // The app is for phones only (see abiFilters): no Chromebook build.
        disable += "ChromeOsAbiSupport"
        // P298: Timber arrives only inside MapLibre; our code logs with android.util.Log as before.
        disable += "LogNotTimber"
    }
}

dependencies {
    implementation(project(":core"))
    implementation(platform("androidx.compose:compose-bom:2026.09.00"))
    implementation("androidx.compose.ui:ui")
    implementation("androidx.compose.material3:material3")
    implementation("androidx.compose.material3:material3-adaptive-navigation-suite")
    implementation("androidx.activity:activity-compose:1.12.4")
    implementation("androidx.biometric:biometric:1.1.0")
    // Alerts when the app is closed. The messaging part only: no analytics, no crash reports, no advertising ID.
    implementation("com.google.firebase:firebase-messaging:26.0.2")
    // P288: the phone's own geofencing (entered / left the person's own site circle, nothing else); Android Software
    // Development Kit License; its manifest adds no permission and no component; OSV and GitHub advisories: none (17 Dec 2026).
    implementation("com.google.android.gms:play-services-location:21.4.0")
    // The in-app camera and the face finder for good photos (face plan, piece F-1): the same versions the face trial
    // ran on the Samsung; Apache-2.0; OSV: no advisories (30 Nov 2026). The recognition models come with the face
    // add-on (erpFaceModels), never in this repository. MediaPipe sends usage statistics to Google with no switch
    // (tasks-core 1.2.3's TaskRunner): blocked in the manifest and the network security config (MD, 30 Nov 2026).
    implementation("androidx.camera:camera-camera2:1.5.3")
    implementation("androidx.camera:camera-lifecycle:1.5.3")
    implementation("androidx.camera:camera-view:1.5.3")
    implementation("com.google.mediapipe:tasks-vision:1.2.3")
    // ONNX Runtime runs AuraFace and Kokoro's voice; the same version the trial ran on the Samsung; MIT.
    implementation("com.microsoft.onnxruntime:onnxruntime-android:1.32.0")
    // OpenCV is out of the app (MD, 1 Dec 2026: "1 a"): every step it did is in Kotlin, proven equal first
    // (FaceImageTest). Test builds keep it, only for the comparison page that runs the old steps beside the new ones on a
    // phone; a release has none (checkReleaseContents).
    debugImplementation("org.opencv:opencv:5.0.0")
    // MiniFASNet (the photo-or-screen check) in float32 LiteRT (MD, 1 Dec 2026: "2 a"): the 1.x line, whose only
    // dependency is its own litert-api; the 2.x line pulls Play services' model delivery. Apache-2.0; OSV: none
    // (1 Dec 2026); no manifest parts, no permissions, its bundled runtime only (never the Play services one).
    implementation("com.google.ai.edge.litert:litert:1.4.2")
    // The own QR route's code reader (P82; MD, 5 Dec 2026: ZXing on the app's own CameraX, cleanup 2.66 (a)): ZXing's
    // core only, read for QR codes only. Apache-2.0; no dependencies (its POM names only JUnit, for its own tests);
    // OSV and GitHub advisories: none (5 Dec 2026). Never ZXing's Android wrapper, ML Kit or Play services.
    implementation("com.google.zxing:core:3.5.4")
    // Chat (MD, 8 Dec 2026: 26.11.17 now, with the uniffi workaround, cleanup row 2.85): matrix-rust-sdk's Kotlin
    // bindings, Apache-2.0, with JNA 5.18.1 (taken under Apache-2.0). Vetted in the chat library vetting plan (V1-V8;
    // SHA-256 in verification-metadata.xml). Only MatrixChat.kt may use it (a repository test), every call there
    // through `held`. Its own TLS trusts only the four bundled roots (ChatTrust); Sentry is never given a DSN.
    implementation("org.matrix.rustcomponents:sdk-android:26.11.17")
    // The fence map (b144, coordinator 19 Dec 2026: MapLibre, never Google's maps): MapLibre Native's OpenGL ES build
    // (the default android-sdk is the Vulkan build and requires Vulkan). BSD-2-Clause, Maven Central, 13.8.0 (Dec 2026):
    // AAR 15.9 MB, arm64 libmaplibre.so 11 MB with 16 KB-aligned LOAD segments; brings geojson and turf 6.0.1 (Apache-2.0),
    // gestures 0.0.4 (BSD-2), OkHttp 4.12.0, Timber 5.0.1, okio 3.6.0. OSV: no advisories (19 Dec 2026). Only
    // MapLibreFenceMap.kt uses it, on a style with local sources only (the site's file and our own shapes), so its own
    // network stack is never used; its Wi-Fi permission is removed in the manifest. SHA-256 in verification-metadata.xml.
    implementation("org.maplibre.gl:android-sdk-opengl:13.8.0")
    // MediaPipe brings older helpers with known advisories: the fixed versions are used instead (MD, 30 Nov 2026;
    // OSV: none for these). protobuf-javalite 4.26.1 (GHSA-735f-pc8j-v9w8), guava 27.0.1 (GHSA-5mg8-w23w-74h3,
    // GHSA-7g45-4rm6-3mm3, GHSA-xxph-c9ww-hj94).
    constraints {
        implementation("com.google.protobuf:protobuf-javalite:4.28.2") { because("GHSA-735f-pc8j-v9w8 is fixed in 4.28.2") }
        implementation("com.google.guava:guava:33.7.2-android") { because("GHSA-xxph-c9ww-hj94 is fixed in 33.7.2") }
        // The fingerprint library brings fragment 1.2.5, whose FragmentActivity refuses the request codes of the
        // Activity Result API: every permission question crashed the app (camera, location; Samsung, 30 Nov 2026).
        implementation("androidx.fragment:fragment:1.8.9") { because("fragment 1.3+ accepts the Activity Result API's request codes") }
    }
    // b98: the node library, only when present and pinned (checkPnLibrary); see pnAar above.
    if (pnInBuild) implementation(files(pnAar))
    testImplementation("junit:junit:4.13.2")
    testImplementation("org.robolectric:robolectric:4.18")
    testImplementation("androidx.compose.ui:ui-test-junit4")
    debugImplementation("androidx.compose.ui:ui-test-manifest")
}

// b98: the node library's check, run before every build (preBuild). First over made-up files, so a check that lets a
// changed library through stops here too; then over the real one, if there is one.
val checkPnLibrary = tasks.register("checkPnLibrary") {
    group = "verification"
    description = "Refuses a node library (pn/out/pn.aar) whose SHA-256 is not the one in pn/pn-aar.sha256."
    val aar = pnAar
    val ship = pnInBuild
    val pin = rootProject.file("pn/pn-aar.sha256")
    val dir = temporaryDir
    doLast {
        val lib = File(dir, "made-up.aar").apply { writeBytes(byteArrayOf(1, 2, 3)) }
        val right = File(dir, "right.sha256").apply { writeText("# made-up\n${sha256Of(lib)}  made-up.aar\n") }
        val wrong = File(dir, "wrong.sha256").apply { writeText("${"0".repeat(64)}  made-up.aar\n") }
        check(pnLibraryProblem(lib, right) == null) { "checkPnLibrary refuses the pinned library" }
        check(pnLibraryProblem(lib, wrong)?.contains("not the pinned") == true) { "checkPnLibrary lets a changed library through" }
        check(pnLibraryProblem(lib, File(dir, "absent.sha256")) != null) { "checkPnLibrary lets a library without a pin through" }
        check(pnLibraryProblem(File(dir, "absent.aar"), wrong) == null) { "checkPnLibrary refuses a build without the library" }
        // The notices' check of checkReleaseContents, over made-up text.
        val mod = "module example.com/x\n\ngo 1.27\n\nrequire a.example/b v1.2.3\n\nrequire (\n\tc.example/d/e v0.0.0-2024-abc // indirect\n)\n"
        check(pnNoticesMissing(mod, "x\n### 7. a.example/b v1.2.3\n## 7. Node\na.example/b v1.2.3, c.example/d/e v0.0.0-2024-abc").isEmpty()) { "the node library's notices check refuses complete notices" }
        check(pnNoticesMissing(mod, "## 6. x\na.example/b v1.2.3\n### 7. a.example/b v1.2.3\n## 7. Node\nc.example/d/e v0.0.0-2024-abc") == listOf("a.example/b v1.2.3")) { "the node library's notices check misses a module" }
        if (ship) pnLibraryProblem(aar, pin)?.let { throw GradleException(it) }
    }
}
tasks.named("preBuild") { dependsOn(checkPnLibrary) }

// A production build (a release that reaches a server) carries the app's own name: without erpAppName it stops here.
gradle.taskGraph.whenReady {
    val release = allTasks.any { it.project == project && Regex("(assemble|bundle|package)Release").matches(it.name) }
    val production = release && providers.gradleProperty("erpServer").getOrElse("").isNotEmpty()
    if (production && providers.gradleProperty("erpAppName").getOrElse("").isBlank()) {
        throw GradleException("This production build has no app name. Set erpAppName=<the app's name> in your own gradle.properties (never in this repository), then build again.")
    }
    // P331: an app that is really made (test builds too), not the unit tests alone.
    if (allTasks.any { it.project == project && Regex("(assemble|bundle|package)(Debug|Release)").matches(it.name) }) {
        // P387: a numbered app goes to people's phones: without a server it reaches nothing (all private settings forgotten).
        if (testVersionCode != null && providers.gradleProperty("erpServer").getOrElse("").isEmpty()) throw GradleException("A test build with its own number needs erpServer, empty now")
        reportsContactProblem(providers.gradleProperty("erpServer").getOrElse(""), providers.gradleProperty("erpReportsContact").getOrElse(""))?.let { throw GradleException(it) }
    }
}

// A release APK must hold none of the test material: the stand-ins, the made-up data, the face trial page, the
// comparison page, the invitation key page (b102) and OpenCV; and its 64-bit libraries must suit 16 KB memory pages. R8 renames nothing in a release
// (proguard-rules.pro), so the class names in the dex files are the source's; with renaming this needs mapping.txt.
val releaseApks = layout.buildDirectory.dir("outputs/apk/release")
// The release variant's merged manifest (the app's and every library's) and its version, as the APK gets them.
val releaseManifest = objects.fileProperty()
val releaseVersionName = objects.property(String::class.java)
val releaseVersionCode = objects.property(Int::class.java)
// The test build's number (erpVersionCode), on debug and on the phone test's release; never on a production release.
androidComponents {
    onVariants { variant -> if (variant.buildType == "debug" || testRelease) testVersionCode?.let { code -> variant.outputs.forEach { it.versionCode.set(code) } } }
}
androidComponents {
    onVariants(selector().withBuildType("release")) { variant ->
        releaseManifest.set(variant.artifacts.get(com.android.build.api.artifact.SingleArtifact.MERGED_MANIFEST))
        releaseVersionName.set(variant.outputs.single().versionName)
        releaseVersionCode.set(variant.outputs.single().versionCode)
    }
}

// Google Play Protect blocks installing an app from a web page once its manifest declares any of these, also when a library brings it in.
val blockedByPlayProtect = setOf("RECEIVE_SMS", "READ_SMS", "SEND_SMS", "RECEIVE_MMS", "RECEIVE_WAP_PUSH", "BIND_NOTIFICATION_LISTENER_SERVICE", "BIND_ACCESSIBILITY_SERVICE")
    .map { "android.permission.$it" } + listOf("android.service.notification.NotificationListenerService", "android.accessibilityservice.AccessibilityService")
androidComponents {
    onVariants { variant ->
        val name = variant.name.replaceFirstChar(Char::uppercase)
        val merged = variant.artifacts.get(com.android.build.api.artifact.SingleArtifact.MERGED_MANIFEST)
        val check = tasks.register("check${name}InstallsFromTheWeb") {
            group = "verification"
            description = "Checks the merged manifest of the ${variant.name} build: nothing that Play Protect blocks."
            inputs.file(merged)
            doLast {
                val all = javax.xml.parsers.DocumentBuilderFactory.newInstance().newDocumentBuilder().parse(merged.get().asFile).getElementsByTagName("*")
                val found = (0 until all.length).map { all.item(it) as org.w3c.dom.Element }
                    .flatMap { listOf(it.getAttribute("android:name"), it.getAttribute("android:permission")) }.filter { it in blockedByPlayProtect }.toSortedSet()
                check(found.isEmpty()) { "Play Protect would block installing this ${variant.name} build from a web page: $found" }
            }
        }
        // Before the task that writes the APK and the one that writes the bundle, so neither file is made without it.
        tasks.matching { it.name == "package$name" || it.name == "package${name}Bundle" }.configureEach { dependsOn(check) }
    }
}

/** Where a zip file's end record starts. */
fun zipEnd(bytes: ByteArray, b: ByteBuffer): Int = (bytes.size - 22 downTo maxOf(0, bytes.size - 65557)).first { b.getInt(it) == 0x06054b50 }

/** Where each entry's data starts in a zip file, read from its central directory; null for a compressed entry. */
fun storedOffsets(file: File): Map<String, Long?> {
    val bytes = file.readBytes()
    val b = ByteBuffer.wrap(bytes).order(ByteOrder.LITTLE_ENDIAN)
    val end = zipEnd(bytes, b)
    var at = b.getInt(end + 16).toLong() and 0xFFFFFFFFL
    val out = LinkedHashMap<String, Long?>()
    repeat(b.getShort(end + 10).toInt() and 0xFFFF) {
        val p = at.toInt()
        check(b.getInt(p) == 0x02014b50) { "not a zip central directory entry at $p" }
        val method = b.getShort(p + 10).toInt()
        val nameLength = b.getShort(p + 28).toInt() and 0xFFFF
        val extra = b.getShort(p + 30).toInt() and 0xFFFF
        val comment = b.getShort(p + 32).toInt() and 0xFFFF
        val local = (b.getInt(p + 42).toLong() and 0xFFFFFFFFL).toInt()
        val name = String(bytes, p + 46, nameLength, Charsets.UTF_8)
        val data = local + 30L + (b.getShort(local + 26).toInt() and 0xFFFF) + (b.getShort(local + 28).toInt() and 0xFFFF)
        out[name] = if (method == 0) data else null
        at += 46L + nameLength + extra + comment
    }
    return out
}

/** apksigner's signature (scheme v2 and later): the APK Signing Block right before the central directory. */
fun hasSigningBlock(file: File): Boolean {
    val bytes = file.readBytes()
    val b = ByteBuffer.wrap(bytes).order(ByteOrder.LITTLE_ENDIAN)
    val directory = b.getInt(zipEnd(bytes, b) + 16)
    return directory >= 16 && String(bytes, directory - 16, 16, Charsets.ISO_8859_1) == "APK Sig Block 42"
}

/** A jar signature (scheme v1): its files in META-INF. */
fun hasJarSignature(file: File): Boolean = ZipFile(file).use { zip ->
    zip.entries().asSequence().any { Regex("""META-INF/[^/]+\.(SF|RSA|DSA|EC)""").matches(it.name) }
}

/**
 * What every release APK must pass, before and after signing: no test material, the repository's notices, every Java
 * class the native engines look up by name still inside after R8, and 64-bit libraries for 16 KB memory pages.
 */
fun checkApk(apk: File, notices: File) {
    ZipFile(apk).use { zip ->
        val dex = zip.entries().asSequence().filter { it.name.endsWith(".dex") }
            .joinToString("") { zip.getInputStream(it).readBytes().toString(Charsets.ISO_8859_1) }
        // Class names only (Lpackage/Name;): a real setting may be called "standIn" and is false in a real build.
        val found = Regex("""L[\w/$]*(StandIn|Pretend|PreviewKt|FaceTestPage|FasCompare|FasSynthetic|ImageCompare|AuraCompare|InvitedKey)[\w$]*;""").findAll(dex).map { it.value }.toSet() +
            // b102: the administrator's-invitation path (its screen and the desk's step only it calls) is test builds' only.
            listOf("madeUpTraces", "testInvitation", "Lorg/opencv/").filter { it in dex }
        check(found.isEmpty()) { "Test material inside the release APK: $found" }
        // The licences the app shows (More → Licences) are inside, and are the repository's file as it is.
        val entry = zip.getEntry("assets/THIRD-PARTY-NOTICES.md") ?: error("The open-source notices are not inside the release APK")
        check(zip.getInputStream(entry).readBytes().contentEquals(notices.readBytes())) { "The notices inside the release APK are not the repository's" }
        // OpenCV only in test builds (its comparison page), and every 64-bit engine aligned for 16 KB memory pages: each
        // loadable segment of each arm64 library starts on a 16 KB boundary (ELF p_align), as Android 15+ phones need.
        val libs = zip.entries().asSequence().filter { it.name.startsWith("lib/") && it.name.endsWith(".so") }.toList()
        check(libs.none { "opencv" in it.name }) { "OpenCV inside the release APK: ${libs.filter { "opencv" in it.name }.map { it.name }}" }
        val arm64 = libs.filter { it.name.startsWith("lib/arm64-v8a/") }.associate { it.name to zip.getInputStream(it).readBytes() }
        val unaligned = arm64.filter { (_, bytes) ->
            val b = ByteBuffer.wrap(bytes).order(ByteOrder.LITTLE_ENDIAN)
            // An ELF file of 64 bits, little-endian, or it is refused as unaligned.
            if (b.capacity() < 64 || b.getInt(0) != 0x464c457f || b.get(4).toInt() != 2 || b.get(5).toInt() != 1) return@filter true
            val phoff = b.getLong(0x20).toInt()
            val size = b.getShort(0x36).toInt()
            (0 until b.getShort(0x38).toInt()).any { i -> b.getInt(phoff + i * size) == 1 && b.getLong(phoff + i * size + 0x30) < 16384 }
        }.keys
        check(unaligned.isEmpty()) { "Libraries not aligned for 16 KB pages: $unaligned" }
        // The engines' native code finds Java classes by name (JNI), which R8 cannot see: every such class it names is
        // still in the dex files (a missing one is a crash on the phone; proguard-rules.pro keeps them).
        val families = listOf("ai/onnxruntime", "com/google/mediapipe", "org/tensorflow/lite", "com/sun/jna", "org/maplibre")
        val named = arm64.values.flatMap { bytes ->
            // A class name: packages in small letters, the class with a capital; never a source file's path (.cc, .h).
            Regex("(${families.joinToString("|")})" + """(/[a-z_][a-z0-9_]*)*/[A-Z][\w$]*(?![\w$./])""").findAll(bytes.toString(Charsets.ISO_8859_1)).map { it.value }.toList()
        }.toSortedSet()
        // LiteRT's engine looks up none by name today (its Java side calls it); each other engine names some, or the scan is broken.
        val silent = (families - "org/tensorflow/lite").filter { family -> named.none { it.startsWith("$family/") } }
        check(silent.isEmpty()) { "The native libraries name no Java class of these: the scan itself is broken: $silent" }
        val dropped = named.filter { "L$it;" !in dex }
        check(dropped.isEmpty()) { "Native libraries name Java classes that R8 left out (keep them in proguard-rules.pro): $dropped" }
    }
    // Each library stored (not compressed) at a 16 KB boundary of the APK, so the phone maps it in place.
    val misplaced = storedOffsets(apk).filter { (name, at) -> name.startsWith("lib/") && name.endsWith(".so") && (at == null || at % 16384 != 0L) }.keys
    check(misplaced.isEmpty()) { "Libraries not stored at a 16 KB boundary: $misplaced" }
}

tasks.register("checkReleaseContents") {
    group = "verification"
    description = "Checks the unsigned release APK: no test material, version, merged manifest, notices, native classes, 16 KB pages."
    dependsOn("assembleRelease")
    val apks = releaseApks
    val notices = rootProject.file("THIRD-PARTY-NOTICES.md")
    val readme = rootProject.file("README.md")
    val graph = configurations.named("releaseRuntimeClasspath").flatMap { it.incoming.resolutionResult.rootComponent }
    val manifest = releaseManifest
    val versionName = releaseVersionName
    val versionCode = releaseVersionCode
    val productionBuild = production
    val suffix = testSuffix
    val testNumber = testVersionCode.takeIf { testRelease }
    val linkPaths = setOf("${android.defaultConfig.manifestPlaceholders["appLinkPath"]}", "/erp-mobile-invite")
    val chatLibrary = configurations.named("releaseRuntimeClasspath").map { classpath ->
        classpath.incoming.artifactView {
            attributes { attribute(org.gradle.api.artifacts.type.ArtifactTypeDefinition.ARTIFACT_TYPE_ATTRIBUTE, "aar") }
            componentFilter { (it as? org.gradle.api.artifacts.component.ModuleComponentIdentifier)?.group == "org.matrix.rustcomponents" }
        }.files
    }
    val pnShipped = pnInBuild
    val pnGoMod = rootProject.file("pn/go.mod")
    val tools = buildTools()
    val minSdk = android.defaultConfig.minSdk ?: error("minSdk is not set")
    inputs.file(manifest)
    doLast {
        // Every module of the release build has its row in the notices' section 2, and no other module does: adding or
        // bumping a library stops the build until tools/notices.py has made its notices.
        val inBuild = sortedSetOf<String>()
        val seen = mutableSetOf<org.gradle.api.artifacts.component.ComponentIdentifier>()
        fun walk(c: org.gradle.api.artifacts.result.ResolvedComponentResult) {
            if (!seen.add(c.id)) return
            (c.id as? org.gradle.api.artifacts.component.ModuleComponentIdentifier)?.let { inBuild += "${it.group}:${it.module}:${it.version}" }
            c.dependencies.filterIsInstance<org.gradle.api.artifacts.result.ResolvedDependencyResult>().forEach { walk(it.selected) }
        }
        walk(graph.get())
        val section = notices.readText().substringAfter("## 2. Libraries in the app").substringBefore("## 3.")
        val inNotices = Regex("""^\| ([\w.\-]+:[\w.\-]+) \| ([^ |]+) \|""", RegexOption.MULTILINE).findAll(section)
            .map { "${it.groupValues[1]}:${it.groupValues[2]}" }.toSortedSet()
        // b98: a release with the node library names every module of pn/go.mod in the notices' section 7.
        if (pnShipped) pnNoticesMissing(pnGoMod.readText(), notices.readText()).let { missing ->
            check(missing.isEmpty()) { "THIRD-PARTY-NOTICES.md section 7 does not name these modules of the node library (pn/go.mod): $missing" }
        }
        check(inBuild == inNotices) { "THIRD-PARTY-NOTICES.md is not the release build's: not in the notices ${inBuild - inNotices}, not in the build ${inNotices - inBuild}; run tools/notices.py" }
        // RC1: unsigned. The key holder signs it; a signing setting in the release build stops it here.
        val apk = apks.get().asFile.listFiles { f -> f.extension == "apk" }.orEmpty().single()
        check(apk.name.endsWith("-unsigned.apk") && !hasSigningBlock(apk) && !hasJarSignature(apk)) { "The release APK is signed: the release build must have no signing setting" }
        checkApk(apk, notices)
        // P387: the phone test needs Chat and Mail, and a production release shows neither. Without CHAT_AND_MAIL nothing
        // hands them to the frame, and R8 leaves their pages out: their sign-in buttons' words (a whole string of 15
        // characters in the dex file: its length, the words, a zero byte) prove that the page's code is in the finished file.
        // That the frame offers it is held by a Kotlin test (ChatLinkTest, p387...).
        val dex = ZipFile(apk).use { zip -> zip.entries().asSequence().filter { it.name.endsWith(".dex") }.joinToString("") { zip.getInputStream(it).readBytes().toString(Charsets.ISO_8859_1) } }
        val pages = listOf("Sign in to chat", "Sign in to mail").filter { "${it.length.toChar()}$it\u0000" in dex }
        check(pages.size == if (testNumber != null) 2 else 0) { "Only the phone test's release has Chat and Mail, and always both (P387, CHAT_AND_MAIL); in this one: $pages" }
        // Chat's engine names none of its Java classes in its native library (JNA binds them from the Java side), so its own list
        // is asked: every class of the library (org.matrix, uniffi) is still in the file (proguard-rules.pro keeps them whole).
        val chatClasses = chatLibrary.get().flatMap { aar ->
            ZipFile(aar).use { zip ->
                ZipInputStream(zip.getInputStream(zip.getEntry("classes.jar"))).use { jar ->
                    generateSequence { jar.nextEntry }.map { it.name }.filter { it.endsWith(".class") }.map { it.removeSuffix(".class") }.toList()
                }
            }
        }
        check(listOf("org/matrix/", "uniffi/").all { family -> chatClasses.any { it.startsWith(family) } }) { "Chat's library holds no class of org.matrix or uniffi: the check itself is broken" }
        val inDex = Regex("""L[\w/$-]+;""").findAll(dex).map { it.value }.toHashSet()
        val lost = chatClasses.filter { "L$it;" !in inDex && "L$it;" !in dex }
        check(lost.isEmpty()) { "R8 left out ${lost.size} classes of chat's library (keep them in proguard-rules.pro), the first: ${lost.take(5)}" }
        // checkSignedApk's comparison, tried on copies of this APK: a jar signature's files are let through, a changed
        // or an added entry is caught.
        fun copy(extra: String, change: Boolean): File = File(temporaryDir, "copy.apk").also { out ->
            ZipFile(apk).use { zip ->
                ZipOutputStream(out.outputStream()).use { o ->
                    o.setLevel(0)
                    for (e in zip.entries()) {
                        o.putNextEntry(ZipEntry(e.name))
                        val bytes = zip.getInputStream(e).readBytes()
                        o.write(if (change && e.name == "AndroidManifest.xml") bytes + 0 else bytes)
                        o.closeEntry()
                    }
                    o.putNextEntry(ZipEntry(extra))
                    o.closeEntry()
                }
            }
        }
        check(sameContents(copy("META-INF/CERT.SF", false), apk)) { "checkSignedApk's comparison refuses a signature's own file" }
        check(!sameContents(copy("META-INF/CERT.SF", true), apk)) { "checkSignedApk's comparison misses a changed entry" }
        check(!sameContents(copy("assets/added.txt", false), apk)) { "checkSignedApk's comparison misses an added entry" }
        // A forged copy: one byte of a stored library changed, its CRC left as it was (nothing checks a CRC on reading).
        val at = storedOffsets(apk).entries.first { it.key.endsWith(".so") && it.value != null }.value!!.toInt() + 100
        val forged = File(temporaryDir, "forged.apk").also { f -> f.writeBytes(apk.readBytes().also { it[at] = (it[at].toInt() xor 1).toByte() }) }
        check(!sameContents(forged, apk)) { "checkSignedApk's comparison misses a changed entry whose CRC was kept" }
        // checkSignedApk's tools, tried on this unsigned APK: apksigner refuses it, aapt2 reads its version.
        check(runTool(tool(tools, "apksigner"), "verify", "--min-sdk-version", "$minSdk", apk.path).first != 0) { "apksigner accepts an unsigned APK: checkSignedApk cannot rely on it" }
        val badging = runTool(tool(tools, "aapt2"), "dump", "badging", apk.path).second
        val label = Regex("""^application-label:'(.*)'""", RegexOption.MULTILINE).find(badging)?.groupValues?.get(1)
        check(label != null && label.endsWith(" TEST") == (testNumber != null)) { "Only the phone test's release has TEST after its name (P387); this one ${if (label == null) "has no name" else if (testNumber == null) "has it" else "has not"}" }
        check(badgingVersion(badging) == versionName.get()) { "aapt2 does not read the release APK's version: checkSignedApk cannot check it" }
        val sample = "Signer #1 certificate SHA-256 digest: " + "ab".repeat(32) + "\nSigner (minSdkVersion=33) certificate SHA-256 digest: " + "CD".repeat(32) + "\n"
        check(signerDigests(sample) == setOf("ab".repeat(32), "cd".repeat(32))) { "checkSignedApk misreads apksigner's signer lines" }
        // Release plan section 1: MAJOR.MINOR.PATCH (each part two digits at most) and versionCode by the formula; "-test"
        // after it unless built with -PerpProduction=true. P387: the phone test's file: "-test.<number>", and that number.
        val name = versionName.get()
        val parts = Regex("""(\d{1,2})\.(\d{1,2})\.(\d{1,2})""" + if (productionBuild) "" else Regex.escape(suffix)).matchEntire(name)?.groupValues?.drop(1)?.map(String::toInt)
            ?: error("The release version $name is not MAJOR.MINOR.PATCH" + if (productionBuild) "" else " followed by $suffix")
        check(versionCode.get() == (testNumber ?: (parts[0] * 10000 + parts[1] * 100 + parts[2]))) { "versionCode ${versionCode.get()} is not " + (testNumber?.toString() ?: "MAJOR*10000 + MINOR*100 + PATCH of $name") }
        // The merged manifest: what the phone sees, libraries' parts included.
        // The Android XML namespace (a name, not an address; written in two parts so no host appears in the source).
        val android = "http" + "://schemas.android.com/apk/res/android"
        val doc = javax.xml.parsers.DocumentBuilderFactory.newInstance().apply { isNamespaceAware = true }.newDocumentBuilder().parse(manifest.get().asFile)
        fun elements(tag: String) = doc.getElementsByTagName(tag).let { list -> (0 until list.length).map { list.item(it) as org.w3c.dom.Element } }
        // P387, P392: a verified link opens the app for the ERP sign-in's return and an invitation, and for nothing else:
        // chat's and mail's returns are read inside the app, so no other app or page can hand it one.
        val returns = elements("intent-filter").filter { it.getAttributeNS(android, "autoVerify") == "true" }
            .flatMap { f ->
                // Scheme, host and path stand in tags of their own; a filter without a path would open for the whole host.
                f.getElementsByTagName("data").let { d -> (0 until d.length).map { d.item(it).attributes } }
                    .flatMap { a -> (0 until a.length).map { a.item(it) } }.filter { it.localName.startsWith("path") }
                    .map { if (it.localName == "path") it.nodeValue else "${it.localName} ${it.nodeValue}" }.ifEmpty { listOf("every path") }
            }.toSet()
        check(returns == linkPaths) { "The release's verified links are $returns, not $linkPaths" }
        // RC4: never debuggable.
        check(elements("application").single().getAttributeNS(android, "debuggable") != "true") { "The release is debuggable" }
        // RC8: only the app's screen is open to other apps; besides it only the libraries' two receivers that the phone
        // itself calls, each behind its permission (Google's alerts; the profile installer, for the phone's own shell).
        val exported = listOf("activity", "activity-alias", "service", "receiver", "provider").flatMap(::elements)
            .filter { it.getAttributeNS(android, "exported") == "true" }
            .associate { it.getAttributeNS(android, "name") to it.getAttributeNS(android, "permission") }
        val allowed = mapOf(
            "com.example.erp.app.MainActivity" to "",
            "com.google.firebase.iid.FirebaseInstanceIdReceiver" to "com.google.android.c2dm.permission.SEND",
            "androidx.profileinstaller.ProfileInstallReceiver" to "android.permission.DUMP",
        )
        check(exported == allowed) { "Open to other apps in the release: $exported; allowed: $allowed" }
        // RC9: every permission of the merged manifest has its reason in README.md ("Permissions in the release"), and
        // the list names no other. The app's own ID is written as APP there (it is set privately).
        val own = doc.documentElement.getAttribute("package") + "."
        val asked = (elements("uses-permission") + elements("uses-permission-sdk-23")).map { it.getAttributeNS(android, "name").replace(Regex("^" + Regex.escape(own)), "APP.") }.toSortedSet()
        val reasons = Regex("""^\| `([\w.]+)` \| [^|]*\w[^|]* \|$""", RegexOption.MULTILINE)
            .findAll(readme.readText().substringAfter("### Permissions in the release").substringBefore("\n#")).map { it.groupValues[1] }.toSortedSet()
        check(asked == reasons) { "Permissions without their reason in README.md: ${asked - reasons}; reasons for permissions the release does not ask: ${reasons - asked}" }
    }
}

// P387: the browser hands the ERP sign-in's return back to the app: a verified link in the merged manifest, on the build's
// own link host. Chat's and mail's returns are read inside the app (P392); that no other link is there is checked above.
tasks.named("checkReleaseContents") {
    val want = setOf("${android.defaultConfig.manifestPlaceholders["appLinkHost"]}${android.defaultConfig.manifestPlaceholders["appLinkPath"]}")
    val manifest = releaseManifest
    doLast {
        fun org.w3c.dom.NodeList.all() = (0 until length).map { item(it) as org.w3c.dom.Element }
        val filters = javax.xml.parsers.DocumentBuilderFactory.newInstance().newDocumentBuilder().parse(manifest.get().asFile).getElementsByTagName("intent-filter").all()
        val links = filters.filter { it.getAttribute("android:autoVerify") == "true" }.flatMap { filter ->
            fun given(name: String) = filter.getElementsByTagName("data").all().map { it.getAttribute(name) }.filter { it.isNotEmpty() }
            given("android:host").flatMap { host -> given("android:path").map { host + it } }
        }
        // The host is private: only the paths are named.
        check(links.containsAll(want)) { "No verified link in the release for these sign-in returns: ${(want - links.toSet()).map { "/" + it.substringAfter("/") }}" }
    }
}

// RC13: the file the key holder signed and sent back, checked again before it is published: apksigner verifies it
// (scheme v2 or later) and its signer is the release key (-PsigningCertSha256, private, never in the repository); it is
// a production build (no "-test" version); it is the frozen unsigned file apart from the signature (every entry's
// bytes, by SHA-256); and everything checkApk checks (signing must not move the libraries off their 16 KB boundaries).
// `gradle :app:checkSignedApk -PsignedApk=<path> -PunsignedApk=<path> -PsigningCertSha256=<digest>`.
tasks.register("checkSignedApk") {
    group = "verification"
    description = "Checks a signed release APK against its unsigned file: apksigner and the release key, production version, same entries, no test material, notices, 16 KB pages."
    val signedPath = providers.gradleProperty("signedApk")
    val unsignedPath = providers.gradleProperty("unsignedApk")
    val certSha256 = providers.gradleProperty("signingCertSha256")
    val notices = rootProject.file("THIRD-PARTY-NOTICES.md")
    val tools = buildTools()
    val minSdk = android.defaultConfig.minSdk ?: error("minSdk is not set")
    doLast {
        val apk = File(signedPath.orNull ?: error("Name the signed APK: -PsignedApk=<path>"))
        val unsigned = File(unsignedPath.orNull ?: error("Name the frozen unsigned APK it was made from: -PunsignedApk=<path>"))
        // The release key's certificate digest, given privately: 64 hex digits, colons and spaces allowed. Never printed.
        val want = certSha256.orNull?.replace(Regex("[:\\s]"), "")?.lowercase()?.takeIf { Regex("[0-9a-f]{64}").matches(it) }
            ?: error("Give the release key's certificate SHA-256 privately: -PsigningCertSha256=<64 hex digits>")
        check(apk.isFile) { "No such file: $apk" }
        check(unsigned.isFile) { "No such file: $unsigned" }
        check(hasSigningBlock(apk)) { "Not signed with apksigner (no signature of scheme v2 or later)" }
        val (code, out) = runTool(tool(tools, "apksigner"), "verify", "--print-certs", "--min-sdk-version", "$minSdk", apk.path)
        // apksigner's own words are not shown: they hold the certificate's digests.
        check(code == 0) { "apksigner does not accept the signed APK (exit code $code)" }
        check(signerDigests(out) == setOf(want)) { "The signed APK is not signed with the release key alone (signer certificate SHA-256 differs from -PsigningCertSha256)" }
        val version = badgingVersion(runTool(tool(tools, "aapt2"), "dump", "badging", apk.path).second)
        check(version != null && "-test" !in version) { "Only a production release is signed: this file's version is ${version ?: "unreadable"}" }
        check(!hasSigningBlock(unsigned) && !hasJarSignature(unsigned)) { "The file named as unsigned is signed" }
        check(sameContents(apk, unsigned)) { "The signed APK is not the unsigned one: their entries differ (names or contents)" }
        checkApk(apk, notices)
    }
}

/** Every entry of [a] and [b] by name and the SHA-256 of its bytes, apart from a jar signature's own files (scheme v1). */
fun sameContents(a: File, b: File): Boolean {
    fun entries(f: File) = ZipFile(f).use { zip ->
        zip.entries().asSequence().filterNot { Regex("""META-INF/(MANIFEST\.MF|[^/]+\.(SF|RSA|DSA|EC))""").matches(it.name) }
            .map { e ->
                val sha = MessageDigest.getInstance("SHA-256")
                zip.getInputStream(e).use { input -> val buffer = ByteArray(1 shl 16); while (true) { val n = input.read(buffer); if (n < 0) break; sha.update(buffer, 0, n) } }
                e.name to sha.digest().joinToString("") { "%02x".format(it) }
            }.toList()
    }
    val one = entries(a)
    return one.map { it.first }.toSet().size == one.size && one.toSet() == entries(b).toSet()
}

/** The SDK's build-tools folder this build uses. */
fun buildTools(): File = File(androidComponents.sdkComponents.sdkDirectory.get().asFile, "build-tools/${android.buildToolsVersion}")

/** A build tool by name (apksigner, aapt2), as the SDK ships it on this computer. */
fun tool(dir: File, name: String): String =
    listOf(name, "$name.bat", "$name.exe").map { File(dir, it) }.firstOrNull { it.isFile }?.path ?: error("$name is not in the SDK's build-tools ${dir.name}")

/** Runs a tool and gives its exit code and its output (both streams). */
fun runTool(vararg command: String): Pair<Int, String> {
    val process = ProcessBuilder(*command).redirectErrorStream(true).start()
    val out = process.inputStream.bufferedReader().readText()
    return process.waitFor() to out
}

/** Every signer certificate's SHA-256 digest in apksigner's `verify --print-certs` output (any signer line). */
fun signerDigests(out: String): Set<String> =
    Regex("""^.*[Ss]igner.* certificate SHA-256 digest: ([0-9a-fA-F]{64})\r?$""", RegexOption.MULTILINE).findAll(out).map { it.groupValues[1].lowercase() }.toSet()

/** The versionName in aapt2's `dump badging` output, or null. */
fun badgingVersion(out: String): String? = Regex("""^package: .*\bversionName='([^']*)'""", RegexOption.MULTILINE).find(out)?.groupValues?.get(1)
