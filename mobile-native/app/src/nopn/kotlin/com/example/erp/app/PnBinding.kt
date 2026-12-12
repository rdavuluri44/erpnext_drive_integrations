package com.example.erp.app

/** A build without the node library (`pn/out/pn.aar` absent): nothing to bind, so [PrivateLink.library] stays null. */
internal object PnBinding {
    val go: PnGo? = null
}
