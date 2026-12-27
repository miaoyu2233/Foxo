package com.foxo.android.translation

import com.foxo.android.config.LOCAL_AI_BACKEND_LMSTUDIO
import com.foxo.android.config.defaultPortForLocalBackend
import com.foxo.android.config.normalizeLocalAiBackend
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.cancel
import kotlinx.coroutines.coroutineScope
import kotlinx.coroutines.currentCoroutineContext
import kotlinx.coroutines.ensureActive
import kotlinx.coroutines.launch
import kotlinx.coroutines.sync.Semaphore
import kotlinx.coroutines.sync.withPermit
import kotlinx.coroutines.withContext
import java.net.Inet4Address
import java.net.InetSocketAddress
import java.net.NetworkInterface
import java.net.Proxy
import java.net.Socket
import java.net.URI
import java.util.Collections
import java.util.concurrent.ConcurrentHashMap
import java.util.concurrent.atomic.AtomicReference

object LanAiDiscovery {
    private const val MAX_SUBNETS = 2
    private const val MAX_LAN_HOSTS = 512
    private const val PRIORITY_TCP_TIMEOUT_MS = 300
    private const val SCAN_TCP_TIMEOUT_MS = 260
    private const val DETECT_HTTP_TIMEOUT_MS = 1800L
    private const val MAX_SCAN_CONCURRENCY = 64

    fun enumeratePrivateInterfaceIpv4s(): List<String> {
        val out = LinkedHashSet<String>()
        try {
            val ifaces = NetworkInterface.getNetworkInterfaces() ?: return emptyList()
            while (ifaces.hasMoreElements()) {
                val nif = ifaces.nextElement() ?: continue
                val isUp = runCatching { nif.isUp }.getOrDefault(false)
                val isLoopback = runCatching { nif.isLoopback }.getOrDefault(true)
                if (!isUp || isLoopback) continue
                val addrs = nif.inetAddresses ?: continue
                while (addrs.hasMoreElements()) {
                    val addr = addrs.nextElement() ?: continue
                    if (addr is Inet4Address && !addr.isLoopbackAddress) {
                        val ip = addr.hostAddress?.trim().orEmpty()
                        if (NetworkSecurityGuard.isLoopbackOrPrivateLanHost(ip)) {
                            out.add(ip)
                        }
                    }
                }
            }
        } catch (_: Exception) {
        }
        return out.toList()
    }

    /**
     * Pure helper building prioritized private-LAN/loopback candidate hosts:
     * 1. Preferred host (only if non-blank and valid private LAN / loopback, or explicit https host).
     * 2. Android Emulator host bridge `10.0.2.2` whenever a local interface is in `10.0.2.x`.
     * 3. Loopback `127.0.0.1`.
     * 4. Sibling `/24` IPs (`a.b.c.1..254`, excluding self) across up to 2 private IPv4 subnets (capped at 512).
     */
    fun discoverLanHosts(
        localIpv4s: List<String>,
        preferredHost: String = "",
    ): List<String> {
        val candidates = LinkedHashSet<String>()
        val selfIps = HashSet<String>()

        // 1. Preferred host first (accept bare host, host:port, or full URL if private/https)
        val cleanPref = preferredHost.trim()
        if (cleanPref.isNotEmpty() && isAllowedPreferredEntry(cleanPref)) {
            candidates.add(cleanPref)
        }

        // Collect valid non-loopback private interface IPs
        val validPrivateIfaces = ArrayList<Pair<String, IntArray>>()
        for (rawIp in localIpv4s) {
            val ip = rawIp.trim()
            if (ip.isEmpty()) continue
            val octets = NetworkSecurityGuard.parseStrictIpv4Octets(ip) ?: continue
            if (octets[0] == 127) continue
            if (!NetworkSecurityGuard.isLoopbackOrPrivateLanHost(ip)) continue
            selfIps.add(ip)
            validPrivateIfaces.add(ip to octets)
        }

        // 2. Android Emulator NAT bridge (10.0.2.x -> 10.0.2.2)
        val onEmulatorNat = validPrivateIfaces.any { (_, o) -> o[0] == 10 && o[1] == 0 && o[2] == 2 }
        if (onEmulatorNat && "10.0.2.2" !in selfIps) {
            candidates.add("10.0.2.2")
        }

        // 3. On-device loopback
        candidates.add("127.0.0.1")

        // 4. Sibling /24 IPs across at most MAX_SUBNETS unique private subnets
        val seenSubnets = HashSet<String>()
        var addedLan = 0
        for ((_, octets) in validPrivateIfaces) {
            if (seenSubnets.size >= MAX_SUBNETS || addedLan >= MAX_LAN_HOSTS) break
            val prefix = "${octets[0]}.${octets[1]}.${octets[2]}"
            if (!seenSubnets.add(prefix)) continue
            for (last in 1..254) {
                if (addedLan >= MAX_LAN_HOSTS) break
                val ip = "$prefix.$last"
                if (ip in selfIps) continue
                if (!NetworkSecurityGuard.isLoopbackOrPrivateLanHost(ip)) continue
                if (candidates.add(ip)) {
                    addedLan++
                }
            }
        }
        return candidates.toList()
    }

