package com.foxo.android.ocr

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test
import java.io.File

class OcrPostProcessorAndFilterTest {

    private fun resolveRepoFile(relPath: String): File {
        var cur: File? = File(System.getProperty("user.dir") ?: ".").absoluteFile
        for (i in 0..4) {
            if (cur == null) break
            val cand = File(cur, relPath)
            if (cand.exists()) return cand
            cur = cur.parentFile
        }
        error("Could not locate repo file: $relPath")
    }

    @Test
    fun jaCtcFilterBlocksSimplifiedOnlyCharsAndPreservesJapanese() {
        val dictText = resolveRepoFile("models/ocr/ppocrv5_dict.txt").readText(Charsets.UTF_8)
        val filter = JaCtcFilter.fromRawDictText(dictText)

        assertTrue(filter.invalidCount() > 1000)
        assertFalse(filter.isCharAllowedInJa("术"))
        assertFalse(filter.isCharAllowedInJa("值"))
        assertTrue(filter.isCharAllowedInJa("術"))
        assertTrue(filter.isCharAllowedInJa("ボ"))
        assertTrue(filter.isCharAllowedInJa("偵"))
        assertTrue(filter.isCharAllowedInJa("察"))
        assertTrue(filter.isCharAllowedInJa("◆"))
    }

    @Test
    fun ctcDecodeGreedyMasksSimplifiedCharsInJaModeOnly() {
        // Fake tiny dict > 10000 not needed for unit decode unless mask built; build real dict filter
        val lines = MutableList(10010) { "あ" }
        lines[0] = "キ"
        lines[1] = "术"
        lines[2] = "ボ"
        val filter = JaCtcFilter(lines)

        // Dict indices: 0=blank, 1="キ", 2="术", 3="ボ", ...
        val numClasses = lines.size + 2
        val timeSteps = 2
        val logits = FloatArray(timeSteps * numClasses) { 0.001f }
        // t=0: "キ" highest
        logits[0 * numClasses + 1] = 0.95f
        // t=1: "术" highest (0.90) vs "ボ" second (0.80)
        logits[1 * numClasses + 2] = 0.90f
        logits[1 * numClasses + 3] = 0.80f

        val jaDecoded = filter.decodeGreedy(logits, timeSteps, numClasses, srcLang = "ja")
        assertEquals("キボ", jaDecoded.text)

        val zhDecoded = filter.decodeGreedy(logits, timeSteps, numClasses, srcLang = "zh-CN")
        assertEquals("キ术", zhDecoded.text)
    }

    @Test
    fun postProcessorCleansMergesAndIsolatesColumnsAndStatLines() {
        // Symmetric ◆...◆ preserved vs single leading ◆ stripped
        assertEquals("◆農園本部◆", OcrPostProcessor.cleanOcrText("◆農園本部◆", srcLang = "ja"))
        assertEquals("探索任務", OcrPostProcessor.cleanOcrText("◆探索任務", srcLang = "ja"))
        assertEquals("イベント", OcrPostProcessor.cleanOcrText("*イベント", srcLang = "ja"))
        assertEquals("完了しました。", OcrPostProcessor.cleanOcrText("完了しました9", srcLang = "ja"))

        // Tighten DBNet box
        val rawBox = OcrBox(100f, 100f, 300f, 130f, "攻撃力")
        val tight = OcrPostProcessor.tightenBox(rawBox)
        assertTrue(tight.y1 > rawBox.y1 && tight.y2 < rawBox.y2)

        // Same-row fragment merge
        val frag1 = OcrBox(10f, 50f, 120f, 74f, "探索へ派遣す")
        val frag2 = OcrBox(122f, 50f, 180f, 74f, "る(19/20)")
        val rowMerged = OcrPostProcessor.mergeSameRowFragments(listOf(frag1, frag2))
        assertEquals(1, rowMerged.size)
        assertEquals("探索へ派遣する(19/20)", rowMerged[0].text)

        // Paragraph merge isolates stat line & dual columns, while merging wrapped description
        val items = listOf(
            OcrBox(20f, 100f, 300f, 124f, "所持数：0"),
            OcrBox(20f, 132f, 300f, 156f, "攻撃力が120%上昇し"),
            OcrBox(20f, 160f, 180f, 184f, "8秒間継続する。"),
            OcrBox(500f, 132f, 720f, 156f, "右カラムのスキル説明"),
        )
        val merged = OcrPostProcessor.mergeLinesIntoParagraphs(items)
        assertEquals(3, merged.size)
        assertEquals("所持数：0", merged[0].text)
        assertEquals("攻撃力が120%上昇し8秒間継続する。", merged[1].text)
        assertEquals("右カラムのスキル説明", merged[2].text)

        // Pure kanji JA UI kept; 000000 noise & simplified Chinese dropped
        assertTrue(OcrPostProcessor.shouldTranslate("装備編成", srcLang = "ja", destLang = "zh-CN"))
        assertFalse(OcrPostProcessor.shouldTranslate("は0000009", srcLang = "ja", destLang = "zh-CN"))
        assertFalse(OcrPostProcessor.shouldTranslate("开始游戏", srcLang = "ja", destLang = "zh-CN"))
    }

