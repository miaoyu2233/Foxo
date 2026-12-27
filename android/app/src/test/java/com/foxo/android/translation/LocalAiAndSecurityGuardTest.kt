package com.foxo.android.translation

import com.foxo.android.FoxoHttpClient
import com.foxo.android.config.AiConfig
import com.foxo.android.config.FoxoSettings
import com.foxo.android.config.LOCAL_AI_BACKEND_LMSTUDIO
import com.foxo.android.config.LOCAL_AI_BACKEND_OLLAMA
import kotlinx.coroutines.runBlocking
import okhttp3.OkHttpClient
import okhttp3.Request
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Assert.fail
import org.junit.Test
import java.io.BufferedReader
import java.io.IOException
import java.io.InputStreamReader
import java.net.InetAddress
import java.net.ServerSocket
import java.net.SocketException
import java.util.concurrent.Executors

class LocalAiAndSecurityGuardTest {

    private class TinyLoopbackHttpServer(
        private val routes: Map<String, Pair<Int, String>>,
    ) : AutoCloseable {
        val serverSocket = ServerSocket(0, 16, InetAddress.getByName("127.0.0.1"))
        val port: Int get() = serverSocket.localPort
        private val executor = Executors.newSingleThreadExecutor()

        @Volatile
        private var running = true

        init {
            executor.submit {
                while (running) {
                    val sock = try {
                        serverSocket.accept()
                    } catch (_: SocketException) {
                        break
                    } catch (_: IOException) {
                        break
                    }
                    try {
                        sock.soTimeout = 2000
                        val reader = BufferedReader(InputStreamReader(sock.getInputStream(), Charsets.UTF_8))
                        val reqLine = reader.readLine() ?: continue
                        while (true) {
                            val header = reader.readLine() ?: break
                            if (header.isEmpty()) break
                        }
                        val path = reqLine.split(' ').getOrNull(1).orEmpty().substringBefore('?')
                        val (code, body) = routes[path] ?: (404 to """{"error":"not found"}""")
                        val bodyBytes = body.toByteArray(Charsets.UTF_8)
                        val resp = buildString {
                            append("HTTP/1.1 ").append(code).append(if (code == 200) " OK" else " Not Found").append("\r\n")
                            append("Content-Type: application/json; charset=utf-8\r\n")
                            append("Content-Length: ").append(bodyBytes.size).append("\r\n")
                            append("Connection: close\r\n\r\n")
                        }
                        sock.getOutputStream().write(resp.toByteArray(Charsets.UTF_8))
                        sock.getOutputStream().write(bodyBytes)
                        sock.getOutputStream().flush()
                    } catch (_: Exception) {
                    } finally {
                        try {
                            sock.close()
                        } catch (_: Exception) {
                        }
                    }
                }
            }
        }

        override fun close() {
            running = false
            try {
                serverSocket.close()
            } catch (_: Exception) {
            }
            executor.shutdownNow()
        }
    }

    @Test
    fun privateLanHostValidationAllowsOnlyLoopbackAndRfc1918() {
        // Allowed loopback + RFC1918 + link-local
        val allowed = listOf(
            "localhost",
            "LOCALHOST",
            "::1",
            "[::1]",
            "127.0.0.1",
            "127.1.2.3",
            "10.0.0.1",
            "10.255.255.254",
            "172.16.0.1",
            "172.20.10.5",
            "172.31.255.254",
            "192.168.0.1",
            "192.168.1.100",
            "192.168.255.254",
            "169.254.1.2",
        )
        for (h in allowed) {
            assertTrue("Expected $h to be allowed", NetworkSecurityGuard.isLoopbackOrPrivateLanHost(h))
        }

        // Blocked spoofed domains, non-RFC1918, octal/malformed IPs, public IPs
        val blocked = listOf(
            "",
            "192.168.evil.com",
            "127.0.0.1.evil.com",
            "localhost.evil.com",
            "172.15.255.255",
            "172.32.0.1",
            "192.169.1.1",
            "11.0.0.1",
            "8.8.8.8",
            "1.1.1.1",
            "api.deepseek.com",
            "192.168.1.256",
            "010.0.0.1",
            "192.168.1",
        )
        for (h in blocked) {
            assertFalse("Expected $h to be blocked", NetworkSecurityGuard.isLoopbackOrPrivateLanHost(h))
        }
    }

