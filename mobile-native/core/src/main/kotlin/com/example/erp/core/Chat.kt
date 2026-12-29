package com.example.erp.core

import java.time.LocalDate
import java.time.LocalDateTime

/**
 * Chat as the owner laid it out (P73, 29 November 2026; the chat server's side is the owner's draft #171): a space
 * per office or site, a room per department inside it, and every conversation a thread inside a room. The server
 * decides who is in which space and room, who may post in a room, and whether the person is a manager; the app only
 * follows what it is told. No room is ever encrypted (the server refuses it), so company chat is not private and the
 * app says so. Notices are in the Inbox, not in chat; the head office's announcements room is an ordinary room.
 *
 * Path table: every way chat reaches the screen, what the person gets, and its test (ChatTest unless it says
 * ChatScreensTest; one per row).
 *
 * | #  | What the phone has                                                    | Result                                                       | Test                        |
 * |----|-----------------------------------------------------------------------|--------------------------------------------------------------|-----------------------------|
 * | 1  | Spaces and rooms as the server lists them                             | in the server's order, never sorted by the app; only the person's own site first (B38, a setting, on by default) | row01ServerOrder; row29OwnSiteFirst |
 * | 2  | A room of a space the person is not a member of                       | not shown, not counted                                       | row02NotAMemberNotShown     |
 * | 3  | A space with no room the person is in                                 | not shown                                                    | row03EmptySpaceNotShown     |
 * | 4  | The threads of a room                                                 | open ones first, then archived; newest last message first    | row04OpenFirstThenArchived  |
 * | 5  | Last message 72 hours ago or more                                     | archived                                                     | row05ArchivedAt72Hours      |
 * | 6  | Last message 71 h 59 min ago                                          | open                                                         | row06OpenJustBefore         |
 * | 7  | A new message in an archived thread (also one still waiting to send)  | open again                                                   | row07AReplyBringsItBack     |
 * | 8  | The phone's clock is behind the last message                          | open (quiet time is never negative)                          | row08ClockBehind            |
 * | 9  | Unread messages                                                       | per thread; room = its threads; space = its rooms; the bar = every room shown, archived threads included | row09UnreadCounts |
 * | 10 | A member, and the server says they may post                           | may write and start a new conversation                       | row10MemberMayPost          |
 * | 11 | The server says they may not post (an announcements room as a rule)   | read only: no writing line, no new conversation              | row11MayNotPost             |
 * | 12 | The announcements room, and the server says they may post             | may write                                                    | row12AnnouncementsMayPost   |
 * | 13 | Not a member, even if posting is allowed                              | may not write                                                | row13NotAMemberMayNotWrite  |
 * | 14 | "Make a task": a manager (the server's word), a sent message          | offered                                                      | row14ManagerMakesATask      |
 * | 15 | "Make a task": not a manager                                          | not offered                                                  | row15NotAManager            |
 * | 16 | "Make a task": the message waits to be sent, or was not sent          | not offered (the server has no copy to point at)             | row16WaitingMessage         |
 * | 17 | Messages older than 7 days                                            | not kept; exactly 7 days is kept; a waiting or not-sent one always kept | row17SevenDays   |
 * | 18 | A thread started more than 7 days ago with a newer message            | kept with its first message, which is its title              | row18FirstMessageStays      |
 * | 19 | A thread with nothing in the last 7 days                              | gone from the phone                                          | row19OldThreadGone          |
 * | 20 | What was typed                                                        | trimmed, at most 4000 characters, never half an emoji; nothing empty is sent | row20Typed  |
 * | 21 | Sending: the server took it, or it waits for signal                   | the typed text is cleared; the next message gets a new client ID | row21SentClearsTheDraft; ChatScreensTest.aRefusedMessageKeepsItsTextAndItsClientId |
 * | 22 | Sending: refused at once                                              | the typed text stays with "Not sent: <why>"; trying again is the same client ID; changed text is a new one | row22RefusedKeepsTheDraft; ChatScreensTest.aRefusedMessageKeepsItsTextAndItsClientId |
 * | 23 | A waiting message that could not be sent later                        | "Not sent: <why>" with "Try again" (same client ID, so never two of one) and "Delete" | row23NotSentCanBeTriedAgain; ChatScreensTest.aMessageThatWasNotSentCanBeTriedAgainOrDeleted |
 * | 24 | "Make a task" without a person                                        | "Choose who does it." (the writer is never assumed)         | row24TaskNeedsAPerson       |
 * | 25 | "Make a task" without a due date, or one in the past                  | refused before the fingerprint; today is allowed             | row25TaskDueDate            |
 * | 26 | "Make a task": the fingerprint is not given                           | nothing is made; the page stays                              | ChatScreensTest.aTaskIsSignedAndKeepsItsRequestIdUntilSaved |
 * | 27 | "Make a task": a lost answer                                          | the page is locked as sent: "Try again" (the same task, the same request ID) or "Discard"; who and when cannot change; kept when the page or chat is left | ChatScreensTest.aTaskIsSignedAndKeepsItsRequestIdUntilSaved; ChatScreensTest.aTaskWhoseAnswerWasLostIsLockedAndKeptWhileAway |
 * | 28 | The task made from a message                                          | its title is the message's start, its description the whole message | row28TaskFromAMessage  |
 * | 29 | The person's own site, with "own site first" on or off (B38)          | on: first, the rest in the server's order; off: the server's order | row29OwnSiteFirst     |
 * | 30 | Pinned rooms (B38): the announcements room, rooms named by the server | listed above the spaces, only rooms the person is in        | row30Pinned                 |
 * | 31 | "Make a task" set to nobody or managers (B40)                         | nobody: never; managers: the server's word; anything else: never (the server lets only managers) | row31MakeATaskSetting |
 * | 32 | Archive hours and keep days set otherwise (B39)                       | the set numbers are used                                     | row32ArchiveAndKeepSettings |
 * | 33 | The task made from a message                                          | carries the room and the message (the server's `chat_room`, `chat_event`) | row33TaskCarriesItsMessage |
 * | 34 | A thread with no messages (a server fault)                            | skipped: not shown, not counted, never a crash               | row34EmptyThreadSkipped     |
 * | 35 | A message a task was made from                                        | no "Make a task" again; it says a task exists (the server makes one task per message) | ChatScreensTest.aTaskIsSignedAndKeepsItsRequestIdUntilSaved |
 *
 * The numbers and switches marked B are settings ([AppSettings]); their defaults are the values above.
 */