    @Test
    fun colorSamplerSelectsHighContrastForegroundAndFallsBackOnNoisyRing() {
        val w = 120
        val h = 60
        // Light panel background (#F2EBE6) -> dark text #1A1F29
        val lightPixels = IntArray(w * h) { (0xFF shl 24) or (0xF2 shl 16) or (0xEB shl 8) or 0xE6 }
        val box = OcrBox(20f, 15f, 100f, 45f, "ボタン")
        val lightStyle = ColorSampler.sampleBoxStyle(lightPixels, w, h, box)
        assertEquals("#1A1F29", lightStyle.fgHex)

        // Dark panel with noisy high-contrast outer ring -> inner corners consistent dark
        val darkCard = IntArray(w * h) { yx ->
            val y = yx / w
            val x = yx % w
            val inside = x in 20..100 && y in 15..45
            if (inside) {
                (0xFF shl 24) or (22 shl 16) or (26 shl 8) or 34
            } else if ((x + y) % 2 == 0) {
                (0xFF shl 24) or (255 shl 16) or (255 shl 8) or 255
            } else {
                (0xFF shl 24) or (10 shl 16) or (10 shl 8) or 10
            }
        }
        val darkStyle = ColorSampler.sampleBoxStyle(darkCard, w, h, box)
        assertEquals("#F8FAFC", darkStyle.fgHex)
    }

    @Test
    fun rowFragmentGuardAndRedundantEchoFiltersMatchPc() {
        // Adjacent short UI buttons separated by 0.35*maxH must NOT merge.
        val btn1 = OcrBox(10f, 50f, 70f, 74f, "装備")
        val btn2 = OcrBox(79f, 50f, 140f, 74f, "編成")
        val mergedBtns = OcrPostProcessor.mergeSameRowFragments(listOf(btn1, btn2))
        assertEquals(2, mergedBtns.size)

        // Identical kanji translation suppressed; kana echo rejected.
        assertTrue(OcrPostProcessor.isRedundantIdenticalTranslation("最高", "最高", "ja", "zh-CN"))
        assertFalse(OcrPostProcessor.isRedundantIdenticalTranslation("テスト", "テスト", "ja", "zh-CN"))
        assertTrue(OcrPostProcessor.isUntranslatedEcho("テスト", "テスト", "ja", "zh-CN"))
        assertTrue(OcrPostProcessor.isUntranslatedEcho("foo", "00000", "ja", "zh-CN"))
        assertFalse(OcrPostProcessor.isUntranslatedEcho("攻撃力", "攻击力", "ja", "zh-CN"))

        // Auto & non-ja pairs filter target-language text instead of returning unconditional true.
        assertFalse(OcrPostProcessor.shouldTranslate("这是中文界面", srcLang = "auto", destLang = "zh-CN"))
        assertTrue(OcrPostProcessor.shouldTranslate("Hello World", srcLang = "en", destLang = "zh-CN"))
        assertFalse(OcrPostProcessor.shouldTranslate("这是中文界面", srcLang = "en", destLang = "zh-CN"))
    }

