package com.foxo.android.config

import android.content.Context
import android.security.keystore.KeyGenParameterSpec
import android.security.keystore.KeyProperties
import android.util.Base64
import androidx.compose.runtime.Immutable
import com.foxo.android.translation.NetworkSecurityGuard
import org.json.JSONObject
import java.net.URI
import java.security.KeyStore
import javax.crypto.Cipher
import javax.crypto.KeyGenerator
import javax.crypto.SecretKey
import javax.crypto.spec.GCMParameterSpec

enum class CaptureMode(val wireKey: String) {
    FULLSCREEN("fullscreen"),
    REGION("region"),
    SINGLE_APP("single_app");

    companion object {
        fun fromWireKey(key: String?): CaptureMode =
            entries.firstOrNull { it.wireKey == key } ?: FULLSCREEN
    }
}

enum class TranslationMode(val wireKey: String) {
    ONLINE("online"),
    LOCAL("local");

    companion object {
        fun fromWireKey(key: String?): TranslationMode =
            entries.firstOrNull { it.wireKey == key } ?: ONLINE
    }
}

enum class PerformanceTier(
    val wireKey: String,
    val fullscreenIntervalMs: Long,
    val regionIntervalMs: Long,
    val stableIntervalMs: Long,
    val ocrMaxWidthFull: Int,
    val ocrMaxWidthRegion: Int,
    val maxOrtThreads: Int,
) {
    LOW(
        wireKey = "low",
        fullscreenIntervalMs = 700L,
        regionIntervalMs = 400L,
        stableIntervalMs = 1200L,
        ocrMaxWidthFull = 768,
        ocrMaxWidthRegion = 640,
        maxOrtThreads = 2,
    ),
    STANDARD(
        wireKey = "standard",
        fullscreenIntervalMs = 350L,
        regionIntervalMs = 200L,
        stableIntervalMs = 800L,
        ocrMaxWidthFull = 960,
        ocrMaxWidthRegion = 768,
        maxOrtThreads = 4,
    ),
    HIGH(
        wireKey = "high",
        fullscreenIntervalMs = 150L,
        regionIntervalMs = 100L,
        stableIntervalMs = 500L,
        ocrMaxWidthFull = 1280,
        ocrMaxWidthRegion = 896,
        maxOrtThreads = 0,
    );

    companion object {
        fun fromWireKey(key: String?): PerformanceTier =
            entries.firstOrNull { it.wireKey == key } ?: HIGH
    }
}

enum class MotionLevel(val wireKey: String) {
    PERFORMANCE("performance"),
    BALANCED("balanced"),
    COMFORT("comfort");

    companion object {
        fun fromWireKey(key: String?): MotionLevel =
            entries.firstOrNull { it.wireKey == key } ?: COMFORT
    }
}

data class AiPreset(
    val name: String,
    val baseUrl: String,
    val model: String,
    val consoleUrl: String = "",
)

val FOXO_AI_PRESETS: List<AiPreset> = listOf(
    AiPreset("DeepSeek Flash", "https://api.deepseek.com/v1", "deepseek-flash", "https://platform.deepseek.com/api_keys"),
    AiPreset("百炼 Qwen-Flash", "https://dashscope.aliyuncs.com/compatible-mode/v1", "qwen-flash", "https://bailian.console.aliyun.com/"),
    AiPreset("百炼 Qwen-MT", "https://dashscope.aliyuncs.com/compatible-mode/v1", "qwen-mt-flash", "https://bailian.console.aliyun.com/"),
    AiPreset("豆包", "https://ark.cn-beijing.volces.com/api/v3", "doubao-1-5-lite-32k", "https://console.volcengine.com/ark/region:ark+cn-beijing/apiKey"),
    AiPreset("本地 LM Studio", "http://127.0.0.1:1234/v1", "", "https://lmstudio.ai/"),
    AiPreset("本地 Ollama", "http://localhost:11434/v1", "qwen2.5:7b", "https://ollama.com/download"),
    AiPreset("OpenAI", "https://api.openai.com/v1", "gpt-4o-mini", "https://platform.openai.com/api-keys"),
    AiPreset("OpenRouter", "https://openrouter.ai/api/v1", "openai/gpt-4o-mini", "https://openrouter.ai/keys"),
    AiPreset("OpenCode Zen", "https://opencode.ai/zen/v1", "big-pickle", "https://opencode.ai/zen"),
    AiPreset("Google Gemini", "https://generativelanguage.googleapis.com/v1beta/openai", "gemini-2.5-flash", "https://aistudio.google.com/apikey"),
    AiPreset("xAI Grok", "https://api.x.ai/v1", "grok-4-fast", "https://console.x.ai/"),
    AiPreset("OpenDesign Go", "https://amr-link.open-design.ai/v1", "deepseek-v4.1-flash-eco", "https://open-design.ai/"),
)

