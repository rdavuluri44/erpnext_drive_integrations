import javax.xml.parsers.DocumentBuilderFactory
import org.w3c.dom.Element

// Native Android app (Phase 0: foundation). Versions are pinned here; every library is checked for licence and
// advisories before it is added (docs/decisions.md) and its checksum is pinned in gradle/verification-metadata.xml.
plugins {
    id("com.android.application") version "9.2.1" apply false
    // The Android plugin brings Kotlin 2.2.10; the two Kotlin plugins below must name the same version.
    id("org.jetbrains.kotlin.jvm") version "2.2.10" apply false
    id("org.jetbrains.kotlin.plugin.compose") version "2.2.10" apply false
}

// P312: a skipped test must not look green. Reads the test reports: an ignored or assumption-skipped test that is not in
// allowed-skips.txt fails the build; a line there that skipped nothing gets a warning. No system-dependent tests here, so
// it judges on every computer.
tasks.register("checkSkippedTests") {
    group = "verification"
    description = "Fails when a test was skipped that is not in allowed-skips.txt."
    dependsOn(":core:test", ":app:testDebugUnitTest")
    val reports = listOf(file("core/build/test-results/test"), file("app/build/test-results/testDebugUnitTest"))
    val list = file("allowed-skips.txt")
    val warn = if (providers.environmentVariable("GITHUB_ACTIONS").isPresent) "::warning file=mobile-native/allowed-skips.txt::" else "Warning: "
    doLast {
        val allowed = list.readLines().filter { it.isNotBlank() && !it.startsWith("#") }.map { line ->
            val (name, reason) = line.split("|", limit = 2).map { it.trim() } + ""
            check(name.isNotEmpty() && reason.isNotEmpty()) { "allowed-skips.txt needs `test id | reason`: $line" }
            name
        }
        val skipped = reports.flatMap { dir ->
            val files = dir.listFiles { f -> f.extension == "xml" }.orEmpty()
            check(files.isNotEmpty()) { "No test report in $dir: the skips cannot be checked" }
            files.flatMap { f ->
                val cases = DocumentBuilderFactory.newInstance().newDocumentBuilder().parse(f).getElementsByTagName("testcase")
                (0 until cases.length).map { cases.item(it) as Element }.filter { it.getElementsByTagName("skipped").length > 0 }
                    .map { it.getAttribute("classname") + "." + it.getAttribute("name") }
            }
        }.sorted()
        println("${skipped.size} tests skipped")
        skipped.forEach { println("  ${if (it in allowed) "allowed" else "NOT ON THE LIST"}: $it") }
        (allowed - skipped.toSet()).forEach { println("$warn$it was not skipped in this run; remove its line only if it runs in CI too") }
        val unlisted = skipped - allowed.toSet()
        check(unlisted.isEmpty()) { "${unlisted.size} skipped tests are not in allowed-skips.txt: make them run, or add `test id | reason`: $unlisted" }
    }
}

// One command for everything a change must pass: `gradle checkAll`.
tasks.register("checkAll") {
    group = "verification"
    description = "Logic tests, Android lint, app unit tests, no unlisted skipped test, a debug build, a release build without test material, and the production guard's cases."
    dependsOn(":core:test", ":app:lintDebug", ":app:testDebugUnitTest", "checkSkippedTests", ":app:assembleDebug", ":app:checkReleaseContents", ":app:checkProductionGuard")
}

// P312: the quick lane for each push (compile and unit tests); checkAll (with lint, the APKs and their checks) before merge.
tasks.register("quickCheck") {
    group = "verification"
    description = "Compiles both modules and runs their unit tests: the quick lane, not a replacement for checkAll."
    dependsOn(":core:test", ":app:testDebugUnitTest")
}
