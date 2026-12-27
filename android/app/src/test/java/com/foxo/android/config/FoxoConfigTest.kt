package com.foxo.android.config

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class FoxoConfigTest {

    @Test
    fun defaultPerformanceTierIsHighAndMatchesPcIntervals() {
        val defaults = FoxoSettings()
        assertEquals("ja", defaults.srcLang)
        assertEquals("zh-CN", defaults.destLang)
        assertEquals(PerformanceTier.HIGH, defaults.performanceTier)
        assertEquals(150L, defaults.performanceTier.fullscreenIntervalMs)
        assertEquals(100L, defaults.performanceTier.regionIntervalMs)
        assertEquals(500L, defaults.performanceTier.stableIntervalMs)
        assertEquals(1280, defaults.performanceTier.ocrMaxWidthFull)
        assertEquals(896, defaults.performanceTier.ocrMaxWidthRegion)
    }

    @Test
    fun allTwelveAiPresetsAndDefaultDeepSeekConfigMatchPc() {
        val defaultAi = AiConfig()
        assertEquals("https://api.deepseek.com/v1", defaultAi.baseUrl)
        assertEquals("deepseek-flash", defaultAi.model)
        assertEquals("", defaultAi.apiKey)

        assertEquals(12, FOXO_AI_PRESETS.size)
        val first = FOXO_AI_PRESETS.first()
        assertEquals("DeepSeek Flash", first.name)
        assertEquals("deepseek-flash", first.model)
        assertFalse(first.name.contains("默认"))
        assertFalse(first.name.contains("default", ignoreCase = true))
        assertTrue(FOXO_AI_PRESETS.any { it.name == "百炼 Qwen-Flash" && it.model == "qwen-flash" })
        assertTrue(FOXO_AI_PRESETS.any { it.name == "本地 LM Studio" && it.baseUrl == "http://127.0.0.1:1234/v1" })
        assertTrue(FOXO_AI_PRESETS.any { it.name == "OpenDesign Go" && it.model == "deepseek-v4.1-flash-eco" })
        val lmIdx = FOXO_AI_PRESETS.indexOfFirst { it.name == "本地 LM Studio" }
        val ollamaIdx = FOXO_AI_PRESETS.indexOfFirst { it.name == "本地 Ollama" }
        assertTrue("LM Studio preset must precede Ollama preset", lmIdx in 0 until ollamaIdx)
        assertEquals(LOCAL_AI_BACKEND_LMSTUDIO, FoxoSettings().localAiBackend)
        assertEquals("", FoxoSettings().localAiHost)

        for (preset in FOXO_AI_PRESETS) {
            assertTrue("Preset ${preset.name} consoleUrl must be https://", preset.consoleUrl.startsWith("https://"))
            assertEquals(preset.consoleUrl, resolveAiPresetConsoleUrl(preset.baseUrl))
        }
        assertEquals(
            "https://platform.deepseek.com/api_keys",
            resolveAiPresetConsoleUrl("https://api.deepseek.com/v1/chat/completions"),
        )
        assertEquals(
            "https://ollama.com/download",
            resolveAiPresetConsoleUrl("http://127.0.0.1:11434/v1"),
        )
        assertEquals(
            "https://lmstudio.ai/",
            resolveAiPresetConsoleUrl("http://localhost:1234/v1"),
        )
        assertEquals("", resolveAiPresetConsoleUrl("https://custom.unknown.example/v1"))
        assertEquals("", resolveAiPresetConsoleUrl(""))
    }

    @Test
    fun settingsJsonRoundTripPreservesAndClampsFields() {
        val original = FoxoSettings(
            language = "en",
            onboardingCompleted = true,
            captureMode = CaptureMode.SINGLE_APP,
            translationMode = TranslationMode.LOCAL,
            performanceTier = PerformanceTier.LOW,
            motionLevel = MotionLevel.BALANCED,
            ai = AiConfig(
                baseUrl = "https://api.deepseek.com/v1",
                apiKey = "test-key",
                model = "deepseek-flash",
                disableThinking = true,
                useGlossary = false,
                turboConcurrency = true,
                maxConcurrency = 99,
                turboChunkSize = 0,
            ),
            activeGamePack = "azur_promilia",
            packFuzzyThreshold = 88,
            opacityPercent = 95,
            regionOverlayAbove = true,
            longPressMs = 1500L,
            autoCheckUpdate = false,
        )

        val serialized = original.toJsonString()
        val decoded = FoxoSettings.fromJsonString(serialized)

        // UI language is locked to Simplified Chinese even if persisted JSON had "en"
        assertEquals("zh", decoded.language)
        assertEquals("zh", FoxoSettings.fromJsonString("""{"language":"en"}""").language)
        assertTrue(decoded.onboardingCompleted)
        assertEquals(CaptureMode.SINGLE_APP, decoded.captureMode)
        assertEquals(TranslationMode.LOCAL, decoded.translationMode)
        assertEquals(PerformanceTier.LOW, decoded.performanceTier)
        assertEquals(MotionLevel.BALANCED, decoded.motionLevel)
        assertEquals(32, decoded.ai.maxConcurrency)
        assertEquals(1, decoded.ai.turboChunkSize)
        assertEquals(80, decoded.opacityPercent)
        assertTrue(decoded.regionOverlayAbove)
        assertEquals(1500L, decoded.longPressMs)
        assertFalse(decoded.autoCheckUpdate)
    }

    @Test
    fun srcLangSupportsJaKoAndEnIndependentlyOfActiveGamePack() {
        val koSettings = FoxoSettings(
            srcLang = "ko",
            activeGamePack = "azur_promilia",
        )
        val decodedKo = FoxoSettings.fromJsonString(koSettings.toJsonString())
        assertEquals("ko", decodedKo.srcLang)
        assertEquals("azur_promilia", decodedKo.activeGamePack)

        val enSettings = FoxoSettings(
            srcLang = "en",
            activeGamePack = "azur_promilia",
        )
        val decodedEn = FoxoSettings.fromJsonString(enSettings.toJsonString())
        assertEquals("en", decodedEn.srcLang)
        assertEquals("azur_promilia", decodedEn.activeGamePack)

        val invalidLang = FoxoSettings.fromJsonString("""{"src_lang":"fr","active_game_pack":"custom_pack"}""")
        assertEquals("ja", invalidLang.srcLang)
        assertEquals("custom_pack", invalidLang.activeGamePack)

        assertEquals("ko", FoxoSettings.normalizeSrcLang(" KO "))
        assertEquals("en", FoxoSettings.normalizeSrcLang(" EN "))
        assertEquals("ja", FoxoSettings.normalizeSrcLang("ja"))
        assertEquals("ja", FoxoSettings.normalizeSrcLang(""))
    }

    @Test
    fun cloudAndLocalAiModeSwitchPreservesCloudProfileAndNormalizesLanHosts() {
        val cloud = FoxoSettings(
            ai = AiConfig(
                baseUrl = "https://api.deepseek.com/v1",
                apiKey = "sk-secret-cloud-key",
                model = "deepseek-flash",
            ),
            aiMode = "cloud",
            localAiBackend = LOCAL_AI_BACKEND_OLLAMA,
            localAiHost = "192.168.1.100",
        )

        val local = cloud.switchAiMode("local")
        assertEquals("local", local.aiMode)
        assertEquals("http://192.168.1.100:11434/v1", local.ai.baseUrl)
        assertEquals("", local.ai.apiKey)
        assertEquals("https://api.deepseek.com/v1", local.aiCloudProfile.baseUrl)
        assertEquals("sk-secret-cloud-key", local.aiCloudProfile.apiKey)
        assertEquals("deepseek-flash", local.aiCloudProfile.model)

        // JSON round-trip preserves local mode & cloud profile
        val decodedLocal = FoxoSettings.fromJsonString(local.toJsonString())
        assertEquals("local", decodedLocal.aiMode)
        assertEquals("ollama", decodedLocal.localAiBackend)
        assertEquals("192.168.1.100", decodedLocal.localAiHost)
        assertEquals("sk-secret-cloud-key", decodedLocal.aiCloudProfile.apiKey)

        // Switching back to cloud restores saved cloud profile
        val restored = decodedLocal.switchAiMode("cloud")
        assertEquals("cloud", restored.aiMode)
        assertEquals("https://api.deepseek.com/v1", restored.ai.baseUrl)
        assertEquals("sk-secret-cloud-key", restored.ai.apiKey)
        assertEquals("deepseek-flash", restored.ai.model)

        // Legacy JSON with localhost:1234 and no ai_mode auto-infers local lmstudio
        val legacy = FoxoSettings.fromJsonString(
            """{"ai":{"base_url":"http://192.168.1.8:1234/v1","model":"local-qwen"}}""",
        )
        assertEquals("local", legacy.aiMode)
        assertEquals("lmstudio", legacy.localAiBackend)
        assertEquals("192.168.1.8", legacy.localAiHost)

        // URL builder checks (including bare IPv6 bracketing)
        assertEquals("http://192.168.1.5:11434/v1", buildLocalAiBaseUrl("ollama", "192.168.1.5"))
        assertEquals("http://192.168.1.5:1234/v1", buildLocalAiBaseUrl("lmstudio", "192.168.1.5"))
        assertEquals("http://127.0.0.1:8080/v1", buildLocalAiBaseUrl("ollama", "127.0.0.1:8080"))
        assertEquals("http://[::1]:1234/v1", buildLocalAiBaseUrl("lmstudio", "::1"))
        assertEquals("https://lan.example.com/v1", buildLocalAiBaseUrl("ollama", "https://lan.example.com"))

        // Switching from cloud to local clears stale cloud model; switching with mismatched local backend clears model too
        assertEquals("", local.ai.model)
        val mismatched = FoxoSettings(
            aiMode = "cloud",
            localAiBackend = LOCAL_AI_BACKEND_LMSTUDIO,
            localAiHost = "127.0.0.1",
            ai = AiConfig(baseUrl = "http://127.0.0.1:11434/v1", model = "ollama-stale-model"),
        ).switchAiMode("local")
        assertEquals("", mismatched.ai.model)
    }
}
