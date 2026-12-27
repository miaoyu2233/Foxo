package com.foxo.android.pack

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import java.io.File
import java.nio.file.Files

class GamePackEngineTest {

    private fun resolveRepoFile(relPath: String): File {
        var cur: File? = File(System.getProperty("user.dir") ?: ".").absoluteFile
        for (i in 0..4) {
            if (cur == null) break
            val cand = File(cur, relPath)
            if (cand.exists()) return cand
            cur = cur.parentFile
        }
        error("Could not locate repo file: $relPath from ${System.getProperty("user.dir")}")
    }

    @Test
    fun realAzurPromiliaPackLoadsAndMatchesCoreTermsAndTemplates() {
        val packFile = resolveRepoFile("data/packs/azur_promilia.json")
        val dictFile = resolveRepoFile("data/game_dict.json")
        val azurPack = GamePack.fromJson("azur_promilia", packFile.readText(Charsets.UTF_8))
        val dict = GamePackManager.parseGameDictJson(dictFile.readText(Charsets.UTF_8))
        val manager = GamePackManager.fromRawPacks(mapOf("azur_promilia" to azurPack), dict)

        assertTrue(azurPack.terms.size >= 500)
        assertTrue(azurPack.entries.size >= 1700)

        // Exact term match + generic dict fallback + leading icon noise strip
        assertNotNull(manager.lookupGlossaryExact("キボ", "azur_promilia"))
        assertEquals("活动", manager.lookupGlossaryExact("当イベント", "azur_promilia"))
        // Valid JA prefix lock: "新..." must not strip leading character
        assertNull(stripLeadingIconNoiseCandidate("新イベント"))
    }

    @Test
    fun numericTemplateHandlesWordOrderSwapAndFullwidthNumbers() {
        val pack = GamePack(
            packId = "test",
            meta = GamePackMeta("test", "Test"),
            termsMap = mapOf("アビリティ" to "能力", "イベント" to "活动"),
            entriesList = listOf(
                GamePackEntry(
                    src = "攻撃力が120%上昇し、5秒間継続する。",
                    dst = "持续5秒，攻击力提升120%。",
                ),
                GamePackEntry(
                    src = "以下の効果は［アタッカー］に適用されます。",
                    dst = "以下效果适用于［强袭］。",
                ),
                GamePackEntry(
                    src = "雲嘯風吟",
                    dst = "云啸风吟",
                ),
                GamePackEntry(
                    src = "EX強度",
                    dst = "EX强度",
                ),
            ),
        )

        // Updated numbers + fullwidth numbers + spaced percent
        assertEquals(
            "持续8秒，攻击力提升150%。",
            pack.match("攻撃力が１５０％上昇し、8秒間継続する。"),
        )
        // Set bonus prefix
        assertEquals(
            "2件套：持续10秒，攻击力提升180%。",
            pack.match("• 2点セット：攻撃力が180%上昇し、10秒間継続する。"),
        )
        // Enhance & level suffixes
        assertEquals("云啸风吟+10", pack.match("雲嘯風吟+10"))
        assertEquals("EX强度 Lv.2", pack.match("EX強度 Lv.2"))
        // Leading icon noise stripped strictly for exact hit
        assertEquals("活动", pack.match("省イベント"))
        // Multiline requires all lines matched
        assertEquals("云啸风吟\nEX强度", pack.match("雲嘯風吟\nEX強度"))
        assertNull(pack.match("雲嘯風吟\n未知のテキスト"))
    }

