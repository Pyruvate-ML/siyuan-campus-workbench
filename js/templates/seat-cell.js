/* 座位格与座位网格（界面设计 §7，REQ-018：颜色与图标双编码）。 */

import { el, icon } from '../core/dom.js';

const STATUS_ICON = {
  available: 'check',
  occupied: 'minus',
  unknown: 'question',
};

export function seatCell(seat) {
  const node = el('div', {
    className: `seat seat--${seat.status}`,
    title: seat.number,
  });
  node.appendChild(icon(STATUS_ICON[seat.status] || 'question', 'sm'));
  node.appendChild(el('span', { text: seat.number }));
  return node;
}

export function seatGrid(seats) {
  return el('div', { className: 'seat-grid' }, seats.map(seatCell));
}
