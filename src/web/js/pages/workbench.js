import { el, icon } from '../core/dom.js';
import { copy } from '../core/copy.js';
import { countdownText, isoDate, percentText } from '../core/format.js';
import { rerender } from '../core/render.js';
import { elapsedSeconds, refresh, state } from '../core/store.js';
import { navigate } from '../core/router.js';
import { isSkyMotionEnabled, setSkyMotionEnabled } from '../core/scene.js';
import { matches, effectiveState, completionFor, deadlineDays, deadlineGroups, todayClasses, currentTeachingWeek, normalized, safeLmsUrl } from '../core/workbench.js';
import { badge, metricRow } from '../templates/badge.js';
import { emptyState, progressBar } from '../templates/card.js';
import { segmented, selectInput } from '../templates/filter-bar.js';
import { list, listRow, skeletonRows } from '../templates/list-row.js';
import { refreshButton, shell } from '../templates/shell.js';
import { statusBar, statusChip } from '../templates/status-bar.js';
import { workbench, sectionHeader, textButton, contextRow, detailPanel } from '../templates/workbench.js';

const w = copy.workbench;
const view = { mode: 'list', courseQuery: '', expanded: false };
const label = (text, className = 'wb-meta') => el('span', { className, text });
function repaint() {
  const active = document.activeElement, id = active?.id, selection = active?.selectionStart;
  rerender();
  if (id) {
    const replacement = document.getElementById(id);
    replacement?.focus({ preventScroll: true });
    if (typeof selection === 'number' && replacement?.setSelectionRange) replacement.setSelectionRange(selection, selection);
  }
}
function source(data, id) {
  const row = (data.sources || []).find((s) => s.id === id) || { id, state: 'never' };
  const renewal = data.session?.renewal;
  return statusChip(row, data.serverTime, renewal?.state === 'running' && renewal.source === id);
}
function completionText(data, key) {
  const row = completionFor(data, key);
  return !row ? w.unknownCompletion : row.total === 0 ? w.noAssignment : copy.assign.completion(row.submitted, row.total);
}
function selectCourse(key) {
  Object.assign(state.filters.assign, { course: key, status: 'all', query: '', day: '' });
  rerender();
  const target = document.getElementById('wb-results');
  target?.focus({ preventScroll: true }); target?.scrollIntoView({ block: 'nearest', behavior: 'instant' });
}
function assignmentRow(item, elapsed) {
  const status = effectiveState(item, elapsed);
  const text = ['pending', 'overdue'].includes(status) ? countdownText(item.dueInSeconds, elapsed) : copy.assign.status[status];
  const url = safeLmsUrl(item.url);
  const trailing = el('span', { className: 'badge-group' }, [badge(text || w.unknown, status === 'overdue' ? 'danger' : ''),
    url ? el('a', { className: 'button button--icon button--sm', href: url, target: '_blank', rel: 'noopener noreferrer', 'aria-label': copy.common.openInLms }, [icon('external')]) : null]);
  const row = listRow({ leading: el('span', { className: 'wb-task-mark' }, [icon('assignment', 'sm')]),
    title: item.title, meta: [item.courseName, item.type].filter(Boolean).join(' · '), trailing,
    muted: status === 'submitted' || status === 'graded' });
  const open = (event) => detailPanel({ title: item.title, eyebrow: w.tasks, trigger: event.currentTarget,
    fields: [[w.course, item.courseName], [w.date, item.due ? new Date(item.due).toLocaleString('zh-CN', { hour12: false }) : w.unknownDate], [w.status, text], [w.courses, completionText(state.data || {}, item.courseKey)]],
    actions: url ? [{ text: w.open, href: url }] : [] });
  const main = row.querySelector('.row__main');
  const trigger = el('button', { type: 'button', className: 'row__main wb-task-open', id: `task-${item.id}`, onClick: open });
  trigger.append(...main.childNodes); main.replaceWith(trigger);
  row.classList.add('wb-task'); row.dataset.assignmentId = item.id;
  return row;
}
function toolbar(filters, data) {
  const statuses = ['all', 'pending', 'within7d', 'overdue', 'submitted'].map((value) => ({ value, label: copy.assign.filter[value] }));
  const search = el('input', { id: 'wb-search', className: 'search__input', type: 'search', placeholder: w.search, 'aria-label': w.search, value: filters.query || '' });
  let composing = false;
  search.addEventListener('compositionstart', () => { composing = true; });
  const update = () => { filters.query = search.value; repaint(); };
  search.addEventListener('compositionend', () => { composing = false; update(); });
  search.addEventListener('input', () => { if (!composing) update(); });
  const course = selectInput([{ value: 'all', label: copy.assign.allCourses }, ...(data.courses || []).map((c) => ({ value: c.key, label: c.name }))], filters.course, (value) => { filters.course = value; repaint(); }, copy.assign.allCourses);
  course.id = 'wb-course-filter';
  return el('div', { className: 'toolbar wb-toolbar' }, [
    el('div', { className: 'wb-search-line' }, [el('div', { className: 'search' }, [icon('search', 'sm'), search]), course]),
    el('div', { className: 'wb-filter-line' }, [segmented(statuses, filters.status, (value) => { filters.status = value; repaint(); }),
      (filters.status !== 'all' || filters.course !== 'all' || filters.query || filters.day) ? textButton(w.reset, () => { Object.assign(filters, { status: 'all', course: 'all', query: '', day: '' }); repaint(); }, { id: 'wb-reset' }) : null]),
    filters.course !== 'all' && completionFor(data, filters.course) ? label(completionText(data, filters.course)) : null]);
}
function deadlines(items, filters, moment, elapsed) {
  const days = deadlineDays(items, moment, elapsed), max = Math.max(1, ...days.map((d) => d.count));
  const hasCounts = days.some(day => day.count > 0);
  return el('section', { className: 'wb-deadlines', 'aria-label': w.deadlines }, [
    el('div', { className: 'wb-deadline-caption' }, [label(w.deadlines), filters.day ? textButton(`${filters.day.slice(5)} · ${w.dateClear}`, () => { filters.day = ''; repaint(); }) : label(isoDate(moment))]),
    el('div', { className: 'wb-day-grid' }, days.map((day) => el('button', { type: 'button', className: `wb-day${day.key === isoDate(moment) ? ' wb-day--today' : ''}`, 'aria-pressed': String(filters.day === day.key), 'aria-label': `${day.key} ${day.count} 项`, id: `day-${day.key}`, onClick: () => { filters.day = filters.day === day.key ? '' : day.key; repaint(); } }, [
      label(day.date.toLocaleDateString('zh-CN', { weekday: 'short' })), el('strong', { text: String(day.date.getDate()) }), hasCounts ? label(day.count ? `${day.count} 项` : '—', 'wb-day-count') : null])))]);
}
function context(data, moment) {
  const slots = todayClasses(data, moment), time = moment.toTimeString().slice(0, 5);
  const next = slots.find((s) => s.start && s.start > time);
  const classRows = slots.map((slot) => {
    const status = slot.start && slot.end && time >= slot.start && time < slot.end ? w.ongoing : slot.end && time >= slot.end ? w.ended : slot === next ? w.upcoming : w.scheduled;
    return contextRow({ leading: slot.start || `${slot.periodStart}`, title: slot.course?.name || slot.courseKey, meta: `${slot.room || copy.common.unknown} · ${slot.start || ''}–${slot.end || ''}`, trailing: status,
      onClick: (event) => detailPanel({ title: slot.course?.name || slot.courseKey, eyebrow: w.today, trigger: event.currentTarget,
        fields: [[w.room, slot.room], [w.teacher, slot.teacher || slot.course?.teacher], [w.weeks, slot.weeksText], [w.courses, completionText(data, slot.courseKey)]],
        actions: slot.course ? [{ text: copy.timetable.openAssignments, run: () => selectCourse(slot.courseKey) }] : [] }) });
  });
  const floors = data.library?.floors || [];
  return [el('section', { className: 'wb-today' }, [
    sectionHeader('02', w.today, textButton(w.all, () => navigate('/timetable'))), source(data, 'timetable'),
    ...(classRows.length ? classRows : [el('p', { className: 'wb-empty', text: !data.timetable || currentTeachingWeek(data.timetable, moment) === null ? w.noSchedule : w.noClass })])]),
    el('section', { className: 'wb-seats' }, [sectionHeader('03', w.seats, textButton(w.all, () => navigate('/seats'))), source(data, 'library'),
      ...floors.slice(0, 3).map((floor) => el('div', { className: 'wb-floor' }, [contextRow({ leading: '', title: floor.name,
        meta: `${floor.available} / ${floor.readTotal} ${copy.seats.metric}${floor.unknown ? ` · ${w.unknown} ${floor.unknown}` : ''}${floor.coverage === 'partial' ? ` · ${w.partial}` : ''}`,
        trailing: typeof floor.rate === 'number' ? percentText(floor.rate) : w.unknown,
        onClick: () => navigate(`/seats/${encodeURIComponent(floor.id)}`) }), progressBar(typeof floor.rate === 'number' ? floor.rate : null)])),
      !floors.length ? el('p', { className: 'wb-empty', text: w.noSeat }) : null])];
}
function courses(data, elapsed) {
  const all = (data.courses || []).filter((c) => normalized(c.name).includes(normalized(view.courseQuery))).sort((a, b) => a.name.localeCompare(b.name, 'zh-CN'));
  const shown = view.expanded ? all : all.slice(0, 6);
  const search = el('input', { id: 'wb-course-search', type: 'search', className: 'input', placeholder: w.courseSearch, 'aria-label': w.courseSearch, value: view.courseQuery });
  search.addEventListener('change', () => { view.courseQuery = search.value; repaint(); });
  return [sectionHeader('04', w.courses, search), el('div', { className: 'wb-course-grid' }, shown.map((c) => {
    const count = (data.assignments?.items || []).filter((item) => item.courseKey === c.key && ['pending', 'overdue'].includes(effectiveState(item, elapsed))).length;
    const row = completionFor(data, c.key);
    return el('button', { className: 'wb-course', type: 'button', onClick: () => selectCourse(c.key), 'aria-label': `${c.name} ${completionText(data, c.key)}` }, [
      el('strong', { text: c.name }), label(c.teacher || ''),
      el('div', { className: 'wb-course-count' }, [label(completionText(data, c.key)), label(`${w.pending} ${data.assignments ? count : w.unknown}`)]), progressBar(row && row.total > 0 ? row.submitted / row.total : null)]);
  })), !shown.length ? label(w.noCourse) : null,
  all.length > 6 ? textButton(view.expanded ? w.collapse : w.expand, () => { view.expanded = !view.expanded; repaint(); }) : null];
}
export function render(options = {}) {
  const assignmentsOnly = options.assignmentsOnly === true;
  const data = state.data || {}, assignments = data.assignments, elapsed = elapsedSeconds();
  const moment = new Date((Date.parse(data.serverTime) || Date.now()) + elapsed * 1000), filters = state.filters.assign;
  if (state.pendingCourse) {
    if ((data.courses || []).some((c) => c.key === state.pendingCourse)) filters.course = state.pendingCourse;
    state.pendingCourse = null;
  }
  const items = assignments?.items || [], visible = items.filter((i) => matches(i, filters, elapsed));
  const counts = { pending: 0, within7d: 0, overdue: 0, submitted: 0 };
  items.forEach((item) => {
    const status = effectiveState(item, elapsed);
    if (status === 'pending') { counts.pending++; if (typeof item.dueInSeconds === 'number' && item.dueInSeconds - elapsed <= 7 * 86400) counts.within7d++; }
    if (status === 'overdue') counts.overdue++;
    if (status === 'submitted' || status === 'graded') counts.submitted++;
  });
  const metrics = assignments ? metricRow(Object.keys(counts).map((value, index) => ({ value: counts[value], iconName: ['assignment','timetable','clock','check-circle'][index], label: copy.assign.metric[value], variant: value === 'overdue' && counts[value] > 0 ? 'danger' : '', pressed: filters.status === value,
    onClick: () => { filters.status = value; repaint(); } }))) : null;
  let rows;
  if (!assignments && state.loading) rows = skeletonRows(4);
  else if (!visible.length) rows = emptyState({ iconName: 'assignment', text: copy.assign.empty });
  else if (view.mode === 'list') rows = list(visible.map((i) => assignmentRow(i, elapsed)));
  else rows = el('div', { className: 'wb-groups' }, deadlineGroups(visible, moment, elapsed).map(([key, group]) => el('section', {}, [
    el('h3', { className: 'wb-group-title', text: key === '0-overdue' ? w.overdue : key === '2-later' ? w.later : key === '3-unknown' ? w.unknownDate : key.slice(2) }), list(group.map((i) => assignmentRow(i, elapsed)))])));
  const mode = el('div', { className: 'wb-view-switch', role: 'group', 'aria-label': w.tasks }, ['list', 'grouped'].map((value) => textButton(w[value], () => { view.mode = value; repaint(); }, { id: `wb-view-${value}`, 'aria-pressed': String(view.mode === value) })));
  const primary = [sectionHeader('01', w.tasks, mode), toolbar(filters, data),
    el('div', { id: 'wb-results', tabindex: '-1' }, [rows]), el('div', { className: 'wb-result-count' }, [label(`${w.results} ${assignments ? visible.length : w.unknown}`), source(data, 'lms')])];
  const motion = textButton(isSkyMotionEnabled() ? w.pause : w.play, () => { setSkyMotionEnabled(!isSkyMotionEnabled()); repaint(); }, { id: 'wb-motion', 'aria-pressed': String(!isSkyMotionEnabled()) });
  const app = shell({ statusBar: statusBar(data), title: assignmentsOnly ? '作业' : w.title, actions: [motion, refreshButton(copy.common.refresh, () => refresh().then(rerender), state.refreshing)],
    content: [workbench({ summary: metrics, deadlines: assignments ? deadlines(items, filters, moment, elapsed) : null, primary, context: context(data, moment), courses: courses(data, elapsed) })], activeNav: assignmentsOnly ? 'assignments' : 'workbench' });
  if (assignmentsOnly) app.classList.add('app--assignment-list'); return app;
}
