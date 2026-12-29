package com.example.erp.app

import androidx.activity.compose.BackHandler
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.WindowInsets
import androidx.compose.foundation.layout.isImeVisible
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.SideEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateListOf
import androidx.compose.runtime.mutableStateMapOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.unit.dp
import com.example.erp.core.AppSettings
import com.example.erp.core.Chat
import com.example.erp.core.ChatThread
import com.example.erp.core.DayWords
import com.example.erp.core.Format
import com.example.erp.core.Message
import com.example.erp.core.NewTask
import com.example.erp.core.Room
import com.example.erp.core.RoomKind
import com.example.erp.core.RoomRead
import com.example.erp.core.SendResult
import com.example.erp.core.Space
import com.example.erp.core.TaskResult
import com.example.erp.core.Tasks
import java.time.LocalDate
import java.time.LocalDateTime
import java.util.UUID

/** Every tap in chat that changes something. All are required: no button without somewhere to lead. */
class ChatActions(
    /** A thread was opened: its messages count as read. Also told with a room's ID: older messages are read if some are missing (P406). */
    val opened: (threadId: String) -> Unit,
    /**
     * Sends into a thread, or starts a new one when [threadId] is null. [clientId] is the phone's ID of this message,
     * the same on every try ("Try again" too), so a server that checks it takes one message once.
     */
    val send: (roomId: String, threadId: String?, text: String, clientId: String) -> SendResult,
    /** Removes the person's own message that the server did not take. */
    val delete: (clientId: String) -> Unit,
    /** Asks for the fingerprint, showing what is signed; [done] gets true only after a real match. */
    val sign: (what: String, done: (signed: Boolean, trouble: String?) -> Unit) -> Unit,
    /**
     * #169 `add` from a message (managers only): the task carries the room and the message (`chat_room`,
     * `chat_event`), so the server checks the person, makes one task per message and links it back. A retry after a
     * lost answer sends exactly the same task with the same request ID.
     */
    val makeTask: (task: NewTask) -> TaskResult,
    val newId: () -> String = { UUID.randomUUID().toString() },
    /**
     * Opens the one-to-one chat with a colleague (the server finds or makes it) and gives its room, or null when it
     * could not. Only used when one-to-one chats are on (B36); without it there is no "New chat with a colleague".
     */
    val startDirect: ((user: String) -> String?)? = null,
)

/**
 * "Make a task", per message, held outside the chat screens by whoever shows them (like Tasks' [TaskDraft]), so
 * leaving the page, the conversation or Chat keeps it. Who and by when as chosen; a task sent without an answer is
 * locked as sent: it can only be tried again (the same task, the same request ID) or discarded, so one ID never goes
 * with two contents; a new ID is made only for a new send after the server answered. And the messages a task was
 * made from: the server makes one task per message, so they offer no second one. In memory only.
 */
class ChatTaskDrafts {
    data class Draft(val who: String? = null, val due: LocalDate? = null, val unanswered: NewTask? = null)

    private val drafts = mutableStateMapOf<String, Draft>()
    private val made = mutableStateListOf<String>()

    fun of(messageId: String): Draft = drafts[messageId] ?: Draft()

    fun edit(messageId: String, change: (Draft) -> Draft) {
        drafts[messageId] = change(of(messageId))
    }

    /** No answer: it may exist on the server already. */
    fun lost(messageId: String, sent: NewTask) = edit(messageId) { it.copy(unanswered = sent) }

    /** The server answered without making it: who and when stay, the next send is a new request. */
    fun refused(messageId: String) = edit(messageId) { it.copy(unanswered = null) }

    /** Discarded by the person: dropped from this phone only. */
    fun discard(messageId: String) {
        drafts.remove(messageId)
    }

    fun saved(messageId: String) {
        drafts.remove(messageId)
        made += messageId
    }

    fun made(messageId: String): Boolean = messageId in made
}

/** A room the person may read and not write in, in one sentence (walk F14). */
const val ONLY_THE_COMPANY = "Only the company posts in this room."

