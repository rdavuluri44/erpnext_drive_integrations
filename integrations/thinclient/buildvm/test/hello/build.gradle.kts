// P279: built inside the build VM to show it works (JDK 17 toolchain, a test library from Maven Central).
plugins {
    application
}

repositories {
    mavenCentral()
}

java {
    toolchain {
        languageVersion = JavaLanguageVersion.of(17)
    }
}

dependencies {
    testImplementation("org.junit.jupiter:junit-jupiter:5.11.4")
    testRuntimeOnly("org.junit.platform:junit-platform-launcher")
}

application {
    mainClass = "hello.Hello"
}

tasks.test {
    useJUnitPlatform()
}
