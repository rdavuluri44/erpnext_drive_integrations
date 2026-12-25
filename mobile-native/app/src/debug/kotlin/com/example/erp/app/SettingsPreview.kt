package com.example.erp.app

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import com.example.erp.core.AppSettings
import com.example.erp.core.OneOf
import com.example.erp.core.ParsedSettings
import com.example.erp.core.Setting
import com.example.erp.core.Texts
import com.example.erp.core.Whole
import com.example.erp.core.YesNo

/**
 * Test builds only: what a stand-in server sends in `bootstrap.settings` until the real one does. It sends only the
 * company's made-up mail domain, so the mail stand-in has mail from inside and from outside; everything else is the
 * default. Remove with the real bootstrap (cleanup list).
 */
val STAND_IN_SERVER: Map<String, Any?> = mapOf("mail_company_domains" to listOf("example.com"))
val STAND_IN_SETTINGS: ParsedSettings = AppSettings.parse(STAND_IN_SERVER)

/**
 * Test builds only (More → Test builds only): every setting the app reads, its value, where it came from, and a way
 * to change it on this phone, so the screens can be seen following a setting. A change is in memory only and is
 * gone when the app closes; it never reaches a server. The screen cannot be reached in a real build (it ships as unreachable code, like the other previews): there the server decides.
 */
@Composable
fun SettingsPreviewScreen(settings: AppSettings, problems: List<String>, onChange: (AppSettings) -> Unit) {
    Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(Look.Gap)) {
        Column(Modifier.widthIn(max = 640.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) {
            Text("Settings preview", style = MaterialTheme.typography.headlineMedium, color = Look.Ink)
            Notice(StatusKind.INFO, "Test builds only. In a real build the company system's settings decide. A change here is for this phone's stand-ins and is forgotten when the app closes.")
            for (problem in problems) Notice(StatusKind.WARN, "The company system sent: $problem")
            for (setting in AppSettings.ALL) Panel { SettingRow(setting, settings, onChange) }
        }
    }
}

@Composable
private fun SettingRow(setting: Setting<*>, settings: AppSettings, onChange: (AppSettings) -> Unit) {
    val value: Any = settings[setting]
    val state = "${setting.register}. Now: ${setting.show(value)}. From: ${settings.source(setting).words}. Default: ${setting.show(setting.default)}."
    // A switch names its own setting, so each is told apart (also when read aloud).
    if (setting is YesNo) return SwitchRow(setting.title, state, value == true, { on -> settings.with(setting, on)?.let(onChange) })
    Text("${setting.register}. ${setting.title}", style = MaterialTheme.typography.titleMedium)
    Text(state.substringAfter(". "), style = MaterialTheme.typography.bodyMedium, color = Look.Muted)
    when (setting) {
        AppSettings.CHAT_ANNOUNCEMENT_POSTERS -> Text("The company system says for each room who may post; the app only follows it.", style = MaterialTheme.typography.bodyMedium, color = Look.Muted)
        is YesNo -> Unit // above
        is Whole -> {
            val n = value as Int
            Stepper(setting.limits, setting.show(n), "1 less", "1 more", { settings.with(setting, n - 1)?.let(onChange) }, { settings.with(setting, n + 1)?.let(onChange) })
        }
        is OneOf -> for (option in setting.options) Choice(option, value == option, { settings.with(setting, option)?.let(onChange) })
        is Texts -> {
            val list = settings[setting]
            val options = setting.options
            if (options != null) {
                for (option in options) SwitchRow(option, "In the list", option in list, { on -> settings.with(setting, if (on) list + option else list - option)?.let(onChange) })
            } else {
                var typed by remember(list) { mutableStateOf(list.joinToString(", ")) }
                var refused by remember(list) { mutableStateOf(false) }
                OutlinedTextField(typed, { typed = it; refused = false }, Modifier.fillMaxWidth(), label = { Text("Comma between items") }, textStyle = MaterialTheme.typography.bodyLarge, shape = RoundedCornerShape(Look.Corner))
                if (refused) Status(StatusKind.WARN, "Not allowed: ${setting.limits}.")
                OutlineButton("Use these", {
                    val items = typed.split(',').map { it.trim() }.filter { it.isNotEmpty() }
                    val next = settings.with(setting, items)
                    if (next == null) refused = true else onChange(next)
                })
            }
        }
    }
}

/** A number, moved with large plus and minus buttons that work with gloves (P314: dates have their own calendar now). */
@Composable
private fun Stepper(label: String, value: String, less: String, more: String, onLess: () -> Unit, onMore: () -> Unit) {
    Text(label, style = MaterialTheme.typography.bodyMedium, color = Look.Muted)
    Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
        OutlineButton(less, onLess, Modifier.weight(1f))
        OutlineButton(more, onMore, Modifier.weight(1f))
    }
    Text(value, style = MaterialTheme.typography.titleMedium, color = Look.Ink)
}
