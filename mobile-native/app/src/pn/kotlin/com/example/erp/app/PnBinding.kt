package com.example.erp.app

/**
 * A build with the node library (b98): the gomobile binding of `mobile-native/pn` (`pn.Pn`, `pn.Config`, `pn.Node`,
 * `pn.Store`, `pn.Interfaces`), compiled only when Gradle found the library and its SHA-256 matched `pn/pn-aar.sha256`.
 * Nothing here runs, and the Go library is not loaded, until the setting is on and a join starts.
 */
internal object PnBinding {
    val go: PnGo? = object : PnGo {
        override fun setInterfaces(get: () -> String) = pn.Pn.setInterfaces { get() }

        override fun start(config: PnGo.Config, read: (String) -> ByteArray, write: (String, ByteArray) -> Unit): PnGo.Node {
            val c = pn.Config().apply {
                dir = config.dir
                controlURL = config.controlUrl
                authKey = config.authKey
                hostname = config.hostname
                host = config.host
                target = config.target
                upSeconds = config.upSeconds
            }
            val node = pn.Pn.start(c, object : pn.Store {
                override fun read(key: String): ByteArray = read(key)
                override fun write(key: String, value: ByteArray) = write(key, value)
            })
            return object : PnGo.Node {
                override val port: Long = node.port
                override val secret: String = node.secret
                override fun close() = node.close()
                override fun leave() = node.leave()
            }
        }
    }
}
