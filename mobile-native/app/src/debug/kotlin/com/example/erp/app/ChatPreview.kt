package com.example.erp.app

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.padding
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import com.example.erp.core.AppSettings
import com.example.erp.core.Chat
import com.example.erp.core.ChatThread
import com.example.erp.core.Message
import com.example.erp.core.Room
import com.example.erp.core.RoomKind
import com.example.erp.core.SendResult
import com.example.erp.core.Space
import com.example.erp.core.TaskResult
import java.time.LocalDateTime

/** What the stand-in says when a manager makes a task: it only says so. */
const val STAND_IN_TASK = "Stand-in: nothing is sent. A task would be made from this message."

/** "Make a task" per message, held here, outside the place, so leaving Chat keeps it (like Tasks' stand-in draft). */
private val StandInChatDrafts = ChatTaskDrafts()

/** The people the stand-in server says a task may be given to (user to name). */
internal val standInTaskPeople = linkedMapOf("engineer@example.com" to "Engineer, A. Example", "supervisor@example.com" to "Site supervisor, K. Example", "stores@example.com" to "Store keeper, M. Example")

/** The colleagues the stand-in server offers for a one-to-one chat (user to name). */
internal val standInColleagues = linkedMapOf("engineer@example.com" to "Engineer", "pm@example.com" to "Project manager")

/**
 * Test builds only: the chat screens against a stand-in, because the chat server and sign-in do not exist yet.
 * The spaces, rooms, people and messages are made up, live in memory only, and nothing is sent anywhere. "Signal"
 * plays "no connection", so waiting messages can be seen; "Manager" plays what the server says about the person's
 * level, so "Make a task" can be seen with and without it. [sign] is the frame's fingerprint question; its default
 * signs nothing and is for tests only. [drafts] is the file-level one unless a test brings its own. Remove with the
 * real chat (cleanup list).
 */
@Composable
fun ChatPreviewScreen(
    now: LocalDateTime = LocalDateTime.now(),
    open: String? = null,
    onOpened: () -> Unit = {},
    onCount: (Int) -> Unit = {},
    sign: (what: String, done: (signed: Boolean, trouble: String?) -> Unit) -> Unit = { _, _ -> },
    settings: AppSettings = AppSettings.DEFAULTS,
    drafts: ChatTaskDrafts = StandInChatDrafts,
) {
    var spaces by remember { mutableStateOf(sampleSpaces(now)) }
    LaunchedEffect(spaces) { onCount(Chat.total(spaces)) }
    var online by remember { mutableStateOf(true) }
    var manager by remember { mutableStateOf(true) }
    fun threads(change: (Room) -> Room) {
        spaces = spaces.map { space -> space.copy(rooms = space.rooms.map(change)) }
    }
    val actions = ChatActions(
        opened = { id -> threads { r -> r.copy(threads = r.threads.map { if (it.id == id) it.copy(unread = 0) else it }) } },
        send = { roomId, threadId, text, clientId ->
            val message = Message(clientId, "You", mine = true, text = text, at = now, waiting = !online, clientId = clientId)
            val id = threadId ?: "new-$clientId"
            threads { room ->
                when {
                    room.id != roomId -> room
                    // The same client ID is the same message: a retry replaces it, never adds a second one.
                    room.threads.any { t -> t.messages.any { it.clientId == clientId } } ->
                        room.copy(threads = room.threads.map { t -> t.copy(messages = t.messages.map { if (it.clientId == clientId) message else it }) })
                    threadId == null -> room.copy(threads = room.threads + ChatThread(id, listOf(message)))
                    else -> room.copy(threads = room.threads.map { if (it.id == threadId) it.copy(messages = it.messages + message) else it })
                }
            }
            if (online) SendResult.Accepted(id) else SendResult.Waiting(id)
        },
        delete = { clientId ->
            threads { r -> r.copy(threads = r.threads.mapNotNull { t -> t.messages.filter { it.clientId != clientId }.takeIf { it.isNotEmpty() }?.let { t.copy(messages = it) } }) }
        },
        sign = sign,
        makeTask = { TaskResult.Saved(null, STAND_IN_TASK) },
        // The stand-in server finds or makes the one-to-one room in a space of its own; nothing is sent.
        startDirect = { user ->
            standInColleagues[user]?.let { name ->
                val id = "direct-$user"
                if (spaces.none { s -> s.rooms.any { it.id == id } }) {
                    val room = Room(id, name, RoomKind.DEPARTMENT, member = true, mayPost = true)
                    val direct = spaces.firstOrNull { it.id == "one-to-one" }
                    spaces = if (direct == null) spaces + Space("one-to-one", "One-to-one", listOf(room)) else spaces.map { if (it.id == "one-to-one") it.copy(rooms = it.rooms + room) else it }
                }
                id
            }
        },
    )
    Column(Modifier.fillMaxSize()) {
        Row(Modifier.padding(horizontal = Look.Gap, vertical = 8.dp), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            OutlineButton(
                if (online) "Signal: on (stand-in)" else "Signal: off (stand-in)",
                {
                    online = !online
                    // Back online: what was waiting is sent.
                    if (online) threads { r -> r.copy(threads = r.threads.map { t -> t.copy(messages = t.messages.map { it.copy(waiting = false) }) }) }
                },
                Modifier.weight(1f),
            )
            OutlineButton(if (manager) "Manager: yes (stand-in)" else "Manager: no (stand-in)", { manager = !manager }, Modifier.weight(1f))
        }
        Box(Modifier.weight(1f)) { ChatScreen(spaces, now, online, manager, standInTaskPeople, actions, open, onOpened, settings, standInColleagues, drafts) }
    }
}