enum class RoomKind {
    /** A department's room inside a space. */
    DEPARTMENT,

    /** The head office's announcements room: everyone with a login is in it. Who may post is the server's word. */
    ANNOUNCEMENTS,
}

data class Message(
    val id: String,
    val sender: String,
    val mine: Boolean,
    val text: String,
    val at: LocalDateTime,
    /** Written without a connection; it is sent when the phone is back online. */
    val waiting: Boolean = false,
    /** Why the server did not take it; it stays on the phone until it is tried again or deleted. */
    val notSent: String? = null,
    /** The phone's own ID of a message it sends, the same on every try, so a server that checks it takes it once. */
    val clientId: String? = null,
) {
    /** The server has it. */
    val sent: Boolean get() = !waiting && notSent == null
}

/** What became of a message when it was sent. */
sealed interface SendResult {
    data class Accepted(val threadId: String) : SendResult

    /** No signal: it waits on the phone and is sent later. */
    data class Waiting(val threadId: String) : SendResult

    /** Refused at once: nothing is in the conversation; the typed text stays. */
    data class NotSent(val why: String) : SendResult
}

/**
 * One conversation inside a room. Its first message starts it and is its title. A thread without a message is a
 * fault of the sender, never a reason to crash: [Chat.shown] leaves it out, and nothing else reaches the screens.
 */
data class ChatThread(val id: String, val messages: List<Message>, val unread: Int = 0) {
    /** Only for a thread that has a message, which is every thread [Chat.shown] lets through. */
    val last: Message get() = messages.last()
}

/**
 * A room as the server describes it to this person. [member] and [mayPost] are the server's answers (membership,
 * and the room's posting level against the person's); there is no default, so a room never says yes by omission.
 * P406: [read] is how far its messages were read, so no [threads] alone does not mean an empty room. [open]: conversations
 * opened on this phone that [threads] does not have now, as far as they are known; [gone]: those deleted at the server; [failed]: opened ones whose own older
 * messages could not be read yet.
 */
data class Room(
    val id: String, val name: String, val kind: RoomKind, val member: Boolean, val mayPost: Boolean, val threads: List<ChatThread> = emptyList(),
    val read: RoomRead = RoomRead.WHOLE, val open: List<ChatThread> = emptyList(), val gone: Set<String> = emptySet(),
    val failed: Set<String> = emptySet(),
)

/** P406: how far a room's messages were read on this phone. */
enum class RoomRead {
    READING,

    /** A read failed, or its pages held only answers: read again by the app itself. */
    NOT_YET,

    /** Enough is shown; older messages wait until the room is opened again. Never a room that shows nothing. */
    PART,

    /** Read to its start: only now does a room without a conversation have none. */
    WHOLE,
}

/** A space as the server lists it. [own] is the server's word that it is the person's own site (or office). */
data class Space(val id: String, val name: String, val rooms: List<Room>, val own: Boolean = false)

object Chat {
    const val MAX_LENGTH = 4000

    /**
     * What the person sees: only rooms they are in, only spaces that have one, in the server's order; with
     * [ownSiteFirst] (B38) the person's own site moves to the top, the rest keep their order. A thread with no
     * messages is skipped here, where everything the screens show comes through.
     */
    fun shown(spaces: List<Space>, ownSiteFirst: Boolean = AppSettings.DEFAULTS.chatOwnSiteFirst): List<Space> =
        spaces.map { space -> space.copy(rooms = space.rooms.filter { it.member }.map(::withoutEmptyThreads)) }.filter { it.rooms.isNotEmpty() }
            .let { shown -> if (ownSiteFirst) shown.sortedBy { !it.own } else shown }

    private fun withoutEmptyThreads(room: Room): Room = if (room.threads.all { it.messages.isNotEmpty() }) room else room.copy(threads = room.threads.filter { it.messages.isNotEmpty() })

