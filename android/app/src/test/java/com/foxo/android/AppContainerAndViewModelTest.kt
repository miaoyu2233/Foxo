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
    }
}
