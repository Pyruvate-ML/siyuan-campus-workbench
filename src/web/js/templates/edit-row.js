/* EditRow 模板（界面设计 §7，REQ-027）：同一行多个输入，两种固定列定义。
 * 错误行始终占位，避免交互后高度跳动；action 不可用时保留空槽，保证各行控件对齐。 */

import { el } from '../core/dom.js';

export const EDIT_ROW_COLUMNS = {
  period: 'var(--timeline-time-width) 1fr 1fr var(--control-height)',
  switch: '1fr auto var(--control-height)',
};

export function editRowHeader(variant, labels) {
  const row = el('div', { className: `edit-row edit-row--${variant} edit-row--header` });
  if (variant === 'period') row.appendChild(el('span', { className: 'edit-row__lead' }));
  for (const label of labels) {
    row.appendChild(el('span', { className: 'edit-row__hint', text: label }));
  }
  row.appendChild(el('span', { className: 'edit-row__action' }));
  return row;
}

export function editRow(options) {
  const { variant, lead = '', controlA, controlB, action = null, error = '' } = options;
  const row = el('div', { className: `edit-row edit-row--${variant}` });
  if (lead !== '') row.appendChild(el('span', { className: 'edit-row__lead', text: lead }));
  row.appendChild(controlA);
  row.appendChild(controlB);
  row.appendChild(el('div', { className: 'edit-row__action' }, action ? [action] : []));
  row.appendChild(el('div', { className: 'edit-row__error', text: error }));
  return row;
}

export function timeField(value, onInput) {
  const input = el('input', {
    className: 'edit-row__control edit-row__control--mono',
    type: 'text',
    inputmode: 'numeric',
    maxlength: 5,
    value,
    autocomplete: 'off',
  });
  input.addEventListener('input', () => onInput(input.value.trim()));
  return input;
}

export function dateField(value, onChange) {
  const input = el('input', {
    className: 'edit-row__control',
    type: 'date',
    value,
  });
  input.addEventListener('change', () => onChange(input.value));
  return input;
}

export function profileSelect(value, choices, onChange) {
  const select = el('select', { className: 'edit-row__control edit-row__control--select' });
  for (const choice of choices) {
    const option = el('option', { value: choice.value, text: choice.label });
    if (choice.value === value) option.setAttribute('selected', 'selected');
    select.appendChild(option);
  }
  select.addEventListener('change', () => onChange(select.value));
  return select;
}