    @Test
    fun rightAlignedKeybindMenuIsolatedAlignedRightAndKeycapsNotMerged() {
        val rowItems = listOf(
            OcrBox(24.7f, 68.7f, 130.3f, 84.3f, "マウント管理"),
            OcrBox(135.9f, 68.1f, 207.1f, 85.9f, "（長押し）"),
            OcrBox(50.4f, 98.7f, 217.1f, 125.3f, "キボとスターリンク"),
            OcrBox(223.0f, 99.0f, 254.0f, 125.0f, "G"),
            OcrBox(125.1f, 176.3f, 220.4f, 200.7f, "キボを召喚"),
            OcrBox(224.2f, 175.8f, 259.2f, 198.9f, "2"),
            OcrBox(282.8f, 60.0f, 343.2f, 81.3f, "漫遊記"),
            OcrBox(348.0f, 62.9f, 402.0f, 79.6f, "観測"),
        )
        val rowMerged = OcrPostProcessor.mergeSameRowFragments(
            rowItems,
            isGlossaryHit = { it == "観測" },
        )
        val rowTexts = rowMerged.map { it.text }
        assertTrue("マウント管理（長押し）" in rowTexts)
        assertTrue("キボとスターリンク" in rowTexts)
        assertTrue("キボを召喚" in rowTexts)
        assertTrue("漫遊記" in rowTexts)
        assertTrue("観測" in rowTexts)
        assertFalse("キボとスターリンクG" in rowTexts)
        assertFalse("キボを召喚2" in rowTexts)

        val menu1440p = listOf(
            OcrBox(124.9f, 24.7f, 223.1f, 51.3f, "キボに乗る"),
            OcrBox(17.0f, 60.9f, 215.0f, 89.1f, "マウント管理（長押し）"),
            OcrBox(50.9f, 100.7f, 217.1f, 127.3f, "キボとスターリンク"),
            OcrBox(140.7f, 138.4f, 219.3f, 163.6f, "エモート"),
            OcrBox(123.4f, 171.5f, 224.6f, 202.5f, "キボを召喚"),
        )
        val paraMerged = OcrPostProcessor.mergeLinesIntoParagraphs(menu1440p)
        assertEquals(
            listOf("キボに乗る", "マウント管理（長押し）", "キボとスターリンク", "エモート", "キボを召喚"),
            paraMerged.map { it.text },
        )
        val aligned = OcrPostProcessor.inferBoxAlignments(paraMerged)
        assertEquals(List(5) { TextAlign.RIGHT }, aligned.map { it.align })
    }

