package com.example.erp.core

/**
 * P311 (owner and MD, 20 December 2026; API.md `bootstrap` `decision_windows`): how many hours a signed decision of each
 * kind may still be sent after the fingerprint, from the server. The kind comes from the server's tables (the call, and
 * for a call that decides any document the document type), never from words on a screen. A call or document type the
 * tables do not name, and every decision while no table was read, take the fewest hours of any kind; with no table at
 * all that is 0: nothing is kept on the phone (fail closed). A document type whose approval may pay at once (`may_pay`,
 * a Purchase Invoice paid at once) takes the fewest hours too, since the page cannot tell. The server decides again at
 * arrival.
 */
class DecisionWindows private constructor(
    private val hours: Map<String, Int>,
    private val methods: Map<String, String>,
    private val documents: Map<String, String>,
    private val byDocument: String?,
    private val mayPay: Set<String>,
    /** `signal_seconds`: how long after the signature the server takes a decision that names no document (core `SignedDecision` SD20). */
    val signalSeconds: Int = SIGNAL_SECONDS,
) {
    /** The fewest hours of any kind; 0 without a table. */
    val strictest: Int = hours.values.minOrNull() ?: 0

    /**
     * The hours of the decision [method] with its arguments [args] (`doctype` for a call that decides any document).
     * A call of a fixed kind that names a document type of a known kind takes the fewer hours of the two, as the
     * server does.
     */
    fun hours(method: String, args: Map<String, String?>): Int {
        val doctype = args["doctype"]
        if (doctype in mayPay) return strictest
        val kind = methods[method]?.let { if (it == byDocument) documents[doctype] else it }
        val own = kind?.let(hours::get) ?: return strictest
        val ofDocument = documents[doctype]?.let { hours[it] ?: strictest }
        return if (ofDocument == null) own else minOf(own, ofDocument)
    }

    companion object {
        /** Not read yet, or not readable: nothing is kept. */
        val NONE = DecisionWindows(emptyMap(), emptyMap(), emptyMap(), null, emptySet())

        private const val MOST_HOURS = 72

        /** The server's default (`decision_signature_seconds`, 30 to 600), when its answer names none. */
        const val SIGNAL_SECONDS = 120

        /** `decision_windows` of the start answer; anything not as API.md says gives [NONE] (never a guess). */
        fun parse(value: Any?): DecisionWindows {
            val map = value as? Map<*, *> ?: return NONE
            val hours = texts(map["hours"]) { whole(it)?.takeIf { h -> h in 0..MOST_HOURS } } ?: return NONE
            val methods = texts(map["methods"]) { it as? String } ?: return NONE
            val documents = texts(map["documents"]) { it as? String } ?: return NONE
            val byDocument = map["by_document"] as? String ?: return NONE
            val mayPay = when (val list = map["may_pay"]) {
                null -> emptyList()
                is List<*> -> list.map { it as? String ?: return NONE }
                else -> return NONE
            }
            if (hours.isEmpty()) return NONE
            return DecisionWindows(hours, methods, documents, byDocument, mayPay.toSet(), whole(map["signal_seconds"])?.takeIf { it in 30..600 } ?: SIGNAL_SECONDS)
        }

        private fun whole(value: Any?): Int? = when (value) {
            is Int -> value
            is Long -> value.takeIf { it in 0..Int.MAX_VALUE }?.toInt()
            is Number -> value.toDouble().takeIf { it % 1.0 == 0.0 && it in 0.0..Int.MAX_VALUE.toDouble() }?.toInt()
            is String -> value.trim().toIntOrNull()
            else -> null
        }

        /** An object of text keys whose every value [read] accepts; null when any is not. */
        private fun <T> texts(value: Any?, read: (Any?) -> T?): Map<String, T>? {
            val map = value as? Map<*, *> ?: return null
            return map.entries.associate { (k, v) -> (k as? String ?: return null) to (read(v) ?: return null) }
        }
    }
}
