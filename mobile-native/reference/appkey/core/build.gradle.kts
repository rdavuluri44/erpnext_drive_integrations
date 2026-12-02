// Pure Kotlin, no Android and no library: CBOR, the WebAuthn objects, the counter rule and the flow calls.
plugins {
    id("org.jetbrains.kotlin.jvm")
}

kotlin {
    jvmToolchain(17)
    compilerOptions { allWarningsAsErrors.set(true) }
}

dependencies {
    testImplementation("junit:junit:4.13.2")
}

// The cross-check's Kotlin half: `gradle :core:crossCheckVectors -PvectorsDir=<a temporary folder>` (crosscheck/run.sh).
tasks.register<JavaExec>("crossCheckVectors") {
    dependsOn("testClasses")
    classpath = sourceSets["test"].runtimeClasspath
    mainClass.set("com.example.erp.appkey.CrossCheckVectors")
    args(providers.gradleProperty("vectorsDir").get())
}