    private fun normalizeBareHostForUri(entry: String): String {
        val raw = entry.trim()
        if (raw.startsWith("http://", ignoreCase = true) ||
            raw.startsWith("https://", ignoreCase = true)
        ) {
            return raw
        }
        val bracketed = if (!raw.startsWith("[") && raw.count { it == ':' } >= 2) {
            "[$raw]"
        } else {
            raw
        }
        return "http://$bracketed"
    }

    private fun isAllowedPreferredEntry(entry: String): Boolean {
        val withScheme = normalizeBareHostForUri(entry)
        val uri = try {
            URI(withScheme)
        } catch (_: Exception) {
            return false
        }
        val scheme = uri.scheme?.lowercase().orEmpty()
        val host = uri.host?.trim().orEmpty()
        if (host.isEmpty()) return false
        return if (scheme == "https") {
            true
        } else {
            scheme == "http" && NetworkSecurityGuard.isLoopbackOrPrivateLanHost(host)
        }
    }

    private fun parseHostAndPort(entry: String, defaultPort: Int): Pair<String, Int>? {
        val raw = entry.trim()
        if (raw.isEmpty()) return null
        val withScheme = normalizeBareHostForUri(raw)
        val uri = try {
            URI(withScheme)
        } catch (_: Exception) {
            return null
        }
        val scheme = uri.scheme?.lowercase().orEmpty()
        val rawHost = uri.host?.trim().orEmpty()
        if (rawHost.isEmpty()) return null
        val host = if (rawHost.startsWith("[") && rawHost.endsWith("]")) {
            rawHost.substring(1, rawHost.length - 1)
        } else {
            rawHost
        }
        val port = when {
            uri.port > 0 -> uri.port
            scheme == "https" -> 443
            else -> defaultPort
        }
        return host to port
    }

    private fun tcpPortOpen(
        host: String,
        port: Int,
        timeoutMs: Int,
        activeSockets: MutableSet<Socket>? = null,
    ): Boolean {
        val sock = Socket(Proxy.NO_PROXY)
        activeSockets?.add(sock)
        return try {
            sock.use { s ->
                s.connect(InetSocketAddress(host, port), timeoutMs)
                true
            }
        } catch (_: Exception) {
            false
        } finally {
            activeSockets?.remove(sock)
        }
    }

    internal fun formatHostTarget(entry: String, portOverride: Int?): String {
        val trimmed = entry.trim()
        if (trimmed.startsWith("http://", ignoreCase = true) ||
            trimmed.startsWith("https://", ignoreCase = true)
        ) {
            return trimmed
        }
        val isBareIpv6 = !trimmed.startsWith("[") && trimmed.count { it == ':' } >= 2
        if (portOverride == null || portOverride <= 0) {
            return if (isBareIpv6) "[$trimmed]" else trimmed
        }
        if (isBareIpv6) {
            return "[$trimmed]:$portOverride"
        }
        if (':' in trimmed && !trimmed.startsWith("[")) {
            return trimmed
        }
        if (trimmed.startsWith("[") && trimmed.contains("]:")) {
            return trimmed
        }
        return "$trimmed:$portOverride"
    }

