/* 徽标与指标块（界面设计 §7）。 */

import { el, icon } from '../core/dom.js';

export function badge(text, variant = '', iconName = '') {
  const node = el('span', { className: `badge${variant ? ` badge--${variant}` : ''}` });
  if (iconName) node.appendChild(icon(iconName, 'sm'));
  node.appendChild(el('span', { text }));
  return node;
}

export function metricRow(items) {
  return el(
    'div',
    { className: 'metric-row' },
    items.map((item) => {
      const classes = ['metric'];
      if (item.variant) classes.push(`metric--${item.variant}`);
      const node = el('button', {
        className: classes.join(' '),
        type: 'button',
        onClick: item.onClick,
      });
      if (item.pressed) node.setAttribute('aria-pressed', 'true');
      if (item.iconName) node.appendChild(el('span', { className: 'metric__icon' }, [icon(item.iconName)]));
      node.appendChild(el('span', { className: 'metric__value', text: String(item.value) }));
      node.appendChild(el('span', { className: 'metric__label', text: item.label }));
      return node;
    })
  );
}
