// Android Keystore, BiometricPrompt and the key records. The Android plugin brings Kotlin itself (as in the app).
plugins {
    id("com.android.library")
}

android {
    namespace = "com.example.erp.app.appkey"
    compileSdk = 37
    defaultConfig { minSdk = 28 } // Android 9, as the app
    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
    lint {
        abortOnError = true
        warningsAsErrors = true
        disable += setOf("GradleDependency", "NewerVersionAvailable", "AndroidGradlePluginVersion")
    }
}

dependencies {
    implementation(project(":core"))
    // The version the app already uses; it brings androidx.fragment and androidx.core.
    implementation("androidx.biometric:biometric:1.1.0")
}
