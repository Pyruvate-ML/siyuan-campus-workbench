/* 工具栏控件：分段标签、下拉、检索（界面设计 §7）。 */

import { el, icon } from '../core/dom.js';

export function segmented(items, value, onSelect) {
  const wrap = el('div', { className: 'segmented', role: 'tablist' });
  items.forEach((item) => {
    const node = el('button', {
      className: 'seg',
      type: 'button',
      role: 'tab',
      onClick: () => onSelect(item.value),
    });
    if (item.value === value) node.setAttribute('aria-selected', 'true');
    node.appendChild(el('span', { text: item.label }));
    wrap.appendChild(node);
  });
  return wrap;
}

export function selectInput(options, value, onChange, label = '') {
  const node = el('select', { className: 'select' });
  if (label) node.setAttribute('aria-label', label);
  options.forEach((item) => {
    const option = el('option', { value: item.value, text: item.label });
    if (item.value === value) option.selected = true;
    node.appendChild(option);
  });
  node.addEventListener('change', (event) => onChange(event.target.value));
  return node;
}

export function searchInput(placeholder, value, onInput) {
  const input = el('input', {
    className: 'search__input',
    type: 'search',
    value,
    placeholder,
  });
  input.addEventListener('input', (event) => onInput(event.target.value));
  return el('div', { className: 'search' }, [icon('search', 'sm'), input]);
}

export function toolbar(options) {
  const { filters = [], controls = [] } = options;
  const node = el('div', { className: 'toolbar' }, [
    el('div', { className: 'toolbar__filters' }, filters),
    el('div', { className: 'toolbar__controls' }, controls),
  ]);
  return node;
}