    /** The pinned rooms (B38) of what is [shown], listed above the spaces: the announcements room when pinned, and those named. */
    fun pinned(shown: List<Space>, announcements: Boolean = AppSettings.DEFAULTS.chatPinAnnouncements, named: List<String> = AppSettings.DEFAULTS.chatPinnedRooms): List<Pair<Space, Room>> =
        shown.flatMap { space -> space.rooms.filter { (announcements && it.kind == RoomKind.ANNOUNCEMENTS) || it.id in named }.map { space to it } }

    /** Quiet for [hours] (B39) since the last message, by the clock passed in. A clock behind the message reads "not quiet". */
    fun archived(thread: ChatThread, now: LocalDateTime, hours: Int = AppSettings.DEFAULTS.chatArchiveHours): Boolean = !thread.last.at.plusHours(hours.toLong()).isAfter(now)

    /** The room's threads: open ones (first) and archived ones, each with the newest last message on top. */
    fun threads(room: Room, now: LocalDateTime, hours: Int = AppSettings.DEFAULTS.chatArchiveHours): Pair<List<ChatThread>, List<ChatThread>> =
        withoutEmptyThreads(room).threads.sortedByDescending { it.last.at }.partition { !archived(it, now, hours) }

    fun unread(room: Room): Int = room.threads.sumOf { it.unread }

    fun unread(space: Space): Int = space.rooms.sumOf { unread(it) }

    /** The number on the bar: every room the person sees. */
    fun total(spaces: List<Space>): Int = shown(spaces).sumOf { unread(it) }

    fun mayWrite(room: Room): Boolean = room.member && room.mayPost

    /**
     * "Make a task" on a message, only on a message the server has. Who (B40): "managers" (the default) as the
     * server reports the person's level, or "nobody". There is no "everyone": the server lets only managers make a
     * task from a message (#169 `chat_source`), and it decides again when the task is made.
     */
    fun mayMakeTask(manager: Boolean, message: Message, who: String = AppSettings.DEFAULTS.chatMakeTask): Boolean =
        message.sent && manager && who == "managers"

    /** "Try again" and "Delete" belong to the person's own message that the server did not take. */
    fun mayRetry(message: Message): Boolean = message.mine && message.notSent != null

    /** The conversation a sent message is in, or null when it was refused and the typed text must stay. */
    fun threadOf(result: SendResult): String? = when (result) {
        is SendResult.Accepted -> result.threadId
        is SendResult.Waiting -> result.threadId
        is SendResult.NotSent -> null
    }

    /**
     * What is missing before a task can be signed, or null. The writer of the message is never assumed. A new task
     * always has a due date, today or later: the server's rule ([Tasks.dueForNew]), not a setting.
     */
    fun missingTask(responsible: String?, due: LocalDate?, today: LocalDate): String? = when {
        responsible == null -> "Choose who does it."
        due == null -> "Choose by when."
        else -> Tasks.dueForNew(due, today)?.sentence
    }

    /**
     * The task made from a message: its start is the title, the whole message the description, and it carries the
     * room and the message (the server's `chat_room` and `chat_event`), so the server checks the person, makes one
     * task per message and links the task back to it.
     */
    fun taskFrom(roomId: String, message: Message, responsible: String, due: LocalDate, requestId: String): NewTask =
        NewTask(Format.short(message.text.replace('\n', ' '), 140), due, responsible, description = message.text, requestId = requestId, chatRoom = roomId, chatEvent = message.id)

    /** A thread's title: how its first message starts, on one line. */
    fun title(thread: ChatThread): String = Format.short(thread.messages.first().text.replace('\n', ' '), 60)

    /** The line under a thread or room: who wrote last and how it starts. */
    fun lastLine(message: Message): String = (if (message.mine) "You" else message.sender) + ": " + Format.short(message.text.replace('\n', ' '), 60)

    /** The newest message of a room, for its line in the list. */
    fun latest(room: Room): Message? = room.threads.mapNotNull { it.messages.lastOrNull() }.maxByOrNull { it.at }

    /** What is really sent for what was typed, or null when there is nothing to send. */
    fun cleaned(typed: String): String? = limited(typed.trim()).ifEmpty { null }

    /** At most [MAX_LENGTH] characters, and never half of a character that is stored in two parts (many emoji). */
    fun limited(text: String): String = text.take(MAX_LENGTH).let { if (it.isNotEmpty() && it.last().isHighSurrogate()) it.dropLast(1) else it }

    /**
     * What of a thread stays on the phone: the last [days] days (B39) and anything the server does not have yet, with
     * the first message kept as the title while the thread has something newer. Null: nothing of it stays.
     */
    fun kept(thread: ChatThread, now: LocalDateTime, days: Int = AppSettings.DEFAULTS.chatKeepDays): ChatThread? {
        val edge = now.minusDays(days.toLong())
        fun recent(message: Message) = !message.sent || !message.at.isBefore(edge)
        if (thread.messages.none(::recent)) return null
        return thread.copy(messages = thread.messages.filterIndexed { index, message -> index == 0 || recent(message) })
    }
}
