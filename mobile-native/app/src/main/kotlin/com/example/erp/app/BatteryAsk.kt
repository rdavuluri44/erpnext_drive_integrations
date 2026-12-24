package com.example.erp.app

import android.annotation.SuppressLint
import android.content.Context
import android.content.Intent
import android.provider.Settings
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.core.content.edit
import androidx.core.net.toUri
import com.example.erp.core.BatteryStep
import com.example.erp.core.batteryStep

/**
 * P334: Android's battery question and the maker's card, each once per install (core [batteryStep]). What was asked is
 * kept with the phone's display settings: nothing about a person, so sign-out leaves it and nobody is asked again.
 */
class BatteryAsk(context: Context) {
    private val prefs = displaySettings(context)
    private var asked by mutableStateOf(prefs.getBoolean(ASKED, false))
    private var cardDone by mutableStateOf(prefs.getBoolean(CARD_DONE, false))

    /** Android's question (or the page in its place) is in front: nothing of ours is drawn under it. */
    private var inFront by mutableStateOf(false)

    fun step(alerts: AlertsView): BatteryStep? = if (inFront) null else batteryStep(alerts.maker, alerts.batteryFree, asked, cardDone)

    /** Asked, whatever the person answers there. [open] opens Android's question and says whether anything opened. */
    fun ask(open: () -> Boolean) {
        prefs.edit { putBoolean(ASKED, true) }
        inFront = true
        asked = true
        inFront = open()
    }

    /** The app is in front again. */
    fun back() {
        inFront = false
    }

    /** The card was answered. [settled] false: no settings page opened, so the card stays and says so. */
    fun card(settled: Boolean) {
        if (!settled) return
        prefs.edit { putBoolean(CARD_DONE, true) }
        cardDone = true
    }

    companion object {
        const val ASKED = "battery-asked"
        const val CARD_DONE = "battery-card-done"
    }
}

/**
 * P334: Android's own battery question for this app ("Allow"), else the settings pages ([batteryPages]). Google Play
 * takes this question from a few kinds of app only: look at it again before the app is ever published there.
 */
@SuppressLint("BatteryLife") // the store's rule above; the app is installed from the company's own page
internal fun batteryQuestion(packageName: String): List<Intent> =
    listOf(Intent(Settings.ACTION_REQUEST_IGNORE_BATTERY_OPTIMIZATIONS, "package:$packageName".toUri())) + batteryPages(packageName)
