// SPDX-License-Identifier: AGPL-3.0-or-later
// Reference implementation for ERP Mobile's own passkey (P82). Written by the owner's AI agent (Claude).
package com.example.erp.app.appkey

import android.content.Context
import android.util.AtomicFile
import com.example.erp.appkey.Json
import com.example.erp.appkey.KeyKind
import com.example.erp.appkey.KeyRecord
import com.example.erp.appkey.KeyRecordStore
import java.io.File

/**
 * The key records (alias, credential ID, user handle, relying party, last signature counter) in one small file in
 * the app's no-backup folder, written atomically. Never in a backup or a device-to-device copy: a restored, older
 * counter would make every sign-in fail until a re-key, and the Keystore key itself never moves with a backup.
 * Nothing in it is secret (the private key stays in the Keystore), so it is readable before the fingerprint.
 *
 * The app may keep these in its safe instead; what matters is that a write is durable before [write] returns.
 */
class FileKeyRecords(context: Context) : KeyRecordStore {
    private val file = AtomicFile(File(context.noBackupFilesDir, "appkey-records.json"))

    @Synchronized
    override fun read(kind: KeyKind): KeyRecord? = all()[kind]

    @Synchronized
    override fun write(record: KeyRecord) = save(all() + (record.kind to record))

    @Synchronized
    override fun delete(kind: KeyKind) = save(all() - kind)

    private fun all(): Map<KeyKind, KeyRecord> {
        val text = runCatching { file.readFully().toString(Charsets.UTF_8) }.getOrNull() ?: return emptyMap()
        val root = runCatching { Json.obj(text) }.getOrNull() ?: return emptyMap()
        return root.mapNotNull { (name, value) ->
            val kind = KeyKind.entries.firstOrNull { it.name == name } ?: return@mapNotNull null
            val v = value as? Map<*, *> ?: return@mapNotNull null
            runCatching {
                kind to KeyRecord(kind, v["alias"] as String, v["credential_id"] as String, v["user_handle"] as String, v["rp_id"] as String, (v["last_count"] as Number).toLong())
            }.getOrNull()
        }.toMap()
    }

    private fun save(records: Map<KeyKind, KeyRecord>) {
        val json = Json.write(records.entries.associate { (kind, r) ->
            kind.name to linkedMapOf("alias" to r.alias, "credential_id" to r.credentialId, "user_handle" to r.userHandle, "rp_id" to r.rpId, "last_count" to r.lastCount)
        })
        val out = file.startWrite()
        try {
            out.write(json.toByteArray(Charsets.UTF_8))
            file.finishWrite(out) // flushes and syncs before the rename
        } catch (e: Exception) {
            file.failWrite(out)
            throw e
        }
    }
}