    @Test
    fun koreanOcrRoutingCtcDecodeAndSpacePreservationWork() {
        // Model asset selection routes ja vs ko to mobile FP16 models
        assertEquals(
            "ch_PP-OCRv5_rec_mobile_fp16.onnx" to "ppocrv5_dict.txt",
            PpOcrV5Engine.recModelAssetForLang("ja"),
        )
        assertEquals(
            "korean_PP-OCRv5_rec_mobile_fp16.onnx" to "ppocrv5_korean_dict.txt",
            PpOcrV5Engine.recModelAssetForLang("ko"),
        )

        // JaCtcFilter skips cp932 mask for Korean (and when applyJaMask = false)
        val koLines = listOf("설", "정", "게", "임")
        val koFilter = JaCtcFilter(koLines, applyJaMask = false)
        assertEquals(0, koFilter.invalidCount())
        val numClasses = koLines.size + 2 // blank + dict + trailing space
        val logits = FloatArray(3 * numClasses) { 0.001f }
        logits[0 * numClasses + 1] = 0.95f // 설
        logits[1 * numClasses + 2] = 0.92f // 정
        logits[2 * numClasses + 5] = 0.90f // space
        val decoded = koFilter.decodeGreedy(logits, 3, numClasses, srcLang = "ko")
        assertEquals("설정 ", decoded.text)

        // Clean & preserve spaces in Korean text
        assertEquals("게임으로 돌아가기", OcrPostProcessor.cleanOcrText("게임으로  돌아가기", srcLang = "ko"))
        assertEquals("보상 120개", OcrPostProcessor.cleanOcrText("보상 120개", srcLang = "ko"))
        assertEquals("퀘스트", OcrPostProcessor.cleanOcrText("◆퀘스트", srcLang = "ko"))
        assertEquals("◆퀘스트◆", OcrPostProcessor.cleanOcrText("◆퀘스트◆", srcLang = "ko"))
        assertEquals("설정", OcrPostProcessor.cleanOcrText("*설정", srcLang = "ko"))

        // Language filtering for ko -> zh-CN
        assertTrue(OcrPostProcessor.shouldTranslate("게임으로 돌아가기", srcLang = "ko", destLang = "zh-CN"))
        assertTrue(OcrPostProcessor.shouldTranslate("보상 120개", srcLang = "ko", destLang = "zh-CN"))
        assertTrue(OcrPostProcessor.shouldTranslate("공격력 +15%", srcLang = "ko", destLang = "zh-CN"))
        assertFalse(OcrPostProcessor.shouldTranslate("가000000", srcLang = "ko", destLang = "zh-CN"))
        assertFalse(OcrPostProcessor.shouldTranslate("开始游戏", srcLang = "ko", destLang = "zh-CN"))
        assertTrue(OcrPostProcessor.isUntranslatedEcho("설정", "설정", srcLang = "ko", destLang = "zh-CN"))
        assertFalse(OcrPostProcessor.isUntranslatedEcho("설정", "设置", srcLang = "ko", destLang = "zh-CN"))

        // Same-row fragment merge preserves spaces between Korean words & blocks trailing keycaps
        val koRow = listOf(
            OcrBox(10f, 50f, 95f, 74f, "게임으로"),
            OcrBox(101f, 50f, 190f, 74f, "돌아가기"),
            OcrBox(10f, 100f, 65f, 124f, "보상"),
            OcrBox(70f, 100f, 130f, 124f, "120개"),
            OcrBox(10f, 150f, 100f, 174f, "스킬 사용"),
            OcrBox(108f, 150f, 134f, 174f, "G"),
        )
        val koRowMerged = OcrPostProcessor.mergeSameRowFragments(koRow, srcLang = "ko")
        val koRowTexts = koRowMerged.map { it.text }
        assertTrue("게임으로 돌아가기" in koRowTexts)
        assertTrue("보상 120개" in koRowTexts)
        assertTrue("스킬 사용" in koRowTexts)
        assertFalse("스킬 사용 G" in koRowTexts)
        assertFalse("스킬 사용G" in koRowTexts)

        // Paragraph merge joins wrapped Korean lines with space while isolating stat lines
        val koPara = listOf(
            OcrBox(20f, 100f, 260f, 124f, "공격력 +15%"),
            OcrBox(20f, 132f, 300f, 156f, "공격력이 120% 상승하고"),
            OcrBox(20f, 160f, 200f, 184f, "5초간 지속됩니다."),
        )
        val koMerged = OcrPostProcessor.mergeLinesIntoParagraphs(koPara, srcLang = "ko")
        assertEquals(2, koMerged.size)
        assertEquals("공격력 +15%", koMerged[0].text)
        assertEquals("공격력이 120% 상승하고 5초간 지속됩니다.", koMerged[1].text)

        // Real bundled Korean dictionary loads cleanly with zero cp932 mask entries
        val koDictText = resolveRepoFile("models/ocr/ppocrv5_korean_dict.txt").readText(Charsets.UTF_8)
        val realKoFilter = JaCtcFilter.fromRawDictText(koDictText, applyJaMask = false)
        assertEquals(0, realKoFilter.invalidCount())
    }

