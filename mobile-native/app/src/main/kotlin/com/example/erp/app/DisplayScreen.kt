package com.example.erp.app

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.selection.selectableGroup
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import com.example.erp.core.Palette
import com.example.erp.core.Palettes

/**
 * Display: the look follows the phone (day or night) and bright light (Outdoor) by itself; the person can turn
 * the automatic part off or switch Outdoor on by hand. Text size follows the phone unless the person picks one (P317).
 */
@Composable
fun DisplayScreen(
    palette: Palette,
    hasLightSensor: Boolean,
    automatic: Boolean,
    forced: Boolean,
    lux: Float?,
    onAutomatic: (Boolean) -> Unit,
    onForced: (Boolean) -> Unit,
    textSize: TextSize = TextSize.PHONE,
    onTextSize: (TextSize) -> Unit = {},
) {
    Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(Look.Gap), verticalArrangement = Arrangement.spacedBy(12.dp)) {
        Column(Modifier.widthIn(max = 640.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) {
            Text("Display", style = MaterialTheme.typography.headlineMedium, color = Look.Ink)
            RowCard(
                R.drawable.ic_display,
                "Showing now",
                when (palette) {
                    Palettes.OUTDOOR -> "Outdoor: strongest contrast, larger text"
                    Palettes.DARK -> "Dark: follows your phone's night mode"
                    else -> "Light: follows your phone's day mode"
                },
            )
            Panel {
                // Only where the phone has a light sensor (walk F15); without one the switch below is the way.
                if (hasLightSensor) SwitchRow("Outdoor mode in bright light", "Switches by itself in direct sun and back indoors.", checked = automatic, onChange = onAutomatic)
                else Text("This phone has no light sensor, so Outdoor mode does not switch by itself here.", style = MaterialTheme.typography.bodyMedium, color = Look.Muted)
                SwitchRow("Outdoor mode now", "Keeps Outdoor mode on until you turn it off.", checked = forced, onChange = onForced)
            }
            Panel {
                Text("Text size", style = MaterialTheme.typography.titleMedium, color = Look.Ink)
                Text("Changes the size of words in this app only.", style = MaterialTheme.typography.bodyMedium, color = Look.Muted)
                Column(Modifier.selectableGroup()) {
                    for (size in TextSize.entries) Choice(size.label, chosen = size == textSize, onClick = { onTextSize(size) })
                }
            }
            Notice(StatusKind.INFO, "Bold text, and day and night, follow your phone. With \"Follow the phone\", text size does too: phone Settings, Display, Font size.")
            if (lux != null) Text("Light sensor: ${lux.toInt()} lux (test builds)", style = MaterialTheme.typography.bodyMedium, color = Look.Muted)
        }
    }
}