fun resolveAiPresetConsoleUrl(baseUrl: String): String {
    val normUrl = baseUrl.trim().trimEnd('/').lowercase()
    if (normUrl.isEmpty()) return ""
    val targetUri = try {
        java.net.URI(normUrl)
    } catch (_: Exception) {
        null
    }
    val targetHost = targetUri?.host?.lowercase().orEmpty()
    val targetPort = targetUri?.port ?: -1
    val targetIsLocal = targetHost == "localhost" || targetHost == "127.0.0.1"

    // Exact URL / prefix match first
    for (preset in FOXO_AI_PRESETS) {
        val pUrl = preset.baseUrl.trim().trimEnd('/').lowercase()
        if (normUrl == pUrl || normUrl.startsWith("$pUrl/")) {
            return preset.consoleUrl.takeIf { it.startsWith("https://") }.orEmpty()
        }
    }

    // Host (+ port for localhost/127.0.0.1) fallback so edited paths/models still match official console
    if (targetHost.isNotEmpty()) {
        for (preset in FOXO_AI_PRESETS) {
            val pUri = try {
                java.net.URI(preset.baseUrl.trim().lowercase())
            } catch (_: Exception) {
                null
            } ?: continue
            val pHost = pUri.host?.lowercase().orEmpty()
            val pPort = pUri.port
            val pIsLocal = pHost == "localhost" || pHost == "127.0.0.1"
            val matched = if (targetIsLocal && pIsLocal) {
                targetPort > 0 && targetPort == pPort
            } else {
                pHost.isNotEmpty() && targetHost == pHost
            }
            if (matched) {
                return preset.consoleUrl.takeIf { it.startsWith("https://") }.orEmpty()
            }
        }
    }
    return ""
}

@Immutable
data class RegionRect(
    val left: Float = 0.10f,
    val top: Float = 0.72f,
    val right: Float = 0.90f,
    val bottom: Float = 0.94f,
) {
    fun normalized(): RegionRect {
        val l = left.coerceIn(0f, 1f)
        val t = top.coerceIn(0f, 1f)
        val r = right.coerceIn(0f, 1f)
        val b = bottom.coerceIn(0f, 1f)
        return RegionRect(
            left = minOf(l, r),
            top = minOf(t, b),
            right = maxOf(l, r),
            bottom = maxOf(t, b),
        )
    }

    fun toJson(): JSONObject = JSONObject().apply {
        put("left", left.toDouble())
        put("top", top.toDouble())
        put("right", right.toDouble())
        put("bottom", bottom.toDouble())
    }

    companion object {
        fun fromJson(obj: JSONObject?): RegionRect {
            if (obj == null) return RegionRect()
            return RegionRect(
                left = obj.optDouble("left", 0.10).toFloat(),
                top = obj.optDouble("top", 0.72).toFloat(),
                right = obj.optDouble("right", 0.90).toFloat(),
                bottom = obj.optDouble("bottom", 0.94).toFloat(),
            ).normalized()
        }
    }
}

const val ANDROID_LOCAL_AI_TUTORIAL_URL = "https://miaoyu2233.github.io/Foxo/?platform=mobile#m-local-ai"
const val LOCAL_AI_DEFAULT_HOST = "127.0.0.1"
const val LOCAL_AI_BACKEND_OLLAMA = "ollama"
const val LOCAL_AI_BACKEND_LMSTUDIO = "lmstudio"

fun normalizeLocalAiBackend(raw: String?): String {
    return when (raw?.trim()?.lowercase()) {
        LOCAL_AI_BACKEND_OLLAMA -> LOCAL_AI_BACKEND_OLLAMA
        LOCAL_AI_BACKEND_LMSTUDIO -> LOCAL_AI_BACKEND_LMSTUDIO
        else -> LOCAL_AI_BACKEND_LMSTUDIO
    }
}

