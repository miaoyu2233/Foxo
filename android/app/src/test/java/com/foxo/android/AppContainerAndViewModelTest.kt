package com.foxo.android

import androidx.test.core.app.ApplicationProvider
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertSame
import org.junit.Assert.assertTrue
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config

@RunWith(RobolectricTestRunner::class)
@Config(sdk = [34])
class AppContainerAndViewModelTest {

    @Test
    fun appContainerProvidesSharedSingletonsPerApplication() {
        val app = ApplicationProvider.getApplicationContext<FoxoApplication>()
        val c1 = FoxoApplication.appContainer(app)
        val c2 = FoxoApplication.appContainer(app.applicationContext)

        assertSame(c1, c2)
        assertSame(c1.cacheStore, FoxoApplication.sharedCacheStore(app))
        assertSame(c1.configStore, c2.configStore)
        assertSame(c1.aiTranslator, c2.aiTranslator)
        assertSame(c1.packStore, c2.packStore)
    }

    @Test
    fun viewModelHoldsUiStateAndPersistsSettingsThroughContainer() {
        val app = ApplicationProvider.getApplicationContext<FoxoApplication>()
        val vm = FoxoViewModel(app)

        assertTrue(vm.showOnboarding)
        vm.completeOnboarding()
        assertFalse(vm.showOnboarding)
        assertTrue(FoxoApplication.appContainer(app).configStore.load().onboardingCompleted)

        vm.selectTab(MainTab.PACKS)
        assertEquals(MainTab.PACKS, vm.activeTab)

        vm.updatePackBuilderGameName("Test Game")
        assertEquals("Test Game", vm.packBuilderUiState.gameName)

        vm.updatePackBuilderSrcLang("ko")
        assertEquals("ko", vm.packBuilderUiState.srcLang)
        vm.updatePackBuilderSrcLang("en")
        assertEquals("en", vm.packBuilderUiState.srcLang)

        // Switching srcLang is strictly independent of activeGamePack and translation cache
        val beforePack = vm.settingsState.activeGamePack
        vm.cacheStore.put("テスト", "测试", srcLang = "ja", destLang = "zh-CN", gamePack = beforePack)
        vm.persistAndSyncSettings(vm.settingsState.copy(srcLang = "ko"))
        assertEquals("ko", vm.settingsState.srcLang)
        assertEquals(beforePack, vm.settingsState.activeGamePack)
        vm.persistAndSyncSettings(vm.settingsState.copy(srcLang = "en"))
        assertEquals("en", vm.settingsState.srcLang)
        assertEquals(beforePack, vm.settingsState.activeGamePack)
        assertEquals("测试", vm.cacheStore.get("テスト", srcLang = "ja", destLang = "zh-CN", gamePack = beforePack))

        vm.openSettingsTranslationTab()
        assertEquals(MainTab.SETTINGS, vm.activeTab)
        assertEquals("translation", vm.settingsSubTabRequest?.first)

        // Switching local AI backend clears stale model ID from the previous backend
        vm.persistAndSyncSettings(
            vm.settingsState.copy(
                aiMode = "local",
                localAiBackend = "lmstudio",
                ai = vm.settingsState.ai.copy(baseUrl = "http://127.0.0.1:1234/v1", model = "lmstudio-model-1"),
            ),
        )
        vm.selectLocalAiBackend("ollama")
        assertEquals("ollama", vm.settingsState.localAiBackend)
        assertEquals("", vm.settingsState.ai.model)

        // Test translate validation fails cleanly when local model is empty
        vm.triggerTestTranslate()
        assertFalse(vm.testTranslateUiState.running)
        assertEquals(false, vm.testTranslateUiState.ok)
        assertTrue(vm.testTranslateUiState.errorText.contains("模型"))
    }

    @Test
    fun colorSamplerCroppedBitmapMatchesFullArrayExactly() {
        val w = 240
        val h = 160
        val bmp = android.graphics.Bitmap.createBitmap(w, h, android.graphics.Bitmap.Config.ARGB_8888)
        val fullPixels = IntArray(w * h)
        for (y in 0 until h) {
            for (x in 0 until w) {
                // Distinct dark blue patch around box (40..120, 50..80), bright elsewhere
                val argb = if (x in 30..130 && y in 40..90) {
                    (0xFF shl 24) or (24 shl 16) or (36 shl 8) or 58
                } else {
                    (0xFF shl 24) or (235 shl 16) or (230 shl 8) or 220
                }
                fullPixels[y * w + x] = argb
            }
        }
        bmp.setPixels(fullPixels, 0, w, 0, 0, w, h)
        try {
            val box = com.foxo.android.ocr.OcrBox(40f, 50f, 120f, 80f, "测试")
            val fromFull = com.foxo.android.ocr.ColorSampler.sampleBoxStyle(fullPixels, w, h, box)
            val fromCropped = com.foxo.android.ocr.ColorSampler.sampleBoxStyleFromBitmap(bmp, box)
            assertEquals(fromFull, fromCropped)

            // Edge-clamped box at (0, 0) also matches identically
            val edgeBox = com.foxo.android.ocr.OcrBox(0f, 0f, 28f, 22f, "角")
            val edgeFull = com.foxo.android.ocr.ColorSampler.sampleBoxStyle(fullPixels, w, h, edgeBox)
            val edgeCropped = com.foxo.android.ocr.ColorSampler.sampleBoxStyleFromBitmap(bmp, edgeBox)
            assertEquals(edgeFull, edgeCropped)
        } finally {
            bmp.recycle()
        }
    }
}
