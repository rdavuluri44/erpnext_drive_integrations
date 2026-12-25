package com.example.erp.face

import androidx.core.graphics.get
import androidx.core.graphics.scale
import android.Manifest
import android.content.Context
import android.content.pm.PackageManager
import android.graphics.Bitmap
import android.graphics.Matrix
import android.hardware.camera2.CameraCharacteristics
import android.os.SystemClock
import android.view.Window
import android.view.WindowManager
import androidx.activity.compose.BackHandler
import androidx.activity.compose.LocalActivity
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.annotation.OptIn
import androidx.camera.camera2.interop.Camera2CameraInfo
import androidx.camera.camera2.interop.ExperimentalCamera2Interop
import androidx.camera.core.AspectRatio
import androidx.camera.core.Camera
import androidx.camera.core.CameraSelector
import androidx.camera.core.ImageAnalysis
import androidx.camera.core.Preview
import androidx.camera.lifecycle.ProcessCameraProvider
import androidx.camera.view.PreviewView
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Button
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.FilterChip
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.key
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalView
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.compose.ui.viewinterop.AndroidView
import androidx.compose.ui.window.DialogProperties
import androidx.compose.ui.window.DialogWindowProvider
import androidx.compose.ui.window.SecureFlagPolicy
import androidx.core.content.ContextCompat
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.LifecycleOwner
import androidx.lifecycle.compose.LifecycleEventEffect
import androidx.lifecycle.compose.LocalLifecycleOwner
import com.example.erp.app.AppDialog
import com.example.erp.app.Look
import com.example.erp.app.TopBar
import kotlinx.coroutines.flow.MutableStateFlow
import org.json.JSONObject

/*
 * The face trial's screens, copied from its `MainActivity` (MD, 1 Dec 2026: "exactly like the face trial"). Changed
 * only where an activity's own parts were used: the window, the lifecycle and the preferences come from the screen
 * that shows them; the camera, its provider and the light belong to one capture ([CameraHold]).
 */



// Test builds only (src/debug): the trial's home page with its tags and Results, for the side-by-side test.
private val TAGS = listOf("Normal", "Glasses", "Cap", "Mask", "Tape", "Dim light", "Sunlight", "Close (30 cm)", "Far (80 cm)", "Other person", "Photo", "Screen video")

/**
 * Test builds only: the face trial's home screen, as it is, so the new app can be compared with the trial side by side
 * on the same phone (plan of 1 Dec, question 4: the tags and the Results screen in the test build only).
 */
