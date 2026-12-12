package com.example.erp.app

import android.Manifest
import androidx.activity.result.contract.ActivityResultContracts
import androidx.fragment.app.FragmentActivity
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.Robolectric
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config

/**
 * The app's screen is a FragmentActivity (for the fingerprint). Asking for a permission through the Activity Result
 * API crashed it on the Samsung (30 Nov 2026: "Can only use lower 16 bits for requestCode", fragment 1.2.5). This
 * asks once, as the camera and the location do.
 */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [35])
class PermissionAskTest {
    @Test
    fun askingForAPermissionDoesNotCrashTheFingerprintScreen() {
        val activity = Robolectric.buildActivity(FragmentActivity::class.java).setup().get()
        activity.activityResultRegistry.register("camera", ActivityResultContracts.RequestPermission()) {}.launch(Manifest.permission.CAMERA)
        activity.activityResultRegistry.register("place", ActivityResultContracts.RequestMultiplePermissions()) {}
            .launch(arrayOf(Manifest.permission.ACCESS_FINE_LOCATION, Manifest.permission.ACCESS_COARSE_LOCATION))
    }
}