/** The one line that company chat is not private (owner, 29 November 2026). */
const val CHAT_NOT_PRIVATE = "Company chat is not private: the company keeps every message and can read it."

/**
 * Chat: spaces, then the rooms of a space, then the conversations (threads) of a room, then one conversation.
 * Phone: one at a time. Tablet (wide): the lists on the left, the conversation on the right. Spaces, rooms and who
 * is in them are the server's; the app makes none. [people] are those the server says a task may be given to
 * (user to name); [colleagues] those a one-to-one chat may be started with. How long a conversation stays open, who may
 * make a task, the pinned rooms and the order of spaces follow [settings] (B36-B40). [drafts] holds "Make a task"
 * per message, so leaving Chat keeps it.
 */
@Composable
fun ChatScreen(
    spaces: List<Space>, now: LocalDateTime, online: Boolean, manager: Boolean, people: Map<String, String>, actions: ChatActions, asked: String? = null, onOpened: () -> Unit = {},
    settings: AppSettings = AppSettings.DEFAULTS, colleagues: Map<String, String> = emptyMap(), drafts: ChatTaskDrafts = remember { ChatTaskDrafts() },
) {
    val shown = Chat.shown(spaces, settings.chatOwnSiteFirst)
    val hours = settings.chatArchiveHours
    // "Make a task" leads into Tasks, so it needs the tasks module on (B43) as well as its own setting (B40).
    val makeTask = if ("tasks" in settings.modules) settings.chatMakeTask else "nobody"
    var spaceId by rememberSaveable { mutableStateOf<String?>(null) }
    var roomId by rememberSaveable { mutableStateOf<String?>(null) }
    var threadId by rememberSaveable { mutableStateOf<String?>(null) }
    var writingNew by rememberSaveable { mutableStateOf(false) }
    var taskFor by rememberSaveable { mutableStateOf<String?>(null) }
    var taskNote by remember { mutableStateOf<String?>(null) }
    var choosing by rememberSaveable { mutableStateOf(false) }
    var goRoom by remember { mutableStateOf<String?>(null) }
    // The room was opened from the list's pinned rooms or an alert, not from its space: Back returns to the list (walk F14).
    var fromList by rememberSaveable { mutableStateOf(false) }
    val direct = actions.startDirect.takeIf { settings.chatOneToOne }
    val space = shown.firstOrNull { it.id == spaceId }
    val room = space?.rooms?.firstOrNull { it.id == roomId }
    // P406: the library may drop an open conversation from the room's list for a while: it stays open, with what is typed.
    val last = remember(threadId) { arrayOfNulls<ChatThread>(1) }
    val thread = room?.let { r -> r.threads.firstOrNull { it.id == threadId }?.also { last[0] = it } ?: last[0]?.let { stillOpen(r, it) } }
    // A message a task was made from offers no second one: the server makes one task per message.
    val mayTask = { message: Message -> Chat.mayMakeTask(manager, message, makeTask) && !drafts.made(message.id) }
    val task = thread?.messages?.firstOrNull { it.id == taskFor && mayTask(it) }

    val toRoom: () -> Unit = { threadId = null; writingNew = false; taskFor = null; taskNote = null }
    // P406: a conversation that was shown and is gone (deleted, the room read to its start without it, the room left) is
    // forgotten, so a list that restarts later does not bring its old copy back. One not shown yet (the app restored, a
    // message just sent) may still arrive; one under the phone's own ID never comes back from a copy ([stillOpen]).
    if (thread == null && last[0]?.let { it.messages.first().clientId == null } == true) SideEffect(toRoom)
    val toList: () -> Unit = { toRoom(); roomId = null; spaceId = null; choosing = false; fromList = false }
    val toSpace: () -> Unit = { if (fromList) toList() else { toRoom(); roomId = null } }
    val openThread: (String) -> Unit = { id -> toRoom(); threadId = id; actions.opened(id) }
    val back: () -> Unit = {
        when {
            task != null -> taskFor = null
            thread != null || (writingNew && room != null) -> toRoom()
            room != null -> toSpace()
            else -> toList()
        }
    }
    BackHandler(enabled = space != null || choosing) { back() }

    // P406: every way into a room (list, pinned, alert, restored) passes here.
    LaunchedEffect(room?.id) { room?.let { actions.opened(it.id) } }
    // And "tries again by itself": the signal back, the app in front again, then the recovery's growing waits.
    val unread = shown.flatMap { it.rooms }.flatMap { r -> listOfNotNull(r.id.takeIf { r.read == RoomRead.NOT_YET }) + r.failed }
    AutoRecover(unread.isNotEmpty()) { for (id in unread) actions.opened(id) }
    // An alert for one room leads to that room; a room that is not there leaves the list as it is.
    LaunchedEffect(asked) {
        if (asked != null) {
            shown.firstOrNull { s -> s.rooms.any { it.id == asked } }?.let { toList(); spaceId = it.id; roomId = asked; fromList = true }
            onOpened()
        }
    }
    // A one-to-one chat that was just opened appears among the rooms; then it is shown.
    LaunchedEffect(goRoom, shown) {
        val wanted = goRoom ?: return@LaunchedEffect
        shown.firstOrNull { s -> s.rooms.any { it.id == wanted } }?.let { toList(); spaceId = it.id; roomId = wanted; goRoom = null; fromList = true }
    }

    BoxWithConstraints(Modifier.fillMaxSize()) {
        val wide = maxWidth >= 840.dp
        val list: @Composable (Modifier) -> Unit = { modifier ->
            when {
                space != null && room != null -> ThreadList(
                    space.name, room, online, settings.chatKeepDays, now, hours, thread?.id, modifier, onBack = toSpace,
                    onNew = if (Chat.mayWrite(room)) ({ toRoom(); writingNew = true }) else null,
                    onOpen = openThread,
                )
                space != null -> RoomList(space, online, settings.chatKeepDays, now, modifier, onBack = toList) { toSpace(); roomId = it }
                choosing && direct != null -> ColleagueList(colleagues, taskNote, modifier, onBack = toList) { user ->
                    val id = direct(user)
                    if (id == null) taskNote = "The chat could not be opened. Try again." else { choosing = false; taskNote = null; goRoom = id }
                }
                else -> SpaceList(
                    shown, Chat.pinned(shown, settings.chatPinAnnouncements, settings.chatPinnedRooms), online, settings.chatKeepDays, now, modifier,
                    onDirect = if (direct != null) ({ taskNote = null; choosing = true }) else null,
                    onRoom = { s, r -> toList(); spaceId = s; roomId = r; fromList = true },
                ) { spaceId = it }
            }
        }
        val hasDetail = room != null && (task != null || thread != null || writingNew)
        // On a tablet the list on the left has the one Back; the right side adds none of its own.
        val detail = @Composable {
            if (room != null) {
                when {
                    task != null -> TaskPage(room.id, task, people, now, online, actions, drafts, onBack = if (wide) null else ({ taskFor = null }), onCancel = { taskFor = null }) { taskNote = it; taskFor = null }
                    thread != null -> ThreadView(room, thread, now, hours, mayTask, drafts::made, taskNote, actions, onBack = if (wide) null else toRoom, onTask = { taskFor = it })
                    writingNew -> NewThread(room, actions.newId, onBack = if (wide) null else toRoom) { text, clientId ->
                        actions.send(room.id, null, text, clientId).also { result -> Chat.threadOf(result)?.let(openThread) }
                    }
                }
            }
        }
        when {
            wide -> Row(Modifier.fillMaxSize().padding(Look.Gap), horizontalArrangement = Arrangement.spacedBy(Look.Gap)) {
                list(Modifier.weight(1f))
                Column(Modifier.weight(1.4f)) {
                    if (hasDetail) detail()
                    else Text("Choose a conversation on the left.", style = MaterialTheme.typography.bodyLarge, color = Look.Muted)
                }
            }
            hasDetail -> Column(Modifier.fillMaxSize().padding(Look.Gap)) { detail() }
            else -> list(Modifier.fillMaxSize().padding(Look.Gap))
        }
    }
}