    @Test
    fun englishOcrReusesSharedMobileModelSkipsJaMaskAndPreservesSpacesAndShortUiLabels() {
        // English reuses ch_PP-OCRv5_rec_mobile_fp16.onnx + ppocrv5_dict.txt without extra weights
        assertEquals(
            "ch_PP-OCRv5_rec_mobile_fp16.onnx" to "ppocrv5_dict.txt",
            PpOcrV5Engine.recModelAssetForLang("en"),
        )
        assertEquals("ja_en", PpOcrV5Engine.recModelKeyForLang("ja"))
        assertEquals("ja_en", PpOcrV5Engine.recModelKeyForLang("en"))
        assertEquals("ko", PpOcrV5Engine.recModelKeyForLang("ko"))

        // JaCtcFilter skips cp932 mask when srcLang == "en"
        val lines = MutableList(10010) { "a" }
        lines[0] = "P"
        lines[1] = "术" // non-cp932 char: masked in ja, unmasked in en
        lines[2] = "l"
        val filter = JaCtcFilter(lines, applyJaMask = true)
        val numClasses = lines.size + 2
        val logits = FloatArray(2 * numClasses) { 0.001f }
        logits[0 * numClasses + 1] = 0.95f
        logits[1 * numClasses + 2] = 0.90f
        logits[1 * numClasses + 3] = 0.80f
        assertEquals("Pl", filter.decodeGreedy(logits, 2, numClasses, srcLang = "ja").text)
        assertEquals("P术", filter.decodeGreedy(logits, 2, numClasses, srcLang = "en").text)

        // Short English game UI labels preserved; URLs, pure numbers, snake_case, and Chinese filtered
        for (label in listOf("Play", "Back", "Exit", "Save", "Load", "Shop", "Map", "OK", "ATK", "DEF", "Start Game", "Lv.50 Boss")) {
            assertTrue("Expected '$label' to be translated in en mode", OcrPostProcessor.shouldTranslate(label, srcLang = "en", destLang = "zh-CN"))
        }
        assertFalse(OcrPostProcessor.shouldTranslate("https://example.com/game", srcLang = "en", destLang = "zh-CN"))
        assertFalse(OcrPostProcessor.shouldTranslate("12345", srcLang = "en", destLang = "zh-CN"))
        assertFalse(OcrPostProcessor.shouldTranslate("player_hp_max", srcLang = "en", destLang = "zh-CN"))
        assertFalse(OcrPostProcessor.shouldTranslate("开始游戏", srcLang = "en", destLang = "zh-CN"))

        // Clean & space preservation in English row and paragraph merging
        assertEquals("Start Game", OcrPostProcessor.cleanOcrText("◆Start  Game", srcLang = "en"))
        assertEquals("Settings", OcrPostProcessor.cleanOcrText("*Settings", srcLang = "en"))

        val enRow = listOf(
            OcrBox(10f, 50f, 70f, 74f, "Start"),
            OcrBox(77f, 50f, 145f, 74f, "Game"),
            OcrBox(10f, 100f, 95f, 124f, "Critical"),
            OcrBox(102f, 100f, 175f, 124f, "Rate"),
            OcrBox(10f, 150f, 90f, 174f, "Interact"),
            OcrBox(98f, 150f, 122f, 174f, "F"),
            OcrBox(10f, 200f, 70f, 224f, "Menu"),
            OcrBox(78f, 200f, 118f, 224f, "ESC"),
            OcrBox(10f, 250f, 65f, 274f, "Open"),
            OcrBox(70f, 250f, 82f, 274f, "A"),
        )
        val enRowMerged = OcrPostProcessor.mergeSameRowFragments(enRow, srcLang = "en")
        val enTexts = enRowMerged.map { it.text }
        assertTrue("Start Game" in enTexts)
        assertTrue("Critical Rate" in enTexts)
        assertTrue("Interact" in enTexts)
        assertFalse("Interact F" in enTexts)
        assertTrue("Menu" in enTexts)
        assertFalse("Menu ESC" in enTexts)
        assertTrue("Open A" in enTexts)

        val enPara = listOf(
            OcrBox(20f, 100f, 300f, 124f, "Increases attack power by 20%"),
            OcrBox(20f, 130f, 210f, 154f, "for 8 seconds."),
        )
        val enMerged = OcrPostProcessor.mergeLinesIntoParagraphs(enPara, srcLang = "en")
        assertEquals(1, enMerged.size)
        assertEquals("Increases attack power by 20% for 8 seconds.", enMerged[0].text)
    }
}