    @Test
    fun cleartextGuardBlocksPublicHttpAndAllowsPrivateLanHttp() {
        // Private LAN HTTP allowed
        NetworkSecurityGuard.requireHttpsUnlessPrivateLan("http://127.0.0.1:11434/v1")
        NetworkSecurityGuard.requireHttpsUnlessPrivateLan("http://localhost:1234/v1")
        NetworkSecurityGuard.requireHttpsUnlessPrivateLan("http://192.168.1.100:11434/v1")
        NetworkSecurityGuard.requireHttpsUnlessPrivateLan("http://10.0.0.2:1234/v1")
        NetworkSecurityGuard.requireHttpsUnlessPrivateLan("http://172.16.0.5:11434/v1")
        NetworkSecurityGuard.requireHttpsUnlessPrivateLan("https://api.deepseek.com/v1")

        // Public / spoofed HTTP must throw SecurityException
        val forbiddenHttpUrls = listOf(
            "http://api.deepseek.com/v1/chat/completions",
            "http://192.168.evil.com:11434/v1",
            "http://172.32.0.1:11434/v1",
            "http://8.8.8.8:11434/v1",
            "http://localhost.attacker.example/v1",
        )
        for (url in forbiddenHttpUrls) {
            try {
                NetworkSecurityGuard.requireHttpsUnlessPrivateLan(url)
                fail("Expected SecurityException for $url")
            } catch (_: SecurityException) {
                // expected
            }
        }

        // OkHttp interceptor on FoxoHttpClient.baseClient blocks public HTTP even before DNS/network
        val client: OkHttpClient = FoxoHttpClient.baseClient
        for (url in forbiddenHttpUrls) {
            val req = Request.Builder().url(url).get().build()
            try {
                client.newCall(req).execute().close()
                fail("Expected IOException from OkHttp cleartext guard for $url")
            } catch (e: IOException) {
                assertTrue("Unexpected error message: ${e.message}", e.message.orEmpty().contains("安全拦截"))
            }
        }

        // FoxoHttpClient.httpsOnlyClient blocks even loopback HTTP
        val httpsOnly = FoxoHttpClient.httpsOnlyClient
        try {
            httpsOnly.newCall(Request.Builder().url("http://127.0.0.1:11434/api/tags").get().build()).execute().close()
            fail("Expected IOException on httpsOnlyClient for loopback HTTP")
        } catch (e: IOException) {
            assertTrue(e.message.orEmpty().contains("安全拦截"))
        }
    }

    @Test
    fun detectOllamaPrioritizesLoadedNonEmbeddingModelsAndSkipsEmbeddings() {
        val server = TinyLoopbackHttpServer(
            mapOf(
                "/api/ps" to (200 to """{"models":[{"name":"nomic-embed-text:latest"},{"name":"qwen2.5:7b"}]}"""),
                "/api/tags" to (
                    200 to """{"models":[{"name":"bge-m3:latest"},{"name":"llama3.2:3b"},{"name":"qwen2.5:7b"},{"name":"nomic-embed-text:latest"}]}"""
                    ),
            ),
        )
        server.use { srv ->
            val translator = AiTranslator()
            val res = translator.detectLocalAiService(
                backend = LOCAL_AI_BACKEND_OLLAMA,
                hostOrUrl = "127.0.0.1:${srv.port}",
                timeoutMs = 2000L,
            )
            assertTrue(res.ok)
            assertTrue(res.running)
            assertEquals(LOCAL_AI_BACKEND_OLLAMA, res.backend)
            assertEquals("http://127.0.0.1:${srv.port}/v1", res.baseUrl)
            assertEquals("qwen2.5:7b", res.recommendedModel)
            assertEquals("qwen2.5:7b", res.models.first())
            assertTrue(res.loadedModels.contains("qwen2.5:7b"))
            // Embedding models must be pushed after chat models
            val idxChat2 = res.models.indexOf("llama3.2:3b")
            val idxEmb = res.models.indexOf("nomic-embed-text:latest")
            assertTrue("Chat model should rank ahead of embedding model", idxChat2 in 0 until idxEmb)
        }
    }

