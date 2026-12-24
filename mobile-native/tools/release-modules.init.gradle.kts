// Prints every module of the app's release runtime classpath and the AAR or JAR files the build resolves for it, one
// module a line, separated by tabs (for tools/notices.py):
//   gradle -I tools/release-modules.init.gradle.kts :app:printReleaseModules -Dout=modules.txt --no-configuration-cache
allprojects {
    if (path == ":app") afterEvaluate {
        tasks.register("printReleaseModules") {
            val conf = configurations.getByName("releaseRuntimeClasspath")
            val type = Attribute.of("artifactType", String::class.java)
            val views = listOf("aar", "jar").map { t -> conf.incoming.artifactView { lenient(true); attributes { attribute(type, t) } }.artifacts }
            doLast {
                val files = views.flatMap { it.artifacts }.mapNotNull { a ->
                    (a.id.componentIdentifier as? org.gradle.api.artifacts.component.ModuleComponentIdentifier)?.let { "${it.group}:${it.module}:${it.version}" to a.file }
                }.groupBy({ it.first }, { it.second })
                val out = conf.incoming.resolutionResult.allComponents.mapNotNull { it.id as? org.gradle.api.artifacts.component.ModuleComponentIdentifier }
                    .map { "${it.group}:${it.module}:${it.version}" }.sorted()
                    .map { m -> (listOf(m) + files[m].orEmpty().map { it.absolutePath }).joinToString("\t") }
                file(System.getProperty("out")).writeText(out.joinToString("\n") + "\n")
            }
        }
    }
}