private fun unreadPill(count: Int) = if (count > 0) StatusKind.INFO to "$count new" else null

private fun quiet(hours: Int) = if (hours == 1) "1 hour" else "$hours hours"

@Composable
private fun Heading(text: String) = Text(text, style = MaterialTheme.typography.headlineMedium, color = Look.Ink)

@Composable
private fun Muted(text: String) = Text(text, style = MaterialTheme.typography.bodyMedium, color = Look.Muted)

@Composable
private fun NoSignal(keepDays: Int) =
    Notice(StatusKind.NONE, "No connection. You can read the last ${if (keepDays == 1) "day" else "$keepDays days"} and write; your messages are sent when you are back online.")

/** P406: a room that shows nothing says why; "none yet" only once it was read to its start. */
const val ROOM_READING = "Reading."
const val ROOM_NOT_READ = "The conversations could not be read yet. The app tries again by itself."
const val ROOM_EMPTY = "No conversations yet."

private fun nothingShown(room: Room, online: Boolean) = when {
    room.read == RoomRead.WHOLE -> ROOM_EMPTY
    room.read == RoomRead.READING && online -> ROOM_READING
    else -> ROOM_NOT_READ
}

/**
 * P406: the open conversation [last] while the list of [room] does not have it: its own timeline once that has the first
 * message, until then what was last shown with it. Null (it closes, and what is typed goes): deleted, or neither the room,
 * read to its start, nor its own timeline has it. One the person just started has only the phone's own ID, which ends
 * when the server has it.
 */
