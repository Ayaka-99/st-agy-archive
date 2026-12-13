/**
 * Obsidian Archive — SillyTavern Local World Info Sync Extension
 * License: MIT (see LICENSE in repository root)
 * Network Privacy: ZERO external network requests. Only reads local relative JSON files
 * (sync-state.json, dashboard-state.json) and uses native SillyTavern APIs.
 */
import {
    characters,
    chat_metadata,
    getCurrentChatId,
    saveMetadata,
    this_chid,
} from '../../../../script.js';
import { eventSource, event_types } from '../../../events.js';
import {
    METADATA_KEY,
    charUpdateAddAuxWorld,
    loadWorldInfo,
    setWorldInfoButtonClass,
    updateWorldInfoList,
    worldInfoCache,
    world_names,
} from '../../../world-info.js';
import {
    initObsidianArchiveUI,
    onActiveChatChanged,
    refreshDashboardState,
} from './ui.js';

const SYNC_STATE_URL = '/scripts/extensions/third-party/agy-memory-sync/sync-state.json';
const JOB_POLL_INTERVAL_MS = 8000;

const appliedVersions = new Map();
const seenJobSignatures = new Map();
let initialSyncDone = false;
let inFlightSync = null;

function notifyToast(level, message, title) {
    const t = window.toastr;
    if (!t || typeof t[level] !== 'function') {
        return;
    }
    const opts = {
        preventDuplicates: true,
        timeOut: level === 'error' ? 8000 : 4500,
    };
    t[level](message, title, opts);
}

function handleJobNotifications(jobs, isInitialBoot) {
    if (!jobs || typeof jobs !== 'object') {
        return new Set();
    }
    const toastedOkBooks = new Set();

    for (const [chatStem, job] of Object.entries(jobs)) {
        if (!job || typeof job !== 'object') continue;
        const status = String(job.status || '');
        const jobId = String(job.jobId || '');
        if (!status || !jobId) continue;

        const sig = `${jobId}:${status}`;
        if (seenJobSignatures.get(chatStem) === sig) {
            continue;
        }
        seenJobSignatures.set(chatStem, sig);

        // On initial page load, do NOT replay historical ok/error toasts; only notify if currently running.
        if (isInitialBoot && status !== 'running') {
            continue;
        }

        const label = job.charFolder || chatStem;
        const title = `AGY 记忆总结 [${label}]`;

        if (status === 'running') {
            notifyToast('info', `正在后台总结至第 ${job.toFloor} 楼…`, title);
        } else if (status === 'ok') {
            const floor = Number.isInteger(job.coveredToFloor) ? job.coveredToFloor : job.toFloor;
            notifyToast('success', `已完成总结至第 ${floor} 楼，世界书已同步`, title);
            if (job.targetBook) {
                toastedOkBooks.add(job.targetBook);
            }
        } else if (status === 'error') {
            const reason = job.error ? String(job.error).slice(0, 140) : '请查看本地 watcher 日志';
            notifyToast('error', `总结失败：${reason}`, title);
        }
    }

    return toastedOkBooks;
}

function syncBoundaryMarkerIntoLiveChat(bookName, info) {
    const floor = Number(info.coveredToFloor);
    if (!Number.isInteger(floor) || floor < 0) {
        return false;
    }
    const ctx = window.SillyTavern?.getContext?.();
    const liveChat = ctx?.chat;
    if (!Array.isArray(liveChat) || floor >= liveChat.length) {
        return false;
    }
    const targetMsg = liveChat[floor];
    if (!targetMsg || typeof targetMsg !== 'object') {
        return false;
    }
    const boundaryKey = typeof info.boundaryKey === 'string' && info.boundaryKey.startsWith('TavernDB_ACU_')
        ? info.boundaryKey
        : 'TavernDB_ACU_AgySync';

    const existing = targetMsg[boundaryKey];
    if (existing && existing.version === info.version && existing.coveredToFloor === floor) {
        return false;
    }
    targetMsg[boundaryKey] = {
        version: info.version,
        coveredToFloor: floor,
        targetBook: bookName,
        updatedAt: info.updatedAt || new Date().toISOString(),
    };
    console.info(`[AGY Memory Sync] Synced ${boundaryKey} onto live chat floor ${floor} for RUBY/shujuku`);
    return true;
}

async function ensureBookBoundForCurrentChat(bookName, info) {
    const currentChatId = getCurrentChatId();
    if (!currentChatId || currentChatId !== info.chatStem) {
        return false;
    }

    if (!Array.isArray(world_names) || !world_names.includes(bookName)) {
        await updateWorldInfoList();
    }

    if (info.bindMode === 'existing_chat_book' || info.bindMode === 'existing_char_book') {
        return true;
    }

    const currentChatBook = chat_metadata?.[METADATA_KEY];
    if (info.bindMode === 'chat_bound' && (!currentChatBook || currentChatBook === bookName)) {
        if (currentChatBook !== bookName) {
            chat_metadata[METADATA_KEY] = bookName;
            await saveMetadata();
            if (typeof window.$ === 'function') {
                window.$('.chat_lorebook_button').addClass('world_set');
            }
            console.info(`[AGY Memory Sync] Bound chat worldbook: ${bookName}`);
        }
        return true;
    }

    if (info.bindMode === 'char_aux') {
        const currentChar = this_chid !== undefined ? characters?.[this_chid] : null;
        if (currentChar?.avatar) {
            await charUpdateAddAuxWorld(currentChar.avatar, bookName);
            setWorldInfoButtonClass(this_chid);
            console.info(`[AGY Memory Sync] Attached auxiliary worldbook: ${bookName}`);
            return true;
        }
    }

    return false;
}