@OptIn(ExperimentalLayoutApi::class)
@Composable
fun FaceTestPage(onBack: () -> Unit) {
    val context = LocalContext.current
    if (!remember { FaceKit.available(context) }) {
        Column(Modifier.fillMaxSize().background(Look.Ground).padding(20.dp), verticalArrangement = Arrangement.spacedBy(14.dp)) {
            BackHandler { onBack() }
            TopBar(onBack = onBack)
            Text("Face trial", fontSize = 30.sp, fontWeight = FontWeight.Bold, color = Look.Ink)
            Text(FaceKit.NOT_HERE, fontSize = 16.sp, color = Look.Bad)
        }
        return
    }
    remember { FaceKit.start(context); true }
    val store = FaceKit.trialStore
    val voice = FaceKit.voice
    var screen by remember { mutableStateOf("home") }
    var session by remember { mutableStateOf<Session?>(null) }
    var front by remember { mutableStateOf(true) }
    var label by remember { mutableStateOf("A") }
    var tag by remember { mutableStateOf(TAGS[0]) }
    var confirm by remember { mutableStateOf(false) }
    val people by store.people.collectAsState()
    val pending by store.pending.collectAsState()
    val failures by store.failures.collectAsState() // read so the cards and the counts follow every change
    val removedMarks by store.removed.collectAsState()
    val attempts by store.attempts.collectAsState()
    val state by FaceKit.status.collectAsState()
    val cameraOk = rememberCameraAllowed()
    val broken by store.broken.collectAsState()
    val ready = FaceKit.ready(state) && broken == null
    var sayAs by remember { mutableStateOf("") }
    var askDelete by remember { mutableStateOf<String?>(null) }
    LaunchedEffect(label) { sayAs = voice.sayAs[Rules.clean(label)] ?: "" }
    LaunchedEffect(people) { voice.prepareNames(people.map { it.label }) }
    var voiceKind by remember { mutableStateOf(voice.kind) }
    var voiceReady by remember { mutableStateOf(false) }
    var voicePrepared by remember { mutableIntStateOf(0) }
    var voiceFailed by remember { mutableIntStateOf(0) }
    LaunchedEffect(Unit) {
        while (true) { // the voice gets ready in the background; show how far it is
            voiceReady = voice.kokoro.ready
            voicePrepared = voice.prepared
            voiceFailed = voice.failed
            kotlinx.coroutines.delay(1000)
        }
    }

    fun start(register: Boolean) {
        val e = FaceKit.engine ?: return
        val name = Rules.clean(label)
        if (register && Rules.nameProblem(name) != null) return
        session = Session(register, if (register) name else "", if (register) "Registration" else tag, if (front) "front" else "back", e, store, voice)
        screen = "capture"
    }

    when (screen) {
        "capture" -> session?.let { s ->
            // A dialog with SecureOn, as every face capture in this app: the live face never shows in a screenshot
            // or in the recent apps (MD, 30 Nov).
            AppDialog(onDismissRequest = { s.cancel(); session = null; screen = "home" }, properties = DialogProperties(usePlatformDefaultWidth = false, decorFitsSystemWindows = false, securePolicy = SecureFlagPolicy.SecureOn)) {
                key(s) {
                    FaceCapture(s, front, onClose = { s.cancel(); session = null; screen = "home" }, onAgain = { s.cancel(); start(s.register) }, failed = { face -> FailedCheck(face) })
                }
            }
        }
        "results" -> Results(attempts) { screen = "home" }
        else -> Column(
            Modifier.fillMaxSize().background(Look.Ground).verticalScroll(rememberScrollState()).padding(20.dp),
            verticalArrangement = Arrangement.spacedBy(14.dp),
        ) {
            BackHandler { onBack() }
            TopBar(onBack = onBack) // the app's own way back, as every screen under More has
            Text("Face trial", fontSize = 30.sp, fontWeight = FontWeight.Bold, color = Look.Ink)
            Text("Test only. No internet. No pictures are kept: numbers only, on this phone.", fontSize = 16.sp, color = Look.Ink)
            Text("Every check is also made against 3,336 synthetic strangers: ControlFace10K by HuMInGameLab, CC BY 4.0 (numbers only).", fontSize = 14.sp, color = Look.Ink)
            Text(state, fontSize = 16.sp, color = if (state.startsWith("Self-check passed")) Look.Ok else Look.Bad)
            broken?.let { Text("⚠ $it", fontSize = 16.sp, color = Look.Bad, fontWeight = FontWeight.Bold) }
            if (!cameraOk) Text("The camera permission is needed.", fontSize = 16.sp, color = Look.Bad)
            Text("Camera", fontSize = 18.sp, fontWeight = FontWeight.Bold, color = Look.Ink)
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                FilterChip(selected = front, onClick = { front = true }, label = { Text("Front (selfie)", fontSize = 16.sp) })
                FilterChip(selected = !front, onClick = { front = false }, label = { Text("Back", fontSize = 16.sp) })
            }
            Text("Voice", fontSize = 18.sp, fontWeight = FontWeight.Bold, color = Look.Ink)
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                for (k in Voice.Kind.entries) FilterChip(
                    selected = voiceKind == k,
                    onClick = {
                        voiceKind = k
                        FaceKit.keepVoice(k)
                        voice.prepare()
                        voice.say("Look straight at the phone.")
                    },
                    label = { Text(k.label, fontSize = 16.sp) },
                )
            }
            Text(
                when {
                    voiceKind == Voice.Kind.PHONE -> "The phone's own voice."
                    voice.kokoro.error != null -> "⚠ Kokoro could not start (${voice.kokoro.error}): the phone's voice speaks instead."
                    !voiceReady -> "Kokoro is starting…"
                    voiceFailed > 0 -> "⚠ $voiceFailed of ${Voice.LINES.size} sentences could not be made (see the phone's log); $voicePrepared ready."
                    voicePrepared < Voice.LINES.size -> "Preparing the sentences: $voicePrepared of ${Voice.LINES.size} (the first time only)."
                    else -> "All ${Voice.LINES.size} sentences ready."
                } + " " + voice.selfTest + ". Voice: Kokoro by hexgrad and misaki's dictionary (Apache-2.0), on this phone.",
                fontSize = 14.sp, color = if (voice.kokoro.error != null || voiceFailed > 0) Look.Bad else Look.Ink,
            )
            HorizontalDivider()
            Text("1. Register a person", fontSize = 22.sp, fontWeight = FontWeight.Bold, color = Look.Ink)
            OutlinedTextField(
                value = label, onValueChange = { label = it.take(40) }, singleLine = true,
                label = { Text("Name or code") }, modifier = Modifier.fillMaxWidth(),
                isError = Rules.nameProblem(label) != null,
                supportingText = { Rules.nameProblem(label)?.let { Text(it, fontSize = 14.sp) } },
            )
            OutlinedTextField(
                value = sayAs, onValueChange = { sayAs = it.take(30) }, singleLine = true,
                label = { Text("Say it as (optional), e.g. Baalaa") }, modifier = Modifier.fillMaxWidth(),
            )
            OutlinedButton(onClick = { FaceKit.keepSayAs(Rules.clean(label), sayAs); voice.say("Recognised: ${Rules.clean(label)}") }, modifier = Modifier.fillMaxWidth().height(52.dp)) {
                Text("Hear the name", fontSize = 17.sp)
            }
            Button(onClick = { FaceKit.keepSayAs(Rules.clean(label), sayAs); start(true) }, enabled = ready && cameraOk && Rules.nameProblem(label) == null, modifier = Modifier.fillMaxWidth().height(56.dp)) {
                Text("Register", fontSize = 18.sp)
            }
            Text("One face per person. Registering a name again (a new beard, a shaved head) asks the PM; the old face stays until the PM approves, then the new one replaces it. A deleted name registered again also asks the PM.", fontSize = 15.sp, color = Look.Ink)
            if (pending.isNotEmpty()) Text("Waiting for the PM", fontSize = 18.sp, fontWeight = FontWeight.Bold, color = Look.Ink)
            for (r in pending) Card(Modifier.fillMaxWidth(), colors = CardDefaults.cardColors(containerColor = Look.Surface, contentColor = Look.Ink), border = androidx.compose.foundation.BorderStroke(Look.LineWidth, Look.Line)) {
                // Checked again every time it is shown and at approval (audit T-C3): a request that cannot be
                // approved says why, and its Approve button stays off.
                val problem = broken ?: Rules.approvalProblem(r, people, removedMarks, pending, failures, System.currentTimeMillis())
                var answer by remember(r) { mutableStateOf<String?>(null) }
                Column(Modifier.padding(12.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
                    Text((if (r.ownScore != null) "Re-registration of " else "New registration of ") + "${r.label} · ${clock(r.made)}", fontSize = 16.sp, fontWeight = FontWeight.Bold)
                    r.ownScore?.let { s ->
                        Text(
                            if (s >= MATCH_AURA) "✓ Matches ${r.label}'s current face: %.3f".format(s)
                            else "⚠ Does not fully match ${r.label}'s current face (%.3f): check the person in person before approving".format(s),
                            fontSize = 15.sp, color = if (s >= MATCH_AURA) Look.Ok else Look.Bad,
                        )
                    }
                    removedMarks.lastOrNull { Rules.key(it.label) == Rules.key(r.label) }?.let { d ->
                        Text("⚠ ${r.label}'s face was deleted on ${if (d.deletedAt > 0) clock(d.deletedAt) else "an unknown date"} (${d.deleted ?: "no reason recorded"}): new consent, and HR checks the identity document in person before approving", fontSize = 15.sp, color = Look.Bad)
                    }
                    r.failScore?.let { Text("Matches the ${r.fails} failed checks the supervisor said were ${r.label}'s (lowest %.3f)".format(it), fontSize = 15.sp) }
                    r.lookAlike?.let { Text("⚠ Close to ${it}'s face (%.3f): see both people in person and check their identity documents before approving".format(r.lookAlikeScore ?: 0.0), fontSize = 15.sp, color = Look.Bad) }
                    (problem ?: answer)?.let { Text("✗ Cannot be approved: $it", fontSize = 15.sp, color = Look.Bad, fontWeight = FontWeight.Bold) }
                    Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        Button(onClick = { answer = store.approve(r); if (answer == null) voice.prepareNames(listOf(r.label)) }, enabled = problem == null) { Text("Approve as PM", fontSize = 16.sp) }
                        OutlinedButton(onClick = { store.reject(r) }, enabled = broken == null) { Text("Reject", fontSize = 16.sp) }
                    }
                }
            }
            for (p in people) {
                // Registrations of one name that are not one face: shown in red until the name is deleted and
                // registered again. Never recognised and never "the current face" (Rules.usable).
                val mixed = Rules.mixed(p)
                Row(verticalAlignment = Alignment.CenterVertically) {
                    val what = when {
                        p.aura.isEmpty() -> "old registration: delete and register again"
                        mixed -> "⚠ these registrations are not one face: delete and register again"
                        else -> "since ${clock(p.made)}" + failedNote(p.label, failures, System.currentTimeMillis())
                    }
                    Text("${p.label} · $what", fontSize = 16.sp, color = if (p.aura.isEmpty() || mixed) Look.Bad else Look.Ink, modifier = Modifier.weight(1f))
                    TextButton(onClick = { askDelete = p.label }) { Text("Delete", fontSize = 16.sp) }
                }
                // A delete needs its reason (MD, 30 Nov): never to change a face; that is re-registration.
                Rules.reregisterHint(p.label, failures, System.currentTimeMillis())?.let { hint ->
                    val open = Rules.reregistrationOpen(Rules.recentFailures(p.label, failures, System.currentTimeMillis()))
                    Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        OutlinedButton(onClick = { label = p.label; FaceKit.keepSayAs(p.label, voice.sayAs[p.label] ?: ""); start(true) },
                            enabled = open && ready && cameraOk) { Text("Re-register", fontSize = 15.sp) }
                        Text(hint, fontSize = 14.sp, color = if (open) Look.Ok else Look.Muted, modifier = Modifier.weight(1f))
                    }
                }
                if (askDelete == p.label) Column(verticalArrangement = Arrangement.spacedBy(6.dp)) {
                    Text("Delete ${p.label}? Why? (To change a face, use re-registration after failed checks.)", fontSize = 16.sp, color = Look.Ink)
                    FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        for (why in DELETE_REASONS) Button(onClick = { store.remove(p.label, why); FaceKit.keepSayAs(p.label, "", prepare = false); askDelete = null }, enabled = broken == null) { Text(why, fontSize = 15.sp) }
                        OutlinedButton(onClick = { askDelete = null }) { Text("Do not delete", fontSize = 15.sp) }
                    }
                }
            }
            HorizontalDivider()
            Text("2. Check attendance", fontSize = 22.sp, fontWeight = FontWeight.Bold, color = Look.Ink)
            Text("What are you testing?", fontSize = 16.sp, color = Look.Ink)
            FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
                for (t in TAGS) FilterChip(selected = tag == t, onClick = { tag = t }, label = { Text(t, fontSize = 16.sp) })
            }
            Button(
                onClick = { start(false) }, enabled = ready && cameraOk && people.isNotEmpty(),
                modifier = Modifier.fillMaxWidth().height(56.dp),
            ) { Text(if (people.isEmpty()) "Register someone first" else "Check attendance", fontSize = 18.sp) }
            HorizontalDivider()
            OutlinedButton(onClick = { screen = "results" }, modifier = Modifier.fillMaxWidth().height(56.dp)) {
                Text("Results (${attempts.size})", fontSize = 18.sp)
            }
            // The app's new engines and image steps (Kotlin, LiteRT, ONNX Runtime) against the old ones (OpenCV) on synthetic
            // pictures, on this phone.
            var compared by remember { mutableStateOf<String?>(null) }
            OutlinedButton(onClick = {
                compared = "Comparing (a few minutes)"
                FaceKit.worker.execute {
                    compared = runCatching { listOf(FasCompare.run(context), ImageCompare.run(), AuraCompare.run(context)).joinToString("\n") }
                        .getOrElse { "Comparison failed: $it" }
                    android.util.Log.i("FasCompare", compared.orEmpty())
                }
            }, enabled = ready && compared?.startsWith("Comparing") != true, modifier = Modifier.fillMaxWidth().height(56.dp)) {
                Text("Compare with OpenCV: MiniFASNet, AuraFace, image steps", fontSize = 17.sp)
            }
            compared?.let { Text(it, fontSize = 14.sp, color = Look.Ink) }
            if (!confirm) {
                TextButton(onClick = { confirm = true }) { Text("Delete everything", fontSize = 16.sp, color = Look.Bad) }
            } else {
                Row(verticalAlignment = Alignment.CenterVertically) {
                    Text("Delete all people and results?", fontSize = 16.sp, color = Look.Ink, modifier = Modifier.weight(1f))
                    TextButton(onClick = { store.clear(); confirm = false }) { Text("Yes, delete", color = Look.Bad) }
                    TextButton(onClick = { confirm = false }) { Text("No") }
                }
            }
        }
    }
}

