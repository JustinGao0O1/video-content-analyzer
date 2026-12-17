/* 观析 GUANXI — local video intelligence workspace */
(() => {
  'use strict';

  const $ = (sel, root = document) => root.querySelector(sel);
  const $$ = (sel, root = document) => Array.from(root.querySelectorAll(sel));
  const view = $('#view');
  const topbar = $('#topbar');
  const sidebar = $('#sidebar');
  const modalRoot = $('#modal-root');
  const toastRoot = $('#toast-root');

  const state = {
    meta: null,
    health: null,
    page: 'dashboard',
    counts: {},
    activeJobId: null,
    pendingUrl: '',
    timers: [],
    filters: { q: '', platform: '', status: '', favorite: '', category: '', folder_id: '', offset: 0, limit: 20 },
    folders: [],
    detectAbort: null,
    detection: null,
    settings: null,
    loginPoll: null,
    monitorPoll: null,
    jobModalTimer: null,
    monitorQuery: '',
    monitorCreatorFilter: 'all',
    monitorSort: 'recent',
    monitorEventFilter: 'all',
    monitorEventQuery: '',
    monitorUpdatedAt: 0,
    drawerVideo: null,
  };

  const ICONS = {
    dashboard: '<rect x="3" y="3" width="7" height="7" rx="1.4"/><rect x="14" y="3" width="7" height="7" rx="1.4"/><rect x="3" y="14" width="7" height="7" rx="1.4"/><rect x="14" y="14" width="7" height="7" rx="1.4"/>',
    analyze: '<path d="M4 5.5A2.5 2.5 0 0 1 6.5 3H20v16.5A1.5 1.5 0 0 1 18.5 21H6.5A2.5 2.5 0 0 1 4 18.5z"/><path d="M8 7h8M8 11h8M8 15h5"/>',
    monitor: '<circle cx="12" cy="12" r="8.5"/><circle cx="12" cy="12" r="3.2"/><path d="M12 3.5V6M12 18v2.5M3.5 12H6M18 12h2.5"/>',
    library: '<path d="M4 5.5A2.5 2.5 0 0 1 6.5 3H19a1 1 0 0 1 1 1v16a1 1 0 0 1-1 1H6.5A2.5 2.5 0 0 1 4 18.5z"/><path d="M4 17.5h16M8 7h8v6H8z"/>',
    settings: '<circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.7 1.7 0 0 0 .34 1.88l.06.06a2 2 0 1 1-2.83 2.83l-.06-.06A1.7 1.7 0 0 0 15 19.4a1.7 1.7 0 0 0-1 .6 1.7 1.7 0 0 0-.4 1.1V21a2 2 0 1 1-4 0v-.09A1.7 1.7 0 0 0 8.6 19.4a1.7 1.7 0 0 0-1.88.34l-.06.06a2 2 0 1 1-2.83-2.83l.06-.06A1.7 1.7 0 0 0 4.6 15a1.7 1.7 0 0 0-.6-1 1.7 1.7 0 0 0-1.1-.4H3a2 2 0 1 1 0-4h.09A1.7 1.7 0 0 0 4.6 8.6a1.7 1.7 0 0 0-.34-1.88l-.06-.06a2 2 0 1 1 2.83-2.83l.06.06A1.7 1.7 0 0 0 9 4.6a1.7 1.7 0 0 0 1-.6 1.7 1.7 0 0 0 .4-1.1V3a2 2 0 1 1 4 0v.09A1.7 1.7 0 0 0 15.4 4.6a1.7 1.7 0 0 0 1.88-.34l.06-.06a2 2 0 1 1 2.83 2.83l-.06.06A1.7 1.7 0 0 0 19.4 9c.1.4.32.78.6 1 .3.26.7.4 1.1.4H21a2 2 0 1 1 0 4h-.09a1.7 1.7 0 0 0-1.51 1z"/>',
    link: '<path d="M10 13a5 5 0 0 0 7.54.54l3-3a5 5 0 0 0-7.07-7.07l-1.72 1.71"/><path d="M14 11a5 5 0 0 0-7.54-.54l-3 3a5 5 0 0 0 7.07 7.07l1.71-1.71"/>',
    arrow: '<path d="M5 12h14M13 6l6 6-6 6"/>',
    play: '<path d="M7 4.5l12 7.5-12 7.5z"/>',
    check: '<path d="M20 6L9 17l-5-5"/>',
    alert: '<path d="M10.3 3.9L1.8 18a2 2 0 0 0 1.7 3h17a2 2 0 0 0 1.7-3L13.7 3.9a2 2 0 0 0-3.4 0z"/><path d="M12 9v4M12 17h.01"/>',
    folder: '<path d="M3 7a2 2 0 0 1 2-2h5l2 2h7a2 2 0 0 1 2 2v9a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/>',
    download: '<path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4M7 10l5 5 5-5M12 15V3"/>',
    copy: '<rect x="9" y="9" width="12" height="12" rx="2"/><path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"/>',
    refresh: '<path d="M21 12a9 9 0 1 1-2.64-6.36M21 3v6h-6"/>',
    plus: '<path d="M12 5v14M5 12h14"/>',
    search: '<circle cx="11" cy="11" r="7"/><path d="M21 21l-4.35-4.35"/>',
    close: '<path d="M18 6L6 18M6 6l12 12"/>',
    spark: '<path d="M12 2l1.9 6.1L20 10l-6.1 1.9L12 18l-1.9-6.1L4 10l6.1-1.9z"/>',
    eye: '<path d="M2 12s3.6-7 10-7 10 7 10 7-3.6 7-10 7S2 12 2 12z"/><circle cx="12" cy="12" r="3"/>',
    mic: '<rect x="9" y="2" width="6" height="12" rx="3"/><path d="M5 10a7 7 0 0 0 14 0M12 17v5M8 22h8"/>',
    image: '<rect x="3" y="3" width="18" height="18" rx="2"/><circle cx="8.5" cy="8.5" r="1.5"/><path d="M21 15l-5-5L5 21"/>',
    brain: '<path d="M9.5 4A3.5 3.5 0 0 0 6 7.5c0 .4.07.78.2 1.14A3.5 3.5 0 0 0 4 12a3.5 3.5 0 0 0 2 3.16V16a3.5 3.5 0 0 0 3.5 3.5c.9 0 1.72-.34 2.34-.9L12 21V4.9A3.5 3.5 0 0 0 9.5 4z"/><path d="M14.5 4A3.5 3.5 0 0 1 18 7.5c0 .4-.07.78-.2 1.14A3.5 3.5 0 0 1 20 12a3.5 3.5 0 0 1-2 3.16V16a3.5 3.5 0 0 1-3.5 3.5c-.9 0-1.72-.34-2.34-.9L12 21V4.9A3.5 3.5 0 0 1 14.5 4z"/>',
    clock: '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>',
    more: '<circle cx="5" cy="12" r="1"/><circle cx="12" cy="12" r="1"/><circle cx="19" cy="12" r="1"/>',
    trash: '<path d="M3 6h18M8 6V4a1 1 0 0 1 1-1h6a1 1 0 0 1 1 1v2M19 6l-1 15H6L5 6M10 11v6M14 11v6"/>',
    edit: '<path d="M12 20h9"/><path d="M16.5 3.5a2.12 2.12 0 0 1 3 3L7 19l-4 1 1-4z"/>',
    external: '<path d="M18 13v6a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h6"/><path d="M15 3h6v6M10 14L21 3"/>',
    chevron: '<path d="M9 18l6-6-6-6"/>',
    calendar: '<rect x="3" y="5" width="18" height="16" rx="2"/><path d="M16 3v4M8 3v4M3 10h18"/>',
    keyword: '<path d="M20.6 13.4L12 22l-9-9V4a2 2 0 0 1 2-2h9z"/><circle cx="8" cy="8" r="1.5"/>',
    shield: '<path d="M12 22s8-3.5 8-10V5l-8-3-8 3v7c0 6.5 8 10 8 10z"/><path d="M9 12l2 2 4-4"/>',
    menu: '<path d="M3 6h18M3 12h18M3 18h18"/>',
    file: '<path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/><path d="M14 2v6h6M8 13h8M8 17h8"/>',
    globe: '<circle cx="12" cy="12" r="9"/><path d="M3 12h18M12 3a15 15 0 0 1 0 18M12 3a15 15 0 0 0 0 18"/>',
    spinner: '<path d="M21 12a9 9 0 1 1-6.2-8.56"/>',
    pause: '<rect x="6" y="4" width="4" height="16" rx="1"/><rect x="14" y="4" width="4" height="16" rx="1"/>',
    chart: '<path d="M3 3v18h18"/><path d="M7 15l4-5 3 3 5-7"/>',
    video: '<rect x="2.5" y="6" width="14" height="12" rx="2"/><path d="M16.5 10l5-3v10l-5-3z"/>',
    star: '<path d="M12 3l2.8 5.7 6.2.9-4.5 4.4 1.1 6.2L12 17.3 6.4 20.2l1.1-6.2L3 9.6l6.2-.9z"/>',
    pin: '<path d="M9 3h6l1 6 3 3v2H5v-2l3-3z"/><path d="M12 14v7"/>',
    heart: '<path d="M20.8 4.6a5.5 5.5 0 0 0-7.8 0L12 5.7l-1-1.1a5.5 5.5 0 0 0-7.8 7.8l1.1 1L12 21l7.7-7.6 1.1-1a5.5 5.5 0 0 0 0-7.8z"/>',
    document: '<path d="M6 3h8l4 4v14H6z"/><path d="M14 3v5h5"/><path d="M9 12h6M9 16h6"/>',
    list: '<path d="M8 6h13M8 12h13M8 18h13M3 6h.01M3 12h.01M3 18h.01"/>',
    bolt: '<path d="M13 2L4.5 13.5H11l-1 8.5L19.5 10H13z"/>',
  };

  function icon(name, cls = '') {
    return `<svg class="${cls}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${ICONS[name] || ''}</svg>`;
  }

  function esc(value) {
    return String(value ?? '')
      .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;').replace(/'/g, '&#039;');
  }

  function attr(value) { return esc(value); }

  function safeUrl(url) {
    const s = String(url || '').trim();
    if (/^(https?:\/\/|\/)/i.test(s)) return esc(s);
    return '#';
  }

  function fmtNum(n) {
    if (n === null || n === undefined) return '0';
    return Number(n).toLocaleString('zh-CN');
  }

  function fmtShort(iso) {
    if (!iso) return '—';
    const d = new Date(iso);
    if (isNaN(d.getTime())) return String(iso).slice(0, 16);
    const now = new Date();
    const sameYear = d.getFullYear() === now.getFullYear();
    return `${sameYear ? '' : d.getFullYear() + '-'}${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')} ${String(d.getHours()).padStart(2, '0')}:${String(d.getMinutes()).padStart(2, '0')}`;
  }

  function relTime(iso) {
    if (!iso) return '—';
    const d = new Date(iso);
    if (isNaN(d.getTime())) return '—';
    const s = Math.floor((Date.now() - d.getTime()) / 1000);
    if (s < 45) return '刚刚';
    if (s < 3600) return `${Math.floor(s / 60)} 分钟前`;
    if (s < 86400) return `${Math.floor(s / 3600)} 小时前`;
    if (s < 86400 * 7) return `${Math.floor(s / 86400)} 天前`;
    return fmtShort(iso).slice(0, 10);
  }

  function untilTime(iso) {
    if (!iso) return '—';
    const d = new Date(iso);
    if (isNaN(d.getTime())) return '—';
    const s = Math.floor((d.getTime() - Date.now()) / 1000);
    if (s <= 0) return '即将';
    if (s < 60) return `${s} 秒后`;
    if (s < 3600) return `${Math.floor(s / 60)} 分钟后`;
    if (s < 86400) return `${Math.floor(s / 3600)} 小时后`;
    return `${Math.floor(s / 86400)} 天后`;
  }

  function platformBadge(platform) {
    const map = { xiaohongshu: ['xhs', '小红书'], douyin: ['dy', '抖音'], bilibili: ['', '哔哩哔哩'], local: ['local', '自检'], multiple: ['', '多链接'] };
    const [cls, label] = map[platform] || ['', platform || '未知'];
    return `<span class="platform-badge ${cls}">${label}</span>`;
  }

  function statusBadge(status, label) {
    const map = {
      analyzed: ['green', '已完成'],
      failed: ['red', '未成功分析'],
      no_match: ['gold', '未命中'],
      watching: ['red', '观看中'],
      downloading: ['red', '下载中'],
      analyzing: ['red', '分析中'],
      archiving: ['red', '归档中'],
      queued: ['outline', '排队中'],
      done: ['green', '完成'],
      running: ['red', '处理中'],
      partial: ['gold', '部分完成'],
      matched: ['green', '命中关键词'],
      not_matched: ['gold', '已观看·未命中'],
      baseline: ['outline', '历史基线'],
      pending: ['red', '处理中'],
    };
    const [cls, fallback] = map[status] || ['', label || status || '—'];
    return `<span class="badge ${cls}">${esc(label || fallback)}</span>`;
  }

  function watchStamp(video) {
    if (video.status === 'failed') return `<span class="watch-stamp fail">${icon('alert')} 未成功观看</span>`;
    if (video.watched) return `<span class="watch-stamp">${icon('eye')} 已真实观看</span>`;
    if (['queued', 'downloading', 'watching', 'analyzing', 'archiving'].includes(video.status)) return `<span class="watch-stamp none">${icon('clock')} 处理中</span>`;
    return `<span class="watch-stamp none">${icon('eye')} 未观看</span>`;
  }

  function spinner(cls = 'spin') { return icon('spinner', cls); }

  async function api(path, options = {}) {
    const res = await fetch(path, {
      headers: options.body ? { 'Content-Type': 'application/json' } : {},
      ...options,
      body: options.body && typeof options.body !== 'string' ? JSON.stringify(options.body) : options.body,
    });
    const ct = res.headers.get('content-type') || '';
    let data = null;
    if (ct.includes('application/json')) {
      data = await res.json().catch(() => null);
    } else {
      data = await res.text().catch(() => '');
    }
    if (!res.ok) {
      let msg = data && data.detail ? data.detail : (data && data.error) || data || `请求失败（${res.status}）`;
      if (Array.isArray(msg)) msg = msg.map(x => x.msg || JSON.stringify(x)).join('；');
      throw new Error(String(msg));
    }
    return data;
  }

  function toast(message, type = 'info') {
    const el = document.createElement('div');
    el.className = `toast ${type}`;
    el.innerHTML = `${icon(type === 'error' ? 'alert' : type === 'success' ? 'check' : 'spark')}<div>${esc(message)}</div>`;
    toastRoot.appendChild(el);
    setTimeout(() => { el.style.opacity = '0'; el.style.transition = '.3s'; setTimeout(() => el.remove(), 320); }, 4200);
  }

  function clearTimers() {
    state.timers.forEach(t => clearTimeout(t));
    state.timers = [];
    if (state.detectAbort) { try { state.detectAbort.abort(); } catch (_) {} state.detectAbort = null; }
    if (state.jobModalTimer) { clearTimeout(state.jobModalTimer); state.jobModalTimer = null; }
    if (state.savedPoll) { clearInterval(state.savedPoll); state.savedPoll = null; }
    if (state.loginPoll) { clearInterval(state.loginPoll); state.loginPoll = null; }
    if (state.dyLoginPoll) { clearInterval(state.dyLoginPoll); state.dyLoginPoll = null; }
    if (state.monitorPoll) { clearInterval(state.monitorPoll); state.monitorPoll = null; }
  }
  function later(fn, ms) { const id = setTimeout(fn, ms); state.timers.push(id); return id; }

  /* ---------------- shell ---------------- */

  const PAGE_META = {
    dashboard: { en: 'OVERVIEW', title: '工作台', crumb: 'WORKSPACE' },
    analyze: { en: 'MANUAL ANALYSIS', title: '手动解析', crumb: 'WORKSPACE' },
    monitor: { en: 'AUTOMATED MONITORING', title: '监控中心', crumb: 'WORKSPACE' },
    douyin_likes: { en: 'DOUYIN LIKES', title: '抖音喜欢', crumb: 'WORKSPACE' },
    library: { en: 'CONTENT LIBRARY', title: '内容库', crumb: 'ARCHIVE' },
    documents: { en: 'DOCUMENT CENTER', title: '文档中心', crumb: 'LIBRARY' },
    settings: { en: 'SYSTEM SETTINGS', title: '设置', crumb: 'SYSTEM' },
  };

  function renderShell(page) {
    const meta = PAGE_META[page] || PAGE_META.dashboard;
    const active = (key) => page === key ? 'active' : '';
    const counts = state.counts || {};
    const health = state.health || {};
    const cookies = health.cookies || {};
    const asrReady = health.asr && health.asr.ready;
    const llmReady = health.llm && health.llm.configured;
    sidebar.innerHTML = `
      <div class="brand">
        <div class="brand-mark"></div>
        <div><div class="brand-name">观析</div></div>
      </div>
      <nav class="nav">
        <a class="nav-item ${active('dashboard')}" href="#/dashboard">${icon('dashboard')}<span>工作台</span></a>
        <a class="nav-item ${active('analyze')}" href="#/analyze">${icon('analyze')}<span>手动解析</span></a>
        <a class="nav-item ${active('monitor')}" href="#/monitor">${icon('monitor')}<span>监控中心</span>${counts.creators ? `<span class="nav-badge">${counts.creators}</span>` : ''}</a>
        <a class="nav-item ${active('douyin_likes')}" href="#/douyin_likes">${icon('heart')}<span>抖音喜欢</span></a>
        <a class="nav-item ${active('library')}" href="#/library">${icon('library')}<span>内容库</span></a>
        <a class="nav-item ${active('documents')}" href="#/documents">${icon('document')}<span>文档中心</span></a>
      </nav>
      <nav class="nav nav-secondary">
        <a class="nav-item ${active('settings')}" href="#/settings">${icon('settings')}<span>设置</span></a>
      </nav>
      <div class="sidebar-bottom">
        <div class="side-status">
          <b><span class="pulse-dot"></span>本机服务正常</b>
          <span id="side-status-text">${asrReady ? '语音就绪' : '语音未就绪'} · ${llmReady ? 'AI 已配置' : '本地模式'}${cookies.douyin?.count ? ' · 抖音已配置' : ''}</span>
        </div>
        <div class="side-foot">${state.meta?.account ? `账户：${esc(state.meta.account.name)} · <a href="${attr(state.meta.account.settings_url)}">账户设置</a><br>` : ''}v${esc(state.meta?.version || '1.0.0')}</div>
      </div>`;
    topbar.innerHTML = `
      <div class="topbar-left">
        <button class="icon-btn mobile-menu" id="mobile-menu" aria-label="菜单">${icon('menu')}</button>
        <div class="topbar-title">${esc(meta.title)}</div>
      </div>
      <div class="topbar-right">
        <div class="top-status"><span class="online-dot ${health.ok ? '' : 'off'}"></span>${health.ok ? '本机运行中' : '连接中'}</div>
        <a class="btn small" href="#/analyze" id="top-new">${icon('plus')} 分析新链接</a>
      </div>`;
    $('#mobile-menu')?.addEventListener('click', () => sidebar.classList.toggle('open'));
  }

  function setActivePage(page) {
    state.page = page;
    $$('.nav-item', sidebar).forEach(a => a.classList.toggle('active', a.getAttribute('href') === `#/${page}`));
  }

  /* ---------------- router ---------------- */

  async function route() {
    clearTimers();
    closeModal();
    closeDrawer();
    sidebar.classList.remove('open');
    let hash = window.location.hash.replace(/^#\/?/, '');
    if (!hash) hash = 'dashboard';
    const [rawPage, rawQuery] = hash.split('?');
    const normalizedPage = rawPage.replace(/-/g, '_');
    const page = Object.prototype.hasOwnProperty.call(PAGE_META, normalizedPage) ? normalizedPage : 'dashboard';
    const previousPage = state.page;
    state.page = page;
    // Entering the library from another page starts unfiltered; otherwise a
    // forgotten platform/category filter looks like an empty library.
    if (page === 'library' && previousPage !== 'library') {
      Object.assign(state.filters, { q: '', platform: '', status: '', favorite: '', category: '', folder_id: '', offset: 0 });
    }
    renderShell(page);
    view.innerHTML = `<div class="boot-loading"><div class="boot-mark"><span></span><span></span><span></span></div><p>载入中…</p></div>`;
    try {
      if (page === 'dashboard') await renderDashboard();
      else if (page === 'analyze') await renderAnalyze(rawQuery);
      else if (page === 'monitor') await renderMonitor();
      else if (page === 'douyin_likes') await renderDouyinLikes();
      else if (page === 'library') await renderLibrary();
      else if (page === 'documents') await renderDocuments();
      else if (page === 'settings') await renderSettings();
    } catch (err) {
      console.error(err);
      view.innerHTML = `<div class="empty" style="margin-top:40px"><div class="empty-mark">${icon('alert')}</div><h4>页面没有载入</h4><p>${esc(err.message || '未知错误')}</p><div class="mt12"><button class="btn" onclick="location.reload()">重新加载</button></div></div>`;
    }
  }

  window.addEventListener('hashchange', route);
  window.addEventListener('keydown', (e) => {
    if (e.key === 'Escape') { closeModal(); closeDrawer(); sidebar.classList.remove('open'); }
  });

  async function refreshHealth() {
    try {
      const h = await api('/api/health');
      state.health = h;
      state.meta = state.meta || {};
      const dot = $('.online-dot');
      if (dot) { dot.classList.toggle('off', !h.ok); }
      const status = $('.top-status');
      if (status) status.innerHTML = `<span class="online-dot ${h.ok ? '' : 'off'}"></span>${h.ok ? '系统在线' : '连接中'}`;
      if (state.page !== 'settings') renderSidebarStatus();
      return h;
    } catch (err) {
      console.warn('health failed', err);
      return null;
    }
  }

  function renderSidebarStatus() {
    const health = state.health;
    if (!health) return;
    const target = $('#side-status-text');
    if (!target) return;
    const c = health.cookies || {};
    target.textContent = `${health.asr?.ready ? '语音就绪' : '语音未就绪'} · ${health.llm?.configured ? 'AI 已配置' : '本地模式'}${c.douyin?.count ? ' · 抖音已配置' : ''}`;
  }

  /* ---------------- dashboard ---------------- */

  async function renderDashboard() {
    const [data] = await Promise.all([api('/api/dashboard'), refreshHealth()]);
    state.counts = data.stats;
    renderSidebarStatus();
    const s = data.stats;
    const recentJobs = data.recent_jobs.length
      ? data.recent_jobs.slice(0, 5).map(jobRow).join('')
      : `<div class="empty" style="margin:10px">${icon('spark')}<h4>还没有任务</h4><p>粘贴一条链接开始分析。</p></div>`;
    const recentVideos = data.recent_videos.length
      ? data.recent_videos.map(miniVideo).join('')
      : `<div class="empty" style="grid-column:1/-1;margin:0 4px 4px">${icon('library')}<h4>还没有分析结果</h4><p>完成第一条视频后会显示在这里。</p></div>`;
    const recentEvents = data.recent_events.length
      ? data.recent_events.slice(0, 4).map(eventTimeline).join('')
      : `<div class="empty" style="padding:20px 12px">${icon('monitor')}<h4>还没有监控动态</h4><p>在监控中心添加创作者主页。</p></div>`;
    const failures = data.attention.failed_videos || [];

    view.innerHTML = `
      <section class="quickstart card">
        <h2>开始分析</h2>
        <p>粘贴小红书或抖音链接，自动识别创作者主页或单条视频，真实下载后分析内容。</p>
        <form class="quick-form" id="quick-form">
          ${icon('link')}
          <input id="quick-url" placeholder="粘贴链接或整段分享文案…" autocomplete="off">
          <button class="btn accent" type="submit">开始分析</button>
        </form>
        <div class="quick-meta"><span>支持创作者主页与单条视频</span><i>·</i><span>自动识别平台</span><i>·</i><span>无法分析时会明确标记</span></div>
      </section>

      ${failures.length ? `<div class="alert-banner"><span>有 ${failures.length} 条内容未成功观看/分析，没有生成报告。</span><a href="#/library">查看</a></div>` : ''}

      <section class="stat-grid">
        ${simpleStat('已分析视频', s.analyzed, `今日新增 ${s.today_analyzed} 条`)}
        ${simpleStat('真实观看', s.watched, '已下载并完成观看')}
        ${simpleStat('监控创作者', s.creators, `关键词命中 ${s.matched} 条`)}
        ${simpleStat('未成功分析', s.failed, s.failed ? '请到内容库查看原因' : '暂无失败记录')}
      </section>

      <div class="dash-grid">
        <div class="dash-col">
          <section class="card">
            <div class="card-head">
              <div><div class="card-title">最近任务</div><div class="card-sub">下载、转写与整理进度</div></div>
              <a class="btn ghost small" href="#/library">全部结果</a>
            </div>
            <div class="job-list">${recentJobs}</div>
          </section>
          <section class="card">
            <div class="card-head">
              <div><div class="card-title">最近分析</div><div class="card-sub">打开可查看报告、关键帧和完整转写</div></div>
              <a class="btn ghost small" href="#/library">内容库</a>
            </div>
            <div class="recent-strip">${recentVideos}</div>
          </section>
        </div>
        <div class="dash-col">
          <section class="card">
            <div class="card-head">
              <div><div class="card-title">监控概览</div><div class="card-sub">按创作者独立关键词与文件夹</div></div>
              <a class="btn ghost small" href="#/monitor">管理</a>
            </div>
            <div class="sys-list">
              <div class="sys-row"><span>监控创作者</span><b>${s.creators}</b></div>
              <div class="sys-row"><span>关键词命中</span><b>${s.matched}</b></div>
              <div class="sys-row"><span>未成功分析</span><b>${s.failed}</b></div>
            </div>
            <div class="timeline">${recentEvents}</div>
          </section>
          <section class="card">
            <div class="card-head">
              <div><div class="card-title">系统状态</div><div class="card-sub">本机运行</div></div>
              <a class="icon-btn" href="#/settings" title="设置">${icon('settings')}</a>
            </div>
            <div class="sys-list">
              <div class="sys-row"><span>语音转写</span><b>${data.asr_ready ? '就绪' : '未就绪'}</b></div>
              <div class="sys-row"><span>文本分析</span><b>${data.llm_configured ? '已配置' : '本地模式'}</b></div>
              <div class="sys-row"><span>小红书会话</span><b>${data.cookies_ready?.xiaohongshu ? '已配置' : '未配置'}</b></div>
              <div class="sys-row"><span>抖音会话</span><b>${data.cookies_ready?.douyin ? '已配置' : '未配置'}</b></div>
              <div class="sys-row"><span>存储剩余</span><b>${esc(data.storage.free_label)}</b></div>
            </div>
          </section>
        </div>
      </div>`;

    $('#quick-form')?.addEventListener('submit', (e) => {
      e.preventDefault();
      const url = $('#quick-url').value.trim();
      if (!url) return toast('先粘贴一条链接', 'error');
      state.pendingUrl = url;
      location.hash = '#/analyze';
    });
    $$('[data-video]', view).forEach(el => el.addEventListener('click', () => openVideoDrawer(el.dataset.video)));
    $$('[data-job]', view).forEach(el => el.addEventListener('click', () => showJobModal(el.dataset.job)));
  }

  function simpleStat(label, value, bottom) {
    return `<div class="stat-item"><span>${esc(label)}</span><b>${fmtNum(value)}</b><small>${esc(bottom)}</small></div>`;
  }

  function statCard(label, value, iconName, tone, bottom, badgeText) {
    return `<div class="stat-card">
      <div class="stat-top"><span>${esc(label)}</span><span class="stat-icon ${tone}">${icon(iconName)}</span></div>
      <div class="stat-value">${fmtNum(value)}</div>
      <div class="stat-bottom"><span class="trend">${esc(badgeText)}</span><span>· ${esc(bottom)}</span></div>
    </div>`;
  }

  function statusLine(label, value, ok) {
    return `<div class="status-line" style="padding:7px 0;border-bottom:1px solid var(--line)"><b><span class="dot" style="background:${ok ? 'var(--green)' : 'var(--muted-2)'}"></span>${esc(label)}</b><span>${esc(value)}</span></div>`;
  }

  function lineChart(days, max) {
    const W = 640, H = 150, L = 28, B = 26, T = 8;
    const plotW = W - L - 8, plotH = H - T - B;
    const n = days.length;
    const xs = days.map((_, i) => L + (n === 1 ? plotW / 2 : i / (n - 1) * plotW));
    const y = v => T + plotH - (v / max) * plotH;
    const bars = days.map((d, i) => {
      const bw = 22;
      const bh = (d.analyzed / max) * plotH;
      return `<rect x="${xs[i] - bw / 2}" y="${T + plotH - bh}" width="${bw}" height="${bh}" rx="4" fill="var(--accent)" opacity="${d.analyzed ? .85 : .16}"><title>${esc(d.date)} · 完成 ${d.analyzed}</title></rect>`;
    }).join('');
    const points = days.map((d, i) => `${xs[i]},${y(d.detected)}`).join(' ');
    const grid = [0, .25, .5, .75, 1].map(f => `<line x1="${L}" x2="${W - 8}" y1="${T + plotH * f}" y2="${T + plotH * f}" stroke="var(--line)" stroke-width="1" stroke-dasharray="2 5" opacity=".7"/><text x="1" y="${T + plotH * f + 3}" font-size="7" fill="var(--muted-2)" font-family="monospace">${Math.round(max * (1 - f))}</text>`).join('');
    const labels = days.map((d, i) => `<text x="${xs[i]}" y="${H - 6}" text-anchor="middle" font-size="8" fill="var(--muted-2)" font-family="monospace">${esc(d.date)}</text>`).join('');
    const dots = days.map((d, i) => `<circle cx="${xs[i]}" cy="${y(d.detected)}" r="2.6" fill="var(--card)" stroke="var(--gold)" stroke-width="1.5"><title>${esc(d.date)} · 监控 ${d.detected}</title></circle>`).join('');
    return `<svg class="chart-svg" viewBox="0 0 ${W} ${H}" preserveAspectRatio="none">
      ${grid}${bars}<polyline points="${points}" fill="none" stroke="var(--gold)" stroke-width="1.5" stroke-linejoin="round" stroke-linecap="round" opacity=".9"/>${dots}${labels}
    </svg>`;
  }

  function jobRow(job) {
    const iconCls = job.status === 'done' ? 'done' : (job.status === 'running' ? 'running' : '');
    return `<div class="job-row" data-job="${attr(job.id)}">
      <div class="job-icon ${iconCls}">${job.status === 'done' ? icon('check') : job.status === 'running' ? icon('spark') : icon('clock')}</div>
      <div style="min-width:0">
        <div class="job-name">${esc(job.title)}</div>
        <div class="job-meta">${esc(job.stage || job.message || job.status_label)} · ${esc(relTime(job.created_at))}</div>
        ${job.status === 'running' ? `<div class="mini-progress"><i style="width:${job.progress}%"></i></div>` : ''}
      </div>
      <div style="text-align:right">${statusBadge(job.status)}<div class="tiny muted" style="margin-top:4px">${job.total ? `${job.completed}/${job.total}` : ''}</div></div>
    </div>`;
  }

  function miniVideo(video) {
    return `<div class="mini-video" data-video="${attr(video.id)}">
      <div class="mini-cover">${video.cover ? `<img src="${attr(video.cover)}" loading="lazy" alt="">` : `<div class="no-cover">${icon('image')}</div>`}<span class="badge ${video.platform === 'xiaohongshu' ? 'red' : 'blue'}">${video.platform_label}</span></div>
      <div class="mini-info"><div class="mini-title">${esc(video.title)}</div><div class="mini-by"><span>${esc(video.author || '未知作者')}</span><span>${esc(video.duration_label)}</span></div></div>
    </div>`;
  }

  function eventTimeline(event) {
    const dotCls = event.match_status === 'matched' ? 'matched' : event.match_status === 'failed' ? 'failed' : event.match_status === 'baseline' ? 'baseline' : '';
    const clickable = event.video_db_id ? `data-video="${attr(event.video_db_id)}"` : '';
    return `<div class="timeline-item" ${clickable} style="${clickable ? 'cursor:pointer' : ''}">
      <span class="timeline-dot ${dotCls}"></span>
      <div>
        <div class="timeline-title">${esc(event.title)}</div>
        <div class="timeline-meta"><span>${esc(event.creator_name || '')}</span>${platformBadge(event.platform)}<span>${esc(event.match_label)}</span><span>${esc(relTime(event.detected_at))}</span></div>
        ${event.matched_keywords?.length ? `<div class="keywords">${event.matched_keywords.slice(0, 3).map(k => `<span class="keyword">${esc(k)}</span>`).join('')}</div>` : ''}
      </div>
    </div>`;
  }

  function creatorMini(c) {
    return `<div class="status-line" style="padding:8px 0;border-bottom:1px solid var(--line)" data-creator="${attr(c.id)}">
      <b><span class="avatar" style="width:24px;height:24px;flex:0 0 24px;border-radius:7px;font-size:11px">${esc((c.name || '?').slice(0, 1))}</span>${esc(c.name)}</b>
      <span>${c.events_matched} 命中 · ${c.enabled ? '监控中' : '已暂停'}</span>
    </div>`;
  }

  /* ---------------- analyze ---------------- */

  async function renderAnalyze(rawQuery) {
    const params = new URLSearchParams(rawQuery || '');
    const queryUrl = params.get('url') || '';
    const draft = state.pendingUrl || queryUrl || '';
    state.pendingUrl = '';
    const metaReqs = state.meta?.requirements || [];
    const defaultRequirements = metaReqs.map(r => r.key);
    const profileDefault = state.settings?.values?.profile_default_limit || 10;
    view.innerHTML = `
      <div class="page-head">
        <p class="page-desc">粘贴小红书或抖音链接，自动识别创作者主页或单条视频，真实下载后按你的要求整理。</p>
        <div class="page-actions"><a class="btn" href="#/monitor">${icon('monitor')} 监控中心</a></div>
      </div>
      <div id="job-panel"></div>
      <div class="analyze-grid">
        <form class="card form-card" id="analyze-form">
          <div class="mode-switch" id="analysis-mode">
            <button type="button" class="mode-btn active" data-mode="single">单条 / 主页</button>
            <button type="button" class="mode-btn" data-mode="batch">批量队列 · 最多 20 条</button>
          </div>
          <div class="form-section">
            <div class="field-label"><span id="url-label">视频 / 创作者主页链接</span><span class="hint" id="url-hint">支持整段分享文案</span></div>
            <div class="url-input-wrap">${icon('link', 'url-icon')}<textarea class="text-input" id="analyze-url" rows="2" placeholder="粘贴链接或分享文案，例如：https://www.xiaohongshu.com/explore/…">${esc(draft)}</textarea></div>
            <div class="detect-box" id="detect-box"><span class="tiny muted">粘贴后自动识别平台与链接类型</span></div>
            <div class="info-inline hidden" id="batch-note">每行放一条视频链接，最多 20 条。提交后按顺序排队处理，前面的完成后自动处理下一条。</div>
          </div>
          <div class="form-section">
            <div class="field-label"><span>自定义要求（可选）</span><span class="hint">报告固定为主旨 / 要点 / 概念 / 步骤 / 评论 / 树状图 / 关键字</span></div>
            <textarea class="textarea" id="custom-prompt" placeholder="没有就留空。"></textarea>
          </div>
          <div class="form-section hidden" id="profile-options">
            <div class="two-fields">
              <div>
                <div class="field-label"><span>最多分析条数</span></div>
                <input class="text-input" type="number" id="max-videos" min="1" max="30" value="${esc(profileDefault)}">
              </div>
              <div>
                <div class="field-label"><span>归入文件夹（可选）</span></div>
                <input class="text-input" id="folder-name" placeholder="默认使用创作者名称">
              </div>
            </div>
            <div class="info-inline">主页模式下会按最新顺序抓取作品，逐条真实观看；图文笔记会被跳过。第一条也会消耗分析时间。</div>
          </div>
          <div class="form-section">
            <div class="truth-box">${icon('shield')}<div><b>真实观看承诺</b><br>分析前会实际下载媒体、提取音轨做转写，并抽取关键帧做 OCR / 视觉理解。任何一步失败都会明确标为「未成功观看/分析」，不会用标题或封面补写报告。</div></div>
          </div>
          <div class="flex between center gap8 wrap">
            <span class="tiny muted" id="analyze-hint">${state.health?.asr?.ready ? '语音模型就绪' : '首次使用会下载语音模型'}</span>
            <div class="flex gap8">
              <button class="btn fast-btn" type="button" id="analyze-fast" title="6 帧关键帧 + 快速语音解码 + 不调用视觉大模型；仍然真实下载、转写和 OCR">${icon('bolt')} 极速解析</button>
              <button class="btn accent" type="submit" id="analyze-submit">${icon('spark')} 开始真实解析</button>
            </div>
          </div>
        </form>
        <aside class="side-sticky">
          <div class="card simple-panel">
            <h3>分析步骤</h3>
            <p>软件会自动完成，不需要你守着。</p>
            <ol class="plain-steps">
              <li>识别平台和链接类型</li>
              <li>下载视频并转写口播</li>
              <li>抽取关键帧并识别画面文字</li>
              <li>按你的要求生成报告并归档</li>
            </ol>
            <div class="notice">报告只使用真实视频内容。任何一步失败都会标记为“未成功分析”，不会用标题或封面补写。</div>
          </div>
          <div class="card simple-panel">
            <h3>报告里有什么</h3>
            <p>固定包含：一句话主旨、核心要点、关键概念、可操作建议/步骤、评论区补充与纠错、内容树状图和关键字。报告可导出 Markdown / Word。</p>
          </div>
        </aside>
      </div>`;

    const urlEl = $('#analyze-url');
    const detectBox = $('#detect-box');
    const profileOptions = $('#profile-options');
    const batchNote = $('#batch-note');
    const urlLabel = $('#url-label');
    const urlHint = $('#url-hint');
    let analysisMode = 'single';

    const batchLines = () => urlEl.value.split(/\n+/).map(s => s.trim()).filter(Boolean);

    function refreshMode() {
      const batch = analysisMode === 'batch';
      $$('.mode-btn', $('#analysis-mode')).forEach(btn => btn.classList.toggle('active', btn.dataset.mode === analysisMode));
      urlLabel.textContent = batch ? '视频链接（每行一条）' : '视频 / 创作者主页链接';
      urlHint.textContent = batch ? '最多 20 条 · 按顺序排队' : '支持整段分享文案';
      urlEl.rows = batch ? 7 : 2;
      urlEl.placeholder = batch
        ? '每行粘贴一条视频链接，例如：\nhttps://www.douyin.com/video/...\nhttps://www.xiaohongshu.com/explore/...'
        : '粘贴链接或分享文案，例如：https://www.xiaohongshu.com/explore/…';
      batchNote.classList.toggle('hidden', !batch);
      profileOptions.classList.add('hidden');
      $('#analyze-submit').innerHTML = batch ? `${icon('list')} 加入解析队列` : `${icon('spark')} 开始真实解析`;
      $('#analyze-fast').innerHTML = batch ? `${icon('bolt')} 极速加入队列` : `${icon('bolt')} 极速解析`;
      if (batch) {
        const n = batchLines().length;
        detectBox.innerHTML = n
          ? `<span class="badge ${n > 20 ? 'red' : 'blue'}">已加入 ${n} / 20 条</span><span class="tiny">${n > 20 ? '超过上限，请删减后再提交' : '提交后按顺序处理'}</span>`
          : '<span class="tiny muted">每行一条链接，最多 20 条</span>';
      } else {
        runDetect();
      }
    }

    $('#analysis-mode')?.addEventListener('click', (e) => {
      const btn = e.target.closest('[data-mode]');
      if (!btn) return;
      analysisMode = btn.dataset.mode;
      refreshMode();
    });

    let detectTimer = null;
    const runDetect = async () => {
      if (analysisMode === 'batch') return;
      const val = urlEl.value.trim();
      if (!val) { detectBox.innerHTML = `<span class="tiny muted">粘贴后自动识别平台与链接类型</span>`; profileOptions.classList.add('hidden'); state.detection = null; return; }
      detectBox.innerHTML = `<span class="tiny muted">${spinner()} 正在识别链接…</span>`;
      try {
        if (state.detectAbort) state.detectAbort.abort();
        state.detectAbort = new AbortController();
        const d = await api('/api/detect', { method: 'POST', body: { url: val }, signal: state.detectAbort.signal });
        state.detection = d;
        if (d.platform === 'unknown') {
          detectBox.innerHTML = `<span class="badge red">未识别</span><span class="tiny">${esc(d.note)}</span>`;
          profileOptions.classList.add('hidden');
        } else {
          const login = state.health?.cookies?.[d.platform]?.has_login;
          detectBox.innerHTML = `${platformBadge(d.platform)}<span class="badge ${d.kind === 'profile' ? 'blue' : 'green'}">${esc(d.kind_label)}</span><span class="tiny">${esc(d.note)}</span>${d.warnings?.length ? `<span class="badge gold">${esc(d.warnings[0])}</span>` : ''}${!login ? `<a class="badge red" href="#/settings">无会话 Cookie · 可能受限</a>` : ''}${d.canonical_url ? `<div class="canonical">${esc(d.canonical_url)}</div>` : ''}`;
          profileOptions.classList.toggle('hidden', d.kind !== 'profile');
        }
      } catch (err) {
        if (err.name === 'AbortError') return;
        detectBox.innerHTML = `<span class="badge red">识别失败</span><span class="tiny">${esc(err.message)}</span>`;
      }
    };
    urlEl.addEventListener('input', () => {
      clearTimeout(detectTimer);
      if (analysisMode === 'batch') {
        const n = batchLines().length;
        detectBox.innerHTML = n
          ? `<span class="badge ${n > 20 ? 'red' : 'blue'}">已加入 ${n} / 20 条</span><span class="tiny">${n > 20 ? '超过上限' : '提交后按顺序处理'}</span>`
          : '<span class="tiny muted">每行一条链接，最多 20 条</span>';
      } else {
        detectTimer = setTimeout(runDetect, 650);
      }
    });
    if (draft) later(runDetect, 180);

    async function submitAnalysis(fast) {
      const requirements = defaultRequirements;
      const batch = analysisMode === 'batch';
      const lines = batchLines();
      if (!batch && !urlEl.value.trim()) { toast('先粘贴一条链接', 'error'); urlEl.focus(); return; }
      if (batch && !lines.length) { toast('先粘贴至少一条视频链接', 'error'); urlEl.focus(); return; }
      if (batch && lines.length > 20) { toast('批量队列最多 20 条，请删减后再提交', 'error'); return; }
      const normalBtn = $('#analyze-submit');
      const fastBtn = $('#analyze-fast');
      const clicked = fast ? fastBtn : normalBtn;
      normalBtn.disabled = true; fastBtn.disabled = true;
      clicked.innerHTML = `${spinner()} 正在创建任务…`;
      try {
        const body = {
          requirements,
          custom_prompt: $('#custom-prompt').value.trim(),
          fast_mode: fast,
        };
        let result;
        if (batch) {
          result = await api('/api/analyze-batch', { method: 'POST', body: { ...body, urls: lines } });
          toast(fast ? `${lines.length} 条已加入极速队列` : `已加入 ${lines.length} 条视频，开始排队处理`, 'success');
        } else {
          result = await api('/api/analyze', {
            method: 'POST',
            body: {
              ...body,
              url: urlEl.value.trim(),
              max_videos: Number($('#max-videos')?.value || 10),
              folder: $('#folder-name')?.value.trim() || '',
            },
          });
          toast(fast ? '极速任务已创建：6 帧 + 快速语音解码' : '任务已创建，开始真实观看', 'success');
        }
        state.activeJobId = result.job.id;
        sessionStorage.setItem('guanxi_active_job', result.job.id);
        await monitorJob(result.job.id, $('#job-panel'));
      } catch (err) {
        toast(err.message, 'error');
      } finally {
        normalBtn.disabled = false; fastBtn.disabled = false;
        normalBtn.innerHTML = batch ? `${icon('list')} 加入解析队列` : `${icon('spark')} 开始真实解析`;
        fastBtn.innerHTML = batch ? `${icon('bolt')} 极速加入队列` : `${icon('bolt')} 极速解析`;
      }
    }

    $('#analyze-form').addEventListener('submit', (e) => {
      e.preventDefault();
      submitAnalysis(false);
    });
    $('#analyze-fast').addEventListener('click', () => submitAnalysis(true));

    const existing = sessionStorage.getItem('guanxi_active_job');
    if (existing) {
      state.activeJobId = existing;
      monitorJob(existing, $('#job-panel'));
    }
  }

  function processStep(n, title, desc, hot = false) {
    return `<div class="process-step ${hot ? 'hot' : ''}"><span class="num">${String(n).padStart(2, '0')}</span><div><b>${esc(title)}</b><span>${esc(desc)}</span></div></div>`;
  }

  /* ---------- job monitoring ---------- */

  async function monitorJob(jobId, container) {
    const tick = async () => {
      if (!container || !document.body.contains(container)) return;
      try {
        const job = await api(`/api/jobs/${jobId}`);
        renderJobPanel(job, container);
        if (['queued', 'running'].includes(job.status)) {
          later(tick, 1500);
        } else {
          if (container.id === 'job-panel') {
            sessionStorage.removeItem('guanxi_active_job');
            state.activeJobId = null;
          }
        }
      } catch (err) {
        const raw = String(err.message || '');
        const stopped = /Failed to fetch|NetworkError|Load failed|fetch/i.test(raw);
        const message = stopped
          ? '本地服务已停止，无法读取任务进度。请确认“观析”启动窗口仍在运行；如果已关闭，请重新双击桌面“观析”，再提交任务。'
          : raw;
        container.innerHTML = `<div class="result-note error">${icon('alert')}<div><b>任务状态读取失败</b>${esc(message)}</div></div>`;
      }
    };
    tick();
  }

  function renderJobPanel(job, container) {
    const done = job.status === 'done' || job.status === 'partial';
    const failed = job.status === 'failed';
    const running = job.status === 'running' || job.status === 'queued';
    const items = job.items || [];
    const reportVideos = items.filter(i => i.video && i.video.status === 'analyzed');
    const ringStyle = `--p:${Math.max(0, Math.min(100, job.progress || 0))}`;
    container.innerHTML = `<div class="card job-panel">
      <div class="job-head">
        <div class="ring" style="${ringStyle}"><b>${job.progress || 0}<i>%</i></b></div>
        <div class="job-head-info">
          <div class="flex gap6 center" style="flex-wrap:wrap">${statusBadge(job.status)}${job.fast ? '<span class="badge gold">极速</span>' : ''}${job.platform ? platformBadge(job.platform) : ''}<span class="tiny muted">${esc(job.created_label)}</span></div>
          <h3>${esc(job.title)}</h3>
          <p>${esc(job.stage || job.message || '准备中')}${job.message && job.stage !== job.message ? ` · ${esc(job.message)}` : ''}</p>
        </div>
        ${done ? `<a class="btn small" href="#/library">${icon('library')} 内容库</a>` : ''}
      </div>
      <div class="progress-line"><i style="width:${job.progress || 0}%"></i></div>
      <div class="flex between" style="font-size:9px;color:var(--muted)"><span>${esc(job.status_label)}</span><span>${job.total ? `已完成 ${job.completed}/${job.total}${job.failed ? ` · 失败 ${job.failed}` : ''}` : ''}</span></div>
      ${job.error ? `<div class="alert-inline">${esc(job.error)}</div>` : ''}
      ${items.length ? `<div class="job-items">${items.map(it => {
        const sourceUrl = it.url || (/^https?:\/\//.test(it.title || '') ? it.title : '');
        return `<div class="job-item-row ${esc(it.status)}">
        <span class="status-dot"></span><span class="grow">${sourceUrl ? `<a class="job-url" href="${attr(sourceUrl)}" target="_blank" rel="noreferrer" title="${attr(it.title || sourceUrl)}">${esc(sourceUrl)}</a>` : esc(it.title || '视频')}</span>
        ${it.video?.status === 'analyzed' ? `<button class="btn small" data-open-video="${attr(it.video.id)}">查看报告</button>` : `<span class="tiny muted">${esc(it.message || it.status)}</span>`}
      </div>`;
      }).join('')}</div>` : ''}
      ${done ? `<div class="result-note mt12">${icon('check')}<div><b>${job.failed ? '部分内容未成功分析' : '已完成真实观看与归档'}</b>${esc(job.message || '报告已写入归档文件夹。')} ${reportVideos.length ? `可打开 ${reportVideos.length} 份报告。` : ''}${job.failed ? ' 失败的内容不会生成报告。' : ''}</div></div>` : ''}
      ${failed ? `<div class="result-note error mt12">${icon('alert')}<div><b>未成功观看/分析</b>${esc(job.error || job.message || '请检查平台登录、链接有效性或网络环境。')} 未生成虚假结果。</div></div>` : ''}
      ${running ? `<div class="job-log" id="job-log-${job.id}"><div class="job-log-row"><span class="t">LIVE</span><span>${esc(job.stage || job.message || '处理中')}…</span></div></div>` : ''}
    </div>`;
    $$('[data-open-video]', container).forEach(btn => btn.addEventListener('click', () => openVideoDrawer(btn.dataset.openVideo)));
  }

  async function showJobModal(jobId) {
    closeModal();
    const overlay = document.createElement('div');
    overlay.className = 'overlay modal-overlay';
    overlay.addEventListener('click', closeModal);
    const modal = document.createElement('div');
    modal.className = 'modal large';
    modal.innerHTML = `<div class="modal-head"><div><h3>任务进度</h3><p>真实观看链路 · 关闭窗口不会中断任务</p></div><button class="icon-btn" data-close>${icon('close')}</button></div><div class="modal-body" id="job-modal-body"></div>`;
    modalRoot.append(overlay, modal);
    $('[data-close]', modal).addEventListener('click', closeModal);
    const body = $('#job-modal-body', modal);
    body.innerHTML = `<div class="empty">${spinner()}<h4>读取任务</h4></div>`;
    const tick = async () => {
      if (!document.body.contains(modal)) return;
      try {
        const job = await api(`/api/jobs/${jobId}`);
        body.innerHTML = '';
        const tmp = document.createElement('div');
        tmp.id = 'job-panel';
        body.appendChild(tmp);
        renderJobPanel(job, tmp);
        if (['queued', 'running'].includes(job.status)) {
          state.jobModalTimer = setTimeout(tick, 1500);
        } else {
          refreshHealth();
          if (state.page === 'monitor') refreshMonitorData();
        }
      } catch (err) {
        body.innerHTML = `<div class="alert-inline">${esc(err.message)}</div>`;
      }
    };
    tick();
  }

  /* ---------------- monitor ---------------- */

  async function renderDocuments() {
    let data;
    try { data = await api('/api/documents'); }
    catch (err) { toast(err.message, 'error'); return; }
    const docs = data.documents || [];
    view.innerHTML = `
      <div class="page-head">
        <p class="page-desc">每个分类共用一份持续更新的操作文档。解析新视频后自动合并知识、补充步骤，并用箭头表示流程。</p>
        <div class="page-actions"><button class="btn" id="docs-refresh">${icon('refresh')} 刷新文档</button></div>
      </div>
      <div class="doc-grid">
        ${docs.map(d => `<div class="card doc-card">
          <div class="flex between center"><span class="badge category-badge">${esc(d.category)}</span><span class="tiny muted">${d.video_count} 条视频</span></div>
          <h3>${esc(d.title)}</h3>
          <p class="doc-preview">${esc(d.preview || '文档正在生成…')}</p>
          <div class="flex between center doc-foot">
            <span class="tiny muted">${d.updated_at ? `更新于 ${esc(d.updated_at.slice(0, 16).replace('T', ' '))}` : '等待生成'}</span>
            <div class="flex gap8">
              <button class="btn small" data-doc-view="${attr(d.category)}" ${d.exists ? '' : 'disabled'}>查看</button>
              ${d.exists ? `<a class="btn small" href="/api/documents/${encodeURIComponent(d.category)}/download?format=md" download>MD</a><a class="btn small" href="/api/documents/${encodeURIComponent(d.category)}/download?format=docx" download>Word</a>` : ''}
            </div>
          </div>
        </div>`).join('')}
      </div>`;
    $('#docs-refresh')?.addEventListener('click', async () => {
      const btn = $('#docs-refresh'); btn.disabled = true; btn.innerHTML = `${spinner()} 生成中…`;
      try {
        await Promise.all(docs.map(d => api(`/api/documents/${encodeURIComponent(d.category)}/refresh`, { method: 'POST' })));
        toast('已请求重新整理所有分类文档，请稍后刷新', 'success');
      } catch (err) { toast(err.message, 'error'); }
      btn.disabled = false; btn.innerHTML = `${icon('refresh')} 刷新文档`;
    });
    $$('[data-doc-view]', view).forEach(btn => btn.addEventListener('click', async () => {
      const category = btn.dataset.docView;
      try {
        const doc = await api(`/api/documents/${encodeURIComponent(category)}`);
        openModal({
          title: doc.title,
          subtitle: `${category} · ${doc.video_count} 条视频 · 更新于 ${(doc.updated_at || '').slice(0, 16).replace('T', ' ')}`,
          large: true,
          body: `<div class="document-body">${mdToHtml(doc.content_md)}</div>`,
          footer: `<a class="btn small" href="/api/documents/${encodeURIComponent(category)}/download?format=md" download>下载 Markdown</a><a class="btn small accent" href="/api/documents/${encodeURIComponent(category)}/download?format=docx" download>导出 Word</a>`,
        });
      } catch (err) { toast(err.message, 'error'); }
    }));
  }

  async function renderDouyinLikes() {
    const cookies = state.health?.cookies || {};
    const logged = cookies.douyin?.has_login;
    view.innerHTML = `
      <div class="page-head"><p class="page-desc">登录你的抖音账号后，读取“我的喜欢”里最新的视频，按你填写的数量显示，再决定是否批量解析。</p></div>
      <div class="card" style="padding:16px">
        <div class="flex between center"><div class="flex gap8 center"><h3 style="margin:0">抖音 · 我的喜欢</h3>${logged ? '<span class="badge green">已登录</span>' : '<span class="badge red">未登录</span>'}</div></div>
        <div class="flex gap8" style="margin-top:12px;flex-wrap:wrap">
          <button class="btn small" id="dy-login">${icon('globe')} 登录抖音账号</button>
          <input class="text-input" id="dy-limit" type="number" min="1" max="1000" value="20" style="width:110px" placeholder="显示数量">
          <button class="btn small accent" id="dy-preview">读取我的喜欢</button>
        </div>
        <div class="info-inline" style="margin-top:8px">可输入 10、20、40、1000 等数字，最多 1000 条。登录由你扫码完成，软件只读取本机登录状态。</div>
      </div>
      <div id="dy-preview-result" style="margin-top:14px"></div>`;
    $('#dy-login')?.addEventListener('click', async () => {
      try {
        await api('/api/platform/login', { method: 'POST', body: { platform: 'douyin' } });
        toast('登录窗口已打开，扫码完成后页面会自动刷新登录状态', 'success');
        if (state.dyLoginPoll) clearInterval(state.dyLoginPoll);
        state.dyLoginPoll = setInterval(async () => {
          try {
            const r = await api('/api/browser/status');
            const st = r.login || {};
            if (st.status === 'success') {
              clearInterval(state.dyLoginPoll); state.dyLoginPoll = null;
              await refreshHealth();
              toast('抖音登录成功', 'success');
              if (state.page === 'douyin_likes') await renderDouyinLikes();
            } else if (['closed', 'timeout', 'error'].includes(st.status)) {
              clearInterval(state.dyLoginPoll); state.dyLoginPoll = null;
              toast(st.message || '登录未完成', 'error');
            }
          } catch (_) {}
        }, 2000);
      } catch (err) { toast(err.message, 'error'); }
    });
    $('#dy-preview')?.addEventListener('click', async () => {
      const btn = $('#dy-preview'); btn.disabled = true; btn.textContent = '读取中…';
      const limit = Math.max(1, Math.min(1000, Number($('#dy-limit').value || 20)));
      try {
        const r = await api(`/api/douyin-likes/preview?limit=${limit}`);
        const result = $('#dy-preview-result');
        const videos = r.videos || [];
        result.innerHTML = `<div class="card" style="padding:16px"><div class="flex between center"><b>最新 ${videos.length} 条喜欢</b><button class="btn small accent" id="dy-analyze">解析这 ${videos.length} 条</button></div><div style="margin-top:10px">${videos.map((v,i) => `<div class="creator-video-row"><span class="tiny muted">${i+1}</span><b>${esc(v.title || v.url)}</b><span class="tiny muted">${esc(v.author || '')}</span></div>`).join('')}</div></div>`;
        $('#dy-analyze')?.addEventListener('click', async () => {
          try {
            const job = await api('/api/douyin-likes/analyze', { method: 'POST', body: { urls: videos.map(v => v.url) } });
            toast('已提交批量解析', 'success');
            if (job.job) showJobModal(job.job.id);
          } catch (err) { toast(err.message, 'error'); }
        });
      } catch (err) { toast(err.message, 'error'); }
      btn.disabled = false; btn.textContent = '读取我的喜欢';
    });
  }

  async function renderCreatorLibraries() {
    let data;
    try { data = await api('/api/creator-libraries'); }
    catch (err) { toast(err.message, 'error'); return; }
    const creators = data.creators || [];
    view.innerHTML = `
      <div class="page-head">
        <p class="page-desc">输入抖音或小红书博主主页，批量解析该博主全部视频。内容进入独立博主库，不混入总内容库；按博主归档并生成专属文档。</p>
      </div>
      <div class="card" style="padding:16px;margin-bottom:14px">
        <div class="saved-form" style="grid-template-columns:minmax(260px,1fr) minmax(160px,220px) 110px auto">
          <input class="text-input" id="creator-profile-url" placeholder="粘贴博主主页链接">
          <input class="text-input" id="creator-keywords" placeholder="筛选关键词（可选，逗号分隔）">
          <input class="text-input" id="creator-max" type="number" min="1" max="5000" value="5000" placeholder="全部视频">
          <button class="btn accent" id="creator-start">${icon('plus')} 批量解析</button>
        </div>
        <div class="info-inline" style="margin-top:8px">留空关键词表示解析主页全部可见视频。默认上限 5000 条，足够覆盖全部主页作品。</div>
      </div>
      <div class="creator-grid">
        ${creators.length ? creators.map(c => `<div class="card creator-card">
          <div class="flex between center"><span class="badge ${c.platform === 'xiaohongshu' ? 'red' : 'blue'}">${esc(c.platform_label)}</span><span class="tiny muted">${c.video_count} 条视频</span></div>
          <h3>${esc(c.name)}</h3>
          <p class="tiny muted">${esc(c.last_status || '等待解析')}</p>
          ${c.last_error ? `<div class="alert-inline">${esc(c.last_error)}</div>` : ''}
          <div class="flex gap8" style="margin-top:auto"><button class="btn small accent" data-cl-view="${attr(c.id)}">查看独立内容库</button><button class="btn small" data-cl-doc="${attr(c.id)}">博主专属文档</button><button class="btn small" data-cl-recheck="${attr(c.id)}">重新批量解析</button></div>
        </div>`).join('') : `<div class="empty" style="grid-column:1/-1">${icon('user')}<h4>还没有博主解读</h4><p>粘贴一个主页链接开始批量解析。</p></div>`}
      </div>`;
    $('#creator-start')?.addEventListener('click', async () => {
      const profile_url = $('#creator-profile-url').value.trim();
      if (!profile_url) return toast('请粘贴博主主页链接', 'error');
      const btn = $('#creator-start'); btn.disabled = true;
      try {
        await api('/api/creator-libraries', { method: 'POST', body: {
          profile_url,
          keywords: $('#creator-keywords').value.trim(),
          max_new: Number($('#creator-max').value || 50),
        }});
        toast('已开始批量解析，完成后会进入独立博主库', 'success');
        await renderCreatorLibraries();
      } catch (err) { toast(err.message, 'error'); btn.disabled = false; }
    });
    $$('[data-cl-view]').forEach(btn => btn.addEventListener('click', () => openCreatorLibrary(btn.dataset.clView)));
    $$('[data-cl-doc]').forEach(btn => btn.addEventListener('click', () => openCreatorDocument(btn.dataset.clDoc)));
    $$('[data-cl-recheck]').forEach(btn => btn.addEventListener('click', async () => {
      btn.disabled = true;
      try {
        await api(`/api/creators/${btn.dataset.clRecheck}/check`, { method: 'POST' });
        toast('已重新开始批量解析全部视频', 'success');
        await renderCreatorLibraries();
      } catch (err) { toast(err.message, 'error'); btn.disabled = false; }
    }));
  }

  async function openCreatorLibrary(creatorId) {
    let data;
    try { data = await api(`/api/videos?creator_id=${encodeURIComponent(creatorId)}&library_scope=creator&limit=100`); }
    catch (err) { return toast(err.message, 'error'); }
    openModal({
      title: '博主独立内容库',
      subtitle: `共 ${data.total} 条，不并入总内容库`,
      large: true,
      body: `<div class="search-box" style="margin-bottom:10px">${icon('search')}<input id="cl-filter" placeholder="按标题筛选…"></div><div id="cl-video-list">${(data.items || []).map(v => `<div class="creator-video-row" data-cl-title="${attr(v.title)}"><b>${esc(v.title)}</b><span class="tiny muted">${esc(v.status_label)} · ${esc(v.category || '未分类')}</span><button class="btn small" data-open-video="${attr(v.id)}">查看报告</button></div>`).join('') || '<div class="empty">暂无已解析视频</div>'}</div>`,
      onMount: (root) => {
        root.querySelector('#cl-filter')?.addEventListener('input', (e) => {
          const q = e.target.value.trim();
          root.querySelectorAll('[data-cl-title]').forEach(row => { row.style.display = row.dataset.clTitle.includes(q) ? '' : 'none'; });
        });
        root.querySelectorAll('[data-open-video]').forEach(b => b.addEventListener('click', () => { closeModal(); openVideoDrawer(b.dataset.openVideo); }));
      },
    });
  }

  async function openCreatorDocument(creatorId) {
    try {
      const doc = await api(`/api/creator-libraries/${encodeURIComponent(creatorId)}/document`);
      openModal({ title: doc.title, subtitle: `博主专属文档 · ${doc.video_count} 条视频`, large: true, body: `<div class="document-body">${mdToHtml(doc.content_md)}</div>` });
    } catch (err) { toast(err.message, 'error'); }
  }

  async function renderSaved() {
    if (state.savedPoll) { clearInterval(state.savedPoll); state.savedPoll = null; }
    let data;
    try { data = await api('/api/saved/sources'); }
    catch (err) { toast(err.message, 'error'); return; }
    const sources = data.sources || [];
    const xhsSources = sources.filter(s => s.platform === 'xiaohongshu' && s.kind === 'like');
    const profileUrl = data.xhs_profile_url || '';
    const cookies = state.health?.cookies || {};
    const loginState = (platform) => cookies[platform]?.has_login
      ? '<span class="badge green">已登录</span>'
      : '<span class="badge red">未登录</span>';
    const sourceRow = (s) => {
      const statusText = s.last_status || '等待检查';
      const isChecking = statusText.includes('正在检查');
      const isFailed = statusText.startsWith('失败') || !!s.last_error;
      return `<div class="saved-mini">
      <div class="flex between center gap8">
        <div class="flex gap8 center"><span class="badge blue">${esc(s.kind_label)}</span>${isChecking ? `<span class="badge red checking-badge"><span class="pulse-dot"></span>正在检查</span>` : `<span class="badge ${isFailed ? 'red' : ''}">${esc(statusText)}</span>`}</div>
        <div class="flex gap8"><button class="icon-btn danger" data-saved-del="${attr(s.id)}" title="删除监督">${icon('trash')}</button></div>
      </div>
      <div class="saved-stats"><span>发现 ${s.discovered_count}</span><span>已分析 ${s.analyzed_count}</span><span>${s.last_check_label ? `上次检查 ${esc(s.last_check_label.slice(11,16))}` : '尚未检查'}</span></div>
      ${s.last_error ? `<div class="alert-inline">${esc(s.last_error)}</div>` : ''}
    </div>`;
    };
    view.innerHTML = `
      <div class="page-head">
        <p class="page-desc">小红书：只自动监督你新点赞的视频。每 10 秒自动检查，页面自动刷新，不需要手动操作。</p>
      </div>
      ${sources.length ? `<div class="auto-live-banner"><span class="pulse-dot"></span>正在检查 · 每 10 秒自动检查 · 页面每 5 秒自动刷新，无需手动刷新</div>` : ''}
      <div class="saved-bind-grid">
        <div class="card saved-bind-card">
          <div class="flex between center"><div class="flex gap8 center"><h3>小红书 · 我的赞过</h3>${xhsSources.length ? `<span class="badge red checking-badge"><span class="pulse-dot"></span>正在检查中</span>` : ''}</div>${loginState('xiaohongshu')}</div>
          <p>直接登录你的小红书账号，只自动监督之后新点赞的视频；收藏不再检查。</p>
          <div class="flex gap8" style="margin-bottom:10px"><button class="btn small" data-saved-login="xiaohongshu">${icon('globe')} 登录小红书</button><button class="btn small accent" id="xhs-auto">${icon('heart')} 手动重开点赞监督</button></div>
          <input class="text-input" id="xhs-profile-url" placeholder="小红书主页链接（登录后自动识别；识别不到时粘贴一次）" value="${attr(profileUrl)}">
          <div class="info-inline" style="margin-top:8px">登录成功后软件会尝试自动识别主页。识别不到时，打开小红书个人主页复制地址粘贴到这里。</div>
          ${xhsSources.length ? `<div class="saved-mini-list">${xhsSources.map(sourceRow).join('')}</div>` : `<div class="tiny muted" style="margin-top:10px">还没有开启。先登录，再点“手动重开点赞监督”。</div>`}
        </div>
      </div>
      <div class="info-inline">第一次开启只记录当前已有内容作为基线，不会把历史内容全部重跑；之后新增的视频才会自动解析。软件必须保持运行。</div>
    `;
    $('#saved-refresh')?.addEventListener('click', () => renderSaved());
    $$('[data-saved-login]', view).forEach(btn => btn.addEventListener('click', async () => {
      const platform = btn.dataset.savedLogin;
      btn.disabled = true; btn.innerHTML = `${spinner()} 打开中…`;
      try {
        await api('/api/platform/login', { method: 'POST', body: { platform } });
        toast('登录窗口已打开，完成扫码后回到这里刷新状态', 'success');
      } catch (err) { toast(err.message, 'error'); }
      btn.disabled = false; btn.innerHTML = `${icon('globe')} 打开${platform === 'douyin' ? '抖音' : '小红书'}登录窗口`;
    }));
    $('#xhs-auto')?.addEventListener('click', async () => {
      const url = $('#xhs-profile-url').value.trim();
      if (!url && !profileUrl) return toast('请先登录小红书；识别不到时粘贴一次主页链接', 'error');
      const btn = $('#xhs-auto'); btn.disabled = true;
      try { await api('/api/saved/xhs/auto', { method: 'POST', body: { profile_url: url } }); toast('已开启赞过 + 收藏监督，正在建立首次基线', 'success'); await renderSaved(); }
      catch (err) { toast(err.message, 'error'); btn.disabled = false; }
    });
    $$('[data-saved-check]', view).forEach(btn => btn.addEventListener('click', async () => {
      btn.disabled = true;
      try {
        const r = await api(`/api/saved/sources/${btn.dataset.savedCheck}/check`, { method: 'POST' });
        if (r.baseline) toast(`首次绑定：已记录 ${r.baseline_count} 条现有内容，以后新增的会自动分析`, 'success');
        else if (r.job) { toast(`发现 ${r.new_count} 条新视频，开始分析`, 'success'); showJobModal(r.job.id); }
        else toast('检查完成，没有发现新视频', 'success');
        await renderSaved();
      } catch (err) { toast(err.message, 'error'); btn.disabled = false; }
    }));
    $$('[data-saved-del]', view).forEach(btn => btn.addEventListener('click', async () => {
      if (!confirm('删除这个监督？已分析的内容不会删除。')) return;
      try { await api(`/api/saved/sources/${btn.dataset.savedDel}`, { method: 'DELETE' }); await renderSaved(); }
      catch (err) { toast(err.message, 'error'); }
    }));
    state.savedPoll = setInterval(() => {
      if (state.page === 'saved') renderSaved();
    }, 5000);
  }

  async function renderMonitor() {
    const [creatorData, eventData] = await Promise.all([api('/api/creators'), api('/api/events?limit=200')]);
    state.creators = creatorData.creators;
    state.events = eventData.events;
    state.monitorUpdatedAt = Date.now();
    renderMonitorView();
    if (state.monitorPoll) clearInterval(state.monitorPoll);
    state.monitorPoll = setInterval(() => {
      if (state.page === 'monitor') refreshMonitorData(false);
    }, 30000);
  }

  function monitorCreatorStatus(c) {
    if (!c.enabled) return { key: 'paused', label: '已暂停', cls: 'muted' };
    if (c.last_status === 'failed' || c.last_error) return { key: 'error', label: '检查异常', cls: 'red' };
    if (c.last_status === 'running') return { key: 'running', label: '检查中', cls: 'blue' };
    if (!c.last_checked_at) return { key: 'waiting', label: '等待首次检查', cls: 'outline' };
    return { key: 'enabled', label: '运行中', cls: 'green' };
  }

  function monitorCreators() {
    const q = (state.monitorQuery || '').trim().toLowerCase();
    let list = [...(state.creators || [])];
    if (q) {
      list = list.filter(c => [c.name, c.folder_name, c.platform_label, ...(c.keywords || [])]
        .filter(Boolean).join(' ').toLowerCase().includes(q));
    }
    const f = state.monitorCreatorFilter || 'all';
    if (f === 'enabled') list = list.filter(c => c.enabled);
    else if (f === 'paused') list = list.filter(c => !c.enabled);
    else if (f === 'error') list = list.filter(c => c.last_status === 'failed' || c.last_error);
    const sort = state.monitorSort || 'recent';
    list.sort((a, b) => {
      if (sort === 'hits') return (b.events_matched || 0) - (a.events_matched || 0);
      if (sort === 'name') return String(a.name || '').localeCompare(String(b.name || ''), 'zh-Hans-CN');
      const at = a.last_checked_at ? new Date(a.last_checked_at).getTime() : 0;
      const bt = b.last_checked_at ? new Date(b.last_checked_at).getTime() : 0;
      return bt - at;
    });
    return list;
  }

  function monitorEvents() {
    const q = (state.monitorEventQuery || '').trim().toLowerCase();
    let list = [...(state.events || [])];
    if (q) {
      list = list.filter(e => [e.title, e.creator_name, e.reason, e.error, ...(e.matched_keywords || [])]
        .filter(Boolean).join(' ').toLowerCase().includes(q));
    }
    const f = state.monitorEventFilter || 'all';
    if (f !== 'all') list = list.filter(e => e.match_status === f);
    return list;
  }

  function updateMonitorEventTable() {
    const table = $('#event-table');
    if (!table) return;
    const list = monitorEvents();
    table.innerHTML = eventTable(list, list.length ? '' : '没有符合条件的监控记录', list.length ? '' : '换个关键词或状态筛选试试。');
    const count = $('#event-count');
    if (count) count.textContent = `显示 ${list.length} / ${(state.events || []).length} 条`;
    bindEventActions();
  }

  function renderMonitorView() {
    const creators = state.creators || [];
    const events = state.events || [];
    const activeCreators = creators.filter(c => c.enabled).length;
    const pausedCreators = creators.length - activeCreators;
    const errorCreators = creators.filter(c => c.last_status === 'failed' || c.last_error).length;
    const full = creators.length >= 50;
    const matched = events.filter(e => e.match_status === 'matched').length;
    const failed = events.filter(e => e.match_status === 'failed').length;
    const notMatched = events.filter(e => e.match_status === 'not_matched').length;
    const baseline = events.filter(e => e.match_status === 'baseline').length;
    const totalFound = events.filter(e => e.match_status !== 'baseline').length;
    const visibleCreators = monitorCreators();
    const visibleEvents = monitorEvents();
    const updated = state.monitorUpdatedAt
      ? new Date(state.monitorUpdatedAt).toLocaleTimeString('zh-CN', { hour: '2-digit', minute: '2-digit', second: '2-digit' })
      : '—';
    const creatorFilter = state.monitorCreatorFilter || 'all';
    const eventFilter = state.monitorEventFilter || 'all';
    const creatorFilters = [['all', '全部', creators.length], ['enabled', '启用', activeCreators], ['paused', '暂停', pausedCreators], ['error', '异常', errorCreators]];
    const eventFilters = [['all', '全部', events.length], ['matched', '命中', matched], ['not_matched', '未命中', notMatched], ['failed', '失败', failed], ['baseline', '基线', baseline]];
    const focusedId = document.activeElement && document.activeElement.id;
    const focusPos = document.activeElement && typeof document.activeElement.selectionStart === 'number' ? document.activeElement.selectionStart : null;
    const scrollY = window.scrollY;

    view.innerHTML = `
      <div class="page-head monitor-head">
        <div>
          <p class="page-desc">为每个创作者设置关键词和独立归档文件夹。新视频先真实观看，再判断是否命中关键词。最多同时监控 50 名博主。</p>
          <div class="monitor-live"><span class="live-dot"></span>自动刷新 30 秒 · 更新于 ${esc(updated)}</div>
        </div>
        <div class="page-actions">
          <button class="btn ghost" id="monitor-refresh">${icon('refresh')} 刷新</button>
          <button class="btn accent" id="add-creator" ${full ? 'disabled title="监控名额已满，请先删除一个"' : ''}>${icon('plus')} 添加监控</button>
        </div>
      </div>
      <div class="monitor-summary monitor-summary-5">
        ${msum('监控中', `${activeCreators} / 50`, 'monitor')}
        ${msum('已暂停', pausedCreators, 'clock')}
        ${msum('关键词命中', matched, 'spark')}
        ${msum('未成功分析', failed, 'alert')}
        ${msum('累计发现', totalFound, 'eye')}
      </div>
      <div class="monitor-section-head">
        <div>
          <div class="card-title"><span class="cn">创作者监控</span></div>
          <div class="card-sub">${visibleCreators.length} / ${creators.length} 位 · 异常 ${errorCreators} 位</div>
        </div>
        <div class="monitor-tools">
          <div class="search-box">${icon('search')}<input id="monitor-creator-search" value="${attr(state.monitorQuery || '')}" placeholder="搜索名称、文件夹或关键词…"></div>
          <select class="select-input" id="monitor-sort" title="排序方式">
            <option value="recent" ${state.monitorSort !== 'hits' && state.monitorSort !== 'name' ? 'selected' : ''}>最近检查</option>
            <option value="hits" ${state.monitorSort === 'hits' ? 'selected' : ''}>命中最多</option>
            <option value="name" ${state.monitorSort === 'name' ? 'selected' : ''}>按名称</option>
          </select>
        </div>
      </div>
      <div class="filter-row monitor-filter-row" id="creator-filters">
        ${creatorFilters.map(([key, label, count]) => `<button class="filter-pill ${creatorFilter === key ? 'active' : ''}" data-creator-filter="${key}">${label} ${count}</button>`).join('')}
        ${(state.monitorQuery || state.monitorCreatorFilter !== 'all') ? `<button class="btn ghost small" id="monitor-reset-creators">清除筛选</button>` : ''}
      </div>
      ${visibleCreators.length
        ? `<div class="creator-grid">${visibleCreators.map(creatorCard).join('')}</div>`
        : `<div class="empty monitor-empty">${icon('monitor')}<h4>${creators.length ? '没有符合条件的创作者' : '还没有监控创作者'}</h4><p>${creators.length ? '换个关键词或筛选条件。' : '粘贴一个主页链接，设置关键词和独立文件夹。'}</p><div class="mt18">${creators.length ? `<button class="btn" id="monitor-reset-creators-empty">清除筛选</button>` : `<button class="btn accent" id="add-creator-empty">${icon('plus')} 添加第一个创作者</button>`}</div></div>`}
      <div class="card monitor-table-card">
        <div class="card-head monitor-events-head">
          <div><div class="card-title"><span class="cn">监控动态</span></div><div class="card-sub">按视频发布时间排序 · 去重记录 · 发布链接 · 命中依据</div></div>
          <div class="monitor-tools">
            <div class="search-box">${icon('search')}<input id="monitor-event-search" value="${attr(state.monitorEventQuery || '')}" placeholder="搜索视频、博主、关键词…"></div>
            <a class="btn ghost small" href="/api/events/export.csv">${icon('download')} CSV</a>
          </div>
        </div>
        <div class="filter-row monitor-event-filters" id="event-filters">
          ${eventFilters.map(([key, label, count]) => `<button class="filter-pill ${eventFilter === key ? 'active' : ''}" data-event-filter="${key}">${label} ${count}</button>`).join('')}
        </div>
        <div class="monitor-result-line"><span id="event-count">显示 ${visibleEvents.length} / ${events.length} 条</span><span>失败记录可单独重试</span></div>
        <div id="event-table">${eventTable(visibleEvents, visibleEvents.length ? '' : '没有符合条件的监控记录', visibleEvents.length ? '' : '换个关键词或状态筛选试试。')}</div>
      </div>`;

    $('#add-creator')?.addEventListener('click', () => openCreatorModal());
    $('#add-creator-empty')?.addEventListener('click', () => openCreatorModal());
    $('#monitor-refresh')?.addEventListener('click', async (e) => {
      const btn = e.currentTarget;
      btn.disabled = true;
      btn.innerHTML = `${spinner()} 刷新中`;
      try { await refreshMonitorData(true); toast('监控数据已刷新', 'success'); }
      catch (err) { toast(err.message, 'error'); }
      finally { btn.disabled = false; btn.innerHTML = `${icon('refresh')} 刷新`; }
    });
    $('#monitor-creator-search')?.addEventListener('input', (e) => {
      state.monitorQuery = e.target.value;
      renderMonitorView();
    });
    $('#monitor-event-search')?.addEventListener('input', (e) => {
      state.monitorEventQuery = e.target.value;
      updateMonitorEventTable();
    });
    $('#monitor-sort')?.addEventListener('change', (e) => {
      state.monitorSort = e.target.value;
      renderMonitorView();
    });
    $$('[data-creator-filter]', view).forEach(btn => btn.addEventListener('click', () => {
      state.monitorCreatorFilter = btn.dataset.creatorFilter;
      renderMonitorView();
    }));
    $$('[data-event-filter]', view).forEach(btn => btn.addEventListener('click', () => {
      state.monitorEventFilter = btn.dataset.eventFilter;
      $$('[data-event-filter]', view).forEach(b => b.classList.toggle('active', b === btn));
      updateMonitorEventTable();
    }));
    const resetCreators = () => {
      state.monitorQuery = '';
      state.monitorCreatorFilter = 'all';
      renderMonitorView();
    };
    $('#monitor-reset-creators')?.addEventListener('click', resetCreators);
    $('#monitor-reset-creators-empty')?.addEventListener('click', resetCreators);
    $$('[data-check-creator]', view).forEach(btn => btn.addEventListener('click', async (e) => {
      e.stopPropagation();
      const id = btn.dataset.checkCreator;
      btn.disabled = true; btn.innerHTML = `${spinner()} 检查中`;
      try {
        const result = await api(`/api/creators/${id}/check`, { method: 'POST' });
        toast('已开始检查更新', 'success');
        showJobModal(result.job.id);
      } catch (err) { toast(err.message, 'error'); btn.disabled = false; btn.innerHTML = `${icon('refresh')} 立即检查`; }
    }));
    $$('[data-toggle-creator]', view).forEach(btn => btn.addEventListener('click', async (e) => {
      e.stopPropagation();
      const c = creators.find(x => x.id === btn.dataset.toggleCreator);
      if (!c) return;
      try {
        await api(`/api/creators/${c.id}`, { method: 'PATCH', body: { enabled: !c.enabled } });
        toast(c.enabled ? '已暂停监控' : '已恢复监控', 'success');
        await refreshMonitorData();
      } catch (err) { toast(err.message, 'error'); }
    }));
    $$('[data-open-folder]', view).forEach(btn => btn.addEventListener('click', async (e) => {
      e.stopPropagation();
      try { await api(`/api/creators/${btn.dataset.openFolder}/open-folder`, { method: 'POST' }); }
      catch (err) { toast(err.message, 'error'); }
    }));
    $$('[data-edit-creator]', view).forEach(btn => btn.addEventListener('click', (e) => {
      e.stopPropagation();
      const c = creators.find(x => x.id === btn.dataset.editCreator);
      if (c) openCreatorModal(c);
    }));
    $$('[data-delete-creator]', view).forEach(btn => btn.addEventListener('click', (e) => {
      e.stopPropagation();
      const c = creators.find(x => x.id === btn.dataset.deleteCreator);
      if (c) confirmDeleteCreator(c);
    }));
    $$('[data-download-creator]', view).forEach(btn => btn.addEventListener('click', (e) => {
      e.stopPropagation();
      window.location.href = `/api/creators/${btn.dataset.downloadCreator}/download`;
    }));
    $$('.creator-card', view).forEach(card => card.addEventListener('click', (e) => {
      if (e.target.closest('button')) return;
      const c = creators.find(x => x.id === card.dataset.creatorCard);
      if (c) openCreatorDetail(c);
    }));
    bindEventActions();

    if (focusedId) {
      const el = document.getElementById(focusedId);
      if (el) {
        el.focus();
        if (el.setSelectionRange && el.value) {
          const pos = focusPos === null ? el.value.length : Math.min(focusPos, el.value.length);
          try { el.setSelectionRange(pos, pos); } catch (_) {}
        }
      }
    }
    window.scrollTo(0, scrollY);
  }

  function msum(label, value, iconName) {
    const shown = typeof value === 'number' ? fmtNum(value) : esc(String(value));
    return `<div class="msum"><div><b>${shown}</b><span>${esc(label)}</span></div><div class="icon">${icon(iconName)}</div></div>`;
  }

  function creatorCard(c) {
    const st = monitorCreatorStatus(c);
    const total = c.events_total || 0;
    const rate = total ? Math.min(100, Math.round((c.events_matched || 0) / total * 100)) : 0;
    const badgeCls = st.cls === 'green' ? 'green' : st.cls === 'red' ? 'red' : 'outline';
    return `<div class="card creator-card ${c.enabled ? '' : 'disabled'}" data-creator-card="${attr(c.id)}">
      <div class="creator-head">
        <div class="avatar ${c.platform === 'xiaohongshu' ? 'xhs' : c.platform === 'douyin' ? 'dy' : ''}"><span>${esc((c.name || '?').slice(0, 1))}</span>${c.avatar ? `<img src="${attr(c.avatar)}" loading="lazy" referrerpolicy="no-referrer" alt="" onerror="this.remove()">` : ''}</div>
        <div style="flex:1;min-width:0">
          <div class="flex between center gap8"><div class="creator-name truncate">${esc(c.name)}</div><button class="switch ${c.enabled ? 'on' : ''}" data-toggle-creator="${attr(c.id)}" title="${c.enabled ? '暂停' : '启用'}"></button></div>
          <div class="creator-meta">${platformBadge(c.platform)}<span class="badge outline">每 ${c.interval_minutes} 分钟</span><span class="badge ${badgeCls}">${st.label}</span></div>
        </div>
      </div>
      <div class="creator-folder">${icon('folder')}<span class="truncate">${esc(c.folder_name)}</span><span style="margin-left:auto">${c.archive_exists ? '已归档' : '待归档'}</span></div>
      <div class="keywords">${c.keywords.length ? c.keywords.slice(0, 5).map(k => `<span class="keyword">${esc(k)}</span>`).join('') : `<span class="tiny muted">未设置关键词 · 分析全部新视频</span>`}${c.keywords.length > 5 ? `<span class="keyword">+${c.keywords.length - 5}</span>` : ''}</div>
      <div class="creator-rate">
        <div class="flex between center"><span>关键词命中率</span><b>${rate}%</b></div>
        <div class="creator-progress"><i style="width:${rate}%"></i></div>
      </div>
      <div class="creator-stats"><span>命中 ${c.events_matched} / ${c.events_total}</span><span>${c.enabled ? (c.next_check_at ? `下次 ${untilTime(c.next_check_at)}` : '等待排期') : '已暂停'}</span></div>
      ${c.last_error ? `<div class="alert-inline" style="font-size:9px">${esc(c.last_error.slice(0, 110))}</div>` : ''}
      <div class="creator-actions">
        <button class="btn small" data-check-creator="${attr(c.id)}" ${c.enabled ? '' : 'disabled'}>${icon('refresh')} 立即检查</button>
        <button class="icon-btn" data-open-folder="${attr(c.id)}" title="打开归档文件夹">${icon('folder')}</button>
        <button class="icon-btn" data-edit-creator="${attr(c.id)}" title="编辑">${icon('edit')}</button>
        <button class="icon-btn" data-delete-creator="${attr(c.id)}" title="移除监控">${icon('trash')}</button>
      </div>
    </div>`;
  }

  function eventTable(events, emptyTitle = '', emptyText = '') {
    if (!events.length) {
      const title = emptyTitle || '还没有监控记录';
      const text = emptyText || '创作者更新后，这里会出现去重后的检查结果。';
      return `<div class="empty" style="margin:16px">${icon('monitor')}<h4>${esc(title)}</h4><p>${esc(text)}</p></div>`;
    }
    return `<div class="table-wrap"><table class="data"><thead><tr><th>状态</th><th>视频</th><th>创作者</th><th>发布时间</th><th>检测时间</th><th>关键词依据</th><th></th></tr></thead><tbody>
      ${events.map(e => `<tr class="${e.match_status === 'failed' ? 'event-failed' : ''}" data-event="${attr(e.id)}">
        <td>${statusBadge(e.match_status, e.match_label)}</td>
        <td><div class="table-title"><b>${esc(e.title)}</b><span>${esc(e.reason || e.error || `ID ${e.platform_video_id}`)}</span></div></td>
        <td><div class="table-title"><b>${esc(e.creator_name)}</b><span>${esc(e.platform_label)}</span></div></td>
        <td class="nowrap">${esc(e.published_label || '—')}</td>
        <td class="nowrap">${esc(e.detected_label || '—')}</td>
        <td>${e.matched_keywords?.length ? `<div class="keywords" style="margin:0">${e.matched_keywords.slice(0, 3).map(k => `<span class="keyword">${esc(k)}</span>`).join('')}</div>` : `<span class="tiny muted">—</span>`}</td>
        <td>${eventActions(e)}</td>
      </tr>`).join('')}
    </tbody></table></div>`;
  }

  function eventActions(e) {
    if (e.video_db_id) return `<div class="table-actions"><button class="icon-btn" data-open-video="${attr(e.video_db_id)}" title="查看报告">${icon('file')}</button>${e.url ? `<a class="icon-btn" href="${safeUrl(e.url)}" target="_blank" rel="noreferrer" title="打开原视频">${icon('external')}</a>` : ''}</div>`;
    if (['failed', 'not_matched'].includes(e.match_status)) return `<div class="table-actions"><button class="icon-btn" data-retry-event="${attr(e.id)}" title="重试">${icon('refresh')}</button></div>`;
    return `<div class="table-actions">${e.url ? `<a class="icon-btn" href="${safeUrl(e.url)}" target="_blank" rel="noreferrer">${icon('external')}</a>` : ''}</div>`;
  }

  function bindEventActions() {
    $$('[data-open-video]', view).forEach(btn => btn.addEventListener('click', (e) => { e.stopPropagation(); openVideoDrawer(btn.dataset.openVideo); }));
    $$('[data-retry-event]', view).forEach(btn => btn.addEventListener('click', async (e) => {
      e.stopPropagation();
      btn.disabled = true; btn.innerHTML = spinner();
      try { const res = await api(`/api/events/${btn.dataset.retryEvent}/retry`, { method: 'POST' }); toast('已重新排队', 'success'); showJobModal(res.job.id); }
      catch (err) { toast(err.message, 'error'); btn.disabled = false; btn.innerHTML = icon('refresh'); }
    }));
  }

  async function refreshMonitorData(force = false) {
    try {
      const [creatorData, eventData] = await Promise.all([api('/api/creators'), api('/api/events?limit=200')]);
      state.creators = creatorData.creators;
      state.events = eventData.events;
      state.monitorUpdatedAt = Date.now();
      if (state.page === 'monitor') {
        const activeId = document.activeElement && document.activeElement.id;
        if (!force && (activeId === 'monitor-creator-search' || activeId === 'monitor-event-search')) return;
        renderMonitorView();
      }
    } catch (err) {
      if (force) throw err;
    }
  }

  function creatorFields(c = {}) {
    return `
      <div class="form-row"><label>创作者主页链接</label><textarea class="textarea" id="c-url" rows="2" placeholder="https://www.xiaohongshu.com/user/profile/… 或 https://www.douyin.com/user/…">${esc(c.profile_url || '')}</textarea><div class="detect-box" id="c-detect">${c.platform ? `${platformBadge(c.platform)}<span class="tiny muted">已识别主页</span>` : '<span class="tiny muted">粘贴后自动识别</span>'}</div></div>
      <div class="two-fields">
        <div class="form-row"><label>显示名称</label><input class="text-input" id="c-name" value="${attr(c.name || '')}" placeholder="留空则自动获取"></div>
        <div class="form-row"><label>归档文件夹</label><input class="text-input" id="c-folder" value="${attr(c.folder_name || '')}" placeholder="默认使用创作者名"></div>
      </div>
      <div class="form-row"><label>监控关键词 <span class="hint">用逗号分隔；留空则分析全部新视频</span></label><input class="text-input" id="c-keywords" value="${attr((c.keywords || []).join('，'))}" placeholder="例如：护肤，抗老，成分"></div>
      <div class="two-fields">
        <div class="form-row"><label>检查间隔</label><select class="select-input" id="c-interval">
          ${[10, 30, 60, 180, 360, 720, 1440].map(v => `<option value="${v}" ${Number(c.interval_minutes || 60) === v ? 'selected' : ''}>${v < 60 ? `每 ${v} 分钟` : v === 60 ? '每小时' : v === 1440 ? '每天' : `每 ${v / 60} 小时`}</option>`).join('')}
        </select></div>
        <div class="form-row"><label>关键词匹配范围</label><select class="select-input" id="c-scope">
          <option value="content" ${(c.match_scope || 'content') === 'content' ? 'selected' : ''}>只匹配真实内容（口播 + 画面文字）</option>
          <option value="all" ${c.match_scope === 'all' ? 'selected' : ''}>内容 + 标题简介</option>
        </select></div>
      </div>
      <div class="form-row"><label>自定义分析要求（可选）</label><textarea class="textarea" id="c-custom" rows="2" placeholder="例如：重点提炼产品成分与适用人群">${esc(c.custom_prompt || '')}</textarea></div>
      ${c.id ? '' : `<label class="checkbox-row"><input type="checkbox" id="c-scan"> 把添加前已存在的作品也纳入首次分析（默认只建立基线，不消耗分析时间）</label>`}`;
  }

  function openCreatorModal(c = null) {
    if (!c && (state.creators || []).length >= 50) {
      toast('监控上限为 50 名博主，请先删除一个再添加。', 'error');
      return;
    }
    const isEdit = !!c;
    openModal({
      title: isEdit ? '编辑监控' : '添加监控创作者',
      subtitle: isEdit ? '关键词、文件夹和监控设置均独立保存' : '先建立现有作品基线，之后的新视频才会触发关键词分析',
      body: creatorFields(c || {}),
      footer: `<button class="btn" data-cancel>取消</button><button class="btn accent" id="save-creator">${isEdit ? '保存修改' : '开始监控'}</button>`,
      onMount: (root) => {
        let timer = null;
        const urlEl = root.querySelector('#c-url');
        urlEl?.addEventListener('input', () => {
          clearTimeout(timer);
          timer = setTimeout(async () => {
            const val = urlEl.value.trim();
            if (!val) return;
            const box = root.querySelector('#c-detect');
            box.innerHTML = `${spinner()} <span class="tiny muted">识别中…</span>`;
            try {
              const d = await api('/api/detect', { method: 'POST', body: { url: val } });
              box.innerHTML = d.platform === 'unknown' ? `<span class="badge red">未识别</span><span class="tiny">${esc(d.note)}</span>` : `${platformBadge(d.platform)}<span class="badge ${d.kind === 'profile' ? 'blue' : 'red'}">${esc(d.kind_label)}</span>${d.kind !== 'profile' ? '<span class="tiny" style="color:var(--red)">请使用创作者主页链接</span>' : ''}`;
            } catch (err) { box.innerHTML = `<span class="tiny" style="color:var(--red)">${esc(err.message)}</span>`; }
          }, 700);
        });
        root.querySelector('#save-creator')?.addEventListener('click', async () => {
          const btn = root.querySelector('#save-creator');
          const requirements = (state.meta?.requirements || []).map(r => r.key);
          const body = {
            profile_url: root.querySelector('#c-url').value.trim(),
            name: root.querySelector('#c-name').value.trim(),
            folder_name: root.querySelector('#c-folder').value.trim(),
            keywords: root.querySelector('#c-keywords').value.trim(),
            interval_minutes: Number(root.querySelector('#c-interval').value),
            requirements,
            custom_prompt: root.querySelector('#c-custom').value.trim(),
            match_scope: root.querySelector('#c-scope').value,
          };
          if (!body.profile_url) return toast('请填写创作者主页链接', 'error');
          btn.disabled = true; btn.innerHTML = `${spinner()} 保存中…`;
          try {
            let result;
            if (isEdit) result = await api(`/api/creators/${c.id}`, { method: 'PATCH', body });
            else { body.scan_existing = !!root.querySelector('#c-scan')?.checked; body.enabled = true; result = await api('/api/creators', { method: 'POST', body }); }
            closeModal();
            toast(isEdit ? '监控设置已更新' : '已加入监控，正在建立基线', 'success');
            await refreshMonitorData();
            if (!isEdit && result.job) showJobModal(result.job.id);
          } catch (err) { toast(err.message, 'error'); btn.disabled = false; btn.innerHTML = isEdit ? '保存修改' : '开始监控'; }
        });
      },
    });
  }

  function confirmDeleteCreator(c) {
    openModal({
      title: '移除监控',
      subtitle: `确定停止监控「${c.name}」吗？`,
      body: `<div class="truth-box">${icon('alert')}<div>只会移除监控设置与动态记录。<b>已归档的报告和文件夹会保留在磁盘上</b>，不会删除你的内容。</div></div>`,
      footer: `<button class="btn" data-cancel>取消</button><button class="btn danger" id="confirm-delete">移除监控</button>`,
      onMount: (root) => root.querySelector('#confirm-delete').addEventListener('click', async () => {
        try { await api(`/api/creators/${c.id}`, { method: 'DELETE' }); closeModal(); toast('已移除监控'); await refreshMonitorData(); }
        catch (err) { toast(err.message, 'error'); }
      }),
    });
  }

  function openCreatorDetail(c) {
    openModal({
      title: c.name,
      subtitle: `${c.platform_label} · 每 ${c.interval_minutes} 分钟检查 · ${c.keywords.length ? c.keywords.join('、') : '分析全部新视频'}`,
      body: `<div class="evidence-grid">
        ${evidenceCell('归档文件夹', c.folder_name)}
        ${evidenceCell('累计检查', `${c.check_count} 次`)}
        ${evidenceCell('命中 / 记录', `${c.events_matched} / ${c.events_total}`)}
        ${evidenceCell('下次检查', c.next_check_label)}
      </div>
      <div class="tiny muted" style="margin-bottom:10px">最近一次检查：${esc(c.last_checked_label)} ${c.last_status === 'failed' ? `<span class="badge red">失败</span>` : ''}</div>
      ${c.last_error ? `<div class="alert-inline">${esc(c.last_error)}</div>` : ''}
      <div class="req-grid">${c.keywords.map(k => `<span class="keyword">${esc(k)}</span>`).join('') || '<span class="tiny muted">未设置关键词</span>'}</div>`,
      footer: `<button class="btn" data-cancel>关闭</button><button class="btn" id="open-folder-modal">${icon('folder')} 打开文件夹</button><button class="btn accent" id="check-modal">${icon('refresh')} 立即检查</button>`,
      onMount: (root) => {
        root.querySelector('#open-folder-modal').addEventListener('click', async () => { try { await api(`/api/creators/${c.id}/open-folder`, { method: 'POST' }); } catch (err) { toast(err.message, 'error'); } });
        root.querySelector('#check-modal').addEventListener('click', async () => {
          closeModal();
          try { const res = await api(`/api/creators/${c.id}/check`, { method: 'POST' }); showJobModal(res.job.id); }
          catch (err) { toast(err.message, 'error'); }
        });
      },
    });
  }

  function evidenceCell(label, value) {
    return `<div class="evidence-cell"><span>${esc(label)}</span><b>${esc(value || '—')}</b></div>`;
  }

  /* ---------------- library ---------------- */

  async function renderLibrary() {
    const f = state.filters;
    const params = new URLSearchParams();
    if (f.q) params.set('q', f.q);
    if (f.platform) params.set('platform', f.platform);
    if (f.status) params.set('status', f.status);
    if (f.favorite) params.set('favorite', '1');
    if (f.category) params.set('category', f.category);
    if (f.folder_id) params.set('folder_id', f.folder_id);
    params.set('limit', f.limit);
    params.set('offset', f.offset);
    const [data, folderData] = await Promise.all([
      api(`/api/videos?${params.toString()}`),
      api('/api/folders'),
    ]);
    state.library = data;
    state.folders = folderData.folders || [];
    const activeLabels = [];
    if (f.q) activeLabels.push(`搜索“${f.q}”`);
    if (f.platform) activeLabels.push(f.platform === 'xiaohongshu' ? '小红书' : f.platform === 'douyin' ? '抖音' : f.platform);
    if (f.status) activeLabels.push({ analyzed: '已完成', failed: '未成功', no_match: '未命中' }[f.status] || f.status);
    if (f.favorite) activeLabels.push('只看收藏');
    if (f.category) activeLabels.push(`分类：${f.category}`);
    if (f.folder_id) activeLabels.push(`文件夹：${folderName(f.folder_id)}`);
    const filtersActive = activeLabels.length > 0;
    view.innerHTML = `
      <div class="page-head">
        <p class="page-desc">查看已完成的报告、观看凭证和转写。支持按平台、状态和标题筛选。</p>
        <div class="page-actions"><button class="btn accent" id="lib-new">${icon('plus')} 解析新链接</button></div>
      </div>
      <div class="folder-bar" id="folder-bar">
        <button class="folder-pill ${!f.folder_id ? 'active' : ''}" data-folder-id="">全部内容 <span>${data.total}</span></button>
        ${state.folders.map(folder => `<button class="folder-pill ${f.folder_id === folder.id ? 'active' : ''}" data-folder-id="${attr(folder.id)}">${icon('folder')} ${esc(folder.name)} ${(folder.category_tag && folder.category_tag !== folder.name) ? `<em>${esc(folder.category_tag)}</em>` : ''} <span>${folder.video_count}</span></button>`).join('')}
        <button class="folder-pill new-folder" id="new-folder">＋ 新建文件夹</button>
      </div>
      <div class="library-toolbar">
        <div class="flex between center gap8" style="margin-bottom:8px">
          <div class="search-box" style="flex:1">${icon('search')}<input id="lib-search" placeholder="搜索标题、作者或视频 ID…" value="${attr(f.q)}"></div>
          ${filtersActive ? `<button class="btn small" id="clear-filters">清除筛选</button>` : ''}
        </div>
        ${filtersActive ? `<div class="filter-summary">当前筛选：${esc(activeLabels.join(' · '))}</div>` : ''}
        <div class="filter-row" id="lib-filters">
          ${filterPill('platform', '', '全部平台')}${filterPill('platform', 'xiaohongshu', '小红书')}${filterPill('platform', 'douyin', '抖音')}
          <span style="width:8px"></span>
          ${filterPill('status', '', '全部状态')}${filterPill('status', 'analyzed', '已完成')}${filterPill('status', 'failed', '未成功')}${filterPill('status', 'no_match', '未命中')}
          <span style="width:8px"></span>
          ${filterPill('favorite', '1', '★ 收藏')}
        </div>
        <div class="filter-row category-row">
          <span class="filter-label">分类</span>
          ${filterPill('category', '', '全部')}${filterPill('category', '外贸', '外贸')}${filterPill('category', '微信小店', '微信小店')}${filterPill('category', '投流广告', '投流广告')}${filterPill('category', '认知', '认知')}${filterPill('category', 'AI', 'AI')}${filterPill('category', '未分类', '未分类')}
        </div>
      </div>
      ${data.items.length ? `<div class="video-grid">${data.items.map(videoCard).join('')}</div>` : `<div class="empty" style="margin-top:20px">${icon('library')}<h4>没有匹配的内容</h4><p>${filtersActive ? `当前筛选：${esc(activeLabels.join(' · '))}` : '换个筛选条件，或先解析一条视频。'}</p><div class="mt18 flex center gap8">${filtersActive ? `<button class="btn" id="clear-filters-empty">清除筛选</button>` : ''}<a class="btn accent" href="#/analyze">${icon('plus')} 开始解析</a></div></div>`}
      <div class="pager"><button class="btn small" id="prev-page" ${f.offset <= 0 ? 'disabled' : ''}>${icon('chevron')} 上一页</button><span>${data.total ? `${f.offset + 1}–${Math.min(f.offset + f.limit, data.total)} / ${data.total}` : '0 条'} · 共 ${data.total} 条</span><button class="btn small" id="next-page" ${f.offset + f.limit >= data.total ? 'disabled' : ''}>下一页 ${icon('chevron')}</button></div>`;

    $('#lib-new')?.addEventListener('click', () => { state.pendingUrl = ''; location.hash = '#/analyze'; });
    $$('#folder-bar [data-folder-id]').forEach(btn => btn.addEventListener('click', () => {
      f.folder_id = btn.dataset.folderId; f.offset = 0; renderLibrary();
    }));
    $('#new-folder')?.addEventListener('click', () => openFolderModal());
    const clearFilters = () => {
      Object.assign(f, { q: '', platform: '', status: '', favorite: '', category: '', folder_id: '', offset: 0 });
      renderLibrary();
    };
    $('#clear-filters')?.addEventListener('click', clearFilters);
    $('#clear-filters-empty')?.addEventListener('click', clearFilters);
    $$('[data-video-card]', view).forEach(card => card.addEventListener('click', (e) => {
      if (e.target.closest('.video-actions, .video-row-actions')) return;
      openVideoDrawer(card.dataset.videoCard);
    }));
    $$('[data-fav-video]', view).forEach(btn => btn.addEventListener('click', async (e) => {
      e.stopPropagation();
      const v = (state.library?.items || []).find(x => x.id === btn.dataset.favVideo);
      if (v) await toggleVideoFlag(v, 'favorite', !v.favorite, btn);
    }));
    $$('[data-pin-video]', view).forEach(btn => btn.addEventListener('click', async (e) => {
      e.stopPropagation();
      const v = (state.library?.items || []).find(x => x.id === btn.dataset.pinVideo);
      if (v) await toggleVideoFlag(v, 'pinned', !v.pinned, btn);
    }));
    $$('[data-del-video]', view).forEach(btn => btn.addEventListener('click', (e) => {
      e.stopPropagation();
      const v = (state.library?.items || []).find(x => x.id === btn.dataset.delVideo);
      if (v) confirmDeleteVideo(v);
    }));
    let searchTimer = null;
    $('#lib-search').addEventListener('input', (e) => {
      clearTimeout(searchTimer);
      searchTimer = setTimeout(() => { f.q = e.target.value.trim(); f.offset = 0; renderLibrary(); }, 350);
    });
    $$('.filter-row [data-filter-kind]', view).forEach(btn => btn.addEventListener('click', () => {
      const kind = btn.dataset.filterKind;
      const value = btn.dataset.filterValue;
      if (kind === 'favorite' && f.favorite === '1') {
        f.favorite = '';
      } else {
        f[kind] = value;
      }
      f.offset = 0; renderLibrary();
    }));
    $('#prev-page')?.addEventListener('click', () => { f.offset = Math.max(0, f.offset - f.limit); renderLibrary(); });
    $('#next-page')?.addEventListener('click', () => { f.offset += f.limit; renderLibrary(); });
  }

  function filterPill(kind, value, label) {
    const active = (state.filters[kind] || '') === value;
    return `<button class="filter-pill ${active ? 'active' : ''}" data-filter-kind="${kind}" data-filter-value="${value}">${esc(label)}</button>`;
  }

  async function toggleVideoFlag(video, field, value, button) {
    if (button) button.disabled = true;
    try {
      await api(`/api/videos/${video.id}`, { method: 'PATCH', body: { [field]: value } });
      toast(field === 'favorite' ? (value ? '已收藏' : '已取消收藏') : (value ? '已置顶' : '已取消置顶'), 'success');
      await renderLibrary();
    } catch (err) {
      toast(err.message, 'error');
      if (button) button.disabled = false;
    }
  }

  function confirmDeleteVideo(video) {
    openModal({
      title: '永久删除视频',
      subtitle: '删除后不能恢复，也不会再占用磁盘空间',
      body: `<div class="truth-box" style="background:#fef2f2;border-color:#fecaca;color:#991b1b">${icon('alert')}<div><b>将永久删除：</b>${esc(video.title)}<br>报告、关键帧、完整转写、归档文件夹和视频缓存都会从本机删除。</div></div>
        <div class="evidence-grid mt12">
          ${evidenceCell('视频时长', video.duration_label)}
          ${evidenceCell('媒体大小', video.file_size_label || '未知')}
          ${evidenceCell('平台', video.platform_label)}
          ${evidenceCell('状态', video.status_label)}
        </div>
        <div class="alert-inline">删除后无法恢复。监控记录会保留，但不再关联这条视频。</div>`,
      footer: `<button class="btn" data-cancel>取消</button><button class="btn danger" id="confirm-delete-video">永久删除</button>`,
      onMount: (root) => {
        root.querySelector('#confirm-delete-video').addEventListener('click', async () => {
          const btn = root.querySelector('#confirm-delete-video');
          btn.disabled = true; btn.textContent = '正在删除…';
          try {
            const result = await api(`/api/videos/${video.id}`, { method: 'DELETE' });
            closeModal();
            closeDrawer();
            toast(`已永久删除，释放 ${result.freed_label || '磁盘空间'}`, 'success');
            if (state.page === 'library') await renderLibrary();
          } catch (err) {
            toast(err.message, 'error');
            btn.disabled = false; btn.textContent = '永久删除';
          }
        });
      },
    });
  }

  function folderName(folderId) {
    return (state.folders || []).find(f => f.id === folderId)?.name || '未归档';
  }

  function openFolderModal() {
    const cats = state.meta?.video_categories || ['外贸','微信小店','投流广告','认知','AI','未分类'];
    openModal({
      title: '新建文件夹',
      subtitle: '可以给文件夹绑定一个分类标签，之后同类视频自动归到这里',
      body: `<div class="form-row"><label>文件夹名称</label><input class="text-input" id="folder-name-input" placeholder="例如：外贸客户开发"></div>
        <div class="form-row"><label>分类标签</label><select class="select-input" id="folder-category"><option value="">不绑定分类</option>${cats.filter(c => c !== '未分类').map(c => `<option value="${attr(c)}">${esc(c)}</option>`).join('')}</select></div>
        <label class="checkbox-row"><input type="checkbox" id="folder-default"> 设为该分类的自动归类文件夹</label>
        <div class="info-inline">绑定分类并勾选后，以后新分析出的同类视频会自动进入这个文件夹；已存在的同类视频也会移动过来。</div>`,
      footer: `<button class="btn" data-cancel>取消</button><button class="btn accent" id="create-folder">创建</button>`,
      onMount: (root) => {
        root.querySelector('#create-folder')?.addEventListener('click', async () => {
          const name = root.querySelector('#folder-name-input').value.trim();
          if (!name) return toast('请填写文件夹名称', 'error');
          const btn = root.querySelector('#create-folder');
          btn.disabled = true;
          try {
            await api('/api/folders', { method: 'POST', body: {
              name,
              category_tag: root.querySelector('#folder-category').value,
              make_default: root.querySelector('#folder-default').checked,
            }});
            closeModal(); toast('文件夹已创建', 'success'); await renderLibrary();
          } catch (err) {
            toast(err.message, 'error'); btn.disabled = false;
          }
        });
      },
    });
  }

  function videoCard(v) {
    return `<article class="video-card" data-video-card="${attr(v.id)}">
      <div class="video-cover">
        ${v.cover ? `<img src="${attr(v.cover)}" loading="lazy" alt="">` : `<div class="no-cover">${icon('image')}<span>无封面</span></div>`}
        <div class="top-left">${platformBadge(v.platform)}</div>
        <div class="top-right">${watchStamp(v)}</div>
        <div class="bottom"><span class="duration">${esc(v.duration_label)}</span><span>${esc(relTime(v.analyzed_at || v.created_at))}</span></div>
        <div class="video-actions"><a class="icon-btn" href="/api/videos/${attr(v.id)}/report?download=1" title="下载 Markdown" onclick="event.stopPropagation()">${icon('download')}</a></div>
      </div>
      <div class="video-info">
        <div class="video-title">${v.status !== 'analyzed' && v.canonical_url ? `<a class="video-source-link" href="${attr(v.canonical_url)}" target="_blank" rel="noreferrer" title="打开原视频">${esc(v.canonical_url)}</a>` : esc(v.title)}</div>
        <div class="video-by"><span class="truncate">${esc(v.author || '未知作者')}</span><span>${esc(v.status_label)}</span></div>
        <div class="video-keywords"><span class="badge category-badge">${esc(v.category || '未分类')}</span>${(v.folder_id && folderName(v.folder_id) !== (v.category || '未分类')) ? `<span class="badge folder-badge">${esc(folderName(v.folder_id))}</span>` : ''}${v.keyword_hits?.slice(0, 3).map(h => `<span class="keyword">${esc(h.keyword)}</span>`).join('') || ''}</div>
      </div>
      <div class="video-row-actions">
        <button class="icon-btn ${v.favorite ? 'active fav' : ''}" data-fav-video="${attr(v.id)}" title="${v.favorite ? '取消收藏' : '收藏'}">${icon('star')}</button>
        <button class="icon-btn ${v.pinned ? 'active pin' : ''}" data-pin-video="${attr(v.id)}" title="${v.pinned ? '取消置顶' : '置顶'}">${icon('pin')}</button>
        <button class="icon-btn danger" data-del-video="${attr(v.id)}" title="永久删除">${icon('trash')}</button>
      </div>
    </article>`;
  }

  /* ---------------- video drawer ---------------- */

  async function openVideoDrawer(videoId) {
    closeDrawer();
    let video;
    try {
      video = await api(`/api/videos/${videoId}`);
    } catch (err) {
      toast(`读取内容失败：${err.message}`, 'error');
      return;
    }
    state.drawerVideo = video;
    const overlay = document.createElement('div');
    overlay.className = 'overlay drawer-overlay';
    overlay.addEventListener('click', closeDrawer);
    const drawer = document.createElement('div');
    drawer.className = 'drawer';
    drawer.id = 'video-drawer';
    drawer.dataset.video = video.id;
    drawer.innerHTML = drawerHtml(video);
    modalRoot.append(overlay, drawer);
    bindDrawer(drawer, video);
    if (!video.has_report) {
      drawer.querySelector('[data-tab="evidence"]')?.click();
    }
  }

  function drawerHtml(v) {
    const a = v.analysis || {};
    const t = v.transcript || {};
    const evidence = v.watch_evidence || {};
    const reportHtml = mdToHtml(v.report_md || '', v.id);
    return `<div class="drawer-head">
      <div class="drawer-head-info">
        <div class="flex gap6 center" style="flex-wrap:wrap">${platformBadge(v.platform)}${statusBadge(v.status, v.status_label)}${v.watched ? `<span class="watch-stamp">${icon('eye')} 已真实观看</span>` : ''}</div>
        <h2>${esc(v.title)}</h2>
        <div class="drawer-meta"><span>${esc(v.author || '未知作者')}</span><span>·</span><span>${esc(v.published_label)}</span><span>·</span><span>${esc(v.duration_label)}</span><span>·</span><span>${esc(v.analyzed_label)}</span>${v.keyword_hits?.length ? `<span>·</span><span class="badge gold">命中 ${v.keyword_hits.length} 个关键词</span>` : ''}</div>
      </div>
      <button class="icon-btn drawer-close" data-drawer-close>${icon('close')}</button>
    </div>
    <div class="drawer-body">
      <div class="drawer-main">
        <div class="drawer-tabs">
          <button class="drawer-tab active" data-tab="report">结构化报告</button>
          <button class="drawer-tab" data-tab="evidence">观看凭证</button>
        </div>
        <div data-tab-panel="report">${reportHtml || `<div class="empty">${icon('file')}<h4>${v.status === 'no_match' ? '已观看，未命中关键词' : '暂无报告'}</h4><p>${esc(v.status === 'no_match' ? '这条视频已经真实观看，但没有命中监控关键词，因此没有生成报告。可以查看「观看凭证」核对转写与画面。' : (v.error || '该内容还没有完成分析。'))}</p></div>`}</div>
        <div data-tab-panel="evidence" class="hidden">${evidenceHtml(v)}</div>
        ${reportHtml ? `<div class="video-chat">
          <div class="video-chat-head">${icon('spark')} 针对这条视频问 DeepSeek</div>
          <div class="video-chat-log" id="video-chat-log"></div>
          <div class="video-chat-input"><input class="text-input" id="video-chat-question" placeholder="例如：这个视频的第一步具体怎么做？"><button class="btn accent small" id="video-chat-send">发送</button></div>
        </div>` : ''}
      </div>
      <aside class="drawer-side">
        <div class="side-block"><h4>观看证据</h4>
          <div class="evidence-cell" style="margin-bottom:7px"><span>观看判定</span><b style="color:${evidence.watched ? 'var(--green)' : 'var(--red)'}">${evidence.watched ? '已真实观看' : '未成功观看'}</b></div>
          <div class="evidence-cell" style="margin-bottom:7px"><span>媒体大小 / 时长</span><b>${esc(v.file_size_label || '—')} / ${esc(v.duration_label)}</b></div>
          <div class="evidence-cell"><span>抽帧 / 转写字数</span><b>${v.frames?.length || 0} 帧 / ${t.char_count || (t.text || '').length} 字</b></div>
          ${evidence.sha256 ? `<div class="tiny muted" style="margin-top:7px;word-break:break-all">SHA-256<br><span class="mono" style="font-size:8px">${esc(evidence.sha256)}</span></div>` : ''}
        </div>
        <div class="side-block"><h4>导出 / 操作</h4>
          <div class="side-actions">
            <button class="btn small ${v.favorite ? 'drawer-flag-on' : ''}" data-drawer-fav>${icon('star')} ${v.favorite ? '取消收藏' : '收藏'}</button>
            <button class="btn small ${v.pinned ? 'drawer-flag-on' : ''}" data-drawer-pin>${icon('pin')} ${v.pinned ? '取消置顶' : '置顶'}</button>
            <button class="btn small" data-copy-report>${icon('copy')} 复制报告 Markdown</button>
            <a class="btn small" href="/api/videos/${attr(v.id)}/report?download=1">${icon('download')} 下载 Markdown</a>
            <a class="btn small" href="/api/videos/${attr(v.id)}/report?format=docx">${icon('file')} 导出 Word</a>
            <a class="btn small" href="/api/videos/${attr(v.id)}/download">${icon('download')} 打包归档文件夹</a>
            <button class="btn small" data-reanalyze>${icon('refresh')} 重新分析</button>
            ${v.canonical_url ? `<a class="btn small" href="${safeUrl(v.canonical_url)}" target="_blank" rel="noreferrer">${icon('external')} 打开原视频</a>` : ''}
            <button class="btn small danger" data-drawer-del>${icon('trash')} 永久删除</button>
          </div>
        </div>
        <div class="side-block"><h4>内容分类</h4>
          <select class="select-input" id="drawer-category">${(state.meta?.video_categories || ['外贸','微信小店','投流广告','认知','AI','未分类']).map(cat => `<option value="${attr(cat)}" ${((v.category || '未分类') === cat) ? 'selected' : ''}>${esc(cat)}</option>`).join('')}</select>
        </div>
        <div class="side-block"><h4>文件夹</h4>
          <select class="select-input" id="drawer-folder"><option value="">未归档</option>${(state.folders || []).map(folder => `<option value="${attr(folder.id)}" ${v.folder_id === folder.id ? 'selected' : ''}>${esc(folder.name)}</option>`).join('')}</select>
        </div>
        <div class="side-block"><h4>关键词依据</h4>
          ${v.keyword_hits?.length ? v.keyword_hits.map(h => `<div class="side-keyword"><b>${esc(h.keyword)}</b><span>${h.count} 次 · ${esc((h.sources || []).join('/'))}</span></div>`).join('') : '<div class="tiny muted">未命中关键词或未设置。</div>'}
        </div>
        <div class="side-block"><h4>归档位置</h4><div class="tiny" style="word-break:break-all">${esc(v.archive_dir || '尚未归档')}</div></div>
        <div class="side-block"><h4>引擎</h4><div class="tiny muted">${esc(a.engine_label || a.engine || '—')}</div>${a.warning ? `<div class="alert-inline" style="font-size:9px">${esc(a.warning)}</div>` : ''}</div>
      </aside>
    </div>`;
  }

  function evidenceHtml(v) {
    const e = v.watch_evidence || {};
    const t = v.transcript || {};
    const frames = v.frames || [];
    const ocr = v.ocr || [];
    return `${v.video_url ? `<div class="player"><video controls preload="metadata" src="${attr(v.video_url)}"></video></div>` : `<div class="player-missing">${icon('video')} 本地视频缓存已清理；转写、关键帧和哈希仍保留。</div>`}
      <div class="evidence-grid">
        ${evidenceCell('下载文件大小', v.file_size_label || '—')}
        ${evidenceCell('视频时长', v.duration_label)}
        ${evidenceCell('语音模型', t.model || '—')}
        ${evidenceCell('视觉链路', e.visual_engine || '关键帧 + OCR')}
        ${evidenceCell('转写字数', `${t.char_count || (t.text || '').length} 字`)}
        ${evidenceCell('观看校验时间', fmtShort(e.verified_at))}
      </div>
      <div class="tiny muted" style="margin:0 0 8px">关键帧（点击查看大图）</div>
      <div class="frame-strip">${frames.map(f => `<a class="frame-thumb" href="${attr(f.url)}" target="_blank"><img src="${attr(f.url)}" loading="lazy" alt=""><span>${esc(f.time_label)}</span></a>`).join('') || '<span class="tiny muted">没有关键帧</span>'}</div>
      ${ocr.filter(o => o.text).length ? `<div class="tiny muted" style="margin:0 0 8px">画面文字 OCR</div><div style="margin-bottom:18px">${ocr.filter(o => o.text).map(o => `<div class="transcript-seg"><time>${esc(o.file.replace('frame_', '').replace('.jpg', ''))}</time><div>${esc(o.text)}</div></div>`).join('')}</div>` : ''}
      <div class="tiny muted" style="margin:0 0 8px">完整转写 · ${(t.segments || []).length} 段</div>
      <div>${(t.segments || []).map(s => `<div class="transcript-seg"><time>${esc(fmtSec(s.start))}</time><div>${esc(s.text)}</div></div>`).join('') || `<div class="empty" style="padding:25px">${icon('mic')}<h4>没有口播转写</h4><p>${esc(t.text || '该视频可能没有语音。')}</p></div>`}</div>`;
  }

  function fmtSec(sec) {
    sec = Math.max(0, Math.floor(Number(sec) || 0));
    return `${String(Math.floor(sec / 60)).padStart(2, '0')}:${String(sec % 60).padStart(2, '0')}`;
  }

  function bindDrawer(drawer, video) {
    drawer.querySelector('[data-drawer-close]')?.addEventListener('click', closeDrawer);
    $$('.drawer-tab', drawer).forEach(tab => tab.addEventListener('click', () => {
      $$('.drawer-tab', drawer).forEach(t => t.classList.remove('active'));
      tab.classList.add('active');
      $$('[data-tab-panel]', drawer).forEach(p => p.classList.toggle('hidden', p.dataset.tabPanel !== tab.dataset.tab));
    }));
    drawer.querySelector('[data-copy-report]')?.addEventListener('click', async () => {
      try { await navigator.clipboard.writeText(video.report_md || ''); toast('报告 Markdown 已复制', 'success'); }
      catch (_) { toast('复制失败，请选中报告文本手动复制', 'error'); }
    });
    drawer.querySelector('[data-reanalyze]')?.addEventListener('click', () => openReanalyzeModal(video));
    drawer.querySelector('[data-drawer-fav]')?.addEventListener('click', async (e) => {
      const btn = e.currentTarget; const value = !video.favorite;
      try {
        await api(`/api/videos/${video.id}`, { method: 'PATCH', body: { favorite: value } });
        video.favorite = value;
        btn.classList.toggle('drawer-flag-on', value);
        btn.innerHTML = `${icon('star')} ${value ? '取消收藏' : '收藏'}`;
        toast(value ? '已收藏' : '已取消收藏', 'success');
      } catch (err) { toast(err.message, 'error'); }
    });
    drawer.querySelector('[data-drawer-pin]')?.addEventListener('click', async (e) => {
      const btn = e.currentTarget; const value = !video.pinned;
      try {
        await api(`/api/videos/${video.id}`, { method: 'PATCH', body: { pinned: value } });
        video.pinned = value;
        btn.classList.toggle('drawer-flag-on', value);
        btn.innerHTML = `${icon('pin')} ${value ? '取消置顶' : '置顶'}`;
        toast(value ? '已置顶' : '已取消置顶', 'success');
      } catch (err) { toast(err.message, 'error'); }
    });
    drawer.querySelector('#drawer-category')?.addEventListener('change', async (e) => {
      const category = e.target.value;
      try {
        const updated = await api(`/api/videos/${video.id}`, { method: 'PATCH', body: { category } });
        video.category = category;
        video.folder_id = updated.folder_id || '';
        const folderSelect = drawer.querySelector('#drawer-folder');
        if (folderSelect) folderSelect.value = video.folder_id;
        toast(`已归入「${category}」`, 'success');
      } catch (err) {
        toast(err.message, 'error');
        e.target.value = video.category || '未分类';
      }
    });
    drawer.querySelector('#drawer-folder')?.addEventListener('change', async (e) => {
      const folderId = e.target.value;
      try {
        await api(`/api/videos/${video.id}`, { method: 'PATCH', body: { folder_id: folderId } });
        video.folder_id = folderId;
        toast(folderId ? `已移动到「${folderName(folderId)}」` : '已移出文件夹', 'success');
      } catch (err) {
        toast(err.message, 'error');
        e.target.value = video.folder_id || '';
      }
    });
    drawer.querySelector('[data-drawer-del]')?.addEventListener('click', () => confirmDeleteVideo(video));
    const chatLog = drawer.querySelector('#video-chat-log');
    const chatInput = drawer.querySelector('#video-chat-question');
    const sendChat = async () => {
      const question = (chatInput?.value || '').trim();
      if (!question) return;
      chatInput.value = '';
      chatLog.innerHTML += `<div class="chat-msg user">${esc(question)}</div>`;
      const thinking = document.createElement('div');
      thinking.className = 'chat-msg assistant';
      thinking.textContent = 'DeepSeek 正在思考…';
      chatLog.appendChild(thinking);
      chatLog.scrollTop = chatLog.scrollHeight;
      try {
        const r = await api(`/api/videos/${video.id}/chat`, { method: 'POST', body: { question } });
        thinking.textContent = r.answer || '没有返回内容';
      } catch (err) {
        thinking.textContent = err.message;
      }
      chatLog.scrollTop = chatLog.scrollHeight;
    };
    drawer.querySelector('#video-chat-send')?.addEventListener('click', sendChat);
    chatInput?.addEventListener('keydown', (e) => { if (e.key === 'Enter') sendChat(); });
  }

  function closeDrawer() {
    $('#video-drawer')?.remove();
    $$('.drawer-overlay').forEach(o => o.remove());
  }

  function openReanalyzeModal(video) {
    const reqs = state.meta?.requirements || [];
    const selected = new Set(video.requirements || reqs.map(r => r.key));
    openModal({
      title: '重新分析',
      subtitle: '将复用已下载媒体（如仍在缓存），重新执行转写、抽帧与分析',
      body: `<div class="form-row"><label>整理要求</label><div class="req-grid" id="re-reqs">${reqs.map(r => `<button type="button" class="req-chip ${selected.has(r.key) ? 'on' : ''}" data-req="${attr(r.key)}"><span class="tick">${icon('check')}</span>${esc(r.label)}</button>`).join('')}</div></div>
        <div class="form-row"><label>自定义要求</label><textarea class="textarea" id="re-custom" rows="3">${esc(video.custom_prompt || '')}</textarea></div>
        <div class="info-inline">会覆盖该视频原有报告；失败时不会保留虚假结果。</div>`,
      footer: `<button class="btn" data-cancel>取消</button><button class="btn accent" id="do-reanalyze">开始重新分析</button>`,
      onMount: (root) => {
        root.querySelector('#re-reqs').addEventListener('click', (e) => { const c = e.target.closest('[data-req]'); if (c) c.classList.toggle('on'); });
        root.querySelector('#do-reanalyze').addEventListener('click', async () => {
          const requirements = $$('.req-chip.on', root.querySelector('#re-reqs')).map(x => x.dataset.req);
          try {
            const res = await api(`/api/videos/${video.id}/reanalyze`, { method: 'POST', body: { requirements, custom_prompt: root.querySelector('#re-custom').value.trim() } });
            closeModal(); closeDrawer(); showJobModal(res.job.id);
          } catch (err) { toast(err.message, 'error'); }
        });
      },
    });
  }

  /* ---------------- markdown ---------------- */

  function mdToHtml(md, videoId) {
    if (!md) return '';
    const lines = String(md).replace(/\r\n/g, '\n').split('\n');
    let html = [], i = 0;
    const inline = (s) => {
      s = esc(s);
      s = s.replace(/!\[([^\]]*)\]\(([^)\s]+)\)/g, (m, alt, src) => {
        let url = src;
        if (/^frames\//.test(url)) url = `/api/videos/${encodeURIComponent(videoId)}/frame/${encodeURIComponent(url.replace(/^frames\//, ''))}`;
        if (!/^(https?:\/\/|\/)/.test(url)) return esc(alt);
        return `<img src="${attr(url)}" alt="${attr(alt)}" loading="lazy">`;
      });
      s = s.replace(/\[([^\]]+)\]\(([^)\s]+)\)/g, (m, text, url) => {
        if (!/^(https?:\/\/|\/)/.test(url)) return text;
        return `<a href="${attr(url)}" target="_blank" rel="noreferrer">${text}</a>`;
      });
      s = s.replace(/\*\*([^*]+)\*\*/g, '<strong>$1</strong>');
      s = s.replace(/`([^`]+)`/g, '<code>$1</code>');
      return s;
    };
    while (i < lines.length) {
      const raw = lines[i];
      const line = raw.trim();
      if (!line) { i++; continue; }
      if (/^```/.test(line)) {
        let code = []; i++;
        while (i < lines.length && !/^```/.test(lines[i].trim())) { code.push(lines[i]); i++; }
        i++; html.push(`<pre class="raw-json">${esc(code.join('\n'))}</pre>`); continue;
      }
      if (/^!\[[^\]]*\]\([^)]+\)$/.test(line)) { html.push(`<p>${inline(line)}</p>`); i++; continue; }
      if (/^#{1,4}\s/.test(line)) {
        const level = (line.match(/^#+/) || [''])[0].length;
        const text = line.replace(/^#+\s*/, '');
        html.push(`<h${level}>${inline(text)}</h${level}>`); i++; continue;
      }
      if (/^---+$/.test(line)) { html.push('<hr>'); i++; continue; }
      if (/^>\s?/.test(line)) {
        let block = [];
        while (i < lines.length && /^>\s?/.test(lines[i].trim())) { block.push(lines[i].trim().replace(/^>\s?/, '')); i++; }
        html.push(`<blockquote>${block.map(inline).join('<br>')}</blockquote>`); continue;
      }
      if (/^\|/.test(line) && i + 1 < lines.length && /^\|?[\s:\-|]+\|/.test(lines[i + 1].trim())) {
        const header = splitRow(line); i += 2; const rows = [];
        while (i < lines.length && /^\|/.test(lines[i].trim())) { rows.push(splitRow(lines[i])); i++; }
        html.push(`<div class="table-scroll"><table><thead><tr>${header.map(h => `<th>${inline(h)}</th>`).join('')}</tr></thead><tbody>${rows.map(r => `<tr>${r.map(c => `<td>${inline(c)}</td>`).join('')}</tr>`).join('')}</tbody></table></div>`); continue;
      }
      if (/^[-*]\s/.test(line)) {
        let items = [];
        while (i < lines.length && /^[-*]\s/.test(lines[i].trim())) { items.push(lines[i].trim().replace(/^[-*]\s/, '')); i++; }
        html.push(`<ul>${items.map(x => `<li>${inline(x)}</li>`).join('')}</ul>`); continue;
      }
      if (/^\d+\.\s/.test(line)) {
        let items = [];
        while (i < lines.length && /^\d+\.\s/.test(lines[i].trim())) { items.push(lines[i].trim().replace(/^\d+\.\s/, '')); i++; }
        html.push(`<ol>${items.map(x => `<li>${inline(x)}</li>`).join('')}</ol>`); continue;
      }
      if (i + 1 < lines.length && /^( {2,}|\t)/.test(lines[i + 1]) && /^\*\*/.test(line)) {
        // nested evidence line
      }
      html.push(`<p>${inline(line)}</p>`); i++;
    }
    return `<div class="markdown">${html.join('\n')}</div>`;
  }

  function splitRow(line) {
    return line.trim().replace(/^\|/, '').replace(/\|$/, '').split('|').map(s => s.trim());
  }

  /* ---------------- settings ---------------- */

  async function renderSettings() {
    const [settings, health] = await Promise.all([api('/api/settings'), refreshHealth()]);
    state.settings = settings;
    const v = settings.values || {};
    const meta = settings.meta || {};
    const models = meta.asr_models || [];
    const cookieStatus = health?.cookies || {};
    view.innerHTML = `
      <div class="page-head">
        <p class="page-desc">配置文本分析模型、语音转写和各平台登录。所有数据只保存在本机。</p>
        <div class="page-actions"><button class="btn" id="save-settings-top">${icon('check')} 保存设置</button><button class="btn" id="run-selftest">${icon('spark')} 运行自检</button></div>
      </div>
      <div class="settings-layout">
        <nav class="settings-nav">
          <a href="#s-ai">分析模型</a><a href="#s-asr">语音转写</a><a href="#s-platform">平台登录</a><a href="#s-monitor">监控默认值</a><a href="#s-storage">存储与自检</a>${state.meta?.account ? '<a href="#s-account">账户与登录</a>' : ''}<a href="#s-about">关于</a>
        </nav>
        <div class="settings-content" id="settings-content">
          <section class="card settings-card section-anchor" id="s-ai">
            <div class="settings-head"><div><h3>文本分析模型</h3><p>用于把真实转写与画面文字拆成观点、结构、卖点和你的自定义要求。推荐 DeepSeek，也兼容任何 OpenAI-compatible 接口。</p></div><span class="badge ${meta.llm_configured ? 'green' : 'gold'}">${meta.llm_configured ? '已配置' : '未配置 · 本地提取'}</span></div>
            <div class="settings-grid">
              <div class="field"><span>工作模式</span><select class="select-input" data-setting="analysis_mode">
                <option value="auto" ${v.analysis_mode === 'auto' ? 'selected' : ''}>自动（有 Key 用模型，否则本地提取）</option>
                <option value="llm" ${v.analysis_mode === 'llm' ? 'selected' : ''}>仅大模型</option>
                <option value="local" ${v.analysis_mode === 'local' ? 'selected' : ''}>仅本地原文提取</option>
              </select></div>
              <div class="field"><span>模型名称</span><input class="text-input" data-setting="llm_model" value="${attr(v.llm_model || '')}" placeholder="deepseek-chat"></div>
              <div class="field" style="grid-column:1/-1"><span>API Base URL</span><input class="text-input" data-setting="llm_base_url" value="${attr(v.llm_base_url || '')}" placeholder="https://api.deepseek.com/v1"></div>
              <div class="field" style="grid-column:1/-1"><span>API Key ${meta.has_llm_key ? '· 已保存，留空保持不变' : ''}</span><div class="field-row"><input class="text-input" type="password" data-secret="llm_api_key" placeholder="${meta.has_llm_key ? '••••••••（已保存）' : 'sk-…'}"><button class="btn small" id="clear-llm-key">清除</button></div></div>
              <div class="field"><span>温度</span><input class="text-input" type="number" step="0.1" min="0" max="1" data-setting="llm_temperature" value="${attr(v.llm_temperature ?? .2)}"></div>
              <div class="field"><span>超时（秒）</span><input class="text-input" type="number" min="30" max="600" data-setting="llm_timeout" value="${attr(v.llm_timeout || 180)}"></div>
            </div>
            <div class="inline-actions"><button class="btn" id="test-llm">${icon('spark')} 测试连接</button><span class="tiny muted" id="llm-test-result" style="align-self:center">${meta.llm_configured ? '已配置，可测试实际连通性' : '没有 Key 时会使用本地原文提取，不伪造观点'}</span></div>
            <div class="info-inline" style="margin-top:12px">如果没有配置模型，软件仍会真实转写和抽帧，但只会做「原文摘录与时间归类」，并明确标注。不会假装做了生成式归纳。</div>
          </section>

          <section class="card settings-card section-anchor" id="s-vision">
            <div class="settings-head"><div><h3>画面视觉理解</h3><p>可选。配置视觉模型后，会把真实关键帧发给模型描述人物、商品、场景和画面文字；否则只做 OCR + 关键帧留证。</p></div><span class="badge ${meta.vision_configured ? 'green' : 'outline'}">${meta.vision_configured ? '已配置' : '未配置'}</span></div>
            <div class="settings-grid">
              <div class="field"><span>启用视觉模型</span><select class="select-input" data-setting="vision_enabled"><option value="false" ${!v.vision_enabled ? 'selected' : ''}>关闭（OCR + 关键帧）</option><option value="true" ${v.vision_enabled ? 'selected' : ''}>开启</option></select></div>
              <div class="field"><span>视觉模型名称</span><input class="text-input" data-setting="vision_model" value="${attr(v.vision_model || '')}" placeholder="例如 qwen-vl-max"></div>
              <div class="field" style="grid-column:1/-1"><span>视觉 API Base URL</span><input class="text-input" data-setting="vision_base_url" value="${attr(v.vision_base_url || '')}" placeholder="https://…/v1"></div>
              <div class="field" style="grid-column:1/-1"><span>视觉 API Key ${meta.has_vision_key ? '· 已保存，留空保持不变' : ''}</span><input class="text-input" type="password" data-secret="vision_api_key" placeholder="${meta.has_vision_key ? '••••••••（已保存）' : 'sk-…'}"></div>
              <div class="field"><span>最多发送帧数</span><input class="text-input" type="number" min="2" max="12" data-setting="vision_max_frames" value="${attr(v.vision_max_frames || 6)}"></div>
            </div>
          </section>

          <section class="card settings-card section-anchor" id="s-asr">
            <div class="settings-head"><div><h3>本地语音转写</h3><p>用 faster-whisper 在本机听音轨。模型只在首次使用时下载，之后可离线工作。</p></div><span class="badge ${meta.asr_status?.ready ? 'green' : 'gold'}">${meta.asr_status?.ready ? '模型就绪' : '需要下载'}</span></div>
            <div class="settings-grid">
              <div class="field"><span>语音模型</span><select class="select-input" data-setting="asr_model">${models.map(m => `<option value="${attr(m.name)}" ${v.asr_model === m.name ? 'selected' : ''}>${esc(m.label)}${m.installed ? ' · 已下载' : ' · 未下载'}</option>`).join('')}</select></div>
              <div class="field"><span>计算设备</span><select class="select-input" data-setting="asr_device"><option value="cpu" ${v.asr_device === 'cpu' ? 'selected' : ''}>CPU</option><option value="cuda" ${v.asr_device === 'cuda' ? 'selected' : ''}>CUDA（如有 NVIDIA）</option></select></div>
              <div class="field"><span>计算精度</span><select class="select-input" data-setting="asr_compute_type"><option value="int8" ${v.asr_compute_type === 'int8' ? 'selected' : ''}>int8（推荐）</option><option value="float16" ${v.asr_compute_type === 'float16' ? 'selected' : ''}>float16</option><option value="float32" ${v.asr_compute_type === 'float32' ? 'selected' : ''}>float32</option></select></div>
              <div class="field"><span>语言</span><select class="select-input" data-setting="asr_language"><option value="zh" ${v.asr_language === 'zh' ? 'selected' : ''}>中文</option><option value="auto" ${v.asr_language === 'auto' ? 'selected' : ''}>自动检测</option><option value="en" ${v.asr_language === 'en' ? 'selected' : ''}>English</option></select></div>
              <div class="field"><span>每条视频最多抽帧</span><input class="text-input" type="number" min="3" max="16" data-setting="max_frames" value="${attr(v.max_frames || 10)}"></div>
              <div class="field" style="grid-column:1/-1"><span>专业术语 / 品牌名（提升识别准确率，用逗号分隔）</span><input class="text-input" data-setting="asr_hotwords" value="${attr(v.asr_hotwords || '')}" placeholder="例如：完播率，成分，早C晚A，玻尿酸"></div>
            </div>
            <div class="inline-actions"><span class="tiny muted">已下载：${meta.asr_status?.installed?.join('、') || '无'} · 模型目录 ${esc(meta.model_dir)}</span></div>
          </section>

          <section class="card settings-card section-anchor" id="s-platform">
            <div class="settings-head"><div><h3>平台登录</h3><p>小红书与抖音的部分内容要求登录或验证。点击打开登录窗口，扫码完成后 Cookie 会保存在本机。也可以手动导入 Cookie。</p></div><span class="badge outline">浏览器 · Edge</span></div>
            ${platformLoginBlock('xiaohongshu', '小红书', cookieStatus.xiaohongshu)}
            ${platformLoginBlock('douyin', '抖音', cookieStatus.douyin)}
            <div class="status-box mt12"><div class="status-line"><b>${icon('globe')} 浏览器检测</b><span>${health?.browser?.edge_found ? '已找到 Edge' : (health?.browser?.chrome_found ? '已找到 Chrome' : '未找到')} · 通道 ${esc(health?.browser?.channel || 'msedge')}</span></div><div class="tiny muted mt8" style="margin-top:6px">登录窗口由本机 Edge 打开；如果平台出现验证码，请在弹出的窗口中手动完成。完成后点击「测试访问」确认。</div>
              <div class="field" style="margin-top:10px;max-width:310px"><span>抓取浏览器模式</span><select class="select-input" data-setting="headless"><option value="true" ${v.headless ? 'selected' : ''}>无头模式（更快，默认）</option><option value="false" ${!v.headless ? 'selected' : ''}>有头模式（遇到风控时尝试）</option></select></div>
            </div>
          </section>

          <section class="card settings-card section-anchor" id="s-monitor">
            <div class="settings-head"><div><h3>监控与解析默认值</h3><p>只影响新建监控或未单独配置的创作者。每个创作者仍可独立设置关键词、文件夹、间隔和整理要求。</p></div></div>
            <div class="settings-grid">
              <div class="field"><span>主页默认分析条数</span><input class="text-input" type="number" min="1" max="30" data-setting="profile_default_limit" value="${attr(v.profile_default_limit || 10)}"></div>
              <div class="field"><span>监控最小间隔（分钟）</span><input class="text-input" type="number" min="10" max="1440" data-setting="monitor_min_interval" value="${attr(v.monitor_min_interval || 10)}"></div>
              <div class="field"><span>每次扫描主页作品数</span><input class="text-input" type="number" min="4" max="30" data-setting="monitor_scan_limit" value="${attr(v.monitor_scan_limit || 12)}"></div>
              <div class="field"><span>每次最多处理新视频</span><input class="text-input" type="number" min="1" max="20" data-setting="monitor_max_new_per_run" value="${attr(v.monitor_max_new_per_run || 6)}"></div>
              <div class="field"><span>默认关键词范围</span><select class="select-input" data-setting="match_scope"><option value="content" ${v.match_scope === 'content' ? 'selected' : ''}>只匹配真实内容（口播 + OCR）</option><option value="all" ${v.match_scope === 'all' ? 'selected' : ''}>内容 + 标题简介</option></select></div>
              <div class="field"><span>模型失败时回退</span><select class="select-input" data-setting="allow_local_fallback"><option value="true" ${v.allow_local_fallback ? 'selected' : ''}>回退到本地原文提取</option><option value="false" ${!v.allow_local_fallback ? 'selected' : ''}>直接标记失败</option></select></div>
            </div>
          </section>

          <section class="card settings-card section-anchor" id="s-storage">
            <div class="settings-head"><div><h3>存储与自检</h3><p>报告、关键帧、转写与视频缓存全部保存在本机。缓存视频超过保留天数后会被清理，但报告与观看凭证保留。</p></div></div>
            <div class="settings-grid">
              <div class="field"><span>视频缓存保留天数</span><input class="text-input" type="number" min="0" max="90" data-setting="keep_video_days" value="${attr(v.keep_video_days ?? 7)}"></div>
              <div class="field"><span>关闭窗口时</span><select class="select-input" data-setting="close_behavior"><option value="close" ${v.close_behavior !== 'minimize' ? 'selected' : ''}>关闭程序</option><option value="minimize" ${v.close_behavior === 'minimize' ? 'selected' : ''}>最小化到任务栏</option></select></div>
              <div class="field"><span>数据目录</span><input class="text-input" value="${attr(meta.data_dir || '')}" disabled></div>
            </div>
            <div class="selftest-box mt18">
              <div><b>真实链路自检</b><p>生成一条带中文口播的本地测试视频，实际执行转写、抽帧、OCR、分析与归档。用来验证软件不是「假装看过」。</p></div>
              <button class="btn accent" id="selftest-2">${icon('play')} 运行自检</button>
            </div>
            <div class="inline-actions"><span class="tiny muted">归档目录：${esc(meta.archive_dir || '')}</span></div>
          </section>

          ${state.meta?.account ? `<section class="card settings-card section-anchor" id="s-account">
            <div class="settings-head"><div><h3>账户与登录</h3><p>当前账户：${esc(state.meta.account.name)}。首次登录后默认保持 7 天免登录。</p></div><span class="badge green">已登录</span></div>
            <div class="inline-actions">
              <button class="btn danger" id="logout-account">退出登录</button>
              <a class="btn" href="${attr(state.meta.account.hub_url)}/?switch=1">切换账户</a>
            </div>
            <div class="info-inline" style="margin-top:12px">退出登录后，这个账户的报告、Cookie 和文件仍保留在本机；下次需要重新输入密码。</div>
          </section>` : ''}

          <section class="card settings-card section-anchor" id="s-about">
            <div class="settings-head"><div><h3>关于观析</h3><p>双平台视频内容工作台 · 本地优先。</p></div><span class="badge dark">v${esc(state.meta?.version || '1.0.0')}</span></div>
            <div class="tiny" style="color:var(--muted);line-height:1.9">
              支持小红书 / 抖音的创作者主页与单条视频链接；自动识别类型，真实下载媒体，提取音轨转写并抽取关键帧。监控按创作者独立保存关键词、更新记录和归档文件夹，自动去重。<br><br>
              请只分析你有权访问的内容，并遵守平台服务条款。平台登录失效、风控或网络受限时，软件会明确标记失败，不会生成虚假报告。
            </div>
          </section>
          <div class="save-bar"><span id="save-hint">修改后点击保存；密钥仅存本机</span><div class="flex gap8"><button class="btn" id="save-settings">${icon('check')} 保存设置</button></div></div>
        </div>
      </div>`;

    bindSettings();
  }

  function platformLoginBlock(key, label, st) {
    const has = st?.count > 0;
    const login = st?.has_login;
    return `<div class="platform-login">
      <div class="platform-login-head">
        <b>${platformBadge(key)} ${label} <span class="badge ${login ? 'gold' : 'outline'}">${login ? '有会话 Cookie' : has ? '有 Cookie' : '未配置'}</span></b>
        <span class="tiny muted">${st?.count || 0} 条 Cookie</span>
      </div>
      <p>${login ? '会话已保存。若内容仍提示登录，可重新打开窗口或用「测试访问」检查风控。' : '公开页面也可能触发登录或验证。建议先扫码登录一次。'}</p>
      <div class="inline-actions" style="margin-top:0">
        <button class="btn small" data-login="${key}">${icon('globe')} 打开登录窗口</button>
        <button class="btn small" data-test-platform="${key}">${icon('shield')} 测试访问</button>
        <button class="btn small" data-import-cookie="${key}">${icon('download')} 从浏览器导入</button>
        ${has ? `<button class="btn small danger" data-clear-cookie="${key}">${icon('trash')} 清除</button>` : ''}
      </div>
      <details class="cookie-details"><summary>手动粘贴 Cookie / cookies.txt</summary>
        <textarea class="textarea" id="cookie-text-${key}" placeholder="支持 name=value; name2=value2、Netscape cookies.txt 或 JSON 导出。"></textarea>
        <div class="inline-actions"><button class="btn small" data-save-cookie="${key}">保存 Cookie</button></div>
      </details>
      <div class="tiny muted mt8" id="login-state-${key}">${browserStateText(key)}</div>
    </div>`;
  }

  function browserStateText(key) {
    const st = state.health?.browser?.state;
    if (!st || st.platform !== key || st.status === 'idle') return '';
    return `登录窗口：${st.status} · ${esc(st.message || '')}`;
  }

  function bindSettings() {
    const content = $('#settings-content');
    content.querySelectorAll('[data-setting="vision_enabled"], [data-setting="allow_local_fallback"]').forEach(sel => {
      const val = sel.value === 'true';
      sel.dataset.bool = 'true';
    });
    $('#save-settings')?.addEventListener('click', saveSettings);
    $('#save-settings-top')?.addEventListener('click', saveSettings);
    $('#logout-account')?.addEventListener('click', () => {
      if (!confirm('退出当前账户登录？报告和文件不会删除，下次需要重新输入密码。')) return;
      const url = state.meta?.account?.logout_url;
      if (url) location.href = url;
    });
    $('#test-llm')?.addEventListener('click', async () => {
      const btn = $('#test-llm'); const out = $('#llm-test-result');
      btn.disabled = true; btn.innerHTML = `${spinner()} 测试中…`;
      try { const r = await api('/api/settings/test-llm', { method: 'POST' }); out.textContent = r.ok ? `连接正常 · ${r.model} · ${r.latency}s` : r.error; toast(r.ok ? '模型连接正常' : r.error, r.ok ? 'success' : 'error'); }
      catch (err) { out.textContent = err.message; toast(err.message, 'error'); }
      btn.disabled = false; btn.innerHTML = `${icon('spark')} 测试连接`;
    });
    $('#clear-llm-key')?.addEventListener('click', async () => {
      try { await api('/api/settings', { method: 'POST', body: { values: { llm_api_key: '' } } }); toast('已清除分析模型 Key', 'success'); renderSettings(); }
      catch (err) { toast(err.message, 'error'); }
    });
    $$('[data-login]', content).forEach(btn => btn.addEventListener('click', async () => {
      const key = btn.dataset.login;
      btn.disabled = true; btn.innerHTML = `${spinner()} 打开中…`;
      try {
        const r = await api('/api/platform/login', { method: 'POST', body: { platform: key } });
        toast('登录窗口已打开，请完成扫码/验证', 'success');
        pollLogin(key);
      } catch (err) { toast(err.message, 'error'); }
      btn.disabled = false; btn.innerHTML = `${icon('globe')} 打开登录窗口`;
    }));
    $$('[data-test-platform]', content).forEach(btn => btn.addEventListener('click', async () => {
      const key = btn.dataset.testPlatform;
      btn.disabled = true; btn.innerHTML = `${spinner()} 测试中`;
      try { const r = await api('/api/platform/test', { method: 'POST', body: { platform: key } }); toast(r.message || (r.ok ? '访问正常' : '访问失败'), r.ok ? 'success' : 'error'); await refreshHealth(); }
      catch (err) { toast(err.message, 'error'); }
      btn.disabled = false; btn.innerHTML = `${icon('shield')} 测试访问`;
    }));
    $$('[data-import-cookie]', content).forEach(btn => btn.addEventListener('click', async () => {
      const key = btn.dataset.importCookie;
      btn.disabled = true; btn.innerHTML = `${spinner()} 导入中`;
      try { const r = await api('/api/platform/import-browser', { method: 'POST', body: { platform: key } }); toast(`已从 ${r.browser} 导入 ${r.count} 条 Cookie`, 'success'); await refreshHealth(); renderSettings(); }
      catch (err) { toast(err.message, 'error'); }
      btn.disabled = false; btn.innerHTML = `${icon('download')} 从浏览器导入`;
    }));
    $$('[data-clear-cookie]', content).forEach(btn => btn.addEventListener('click', async () => {
      const key = btn.dataset.clearCookie;
      if (!confirm(`清除 ${key === 'xiaohongshu' ? '小红书' : '抖音'} 的本地 Cookie？`)) return;
      try { await api(`/api/platform/cookies/${key}`, { method: 'DELETE' }); toast('已清除 Cookie'); await refreshHealth(); renderSettings(); }
      catch (err) { toast(err.message, 'error'); }
    }));
    $$('[data-save-cookie]', content).forEach(btn => btn.addEventListener('click', async () => {
      const key = btn.dataset.saveCookie;
      const text = $(`#cookie-text-${key}`).value.trim();
      if (!text) return toast('先粘贴 Cookie 内容', 'error');
      btn.disabled = true; btn.innerHTML = `${spinner()} 保存中`;
      try { const r = await api('/api/platform/cookies', { method: 'POST', body: { platform: key, cookie_text: text } }); toast(r.message, 'success'); await refreshHealth(); renderSettings(); }
      catch (err) { toast(err.message, 'error'); btn.disabled = false; btn.innerHTML = '保存 Cookie'; }
    }));
    $('#run-selftest')?.addEventListener('click', runSelftest);
    $('#selftest-2')?.addEventListener('click', runSelftest);
  }

  async function runSelftest() {
    try {
      const r = await api('/api/selftest', { method: 'POST' });
      toast('自检已开始：生成真实视频并完整分析', 'success');
      showJobModal(r.job.id);
    } catch (err) { toast(err.message, 'error'); }
  }

  async function saveSettings() {
    const values = {};
    $$('[data-setting]', $('#settings-content')).forEach(el => {
      let val = el.value;
      if (el.dataset.bool === 'true') val = val === 'true';
      if (el.tagName === 'SELECT' && (val === 'true' || val === 'false')) val = val === 'true';
      values[el.dataset.setting] = val;
    });
    $$('[data-secret]', $('#settings-content')).forEach(el => {
      if (el.value.trim()) values[el.dataset.secret] = el.value.trim();
    });
    const btn = $('#save-settings');
    btn.disabled = true; btn.innerHTML = `${spinner()} 保存中`;
    try {
      const r = await api('/api/settings', { method: 'POST', body: { values } });
      toast('设置已保存', 'success');
      state.settings = await api('/api/settings');
      await refreshHealth();
      $('#save-hint').textContent = '已保存 · 配置只在本机生效';
    } catch (err) { toast(err.message, 'error'); }
    btn.disabled = false; btn.innerHTML = `${icon('check')} 保存设置`;
  }

  function pollLogin(platform) {
    const target = $(`#login-state-${platform}`);
    let count = 0;
    if (state.loginPoll) clearInterval(state.loginPoll);
    state.loginPoll = setInterval(async () => {
      count++;
      try {
        const r = await api('/api/browser/status');
        const st = r.login || {};
        if (target) target.textContent = `登录窗口：${st.status || 'idle'} · ${st.message || ''}`;
        if (['success', 'closed', 'timeout', 'error'].includes(st.status) || count > 180) {
          clearInterval(state.loginPoll); state.loginPoll = null;
          if (st.status === 'success') {
            toast('登录成功，Cookie 已保存', 'success');
            await refreshHealth();
            if (state.page === 'settings') renderSettings();
          }
        }
      } catch (_) {
        if (count > 5) { clearInterval(state.loginPoll); state.loginPoll = null; }
      }
    }, 2000);
  }

  /* ---------------- modal ---------------- */

  function openModal({ title, subtitle = '', body = '', footer = '', onMount = null, large = false }) {
    closeModal();
    const overlay = document.createElement('div');
    overlay.className = 'overlay modal-overlay';
    overlay.addEventListener('click', closeModal);
    const modal = document.createElement('div');
    modal.className = `modal ${large ? 'large' : ''}`;
    modal.innerHTML = `<div class="modal-head"><div><h3>${esc(title)}</h3>${subtitle ? `<p>${esc(subtitle)}</p>` : ''}</div><button class="icon-btn" data-close>${icon('close')}</button></div><div class="modal-body">${body}</div>${footer ? `<div class="modal-foot">${footer}</div>` : ''}`;
    modalRoot.append(overlay, modal);
    modal.querySelector('[data-close]')?.addEventListener('click', closeModal);
    modal.querySelector('[data-cancel]')?.addEventListener('click', closeModal);
    onMount?.(modal);
    setTimeout(() => modal.querySelector('input, textarea, select')?.focus(), 80);
  }

  function closeModal() {
    if (state.jobModalTimer) { clearTimeout(state.jobModalTimer); state.jobModalTimer = null; }
    $$('.modal').forEach(m => m.remove());
    $$('.modal-overlay').forEach(o => o.remove());
  }

  /* ---------------- boot ---------------- */

  async function boot() {
    try {
      const [meta] = await Promise.all([api('/api/meta')]);
      state.meta = meta;
      await refreshHealth();
    } catch (err) {
      console.error(err);
    }
    if (!window.location.hash) history.replaceState(null, '', '#/dashboard');
    await route();
    setInterval(() => {
      if (state.page === 'dashboard' || state.page === 'monitor') refreshHealth();
    }, 30000);
  }

  boot();
})();
