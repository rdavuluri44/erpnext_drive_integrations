package com.example.erp.core

/*
 * The key phone's heartbeat for the network rule (round 8, API.md "phone_heartbeat (POST)"): while the admin's
 * `same_network_rule` is on, the key phone says it is here every `same_network_check_minutes`; the server keeps the
 * address its own proxy sees and signs out the person's second devices (tablet, a computer by QR) on another network.
 * The app sends no `network` field (it is optional): the app reads no Wi-Fi name or other network identity, so it
 * needs no new permission. Not signed by the key: the phone's own sign-in carries it.
 *
 * Path table (one test per row in HeartbeatTest, named by its number):
 *
 * | #  | Way in                                                    | Expected                                                     |
 * |----|-----------------------------------------------------------|--------------------------------------------------------------|
 * | H1 | the rule is off (the default), or this is not the key     | nothing is sent                                              |
 * |    | phone, or nobody is signed in and unlocked                |                                                              |
 * | H2 | the rule on, the key phone, signed in and unlocked        | sent with no fields at all (no `network`, no `request_id`    |
 * |    |                                                           | argument; the connection's X-Request-ID tracking header is  |
 * |    |                                                           | still sent); at most one a minute from the app's loop, a    |
 * |    |                                                           | send that reached the server counting; one at a time (a     |
 * |    |                                                           | send still on its way is waited for, never doubled)         |
 * | H3 | answered, `check_minutes` 15 to 30                        | the next one after that many minutes                         |
 * | H4 | answered without `check_minutes`, or one that is not a    | the next one after the setting's minutes                     |
 * |    | whole number from 15 to 30                                |                                                              |
 * | H5 | refused `phone_only` or `network_needed`                  | nothing said to the person; none again until the next start |
 * |    |                                                           | answer (`bootstrap`)                                         |
 * | H6 | answered `rule_on` false (the admin switched it off)      | none again until the next start answer                       |
 * | H7 | answered `ended` above 0                                  | one quiet line for the sessions screen; 0, missing or not a  |
 * |    |                                                           | number: no line                                              |
 * | H8 | no connection, or a server failure (5xx: it may have      | nothing said; tried again after the setting's minutes, and  |
 * |    | reached the server; harmless to repeat)                   | not counted for the minute's spacing (a resume may send at  |
 * |    |                                                           | once). Another refusal or signed out reached it: counted,   |
 * |    |                                                           | tried again after the setting's minutes                     |
 */

/**
 * What one heartbeat leaves behind: [stop] none until the next start answer; else the next after [minutes]. [reached]:
 * the server answered it (H8: not for no connection, nor for a 5xx, which may have reached it but is harmless to repeat).
 */
data class Beat(val stop: Boolean, val minutes: Int, val ended: Int = 0, val reached: Boolean = true)

object Heartbeat {
    const val CALL = "erpnext_drive_integrations.custom_hr.api.phone_heartbeat"

    /** H1, H2. */
    fun sends(ruleOn: Boolean, keyPhone: Boolean, signedIn: Boolean): Boolean = ruleOn && keyPhone && signedIn

    /**
     * H2: no arguments: no `network` (privacy), no `request_id` (a heartbeat changes nothing the person made). The
     * connection still sends its X-Request-ID tracking header, as with every call.
     */
    val ARGS: Map<String, String?> = emptyMap()

    private val STOP_CODES = setOf("phone_only", "network_needed")

    /** A whole number as the connection hands it on (text), or null. */
    private fun whole(text: String?): Int? = text?.trim()?.takeIf { it.isNotEmpty() && it.length <= 6 && it.all { c -> c in '0'..'9' } }?.toInt()

    /** H3 to H8: [reply] read; [settingMinutes] is `same_network_check_minutes`. */
    fun after(reply: Reply, settingMinutes: Int): Beat {
        val answer = reply as? Reply.Answer ?: return Beat(false, settingMinutes, reached = false)
        // A 5xx may have reached the server; a heartbeat changes nothing, so it is harmless to repeat.
        if (answer.status >= 500) return Beat(false, settingMinutes, reached = false)
        if (answer.status !in 200..299) return Beat(answer.fields["code"] in STOP_CODES, settingMinutes)
        val minutes = whole(answer.fields["check_minutes"])?.takeIf { it in AppSettings.SAME_NETWORK_CHECK_MINUTES.min..AppSettings.SAME_NETWORK_CHECK_MINUTES.max } ?: settingMinutes
        val ruleOff = answer.fields["rule_on"]?.trim()?.lowercase() in setOf("false", "0")
        return Beat(ruleOff, minutes, whole(answer.fields["ended"]) ?: 0)
    }

    /** H7: the sessions screen's quiet line, or null. */
    fun endedLine(ended: Int): String? = when {
        ended <= 0 -> null
        ended == 1 -> "Signed out 1 other device: it was not on this phone's network."
        else -> "Signed out $ended other devices: they were not on this phone's network."
    }
}
