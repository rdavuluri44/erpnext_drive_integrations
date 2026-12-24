package com.example.erp.app

import java.io.FileDescriptor
import org.robolectric.annotation.Implementation
import org.robolectric.annotation.Implements
import org.robolectric.shadows.ShadowLinux

/**
 * Robolectric 4.18 takes `Os.open`'s third argument (the permissions) for its flags, so a call that names permissions
 * opens to read and write and makes a missing file. `BitmapFactory.decodeFile` opens this way: a picture still being read while its
 * folder was swept came back as an empty file, which no phone does. For every test (robolectric.properties); it can go
 * once `r11_readingASweptAttachmentNeverMakesItAgain` passes without it.
 */
@Implements(className = "libcore.io.Linux", isInAndroidSdk = false)
class ReadOnlyOpen : ShadowLinux() {
    @Implementation
    public override fun open(path: String?, flags: Int, mode: Int): FileDescriptor = super.open(path, flags, flags)
}