private fun stillOpen(room: Room, last: ChatThread): ChatThread? {
    if (last.id in room.gone || last.messages.first().clientId != null) return null
    val now = room.open.firstOrNull { it.id == last.id }?.messages.orEmpty()
    if (now.any { it.id == last.id }) return last.copy(messages = now)
    if (room.read == RoomRead.WHOLE) return null
    if (now.isEmpty()) return last
    // The first message first (it is the title), then by time, the person's own unsent ones last; those of [last] are left out: sent meanwhile, they have a new ID.
    val both = (now + last.messages.filter { it.clientId == null }).distinctBy { it.id }
    return last.copy(messages = both.sortedWith(compareBy({ it.id != last.id }, { it.clientId != null }, { it.at })))
}

@Composable
private fun SpaceList(
    spaces: List<Space>, pinned: List<Pair<Space, Room>>, online: Boolean, keepDays: Int, now: LocalDateTime, modifier: Modifier,
    onDirect: (() -> Unit)?, onRoom: (space: String, room: String) -> Unit, onOpen: (String) -> Unit,
) {
    Column(modifier.verticalScroll(rememberScrollState()), verticalArrangement = Arrangement.spacedBy(12.dp)) {
        Heading("Chat")
        Muted(CHAT_NOT_PRIVATE)
        if (!online) NoSignal(keepDays)
        if (spaces.isEmpty()) Notice(StatusKind.INFO, "You are in no chat room yet. The company adds you to the rooms of your site and department.")
        if (onDirect != null) OutlineButton("New chat with a colleague", onDirect)
        if (pinned.isNotEmpty()) {
            Eyebrow("Pinned")
            for ((space, room) in pinned) RoomCard(room, online, now, pill = unreadPill(Chat.unread(room)), line = space.name) { onRoom(space.id, room.id) }
            Eyebrow("Spaces")
        }
        for (space in spaces) {
            val rooms = space.rooms.size
            RowCard(R.drawable.ic_chat, space.name, "$rooms ${if (rooms == 1) "room" else "rooms"}", pill = unreadPill(Chat.unread(space)), onClick = { onOpen(space.id) })
        }
    }
}

@Composable
private fun RoomList(space: Space, online: Boolean, keepDays: Int, now: LocalDateTime, modifier: Modifier, onBack: () -> Unit, onOpen: (String) -> Unit) {
    Column(modifier.verticalScroll(rememberScrollState()), verticalArrangement = Arrangement.spacedBy(12.dp)) {
        TopBar(onBack = onBack)
        Heading(space.name)
        if (!online) NoSignal(keepDays)
        for (room in space.rooms) {
            RoomCard(room, online, now, pill = unreadPill(Chat.unread(room))) { onOpen(room.id) }
        }
    }
}

