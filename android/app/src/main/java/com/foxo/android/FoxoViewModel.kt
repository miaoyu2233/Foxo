package com.foxo.android

import android.content.Context
import android.os.Handler
import android.os.Looper
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.lifecycle.ViewModel
import androidx.lifecycle.ViewModelProvider
import androidx.lifecycle.viewModelScope
import com.foxo.android.cache.TranslateCacheStore
import com.foxo.android.config.FoxoSettings
import com.foxo.android.config.buildLocalAiBaseUrl
import com.foxo.android.config.normalizeLocalAiBackend
import com.foxo.android.pack.GamePack
import com.foxo.android.pack.GamePackSummary
import com.foxo.android.pack.OnlinePacksUiState
import com.foxo.android.pack.PackBuildResult
import com.foxo.android.pack.PackBuildStage
import com.foxo.android.pack.PackBuildUsage
import com.foxo.android.pack.PackStore
import com.foxo.android.pack.PackSyncAction
import com.foxo.android.pack.PackSyncMode
import com.foxo.android.pack.PackSyncResult
import com.foxo.android.pack.RemotePackItem
import com.foxo.android.pipeline.FoxoServiceBridge
import com.foxo.android.translation.AiPromptBuilder
import com.foxo.android.translation.AiTranslator
import com.foxo.android.translation.CancelToken
import com.foxo.android.translation.IndexedText
import com.foxo.android.translation.LanAiDiscovery
import com.foxo.android.translation.LocalAiDetectResult
import com.foxo.android.translation.NetworkSecurityGuard
import com.foxo.android.ui.FoxoStrings
import com.foxo.android.ui.design.FoxoToastMessage
import com.foxo.android.ui.design.FoxoToastTone
import com.foxo.android.ui.foxoStrings
import com.foxo.android.ui.screens.PackBuildStatusTone
import com.foxo.android.ui.screens.PackBuilderDialogState
import com.foxo.android.ui.screens.PackBuilderUiState
import com.foxo.android.updater.FoxoUpdater
import com.foxo.android.updater.UpdateStatus
import com.foxo.android.updater.UpdateUiState
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import java.io.File
import java.util.Locale
import java.util.concurrent.atomic.AtomicBoolean

enum class MainTab(val key: String) {
    HOME("home"),
    SETTINGS("settings"),
    PACKS("packs"),
}

data class LocalAiUiState(
    val detecting: Boolean = false,
    val progressText: String = "",
    val result: LocalAiDetectResult? = null,
)

data class TestTranslateUiState(
    val running: Boolean = false,
    val ok: Boolean? = null,
    val sourceText: String = "",
    val translatedText: String = "",
    val latencyText: String = "",
    val errorText: String = "",
)

