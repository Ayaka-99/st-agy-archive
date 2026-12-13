/**
 * Obsidian Archive — Floating Orb & Mobile Bottom Sheet UI
 * License: MIT (see LICENSE in repository root)
 * Network Privacy: ZERO external network requests.
 */
import { getCurrentChatId, saveSettingsDebounced } from '../../../../script.js';
import { extension_settings } from '../../../extensions.js';

const DASHBOARD_STATE_URL = new URL('./dashboard-state.json', import.meta.url).href;
const ORB_POS_STORAGE_KEY = 'agy_archive_orb_pos_v1';
const RING_RADIUS = 20;
const RING_CIRCUMFERENCE = 2 * Math.PI * RING_RADIUS;

let dashboardData = null;
let isSheetOpen = false;
let sheetOpenedAt = 0;
let activeTab = 'current';
let draftEvery = null;
let draftKeepTail = null;
let draftPaused = null;
let pendingManualChat = null;

function esc(str) {
    return String(str ?? '')
        .replace(/&/g, '&amp;')
        .replace(/</g, '&lt;')
        .replace(/>/g, '&gt;')
        .replace(/"/g, '&quot;');
}

function formatRelTime(iso) {
    if (!iso) return '无记录';
    const ts = Date.parse(iso);
    if (!Number.isFinite(ts)) return iso;
    const diffSec = Math.max(0, Math.floor((Date.now() - ts) / 1000));
    if (diffSec < 60) return `${diffSec} 秒前`;
    if (diffSec < 3600) return `${Math.floor(diffSec / 60)} 分钟前`;
    if (diffSec < 86400) return `${Math.floor(diffSec / 3600)} 小时前`;
    return `${Math.floor(diffSec / 86400)} 天前`;
}

function ensureExtSettings() {
    if (!extension_settings.agy_memory_sync || typeof extension_settings.agy_memory_sync !== 'object') {
        extension_settings.agy_memory_sync = {};
    }
    return extension_settings.agy_memory_sync;
}

function dispatchSummarizeNow(chatStem, charFolder) {
    if (!chatStem) return;
    const ext = ensureExtSettings();
    ext.command = {
        id: Date.now(),
        action: 'summarize_now',
        chatStem,
        keepTail: 0,
    };
    saveSettingsDebounced();
    pendingManualChat = chatStem;
    if (window.toastr?.info) {
        window.toastr.info('已发送立即总结指令，预计数秒内开始执行…', `AGY 记忆总结 [${charFolder || chatStem}]`, {
            preventDuplicates: true,
            timeOut: 3500,
        });
    }
    renderSheet();
}

function saveWatcherConfig(paused, every, keepTail) {
    const ext = ensureExtSettings();
    ext.config = {
        paused: Boolean(paused),
        every: Math.max(1, Math.min(50, Number(every) || 5)),
        keepTail: Math.max(0, Math.min(20, Number(keepTail) || 0)),
        updatedAt: Date.now(),
    };
    saveSettingsDebounced();
    if (window.toastr?.info) {
        window.toastr.info(
            paused
                ? '已请求暂停后台自动总结（约 3 秒内生效）'
                : `已更新为每 ${ext.config.every} 楼、留最后 ${ext.config.keepTail} 楼（约 3 秒内生效）`,
            'AGY 监控设置',
            { preventDuplicates: true, timeOut: 3500 },
        );
    }
}

export async function refreshDashboardState() {
    try {
        const res = await fetch(`${DASHBOARD_STATE_URL}?t=${Date.now()}`, { cache: 'no-store' });
        if (!res.ok) return null;
        const data = await res.json();
        if (data && typeof data === 'object') {
            dashboardData = data;
            if (!data?.watcher?.activeJob) {
                pendingManualChat = null;
            }
            updateOrbAppearance();
            if (isSheetOpen) {
                renderSheet();
            }
            return data;
        }
    } catch (err) {
        console.warn('[AGY Archive UI] Failed to fetch dashboard-state.json:', err);
    }
    return null;
}

function getCurrentChatInfo() {
    const chatId = getCurrentChatId();
    const chats = Array.isArray(dashboardData?.chats) ? dashboardData.chats : [];
    const matched = chatId ? chats.find((c) => c.chatStem === chatId) || null : null;
    const summary = chatId && dashboardData?.summaries ? dashboardData.summaries[chatId] || null : null;
    return { chatId, matched, summary };
}

function updateOrbAppearance() {
    const orb = document.getElementById('agy-archive-orb');
    if (!orb) return;
    const ring = orb.querySelector('.agy-orb-progress');
    const label = orb.querySelector('.agy-orb-label');
    if (!ring || !label) return;

    const watcher = dashboardData?.watcher || {};
    const activeJob = watcher.activeJob || null;
    const paused = Boolean(watcher.paused);
    const every = Number(watcher.every) || 5;
    const { matched } = getCurrentChatInfo();

    orb.classList.toggle('agy-orb-running', Boolean(activeJob));
    orb.classList.toggle('agy-orb-paused', paused && !activeJob);
    orb.classList.toggle('agy-orb-error', !activeJob && matched?.lastResult === 'error');

    if (activeJob) {
        ring.style.strokeDasharray = `${RING_CIRCUMFERENCE}`;
        ring.style.strokeDashoffset = `${RING_CIRCUMFERENCE * 0.68}`;
        label.textContent = '…';
        orb.title = `正在总结 [${activeJob.charFolder}] 至第 ${activeJob.toFloor} 楼`;
        return;
    }

    if (paused) {
        ring.style.strokeDasharray = `${RING_CIRCUMFERENCE}`;
        ring.style.strokeDashoffset = `${RING_CIRCUMFERENCE}`;
        label.textContent = '‖';
        orb.title = 'AGY 自动总结已暂停（点击打开档案馆）';
        return;
    }

    if (!matched) {
        ring.style.strokeDasharray = `${RING_CIRCUMFERENCE}`;
        ring.style.strokeDashoffset = `${RING_CIRCUMFERENCE * 0.75}`;
        label.textContent = '档';
        orb.title = 'AGY 黑曜石档案馆（点击查看全部聊天进度）';
        return;
    }

    const eligible = Math.max(0, Number(matched.eligibleNewFloors) || 0);
    const ratio = Math.min(1, eligible / Math.max(1, every));
    ring.style.strokeDasharray = `${RING_CIRCUMFERENCE}`;
    ring.style.strokeDashoffset = `${RING_CIRCUMFERENCE * (1 - ratio)}`;
    label.textContent = eligible === 0 && matched.coveredToFloor >= 0 ? '✓' : `${Math.min(eligible, every)}/${every}`;
    orb.title = `[${matched.charFolder}] 已覆盖 #0–#${matched.coveredToFloor} / 共 ${matched.totalFloors} 楼`;
}

function renderCurrentTab(matched, summary) {
    if (!matched) {
        return `<div class="agy-empty">当前尚未进入角色聊天。<br>切到「全部聊天」可查看所有角色的总结进度。</div>`;
    }

    if (!summary || !summary.sheets || Object.keys(summary.sheets).length === 0) {
        if (dashboardData?.watcher?.summariesRedacted && matched.coveredToFloor >= 0) {
            return `
                <div class="agy-empty">
                    已开启 <strong>VPS 隐私保护模式</strong>（<code>--no-dashboard-summaries</code>）。<br>
                    <strong>${esc(matched.charFolder)}</strong> 已覆盖至 #${matched.coveredToFloor} 楼；摘要正文不写入静态文件，请在酒馆世界书内查看完整条目。
                </div>
            `;
        }
        return `
            <div class="agy-empty">
                尚未为 <strong>${esc(matched.charFolder)}</strong> 建立剧情档案（当前共 ${matched.totalFloors} 楼）。<br>
                可点上方「立即总结本局」立刻初始化，或继续聊满设置门槛自动触发。
            </div>
        `;
    }

    const sheets = summary.sheets;
    const renderedKeys = new Set();
    const parts = [];

    // 1. Global State Card (supports both Obsidian Archive default and user shujuku schemas)
    const stateSheetKey = sheets['当前局势与核心设定'] ? '当前局势与核心设定' : (sheets['全局数据表'] ? '全局数据表' : null);
    if (stateSheetKey && Array.isArray(sheets[stateSheetKey]) && sheets[stateSheetKey].length > 0) {
        renderedKeys.add(stateSheetKey);
        const g = sheets[stateSheetKey][0];
        const fields = Object.entries(g).filter(([k, v]) => k !== '_aliases' && v && String(v).trim() !== '');
        if (fields.length > 0) {
            parts.push(`
                <div>
                    <div class="agy-section-label"><span>${esc(stateSheetKey)}</span><span>${esc(summary.detectedScript || '')}</span></div>
                    <div class="agy-card">
                        <div class="agy-kv-grid">
                            ${fields.map(([k, v]) => `
                                <div class="agy-kv-item">
                                    <div class="agy-kv-k">${esc(k)}</div>
                                    <div class="agy-kv-v">${esc(v)}</div>
                                </div>
                            `).join('')}
                        </div>
                    </div>
                </div>
            `);
        }
    }

    // 2. Characters Accordion (supports 人物档案 and 重要角色表)
    const charSheetKey = sheets['人物档案'] ? '人物档案' : (sheets['重要角色表'] ? '重要角色表' : null);
    if (charSheetKey && Array.isArray(sheets[charSheetKey]) && sheets[charSheetKey].length > 0) {
        renderedKeys.add(charSheetKey);
        const charRows = sheets[charSheetKey];
        const itemsHtml = charRows.map((ch, idx) => {
            const name = ch['角色名'] || ch['姓名'] || `角色 ${idx + 1}`;
            const intro = ch['身份与定位'] || ch['一句话介绍'] || ch['所在地点'] || '';
            const detailEntries = Object.entries(ch).filter(
                ([k, v]) => k !== '角色名' && k !== '姓名' && k !== '_aliases' && v && String(v).trim() !== '',
            );
            return `
                <div class="agy-acc-item" data-acc>
                    <button type="button" class="agy-acc-trigger" aria-expanded="false">
                        <div class="agy-acc-head">
                            <div class="agy-acc-title">${esc(name)}</div>
                            ${intro ? `<div class="agy-acc-sub">${esc(intro)}</div>` : ''}
                        </div>
                        <span class="agy-acc-chevron">▸</span>
                    </button>
                    <div class="agy-acc-panel">
                        ${detailEntries.map(([k, v]) => `<div style="margin-top:6px;"><strong style="color:var(--agy-text);">${esc(k)}：</strong>${esc(v)}</div>`).join('')}
                    </div>
                </div>
            `;
        }).join('');
        parts.push(`
            <div>
                <div class="agy-section-label"><span>登场角色档案</span><span>${charRows.length} 位</span></div>
                <div class="agy-accordion">${itemsHtml}</div>
            </div>
        `);
    }

    // 3. Chronicle Timeline (supports 剧情编年史, 纪要表, 纪要; newest first)
    const chronoSheetKey = sheets['剧情编年史'] ? '剧情编年史' : (sheets['纪要表'] ? '纪要表' : (sheets['纪要'] ? '纪要' : null));
    if (chronoSheetKey && Array.isArray(sheets[chronoSheetKey]) && sheets[chronoSheetKey].length > 0) {
        renderedKeys.add(chronoSheetKey);
        const chronoRows = sheets[chronoSheetKey].slice().reverse();
        const itemsHtml = chronoRows.map((ep, idx) => {
            const code = ep['事件编号'] || ep['编码索引'] || `#${chronoRows.length - idx}`;
            const span = ep['时间点'] || ep['时间跨度'] || '';
            const overview = ep['地点'] && ep['涉及人物']
                ? `${ep['地点']} · ${ep['涉及人物']}`
                : (ep['概览'] || ep['地点'] || span || '剧情纪要');
            const body = ep['事件经过与结果'] || ep['纪要'] || '';
            const extra = ep['伏笔与后续影响'] || '';
            const quote = ep['重要对话'] || '';
            return `
                <div class="agy-acc-item${idx === 0 ? ' agy-expanded' : ''}" data-acc>
                    <button type="button" class="agy-acc-trigger" aria-expanded="${idx === 0 ? 'true' : 'false'}">
                        <div class="agy-acc-head">
                            <div class="agy-acc-title">
                                <span class="agy-code-badge">${esc(code)}</span>
                                <span>${esc(overview)}</span>
                            </div>
                            ${span ? `<div class="agy-acc-sub">${esc(span)}</div>` : ''}
                        </div>
                        <span class="agy-acc-chevron">▸</span>
                    </button>
                    <div class="agy-acc-panel">
                        ${body ? `<div style="margin-top:8px;color:var(--agy-text);">${esc(body)}</div>` : ''}
                        ${extra ? `<div style="margin-top:6px;font-size:12px;color:var(--agy-muted);">伏笔/影响：${esc(extra)}</div>` : ''}
                        ${quote ? `<div class="agy-quote">${esc(quote)}</div>` : ''}
                    </div>
                </div>
            `;
        }).join('');
        parts.push(`
            <div>
                <div class="agy-section-label"><span>剧情编年史（最新优先）</span><span>最近 ${chronoRows.length} 条</span></div>
                <div class="agy-accordion">${itemsHtml}</div>
            </div>
        `);
    }

    // 4. Any remaining sheets (e.g. 关键物品与约定, 大总结, or custom user sheets)
    for (const [sheetName, rows] of Object.entries(sheets)) {
        if (renderedKeys.has(sheetName) || !Array.isArray(rows) || rows.length === 0) continue;
        parts.push(`
            <div>
                <div class="agy-section-label"><span>${esc(sheetName)}</span><span>${rows.length} 条</span></div>
                <div class="agy-card">
                    ${rows.map((r) => `<div style="font-size:12px;line-height:1.6;margin-bottom:8px;">${Object.entries(r).filter(([k, v]) => k !== '_aliases' && v).map(([k, v]) => `<strong style="color:var(--agy-text);">${esc(k)}：</strong>${esc(v)}`).join(' · ')}</div>`).join('')}
                </div>
            </div>
        `);
    }

    return parts.join('') || `<div class="agy-empty">世界书尚无可显示的表格内容。</div>`;
}

function renderChatsTab(currentChatId) {
    const chats = Array.isArray(dashboardData?.chats) ? dashboardData.chats : [];
    const activeJob = dashboardData?.watcher?.activeJob || null;

    if (chats.length === 0) {
        return `<div class="agy-empty">尚无聊天记录可显示。</div>`;
    }

    return chats.map((c) => {
        const isCurrent = c.chatStem === currentChatId;
        const pct = c.totalFloors > 0 && c.coveredToFloor >= 0
            ? Math.min(100, Math.round(((c.coveredToFloor + 1) / c.totalFloors) * 100))
            : 0;
        const coveredLabel = c.coveredToFloor >= 0 ? `#0–#${c.coveredToFloor}` : '未总结';
        const isRunningThis = activeJob && activeJob.chatStem === c.chatStem;
        const canRun = c.unsummarizedFloors > 0 && !activeJob;

        return `
            <div class="agy-chat-row${isCurrent ? ' agy-chat-current' : ''}">
                <div class="agy-chat-main">
                    <div class="agy-chat-name">
                        <span>${esc(c.charFolder)}</span>
                        ${isCurrent ? '<span class="agy-code-badge">当前</span>' : ''}
                        ${isRunningThis ? '<span class="agy-status-pill agy-pill-running">总结中</span>' : ''}
                    </div>
                    <div class="agy-chat-meta">
                        已覆盖 ${coveredLabel} / 共 ${c.totalFloors} 楼 · 待补 ${c.unsummarizedFloors} 楼 · ${formatRelTime(c.mtime)}
                    </div>
                    <div class="agy-progress-track">
                        <div class="agy-progress-fill" style="width:${pct}%;"></div>
                    </div>
                </div>
                <button
                    type="button"
                    class="agy-btn-ghost"
                    data-run-chat="${esc(c.chatStem)}"
                    data-run-char="${esc(c.charFolder)}"
                    ${canRun ? '' : 'disabled'}
                >${isRunningThis ? '执行中' : (c.unsummarizedFloors > 0 ? '补完' : '最新')}</button>
            </div>
        `;
    }).join('');
}

function renderControlTab() {
    const watcher = dashboardData?.watcher || {};
    const paused = draftPaused !== null ? draftPaused : Boolean(watcher.paused);
    const every = draftEvery !== null ? draftEvery : (Number(watcher.every) || 5);
    const keepTail = draftKeepTail !== null ? draftKeepTail : (Number(watcher.keepTail) || 1);
    const history = Array.isArray(dashboardData?.history) ? dashboardData.history : [];

    const historyHtml = history.length === 0
        ? `<div class="agy-empty" style="padding:16px;">尚无后台自动总结执行记录。</div>`
        : history.map((h) => {
            const isOk = h.status === 'ok';
            const pillCls = isOk ? 'agy-pill-ok' : 'agy-pill-err';
            const triggerText = h.trigger === 'manual' ? '手动触发' : '自动排程';
            return `
                <div class="agy-history-item">
                    <div class="agy-history-top">
                        <strong style="color:var(--agy-text);">${esc(h.charFolder)}</strong>
                        <span class="agy-status-pill ${pillCls}">${isOk ? '成功' : '失败'}</span>
                    </div>
                    <div class="agy-history-sub">
                        ${triggerText} · #${h.fromFloor}→#${h.toFloor} · 耗时 ${h.durationSec}s · ${formatRelTime(h.finishedAt)}
                    </div>
                    ${h.error ? `<div class="agy-history-err">${esc(h.error)}</div>` : ''}
                </div>
            `;
        }).join('');

    return `
        <div class="agy-card">
            <div class="agy-control-row">
                <div>
                    <div class="agy-control-label">后台自动监控（0 Token 待机）</div>
                    <div class="agy-control-hint">${paused ? '目前已暂停自动触发，仍可手动补完' : '检测到新增满门槛楼层时自动触发'}</div>
                </div>
                <button
                    type="button"
                    role="switch"
                    class="agy-toggle"
                    id="agy-ctrl-pause"
                    aria-checked="${paused ? 'false' : 'true'}"
                    aria-label="切换后台自动总结"
                ></button>
            </div>
            <div class="agy-control-row">
                <div>
                    <div class="agy-control-label">触发门槛（每 N 楼）</div>
                    <div class="agy-control-hint">新增多少可总结楼层后自动执行</div>
                </div>
                <div class="agy-stepper">
                    <button type="button" data-step="every" data-delta="-1" aria-label="减少楼层门槛">−</button>
                    <span>${every}</span>
                    <button type="button" data-step="every" data-delta="1" aria-label="增加楼层门槛">+</button>
                </div>
            </div>
            <div class="agy-control-row">
                <div>
                    <div class="agy-control-label">尾部缓冲（留最后 K 楼）</div>
                    <div class="agy-control-hint">保留最新几楼不先锁死，方便刷回复</div>
                </div>
                <div class="agy-stepper">
                    <button type="button" data-step="keepTail" data-delta="-1" aria-label="减少缓冲楼层">−</button>
                    <span>${keepTail}</span>
                    <button type="button" data-step="keepTail" data-delta="1" aria-label="增加缓冲楼层">+</button>
                </div>
            </div>
            <div class="agy-control-row" style="padding-top:12px;">
                <div class="agy-control-hint">模型：${esc(watcher.model || '<default>')} · 静置 ${watcher.settleSeconds || 30}s</div>
                <button type="button" class="agy-btn-primary" id="agy-ctrl-save">应用设置</button>
            </div>
        </div>

        <div>
            <div class="agy-section-label"><span>近期执行记录</span><span>最近 ${history.length} 条</span></div>
            <div style="display:flex;flex-direction:column;gap:8px;">${historyHtml}</div>
        </div>

        <div style="text-align:center;font-size:11px;color:var(--agy-muted);padding:4px 0 8px;">
            Obsidian Archive · MIT License · 本地零外部请求 · 兼容 TavernDB-ACU 与 RUBY 格式
        </div>
    `;
}

function renderSheet() {
    const sheet = document.getElementById('agy-archive-sheet');
    if (!sheet) return;

    const watcher = dashboardData?.watcher || {};
    const activeJob = watcher.activeJob || null;
    const { chatId, matched, summary } = getCurrentChatInfo();

    let statusPill = `<span class="agy-status-pill agy-pill-ok">监控中 · 0 Token</span>`;
    if (!dashboardData) {
        statusPill = `<span class="agy-status-pill agy-pill-paused">加载中</span>`;
    } else if (activeJob) {
        statusPill = `<span class="agy-status-pill agy-pill-running">总结中 #${activeJob.toFloor}</span>`;
    } else if (watcher.paused) {
        statusPill = `<span class="agy-status-pill agy-pill-paused">已暂停</span>`;
    }

    const titleText = matched ? matched.charFolder : '黑曜石档案馆';
    const pct = matched && matched.totalFloors > 0 && matched.coveredToFloor >= 0
        ? Math.min(100, Math.round(((matched.coveredToFloor + 1) / matched.totalFloors) * 100))
        : 0;
    const coveredText = matched
        ? (matched.coveredToFloor >= 0 ? `已覆盖 #0–#${matched.coveredToFloor} / 共 ${matched.totalFloors} 楼` : `尚未总结 / 共 ${matched.totalFloors} 楼`)
        : `已追踪 ${(dashboardData?.chats || []).length} 个聊天`;
    const subText = matched
        ? `待补 ${matched.unsummarizedFloors} 楼 · 世界书：${matched.targetBook}`
        : `后台规则：每 ${watcher.every || 5} 楼、留 ${watcher.keepTail ?? 1} 楼`;

    const canManualRun = Boolean(matched && matched.unsummarizedFloors > 0 && !activeJob && pendingManualChat !== matched.chatStem);
    const runBtnText = activeJob && matched && activeJob.chatStem === matched.chatStem
        ? '总结中…'
        : (pendingManualChat === matched?.chatStem ? '排队中…' : '立即总结本局');

    let bodyHtml = '';
    if (activeTab === 'current') {
        bodyHtml = renderCurrentTab(matched, summary);
    } else if (activeTab === 'chats') {
        bodyHtml = renderChatsTab(chatId);
    } else {
        bodyHtml = renderControlTab();
    }

    sheet.innerHTML = `
        <div class="agy-sheet-handle-wrap"><div class="agy-sheet-handle"></div></div>
        <div class="agy-sheet-header">
            <div class="agy-header-top">
                <div style="min-width:0;flex:1;">
                    <div class="agy-eyebrow">OBSIDIAN ARCHIVE · 剧情编年史</div>
                    <div class="agy-title-row">
                        <h2 class="agy-sheet-title">${esc(titleText)}</h2>
                        ${statusPill}
                    </div>
                </div>
                <button type="button" class="agy-close-btn" id="agy-close-sheet" aria-label="关闭档案馆">×</button>
            </div>
            <div class="agy-coverage-bar">
                <div class="agy-coverage-info">
                    <div class="agy-coverage-nums">${esc(coveredText)}</div>
                    <div class="agy-coverage-sub">${esc(subText)}</div>
                    ${matched ? `<div class="agy-progress-track"><div class="agy-progress-fill" style="width:${pct}%;"></div></div>` : ''}
                </div>
                ${matched ? `<button type="button" class="agy-btn-primary" id="agy-run-current" ${canManualRun ? '' : 'disabled'}>${runBtnText}</button>` : ''}
            </div>
        </div>
        <div class="agy-tabs" role="tablist">
            <button type="button" role="tab" class="agy-tab-btn" data-tab="current" aria-selected="${activeTab === 'current'}">本局档案</button>
            <button type="button" role="tab" class="agy-tab-btn" data-tab="chats" aria-selected="${activeTab === 'chats'}">全部聊天</button>
            <button type="button" role="tab" class="agy-tab-btn" data-tab="control" aria-selected="${activeTab === 'control'}">控制与记录</button>
        </div>
        <div class="agy-sheet-body">${bodyHtml}</div>
    `;

    bindSheetEvents(matched);
}

function bindSheetEvents(matched) {
    const sheet = document.getElementById('agy-archive-sheet');
    if (!sheet) return;

    sheet.querySelector('#agy-close-sheet')?.addEventListener('click', closeSheet);

    sheet.querySelector('#agy-run-current')?.addEventListener('click', () => {
        if (matched) {
            dispatchSummarizeNow(matched.chatStem, matched.charFolder);
        }
    });

    sheet.querySelectorAll('.agy-tab-btn').forEach((btn) => {
        btn.addEventListener('click', () => {
            activeTab = btn.dataset.tab || 'current';
            if (activeTab === 'control') {
                draftEvery = null;
                draftKeepTail = null;
                draftPaused = null;
            }
            renderSheet();
        });
    });

    sheet.querySelectorAll('[data-acc] .agy-acc-trigger').forEach((btn) => {
        btn.addEventListener('click', () => {
            const item = btn.closest('[data-acc]');
            if (!item) return;
            const expanded = item.classList.toggle('agy-expanded');
            btn.setAttribute('aria-expanded', expanded ? 'true' : 'false');
        });
    });

    sheet.querySelectorAll('[data-run-chat]').forEach((btn) => {
        btn.addEventListener('click', () => {
            dispatchSummarizeNow(btn.dataset.runChat, btn.dataset.runChar);
        });
    });

    sheet.querySelector('#agy-ctrl-pause')?.addEventListener('click', () => {
        const watcher = dashboardData?.watcher || {};
        const curPaused = draftPaused !== null ? draftPaused : Boolean(watcher.paused);
        draftPaused = !curPaused;
        renderSheet();
    });

    sheet.querySelectorAll('[data-step]').forEach((btn) => {
        btn.addEventListener('click', () => {
            const watcher = dashboardData?.watcher || {};
            const field = btn.dataset.step;
            const delta = Number(btn.dataset.delta) || 0;
            if (field === 'every') {
                const cur = draftEvery !== null ? draftEvery : (Number(watcher.every) || 5);
                draftEvery = Math.max(1, Math.min(30, cur + delta));
            } else if (field === 'keepTail') {
                const cur = draftKeepTail !== null ? draftKeepTail : (Number(watcher.keepTail) || 1);
                draftKeepTail = Math.max(0, Math.min(10, cur + delta));
            }
            renderSheet();
        });
    });

    sheet.querySelector('#agy-ctrl-save')?.addEventListener('click', () => {
        const watcher = dashboardData?.watcher || {};
        const paused = draftPaused !== null ? draftPaused : Boolean(watcher.paused);
        const every = draftEvery !== null ? draftEvery : (Number(watcher.every) || 5);
        const keepTail = draftKeepTail !== null ? draftKeepTail : (Number(watcher.keepTail) || 1);
        saveWatcherConfig(paused, every, keepTail);
    });
}

function openSheet() {
    const backdrop = document.getElementById('agy-archive-backdrop');
    if (!backdrop) return;
    isSheetOpen = true;
    sheetOpenedAt = Date.now();
    draftEvery = null;
    draftKeepTail = null;
    draftPaused = null;
    renderSheet();
    backdrop.classList.add('agy-open');
    void refreshDashboardState();
}

function closeSheet() {
    const backdrop = document.getElementById('agy-archive-backdrop');
    if (!backdrop) return;
    isSheetOpen = false;
    backdrop.classList.remove('agy-open');
}

function setupOrbDragging(orb) {
    const applySafePos = (x, y) => {
        const clampedX = Math.max(8, Math.min(window.innerWidth - 56, x));
        const clampedY = Math.max(56, Math.min(window.innerHeight - 108, y));
        orb.style.left = `${clampedX}px`;
        orb.style.top = `${clampedY}px`;
        orb.style.bottom = 'auto';
        orb.style.right = 'auto';
    };

    // Restore saved position or place safely on lower-left viewport using top/left (never bottom, since ST body height can be 0)
    let restored = false;
    try {
        const saved = JSON.parse(localStorage.getItem(ORB_POS_STORAGE_KEY) || 'null');
        if (saved && Number.isFinite(saved.x) && Number.isFinite(saved.y)) {
            applySafePos(saved.x, saved.y);
            restored = true;
        }
    } catch { /* ignore */ }
    if (!restored) {
        applySafePos(14, Math.round(window.innerHeight * 0.56));
    }

    window.addEventListener('resize', () => {
        const r = orb.getBoundingClientRect();
        applySafePos(r.left, r.top);
    });

    let pointerId = null;
    let startX = 0;
    let startY = 0;
    let origLeft = 0;
    let origTop = 0;
    let moved = false;

    orb.addEventListener('pointerdown', (e) => {
        if (e.button !== 0 && e.pointerType === 'mouse') return;
        pointerId = e.pointerId;
        orb.setPointerCapture(pointerId);
        const rect = orb.getBoundingClientRect();
        startX = e.clientX;
        startY = e.clientY;
        origLeft = rect.left;
        origTop = rect.top;
        moved = false;
    });

    orb.addEventListener('pointermove', (e) => {
        if (pointerId !== e.pointerId) return;
        const dx = e.clientX - startX;
        const dy = e.clientY - startY;
        if (!moved && Math.hypot(dx, dy) > 6) {
            moved = true;
            orb.classList.add('agy-orb-dragging');
        }
        if (!moved) return;
        const nx = Math.max(8, Math.min(window.innerWidth - 56, origLeft + dx));
        const ny = Math.max(52, Math.min(window.innerHeight - 60, origTop + dy));
        orb.style.left = `${nx}px`;
        orb.style.top = `${ny}px`;
        orb.style.bottom = 'auto';
    });

    const finishPointer = (e) => {
        if (pointerId !== e.pointerId) return;
        orb.releasePointerCapture(pointerId);
        pointerId = null;
        orb.classList.remove('agy-orb-dragging');

        if (!moved) {
            e.preventDefault();
            if (isSheetOpen) closeSheet();
            else openSheet();
            return;
        }

        // Edge-snap horizontally to left or right edge
        const rect = orb.getBoundingClientRect();
        const snapLeft = rect.left + rect.width / 2 < window.innerWidth / 2
            ? 12
            : Math.max(12, window.innerWidth - rect.width - 12);
        const clampedTop = Math.max(52, Math.min(window.innerHeight - 60, rect.top));
        orb.style.left = `${snapLeft}px`;
        orb.style.top = `${clampedTop}px`;
        orb.style.bottom = 'auto';
        try {
            localStorage.setItem(ORB_POS_STORAGE_KEY, JSON.stringify({ x: snapLeft, y: clampedTop }));
        } catch { /* ignore */ }
    };

    orb.addEventListener('pointerup', finishPointer);
    orb.addEventListener('pointercancel', finishPointer);
}

export function initObsidianArchiveUI() {
    if (document.getElementById('agy-archive-orb')) {
        return;
    }

    const orb = document.createElement('button');
    orb.id = 'agy-archive-orb';
    orb.type = 'button';
    orb.setAttribute('aria-label', '打开 AGY 黑曜石档案馆');
    orb.innerHTML = `
        <svg class="agy-orb-svg" viewBox="0 0 48 48" aria-hidden="true">
            <circle class="agy-orb-track" cx="24" cy="24" r="${RING_RADIUS}"></circle>
            <circle class="agy-orb-progress" cx="24" cy="24" r="${RING_RADIUS}"
                stroke-dasharray="${RING_CIRCUMFERENCE}" stroke-dashoffset="${RING_CIRCUMFERENCE}"></circle>
        </svg>
        <span class="agy-orb-label">档</span>
    `;
    document.body.appendChild(orb);
    setupOrbDragging(orb);

    const backdrop = document.createElement('div');
    backdrop.id = 'agy-archive-backdrop';
    backdrop.innerHTML = `<div id="agy-archive-sheet" role="dialog" aria-modal="true" aria-label="AGY 黑曜石档案馆"></div>`;
    backdrop.addEventListener('click', (e) => {
        if (e.target === backdrop && Date.now() - sheetOpenedAt > 350) {
            closeSheet();
        }
    });
    document.body.appendChild(backdrop);

    document.addEventListener('keydown', (e) => {
        if (e.key === 'Escape' && isSheetOpen) {
            closeSheet();
        }
    });

    void refreshDashboardState();
}

export function onActiveChatChanged() {
    updateOrbAppearance();
    if (isSheetOpen) {
        renderSheet();
    }
}
