/* 表单行与按钮（界面设计 §7：错误行始终占位，防止跳动）。 */

import { el, icon } from '../core/dom.js';
let fieldSequence = 0;

export function textInput(options = {}) {
  const { type = 'text', name = '', value = '', placeholder = '', autocomplete = 'off', onInput = null } = options;
  const input = el('input', {
    className: 'form-row__control',
    type,
    name,
    value,
    placeholder,
    autocomplete,
  });
  if (onInput) input.addEventListener('input', onInput);
  return input;
}

export function formRow(options) {
  const { label = '', control, error = '' } = options;
  if (control && !control.id) control.id = `field-${++fieldSequence}`;
  return el('div', { className: 'form-row' }, [
    el('label', { className: 'form-row__label', text: label, for: control?.id }),
    control,
    el('div', { className: 'form-row__error', text: error }),
  ]);
}

export function button(label, options = {}) {
  const {
    variant = '',
    onClick = null,
    iconName = '',
    type = 'button',
    block = false,
    disabled = false,
    ariaLabel = '',
  } = options;
  const classes = ['button'];
  if (variant) classes.push(`button--${variant}`);
  if (block) classes.push('button--block');
  const node = el('button', {
    className: classes.join(' '),
    type,
    onClick: onClick || undefined,
    disabled: disabled || undefined,
  });
  if (ariaLabel) node.setAttribute('aria-label', ariaLabel);
  if (iconName) node.appendChild(icon(iconName, 'sm'));
  if (label) node.appendChild(el('span', { text: label }));
  return node;
}

export function form(children) {
  return el('div', { className: 'form' }, children);
}

/* 勾选行（ISS-DS-124）：登录页「记住本机」。返回 node 与 input，
 * 调用方读 `input.checked` 取当前值，避免再去 DOM 里找。 */
export function checkRow(options = {}) {
  const { label = '', checked = false, name = '', hint = '', onChange = null } = options;
  const input = el('input', { className: 'form-row__check', type: 'checkbox', name });
  input.checked = Boolean(checked);
  if (onChange) input.addEventListener('change', onChange);
  const node = el('label', { className: 'form-row form-row--check' }, [
    input,
    el('span', { className: 'form-row__label', text: label }),
  ]);
  if (hint) node.appendChild(el('span', { className: 'form-row__hint', text: hint }));
  return { node, input };
}

export function overlay(options) {
  const { title = '', text = '', actions = [] } = options;
  const trigger = document.activeElement;
  const titleId = `dialog-title-${++fieldSequence}`;
  const dialog = el('dialog', { className: 'overlay', role: 'dialog', 'aria-labelledby': titleId }, [
    el('div', { className: 'overlay__panel' }, [
      el('h2', { className: 'overlay__title', text: title, id: titleId }),
      el('p', { className: 'overlay__text', text }),
      el('div', { className: 'overlay__actions' }, actions),
    ]),
  ]);
  dialog.addEventListener('cancel', (event) => { event.preventDefault(); actions[0]?.click(); });
  dialog.addEventListener('close', () => trigger?.isConnected && trigger.focus());
  queueMicrotask(() => { if (dialog.isConnected) { dialog.showModal(); actions[0]?.focus(); } });
  return dialog;
}