/** After a live check that was not recognised: the supervisor says whose it was (MD, 30 Nov). Three in seven days
 *  open that person's re-registration; nothing else changes. */
@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun FailedCheck(face: FloatArray) {
    val store = FaceKit.trialStore
    val people by store.people.collectAsState()
    var said by rememberSaveable { mutableStateOf<String?>(null) }
    Text("Whose check was this? (only if you know)", fontSize = 18.sp, fontWeight = FontWeight.Bold, color = Look.Ink)
    val done = said
    if (done != null) Text(done, fontSize = 16.sp, color = Look.Ink)
    else FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
        for (p in Rules.merged(people).filter { Rules.usable(it) }) OutlinedButton(onClick = {
            said = store.addFailure(p.label, face)
        }) { Text("This was ${p.label}", fontSize = 15.sp) }
    }
}

@Composable
private fun Results(attempts: List<JSONObject>, onBack: () -> Unit) {
    BackHandler { onBack() }
    LazyColumn(Modifier.fillMaxSize().background(Look.Ground).padding(16.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
        item {
            Text("Results", fontSize = 28.sp, fontWeight = FontWeight.Bold, color = Look.Ink)
            Text("Numbers only, locked on this phone.", fontSize = 14.sp, color = Look.Ink)
            OutlinedButton(onClick = onBack, modifier = Modifier.fillMaxWidth().height(52.dp)) { Text("Back", fontSize = 18.sp) }
        }
        items(attempts.reversed()) { a ->
            Card(Modifier.fillMaxWidth(), colors = CardDefaults.cardColors(containerColor = Look.Surface, contentColor = Look.Ink), border = androidx.compose.foundation.BorderStroke(Look.LineWidth, Look.Line)) {
                Column(Modifier.padding(14.dp)) {
                    Text("${clock(a.optLong("time"))} · ${a.optString("tag")} · ${a.optString("camera")} camera", fontSize = 14.sp)
                    val title = a.optString("title")
                    Text(title, fontSize = 20.sp, fontWeight = FontWeight.Bold, color = if (resultGood(title)) Look.Ok else Look.Bad)
                    a.optJSONObject("aura_scores")?.let { o -> Text("AuraFace: " + o.keys().asSequence().joinToString { "$it %.3f".format(o.getDouble(it)) }, fontSize = 15.sp) }
                    Text("Light: ${a.optString("light", "none")} · brightened frames ${a.optInt("enhanced_frames")}", fontSize = 15.sp)
                    a.optJSONArray("stranger_top5")?.optJSONObject(0)?.let { s -> Text("Closest of ${a.optInt("people_total")} people's strangers: %.3f".format(s.optDouble("aura")), fontSize = 15.sp) }
                    a.optJSONObject("shape")?.let { o -> Text("Shape distance: " + o.keys().asSequence().joinToString { "$it %.2f".format(o.getDouble(it)) }, fontSize = 15.sp) }
                    Text("Flat check: ${a.opt("flat")} · blinks ${a.optInt("blinks")} · %.1f s".format(a.optDouble("seconds")), fontSize = 15.sp)
                }
            }
        }
    }
}

private fun clock(t: Long): String = com.example.erp.core.Format.dayTime(java.time.LocalDateTime.ofInstant(java.time.Instant.ofEpochMilli(t), java.time.ZoneId.systemDefault()))