    @Test
    fun detectLmStudioReadsV0StateAndTypeAndDeprioritizesEmbeddings() {
        val server = TinyLoopbackHttpServer(
            mapOf(
                "/api/v0/models" to (
                    200 to """{"data":[{"id":"text-embedding-bge-small","type":"embeddings","state":"loaded"},{"id":"my-loaded-llm","type":"llm","state":"loaded"},{"id":"other-llm","type":"llm","state":"not-loaded"}]}"""
                    ),
                "/v1/models" to (
                    200 to """{"data":[{"id":"text-embedding-bge-small"},{"id":"my-loaded-llm"},{"id":"other-llm"}]}"""
                    ),
            ),
        )
        server.use { srv ->
            val translator = AiTranslator()
            val res = translator.detectLocalAiService(
                backend = LOCAL_AI_BACKEND_LMSTUDIO,
                hostOrUrl = "http://127.0.0.1:${srv.port}",
                timeoutMs = 2000L,
            )
            assertTrue(res.ok)
            assertTrue(res.running)
            assertEquals(LOCAL_AI_BACKEND_LMSTUDIO, res.backend)
            assertEquals("http://127.0.0.1:${srv.port}/v1", res.baseUrl)
            assertEquals("my-loaded-llm", res.recommendedModel)
            assertEquals("my-loaded-llm", res.models.first())
            assertTrue("my-loaded-llm" in res.loadedModels)
            assertTrue(res.models.indexOf("other-llm") < res.models.indexOf("text-embedding-bge-small"))
        }
    }

    @Test
    fun detectLocalAiRejectsPublicHttpAndReportsLanUnreachableHint() {
        val translator = AiTranslator()
        val pubBlocked = translator.detectLocalAiService(
            backend = LOCAL_AI_BACKEND_OLLAMA,
            hostOrUrl = "http://192.168.evil.com:11434",
            timeoutMs = 1000L,
        )
        assertFalse(pubBlocked.ok)
        assertFalse(pubBlocked.running)
        assertTrue(pubBlocked.error.contains("局域网"))

        // Bind then close an ephemeral loopback port to get a guaranteed-unreachable port
        val unusedPort = ServerSocket(0, 1, InetAddress.getByName("127.0.0.1")).use { it.localPort }
        val unreachable = translator.detectLocalAiService(
            backend = LOCAL_AI_BACKEND_OLLAMA,
            hostOrUrl = "127.0.0.1:$unusedPort",
            timeoutMs = 800L,
        )
        assertFalse(unreachable.ok)
        assertFalse(unreachable.running)
        assertTrue(unreachable.error.contains("未检测到本机 Ollama"))
    }

    @Test
    fun translateChunkAllowsEmptyApiKeyOnPrivateLanAndBlocksPublicHttp() {
        val server = TinyLoopbackHttpServer(
            mapOf(
                "/v1/chat/completions" to (
                    200 to """{"choices":[{"message":{"content":"{\"0\":\"设置\"}"}}]}"""
                    ),
            ),
        )
        server.use { srv ->
            val translator = AiTranslator()
            val localSettings = FoxoSettings(
                ai = AiConfig(
                    baseUrl = "http://127.0.0.1:${srv.port}/v1",
                    apiKey = "",
                    model = "local-model",
                ),
                aiMode = "local",
            )
            val okRes = translator.translateChunk(
                batch = listOf(IndexedText(0, "設定")),
                staticSystemPrompt = AiPromptBuilder.buildStaticSystemPrompt("ja", "zh-CN", isBatch = true),
                settings = localSettings,
            )
            assertEquals("设置", okRes.translations[0])
            assertEquals("", okRes.error)

            val publicHttpSettings = FoxoSettings(
                ai = AiConfig(
                    baseUrl = "http://api.deepseek.com/v1",
                    apiKey = "sk-test",
                    model = "deepseek-flash",
                ),
            )
            val blockedRes = translator.translateChunk(
                batch = listOf(IndexedText(0, "設定")),
                staticSystemPrompt = AiPromptBuilder.buildStaticSystemPrompt("ja", "zh-CN", isBatch = true),
                settings = publicHttpSettings,
            )
            assertTrue(blockedRes.translations.isEmpty())
            assertTrue(blockedRes.error.contains("HTTP"))
        }
    }

