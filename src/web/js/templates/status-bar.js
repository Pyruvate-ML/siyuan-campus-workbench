/* 状态条单元（界面设计 §7：颜色与图标双编码，名称与时间单行省略）。 */

import { el, icon } from '../core/dom.js';
import { copy } from '../core/copy.js';
import { relativeMinutes } from '../core/format.js';

const STATE_ICON = {
  ok: 'check',
  stale: 'clock',
  partial: 'clock',
  failed: 'alert',
  needs_login: 'lock',
  captcha: 'alert',
  never: 'question',
};

export function statusChip(source, serverTime, renewing = false) {
  // 正在自动重登时，把这一源的标签换成「重登中」：避免状态条写着「需登录」
  // 而右上角写着「正在自动登录」，两处说法打架（ISS-DS-124）
  const stateName = renewing ? 'stale' : source.state || 'never';
  const label = renewing
    ? copy.sourceState.renewing
    : copy.sourceState[stateName] || copy.sourceState.never;
  const minutes = relativeMinutes(source.capturedAt, serverTime);
  const parts = [
    el('span', { text: copy.source[source.id] || source.id }),
    el('span', { text: label }),
  ];
  if (typeof minutes === 'number') {
    parts.push(el('span', { text: minutes === 0 ? copy.common.justNow : `${minutes}${copy.common.min}` }));
  }
  const node = el('div', { className: `status-chip status-chip--${stateName}` }, [
    icon(STATE_ICON[stateName] || 'question', 'sm'),
    el('span', { className: 'status-chip__text' }, parts),
  ]);
  if (source.message) node.title = source.message;
  return node;
}

export function statusBar(data, options = {}) {
  const bar = el('div', { className: 'statusbar' });
  const renewal = (data.session && data.session.renewal) || null;
  const renewingSource = renewal && renewal.state === 'running' ? renewal.source : null;
  (data.sources || []).forEach((source) =>
    bar.appendChild(statusChip(source, data.serverTime, source.id === renewingSource))
  );
  if (data.mode === 'demo' && !options.hideDemo) {
    bar.appendChild(el('span', { className: 'badge badge--warn demo-badge', text: copy.common.demo }));
  }
  return bar;
}