    @Test
    fun fuzzyMatchAndTruncatedPrefixCompletionWork() {
        val pack = GamePack(
            packId = "test_fuzzy",
            meta = GamePackMeta("test_fuzzy", "Test Fuzzy"),
            termsMap = emptyMap(),
            entriesList = listOf(
                GamePackEntry(
                    src = "敵に雷属性の240%のダメージを与え、さらに8秒間味方全体の会心率が上昇する。",
                    dst = "对敌人造成240%雷属性伤害，并在8秒内提升全队暴击率。",
                ),
                GamePackEntry(
                    src = "味方全体の防御力が35%上昇し、受けるダメージを軽減する。",
                    dst = "全队防御力提升35%，并降低受到的伤害。",
                ),
            ),
        )

        // Small OCR typo (1 char off)
        val fuzzyHit = pack.match("敵に雷属性の300%のダメージを与へ、さらに12秒間味方全体の会心率が上昇する。")
        assertEquals("对敌人造成300%雷属性伤害，并在12秒内提升全队暴击率。", fuzzyHit)

        // Truncated prefix in scroll box
        val truncHit = pack.match("敵に雷属性の280%のダメージを与え、さらに")
        assertEquals("对敌人造成280%雷属性伤害，并在…秒内提升全队暴击率。", truncHit)
    }

    @Test
    fun csvTsvAndJsonImportsUpdatePackCleanly() {
        val tempDir = Files.createTempDirectory("foxo_pack_test").toFile()
        try {
            val basePack = GamePack("demo", GamePackMeta("demo", "Demo"), emptyMap(), emptyList())
            val manager = GamePackManager.fromRawPacks(mapOf("demo" to basePack), emptyMap(), userPacksDir = tempDir)

            val tsv = "src\tdst\tcategory\nテスト項目\t测试项目\tui\nヒロイン\t女主角\tterm\n"
            val importedCount = manager.importEntriesFromCsvOrTsv("demo", tsv, isTsv = true)
            assertEquals(2, importedCount)
            assertEquals("测试项目", manager.lookupGlossaryExact("テスト項目", "demo"))
            assertEquals("女主角", manager.lookupGlossaryExact("ヒロイン", "demo"))

            val jsonPayload = """
                {
                  "meta": {"id": "imported_game", "name": "Imported Game", "version": "1.2.0"},
                  "terms": {"MP": "魔力"},
                  "entries": [{"category": "skill", "src": "ファイア", "dst": "火球术"}]
                }
            """.trimIndent()
            val (importedPack, count) = manager.importPackFromJson(jsonPayload)
            assertEquals("imported_game", importedPack.packId)
            assertEquals(2, count)
            assertEquals("火球术", manager.lookupGlossaryExact("ファイア", "imported_game"))
        } finally {
            tempDir.deleteRecursively()
        }
    }

    @Test
    fun importAndDeleteRejectPathTraversalAndProtectedBuiltinOverwrite() {
        val tempDir = Files.createTempDirectory("foxo_pack_sec_test").toFile()
        try {
            val manager = GamePackManager.fromRawPacks(emptyMap(), emptyMap(), userPacksDir = tempDir)

            val traversalJson = """
                {
                  "meta": {"id": "../../evil_escape", "name": "Evil"},
                  "terms": {"A": "B"},
                  "entries": []
                }
            """.trimIndent()
            var threwTraversal = false
            try {
                manager.importPackFromJson(traversalJson)
            } catch (_: IllegalArgumentException) {
                threwTraversal = true
            }
            assertTrue(threwTraversal)

            val builtinOverwriteJson = """
                {
                  "meta": {"id": "azur_promilia", "name": "Spoof"},
                  "terms": {"A": "B"},
                  "entries": []
                }
            """.trimIndent()
            var threwBuiltin = false
            try {
                manager.importPackFromJson(builtinOverwriteJson)
            } catch (_: IllegalArgumentException) {
                threwBuiltin = true
            }
            assertTrue(threwBuiltin)

            assertFalse(manager.deleteCustomPack("../../evil_escape"))
            assertFalse(manager.deleteCustomPack("azur_promilia"))
        } finally {
            tempDir.deleteRecursively()
        }
    }