fun defaultPortForLocalBackend(backend: String): Int {
    return if (normalizeLocalAiBackend(backend) == LOCAL_AI_BACKEND_LMSTUDIO) 1234 else 11434
}

fun buildLocalAiBaseUrl(backend: String, hostOrUrl: String): String {
    val normBackend = normalizeLocalAiBackend(backend)
    val defaultPort = defaultPortForLocalBackend(normBackend)
    val raw = hostOrUrl.trim().ifEmpty { LOCAL_AI_DEFAULT_HOST }
    val withScheme = if (raw.startsWith("http://", ignoreCase = true) || raw.startsWith("https://", ignoreCase = true)) {
        raw
    } else {
        val bracketed = if (!raw.startsWith("[") && raw.count { it == ':' } >= 2) {
            "[$raw]"
        } else {
            raw
        }
        "http://$bracketed"
    }
    val uri = try {
        URI(withScheme)
    } catch (_: Exception) {
        return "http://$LOCAL_AI_DEFAULT_HOST:$defaultPort/v1"
    }
    val scheme = uri.scheme?.lowercase()?.takeIf { it == "http" || it == "https" } ?: "http"
    val host = uri.host?.trim().orEmpty().ifEmpty { LOCAL_AI_DEFAULT_HOST }
    val formattedHost = if (':' in host && !host.startsWith("[")) "[$host]" else host
    val portPart = when {
        uri.port > 0 -> ":${uri.port}"
        scheme == "https" -> ""
        else -> ":$defaultPort"
    }
    val rawPath = uri.path.orEmpty().trimEnd('/')
    val apiPath = when {
        rawPath.endsWith("/chat/completions", ignoreCase = true) -> rawPath.removeSuffix("/chat/completions").ifEmpty { "/v1" }
        rawPath.endsWith("/v1", ignoreCase = true) -> rawPath
        rawPath.isEmpty() -> "/v1"
        else -> "$rawPath/v1"
    }
    return "$scheme://$formattedHost$portPart$apiPath"
}

fun inferLocalBackendFromUrl(url: String?): String? {
    val raw = url?.trim().orEmpty()
    if (raw.isEmpty() || !NetworkSecurityGuard.isLoopbackOrPrivateLanUrl(raw)) return null
    val uri = try {
        URI(raw)
    } catch (_: Exception) {
        return null
    }
    return when (uri.port) {
        11434 -> LOCAL_AI_BACKEND_OLLAMA
        1234 -> LOCAL_AI_BACKEND_LMSTUDIO
        else -> null
    }
}

fun extractLocalHostFromUrl(url: String?): String {
    val raw = url?.trim().orEmpty()
    if (raw.isEmpty()) return LOCAL_AI_DEFAULT_HOST
    val uri = try {
        URI(raw)
    } catch (_: Exception) {
        return LOCAL_AI_DEFAULT_HOST
    }
    val host = uri.host?.trim().orEmpty().ifEmpty { return LOCAL_AI_DEFAULT_HOST }
    val port = uri.port
    return if (port > 0 && port != 11434 && port != 1234) "$host:$port" else host
}

@Immutable
data class AiCloudProfile(
    val baseUrl: String = "https://api.deepseek.com/v1",
    val apiKey: String = "",
    val model: String = "deepseek-flash",
) {
    fun toJson(): JSONObject = JSONObject().apply {
        put("base_url", baseUrl)
        put("api_key", apiKey)
        put("model", model)
    }

    companion object {
        fun fromJson(obj: JSONObject?): AiCloudProfile {
            if (obj == null) return AiCloudProfile()
            val defaults = AiCloudProfile()
            return AiCloudProfile(
                baseUrl = obj.optString("base_url", defaults.baseUrl).ifBlank { defaults.baseUrl },
                apiKey = obj.optString("api_key", ""),
                model = obj.optString("model", defaults.model).ifBlank { defaults.model },
            )
        }
    }
}

@Immutable
data class AiConfig(
    val baseUrl: String = "https://api.deepseek.com/v1",
    val apiKey: String = "",
    val model: String = "deepseek-flash",
    val disableThinking: Boolean = true,
    val useGlossary: Boolean = true,
    val turboConcurrency: Boolean = true,
    val maxConcurrency: Int = 8,
    val turboChunkSize: Int = 6,
)