class FoxoViewModel(
    appContext: Context,
    internal val container: AppContainer = FoxoApplication.appContainer(appContext),
) : ViewModel() {

    private val appContext: Context = appContext.applicationContext ?: appContext
    private val mainHandler = Handler(Looper.getMainLooper())
    private val updateCancelFlag = AtomicBoolean(false)
    private val packSyncCancelFlag = AtomicBoolean(false)
    private var updateJob: Job? = null
    private var packBuildJob: Job? = null
    private var packCatalogJob: Job? = null
    private var packSyncJob: Job? = null
    private var refreshPacksJob: Job? = null
    private var localAiDetectJob: Job? = null
    private var testTranslateJob: Job? = null
    private var testTranslateCancelToken: CancelToken? = null
    private var packBuildCancelToken: CancelToken? = null
    private var autoCheckScheduled = false
    var deferredPermissionApk: File? = null

    val cacheStore: TranslateCacheStore get() = container.cacheStore
    val aiTranslator: AiTranslator get() = container.aiTranslator
    val updater: FoxoUpdater get() = container.updater

    var settingsState by mutableStateOf(container.configStore.load())
        private set
    var packsState by mutableStateOf<List<GamePackSummary>>(emptyList())
        private set
    var activeTab by mutableStateOf(MainTab.HOME)
        private set
    var settingsSubTabRequest by mutableStateOf<Pair<String, Long>?>(null)
        private set
    var showOnboarding by mutableStateOf(!settingsState.onboardingCompleted)
        private set
    var toastMessage by mutableStateOf<FoxoToastMessage?>(null)
        private set
    var lastCrashLog by mutableStateOf(FoxoCrashHandler.readLastCrash(this.appContext))
        private set
    var updateUiState by mutableStateOf(UpdateUiState())
        private set
    var packBuilderUiState by mutableStateOf(
        PackBuilderUiState(srcLang = FoxoSettings.normalizeSrcLang(settingsState.srcLang))
    )
        private set
    var onlinePacksUiState by mutableStateOf(OnlinePacksUiState())
        private set
    var packDialogState by mutableStateOf<PackBuilderDialogState?>(null)
        private set
    var pendingInstallApkEvent by mutableStateOf<File?>(null)
        private set
    var localAiUiState by mutableStateOf(LocalAiUiState())
        private set
    var testTranslateUiState by mutableStateOf(TestTranslateUiState())
        private set

    init {
        refreshGamePacksAsync()
        scheduleAutoChecksIfNeeded()
    }

    override fun onCleared() {
        updateCancelFlag.set(true)
        updateJob?.cancel()
        packBuildCancelToken?.cancel()
        packBuildCancelToken = null
        packBuildJob?.cancel()
        packCatalogJob?.cancel()
        packSyncCancelFlag.set(true)
        packSyncJob?.cancel()
        refreshPacksJob?.cancel()
        localAiDetectJob?.cancel()
        testTranslateCancelToken?.cancel()
        testTranslateCancelToken = null
        testTranslateJob?.cancel()
        mainHandler.removeCallbacksAndMessages(null)
        super.onCleared()
    }

    private fun scheduleAutoChecksIfNeeded() {
        if (autoCheckScheduled) return
        autoCheckScheduled = true
        if (settingsState.autoCheckUpdate && lastCrashLog == null) {
            viewModelScope.launch {
                delay(1500L)
                if (updateUiState.status == UpdateStatus.IDLE) {
                    triggerCheckUpdates(silent = true)
                }
                val cat = onlinePacksUiState.catalog
                if ((cat == null || cat.fromCache) && !onlinePacksUiState.checking) {
                    triggerCheckPackCatalog(silent = true)
                }
            }
        }
    }

    fun selectTab(tab: MainTab) {
        activeTab = tab
    }

    fun openSettingsTranslationTab() {
        settingsSubTabRequest = "translation" to System.nanoTime()
        activeTab = MainTab.SETTINGS
    }

    fun updateShowOnboarding(visible: Boolean) {
        showOnboarding = visible
    }

    fun completeOnboarding() {
        persistAndSyncSettings(settingsState.copy(onboardingCompleted = true))
        showOnboarding = false
    }

    fun dismissToast() {
        toastMessage = null
    }

    fun showToast(text: String, tone: FoxoToastTone = FoxoToastTone.INFO) {
        toastMessage = FoxoToastMessage(text = text, tone = tone)
    }

    fun clearCrashLog() {
        FoxoCrashHandler.clearLastCrash(appContext)
        lastCrashLog = null
    }

    fun consumePendingInstallApk() {
        pendingInstallApkEvent = null
    }

    fun markApkVerificationFailed() {
        val errText = foxoStrings(settingsState.language).toastUpdateInstallFailed
        updateUiState = updateUiState.copy(
            status = UpdateStatus.ERROR,
            downloadedApkPath = null,
            errorMessage = errText,
        )
    }

    fun reloadSettingsFromDisk() {
        settingsState = container.configStore.load()
    }

    suspend fun syncServicePersistedSettings() {
        val persisted = withContext(Dispatchers.IO) { container.configStore.load() }
        if (persisted.captureMode != settingsState.captureMode ||
            persisted.regionRect != settingsState.regionRect
        ) {
            settingsState = persisted
        }
    }

    fun persistAndSyncSettings(updated: FoxoSettings) {
        val saved = container.configStore.save(updated)
        settingsState = saved
        FoxoServiceBridge.updateSettings(saved)
    }

    fun switchAiMode(targetMode: String) {
        val switched = settingsState.switchAiMode(targetMode)
        persistAndSyncSettings(switched)
        testTranslateCancelToken?.cancel()
        testTranslateJob?.cancel()
        testTranslateUiState = TestTranslateUiState()
        if (switched.aiMode == "local") {
            triggerDetectLocalAi(silent = true)
        } else {
            localAiDetectJob?.cancel()
            localAiUiState = localAiUiState.copy(detecting = false)
        }
    }

    fun selectLocalAiBackend(backend: String) {
        val normBackend = normalizeLocalAiBackend(backend)
        val cur = settingsState
        val backendChanged = cur.aiMode != "local" || normalizeLocalAiBackend(cur.localAiBackend) != normBackend
        val updated = cur.copy(
            aiMode = "local",
            localAiBackend = normBackend,
            ai = cur.ai.copy(
                baseUrl = buildLocalAiBaseUrl(normBackend, cur.localAiHost),
                apiKey = "",
                model = if (backendChanged) "" else cur.ai.model,
            ),
        )
        persistAndSyncSettings(updated)
        if (backendChanged) {
            localAiUiState = LocalAiUiState()
            testTranslateCancelToken?.cancel()
            testTranslateJob?.cancel()
            testTranslateUiState = TestTranslateUiState()
        }
        triggerDetectLocalAi(silent = true)
    }

    fun triggerAutoDetectLocalAiIfNeeded() {
        if (settingsState.aiMode == "local" && localAiUiState.result == null && !localAiUiState.detecting) {
            triggerDetectLocalAi(silent = true)
        }
    }

    fun triggerTestTranslate() {
        val snap = settingsState
        val model = snap.ai.model.trim()
        val baseUrl = snap.ai.baseUrl.trim()
        val isLocal = snap.aiMode == "local" || NetworkSecurityGuard.isLoopbackOrPrivateLanUrl(baseUrl)
        if (model.isEmpty()) {
            testTranslateUiState = TestTranslateUiState(
                running = false,
                ok = false,
                errorText = if (isLocal) {
                    "尚未选择本地模型，请先点击「自动检测局域网」或加载模型"
                } else {
                    "请先填写模型名称"
                },
            )
            return
        }
        if (snap.ai.apiKey.isBlank() && !isLocal) {
            testTranslateUiState = TestTranslateUiState(
                running = false,
                ok = false,
                errorText = "请先填写 API Key",
            )
            return
        }
        val normSrc = FoxoSettings.normalizeSrcLang(snap.srcLang)
        val sample = when (normSrc) {
            "ko" -> "검을 휘둘러 눈앞의 적을 쓰러뜨려라!"
            "en" -> "Swing your blade and defeat the enemy ahead!"
            else -> "剣を振るい、目の前の敵を倒せ！"
        }
        testTranslateCancelToken?.cancel()
        testTranslateJob?.cancel()
        val token = CancelToken()
        testTranslateCancelToken = token
        testTranslateUiState = TestTranslateUiState(
            running = true,
            ok = null,
            sourceText = sample,
        )
        testTranslateJob = viewModelScope.launch {
            val res = withContext(Dispatchers.IO) {
                val prompt = AiPromptBuilder.buildStaticSystemPrompt(
                    srcLang = normSrc,
                    destLang = snap.destLang,
                    isBatch = true,
                )
                container.aiTranslator.translateChunk(
                    batch = listOf(IndexedText(0, sample)),
                    staticSystemPrompt = prompt,
                    settings = snap,
                    cancelToken = token,
                )
            }
            if (token.isCancelled()) return@launch
            val translated = res.translations[0]?.trim().orEmpty()
            if (translated.isNotEmpty()) {
                val ttft = res.metrics?.ttftMs
                val total = res.metrics?.totalMs
                val latency = when {
                    ttft != null && total != null -> "首字 ${ttft}ms / 总计 ${total}ms"
                    total != null -> "总计 ${total}ms"
                    else -> ""
                }
                testTranslateUiState = TestTranslateUiState(
                    running = false,
                    ok = true,
                    sourceText = sample,
                    translatedText = translated,
                    latencyText = latency,
                )
            } else {
                testTranslateUiState = TestTranslateUiState(
                    running = false,
                    ok = false,
                    sourceText = sample,
                    errorText = res.error.ifBlank { "未返回译文，请检查接口地址、模型名称与网络连接" },
                )
            }
        }
    }

    fun updateLocalAiHost(host: String, triggerDetect: Boolean = false) {
        val cur = settingsState
        val backend = normalizeLocalAiBackend(cur.localAiBackend)
        val trimmed = host.trim()
        val updated = cur.copy(
            aiMode = "local",
            localAiBackend = backend,
            localAiHost = trimmed,
            ai = cur.ai.copy(
                baseUrl = buildLocalAiBaseUrl(backend, trimmed.ifEmpty { "127.0.0.1" }),
                apiKey = "",
            ),
        )
        persistAndSyncSettings(updated)
        if (triggerDetect) {
            triggerDetectLocalAi(silent = false)
        }
    }

    fun selectLocalAiModel(modelId: String) {
        val clean = modelId.trim()
        if (clean.isEmpty()) return
        persistAndSyncSettings(settingsState.copy(ai = settingsState.ai.copy(model = clean)))
    }

    fun triggerDetectLocalAi(silent: Boolean = false) {
        val snap = settingsState
        val backend = normalizeLocalAiBackend(snap.localAiBackend)
        val backendLabel = if (backend == "lmstudio") "LM Studio" else "Ollama"
        val preferredHost = snap.localAiHost.trim()
        localAiDetectJob?.cancel()
        localAiUiState = localAiUiState.copy(
            detecting = true,
            progressText = "正在自动扫描局域网内的 $backendLabel...",
        )
        localAiDetectJob = viewModelScope.launch {
            val res = LanAiDiscovery.discoverAndDetectLocalAiService(
                translator = container.aiTranslator,
                backend = backend,
                preferredHost = preferredHost,
                onProgress = { msg ->
                    mainHandler.post {
                        if (localAiUiState.detecting) {
                            localAiUiState = localAiUiState.copy(progressText = msg)
                        }
                    }
                },
            )
            localAiUiState = LocalAiUiState(detecting = false, progressText = "", result = res)
            val latest = settingsState
            if (latest.aiMode == "local" && normalizeLocalAiBackend(latest.localAiBackend) == backend) {
                val discoveredHost = res.discoveredHost.trim()
                val nextHost = if (discoveredHost.isNotEmpty() && (res.ok || res.running)) {
                    discoveredHost
                } else {
                    latest.localAiHost
                }
                val resolvedBaseUrl = res.baseUrl.ifBlank {
                    buildLocalAiBaseUrl(backend, nextHost.ifBlank { "127.0.0.1" })
                }
                val currentModelValid = latest.ai.model.isNotBlank() && latest.ai.model in res.models
                val chosenModel = when {
                    currentModelValid -> latest.ai.model
                    res.recommendedModel.isNotBlank() -> res.recommendedModel
                    else -> latest.ai.model
                }
                if (nextHost != latest.localAiHost ||
                    resolvedBaseUrl != latest.ai.baseUrl ||
                    chosenModel != latest.ai.model
                ) {
                    persistAndSyncSettings(
                        latest.copy(
                            localAiHost = nextHost,
                            ai = latest.ai.copy(
                                baseUrl = resolvedBaseUrl,
                                apiKey = "",
                                model = chosenModel,
                            ),
                        ),
                    )
                }
            }
            if (!silent) {
                if (res.ok) {
                    val hostTag = if (res.discoveredHost.isNotBlank()) "（${res.discoveredHost}）" else ""
                    showToast("已自动发现局域网 $backendLabel$hostTag，共 ${res.models.size} 个模型", FoxoToastTone.SUCCESS)
                } else if (res.error.isNotBlank()) {
                    showToast(res.error, FoxoToastTone.ERROR)
                }
            }
        }
    }

    fun selectPack(packId: String) {
        val strings = foxoStrings(settingsState.language)
        packDialogState = null
        persistAndSyncSettings(settingsState.copy(activeGamePack = packId))
        if (packId == "none") {
            showToast(strings.packDisabledToast, FoxoToastTone.INFO)
        } else {
            val name = packsState.firstOrNull { it.id == packId }?.name ?: packId
            showToast("${strings.packActivatedToast}: $name", FoxoToastTone.SUCCESS)
        }
    }

    fun updatePackBuilderGameName(value: String) {
        packBuilderUiState = packBuilderUiState.copy(gameName = value)
    }

    fun updatePackBuilderSrcLang(srcLang: String) {
        packBuilderUiState = packBuilderUiState.copy(srcLang = FoxoSettings.normalizeSrcLang(srcLang))
    }

    fun updatePackBuilderReferenceText(value: String) {
        packBuilderUiState = packBuilderUiState.copy(referenceText = value)
    }

    fun updatePackBuilderEnableSearch(enabled: Boolean) {
        packBuilderUiState = packBuilderUiState.copy(enableSearch = enabled)
    }

    fun dismissPackDialog() {
        packDialogState = null
    }

    fun requestDeletePack(pack: GamePackSummary) {
        packDialogState = PackBuilderDialogState.ConfirmDelete(pack.id, pack.name)
    }

    fun requestResetOfficial(item: RemotePackItem) {
        packDialogState = PackBuilderDialogState.ConfirmResetOfficial(item)
    }

    fun requestStartPackBuild() {
        val pb = foxoStrings(settingsState.language).packBuilder
        if (packBuilderUiState.isRunning) {
            showToast(pb.packTaskBusyToast, FoxoToastTone.INFO)
            return
        }
        val gname = packBuilderUiState.gameName.trim()
        if (gname.isEmpty()) {
            showToast(pb.packNeedGameNameToast, FoxoToastTone.ERROR)
            return
        }
        val prov = com.foxo.android.pack.PackBuilder.resolveProvider(settingsState)
        if (!prov.supported) {
            packDialogState = PackBuilderDialogState.ProviderUnsupported(prov.reason)
            return
        }
        packDialogState = PackBuilderDialogState.ConfirmBuild(
            gameName = gname,
            srcLang = FoxoSettings.normalizeSrcLang(packBuilderUiState.srcLang),
            provider = prov,
            enableSearch = packBuilderUiState.enableSearch,
        )
    }

    fun requestUpdatePack(pack: GamePackSummary) {
        val strings = foxoStrings(settingsState.language)
        val pb = strings.packBuilder
        if (packBuilderUiState.isRunning) {
            showToast(pb.packTaskBusyToast, FoxoToastTone.INFO)
            return
        }
        packBuilderUiState = packBuilderUiState.copy(gameName = pack.name)
        val prov = com.foxo.android.pack.PackBuilder.resolveProvider(settingsState)
        if (!prov.supported) {
            packDialogState = PackBuilderDialogState.ProviderUnsupported(prov.reason)
            return
        }
        packDialogState = PackBuilderDialogState.ConfirmUpdate(
            packId = pack.id,
            packName = pack.name,
            updatedAt = pack.updatedAt,
            provider = prov,
            enableSearch = packBuilderUiState.enableSearch,
            isFork = pack.isOfficial,
        )
    }

    fun startPackBuild(gameName: String, enableSearch: Boolean, srcLang: String = packBuilderUiState.srcLang) {
        packDialogState = null
        if (packBuilderUiState.isRunning) return
        val snapshotSettings = settingsState
        val targetSrcLang = FoxoSettings.normalizeSrcLang(srcLang)
        val strings = foxoStrings(snapshotSettings.language)
        val pb = strings.packBuilder
        val refText = packBuilderUiState.referenceText
        val token = CancelToken()
        packBuildCancelToken = token
        packBuildJob?.cancel()
        packBuilderUiState = packBuilderUiState.copy(
            isRunning = true,
            isUpdate = false,
            progressPercent = 8,
            statusText = String.format(Locale.US, pb.packPreparingBuildFmt, gameName),
            statusTone = PackBuildStatusTone.NEUTRAL,
            usage = PackBuildUsage(),
        )
        packBuildJob = viewModelScope.launch {
            try {
                val res = withContext(Dispatchers.IO) {
                    container.packBuilder.buildGamePackWithAi(
                        gameName = gameName,
                        settings = snapshotSettings,
                        gamePackManager = container.gamePackManager,
                        tier = "standard",
                        enableSearch = enableSearch,
                        referenceText = refText,
                        mergeExisting = true,
                        srcLangOverride = targetSrcLang,
                        cancelToken = token,
                        onProgress = { step, total, stage, stageGame, usage ->
                            val stageText = formatStageText(strings, stage, stageGame)
                            val pct = (((step - 0.35f) / total.coerceAtLeast(1)) * 100f)
                                .toInt()
                                .coerceIn(10, 95)
                            mainHandler.post {
                                if (packBuildCancelToken === token) {
                                    packBuilderUiState = packBuilderUiState.copy(
                                        progressPercent = pct,
                                        statusText = "[$step/$total] $stageText",
                                        statusTone = PackBuildStatusTone.NEUTRAL,
                                        usage = usage,
                                    )
                                }
                            }
                        },
                    )
                }
                handlePackBuildFinished(res, strings)
            } catch (ce: CancellationException) {
                throw ce
            } catch (e: Exception) {
                val msg = e.message?.trim().orEmpty().ifBlank { e.javaClass.simpleName }
                handlePackBuildFailed(msg, strings)
            }
        }
    }

    fun startPackUpdate(packId: String, packName: String, enableSearch: Boolean) {
        packDialogState = null
        if (packBuilderUiState.isRunning) return
        val snapshotSettings = settingsState
        val strings = foxoStrings(snapshotSettings.language)
        val pb = strings.packBuilder
        val refText = packBuilderUiState.referenceText
        val token = CancelToken()
        packBuildCancelToken = token
        packBuildJob?.cancel()
        packBuilderUiState = packBuilderUiState.copy(
            isRunning = true,
            isUpdate = true,
            progressPercent = 8,
            statusText = String.format(Locale.US, pb.packPreparingUpdateFmt, packName),
            statusTone = PackBuildStatusTone.NEUTRAL,
            usage = PackBuildUsage(),
        )
        packBuildJob = viewModelScope.launch {
            try {
                val res = withContext(Dispatchers.IO) {
                    container.packBuilder.updateGamePackWithAi(
                        packId = packId,
                        settings = snapshotSettings,
                        gamePackManager = container.gamePackManager,
                        enableSearch = enableSearch,
                        referenceText = refText,
                        cancelToken = token,
                        onProgress = { step, total, stage, stageGame, usage ->
                            val stageText = formatStageText(strings, stage, stageGame)
                            val pct = (((step - 0.35f) / total.coerceAtLeast(1)) * 100f)
                                .toInt()
                                .coerceIn(10, 95)
                            mainHandler.post {
                                if (packBuildCancelToken === token) {
                                    packBuilderUiState = packBuilderUiState.copy(
                                        progressPercent = pct,
                                        statusText = "[$step/$total] $stageText",
                                        statusTone = PackBuildStatusTone.NEUTRAL,
                                        usage = usage,
                                    )
                                }
                            }
                        },
                    )
                }
                handlePackBuildFinished(res, strings)
            } catch (ce: CancellationException) {
                throw ce
            } catch (e: Exception) {
                val msg = e.message?.trim().orEmpty().ifBlank { e.javaClass.simpleName }
                handlePackBuildFailed(msg, strings)
            }
        }
    }

    fun cancelPackBuild() {
        val pb = foxoStrings(settingsState.language).packBuilder
        packBuildCancelToken?.cancel()
        packBuilderUiState = packBuilderUiState.copy(statusText = pb.packStoppingStatus)
    }

    private suspend fun handlePackBuildFinished(res: PackBuildResult, strings: FoxoStrings) {
        val pb = strings.packBuilder
        packBuildCancelToken = null
        packBuildJob = null
        if (res.cancelled) {
            packBuilderUiState = packBuilderUiState.copy(
                isRunning = false,
                progressPercent = 0,
                statusText = pb.packBuildStoppedStatus,
                statusTone = PackBuildStatusTone.NEUTRAL,
                usage = res.usage,
            )
            val partial = res.partialPack
            if (partial != null) {
                packDialogState = PackBuilderDialogState.SavePartial(partial, res.usage.totalTokens)
            }
            return
        }

        val catalogSnapshot = onlinePacksUiState.catalog
        val (summaries, newUpdates) = withContext(Dispatchers.IO) {
            val mgr = container.gamePackManager
            mgr.listPackSummaries() to PackStore.computeUpdates(catalogSnapshot, mgr)
        }
        packsState = summaries
        if (onlinePacksUiState.catalog != null) {
            onlinePacksUiState = onlinePacksUiState.copy(updates = newUpdates)
        }
        FoxoServiceBridge.requestReloadGamePacks()

        when {
            res.isUpdate && res.upToDate -> {
                packBuilderUiState = packBuilderUiState.copy(
                    isRunning = false,
                    progressPercent = 100,
                    statusText = String.format(Locale.US, pb.packUpdateUpToDateStatusFmt, res.name),
                    statusTone = PackBuildStatusTone.SUCCESS,
                    usage = res.usage,
                )
                packDialogState = PackBuilderDialogState.UpdateUpToDate(res)
            }
            res.isUpdate -> {
                packBuilderUiState = packBuilderUiState.copy(
                    isRunning = false,
                    progressPercent = 100,
                    statusText = String.format(
                        Locale.US,
                        pb.packUpdateDoneStatusFmt,
                        res.name,
                        res.addedTerms,
                        res.addedEntries,
                    ),
                    statusTone = PackBuildStatusTone.SUCCESS,
                    usage = res.usage,
                )
                packDialogState = PackBuilderDialogState.UpdateCompleted(res)
            }
            else -> {
                packBuilderUiState = packBuilderUiState.copy(
                    isRunning = false,
                    progressPercent = 100,
                    statusText = String.format(
                        Locale.US,
                        pb.packBuildDoneStatusFmt,
                        res.name,
                        res.termsCount,
                        res.entriesCount,
                    ),
                    statusTone = PackBuildStatusTone.SUCCESS,
                    usage = res.usage,
                )
                packDialogState = PackBuilderDialogState.BuildCompleted(res)
            }
        }
    }

    private fun handlePackBuildFailed(errMsg: String, strings: FoxoStrings) {
        val pb = strings.packBuilder
        packBuildCancelToken = null
        packBuildJob = null
        packBuilderUiState = packBuilderUiState.copy(
            isRunning = false,
            progressPercent = 0,
            statusText = String.format(Locale.US, pb.packBuildFailedStatusFmt, errMsg),
            statusTone = PackBuildStatusTone.ERROR,
        )
        packDialogState = PackBuilderDialogState.BuildFailed(errMsg)
    }

    fun savePartialPack(partial: GamePack) {
        packDialogState = null
        val pb = foxoStrings(settingsState.language).packBuilder
        val catalogSnapshot = onlinePacksUiState.catalog
        viewModelScope.launch {
            val (summaries, newUpdates) = withContext(Dispatchers.IO) {
                val mgr = container.gamePackManager
                mgr.savePackData(partial, mergeExisting = true)
                mgr.listPackSummaries() to PackStore.computeUpdates(catalogSnapshot, mgr)
            }
            packsState = summaries
            if (onlinePacksUiState.catalog != null) {
                onlinePacksUiState = onlinePacksUiState.copy(updates = newUpdates)
            }
            FoxoServiceBridge.requestReloadGamePacks()
            showToast(pb.packPartialSavedToast, FoxoToastTone.SUCCESS)
        }
    }

    fun deleteCustomPack(packId: String) {
        packDialogState = null
        val pb = foxoStrings(settingsState.language).packBuilder
        val catalogSnapshot = onlinePacksUiState.catalog
        viewModelScope.launch {
            val (deleted, summaries, newUpdates) = withContext(Dispatchers.IO) {
                val mgr = container.gamePackManager
                val ok = mgr.deleteCustomPack(packId)
                if (ok) {
                    runCatching { container.cacheStore.clear(gamePack = packId) }
                }
                Triple(ok, mgr.listPackSummaries(), PackStore.computeUpdates(catalogSnapshot, mgr))
            }
            if (deleted) {
                packsState = summaries
                if (onlinePacksUiState.catalog != null) {
                    onlinePacksUiState = onlinePacksUiState.copy(updates = newUpdates)
                }
                if (settingsState.activeGamePack == packId) {
                    val fallback = if (summaries.any { it.id == "azur_promilia" }) "azur_promilia" else "none"
                    persistAndSyncSettings(settingsState.copy(activeGamePack = fallback))
                }
                FoxoServiceBridge.requestReloadGamePacks()
                showToast(pb.packDeletedToast, FoxoToastTone.INFO)
            }
        }
    }

    fun triggerCheckUpdates(silent: Boolean) {
        if (updateUiState.status == UpdateStatus.CHECKING || updateUiState.status == UpdateStatus.DOWNLOADING) {
            return
        }
        val strings = foxoStrings(settingsState.language)
        val isZh = !settingsState.language.lowercase().startsWith("en")
        val fallbackNotes = FoxoUpdater.defaultLocalReleaseNotes(zh = isZh)
        updateUiState = updateUiState.copy(
            status = UpdateStatus.CHECKING,
            errorMessage = "",
        )
        viewModelScope.launch {
            val info = withContext(Dispatchers.IO) {
                container.updater.checkForUpdates(
                    currentVersion = BuildConfig.VERSION_NAME,
                    fallbackNotes = fallbackNotes,
                )
            }
            updateUiState = updateUiState.copy(
                status = info.status,
                info = info,
                downloadedBytes = 0L,
                totalBytes = 0L,
                downloadedApkPath = null,
                errorMessage = info.error,
            )
            when (info.status) {
                UpdateStatus.UPDATE_AVAILABLE -> {
                    showToast(
                        String.format(Locale.US, strings.toastUpdateAvailableFmt, info.latestVersion),
                        FoxoToastTone.INFO,
                    )
                }
                UpdateStatus.UP_TO_DATE -> if (!silent) {
                    showToast(strings.toastUpdateUpToDate, FoxoToastTone.SUCCESS)
                }
                UpdateStatus.ERROR -> if (!silent) {
                    showToast(
                        String.format(Locale.US, strings.updateStatusErrorFmt, info.error),
                        FoxoToastTone.ERROR,
                    )
                }
                else -> {}
            }
        }
    }

    fun triggerDownloadOrInstallUpdate() {
        val state = updateUiState
        if (state.status == UpdateStatus.READY_TO_INSTALL && !state.downloadedApkPath.isNullOrBlank()) {
            val existing = File(state.downloadedApkPath)
            if (existing.isFile) {
                pendingInstallApkEvent = existing
                return
            }
        }
        val info = state.info ?: return
        if (info.assetUrl.isBlank() || state.status == UpdateStatus.DOWNLOADING) return

        val strings = foxoStrings(settingsState.language)
        updateCancelFlag.set(false)
        updateJob?.cancel()
        updateUiState = state.copy(
            status = UpdateStatus.DOWNLOADING,
            downloadedBytes = 0L,
            totalBytes = info.assetSize,
            downloadedApkPath = null,
            errorMessage = "",
        )
        val updateDir = File(appContext.cacheDir, "updates")
        updateJob = viewModelScope.launch {
            val result = withContext(Dispatchers.IO) {
                container.updater.downloadApk(
                    info = info,
                    targetDir = updateDir,
                    cancelFlag = updateCancelFlag,
                    onProgress = { dl, total ->
                        mainHandler.post {
                            if (updateUiState.status == UpdateStatus.DOWNLOADING) {
                                updateUiState = updateUiState.copy(
                                    downloadedBytes = dl,
                                    totalBytes = total,
                                )
                            }
                        }
                    },
                )
            }
            result.onSuccess { apkFile ->
                updateUiState = updateUiState.copy(
                    status = UpdateStatus.READY_TO_INSTALL,
                    downloadedApkPath = apkFile.absolutePath,
                )
                pendingInstallApkEvent = apkFile
            }.onFailure { err ->
                if (err is FoxoUpdater.CancelledException || updateCancelFlag.get()) {
                    updateUiState = updateUiState.copy(
                        status = UpdateStatus.UPDATE_AVAILABLE,
                        downloadedBytes = 0L,
                        downloadedApkPath = null,
                    )
                    showToast(strings.toastUpdateDownloadCancelled, FoxoToastTone.INFO)
                } else {
                    val msg = err.message?.trim().orEmpty().ifBlank { err.javaClass.simpleName }
                    updateUiState = updateUiState.copy(
                        status = UpdateStatus.ERROR,
                        errorMessage = msg,
                    )
                    showToast(String.format(Locale.US, strings.updateStatusErrorFmt, msg), FoxoToastTone.ERROR)
                }
            }
        }
    }

    fun cancelUpdateDownload() {
        updateCancelFlag.set(true)
    }

    fun refreshGamePacksAsync() {
        val existingCatalog = onlinePacksUiState.catalog
        val existingUpdates = onlinePacksUiState.updates
        refreshPacksJob?.cancel()
        refreshPacksJob = viewModelScope.launch {
            val (summaries, cachedCat, cachedUpd) = withContext(Dispatchers.IO) {
                runCatching {
                    val mgr = container.gamePackManager
                    mgr.reload()
                    val cat = existingCatalog ?: container.packStore.loadCachedCatalog()
                    val upd = PackStore.computeUpdates(cat, mgr)
                    Triple(mgr.listPackSummaries(), cat, upd)
                }.getOrDefault(Triple(emptyList(), existingCatalog, existingUpdates))
            }
            packsState = summaries
            val latestCatalog = onlinePacksUiState.catalog
            if (latestCatalog == null && cachedCat != null) {
                onlinePacksUiState = onlinePacksUiState.copy(catalog = cachedCat, updates = cachedUpd)
            } else if (latestCatalog === existingCatalog && latestCatalog != null) {
                onlinePacksUiState = onlinePacksUiState.copy(updates = cachedUpd)
            }
        }
    }

    fun triggerCheckPackCatalog(silent: Boolean) {
        if (onlinePacksUiState.checking || onlinePacksUiState.syncing) return
        val strings = foxoStrings(settingsState.language)
        val source = settingsState.packRepoSource
        onlinePacksUiState = onlinePacksUiState.copy(checking = true, errorMessage = "")
        packCatalogJob?.cancel()
        packCatalogJob = viewModelScope.launch {
            val (cat, updates) = withContext(Dispatchers.IO) {
                val res = container.packStore.fetchCatalog(source = source)
                val upd = PackStore.computeUpdates(res, container.gamePackManager)
                res to upd
            }
            if (cat.success) {
                onlinePacksUiState = onlinePacksUiState.copy(
                    checking = false,
                    catalog = cat,
                    updates = updates,
                    errorMessage = "",
                )
                if (!silent) {
                    if (updates.isNotEmpty()) {
                        showToast(
                            String.format(Locale.US, strings.onlinePacks.toastUpdatesFoundFmt, updates.size),
                            FoxoToastTone.INFO,
                        )
                    } else {
                        showToast(strings.onlinePacks.toastNoUpdatesFound, FoxoToastTone.SUCCESS)
                    }
                }
            } else {
                onlinePacksUiState = onlinePacksUiState.copy(
                    checking = false,
                    errorMessage = cat.error,
                )
                if (!silent) {
                    showToast(cat.error.ifBlank { strings.onlinePacks.checkFailedTitle }, FoxoToastTone.ERROR)
                }
            }
        }
    }

    fun startOnlinePackSync(tasks: List<Pair<RemotePackItem, PackSyncMode>>) {
        packDialogState = null
        if (tasks.isEmpty() || onlinePacksUiState.syncing) return
        val strings = foxoStrings(settingsState.language)
        val op = strings.onlinePacks
        val source = settingsState.packRepoSource
        val prefKey = onlinePacksUiState.catalog?.sourceKey
            ?.takeIf { it.isNotBlank() && it != "cache" && it != "custom" }
            .orEmpty()

        packSyncCancelFlag.set(false)
        onlinePacksUiState = onlinePacksUiState.copy(
            syncing = true,
            syncingPackName = tasks.first().first.name,
            syncingProgressText = if (tasks.size > 1) {
                String.format(Locale.US, op.syncingBatchFmt, tasks.size)
            } else {
                String.format(Locale.US, op.syncingPackFmt, tasks.first().first.name)
            },
        )
        val catalogSnapshot = onlinePacksUiState.catalog
        packSyncJob?.cancel()
        packSyncJob = viewModelScope.launch {
            data class BatchOutcome(
                val okResults: List<PackSyncResult>,
                val errMsgs: List<String>,
                val newSummaries: List<GamePackSummary>,
                val newUpdates: Map<String, RemotePackItem>,
            )

            val outcome = withContext(Dispatchers.IO) {
                val mgr = container.gamePackManager
                val okList = ArrayList<PackSyncResult>()
                val errList = ArrayList<String>()
                tasks.forEachIndexed { idx, (item, mode) ->
                    if (packSyncCancelFlag.get()) return@forEachIndexed
                    val prefix = if (tasks.size > 1) "[${idx + 1}/${tasks.size}] " else ""
                    mainHandler.post {
                        if (onlinePacksUiState.syncing) {
                            onlinePacksUiState = onlinePacksUiState.copy(
                                syncingPackName = item.name,
                                syncingProgressText = prefix + String.format(Locale.US, op.syncingPackFmt, item.name),
                            )
                        }
                    }
                    try {
                        val res = container.packStore.installOrUpdatePack(
                            remoteItem = item,
                            gamePackManager = mgr,
                            source = source,
                            mode = mode,
                            preferredSourceKey = prefKey,
                            cancelFlag = packSyncCancelFlag,
                        )
                        okList.add(res)
                    } catch (e: Exception) {
                        errList.add("${item.name}: ${e.message ?: e.javaClass.simpleName}")
                    }
                }
                mgr.reload()
                val sum = mgr.listPackSummaries()
                val upd = PackStore.computeUpdates(catalogSnapshot, mgr)
                BatchOutcome(okList, errList, sum, upd)
            }

            packsState = outcome.newSummaries
            onlinePacksUiState = onlinePacksUiState.copy(
                syncing = false,
                syncingPackName = "",
                syncingProgressText = "",
                updates = outcome.newUpdates,
            )
            FoxoServiceBridge.requestReloadGamePacks()

            if (outcome.errMsgs.isNotEmpty()) {
                showToast(outcome.errMsgs.joinToString("; "), FoxoToastTone.ERROR)
            }
            if (outcome.okResults.size == 1) {
                val r = outcome.okResults.first()
                when (r.action) {
                    PackSyncAction.INSTALLED -> {
                        packDialogState = PackBuilderDialogState.OnlineSyncDone(
                            title = op.syncDoneTitle,
                            message = String.format(
                                Locale.US,
                                op.syncInstalledMsgFmt,
                                r.name,
                                r.newVersion,
                                r.termsCount,
                                r.entriesCount,
                            ),
                            installedPackId = r.packId,
                        )
                    }
                    PackSyncAction.RESET -> {
                        packDialogState = PackBuilderDialogState.OnlineSyncDone(
                            title = op.syncDoneTitle,
                            message = String.format(
                                Locale.US,
                                op.syncResetMsgFmt,
                                r.name,
                                r.newVersion,
                                r.termsCount,
                                r.entriesCount,
                            ),
                        )
                    }
                    PackSyncAction.UPDATED -> {
                        val st = r.mergeStats
                        packDialogState = PackBuilderDialogState.OnlineSyncDone(
                            title = op.syncDoneTitle,
                            message = String.format(
                                Locale.US,
                                op.syncUpdatedMsgFmt,
                                r.name,
                                r.oldVersion.ifBlank { "?" },
                                r.newVersion,
                                st?.addedTerms ?: 0,
                                st?.addedEntries ?: 0,
                                st?.updatedTerms ?: 0,
                                st?.updatedEntries ?: 0,
                                st?.preservedCustomTerms ?: 0,
                                st?.preservedCustomEntries ?: 0,
                            ),
                        )
                    }
                }
            } else if (outcome.okResults.size > 1) {
                packDialogState = PackBuilderDialogState.OnlineSyncDone(
                    title = op.syncDoneTitle,
                    message = String.format(Locale.US, op.syncBatchDoneMsgFmt, outcome.okResults.size),
                )
            }
        }
    }

    fun saveCustomPackRepoSource(raw: String) {
        val strings = foxoStrings(settingsState.language)
        val trimmed = raw.trim()
        if (trimmed.isNotEmpty()) {
            val (kind, target) = PackStore.normalizePackRepoSource(trimmed)
            if (kind.isEmpty() || target.isEmpty()) {
                showToast(strings.onlinePacks.customSourceInvalidToast, FoxoToastTone.ERROR)
                return
            }
        }
        persistAndSyncSettings(settingsState.copy(packRepoSource = trimmed))
        triggerCheckPackCatalog(silent = false)
    }

    fun resetCustomPackRepoSource() {
        val strings = foxoStrings(settingsState.language)
        persistAndSyncSettings(settingsState.copy(packRepoSource = ""))
        showToast(strings.onlinePacks.customSourceResetToast, FoxoToastTone.INFO)
        triggerCheckPackCatalog(silent = false)
    }

    fun importPackJson(readRawAndFallbackId: () -> Pair<String, String>) {
        val strings = foxoStrings(settingsState.language)
        val catalogSnapshot = onlinePacksUiState.catalog
        viewModelScope.launch {
            val result = withContext(Dispatchers.IO) {
                runCatching {
                    val (raw, fallbackId) = readRawAndFallbackId()
                    val mgr = container.gamePackManager
                    val imported = mgr.importPackFromJson(raw, fallbackId)
                    Triple(imported, mgr.listPackSummaries(), PackStore.computeUpdates(catalogSnapshot, mgr))
                }
            }
            result.onSuccess { (imported, summaries, newUpdates) ->
                val (pack, count) = imported
                packsState = summaries
                if (onlinePacksUiState.catalog != null) {
                    onlinePacksUiState = onlinePacksUiState.copy(updates = newUpdates)
                }
                persistAndSyncSettings(settingsState.copy(activeGamePack = pack.packId))
                FoxoServiceBridge.requestReloadGamePacks()
                showToast("${strings.packImportedToast}: ${pack.name} ($count)", FoxoToastTone.SUCCESS)
            }.onFailure {
                showToast(strings.packImportFailedToast, FoxoToastTone.ERROR)
            }
        }
    }

    fun importEntries(readRawAndFileName: () -> Pair<String, String>) {
        val strings = foxoStrings(settingsState.language)
        val targetPackId = settingsState.activeGamePack
        viewModelScope.launch {
            val result = withContext(Dispatchers.IO) {
                runCatching {
                    val (raw, fileName) = readRawAndFileName()
                    val firstLine = raw.lineSequence().firstOrNull { it.isNotBlank() }.orEmpty()
                    val isTsv = fileName.lowercase().endsWith(".tsv") ||
                        firstLine.count { it == '\t' } > firstLine.count { it == ',' }
                    val mgr = container.gamePackManager
                    val added = mgr.importEntriesFromCsvOrTsv(targetPackId, raw, isTsv)
                    added to mgr.listPackSummaries()
                }
            }
            result.onSuccess { (added, summaries) ->
                if (added > 0) {
                    packsState = summaries
                    FoxoServiceBridge.requestReloadGamePacks()
                    FoxoServiceBridge.updateSettings(settingsState)
                    showToast("${strings.packCsvImportedToast}: $added", FoxoToastTone.SUCCESS)
                } else {
                    showToast(strings.packImportFailedToast, FoxoToastTone.ERROR)
                }
            }.onFailure {
                showToast(strings.packImportFailedToast, FoxoToastTone.ERROR)
            }
        }
    }

    private fun formatStageText(strings: FoxoStrings, stage: PackBuildStage, gameName: String): String {
        val pb = strings.packBuilder
        return when (stage) {
            PackBuildStage.S1_IDENTIFY -> pb.packStageIdentify
            PackBuildStage.S2_TERMS -> pb.packStageTerms
            PackBuildStage.S3_UI_ENTRIES -> pb.packStageUiEntries
            PackBuildStage.S4_VN_ENTRIES -> pb.packStageVnEntries
            PackBuildStage.S4_SLG_ENTRIES -> pb.packStageSlgEntries
            PackBuildStage.S4_OTHER_ENTRIES -> pb.packStageOtherEntries
            PackBuildStage.S4_RPG_ENTRIES -> pb.packStageRpgEntries
            PackBuildStage.UPD_S1_SEARCH -> String.format(Locale.US, pb.packStageUpdSearchFmt, gameName)
            PackBuildStage.UPD_S2_TERMS -> pb.packStageUpdTerms
            PackBuildStage.UPD_S3_ENTRIES -> pb.packStageUpdEntries
        }
    }

    companion object {
        fun factory(context: Context): ViewModelProvider.Factory {
            val appCtx = context.applicationContext ?: context
            return object : ViewModelProvider.Factory {
                @Suppress("UNCHECKED_CAST")
                override fun <T : ViewModel> create(modelClass: Class<T>): T {
                    require(modelClass.isAssignableFrom(FoxoViewModel::class.java)) {
                        "Unknown ViewModel class: ${modelClass.name}"
                    }
                    return FoxoViewModel(appCtx, FoxoApplication.appContainer(appCtx)) as T
                }
            }
        }
    }
}
