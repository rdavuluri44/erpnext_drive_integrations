# R8 rules of the release build (release plan RC2). Libraries bring their own rules where they have them (Firebase,
# CameraX, LiteRT, AndroidX); the rules here are for what R8 cannot see.

# Release 1 shrinks but renames nothing (release plan question 2, decided 6 Dec 2026): a crash report (CrashReport:
# the app's own class, file and line) stays readable without a mapping file kept for each release.
-dontobfuscate
-keepattributes SourceFile,LineNumberTable

# Debug and verbose lines are left out of the release; info, warnings and errors stay (P331: the phone reports carry
# the app's own info lines in the first 3 months). The app's 19 Log.i lines write fixed words, types and codes; two of
# them (PhoneFaces.kt, "no EC key agreement on this chip") also pass the key store's exception: its message and stack.
-assumenosideeffects class android.util.Log {
    public static int v(...);
    public static int d(...);
}

# ONNX Runtime (AuraFace, the voice) ships no rules: its native library looks up its Java classes, fields and methods
# by name (checkReleaseContents checks the classes each native library names).
-keep class ai.onnxruntime.** { *; }

# MediaPipe (the face finder) ships no rules either: the same through its native library, and its settings are
# protocol buffers read by field name.
-keep class com.google.mediapipe.** { *; }

# MediaPipe's jar names classes it does not ship and the app never reaches: the LiteRT-LM image embedder (a separate,
# optional library) and two parts of its profiler and graph templates.
-dontwarn com.google.ai.edge.litertlm.**
-dontwarn com.google.mediapipe.proto.CalculatorProfileProto$CalculatorProfile
-dontwarn com.google.mediapipe.proto.GraphTemplateProto$CalculatorGraphTemplate

# Protocol buffers in their small (lite) form read each message's fields by name through reflection: keep the fields
# of every generated message (MediaPipe's settings and any other library's).
-keepclassmembers class * extends com.google.protobuf.GeneratedMessageLite { <fields>; }

# P324: chat's engine (matrix-rust-sdk's uniffi bindings) and JNA ship no rules (their proguard.txt is empty or
# missing). JNA's native library finds its own Java classes, fields and methods by name, and uniffi's bindings reach the
# Rust library through JNA interfaces, structures (fields read by name) and callbacks: keep both whole, as Element X does.
-keep class com.sun.jna.** { *; }
-keep class * implements com.sun.jna.** { *; }
-dontwarn java.awt.**
-keep class org.matrix.rustcomponents.sdk.** { *; }
-keep class uniffi.** { *; }