    @Test
    fun discoverLanHostsPrioritizesPreferredEmulatorLoopbackAndPrivateSubnetsOnly() {
        // Regular Wi-Fi subnet + public IP (public IP must be ignored) + self IP excluded
        val hosts = LanAiDiscovery.discoverLanHosts(
            localIpv4s = listOf("192.168.1.42", "8.8.8.8", "172.32.0.5"),
            preferredHost = "192.168.1.100",
        )
        assertEquals("192.168.1.100", hosts[0])
        assertEquals("127.0.0.1", hosts[1])
        assertFalse("Self IP must be excluded", "192.168.1.42" in hosts)
        assertTrue("Sibling IP 192.168.1.1 expected", "192.168.1.1" in hosts)
        assertTrue("Sibling IP 192.168.1.254 expected", "192.168.1.254" in hosts)
        assertFalse("Public IP subnet must never be scanned", hosts.any { it.startsWith("8.8.8.") })
        assertFalse("Non-RFC1918 172.32.x must never be scanned", hosts.any { it.startsWith("172.32.") })

        // Android Emulator NAT subnet 10.0.2.15 must prioritize 10.0.2.2 before 127.0.0.1
        val emuHosts = LanAiDiscovery.discoverLanHosts(
            localIpv4s = listOf("10.0.2.15"),
            preferredHost = "",
        )
        assertEquals("10.0.2.2", emuHosts[0])
        assertEquals("127.0.0.1", emuHosts[1])
        assertFalse("Self IP 10.0.2.15 must be excluded", "10.0.2.15" in emuHosts)
        // Disallowed public HTTP preferredHost must be ignored by discoverLanHosts
        val filteredPref = LanAiDiscovery.discoverLanHosts(
            localIpv4s = emptyList(),
            preferredHost = "http://192.168.evil.com:1234",
        )
        assertEquals(listOf("127.0.0.1"), filteredPref)
    }

    @Test
    fun discoverAndDetectFindsMockLmStudioWithZeroIpTypedAndSkipsClosedPorts() = runBlocking {
        val closedPort = ServerSocket(0, 1, InetAddress.getByName("127.0.0.1")).use { it.localPort }
        val server = TinyLoopbackHttpServer(
            mapOf(
                "/api/v0/models" to (
                    200 to """{"data":[{"id":"bge-embed","type":"embeddings","state":"loaded"},{"id":"local-chat-8b","type":"llm","state":"loaded"}]}"""
                    ),
                "/v1/models" to (
                    200 to """{"data":[{"id":"bge-embed"},{"id":"local-chat-8b"}]}"""
                    ),
            ),
        )
        server.use { srv ->
            val translator = AiTranslator()
            val progressLogs = ArrayList<String>()
            val res = LanAiDiscovery.discoverAndDetectLocalAiService(
                translator = translator,
                backend = LOCAL_AI_BACKEND_LMSTUDIO,
                preferredHost = "",
                onProgress = { progressLogs.add(it) },
                candidateHostsOverride = listOf(
                    "127.0.0.1:$closedPort",
                    "127.0.0.1:${srv.port}",
                ),
            )
            assertTrue(res.ok)
            assertTrue(res.running)
            assertEquals(LOCAL_AI_BACKEND_LMSTUDIO, res.backend)
            assertEquals("http://127.0.0.1:${srv.port}/v1", res.baseUrl)
            assertEquals("127.0.0.1:${srv.port}", res.discoveredHost)
            assertEquals("local-chat-8b", res.recommendedModel)
            assertTrue(progressLogs.isNotEmpty())
        }
    }

