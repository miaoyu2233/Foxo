package com.foxo.android.translation

import okhttp3.Interceptor
import okhttp3.Response
import java.io.IOException
import java.net.URI

/**
 * Enforces strict private-network-only cleartext HTTP policy at the application layer.
 * Because Android's network_security_config.xml cannot express RFC1918 CIDR ranges,
 * cleartext traffic is enabled in XML and strictly gated here on every OkHttpClient so
 * no public domain or public IP can ever receive a plaintext http:// request.
 */
object NetworkSecurityGuard {

    /**
     * Returns true ONLY for loopback (localhost, ::1, 127.0.0.0/8),
     * RFC1918 private LAN IPv4 (10.0.0.0/8, 172.16.0.0/12, 192.168.0.0/16),
     * or IPv4 link-local (169.254.0.0/16).
     * Strictly parses numeric IPv4 octets to prevent spoofed hostnames like "192.168.evil.com".
     */
    fun isLoopbackOrPrivateLanHost(rawHost: String?): Boolean {
        val trimmed = rawHost?.trim()?.lowercase().orEmpty()
        if (trimmed.isEmpty()) return false
        val host = if (trimmed.startsWith("[") && trimmed.endsWith("]")) {
            trimmed.substring(1, trimmed.length - 1)
        } else {
            trimmed
        }
        if (host == "localhost" || host == "::1" || host == "0:0:0:0:0:0:0:1") {
            return true
        }
        val octets = parseStrictIpv4Octets(host) ?: return false
        val a = octets[0]
        val b = octets[1]
        return when {
            a == 127 -> true // 127.0.0.0/8 loopback
            a == 10 -> true // 10.0.0.0/8 RFC1918
            a == 172 && b in 16..31 -> true // 172.16.0.0/12 RFC1918
            a == 192 && b == 168 -> true // 192.168.0.0/16 RFC1918
            a == 169 && b == 254 -> true // 169.254.0.0/16 link-local
            else -> false
        }
    }

    fun parseStrictIpv4Octets(host: String): IntArray? {
        if (host.isEmpty() || host.length > 15) return null
        val parts = host.split('.')
        if (parts.size != 4) return null
        val out = IntArray(4)
        for (i in 0..3) {
            val p = parts[i]
            if (p.isEmpty() || p.length > 3) return null
            // Reject leading zeros (e.g. 010) to avoid octal interpretation ambiguities
            if (p.length > 1 && p[0] == '0') return null
            for (ch in p) {
                if (ch !in '0'..'9') return null
            }
            val v = p.toIntOrNull() ?: return null
            if (v !in 0..255) return null
            out[i] = v
        }
        return out
    }

    fun isLoopbackOrPrivateLanUrl(url: String?): Boolean {
        val raw = url?.trim().orEmpty()
        if (raw.isEmpty()) return false
        val uri = try {
            URI(raw)
        } catch (_: Exception) {
            return false
        }
        val scheme = uri.scheme?.lowercase().orEmpty()
        if (scheme != "http" && scheme != "https") return false
        return isLoopbackOrPrivateLanHost(uri.host)
    }

    fun requireHttpsUnlessPrivateLan(url: String?) {
        val raw = url?.trim().orEmpty()
        if (raw.isEmpty()) {
            throw SecurityException("请求地址不能为空")
        }
        val uri = try {
            URI(raw)
        } catch (e: Exception) {
            throw SecurityException("无效的接口地址: $raw", e)
        }
        val scheme = uri.scheme?.lowercase().orEmpty()
        val host = uri.host.orEmpty()
        if (host.isBlank()) {
            throw SecurityException("接口地址缺少有效主机名")
        }
        when (scheme) {
            "https" -> return
            "http" -> {
                if (!isLoopbackOrPrivateLanHost(host)) {
                    throw SecurityException(
                        "出于安全限制，公网地址禁止使用明文 HTTP（仅本机或局域网私有 IP 允许 HTTP）: $host",
                    )
                }
            }
            else -> throw SecurityException("不支持的协议: $scheme")
        }
    }

    fun requireHttpsOnly(url: String?) {
        val raw = url?.trim().orEmpty()
        val uri = try {
            URI(raw)
        } catch (e: Exception) {
            throw SecurityException("无效的请求地址", e)
        }
        val scheme = uri.scheme?.lowercase().orEmpty()
        if (scheme != "https" || uri.host.isNullOrBlank()) {
            throw SecurityException("此接口仅允许使用 HTTPS 安全连接")
        }
    }

    fun createCleartextGuardInterceptor(allowPrivateLanHttp: Boolean = true): Interceptor {
        return Interceptor { chain ->
            val req = chain.request()
            val url = req.url
            val scheme = url.scheme.lowercase()
            val host = url.host
            if (scheme == "http") {
                if (!allowPrivateLanHttp || !isLoopbackOrPrivateLanHost(host)) {
                    throw IOException(
                        "安全拦截：禁止向非局域网地址发送明文 HTTP 请求 ($host)",
                    )
                }
            } else if (scheme != "https") {
                throw IOException("安全拦截：不支持的网络协议 ($scheme)")
            }
            chain.proceed(req)
        }
    }
}
