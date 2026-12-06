/* 前端状态仓库：只保存展示所需状态与用户筛选，不做业务判定（KD-02）。 */

import { api } from './api.js';
import { cache } from './cache.js';
import { rerender } from './render.js';

export const state = {
  access: null,
  data: null,
  fetchedAt: 0,
  week: null,
  weekOffset: 0,
  pendingCourse: null,
  selectedSlot: null,
  filters: {
    assign: { status: 'all', course: 'all' },
    floor: { area: 'all', status: 'all', query: '' },
  },
  loading: false,
  error: null,
  // 手动刷新的进行态：按钮据此禁用，避免「点了没反应」的错觉（ISS-DS-123）
  refreshing: false,
  // 从某页跳到登录页时记下的返回路径，登录成功后回到原页面
  loginNext: null,
};

const listeners = new Set();

export function subscribe(listener) {
  listeners.add(listener);
  return () => listeners.delete(listener);
}

export function emit() {
  listeners.forEach((listener) => listener(state));
}

export function elapsedSeconds() {
  if (!state.fetchedAt) return 0;
  return (Date.now() - state.fetchedAt) / 1000;
}

export async function loadAccess() {
  state.access = await api.access();
  return state.access;
}

export async function loadBootstrap(options = {}) {
  const { useCache = true } = options;
  if (useCache && !state.data) {
    const cached = cache.read();
    if (cached) {
      state.data = cached;
      state.fetchedAt = Date.now();
      emit();
    }
  }
  state.loading = true;
  emit();
  try {
    const data = await api.bootstrap();
    state.data = data;
    state.fetchedAt = Date.now();
    state.error = null;
    cache.write(data);
  } finally {
    state.loading = false;
    emit();
  }
  return state.data;
}

const POLL_INTERVAL = 2000;
const POLL_LIMIT = 90; // 3 分钟：自动重登要驱动一次真实浏览器登录，比普通采集慢

/* 会话过期后后端会自动重登（ISS-DS-124），这段时间里「采集没在跑」不等于「没事了」，
 * 若只看 running 会立刻结束轮询，界面停在旧快照上。 */
function renewalRunning(status) {
  const renewal = (status.session && status.session.renewal) || null;
  return Boolean(renewal && renewal.state === 'running');
}

export async function refresh(sources) {
  // 刷新中再点一次不叠加请求：按钮会显示禁用态，这里再兜一层
  if (state.refreshing) return state.data;
  state.refreshing = true;
  emit();
  try {
    await api.sync(sources);
    for (let attempt = 0; attempt < POLL_LIMIT; attempt += 1) {
      const status = await api.status();
      state.data = { ...(state.data || {}), ...status };
      emit();
      const busy = status.sources.some((source) => source.running) || renewalRunning(status);
      if (!busy) break;
      await sleep(POLL_INTERVAL);
    }
  } finally {
    state.refreshing = false;
    emit();
  }
  return loadBootstrap({ useCache: false });
}

/* 跟随一次进行中的自动重登：只轮询状态，结束后重新取一次数据。
 * 由 main.js 在每次渲染后调用，重复调用共享同一个定时器。 */
let renewalTimer = null;

export function watchRenewal() {
  const renewal = ((state.data && state.data.session) || {}).renewal || null;
  if (!renewal || renewal.state !== 'running') {
    if (renewalTimer) {
      window.clearInterval(renewalTimer);
      renewalTimer = null;
    }
    return;
  }
  if (renewalTimer) return;
  renewalTimer = window.setInterval(async () => {
    try {
      const status = await api.status();
      state.data = { ...(state.data || {}), ...status };
      emit();
      rerender();
      if (renewalRunning(status)) return;
      window.clearInterval(renewalTimer);
      renewalTimer = null;
      await loadBootstrap({ useCache: false });
      rerender();
    } catch (error) {
      window.clearInterval(renewalTimer);
      renewalTimer = null;
    }
  }, POLL_INTERVAL);
}

function sleep(ms) {
  return new Promise((resolve) => {
    setTimeout(resolve, ms);
  });
}
