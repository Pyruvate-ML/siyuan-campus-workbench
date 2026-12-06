/* 列表行模板（界面设计 §7）：三列网格，首行对齐由 CSS 统一保证，
 * 长标题、缺失说明、不同 trailing 均不得改变 leading / trailing 位置。 */

import { el } from '../core/dom.js';

export function listRow(options) {
  const { leading = null, title = '', meta = null, trailing = null, muted = false, onClick = null } = options;
  const tag = onClick ? 'button' : 'div';
  const row = el(tag, {
    className: `row${muted ? ' row--muted' : ''}`,
    type: onClick ? 'button' : undefined,
    onClick: onClick || undefined,
  });
  row.appendChild(el('div', { className: 'row__leading' }, [leading]));
  const main = el('div', { className: 'row__main' }, [el('span', { className: 'row__title', text: title })]);
  if (meta) main.appendChild(el('span', { className: 'row__meta', text: meta }));
  row.appendChild(main);
  row.appendChild(el('div', { className: 'row__trailing' }, trailing ? [trailing] : []));
  return row;
}

export function list(rows) {
  return el('div', { className: 'list' }, rows);
}

export function skeletonRows(count = 4) {
  const rows = [];
  for (let index = 0; index < count; index += 1) {
    rows.push(el('div', { className: 'skeleton__row' }));
  }
  return el('div', { className: 'skeleton' }, rows);
}