    @Test
    fun importPackFromJsonNormalizesUppercaseAndCjkFallbackId() {
        val tempDir = Files.createTempDirectory("foxo_pack_fallback_test").toFile()
        try {
            val manager = GamePackManager.fromRawPacks(emptyMap(), emptyMap(), userPacksDir = tempDir)
            val noIdJson = """
                {
                  "meta": {"name": "Umamusume", "version": "1.0.0"},
                  "terms": {"ウマ娘": "赛马娘"},
                  "entries": []
                }
            """.trimIndent()
            val (upperPack, count1) = manager.importPackFromJson(noIdJson, fallbackPackId = "Umamusume")
            assertEquals("umamusume", upperPack.packId)
            assertEquals(1, count1)

            val (cjkPack, count2) = manager.importPackFromJson(noIdJson, fallbackPackId = "赛马娘")
            assertTrue(cjkPack.packId.matches(Regex("^[a-z0-9][a-z0-9_-]{0,63}$")))
            assertEquals(1, count2)
        } finally {
            tempDir.deleteRecursively()
        }
    }

    @Test
    fun koreanModeUsesKoreanDictAndIsolatesLanguageMismatchedPacks() {
        val jaPack = GamePack(
            packId = "azur_promilia",
            meta = GamePackMeta(id = "azur_promilia", name = "蓝色星原", srcLang = "ja"),
            termsMap = mapOf("キボ" to "奇波", "HP" to "日服生命值"),
            entriesList = listOf(
                GamePackEntry(category = "ui", src = "設定", dst = "设置"),
            ),
        )
        val koPack = GamePack(
            packId = "azur_promilia_kr",
            meta = GamePackMeta(id = "azur_promilia_kr", name = "蓝色星原（韩服）", srcLang = "ko"),
            termsMap = mapOf("키보" to "奇波", "HP" to "韩服生命值"),
            entriesList = listOf(
                GamePackEntry(
                    category = "skill",
                    src = "공격력이 {0}% 상승하고 {1}초간 지속됩니다.",
                    dst = "攻击力提升{0}%，持续{1}秒。",
                ),
            ),
        )
        val jaDict = mapOf("確認" to "确认", "ATK" to "日服攻击力")
        val koDict = mapOf("설정" to "设置", "확인" to "确认", "ATK" to "韩服攻击力")

        val manager = GamePackManager.fromRawPacks(
            packs = mapOf("azur_promilia" to jaPack, "azur_promilia_kr" to koPack),
            gameDict = jaDict,
            gameDictKo = koDict,
        )

        // In ko mode with ja pack active: ja pack & ja dict MUST NOT match; ko dict MUST match
        assertNull(manager.lookupGlossaryExact("キボ", "azur_promilia", srcLang = "ko"))
        assertNull(manager.lookupGlossaryExact("確認", "azur_promilia", srcLang = "ko"))
        assertNull(manager.lookupGlossaryExact("HP", "azur_promilia", srcLang = "ko"))
        assertEquals("设置", manager.lookupGlossaryExact("설정", "azur_promilia", srcLang = "ko"))
        assertEquals("韩服攻击力", manager.lookupGlossaryExact("ATK", "azur_promilia", srcLang = "ko"))
        val koTermsWithJaPack = manager.getActiveTerms("azur_promilia", srcLang = "ko")
        assertFalse(koTermsWithJaPack.containsKey("キボ"))
        assertFalse(koTermsWithJaPack.containsKey("確認"))
        assertEquals("设置", koTermsWithJaPack["설정"])

        // In ja mode with ko pack active: ko pack & ko dict MUST NOT match; ja dict MUST match
        assertNull(manager.lookupGlossaryExact("키보", "azur_promilia_kr", srcLang = "ja"))
        assertNull(manager.lookupGlossaryExact("설정", "azur_promilia_kr", srcLang = "ja"))
        assertEquals("确认", manager.lookupGlossaryExact("確認", "azur_promilia_kr", srcLang = "ja"))
        assertEquals("日服攻击力", manager.lookupGlossaryExact("ATK", "azur_promilia_kr", srcLang = "ja"))

        // In ko mode with ko pack active: terms, templates, and Korean set bonus prefix match cleanly
        assertEquals("奇波", manager.lookupGlossaryExact("키보", "azur_promilia_kr", srcLang = "ko"))
        assertEquals("韩服生命值", manager.lookupGlossaryExact("HP", "azur_promilia_kr", srcLang = "ko"))
        assertEquals(
            "2件套：攻击力提升15%，持续8秒。",
            manager.lookupGlossaryExact(
                "2세트 효과: 공격력이 15% 상승하고 8초간 지속됩니다.",
                "azur_promilia_kr",
                srcLang = "ko",
            ),
        )
        // Leading Hangul syllable is never treated as icon noise, whereas stray non-Hangul icon is stripped
        assertNull(stripLeadingIconNoiseCandidate("장비강화", srcLang = "ko"))
        assertEquals("设置", manager.lookupGlossaryExact("★설정", "azur_promilia_kr", srcLang = "ko"))
    }