    @Test
    fun discoverAndDetectHandlesZeroModelsRunningAndNoServiceFound() = runBlocking {
        // Case 1: Service running with 0 loaded/available models
        val emptyServer = TinyLoopbackHttpServer(
            mapOf(
                "/api/v0/models" to (200 to """{"data":[]}"""),
                "/v1/models" to (200 to """{"data":[]}"""),
            ),
        )
        emptyServer.use { srv ->
            val translator = AiTranslator()
            val res = LanAiDiscovery.discoverAndDetectLocalAiService(
                translator = translator,
                backend = LOCAL_AI_BACKEND_LMSTUDIO,
                preferredHost = "",
                candidateHostsOverride = listOf("127.0.0.1:${srv.port}"),
            )
            assertFalse(res.ok)
            assertTrue(res.running)
            assertEquals("127.0.0.1:${srv.port}", res.discoveredHost)
            assertTrue(res.error.contains("尚未加载"))
        }

        // Case 2: No service found at all
        val unusedPort = ServerSocket(0, 1, InetAddress.getByName("127.0.0.1")).use { it.localPort }
        val notFound = LanAiDiscovery.discoverAndDetectLocalAiService(
            translator = AiTranslator(),
            backend = LOCAL_AI_BACKEND_LMSTUDIO,
            preferredHost = "",
            candidateHostsOverride = listOf("127.0.0.1"),
            portOverride = unusedPort,
        )
        assertFalse(notFound.ok)
        assertFalse(notFound.running)
        assertTrue(notFound.error.contains("未在局域网内检测到 LM Studio"))
    }

    @Test
    fun resolveAiChunkStrategyForcesSingleSlotOnLoopbackAndPrivateLan() {
        val localLoopback = AiPromptBuilder.resolveAiChunkStrategy(
            baseUrl = "http://127.0.0.1:1234/v1",
            turboMode = true,
            turboChunkSize = 6,
            maxConcurrency = 8,
        )
        assertEquals(1, localLoopback.maxConcurrency)
        assertEquals(18, localLoopback.chunkSize)
        assertEquals(120, localLoopback.longTextLen)

        val privateLan = AiPromptBuilder.resolveAiChunkStrategy(
            baseUrl = "http://192.168.1.50:11434/v1",
            turboMode = false,
            turboChunkSize = 4,
            maxConcurrency = 12,
        )
        assertEquals(1, privateLan.maxConcurrency)
        assertEquals(18, privateLan.chunkSize)
        assertEquals(120, privateLan.longTextLen)

        val cloud = AiPromptBuilder.resolveAiChunkStrategy(
            baseUrl = "https://api.deepseek.com/v1",
            turboMode = true,
            turboChunkSize = 6,
            maxConcurrency = 8,
        )
        assertEquals(8, cloud.maxConcurrency)
        assertEquals(6, cloud.chunkSize)
    }

    @Test
    fun thinkTagStrippingHandlesSplitStreamingChunksAndUnclosedTags() {
        val extractor = IncrementalJsonPairExtractor()
        val rawStream = "<think>Let's draft {\"0\":\"WRONG\"} first.</think>\n{\"0\":\"正确译文\",\"1\":\"第二条\"}"
        val emitted = ArrayList<Pair<String, String>>()
        // Feed 2 characters at a time to stress tag boundary splitting
        var i = 0
        while (i < rawStream.length) {
            val piece = rawStream.substring(i, minOf(i + 2, rawStream.length))
            emitted.addAll(extractor.feed(piece))
            i += 2
        }
        emitted.addAll(extractor.finish())
        assertEquals(listOf("0" to "正确译文", "1" to "第二条"), emitted)

        // Unclosed <think> should never emit JSON inside reasoning
        val unclosedExtractor = IncrementalJsonPairExtractor()
        assertTrue(unclosedExtractor.feed("<think>{\"0\":\"bad\"}").isEmpty())
        assertTrue(unclosedExtractor.finish().isEmpty())

        // extractJsonObject strips both closed and trailing unclosed <think> blocks
        val parsed = AiPromptBuilder.extractJsonObject(
            "<THINK>ignore {\"0\":\"nope\"}</THINK>{\"0\":\"ok\"}<think>truncated",
        )
        assertEquals("ok", parsed?.optString("0"))
    }