async function runSync() {
    let response;
    try {
        response = await fetch(`${SYNC_STATE_URL}?t=${Date.now()}`, { cache: 'no-store' });
    } catch (err) {
        console.warn('[AGY Memory Sync] Failed to fetch sync-state.json:', err);
        return;
    }
    if (!response.ok) {
        return;
    }

    let state;
    try {
        state = await response.json();
    } catch (err) {
        console.warn('[AGY Memory Sync] Invalid sync-state.json:', err);
        return;
    }

    const isInitialBoot = !initialSyncDone;
    const books = state?.books && typeof state.books === 'object' ? state.books : {};
    let needsWorldListRefresh = false;
    const updatedBooks = [];

    for (const [bookName, info] of Object.entries(books)) {
        if (!info || typeof info !== 'object') continue;
        const version = Number(info.version);
        if (!Number.isFinite(version)) continue;

        if (appliedVersions.get(bookName) !== version) {
            worldInfoCache.delete(bookName);
            appliedVersions.set(bookName, version);
            updatedBooks.push([bookName, info]);
            if (!Array.isArray(world_names) || !world_names.includes(bookName)) {
                needsWorldListRefresh = true;
            }
        }
    }

    if (needsWorldListRefresh) {
        await updateWorldInfoList();
    }

    const currentChatId = getCurrentChatId();
    const reloadedBooks = new Set();

    for (const [bookName, info] of Object.entries(books)) {
        if (!info || typeof info !== 'object') continue;
        const isCurrentChat = Boolean(currentChatId && currentChatId === info.chatStem);
        const wasUpdated = updatedBooks.some(([name]) => name === bookName);

        if (isCurrentChat) {
            await ensureBookBoundForCurrentChat(bookName, info);
            syncBoundaryMarkerIntoLiveChat(bookName, info);
        }
        if (wasUpdated && (isCurrentChat || worldInfoCache.has(bookName))) {
            worldInfoCache.delete(bookName);
            await loadWorldInfo(bookName);
            reloadedBooks.add(bookName);
            console.info(`[AGY Memory Sync] Reloaded worldbook cache: ${bookName} (floor ${info.coveredToFloor})`);
        }
    }

    // Fire job-based toasts (running / verified ok / error) after worldbook reload completes
    const toastedOkBooks = handleJobNotifications(state?.jobs, isInitialBoot);

    // Also notify on manual Antigravity summaries (updated book with no watcher job toast)
    if (!isInitialBoot) {
        for (const [bookName, info] of updatedBooks) {
            if (toastedOkBooks.has(bookName)) continue;
            if (!reloadedBooks.has(bookName) && currentChatId !== info.chatStem) continue;
            const label = info.charFolder || bookName;
            notifyToast('success', `已完成总结至第 ${info.coveredToFloor} 楼，世界书已同步`, `AGY 记忆总结 [${label}]`);
        }
    }

    initialSyncDone = true;
    void refreshDashboardState();
}

export function syncAgyMemoryWorldbooks() {
    if (inFlightSync) {
        return inFlightSync;
    }
    inFlightSync = runSync().finally(() => {
        inFlightSync = null;
    });
    return inFlightSync;
}

if (!window.__agyMemorySyncInstalled) {
    window.__agyMemorySyncInstalled = true;

    // Awaited before getWorldInfoPrompt() in public/script.js
    eventSource.on(event_types.GENERATION_STARTED, async () => {
        await syncAgyMemoryWorldbooks();
    });

    eventSource.on(event_types.CHAT_CHANGED, () => {
        onActiveChatChanged();
        void syncAgyMemoryWorldbooks();
    });

    eventSource.on(event_types.APP_READY, () => {
        initObsidianArchiveUI();
        void syncAgyMemoryWorldbooks();
    });

    if (document.readyState !== 'loading') {
        initObsidianArchiveUI();
    }

    document.addEventListener('visibilitychange', () => {
        if (document.visibilityState === 'visible') {
            void syncAgyMemoryWorldbooks();
        }
    });

    // Lightweight local JSON poll while tab is visible so toastr shows live running/done status
    window.setInterval(() => {
        if (document.visibilityState === 'visible') {
            void syncAgyMemoryWorldbooks();
        }
    }, JOB_POLL_INTERVAL_MS);

    console.info('[AGY Memory Sync] Extension initialized (v2 shujuku/RUBY sync + toastr)');
}
