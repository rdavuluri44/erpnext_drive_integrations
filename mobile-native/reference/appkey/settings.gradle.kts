// The app-key reference (P82) as its own small build: `core` (pure Kotlin, tested on any computer) and `android`
// (Keystore and BiometricPrompt). Not part of the app's build; the developer moves the parts into `mobile-native`.
pluginManagement {
    repositories {
        google()
        mavenCentral()
        gradlePluginPortal()
    }
}
dependencyResolutionManagement {
    repositoriesMode.set(RepositoriesMode.FAIL_ON_PROJECT_REPOS)
    repositories {
        google()
        mavenCentral()
    }
}
rootProject.name = "erp-mobile-appkey-reference"
include(":core", ":android")
