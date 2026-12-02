"""mobile-native module: the native Android app stays neutral and keeps its safety rules.

The Kotlin code has its own unit tests (`gradle checkAll` in mobile-native). These checks run without Android
tools, so every contributor and the repository check see at once when a protection is removed.
"""
from pathlib import Path
import re
import unittest

ROOT = Path(__file__).resolve().parents[1]
NATIVE = ROOT / 'mobile-native'
APP = NATIVE / 'app/src/main'
KOTLIN = APP / 'kotlin/com/example/erp/app'


class MobileNativeTests(unittest.TestCase):
    def test_app_identity_is_neutral_and_set_privately(self):
        build = (NATIVE / 'app/build.gradle.kts').read_text(encoding='utf-8')
        self.assertIn('providers.gradleProperty("erpAppId").getOrElse("com.example.erp.next")', build)
        self.assertIn('minSdk = 28', build)
        self.assertEqual((APP / 'res/values/strings.xml').read_text(encoding='utf-8').count('>ERP<'), 1)

    def test_the_icon_is_our_own_neutral_mark_in_the_accent_colour(self):
        manifest = (APP / 'AndroidManifest.xml').read_text(encoding='utf-8')
        self.assertIn('android:icon="@mipmap/ic_launcher"', manifest)
        icon = (APP / 'res/mipmap-anydpi/ic_launcher.xml').read_text(encoding='utf-8')
        for layer in ('<background android:drawable="@color/icon_ground"', '<foreground ', '<monochrome '):
            self.assertIn(layer, icon)
        themes = (APP / 'res/values/themes.xml').read_text(encoding='utf-8')
        palette = (NATIVE / 'core/src/main/kotlin/com/example/erp/core/Palette.kt').read_text(encoding='utf-8')
        self.assertIn('<color name="icon_ground">#0B4F9E</color>', themes)
        self.assertIn('0x0B4F9E', palette, 'the icon ground is the accent of the day look')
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
        self.assertIn('if (!BuildConfig.DEBUG) window.setFlags(WindowManager.LayoutParams.FLAG_SECURE, WindowManager.LayoutParams.FLAG_SECURE)', (KOTLIN / 'MainActivity.kt').read_text(encoding='utf-8'))

    def test_only_the_permissions_the_app_uses(self):
        manifest = (APP / 'AndroidManifest.xml').read_text(encoding='utf-8')
        self.assertEqual(re.findall(r'uses-permission android:name="android\.permission\.(\w+)"', manifest), ['INTERNET', 'POST_NOTIFICATIONS', 'USE_FULL_SCREEN_INTENT', 'SYSTEM_ALERT_WINDOW', 'RECEIVE_BOOT_COMPLETED', 'USE_BIOMETRIC', 'ACCESS_FINE_LOCATION', 'ACCESS_COARSE_LOCATION'])
        self.assertNotIn('android.permission.CAMERA', manifest, 'the photo is taken by the camera app')
        self.assertEqual(manifest.count('android:exported="true"'), 1, 'only the launcher screen is open to other apps')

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
        # Only More is finished; the others exist in test builds only until their real screens do.
        self.assertEqual(re.findall(r'^    ([A-Z]+)\([^\n]*testOnly = true[,)]', block, re.M), ['COCKPIT', 'TASKS', 'INBOX', 'CHAT'])
        self.assertNotIn('ComingScreen', frame)
        # The app opens on the first place this build shows: Cockpit, the first of the bar. A stored or asked-for
        # place that this build does not show falls back to the same first one.
        self.assertIn('var chosen by rememberSaveable { mutableStateOf(places.first()) }', frame)
        self.assertIn('val place = chosen.takeIf { it in places } ?: places.first()', frame)
        # Everything behind More has a screen. Mail and HR live there, under "Work".
        tool_block = frame.split('enum class Tool')[1].split('\n}')[0]
        tools = re.findall(r'^    ([A-Z]+)\("', tool_block, re.M)
        self.assertEqual(tools, ['ATTENDANCE', 'TEAM', 'MAIL', 'HR', 'ALERTS', 'DISPLAY', 'PHONE', 'TRACE', 'DELEGATION', 'WELCOME', 'SETTINGS'])
        # Attendance is real: a real build shows it only while someone is signed in, a test build the stand-in otherwise.
        self.assertEqual(re.findall(r'^    ([A-Z]+)\([^\n]*needsServer = true[,)]', tool_block, re.M), ['ATTENDANCE', 'TEAM'])
        self.assertIn('if (server != null) ServerAttendanceScreen(server, sign', frame)
        self.assertIn('if (server != null) ServerTeamScreen(server, sign', frame)
        # What runs against a stand-in is in test builds only: Mail, HR, Delegation, Welcome and the Settings preview.
        test_tools = re.findall(r'^    ([A-Z]+)\([^\n]*testOnly = true[,)]', tool_block, re.M)
        self.assertEqual(test_tools, ['MAIL', 'HR', 'DELEGATION', 'WELCOME', 'SETTINGS'])
        # More's three groups; the "Test builds only" group holds nothing a real build shows.
        self.assertIn('enum class Group(val title: String) { WORK("Work"), APP("This phone and the app"), TEST("Test builds only") }', frame)
        groups = dict(re.findall(r'^    ([A-Z]+)\([^\n]*Group\.([A-Z]+)', tool_block, re.M))
        self.assertEqual(groups, {'ATTENDANCE': 'WORK', 'TEAM': 'WORK', 'MAIL': 'WORK', 'HR': 'WORK', 'ALERTS': 'APP', 'DISPLAY': 'APP', 'PHONE': 'APP', 'TRACE': 'APP',
                                  'DELEGATION': 'TEST', 'WELCOME': 'TEST', 'SETTINGS': 'TEST'})
        for tool, group in groups.items():
            if group == 'TEST':
                self.assertIn(tool, test_tools)
        # Mail and HR bring their own way back, so they are drawn before the others; every other tool has its branch.
        self.assertIn('if (tool == Tool.MAIL) {\n        mail { onTool(null) }', frame)
        self.assertIn('mail = { leave -> MailPreviewScreen(', frame)
        self.assertIn('if (tool == Tool.HR) {\n        HrPreviewScreen(', frame)
        self.assertIn('if (tool == Tool.ATTENDANCE) {', frame)
        self.assertIn('if (tool == Tool.TEAM) {', frame)
        for tool in tools:
            if tool not in ('MAIL', 'HR', 'ATTENDANCE', 'TEAM'):
                self.assertRegex(frame, rf'Tool\.{tool} -> \w+Screen\(')
        # A module the server switches off only hides; every module name is one the settings know, and More has none,
        # so it always stays.
        settings = (NATIVE / 'core/src/main/kotlin/com/example/erp/core/AppSettings.kt').read_text(encoding='utf-8')
        known = re.findall(r'"(\w+)"', settings.split('val MODULE_NAMES = listOf(')[1].split(')')[0])
        modules = dict(re.findall(r'^    ([A-Z]+)\([^\n]*module = "(\w+)"', block + tool_block, re.M))
        self.assertEqual(modules, {'COCKPIT': 'cockpit', 'TASKS': 'tasks', 'INBOX': 'inbox', 'CHAT': 'chat', 'ATTENDANCE': 'hr', 'TEAM': 'hr', 'MAIL': 'mail', 'HR': 'hr'})
        self.assertLessEqual(set(modules.values()), set(known))
        self.assertIn('MORE("More", "More", R.drawable.ic_more),', block)

    def test_tasks_hr_and_the_settings_preview_are_stand_ins_for_test_builds_only(self):
        frame = (KOTLIN / 'AppFrame.kt').read_text(encoding='utf-8')
        self.assertRegex(frame, r'TASKS\("Tasks", "Tasks", R\.drawable\.ic_tasks, testOnly = true, module = "tasks"\)')
        self.assertRegex(frame, r'HR\("HR", "[^"]+", R\.drawable\.ic_person, Group\.WORK, testOnly = true, module = "hr"\)')
        self.assertRegex(frame, r'SETTINGS\("Settings preview", "[^"]+", R\.drawable\.ic_display, Group\.TEST, testOnly = true\)')
        # The stand-ins keep everything in memory: no storage, no network, no safe.
        for name in ('TasksPreview.kt', 'SettingsPreview.kt'):
            self.assertNotRegex((KOTLIN / name).read_text(encoding='utf-8'), r'Safe|SharedPreferences|HttpTransport|Saver|File\(', name)
        # HR's stand-in sends through the real calling layer, but only to its own pretend server.
        hr = (KOTLIN / 'HrPreview.kt').read_text(encoding='utf-8')
        self.assertNotRegex(hr, r'Safe|SharedPreferences|HttpTransport|File\(')
        self.assertEqual(re.findall(r'\bSaver\(([^\n]*)\) \}', hr), ['Tracer(), standInServer(signal)'])
        # A changed setting is one the rules allow (within its limits), and only the test-only preview changes any.
        settings = (NATIVE / 'core/src/main/kotlin/com/example/erp/core/AppSettings.kt').read_text(encoding='utf-8')
        self.assertIn('setting.read(value)?.let { AppSettings(values + (setting.key to it), sources + (setting.key to SettingSource.THIS_PHONE)) }', settings)
        self.assertIn('class AppSettings private constructor(', settings)
        self.assertEqual(frame.count('onSettings = changeSettings'), 1)
        self.assertIn('Tool.SETTINGS -> SettingsPreviewScreen(settings, state.settingProblems, onSettings)', frame)

    def test_no_made_up_count_reaches_a_real_build(self):
        frame = (KOTLIN / 'AppFrame.kt').read_text(encoding='utf-8')
        counts = frame.split('val counts = remember {')[1].split('\n    }')[0]
        # A real build starts with no numbers at all; the stand-ins' numbers come only after that question.
        self.assertLess(counts.index('if (!state.testBuild) mutableStateMapOf()'), counts.index('else mutableStateMapOf('))
        # Every made-up number in the frame is behind the test-build question.
        made_up = [line.strip() for line in frame.splitlines() if re.search(r'standIn\w+\(', line) and not line.strip().startswith(('//', '*'))]
        self.assertEqual(len(made_up), 2)
        self.assertTrue(made_up[0].startswith('else mutableStateMapOf('), made_up[0])
        self.assertIn('{ if (state.testBuild) counts[Place.TASKS] = standInTasksWaiting(', made_up[1])
        # Any other number comes from a screen that only a test build shows.
        for place, owner in (('TASKS', 'TasksPreviewScreen('), ('INBOX', 'InboxPreviewScreen('), ('CHAT', 'ChatPreviewScreen('), ('MORE', 'MailPreviewScreen(')):
            lines = [line for line in frame.splitlines() if f'onCount = {{ counts[Place.{place}] = it }}' in line]
            self.assertEqual(len(lines), 1, place)
            self.assertIn(owner, lines[0])
        self.assertEqual(len(re.findall(r'counts\[Place\.\w+\] = ', frame)), 5)

    def test_approvals_stay_signed_whatever_the_settings_say(self):
        # Two settings may switch the fingerprint off: for a person's own request (B33) and for small task steps (B50).
        settings = (NATIVE / 'core/src/main/kotlin/com/example/erp/core/AppSettings.kt').read_text(encoding='utf-8')
        self.assertEqual(sorted(set(re.findall(r'YesNo\("(\w*fingerprint\w*)"', settings))), ['own_request_fingerprint', 'tasks_small_step_fingerprint'])
        kotlin = {p.name: p.read_text(encoding='utf-8') for p in KOTLIN.glob('*.kt')}
        readers = sorted(name for name, text in kotlin.items() if re.search(r'ownRequestFingerprint|tasksSmallStepFingerprint|OWN_REQUEST_FINGERPRINT|TASKS_SMALL_STEP_FINGERPRINT', text))
        self.assertEqual(readers, ['AttendanceScreen.kt', 'HrScreen.kt', 'TasksScreen.kt'])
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
        signed = tasks.split('fun signed(what: String, small: Boolean, go: () -> Unit) {')[1].split('\n    }\n')[0]
        self.assertLess(signed.index('if (!signs(small)) return go()'), signed.index('actions.sign(what) { signed, why -> busy = false; if (signed) go() else trouble = why }'))
        # A second tap while the fingerprint is asked asks nothing more.
        self.assertLess(signed.index('if (busy) return'), signed.index('if (!signs(small)) return go()'))
        self.assertEqual(tasks.count('actions.sign('), 1)
        self.assertIn('val forMe = { new: NewTask -> me.user.isNotEmpty() && new.responsible != null && new.responsible == me.user }', tasks)
        self.assertIn('private val SMALL_STEPS = setOf(TaskAction.START, TaskAction.WAIT)', tasks)
        self.assertIn('val smallStep = { target: TeamTask, step: TaskAction -> step in SMALL_STEPS && me.user.isNotEmpty() && target.responsible != null && target.responsible == me.user }', tasks)
        self.assertEqual(re.findall(r'small = ([^)]+\))', tasks), ['smallStep(target, chosen)', 'forMe(new)'])
        # The kinds of small step are named in that one rule only, and what a button says is what will happen.
        self.assertEqual(tasks.count('SMALL_STEPS'), 2)
        self.assertEqual(re.findall(r'\bsigns\((\w+\([^)]*\))\)', tasks), ['smallStep(task, chosen)', 'forMe(unanswered)', 'forMe(it)'])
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
        self.assertIn('AlertCenter.asked(this, intent)?.let { goItem = it }', main)
        self.assertNotIn('getStringExtra(AlertCenter.OPEN_ITEM)', main)
        self.assertIn('if (intent.getStringExtra(OPEN_TOKEN) != token(context)) return null', (KOTLIN / 'AlertCenter.kt').read_text(encoding='utf-8'))
        self.assertLess(again.index('if (signed) {'), again.index('onDelegateAll(choice.to, choice.until)'))
        # What a person chooses or types stays in memory only.
        self.assertNotIn('rememberSaveable', more)
        self.assertNotRegex(more, r'Safe|SharedPreferences|HttpTransport|Saver|File\(')

    def test_an_attendance_sheet_is_signed_once_and_a_rejected_worker_needs_a_reason(self):
        rules = (NATIVE / 'core/src/main/kotlin/com/example/erp/core/Review.kt').read_text(encoding='utf-8')
        self.assertIn('rejected.filterKeys { it in mine }.values.all { !it.isNullOrBlank() }', rules)
        screen = (KOTLIN / 'InboxScreen.kt').read_text(encoding='utf-8')
        review = screen.split('fun review(target: Item, approve: List<String>, reject: Map<String, String>) {')[1].split('\n    }\n')[0]
        # Nothing is sent before the fingerprint matched, and the question carries both numbers.
        self.assertLess(review.index('actions.sign(Reviews.question(target, approve.size, reject.size))'), review.index('if (signed) {'))
        self.assertLess(review.index('if (signed) {'), review.index('actions.review('))
        self.assertEqual(screen.count('actions.review('), 1)
        part = (KOTLIN / 'ReviewScreen.kt').read_text(encoding='utf-8')
        # The button is there only when every rejected worker has a reason and, if anything is approved, the person looked.
        self.assertLess(part.index('closely -> Notice('), part.index('MainButton(Reviews.words(item, 0, mine.size)'))
        self.assertLess(part.index('!Reviews.ready(item, marked) ->'), part.index('else -> MainButton(Reviews.words(item, approve, reject)'))
        self.assertLess(part.index('approve > 0 && !seen -> Unit'), part.index('else -> MainButton(Reviews.words(item, approve, reject)'))
        self.assertNotIn('rememberSaveable', part)

    def test_every_destination_in_the_frame_has_a_screen(self):
        main = (KOTLIN / 'AppFrame.kt').read_text(encoding='utf-8')
        places = re.findall(r'^\s+([A-Z_]+)\("', main.split('enum class Place')[1].split('}')[0], re.M)
        self.assertTrue(places)
        for place in places:
            self.assertRegex(main, rf'Place\.{place} -> \w+Screen\(', f'{place} has no screen')

    def test_the_welcome_stand_in_stays_out_of_the_real_app(self):
        frame = (KOTLIN / 'AppFrame.kt').read_text(encoding='utf-8')
        self.assertRegex(frame, r'WELCOME\("Welcome preview", "[^"]+", R\.drawable\.ic_key, Group\.TEST, testOnly = true\)')
        # A test-only place or tool needs a test build; the modules setting can only take away, never add.
        self.assertIn('Place.entries.filter { (!it.testOnly || state.testBuild) && (it.module == null || it.module in settings.modules) }', frame)
        self.assertIn('(!it.testOnly || state.testBuild) && (it.module == null || it.module in settings.modules) && (!it.needsServer || state.testBuild || state.attendance != null)', frame)
        self.assertEqual(frame.count('.entries.filter {'), 2)
        # The first screen is decided in the rules module, never by the person, and a key on the phone wins.
        rules = (NATIVE / 'core/src/main/kotlin/com/example/erp/core/Welcome.kt').read_text(encoding='utf-8')
        self.assertIn('key == KeyState.PRESENT -> Welcome.Unlock', rules.split('fun welcomeFor(')[1].split('\n')[1])
        # Every button of a Welcome screen needs its action: none has a default.
        screen = (KOTLIN / 'WelcomeScreen.kt').read_text(encoding='utf-8')
        actions = screen.split('class WelcomeActions(')[1].split(')\n')[0]
        self.assertEqual(actions.count('() -> Unit,'), 9)
        self.assertNotIn('= {', actions)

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
        self.assertEqual(re.findall(r'Whole\("(\w+)"[^\n]*toNearestLimit = true\)', settings), ['lock_away_minutes', 'lock_misses', 'offline_lock_hours'])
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
        self.assertEqual(writers, ['Account.kt', 'AlertCenter.kt', 'MainActivity.kt', 'PhoneLock.kt', 'Safe.kt'])
        # What sign-in keeps unsealed is who is signed in and the three lock numbers, which the door needs before
        # the fingerprint. The tokens and the server's start answer go only through the safe.
        account = kotlin['Account.kt']
        self.assertEqual(re.findall(r'put(?:String|Int|Long|Boolean|StringSet)\((\w+),', account), ['USER', 'AWAY', 'MISSES', 'OFFLINE'])
        self.assertEqual(sorted(set(re.findall(r'safe\.put\((\w+),', account))), ['START', 'TOKENS'])
        self.assertNotRegex(account, r'prefs\.[^\n]*(TOKENS|START|access|refresh)')
        # What the alerts remember unsealed are two sets of short fingerprints, nothing else.
        # Fingerprints of what waits and of chats with something unread, and two plain counts: nothing readable.
        self.assertEqual(sorted(set(re.findall(r'put\w+\("(\w+)"', kotlin['AlertCenter.kt']))), ['chats', 'deciding', 'mails', 'notices', 'rejected'])
        self.assertEqual(re.findall(r'getSharedPreferences\("(\w+)"', kotlin['MainActivity.kt']), ['display'])
        seal = (NATIVE / 'core/src/main/kotlin/com/example/erp/core/Seal.kt').read_text(encoding='utf-8')
        self.assertIn('"AES/GCM/NoPadding"', seal)
        self.assertIn('SecureRandom().nextBytes(it)', seal)
        self.assertEqual(seal.count('cipher.updateAAD(name.toByteArray())'), 2)

    def test_the_chat_stand_in_stays_out_of_the_real_app_and_sends_nothing(self):
        frame = (KOTLIN / 'AppFrame.kt').read_text(encoding='utf-8')
        self.assertRegex(frame, r'CHAT\("Chat", "Chat", R\.drawable\.ic_chat, testOnly = true, module = "chat"\)')
        # The stand-in keeps everything in memory: no storage, no network, no safe.
        preview = (KOTLIN / 'ChatPreview.kt').read_text(encoding='utf-8')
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
        self.assertRegex(frame, r'MAIL\("Mail", "[^"]+", R\.drawable\.ic_mail, Group\.WORK, testOnly = true, module = "mail"\)')
        self.assertNotIn('MAIL', frame.split('enum class Place')[1].split('\n}')[0])
        preview = (KOTLIN / 'MailPreview.kt').read_text(encoding='utf-8')
        self.assertNotRegex(preview, r'Safe|SharedPreferences|HttpTransport|Saver|File\(|UriHandler|Intent')
        screen = (KOTLIN / 'MailScreen.kt').read_text(encoding='utf-8')
        # A link is opened only from the question that shows its real host, and nowhere else.
        self.assertEqual(screen.count('onOpenLink(link)'), 1)
        asked = screen.split('if (asked == link && host != null) {')[1].split('\n            }')[0]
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
        saving = [line.strip() for line in screen.split('val save = actions.save.takeIf { saveAttachments }')[1].split('\n')[1:3]]
        self.assertEqual(saving, ['if (save == null) Notice(StatusKind.INFO, "Attachments open here, inside the app. Saving to the phone is switched off.")',
                                  'else OutlineButton("Save to the phone", { save(file) })'])
        self.assertEqual(screen.count('actions.save'), 1)
        # The only one who gives that action is the test-only stand-in, and it saves nothing.
        kotlin = {p.name: p.read_text(encoding='utf-8') for p in KOTLIN.glob('*.kt')}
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
        preview = (KOTLIN / 'TodayPreview.kt').read_text(encoding='utf-8')
        self.assertNotRegex(preview, r'Safe|SharedPreferences|HttpTransport|Saver|File\(')
        frame = (KOTLIN / 'AppFrame.kt').read_text(encoding='utf-8')
        # Today's stand-in is what Cockpit shows until sign-in exists.
        self.assertRegex(frame, r'COCKPIT\("Cockpit", "Cockpit", R\.drawable\.ic_cockpit, testOnly = true, module = "cockpit"\)')
        screen = (KOTLIN / 'TodayScreen.kt').read_text(encoding='utf-8')
        # A card is a button only when it has somewhere to lead.
        self.assertIn('onClick = if (lead != null) ({ onOpen(lead) }) else null', screen)
        # And its place must be one this build shows: a card for a module that is off is no button.
        self.assertIn('val lead = card.lead?.takeIf { it in open }', screen)
        self.assertIn('val leads = setOfNotNull(Lead.INBOX.takeIf { Place.INBOX in places }, Lead.CHAT.takeIf { Place.CHAT in places }, Lead.MAIL.takeIf { Tool.MAIL in tools })', frame)
        self.assertIn('Place.COCKPIT -> TodayPreviewScreen(open = leads, onOpen = {', frame)
        self.assertIn('TodayScreen(day.who, shown, now, onOpen, onRefresh = { retried = true }, open = open)', preview)

    def test_a_decision_needs_the_fingerprint_and_inbox_is_a_stand_in(self):
        frame = (KOTLIN / 'AppFrame.kt').read_text(encoding='utf-8')
        self.assertRegex(frame, r'INBOX\("Inbox", "Inbox", R\.drawable\.ic_inbox, testOnly = true, module = "inbox"\)')
        # The frame cannot be built without the fingerprint question: it has no default.
        self.assertIn('    sign: (what: String, done: (Boolean, String?) -> Unit) -> Unit,', frame)
        self.assertIn('    alertActions: AlertActions,', frame)
        main = (KOTLIN / 'MainActivity.kt').read_text(encoding='utf-8')
        self.assertIn('sign = ::sign,', main)
        self.assertIn('lock.confirm(this, what)', main)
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
        preview = (KOTLIN / 'InboxPreview.kt').read_text(encoding='utf-8')
        self.assertNotRegex(preview, r'Safe|SharedPreferences|HttpTransport|Saver|File\(')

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
        remind = 'Alerts.remindShort(SettingsInUse.now.remindHours)'
        self.assertEqual(re.findall(r'\.addAction\(0, ("[\w ]+"|[\w.]+\([\w.]*\)), (\w+)\(', center),
                         [('"Stop"', 'tap'), ('"Open"', 'open'), ('"Approve"', 'open'), ('"Reject"', 'open'), (remind, 'tap'), ('"Open"', 'open'), (remind, 'tap')])
        self.assertEqual(center.count('.addAction('), 7)
        # The reminder's button is the rules' own sentence with the set hours: "Remind in 2 hours" by default.
        self.assertIn('fun remindShort(hours: Int = AppSettings.DEFAULTS.remindHours): String = "Remind in ${hours(hours)}"', rules)
        self.assertIn('private fun hours(n: Int) = if (n == 1) "1 hour" else "$n hours"', rules)
        # The reminder's hours are a setting (2 by default, never outside 1 to 24; minutes in test builds). It has no
        # chooser, and asks for nothing exact.
        self.assertIn('fun remindMs(hours: Int = SettingsInUse.now.remindHours): Long = if (BuildConfig.DEBUG) hours * 60_000L else hours * 60 * 60_000L', center)
        settings = (NATIVE / 'core/src/main/kotlin/com/example/erp/core/AppSettings.kt').read_text(encoding='utf-8')
        self.assertIn('Whole("remind_hours", "B47", "\\"Remind me later\\" for approvals", 2, 1, 24, "hours")', settings)
        self.assertIn('override fun read(raw: Any): Int? = whole(raw)?.takeIf { it in min..max }?.toInt()', settings)
        self.assertEqual(re.findall(r'remindMs\(([^)]*)\)', center.split('fun remindMs(')[1]), ['', ''])
        self.assertNotRegex(center, r'setExact|setAlarmClock|SCHEDULE_EXACT_ALARM')
        self.assertIn('.setFullScreenIntent(page, true)', center)
        # "Over other apps" is used for one thing: opening the app's own full page for a ringing alert, where the
        # person allowed it and the phone is in use. No window is ever drawn over another app.
        self.assertIn('if (page && onTop(context) == true && inUse(context) && pageDue(context)) runCatching { context.startActivity(page(context, alert)) }', center)
        self.assertEqual(center.count('context.startActivity('), 1)
        for name, text in ((p.name, p.read_text(encoding='utf-8')) for p in KOTLIN.glob('*.kt')):
            self.assertNotRegex(text, r'TYPE_APPLICATION_OVERLAY|TYPE_SYSTEM_ALERT|WindowManager\)?\.addView|\.addView\(', name)
        # While the app is open and unlocked nothing is put over it, and the list entry makes no sound.
        self.assertIn('val inside = inApp?.takeIf { Session.isOpen }', center)
        self.assertIn('manager.notify(alert.slot.id, entry(context, alert).setSilent(true).build())', center)
        # Looking at a place removes that place's alert only; approvals go by a decision alone.
        frame_text = (KOTLIN / 'AppFrame.kt').read_text(encoding='utf-8')
        self.assertEqual(sorted(re.findall(r'alertActions\.seen\("(\w+)"\)', frame_text)), ['chat', 'mail', 'notice'])
        self.assertIn('.setTimeoutAfter(RING_MS)', center)
        # The ringing kind never asks to get past the phone's silent mode.
        self.assertNotRegex(center, r'setBypassDnd|IMPORTANCE_MAX|USAGE_ALARM')
        ring = (KOTLIN / 'RingActivity.kt').read_text(encoding='utf-8')
        # Nothing is done on the lock screen: the page knows no lock, no safe, no signing and no decision.
        self.assertNotRegex(ring, r'actions\.|Decision|PhoneLock|Safe|Session|\.confirm\(|sign\(')
        self.assertIn('startActivity(AlertCenter.openApp(this, slot, item, start))', ring)
        self.assertIn('AlertCenter.receive(this, message.data)', center)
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
        self.assertIn('Lead.MAIL.name -> { goTo = Place.MORE; goTool = Tool.MAIL }', main)
        self.assertEqual(sorted(set(re.findall(r'goTo = (Place\.\w+|null)', main))), ['Place.CHAT', 'Place.INBOX', 'Place.MORE', 'null'])
        self.assertEqual(sorted(set(re.findall(r'goTool = (Tool\.\w+|null)', main))), ['Tool.MAIL', 'null'])
        self.assertIn('place == Place.MORE && tool == Tool.MAIL -> alertActions.seen("mail")', frame)
        # Google's messaging only: no analytics, no settings file, no build plug-in; its values are set privately.
        build = (NATIVE / 'app/build.gradle.kts').read_text(encoding='utf-8') + (NATIVE / 'build.gradle.kts').read_text(encoding='utf-8')
        self.assertIn('implementation("com.google.firebase:firebase-messaging:26.0.2")', build)
        self.assertNotRegex(build, r'google-services|firebase-analytics|firebase-crashlytics|firebase-bom')
        self.assertIn('"ALERTS_APP" to "erpAlertsApp"', build)
        self.assertNotIn('erpAlerts', (NATIVE / 'gradle.properties').read_text(encoding='utf-8'))
        self.assertFalse((NATIVE / 'app/google-services.json').exists() and 'google-services.json' not in (NATIVE / '.gitignore').read_text(encoding='utf-8'))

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
        self.assertIn('#0F141A', night, 'no white flash at start in night mode')
        palette = (NATIVE / 'core/src/main/kotlin/com/example/erp/core/Palette.kt').read_text(encoding='utf-8')
        self.assertIn('0x0F141A', palette, 'the start colour is the page colour of the dark look')

    def test_text_sizes_scale_with_the_phone(self):
        theme = (KOTLIN / 'Theme.kt').read_text(encoding='utf-8')
        self.assertNotRegex(theme, r'fontSize = [^,]*\.dp', 'text sizes are in sp so they follow the font size set on the phone')
        sizes = [int(n) for n in re.findall(r'fontSize = \((\d+) \+ more\)\.sp', theme)]
        self.assertTrue(sizes and min(sizes) >= 15, 'no text smaller than 15')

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
        self.assertEqual(manifest.count('android:autoVerify='), 1)
        self.assertEqual(re.findall(r'<data android:(\w+)="([^"]+)"', link), [('scheme', 'https'), ('host', '${appLinkHost}'), ('path', '${appLinkPath}')])
        self.assertEqual(re.findall(r'android:scheme="(\w+)"', manifest), ['https'])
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
        self.assertLess(use.index('Earlier.DIFFERENT_PERSON'), use.index('wipe()'))
        self.assertLess(use.index('wipe()'), use.index('putString(USER, who)'))
        # Every call carries the token; a refusal is one renewal away from signed out, and never a loop.
        self.assertIn('account.config.ready -> account.transport', main)
        transport = account.split('val transport = Transport {')[1].split('\n    }\n')[0]
        self.assertEqual(transport.count('http.callAs('), 2)
        self.assertEqual(transport.count('renew(first, mine)'), 1)
        # A call is never sent again once another sign-in began (owner's review, 30 Nov).
        self.assertLess(transport.index('if (generation != mine) return reply'), transport.rindex('http.callAs('))
        self.assertIn('if (again is Reply.Answer && again.status == 401) ended(mine)', transport)
        self.assertIn('synchronized(renewing)', account)
        # Sign-out wipes before the server is asked, and the wipe is the whole list.
        out = account.split('fun signOut(')[1].split('\n    }\n')[0]
        self.assertLess(out.index('wipe()'), out.index('http.'))
        wipe = account.split('private fun wipe() {')[1].split('\n    }\n')[0]
        for gone in ('attempt = null', 'fresh = null', 'freshStart = null', 'lock.forget()', 'prefs.edit(commit = true) { clear() }',
                     'tracer.clear()', 'forgetHrDraft()', 'forgetTaskDraft()', 'SettingsInUse.now = AppSettings.parse(base).settings'):
            self.assertIn(gone, wipe)
        forget = kotlin['PhoneLock.kt'].split('fun forget() {')[1].split('\n    }\n')[0]
        for gone in ('store().deleteEntry(ALIAS)', 'Safe.wipe(app)', 'Session.lock()', 'prefs.edit(commit = true) { clear() }', 'AlertCenter.clear(app)'):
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
        self.assertIn('"The server has a problem right now.', saver)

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
        self.assertNotIn('networkSecurityConfig', manifest)
        # The server's address is set privately, never here.
        build = (NATIVE / 'app/build.gradle.kts').read_text(encoding='utf-8')
        self.assertIn('providers.gradleProperty("erpServer").getOrElse("")', build)
        self.assertNotIn('erpServer', (NATIVE / 'gradle.properties').read_text(encoding='utf-8'))

    def test_reports_leave_values_out_by_default(self):
        trace = (NATIVE / 'core/src/main/kotlin/com/example/erp/core/Trace.kt').read_text(encoding='utf-8')
        self.assertIn('fun report(withValues: Boolean = false)', trace)
        self.assertIn('if (withValues && mark.detail != null)', trace)

    def test_versions_and_checksums_are_pinned(self):
        text = (NATIVE / 'build.gradle.kts').read_text(encoding='utf-8') + (NATIVE / 'app/build.gradle.kts').read_text(encoding='utf-8')
        for line in re.findall(r'(?:implementation|testImplementation)\("([^"]+)"\)', text):
            if line.startswith('androidx.compose.') and ':compose-bom:' not in line:
                continue  # versions come from the pinned Compose list
            self.assertRegex(line, r':\d+(\.\d+)+$', f'{line} has no exact version')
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


if __name__ == '__main__':
    unittest.main(verbosity=2)