    @Test
    fun realBundledGameDictKoLoadsAndIsolatesFromBuiltInJapanesePack() {
        val packFile = resolveRepoFile("data/packs/azur_promilia.json")
        val jaDictFile = resolveRepoFile("data/game_dict.json")
        val koDictFile = resolveRepoFile("data/game_dict_ko.json")

        val azurPack = GamePack.fromJson("azur_promilia", packFile.readText(Charsets.UTF_8))
        val jaDict = GamePackManager.parseGameDictJson(jaDictFile.readText(Charsets.UTF_8))
        val koDict = GamePackManager.parseGameDictJson(koDictFile.readText(Charsets.UTF_8))
        assertTrue("Expected bundled game_dict_ko.json to have >= 200 entries, got ${koDict.size}", koDict.size >= 200)

        val manager = GamePackManager.fromRawPacks(
            packs = mapOf("azur_promilia" to azurPack),
            gameDict = jaDict,
            gameDictKo = koDict,
        )
        assertEquals("设置", manager.lookupGlossaryExact("설정", "azur_promilia", srcLang = "ko"))
        assertEquals("确认", manager.lookupGlossaryExact("확인", "azur_promilia", srcLang = "ko"))
        assertNull(manager.lookupGlossaryExact("キボ", "azur_promilia", srcLang = "ko"))
        assertNotNull(manager.lookupGlossaryExact("キボ", "azur_promilia", srcLang = "ja"))
    }