@Composable
private fun RoomCard(room: Room, online: Boolean, now: LocalDateTime, pill: Pair<StatusKind, String>?, line: String? = null, onClick: () -> Unit) {
    val last = Chat.latest(room)?.let { Format.dateTime(it.at, now) + " · " + Chat.lastLine(it) } ?: nothingShown(room, online)
    RowCard(if (room.kind == RoomKind.ANNOUNCEMENTS) R.drawable.ic_bell else R.drawable.ic_chat, room.name, line?.let { "$it · $last" } ?: last, pill = pill, onClick = onClick)
}

/** One-to-one chats (B36): the colleagues the server offers; a tap opens the chat with that one. */
@Composable
private fun ColleagueList(colleagues: Map<String, String>, note: String?, modifier: Modifier, onBack: () -> Unit, onChoose: (String) -> Unit) {
    Column(modifier.verticalScroll(rememberScrollState()), verticalArrangement = Arrangement.spacedBy(12.dp)) {
        TopBar(onBack = onBack)
        Heading("New chat with a colleague")
        Muted(CHAT_NOT_PRIVATE)
        note?.let { Notice(StatusKind.WARN, it) }
        if (colleagues.isEmpty()) Notice(StatusKind.INFO, "There is nobody to start a chat with yet.")
        for ((user, name) in colleagues) RowCard(R.drawable.ic_person, name, "Opens your chat with $name.", onClick = { onChoose(user) })
    }
}

@Composable
private fun ThreadList(spaceName: String, room: Room, online: Boolean, keepDays: Int, now: LocalDateTime, hours: Int, selected: String?, modifier: Modifier, onBack: () -> Unit, onNew: (() -> Unit)?, onOpen: (String) -> Unit) {
    val (open, archived) = Chat.threads(room, now, hours)
    Column(modifier.verticalScroll(rememberScrollState()), verticalArrangement = Arrangement.spacedBy(12.dp)) {
        TopBar(onBack = onBack)
        Eyebrow(spaceName)
        Heading(room.name)
        if (!online) NoSignal(keepDays)
        if (onNew != null) MainButton("Start a new conversation", onNew)
        else Notice(StatusKind.NONE, ONLY_THE_COMPANY)
        if (open.isEmpty() && archived.isEmpty()) {
            val text = nothingShown(room, online)
            if (room.read == RoomRead.WHOLE) Muted(text) else Status(StatusKind.WAIT, text)
        }
        for (thread in open) ThreadCard(thread, now, thread.id == selected, archived = false) { onOpen(thread.id) }
        if (archived.isNotEmpty()) {
            Text("Archived", style = MaterialTheme.typography.titleMedium, color = Look.Ink)
            Muted("Quiet for ${quiet(hours)}. A new message brings a conversation back.")
            for (thread in archived) ThreadCard(thread, now, thread.id == selected, archived = true) { onOpen(thread.id) }
        }
    }
}

@Composable
private fun ThreadCard(thread: ChatThread, now: LocalDateTime, selected: Boolean, archived: Boolean, onClick: () -> Unit) {
    val pill = unreadPill(thread.unread) ?: if (archived) StatusKind.NONE to "Archived" else null
    RowCard(R.drawable.ic_chat, Chat.title(thread), Format.dateTime(thread.last.at, now) + " · " + Chat.lastLine(thread.last), pill = pill, selected = selected, onClick = onClick)
}

/**
 * The writing line. What is typed is in memory only, so it is never handed to the state Android keeps outside the
 * app. It is cleared only when the message was taken or waits for signal; refused, it stays with the reason. The
 * client ID belongs to the text: trying the same text again is the same message, changed text is a new one. A tap
 * sends what is typed now, never what the button showed: a second tap before the redraw finds the text gone (sent)
 * or the same text with the same ID (refused), and a tap while a send is on its way does nothing.
 */
