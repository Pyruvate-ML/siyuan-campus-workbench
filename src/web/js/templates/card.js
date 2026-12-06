/* 卡片、空状态、进度条（界面设计 §7）。 */

import { el, icon, setVar } from '../core/dom.js';

export function card(options) {
  const { title = '', trailing = null, body = [], footer = null, onClick = null } = options;
  const node = el(onClick ? 'button' : 'div', {
    className: 'card',
    type: onClick ? 'button' : undefined,
    onClick: onClick || undefined,
  });
  const header = el('div', { className: 'card__header' }, [el('h2', { className: 'card__title', text: title })]);
  if (trailing) header.appendChild(trailing);
  node.appendChild(header);
  node.appendChild(el('div', { className: 'card__body' }, body));
  if (footer) node.appendChild(el('div', { className: 'card__footer' }, [footer]));
  return node;
}

export function progressBar(rate) {
  const track = el('div', { className: 'progress' });
  const fill = el('div', { className: 'progress__fill' });
  setVar(fill, '--progress', `${Math.round((rate || 0) * 100)}%`);
  track.appendChild(fill);
  return track;
}

export function emptyState(options) {
  const { iconName = 'assignment', text = '', action = null } = options;
  const node = el('div', { className: 'empty' }, [icon(iconName), el('span', { text })]);
  if (action) node.appendChild(action);
  return node;
}

export function emptyText(text) {
  return el('div', { className: 'card__meta', text });
}

/* 卡片主数值：值在前、口径标签在后，避免把「2 / 4」埋进一行小字里 */
export function stat(value, label) {
  return el('div', { className: 'stat' }, [
    el('span', { className: 'stat__value', text: String(value) }),
    el('span', { className: 'stat__label', text: label }),
  ]);
}

export function metaText(text) {
  return el('span', { className: 'card__meta', text });
}
