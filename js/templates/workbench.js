/* WorkbenchShell slots: primary / context / courses. All visual rules live in shared CSS. */
import { el, icon } from '../core/dom.js';
import { copy } from '../core/copy.js';

export function workbench({ summary, deadlines, primary, context, courses }) {
  const summaryNode = summary ? el('section', { className: 'wb-summary', 'aria-label': copy.assign.title }, [summary]) : null;
  const contextNode = el('aside', { className: 'wb-context', 'aria-label': copy.workbench.today }, context);
  const primaryNode = el('section', { className: 'wb-primary', 'aria-label': copy.assign.title }, primary);
  const coursesNode = el('section', { className: 'wb-courses', 'aria-label': copy.workbench.courses }, courses);
  const breakpoint = getComputedStyle(document.documentElement).getPropertyValue('--sky-mobile-max').trim();
  const desktop = matchMedia(`(min-width: ${breakpoint})`).matches;
  return el('div', { className: 'workbench' }, desktop
    ? [summaryNode, deadlines, primaryNode, contextNode, coursesNode]
    : [summaryNode, contextNode, primaryNode, deadlines, coursesNode]);
}
export function sectionHeader(index, title, action = null) {
  const symbol = { '01': 'book', '02': 'timetable', '03': 'seat', '04': 'book' }[index] || 'book';
  return el('div', { className: 'wb-section-heading' }, [
    el('div', { className: 'wb-heading-label' }, [
      el('span', { className: 'wb-section-icon', 'aria-hidden': 'true' }, icon(symbol)),
      el('h2', { text: title }),
    ]),
    action,
  ]);
}
export function textButton(text, action, props = {}) {
  return el('button', { type: 'button', className: 'wb-text-button', text, onClick: action, ...props });
}
export function contextRow({ leading, title, meta, trailing, onClick }) {
  return el(onClick ? 'button' : 'div', {
    className: 'wb-context-row', type: onClick ? 'button' : undefined, onClick,
  }, [el('span', { className: 'wb-context-leading', text: leading }),
    el('span', { className: 'wb-context-main' }, [el('strong', { text: title }), el('span', { className: 'wb-meta', text: meta })]),
    el('span', { className: 'wb-context-trailing', text: trailing })]);
}
export function detailPanel({ title, eyebrow, fields, actions = [], trigger = document.activeElement }) {
  const dialog = el('dialog', { className: 'wb-detail', 'aria-labelledby': 'wb-detail-title' });
  const close = textButton(copy.workbench.close, () => dialog.close(), { 'aria-label': copy.workbench.closeDetail });
  dialog.append(
    el('header', { className: 'wb-detail-header' }, [el('span', { className: 'wb-meta', text: eyebrow }), close]),
    el('h2', { id: 'wb-detail-title', text: title }),
    el('dl', { className: 'wb-detail-fields' }, fields.flatMap(([label, value]) => [el('dt', { text: label }), el('dd', { text: value || copy.common.unknown })])),
    el('div', { className: 'wb-detail-actions' }, actions.map(({ text, run, href }) => href
      ? el('a', { className: 'button button--primary', href, target: '_blank', rel: 'noopener noreferrer', text })
      : textButton(text, () => { dialog.close(); run(); }))),
  );
  dialog.addEventListener('click', (event) => {
    const rect = dialog.getBoundingClientRect();
    if (event.target === dialog && (event.clientX < rect.left || event.clientX > rect.right || event.clientY < rect.top || event.clientY > rect.bottom)) dialog.close();
  });
  dialog.addEventListener('keydown', (event) => {
    if (event.key === 'Escape') { event.preventDefault(); dialog.close(); return; }
    if (event.key !== 'Tab') return;
    const nodes = [...dialog.querySelectorAll('button:not(:disabled), a[href], input:not(:disabled), [tabindex="0"]')];
    event.preventDefault();
    const index = nodes.indexOf(document.activeElement);
    nodes[(index + (event.shiftKey ? -1 : 1) + nodes.length) % nodes.length]?.focus();
  });
  dialog.addEventListener('close', () => {
    dialog.remove();
    const target = trigger?.isConnected ? trigger : trigger?.id ? document.getElementById(trigger.id) : document.getElementById('wb-results');
    target?.focus({ preventScroll: true });
  });
  document.body.append(dialog);
  dialog.showModal();
  close.focus();
  return dialog;
}