    suspend fun discoverAndDetectLocalAiService(
        translator: AiTranslator,
        backend: String,
        preferredHost: String = "",
        onProgress: ((String) -> Unit)? = null,
        candidateHostsOverride: List<String>? = null,
        portOverride: Int? = null,
    ): LocalAiDetectResult = withContext(Dispatchers.IO) {
        val normBackend = normalizeLocalAiBackend(backend)
        val defaultPort = portOverride?.takeIf { it > 0 } ?: defaultPortForLocalBackend(normBackend)
        val backendLabel = if (normBackend == LOCAL_AI_BACKEND_LMSTUDIO) "LM Studio" else "Ollama"

        // If user explicitly entered a disallowed public HTTP host, fail fast with clear security error
        val cleanPref = preferredHost.trim()
        if (cleanPref.isNotEmpty() && !isAllowedPreferredEntry(cleanPref)) {
            return@withContext translator.detectLocalAiService(
                backend = normBackend,
                hostOrUrl = cleanPref,
                timeoutMs = DETECT_HTTP_TIMEOUT_MS,
            )
        }

        val allCandidates = if (candidateHostsOverride != null) {
            candidateHostsOverride
                .map { it.trim() }
                .filter { it.isNotEmpty() && isAllowedPreferredEntry(it) }
                .distinct()
        } else {
            discoverLanHosts(
                localIpv4s = enumeratePrivateInterfaceIpv4s(),
                preferredHost = cleanPref,
            )
        }

        // Partition priority hosts (preferred, emulator 10.0.2.2, 127.0.0.1) vs /24 LAN scan hosts
        val prioritySet = LinkedHashSet<String>()
        if (cleanPref.isNotEmpty() && cleanPref in allCandidates) prioritySet.add(cleanPref)
        if ("10.0.2.2" in allCandidates) prioritySet.add("10.0.2.2")
        if ("127.0.0.1" in allCandidates) prioritySet.add("127.0.0.1")

        val priorityHosts = allCandidates.filter { it in prioritySet }
        val scanHosts = allCandidates.filter { it !in prioritySet }

        var fallbackRunning: LocalAiDetectResult? = null

        onProgress?.invoke("正在自动扫描局域网内的 $backendLabel...")

        // Step A: Fast check priority hosts
        for (entry in priorityHosts) {
            currentCoroutineContext().ensureActive()
            val targetStr = formatHostTarget(entry, portOverride)
            val hp = parseHostAndPort(targetStr, defaultPort) ?: continue
            if (!tcpPortOpen(hp.first, hp.second, PRIORITY_TCP_TIMEOUT_MS)) continue
            val res = translator.detectLocalAiService(
                backend = normBackend,
                hostOrUrl = targetStr,
                timeoutMs = DETECT_HTTP_TIMEOUT_MS,
            )
            if (res.ok) {
                return@withContext res
            }
            if (res.running && fallbackRunning == null) {
                fallbackRunning = res
            }
        }

        // Step B: Parallel bounded /24 LAN scan with immediate sibling cancellation on first verified ok service
        if (scanHosts.isNotEmpty()) {
            val foundOk = AtomicReference<LocalAiDetectResult?>(null)
            val foundRunning = AtomicReference<LocalAiDetectResult?>(fallbackRunning)
            val sem = Semaphore(MAX_SCAN_CONCURRENCY)
            val activeSockets = Collections.newSetFromMap(ConcurrentHashMap<Socket, Boolean>())

            fun closeActiveSockets() {
                for (s in activeSockets.toList()) {
                    runCatching { s.close() }
                }
                activeSockets.clear()
            }

            try {
                coroutineScope {
                    val scanJob = launch {
                        val scanScope = this
                        for (entry in scanHosts) {
                            launch(Dispatchers.IO) {
                                if (foundOk.get() != null) return@launch
                                sem.withPermit {
                                    currentCoroutineContext().ensureActive()
                                    if (foundOk.get() != null) return@withPermit
                                    val targetStr = formatHostTarget(entry, portOverride)
                                    val hp = parseHostAndPort(targetStr, defaultPort) ?: return@withPermit
                                    if (!tcpPortOpen(hp.first, hp.second, SCAN_TCP_TIMEOUT_MS, activeSockets)) {
                                        return@withPermit
                                    }
                                    if (foundOk.get() != null) return@withPermit
                                    val res = translator.detectLocalAiService(
                                        backend = normBackend,
                                        hostOrUrl = targetStr,
                                        timeoutMs = DETECT_HTTP_TIMEOUT_MS,
                                    )
                                    if (res.ok) {
                                        if (foundOk.compareAndSet(null, res)) {
                                            scanScope.cancel()
                                            closeActiveSockets()
                                        }
                                    } else if (res.running) {
                                        foundRunning.compareAndSet(null, res)
                                    }
                                }
                            }
                        }
                    }
                    scanJob.join()
                }
            } catch (ce: CancellationException) {
                closeActiveSockets()
                throw ce
            } finally {
                closeActiveSockets()
            }

            foundOk.get()?.let { return@withContext it }
            foundRunning.get()?.let { fallbackRunning = it }
        }

        if (fallbackRunning != null) {
            return@withContext fallbackRunning
        }

        val errMsg = if (normBackend == LOCAL_AI_BACKEND_LMSTUDIO) {
            "未在局域网内检测到 LM Studio（端口 $defaultPort），请确认电脑已开启「允许局域网访问（Serve on Local Network）」并放行防火墙，或手动输入电脑 IP。"
        } else {
            "未在局域网内检测到 Ollama（端口 $defaultPort），请确认电脑已设置 OLLAMA_HOST=0.0.0.0 重启 Ollama 并放行防火墙，或手动输入电脑 IP。"
        }
        LocalAiDetectResult(
            ok = false,
            running = false,
            backend = normBackend,
            baseUrl = "",
            discoveredHost = "",
            error = errMsg,
        )
    }
}
