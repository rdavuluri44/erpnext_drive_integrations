package com.example.erp.app

import com.example.erp.core.DecisionWindows
import com.example.erp.core.SignedDecision

/** P311: a start answer's `decision_windows` for tests written before it: every signed call of no kind, 24 hours. */
object TestWindows {
    val ANSWER: Map<String, Any?> = mapOf(
        "hours" to mapOf("other" to 24), "methods" to SignedDecision.METHODS.associateWith { "other" },
        "documents" to emptyMap<String, String>(), "by_document" to "by_document",
    )
    val ALL: DecisionWindows = DecisionWindows.parse(ANSWER)
    val JSON: String = org.json.JSONObject(ANSWER).toString()
}