    @Test
    fun translateChunkRetriesOnHttp422AndStripsInlineThinkTags() {
        val callCount = java.util.concurrent.atomic.AtomicInteger(0)
        val server = object : AutoCloseable {
            val serverSocket = ServerSocket(0, 16, InetAddress.getByName("127.0.0.1"))
            val port: Int get() = serverSocket.localPort
            private val executor = Executors.newSingleThreadExecutor()

            @Volatile
            private var running = true

            init {
                executor.submit {
                    while (running) {
                        val sock = try {
                            serverSocket.accept()
                        } catch (_: Exception) {
                            break
                        }
                        try {
                            sock.soTimeout = 2000
                            val reader = BufferedReader(InputStreamReader(sock.getInputStream(), Charsets.UTF_8))
                            reader.readLine() ?: continue
                            while (true) {
                                val h = reader.readLine() ?: break
                                if (h.isEmpty()) break
                            }
                            val nCall = callCount.incrementAndGet()
                            val (code, status, body) = if (nCall == 1) {
                                Triple(422, "Unprocessable Entity", """{"error":{"message":"validation error"}}""")
                            } else {
                                Triple(
                                    200,
                                    "OK",
                                    """{"choices":[{"message":{"content":"<think>{\"0\":\"wrong\"}</think>{\"0\":\"设置\"}"}}]}""",
                                )
                            }
                            val bodyBytes = body.toByteArray(Charsets.UTF_8)
                            val resp = "HTTP/1.1 $code $status\r\n" +
                                "Content-Type: application/json; charset=utf-8\r\n" +
                                "Content-Length: ${bodyBytes.size}\r\n" +
                                "Connection: close\r\n\r\n"
                            sock.getOutputStream().write(resp.toByteArray(Charsets.UTF_8))
                            sock.getOutputStream().write(bodyBytes)
                            sock.getOutputStream().flush()
                        } catch (_: Exception) {
                        } finally {
                            runCatching { sock.close() }
                        }
                    }
                }
            }

            override fun close() {
                running = false
                runCatching { serverSocket.close() }
                executor.shutdownNow()
            }
        }

        server.use { srv ->
            val translator = AiTranslator()
            val settings = FoxoSettings(
                ai = AiConfig(
                    baseUrl = "http://127.0.0.1:${srv.port}/v1",
                    apiKey = "",
                    model = "qwen3-local",
                ),
                aiMode = "local",
            )
            val res = translator.translateChunk(
                batch = listOf(IndexedText(0, "設定")),
                staticSystemPrompt = AiPromptBuilder.buildStaticSystemPrompt("ja", "zh-CN", isBatch = true),
                settings = settings,
                includeUsage = true,
            )
            assertEquals(2, callCount.get())
            assertEquals("设置", res.translations[0])
            assertEquals("", res.error)
        }
    }

    @Test
    fun formatHostTargetBracketsBareIpv6Literals() {
        assertEquals("[::1]", LanAiDiscovery.formatHostTarget("::1", null))
        assertEquals("[::1]:1234", LanAiDiscovery.formatHostTarget("::1", 1234))
        assertEquals("[::1]:11434", LanAiDiscovery.formatHostTarget("[::1]", 11434))
        assertEquals("[::1]:8080", LanAiDiscovery.formatHostTarget("[::1]:8080", 1234))
        assertEquals("192.168.1.10:1234", LanAiDiscovery.formatHostTarget("192.168.1.10", 1234))
    }
}
