"""mobile-native module: the native Android app stays neutral and keeps its safety rules.

The Kotlin code has its own unit tests (`gradle checkAll` in mobile-native). These checks run without Android
tools, so every contributor and the repository check see at once when a protection is removed.
"""
import ast
import importlib.util
import json
from pathlib import Path
import re
import unittest

ROOT = Path(__file__).resolve().parents[1]
NATIVE = ROOT / 'mobile-native'
APP = NATIVE / 'app/src/main'
KOTLIN = APP / 'kotlin/com/example/erp/app'
# The test material (stand-ins, made-up data, the face trial page) lives in the test build's own folder only.
TEST_ONLY = NATIVE / 'app/src/debug/kotlin/com/example/erp/app'
RELEASE_PARTS = NATIVE / 'app/src/release/kotlin/com/example/erp/app/TestParts.kt'


class MobileNativeTests(unittest.TestCase):
    def test_app_identity_is_neutral_and_set_privately(self):
        build = (NATIVE / 'app/build.gradle.kts').read_text(encoding='utf-8')
        self.assertIn('providers.gradleProperty("erpAppId").getOrElse("com.example.erp.next")', build)
        self.assertIn('minSdk = 28', build)
        # b63: the app's name is the company's: set privately (erpAppName), never in this repository; default "ERP".
        self.assertIn('val appName = providers.gradleProperty("erpAppName").getOrElse("").trim()', build)
        self.assertIn('resValue("string", "app_name", appName.ifEmpty { "ERP" })', build)
        self.assertIn('buildConfigField("String", "APP_NAME", "\\"$appName\\"")', build)
        self.assertIn('resValues = true', build)
        self.assertIn('if (production && providers.gradleProperty("erpAppName").getOrElse("").isBlank()) {', build)
        self.assertNotIn('erpAppName', (NATIVE / 'gradle.properties').read_text(encoding='utf-8'))
        # P331 (the owner, 22 Dec 2026): whom the reports' notice names is private too: read as the app's name is, and an app
        # with a server is not made without it; the message never repeats a value.
        self.assertIn('val reportsContact = providers.gradleProperty("erpReportsContact").getOrElse("").trim()', build)
        self.assertIn('buildConfigField("String", "REPORTS_CONTACT", "\\"$reportsContact\\"")', build)
        self.assertIn('Regex("(assemble|bundle|package)(Debug|Release)").matches(it.name)', build)
        self.assertIn('        reportsContactProblem(providers.gradleProperty("erpServer").getOrElse(""), providers.gradleProperty("erpReportsContact").getOrElse(""))?.let { throw GradleException(it) }\n    }\n}\n', build)
        self.assertNotIn('erpReportsContact', (NATIVE / 'gradle.properties').read_text(encoding='utf-8'))
        activity = (KOTLIN / 'MainActivity.kt').read_text(encoding='utf-8')
        self.assertEqual(activity.count('noticeDue = account.reportsNoticeDue()\n'), 2)
        order = [activity.index(branch) for branch in ('if (signingOut) {\n', '} else if (!Session.isOpen) {', '} else if (view != null && front != null) {', '} else if (view != null && noticeDue) {', '} else if (view != null) AppFrame(')]
        self.assertEqual(order, sorted(order))
        # Every way the app sends waiting work (unlock, return, network) stops while a sign-out's wipe is due.
        self.assertIn('private fun sendWaiting(wait: Boolean = false) {\n        if (!Session.isOpen || account.signOutDue) return\n', activity)
        self.assertIn('account.reportsNoticeRead()\n                            noticeDue = false\n', activity)
        # No name written in a resource: the launcher label comes only from the build value.
        for xml in (NATIVE / 'app/src').rglob('*.xml'):
            self.assertNotIn('name="app_name"', xml.read_text(encoding='utf-8'), xml)
        self.assertIn('android:label="@string/app_name"', (APP / 'AndroidManifest.xml').read_text(encoding='utf-8'))
        self.assertIn('const val DEFAULT = "ERP"', (NATIVE / 'core/src/main/kotlin/com/example/erp/core/Welcome.kt').read_text(encoding='utf-8'))
        self.assertIn('Title(facts.appName, centre = true)', (KOTLIN / 'WelcomeScreen.kt').read_text(encoding='utf-8'))
        self.assertIn('"Approve $appName for ${item.personName}', (NATIVE / 'core/src/main/kotlin/com/example/erp/core/SignupCheck.kt').read_text(encoding='utf-8'))

    def test_the_sign_in_returns_to_signed_in_and_the_app_link_follows_the_setting(self):
        # Contract 64089e43b406 (#218 1dd261c8): the return path is /signed-in; /app/signed-in is refused there.
        build = (NATIVE / 'app/build.gradle.kts').read_text(encoding='utf-8')
        self.assertIn('providers.gradleProperty("erpAppLinkPath").getOrElse("/signed-in")', build)
        self.assertIn('manifestPlaceholders["appLinkPath"] = linkPath', build)
        self.assertIn('buildConfigField("String", "APP_LINK_PATH", "\\"$linkPath\\"")', build)
        manifest = (APP / 'AndroidManifest.xml').read_text(encoding='utf-8')
        self.assertIn('<data android:path="${appLinkPath}" />', manifest)
        self.assertNotIn('/app/signed-in', manifest)
        # P392: the chat and mail clients' returns are read inside the app, so no link opens it for them; no private
        # scheme in any build (every <data android:scheme> is https).
        self.assertIn('providers.gradleProperty("erpChatLinkPath").getOrElse("/chat-signed-in")', build)
        self.assertEqual(re.findall(r'<data android:path="([^"]+)"', manifest), ['${appLinkPath}', '/erp-mobile-invite'])
        self.assertNotRegex(build, r'manifestPlaceholders\["(chat|mail)LinkPath"\]')
        self.assertIn('check(returns == linkPaths)', build)
        self.assertEqual(set(re.findall(r'android:scheme="([^"]+)"', manifest)), {'https'})
        activity = (KOTLIN / 'MainActivity.kt').read_text(encoding='utf-8')
        self.assertNotRegex(activity, r'isChatReturn|isReturn|chatLink\.returned|mail\.returned')
        core = (NATIVE / 'core/src/main/kotlin/com/example/erp/core/ChatConnect.kt').read_text(encoding='utf-8')
        self.assertIn('fun returnAllowed(link: String): Boolean = httpsLink(link)', core)

    def test_the_apps_own_client_alone_sends_its_version_and_every_write_its_id(self):
        # P158, P157: X-App-Version from HttpTransport only (never from web content: the app shows no web page).
        transport = (KOTLIN / 'HttpTransport.kt').read_text(encoding='utf-8')
        self.assertIn('connection.setRequestProperty("X-App-Version", appVersion)', transport)
        self.assertIn('connection.setRequestProperty("X-Request-ID", trackingId)', transport)
        for path in APP.rglob('*.kt'):
            text = path.read_text(encoding='utf-8')
            self.assertNotIn('WebView', text, path.name)
            if path.name != 'HttpTransport.kt':
                self.assertNotIn('setRequestProperty("X-App-Version"', text, path.name)

    def test_the_icon_is_our_own_neutral_mark_in_the_accent_colour(self):
        manifest = (APP / 'AndroidManifest.xml').read_text(encoding='utf-8')
        self.assertIn('android:icon="@mipmap/ic_launcher"', manifest)
        icon = (APP / 'res/mipmap-anydpi/ic_launcher.xml').read_text(encoding='utf-8')
        for layer in ('<background android:drawable="@color/icon_ground"', '<foreground ', '<monochrome '):
            self.assertIn(layer, icon)
        themes = (APP / 'res/values/themes.xml').read_text(encoding='utf-8')
        palette = (NATIVE / 'core/src/main/kotlin/com/example/erp/core/Palette.kt').read_text(encoding='utf-8')
        self.assertIn('<color name="icon_ground">#0D3B2E</color>', themes)
        self.assertIn('0x0D3B2E', palette, 'the icon ground is the accent of the day look')
        # Vector drawings only: no picture files that could carry a brand.
        pictures = [p.name for p in (APP / 'res').rglob('*') if p.suffix.lower() in ('.png', '.jpg', '.jpeg', '.webp')]
        self.assertEqual(pictures, [])

    def test_nothing_leaves_the_phone_by_backup_or_screenshot(self):
        manifest = (APP / 'AndroidManifest.xml').read_text(encoding='utf-8')
        self.assertIn('android:allowBackup="false"', manifest)
        self.assertIn('android:dataExtractionRules="@xml/no_backup"', manifest)
        rules = (APP / 'res/xml/no_backup.xml').read_text(encoding='utf-8')
        for part in ('cloud-backup', 'device-transfer'):
            block = rules.split(f'<{part}>')[1].split(f'</{part}>')[0]
            self.assertEqual(set(re.findall(r'<exclude domain="(\w+)"', block)),
                             {'root', 'file', 'database', 'sharedpref', 'external'}, part)
        self.assertNotIn('<include', rules)
        # Screenshots are blocked in every build for people; only a test build, on made-up data, allows them.
        for page in ('MainActivity.kt', 'RingActivity.kt', 'EraseActivity.kt'):  # the app, its full page over a locked phone, the erase page
            self.assertIn('if (!BuildConfig.DEBUG) window.setFlags(WindowManager.LayoutParams.FLAG_SECURE, WindowManager.LayoutParams.FLAG_SECURE)', (KOTLIN / page).read_text(encoding='utf-8'), page)

    def test_b68_no_photo_button_the_entry_photo_in_memory_and_held_faces_sealed(self):
        # Cleanup 2.47 (MD): no "Take the photo" button anywhere in the camera; the photo is taken by itself.
        camera = (KOTLIN / 'FaceCamera.kt').read_text(encoding='utf-8')
        self.assertNotIn('MainButton("Take the photo"', camera)
        self.assertIn('LaunchedEffect(autoShot) { if (autoShot > 0) take() }', camera)
        # Cleanup 2.40: the entry's photo is read into memory only and decoded there; never written to a file.
        attendance = (KOTLIN / 'ServerAttendance.kt').read_text(encoding='utf-8')
        self.assertIn('photo = { name, done -> scope.launch { done(withContext(Dispatchers.IO) { server.photo(name) }) } }', attendance)
        transport = (KOTLIN / 'HttpTransport.kt').read_text(encoding='utf-8')
        # b83: the body of the call is pictureOn (run within the call's total limit).
        picture = transport.split('open fun picture(')[1].split('\n    }\n')[0] + transport.split('private fun pictureOn(')[1].split('\n    }\n')[0]
        self.assertIn('connection.instanceFollowRedirects = false', picture)
        self.assertNotRegex(picture, r'FileOutputStream|MediaStore|openFileOutput|\bLog\.')
        team = (KOTLIN / 'TeamScreen.kt').read_text(encoding='utf-8')
        shown = team.split('shown != null -> {')[1].split('Image(shown')[0]
        self.assertIn('KeepOffScreenshots()', shown, 'a shown entry photo is kept off screenshots in every build')
        self.assertIn('MOST_PIXELS) return null', attendance)
        # Cleanup 2.65 c, h: the held faces are plain numbers, sealed with the same Seal and the same file name.
        faces = (KOTLIN.parent / 'face/PhoneFaces.kt').read_text(encoding='utf-8')
        self.assertIn('private fun keepFaces(context: Context, set: FaceSet) = write(context, FACES, HeldFaces.encode(set))', faces)
        self.assertIn('val sealed = try { Seal.seal(dataKey, name, plain) } finally { dataKey.fill(0) }', faces)

    def test_the_face_files_are_checked_and_never_in_a_backup(self):
        # P135: the downloaded face files and faces live in the no-backup folder; MiniFASNet's sums are the manifest's.
        files = (KOTLIN.parent / 'face/FaceFiles.kt').read_text(encoding='utf-8')
        phone = (KOTLIN.parent / 'face/PhoneFaces.kt').read_text(encoding='utf-8')
        trial = (KOTLIN.parent / 'face/Trial.kt').read_text(encoding='utf-8')
        self.assertIn('noBackupFilesDir, DIR', files)
        self.assertIn('noBackupFilesDir, DIR', phone)
        self.assertIn('class FasModel(val file: String, val scale: Double)', trial)
        self.assertNotIn('895b6c1eed51a91590be893911ef96c832f122f224583f62af1fa15f8ab9a6f6', trial)
        self.assertIn('if (sum != f.sha256)', files, 'a whole file is used only with the manifest sum')

    def test_only_the_permissions_the_app_uses(self):
        manifest = (APP / 'AndroidManifest.xml').read_text(encoding='utf-8')
        # b144: MapLibre's Wi-Fi state permission is removed from the merged manifest (the fence map reads only a file).
        self.assertEqual(re.findall(r'uses-permission android:name="android\.permission\.(\w+)" tools:node="remove"', manifest), ['ACCESS_WIFI_STATE'])
        self.assertEqual(re.findall(r'uses-permission android:name="android\.permission\.(\w+)"(?! tools:node="remove")', manifest), ['INTERNET', 'ACCESS_NETWORK_STATE', 'POST_NOTIFICATIONS', 'USE_FULL_SCREEN_INTENT', 'SYSTEM_ALERT_WINDOW', 'REQUEST_IGNORE_BATTERY_OPTIMIZATIONS', 'RECEIVE_BOOT_COMPLETED', 'USE_BIOMETRIC', 'ACCESS_FINE_LOCATION', 'ACCESS_COARSE_LOCATION', 'ACCESS_BACKGROUND_LOCATION', 'CAMERA', 'BLUETOOTH', 'BLUETOOTH_ADMIN', 'BLUETOOTH_ADVERTISE', 'REQUEST_INSTALL_PACKAGES'])
        # Photos stay in memory; the one provider removed is a library's. The one provider of our own hands a project
        # file opened from Drive to another app (test_drive_files_never_leave_the_apps_private_storage).
        # b120: Firebase's automatic start (no settings file here) goes too; the alerts start their own FirebaseApp.
        self.assertEqual(re.findall(r'<provider android:name="([\w.]+)"[^>]*tools:node="remove"', manifest), ['ai.onnxruntime.TelemetryInitializer', 'com.google.firebase.provider.FirebaseInitProvider'])
        self.assertEqual(manifest.count('<provider'), 3)
        # MediaPipe's usage statistics to Google are blocked (MD, 30 Nov): the transport's only backend is removed.
        self.assertIn('android:name="com.google.android.datatransport.runtime.backends.TransportBackendDiscovery" tools:node="remove"', manifest)
        # And Google's logging addresses are refused outright, for MediaPipe's own uploader in its engine (MD, 30 Nov).
        self.assertIn('android:networkSecurityConfig="@xml/network_security"', manifest)
        security = (APP / 'res/xml/network_security.xml').read_text(encoding='utf-8')
        self.assertIn('<base-config cleartextTrafficPermitted="false">', security)
        # ONNX Runtime's usage statistics to Microsoft (the voice engine, 1 Dec) are refused the same way.
        for host in ('play.googleapis.com', 'firebaselogging.googleapis.com', 'firebaselogging-pa.googleapis.com', 'events.data.microsoft.com'):
            self.assertIn(f'<domain includeSubdomains="true">{host}</domain>', security)
        self.assertIn('<pin digest="SHA-256">AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=</pin>', security)
        senses = (KOTLIN / 'PhoneSenses.kt').read_text(encoding='utf-8')
        self.assertIn('securePolicy = SecureFlagPolicy.SecureOn', senses)
        self.assertEqual(manifest.count('android:exported="true"'), 1, 'only the launcher screen is open')

    def test_the_app_declares_nothing_that_play_protect_blocks_from_a_web_page(self):
        # Google Play Protect blocks installing an app from a web page once it declares any of these. The merged
        # manifest (libraries included) is checked in app/build.gradle.kts before every APK; this keeps that check whole.
        gradle = (NATIVE / 'app/build.gradle.kts').read_text(encoding='utf-8')
        blocked = gradle.split('val blockedByPlayProtect = ')[1].split('androidComponents')[0]
        sources = [p for p in (NATIVE / 'app/src').rglob('AndroidManifest.xml')]
        for name in ('RECEIVE_SMS', 'READ_SMS', 'SEND_SMS', 'RECEIVE_MMS', 'RECEIVE_WAP_PUSH', 'BIND_NOTIFICATION_LISTENER_SERVICE', 'BIND_ACCESSIBILITY_SERVICE',
                     'android.service.notification.NotificationListenerService', 'android.accessibilityservice.AccessibilityService'):
            self.assertIn(f'"{name}"', blocked)
            for path in sources:
                self.assertNotIn(name, path.read_text(encoding='utf-8'), path)
        self.assertIn('it.name == "package$name" || it.name == "package${name}Bundle" }.configureEach { dependsOn(check) }', gradle)

    def test_the_number_receiver_hears_nothing_and_keeps_nothing_else(self):
        # S6 (b88), without the SMS permission: no listener, never reading older messages, never sending one, never the
        # default SMS app. An updated phone may still have the old listener switched on in its settings: the app must
        # not name it, since Android throws for a component that is not in the manifest.
        manifest = (APP / 'AndroidManifest.xml').read_text(encoding='utf-8')
        for never in ('_SMS', 'READ_PHONE_NUMBERS', 'READ_PHONE_STATE', 'READ_CALL_LOG', 'android.provider.Telephony', 'android.intent.action.SENDTO', 'WAP_PUSH_DELIVER', 'RESPOND_VIA_MESSAGE'):
            self.assertNotIn(never, manifest)
        for path in (APP / 'kotlin').rglob('*.kt'):
            for gone in ('RECEIVE_SMS', 'SmsIn', 'setComponentEnabledSetting', 'provider.Telephony'):
                self.assertNotIn(gone, path.read_text(encoding='utf-8'), path.name)
        # The app opens the receiver page without `hears`, so it never checks in as a phone that works.
        self.assertIn('state.receiver?.let { ReceiverScreen(it, onLeave = { onTool(null) }) }', (KOTLIN / 'AppFrame.kt').read_text(encoding='utf-8'))
        inbox = (KOTLIN / 'ReceiverInbox.kt').read_text(encoding='utf-8')
        # No log, no trace, no plain file: a message is sealed in the safe or in memory, until the server's ok.
        for word in ('Log.', 'Tracer', 'tracer', 'getSharedPreferences', 'openFileOutput', 'File(', 'println', 'SmsManager', 'Telephony.Sms.Inbox', 'contentResolver', 'RoleManager'):
            self.assertNotIn(word, inbox, word)
        self.assertIn('Safe(context, FILE).put(if (to == null) emptyMap() else mapOf(to to encode(items)), ', inbox)
        self.assertEqual(inbox.count('encode(items)'), 1)
        # Switched by the server's answers only: every assignment of `granted` tells the inbox; every wipe empties it.
        self.assertIn('ReceiverInbox.follow(app, value)', (KOTLIN / 'Account.kt').read_text(encoding='utf-8'))
        self.assertIn('ReceiverInbox.forget(context)', (KOTLIN / 'ReceiverScreen.kt').read_text(encoding='utf-8'))
        self.assertEqual((KOTLIN / 'PhoneLock.kt').read_text(encoding='utf-8').count('ReceiverChip.forget(app)'), 2)

    def test_drive_files_never_leave_the_apps_private_storage(self):
        # Drive door A (core DriveFiles DF9 to DF15): a file opened lives in a random folder of the app's private
        # storage, is checked before it shows, opens inside the app or goes to another app read only for one opening,
        # and is deleted on return, at lock, at start and in every wipe. Never public storage, never a web page.
        manifest = (APP / 'AndroidManifest.xml').read_text(encoding='utf-8')
        provider = manifest.split('android:name="androidx.core.content.FileProvider"')[1].split('</provider>')[0]
        self.assertIn('android:exported="false"', provider)
        self.assertIn('android:grantUriPermissions="true"', provider)
        self.assertIn('android:authorities="${applicationId}.files"', provider)
        self.assertIn('android:resource="@xml/file_paths"', provider)
        paths = (APP / 'res/xml/file_paths.xml').read_text(encoding='utf-8')
        self.assertEqual(re.findall(r'<([\w-]+-path) name="(\w+)" path="([^"]*)" />', paths), [('files-path', 'open', 'drive-open/')])
        for wide in ('root-path', 'external-path', 'external-files-path', 'cache-path', 'external-media-path'):
            self.assertNotIn(wide, paths)
        kotlin = ''.join(p.read_text(encoding='utf-8') for p in (NATIVE / 'app/src/main/kotlin').rglob('*.kt'))
        for public in ('MediaStore', 'DownloadManager', 'getExternalStorage', 'getExternalFilesDir', 'Environment.DIRECTORY', 'WebView', 'FLAG_GRANT_WRITE_URI_PERMISSION', 'FLAG_GRANT_PERSISTABLE_URI_PERMISSION', 'EXTRA_STREAM'):
            self.assertNotIn(public, kotlin, public)
        self.assertNotIn('WRITE_EXTERNAL_STORAGE', manifest)
        self.assertNotIn('READ_EXTERNAL_STORAGE', manifest)
        files = (KOTLIN / 'ServerFiles.kt').read_text(encoding='utf-8')
        # Read only for one opening, taken back on return; the bytes checked before anything shows them.
        self.assertIn('.addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)', files)
        self.assertIn('context.revokeUriPermission(uri, Intent.FLAG_GRANT_READ_URI_PERMISSION)', files)
        self.assertIn('else -> if (DriveFiles.sameFile(sha, file.size, digest, length)) DriveGot.Yes(part) else DriveGot.No(DriveFiles.DAMAGED)', files)
        self.assertIn('null -> DriveGot.No(DriveFiles.LOST)', files)
        # A picture is read from the file with its pixels capped, never whole into memory; a PDF page is capped too.
        opener = (KOTLIN / 'FileOpen.kt').read_text(encoding='utf-8')
        self.assertNotIn('readBytes', opener)
        # R26: however large the picture, only a scaled-down copy is decoded (never more than MAX_PIXELS).
        self.assertIn('pixels / (sample.toLong() * sample) > DriveOpen.MAX_PIXELS', opener)
        self.assertIn('DriveOpen.MAX_PIXELS / width', opener)
        # DF22: an app to install never goes to another app.
        self.assertIn('installable(file) -> DriveView.NOT_SHOWN', (NATIVE / 'core/src/main/kotlin/com/example/erp/core/DriveFiles.kt').read_text(encoding='utf-8'))
        # A fetch keeps its folder only when the file came whole with the app still open (DF14); else it deletes it itself.
        for fetch in (files, (KOTLIN / 'ApprovalDocumentPage.kt').read_text(encoding='utf-8')):
            self.assertIn('return DriveOpen.keptOnlyOpen(folder) {', fetch)
        self.assertIn('fun gone(folder: File): Boolean = !Session.isOpen || !folder.isDirectory', opener)
        self.assertIn('stays = got is DriveGot.Yes && !gone(folder)', opener)
        self.assertRegex(opener, r'finally \{\s+if \(!stays\) folder\.deleteRecursively\(\)')
        self.assertIn('DriveView.NOT_SHOWN', files)
        # DF21: a refused certificate or a wrong phone date is said as everywhere else, never "no signal".
        self.assertIn('is Fetched.Unsafe -> DriveGot.No(got.sentence)', files)
        self.assertIn('is Reply.Unsafe -> DriveGot.No(reply.sentence)', (NATIVE / 'core/src/main/kotlin/com/example/erp/core/DriveFiles.kt').read_text(encoding='utf-8'))
        # Share sends text, never the file.
        self.assertIn('Intent(Intent.ACTION_SEND).setType("text/plain").putExtra(Intent.EXTRA_TEXT, text)', files)
        # Deleted at lock and at start (the activity), in every wipe (Account), and when Files is left.
        self.assertIn('lifecycleScope.launch { DriveOpen.sweepAtLock(applicationContext) }', (KOTLIN / 'MainActivity.kt').read_text(encoding='utf-8'))
        # b83: also at a start by a push alone (no activity): the process's own start.
        app_start = (KOTLIN / 'AlertCenter.kt').read_text(encoding='utf-8').split('class ErpApp')[1].split('\n}\n')[0]
        self.assertIn('DriveOpen.sweep(this)', app_start)
        self.assertIn('snapshotFlow { Session.isOpen }.collect { open -> if (!open) sweep(context) }', (KOTLIN / 'FileOpen.kt').read_text(encoding='utf-8'))
        self.assertIn('forgetServerFiles(app)', (KOTLIN / 'Account.kt').read_text(encoding='utf-8'))
        self.assertIn('DisposableEffect(Unit) { onDispose { DriveOpen.sweep(context) } }', files)
        # The private storage is in no backup.
        backup = (APP / 'res/xml/no_backup.xml').read_text(encoding='utf-8')
        self.assertIn('<exclude domain="file" />', backup)

    def test_a_message_that_names_an_action_must_carry_one(self):
        parts = (KOTLIN / 'Parts.kt').read_text(encoding='utf-8')
        # The action message cannot be built without its action; the plain status line has no click.
        self.assertRegex(parts, r'fun ActionMessage\(kind: StatusKind, text: String, actionLabel: String, onAct: \(\) -> Unit')
        # Status lines, pills and notice cards only tell; none of them can be tapped.
        for block in ('Status', 'Pill', 'Notice'):
            body = parts.split(f'fun {block}(')[1].split('\n}\n')[0]
            self.assertNotIn('clickable', body, block)
            self.assertNotIn('onClick', body, block)

    def test_status_tints_are_part_of_the_tested_palette(self):
        palette = (NATIVE / 'core/src/main/kotlin/com/example/erp/core/Palette.kt').read_text(encoding='utf-8')
        look = (NATIVE / 'core/src/test/kotlin/com/example/erp/core/LookTest.kt').read_text(encoding='utf-8')
        for tint in ('okSoft', 'warnSoft', 'badSoft'):
            self.assertIn(f'val {tint}: Long', palette)
            self.assertIn(f'look.{tint}', look, f'the contrast test covers {tint}')

    def test_the_bar_is_the_five_agreed_places_and_unfinished_ones_stay_out_of_the_real_app(self):
        frame = (KOTLIN / 'AppFrame.kt').read_text(encoding='utf-8')
        block = frame.split('enum class Place')[1].split('\n}')[0]
        # The owner's bar of 29 November 2026, in the owner's order.
        self.assertEqual(re.findall(r'^    ([A-Z]+)\("(\w+)"', block, re.M),
                         [('COCKPIT', 'Cockpit'), ('TASKS', 'Tasks'), ('INBOX', 'Inbox'), ('CHAT', 'Chat'), ('MORE', 'More')])
        # More, Inbox (with the server's, MD 1 Dec), Tasks (with the server's, MD 2 Dec) and Cockpit (with the server's, P150) are
        # finished; the others exist in test builds only until their real screens do. P387: the phone test's release has the
        # real Chat (and Mail) as well, handed in by the activity; a production release never.
        self.assertEqual(re.findall(r'^    ([A-Z]+)\([^\n]*testOnly = true[,)]', block, re.M), ['CHAT'])
        # A real build has Inbox, Tasks and Cockpit only with the server's part: without it, never the stand-in.
        self.assertIn('val serverOnly = { place: Place -> !state.testBuild && ((place == Place.INBOX && state.inbox == null) || (place == Place.TASKS && state.tasks == null) || (place == Place.COCKPIT && (state.cockpit == null || state.attendance == null))) }', frame)
        self.assertIn('if (server != null) ServerTasksScreen(server.first, server.second, sign, settings, onCount = { counts[Place.TASKS] = it; lastRead.remove(Place.TASKS) }, keys = keys,', frame)
        # b120: Tasks' own reading takes the same path to the bar as Inbox's (a copy: as last read; nothing read: none).
        self.assertIn('if (!asLastRead) { counts.remove(Place.TASKS); lastRead.remove(Place.TASKS) } else if (Place.TASKS in counts) lastRead[Place.TASKS] = true', frame)
        self.assertIn('if (OfflineReads.hidden()) {\n                lastRead.keys.toList().forEach { counts.remove(it) }', frame)
        self.assertNotIn('ComingScreen', frame)
        # The app opens on the first place this build shows: Cockpit, the first of the bar. A stored or asked-for
        # place that this build does not show falls back to the same first one.
        self.assertIn('var chosen by rememberSaveable { mutableStateOf(places.first()) }', frame)
        self.assertIn('val place = chosen.takeIf { it in places } ?: places.first()', frame)
        # Everything behind More has a screen. Mail and HR live there, under "Work".
        tool_block = frame.split('enum class Tool')[1].split('\n}')[0]
        tools = re.findall(r'^    ([A-Z_]+)\("', tool_block, re.M)
        # SESSIONS (the kill switch, P183) is shown only with the server's part (`state.sessions`), like PRESENCE.
        # ACCESS (AD0, AD1: Access requests, the admin and a project manager) likewise only with `state.accessRequests`.
        # EXCEPTIONS (AD3: Attendance exceptions, the admin, HR and a project manager) only with `state.exceptions`.
        # TEAMS (A3, b112: team requests, who asks for teams) only with `state.teams`.
        self.assertEqual(tools, ['ATTENDANCE', 'TEAM', 'FACES', 'MAIL', 'HR', 'FACE_CHECKS', 'FILES', 'PRESENCE', 'WALK', 'TEAMS', 'EXCEPTIONS', 'HR_PEOPLE', 'ALERTS', 'SESSIONS', 'DISPLAY', 'PHONE', 'NUMBER', 'TRACE', 'COMPUTER', 'LICENCES', 'DELEGATION', 'WELCOME', 'FACE_TEST', 'FACE_PHONE', 'ADMIN_HOME', 'ACCESS', 'PHONES', 'RECEIVERS', 'PEOPLE', 'ADMIN_SETTINGS', 'SITES', 'ZONES', 'INVITE', 'SETTINGS'])
        # ADMIN_HOME (the admin's start page), PEOPLE, ADMIN_SETTINGS and SITES (b113, the admin's jobs on the phone) only for the admin, on a server with their calls.
        self.assertIn('(it !in setOf(Tool.ADMIN_HOME, Tool.PEOPLE, Tool.ADMIN_SETTINGS, Tool.SITES) || (state.adminLists != null && state.adminPhone))', frame)
        self.assertIn('(it != Tool.SESSIONS || state.sessions != null)', frame)
        # ZONES (P215, b86: Site zones, the admin and a project manager) only with `state.zones`, never a stand-in.
        self.assertIn('(it != Tool.ZONES || state.zones != null)', frame)
        self.assertIn('(it != Tool.TEAMS || state.teams != null)', frame)
        # WALK (b91: Walk a site) only while `granted` holds an invitation to walk a site.
        self.assertIn('(it != Tool.WALK || state.walk?.grants()?.isNotEmpty() == true)', frame)
        self.assertIn('(it != Tool.ACCESS || state.accessRequests != null)', frame)
        self.assertIn('(it != Tool.EXCEPTIONS || state.exceptions != null)', frame)
        # R19 (b51, b53): Faces to check only with the server's part for a project manager, never a stand-in; read live
        # (never a kept copy), no screenshot. b99 (S10, FaceQueue Q9): the one photo drawn is the waiting capture's, read
        # by face_queue_photo into memory only (never a file) and dropped with the page.
        self.assertIn('(it != Tool.FACE_CHECKS || state.faceChecks != null)', frame)
        face_checks = (KOTLIN / 'FaceChecksScreen.kt').read_text(encoding='utf-8')
        self.assertIn('KeepOffScreenshots()', face_checks)
        self.assertEqual(len(re.findall(r'\bImage\(', face_checks)), 1)
        self.assertIn('picture(FaceQueue.PHOTO, FaceQueue.photoArgs(capture))', face_checks)
        self.assertIn('onDispose { onScreen.set(false); photo = null;', face_checks)
        self.assertNotRegex(face_checks, r'FileOutputStream|openFileOutput|writeBytes|cacheDir|filesDir|MediaStore')
        self.assertIn('ServerFaceChecks(account.reader, ', (KOTLIN / 'MainActivity.kt').read_text(encoding='utf-8'))
        # Attendance is real: a real build shows it only while someone is signed in, a test build the stand-in otherwise.
        self.assertEqual(re.findall(r'^    ([A-Z]+)\([^\n]*needsServer = true[,)]', tool_block, re.M), ['ATTENDANCE', 'TEAM'])
        self.assertIn('if (server != null) ServerAttendanceScreen(server, sign', frame)
        self.assertIn('if (server != null) ServerTeamScreen(server, sign', frame)
        # What runs against a stand-in is in test builds only: Mail, Delegation, Welcome and the Settings preview. HR is
        # real (read only, Release 1): a real build shows it only with the server's.
        test_tools = re.findall(r'^    ([A-Z_]+)\([^\n]*testOnly = true[,)]', tool_block, re.M)
        self.assertEqual(test_tools, ['MAIL', 'DELEGATION', 'WELCOME', 'FACE_TEST', 'FACE_PHONE', 'INVITE', 'SETTINGS'])
        self.assertIn('(it != Tool.HR || state.testBuild || state.hr != null)', frame)
        # More's three groups and the admin's (AD0); the "Test builds only" group holds nothing a real build shows.
        self.assertIn('enum class Group(val title: String) { WORK("Work"), APP("This phone and the app"), ADMIN("Admin"), TEST("Test builds only") }', frame)
        groups = dict(re.findall(r'^    ([A-Z_]+)\([^\n]*Group\.([A-Z]+)', tool_block, re.M))
        self.assertEqual(groups, {'ATTENDANCE': 'WORK', 'TEAM': 'WORK', 'FACES': 'WORK', 'MAIL': 'WORK', 'HR': 'WORK', 'FILES': 'WORK', 'PRESENCE': 'WORK', 'WALK': 'WORK', 'TEAMS': 'WORK', 'EXCEPTIONS': 'WORK', 'HR_PEOPLE': 'WORK', 'READ_RECORD': 'WORK', 'MAILBOXES': 'WORK', 'ALERTS': 'APP', 'SESSIONS': 'APP', 'DISPLAY': 'APP', 'PHONE': 'APP', 'NUMBER': 'APP', 'RECEIVER': 'APP', 'TRACE': 'APP', 'COMPUTER': 'APP', 'LICENCES': 'APP', 'ADMIN_HOME': 'ADMIN', 'ACCESS': 'ADMIN', 'INSTALLED': 'ADMIN', 'PHONES': 'ADMIN', 'RECEIVERS': 'ADMIN', 'PEOPLE': 'ADMIN', 'ADMIN_SETTINGS': 'ADMIN', 'COMPUTER_CHANGE': 'ADMIN', 'SITES': 'ADMIN', 'ZONES': 'ADMIN', 'FACE_CHECKS': 'WORK', 'FACE_TEST': 'TEST', 'FACE_PHONE': 'TEST',
                                  'DELEGATION': 'TEST', 'WELCOME': 'TEST', 'INVITE': 'TEST', 'SETTINGS': 'TEST'})
        for tool, group in groups.items():
            if group == 'TEST':
                self.assertIn(tool, test_tools)
        # Mail and HR bring their own way back, so they are drawn before the others; every other tool has its branch.
        self.assertIn('if (tool == Tool.MAIL) {\n        mail { onTool(null) }', frame)
        self.assertIn('else MadeUp(madeUp) { TestParts.Mail(', frame)
        self.assertIn('if (server != null) ServerMailScreen(server, settings,', frame)
        self.assertIn('if (tool == Tool.HR) {\n        val server = state.hr\n        if (server != null) ServerHrScreen(server, onLeave = { onTool(null) }, settings = settings, sign = sign)\n        else MadeUp(madeUp) { TestParts.Hr(', frame)
        self.assertIn('if (tool == Tool.ATTENDANCE) {', frame)
        self.assertIn('if (tool == Tool.TEAM) {', frame)
        self.assertIn('if (tool == Tool.FACES) {', frame)
        # Away-day incidents (P173): only with the server's list, never a stand-in.
        main_src = (NATIVE / 'app/src/main/kotlin/com/example/erp/app/MainActivity.kt').read_text(encoding='utf-8')
        self.assertIn('decide = ::decide,', main_src)  # b95 Opus: MainActivity passes the real decision question
        self.assertIn('if (tool == Tool.PRESENCE) {\n        state.presence?.let { PresenceScreen(it, decide, onLeave = { onTool(null) }, open = incident) }', frame)
        self.assertIn('(it != Tool.PRESENCE || state.presence != null)', frame)
        # The kill switch (P183): only with the server's part, never a stand-in.
        self.assertIn('if (tool == Tool.SESSIONS) {\n        state.sessions?.let { SessionsScreen(it, act, admin = state.sessionsAdmin, onLeave = { onTool(null) }) }', frame)
        # Verify my number (P184): only with the server's part, never a stand-in; the app never sends the SMS itself.
        self.assertIn('if (tool == Tool.NUMBER) {\n        state.numberCheck?.let { NumberCheckScreen(it, act, onLeave = { onTool(null) }) }', frame)
        self.assertIn('(it != Tool.NUMBER || state.numberCheck != null)', frame)
        # Files (Drive door A): only with the server's part, never a stand-in.
        self.assertIn('if (tool == Tool.FILES) {\n        state.files?.let { FilesScreen(it, onLeave = { onTool(null) }', frame)
        self.assertIn('(it != Tool.FILES || state.files != null)', frame)
        # Access requests (AD0, AD1): only with the server's part for the admin or a project manager, never a stand-in.
        self.assertIn('if (tool == Tool.ACCESS) {\n        state.accessRequests?.let { AccessRequestsScreen(it, decide, onLeave = { onTool(null) }) }', frame)
        # Phones and Number-check receivers (AD5, AD6; R17): only with the server's part for the admin, never a stand-in.
        self.assertIn('if (tool == Tool.PHONES) {\n        state.adminLists?.let { PhonesScreen(it, act, onLeave = { onTool(null) }, open = incident) }', frame)
        self.assertIn('if (tool == Tool.RECEIVERS) {\n        state.adminLists?.let { ReceiversScreen(it, act, onLeave = { onTool(null) }) }', frame)
        self.assertIn('(it !in setOf(Tool.PHONES, Tool.RECEIVERS) || state.adminLists != null)', frame)
        # The admin's start page: only with the server's part for the admin, never a stand-in.
        self.assertIn('if (tool == Tool.ADMIN_HOME) {\n        state.adminLists?.let { AdminConsoleScreen(shown, adminQueues(state), it, act, state.settingsVersion,', frame)
        # Site zones (P215, b86): only with the server's part for the admin or a project manager, never a stand-in.
        self.assertIn('if (tool == Tool.ZONES) {\n        state.zones?.let { ZonesScreen(it, rememberPhoneSenses().place, act, onLeave = { onTool(null) }, walk = state.walk, open = incident) }', frame)
        self.assertIn('if (tool == Tool.WALK) {\n        state.walk?.let { WalkInvitesScreen(it, rememberPhoneSenses().place, onLeave = { onTool(null) }) }', frame)
        self.assertIn('zones = if (Access.zones((now as? Door.In)?.facts)) serverZones else null,', (KOTLIN / 'MainActivity.kt').read_text(encoding='utf-8'))
        zones_screen = (KOTLIN / 'ZonesScreen.kt').read_text(encoding='utf-8')
        # No screenshot (AdminPage), never kept to send later, every step signed first, the invitation's secret never read.
        self.assertIn('AdminPage(', zones_screen)
        self.assertNotIn('OutboxStore', zones_screen)
        self.assertIn('sign(question) { signed, trouble ->', zones_screen)
        self.assertNotIn('["token"]', zones_screen)
        # Attendance exceptions (AD3): only with the server's part, never a stand-in; no screenshot; every review signed.
        self.assertIn('if (tool == Tool.EXCEPTIONS) {\n        state.exceptions?.let { ExceptionsScreen(it, decide, onLeave = { onTool(null) }, open = incident) }', frame)
        exceptions_screen = (KOTLIN / 'ExceptionsScreen.kt').read_text(encoding='utf-8')
        self.assertIn('KeepOffScreenshots()', exceptions_screen)
        self.assertIn('saver.save(id, ', exceptions_screen)
        self.assertIn('sign("${what.button}: ', exceptions_screen)
        # Teams (A3, b112): only with the server's part, never a stand-in; no screenshot; every request signed.
        self.assertIn('if (tool == Tool.TEAMS) {\n        state.teams?.let { TeamsScreen(it, sign, onLeave = { onTool(null) }) }', frame)
        teams_screen = (KOTLIN / 'TeamsScreen.kt').read_text(encoding='utf-8')
        self.assertIn('KeepOffScreenshots()', teams_screen)
        self.assertIn('sign("Ask for a team: ', teams_screen)
        # Teams' own reads are never kept copies (the plain reader); team_requests is one call and one reader (TeamDecisions).
        self.assertIn('ServerTeams(account.reader, ', (KOTLIN / 'MainActivity.kt').read_text(encoding='utf-8'))
        self.assertIn('TeamDecisions.rows(', teams_screen)
        self.assertNotIn('"team_requests"', (NATIVE / 'core/src/main/kotlin/com/example/erp/core/TeamRequests.kt').read_text(encoding='utf-8'))
        self.assertIn('TeamRequestIds.clear()', (KOTLIN / 'ServerAttendance.kt').read_text(encoding='utf-8'))
        self.assertIn('ExceptionIds.clear()', (KOTLIN / 'ServerAttendance.kt').read_text(encoding='utf-8'))
        activity = (KOTLIN / 'MainActivity.kt').read_text(encoding='utf-8')
        self.assertIn('Intent(Intent.ACTION_SENDTO, Uri.fromParts("smsto", to, null)).putExtra("sms_body", text)', activity)
        self.assertNotIn('SmsManager', activity + frame + (KOTLIN / 'NumberCheckScreen.kt').read_text(encoding='utf-8') + (KOTLIN / 'ReceiversScreen.kt').read_text(encoding='utf-8'))
        self.assertIn('adminLists = if (Access.adminLists((now as? Door.In)?.facts)) serverAdminLists else null,', activity)
        self.assertIn('ServerAdminLists(account.reader, account.transport, account.tracer, openSms = ::openSms, user = { (account.door as? Door.In)?.person?.user })', activity)
        for tool in tools:
            if tool not in ('MAIL', 'HR', 'ATTENDANCE', 'TEAM', 'FACES', 'PRESENCE', 'NUMBER', 'SESSIONS', 'FILES', 'ADMIN_HOME', 'ACCESS', 'EXCEPTIONS', 'HR_PEOPLE', 'PHONES', 'RECEIVERS', 'PEOPLE', 'ADMIN_SETTINGS', 'SITES', 'ZONES', 'WALK', 'TEAMS', 'FACE_CHECKS', 'FACE_TEST', 'FACE_PHONE'):
                # A stand-in may be wrapped in its made-up label (walk R3).
                self.assertRegex(frame, rf'Tool\.{tool} -> (MadeUp\(madeUp\) \{{ )?(\w+Screen|TestParts\.\w+)\(')
        # A module the server switches off only hides; every module name is one the settings know, and More has none,
        # so it always stays.
        settings = (NATIVE / 'core/src/main/kotlin/com/example/erp/core/AppSettings.kt').read_text(encoding='utf-8')
        known = re.findall(r'"(\w+)"', settings.split('val MODULE_NAMES = listOf(')[1].split(')')[0])
        modules = dict(re.findall(r'^    ([A-Z]+)\([^\n]*module = "(\w+)"', block + tool_block, re.M))
        self.assertEqual(modules, {'COCKPIT': 'cockpit', 'TASKS': 'tasks', 'INBOX': 'inbox', 'CHAT': 'chat', 'ATTENDANCE': 'hr', 'TEAM': 'hr', 'FACES': 'hr', 'MAIL': 'mail', 'HR': 'hr', 'FILES': 'drive', 'PRESENCE': 'hr', 'TEAMS': 'hr', 'EXCEPTIONS': 'hr'})
        self.assertLessEqual(set(modules.values()), set(known))
        self.assertIn('MORE("More", "More", R.drawable.ic_more, screen = Screen.MORE),', block)

    def test_the_face_steps_come_in_an_order_nobody_can_guess(self):
        """MD, 1 Dec: random steps. The order and the one request use the phone's secure random, never Kotlin's default."""
        face = {p.name: p.read_text(encoding='utf-8') for p in (APP / 'kotlin/com/example/erp/face').glob('*.kt')}
        trial = face['Trial.kt']
        self.assertIn('internal val UNGUESSABLE = java.security.SecureRandom().asKotlinRandom()', trial)
        self.assertIn('listOf(Step.BLINK, Step.LEFT, Step.RIGHT, Step.UP, Step.DOWN).shuffled(UNGUESSABLE)', trial)
        self.assertIn('listOf(Step.BLINK_ONCE, Step.LITTLE_LEFT, Step.LITTLE_RIGHT).random(UNGUESSABLE)', trial)
        for name, text in face.items():
            self.assertNotRegex(text, r'\.shuffled\(\)|\.random\(\)|Random\.Default|kotlin\.random\.Random', name)

    def test_the_test_material_is_not_in_a_release_build(self):
        """Production plan, piece 1: the stand-ins live in src/debug only; the real build's TestParts draws nothing."""
        main = {p.name: p.read_text(encoding='utf-8') for p in (APP / 'kotlin').rglob('*.kt')}
        for name, text in main.items():
            self.assertNotRegex(text, r'\b\w+PreviewScreen\(|DelegationStandIn|PretendAttendance|FaceTestPage|STAND_IN_', name)
        self.assertEqual(sorted(p.name for p in TEST_ONLY.glob('*Preview.kt')),
                         ['AttendancePreview.kt', 'ChatPreview.kt', 'HrPreview.kt', 'InboxPreview.kt', 'MailPreview.kt',
                          'SettingsPreview.kt', 'TasksPreview.kt', 'TodayPreview.kt', 'WelcomePreview.kt'])
        release = RELEASE_PARTS.read_text(encoding='utf-8')
        self.assertNotRegex(release, r'Preview|StandIn|Pretend|FaceTestPage|example\.com')
        build = (NATIVE / 'app/build.gradle.kts').read_text(encoding='utf-8')
        self.assertIn('tasks.register("checkReleaseContents")', build)
        self.assertIn('(StandIn|Pretend|PreviewKt|FaceTestPage|FasCompare|FasSynthetic|ImageCompare|AuraCompare|InvitedKey)', build)
        self.assertIn('listOf("madeUpTraces", "testInvitation", "Lorg/opencv/")', build)
        # b102: a real build never takes an administrator's invitation: its TestParts refuses and draws nothing.
        self.assertIn('const val invitations = false', release)
        self.assertIn('fun Invite(here: InviteHere?) = Unit', release)
        self.assertFalse((APP.parent / 'release/kotlin/com/example/erp/app/InvitedKey.kt').exists())
        self.assertIn('private val invitations: Boolean = TestParts.invitations,', main['SignUp.kt'])
        self.assertIn('":app:checkReleaseContents"', (NATIVE / 'build.gradle.kts').read_text(encoding='utf-8'))

    def test_phone_reports_are_two_parts_and_the_screen_part_goes_alone(self):
        """P331 (#225, 21 Dec 2026, the owner's change at 10:30Z, the MD's "what sir told follow that"): phone reports in
        the production app, as a log part (PhoneReports.kt) and a screen part (ScreenCapture.kt). The screen part goes
        after the first 3 months by a recorded exception: its file and the two marked lines, nothing else uses it."""
        main = {p.name: p.read_text(encoding='utf-8') for p in (APP / 'kotlin').rglob('*.kt')}
        reports, screens = main['PhoneReports.kt'], main['ScreenCapture.kt']
        self.assertIn('const val METHOD = "erpnext_drive_integrations.phone_app.api.upload_test_report"', reports)
        self.assertIn('const val KIND = "test_report"', reports)
        code = lambda text: '\n'.join(l for l in text.splitlines() if not l.strip().startswith(('*', '/')))
        users = [name for name, text in main.items() if 'ScreenCapture' in code(text) and name != 'ScreenCapture.kt']
        self.assertEqual(users, ['PhoneReports.kt'])
        self.assertEqual([line.strip() for line in reports.splitlines() if 'ScreenCapture' in line and not line.strip().startswith(('*', '/'))],
                         ['private fun installScreens(app: Application) = ScreenCapture.install(app) // screen part',
                          'internal var screenNow: () -> Shot = ScreenCapture::capture // screen part'])
        # Drawn from our own views only: never a recording, never PixelCopy, and the secure flag is never touched.
        self.assertNotRegex(screens, r'MediaProjection|PixelCopy|FLAG_SECURE|setFlags|addFlags|clearFlags')
        self.assertNotRegex(reports, r'MediaProjection|PixelCopy|FLAG_SECURE')
        self.assertEqual(sum(text.count('FLAG_SECURE') for text in main.values()), 9)  # as on main 02b4f654, and the erase page's own line (P323)
        # One fixed, read-only action: the push's kind only.
        self.assertEqual(re.findall(r'data\[("\w+")\]', reports), ['"kind"'])
        alerts = main['AlertCenter.kt']
        self.assertIn('if (PhoneReports.onPush(this, message.data)) return', alerts)
        self.assertIn('PhoneReports.install(this)', alerts)
        self.assertIn('if (door is Door.In) PhoneReports.afterStart(app)', main['Account.kt'])
        # The review of 75484458d: one sign-in per pass (its number read with the person, sent through transportFor),
        # kept reports sealed by their own key that opens while the phone is locked, a 14-day age, a 10-minute push gap.
        # And read first, then send (the review of 53682cd03): no sign-in for the reports before the OK on their notice.
        self.assertIn('account.signedInAs()?.takeIf { account.reportsAllowed() }?.let { (made, who) -> SignedIn(hashOf(context, who, e), made, { account.signInNumber }, account.transportFor(made)) }', reports)
        self.assertRegex(main['Account.kt'], r'@Synchronized\n    fun signedInAs\(\): Pair<Int, String>\? \{\n        if \(door !is Door\.In\) return null')
        # Before a report is looked at, before the call and after it: the same sign-in, and nothing forgotten meanwhile.
        self.assertEqual(reports.count('if (me.now() != me.made || moved(e)) break'), 3)
        # The owner's review of 1b50ab54a: forget moves the epoch first; the writes check it.
        self.assertIn('        epoch.incrementAndGet()\n        val dir = context.noBackupFilesDir', reports)
        # The Opus recheck of 20b86538e: the epoch is read before the person; reading a report never makes a key.
        self.assertIn('internal fun signedIn(context: Context, account: Account, e: Int = epoch.get()): SignedIn? =', reports)
        self.assertEqual(reports.count('.generateKey()'), 1)
        self.assertEqual(reports.count('made())'), 1)
        # The owner and the MD, 22 Dec 2026: a sign-out tries once to send (at most 5 s), then the wipe takes what is left.
        self.assertIn('const val LAST_SEND_MS = 5_000L', reports)
        self.assertIn('internal var lastSendMs: () -> Long = { LAST_SEND_MS }', reports)
        self.assertIn('runCatching { sending.join(lastSendMs()) }', reports)
        out = main['Account.kt'].split('fun signOut(')[1].split('\n    }\n')[0]
        self.assertLess(out.index('PhoneReports.sendLast(app, this)'), out.index('val last = tokens() ?: fresh ?: held'))
        self.assertLess(out.index('PhoneReports.sendLast(app, this)'), out.index('wipe()'))
        self.assertEqual(main['PhoneLock.kt'].count('PhoneReports.forget(app)'), 2)  # a sign-out's forget and the erase
        ended = main['Account.kt'].split('    private fun ended(')[1].split('\n    }\n')[0]
        self.assertIn('\n        PhoneReports.forget(app)\n', ended)
        # Off the main thread; meanwhile nothing of the app can be tapped.
        self.assertIn('        work {\n            val tellServer = try {\n                account.signOut()\n            } finally { // however it ends\n                account.signOutEnded()\n', main['MainActivity.kt'])
        # The Opus review of 15c6ad2a2: the lock is not read while the wipe runs, and always once it has ended.
        self.assertIn('    private fun readLock(trouble: String? = null) {\n        if (signingOut) return\n', main['MainActivity.kt'])
        # The owner's review of 259da64e4: the state is the process's (Account), so every screen has the same one, and ends
        # on the main thread in one step with the reading; the sign-out is marked before the sending, no mark: no sending.
        self.assertIn('private val signingOut get() = account.signingOut\n', main['MainActivity.kt'])
        self.assertIn('if (asking || signingOut) return', main['MainActivity.kt'])
        self.assertIn('.post {\n            signingOut = false\n            onChange()\n', main['Account.kt'])
        self.assertLess(out.index('.putBoolean(SIGN_OUT_DUE, true).commit()'), out.index('if (marked) PhoneReports.sendLast(app, this)'))
        self.assertIn('AlertCenter.connect(this)\n', alerts)
        self.assertLess(alerts.index('        AlertCenter.connect(this)\n'), alerts.index('        Account.finishWipe(this)\n'))
        # P349: only the own face's time check comes after the wipe, last, and never while a wipe is still due.
        self.assertRegex(alerts, r'        Account\.finishWipe\(this\)\n        // P349: [^\n]+\n'
                         r'        if \(!Account\.wipeDue\(this\)\) com\.example\.erp\.face\.OwnFaceKeep\.check\(this\)\n    \}\n')
        self.assertIn('if (signingOut) {', main['MainActivity.kt'])
        self.assertIn('javax.crypto.Mac.getInstance("HmacSHA256")', reports)
        self.assertNotIn('MessageDigest', reports)
        self.assertIn('const val REST_SHORT_MS = 15L * 60 * 1000', reports)
        self.assertIn('text.lowercase(java.util.Locale.ROOT).toByteArray()', reports)
        self.assertIn('keep(context, who, report, e = e, auto = auto, still = still)', reports)
        self.assertIn('if (report.toByteArray().size > MAX_BYTES || moved(e) || !still()) return', reports)
        self.assertIn('readExits(app, me.who, e = e) { epoch.get() == e && me.now() == me.made }', reports)
        self.assertIn('e: Int = epoch.get(), still: () -> Boolean) {', reports)
        self.assertIn('me.transport.call(METHOD, args,', reports)
        self.assertIn('.setUserAuthenticationRequired(false)', reports)
        self.assertIn('const val MAX_AGE_MS = 14L * 24 * 60 * 60 * 1000', reports)
        self.assertIn('const val PUSH_GAP_MS = 10L * 60 * 1000', reports)
        self.assertIn('private val FINAL = setOf(400, 413, 417)', reports)
        self.assertIn('PhoneReports.ReportingNote()', main['AppFrame.kt'])
        # P388 (the owner's review of #562): where pay, bank details or a document's amounts show, or may show, a report the
        # app takes by itself has no picture. A new such page carries the mark too; none of these loses it.
        self.assertEqual({n: main[n].count('NoErrorPicture()') for n in sorted(main) if 'NoErrorPicture()' in main[n] and n != 'Parts.kt'},
                         {'ApprovalDocumentPage.kt': 1, 'CockpitCards.kt': 1, 'DocListPage.kt': 1, 'FileOpen.kt': 1, 'HrScreen.kt': 1, 'InstalledScreen.kt': 1, 'MailboxesScreen.kt': 1,
                          'PersonalRecordsScreen.kt': 2,
                          'ServerApprovals.kt': 1, 'ServerHr.kt': 2, 'ServerInbox.kt': 1})
        # The owner, 10:38Z: the parts that work as keys are blanked, always, no switch; marked by the screens themselves.
        self.assertIn('for (key in KeyFields.now()) canvas.drawRect(', screens)
        self.assertNotRegex(screens + reports, r'blankKeys|keyScreen')
        every = {p: p.read_text(encoding='utf-8') for p in list((APP / 'kotlin').rglob('*.kt')) + list((APP.parent / 'debug').rglob('*.kt'))}
        for path, text in every.items():
            for m in re.finditer(r'PasswordVisualTransformation\(\)|KeyboardType\.(Number)?Password\b', text):
                if text[:m.start()].rstrip().endswith('import androidx.compose.ui.text.input.'):
                    continue
                field = text[text.rfind('TextField(', 0, m.start()):m.start()]
                self.assertIn('.keyField()', field, f'{path.name}: a hidden field without keyField()')
        self.assertIn('AndroidView({ view }, Modifier.fillMaxWidth().aspectRatio(1f).keyField())', main['QrReader.kt'])
        self.assertIn('code.chunked(3).joinToString(" "), Modifier.fillMaxWidth().keyField()', main['WelcomeScreen.kt'])
        # The per-phone limits.
        self.assertIn('const val MAX_BYTES = 2_097_152', reports)
        self.assertIn('const val LOG_BYTES = 1_572_864', reports)
        self.assertIn('const val PICTURE_BYTES = 524_288', reports)
        self.assertIn('const val KEEP = 5', reports)

    def test_the_face_rules_test_reruns_when_its_strangers_file_changes(self):
        # P312's build cache: strangers.bin is a test input (path ignored); the big model files are not.
        build = (NATIVE / 'app/build.gradle.kts').read_text(encoding='utf-8')
        self.assertIn('it.inputs.file("$faceModelsForTests/strangers.bin").optional().withPathSensitivity(PathSensitivity.NONE)', build)
        self.assertNotIn('it.inputs.dir("$faceModelsForTests', build)

    def test_stand_ins_never_reach_a_real_build(self):
        frame = (KOTLIN / 'AppFrame.kt').read_text(encoding='utf-8')
        # Tasks is real with the server's part (MD 2 Dec); its stand-in stays in test builds only (TestParts).
        self.assertRegex(frame, r'TASKS\("Tasks", "Tasks", R\.drawable\.ic_tasks, module = "tasks"(, screen = Screen\.\w+)?\)')
        self.assertRegex(frame, r'HR\("HR", "[^"]+", R\.drawable\.ic_receipt, Group\.WORK, module = "hr"(, screen = Screen\.\w+)?\)')
        self.assertRegex(frame, r'SETTINGS\("Settings preview", "[^"]+", R\.drawable\.ic_display, Group\.TEST, testOnly = true\)')
        # The stand-ins keep everything in memory: no storage, no network, no safe.
        for name in ('TasksPreview.kt', 'SettingsPreview.kt'):
            self.assertNotRegex((TEST_ONLY / name).read_text(encoding='utf-8'), r'Safe|SharedPreferences|HttpTransport|Saver|File\(', name)
        # HR's stand-in sends through the real calling layer, but only to its own pretend server.
        hr = (TEST_ONLY / 'HrPreview.kt').read_text(encoding='utf-8')
        self.assertNotRegex(hr, r'Safe|SharedPreferences|HttpTransport|File\(')
        self.assertEqual(re.findall(r'\bSaver\(([^\n]*)\) \}', hr), ['Tracer(), standInServer(signal)'])
        # A changed setting is one the rules allow (within its limits), and only the test-only preview changes any.
        settings = (NATIVE / 'core/src/main/kotlin/com/example/erp/core/AppSettings.kt').read_text(encoding='utf-8')
        self.assertIn('setting.read(value)?.let { AppSettings(values + (setting.key to it), sources + (setting.key to SettingSource.THIS_PHONE)) }', settings)
        self.assertIn('class AppSettings private constructor(', settings)
        self.assertEqual(frame.count('onSettings = changeSettings'), 1)
        self.assertIn('Tool.SETTINGS -> TestParts.Settings(settings, state.settingProblems, onSettings)', frame)

    def test_every_screen_read_ends_in_bounded_time(self):
        """b55 (Samsung, 8 Dec): a read never shows "Reading ..." for ever, and its line never says "server"."""
        kept = (KOTLIN / 'KeptCopies.kt').read_text(encoding='utf-8')
        self.assertIn('const val LIMIT_MS = 40_000L', kept)
        self.assertIn('if (good(it) && batch.claim()) batch.commit()', kept)
        self.assertIn('if (ended(work) || !batch.claim()) return KeptRead(work.await(), batch.asOf)\n        work.cancel()', kept)
        self.assertIn('withContext(Dispatchers.Default) { withTimeoutOrNull(limitMs) { work.join(); true } } ?: false\n', kept)
        self.assertIn("val call = { if (batch?.late == true) OfflineReads.LATE else reader.call(method, args, id) }", kept)
        for path in KOTLIN.parent.rglob('*.kt'):
            for line in path.read_text(encoding='utf-8').splitlines():
                if 'StatusKind.WAIT, "Reading' in line or 'Text("Reading' in line:
                    self.assertNotIn('server', line, f'{path.name}: {line.strip()}')

    def test_no_made_up_count_reaches_a_real_build(self):
        frame = (KOTLIN / 'AppFrame.kt').read_text(encoding='utf-8')
        counts = frame.split('val counts = remember {')[1].split('\n    }')[0]
        # A real build starts with no numbers at all; the stand-ins' numbers come only after that question.
        self.assertLess(counts.index('if (!state.testBuild) mutableStateMapOf()'), counts.index('else mutableStateMapOf'))
        # Every made-up number in the frame is behind the test-build question, and comes from TestParts.
        made_up = [line.strip() for line in frame.splitlines() if 'TestParts.counts(' in line and not line.strip().startswith(('//', '*'))]
        self.assertEqual(len(made_up), 3)
        self.assertTrue(made_up[0].startswith('else mutableStateMapOf'), made_up[0])
        # Walk R2: with the server's Inbox the stand-in's Inbox number is never put in.
        # ... nor, with the server's Tasks, the stand-in's Tasks number.
        self.assertIn(".filterKeys { (it != Place.INBOX || state.inbox == null) && (it != Place.TASKS || state.tasks == null) }", made_up[0])
        self.assertTrue(made_up[1].startswith('if (state.testBuild) TestParts.counts('), made_up[1])
        self.assertIn('{ if (state.testBuild && state.tasks == null) TestParts.counts(', made_up[2])
        # b120: read as Inbox reads it; from the kept copy (no connection) the bar keeps its last number.
        self.assertIn('OfflineReads.within({ KeptRead<Pair<List<WaitingItem>?, Boolean>>(null to true, null) }) {', frame)
        self.assertIn('kotlinx.coroutines.runBlocking { OfflineReads.read({ (list, failed): Pair<List<WaitingItem>?, Boolean> -> list != null && !failed }) { server.list() } }', frame)
        self.assertIn('inboxOrder.answer(ticket, items?.takeIf { !failed && read.asOf == null }, noConnection = read.asOf != null)', frame)
        # Not all of the list read: no number at all (review of e1bcfd5).
        # The frame keeps the list it read: the bar's number counts its rows the person can act on (b125), and Cockpit's
        # vault card counts the same rows of the same list.
        # b120: from the kept copy the number stays, drawn "as last read"; a live answer is the number again.
        self.assertIn('ReadOrder<List<WaitingItem>>(offline = { inboxRead = Reading(true, null); if (Place.INBOX in counts) lastRead[Place.INBOX] = true }) { list ->\n            inboxRead = Reading(true, list)\n            lastRead.remove(Place.INBOX)\n        }', frame)
        # b128: the number is the list's counted rows plus Faces to check; not read: no number (unless kept as last read).
        self.assertIn('if (list != null) counts[Place.INBOX] = list.count { Today.inboxCounted(it, facesApart = faces != null) } + (faces?.total ?: 0)\n        else if (inboxRead.done && lastRead[Place.INBOX] != true) counts.remove(Place.INBOX)', frame)
        self.assertIn('.semantics { contentDescription = "${item.label}: $count" + if (asLastRead) ", as last read" else "" }', frame)
        # What the frame keeps is one sign-in's: another server's Inbox or Tasks starts with nothing kept.
        self.assertIn('var inboxRead by remember(state.inbox) { mutableStateOf(Reading<List<WaitingItem>>()) }', frame)
        self.assertIn('var tasksRead by remember(state.tasks) { mutableStateOf(Reading<TaskBook>()) }', frame)
        # Tasks: the frame's one light reading (`mine` alone) is the bar's number and Cockpit's; unreadable: no number.
        self.assertIn('OfflineReads.within({ KeptRead<TaskBook?>(null, null) }) { kotlinx.coroutines.runBlocking { OfflineReads.read({ book: TaskBook? -> book != null }) { server.own() } } }', frame)
        self.assertIn('tasksRead = Reading(true, read.value.takeIf { read.asOf == null })', frame)
        self.assertIn('book != null -> { counts[Place.TASKS] = Tasks.count(book.lists, book.today, settings.tasksCount); lastRead.remove(Place.TASKS) }', frame)
        self.assertIn('tasksOffline && Place.TASKS in counts -> lastRead[Place.TASKS] = true', frame)
        self.assertIn('state.tasks != null -> { counts.remove(Place.TASKS); lastRead.remove(Place.TASKS) }', frame)
        self.assertIn('val server = state.tasks?.first?.takeIf { tasksShown && !onTasks } ?: return@LaunchedEffect', frame)
        tasks_server = (KOTLIN / 'ServerTasks.kt').read_text(encoding='utf-8')
        self.assertIn('fun own(): TaskBook? = Tasks.book(read(Tasks.MINE).second, null, mapOf("ok" to "true", "people" to emptyList<Any?>()))', tasks_server)
        # An older answer never overwrites a newer one (review of 460c9ba).
        self.assertIn('        if (ticket <= used) return\n        used = ticket\n        if (noConnection) offline() else use(n)', frame)
        # A real build's TestParts has no numbers at all.
        self.assertIn('fun counts(now: LocalDateTime, tasksCount: List<String>): Map<Place, Int> = emptyMap()', RELEASE_PARTS.read_text(encoding='utf-8'))
        # Any other number comes from a screen that only a test build shows, or (Tasks) from the server's own lists.
        for place, owners in (('TASKS', ['ServerTasksScreen(', 'TestParts.Tasks(']), ('INBOX', ['TestParts.Inbox(']), ('CHAT', ['TestParts.Chat(']), ('MORE', ['TestParts.Mail('])):
            lines = [line for line in frame.splitlines() if f'onCount = {{ counts[Place.{place}] = it' in line and 'ServerInboxScreen(' not in line]
            self.assertEqual(len(lines), len(owners), place)
            for owner, line in zip(owners, lines):
                self.assertIn(owner, line)
        # Inbox's other number is the server's own list (walk R2).
        self.assertEqual(len([line for line in frame.splitlines() if 'ServerInboxScreen(' in line and 'count = inboxOrder' in line]), 1)
        self.assertEqual(len(re.findall(r'counts\[Place\.\w+\] = ', frame)), 9)

    def test_approvals_stay_signed_whatever_the_settings_say(self):
        # Two settings may switch the fingerprint off: for a person's own request (B33) and for small task steps (B50).
        settings = (NATIVE / 'core/src/main/kotlin/com/example/erp/core/AppSettings.kt').read_text(encoding='utf-8')
        self.assertEqual(sorted(set(re.findall(r'YesNo\("(\w*fingerprint\w*)"', settings))), ['own_request_fingerprint', 'tasks_small_step_fingerprint'])
        kotlin = {p.name: p.read_text(encoding='utf-8') for p in KOTLIN.glob('*.kt')}
        readers = sorted(name for name, text in kotlin.items() if re.search(r'ownRequestFingerprint|tasksSmallStepFingerprint|OWN_REQUEST_FINGERPRINT|TASKS_SMALL_STEP_FINGERPRINT', text))
        self.assertEqual(readers, ['AttendanceScreen.kt', 'HrScreen.kt', 'ServerHr.kt', 'TasksScreen.kt'])
        # The Inbox (approve, reject, attendance sheets, delegation) reads no setting but the reminder's hours, and
        # asks for the fingerprint without any condition.
        inbox = kotlin['InboxScreen.kt']
        self.assertEqual(sorted(set(re.findall(r'settings\.\w+|AppSettings\.\w+\.\w+', inbox))), ['AppSettings.DEFAULTS.remindHours'])
        self.assertNotIn('settings:', inbox)
        self.assertEqual(inbox.count('actions.sign('), 3)
        for part in ('fun decide(', 'fun review(', 'fun delegate('):
            body = inbox.split(part)[1].split('\n    }\n')[0]
            self.assertNotRegex(body, r'settings|[Ff]ingerprint|signs\(|go\(\)', part)
        for name in ('ReviewScreen.kt', 'DelegateScreen.kt'):
            self.assertNotRegex(kotlin[name], r'settings\.|AppSettings\.\w+\.(?!remindHours)', name)
        # In Tasks only a small step (start or waiting on the person's own task, a new task for oneself) may go
        # unsigned; every other step, and every one on someone else's task, is signed whatever the setting says.
        tasks = kotlin['TasksScreen.kt']
        self.assertIn('val signs = { small: Boolean -> !small || settings.tasksSmallStepFingerprint }', tasks)
        signed = tasks.split('fun signed(what: String, small: Boolean, save: TaskSave, go: () -> Unit) {')[1].split('\n    }\n')[0]
        self.assertIn('val answered = { signed: Boolean, why: String? -> busy = false; if (signed) go() else trouble = why }', signed)
        # b97: one question either way (the late signature's, else the plain one), only after the setting's check.
        self.assertLess(signed.index('if (!signs(small)) return go()'), signed.index('if (late != null) late(what, save, answered) else actions.sign(what, answered)'))
        # A second tap while the fingerprint is asked, or while a request is on its way, asks nothing more.
        self.assertLess(signed.index('if (busy || sending) return'), signed.index('if (!signs(small)) return go()'))
        self.assertEqual(tasks.count('actions.sign('), 1)
        self.assertIn('val forMe = { new: NewTask -> me.user.isNotEmpty() && new.responsible != null && new.responsible == me.user }', tasks)
        self.assertIn('private val SMALL_STEPS = setOf(TaskAction.START, TaskAction.WAIT)', tasks)
        self.assertIn('val smallStep = { target: TeamTask, step: TaskAction -> step in SMALL_STEPS && me.user.isNotEmpty() && target.responsible != null && target.responsible == me.user }', tasks)
        self.assertEqual(re.findall(r'small = ([^)]+\))', tasks), ['smallStep(target, chosen)', 'smallStep(each.task, each.action)', 'forMe(new)'])
        # The kinds of small step are named in that one rule only, and what a button says is what will happen.
        self.assertEqual(tasks.count('SMALL_STEPS'), 2)
        self.assertEqual(re.findall(r'\bsigns\((\w+\([^)]*\))\)', tasks), ['smallStep(task, chosen)', 'forMe(unanswered)', 'forMe(it)'])
        # Try again of a lost action says the fingerprint exactly as the first send of it did.
        self.assertIn('resultTitle, shown, signs(each != null && smallStep(each.task, each.action)), busy || sending, online,', tasks)
        # A task made from a chat message is for someone else: always signed.
        chat = kotlin['ChatScreen.kt']
        self.assertEqual(chat.count('actions.sign('), 1)
        self.assertIn('actions.sign(Tasks.questionNew(new, people)) { signed, why ->', chat)
        # And it exists only while the tasks module is on: switched off, nobody makes a task from a message.
        self.assertIn('val makeTask = if ("tasks" in settings.modules) settings.chatMakeTask else "nobody"', chat)
        self.assertEqual(re.findall(r'Chat\.mayMakeTask\(manager, \w+, (\w+(?:\.\w+)*)\)', chat), ['makeTask'])
        # One rule for both the page and the button; a message a task was made from offers no second (one task per message).
        self.assertIn('val mayTask = { message: Message -> Chat.mayMakeTask(manager, message, makeTask) && !drafts.made(message.id) }', chat)
        self.assertIn('thread?.messages?.firstOrNull { it.id == taskFor && mayTask(it) }', chat)
        self.assertIn('ThreadView(room, thread, now, hours, mayTask, ', chat)
        self.assertEqual(chat.count('settings.chatMakeTask'), 1)
        # Only managers make a task from a message (#169 `chat_source`): the setting can only switch that off.
        self.assertIn('val CHAT_MAKE_TASK = OneOf("chat_make_task", "B40", "\\"Make a task\\" from a message", "managers", listOf("nobody", "managers"))', settings)
        # A new task's due date is the server's rule (always one, today or later), not a setting.
        self.assertNotIn('tasks_due', settings)
        self.assertIn('onTask = if (mayMakeTask(message)) ({ onTask(message.id) }) else null,', chat)
        # Both are off by default, and HR's covers only the person's own leave request and its cancelling.
        self.assertIn('YesNo("own_request_fingerprint", "B33", "Fingerprint to send or cancel one\'s own request", false)', settings)
        self.assertRegex(settings, r'YesNo\("tasks_small_step_fingerprint", "B50", "[^"]+", false\)')
        hr = kotlin['HrScreen.kt']
        self.assertEqual(re.findall(r'^        signed\("(\w+ \w+)', hr, re.M), ['Ask for', 'Cancel leave'])
        self.assertNotRegex(hr, r'[Aa]pprove with|actions\.(decide|review|delegate)')

    def test_the_rules_are_checked_against_the_phones_java(self):
        # The rules module is tested on the PC's Java but runs on the phone's; this test keeps out what Android lacks.
        test = (NATIVE / 'core/src/test/kotlin/com/example/erp/core/AndroidJavaTest.kt').read_text(encoding='utf-8')
        self.assertIn('class AndroidJavaTest {', test)
        self.assertIn('@Test\n    fun theRulesUseOnlyPartsOfJavaThatAndroidHas()', test)
        self.assertIn('File("src/main/kotlin").walk()', test)
        self.assertIn('"LocalDate.EPOCH"', test)
        self.assertIn('assertEquals(emptyList<String>(), found)', test)
        self.assertIn('assertEquals("rules files were read", true, sources.size > 5)', test)
        self.assertIn('":core:test"', (NATIVE / 'build.gradle.kts').read_text(encoding='utf-8'), 'the check command runs it')

    def test_the_rules_module_stays_free_of_android(self):
        # P390: a pure Kotlin/JVM module has no Android on its classpath, so the compiler refuses it; this keeps it one.
        code = re.sub(r'//[^\n]*|/\*.*?\*/', '', (NATIVE / 'core/build.gradle.kts').read_text(encoding='utf-8'), flags=re.S)
        self.assertEqual(re.findall(r'\bid\(([^)]*)\)', code), ['"org.jetbrains.kotlin.jvm"'], 'the only plugin')
        self.assertEqual(re.findall(r'(\w+)\("([^":]+):', code), [('testImplementation', 'junit')], 'the only library')
        self.assertNotRegex(code, r'(?i)android|\bapply\b|\bproject\(|\bfiles\(|\bfileTree\(|\blibs\.')

    def test_delegation_is_signed_and_keeps_to_its_rules(self):
        rules = (NATIVE / 'core/src/main/kotlin/com/example/erp/core/Delegation.kt').read_text(encoding='utf-8')
        # Everything: never the higher official, nobody on leave, only with approved leave, never past its end.
        self.assertIn('all.filter { it.relation != Relation.HIGHER && !it.onLeave }', rules)
        self.assertIn('leaveNow(facts.leave, now) == null -> NO_LEAVE', rules)
        self.assertIn('leave.until).withSecond(0)', rules)
        # One step only, and never to the sender.
        self.assertIn('item.delegatedBy == null && item.delegatedTo == null', rules)
        self.assertIn('all.filter { it.id != item.fromId && it.name != item.from }', rules)
        screen = (KOTLIN / 'InboxScreen.kt').read_text(encoding='utf-8')
        delegate = screen.split('fun delegate(target: Item?, choice: DelegateChoice) {')[1].split('\n    }\n')[0]
        # Nothing is delegated before the fingerprint matched.
        self.assertLess(delegate.index('actions.sign(what)'), delegate.index('if (signed) {'))
        self.assertLess(delegate.index('if (signed) {'), delegate.index('actions.delegate('))
        self.assertLess(delegate.index('if (signed) {'), delegate.index('actions.delegateAll('))
        self.assertEqual(screen.count('actions.delegate('), 1)
        self.assertEqual(screen.count('actions.delegateAll('), 1)
        more = (KOTLIN / 'DelegateScreen.kt').read_text(encoding='utf-8')
        again = more.split('fun DelegationScreen(')[1]
        self.assertLess(again.index('sign(Delegations.questionAll('), again.index('if (signed) {'))
        # Another app can start the first screen, so a wish to open one thing counts only with this app's own word.
        main = (KOTLIN / 'MainActivity.kt').read_text(encoding='utf-8')
        self.assertIn('            goItem = AlertCenter.asked(this, intent)\n        }', main)
        self.assertNotIn('getStringExtra(AlertCenter.OPEN_ITEM)', main)
        self.assertIn('if (intent.getStringExtra(OPEN_TOKEN) != token(context)) return null', (KOTLIN / 'AlertCenter.kt').read_text(encoding='utf-8'))
        self.assertLess(again.index('if (signed) {'), again.index('onDelegateAll(choice.to, choice.until)'))
        # What a person chooses or types stays in memory only.
        self.assertNotIn('rememberSaveable', more)
        self.assertNotRegex(more, r'Safe|SharedPreferences|HttpTransport|Saver|File\(')

    def test_an_attendance_sheet_is_signed_once_and_a_rejection_needs_no_reason(self):
        rules = (NATIVE / 'core/src/main/kotlin/com/example/erp/core/Review.kt').read_text(encoding='utf-8')
        # No return for correction and no reason on an attendance rejection (P155, P156).
        self.assertIn('ItemKind.ATTENDANCE_VERIFY, ItemKind.ATTENDANCE_APPROVE -> emptyList()', rules)
        self.assertIn('fun ready(item: Item, rejected: Map<String, String?>): Boolean = mine(item).isNotEmpty()', rules)
        self.assertNotIn('sent back to be corrected', rules)
        screen = (KOTLIN / 'InboxScreen.kt').read_text(encoding='utf-8')
        review = screen.split('fun review(target: Item, approve: List<String>, reject: Map<String, String>) {')[1].split('\n    }\n')[0]
        # Nothing is sent before the fingerprint matched, and the question carries both numbers.
        self.assertLess(review.index('actions.sign(Reviews.question(target, approve.size, reject.size))'), review.index('if (signed) {'))
        self.assertLess(review.index('if (signed) {'), review.index('actions.review('))
        self.assertEqual(screen.count('actions.review('), 1)
        part = (KOTLIN / 'ReviewScreen.kt').read_text(encoding='utf-8')
        # The button needs no reason; if anything is approved, the person looked first.
        self.assertLess(part.index('closely -> Notice('), part.index('MainButton(Reviews.words(item, 0, mine.size)'))
        self.assertNotIn('!Reviews.ready(item, marked) ->', part)
        self.assertIn('mine.filter { it in marked }.associateWith { "" }', part)
        self.assertNotIn('with one reason', part)
        self.assertLess(part.index('approve > 0 && !seen -> Unit'), part.index('else -> MainButton(Reviews.words(item, approve, reject)'))
        self.assertNotIn('rememberSaveable', part)

    def test_every_destination_in_the_frame_has_a_screen(self):
        main = (KOTLIN / 'AppFrame.kt').read_text(encoding='utf-8')
        places = re.findall(r'^\s+([A-Z_]+)\("', main.split('enum class Place')[1].split('}')[0], re.M)
        self.assertTrue(places)
        for place in places:
            # Inbox: the server's screen while signed in, else the stand-in (test builds).
            # A stand-in may be wrapped in its made-up label; Cockpit chooses between the server's and the stand-in.
            self.assertRegex(main, rf'Place\.{place} -> (\{{\n.*\n\s+if \(server != null\) |MadeUp\(madeUp\) \{{ |when \{{\n(?:.*\n)*?\s+else -> )?(\w+Screen|TestParts\.\w+|more)\(', f'{place} has no screen')
        self.assertIn('val more = @Composable { androidx.compose.runtime.key(openTaps) {\n                MoreScreen(', main)

    def test_the_welcome_stand_in_stays_out_of_the_real_app(self):
        frame = (KOTLIN / 'AppFrame.kt').read_text(encoding='utf-8')
        self.assertRegex(frame, r'WELCOME\("Welcome preview", "[^"]+", R\.drawable\.ic_key, Group\.TEST, testOnly = true\)')
        # A test-only place or tool needs a test build; the modules setting can only take away, never add.
        self.assertIn('fun Place.shownIn(state: FrameState) = !testOnly || state.testBuild || (this == Place.CHAT && state.chat != null)', frame)
        self.assertIn('fun Tool.shownIn(state: FrameState) = !testOnly || state.testBuild || (this == Tool.MAIL && state.mail != null)', frame)
        self.assertIn('Place.entries.filter { it.shownIn(state) && !serverOnly(it) && (it.module == null || it.module in settings.modules) && mine(it.screen) }', frame)
        self.assertIn('it.shownIn(state) && (it.module == null || it.module in settings.modules) && (!it.needsServer || state.testBuild || state.attendance != null) && mine(it.screen) &&\n            (it != Tool.HR || state.testBuild || state.hr != null)', frame)
        self.assertEqual(frame.count('.entries.filter {'), 2)
        # A signed-out phone's screen (P82 sign-up) is decided by one rule in the rules module, never by the person: an
        # invitation in memory makes the key first, an enrolled key signs in, and only then the request's own screens.
        rules = (NATIVE / 'core/src/main/kotlin/com/example/erp/core/Welcome.kt').read_text(encoding='utf-8')
        decide = rules.split('fun signedOut(')[1].split('\n}\n')[0]
        self.assertLess(decide.index('enrolling -> Welcome.MakeAppKey'), decide.index('hasKey -> signIn'))
        self.assertLess(decide.index('hasKey -> signIn'), decide.index('form -> Welcome.SignUp'))
        main = (KOTLIN / 'MainActivity.kt').read_text(encoding='utf-8')
        self.assertIn('if (it is Welcome.NeedsSignIn && desk.ready) signedOut(it, desk.hasKey, desk.record, desk.enrolling, desk.form, desk.words, desk.rekeyForm) else it', main)
        # Every button of a Welcome screen needs its action: none has a default.
        screen = (KOTLIN / 'WelcomeScreen.kt').read_text(encoding='utf-8')
        actions = screen.split('class WelcomeActions(')[1].split(')\n')[0]
        self.assertEqual(actions.count('() -> Unit,'), 13)
        self.assertNotIn('= {', actions)

    def test_the_sign_up_runs_in_the_apps_own_session_and_keeps_no_invitation(self):
        # P82 (the owner's contract d6097fb, API.md 06100d2): the invitation is a verified App Link on the ERP host, path
        # /erp-mobile-invite; its token is read from the fragment only; the flow runs at the app's own sign-in
        # address; every step goes through the one connection, in its own cookie jar, no redirect followed.
        manifest = (APP / 'AndroidManifest.xml').read_text(encoding='utf-8')
        invite = manifest.split('<data android:path="/erp-mobile-invite" />')[0].rsplit('<intent-filter', 1)[1]
        self.assertIn('android:autoVerify="true"', invite)
        self.assertIn('<data android:host="${appLinkHost}" />', invite)
        rules = (NATIVE / 'core/src/main/kotlin/com/example/erp/core/Signup.kt').read_text(encoding='utf-8')
        self.assertIn('uri.rawFragment', rules)
        self.assertIn('const val FLOW = "erp-mobile-enrollment"', rules)
        flow = (KOTLIN / 'KeyFlow.kt').read_text(encoding='utf-8')
        self.assertIn('AuthFlow.executor(signInBase, Signup.FLOW,', flow)
        self.assertIn('fun newJar(): CookieManager = CookieManager(null, CookiePolicy.ACCEPT_ORIGINAL_SERVER)', flow)
        self.assertIn('private val jar: CookieManager = newJar(),', flow)
        transport = (KOTLIN / 'HttpTransport.kt').read_text(encoding='utf-8')
        # b59: the step itself runs in hopOn, within its time limit.
        hop = transport.split('fun hop(')[1].split('\n    override fun call(')[0]
        self.assertIn('connection.instanceFollowRedirects = false', hop)
        self.assertIn('"X-authentik-CSRF"', hop)
        self.assertNotIn('X-App-Version', hop)
        self.assertNotIn('Authorization', hop)
        # b119: one exception, the one helper for every unknown-step stop (branch, status, body yes/no, component, the
        # field's shape; never a value); its line is built and tested in KeyFlow.unknownLine.
        one = '        android.util.Log.w("KeyFlow", unknownLine(branch, last, why))\n'
        self.assertEqual(flow.count(one), 1)
        # b121: and the one helper of the step lines after the fingerprint (fixed words and shapes; tested in KeyFlowLineTest).
        two = '            android.util.Log.i("KeyFlow", line)\n'
        self.assertEqual(flow.count(two), 1)
        # Every note( takes fixed words, sentLine(what, page), or only these values (yes/no and fixed names; never a value).
        allowed = {'$enrolment', '${made != null}', '$enrolling', '${stop.refusal?.name ?: "none"}', '${stop.again}', '${session.prompted}',
                   '$line', '$seconds'}
        desk = (KOTLIN / 'SignUp.kt').read_text(encoding='utf-8')
        # $line is only ever the shape line of KeyFlow.sentLine (status, body yes/no, component).
        self.assertEqual(flow.count('val line = '), 1)
        self.assertIn('        val line = sentLine(what, page)\n', flow)
        notes = re.findall(r'(?<!fun )\bnote\((.*?)\)(?: else |\n| ?\})', flow + desk)
        self.assertEqual(len(notes), len(re.findall(r'(?<!fun )\bnote\(', flow + desk)), notes)  # none missed by the pattern
        for arg in notes:
            if arg in ('sentLine(what, page)', 'AttestationCheck.of(key).line()', 'walkLine(at, erpBase, now, hop, host)'):
                continue
            self.assertRegex(arg, r'^"[^"]*(?:"none"[^"]*)?"$', arg)
            for used in re.findall(r'\$\{[^}]*\}|\$[A-Za-z]+', arg):
                self.assertIn(used, allowed, arg)
        # b124: the walk's line: fixed names of the host, the step and the next move, and the HTTP status only.
        self.assertIn('            return "walk: host=$host step=$step status=${page.status} next=$next"\n', flow)
        self.assertEqual(flow.count('val host = if ('), 1)
        # b122: the key check's line (test builds only): three lengths and three true/false facts, nothing else.
        core = (NATIVE / 'core/src/main/kotlin/com/example/erp/core/WebAuthn.kt').read_text(encoding='utf-8')
        self.assertIn('    fun line(): String = "key check: authData=$authDataBytes clientData=$clientDataBytes attestation=$attestationBytes '
                      'verifies=$verifies sameKey=$sameKey strictDer=$strictDer"\n', core)
        self.assertIn('        if (keyChecks && enrolment) note(AttestationCheck.of(key).line())\n', flow)
        # Opus review of b122: the line is test builds only. A release's TestParts says false, KeyFlow's default is that flag,
        # and the sign-up never passes its own value.
        release = (APP.parent / 'release/kotlin/com/example/erp/app/TestParts.kt').read_text(encoding='utf-8')
        self.assertIn('    const val keyChecks = false\n', release)
        self.assertIn('    private val keyChecks: Boolean = TestParts.keyChecks,\n', flow)
        self.assertNotIn('keyChecks', desk)
        self.assertNotIn('Step.Stop(AuthFlow.UNKNOWN_STEP)', flow.replace('        return Step.Stop(AuthFlow.UNKNOWN_STEP)\n', '', 1))
        for name in ('KeyFlow.kt', 'SignUp.kt'):
            self.assertNotRegex((KOTLIN / name).read_text(encoding='utf-8').replace(one, '').replace(two, ''), r'\bLog\.|println|HttpURLConnection', name)
        # The browser sign-in is a test-build part only.
        self.assertIn('const val browserSignIn = false', (APP.parent / 'release/kotlin/com/example/erp/app/TestParts.kt').read_text(encoding='utf-8'))
        main = (KOTLIN / 'MainActivity.kt').read_text(encoding='utf-8')
        self.assertIn('signInBrowser = if (TestParts.browserSignIn && account.config.ready) ::signIn else null,', main)
        # The install ID is not in the sign-out's wipe (only uninstalling removes it); the sign-up's file is.
        wipe = (KOTLIN / 'Account.kt').read_text(encoding='utf-8').split('private fun wipe()')[1].split('\n    }\n')[0]
        self.assertNotIn('InstallId', wipe)
        self.assertIn('SignupStore.forget(app)', wipe)

    def test_the_lock_opens_only_for_a_strong_fingerprint(self):
        lock = (KOTLIN / 'PhoneLock.kt').read_text(encoding='utf-8')
        for needed in ('.setUserAuthenticationRequired(true)', '.setInvalidatedByBiometricEnrollment(true)',
                       'setUserAuthenticationParameters(0, KeyProperties.AUTH_BIOMETRIC_STRONG)',
                       '.setAllowedAuthenticators(BIOMETRIC_STRONG)', 'isUserAuthenticationRequirementEnforcedBySecureHardware',
                       'BiometricPrompt.CryptoObject(cipher)'):
            self.assertIn(needed, lock)
        # No PIN, pattern or weak face unlock anywhere in the app.
        kotlin = ''.join(p.read_text(encoding='utf-8') for p in KOTLIN.glob('*.kt'))
        self.assertNotRegex(kotlin, r'DEVICE_CREDENTIAL|BIOMETRIC_WEAK|setDeviceCredentialAllowed')
        # A miss is written before anything else happens, and the fifth erases.
        count = lock.split('internal fun countMiss(): Boolean {')[1].split('\n    }\n')[0]
        self.assertEqual(lock.count('putInt(MISSES,'), 1)
        self.assertLess(count.index('prefs.edit(commit = true) { putInt(MISSES, now) }'), count.index('erase(KeyLoss.MISSES)'))
        self.assertIn('countMiss()', lock.split('override fun onAuthenticationFailed()')[1].split('override fun')[0])
        self.assertIn('countMiss()', lock.split('override fun onAuthenticationError(')[1].split('when (errorCode)')[0])
        self.assertIn('info.userAuthenticationValidityDurationSeconds <= 0', lock)
        # A fingerprint question is never answered to a rebuilt screen, and the stand-in cannot reach a real build.
        manifest = (APP / 'AndroidManifest.xml').read_text(encoding='utf-8')
        for change in ('orientation', 'screenSize', 'uiMode', 'fontScale'):
            self.assertIn(change, manifest.split('android:configChanges="')[1].split('"')[0])
        # The open app exists in memory only, and the app is shown only while it is open.
        self.assertNotRegex(lock.split('object Session')[1], r'prefs|SharedPreferences|File')
        main = (KOTLIN / 'MainActivity.kt').read_text(encoding='utf-8')
        self.assertIn('if (!Session.isOpen) {', main)
        # Test builds, and only test builds, see the stand-ins.
        self.assertIn('val testBuild = BuildConfig.DEBUG', main)
        # P387: the real Chat (and Mail, below) reach the frame only where the build says so.
        self.assertIn('chat = if (now is Door.In && BuildConfig.CHAT_AND_MAIL) {', main)
        # The one stand-in at the door ("Make your key" without a sign-in) needs a test build that has no server to
        # sign in to; a real build signs in or says that it cannot. One rule decides what is in front of the app.
        self.assertIn('private val standIn by lazy { BuildConfig.DEBUG && !account.config.ready }', main)
        self.assertIn('SignIn.screen(it.key, it.loss, Session.isOpen, now, account.waiting, standIn)', main)
        # Used nowhere else: the declaration, the rule, and the line on "Make your key" that says it is a stand-in.
        self.assertEqual(len(re.findall(r'\bstandIn\b', main)), 4)
        self.assertIn('                standIn = standIn,\n', main)
        self.assertNotIn('welcomeFor(', main)
        screen = (NATIVE / 'core/src/main/kotlin/com/example/erp/core/SignIn.kt').read_text(encoding='utf-8').split('fun screen(')[1].split('\n    }\n')[0]
        self.assertEqual(re.findall(r'^        (.+) -> (?:null|Welcome\.MakeKey)$', screen, re.M),
                         ['open && (standIn || door is Door.In)', '!open && (standIn || (waiting && door is Door.In))'])
        self.assertLess(screen.index('door is Door.Update ->'), screen.index('-> null'))
        self.assertLess(screen.index('key == KeyState.PRESENT -> Welcome.Unlock'), screen.index('-> Welcome.MakeKey'))
        self.assertIn('Session.left()', main.split('override fun onStop()')[1].split('}')[0])
        self.assertTrue(main.split('override fun onResume()')[1].split('super.onResume()\n')[1].lstrip().startswith('Session.front()'))
        # The numbers are settings: 5 misses, 3 minutes away and 12 hours (one site shift) without a connection by
        # default, the owner's numbers of 27 November 2026. A setting
        # is used only within hard limits that are logic (3 to 10 misses, at most 30 minutes, at most 24 hours), so
        # no server and no test build can make the lock looser than them.
        rules = (NATIVE / 'core/src/main/kotlin/com/example/erp/core/Lock.kt').read_text(encoding='utf-8')
        for limit in ('const val FEWEST_MISSES = 3', 'const val MOST_MISSES = 10', 'const val FEWEST_AWAY_MINUTES = 1', 'const val MOST_AWAY_MINUTES = 30',
                      'const val FEWEST_OFFLINE_HOURS = 1', 'const val MOST_OFFLINE_HOURS = 24'):
            self.assertIn(limit, rules)
        # The rules bring every number into the hard limits themselves, whatever a caller passes.
        self.assertIn('private fun missLimit(max: Int) = max.coerceIn(FEWEST_MISSES, MOST_MISSES)', rules)
        self.assertIn('fun erases(misses: Int, max: Int = AppSettings.DEFAULTS.lockMisses): Boolean = misses >= missLimit(max)', rules)
        self.assertIn('fun triesLeft(misses: Int, max: Int = AppSettings.DEFAULTS.lockMisses): Int = missLimit(max).let { (it - misses).coerceIn(0, it) }', rules)
        self.assertIn('fun awayMs(minutes: Int = AppSettings.DEFAULTS.lockAwayMinutes): Long = minutes.coerceIn(FEWEST_AWAY_MINUTES, MOST_AWAY_MINUTES) * 60_000L', rules)
        self.assertIn('leftAt != null && (now < leftAt || now - leftAt >= awayMs.coerceIn(FEWEST_AWAY_MINUTES * 60_000L, MOST_AWAY_MINUTES * 60_000L))', rules)
        settings = (NATIVE / 'core/src/main/kotlin/com/example/erp/core/AppSettings.kt').read_text(encoding='utf-8')
        self.assertIn('Whole("lock_misses", "B45", "Misses before the key is erased", 5, LockRules.FEWEST_MISSES, LockRules.MOST_MISSES, "misses", toNearestLimit = true)', settings)
        self.assertIn('Whole("lock_away_minutes", "B44", "Fingerprint asked again after away", 3, LockRules.FEWEST_AWAY_MINUTES, LockRules.MOST_AWAY_MINUTES, "minutes", toNearestLimit = true)', settings)
        self.assertIn('Whole("offline_lock_hours", "B46", "Without a connection the app locks after", 12, LockRules.FEWEST_OFFLINE_HOURS, LockRules.MOST_OFFLINE_HOURS, "hours", toNearestLimit = true)', settings)
        # A number outside its limits is never used as sent: a lock number becomes the nearest limit (never looser
        # than the hard limits, never looser than asked), any other the default; on the phone nothing changes.
        self.assertIn('override fun read(raw: Any): Int? = whole(raw)?.takeIf { it in min..max }?.toInt()', settings)
        self.assertIn('fun nearest(raw: Any): Int? = whole(raw)?.takeIf { toNearestLimit && it !in min..max }?.coerceIn(min.toLong(), max.toLong())?.toInt()', settings)
        self.assertIn('val toNearestLimit: Boolean = false)', settings)
        # And `key_unused_days` (owner-only, S2): a number outside 1 to 90 is the nearest limit, never the default.
        self.assertEqual(re.findall(r'Whole\("(\w+)"[^\n]*toNearestLimit = true\)', settings), ['lock_away_minutes', 'lock_misses', 'offline_lock_hours', 'key_unused_days'])
        parse = settings.split('fun parse(')[1]
        self.assertLess(parse.index('if (value == null && nearest != null) {'), parse.index('values[setting.key] = nearest'))
        self.assertEqual(re.findall(r'values\[setting\.key\] = (\w+)', parse), ['nearest', 'value'])
        self.assertIn('require(default in min..max)', settings)
        self.assertIn('val value = setting.read(raw)', settings)
        self.assertIn('setting.read(value)?.let { AppSettings(', settings)
        self.assertIn('class AppSettings private constructor(', settings)
        # The lock uses exactly these: the miss that reaches the set number erases, and the set minutes away lock.
        self.assertLess(count.index('val erases = LockRules.erases(now, SettingsInUse.now.lockMisses)'), count.index('if (erases) erase(KeyLoss.MISSES)'))
        self.assertEqual(lock.count('LockRules.awayMs(SettingsInUse.now.lockAwayMinutes)'), 2)
        self.assertIn('if (LockRules.mustLock(leftAt, SystemClock.elapsedRealtime(), LockRules.awayMs(SettingsInUse.now.lockAwayMinutes))) lock()', lock)
        # The settings in use start as the defaults and are only ever a value the rules built.
        self.assertIn('var now: AppSettings = AppSettings.DEFAULTS', (KOTLIN / 'AppFrame.kt').read_text(encoding='utf-8'))

    def test_offline_copies_are_sealed_in_the_safe_and_never_hold_pay(self):
        kept = (KOTLIN / 'KeptCopies.kt').read_text(encoding='utf-8')
        # b34: every copy goes through the safe (sealed with the data key), in its own file, never in plain storage.
        self.assertIn('private val safe get() = Safe(app, Safe.COPIES)', kept)  # P323: never an older view of a deleted file
        self.assertIn('safe.put(mapOf(name to text, INDEX to', kept)
        # One lock for every write and every wipe of the copies (second review of ff253f9a), and a refused account
        # moves the sign-in's number first, so a read still on its way writes nothing after the wipe.
        self.assertIn('private fun keep(name: String, fields: Map<String, String?>, at: Long, made: Int): Unit = synchronized(LOCK) {', kept)
        self.assertIn('fun wipe(context: Context): Boolean {', kept)
        # P323 (Opus review of cfa697fe8, 5): the file is deleted, under the lock; emptied only where it could not be.
        self.assertIn('val emptied = synchronized(LOCK) { context.applicationContext.deleteSharedPreferences(Safe.COPIES) || Safe.clear(context, Safe.COPIES) }', kept)
        self.assertNotRegex(kept, r'getSharedPreferences|putString|FileOutputStream|File\(')
        # Wiped with the safe (sign-out, another person, the key's erase) and at every ending of a sign-in.
        safe = (KOTLIN / 'Safe.kt').read_text(encoding='utf-8')
        self.assertIn('KeptCopies.wipe(context)', safe.split('fun wipe(')[1].split('\n        }')[0])
        account = (KOTLIN / 'Account.kt').read_text(encoding='utf-8')
        refused = account.split('Outcome.NOT_ALLOWED -> {')[1].split('\n            }')[0]
        self.assertLess(refused.index('generation++'), refused.index('show(Door.Stuck(SignInFailure.NOT_ALLOWED.sentence'))
        self.assertLess(refused.index('safe.remove(START)'), refused.index('KeptCopies.wipe(app)'))
        self.assertLess(refused.index('show(Door.Stuck(SignInFailure.NOT_ALLOWED.sentence'), refused.index('KeptCopies.wipe(app)'))
        self.assertIn('if (!allowed() || signIn() != made || !Session.isOpen) return@synchronized', kept)
        self.assertIn('KeptCopies.wipe(app)', account.split('private fun ended(')[1].split('\n    }')[0])
        self.assertIn('KeptCopies.wipe(app)', account.split('private fun wipe()')[1].split('\n    }')[0])
        # Never payslips or pay, photos, faces, request states, sign-ups or number checks: a fixed list without them,
        # and a Salary Slip refused by name whatever the call.
        rules = (NATIVE / 'core/src/main/kotlin/com/example/erp/core/OfflineCopies.kt').read_text(encoding='utf-8')
        listed = rules.split('val KEPT: Set<String> = setOf(')[1].split('\n    )')[0]
        for never in ('HrRead.LIST', 'HrRead.PAY', 'Requests.', 'Face', 'Signup', 'NumberCheck', 'OtherApprovals', 'Presence'):
            self.assertNotIn(never, listed)
        self.assertIn('"Salary Slip"', rules)
        # Payslips and pay are read outside any offline read, so nothing of them is ever kept or shown from a copy
        # (b80: `within` only bounds the time; it carries no batch, so KeptCopies.around neither keeps nor serves).
        hr = (KOTLIN / 'ServerHr.kt').read_text(encoding='utf-8')
        self.assertIn('OfflineReads.within({ Part.Missing(Why.NO_CONNECTION) }) { server.slips(me) }', hr)
        self.assertIn('OfflineReads.within({ Part.Missing(Why.NO_CONNECTION) }) { server.pay() }', hr)
        kept = (KOTLIN / 'KeptCopies.kt').read_text(encoding='utf-8')
        within = kept.split('suspend fun <T> within(')[1].split('\n    }')[0]
        self.assertNotIn('now.asContextElement', within)
        self.assertEqual(hr.count('OfflineReads.read('), 1)

    def test_the_pages_put_a_walk_a_leave_draft_or_a_drawn_fence_in_the_safe_only_for_a_person_who_is_in(self):
        # P370: every write goes through the account's door and lock, so an open page puts nothing back after the erase.
        for name in ('ServerHr.DRAFT', 'ServerWalk.KEPT', 'ServerWalk.DRAWN'):
            puts = [line.strip() for p in KOTLIN.rglob('*.kt') for line in p.read_text(encoding='utf-8').splitlines() if f'put({name}' in line]
            self.assertEqual(len(puts), 1, name)
            self.assertIn('else account.whileIn { Safe(this).put(' + name + ', text) }', puts[0])

    def test_the_safe_stores_nothing_in_the_clear_and_goes_with_the_key(self):
        safe = (KOTLIN / 'Safe.kt').read_text(encoding='utf-8')
        # Every write is sealed with the data key first, and a locked app writes nothing.
        put = safe.split('fun put(')[1].split('\n    }')[0]
        self.assertIn('Session.withKey { Seal.seal(it, name, value.toByteArray()) } ?: return false', put)
        self.assertLess(put.index('Seal.seal(it, name,'), put.index('putString('))
        self.assertIn('.commit()', put)
        self.assertEqual(safe.count('putString('), 1)
        self.assertIn('Session.withKey { Seal.open(it, name, sealed) }', safe)
        # The data key is used only through the one guarded door, which a wipe cannot interrupt.
        self.assertNotIn('Session.dataKey', safe)
        session = (KOTLIN / 'PhoneLock.kt').read_text(encoding='utf-8').split('object Session')[1]
        self.assertEqual(session.count('@Synchronized'), 3)
        # The safe is emptied when the key is erased and when a new one is made.
        lock = (KOTLIN / 'PhoneLock.kt').read_text(encoding='utf-8')
        erase = lock.split('private fun erase(')[1].split('\n    }')[0]
        self.assertIn('Safe.wipe(app)', erase)
        self.assertIn('Session.lock()', erase)
        self.assertIn('Safe.wipe(app)', lock.split('fun make(')[1].split('fun open(')[0])
        # Only the lock's own state and the display settings are stored unsealed.
        kotlin = {p.name: p.read_text(encoding='utf-8') for p in KOTLIN.glob('*.kt')}
        writers = sorted(name for name, text in kotlin.items() if 'getSharedPreferences(' in text)
        self.assertEqual(writers, ['Account.kt', 'AlertCenter.kt', 'AppKey.kt', 'DecisionReminder.kt', 'MainActivity.kt', 'PhoneLock.kt', 'PrivateLink.kt', 'RingActivity.kt', 'Safe.kt', 'SendSafe.kt', 'SignUp.kt'])  # SendSafe: the wrapped key and sealed values only (BG-1); PrivateLink: one yes/no, the hold rule (b108); DecisionReminder: window end times only (b137); RingActivity (b132): reads the display settings' Outdoor switch only, writes nothing
        self.assertEqual(kotlin['RingActivity.kt'].count('getSharedPreferences('), 1)
        self.assertIn('getSharedPreferences("display", MODE_PRIVATE).getBoolean("outdoor-forced", false)', kotlin['RingActivity.kt'])
        self.assertNotIn('.edit', kotlin['RingActivity.kt'])
        # b137: the reminder keeps only the waiting decisions' window ends, and those reminded of (times), never content.
        reminder = kotlin['DecisionReminder.kt']
        self.assertEqual(sorted(set(re.findall(r'put(\w+)\(', reminder))), ['String'])
        self.assertIn('putString(ENDS, waiting.ends.joinToString(","))', reminder)
        self.assertIn('putString(REMINDED, reminded.distinct().joinToString(","))', reminder)
        self.assertEqual(reminder.count('putString('), 2)
        # The sign-up (P82) keeps unsealed the install ID, its request (ID, code, state, end) and the sign-in key's user
        # name and ID: never the invitation link or its token.
        # b108: the private network keeps only its hold rule (one yes/no) unsealed; the node's state stays in the safe.
        link = kotlin['PrivateLink.kt']
        self.assertEqual(link.count('putBoolean('), 1)
        self.assertNotIn('putString(', link)
        # b108 (Opus recheck): the hold rule is kept only from the company system's start answer, never from a resume's
        # defaults; the pins are compared with the chain the phone verified, never with the certificates as sent.
        self.assertNotIn('PrivateLink.keep(', kotlin['MainActivity.kt'])
        account = kotlin['Account.kt']
        self.assertEqual(account.count('PrivateLink.keep('), 1)
        start = account.index('SettingsInUse.now = start.settings.settings')
        self.assertLess(start, account.index('PrivateLink.keep('))
        self.assertLess(account.index('PrivateLink.keep(') - start, 400)
        self.assertIn('trust.checkServerTrusted(chain, "RSA", host)', link)
        self.assertEqual(link.count('peerCertificates'), 1)
        self.assertIn('verify(session.peerCertificates', link)
        signup = kotlin['SignUp.kt']
        self.assertEqual(sorted(set(re.findall(r'getSharedPreferences\((\w+),', signup))), ['FILE'])
        self.assertNotRegex(signup, r'put\w+\([^\n]*(invitation|token|link)')
        # The sign-in key (P82) keeps only public details unsealed: its ID, the relying party and the user handle.
        self.assertEqual(re.findall(r'putString\(([^\n]+)\)\.commit\(\)', kotlin['AppKey.kt']),
                         ['WebAuthn.b64url(credentialId), request.rpId + " " + WebAuthn.b64url(request.userHandle) + " " + NEW + " " + madeAt',
                          'key.name, key.rpId + " " + WebAuthn.b64url(key.userHandle)'])
        # What sign-in keeps unsealed is who is signed in and the three lock numbers, which the door needs before
        # the fingerprint. The tokens and the server's start answer go only through the safe.
        account = kotlin['Account.kt']
        # And whether this phone was registered for alerts (a yes, never the address), so sign-out knows to remove it.
        # And the person's name beside the ID, so the lock screen says whose key it is (MD hand test, 1 Dec).
        # And (S34, 3a83b2c49787) the server's `key_unused_days` and the last use (the server's own time, the phone's
        # clock, the time since boot, the boot count): numbers only. And a fingerprint of the registered address (never
        # the address), so the Alerts screen can say whether this run's address is the one registered (second review of b87ff11).
        # And (S-b, Opus on e94e6986) a yes that the unsent work is still to be erased at the next opening: no content.
        # And (P370) how many unsent things such an erase took, until the person read it: a number only.
        # And (P331, the owner's review of 259da64e4) a yes that a sign-out was asked for, until a whole wipe clears this file;
        # and (the owner, 22 Dec 2026) a yes that this person read the reports' notice, and
        # (P336, 23 Dec 2026) a second one for the text that names the speed records.
        # And (b65, MD 9 Dec, A) B70's last word from the server, yes or no, for a renewal after a restart.
        # And (P323) a yes that a wipe is under way, in a file of its own, so a stop half-way is finished at the next start.
        # And (P321, #473) the site's time zone name from the start answer: the closed app's check reads `seq` in it and
        # cannot open the safe. It names no person and no server.
        self.assertEqual(re.findall(r'put(?:String|Int|Long|Boolean|StringSet)\((\w+),', account),
                         ['REPORTS_NOTICE', 'SPEED_NOTICE', 'ERASE_DUE', 'ERASE_UNSAID', 'LAST_USED', 'LAST_USED_WALL', 'LAST_USED_SINCE_BOOT', 'LAST_USED_BOOT', 'ALERTS_TOLD', 'ALERTS_FOR', 'USER', 'NAME', 'ANSWER_SERVER', 'ANSWER_WALL', 'ANSWER_SINCE_BOOT', 'ANSWER_BOOT', 'SITE_ZONE', 'AWAY', 'MISSES', 'OFFLINE', 'UNUSED_DAYS', 'SIGNOUT_ON_UNAUTHORIZED_CLIENT', 'SIGN_OUT_DUE', 'WIPE_STARTED', 'SIGN_OUT_DUE', 'WIPE_STARTED', 'FAILED_STARTS'])
        # P323 (Opus review, finding 1): the note is written and removed at once (commit = true), never later (apply).
        self.assertIn('fun note() = written(true) { wiping(app).edit().putBoolean(WIPE_STARTED, true).commit() }\n        var noted = note() || note()', account)
        # P323 (owner's review of 3086bd617): the note's removal is checked too; a note the storage keeps holds this run.
        self.assertIn('fun removed() = written(false) { wiping(app).edit().remove(WIPE_STARTED).remove(FAILED_STARTS).commit() }', account)
        self.assertIn('fun wipeDue(context: Context): Boolean = noteStuck || wiping(context).getBoolean(WIPE_STARTED, false)', account)
        for step in ('{ check(com.example.erp.face.FaceKit.forget(app)) }', '{ check(ChatStore.forget(app)) }', '{ check(forgetServerFiles(app)) }', '{ check(Crashes.forget(app)) }', '{ check(KeptCopies.wipe(app)) }'):
            self.assertIn(step, account)
        # P323 (Opus re-review of a508a5c75): every clearing step checks its write; an unfinished wipe starts no sign-in
        # and sends nothing.
        for step in ('{ check(lock.forget()) }', '{ check(SendSafe.wipe(app)) }', 'check(prefs.edit().clear().apply { if (failed && marked) putBoolean(SIGN_OUT_DUE, true) }.commit())\n', '{ check(SignupStore.forget(app)) }'):
            self.assertIn(step, account)
        self.assertIn('if (!wipeDue(app)) return true\n        val done = wipe()\n', account)
        # P298: the drawn fences' lock is the one the sign-out's wipe holds, and a sending pass stays with its sign-in.
        main = (KOTLIN / 'MainActivity.kt').read_text(encoding='utf-8')
        self.assertIn('drawnWriter = { account.signedInAs()?.let { (made, _) -> account.transportFor(made) } },', main)
        self.assertIn('drawnLock = account,', main)
        # P298: a second finger lets a held corner go, and the map gets the first finger too (needs a running map to be seen).
        fence_map = (KOTLIN / 'MapLibreFenceMap.kt').read_text(encoding='utf-8')
        second = fence_map.split('MotionEvent.ACTION_POINTER_DOWN -> {')[1].split('MotionEvent.ACTION_CANCEL')[0]
        self.assertIn('if (touch.second()) handOver(v, e)', second)
        self.assertIn('view.onTouchEvent(first)', fence_map.split('internal fun handOver(')[1].split('\n    }\n')[0])
        self.assertIn('if (!done) show(Door.Out(SIGNOUT_UNFINISHED)) else if (', account)
        self.assertIn('fun wipeHolds(): Boolean = !wipeCleared()', account)
        self.assertIn('if (Account.signOutDue(context)) return PassEnd.DONE', (KOTLIN / 'SendJob.kt').read_text(encoding='utf-8'))
        self.assertIn('if (Account.signOutDue(app)) return\n', (KOTLIN / 'SendJob.kt').read_text(encoding='utf-8').split('fun plan(')[1].split('JobInfo')[0])  # the wake-up of `send_wake` too
        # What runs without a screen does nothing while a wipe is due: a hanging one runs beside the app from its fourth start on.
        alerts = (KOTLIN / 'AlertCenter.kt').read_text(encoding='utf-8')
        self.assertIn('if (Account.signOutDue(context)) return\n', alerts.split('    fun receive(')[1].split('getSharedPreferences')[0])
        self.assertIn('if (!PhoneLock.hasKey(context) || Account.signOutDue(context) || alert !is AlertAction.Show) return stopReminding(context)', alerts)
        self.assertIn('if (Account.signOutDue(this)) return', alerts.split('class AlertService')[1].split('Account.of(')[0])
        # P319: the waiting decisions' entry too, in the one place that shows it, before anything else.
        self.assertIn('if (Account.signOutDue(app)) return false.also { cancel(app) }\n', kotlin['DecisionReminder.kt'].split('private fun post(')[1].split('SignedDecision.awayWords')[0])
        self.assertEqual(kotlin['DecisionReminder.kt'].count('.notify('), 1)
        # P323 (Opus re-reviews of 8d02ee56a and 798c37461): no invitation spent and no request sent while a wipe stays unfinished.
        signup = (KOTLIN / 'SignUp.kt').read_text(encoding='utf-8')
        for part in ('    private fun start(given: Invitation, keys: KeyAsk) {', '    fun makeAgain(keys: KeyAsk) {', '    private fun make(next: KeyFlow.Step.MakeKey, keys: KeyAsk) {',
                     '    fun send(given: SignupForm, keys: KeyAsk, size: Pair<Int, Int> = photoSize(given.photo)) {', '    fun rekey(given: RekeyForm, keys: KeyAsk) {'):
            self.assertIn('if (wipeHolds()) return', signup.split(part)[1].split('\n    }\n')[0], part)
        # P323, the erase button: one place asks Android to clear the app's data, behind one check, and only its page calls it.
        self.assertEqual([n for n, text in sorted(kotlin.items()) if 'clearApplicationUserData' in text], ['Account.kt'])
        self.assertEqual([n for n, text in sorted(kotlin.items()) if 'eraseApp(' in text], ['Account.kt', 'EraseActivity.kt'])
        self.assertIn('fun eraseOffered(context: Context): Boolean = eraseReady && wipeDue(context)', account)
        self.assertIn('fun eraseApp(context: Context): Boolean = eraseOffered(context) && try {', account)
        # The app's screen sends on before it asks for the account; the page never asks for it (a wipe that hangs holds it).
        self.assertIn('        super.onCreate(savedInstanceState)\n        // P323: before anything asks for the account, which a wipe that hangs still holds.\n        if (Account.eraseOffered(this)) {', kotlin['MainActivity.kt'])
        self.assertNotIn('Account.of', kotlin['EraseActivity.kt'])
        self.assertIn('if (Account.wipeDue(context)) null else signedIn(context, Account.of(context), e)', kotlin['PhoneReports.kt'])
        self.assertIn('if (one != null || !signOutDue(context)) return', account)
        # Counted on the storage before the wipe runs.
        self.assertIn('            if (!kept()) kept()\n            if (failed <= ERASE_AFTER_STARTS) of(context) else {', account)
        # P323 (round-2 audit R2-2): a step that throws keeps the note (the wipe runs again at the next start), and the log
        # carries only the step's number.
        self.assertIn('if (removed() || removed()) {\n                noteStuck = false', account)
        self.assertIn('android.util.Log.w("Account", "wipe $what failed")', account)
        self.assertIn('caught(e, "step $step")', account)
        # P323 (Opus review of 73c687413): nothing handed out while a wipe is due; a failed wipe is not called done.
        self.assertIn('private fun tokens(): Tokens? = if (wipeDue(app) || (PhoneLock.hasKey(app) && !Session.isOpen)) null else', account)
        self.assertIn('const val SIGNOUT_UNFINISHED = "Sign-out is not finished. Close and open the app to finish it."', account)
        # P323 (the owner, 22 December 2026): only when the note could not be written because the storage is full.
        self.assertIn('const val SIGNOUT_STORAGE_FULL = "This phone\'s storage is full. Free some space, then come back to this app to finish signing out."', account)
        self.assertIn('storageFull = !noted && noteStuck && freeBytes(app) < FULL_BYTES', account)
        self.assertIn('putBoolean(SIGNOUT_ON_UNAUTHORIZED_CLIENT, start.settings.settings.signoutOnUnauthorizedClient)', account)
        self.assertIn('putString(ALERTS_FOR, told(address))', account)
        self.assertIn(r'digest("alerts-told\n$address".toByteArray())', account)
        self.assertIn('putInt(UNUSED_DAYS, start.settings.settings.keyUnusedDays)', account)
        # SF2 (second review of b5014ac8): the server's own time, never a ratchet.
        self.assertNotIn('maxOf(', account.split('private fun keepUse(')[1].split('\n    }\n')[0])
        # P370: done, the numbers of the due erases that are done, sealed too.
        self.assertEqual(sorted(set(re.findall(r'safe\.put\((\w+),', account))), ['START', 'TOKENS', 'done'])
        self.assertNotRegex(account, r'prefs\.[^\n]*(TOKENS|START|access|refresh)')
        # What the alerts remember unsealed are two sets of short fingerprints, nothing else.
        # Fingerprints of what waits and of chats with something unread, and two plain counts: nothing readable.
        self.assertEqual(sorted(set(re.findall(r'put\w+\("(\w+)"', kotlin['AlertCenter.kt']))), ['chats', 'deciding', 'mails', 'notices', 'rejected', 'seqs', 'several', 'work'])  # several: the mark of the Several alert (P183), a server mark like the others
        self.assertEqual(re.findall(r'getSharedPreferences\("(\w+)"', kotlin['MainActivity.kt']), ['display'])
        seal = (NATIVE / 'core/src/main/kotlin/com/example/erp/core/Seal.kt').read_text(encoding='utf-8')
        self.assertIn('"AES/GCM/NoPadding"', seal)
        self.assertIn('SecureRandom().nextBytes(it)', seal)
        self.assertEqual(seal.count('cipher.updateAAD(name.toByteArray())'), 2)

    def test_the_chat_stand_in_stays_out_of_the_real_app_and_sends_nothing(self):
        frame = (KOTLIN / 'AppFrame.kt').read_text(encoding='utf-8')
        self.assertRegex(frame, r'CHAT\("Chat", "Chat", R\.drawable\.ic_chat, testOnly = true, module = "chat"(, screen = Screen\.\w+)?\)')
        # The stand-in keeps everything in memory: no storage, no network, no safe.
        preview = (TEST_ONLY / 'ChatPreview.kt').read_text(encoding='utf-8')
        self.assertNotRegex(preview, r'Safe|SharedPreferences|HttpTransport|Saver|File\(')
        screen = (KOTLIN / 'ChatScreen.kt').read_text(encoding='utf-8')
        # People are told that the company keeps and can read every message: on the list, in a room, in a
        # conversation and where a new one is written.
        self.assertIn('const val CHAT_NOT_PRIVATE = "Company chat is not private: the company keeps every message and can read it."', screen)
        self.assertEqual(screen.count('Muted(CHAT_NOT_PRIVATE)'), 4)
        # Every chat button needs its action: the five that change something have no default.
        actions = screen.split('class ChatActions(')[1].split('\n)')[0]
        fields = re.findall(r'^    val (\w+): ([^\n]+),$', actions, re.M)
        self.assertEqual([name for name, _ in fields], ['opened', 'send', 'delete', 'sign', 'makeTask', 'newId', 'startDirect'])
        self.assertEqual([name for name, kind in fields if ' = ' in kind], ['newId', 'startDirect'])
        # The two with a default are no button without an action: an ID maker, and the one-to-one chat, whose button
        # exists only when its action was given and the setting (off by default) allows it.
        self.assertIn('val newId: () -> String = { UUID.randomUUID().toString() },', actions)
        self.assertIn('val startDirect: ((user: String) -> String?)? = null,', actions)
        self.assertIn('val direct = actions.startDirect.takeIf { settings.chatOneToOne }', screen)
        self.assertIn('onDirect = if (direct != null) ({ taskNote = null; choosing = true }) else null,', screen)
        self.assertEqual(screen.count('actions.startDirect'), 1)
        settings = (NATIVE / 'core/src/main/kotlin/com/example/erp/core/AppSettings.kt').read_text(encoding='utf-8')
        self.assertIn('YesNo("chat_one_to_one", "B36", "One-to-one chats", false)', settings)
        # How long chat stays on the phone is a setting: 7 days by default, never more than 30; conversations are
        # archived after 72 hours by default (1 to 720).
        rules = (NATIVE / 'core/src/main/kotlin/com/example/erp/core/Chat.kt').read_text(encoding='utf-8')
        self.assertIn('Whole("chat_keep_days", "B39", "Chat kept on the phone", 7, 1, 30, "days")', settings)
        self.assertIn('Whole("chat_archive_hours", "B39", "Conversations archived after", 72, 1, 720, "hours")', settings)
        self.assertIn('fun kept(thread: ChatThread, now: LocalDateTime, days: Int = AppSettings.DEFAULTS.chatKeepDays): ChatThread? {', rules)
        self.assertIn('val edge = now.minusDays(days.toLong())', rules)
        self.assertIn('hours: Int = AppSettings.DEFAULTS.chatArchiveHours): Boolean = !thread.last.at.plusHours(hours.toLong()).isAfter(now)', rules)

    def test_the_mail_stand_in_stays_out_of_the_real_app_and_the_protections_are_built_in(self):
        frame = (KOTLIN / 'AppFrame.kt').read_text(encoding='utf-8')
        self.assertRegex(frame, r'MAIL\("Mail", "[^"]+", R\.drawable\.ic_mail, Group\.WORK, testOnly = true, module = "mail"(, screen = Screen\.\w+)?\)')
        self.assertNotIn('MAIL', frame.split('enum class Place')[1].split('\n}')[0])
        preview = (TEST_ONLY / 'MailPreview.kt').read_text(encoding='utf-8')
        self.assertNotRegex(preview, r'Safe|SharedPreferences|HttpTransport|Saver|File\(|UriHandler|Intent')
        screen = (KOTLIN / 'MailScreen.kt').read_text(encoding='utf-8')
        # A link is opened only from the question that shows its real host, and nowhere else.
        self.assertEqual(screen.count('onOpenLink(link)'), 1)
        # Asked in a dialog, so the question is on screen wherever the link was (walk F13).
        asked = screen.split('if (asked == link && host != null) AppAlertDialog(')[1].split('\n            )')[0]
        self.assertIn('It leads to $host.', asked)
        self.assertIn('onOpenLink(link)', asked)
        self.assertNotRegex(screen, r'WebView|UriHandler|Intent\(')
        # "Save to the phone" is the owner's setting, and it is off: the one button exists only where the setting
        # allows it and an action was given; otherwise the person is told it is switched off.
        settings = (NATIVE / 'core/src/main/kotlin/com/example/erp/core/AppSettings.kt').read_text(encoding='utf-8')
        self.assertIn('YesNo("mail_save_attachments", "B41", "Save mail attachments to the phone", false)', settings)
        self.assertIn('saveAttachments: Boolean = AppSettings.DEFAULTS.mailSaveAttachments,', screen)
        self.assertIn('val save: ((file: String) -> Unit)? = null,', screen)
        self.assertEqual(len(re.findall(r'[Ss]ave to (?:the )?phone"\s*,', screen)), 1)
        self.assertIn('val save = actions.save.takeIf { saveAttachments }', screen)
        # With saving off the attachment's row says it cannot be opened yet and is no button (walk F12).
        self.assertIn('onFile = if (save != null) ({ file = it; view = View.FILE }) else null', screen)
        self.assertIn('if (save != null) OutlineButton("Save to the phone", { save(file) })', screen)
        self.assertEqual(screen.count('actions.save'), 1)
        # The only one who gives that action is the test-only stand-in, and it saves nothing.
        kotlin = {p.name: p.read_text(encoding='utf-8') for p in [*KOTLIN.glob('*.kt'), *TEST_ONLY.glob('*.kt')]}
        self.assertEqual(sorted(name for name, text in kotlin.items() if re.search(r'(?<!class )MailActions\(', text)), ['MailPreview.kt'])
        self.assertIn('save = { file -> note = "Stand-in: $file would be saved to the phone." },', preview)
        # Whose mail is "outside" comes from the settings; with none set, every address is outside (the careful way).
        self.assertIn('Texts("mail_company_domains", "B42", "Company mail domains", emptyList(), lower = true, valid = ::domain, what = "domains")', settings)
        self.assertIn('This mail goes outside the company', screen)
        rules = (NATIVE / 'core/src/main/kotlin/com/example/erp/core/Mail.kt').read_text(encoding='utf-8')
        self.assertIn('RECEIVED("Received")', rules)
        self.assertNotIn('"Inbox"', rules.split('enum class Folder')[1].split('}')[0])
        self.assertIn('domain.isEmpty() || domain !in company', rules)
        # The host shown is never converted from special letters (programs disagree on the result), and a link with
        # anything outside plain printable ASCII, or a numeric host, cannot be opened.
        self.assertNotIn('IDN', rules)
        self.assertIn("link.all { it in '!'..'~' }", rules)
        self.assertIn('!numeric && !local', rules)
        # What is being written is kept in memory only, never in the state Android stores outside the app.
        for name in ('MailScreen.kt', 'ChatScreen.kt'):
            text = (KOTLIN / name).read_text(encoding='utf-8')
            self.assertNotRegex(text, r'(body|subject|to|draft|asked|file) by rememberSaveable', name)

    def test_the_real_mail_asks_the_gate_first_and_keeps_nothing_of_a_mail(self):
        """b74 (mail phase 3): the list, one mail and its attachments only after the gate; nothing of a mail kept."""
        screen = (KOTLIN / 'ServerMailScreen.kt').read_text(encoding='utf-8')
        loop = screen.split('LaunchedEffect(here.version, tick, chosenAccount, link.signingIn) {')[1].split('    // An alert for one mail')[0]
        # The gate first, every time: the kept copy and every read only inside its RUN.
        self.assertLess(loop.index('current.gate()'), loop.index('link.session('))
        self.assertNotIn('here.gate()', loop)
        self.assertLess(loop.index('if (now != MailGate.RUN) {'), loop.index('link.kept('))
        self.assertLess(loop.index('if (now != MailGate.RUN) {'), loop.index('clear()'))
        self.assertEqual(screen.count('link.kept('), 2)
        self.assertEqual(screen.count('delay(minOf(MAIL_RECHECK_MS, before, withContext(Dispatchers.IO) { current.hiddenIn() })'), 1)
        # b78: Chat also looks again when the offline limit ends, with the account's own time left.
        chat = (KOTLIN / 'ServerChatScreen.kt').read_text(encoding='utf-8')
        self.assertEqual(chat.count('delay(minOf(RECHECK_MS, before, withContext(Dispatchers.IO) { here.hiddenIn() })'), 1)
        self.assertIn('hiddenIn = account::copiesHiddenInMs)', (KOTLIN / 'MainActivity.kt').read_text(encoding='utf-8').split('ChatHere(chatLink')[1].split('\n')[0])
        # Nothing of a mail in the state Android keeps, no other app, no web view, no saving.
        self.assertNotIn('rememberSaveable', screen)
        self.assertNotRegex(screen, r'WebView|UriHandler|Intent\(|FileProvider|MediaStore|getExternal')
        # An attachment only inside the app, in the opened-files folder, gone on Close and when Mail goes.
        self.assertIn('link.file(session, account, attachment, DriveOpen.root(context))', screen)
        self.assertIn('DisposableEffect(Unit) { onDispose { DriveOpen.sweep(context) } }', screen)
        self.assertIn('file.first.parentFile?.deleteRecursively()', screen)
        mail = (KOTLIN / 'MailLink.kt').read_text(encoding='utf-8')
        self.assertIn('Fetched.Whole -> if (!synchronized(MAIL_LOCK) { generation == mine && Session.isOpen }) MailResult.Failed(MailTrouble.SIGNED_OUT)', mail)
        self.assertIn('if (got is MailResult.Got && !Jmap.looksLike(Jmap.view(attachment), head(got.value))) {', mail)
        # R24: the rest of a long mail is its text part's file in a private folder, read a page at a time, never whole
        # in memory, and deleted when the mail goes (also every lock's sweep of the opened-files folder).
        self.assertNotIn('readBytes', mail)
        self.assertIn('DisposableEffect(held) { onDispose { held?.forEach { it.second.parentFile?.deleteRecursively() } } }', screen)
        self.assertIn('if (DriveFiles.askOnData(Jmap.restBytes(mail.parts), metered())) restAsking = true else restAsked = true', screen)
        # Review 1: no screenshot while Mail is shown; review 3: a file that comes late never stays.
        self.assertIn('    KeepOffScreenshots()\n    val link = here.link', screen)
        self.assertIn('came?.parentFile?.deleteRecursively()', screen)
        self.assertIn('if (result !is MailResult.Got) folder.deleteRecursively()', mail)
        jmap = (NATIVE / 'core/src/main/kotlin/com/example/erp/core/Jmap.kt').read_text(encoding='utf-8')
        view = jmap.split('fun view(attachment: MailAttachment): DriveView {')[1].split('fun notFetched')[0]
        self.assertNotIn('OTHER_APP', view)
        # A mail alert, new or read elsewhere, makes the open Mail read again; the app's own "seen" does not.
        alerts = (KOTLIN / 'AlertCenter.kt').read_text(encoding='utf-8')
        self.assertIn('if (tell && slot == Slot.MAIL && Session.isOpen) inAppMail?.invoke()', alerts)
        activity = (KOTLIN / 'MainActivity.kt').read_text(encoding='utf-8')
        self.assertIn('mapOf("kind" to "read", "what" to what), tell = false)', activity)
        self.assertIn('mail = if (now is Door.In && BuildConfig.CHAT_AND_MAIL && mail.config.ready) {', activity)

    def test_mail_reads_only_and_always_names_what_it_asks_for(self):
        jmap = (NATIVE / 'core/src/main/kotlin/com/example/erp/core/Jmap.kt').read_text(encoding='utf-8')
        # Phase 1 (b61) reads only: no call that changes or sends a mail, never HTML parts or every body value.
        for word in ('/set"', 'EmailSubmission', 'fetchHTMLBodyValues', 'fetchAllBodyValues', '"htmlBody"'):
            self.assertNotIn(word, jmap)
        # Every get names its properties (the default set is heavy and holds the bodies).
        gets = re.split(r'"(?:Email|Mailbox)/get",', jmap)[1:]
        self.assertGreaterEqual(len(gets), 6)
        for call in gets:
            self.assertIn('"properties" to', call.split('"o",')[0].split('"f")')[0][:400])
        self.assertIn('"calculateTotal" to false', jmap)
        # Only these methods are ever named (b61 review): anything else written as "Type/method" fails here.
        named = set(re.findall(r'"([A-Z][A-Za-z]*/[a-z][A-Za-z]*)"', jmap))
        self.assertEqual(named, {'Mailbox/get', 'Email/query', 'Email/get', 'Email/changes'})

    def test_today_shows_counts_only_and_its_stand_in_asks_no_server(self):
        rules = (NATIVE / 'core/src/main/kotlin/com/example/erp/core/Today.kt').read_text(encoding='utf-8')
        # What Today knows holds no amount and no other person's name: counts, states and times only.
        facts = rules.split('data class TodayFacts(')[1].split('\n)')[0]
        self.assertNotRegex(facts, r'(?i)amount|total:|rupee|BigDecimal|Money|names?:')
        # Nothing the server writes freely reaches Today: no text field at all in what Today knows.
        self.assertNotRegex(facts, r': (List<)?String')
        self.assertIn('!facts.online -> null', rules.split('fun emptyLine(')[1].split('\n    }')[0])
        # "Nothing is waiting" is never said when a check failed.
        empty = rules.split('fun emptyLine(')[1].split('\n    }')[0]
        self.assertLess(empty.index('facts.failed.isNotEmpty() -> null'), empty.index('"Nothing is waiting for you today."'))
        # A deadline today sorts first.
        self.assertIn('compareBy<Card> { !urgent(it) }', rules)
        preview = (TEST_ONLY / 'TodayPreview.kt').read_text(encoding='utf-8')
        self.assertNotRegex(preview, r'Safe|SharedPreferences|HttpTransport|Saver|File\(')
        frame = (KOTLIN / 'AppFrame.kt').read_text(encoding='utf-8')
        # Signed in, Cockpit shows the server's figures (P150); Today's stand-in only in a test build without sign-in.
        self.assertRegex(frame, r'COCKPIT\("Cockpit", "Cockpit", R\.drawable\.ic_cockpit, module = "cockpit"(, screen = Screen\.\w+)?\)')
        screen = (KOTLIN / 'TodayScreen.kt').read_text(encoding='utf-8')
        # A card is a button only when it has somewhere to lead.
        self.assertIn('onClick = if (lead != null) ({ onOpen(lead) }) else null', screen)
        # And its place must be one this build shows: a card for a module that is off is no button.
        self.assertIn('val lead = card.lead?.takeIf { it in open }', screen)
        leads = frame.split('val leads = setOfNotNull(')[1].split('\n    )')[0]
        self.assertIn('Lead.INBOX.takeIf { Place.INBOX in places }, Lead.CHAT.takeIf { Place.CHAT in places }, Lead.MAIL.takeIf { Tool.MAIL in tools }', leads)
        # Every card opens its place (walk F5), and only a place this person is shown.
        self.assertIn('Lead.MY_ATTENDANCE.takeIf { Tool.ATTENDANCE in tools }, Lead.MY_TEAM.takeIf { Tool.TEAM in tools }, Lead.TEAM_RECORDS.takeIf { Tool.TEAM in tools }', leads)
        self.assertIn('Lead.FACES.takeIf { Tool.FACES in tools }', leads)
        # Signed in: the server's attendance cards and the person's figures on one page; otherwise the stand-in; a tool
        # opened from a card is drawn over Cockpit.
        self.assertIn('Place.COCKPIT -> when {\n                    tool != null -> more()', frame)
        # Design stage 2: the vault card counts the server's Inbox list (the bar's number) and the tasks card the server's tasks.
        # Both are the frame's own readings (one reading, one number), and only for a person who has the place.
        # P396: read anew when the person's access changed (the key), never a screen opened over it.
        self.assertIn('state.attendance != null -> androidx.compose.runtime.key(accessRound) { ServerCockpitScreen(\n                        state.attendance, onOpen = onLead, open = leads, figures = state.cockpit,\n'
                      '                        inbox = inboxRead.takeIf { state.inbox != null && inboxShown }, tasks = tasksRead.takeIf { state.tasks != null && tasksShown }?.let { it to settings.tasksCount },\n'
                      '                        faces = (if (facesOffline) Reading<FaceWork>(true, null) else facesRead).takeIf { facesServer != null },\n'
                      '                        onReload = { inboxRead = Reading(); tasksRead = Reading(); facesRead = Reading(); facesOffline = false; reload++ }, person = state.person, onAccount = toMore,\n'
                      '                        onComputer = toComputer, computerNote = computerNote, onList = { cardList = it }, admin = state.adminLists != null,\n', frame)
        # P334: the maker's battery card is the frame's own, handed in the same call. P382: the alerts line wins its place. P384: the update below.
        self.assertIn('notice = {\n'
                      '                            if (cannotRing != null) AlertLine(cannotRing, state.alerts, alertActions)\n'
                      '                            else if (state.battery == BatteryStep.CARD) BatteryCard(state.alerts, alertActions)\n'
                      '                            state.update?.let { UpdateNoticeCard(it) }\n                        },\n                    ) }', frame)
        self.assertIn('val cannotRing = alertLine(state.alerts)', frame)
        # The QR button is drawn in every build (the owner, 5 Dec). It opens "Sign in on a computer" only where the route
        # is offered (the tool is listed); elsewhere it says one fixed sentence, why not, and nothing else (cleanup 2.74).
        self.assertIn('val toComputer = if (Tool.COMPUTER in tools) ({ open(Tool.COMPUTER) }) else null', frame)
        self.assertIn('val computerNote = computerWhy ?: COMPUTER_LATER', frame)
        self.assertIn('const val COMPUTER_LATER = "Sign in on a computer comes in a later build."', screen)
        self.assertIn('const val COMPUTER_TITLE = "Computer sign-in"', screen)
        self.assertIn('Surface({ if (onComputer != null) onComputer() else computer = true }, round.semantics { contentDescription = COMPUTER_TITLE }', screen)
        # The notice (the delta of 5 Dec): the heading, why not (the note) and one Close; it leads nowhere.
        self.assertIn('if (computer) ComputerNotice(note) { computer = false }', screen)
        notice = screen.split('private fun ComputerNotice(')[1].split('\n}\n')[0]
        self.assertIn('Text(COMPUTER_TITLE, Modifier.semantics { heading() }', notice)
        self.assertIn('Text(note, style = MaterialTheme.typography.bodyMedium, color = Look.Muted)', notice)
        self.assertIn('CapsuleButton("Close", onClose,', notice)
        self.assertNotRegex(notice, r'onOpen|goTo|openWeb|Lead\.')
        # The letters on the account button are the name the server gave at sign-in, never the user ID.
        self.assertIn('person = (now as? Door.In)?.person?.shownName,', (KOTLIN / 'MainActivity.kt').read_text(encoding='utf-8'))
        self.assertIn("val shownName: String? get() = employeeName.takeIf { it != user && '@' !in it }", (NATIVE / 'core/src/main/kotlin/com/example/erp/core/SignIn.kt').read_text(encoding='utf-8'))
        self.assertIn("name?.takeIf { '@' !in it }", rules)
        # Cockpit itself reads neither Inbox nor Tasks.
        self.assertNotRegex(screen, r'ServerInbox|ServerTasks|\.list\(\)|\.book\(\)|ReadOrder')
        # The vault card only when something waits or the count is not known; never "Waiting for fingerprint" then.
        vault_fn = rules.split('fun vault(')[1].split('\n    }')[0]
        self.assertIn('if (count == 0) return null', vault_fn)
        self.assertIn('if (Lead.INBOX !in open) return null', vault_fn)
        self.assertEqual(rules.count('"Waiting for fingerprint"'), 1)
        # b125: one number per thing. The card counts only what the person can act on, the rows the bar's Inbox number
        # counts; an entry returned before 1 Dec (R9) and a rejected team entry (P159) are never counted.
        self.assertIn('val (verify, decide) = items.filter { inboxCounted(it, facesApart) }.partition { it.reason == "verify" }', rules)
        self.assertIn('counts[Place.INBOX] = list.count { Today.inboxCounted(it, facesApart = faces != null) }', frame)
        self.assertNotRegex(vault_fn, r'returned|rejected|TEAM_RECORDS')
        self.assertNotIn('Correct rejected', rules)
        self.assertIn('val hero = Today.vault(facts, now, open)', screen)
        self.assertIn('it.kind != CardKind.TO_VERIFY && it.kind != CardKind.TO_APPROVE && it.kind != CardKind.RETURNED', screen)
        # The vault card: counts and urgency only, and its button opens Inbox without saying "sign".
        vault = rules.split('fun vault(')[1].split('\n    }')[0]
        self.assertNotRegex(vault, r'(?i)amount|rupee|₹|\bsign\b')
        self.assertIn('action = hero.action?.let { it.label to { onOpen(it.lead) } } ?: ("Try again" to onRefresh).takeIf { retry },', screen)
        # The QR notice is the owner's fixed sentence (5 Dec, cleanup row 2.15); no other text of the page says "Sign".
        self.assertNotRegex(screen.replace('"Sign in on a computer comes in a later build."', ''), r'"[^"]*\bSign\b[^"]*"')
        # Tasks on Cockpit: counts by kind, never a task's own words.
        self.assertNotRegex(rules.split('data class TasksDay(')[1].split(')')[0], r'String')
        self.assertIn('else -> TestParts.Today(open = leads, onOpen = onLead, onAccount = toMore, onComputer = toComputer, computerNote = computerNote)', frame)
        self.assertIn('TodayScreen(day.who, shown, now, onOpen, onRefresh = { retried = true }, open = open, person = STAND_IN_PERSON, onAccount = onAccount, onComputer = onComputer, computerNote = computerNote) }', preview)
        # The green card (the owner, 5 Dec): the design's C1 shape, one summary line of the two kinds, one pill to Inbox;
        # without a connection the first kind, then "as last read".
        self.assertIn('val pieces = if (!facts.online) listOf(kinds.first().piece, "no connection, as last read") else kinds.map { it.piece }', rules)
        self.assertIn('return Vault(label, "$count waiting", pieces.joinToString(" · "), waiting.sumOf { it.urgent }, action, chips = listOfNotNull(toFaces.takeIf { faces != null && waiting.isNotEmpty() }))', rules)
        self.assertIn('chips = hero.chips.map { it.label to { onOpen(it.lead) } },', screen)
        self.assertNotIn('second =', screen.split('VaultCard(')[1].split(')\n')[0])

    def test_a_decision_needs_the_fingerprint_and_inbox_is_a_stand_in(self):
        frame = (KOTLIN / 'AppFrame.kt').read_text(encoding='utf-8')
        # Inbox is in a real build (MD, 1 Dec), but only with the server's: never the stand-in, never without a sign-in.
        self.assertIn('INBOX("Inbox", "Inbox", R.drawable.ic_inbox, module = "inbox", screen = Screen.INBOX)', frame)
        self.assertIn('val serverOnly = { place: Place -> !state.testBuild && ((place == Place.INBOX && state.inbox == null) || (place == Place.TASKS && state.tasks == null) || (place == Place.COCKPIT && (state.cockpit == null || state.attendance == null))) }', frame)
        self.assertIn('(place == Place.INBOX && state.inbox == null)', frame)
        self.assertIn('if (server != null) ServerInboxScreen(server, decide, jump = jump', frame)
        # The frame cannot be built without the fingerprint question: it has no default.
        self.assertIn('    sign: (what: String, done: (Boolean, String?) -> Unit) -> Unit,', frame)
        self.assertIn('    alertActions: AlertActions,', frame)
        main = (KOTLIN / 'MainActivity.kt').read_text(encoding='utf-8')
        self.assertIn('sign = ::sign,', main)
        self.assertIn('lock.confirm(this, what, answer)', main)
        self.assertIn('done(result is LockResult.Confirmed,', main)
        lock = (KOTLIN / 'PhoneLock.kt').read_text(encoding='utf-8')
        # Signing is the same proof as opening: the chip's key, misses counted, and the released key thrown away.
        confirm = lock.split('fun confirm(')[1].split('private fun unlock(')[0]
        self.assertIn('it.fill(0)', confirm)
        self.assertIn('ask(activity, title, cipher, countMisses = true, done = done, what = what)', lock)
        self.assertIn('setDescription(what)', lock)
        screen = (KOTLIN / 'InboxScreen.kt').read_text(encoding='utf-8')
        # A decision is sent only from inside the answer to the fingerprint question, and only after a match.
        self.assertEqual(screen.count('actions.decide('), 1)
        decide = screen.split('fun decide(')[1].split('\n    }\n')[0]
        self.assertLess(decide.index('actions.sign(Inbox.question(decision, target))'), decide.index('if (signed) {'))
        self.assertLess(decide.index('if (signed) {'), decide.index('actions.decide('))
        # Approve exists only once the person said they looked; nothing typed is kept outside the app's memory.
        self.assertIn('if (seen) MainButton("Approve with your fingerprint", onApprove)', screen)
        self.assertNotRegex(screen, r'(typed|quick|until|trouble|result) by rememberSaveable')
        actions = screen.split('class InboxActions(')[1].split('\n)')[0]
        self.assertNotIn('= {', actions)
        rules = (NATIVE / 'core/src/main/kotlin/com/example/erp/core/Inbox.kt').read_text(encoding='utf-8')
        # Two decisions and no final one. No "decide later": who does not decide delegates or is reminded.
        self.assertIn('enum class Decision(val done: String) { APPROVED("Approved"), REJECTED("Rejected") }', rules)
        self.assertNotRegex(rules + screen, r'Hold\b|Decide later|ON_HOLD')
        # The reminder's words are the rules' own; its hours are a setting (2 by default, 1 to 24), not a choice.
        self.assertIn('OutlineButton(Alerts.remindLabel(remindHours), onRemind)', screen)
        alerts = (NATIVE / 'core/src/main/kotlin/com/example/erp/core/Alerts.kt').read_text(encoding='utf-8')
        self.assertIn('fun remindLabel(hours: Int = AppSettings.DEFAULTS.remindHours): String = "Remind me in ${hours(hours)}"', alerts)
        self.assertIn('private fun hours(n: Int) = if (n == 1) "1 hour" else "$n hours"', alerts)
        settings = (NATIVE / 'core/src/main/kotlin/com/example/erp/core/AppSettings.kt').read_text(encoding='utf-8')
        self.assertIn('Whole("remind_hours", "B47", "\\"Remind me later\\" for approvals", 2, 1, 24, "hours")', settings)
        preview = (TEST_ONLY / 'InboxPreview.kt').read_text(encoding='utf-8')
        self.assertNotRegex(preview, r'Safe|SharedPreferences|HttpTransport|Saver|File\(')

    def test_the_real_inbox_decides_only_after_the_fingerprint_once_per_request(self):
        screen = (KOTLIN / 'ServerInbox.kt').read_text(encoding='utf-8')
        decide = screen.split('fun decide(verdict: Verdict) {')[1].split('\n    }\n')[0]
        # Nothing is sent before the fingerprint matched; the question says what is signed.
        # A PM's check-out confirmed by HR says "check-out" in the question (Q5, #218 c27242c1).
        ask = 'sign(Approvals.question(verdict, entry, sites, words, item.hr?.checkoutOnly == true, cause))'
        self.assertLess(decide.index('if (busy || asOf != null || !Approvals.decidable(entry)) return'), decide.index(ask))
        self.assertLess(decide.index(ask), decide.index('if (!signed) {'))
        # A fingerprint answer that comes after the view went sends nothing; Back waits while a decision is on its way.
        self.assertLess(decide.index('if (!shown.get()) return@sign'), decide.index('if (!signed) {'))
        # b77: Back waits only while the decision is on its way, never for a fingerprint question that does not answer.
        self.assertIn('val back = { if (!sending) onBack() }', screen)
        self.assertIn('BackHandler(onBack = back)', screen)
        # An alert's tap is resolved only against a list read after it.
        self.assertIn('if (readFor !== asked || sending) return@LaunchedEffect', screen)
        # While a decision is on its way no button shows, and the line says why Back waits.
        self.assertIn('sending -> Status(StatusKind.WAIT, "Sending your decision. Wait for the answer.")', screen)
        # P319: the one send is reached from the fingerprint's answer, or again (the same ID and arguments, so the header
        # made at the tap, never a new signature) for a `busy` decision the phone could not keep.
        self.assertLess(decide.index('if (!signed) {'), decide.index('send(verdict, key, id, args, cause)'))
        self.assertIn('sent = SentDecision(key, id) { send(verdict, key, id, args, cause) }', decide)
        self.assertEqual(screen.count('server.decide('), 1)
        self.assertEqual(screen.count('send(verdict, key, id, args, cause)'), 2)
        # The resend by itself is one shared part, for the attendance, team request and whole sheet pages: busy only.
        shared = (KOTLIN / 'Decisions.kt').read_text(encoding='utf-8')
        self.assertIn('words.kept || !words.keepId -> Unit\n        words.busy && sent != null -> AutoRecover(!sending) { sent.again() }', shared)
        self.assertEqual(shared.count('.again()'), 1)
        self.assertIn('NotSettled(words, sent, sending, server::status,', screen)
        team = (KOTLIN / 'TeamDecisionPage.kt').read_text(encoding='utf-8')
        self.assertIn('NotSettled(words, sent, sending, server::status,', team)
        self.assertIn('sent = SentDecision(key, id) { send(approve, r.version, key, id, args) }', team.split('if (!signed) {')[1])
        self.assertEqual((team.count('server.teamDecide('), team.count('sign(')), (1, 1))
        self.assertEqual(screen.count('sign('), 1)
        # One request ID per decision, kept for a retry until the server answered for good, wiped at sign-out.
        sending = screen.split('fun send(verdict: Verdict, key: String, id: String, args: Map<String, String?>, cause: String?) {')[1].split('\n    }\n')[0]
        self.assertIn('val id = InboxIds.of(key)', decide)
        self.assertIn('if (!answer.keepId) InboxIds.forget(key)', sending)
        self.assertIn('server.decide(id, verdict, args)', sending)
        self.assertIn('InboxIds.clear()', (KOTLIN / 'Account.kt').read_text(encoding='utf-8').split('private fun wipe()')[1])
        # The same for Tasks: unsent new tasks and the IDs of unanswered actions go at sign-out.
        self.assertIn('forgetServerTasks()', (KOTLIN / 'Account.kt').read_text(encoding='utf-8').split('private fun wipe()')[1].split('\n    }\n')[0])
        # Nothing of the Inbox is written to the phone, and it reads no setting: approvals are always signed.
        self.assertNotRegex(screen, r'Safe|SharedPreferences|File\(|rememberSaveable|settings')
        rules = (NATIVE / 'core/src/main/kotlin/com/example/erp/core/Inbox.kt').read_text(encoding='utf-8')
        # No Return; a remark goes only with a flag, or with a rejection's reason the server asked for (N26, 5 Dec):
        # a rejection asks none first (P155), and the page passes no remark unless one was asked; 409 is resent with the same ID.
        self.assertIn('enum class Verdict(val word: String, val server: String, val method: String) {', rules)
        self.assertNotRegex(rules.split('enum class Verdict')[1].split('}')[0], r'Return')
        self.assertIn('private fun carries(verdict: Verdict) = verdict == Verdict.FLAG || verdict in REJECTS', rules)
        self.assertIn('remark.trim().takeIf { carries(verdict) && it.isNotEmpty() }?.let { "remarks" to it }', rules)
        self.assertIn('val words = if (verdict == Verdict.FLAG || reasonAsked) remark else ""', decide)
        self.assertNotIn('on the web for now', rules.split('fun said(verdict: Verdict')[1])
        self.assertIn('code == "in_progress" -> Said(', rules)
        # Only an attendance entry opens on the phone; no amount is read anywhere.
        self.assertIn('fun opensHere(item: WaitingItem): Boolean = item.doctype == ATTENDANCE && item.reason in HERE', rules)
        self.assertNotRegex(screen + rules.split('The real Inbox of Release 1')[1], r'Money\.|\.amount\b|"amount"')

    def test_a_whole_sheet_is_decided_after_the_fingerprint_once_per_request(self):
        # b72: `review_many`, read live and signed with the counts (P315: and the rejected); one request ID per sheet as
        # seen. Kept without signal, the server takes it only within `decision_signature_seconds`.
        page = (KOTLIN / 'SheetScreen.kt').read_text(encoding='utf-8')
        approve = page.split('fun send(chosen: TeamSite, decided: List<Pair<SheetReview.Row, Verdict>>) {')[1].split('\n    }\n')[0]
        self.assertIn('if (busy || decided.isEmpty() || !tapped.compareAndSet(false, true)) return', approve)
        self.assertIn('tapped.set(false)', approve.split('if (!signed) {')[1])
        self.assertLess(approve.index('sign(SheetReview.question(chosen.label, approve, rejected))'), approve.index('if (!signed) {'))
        self.assertLess(approve.index('if (!shown.get()) return@sign'), approve.index('if (!signed) {'))
        self.assertLess(approve.index('if (!signed) {'), approve.index('deliver(chosen, decided, key, id)'))
        # P319: one send, reached from the fingerprint's answer, or again (the same ID and entries) for a busy sheet.
        self.assertIn('sent = SentDecision(key, id) { deliver(chosen, decided, key, id) }', approve)
        self.assertEqual((page.count('server.reviewMany(id,'), page.count('deliver(chosen, decided, key, id)')), (1, 2))
        # P315: the names go out of the list of those waited for before the send, also when the page sends again.
        self.assertLess(page.index('        held.sending(names)\n'), page.index('server.reviewMany(id,'))
        self.assertIn('NotSettled(said, sent, sending, server::status,', page)
        # b77: one answer per question; a fingerprint step that fails to open frees the page and sends nothing.
        self.assertLess(approve.index('if (!answered.compareAndSet(false, true)) return@sign'), approve.index('if (!shown.get()) return@sign'))
        self.assertIn('if (!answered.compareAndSet(false, true)) throw e', approve)
        self.assertIn('trouble = FINGERPRINT_NOT_OPENED', approve)
        self.assertIn('val back = { if (!sending) onBack() }', page)
        main = (KOTLIN / 'MainActivity.kt').read_text(encoding='utf-8')
        once = main.split('internal fun <T> askOnce(')[1].split('\n}\n')[0]
        self.assertIn('open { result -> if (answered.compareAndSet(false, true)) done(result) }', once)
        self.assertIn('if (erasing() || !answered.compareAndSet(false, true)) throw e', once)
        # b97: every question, the app key's too, goes through the one guard (`guarded`).
        signing = main.split('private fun ask(what: String, decision: Boolean, done: (Boolean, String?) -> Unit, noKey: String = NO_KEY_DECISION) =')[1].split('    /**\n     * b97: one question in which')[0]
        self.assertIn('guarded({ answer -> if (decision) decisionQuestion(what, answer, noKey) else lock.confirm(this, what, answer) })', signing)
        self.assertIn('guarded({ answer ->\n            askSigned(', main)
        self.assertEqual(main.count('askOnce(open = '), 1)
        # Opus recheck: the signed check-in, the site walk and the late saves ask through keySigned, handed to the screens.
        self.assertIn('checkIn = { signed, done -> keySigned(SIGN_CHECK_IN, null, AppKey.Purpose.CHECK_IN, signed, plainIfNoKey = false)', main)
        self.assertIn('else keySigned(SIGN_WALK, null, AppKey.Purpose.BOUNDARY, signed, plainIfNoKey = false)', main)
        self.assertIn('keySigned(PhoneLock.CONFIRM, what, AppKey.Purpose.of(late), document, plainIfNoKey = true)', main)
        # #225: a new zone approved with the same fingerprint: always asked with the words of what is approved.
        self.assertIn('else keySigned(SIGN_APPROVE, what, if (drawn) AppKey.Purpose.DRAWN_ZONE_APPROVE else AppKey.Purpose.BOUNDARY_APPROVE, signed, plainIfNoKey = false)', main)
        # Both pages, the walk's and the drawing's, are told what the server's `zones` said.
        self.assertEqual((KOTLIN / 'ZonesScreen.kt').read_text(encoding='utf-8').count('mayDecide = zones.mayDecide, approveSigned = zones.approveSigned'), 2)
        self.assertIn('keys = keyQuestions,', main)
        self.assertEqual(main.count('appKey.sign('), 1)  # only inside keySigned
        self.assertNotIn('appKey.sign(activity, AppKey.Purpose.CHECK_IN', (KOTLIN / 'ServerAttendance.kt').read_text(encoding='utf-8'))
        self.assertIn('DECISIONS.disarm()', signing)
        # S10 (SD4): only a decision screen's question is the app key's (it arms one decision signature); the others the lock's.
        self.assertIn('private fun sign(what: String, done: (Boolean, String?) -> Unit) = ask(what, decision = false, done)', main)
        self.assertIn('private fun decide(what: String, done: (Boolean, String?) -> Unit) = ask(what, decision = true, done)', main)
        decisions = (KOTLIN / 'Decisions.kt').read_text(encoding='utf-8')
        question = decisions.split('internal fun askDecision(')[1].split('\n}\n')[0]
        self.assertIn('decisions.arm(outcome.value, what)', question)
        # b109: without an enrolled app key a decision stops at the phone; the lock's question is never opened.
        self.assertIn('outcome is KeyOutcome.Gone && !opened -> answer(LockResult.Trouble(noKey))', question)
        self.assertNotIn('lockQuestion', question)
        # b109: the start's clean-up keeps exactly the sign-up's keep list (the enrolled key and the key being made).
        main = (KOTLIN / 'MainActivity.kt').read_text(encoding='utf-8')
        on_create = main.split('override fun onCreate(')[1].split('setContent {')[0]
        self.assertIn('appKey.keepOnly(SignupStore.keysToKeep(this))', on_create)
        self.assertIn('notOpened = LockResult.Trouble(FINGERPRINT_NOT_OPENED), closed = LockResult.Cancelled, erasing = { lock.erasing }', signing)
        self.assertIn('if (asking) FingerprintQuestion.close = close', signing)
        self.assertIn('FingerprintQuestion.left(asking)', page)
        lock = (KOTLIN / 'PhoneLock.kt').read_text(encoding='utf-8')
        self.assertEqual(2, lock.count('erasing = true\n            erase(KeyLoss.NEW_FINGERPRINT)\n            erasing = false'))
        self.assertIn('val id = InboxIds.of(key)', approve)
        self.assertIn('if (got.said?.keepId != true || got.said.kept) InboxIds.forget(key)', page)
        self.assertNotRegex(page, r'Safe|SharedPreferences|File\(|rememberSaveable|OfflineReads|Outbox')
        rules = (NATIVE / 'core/src/main/kotlin/com/example/erp/core/SheetReview.kt').read_text(encoding='utf-8')
        self.assertIn('"decision" to v.server', rules)  # P315: a decision per entry, none at the top
        self.assertIn('fun mine(rows: List<Row>): List<Row> = rows.filter { it.page.canReview && it.revision != null }', rules)
        # One warning list for both pages (Approvals.cautions); a field `approvals` lacks: the warnings are not known.
        self.assertIn('Approvals.cautions(row.page, sites)', rules)
        self.assertIn('fields.all { it in row }', rules)
        self.assertIn('if (zones) WARNING_FIELDS else WARNING_FIELDS - "outside_zones"', rules)
        self.assertIn('results.isNotEmpty() && results.all { it.done }', rules)
        # P332: a warned entry is sent only as a rejection, never as an approval; the button waits for the end of the
        # list (P315, owner, 20 Dec 2026), with its reason in words.
        self.assertIn('if (rejected[row.name] == row.revision) Verdict.REJECT else Verdict.APPROVE.takeIf { g == Group.READY }', rules)
        self.assertIn('if (decided.isEmpty()) return', page)
        self.assertIn('enabled = waits == null,', page)
        self.assertNotIn('SheetReview.mine(', page)
        outbox = (NATIVE / 'core/src/main/kotlin/com/example/erp/core/Outbox.kt').read_text(encoding='utf-8')
        self.assertIn('Route("C15", SheetReview.METHOD, null, SendClass.NEVER, false,', outbox)

    def test_inbox_follows_every_change_while_the_app_is_open(self):
        """b9 and b11 (reviews of 460c9ba, d98318e, b87ff11): an arrival, a removal and a return to the app each read
        Inbox's number and, with Inbox on screen, its list; only while the app is open; a burst is one reading."""
        main = (KOTLIN / 'MainActivity.kt').read_text(encoding='utf-8')
        frame = (KOTLIN / 'AppFrame.kt').read_text(encoding='utf-8')
        inbox = (KOTLIN / 'ServerInbox.kt').read_text(encoding='utf-8')
        center = (KOTLIN / 'AlertCenter.kt').read_text(encoding='utf-8')
        # The four bumps, in MainActivity: an arrival, a removal (b11), a return with the app still open, and pages that
        # follow a changed access (P396).
        self.assertIn('private val inApp: (AlertAction.Show) -> Unit = { alert -> runOnUiThread { line = alert; inboxChanged++ } }', main)
        self.assertIn('private val inAppGone: () -> Unit = { runOnUiThread { inboxChanged++ } }', main)
        self.assertIn('AlertCenter.inApp = inApp\n', main)
        self.assertIn('AlertCenter.inAppGone = inAppGone\n', main)
        self.assertIn('if (Session.isOpen) inboxChanged++', main)
        self.assertEqual(main.count('inboxChanged++'), 4)
        # Both hooks go when the app leaves the front, and the counter reaches the frame.
        # Only its own: an older activity instance stopping late cannot clear a newer one's hooks.
        self.assertIn('if (AlertCenter.inApp === inApp) AlertCenter.inApp = null', main)
        self.assertIn('if (AlertCenter.inAppGone === inAppGone) AlertCenter.inAppGone = null', main)
        self.assertEqual(main.count('AlertCenter.inApp = null'), 1)
        self.assertEqual(main.count('AlertCenter.inAppGone = null'), 1)
        self.assertIn('inboxChanged = inboxChanged,', main)
        # AlertCenter tells the open app only while it is unlocked, and never for Inbox's own reconciling.
        self.assertIn('val inside = inApp?.takeIf { Session.isOpen }', center)
        self.assertIn('if (tell && data["kind"] == "remove" && slot?.lead == Lead.INBOX && Session.isOpen) inAppGone?.invoke()', center)
        self.assertIn('receive(context, listOfNotNull("kind" to "remove", "mark" to mark, known.seqs[mark]?.let { "seq" to it.toString() }).toMap(), tell = false)', center)
        # A mark whose alert arrived again after the reading began is skipped.
        self.assertIn('if ((changedAt[mark] ?: 0L) > known.generation) continue', center)
        # The frame reads the number on every change, after a short wait so a burst is one reading, in order ...
        self.assertIn('LaunchedEffect(state.inbox, inboxChanged, inboxShown, reload, inboxLeft) {', frame)
        self.assertIn('if (inboxChanged != 0) delay(INBOX_BURST_MS)', frame)
        self.assertIn('internal const val INBOX_BURST_MS = 500L', frame)
        self.assertLess(frame.index('if (inboxChanged != 0) delay(INBOX_BURST_MS)'), frame.index('val ticket = inboxOrder.start()'))
        # ... and Inbox's list is read again on the same changes, so the bar and the list agree.
        self.assertIn('count = inboxOrder, alertMarks = alertActions.waitingMarks, noLongerWaiting = alertActions.noLongerWaiting, refresh = inboxChanged,\n', frame)
        # After the same short wait (a burst is one reading), and not for a change from before Inbox was opened.
        self.assertIn('val initial = remember { refresh }', inbox)
        self.assertIn('if (refresh != initial) {\n            delay(INBOX_BURST_MS)\n            version++', inbox)
        # A failed re-read keeps the list on screen.
        self.assertIn('val kept = items == null && list != null', inbox)
        # The reconciling of alerts is on the whole `waiting` reading only, its marks asked before the reading.
        self.assertLess(inbox.index('val known = withContext(Dispatchers.IO) { alertMarks() }'), inbox.index('{ server.list() }'))
        # Never on a kept copy (b34): its alerts and the bar's number come from a reading now only.
        self.assertIn('if (items != null && copied == null) withContext(Dispatchers.IO) { noLongerWaiting(', inbox)
        self.assertIn('count.answer(ticket, items?.takeIf { !failed && copied == null }, noConnection = copied != null)', inbox)

    def test_the_other_approvals_decide_only_after_the_fingerprint_once_per_request(self):
        # P118: payments, purchases, leave, petty cash, store (core OtherApprovals, app ServerApprovals).
        screen = (KOTLIN / 'ServerApprovals.kt').read_text(encoding='utf-8')
        decide = screen.split('fun decide(decision: OtherDecision, again: Boolean) {')[1].split('\n    }\n')[0]
        ask = 'sign(OtherApprovals.question(action, doc))'
        # Nothing goes before the fingerprint matched, and only an action the server gave this person.
        self.assertLess(decide.index('OtherApprovals.blocked(doc) != null || (!again && decision.action !in doc.actions)'), decide.index(ask))
        self.assertLess(decide.index('if (!shown.get()) return@sign'), decide.index('if (!signed) {'))
        # P319: the one send is reached from the fingerprint's answer, or again under the same request ID (the header
        # made at the tap, never a new signature) for a `busy` decision the phone could not keep.
        self.assertLess(decide.index('if (!signed) {'), decide.index('send(decision, again)'))
        self.assertEqual(screen.count('server.decide('), 1)
        self.assertEqual(re.findall(r'\bsend\(decision, again(?: = false)?\)', screen), ['send(decision, again)', 'send(decision, again = false)'])
        self.assertIn('if (words.busy && !words.kept) {\n                AutoRecover(!sending) { send(decision, again = false) }', screen)
        self.assertEqual(screen.count('sign('), 1)
        # One request ID per decision, kept for Try again; a lost answer asks request_status first.
        sending = screen.split('fun send(decision: OtherDecision, again: Boolean) {')[1].split('\n    }\n')[0]
        self.assertIn('val id = InboxIds.of(key)', sending)
        self.assertIn('if (!answer.keepId) InboxIds.forget(key)', sending)
        self.assertIn('server.firstAnswer(id)', sending)
        self.assertIn('server.decide(id, decision)', sending)
        # b77: Back waits only while the decision is on its way, never for a fingerprint question that does not answer.
        self.assertIn('val back = { if (!sending) onBack() }', screen)
        # Nothing of it is written to the phone; money only through Money.
        self.assertNotRegex(screen, r'Safe|SharedPreferences|File\(|rememberSaveable|BigDecimal|toDouble')
        # No "Decide later" in the Inbox (MD, 28 Nov): Back goes back and sends nothing.
        self.assertNotIn('OutlineButton("Decide later"', screen)
        rules = (NATIVE / 'core/src/main/kotlin/com/example/erp/core/OtherApprovals.kt').read_text(encoding='utf-8')
        self.assertIn('map.text("amount")?.let(Money::parse)', rules)
        self.assertNotRegex(rules, r'toDouble|toFloat|runCatching|getOrDefault')
        # P173: the web decides nothing, so no sentence of a decision sends anyone there; R12: any other workflow
        # document is decided here, and only an unknown kind code is not (never a web pointer).
        self.assertIn('fun opensHere(item: WaitingItem): Boolean = (item.about in PHONE || generic(item)) && !Approvals.opensHere(item)', rules)
        self.assertIn('const val NOT_KNOWN = "This app does not know this kind of approval, so it cannot decide it. Update the app, or ask your admin."', rules)
        self.assertNotRegex(rules, r'(?i)decide (it |this )?on the web|on the web for now')

    def test_an_alert_shows_only_the_apps_own_words_and_decides_nothing(self):
        rules = (NATIVE / 'core/src/main/kotlin/com/example/erp/core/Alerts.kt').read_text(encoding='utf-8')
        # Every word comes from a fixed sentence in the rules; an unknown kind is dropped.
        self.assertIn('else -> return state to AlertAction.Ignore', rules)
        self.assertNotRegex(rules, r'data\["(title|body|message|text|site_label)"\]')
        center = (KOTLIN / 'AlertCenter.kt').read_text(encoding='utf-8')
        self.assertEqual(center.count('.setContentTitle(alert.words)'), 2)
        # No second line of text, no ready-made notification from the signal, nothing but the short fields.
        self.assertNotRegex(center, r'setContentText|setStyle|setSubText|message\.notification')
        # No choice on a ringing alert decides: each opens the app (and its lock) or only stops the ringing for now.
        # A test build's reminder waits minutes, and its button says so (walk F8): AlertCenter's own remindShort().
        remind = 'remindShort()'
        self.assertEqual(re.findall(r'\.addAction\(0, ("[\w ]+"|[\w.]+\([\w.]*\)), (\w+)\(', center),
                         [('"Stop"', 'tap'), ('"Open"', 'open'), ('"Approve"', 'open'), ('"Reject"', 'open'), ('"Open"', 'open'), (remind, 'tap'),
                          ('"Open"', 'open'), ('"Stop"', 'tap')])
        self.assertEqual(center.count('.addAction('), 9)
        # b132 (review of 628e1cdd): a thing whose two reminders rang gets "Stop" on every banner, and its "Remind" sets nothing.
        self.assertIn('val remind = remindOffered() && (if (alert.item == null) listMayRemind(context) else mayRemind(context, alert.item))', center)
        self.assertIn('.addAction(0, if (remind) remindShort() else "Stop", tap(if (remind) ACTION_REMIND else ACTION_STOP))', center)
        self.assertIn('if (!com.example.erp.core.Snoozes.mayRemind(snoozed(context)[item], now)) return false', center)
        self.assertIn('if (com.example.erp.core.Snoozes.spent(one, now)) return', center)
        # The list's reminder has the same cap of two for the same set of waiting things.
        self.assertIn('listTimes(context, waiting) >= com.example.erp.core.Snoozes.MAX_TIMES -> stopReminding(context, forget = false)', center)
        self.assertIn('if (listTimes(context, state(context)) >= com.example.erp.core.Snoozes.MAX_TIMES) return false', center)
        self.assertIn('if (!may || !AlertCenter.remindLater(this, slot, asked = true, item = item, about = about)) return stop()', (KOTLIN / 'RingActivity.kt').read_text(encoding='utf-8'))
        # A button's look never comes from its words: the server's `intents` or one outlined look for all.
        screen = (KOTLIN / 'ServerApprovals.kt').read_text(encoding='utf-8')
        self.assertNotIn('startsWith("Reject"', screen)
        self.assertIn('when (item.intents[action]) {', screen)
        # b132 (MD, 18 Dec 2026): reminders in real builds too, at most two per thing; a build without them says "Stop".
        self.assertIn('fun remindOffered(): Boolean = offerRemind', center)
        self.assertIn('internal var offerRemind = true', center)
        rules_snooze = (NATIVE / 'core/src/main/kotlin/com/example/erp/core/Alerts.kt').read_text(encoding='utf-8')
        self.assertIn('const val MAX_TIMES = 2', rules_snooze)
        self.assertIn('val again = com.example.erp.core.Snoozes.rang(one, com.example.erp.core.Snoozes.inDay(now + remindMs()))', center)
        self.assertIn('remind -> builder.addAction(0, "Open"', center)
        # The reminder's button is the rules' own sentence with the set hours: "Remind in 2 hours" by default.
        self.assertIn('fun remindShort(hours: Int = AppSettings.DEFAULTS.remindHours): String = "Remind in ${hours(hours)}"', rules)
        self.assertIn('private fun hours(n: Int) = if (n == 1) "1 hour" else "$n hours"', rules)
        # The reminder's hours are a setting (2 by default, never outside 1 to 24; minutes in test builds). It has no
        # chooser, and asks for nothing exact.
        self.assertIn('fun remindMs(hours: Int = SettingsInUse.now.remindHours): Long = if (BuildConfig.DEBUG) hours * 60_000L else hours * 60 * 60_000L', center)
        self.assertIn('fun remindShort(hours: Int = SettingsInUse.now.remindHours): String = if (BuildConfig.DEBUG) "Remind in ${minutes(hours)} (test)" else Alerts.remindShort(hours)', center)
        settings = (NATIVE / 'core/src/main/kotlin/com/example/erp/core/AppSettings.kt').read_text(encoding='utf-8')
        self.assertIn('Whole("remind_hours", "B47", "\\"Remind me later\\" for approvals", 2, 1, 24, "hours")', settings)
        self.assertIn('override fun read(raw: Any): Int? = whole(raw)?.takeIf { it in min..max }?.toInt()', settings)
        # Every wait uses the set hours: the list's reminder twice, and b129's reminder of one thing (set, then set again).
        self.assertEqual(re.findall(r'remindMs\(([^)]*)\)', center.split('fun remindMs(')[1]), ['', '', '', ''])
        self.assertNotRegex(center, r'setExact|setAlarmClock|SCHEDULE_EXACT_ALARM')
        self.assertIn('.setFullScreenIntent(page, true)', center)
        # "Over other apps" is used for one thing: opening the app's own full page for a ringing alert, where the
        # person allowed it and the phone is in use. No window is ever drawn over another app.
        self.assertIn('if (page && onTop(context) == true && inUse(context) && (alert.test || pageDue(context))) runCatching { context.startActivity(page(context, alert)) }', center)
        self.assertEqual(center.count('context.startActivity('), 1)
        for name, text in ((p.name, p.read_text(encoding='utf-8')) for p in KOTLIN.glob('*.kt')):
            self.assertNotRegex(text, r'TYPE_APPLICATION_OVERLAY|TYPE_SYSTEM_ALERT|WindowManager\)?\.addView|\.addView\(', name)
        # While the app is open and unlocked nothing is put over it, and the list entry makes no sound.
        self.assertIn('val inside = inApp?.takeIf { Session.isOpen }', center)
        self.assertIn('manager.notify(entryId(alert), entry(context, alert).setSilent(true).build())', center)
        # P382: the phone's own test has its own entries and stops only its own ring.
        self.assertIn('private fun entryId(alert: AlertAction.Show) = if (alert.test) TEST_ENTRY_ID else alert.slot.id', center)
        # Looking at a place removes that place's alert only; approvals go by a decision alone.
        frame_text = (KOTLIN / 'AppFrame.kt').read_text(encoding='utf-8')
        self.assertEqual(sorted(re.findall(r'alertActions\.seen\("(\w+)"\)', frame_text)), ['chat', 'mail', 'notice'])
        self.assertIn('.setTimeoutAfter(RING_MS)', center)
        # The ringing kind never asks to get past the phone's silent mode.
        self.assertNotRegex(center, r'setBypassDnd|IMPORTANCE_MAX|USAGE_ALARM')
        ring = (KOTLIN / 'RingActivity.kt').read_text(encoding='utf-8')
        # Nothing is done on the lock screen: the page knows no lock, no safe, no signing and no decision.
        self.assertNotRegex(ring, r'actions\.|Decision|PhoneLock|Safe|Session|\.confirm\(|sign\(')
        self.assertIn('startActivity(openIntent(start))', ring)
        self.assertIn('internal fun openIntent(start: InboxJump.Start): Intent = AlertCenter.openApp(this, slot, item, start, about)', ring)
        self.assertIn('AlertCenter.receive(this, message.data, once = true)', center)
        self.assertIn('PendingIntent.FLAG_IMMUTABLE', center)
        self.assertIn('Intent(context, MainActivity::class.java)', center)
        manifest = (APP / 'AndroidManifest.xml').read_text(encoding='utf-8')
        self.assertIn('<service android:name=".AlertService" android:exported="false">', manifest)
        self.assertIn('<receiver android:name=".AlertReceiver" android:exported="false">', manifest)
        page = manifest.split('android:name=".RingActivity"')[1].split('/>')[0]
        for needed in ('android:exported="false"', 'android:showWhenLocked="true"', 'android:excludeFromRecents="true"'):
            self.assertIn(needed, page)
        self.assertIn('<meta-data android:name="firebase_messaging_auto_init_enabled" android:value="false" />', manifest)
        # A lost key takes the alerts with it; a tapped alert only names a place and goes through the lock.
        lock = (KOTLIN / 'PhoneLock.kt').read_text(encoding='utf-8')
        self.assertIn('AlertCenter.clear(app)', lock.split('private fun erase(')[1].split('\n    }')[0])
        frame = (KOTLIN / 'AppFrame.kt').read_text(encoding='utf-8')
        self.assertIn('if (goTo in places && (goTool == null || goTool in tools)) {', frame)
        # Mail lives under More: a mail alert names More and its Mail screen, and only these fixed places are named.
        main = (KOTLIN / 'MainActivity.kt').read_text(encoding='utf-8')
        # b11: one map from an alert's lead to its place, in the frame; MainActivity only follows it.
        self.assertIn('Lead.MAIL -> Place.MORE to Tool.MAIL', frame)
        self.assertIn('val (place, tool) = alertPlace(lead)', main)
        # b102: an administrator's invitation link opens More → Test builds only (test builds; a real build never sets `offered`).
        self.assertEqual(sorted(set(re.findall(r'goTo = (Place\.\w+|null|place)', main))), ['Place.INBOX', 'Place.MORE', 'null', 'place'])
        self.assertIn('desk.offered != null && account.user != null -> {\n                        goTo = Place.MORE\n                        goTool = Tool.INVITE', main)
        self.assertEqual(sorted(set(re.findall(r'goTool = (Tool\.\w+|null|tool)', main))), ['Tool.INVITE', 'null', 'tool'])
        self.assertIn('tool == Tool.MAIL -> alertActions.seen("mail")', frame)
        # Google's messaging only: no analytics, no settings file, no build plug-in; its values are set privately.
        build = (NATIVE / 'app/build.gradle.kts').read_text(encoding='utf-8') + (NATIVE / 'build.gradle.kts').read_text(encoding='utf-8')
        self.assertIn('implementation("com.google.firebase:firebase-messaging:26.0.2")', build)
        self.assertNotRegex(build, r'google-services|firebase-analytics|firebase-crashlytics|firebase-bom')
        self.assertIn('"ALERTS_APP" to "erpAlertsApp"', build)
        self.assertNotIn('erpAlerts', (NATIVE / 'gradle.properties').read_text(encoding='utf-8'))
        self.assertFalse((NATIVE / 'app/google-services.json').exists() and 'google-services.json' not in (NATIVE / '.gitignore').read_text(encoding='utf-8'))

    def test_this_phone_is_registered_for_alerts_and_a_tap_is_never_lost(self):
        account = (KOTLIN / 'Account.kt').read_text(encoding='utf-8')
        center = (KOTLIN / 'AlertCenter.kt').read_text(encoding='utf-8')
        main = (KOTLIN / 'MainActivity.kt').read_text(encoding='utf-8')
        sign_in = (NATIVE / 'core/src/main/kotlin/com/example/erp/core/SignIn.kt').read_text(encoding='utf-8')
        self.assertIn('const val REGISTER_PHONE = "erpnext_drive_integrations.mobile_push.api.register_device"', sign_in)
        # Through the one calling layer, signed, with its own request ID; only for a signed-in person.
        tell = account.split('private fun tellAlerts() {')[1].split('\n    }\n')[0]
        # P157: its request ID as the argument and as the tracking number, the same value.
        self.assertIn('Saver(tracer, transport).save(request, "Alerts on this phone", SignIn.REGISTER_PHONE, mapOf("token" to address, "platform" to "android", "request_id" to request))', tell)
        self.assertIn('if (generation != mine || door !is Door.In || alertsTold == (mine to address)) return', tell)
        # One lock: the registration's check and send, and sign-out's removal, never overlap.
        self.assertLess(tell.index('synchronized(alerts) {'), tell.index('Saver(tracer, transport)'))
        # Sign-out wipes, then tells the server through `tellServer` (shared with S34's sign-out after too long unused).
        out = account.split('fun signOut(')[1].split('\n    }\n')[0] + account.split('private fun tellServer(')[1].split('\n    }\n')[0]
        self.assertIn('val tell = tellServer(last, alertAddress, registered)\n        // P323 (Opus review of 73c687413, 3): a wipe with a failed step is not called done. One step with the wipe: a rerun\n        // that finishes in between never has its sentence replaced by this one.\n        synchronized(this) { show(Door.Out(if (wipe()) SIGNED_OUT else SIGNOUT_UNFINISHED)) }\n        return tell', account.split('fun signOut(')[1].split('\n    }\n')[0])
        self.assertLess(out.index('synchronized(alerts) {'), out.index('SignIn.FORGET_PHONE'))
        # SF1 (second review of b5014ac8): with its request ID, and with a live token: renewed once first and on a 401.
        self.assertIn('val args = mapOf("token" to address, "request_id" to request)', out)
        self.assertIn('http.callAs(p.access, SignIn.FORGET_PHONE, args, request)', out)
        self.assertIn('pair?.let { p -> if (SignIn.renewDue(p, wall()) || p.expiresAt in 1..wall()) pair = renewed(p) ?: p }', out)
        # Sign-out (MD, 1 Dec): asked once in a dialog; the person reads only that it worked, nothing about the
        # server. The order: wipe, then the alert address removed (best effort), then the token revoked. Google's
        # address is not dropped (second review, 1 Dec: a quick new sign-in would register a dead address).
        self.assertIn('const val SIGNED_OUT = "Your sign-out is successful. Your private key and data are erased."', account)
        self.assertNotIn('NOT_TOLD', account)
        self.assertEqual(out.count('show('), 1)
        self.assertLess(out.index('wipe()'), out.index('SignIn.FORGET_PHONE'))
        self.assertLess(out.index('SignIn.FORGET_PHONE'), out.index('SignIn.REVOKE'))
        for name, text in ((p.name, p.read_text(encoding='utf-8')) for p in KOTLIN.glob('*.kt')):
            self.assertNotIn('deleteToken', text, name)
        parts = (KOTLIN / 'Parts.kt').read_text(encoding='utf-8')
        self.assertIn('const val SIGN_OUT_QUESTION = "Sign out? Your private key and your data on this phone will be erased."', parts)
        self.assertIn('confirmButton = { SmallAction("Sign out", onSignOut, enabled = unsent != null, danger = true) }', parts)
        self.assertIn('dismissButton = { SmallAction("Cancel", onCancel) }', parts)
        for name in ('PhoneScreen.kt', 'WelcomeScreen.kt'):  # every place that offers sign-out asks through the one dialog
            text = (KOTLIN / name).read_text(encoding='utf-8')
            self.assertIn('if (confirm) SignOutDialog(', text, name)
            self.assertNotIn('Yes, sign out', text, name)
        # A real build's banner offers only "Open", which leads to the item's detail; the shortcuts are the stand-in's.
        self.assertIn('alert.item != null && standInShortcuts() -> builder.addAction(0, "Approve"', center)
        self.assertIn('BuildConfig.DEBUG && !com.example.erp.core.SignInConfig(', center)
        self.assertIn('if (!Account.wipeDue(this)) Account.of(this).alertsAt(token)', center)
        self.assertIn('work { account.alertsAt(address) }', main)
        self.assertIn('val tellServer = try {\n                account.signOut()\n', main)
        self.assertIn('            tellServer()\n            tellMail()\n', main)
        # The address is never written down or logged.
        for name, text in ((p.name, p.read_text(encoding='utf-8')) for p in KOTLIN.glob('*.kt')):
            self.assertNotRegex(text, r'Log\.[dewiv]\(|println\(|printStackTrace', name)
        self.assertNotRegex(account, r'put\w*\([^)]*alertAddress')
        # A tap for a place the build does not have says so in one line, never pointing to the web (MD, 13 Dec 2026).
        frame = (KOTLIN / 'AppFrame.kt').read_text(encoding='utf-8')
        self.assertIn('const val NOT_IN_THIS_VERSION = "This is not in this version of the app yet. It comes with an app update."', frame)
        self.assertIn('val notBuilt = !goTo.shownIn(state) || serverOnly(goTo) || goTool?.shownIn(state) == false', frame)
        self.assertIn('missing = if (notBuilt) NOT_IN_THIS_VERSION else NOT_FOR_YOU', frame)
        self.assertNotIn('onOpenWeb', frame)
        self.assertIn('oneThing = item != null && AlertCenter.standInShortcuts()', (KOTLIN / 'RingActivity.kt').read_text(encoding='utf-8'))
        # The reminder sentence follows the setting; no fixed time of day.
        self.assertNotIn('07:00', (KOTLIN / 'AlertsScreen.kt').read_text(encoding='utf-8'))

    def test_a_refusal_buzzes_through_one_helper(self):
        parts = (KOTLIN / 'Parts.kt').read_text(encoding='utf-8')
        self.assertIn('if (view.context.getSystemService(AudioManager::class.java)?.ringerMode == AudioManager.RINGER_MODE_SILENT) return false', parts)
        self.assertIn('view.performHapticFeedback(if (Build.VERSION.SDK_INT >= 30) HapticFeedbackConstants.REJECT else HapticFeedbackConstants.LONG_PRESS)', parts)
        # Once per refusal, also across a turn of the phone; only a number of the words is kept.
        self.assertIn('var buzzed by rememberSaveable { mutableStateOf<Int?>(null) }', parts)
        # The attendance screens show no bad notice for a refusal or an unsigned step without the buzz.
        for name in ('AttendanceScreen.kt', 'TeamScreen.kt'):
            text = (KOTLIN / name).read_text(encoding='utf-8')
            self.assertNotRegex(text, r'Notice\(StatusKind\.BAD, (trouble|refusal\.sentence)\)', name)
            self.assertIn('RefusalNotice(', text, name)
        face = (APP / 'kotlin/com/example/erp/face/FaceScreens.kt').read_text(encoding='utf-8')
        self.assertIn('if (ok == false) buzzNo(view)', face)
        # No vibration permission: the buzz is the screen's own touch feedback.
        self.assertNotIn('android.permission.VIBRATE', (APP / 'AndroidManifest.xml').read_text(encoding='utf-8'))

    def test_the_look_follows_the_phone_and_never_the_wallpaper(self):
        kotlin = ''.join(p.read_text(encoding='utf-8') for p in KOTLIN.glob('*.kt'))
        self.assertIn('isSystemInDarkTheme()', kotlin, 'day and night follow the phone')
        self.assertIn('Sensor.TYPE_LIGHT', kotlin, 'Outdoor mode follows bright light')
        self.assertIn('"outdoor-automatic", true', kotlin, 'automatic by default; the person can switch it off')
        self.assertNotRegex(kotlin, r'dynamic(Light|Dark)ColorScheme', 'status colours must not change with the wallpaper')
        # Screens name colours by their job only; raw colour numbers live in the tested palette.
        for path in KOTLIN.glob('*.kt'):
            if path.name != 'Theme.kt':
                self.assertNotRegex(path.read_text(encoding='utf-8'), r'Color\(0x|Color\.(White|Black|Red|Green|Gray)', path.name)
        night = (APP / 'res/values-night/themes.xml').read_text(encoding='utf-8')
        self.assertIn('#0E1117', night, 'no white flash at start in night mode')
        palette = (NATIVE / 'core/src/main/kotlin/com/example/erp/core/Palette.kt').read_text(encoding='utf-8')
        self.assertIn('0x0E1117', palette, 'the start colour is the page colour of the dark look')

    def test_text_sizes_scale_with_the_phone(self):
        theme = (KOTLIN / 'Theme.kt').read_text(encoding='utf-8')
        self.assertNotRegex(theme, r'fontSize = [^,]*\.dp', 'text sizes are in sp so they follow the font size set on the phone')
        sizes = [int(n) for n in re.findall(r'fontSize = \((\d+) \+ more\)\.sp', theme)]
        self.assertTrue(sizes and min(sizes) >= 15, 'no text smaller than 15')
        # All 15 of Material's styles are set, so none of its own defaults (some 11 to 14) can appear (ScreensTest
        # `everyTypeStyleIsAtLeast15InEveryLook` reads them in every look).
        for style in ('display', 'headline', 'title', 'body', 'label'):
            for size in ('Large', 'Medium', 'Small'):
                self.assertIn(f'{style}{size} = base.copy(', theme, f'{style}{size} is set in the theme')

    def test_no_text_size_below_15_is_written_in_the_code(self):
        # A size written by hand (`14.sp`) below 15, anywhere in the app or the rules; letter spacing and the step of
        # an auto-size are not text sizes.
        small = re.compile(r'(?<![\w.])(1[0-4]|[0-9])(\.\d+)?f?\.sp\b')
        # The same sizes written another way: `TextUnit(14f, ...)` or `14.dp.toSp()`.
        other = re.compile(r'TextUnit\(\s*(1[0-4]|[0-9])(\.\d+)?f?\s*,|(?<![\w.])(1[0-4]|[0-9])(\.\d+)?f?\.dp\.toSp\(\)')
        for root in (APP, NATIVE / 'core/src/main'):
            for path in root.rglob('*.kt'):
                for number, line in enumerate(path.read_text(encoding='utf-8').splitlines(), 1):
                    for found in small.finditer(line):
                        before = line[:found.start()].rstrip()
                        if before.endswith(('letterSpacing =', 'stepSize =')):
                            continue
                        self.fail(f'{path.name}:{number}: {found.group(0)} is below 15 sp')
                    for found in other.finditer(line):
                        self.fail(f'{path.name}:{number}: {found.group(0)} is below 15 sp')

    def test_the_robot_walks_every_link_in_every_look_and_size(self):
        robot = (NATIVE / 'app/src/test/kotlin/com/example/erp/app/ScreensTest.kt').read_text(encoding='utf-8')
        self.assertIn('for (place in Place.entries)', robot, 'every place, also ones added later')
        for look in ('LIGHT', 'DARK', 'OUTDOOR'):
            self.assertIn(f'walk(Palettes.{look}', robot)
        self.assertIn('fontScale = 2.0f', robot, 'double font size')
        self.assertIn('w1100dp', robot, 'tablet width')
        self.assertIn('48.dp', robot, 'tap targets are measured')
        self.assertIn('runs off the side', robot, 'text overflow is measured')
        build = (NATIVE / 'build.gradle.kts').read_text(encoding='utf-8')
        self.assertIn('":app:testDebugUnitTest"', build, 'the check command runs the robot')

    def test_sign_in_is_in_the_browser_and_what_it_gives_lives_in_the_safe(self):
        kotlin = {p.name: p.read_text(encoding='utf-8') for p in KOTLIN.glob('*.kt')}
        main, account = kotlin['MainActivity.kt'], kotlin['Account.kt']
        rules = (NATIVE / 'core/src/main/kotlin/com/example/erp/core/SignIn.kt').read_text(encoding='utf-8')
        # The phone's own browser, never a page inside the app.
        self.assertIn('startActivity(Intent(Intent.ACTION_VIEW, address.toUri()).addCategory(Intent.CATEGORY_BROWSABLE))', main)
        self.assertNotRegex(''.join(kotlin.values()), r'WebView|loadUrl|addJavascriptInterface')
        # The return: one https App Link, verified by the phone, set privately; no private scheme.
        manifest = (APP / 'AndroidManifest.xml').read_text(encoding='utf-8')
        link = manifest.split('<intent-filter android:autoVerify="true">')[1].split('</intent-filter>')[0]
        # Two verified App Links: the sign-in's return and the sign-up's invitation (P82, L9); chat's and mail's returns
        # never leave the app (P392).
        self.assertEqual(manifest.count('android:autoVerify='), 2)
        self.assertIn('MailLink.wipe(context)', (KOTLIN / 'Safe.kt').read_text(encoding='utf-8'))
        self.assertEqual(re.findall(r'<data android:(\w+)="([^"]+)"', link), [('scheme', 'https'), ('host', '${appLinkHost}'), ('path', '${appLinkPath}')])
        self.assertEqual(re.findall(r'android:scheme="(\w+)"', manifest), ['https', 'https'])
        self.assertIn('android:launchMode="singleTask"', manifest)
        build = (NATIVE / 'app/build.gradle.kts').read_text(encoding='utf-8')
        for name in ('erpClientId', 'erpAppLinkHost', 'erpAppLinkPath'):
            self.assertIn(f'providers.gradleProperty("{name}")', build)
            self.assertNotIn(name, (NATIVE / 'gradle.properties').read_text(encoding='utf-8'))
        # The link is believed only as the answer to the attempt this phone started: taken out once, and only when it is
        # the attempt's own; a wrong link leaves the attempt in progress (owner's review, 30 Nov).
        self.assertIn('val made = synchronized(this) { if (attempt === pending) attempt.also { attempt = null } else null }', account)
        self.assertIn('if (pending != null && checked is Returned.Refused && checked.why == SignInFailure.WRONG_LINK) return', account)
        check = rules.split('fun checkReturn(')[1].split('\n    }\n')[0]
        self.assertIn('if (expectedState == null) return Returned.Refused(SignInFailure.NOT_EXPECTED)', check)
        self.assertIn('MessageDigest.isEqual(', rules)
        self.assertLess(check.index('if (!same(values["state"].orEmpty(), expectedState)) return wrong'), check.index('values["error"]'))
        self.assertLess(check.index('values["error"]'), check.index('Returned.Code(code)'))
        self.assertIn('"code_challenge" to challenge(verifier), "code_challenge_method" to "S256"', rules)
        # In the address the verifier appears only as its challenge (the parameter list aside).
        authorise_body = rules.split('fun authorise(')[1].split('\n    }\n')[0].split('{', 1)[1]
        self.assertEqual(re.findall(r'\S*\bverifier\b\S*', authorise_body), ['challenge(verifier),'])
        self.assertIn('SecureRandom().nextBytes(it)', account)
        # The attempt and a sign-in before the key exists are in memory only; nothing is written before the
        # server said who it is, and a different person's data is wiped first.
        self.assertNotRegex(account, r'(prefs|safe)\.[^\n]*(verifier|state\b)')
        settle = account.split('private fun settle()')[1].split('\n    }\n')[0]
        self.assertIn('val recorded = user ?: return', settle)
        # A waiting pair goes in only beside its own person's data (owner's review, 30 Nov).
        self.assertIn('freshOwner == recorded && safe.put(TOKENS', settle)
        use = account.split('private fun use(')[1].split('\n    }\n')[0]
        self.assertLess(use.index('Earlier.DIFFERENT_PERSON'), use.index('if (!wipe()) {'))
        self.assertLess(use.index('if (!wipe()) {'), use.index('putString(USER, who)'))
        # P331 beside P323: one question asks both marks; a sign-out the app was closed in is wiped when the account is made,
        # and not called done when that wipe failed; the account's file, which holds the mark, is cleared last.
        self.assertIn('internal fun signOutDue(context: Context) = signOutMarked(context) || wipeDue(context)', account)
        self.assertIn('if (signOutMarked(app)) show(Door.Out(if (wipe()) SIGNED_OUT else SIGNOUT_UNFINISHED)) else wipeCleared()', account)
        self.assertIn('putBoolean(SIGN_OUT_DUE, true) }.commit())\n                if (failed && marked && since > 0) file.setLastModified(since)\n            },\n        ).forEachIndexed', account)
        self.assertEqual(account.count('var noteWritten'), 1)
        self.assertIn('|| Account.signOutDue(context)) return false', (KOTLIN / 'WaitCheck.kt').read_text(encoding='utf-8'))
        # P331: the waiting check-in (who, where, when) leaves in no header once a sign-out is asked for.
        self.assertIn('http?.pendingCheckIn = { if (signOutDue) null else store.pendingCheckIn() }', account)
        # Every call carries the token; a refusal is one renewal away from signed out, and never a loop.
        # The activity makes no connection of its own (b71 removed the test builds' untokened one): its calls use account.transport.
        self.assertNotIn('HttpTransport(', main)
        self.assertIn('ServerInbox(keptReader, account.transport, ', main)
        # S10: signedCall sends once (signedOnce) and then settles a signed decision (decided).
        # SD22: anything that is no read goes through `noted`, which sends once too.
        self.assertIn('val reply = if (read) signedOnce(method, args, trackingId, read = true, expect = expect) else noted(method, args, trackingId, expect)', account)
        # P319 (Opus B1): a decision's later tries are bound to the sign-in it began under, and it is kept only for the person
        # it began under: asked and written in one step under the wipe's lock, and nowhere else in this class.
        self.assertIn('return decided(method, args, trackingId, reply, begun)', account.split('private fun signedCall(')[1].split('\n    }\n')[0])
        self.assertIn('        val expect = begun.signIn\n', account.split('private fun decided(')[1])
        self.assertIn('        stillTheirs(begun) && synchronized(this) { stillTheirs(begun) && outbox.keepDecision(method, args, requestId, header) }\n', account)
        self.assertEqual(account.count('outbox.keepDecision('), 1)
        self.assertIn('!signOutDue && PhoneLock.keyId(app) == begun.keyId && outbox.erasures == begun.erasures && !eraseDue\n', account)
        transport = account.split('private fun signedOnce(')[1].split('\n    }\n')[0]
        self.assertEqual(transport.count('http.callAs('), 2)
        self.assertEqual(transport.count('renew(first, mine)'), 1)
        # A call is never sent again once another sign-in began (owner's review, 30 Nov).
        self.assertLess(transport.index('if (heldBack(held) || generation != mine) return reply'), transport.rindex('http.callAs('))
        self.assertIn('if (again is Reply.Answer && again.status == 401) refusalCode(http, second, again.fields["code"], read).let { if (it == ACCOUNT_DISABLED) disabled(mine) else endedBy(mine, it) }', transport)
        # b93 (MD, 11 Dec 2026): the server's ending codes take the downloaded faces too; a bare 401 keeps them.
        self.assertIn('private fun endedBy(of: Int, code: String?) = ended(of, SignIn.endedBy(code), faces = code in SignIn.ENDING_CODES)', account)
        self.assertIn('ended(mine, answer.why, faces = true)', account)
        self.assertIn('synchronized(renewing)', account)
        # S2 / DA-2: the server's `X-Unformat-Code` is read only on a 401, and the body's code wins.
        http = (KOTLIN / 'HttpTransport.kt').read_text(encoding='utf-8')
        self.assertEqual(http.count('headerCode(ownCode(connection.getHeaderField(UNFORMAT_CODE), connection.getHeaderField(ERROR_CODE))'), 2)
        self.assertIn('val header = if (status == 401 && wrapped) headerCode(ownCode(connection.getHeaderField(UNFORMAT_CODE)', http)
        self.assertIn('?: (if (status == 401) headerCode(ownCode(connection.getHeaderField(UNFORMAT_CODE)', http)
        self.assertIn('got.fields["code"] == null) got.copy(', http)
        # Sign-out wipes before the server is asked, and the wipe is the whole list.
        # Sign-out wipes, then tells the server through `tellServer` (shared with S34's sign-out after too long unused).
        out = account.split('fun signOut(')[1].split('\n    }\n')[0] + account.split('private fun tellServer(')[1].split('\n    }\n')[0]
        self.assertIn('val tell = tellServer(last, alertAddress, registered)\n        // P323 (Opus review of 73c687413, 3): a wipe with a failed step is not called done. One step with the wipe: a rerun\n        // that finishes in between never has its sentence replaced by this one.\n        synchronized(this) { show(Door.Out(if (wipe()) SIGNED_OUT else SIGNOUT_UNFINISHED)) }\n        return tell', account.split('fun signOut(')[1].split('\n    }\n')[0])
        self.assertLess(out.index('wipe()'), out.index('http.'))
        wipe = account.split('private fun wipe(): Boolean {')[1].split('\n    }\n')[0]
        for gone in ('attempt = null', 'fresh = null', 'freshStart = null', 'check(lock.forget())', 'check(prefs.edit().clear().apply { if (failed && marked) putBoolean(SIGN_OUT_DUE, true) }.commit())',
                     'tracer.clear()', 'TestParts.forgetDrafts()', 'SettingsInUse.now = AppSettings.parse(base).settings'):
            self.assertIn(gone, wipe)
        forget = kotlin['PhoneLock.kt'].split('fun forget(): Boolean {')[1].split('\n    }\n')[0]
        for gone in ('val key = part { ChipKey.gone(ALIAS) }', 'val signInKey = part { AppKey.forget(app) }', 'val receiverKey = part { ReceiverChip.forget(app) }',
                     'return key && safe && send && reports && signInKey && receiverKey && lock && alerts', 'Safe.wipe(app)', 'Session.lock()', 'prefs.edit().clear().commit()', 'AlertCenter.clear(app)'):
            self.assertIn(gone, forget)
        # The lock numbers only ever get stricter, and the door has them before the fingerprint.
        self.assertIn('LockNumbers(minOf(awayMinutes, other.awayMinutes), minOf(misses, other.misses), minOf(offlineHours, other.offlineHours))', rules)
        self.assertIn('val lock = LockNumbers.of(parsed.settings).stricter(kept)', rules)
        self.assertIn('SettingsInUse.start(account.doorSettings())', main)

    def test_every_save_goes_through_the_one_calling_layer(self):
        saver = (NATIVE / 'core/src/main/kotlin/com/example/erp/core/Saver.kt').read_text(encoding='utf-8')
        for point in ('Point.SCREEN', 'Point.NETWORK', 'Point.GATEWAY', 'Point.SERVER', 'Point.READ_BACK'):
            self.assertIn(point, saver)
        # A raw server error text is never the sentence a person reads.
        self.assertIn('return done(started, Outcome.SERVER_FAILED, NO_ANSWER)', saver)
        # "Nothing was sent" only when nothing left the phone (review, 1 Dec).
        self.assertIn('if (reply.sent) NO_ANSWER else "No connection. Nothing was sent.', saver)
        self.assertIn('connection.setFixedLengthStreamingMode(bytes.size)', (KOTLIN / 'HttpTransport.kt').read_text(encoding='utf-8'))

    def test_every_call_has_a_total_time_limit_and_no_renewal_holds_the_others(self):
        # b59: a total limit per call (core CallLimits), name lookup and body write included; past it, "no answer".
        limits = (NATIVE / 'core/src/main/kotlin/com/example/erp/core/CallLimits.kt').read_text(encoding='utf-8')
        self.assertIn('const val READ_MS = 20_000L', limits)
        self.assertIn('const val SAVE_MS = 60_000L', limits)
        self.assertIn('method == FacePhone.DOWNLOAD -> null', limits)
        net = (KOTLIN / 'HttpTransport.kt').read_text(encoding='utf-8')
        # P333: the limit counts from the call's turn; the wait for the turn has its own allowance.
        self.assertIn('if (left > 0) task.get(left, TimeUnit.MILLISECONDS)', net)
        self.assertIn('started.await(queueMs(ms), TimeUnit.MILLISECONDS)', net)
        self.assertIn('ENDS.execute { connection.disconnect() }', net)
        # A call that gave up waiting for its turn never runs later: exactly one of the two compare-and-sets wins.
        self.assertIn('if (!turn.compareAndSet(WAITING, RUNNING)) throw IOException(PAST_LIMIT)', net)
        self.assertIn('turn.compareAndSet(WAITING, GAVE_UP)', net)
        # P333 review: at most 6 calls at once, 4 ordinary and 2 kept for decisions and sign-in steps (never behind files).
        # The app runs on these two pools; only a test passes its own.
        self.assertIn('private val calls: ExecutorService = CALLS,', net)
        self.assertIn('private val first: ExecutorService = FIRST,', net)
        self.assertIn('val CALLS = Executors.newFixedThreadPool(4)', net)
        self.assertIn('val urgent = start || !wrapped || SignedDecision.signs(method)', net)
        # The start call is in that lane for exactly two callers (a refused write's code, the sign-in's last step): the
        # screens' own reads of the same call stay ordinary, so a decision never waits behind them.
        account = (KOTLIN / 'Account.kt').read_text(encoding='utf-8')
        self.assertIn('val probe = http.callAs(with.access, SignIn.BOOTSTRAP, emptyMap(), id(), read = true, start = true)', account)
        self.assertIn('RefusalCodes(Transport { method, args, trackingId -> signedOnce(method, args, trackingId, read = true, start = true) })', account)
        self.assertEqual(sum(f.read_text(encoding='utf-8').count('start = true)') for f in KOTLIN.rglob('*.kt')), 2)
        self.assertIn('(if (urgent) first else calls).execute(task)', net)
        self.assertEqual(net.count(', urgent = true) { gate ->'), 2)  # hop and the mail sign-in's form
        self.assertIn('val FIRST = Executors.newFixedThreadPool(2)', net)
        self.assertIn('Reply.NoConnection(PAST_LIMIT, took(), sent = began)', net)
        # Nothing more of a call leaves the phone once its limit passed: the body only after the gate.
        self.assertEqual(net.count('connection.connect()\n                gate.pass(body = true)\n                connection.outputStream.use'), 3)
        # b61: mail and the mail sign-in's forms have the same total limit and gate (L5, L4/L1).
        self.assertIn('method == MAIL -> MAIL_MS', limits)
        self.assertIn('bounded(limit(CallLimits.MAIL, false), connection, { MailReply.Late })', net)
        self.assertIn('connection.connect()\n            gate.pass(body = true)\n            connection.outputStream.use', net)
        self.assertNotIn('WATCH', net)
        # The renewal's network call holds no lock; a waiting call waits for it only its own time.
        account = (KOTLIN / 'Account.kt').read_text(encoding='utf-8')
        self.assertNotIn('Tokens? = synchronized(renewing) {', account)
        self.assertIn('other.done.await(renewWaitMs, java.util.concurrent.TimeUnit.MILLISECONDS)', account)

    def test_the_app_reaches_one_server_encrypted_and_follows_no_redirect(self):
        net = (KOTLIN / 'HttpTransport.kt').read_text(encoding='utf-8')
        self.assertIn('connection.instanceFollowRedirects = false', net)
        self.assertIn('uri.scheme == "https" || (uri.scheme == "http" && uri.host == LOOPBACK)', net)
        self.assertIn('const val LOOPBACK = "127.0.0.1"', net)
        self.assertIn('connection.setRequestProperty("X-Request-ID", trackingId)', net)
        self.assertIn('"Authorization", "Bearer $it"', net)
        # The network is opened in this one file only, and the phone itself refuses unencrypted traffic too.
        kotlin = {p.name: p.read_text(encoding='utf-8') for p in KOTLIN.glob('*.kt')}
        opens = sorted(name for name, text in kotlin.items() if re.search(r'openConnection|HttpURLConnection|java\.net\.Socket|OkHttp', text))
        self.assertEqual(opens, ['HttpTransport.kt'])
        # The one other connection is Google's messaging library's own, used in one file only.
        self.assertEqual(sorted(name for name, text in kotlin.items() if 'com.google.firebase' in text), ['AlertCenter.kt'])
        manifest = (APP / 'AndroidManifest.xml').read_text(encoding='utf-8')
        self.assertIn('android:usesCleartextTraffic="false"', manifest)
        self.assertIn('android:windowSoftInputMode="adjustResize"', manifest)
        # The one network setting: no debug overrides, encrypted only (MD, 30 Nov 2026); its trust anchors are the four
        # ISRG roots (owner, CH3-ERP; test_the_apps_own_connections_trust_only_the_four_roots).
        security = (APP / 'res/xml/network_security.xml').read_text(encoding='utf-8')
        self.assertNotIn('debug-overrides', security)
        self.assertNotIn('cleartextTrafficPermitted="true"', security)
        # The server's address is set privately, never here.
        build = (NATIVE / 'app/build.gradle.kts').read_text(encoding='utf-8')
        self.assertIn('providers.gradleProperty("erpServer").getOrElse("")', build)
        self.assertNotIn('erpServer', (NATIVE / 'gradle.properties').read_text(encoding='utf-8'))

    def test_reports_leave_values_out_by_default(self):
        trace = (NATIVE / 'core/src/main/kotlin/com/example/erp/core/Trace.kt').read_text(encoding='utf-8')
        self.assertIn('fun report(withValues: Boolean = false)', trace)
        self.assertIn('if (withValues && mark.detail != null)', trace)

    def test_the_face_registration_passes_the_servers_own_validators(self):
        """The `face_enrol` arguments the app builds (FaceRegistrationTest's ENROL-FIXTURE, which the Kotlin test
        proves the app sends) pass the server's own rules: the consent and the live step through `face.py`, at least
        `minimum_angles` photos, and five points per photo inside 0 to 20,000 (`face_offline.phone_points`)."""
        import json
        import sys
        import types
        fixture = (NATIVE / 'core/src/test/kotlin/com/example/erp/core/FaceRegistrationTest.kt').read_text(encoding='utf-8')
        block = fixture.split('// ENROL-FIXTURE-BEGIN')[1].split('// ENROL-FIXTURE-END')[0]
        values = dict(re.findall(r'private val (\w+) = """(.*?)"""', block))
        frappe = sys.modules.setdefault('frappe', types.ModuleType('frappe'))
        if not hasattr(frappe, 'conf'):
            frappe.conf = {}
        from erpnext_drive_integrations.custom_hr import face
        self.assertEqual(face.validate_consent(json.loads(values['consent'])), {'agreement_version': 'v2', 'language': 'English'})
        self.assertEqual(face.validate_live_step(values['liveStep']), (('blink', 'turn_left'), True))
        photos, points = json.loads(values['photos']), json.loads(values['points'])
        self.assertGreaterEqual(len(photos), face.DEFAULTS['minimum_angles'])
        self.assertLessEqual(len(photos), face.MAXIMUM_ANGLES)
        self.assertEqual(len(points), len(photos))
        for each in points:
            self.assertEqual(len(each), 5)
            self.assertTrue(all(len(p) == 2 and 0 <= float(v) <= 20000 for p in each for v in p))

    def test_versions_and_checksums_are_pinned(self):
        text = (NATIVE / 'build.gradle.kts').read_text(encoding='utf-8') + (NATIVE / 'app/build.gradle.kts').read_text(encoding='utf-8')
        for line in re.findall(r'(?:implementation|testImplementation)\("([^"]+)"\)', text):
            if line.startswith('androidx.compose.') and ':compose-bom:' not in line:
                continue  # versions come from the pinned Compose list
            self.assertRegex(line, r':\d+(\.\d+)+(-android)?$', f'{line} has no exact version')
        self.assertNotRegex(text, r'[:"]\+"|latest\.release|-SNAPSHOT')
        metadata = (NATIVE / 'gradle/verification-metadata.xml').read_text(encoding='utf-8')
        self.assertIn('<verify-metadata>true</verify-metadata>', metadata)
        self.assertGreater(metadata.count('<sha256 '), 300)

    def test_source_names_no_host(self):
        for path in list(NATIVE.rglob('*.kt')) + list(NATIVE.rglob('*.kts')):
            if 'build' in path.parts:
                continue
            for host in re.findall(r'https?://([A-Za-z0-9.-]+)', path.read_text(encoding='utf-8')):
                self.fail(f'{path.relative_to(ROOT)} names {host}')


    def test_the_apps_own_sign_in_key_stays_in_the_chip(self):
        # P82: the app's own sign-in key is made in the chip with the lock's rules, carries the server's challenge in
        # its attestation, is signed only after a strong fingerprint, and goes with every wipe.
        key = (KOTLIN / 'AppKey.kt').read_text(encoding='utf-8')
        lock = (KOTLIN / 'PhoneLock.kt').read_text(encoding='utf-8')
        for needed in ('KeyGenParameterSpec.Builder(alias, KeyProperties.PURPOSE_SIGN)', 'ECGenParameterSpec("secp256r1")',
                       '.setDigests(KeyProperties.DIGEST_SHA256)', '.setAttestationChallenge(challenge)',
                       'ChipKey.everyUseStrongFingerprint(spec, strongBox)', 'ChipKey.preferStrongBox(hasStrongBox)',
                       '!ChipKey.asAsked(info)', 'PhoneLock(app).sign(activity, title, signature, done, onMatch, what)'):
            self.assertIn(needed, key)
        self.assertEqual(lock.count('ChipKey.everyUseStrongFingerprint(spec, strongBox)'), 1)
        self.assertIn('ask(activity, title, BiometricPrompt.CryptoObject(signature), countMisses = true, done = done, what = what)', lock)
        self.assertEqual(lock.count('AppKey.forget(app)'), 2)
        # The owner's AAGUID is written once, in KeyScope; the relying party is a private setting; the key is never exported.
        core = (NATIVE / 'core/src/main/kotlin/com/example/erp/core/WebAuthn.kt').read_text(encoding='utf-8')
        self.assertIn('const val AAGUID = "3afe8bda-553a-4a9d-bf07-f7a98be90bd6"', core)
        sources = ''.join(p.read_text(encoding='utf-8') for p in NATIVE.rglob('src/main/**/*.kt'))
        # The own QR route's two standard numbers are not AAGUIDs: Bluetooth's FIDO service and RFC 6455's WebSocket GUID.
        standard = {'0000fff9-0000-1000-8000-00805f9b34fb', '258EAFA5-E914-47DA-95CA-C5AB0DC85B11'}
        self.assertEqual(len([u for u in re.findall(r'[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}', sources) if u not in standard]), 1)
        self.assertNotRegex(key, r'\.private\.encoded|getEncoded\(\)|setIsStrongBoxBacked\(false\)')
        # The sign-in host (private erpSignInHost) is checked at build time by the same rule as the relying party.
        gradle = (NATIVE / 'app/build.gradle.kts').read_text(encoding='utf-8')
        self.assertIn(r'require(signInHost.length <= 253 && Regex("(([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?\\.)+(?=[a-z0-9-]*[a-z])[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?)?").matches(signInHost))', gradle)
        rule = re.compile(r'(([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?\.)+(?=[a-z0-9-]*[a-z])[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?)?')
        self.assertTrue(rule.fullmatch(''), 'empty: no sign-in key')
        # The same case list as core WebAuthnTest (pk1TheSharedHostCasesAgreeWithTheRule), with the build's length limit.
        cases = (NATIVE / 'core/src/test/resources/sign-in-hosts.txt').read_text(encoding='utf-8').splitlines()
        cases = [c for c in cases if c.strip() and not c.startswith('#')]
        self.assertGreater(len(cases), 20)
        for case in cases:
            verdict, host = case.split(' ', 1)
            self.assertEqual(verdict == 'ok', len(host) <= 253 and bool(rule.fullmatch(host)), case)
        # P173 (second review): the app's own sign-in asks for an odd counter; the counts live in the no-backup folder
        # (a restored, older count would end every sign-in) and are replaced whole, in one move.
        main = (KOTLIN / 'MainActivity.kt').read_text(encoding='utf-8')
        self.assertIn('appKey.getAssertion(this@MainActivity, request, route = AppKey.Route.OWN, done = done)', main)
        # P392: and a chat or mail sign-in the person tapped, the same own sign-in through the one guard of every question.
        self.assertIn('title, AppKey.Route.OWN) { o ->', main)
        self.assertEqual(main.count('appKey.getAssertion('), 2)
        self.assertIn('Counters(java.io.File(app.noBackupFilesDir, COUNTERS))', key)
        self.assertIn('java.nio.file.StandardCopyOption.ATOMIC_MOVE', key)
        # The sign-in key signs nothing a caller chose freely: fixed purposes, each with its own first line.
        self.assertIn(r'CHECK_IN("unformat-check-in-v1\n")', key)
        self.assertIn(r'BOUNDARY("unformat-boundary-v1\n")', key)
        # P298: a fence drawn on the map has its own first line (site_boundary.DRAWN_CONTEXT on the server).
        self.assertIn(r'DRAWN_ZONE("unformat-drawn-zone-v1\n")', key)
        # BG-6 (the owner's contract 4aec240c266b): the four late-save signatures; S10 (b95): the decision's; no other purpose.
        for late in ('SELF_CORRECT', 'SELF_CHECK_OUT', 'TASK_ADD', 'TASK_ACT'):
            prefix = late.lower().replace('_', '-')
            self.assertIn(f'LATE_{late}("unformat-late-{prefix}-v1\\n")', key)
        self.assertIn(r'DECISION("unformat-decision-v1\n")', key)
        # #225 (owner, 24 Dec 2026): a new zone its signer approves with the same fingerprint; the lines the server checks.
        rules = (ROOT / 'erpnext_drive_integrations/custom_hr/site_boundary.py').read_text(encoding='utf-8')
        for purpose, line, server in (('DRAWN_ZONE_APPROVE', 'unformat-drawn-zone-approve-v1', 'DRAWN_APPROVE_CONTEXT'),
                                      ('BOUNDARY_APPROVE', 'unformat-boundary-approve-v1', 'WALK_APPROVE_CONTEXT')):
            self.assertIn(f'{purpose}("{line}\\n")', key)
            self.assertIn(f"{server} = b'{line}'", rules)
        self.assertEqual(key.count('-v1\\n"),'), 10)
        self.assertNotIn('fun signBytes', key)
        # CI-2 (the owner, 6 Dec): every purpose signs its prefix and the JSON bytes `signed` decodes to, never its ASCII.
        self.assertIn('val bytes = Attendance.signatureInput(document, purpose.prefix) ?: return done(KeyOutcome.Trouble(NOT_A_DOCUMENT))', key)
        self.assertNotIn('US_ASCII', (KOTLIN / 'AttendanceScreen.kt').read_text(encoding='utf-8'))
        # An enrolled key is given up only when it can never sign in again, and only after the person said yes.
        welcome = (KOTLIN / 'WelcomeScreen.kt').read_text(encoding='utf-8')
        self.assertIn('if (facts.canSignIn && facts.newKey && facts.busy == null) OutlineButton("Ask for a new key", { confirm = true }, danger = true)', welcome)
        self.assertIn('if (store.enrolled && !newKey) return', (KOTLIN / 'SignUp.kt').read_text(encoding='utf-8'))
        self.assertIn('const val FLAGS_MADE: Byte = 0x45', core)
        self.assertIn('const val FLAGS_SIGNED: Byte = 0x05', core)

    def test_the_own_qr_route_is_a_separate_part_with_the_standards_relay_only(self):
        # P82, owner 26 Nov 2026: a separate, removable part; Google's public relay number 0; Bluetooth nearness kept;
        # no hand-written crypto where the platform has it; nothing logged that holds a key, a site or a name.
        hybrid = KOTLIN / 'hybrid'
        core = NATIVE / 'core/src/main/kotlin/com/example/erp/core/hybrid'
        app = {p.name: p.read_text(encoding='utf-8') for p in hybrid.glob('*.kt')}
        rules = {p.name: p.read_text(encoding='utf-8') for p in core.glob('*.kt')}
        self.assertEqual(sorted(app), ['ComputerSignInScreen.kt', 'HybridRun.kt', 'QrReader.kt', 'RelaySocket.kt'])
        self.assertEqual(sorted(rules), ['Hybrid.kt', 'Session.kt'])
        # The network is opened in the relay's file only, and only to the standard's relay.
        self.assertEqual(sorted(n for n, t in app.items() if re.search(r'openConnection|HttpURLConnection\(|java\.net\.Socket|Socket\(|OkHttp', t)), ['HybridRun.kt', 'RelaySocket.kt'])
        # HybridRun only makes the unconnected socket it can close from outside (Back, the time limits); RelaySocket connects it.
        self.assertNotRegex(app['HybridRun.kt'], r'InetSocketAddress|\.connect\(|openConnection')
        self.assertIn('const val RELAY = 0', rules['Hybrid.kt'])
        self.assertIn('const val RELAY_HOST = "cable.ua5v.com"', rules['Hybrid.kt'])
        self.assertIn('InetSocketAddress(Hybrid.RELAY_HOST, 443)', app['RelaySocket.kt'])
        self.assertIn('HttpsURLConnection.getDefaultHostnameVerifier().verify(Hybrid.RELAY_HOST, tls.session)', app['RelaySocket.kt'])
        # The platform's crypto: no library, no own cipher.
        for name, text in rules.items():
            self.assertNotRegex(text, r'import (org\.bouncycastle|com\.google\.crypto|org\.conscrypt)', name)
        self.assertIn('KeyAgreement.getInstance("ECDH")', rules['Hybrid.kt'])
        self.assertIn('Cipher.getInstance("AES/GCM/NoPadding")', rules['Hybrid.kt'])
        # The nearness check: the channel's psk comes from the advert; the browser's origin check: only its hash is used.
        self.assertIn('val psk = Hybrid.psk(secret, plaintext)', rules['Session.kt'])
        self.assertIn('noise = Noise(qr.peerKey, psk)', rules['Session.kt'])
        self.assertEqual(rules['Session.kt'].count('Noise('), 1, 'the one handshake is keyed by the advert; no other way in')
        # The route never sees the server's answer: it never confirms a key (key review, 2 Dec).
        self.assertNotIn('confirmed(', app['HybridRun.kt'])
        self.assertIn('GetRequest.fromHybrid(scope', app['HybridRun.kt'])
        self.assertIn('if (ask.rpId != scope.rpId)', rules['Session.kt'])
        # B1 (outside review, 9 Dec): no key is ever made on this route. makeCredential gets CTAP "invalid command" and
        # the end before anything is read or asked; nothing that makes or answers a key creation is left.
        session = rules['Session.kt']
        make = session.split('if (command == Hybrid.CMD_MAKE_CREDENTIAL) {')[1].split('\n        }\n')[0]
        self.assertIn('Hybrid.STATUS_INVALID_COMMAND', make)
        self.assertIn('failed(HybridWords.NO_NEW_KEY', make)
        self.assertLess(session.index('if (command == Hybrid.CMD_MAKE_CREDENTIAL) {'), session.index('Ctap.sign(parameters)'))
        for gone in ('CreateRequest', 'key.makeCredential', 'parts.make', 'discard', 'Created'):
            self.assertNotIn(gone, app['HybridRun.kt'], gone)
        for gone in ('Ask.Make', 'Answer.Made', 'class Make(', 'class Made(', 'createAnswer', 'fun make(', 'MADE', 'ALREADY_HERE', 'NO_ES256'):
            self.assertNotIn(gone, session + rules['Hybrid.kt'], gone)
        # S2 "up" false refused (0x2C); S3 only FIDO_2_0; L1 upper-case tunnel ID; L2 other types skipped; L3 wipes.
        self.assertIn('const val STATUS_INVALID_OPTION = 0x2c', rules['Hybrid.kt'])
        self.assertIn('throw Refused(Hybrid.STATUS_INVALID_OPTION)', session)
        self.assertIn('Cbor.encode(listOf("FIDO_2_0"))', rules['Hybrid.kt'])
        self.assertNotIn('FIDO_2_1', rules['Hybrid.kt'])
        self.assertIn('"%02X".format(it)', rules['Hybrid.kt'])
        self.assertIn('if (need<String>(entry["type"]) != "public-key") return@mapNotNull null', session)
        end = session.split('    private fun end(')[1].split('\n    }\n')[0]
        for wipe in ('channel?.wipe()', 'noise?.wipe()', 'qr.wipe()'):
            self.assertIn(wipe, end)
        self.assertIn('check(!wiped) { "channel ended" }', rules['Hybrid.kt'])
        # L5: the fingerprint question of this route says to answer only for the code just scanned.
        self.assertIn('const val SIGN_ON_COMPUTER_WHAT = "Only if you just scanned the code on the computer in front of you."', (KOTLIN / 'AppKey.kt').read_text(encoding='utf-8'))
        self.assertIn('what = AppKey.SIGN_ON_COMPUTER_WHAT', app['HybridRun.kt'])
        # The log gets the session's notes (types and numbers) and exception class names only.
        logged = re.findall(r'Log\.\w\(TAG, (.*)\)', app['HybridRun.kt'])
        self.assertTrue(logged)
        for line in logged:
            self.assertNotRegex(line, r'rpId|userHandle|e\.message|\$e|qr|text', line)
        # One switch; the reader is ZXing core on our own CameraX (MD, 5 Dec 2026): QR codes only, no photo taken or
        # saved; no other barcode library (not the trial's Play services scanner, not ML Kit, not zxing-android-embedded).
        # A per-build setting (owner's K11 review, 17 Dec 2026): off in every build unless made with -PerpQrRoute=on.
        self.assertIn('    var ON = BuildConfig.QR_ROUTE\n        @VisibleForTesting internal set', app['HybridRun.kt'])
        gradle = (NATIVE / 'app/build.gradle.kts').read_text(encoding='utf-8')
        self.assertIn('providers.gradleProperty("erpQrRoute").getOrElse("off")', gradle)
        self.assertIn('buildConfigField("boolean", "QR_ROUTE", (qrRoute == "on").toString())', gradle)
        self.assertNotIn('QR_ROUTE", "true"', gradle)
        self.assertNotRegex('\n'.join(t for n, t in app.items()), r'HybridRoute\.ON = true|ON = true')
        self.assertIn('val reader: QrReader? = { onRead -> QrScanner(onRead) }', app['HybridRun.kt'])
        build = (NATIVE / 'app/build.gradle.kts').read_text(encoding='utf-8')
        self.assertIn('implementation("com.google.zxing:core:3.5.4")', build)
        for other in ('code-scanner', 'mlkit', 'zxing-android-embedded', 'journeyapps', 'play-services-vision'):
            self.assertNotIn(other, build)
        reader = app['QrReader.kt']
        self.assertIn('reader: Reader = QRCodeReader()', reader)
        self.assertIn('} catch (e: RuntimeException) {', reader)
        self.assertNotIn('unbindAll', reader)
        self.assertNotIn('MultiFormatReader', reader)
        for photo in ('ImageCapture', 'takePicture', 'MediaStore', 'FileOutputStream', 'compress('):
            self.assertNotIn(photo, reader)
        self.assertIn('alive.compareAndSet(true, false) -> onRead(text)', reader)
        self.assertIn('!takes(text) -> if (alive.get()) refused = if (text == TWO_SIGN_IN_CODES) QrWords.ONE_CODE else notTaken', reader)
        # P364: which code the reader takes is its caller's; without a word of the caller it is the sign-in's, as before.
        self.assertIn('internal fun QrScanner(onRead: (String?) -> Unit, takes: (String) -> Boolean = ::isSignInCode, notTaken: String = HybridWords.NOT_A_CODE) {', reader)
        self.assertIn('    takes: (String) -> Boolean = ::isSignInCode,\n): String?', reader)
        # Two sign-in codes are never handed on: the marker is not a sign-in code (S6 said instead).
        self.assertIn('internal const val TWO_SIGN_IN_CODES = "two sign-in codes"', reader)
        self.assertIn('multi: MultipleBarcodeReader = QRCodeMultiReader()', reader)
        # A computer's sign-in counts even (the owner's P173, AppKey PK34); a tablet is refused (K15c, not answered by the owner).
        self.assertIn('key.getAssertion(request, ask, AppKey.SIGN_ON_COMPUTER, AppKey.Route.COMPUTER, done)', app['HybridRun.kt'])
        self.assertIn('context.resources.configuration.smallestScreenWidthDp >= 600 -> ComputerWords.TABLET', app['HybridRun.kt'])
        frame = (KOTLIN / 'AppFrame.kt').read_text(encoding='utf-8')
        self.assertIn('(it != Tool.COMPUTER || computerWhy == null)', frame)
        # Nothing else in the app uses the route's insides.
        for path in KOTLIN.rglob('*.kt'):
            if path.parent.name != 'hybrid' and path.name != 'AppFrame.kt':
                self.assertNotIn('app.hybrid', path.read_text(encoding='utf-8'), path.name)

    def test_a_computers_change_is_opened_by_its_row_only(self):
        # P364 (owner and MD, 22 Dec 2026): the page that confirms a computer's settings change opens from the admin's row
        # and nothing else: no alert, no link, no other app; the scanned code never reaches the sign-in; no screenshot.
        frame = (KOTLIN / 'AppFrame.kt').read_text(encoding='utf-8')
        self.assertIn('(it != Tool.COMPUTER_CHANGE || (state.adminLists != null && state.computerChange && state.holdsKey))', frame)
        for path in KOTLIN.rglob('*.kt'):
            if path.name not in ('AppFrame.kt', 'AdminConsoleScreen.kt'):
                self.assertNotIn('Tool.COMPUTER_CHANGE', path.read_text(encoding='utf-8'), path.name)
        console = (KOTLIN / 'AdminConsoleScreen.kt').read_text(encoding='utf-8')
        self.assertEqual(console.count('Tool.COMPUTER_CHANGE'), 1)
        # The row is there on this repository's own server: its contract stands in ComputerChanges.CONTRACTS.
        contract = re.search(r"^FINGERPRINT = '(\w+)'", (ROOT / 'erpnext_drive_integrations/custom_hr/contract.py').read_text(encoding='utf-8'), re.M).group(1)
        changes = (NATIVE / 'core/src/main/kotlin/com/example/erp/core/ComputerChange.kt').read_text(encoding='utf-8')
        self.assertIn(f'"{contract}"', re.search(r'val CONTRACTS = setOf\(([^)]*)\)', changes).group(1))
        self.assertNotIn('ERP-CHANGE', (NATIVE / 'app/src/main/AndroidManifest.xml').read_text(encoding='utf-8'))
        # Its reader takes a change's code only.
        opened = frame.split('if (tool == Tool.COMPUTER_CHANGE) {')[1].split('return\n')[0]
        self.assertIn('QrScanner(onRead, takes = { com.example.erp.core.ComputerChanges.id(it) != null }, notTaken = com.example.erp.core.ComputerChanges.NOT_A_CHANGE)', opened)
        screen = (KOTLIN / 'ComputerChangeScreen.kt').read_text(encoding='utf-8')
        self.assertLess(screen.index('KeepOffScreenshots()\n'), screen.index('AdminPage('))
        for other in ('hybrid', 'FIDO', 'SharedPreferences', 'OutboxStore', 'Log.', 'rememberSaveable'):
            self.assertNotIn(other, screen, other)

    def test_one_personal_record_is_opened_by_its_rows_only(self):
        # The owner and the MD, 27 Dec 2026: the questions about one personal record open from their row under More and from
        # their Inbox row with its alert (an ordinary approval, without a name): no link, no other app. No lock-screen text
        # is added, so none can carry a name.
        frame = (KOTLIN / 'AppFrame.kt').read_text(encoding='utf-8')
        self.assertIn('(it != Tool.READ_RECORD || state.personalRecords?.notThere == false)', frame)
        for path in KOTLIN.rglob('*.kt'):
            text = path.read_text(encoding='utf-8')
            if path.name != 'AppFrame.kt':
                self.assertNotIn('Tool.READ_RECORD', text, path.name)
            if path.name not in ('AppFrame.kt', 'PersonalRecordsScreen.kt'):
                self.assertNotIn('PersonalRecords.', text.replace('Access.personalRecords(', ''), path.name)
        self.assertNotIn('personal_record', (NATIVE / 'app/src/main/AndroidManifest.xml').read_text(encoding='utf-8'))
        for path in (ROOT / 'erpnext_drive_integrations/mobile_push').rglob('*.py'):
            self.assertNotRegex(path.read_text(encoding='utf-8'), r'owner_data|personal_record', path.name)
        # Read live, not through the reader that keeps copies; signed as every other decision (act).
        activity = (KOTLIN / 'MainActivity.kt').read_text(encoding='utf-8')
        self.assertIn('ServerPersonalRecords(account.reader, serverAdminLists)', activity)
        # Only for who the server's start answer names.
        self.assertIn('personalRecords = if (Access.personalRecords((now as? Door.In)?.facts)) serverPersonalRecords else null,', activity)
        # Its Inbox row and its alert open this page, never the page of the other approvals.
        inbox = (NATIVE / 'core/src/main/kotlin/com/example/erp/core/Inbox.kt').read_text(encoding='utf-8')
        self.assertIn('const val PERSONAL_CASE = "Personal Data Case"', inbox)
        self.assertIn('PERSONAL_CASE -> Lead.READ_RECORD', inbox)
        self.assertEqual((KOTLIN / 'ServerInbox.kt').read_text(encoding='utf-8').count('Lead.READ_RECORD'), 2)
        self.assertIn('state.personalRecords?.let { PersonalRecordsScreen(it, act, onLeave = { onTool(null) }) }', frame)
        screen = (KOTLIN / 'PersonalRecordsScreen.kt').read_text(encoding='utf-8')
        self.assertLess(screen.index('KeepOffScreenshots()\n'), screen.index('AdminPage('))
        self.assertEqual(screen.count('NoErrorPicture()'), 2)
        for other in ('SharedPreferences', 'OutboxStore', 'Log.', 'rememberSaveable', 'Notification', 'File('):
            self.assertNotIn(other, screen, other)
        # What the owner's answer also carries is not sent from here.
        rules = (NATIVE / 'core/src/main/kotlin/com/example/erp/core/PersonalRecords.kt').read_text(encoding='utf-8')
        self.assertNotIn('"hold_back"', rules + screen)

    def test_mailboxes_open_from_their_row_only(self):
        # The owner and the MD, 27 Dec 2026: who opens a mailbox that is not their own. Its row under More is the only way to the
        # page: no alert, no link, no other app; and no lock-screen text is added, so none can carry a name or an address.
        frame = (KOTLIN / 'AppFrame.kt').read_text(encoding='utf-8')
        self.assertIn('(it != Tool.MAILBOXES || state.mailboxAccess?.notThere == false)', frame)
        self.assertIn('state.mailboxAccess?.let { MailboxesScreen(it, act, onLeave = { onTool(null) }) }', frame)
        self.assertNotIn('open(Tool.MAILBOXES', frame)
        for path in KOTLIN.rglob('*.kt'):
            text = path.read_text(encoding='utf-8')
            if path.name != 'AppFrame.kt':
                self.assertNotIn('Tool.MAILBOXES', text, path.name)
            if path.name not in ('AppFrame.kt', 'MailboxesScreen.kt'):
                self.assertNotRegex(text, r'\bMailboxes\.', path.name)
        for path in (ROOT / 'erpnext_drive_integrations/mobile_push').rglob('*.py'):
            self.assertNotRegex(path.read_text(encoding='utf-8'), r'mailbox_(access|left|open|extend|successor)', path.name)
        # Read live, not through the reader that keeps copies; the times are the site's; only for who the start answer names.
        activity = (KOTLIN / 'MainActivity.kt').read_text(encoding='utf-8')
        self.assertIn('ServerMailboxes(account.reader, serverAdminLists, account::siteZone, account::serverNow)', activity)
        self.assertIn('mailboxAccess = if (Access.decidesMailboxes((now as? Door.In)?.facts)) serverMailboxes else null,', activity)
        screen = (KOTLIN / 'MailboxesScreen.kt').read_text(encoding='utf-8')
        # One mark covers every page: each of them is drawn from the one function that carries it, after it.
        page = screen[screen.index('internal fun MailboxesScreen('):screen.index('private class MailboxSteps(')]
        self.assertLess(page.index('NoErrorPicture()'), page.index('OpenPages('))
        self.assertLess(page.index('KeepOffScreenshots()'), page.index('OpenPages('))
        for other in ('SharedPreferences', 'OutboxStore', 'Log.', 'rememberSaveable', 'Notification', 'File('):
            self.assertNotIn(other, screen, other)
        # Not part of this version, and the mail server's own call never.
        rules = (NATIVE / 'core/src/main/kotlin/com/example/erp/core/Mailboxes.kt').read_text(encoding='utf-8')
        for other in ('"hold_back"', '"mailbox_share"', '"mailbox_change_decide"', '"mailbox_message', '"openings"'):
            self.assertNotIn(other, rules + screen, other)
        # The app says every refusal of the server in the server's own sentence.
        refusals = (ROOT / 'erpnext_drive_integrations/custom_hr/owner_rules.py').read_text(encoding='utf-8').split('\nREFUSALS = ')[1].split('\n}\n')[0] + '\n}'
        theirs = {code: said for codes, said in ast.literal_eval(refusals).items() for code in codes if code.startswith('mailbox_')}
        fixed = dict(re.findall(r'const val (\w+) = "([^"]+)"', rules))
        ours = {code: said or fixed[name] for code, said, name in re.findall(r'"(mailbox_\w+)" to (?:"([^"]+)"|(\w+))', rules)}
        self.assertEqual(len(theirs), 17)
        self.assertEqual({code: said.removesuffix(' Nothing was changed.') for code, said in ours.items()}, theirs)

    def test_heads_and_administrators_open_from_their_row_only(self):
        # The owner and the MD, 27 Dec 2026: the highest rights there are. The row under More is the only way to the page: no alert,
        # no link, no other app, and not on the administrator's start page; no lock-screen text is added, so none can carry a name.
        frame = (KOTLIN / 'AppFrame.kt').read_text(encoding='utf-8')
        self.assertIn('(it != Tool.INSTALLED || state.installed?.notThere == false)', frame)
        self.assertIn('state.installed?.let { InstalledScreen(it, act, onLeave = { onTool(null) }) }', frame)
        self.assertNotIn('open(Tool.INSTALLED', frame)
        for path in KOTLIN.rglob('*.kt'):
            text = path.read_text(encoding='utf-8')
            if path.name != 'AppFrame.kt':
                self.assertNotIn('Tool.INSTALLED', text, path.name)
            if path.name not in ('AppFrame.kt', 'InstalledScreen.kt'):
                self.assertNotRegex(text, r'\bInstalled\.', path.name)
        for path in (ROOT / 'erpnext_drive_integrations/mobile_push').rglob('*.py'):
            self.assertNotRegex(path.read_text(encoding='utf-8'), r'installed_(list|give|take|confirm)|chooses_heads', path.name)
        # The person who was chosen or taken off gets the alert that was there before: its kind only.
        events = (ROOT / 'erpnext_drive_integrations/mobile_push/events.py').read_text(encoding='utf-8')
        self.assertIn('def access_changed(', events)
        # Read live, not through the reader that keeps copies; only for who the start answer names.
        activity = (KOTLIN / 'MainActivity.kt').read_text(encoding='utf-8')
        self.assertIn('ServerInstalled(account.reader, serverAdminLists)', activity)
        self.assertIn('installed = if (Access.choosesHeads((now as? Door.In)?.facts)) serverInstalled else null,', activity)
        screen = (KOTLIN / 'InstalledScreen.kt').read_text(encoding='utf-8')
        # One mark covers every page: each of them is drawn from the one function that carries it, after it.
        page = screen[screen.index('internal fun InstalledScreen('):screen.index('private fun ConfirmPage(')]
        for each in ('ChoosePages(', 'TakePage(', 'ConfirmPage(', 'AdminPage('):
            self.assertLess(page.index('NoErrorPicture()'), page.index(each))
            self.assertLess(page.index('KeepOffScreenshots()'), page.index(each))
        steps = (KOTLIN / 'SignedStep.kt').read_text(encoding='utf-8')
        rules = (NATIVE / 'core/src/main/kotlin/com/example/erp/core/Installed.kt').read_text(encoding='utf-8')
        for other in ('SharedPreferences', 'OutboxStore', 'Log.', 'rememberSaveable', 'Notification', 'File('):
            self.assertNotIn(other, screen + steps, other)
        # Agreed: nothing is shown for this one. The calls of ownership are no part of this page.
        for other in ('"setup_uncounted"', 'owner_api', 'roles_to_go'):
            self.assertNotIn(other, screen + rules, other)
        # Read, but hidden until its words are agreed.
        self.assertIn('"no_top_line"', rules)
        self.assertNotIn('noTopLine', screen)
        # Every code whose sentence is taken from the server has an agreed one there.
        said = rules.split('SAID: Set<String> = setOf(')[1].split(')\n')[0]
        texts = (ROOT / 'erpnext_drive_integrations/custom_hr/owner_rules.py').read_text(encoding='utf-8').split('REFUSALS = {')[1].split('\n}\n')[0]
        codes = re.findall(r'"(\w+)"', said)
        self.assertEqual(len(codes), 21)
        for code in set(codes) - {'owner_phone_needed'}:
            self.assertIn(f"'{code}'", texts, code)

    def test_calm_camera_only_for_the_self_check_in(self):
        # P318 (owner and MD 20 Dec): calm hints and the check-in voice only where the self check-in asks for the camera.
        senses = (KOTLIN / 'PhoneSenses.kt').read_text(encoding='utf-8')
        self.assertEqual(senses.count('calm = true'), 3)
        for way in ('override fun cued(', 'override fun stepped(', 'override fun ownFace('):
            self.assertIn('calm = true', senses.split(way)[1].split('override fun')[0].split('settings =')[0])
        for way in ('override fun take(', 'override fun face('):
            self.assertNotIn('calm', senses.split(way)[1].split('override fun')[0])
        screen = (KOTLIN / 'AttendanceScreen.kt').read_text(encoding='utf-8')
        self.assertIn('actions.photo.ownFace(FaceWho(me, null))', screen)

    def test_every_result_of_the_own_check_says_it_is_one(self):
        # Owner, 25 Dec 2026: on silent or vibrate a result is never spoken, so no place that speaks one may forget to say so.
        check = (KOTLIN.parent / 'face/FaceCheck.kt').read_text(encoding='utf-8')
        said = [line for line in check.splitlines() if 'voice.say(' in line]
        self.assertEqual(len(said), 2)
        for line in said:
            self.assertIn(', calm, result = true)', line)

    def test_the_app_never_changes_the_phones_volume(self):
        # P381 (owner, 24 Dec 2026): a media volume of 0 stays 0; the voice then says nothing.
        for path in KOTLIN.parent.rglob('*.kt'):
            self.assertNotRegex(path.read_text(encoding='utf-8'), r'setStreamVolume|adjust\w*Volume|setRingerMode|ringerMode = |setInterruptionFilter', path.name)

    def test_other_music_gets_quieter_only_at_the_own_check_in(self):
        # P381 (owner, 24 Dec 2026): both cameras, only at the own check-in (`calm`), and no longer after an error.
        # The three ways it is given back are run in CheckInVoiceTest; the session with the face files cannot run there.
        camera = (KOTLIN / 'FaceCamera.kt').read_text(encoding='utf-8')
        self.assertIn('if (calm && !broken) QuieterMusic()', camera)
        self.assertEqual(camera.count('broken = true'), 4)
        check = (KOTLIN.parent / 'face/FaceCheck.kt').read_text(encoding='utf-8')
        self.assertIn('if (!crashed) QuieterMusic()', check.split('below = if (!calm) null else { ink ->')[1].split('\n            },')[0])
        uses = [p.name for p in KOTLIN.parent.rglob('*.kt') if re.search(r'QuieterMusic\(\)|requestAudioFocus', p.read_text(encoding='utf-8'))]
        self.assertEqual(sorted(uses), ['CheckInVoice.kt', 'FaceCamera.kt', 'FaceCheck.kt'])

    def test_the_ring_and_its_voice_are_wired_to_the_own_check_in_only(self):
        # P381: the camera runs only on a phone, so its wiring is read here; the parts themselves are run in
        # CheckInScanTest and CheckInVoiceTest.
        camera = (KOTLIN / 'FaceCamera.kt').read_text(encoding='utf-8')
        for line in (
            'val voice = remember { if (calm) CheckInVoice(context, owner.lifecycle) else null }',
            # Quiet at once when the page closes or the app goes to the back.
            'LifecycleStartEffect(voice) { onStopOrDispose { voice?.stop() } }',
            'if (calm) implementationMode = PreviewView.ImplementationMode.COMPATIBLE',
            'scan = if (!calm) null else if (taking) GREEN_RING else scan,',
            # Nothing is said over the photo being taken.
            'if (!taking) voice?.shown(words, SystemClock.elapsedRealtime())',
            'if (calm) SoundOff()',
        ):
            self.assertEqual(camera.count(line), 1, line)
        self.assertRegex(camera, r'if \(calm\) \{\n[^}]*\}\n\s*scan = scanOf\(')
        for once in ('CheckInVoice(', '.implementationMode', 'implementationMode =', 'scanOf(', '?.shown(', 'RoundScan('):
            self.assertLessEqual(camera.count(once), 1, once)

    def test_every_sentence_of_the_check_in_camera_has_its_sound(self):
        # P381: the sentences are read from the code that shows them (the steps, the hints), so a new or changed one fails
        # here until tools/make_check_in_sounds.py made its sound; each sound names its sentence in its TITLE.
        spec = importlib.util.spec_from_file_location('make_check_in_sounds', NATIVE / 'tools/make_check_in_sounds.py')
        sounds = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(sounds)
        said = sounds.sentences()
        self.assertEqual(len(said), 15)
        voice = (KOTLIN / 'CheckInVoice.kt').read_text(encoding='utf-8')
        self.assertEqual(sorted(re.findall(r'^    "([^"]+)" to R\.raw\.(\w+),$', voice, re.M)),
                         sorted((s, sounds.file_name(s).removesuffix('.ogg')) for s in said))
        files = {p.name: p.read_bytes() for p in (APP / 'res/raw').glob('check_in_*')}
        self.assertEqual(sorted(files), sorted(sounds.file_name(s) for s in said))
        for sentence in said:
            tag = f'TITLE={sentence}'.encode()
            self.assertIn(len(tag).to_bytes(4, 'little') + tag, files[sounds.file_name(sentence)], sentence)
        self.assertLess(sum(map(len, files.values())), 1_000_000)
        # Made in the voice, at the speed, that a phone with the face files speaks with.
        kokoro = (APP / 'kotlin/com/example/erp/face/Kokoro.kt').read_text(encoding='utf-8')
        self.assertIn(f'const val SPEED = {sounds.SPEED}f', kokoro)
        self.assertIn('HEART("Heart", "af_heart")', kokoro)

    def test_the_phones_face_model_is_the_servers(self):
        # P349: another `model_id` drops the hint without a word, so the two names move only together.
        pinned = json.loads((ROOT / 'deployment/face-models.json').read_text(encoding='utf-8'))['model_id']
        phone = (NATIVE / 'core/src/main/kotlin/com/example/erp/core/OwnFace.kt').read_text(encoding='utf-8')
        self.assertIn(f'const val MODEL_ID = "{pinned}"', phone)

    def test_the_check_in_photo_is_taken_only_for_the_step_just_seen(self):
        camera = (KOTLIN / 'FaceCamera.kt').read_text(encoding='utf-8')
        take = camera.split('    fun take() {')[1].split('\n' + '    CameraPage(')[0]
        # Before the shot (SF2): the pass's token is kept, and without a holding pass the app refuses and takes nothing.
        before, callback = take.split('shot.takePicture(')
        self.assertIn('val token = judge?.passedAt', before)
        self.assertIn('if (judge != null && (token == null || !judge.holds(SystemClock.elapsedRealtime(), token))) {', before)
        # The words by the mode (the re-key never says "check in"); the check-in keeps its own.
        # b136: calm while reading: the step again, never "not seen" (that is said only once nothing was sent).
        # P318: only on the self check-in (calm); the new phone's step keeps "not seen" as before.
        self.assertIn('!pair -> (given ?: stepCue)!!.say.let { if (!missed) it else if (calm) ONCE_MORE + it else Attendance.STEP_NOT_SEEN + "' + chr(92) + 'n" + it }', camera)
        self.assertIn('line = notSeen(true, judge.started)' + chr(10) + '            return' + chr(10), before)
        said = 'line = notSeen(true, judge.started)'
        # In the callback (SF1, SF2): the photo itself is read (a small copy), and only the same pass with the same face
        # hands it on (`CueJudge.photoFits`, tested in core).
        self.assertIn('judge.still(', callback)
        self.assertIn('runCatching { finder.look(small).box }.onFailure { small.recycle() }', callback)
        refuse = 'judge != null && !judge.photoFits(stillSeen, token, SystemClock.elapsedRealtime()) -> {'
        self.assertIn(refuse, callback)
        self.assertLess(callback.index(refuse), callback.index(said))
        self.assertLess(callback.index(said), callback.index('else -> onDone(photo)'))
        self.assertEqual(callback.count('onDone('), 1)
        # b136 (O48): the online check-in's photo goes on only with a step answered before the photo and still usable.
        self.assertIn('val shotAt = SystemClock.elapsedRealtime()', before)
        # The rule itself (`handOn`, `StepWatch.hands`) is unit-tested (HandOnTest, core o47_o48).
        stepped = 'step != null -> if (!handOn(watch, shotAt, SystemClock.elapsedRealtime(), photo, onStepped)) line = Attendance.ONE_MOMENT'
        self.assertIn(stepped, callback)
        self.assertLess(callback.index(refuse), callback.index(stepped))
        self.assertEqual(callback.count('onStepped('), 0)
        # A frame that could not be read is a break after the pass.
        self.assertIn('judge?.frame(0, 0.0, 0.5, SystemClock.elapsedRealtime(), null)', camera)

    def test_the_outbox_keeps_only_through_the_safe_and_never_a_decision(self):
        # b35 (MD, 6 Dec): one outbox, sealed in the Safe (no new crypto, no other file); decisions never enter it.
        store = (KOTLIN / 'OutboxStore.kt').read_text(encoding='utf-8')
        self.assertIn('private val safe = Safe(app)', store)
        self.assertIn('val done = safe.put(NAME, text(next))', store)
        # A stored value that cannot be opened (locked, another key) is never written over (Opus review of b35).
        self.assertIn('val now = opened() ?: return false', store)
        self.assertIn('val value = parse(safe.read(NAME) ?: return null)\n', store)
        self.assertIn('return value ?: null.also { damaged() }\n', store)
        self.assertIn('if (!Outbox.keeps(item.method, item.args["action"], item.own)) return false', store)
        # Nothing opened stays in memory after the lock.
        self.assertIn('OutboxStore.dropMemory()', (KOTLIN / 'PhoneLock.kt').read_text(encoding='utf-8'))
        # Chat's client closes with the lock too (C6), and no build has a chat name until the server sends one (C5, P392).
        self.assertIn('OutboxStore.dropMemory()\n        // C6: chat', (KOTLIN / 'PhoneLock.kt').read_text(encoding='utf-8'))
        # b58: the lanes' answers just read go last (core `Lanes` L5); the busy hold stays.
        self.assertIn('ChatStore.locked()\n        // b58 (core `Lanes` L5): the background answers just read go too; the server\'s busy hold stays.\n        APP_LANES.tap()\n        // b94: the private-network node stops (its state stays sealed in the safe for the next unlock).\n        PrivateLink.locked()\n    }', (KOTLIN / 'PhoneLock.kt').read_text(encoding='utf-8'))
        self.assertIn('private fun chatName(): String? = ChatConnect.chatName(account.keptStart())\n', (KOTLIN / 'MainActivity.kt').read_text(encoding='utf-8'))
        for banned in ('Cipher', 'KeyStore', 'openFileOutput', 'File(', 'putString(', 'runCatching'):
            self.assertNotIn(banned, store)
        # The status is asked before a resend of anything that may have left the phone.
        self.assertLess(store.index('if (item.tried)'), store.index('Requests.STATUS'))
        self.assertLess(store.index('Requests.STATUS'), store.index('Saver(tracer, codes).save('))
        rules = (NATIVE / 'core/src/main/kotlin/com/example/erp/core/Outbox.kt').read_text(encoding='utf-8')
        queued = re.findall(r'Route\("C\d+", ([\w.+" ]+?), ("?[\w-]*"?|null), SendClass\.QUEUE, true,', rules)
        # OUT-1 (owner, 6 Dec; contract cc5065183fe5): the own check-in and check-out, and the person's own task writes
        # (add; start, wait, done) as late saves. confirm and reopen stay online only (`online_only`).
        self.assertEqual(queued, [
            ('Attendance.CHECK_IN', 'null'), ('Attendance.CHECK_OUT', 'null'), ('Tasks.ADD', 'null'),
            ('Tasks.ACT', '"start"'), ('Tasks.ACT', '"wait"'), ('Tasks.ACT', '"done"'),
            # C10 (b90, cleanup 3.55): My team's online mark after a lost answer or a pause, kept under its capture ID.
            ('Attendance.SAVE_CAPTURE', 'null'),
            # C12 (b38): a team mark taken without signal, sent later by its capture ID only.
            ('FACE + "face_sync"', 'null'),
            # C51, C52 (P237 with P145, 13 Dec): the person's own leave request and its cancel, by request ID, late saves.
            ('MyHr.APPLY', 'null'), ('MyHr.CANCEL', 'null'),
            # C58 (A3, b112): a team request without an answer, kept under its request ID (MD 9 Dec: no human retry).
            ('TeamRequests.REQUEST', 'null'),
        ])
        # A late save carries when it was made, and only from the outbox (never on a send made now).
        tasks = (KOTLIN / 'ServerTasks.kt').read_text(encoding='utf-8')
        self.assertEqual(tasks.count('Outbox.lateFields('), 1)
        self.assertLess(tasks.index('private fun later('), tasks.index('Outbox.lateFields('))
        for decision in ('Approvals.REVIEW', 'Approvals.VERIFY', 'Approvals.HR_CONFIRM', 'OtherApprovals.DECIDE', 'Presence.DECIDE',
                         'FaceRegistration.DECIDE', 'FaceRegistration.ENROL', 'Signup.REQUEST', 'SignupChecks.APPROVE', 'Sessions.END'):
            self.assertRegex(rules, r'Route\("C\d+", ' + re.escape(decision) + r', null, SendClass\.NEVER, false,')
        for step in ('confirm', 'reopen', 'cancel', 'assign', 'move_due'):
            self.assertRegex(rules, r'Route\("C\d+", Tasks\.ACT, "' + step + r'", SendClass\.NEVER, false,')
        # Nothing but the outbox's own wiring calls keep(): the approval and sign-up screens never do.
        for name in ('InboxScreen.kt', 'ServerApprovals.kt', 'ServerInbox.kt', 'SignUpScreen.kt', 'PresenceScreen.kt', 'SessionsScreen.kt'):
            path = KOTLIN / name
            if path.exists():
                self.assertNotIn('OutboxStore', path.read_text(encoding='utf-8'), name)

    def test_only_four_pages_may_be_pictured_and_only_in_a_test_build(self):
        # MD, 24 Dec 2026: the fence drawing, the site zones, the first page of site setup and the admin's start page,
        # in test builds only. A real build, and every other page in every build, stays off screenshots.
        main = {path.name: path.read_text(encoding='utf-8') for path in (APP / 'kotlin').rglob('*.kt')}
        pay = main['ServerHr.kt']
        self.assertIn('internal enum class TestPage { DRAW_FENCE, SITE_ZONES, SITE_SETUP, ADMIN_CONSOLE }', pay)
        self.assertIn('internal fun keptOff(page: TestPage?, testBuild: Boolean): Boolean = page == null || !testBuild', pay)
        self.assertIn('internal fun KeepOffScreenshots(page: TestPage? = null, testBuild: Boolean = BuildConfig.DEBUG) {\n'
                      '    if (!keptOff(page, testBuild)) return\n', pay)
        used = {name: sorted(re.findall(r'\bTestPage\.(\w+)', text)) for name, text in main.items() if 'TestPage.' in text}
        self.assertEqual(used, {'DrawFenceScreen.kt': ['DRAW_FENCE'] * 2, 'ZonesScreen.kt': ['SITE_ZONES'] * 5,
                                'AdminPhoneScreens.kt': ['SITE_SETUP'], 'AdminConsoleScreen.kt': ['ADMIN_CONSOLE']})
        for name, text in main.items():
            # Nobody hands in another build's answer; every other page asks without a name (AdminPage passes its own on).
            self.assertNotRegex(text, r'KeepOffScreenshots\([^)]*testBuild\s*=\s*(?!BuildConfig)', name)
            calls = set(re.findall(r'(?<!fun )KeepOffScreenshots\(([^)]*)\)', text)) - {''}
            self.assertLessEqual(calls, {'TestPage.DRAW_FENCE', 'TestPage.ADMIN_CONSOLE'} | ({'test'} if name == 'PhonesScreen.kt' else set()), name)

    def test_the_admin_lists_keep_their_protections(self):
        # AD5, AD6 (b52): no screenshot on either list; only the number's last four digits; the test message through
        # the messaging app (no SMS permission); Remove, Lift and Block never wait in the outbox; "Block this person now"
        # (MD-3) only at its real path and never offered for oneself; request IDs wiped at sign-out.
        app = APP / 'kotlin/com/example/erp/app'
        phones = (app / 'PhonesScreen.kt').read_text(encoding='utf-8')
        receivers = (app / 'ReceiversScreen.kt').read_text(encoding='utf-8')
        rules = (NATIVE / 'core/src/main/kotlin/com/example/erp/core/AdminLists.kt').read_text(encoding='utf-8')
        self.assertIn('internal fun AdminPage(onBack: () -> Unit, title: String, foot: (@Composable () -> Unit)? = null, test: TestPage? = null, content: @Composable ColumnScope.() -> Unit) {\n    KeepOffScreenshots(test)', phones)
        # The admin's start page: no screenshot either, nothing kept, and never a way to the web.
        console = (app / 'AdminConsoleScreen.kt').read_text(encoding='utf-8')
        self.assertIn('group: AdminGroup?, onGroup: (AdminGroup?) -> Unit, onTool: (Tool, String?) -> Unit, onLeave: () -> Unit,\n    refresh: Int = 0,\n) {\n    KeepOffScreenshots(TestPage.ADMIN_CONSOLE)', console)
        for never in ('OutboxStore', 'KeptCopies', 'OfflineReads.read(', 'http', 'openUri', 'Intent('):
            self.assertNotIn(never, console)
        self.assertIn('AdminPage(onLeave, "Number-check receivers")', receivers)
        self.assertIn('"Number ending ${digits.takeLast(4)}"', rules)
        self.assertNotIn('row.number}', receivers)
        self.assertIn('server.openSms(message.to, message.text)', receivers)
        for source in (phones, receivers, rules):
            self.assertNotIn('OutboxStore', source)
        # MD-3 (8 Dec 2026): Block this person now, at its real path, never waiting in the outbox.
        self.assertIn('const val BLOCK = "erpnext_drive_integrations.custom_hr.api.person_block"', rules)
        self.assertNotIn('person_block', receivers)
        # S6 (MD-2, 10 Dec 2026): add and switch off a receiver at their real paths, signed, never waiting in the outbox.
        self.assertIn('const val RECEIVER_ADD = "erpnext_drive_integrations.phone_app.api.number_check_receiver_add"', rules)
        self.assertIn('const val RECEIVER_REMOVE = "erpnext_drive_integrations.phone_app.api.number_check_receiver_remove"', rules)
        self.assertIn('sign(what) { signed, trouble ->', receivers)
        self.assertIn('phone.user != null && phone.user != server.user()', phones)
        # A connection refused as not safe offers no Try again of the same request (main's Reply.Unsafe).
        self.assertIn('Outcome.NO_CONNECTION, Outcome.SERVER_FAILED -> if (result.unsafe) {', phones)
        outbox = (NATIVE / 'core/src/main/kotlin/com/example/erp/core/Outbox.kt').read_text(encoding='utf-8')
        self.assertIn('Route("C35", AdminLists.BLOCK, null, SendClass.NEVER, false,', outbox)
        for step in ('face_phone_revoke', 'face_phone_lift'):
            self.assertRegex(outbox, r'Route\("C\d+", FACE \+ "' + step + r'", null, SendClass\.NEVER, false,')
        self.assertIn('AdminListIds.clear()', (app / 'ServerAttendance.kt').read_text(encoding='utf-8'))
        manifest = (APP / 'AndroidManifest.xml').read_text(encoding='utf-8')
        self.assertNotIn('SEND_SMS', manifest)

    def test_the_three_former_22_sp_titles_follow_the_card_title(self):
        # Look pass S2: a worker's name on an Inbox entry and an approval's title (still one line: the sender's text must
        # not pose as the amount) are card titles (17 sp); the person on a sign-up check is the card title a step larger
        # (b33's request card); none is Material's 22 sp title.
        app = APP / 'kotlin/com/example/erp/app'
        for name, line in (
            ('ServerInbox.kt', 'Text(entry.employeeName, style = MaterialTheme.typography.titleMedium, color = Look.Ink)'),
            ('ServerApprovals.kt', 'Text(Inbox.short(item.title), style = MaterialTheme.typography.titleMedium, color = Look.Ink, maxLines = 1, overflow = TextOverflow.Ellipsis)'),
            # b33's request card (AD2) draws the person's name from the card title (a step larger, the design's).
            ('SignupChecks.kt', 'Text(item.personName, style = title.copy('),
        ):
            source = (app / name).read_text(encoding='utf-8')
            self.assertIn(line, source, name)
            self.assertNotIn('typography.titleLarge', source, name)


    def test_chat_trusts_only_the_four_roots_and_goes_with_every_wipe(self):
        import hashlib
        # CH3 (owner, 6 Dec 2026): ISRG Root YR and X1, backups X2 and YE, as published in the ISRG CP/CPS.
        roots = {
            'chat_root_isrg_yr.der': 'e57b7e6f150c419102e8d5c055729ff967b9d1a829bf00cec89ca604ebf4a86f',
            'chat_root_isrg_x1.der': '96bcec06264976f37460779acf28c5a7cfe8a3c0aae11a8ffcee05c0bddf08c6',
            'chat_root_isrg_x2.der': '69729b8e15a86efc177a57afb7171dfc64add28c2fca8cf1507e34453ccb1470',
            'chat_root_isrg_ye.der': 'e14ffcad5b0025731006caa43a121a22d8e9700f4fb9cf852f02a708aa5d5666',
        }
        raw = APP / 'res/raw'
        self.assertEqual(sorted(p.name for p in raw.glob('chat_root*')), sorted(roots))
        for name, digest in roots.items():
            self.assertEqual(hashlib.sha256((raw / name).read_bytes()).hexdigest(), digest, name)
        core = (NATIVE / 'core/src/main/kotlin/com/example/erp/core/ChatConnect.kt').read_text(encoding='utf-8')
        self.assertIn('const val BUILT_IN_ROOTS_OFF = true', core)
        for digest in roots.values():
            self.assertIn(digest, core)
        # The chat store goes with every wipe: sign-out and another person, the key erased, forgotten or made anew,
        # the server ending the sign-in (not an ending the phone's clock decided).
        account = (KOTLIN / 'Account.kt').read_text(encoding='utf-8')
        wipe = account.split('    private fun wipe(): Boolean {')[1].split('\n    }\n')[0]
        self.assertIn('ChatStore.forget(app)', wipe)
        ended = account.split('    private fun ended(')[1].split('\n    }\n')[0]
        # DA-1 (P172): the faces go only with `account_disabled`; the chat still goes with every server ending.
        self.assertIn('if (faces) com.example.erp.face.FaceKit.withdraw(app)', ended)
        self.assertIn('if (serverSaid) ChatStore.forget(app)', ended)
        lock = (KOTLIN / 'PhoneLock.kt').read_text(encoding='utf-8')
        for part in ('    private fun erase(why: KeyLoss) {', '    fun forget(): Boolean {', '            Safe.wipe(app) // a new key starts with an empty safe'):
            self.assertIn('ChatStore.forget(app)', lock.split(part)[1].split('\n    }\n')[0], part)
        link = (KOTLIN / 'ChatLink.kt').read_text(encoding='utf-8')
        self.assertIn('File(context.applicationContext.noBackupFilesDir, DIR)', link)
        self.assertIn('Safe(context).remove(SESSION)', link)
        self.assertIn('Safe(context).remove(STORE_KEY)', link)
        # P370: chat's own files hold one thing in the clear, the number of unsent messages, in the store's own folder.
        self.assertEqual(link.count('FileOutputStream('), 1)
        self.assertIn('out.write((count?.toString() ?: "?").toByteArray())', link)
        matrix = (KOTLIN / 'MatrixChat.kt').read_text(encoding='utf-8')
        self.assertNotRegex(matrix, r'FileOutputStream|writeText|writeBytes|openFileOutput')
        # The chat library's TLS helper is never fetched from a repository other than Google's and Maven Central.
        settings = (NATIVE / 'settings.gradle.kts').read_text(encoding='utf-8')
        self.assertNotIn('maven(', settings)
        self.assertNotIn('github', settings.lower())

    def test_the_rekey_keeps_its_photos_and_nonce_in_memory_only(self):
        # P172 (b37): the re-key's cue (its nonce) and both photos are never written, logged or shown; the camera's
        # pair mode is off by default, so the check-in's camera is as before; the re-key's camera is a secure dialog.
        signup = (KOTLIN / 'SignUp.kt').read_text(encoding='utf-8')
        self.assertNotRegex(signup, r'(?i)put\w+\([^\n]*(nonce|photo|cue|shot)')
        camera = (KOTLIN / 'FaceCamera.kt').read_text(encoding='utf-8')
        for text in (signup, camera):
            self.assertNotRegex(text, r'MediaStore|FileOutputStream|openFileOutput|\bLog\.|println')
        self.assertIn('fun FaceCamera(selfie: Boolean, cue: Cue? = null, pair: Boolean = false,', camera)
        pair = camera.split('fun PairCamera(')[1].split('\n}\n')[0]
        self.assertIn('securePolicy = androidx.compose.ui.window.SecureFlagPolicy.SecureOn', pair)
        self.assertIn('FaceCamera(selfie = true, cue = cue, pair = true, onPair = onPair)', pair)
        rules = (NATIVE / 'core/src/main/kotlin/com/example/erp/core/Signup.kt').read_text(encoding='utf-8')
        self.assertIn('override fun toString(): String = "RekeyCue(${cue.server})"', rules)
        # Every wipe drops them at once.
        wiped = signup.split('private fun wiped()')[1].split('\n    }\n')[0]
        self.assertIn('shot = null', wiped)
        self.assertIn('drop()', wiped)
        main = (KOTLIN / 'MainActivity.kt').read_text(encoding='utf-8')
        self.assertIn('desk.cue?.let { PairCamera(it.cue, onPair = desk::face, onBack = desk::closeCamera) }', main)
        # Review of 4216f569: a lock key the phone erased drops them at once; the cue's end is checked on every resume.
        self.assertIn('if (lockView?.key == KeyState.LOST) desk.lockLost()', main)
        self.assertIn('desk.checkCue()', main.split('override fun onResume()')[1].split('\n    }\n')[0])
        # P334: Android's battery pop-up only pauses the app, so the return is seen here; asked only of a signed-in person.
        self.assertIn('Session.front() // first: what follows asks whether the app is open\n        battery.back()\n', main.split('override fun onResume()')[1].split('\n    }\n')[0])
        self.assertIn('battery = if (now is Door.In && !alertAsk.inFront) battery.step(alerts) else null,', main)
        # P382: the app's page about alerts too, asked only of a signed-in person; it opens the phone's question itself.
        self.assertIn('askAlerts = now is Door.In && alertAsk.pageDue(alerts),', main)
        self.assertEqual(main.count('Manifest.permission.POST_NOTIFICATIONS'), 1)
        self.assertIn('desk.left()', main.split('override fun onStop()')[1].split('\n    }\n')[0])

    def test_p392_a_chat_or_mail_round_cannot_touch_the_erp_sign_in(self):
        kotlin = {p.name: p.read_text(encoding='utf-8') for p in KOTLIN.glob('*.kt')}
        rounds = re.sub(r'/\*.*?\*/|//[^\n]*', '', kotlin['OneSignIn.kt'], flags=re.S)
        # Of the account it only asks; the sign-up's store it only reads; nothing is kept or logged.
        self.assertEqual(set(re.findall(r'\baccount\.(\w+)', rounds)), {'signedInAs', 'waiting', 'signingOut', 'signOutDue', 'signInNumber', 'user', 'keptStart'})
        self.assertEqual(set(re.findall(r'\bstore\.(\w+)', rounds)), {'name'})
        self.assertNotRegex(rounds, r'\bSafe\(|getSharedPreferences|\bFile\(|\bLog\.|println|SignupDesk|giveUp|forgetKey|discard')
        # Everything that ends the sign-in or closes the app ends the rounds, each in its own function.
        account = kotlin['Account.kt']
        for start, end in (('fun beginSignOut()', '\n    }\n'), ('private fun ended(', '\n    }\n'), ('private fun wipe()', '\n    }\n'), ('Outcome.NOT_ALLOWED -> {', 'KeptCopies.wipe(app)')):
            self.assertIn('SignInJar.endAll()', account.split(start)[1].split(end)[0], start)
        self.assertIn('SignInJar.endAll()', kotlin['PhoneLock.kt'].split('fun lock() {')[1].split('\n    }\n')[0])
        # Only a build with Chat and Mail keeps the cookies or starts a round.
        self.assertIn('keep = if (BuildConfig.CHAT_AND_MAIL) OneSignIn.of(context, account)::keep else SignInJar::end,', kotlin['SignUp.kt'])
        self.assertIn('if (BuildConfig.CHAT_AND_MAIL) {\n                    signInToTheRest()', kotlin['MainActivity.kt'])
        self.assertNotRegex(''.join(kotlin.values()), r'"grant_type" to "password"|oauth2/registration|/register"')

    def test_the_apps_own_connections_trust_only_the_four_roots(self):
        # CH3-ERP (owner, 6 Dec 2026): the ERP and mail connections trust only ISRG Root YR and X1, backups X2 and YE,
        # the same files as chat's; no host name of ours in the file; cleartext off everywhere.
        security = (APP / 'res/xml/network_security.xml').read_text(encoding='utf-8')
        base = security.split('<base-config')[1].split('</base-config>')[0]
        self.assertIn('cleartextTrafficPermitted="false"', base)
        self.assertEqual(sorted(re.findall(r'<certificates src="([^"]+)"', base)),
                         ['@raw/chat_root_isrg_x1', '@raw/chat_root_isrg_x2', '@raw/chat_root_isrg_ye', '@raw/chat_root_isrg_yr'])
        self.assertNotIn('overridePins', security)
        self.assertNotIn('src="user"', security)
        self.assertNotIn('debug-overrides', security)
        self.assertEqual(security.count('cleartextTrafficPermitted="true"'), 0)
        self.assertEqual(security.count('<domain-config'), security.count('<domain-config cleartextTrafficPermitted="false">'))
        # The phone's built-in store only for Google's own services the app reaches itself: the alert address
        # (Firebase Installations, FCM registrations) and the QR route's relay; each host exactly, no subdomains.
        system = [part for part in security.split('<domain-config')[1:] if 'src="system"' in part]
        self.assertEqual(len(system), 1)
        self.assertEqual(re.findall(r'<domain includeSubdomains="(\w+)">([^<]+)</domain>', system[0]),
                         [('false', 'firebaseinstallations.googleapis.com'), ('false', 'fcmregistrations.googleapis.com'), ('false', 'cable.ua5v.com')])
        block = system[0].split('</domain-config>')[0]
        self.assertEqual(block.count('<domain'), 3)
        self.assertEqual(re.findall(r'<certificates src="([^"]+)"', block), ['system'])
        core = (NATIVE / 'core/src/main/kotlin/com/example/erp/core/hybrid/Hybrid.kt').read_text(encoding='utf-8')
        relay = re.findall(r'const val RELAY_HOST = "([^"]*)"', core)
        self.assertEqual(relay, ['cable.ua5v.com'])
        self.assertEqual(re.findall(r'<domain includeSubdomains="\w+">([^<]+)</domain>', block)[2], relay[0])
        # The logging addresses stay refused: their own domain-config with the pins no certificate matches.
        blocked = [part for part in security.split('<domain-config')[1:] if '<pin-set>' in part]
        self.assertEqual(len(blocked), 1)
        for host in ('play.googleapis.com', 'firebaselogging.googleapis.com', 'firebaselogging-pa.googleapis.com', 'events.data.microsoft.com'):
            self.assertIn(f'<domain includeSubdomains="true">{host}</domain>', blocked[0])
        # Every other domain named in the file is Google's or Microsoft's, never one of ours.
        for host in re.findall(r'<domain[^>]*>([^<]+)</domain>', security):
            self.assertTrue(host.endswith(('.googleapis.com', 'cable.ua5v.com', '.microsoft.com')), host)

    def test_the_chat_library_is_used_in_one_file_with_the_uniffi_workaround(self):
        # uniffi GHSA-mrxp-mvfr-53r7 (MD, 8 Dec 2026): every call of the bindings in MatrixChat.kt alone, objects held
        # and fenced; arm64 only; the library's own TLS with the four roots and nothing else; no Sentry, no DSN.
        users = sorted(p.relative_to(NATIVE).as_posix() for p in NATIVE.rglob('*.kt')
                       if 'build' not in p.parts and re.search(r'^import (org\.matrix\.rustcomponents|uniffi\.)', p.read_text(encoding='utf-8'), re.M))
        # b60 (S5): MatrixChatTest uses the bindings' own classes as stand-ins (`NoHandle`: no native code runs).
        self.assertEqual(users, ['app/src/main/kotlin/com/example/erp/app/MatrixChat.kt', 'app/src/test/kotlin/com/example/erp/app/MatrixChatTest.kt'])
        stand_ins = (NATIVE / 'app/src/test/kotlin/com/example/erp/app/MatrixChatTest.kt').read_text(encoding='utf-8')
        self.assertNotIn('ClientBuilder', stand_ins)
        chat = (KOTLIN / 'MatrixChat.kt').read_text(encoding='utf-8')
        # P1b must-fixes: one job makes and takes down everything (S1); builders closed (S3); a failed read skipped (M1).
        self.assertRegex(chat, r'withContext\(NonCancellable\) \{\s+open\.after\?\.join\(\)\s+takeDown\(\)')
        self.assertIn('open.after?.join()', chat)
        self.assertIn('if (o is ClientBuilder) o.close() else if (o is SqliteStoreBuilder) o.close()', chat)
        self.assertIn('?: last[space.roomId]', chat)
        # Phase 2 sending: through the library's queue; Try again retries the same transaction, never a second message.
        self.assertIn('w.timeline.retrySend(EventOrTransactionId.TransactionId(clientId), SendTarget.Event)', chat)
        self.assertIn('MessageType.Text(TextMessageContent(text, null))', chat)
        link = (KOTLIN / 'ChatLink.kt').read_text(encoding='utf-8')
        # S2: the folder deleted only after the client closed it; S4: the store's key before the chat sign-in.
        self.assertIn('open.invokeOnCompletion {', link)
        self.assertIn('if (!Session.isOpen || safe.get(ChatStore.STORE_KEY) == null) return false', link)
        self.assertIn('Reference.reachabilityFence(o)', chat)
        self.assertIn('b.addRootCertificates(roots)', chat)
        self.assertIn('b.disableBuiltInRootCertificates()', chat)
        for never in ('disableSslVerification', 'enableSentryLogging', 'Sentry', 'dsn', 'proxy(', 'inMemoryStore', 'autoEnableBackups(true)', 'autoEnableCrossSigning(true)'):
            self.assertNotIn(never, chat, never)
        gradle = (NATIVE / 'app/build.gradle.kts').read_text(encoding='utf-8')
        self.assertIn('implementation("org.matrix.rustcomponents:sdk-android:26.11.17")', gradle)
        self.assertIn('excludes += setOf("lib/armeabi-v7a/libmatrix_sdk_ffi.so", "lib/armeabi-v7a/libjnidispatch.so")', gradle)
        metadata = (NATIVE / 'gradle/verification-metadata.xml').read_text(encoding='utf-8')
        for digest in ('b969a936ad29bb9cd2deff31cb0fa9a404bcc357460db03ae6278b58468dae12', '15ef9eeafa362afd29799fbd9b39cf8991269afbe08aa9660896f1483fb715a2',
                       '7f053e3ec99e14dd71259c82c1c8a02738d64a13c31226b2acc170f3060951e0'):
            self.assertIn(digest, metadata)
        # Chat's addresses and client are private build values, empty by default (chat shut then).
        self.assertIn('listOf("CHAT_SERVER" to "erpChatServer", "CHAT_ISSUER" to "erpChatIssuer")', gradle)
        self.assertIn('providers.gradleProperty(property).getOrElse("")', gradle)
        self.assertIn('providers.gradleProperty("erpChatClientId").getOrElse("")', gradle)
        # The chat alert gateway's address and the app's ID there: private too, empty by default (no chat alerts then).
        self.assertIn('providers.gradleProperty("erpChatAlertsUrl").getOrElse("")', gradle)
        self.assertIn('providers.gradleProperty("erpChatAlertsApp").getOrElse("")', gradle)

    def test_the_app_never_replaces_its_own_connection(self):
        # cc41a423: Account takes the maker of its HttpTransport and HttpTransport is open, for AccountTest only. In
        # the app nothing extends it and no Account is made with another transport.
        for path in APP.rglob('*.kt'):
            text = path.read_text(encoding='utf-8')
            self.assertNotRegex(text, r'(:|object\s*:)\s*HttpTransport\(', path.name)
            self.assertNotRegex(text, r'transport\s*=\s*\{', path.name)


    def test_a_test_build_takes_its_number_from_erpVersionCode_and_a_production_release_never(self):
        """Owner, 21 Dec 2026: debug builds take -PerpVersionCode (digits, > 10000) and the name 1.0.0-test.<code>;
        without it 10000 and 1.0.0-test. P387 (24 Dec 2026): a release that is not a production release takes it too;
        a production release keeps MAJOR*10000 + MINOR*100 + PATCH, untouched."""
        build = (NATIVE / 'app/build.gradle.kts').read_text(encoding='utf-8')
        # The property is read once, checked (digits only, above 10000, Android's ceiling) and never used for a production release.
        self.assertEqual(build.count('erpVersionCode"'), 1)
        self.assertIn('val testVersionCode: Int? = providers.gradleProperty("erpVersionCode").orNull?.let { value ->', build)
        self.assertIn('require(Regex("[0-9]{1,10}").matches(value) && value.toLong() in 10001..2100000000)', build)
        uses = [line.strip() for line in build.splitlines() if 'testVersionCode' in line and 'val testVersionCode' not in line]
        self.assertEqual(uses, [
            'val testSuffix = if (testVersionCode == null) "-test" else "-test.$testVersionCode"',
            'val testRelease = !production && testVersionCode != null',
            'require(!production || testVersionCode == null) { "erpVersionCode is for test builds only: never together with erpProduction" }',
            'testBuildProblem(testVersionCode != null) { providers.gradleProperty(it).getOrElse("").trim() }?.let { error(it) }',
            'if (testVersionCode != null && providers.gradleProperty("erpServer").getOrElse("").isEmpty()) throw GradleException("A test build with its own number needs erpServer, empty now")',
            'onVariants { variant -> if (variant.buildType == "debug" || testRelease) testVersionCode?.let { code -> variant.outputs.forEach { it.versionCode.set(code) } } }',
            'val testNumber = testVersionCode.takeIf { testRelease }',
        ])
        debug = build.split('        debug {\n')[1].split('\n        }\n')[0]
        self.assertIn('versionNameSuffix = testSuffix', debug)
        self.assertIn('require(name.length <= 40 && Regex("[0-9A-Za-z.+-]+").matches(name))', debug)
        # The release block and the fixed default do not change; checkReleaseContents keeps the formula check.
        release = build.split('        release {\n')[1].split('\n        }\n')[0]
        self.assertNotIn('testVersionCode', release)
        self.assertNotIn('versionCode', release)
        # P387: name, icon and number of the phone test's release never reach a production release.
        self.assertIn('if (!production) versionNameSuffix = testSuffix', release)
        self.assertIn('if (testRelease) {', release)
        # P387: Chat and Mail are on in test builds and in the phone test's release, off everywhere else, and the finished file is checked.
        self.assertEqual(re.findall(r'buildConfigField\("boolean", "CHAT_AND_MAIL", "(\w+)"\)', build), ['false', 'true', 'true'])
        self.assertIn('buildConfigField("boolean", "CHAT_AND_MAIL", "true")', debug)
        self.assertIn('buildConfigField("boolean", "CHAT_AND_MAIL", "true")', release.split('if (testRelease) {')[1].split('            }')[0])
        self.assertIn('check(pages.size == if (testNumber != null) 2 else 0)', build)
        self.assertIn('check(returns == linkPaths)', build)
        # Reworded buttons must be reworded in the check too, else it finds nothing for the wrong reason.
        pages = re.findall(r'"([^"]+)"', build.split('val pages = listOf(')[1].split(')')[0])
        self.assertEqual(pages, [re.search(rf'const val {name} = "([^"]+)"', (KOTLIN / page).read_text(encoding='utf-8')).group(1)
                                 for name, page in (('SIGN_IN_TO_CHAT', 'ServerChatScreen.kt'), ('SIGN_IN_TO_MAIL', 'ServerMailScreen.kt'))])
        self.assertIn('check(links.containsAll(want))', build)
        self.assertIn('if (testRelease) sourceSets["release"].res.srcDir("src/testRelease/res")', build)
        self.assertTrue((NATIVE / 'app/src/testRelease/res/drawable/ic_launcher_foreground.xml').is_file())
        for name in ('erpTestServer', 'erpTestHosts', 'erpAppId', 'erpSignInHost', 'erpAppLinkHost', 'erpChatServer', 'erpChatIssuer', 'erpChatAlertsUrl', 'erpChatClientId', 'erpMailClientId',
                     'erpMailSession'):
            self.assertIn(f'"{name}"', build.split('fun testBuildProblem(')[1].split('\n}\n')[0])
        self.assertIn('versionCode = 10000\n        versionName = "1.0.0"\n', build)
        self.assertIn('check(versionCode.get() == (testNumber ?: (parts[0] * 10000 + parts[1] * 100 + parts[2])))', build)
        # The name pattern holds for the largest number allowed.
        self.assertRegex('1.0.0-test.2100000000', r'^[0-9A-Za-z.+-]{1,40}$')

    def test_the_release_is_unsigned_shrunk_numbered_and_guarded(self):
        """Release plan (6 Dec 2026): RC1, RC2, RC4, RC5, RC6, RC8, RC9, RC13 and the version rule of section 1."""
        build = (NATIVE / 'app/build.gradle.kts').read_text(encoding='utf-8')
        release = build.split('        release {\n')[1].split('\n        }\n')[0]
        # RC1: no signing setting at all; the APK must come out unsigned, and the signed file is checked again (RC13).
        self.assertIn('signingConfig = null', release)
        self.assertNotIn('signingConfigs', build)
        self.assertIn('check(apk.name.endsWith("-unsigned.apk") && !hasSigningBlock(apk) && !hasJarSignature(apk))', build)
        self.assertIn('tasks.register("checkSignedApk")', build)
        self.assertIn('check(hasSigningBlock(apk)) { "Not signed with apksigner', build)
        self.assertEqual(build.count('checkApk(apk, notices)'), 2, 'the same checks before and after signing')
        # M1/B1: the signed file is tied to the frozen unsigned one by the SHA-256 of every entry's bytes (a CRC is never
        # checked on reading, so a changed entry with its old CRC would pass); a forged copy proves it on every build.
        self.assertIn('Name the frozen unsigned APK it was made from: -PunsignedApk=<path>', build)
        self.assertIn('check(sameContents(apk, unsigned))', build)
        same = build.split('fun sameContents(')[1].split('\n}\n')[0]
        self.assertIn('MessageDigest.getInstance("SHA-256")', same)
        self.assertNotIn('.crc', same)
        self.assertIn('check(!sameContents(forged, apk))', build)
        # S1: apksigner verifies the signed file and its only signer is the release key, given privately; S2: only a
        # production version is signed. The digest is never in the repository and never printed.
        self.assertIn('runTool(tool(tools, "apksigner"), "verify", "--print-certs", "--min-sdk-version", "$minSdk", apk.path)', build)
        self.assertIn('check(signerDigests(out) == setOf(want))', build)
        self.assertIn('-PsigningCertSha256=<64 hex digits>', build)
        self.assertIn('check(version != null && "-test" !in version)', build)
        signed = build.split('tasks.register("checkSignedApk")')[1].split('\n}\n')[0]
        self.assertIn('val (code, out) = runTool(', signed)
        self.assertNotRegex(signed, r'"[^"\n]*\$\{?(out|want|certSha256)')
        for path in ROOT.rglob('*.properties'):
            if 'build' not in path.parts and '.gradle' not in path.parts:
                self.assertNotIn('signingCertSha256', path.read_text(encoding='utf-8', errors='replace'), path)
        # RC2: R8 shrinks, renames nothing, drops debug logs, and keeps the engines' JNI classes (checked in the APK).
        self.assertIn('isMinifyEnabled = true', release)
        self.assertIn('isShrinkResources = true', release)
        rules = (NATIVE / 'app/proguard-rules.pro').read_text(encoding='utf-8')
        self.assertIn('-dontobfuscate', rules)
        # P331 (owner's review of PR #485): info lines stay in the release for the phone reports; debug and verbose go.
        self.assertRegex(rules, r'-assumenosideeffects class android\.util\.Log \{\s+public static int v\(\.\.\.\);\s+public static int d\(\.\.\.\);\s+\}')
        self.assertNotRegex(rules, r'-dontshrink|-dontoptimize|-keep class \*\*|-keep class com\.example')
        self.assertIn('Native libraries name Java classes that R8 left out', build)
        self.assertIn('-keepclassmembers class * extends com.google.protobuf.GeneratedMessageLite { <fields>; }', rules)
        # P324: JNA and uniffi are reached by reflection, so no APK scan catches a dropped rule; pin the rules here.
        for keep in ('-keep class com.sun.jna.** { *; }', '-keep class * implements com.sun.jna.** { *; }', '-dontwarn java.awt.**',
                     '-keep class org.matrix.rustcomponents.sdk.** { *; }', '-keep class uniffi.** { *; }'):
            self.assertIn(keep, rules)
        self.assertIn('ignoreAssetsPatterns += listOf("!.svn", "!.git", "!.ds_store", "!*.scc", ".*", "<dir>_*", "!CVS", "!thumbs.db",', build)
        self.assertIn('"!MiniFASNetV2.onnx"', build)
        self.assertIn('"!MiniFASNetV1SE.onnx"', build)
        # Section 1: MAJOR.MINOR.PATCH and versionCode = MAJOR*10000 + MINOR*100 + PATCH; "-test" unless production.
        code = int(re.search(r'versionCode = (\d+)', build)[1])
        major, minor, patch = map(int, re.search(r'versionName = "(\d+\.\d+\.\d+)"', build)[1].split('.'))
        self.assertEqual(code, major * 10000 + minor * 100 + patch)
        self.assertIn('if (!production) versionNameSuffix = testSuffix', release)
        self.assertIn('debug {\n            versionNameSuffix = testSuffix', build)
        # RC5: a production release refuses empty private values, the test site's host and the face models; the
        # messages name settings, never values, and the switch and the test site's address are never in the repository.
        guard = build.split('fun productionProblem(')[1].split('\n}\n')[0]
        for name in ('erpAppId', 'erpServer', 'erpClientId', 'erpSignInHost', 'erpAlertsApp', 'erpAlertsKey', 'erpAlertsProject', 'erpAlertsSender', 'erpTestServer'):
            self.assertIn(f'"{name}"', guard)
        # Every host the app talks to or links to against the test site's, read as an address reader does (S1, S2).
        for name in ('erpServer', 'erpSignInHost', 'erpAppLinkHost'):
            self.assertIn(f'"{name}" to hostOf(', guard)
        self.assertIn('val onTest = hosts.filterValues { it in tests.values }.keys', guard)
        self.assertIn('host?.lowercase()?.removeSuffix(".")?.ifEmpty { null }', build)
        self.assertIn('if (production) productionProblem({ providers.gradleProperty(it).getOrElse("").trim() }, faceModels)?.let { error(it) }', build)
        self.assertIn(r'Regex("https://[A-Za-z0-9-]+(\\.[A-Za-z0-9-]+)*(:\\d{1,5})?")', build, 'no empty label, no final dot in erpServer')
        self.assertNotRegex(guard, r'\$\{?value|\$\{?host')
        # S4: the guard is RUN over made-up cases in checkAll (example.com only).
        self.assertIn('":app:checkProductionGuard"', (NATIVE / 'build.gradle.kts').read_text(encoding='utf-8'))
        cases = build.split('tasks.register("checkProductionGuard")')[1].split('\n}\n')[0]
        for case in ('nothing set', 'a value of spaces only', 'test site in capitals with port and path', 'test site with a final dot', 'sign-in host on the test site', 'link host on the test site', 'test site without a host', 'sign-in host on the test sign-in host', 'test sign-in host without a host'):
            self.assertIn(f'Triple("{case}"', cases)
        # Owner's K11 review: a production release refuses the QR route switched on, and checkAll runs that case.
        self.assertIn('if (value("erpQrRoute") == "on") return "A production release must not have the QR route on (erpQrRoute) until the owner decides"', guard)
        self.assertIn('Triple("QR route on", good + ("erpQrRoute" to "on"), "QR route")', cases)
        self.assertNotIn('erpQrRoute', (NATIVE / 'gradle.properties').read_text(encoding='utf-8'))
        # Owner's agent, review of P322: any build with the QR route on must talk to the test site; checkAll runs the cases.
        self.assertIn('qrRouteProblem({ providers.gradleProperty(it).getOrElse("").trim() })?.let { error(it) }', build)
        self.assertIn('if (server == null || server != hostOf(value("erpTestServer"))) {', build)
        self.assertIn('erpSignInHost must be the test sign-in host (erpTestSignInHost)', build)
        for case in ('on, server is the test site', 'on, server elsewhere', 'on, no test site set', 'on, no server set', 'on, sign-in host is the test sign-in host', 'on, sign-in host elsewhere', 'on, test sign-in host set, no sign-in host'):
            self.assertIn(f'"{case}" to', cases)
        # Q1: the test site's sign-in host (private, optional) is one of the test hosts.
        self.assertIn('mapOf("erpTestSignInHost" to hostOf(value("erpTestSignInHost")))', build)
        self.assertIn('hosts.filterValues { it in tests.values }', build)
        hosts = re.findall(r'"([A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+)\.?[:/"]', cases)
        self.assertIn('TEST.example.com', hosts, 'the scan finds the made-up hosts')
        for host in hosts:
            self.assertTrue(host.lower().endswith('.example.com') or host == 'com.example.erp.next', host)
        for name in ('erpProduction', 'erpTestServer', 'erpTestSignInHost'):
            self.assertNotIn(name, (NATIVE / 'gradle.properties').read_text(encoding='utf-8'))
        # RC4 and RC8 on the merged release manifest; RC9 every permission with its reason in the README.
        self.assertIn('getAttributeNS(android, "debuggable") != "true"', build)
        self.assertIn('check(exported == allowed)', build)
        self.assertIn('"com.example.erp.app.MainActivity" to ""', build)
        readme = (NATIVE / 'README.md').read_text(encoding='utf-8')
        self.assertIn('### Permissions in the release', readme)
        self.assertIn('check(asked == reasons)', build)
        self.assertIn('elements("uses-permission-sdk-23")', build)
        # RC8: every PendingIntent immutable (the app's and the face part's code), but two (P384's is below): the one the phone's geofencing must
        # fill in (P288): explicit, to the app's own receiver that is not open to other apps.
        fence = 'FenceWatch.kt'
        for path in (APP / 'kotlin').rglob('*.kt'):
            text = path.read_text(encoding='utf-8')
            if path.name == fence:
                self.assertEqual(text.count('FLAG_MUTABLE'), 1)
                self.assertIn('private const val FLAGS = PendingIntent.FLAG_MUTABLE or PendingIntent.FLAG_UPDATE_CURRENT', text)
                self.assertIn('PendingIntent.getBroadcast(context, 0, Intent(context, FenceReceiver::class.java).setAction(ACTION), FLAGS)', text)
                self.assertIn('<receiver android:name=".fence.FenceReceiver" android:exported="false">', (APP / 'AndroidManifest.xml').read_text(encoding='utf-8'))
                continue
            # P384: Android's installer adds its answer to the update's receiver, named by class and closed to other apps.
            if path.name == 'AppUpdate.kt':
                self.assertEqual(text.count('FLAG_MUTABLE'), 1)
                self.assertIn('context, 0, Intent(context, UpdateReceiver::class.java),\n            PendingIntent.FLAG_UPDATE_CURRENT or (if (Build.VERSION.SDK_INT >= 31) PendingIntent.FLAG_MUTABLE else 0),', text)
                self.assertIn('<receiver android:name=".UpdateReceiver" android:exported="false">', (APP / 'AndroidManifest.xml').read_text(encoding='utf-8'))
                continue
            self.assertNotIn('FLAG_MUTABLE', text, path.name)
            for call in re.findall(r'PendingIntent\.get\w+\([^\n]*', text):
                self.assertTrue(call.rstrip(')').endswith('FLAGS'), call)
        self.assertIn('private const val FLAGS = PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT', (KOTLIN / 'AlertCenter.kt').read_text(encoding='utf-8'))
        # RC6 (trust anchors are b39's): no cleartext, no user-added certificates; RC7 no backup.
        security = (APP / 'res/xml/network_security.xml').read_text(encoding='utf-8')
        self.assertNotIn('src="user"', security)
        self.assertNotIn('cleartextTrafficPermitted="true"', security)
        manifest = (APP / 'AndroidManifest.xml').read_text(encoding='utf-8')
        self.assertIn('android:usesCleartextTraffic="false"', manifest)
        self.assertIn('android:allowBackup="false"', manifest)
        self.assertNotIn('android:debuggable', manifest)

    def test_automatic_recovery_reads_and_asks_only(self):
        # b42: one watcher (the platform's callback, validated networks), passes only while the app is unlocked, and a
        # pass never sends a write, a decision or a signature: it reads, asks `request_status` and looks for the place.
        auto = (KOTLIN / 'AutoRecover.kt').read_text(encoding='utf-8')
        self.assertIn('registerDefaultNetworkCallback(callback)', auto)
        self.assertIn('NetworkCapabilities.NET_CAPABILITY_VALIDATED', auto)
        self.assertIn('ConnectionWatch(this) { Session.isOpen }', (KOTLIN / 'MainActivity.kt').read_text(encoding='utf-8'))
        for word in ('save(', '.sign(', 'decide(', 'confirm(', 'Saver(', 'writer'):
            self.assertNotIn(word, auto)
        rule = (NATIVE / 'core/src/main/kotlin/com/example/erp/core/Recovery.kt').read_text(encoding='utf-8')
        self.assertIn('if (!open || now < at) return false', rule)
        self.assertIn('RequestProgress.NOT_RECEIVED -> LostNext.PERSON', rule)
        self.assertIn('fun auto(why: Why): Boolean = why == Why.NO_CONNECTION || why == Why.SERVER_FAILED', rule)
        build = (NATIVE / 'gradle/libs.versions.toml')
        if build.exists():
            self.assertNotIn('connectivity', build.read_text(encoding='utf-8').lower())

    def test_automatic_tries_are_spread_and_follow_slow_down(self):
        # b56: the app's own waits are spread (SecureRandom), a tap never; a 429 or 503 with Retry-After holds that call
        # (read in HttpTransport after the answer, never sent while held); a "slow down" never drops unsent work.
        spread = (NATIVE / 'core/src/main/kotlin/com/example/erp/core/Spread.kt').read_text(encoding='utf-8')
        self.assertIn('SecureRandom()::nextDouble', spread)
        self.assertIn('const val CAP_MS = 30 * 60_000L', spread)
        self.assertIn('const val MIN_MS = 1_000L', spread)
        self.assertIn('if (status != 429 && status != 503) return', spread)
        http = (KOTLIN / 'HttpTransport.kt').read_text(encoding='utf-8')
        self.assertIn('if (wrapped && slowDown.held(method)) return Reply.Answer(429)', http)
        self.assertIn('if (wrapped) slowDown.note(method, status, connection.getHeaderField("Retry-After")', http)
        self.assertIn('Recovery(Spread.SHARED)', (KOTLIN / 'AutoRecover.kt').read_text(encoding='utf-8'))
        self.assertIn('later.postDelayed(sendLater, com.example.erp.core.Recovery.SETTLE_MS + Spread.SHARED.firstSend())', (KOTLIN / 'MainActivity.kt').read_text(encoding='utf-8'))
        outbox = (NATIVE / 'core/src/main/kotlin/com/example/erp/core/Outbox.kt').read_text(encoding='utf-8')
        self.assertIn('result.slowDown -> Settled.Keep(stop = true)', outbox)
        # opus B2: only a lasting code the server named clears an item; a codeless or unknown refusal keeps it.
        self.assertIn('!lasting(item.method, code, result.framed) -> Settled.Keep(stop = false, soon = false)', outbox)
        # b90 (Opus): except a team mark, whose rules are refused with a plain message and no code: final.
        # b90 (Opus): the hand-mark count for kept team marks is set at app start, not by a screen.
        self.assertIn('outbox.saved = phoneHandMarks(applicationContext)', (KOTLIN / 'MainActivity.kt').read_text(encoding='utf-8'))
        # C51, C52: Frappe HR's own leave refusals carry no code either: final, in its words.
        # b110 (Opus): only in Frappe's own frame (a 403 or 417 with `exc_type` or `_server_messages`), never a gateway's page.
        self.assertIn('if (code == null) return framed && (method == Attendance.SAVE_CAPTURE || method == MyHr.APPLY || method == MyHr.CANCEL)\n        if (code in PASSING) return false', outbox)
        # Review B1: an own online check-in or check-out goes before its minutes end, whatever a hold or park says (OB12).
        self.assertIn('if ((holdMs > 0 || item.id in parked) && lastCall != 0L && !past) {', (KOTLIN / 'OutboxStore.kt').read_text(encoding='utf-8'))
        self.assertIn('internal val APP_HOLDS = SlowDown(android.os.SystemClock::elapsedRealtime)', http)

    def test_sentences_use_plain_words(self):
        """b63 (MD, 8 Dec): a sentence a person reads never says server, sync, token, re-key, ERP or sign-in service."""
        forbidden = re.compile(r'\b(servers?|sync\w*|tokens?|re-?key\w*)\b|\bERP\b|sign-in service', re.I)
        literal = re.compile(r'"((?:[^"\\$]|\\.|\$\{[^}]*\}|\$\w+|\$)*)"')
        # Not read by a person: logs, programming checks, the reason inside a no-connection reply, the outbox table.
        not_shown = re.compile(r'Log\.\w\(|require\(|NoConnection\(|Fetched\.Lost\(|Route\("C|^\s*(//|\*|/\*)')
        # ponytail: security files left out of a words-only piece (b63 report lists their sentences); empty this set when changed.
        # b77: AppKey and KeyFlow done (3.48 a).
        later = {'AuthFlow.kt', 'Session.kt', 'HttpTransport.kt'}
        roots = [APP / 'kotlin', NATIVE / 'app/src/debug/kotlin', NATIVE / 'core/src/main/kotlin']
        found = []
        for path in sorted(p for r in roots for p in r.rglob('*.kt')):
            if path.name in later:
                continue
            for number, line in enumerate(path.read_text(encoding='utf-8').splitlines(), 1):
                if not_shown.search(line):
                    continue
                # The "Reading ..." lines are checked here too (b55 changed them; cleanup 3.48 b, b80).
                for m in literal.finditer(line):
                    words = re.sub(r'\$\{[^}]*\}|\$\w+', '', m.group(1))
                    if ' ' in words.strip() and forbidden.search(words):
                        found.append(f'{path.name}:{number}: {m.group(1)}')
        self.assertEqual([], found)
        # The words that replace them.
        self.assertIn('"The login service could not do it. Nothing was changed. Try again later."', (NATIVE / 'core/src/main/kotlin/com/example/erp/core/Presence.kt').read_text(encoding='utf-8'))
        self.assertIn('It counts only when the company system answers.', (KOTLIN / 'AttendanceScreen.kt').read_text(encoding='utf-8'))

    def test_lanes_and_the_busy_hold(self):
        # b58: every path-table row of Lanes.kt has its test; the reads' lanes are decided in the one place they all pass
        # (KeptCopies.around); the busy hold goes with every wipe; attendance and the outbox never pass a lane.
        lanes = (NATIVE / 'core/src/main/kotlin/com/example/erp/core/Lanes.kt').read_text(encoding='utf-8')
        rows = sorted(set(re.findall(r'^ \* \| (L\d+) ', lanes, re.M)), key=lambda r: int(r[1:]))
        self.assertEqual(rows, [f'L{n}' for n in range(1, 13)])
        tests = (NATIVE / 'core/src/test/kotlin/com/example/erp/core/LanesTest.kt').read_text(encoding='utf-8')
        for row in rows:
            self.assertRegex(tests, r'fun ' + row.lower() + r'_\w+\(', row)
        self.assertIn('const val READS = 2', lanes)
        self.assertIn('val HELD = Reply.Answer(429)', lanes)
        kept = (KOTLIN / 'KeptCopies.kt').read_text(encoding='utf-8')
        self.assertIn('val live = if (OfflineReads.inBackground) {', kept)
        self.assertIn('APP_LANES.clear()', kept)
        self.assertIn('KeptCopies.wipe(context)', (KOTLIN / 'Safe.kt').read_text(encoding='utf-8'))
        self.assertIn('APP_LANES.big({ outbox.sending })', (KOTLIN / 'Account.kt').read_text(encoding='utf-8'))
        # b80 (L11): Mail's repeat every minute takes a lane-3 place; its first read is the person's.
        mail = (KOTLIN / 'ServerMailScreen.kt').read_text(encoding='utf-8')
        self.assertIn('fun <T> lane(held: T, read: () -> T): T = if (auto) APP_LANES.slot({ held }) { if (current.gate() == MailGate.RUN) read() else held } else read()', mail)
        self.assertLess(mail.index('delay(minOf(MAIL_RECHECK_MS'), mail.index('auto = true'))
        for name in ('OutboxStore.kt', 'ServerAttendance.kt', 'HttpTransport.kt'):
            self.assertNotIn('Lanes', (KOTLIN / name).read_text(encoding='utf-8'), name)

    def test_team_marks_without_signal_are_sealed_wiped_and_every_x_row_has_a_test(self):
        core = NATIVE / 'core' / 'src'
        offline = (core / 'main' / 'kotlin' / 'com' / 'example' / 'erp' / 'core' / 'TeamOffline.kt').read_text(encoding='utf-8')
        rows = sorted(set(re.findall(r'^ \* \| (X\d+) ', offline, re.M)), key=lambda r: int(r[1:]))
        self.assertEqual(rows, [f'X{n}' for n in range(1, 33)])
        tests = ''.join(p.read_text(encoding='utf-8') for p in (NATIVE / 'core' / 'src' / 'test').rglob('*.kt'))
        tests += ''.join(p.read_text(encoding='utf-8') for p in (NATIVE / 'app' / 'src' / 'test').rglob('*.kt'))
        for row in rows:
            self.assertRegex(tests, r'fun ' + row.lower() + r'_\w+\(', row)
        marks = (KOTLIN.parent / 'face' / 'TeamMarks.kt').read_text(encoding='utf-8')
        # In the no-backup folder beside PhoneFaces' (a withdrawal keeps the unsent marks; sign-out, another person and a
        # key erase take them: B2), sealed with the data key, never readable locked.
        self.assertIn('File(context.applicationContext.noBackupFilesDir, DIR)', marks)
        faces = (KOTLIN.parent / 'face' / 'PhoneFaces.kt').read_text(encoding='utf-8')
        self.assertIn('if (files) TeamMarks.wipe(app)', faces)
        self.assertIn('override fun forget() = wipe(context)', marks)
        self.assertIn('Seal.seal(key, "$DIR/$name"', marks)
        self.assertIn('if (user == null || !Session.isOpen || !PhoneFaces.inTime(context)) return emptyList()', marks)
        self.assertNotIn('runCatching', marks)
        # The phone matches with the server's numbers only, never the trial's own.
        self.assertNotIn('MATCH_AURA', offline)
        # P310: the server's limits, never looser than before (core FaceNumbers), as the rest of the face engine.
        self.assertIn('top.second >= FaceNumbers.matchLine(limits)', offline)
        self.assertIn('>= FaceNumbers.matchMargin(limits)', offline)
        self.assertIn('s >= FaceNumbers.resemblesFloor(limits)', offline)
        # Phase 2: one queue for the app: each mark is an outbox item (C12) holding only its capture's ID; the bytes
        # stay sealed in their own folder. The sender and the last sync are registered by the Account (once); a
        # withdrawal of the faces never drops the marks (B2: no onWipe hook).
        self.assertIn('val next = item(mark, limitDays * TeamOffline.DAY)', marks)
        self.assertIn('store.keep(next)', marks)
        self.assertIn('mapOf(CAPTURE to mark.captureId)', marks)
        account = (KOTLIN / 'Account.kt').read_text(encoding='utf-8')
        self.assertIn('TeamOffline.SYNC to com.example.erp.face.TeamMarks.Sender(app)', account)
        self.assertIn('if (teamLastSync !in com.example.erp.face.PhoneFaces.beforeRoleWipe)', account)
        self.assertNotIn('PhoneFaces.onWipe', account)
        # Simple words (MD, 8 Dec): the team-mark sentences never say "server" or "sync".
        code = [line for line in offline.split('object TeamOffline')[1].splitlines() if not line.strip().startswith(('*', '/'))]
        said = [t for line in code for t in re.findall(r'"([^"]*)"', line)]
        for text in said:
            if ' ' in text:
                self.assertNotIn('server', text.lower(), text)

    def test_crash_reports_freezes_and_native_crashes_are_the_phones_own_record_only(self):
        # b73: ANR and native crashes from Android 11's exit record (no crash library), one report kept, the record
        # read only before a signed-in person's start answer sends, and nothing from before a sign-out.
        crashes = (KOTLIN / 'Crashes.kt').read_text(encoding='utf-8')
        self.assertIn('getHistoricalProcessExitReasons(context.packageName, 0, 0)', crashes)
        self.assertIn('if (Build.VERSION.SDK_INT < 30) return', crashes)
        self.assertIn('setProcessStateSummary(', crashes)
        self.assertIn('        try {\n            readExits(context)\n        } catch (e: Exception) {', crashes)
        self.assertIn('val gone = report.delete() || !report.exists() // P323: false when a kept report could not be deleted\n        val newest = if (Build.VERSION.SDK_INT >= 30) ends(context)?.maxOfOrNull { it.timestamp } else null\n        seen(context, maxOf(now, newest ?: now))', crashes)
        self.assertIn('head(it, CrashReport.TRACE_BYTES)', crashes)
        self.assertIn('context.noBackupFilesDir, SEEN', crashes)
        rule = (NATIVE / 'core/src/main/kotlin/com/example/erp/core/CrashReport.kt').read_text(encoding='utf-8')
        rows = sorted(set(re.findall(r'^ \* \| (C\d+) ', rule, re.M)), key=lambda r: int(r[1:]))
        self.assertEqual(rows, [f'C{n}' for n in range(1, 14)])
        tests = (NATIVE / 'core/src/test/kotlin/com/example/erp/core/CrashReportTest.kt').read_text(encoding='utf-8')
        tests += (NATIVE / 'app/src/test/kotlin/com/example/erp/app/CrashesTest.kt').read_text(encoding='utf-8')
        for row in ['C11', 'C12', 'C13', 'C14', 'C15', 'C16', 'C17']:
            self.assertRegex(tests, r'fun ' + row.lower() + r'_\w+\(', row)
        # The screen is a fixed code name from the frame's own enums, never text from the screen.
        self.assertIn('val screenCode = tool?.let { "MORE.${it.name}" } ?: place.name', (KOTLIN / 'AppFrame.kt').read_text(encoding='utf-8'))

    def test_a_tasks_proof_photo_stays_on_the_phone_sealed_and_never_in_the_clear(self):
        # 2.63a: the proof camera is a secure screen, takes the photo in memory only (never a file or the gallery), and
        # the photo never goes into state that is saved beside the app; it is kept only by the sealed outbox.
        camera = (KOTLIN / 'ProofCamera.kt').read_text(encoding='utf-8')
        self.assertIn('securePolicy = SecureFlagPolicy.SecureOn', camera)
        self.assertIn('OnImageCapturedCallback', camera)
        self.assertNotRegex(camera, r'OutputFileOptions|MediaStore|File\(|SharedPreferences')
        screen = (KOTLIN / 'TasksScreen.kt').read_text(encoding='utf-8')
        self.assertIn('var photo by remember(task.name, action)', screen)
        self.assertNotRegex(screen, r'photo by rememberSaveable')
        # The photo is never written out in full in a request's key or a log line: its fingerprint stands for it.
        tasks = (NATIVE / 'core/src/main/kotlin/com/example/erp/core/Tasks.kt').read_text(encoding='utf-8')
        self.assertIn('photo=${photo?.let(Tasks::fingerprint)}', tasks)
        # Second review of a2b1354a: a waiting photo is its own sealed file in the no-backup folder, never inside the
        # outbox's one value; it goes with every wipe of the safe and of the outbox.
        photos = (KOTLIN / 'ProofPhotos.kt').read_text(encoding='utf-8')
        self.assertIn('noBackupFilesDir', photos)
        self.assertIn('Session.withKey { Seal.seal(it, "$DIR/$name"', photos)
        self.assertNotIn('copyOf', photos)
        self.assertIn('UUID.randomUUID()', photos)
        self.assertIn('ProofPhotos.wipe(context)', (KOTLIN / 'Safe.kt').read_text(encoding='utf-8'))
        outbox = (KOTLIN / 'OutboxStore.kt').read_text(encoding='utf-8')
        self.assertIn('ProofPhotos.wipe(app)', outbox)
        self.assertIn('val name = ProofPhotos.put(app, photo) ?: return false', outbox)
        # Only a task step's photo goes to its own file: an own check-in's selfie stays as it was (re-check of b4cf45cb).
        self.assertIn('val photo = item.args[PHOTO]?.takeIf { item.method == Tasks.ACT } ?: return change', outbox)

    def test_b69_lost_own_check_in_resend_and_mail_sound_follow_the_server(self):
        # OUT-2: the passes run the outbox while a lost own check-in waits; the outbox asks before it resends (I4).
        self.assertIn('ResendLost(outbox, ::sendWaiting)', (KOTLIN / 'MainActivity.kt').read_text(encoding='utf-8'))
        box = (KOTLIN / 'OutboxStore.kt').read_text(encoding='utf-8')
        self.assertIn('AutoRecover(outbox.waiting.any { (it.online || SignedDecision.late(it)) && !Outbox.onlinePast(it, outbox.phoneClock()) }, send)', box)
        self.assertIn('NextStep.SEND_AGAIN_UNCHANGED -> Unit', box)
        # P149: mail sounds only for the server's `sound: normal`; a `read` is cleared only by its `what`, never by a guess.
        alerts = (NATIVE / 'core/src/main/kotlin/com/example/erp/core/Alerts.kt').read_text(encoding='utf-8')
        self.assertIn('if (data["sound"] == "normal" && count > state.mails) Strength.ALERT else Strength.QUIET', alerts)
        self.assertIn('"read", "read-chat" -> when (if (kind == "read-chat") "chat" else data["what"])', alerts)
        # 2.62a: the old clock-offset step is gone.
        self.assertNotIn('clock-offset', (KOTLIN / 'Account.kt').read_text(encoding='utf-8'))

    def test_b64_security_smalls_names_out_of_logs_voice_sealed_deep_replies_and_no_task_affinity(self):
        # S3: no worker name, ID, token or server value is put into the phone's log. A log line never takes these
        # values, and a JSON error (its message holds the text it read) is logged by its kind only.
        face = NATIVE / 'app/src/main/kotlin/com/example/erp/face'
        sources = list((NATIVE / 'app/src/main/kotlin').rglob('*.kt')) + list((NATIVE / 'core/src/main/kotlin').rglob('*.kt'))
        for path in sources:
            for line in path.read_text(encoding='utf-8').splitlines():
                if re.search(r'\bLog\.[vdiwe]\(|println\(', line):
                    self.assertNotRegex(line, r'\$\{?(token|label|text|employee|title|fields|reply|body|name\(|person|sayAs|spoken)\b', f'{path.name}: {line.strip()}')
        kokoro = (face / 'Kokoro.kt').read_text(encoding='utf-8')
        self.assertIn('word(s) not in the dictionary, left out")', kokoro)
        self.assertNotIn('no sounds for: $text', kokoro)
        phone = (face / 'PhoneFaces.kt').read_text(encoding='utf-8')
        self.assertNotRegex(phone, r'JSONException\) \{\s*Log\.e\([^\n]*, e\)')
        # L2: a kept sentence (it can say a name) is sealed with the data key, never written in the clear, and goes
        # with the face data at every wipe; the version moved so the clear ones of before are emptied.
        self.assertIn('Seal.seal(it, SEAL + file.name, plain)', kokoro)
        self.assertIn('Seal.open(it, SEAL + file.name, sealed)', kokoro)
        self.assertNotIn('o.write(ByteBuffer', kokoro)
        self.assertNotRegex(kokoro, r'const val VERSION = "5\.1[23]"')
        self.assertIn('Kokoro.wipeMade(context)', (face / 'FaceStore.kt').read_text(encoding='utf-8'))
        # The file names are keyed (no plain hash of a name's sounds), and a sentence made during a wipe is not kept.
        self.assertIn('Mac.getInstance("HmacSHA256")', kokoro)
        self.assertNotIn('MessageDigest', kokoro)
        self.assertIn('if (token != madeWipes || !part.renameTo(file)) part.delete()', kokoro)
        self.assertLess(kokoro.index('emptyOld(made)'), kokoro.index('OrtEnvironment.getEnvironment()'))
        self.assertIn('a last-sync hook failed (${e.cause?.javaClass?.simpleName})', phone)
        # L3: a sign-in step's answer nested too deep is an unreadable answer, not a crash.
        hop = (KOTLIN / 'HttpTransport.kt').read_text(encoding='utf-8').split('fun hop(')[1].split('override fun call(')[0]
        self.assertIn('JsonDepth.tooDeep(text)', hop)
        self.assertIn('catch (e: StackOverflowError)', hop)  # Opus S1: what JsonDepth cannot see (single quotes, comments)
        self.assertIn('} catch (e: StackOverflowError) {', (face / 'FaceFiles.kt').read_text(encoding='utf-8').split('fun jsonOf(')[1])
        self.assertIn('FacePhone.hkdf(dataKey, ByteArray(0), NAME_KEY.toByteArray(), 32)', kokoro)
        transport = (KOTLIN / 'HttpTransport.kt').read_text(encoding='utf-8')
        self.assertIn('val json = if (com.example.erp.core.JsonDepth.tooDeep(text)) null else', transport.split('fun answer(')[1])
        self.assertIn('fun jsonOf(text: String): Any? = if (com.example.erp.core.JsonDepth.tooDeep(text)) null', (face / 'FaceFiles.kt').read_text(encoding='utf-8'))
        # L4: the exported main screen has no task affinity (task hijacking), as the ring page.
        manifest = (APP / 'AndroidManifest.xml').read_text(encoding='utf-8')
        main = manifest.split('android:name=".MainActivity"')[1].split('>')[0]
        self.assertIn('android:launchMode="singleTask"', main)
        self.assertIn('android:taskAffinity=""', main)

    def test_background_sending_keeps_to_its_own_safe_and_calls(self):
        # BG-1 (owner, 6 Dec; the owner's contract 4aec240c266b): a second key without a fingerprint, the platform's job
        # scheduler (no new library), the send-only token alone, and only the calls the token takes.
        safe = (KOTLIN / 'SendSafe.kt').read_text(encoding='utf-8')
        self.assertIn('.setUserAuthenticationRequired(false)', safe)
        self.assertIn('.setUnlockedDeviceRequired(false)', safe)
        self.assertIn('ChipKey.preferStrongBox(strongBox)', safe)
        self.assertIn('Seal.seal(it, name, value.toByteArray())', safe)
        self.assertIn('private val NAMES = setOf(ITEMS, CLOCK, TOKEN, ANSWERS, FENCE_PLAN, FENCE_EVENTS)', safe)
        self.assertIn('SendSafe.putItem(context, item.id, itemText(item.copy(what = "")))', safe)
        self.assertIn('dir(context).deleteRecursively()', safe)
        for banned in ('Account.TOKENS', 'erp-tokens', 'Session.open', 'Safe(', 'NotificationCompat'):
            self.assertNotIn(banned, safe)
        job = (KOTLIN / 'SendJob.kt').read_text(encoding='utf-8')
        for banned in ('putExtra', 'setExtras', 'setTransientExtras', 'Session.open', 'Notification', 'callAs(', 'bootstrap'):
            self.assertNotIn(banned, job)
        self.assertIn('http.callWithSendToken(token, method, args, trackingId, read = method == Requests.STATUS || method == com.example.erp.core.Approvals.WAITING, go = go)', job)
        self.assertIn('NetworkCapabilities.NET_CAPABILITY_VALIDATED', job)
        manifest = (APP / 'AndroidManifest.xml').read_text(encoding='utf-8')
        self.assertRegex(manifest, r'android:name="\.SendJob"\s+android:directBootAware="false"\s+android:exported="false"\s+android:permission="android.permission.BIND_JOB_SERVICE"')
        self.assertNotIn('androidx.work', (NATIVE / 'app/build.gradle.kts').read_text(encoding='utf-8'))
        http = (KOTLIN / 'HttpTransport.kt').read_text(encoding='utf-8')
        self.assertIn('require(bearer == null || sendToken == null) { "the send token goes alone" }', http)
        # Every wipe takes the second safe; the server's ending takes only the token.
        lock = (KOTLIN / 'PhoneLock.kt').read_text(encoding='utf-8')
        self.assertEqual(lock.count('SendSafe.wipe(app)'), 3)
        account = (KOTLIN / 'Account.kt').read_text(encoding='utf-8')
        self.assertEqual(account.count('SendSafe.wipe(app)'), 2)
        # B4: every ending, a sign-out for safety too, takes the whole second safe.
        # P319: `outboxStays` keeps only the reminder of the decisions the outbox keeps; the safe goes just the same.
        self.assertIn('SendSafe.wipe(app, outboxStays = true)', account[account.index('private fun ended('):account.index('private fun mark(')])
        main = ''.join(f.read_text(encoding='utf-8') for f in NATIVE.glob('*/src/main/**/*.kt'))
        self.assertEqual(main.count('outboxStays = true'), 2)
        safe = (KOTLIN / 'SendSafe.kt').read_text(encoding='utf-8')
        self.assertIn('if (!outboxStays) DecisionReminder.cancel(context)', safe)
        self.assertEqual(re.sub(r'(?s)/\*\*.*?\*/', '', safe).count('outboxStays'), 2)
        rules = (NATIVE / 'core/src/main/kotlin/com/example/erp/core/BackgroundSend.kt').read_text(encoding='utf-8')
        self.assertIn('private val OWN_STEPS = setOf("start", "wait", "done")', rules)
        # The open app asks for the token only on its own sign-in, and ends it at sign-out with its header alone.
        self.assertIn('if (door is Door.In && Session.isOpen) SendJob.issue(app, me, transport)', account)
        self.assertIn('http.callWithSendToken(it.token, com.example.erp.core.BackgroundSend.REVOKE, emptyMap(), id())', account)
        self.assertIn('private val UNSIGNED = setOf("signed", "signature", LATE_SIGNED, LATE_SIGNATURE, "photo")', rules)

    def test_the_self_update_comes_only_from_the_own_server_and_is_checked_before_android_gets_it(self):
        # P384: the fixed path on the one server, no token, no redirect; every check before the installer's session.
        transport = (KOTLIN / 'HttpTransport.kt').read_text(encoding='utf-8')
        release = transport[transport.index('open fun release('):transport.index('One picture the server answers as an image')]
        self.assertIn('open(root.resolve(SelfUpdate.PATH), verb = "GET")', release)
        self.assertIn('connection.requestMethod = "GET"', release)
        # PN25: no other call of the app names a method to the private network's hold, so none but this one can pass it.
        named = [path.name for path in KOTLIN.parent.rglob('*.kt') for _ in re.findall(r'\bverb = "', path.read_text(encoding='utf-8'))]
        self.assertEqual(named, ['HttpTransport.kt'])
        self.assertEqual(transport.count('PrivateNetwork.publicFile('), 1)
        self.assertIn('connection.instanceFollowRedirects = false', release)
        for never in ('Authorization', 'X-App-Version', 'X-Request-ID', 'token('):
            self.assertNotIn(never, release)
        update = (KOTLIN / 'AppUpdate.kt').read_text(encoding='utf-8')
        steps = update[update.index('private fun steps('):update.index('private fun fetch(')]
        order = [steps.index(part) for part in ('SelfUpdate.problem(sum(), offer, phone.installed(app)) { phone.read(app, file) }', 'phone.stage(app, file)', 'if (given != offer.sha256)', 'phone.commit(app, id)')]
        self.assertEqual(order, sorted(order))
        self.assertEqual(update.count('phone.commit('), 1)
        self.assertIn('File(context.applicationContext.noBackupFilesDir, DIR)', update)
        self.assertIn('setAppPackageName(app.packageName)', update)
        # Never handed to another app, never in shared storage; the receiver is closed to other apps.
        for never in ('ACTION_INSTALL_PACKAGE', 'ACTION_VIEW', 'FileProvider', 'getExternal'):
            self.assertNotIn(never, update)
        # What goes on by itself never opens a page or a window: those come only after a tap.
        card = (KOTLIN / 'UpdateCard.kt').read_text(encoding='utf-8')
        self.assertNotIn('open(', card[card.index('fun goOn()'):card.index('companion object')])
        self.assertNotIn('startActivity', card)
        self.assertIn('{ check(AppUpdate.wipe(app)) }', (KOTLIN / 'Account.kt').read_text(encoding='utf-8').split('private fun wipe(): Boolean {')[1].split('\n    }\n')[0])
        self.assertIn('<receiver android:name=".UpdateReceiver" android:exported="false">', (APP / 'AndroidManifest.xml').read_text(encoding='utf-8'))

    def test_hr_is_offered_the_cancel_on_this_repositorys_own_server(self):
        # P24: a known contract that the list leaves out hides "Approved days" without a word, so a renewal must add itself.
        server = (ROOT / 'erpnext_drive_integrations/custom_hr/contract.py').read_text(encoding='utf-8')
        now = re.search(r"^FINGERPRINT = '([0-9a-f]{12})'", server, re.M)[1]
        days = (NATIVE / 'core/src/main/kotlin/com/example/erp/core/ApprovedDays.kt').read_text(encoding='utf-8')
        self.assertIn(f'"{now}"', re.search(r'val CONTRACTS = setOf\((.*?)\)', days, re.S)[1])

    def test_no_picture_looks_like_a_button_or_a_sensor(self):
        # P386 (MD and owner, 24 December 2026): people tapped a large fingerprint drawing instead of the button. A picture
        # that is not a button is 48 dp at most, a fingerprint stands only small beside words, and no page sends the
        # finger to a sensor before Android's own box is open.
        sentences = []
        for path in sorted(KOTLIN.parent.rglob('*.kt')):
            for line in path.read_text(encoding='utf-8').splitlines():
                for size in re.findall(r'\bIcon\(.*?\bsize\((\d+)\.dp\)', line):
                    self.assertLessEqual(int(size), 24 if 'ic_fingerprint' in line else 48, f'{path.name}: {line.strip()}')
                if re.search(r'"[^"]*[Tt]ouch the (fingerprint )?sensor', line):
                    sentences.append(path.name)
        # AppKey's one stands inside Android's box.
        self.assertEqual(sentences, ['AppKey.kt'])
        welcome = (KOTLIN / 'WelcomeScreen.kt').read_text(encoding='utf-8')
        self.assertNotIn('FingerprintMark', welcome)
        self.assertNotIn('KeyMark', welcome)
        self.assertEqual(re.findall(r'PageMark\(R\.drawable\.(\w+)', welcome), ['ic_key'] * 5)
        # "No key was made" names the button of the page it stands on: the access request's own, and the invitation's.
        activity = (KOTLIN / 'MainActivity.kt').read_text(encoding='utf-8')
        self.assertIn('confirm(what: String, done: (Boolean, String?) -> Unit) = withLockKey(SignupDesk.notMade(CONFIRM_AND_SEND))', activity)
        self.assertEqual(activity.count('withLockKey(SignupDesk.NOT_MADE)'), 1)
        self.assertEqual(welcome.count('MainButton("Make my key"'), 2, 'the steps name this button')
        self.assertEqual(welcome.count('MainButton("Open with fingerprint"'), 1)


if __name__ == '__main__':
    unittest.main(verbosity=2)