/** The number the bar shows for Chat before the stand-in was opened. */
internal fun standInUnreadChats(now: LocalDateTime): Int = Chat.total(sampleSpaces(now))

private fun sampleSpaces(now: LocalDateTime): List<Space> {
    fun from(id: String, who: String, text: String, minutesAgo: Long) = Message(id, who, mine = false, text = text, at = now.minusMinutes(minutesAgo))
    fun thread(id: String, unread: Int = 0, vararg messages: Message) = ChatThread(id, messages.toList(), unread)
    return listOf(
        Space(
            "head-office", "Head office",
            listOf(
                Room(
                    "ho-engineering", "Engineering", RoomKind.DEPARTMENT, member = true, mayPost = true,
                    listOf(
                        thread(
                            "e1", 0,
                            from("e1a", "Design engineer", "Revised drawings for block B are on Drive.", 240),
                            from("e1b", "Project manager", "Thanks, I will check them today.", 200),
                            // The person's own message that the server did not take, to show "Try again" and "Delete".
                            Message("c-sample", "You", mine = true, text = "Can we meet at 15:00?", at = now.minusMinutes(190), notSent = "the chat did not take it.", clientId = "c-sample"),
                        ),
                    ),
                ),
                // No notices room: the owner asked to hide `#notices-` rooms (C8; handbook 4.11), notices are in Inbox (walk R14).
                // A room the person may read and not write in, as the server says.
                Room(
                    "ho-rules", "Site rules", RoomKind.DEPARTMENT, member = true, mayPost = false,
                    listOf(thread("r1", 0, from("r1a", "Head office", "Helmets and safety shoes at every site, every day.", 95))),
                ),
                // A room of the space the person is not in: the stand-in shows that it never appears.
                Room("ho-accounts", "Accounts", RoomKind.DEPARTMENT, member = false, mayPost = false, listOf(thread("x1", 4, from("x1a", "Accountant", "Not for this person.", 10)))),
            ),
        ),
        // The person's own site, as the server marks it: first while "own site first" is on (B38).
        Space(
            "project-1", "Project 1", own = true, rooms =
            listOf(
                Room(
                    "p1-site-a", "Site A", RoomKind.DEPARTMENT, member = true, mayPost = true,
                    listOf(
                        thread(
                            "s1", 2,
                            from("s1a", "Site supervisor", "The concrete arrives at 11:00, keep the east gate free.", 180),
                            from("s1b", "Engineer", "Noted. Shuttering on the second floor is checked and ready.", 150),
                            from("s1c", "Store keeper", "Two more vibrators are needed. Who has the spare one?", 20),
                        ),
                        thread("s2", 0, from("s2a", "Engineer", "Incident: a worker slipped near the lift pit. First aid given, he is fine.", 400)),
                        thread("s3", 0, from("s3a", "Site supervisor", "Water tanker comes on Monday.", 80 * 60), from("s3b", "Store keeper", "OK.", 78 * 60)),
                    ),
                ),
                Room("p1-stores", "Stores", RoomKind.DEPARTMENT, member = true, mayPost = true),
            ),
        ),
        // A space with no room the person is in: never shown.
        Space("project-2", "Project 2", listOf(Room("p2-plan", "Plan", RoomKind.DEPARTMENT, member = false, mayPost = false))),
    )
}