@Immutable
data class FoxoSettings(
    val language: String = "zh",
    val onboardingCompleted: Boolean = false,
    val captureMode: CaptureMode = CaptureMode.FULLSCREEN,
    val translationMode: TranslationMode = TranslationMode.ONLINE,
    val performanceTier: PerformanceTier = PerformanceTier.HIGH,
    val motionLevel: MotionLevel = MotionLevel.COMFORT,
    val ai: AiConfig = AiConfig(),
    val aiMode: String = "cloud",
    val localAiBackend: String = LOCAL_AI_BACKEND_LMSTUDIO,
    val localAiHost: String = "",
    val aiCloudProfile: AiCloudProfile = AiCloudProfile(),
    val activeGamePack: String = "azur_promilia",
    val packFuzzyThreshold: Int = 86,
    val srcLang: String = "ja",
    val destLang: String = "zh-CN",
    val regionRect: RegionRect = RegionRect(),
    val regionOverlayAbove: Boolean = false,
    val adaptiveOverlayColor: Boolean = true,
    val showBorder: Boolean = false,
    val opacityPercent: Int = 80,
    val borderRadiusDp: Int = 4,
    val longPressMs: Long = 1500L,
    val autoDockDim: Boolean = true,
    val enableCache: Boolean = true,
    val autoCheckUpdate: Boolean = true,
    val packRepoSource: String = "",
) {
    fun clamped(): FoxoSettings = copy(
        language = "zh",
        ai = ai.copy(
            maxConcurrency = ai.maxConcurrency.coerceIn(2, 32),
            turboChunkSize = ai.turboChunkSize.coerceIn(1, 12),
        ),
        aiMode = normalizeAiMode(aiMode),
        localAiBackend = normalizeLocalAiBackend(localAiBackend),
        localAiHost = localAiHost.trim(),
        packFuzzyThreshold = packFuzzyThreshold.coerceIn(50, 100),
        srcLang = normalizeSrcLang(srcLang),
        opacityPercent = opacityPercent.coerceIn(30, 80),
        borderRadiusDp = borderRadiusDp.coerceIn(0, 16),
        longPressMs = longPressMs.coerceIn(600L, 3500L),
        regionRect = regionRect.normalized(),
    )

    fun switchAiMode(targetMode: String): FoxoSettings {
        val normTarget = normalizeAiMode(targetMode)
        val curMode = normalizeAiMode(aiMode)
        if (normTarget == curMode) return clamped()
        return if (normTarget == "local") {
            val savedCloud = if (!NetworkSecurityGuard.isLoopbackOrPrivateLanUrl(ai.baseUrl)) {
                AiCloudProfile(
                    baseUrl = ai.baseUrl.ifBlank { aiCloudProfile.baseUrl },
                    apiKey = ai.apiKey,
                    model = ai.model.ifBlank { aiCloudProfile.model },
                )
            } else {
                aiCloudProfile
            }
            val backend = normalizeLocalAiBackend(localAiBackend)
            val host = localAiHost.trim()
            val inferredPrevBackend = inferLocalBackendFromUrl(ai.baseUrl)
            val keepLocalModel = NetworkSecurityGuard.isLoopbackOrPrivateLanUrl(ai.baseUrl) &&
                (inferredPrevBackend == null || inferredPrevBackend == backend)
            copy(
                aiMode = "local",
                localAiBackend = backend,
                localAiHost = host,
                aiCloudProfile = savedCloud,
                ai = ai.copy(
                    baseUrl = buildLocalAiBaseUrl(backend, host.ifEmpty { LOCAL_AI_DEFAULT_HOST }),
                    apiKey = "",
                    model = if (keepLocalModel) ai.model else "",
                ),
            ).clamped()
        } else {
            val restored = aiCloudProfile
            copy(
                aiMode = "cloud",
                ai = ai.copy(
                    baseUrl = restored.baseUrl.ifBlank { "https://api.deepseek.com/v1" },
                    apiKey = restored.apiKey,
                    model = restored.model.ifBlank { "deepseek-flash" },
                ),
            ).clamped()
        }
    }

    fun toJsonString(): String {
        val safe = clamped()
        val aiJson = JSONObject().apply {
            put("base_url", safe.ai.baseUrl)
            put("api_key", safe.ai.apiKey)
            put("model", safe.ai.model)
            put("disable_thinking", safe.ai.disableThinking)
            put("use_glossary", safe.ai.useGlossary)
            put("turbo_concurrency", safe.ai.turboConcurrency)
            put("max_concurrency", safe.ai.maxConcurrency)
            put("turbo_chunk_size", safe.ai.turboChunkSize)
        }
        return JSONObject().apply {
            put("language", safe.language)
            put("onboarding_completed", safe.onboardingCompleted)
            put("capture_mode", safe.captureMode.wireKey)
            put("translation_mode", safe.translationMode.wireKey)
            put("performance_tier", safe.performanceTier.wireKey)
            put("animation_level", safe.motionLevel.wireKey)
            put("ai", aiJson)
            put("ai_mode", safe.aiMode)
            put("local_ai_backend", safe.localAiBackend)
            put("local_ai_host", safe.localAiHost)
            put("ai_cloud_profile", safe.aiCloudProfile.toJson())
            put("active_game_pack", safe.activeGamePack)
            put("pack_fuzzy_threshold", safe.packFuzzyThreshold)
            put("src_lang", safe.srcLang)
            put("dest_lang", safe.destLang)
            put("region_rect", safe.regionRect.toJson())
            put("region_overlay_above", safe.regionOverlayAbove)
            put("adaptive_overlay_color", safe.adaptiveOverlayColor)
            put("overlay_show_border", safe.showBorder)
            put("overlay_opacity", safe.opacityPercent)
            put("overlay_border_radius", safe.borderRadiusDp)
            put("floating_long_press_ms", safe.longPressMs)
            put("floating_auto_dock_dim", safe.autoDockDim)
            put("enable_cache", safe.enableCache)
            put("auto_check_update", safe.autoCheckUpdate)
            put("pack_repo_source", safe.packRepoSource.trim())
        }.toString()
    }

    companion object {
        val SUPPORTED_SRC_LANGS: Set<String> = setOf("ja", "ko", "en")

        fun normalizeSrcLang(raw: String?): String {
            val v = raw?.trim()?.lowercase().orEmpty()
            return if (v in SUPPORTED_SRC_LANGS) v else "ja"
        }

        fun normalizeAiMode(raw: String?): String {
            return if (raw?.trim()?.lowercase() == "local") "local" else "cloud"
        }

        fun fromJsonString(raw: String?): FoxoSettings {
            if (raw.isNullOrBlank()) return FoxoSettings()
            return try {
                val root = JSONObject(raw)
                val aiObj = root.optJSONObject("ai")
                val defaults = FoxoSettings()
                val parsedBaseUrl = aiObj?.optString("base_url", defaults.ai.baseUrl) ?: defaults.ai.baseUrl
                val inferredLocalBackend = inferLocalBackendFromUrl(parsedBaseUrl)
                val rawAiMode = if (root.has("ai_mode")) {
                    normalizeAiMode(root.optString("ai_mode", "cloud"))
                } else if (inferredLocalBackend != null) {
                    "local"
                } else {
                    "cloud"
                }
                val rawLocalBackend = if (root.has("local_ai_backend")) {
                    normalizeLocalAiBackend(root.optString("local_ai_backend", defaults.localAiBackend))
                } else {
                    inferredLocalBackend ?: defaults.localAiBackend
                }
                val rawLocalHost = if (root.has("local_ai_host")) {
                    root.optString("local_ai_host", defaults.localAiHost).trim()
                } else if (inferredLocalBackend != null) {
                    extractLocalHostFromUrl(parsedBaseUrl)
                } else {
                    defaults.localAiHost
                }
                val cloudProfile = AiCloudProfile.fromJson(root.optJSONObject("ai_cloud_profile"))
                FoxoSettings(
                    language = "zh",
                    onboardingCompleted = root.optBoolean("onboarding_completed", defaults.onboardingCompleted),
                    captureMode = CaptureMode.fromWireKey(root.optString("capture_mode", defaults.captureMode.wireKey)),
                    translationMode = TranslationMode.fromWireKey(root.optString("translation_mode", defaults.translationMode.wireKey)),
                    performanceTier = PerformanceTier.fromWireKey(root.optString("performance_tier", defaults.performanceTier.wireKey)),
                    motionLevel = MotionLevel.fromWireKey(root.optString("animation_level", defaults.motionLevel.wireKey)),
                    ai = AiConfig(
                        baseUrl = parsedBaseUrl,
                        apiKey = aiObj?.optString("api_key", defaults.ai.apiKey) ?: defaults.ai.apiKey,
                        model = aiObj?.optString("model", defaults.ai.model) ?: defaults.ai.model,
                        disableThinking = aiObj?.optBoolean("disable_thinking", defaults.ai.disableThinking) ?: defaults.ai.disableThinking,
                        useGlossary = aiObj?.optBoolean("use_glossary", defaults.ai.useGlossary) ?: defaults.ai.useGlossary,
                        turboConcurrency = aiObj?.optBoolean("turbo_concurrency", defaults.ai.turboConcurrency) ?: defaults.ai.turboConcurrency,
                        maxConcurrency = aiObj?.optInt("max_concurrency", defaults.ai.maxConcurrency) ?: defaults.ai.maxConcurrency,
                        turboChunkSize = aiObj?.optInt("turbo_chunk_size", defaults.ai.turboChunkSize) ?: defaults.ai.turboChunkSize,
                    ),
                    aiMode = rawAiMode,
                    localAiBackend = rawLocalBackend,
                    localAiHost = rawLocalHost,
                    aiCloudProfile = cloudProfile,
                    activeGamePack = root.optString("active_game_pack", defaults.activeGamePack),
                    packFuzzyThreshold = root.optInt("pack_fuzzy_threshold", defaults.packFuzzyThreshold),
                    srcLang = normalizeSrcLang(root.optString("src_lang", defaults.srcLang)),
                    destLang = root.optString("dest_lang", defaults.destLang),
                    regionRect = RegionRect.fromJson(root.optJSONObject("region_rect")),
                    regionOverlayAbove = root.optBoolean("region_overlay_above", defaults.regionOverlayAbove),
                    adaptiveOverlayColor = root.optBoolean("adaptive_overlay_color", defaults.adaptiveOverlayColor),
                    showBorder = root.optBoolean("overlay_show_border", defaults.showBorder),
                    opacityPercent = root.optInt("overlay_opacity", defaults.opacityPercent),
                    borderRadiusDp = root.optInt("overlay_border_radius", defaults.borderRadiusDp),
                    longPressMs = root.optLong("floating_long_press_ms", defaults.longPressMs),
                    autoDockDim = root.optBoolean("floating_auto_dock_dim", defaults.autoDockDim),
                    enableCache = root.optBoolean("enable_cache", defaults.enableCache),
                    autoCheckUpdate = root.optBoolean("auto_check_update", defaults.autoCheckUpdate),
                    packRepoSource = root.optString("pack_repo_source", defaults.packRepoSource).trim(),
                ).clamped()
            } catch (_: Exception) {
                FoxoSettings()
            }
        }
    }
}

