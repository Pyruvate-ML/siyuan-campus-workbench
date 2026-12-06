/* 周视图与课程块（界面设计 §7，REQ-022）：
 * 行数 = timetable.periods 长度，位置由 --col / --row-start / --row-span 数据驱动。 */

import { el, setVar } from '../core/dom.js';
import { dateText, weekdayLabel } from '../core/format.js';

export function courseBlock(slot, course, options = {}) {
  const { selected = false, onSelect = null } = options;
  const color = course && typeof course.color === 'number' ? course.color : 0;
  const node = el('div', {
    className: `course-block course-block--${color}${selected ? ' course-block--selected' : ''}`,
    title: `${course ? course.name : slot.courseKey}${slot.room ? ` · ${slot.room}` : ''}`,
  });
  if (onSelect) {
    // 课程块本身是栅格定位元素，用 role 而非 button，避免按钮默认样式影响定位
    node.setAttribute('role', 'button');
    node.setAttribute('tabindex', '0');
    if (selected) node.setAttribute('aria-pressed', 'true');
    node.addEventListener('click', () => onSelect(slot));
    node.addEventListener('keydown', (event) => {
      if (event.key === 'Enter' || event.key === ' ') {
        event.preventDefault();
        onSelect(slot);
      }
    });
  }
  setVar(node, '--col', String(slot.day + 1));
  setVar(node, '--row-start', String(slot.periodStart + 1));
  setVar(node, '--row-span', String(Math.max(1, slot.periodEnd - slot.periodStart + 1)));
  node.appendChild(el('span', { className: 'course-block__name', text: course ? course.name : slot.courseKey }));
  if (slot.room) node.appendChild(el('span', { className: 'course-block__room', text: slot.room }));
  return node;
}

export function weekGrid(options) {
  const {
    periods = [],
    slots = [],
    courses = {},
    today = 0,
    weekStart = null,
    selectedSlot = null,
    onSelect = null,
  } = options;
  const grid = el('div', { className: 'week-grid' });

  grid.appendChild(el('div', { className: 'week-grid__corner' }));
  for (let day = 1; day <= 7; day += 1) {
    const head = el('div', { className: 'week-grid__head' });
    if (day === today) head.classList.add('week-grid__head--today');
    head.appendChild(el('span', { text: weekdayLabel(day) }));
    if (weekStart) {
      const date = new Date(weekStart);
      date.setDate(date.getDate() + day - 1);
      head.appendChild(el('span', { text: dateText(date) }));
    }
    grid.appendChild(head);
  }

  periods.forEach((period) => {
    grid.appendChild(
      el('div', { className: 'week-grid__time' }, [el('span', { text: String(period.no) }), el('small', { text: [period.start, period.end].filter(Boolean).join('–') })])
    );
    for (let day = 1; day <= 7; day += 1) {
      const cell = el('div', { className: 'week-grid__cell' });
      if (day === today) cell.classList.add('week-grid__cell--today');
      grid.appendChild(cell);
    }
  });

  const layer = el('div', { className: 'week-grid__layer' });
  slots.forEach((slot) => {
    const selected =
      selectedSlot !== null &&
      selectedSlot.courseKey === slot.courseKey &&
      selectedSlot.day === slot.day &&
      selectedSlot.periodStart === slot.periodStart;
    layer.appendChild(courseBlock(slot, courses[slot.courseKey], { selected, onSelect }));
  });
  grid.appendChild(layer);
  return el('div', { className: 'week-scroll', tabindex: '0', role: 'region', 'aria-label': '每周课表' }, [grid]);
}