    @Test
    fun englishModeUsesCaseInsensitiveEnDictAndIsolatesLanguageMismatchedPacks() {
        val jaPack = GamePack(
            packId = "azur_promilia",
            meta = GamePackMeta(id = "azur_promilia", name = "蓝色星原", srcLang = "ja"),
            termsMap = mapOf("キボ" to "奇波", "HP" to "日服生命值"),
            entriesList = listOf(GamePackEntry(category = "ui", src = "設定", dst = "设置")),
        )
        val enPack = GamePack(
            packId = "demo_en_rpg",
            meta = GamePackMeta(id = "demo_en_rpg", name = "Demo EN RPG", srcLang = "en"),
            termsMap = mapOf("Starlight" to "星光", "HP" to "英服生命值"),
            entriesList = listOf(
                GamePackEntry(
                    category = "skill",
                    src = "Increases Attack by {0}% for {1}s.",
                    dst = "攻击力提升{0}%，持续{1}秒。",
                ),
            ),
        )
        val jaDict = mapOf("確認" to "确认")
        val koDict = mapOf("설정" to "设置")
        val enDict = mapOf("Settings" to "设置", "New Game" to "新游戏", "Confirm" to "确认")

        val manager = GamePackManager.fromRawPacks(
            packs = mapOf("azur_promilia" to jaPack, "demo_en_rpg" to enPack),
            gameDict = jaDict,
            gameDictKo = koDict,
            gameDictEn = enDict,
        )

        // In en mode with ja pack active: ja pack & ja/ko dicts MUST NOT match; en dict matches case-insensitively
        assertNull(manager.lookupGlossaryExact("キボ", "azur_promilia", srcLang = "en"))
        assertNull(manager.lookupGlossaryExact("HP", "azur_promilia", srcLang = "en"))
        assertNull(manager.lookupGlossaryExact("설정", "azur_promilia", srcLang = "en"))
        assertEquals("设置", manager.lookupGlossaryExact("Settings", "azur_promilia", srcLang = "en"))
        assertEquals("设置", manager.lookupGlossaryExact("SETTINGS", "azur_promilia", srcLang = "en"))
        assertEquals("新游戏", manager.lookupGlossaryExact("new game", "azur_promilia", srcLang = "en"))
        assertEquals("设置", manager.lookupGlossaryExact("★SETTINGS", "azur_promilia", srcLang = "en"))

        val enTermsWithJaPack = manager.getActiveTerms("azur_promilia", srcLang = "en")
        assertFalse(enTermsWithJaPack.containsKey("キボ"))
        assertEquals("设置", enTermsWithJaPack["Settings"])

        // In en mode with en pack active: terms, templates, and English set bonus match cleanly
        assertEquals("星光", manager.lookupGlossaryExact("Starlight", "demo_en_rpg", srcLang = "en"))
        assertEquals("英服生命值", manager.lookupGlossaryExact("HP", "demo_en_rpg", srcLang = "en"))
        assertEquals(
            "2件套：攻击力提升25%，持续10秒。",
            manager.lookupGlossaryExact(
                "2-Piece Set: Increases Attack by 25% for 10s.",
                "demo_en_rpg",
                srcLang = "en",
            ),
        )

        // In ja mode with en pack active: en pack & en dict MUST NOT match
        assertNull(manager.lookupGlossaryExact("Starlight", "demo_en_rpg", srcLang = "ja"))
        assertNull(manager.lookupGlossaryExact("Settings", "demo_en_rpg", srcLang = "ja"))
        assertEquals("确认", manager.lookupGlossaryExact("確認", "demo_en_rpg", srcLang = "ja"))
    }

    @Test
    fun realBundledGameDictEnLoadsAndIsolatesFromBuiltInJapanesePack() {
        val packFile = resolveRepoFile("data/packs/azur_promilia.json")
        val jaDictFile = resolveRepoFile("data/game_dict.json")
        val enDictFile = resolveRepoFile("data/game_dict_en.json")

        val azurPack = GamePack.fromJson("azur_promilia", packFile.readText(Charsets.UTF_8))
        val jaDict = GamePackManager.parseGameDictJson(jaDictFile.readText(Charsets.UTF_8))
        val enDict = GamePackManager.parseGameDictJson(enDictFile.readText(Charsets.UTF_8))
        assertTrue("Expected bundled game_dict_en.json to have >= 200 entries, got ${enDict.size}", enDict.size >= 200)

        val manager = GamePackManager.fromRawPacks(
            packs = mapOf("azur_promilia" to azurPack),
            gameDict = jaDict,
            gameDictEn = enDict,
        )
        assertEquals("设置", manager.lookupGlossaryExact("Settings", "azur_promilia", srcLang = "en"))
        assertEquals("设置", manager.lookupGlossaryExact("SETTINGS", "azur_promilia", srcLang = "en"))
        assertEquals("确认", manager.lookupGlossaryExact("Confirm", "azur_promilia", srcLang = "en"))
        assertNull(manager.lookupGlossaryExact("キボ", "azur_promilia", srcLang = "en"))
        assertNotNull(manager.lookupGlossaryExact("キボ", "azur_promilia", srcLang = "ja"))
    }
}