@Composable
private fun Writing(key: String, label: String, newId: () -> String, onSend: (text: String, clientId: String) -> SendResult) {
    var draft by remember(key) { mutableStateOf("") }
    var clientId by remember(key) { mutableStateOf(newId()) }
    var refused by remember(key) { mutableStateOf<String?>(null) }
    var busy by remember(key) { mutableStateOf(false) }
    OutlinedTextField(
        draft,
        {
            val next = Chat.limited(it)
            if (next != draft) {
                draft = next
                clientId = newId()
                refused = null
            }
        },
        Modifier.fillMaxWidth(),
        label = { Text("Message") },
        textStyle = MaterialTheme.typography.bodyLarge,
        maxLines = 5,
        shape = RoundedCornerShape(Look.Corner),
    )
    if (draft.length >= Chat.MAX_LENGTH) Muted("A message holds ${Chat.MAX_LENGTH} characters at most. Send this one and go on in the next.")
    refused?.let { Status(StatusKind.BAD, "Not sent: $it", report = true) }
    // Always there, also with the keyboard open (walk F2); switched off while there is nothing to send.
    MainButton(label, send@{
        val text = Chat.cleaned(draft)
        if (busy || text == null) return@send
        busy = true
        val result = onSend(text, clientId)
        busy = false
        if (result is SendResult.NotSent) {
            refused = result.why
        } else {
            draft = ""
            refused = null
            clientId = newId()
        }
    }, enabled = !busy && Chat.cleaned(draft) != null)
}

