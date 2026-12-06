/* 应用入口：装配页面、路由守卫与定时刷新（界面设计 §9）。 */

import { mount } from './core/dom.js';
import { onChange, current, navigate } from './core/router.js';
import { rerender, setRenderer } from './core/render.js';
import { cache } from './core/cache.js';
import { loadAccess, loadBootstrap, state, watchRenewal } from './core/store.js';
import { initSky } from './core/scene.js';
import * as assignments from './pages/assignments.js';
import * as workbench from './pages/workbench.js';
import * as floor from './pages/floor.js';
import * as login from './pages/login.js';
import * as pair from './pages/pair.js';
import * as periods from './pages/periods.js';
import * as seats from './pages/seats.js';
import * as settings from './pages/settings.js';
import * as timetablePage from './pages/timetable.js';

const PAGES = {
  workbench,
  assignments,
  seats,
  floor,
  timetable: timetablePage,
  login,
  settings,
  periods,
  pair,
};

const PUBLIC_ROUTES = ['login', 'pair'];
const root = document.getElementById('root');
let activeRoute = { name: 'assignments', params: {} };

function readCache() {
  return cache.read();
}

async function injectSprite() {
  try {
    const response = await fetch('icons/sprite.svg');
    const markup = await response.text();
    const holder = document.createElement('div');
    holder.setAttribute('aria-hidden', 'true');
    holder.innerHTML = markup;
    document.body.insertBefore(holder, root);
  } catch (error) {
    /* 图标缺失不阻断页面 */
  }
}

function guard(route) {
  if (['login', 'pair', 'periods'].includes(route.name)) return { name: 'settings', params: {} };
  const access = state.access;
  if (!access) return route;
  if (!access.isLocal && !access.paired) return { name: 'pair', params: {} };
  if (access.isLocal && access.session === 'none' && !PUBLIC_ROUTES.includes(route.name)) {
    return { name: 'login', params: {} };
  }
  // 作息编辑只在本机开放（界面设计 §9），其他来源退回设置页
  if (route.name === 'periods' && !access.isLocal) {
    return { name: 'settings', params: {} };
  }
  return route;
}

async function renderRoute() {
  const route = guard(current());
  activeRoute = route;
  const page = PAGES[route.name] || PAGES.assignments;
  if (route.name === 'floor' && route.params.floorId) {
    await page.ensure(route.params.floorId);
  }
  // 课表 → 作业页联动（REQ-025）：把目标课程交给作业页在渲染时套用筛选
  if (route.name === 'assignments' && route.params.course) {
    state.pendingCourse = route.params.course;
  }
  if (page.enter) page.enter(route.params);
  setRenderer(() => mount(root, page.render(route.params)));
  rerender();
  window.scrollTo(0, 0);
  // 后端在自动重登时不会立刻有新数据，页面要保持「正在自动登录」并跟到结束
  watchRenewal();
}

async function boot() {
  await injectSprite();
  const cached = readCache();
  if (cached) {
    state.data = cached;
    state.fetchedAt = Date.now();
  }
  state.loading = true;
  await renderRoute(); // 首屏先用缓存或占位骨架绘制（G5）

  try {
    const access = await loadAccess();
    if (access.paired && access.session !== 'none') {
      await loadBootstrap({ useCache: false });
    }
  } catch (error) {
    /* 首屏读取失败时仍渲染空状态，状态条会显示失败原因 */
  } finally {
    state.loading = false;
  }
  await renderRoute();
  onChange(() => {
    renderRoute();
  });

  window.setInterval(() => {
    if (['assignments', 'workbench'].includes(activeRoute.name)) rerender();
  }, 30000);

  if (!window.location.hash) {
    navigate('/workbench');
  }
}

/* 场景层在首屏渲染前就位：资源选择、开关与降级不依赖任何业务数据 */
initSky();
const layoutBreakpoint = getComputedStyle(document.documentElement).getPropertyValue('--sky-mobile-max').trim();
matchMedia(`(min-width: ${layoutBreakpoint})`).addEventListener('change', () => rerender());
boot();
