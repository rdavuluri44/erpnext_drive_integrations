# R8 rules of the release build (release plan RC2). Libraries bring their own rules where they have them (Firebase,
# CameraX, LiteRT, AndroidX); the rules here are for what R8 cannot see.

# Release 1 shrinks but renames nothing (release plan question 2, decided 6 Dec 2026): a crash report (CrashReport:
# the app's own class, file and line) stays readable without a mapping file kept for each release.
-dontobfuscate
-keepattributes SourceFile,LineNumberTable

# Debug, verbose and info lines are left out of the release; warnings and errors stay.
-assumenosideeffects class android.util.Log {
    public static int v(...);
    public static int d(...);
    public static int i(...);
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
