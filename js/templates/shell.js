/* 页面 Shell 模板（界面设计 §6）：所有页面必须经由它生成，页面不得自建外层布局。 */

import { el, icon, append } from '../core/dom.js';
import { copy } from '../core/copy.js';
import { navigate } from '../core/router.js';

const NAV = [
  { name: 'workbench', path: '/workbench', icon: 'home', label: '工作台' },
  { name: 'timetable', path: '/timetable', icon: 'book', label: '课程' },
  { name: 'seats', path: '/seats', icon: 'seat', label: copy.nav.seats },
  { name: 'assignments', path: '/assignments', icon: 'assignment', label: copy.nav.assignments },
  { name: 'settings', path: '/settings', icon: 'settings', label: copy.nav.settings },
];

function navItem(item, active) {
  const node = el(
    'button',
    {
      className: 'nav__item',
      type: 'button',
      title: item.label,
      'aria-label': item.label,
      onClick: () => navigate(item.path),
    },
    [icon(item.icon), el('span', { text: item.label })]
  );
  if (active) node.setAttribute('aria-current', 'page');
  return node;
}

/* 侧栏字标：只做身份标识，不承载任何功能说明（前端硬性规范 ②）。
 * 移动端底部四栏由 CSS 隐藏，不占栅格列。 */
function brandNode() {
  return el('a', { className: 'campus-brand', href: '#/workbench', 'aria-label': '西安交通大学 · 学习工作台' }, [
    el('img', { src: 'assets/campus/brand/xjtu-logo-official.png', alt: '西安交通大学', width: '176', height: '48' }),
  ]);
}

export function shell(options) {
  const {
    statusBar = null,
    title = '',
    back = null,
    onBack = null,
    actions = [],
    toolbar = null,
    content = [],
    activeNav = '',
    withNav = true,
  } = options;

  const headerMain = el('div', { className: 'header__main' });
  if (back) {
    headerMain.appendChild(
      el(
        'button',
        {
          className: 'button button--icon button--sm',
          type: 'button',
          'aria-label': copy.common.back,
          onClick: onBack,
        },
        [icon('chevron-left')]
      )
    );
  }
  headerMain.appendChild(el('h1', { className: 'header__title', text: title }));

  const header = el('header', { className: 'header' }, [
    headerMain,
    el('div', { className: 'header__actions' }, actions),
  ]);

  const shellNode = el('div', { className: 'shell' }, [header]);
  if (toolbar) shellNode.appendChild(toolbar);
  shellNode.appendChild(el('main', { className: 'content' }, content));

  const sync = statusBar ? el('details', { className: 'campus-sync' }, [
    el('summary', { 'aria-label': '查看数据同步状态' }, [icon('refresh', 'sm'), el('span', { text: '同步状态' })]), statusBar,
  ]) : null;
  const brandbar = el('div', { className: 'brandbar' }, [brandNode(),
    el('div', { className: 'brandbar__tools' }, [el('span', { className: 'badge', text: '演示数据' }), sync, withNav ? iconButton('user', '账户与设置', () => navigate('/settings')) : null]),
  ]);
  const decoration = el('div', { className: 'campus-decoration', 'aria-hidden': 'true' },
    ['tower', 'gate', 'ginkgo', 'silhouette', 'dust'].map((name) => el('span', { className: `campus-art campus-art--${name}` })));
  const root = el('div', { className: `app app--${activeNav || 'public'}` }, [decoration, brandbar, shellNode]);
  if (!withNav) root.classList.add('app--public');
  if (withNav) {
    const nav = el(
      'nav',
      { className: 'nav', 'aria-label': copy.common.navLabel },
      NAV.map((item) => navItem(item, item.name === activeNav))
    );
    root.insertBefore(nav, shellNode);
  }
  return root;
}

export function sectionTitle(title, hint) {
  const node = el('div', { className: 'section-title' }, [el('span', { text: title })]);
  if (hint) node.appendChild(el('span', { className: 'section-hint', text: hint }));
  return node;
}

export function stack(children) {
  return el('div', { className: 'stack' }, children);
}

export function iconButton(name, label, onClick, variant = '') {
  return el(
    'button',
    {
      className: `button button--icon button--sm${variant ? ` ${variant}` : ''}`,
      type: 'button',
      'aria-label': label,
      title: label,
      onClick,
    },
    [icon(name)]
  );
}

/* 刷新按钮：请求进行中禁用并标记 aria-busy，避免「点了没反应」（ISS-DS-123）。 */
export function refreshButton(label, onClick, busy = false) {
  const node = iconButton('refresh', busy ? copy.common.refreshing : label, onClick);
  if (busy) {
    node.disabled = true;
    node.setAttribute('aria-busy', 'true');
  }
  return node;
}

export { append };
