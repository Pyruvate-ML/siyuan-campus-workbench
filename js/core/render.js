/* 渲染入口：由 main.js 注册当前页面渲染器，页面内交互只需调用 rerender()。 */

let renderer = null;
let preserveScroll = false;

export function setRenderer(fn) {
  renderer = fn;
  preserveScroll = false;
}

export function rerender() {
  if (!renderer) return;
  // 同页更新会替换整个 Shell，保留框内滚动；切换路由时从顶部开始。
  const previous = preserveScroll ? document.querySelector('.shell') : null;
  const scrollTop = previous?.scrollTop || 0;
  renderer();
  const current = document.querySelector('.shell');
  if (current) current.scrollTop = scrollTop;
  preserveScroll = true;
}