private object FoxoSecretCipher {
    private const val KEYSTORE_PROVIDER = "AndroidKeyStore"
    private const val KEY_ALIAS = "foxo_api_key_v1"
    private const val TRANSFORMATION = "AES/GCM/NoPadding"
    private const val GCM_TAG_BITS = 128
    private const val PREFIX = "enc_v1:"

    private fun getOrCreateKey(): SecretKey {
        val ks = KeyStore.getInstance(KEYSTORE_PROVIDER).apply { load(null) }
        val existing = ks.getKey(KEY_ALIAS, null) as? SecretKey
        if (existing != null) return existing
        val gen = KeyGenerator.getInstance(KeyProperties.KEY_ALGORITHM_AES, KEYSTORE_PROVIDER)
        val spec = KeyGenParameterSpec.Builder(
            KEY_ALIAS,
            KeyProperties.PURPOSE_ENCRYPT or KeyProperties.PURPOSE_DECRYPT,
        )
            .setBlockModes(KeyProperties.BLOCK_MODE_GCM)
            .setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE)
            .setKeySize(256)
            .build()
        gen.init(spec)
        return gen.generateKey()
    }

    fun encrypt(plain: String): String? {
        if (plain.isEmpty()) return ""
        return try {
            val cipher = Cipher.getInstance(TRANSFORMATION)
            cipher.init(Cipher.ENCRYPT_MODE, getOrCreateKey())
            val iv = cipher.iv
            val ct = cipher.doFinal(plain.toByteArray(Charsets.UTF_8))
            val ivB64 = Base64.encodeToString(iv, Base64.NO_WRAP)
            val ctB64 = Base64.encodeToString(ct, Base64.NO_WRAP)
            "$PREFIX$ivB64:$ctB64"
        } catch (_: Throwable) {
            null
        }
    }

    fun decrypt(stored: String?): String? {
        val raw = stored?.trim().orEmpty()
        if (!raw.startsWith(PREFIX)) return null
        val payload = raw.removePrefix(PREFIX)
        val sep = payload.indexOf(':')
        if (sep <= 0 || sep >= payload.length - 1) return null
        return try {
            val iv = Base64.decode(payload.substring(0, sep), Base64.NO_WRAP)
            val ct = Base64.decode(payload.substring(sep + 1), Base64.NO_WRAP)
            val cipher = Cipher.getInstance(TRANSFORMATION)
            cipher.init(Cipher.DECRYPT_MODE, getOrCreateKey(), GCMParameterSpec(GCM_TAG_BITS, iv))
            String(cipher.doFinal(ct), Charsets.UTF_8)
        } catch (_: Throwable) {
            null
        }
    }
}