@Composable
private fun NewThread(room: Room, newId: () -> String, onBack: (() -> Unit)?, onSend: (text: String, clientId: String) -> SendResult) {
    Column(Modifier.fillMaxSize().imePadding().verticalScroll(rememberScrollState()), verticalArrangement = Arrangement.spacedBy(10.dp)) {
        if (onBack != null) TopBar(onBack = onBack)
        Eyebrow(room.name)
        Heading("New conversation")
        Muted(CHAT_NOT_PRIVATE)
        Muted("Your first message is the conversation's title. For an incident, say what happened and where.")
        Writing("new-${room.id}", "Start the conversation", newId, onSend)
    }
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun ThreadView(
    room: Room, thread: ChatThread, now: LocalDateTime, hours: Int, mayMakeTask: (Message) -> Boolean, taskMade: (String) -> Boolean, note: String?, actions: ChatActions,
    onBack: (() -> Unit)?, onTask: (String) -> Unit,
) {
    val messagesScroll = rememberScrollState()
    val pageScroll = rememberScrollState()
    // "Try again" sent since the conversation last changed: a second tap before the redraw sends nothing. Refused
    // again, it is said and may be tried once more.
    val tried = remember(thread.messages) { mutableStateListOf<String>() }
    var retryNote by remember(thread.id) { mutableStateOf<String?>(null) }
    fun retry(message: Message) {
        val id = message.clientId ?: message.id
        if (id in tried) return
        tried += id
        val result = actions.send(room.id, thread.id, message.text, id)
        retryNote = (result as? SendResult.NotSent)?.let { "Not sent: ${it.why}" }
        if (result is SendResult.NotSent) tried -= id
    }
    // The newest message is in view when the conversation opens and after each new one.
    LaunchedEffect(thread.id, thread.messages.size) {
        messagesScroll.scrollTo(messagesScroll.maxValue)
        pageScroll.scrollTo(pageScroll.maxValue)
    }
    BoxWithConstraints(Modifier.fillMaxSize()) {
        // Normally the writing line stays at the bottom and only the messages scroll. On a small screen or with large
        // text there is no room for that, so the whole conversation scrolls as one page and nothing is squeezed.
        // Measured without the keyboard, so opening it never switches the layout under the person's fingers.
        val tight = LocalDensity.current.fontScale > 1.3f || maxHeight < 520.dp
        // With the keyboard open only the title stays above the messages, so they and the writing line keep their room (walk F2).
        val typing = WindowInsets.isImeVisible
        Column(Modifier.fillMaxSize().imePadding().then(if (tight) Modifier.verticalScroll(pageScroll) else Modifier), verticalArrangement = Arrangement.spacedBy(10.dp)) {
            if (onBack != null) TopBar(onBack = onBack)
            if (typing) Text(Chat.title(thread), style = MaterialTheme.typography.titleMedium, color = Look.Ink, maxLines = 1)
            else {
                Eyebrow(room.name)
                Heading(Chat.title(thread))
                Muted(CHAT_NOT_PRIVATE)
                if (Chat.archived(thread, now, hours)) Notice(StatusKind.INFO, "Archived: quiet for ${quiet(hours)}. A new message brings it back.")
            }
            note?.let { Notice(StatusKind.INFO, it) }
            retryNote?.let { Notice(StatusKind.WARN, it) }
            Column(if (tight) Modifier.fillMaxWidth() else Modifier.weight(1f).fillMaxWidth().verticalScroll(messagesScroll), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                for (message in thread.messages) {
                    MessageRow(
                        message, now, taskMade(message.id),
                        onTask = if (mayMakeTask(message)) ({ onTask(message.id) }) else null,
                        onRetry = if (Chat.mayRetry(message)) ({ retry(message) }) else null,
                        retrying = (message.clientId ?: message.id) in tried,
                        onDelete = if (Chat.mayRetry(message)) ({ actions.delete(message.clientId ?: message.id) }) else null,
                    )
                }
            }
            if (Chat.mayWrite(room)) Writing(thread.id, "Send", actions.newId) { text, clientId -> actions.send(room.id, thread.id, text, clientId) }
            else Notice(StatusKind.NONE, ONLY_THE_COMPANY)
        }
    }
}

/**
 * "Make a task" from a message: who does it (the server's list; nobody is chosen for the person, not even the
 * message's writer) and by when (always a date, never before today: the server's rule), then signed with the
 * fingerprint. Who, when and a task sent without an answer live in [drafts], per message, so leaving the page keeps
 * them. After a lost answer the page is locked as sent: "Try again" (the same task, the same request ID) or
 * "Discard"; who and when cannot change. A tap while the fingerprint is asked does nothing.
 */
@Composable
private fun TaskPage(
    roomId: String, message: Message, people: Map<String, String>, now: LocalDateTime, online: Boolean, actions: ChatActions, drafts: ChatTaskDrafts,
    onBack: (() -> Unit)?, onCancel: () -> Unit, onMade: (String) -> Unit,
) {
    val today = now.toLocalDate()
    val draft = drafts.of(message.id)
    val due = draft.due ?: today.plusDays(SettingsInUse.now.tasksSoonDays.toLong()) // P310: the server's tasks_soon_days
    var trouble by remember(message.id) { mutableStateOf<String?>(null) }
    var busy by remember(message.id) { mutableStateOf(false) }
    DisposableEffect(message.id) { onDispose { FingerprintQuestion.left(busy) } } // b78: its open fingerprint question is closed when the page goes
    // [again]: "Try again" on the locked page. A tap reads the draft as it is now, never as the button showed it.
    fun make(again: Boolean) {
        val current = drafts.of(message.id)
        if (busy || drafts.made(message.id) || (current.unanswered != null) != again) return
        val new = current.unanswered ?: run {
            val chosenDue = current.due ?: due
            trouble = Chat.missingTask(current.who, chosenDue, today)
            val person = current.who
            if (trouble != null || person == null) return
            Chat.taskFrom(roomId, message, person, chosenDue, actions.newId())
        }
        busy = true
        actions.sign(Tasks.questionNew(new, people)) { signed, why ->
            busy = false
            if (!signed) {
                trouble = why ?: "Not signed. No task was made."
            } else {
                when (val answer = actions.makeTask(new)) {
                    is TaskResult.Saved -> {
                        drafts.saved(message.id)
                        onMade(answer.sentence)
                    }
                    is TaskResult.Refused -> {
                        drafts.refused(message.id)
                        trouble = answer.refusal.sentence + " No task was made."
                    }
                    // No answer (a timeout too, or a lost answer): it may exist. The page locks it as sent until it is tried again or discarded.
                    TaskResult.NoConnection, is TaskResult.Lost -> {
                        drafts.lost(message.id, new)
                        trouble = null
                    }
                }
            }
        }
    }
    Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState()), verticalArrangement = Arrangement.spacedBy(12.dp)) {
        if (onBack != null) TopBar(onBack = onBack)
        Heading("Make a task")
        Panel {
            Text("${name(message)} · ${Format.dateTime(message.at, now)}", style = MaterialTheme.typography.titleMedium)
            Text(message.text, style = MaterialTheme.typography.bodyLarge)
        }
        val sent = draft.unanswered
        if (sent != null) {
            Notice(StatusKind.WARN, "No answer came, so this task may already have been made. Look in Tasks before you try again: if it is there, discard this one.")
            Panel {
                Fact("Who does it", Tasks.name(sent.responsible, people))
                Fact("Due date", sent.dueDate?.let { Format.date(it) } ?: "No due date")
            }
            trouble?.let { Notice(StatusKind.WARN, it) }
            if (online) MainButton("Try again with your fingerprint", { make(again = true) }, enabled = !busy)
            else Notice(StatusKind.NONE, "No connection: you can try again when you have signal.")
            Muted("Discarding drops it from this phone only. The first try may already have made it: look in Tasks before you make it again.")
            OutlineButton("Discard", { drafts.discard(message.id); onCancel() }, danger = true)
        } else {
            Notice(StatusKind.INFO, "This creates a task in Tasks with this message as its source.")
            Eyebrow("Who does it")
            if (people.isEmpty()) Notice(StatusKind.INFO, "There is nobody you may give a task to.")
            for ((user, person) in people) Choice(person, draft.who == user, { drafts.edit(message.id) { it.copy(who = user) } })
            DayPick("Due date", due, today, DayWords.dueChips(today), { !it.isBefore(today) }, DayWords.DUE_NOT_BEFORE_TODAY, { day -> drafts.edit(message.id) { it.copy(due = day) } })
            trouble?.let { Notice(StatusKind.WARN, it) }
            if (online) MainButton("Make the task with your fingerprint", { make(again = false) }, enabled = !busy)
            else Notice(StatusKind.NONE, "Needs a connection. No task is made now.")
            OutlineButton("Do not make a task", onCancel)
        }
    }
}

