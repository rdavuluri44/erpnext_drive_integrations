package com.example.erp.app

import android.content.Intent
import android.os.Bundle
import android.view.WindowManager
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.compose.foundation.background
import androidx.compose.foundation.isSystemInDarkTheme
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.safeDrawingPadding
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.ui.Modifier
import com.example.erp.core.Palettes

/**
 * P323: in place of the app once the wipe after a sign-out failed at three starts ([Account.eraseOffered]). A screen of
 * its own, because the app's needs the account, and a wipe that hangs still holds it: nothing here may ask for it. Only
 * [MainActivity] opens it (not open to other apps). Should the wipe finish meanwhile, the app opens as after any sign-out.
 */
class EraseActivity : ComponentActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        enableEdgeToEdge()
        if (!BuildConfig.DEBUG) window.setFlags(WindowManager.LayoutParams.FLAG_SECURE, WindowManager.LayoutParams.FLAG_SECURE)
        window.decorView.filterTouchesWhenObscured = true // no tap through another app's window over the button
        setContent {
            ErpTheme(Palettes.pick(phoneIsDark = isSystemInDarkTheme(), outdoor = keptOutdoor(this)), keptTextSize(this)) {
                if (Account.eraseOffered(this)) {
                    Box(Modifier.fillMaxSize().background(Look.Ground).safeDrawingPadding()) {
                        // Not offered any more: the wipe finished just as "Erase" was tapped. That is no refusal; the app opens.
                        EraseScreen { Account.eraseApp(this@EraseActivity) || !Account.eraseOffered(this@EraseActivity) }
                    }
                } else LaunchedEffect(Unit) {
                    startActivity(Intent(this@EraseActivity, MainActivity::class.java))
                    finish()
                }
            }
        }
    }
}