class FoxoConfigStore(context: Context) {
    private val prefs = context.applicationContext.getSharedPreferences(PREFS_NAME, Context.MODE_PRIVATE)

    fun load(): FoxoSettings {
        val raw = prefs.getString(KEY_SETTINGS_JSON, null)
        var base = FoxoSettings.fromJsonString(raw)
        var migratedNeedSave = false

        val encKey = prefs.getString(KEY_ENCRYPTED_API_KEY, null)
        if (!encKey.isNullOrBlank()) {
            val decrypted = FoxoSecretCipher.decrypt(encKey)
            if (decrypted != null) {
                base = base.copy(ai = base.ai.copy(apiKey = decrypted))
            }
        } else if (base.ai.apiKey.isNotEmpty()) {
            migratedNeedSave = true
        }

        val encCloudKey = prefs.getString(KEY_ENCRYPTED_CLOUD_API_KEY, null)
        if (!encCloudKey.isNullOrBlank()) {
            val decrypted = FoxoSecretCipher.decrypt(encCloudKey)
            if (decrypted != null) {
                base = base.copy(aiCloudProfile = base.aiCloudProfile.copy(apiKey = decrypted))
            }
        } else if (base.aiCloudProfile.apiKey.isNotEmpty()) {
            migratedNeedSave = true
        }

        val resolved = base.clamped()
        if (migratedNeedSave) {
            save(resolved)
        }
        return resolved
    }

