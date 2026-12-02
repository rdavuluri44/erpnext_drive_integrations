// SPDX-License-Identifier: AGPL-3.0-or-later
// Reference implementation for ERP Mobile's own passkey (P82). Written by the owner's AI agent (Claude).
package com.example.erp.appkey

import java.io.IOException
import java.net.HttpURLConnection
import java.net.URI
import java.net.URL
import java.net.URLDecoder
import java.net.URLEncoder

/** One HTTP exchange. Header names of an answer are lower case. */
class HttpRequest(val method: String, val url: String, val headers: Map<String, String> = emptyMap(), val body: ByteArray? = null)

class HttpResponse(val status: Int, val headers: Map<String, List<String>> = emptyMap(), val body: ByteArray = ByteArray(0)) {
    fun header(name: String): String? = headers[name.lowercase()]?.firstOrNull()

    val text: String get() = body.toString(Charsets.UTF_8)
}

/** The network. Never follows a redirect: every redirect is handed back, so each address is checked here first. */
fun interface Http {
    @Throws(IOException::class)
    fun send(request: HttpRequest): HttpResponse
}

/**
 * The cookies of one sign-in or enrolment, for the sign-in service only: a fresh jar per run (CONTRACT.md section 2,
 * "its own HTTP session"). Enough of RFC 6265 for authentik: name and value, removed by `Max-Age=0` or an empty value.
 */
class CookieJar {
    private val cookies = LinkedHashMap<String, String>()

    @Synchronized
    fun take(response: HttpResponse) {
        for (line in response.headers["set-cookie"].orEmpty()) {
            val parts = line.split(';').map { it.trim() }
            val pair = parts.first()
            val eq = pair.indexOf('=')
            if (eq <= 0) continue
            val name = pair.substring(0, eq)
            val value = pair.substring(eq + 1)
            val gone = parts.drop(1).any { it.equals("Max-Age=0", ignoreCase = true) } || value.isEmpty()
            if (gone) cookies.remove(name) else cookies[name] = value
        }
    }

    @Synchronized
    fun header(): String? = cookies.entries.joinToString("; ") { "${it.key}=${it.value}" }.ifEmpty { null }

    @Synchronized
    operator fun get(name: String): String? = cookies[name]
}

internal fun formEncode(fields: Map<String, String>): String =
    fields.entries.joinToString("&") { URLEncoder.encode(it.key, "UTF-8") + "=" + URLEncoder.encode(it.value, "UTF-8") }

/** The query parameters of an address (decoded). A name given twice is refused: never guess which one counts. */
internal fun queryOf(address: String): Map<String, String> {
    val raw = runCatching { URI(address).rawQuery }.getOrNull() ?: return emptyMap()
    val out = LinkedHashMap<String, String>()
    for (part in raw.split('&')) {
        if (part.isEmpty()) continue
        val eq = part.indexOf('=')
        val name = URLDecoder.decode(if (eq < 0) part else part.substring(0, eq), "UTF-8")
        val value = if (eq < 0) "" else URLDecoder.decode(part.substring(eq + 1), "UTF-8")
        require(name !in out) { "a parameter twice in an address" }
        out[name] = value
    }
    return out
}

/**
 * The plain platform client (java.net.HttpURLConnection, on Android and the JVM): https only, no redirects, no
 * cache, no cookies of its own (the [CookieJar] is the only one), time limits on connect and read. The app can use
 * its own HttpTransport-style client instead; it must keep these properties.
 */
class UrlConnectionHttp(private val connectMillis: Int = 15_000, private val readMillis: Int = 30_000) : Http {
    override fun send(request: HttpRequest): HttpResponse {
        val url = URL(request.url)
        require(url.protocol == "https") { "the sign-in and ERP services are reached encrypted only" }
        val connection = url.openConnection() as HttpURLConnection
        try {
            connection.instanceFollowRedirects = false
            connection.useCaches = false
            connection.connectTimeout = connectMillis
            connection.readTimeout = readMillis
            connection.requestMethod = request.method
            for ((name, value) in request.headers) connection.setRequestProperty(name, value)
            if (request.body != null) {
                connection.doOutput = true
                connection.setFixedLengthStreamingMode(request.body.size)
                connection.outputStream.use { it.write(request.body) }
            }
            val status = connection.responseCode
            val stream = if (status >= 400) connection.errorStream else connection.inputStream
            // Read by hand: InputStream.readNBytes is Android 13 and newer only, the app starts at Android 9.
            val out = java.io.ByteArrayOutputStream()
            stream?.use {
                val buffer = ByteArray(8192)
                while (true) {
                    val n = it.read(buffer)
                    if (n < 0) break
                    out.write(buffer, 0, n)
                    if (out.size() > MAX_BODY) throw IOException("answer too large")
                }
            }
            val body = out.toByteArray()
            val headers = connection.headerFields.filterKeys { it != null }.mapKeys { it.key.lowercase() }
            return HttpResponse(status, headers, body)
        } finally {
            connection.disconnect()
        }
    }

    private companion object {
        const val MAX_BODY = 1_000_000
    }
}