private fun name(message: Message) = if (message.mine) "You" else message.sender

/**
 * One message, built for sunlight: the sender's name in bold, a strong line around it, and the person's own set to
 * the right with a tint and the word "You", so it is never told apart by colour alone. Managers get "Make a task";
 * the person's own message the server did not take says why and offers "Try again" and "Delete".
 */
@Composable
private fun MessageRow(message: Message, now: LocalDateTime, taskMade: Boolean, onTask: (() -> Unit)?, onRetry: (() -> Unit)?, retrying: Boolean, onDelete: (() -> Unit)?) {
    Row(Modifier.fillMaxWidth(), horizontalArrangement = if (message.mine) Arrangement.End else Arrangement.Start) {
        Surface(
            Modifier.fillMaxWidth(0.9f).heightIn(min = Look.Touch),
            shape = RoundedCornerShape(Look.Corner),
            border = BorderStroke(Look.LineWidth, Look.Line),
            color = if (message.mine) Look.Soft else Look.Surface,
            contentColor = Look.Ink,
        ) {
            Column(Modifier.padding(12.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
                Text("${name(message)} · ${Format.dateTime(message.at, now)}", style = MaterialTheme.typography.titleMedium)
                Text(message.text, style = MaterialTheme.typography.bodyLarge)
                if (message.waiting) Status(StatusKind.WAIT, "Waiting to send")
                message.notSent?.let { Status(StatusKind.BAD, "Not sent: $it", report = true) }
                if (onRetry != null || onDelete != null) {
                    Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        if (onRetry != null) SmallAction("Try again", onRetry, enabled = !retrying)
                        if (onDelete != null) SmallAction("Delete", onDelete)
                    }
                }
                if (taskMade) Status(StatusKind.OK, "A task was made from this message.")
                if (onTask != null) SmallAction("Make a task", onTask)
            }
        }
    }
}