    fun save(settings: FoxoSettings): FoxoSettings {
        val normalized = settings.clamped()
        val rawApiKey = normalized.ai.apiKey
        val rawCloudKey = normalized.aiCloudProfile.apiKey
        val editor = prefs.edit()

        var persisted = normalized
        if (rawApiKey.isEmpty()) {
            editor.remove(KEY_ENCRYPTED_API_KEY)
        } else {
            val encrypted = FoxoSecretCipher.encrypt(rawApiKey)
            if (!encrypted.isNullOrEmpty()) {
                persisted = persisted.copy(ai = persisted.ai.copy(apiKey = ""))
                editor.putString(KEY_ENCRYPTED_API_KEY, encrypted)
            } else {
                editor.remove(KEY_ENCRYPTED_API_KEY)
            }
        }

        if (rawCloudKey.isEmpty()) {
            editor.remove(KEY_ENCRYPTED_CLOUD_API_KEY)
        } else {
            val encryptedCloud = FoxoSecretCipher.encrypt(rawCloudKey)
            if (!encryptedCloud.isNullOrEmpty()) {
                persisted = persisted.copy(aiCloudProfile = persisted.aiCloudProfile.copy(apiKey = ""))
                editor.putString(KEY_ENCRYPTED_CLOUD_API_KEY, encryptedCloud)
            } else {
                editor.remove(KEY_ENCRYPTED_CLOUD_API_KEY)
            }
        }

        editor.putString(KEY_SETTINGS_JSON, persisted.toJsonString())
        editor.apply()
        return normalized
    }

    companion object {
        private const val PREFS_NAME = "foxo_settings_store"
        private const val KEY_SETTINGS_JSON = "settings_json"
        private const val KEY_ENCRYPTED_API_KEY = "ai_api_key_enc"
        private const val KEY_ENCRYPTED_CLOUD_API_KEY = "ai_cloud_api_key_enc"
    }
}
