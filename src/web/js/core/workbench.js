/* Pure projections of the existing bootstrap contract. No network or source writes. */
import { addDays, isoDate, weekdayOf } from './format.js';

export const normalized = (value) => String(value || '').normalize('NFKC').trim().toLocaleLowerCase();
export function effectiveState(item, elapsed = 0) {
  return item.state === 'pending' && typeof item.dueInSeconds === 'number' &&
    item.dueInSeconds - Math.max(0, Math.floor(elapsed)) <= 0 ? 'overdue' : item.state;
}
export function dueDay(item) {
  if (!item.due) return null;
  const date = new Date(item.due);
  return Number.isNaN(date.getTime()) ? null : isoDate(date);
}
export function matches(item, filters, elapsed = 0) {
  const status = effectiveState(item, elapsed);
  const remaining = typeof item.dueInSeconds === 'number' ? item.dueInSeconds - elapsed : null;
  if (filters.course !== 'all' && item.courseKey !== filters.course) return false;
  if (filters.day && dueDay(item) !== filters.day) return false;
  if (!normalized(`${item.title} ${item.courseName || ''}`).includes(normalized(filters.query))) return false;
  switch (filters.status) {
    case 'pending': return status === 'pending';
    case 'within7d': return status === 'pending' && remaining !== null && remaining <= 7 * 86400;
    case 'overdue': return status === 'overdue';
    case 'submitted': return status === 'submitted' || status === 'graded';
    default: return true;
  }
}
export function completionFor(data, key) {
  const row = (data.assignments?.courseCompletion || []).find((r) => r.courseKey === key);
  return row?.scope === 'course' && row.state === 'available' &&
    Number.isInteger(row.submitted) && Number.isInteger(row.total) &&
    row.submitted >= 0 && row.total >= row.submitted ? row : null;
}
export function deadlineDays(items, moment, elapsed = 0) {
  return Array.from({ length: 7 }, (_, i) => {
    const date = addDays(moment, i), key = isoDate(date);
    return { key, date, count: items.filter((item) => effectiveState(item, elapsed) === 'pending' && dueDay(item) === key).length };
  });
}
export function deadlineGroups(items, moment, elapsed = 0) {
  const today = isoDate(moment), end = isoDate(addDays(moment, 6));
  const groups = new Map();
  items.forEach((item) => {
    const day = dueDay(item);
    const key = effectiveState(item, elapsed) === 'overdue' ? '0-overdue' :
      !day ? '3-unknown' : day < today || day > end ? '2-later' : `1-${day}`;
    if (!groups.has(key)) groups.set(key, []);
    groups.get(key).push(item);
  });
  return [...groups].sort(([a], [b]) => a.localeCompare(b));
}
export function currentTeachingWeek(timetable, moment) {
  const semester = timetable?.semester;
  if (!semester?.startDate || !Number.isInteger(semester.totalWeeks)) return null;
  // Calendar arithmetic uses UTC day numbers to avoid DST shifts; displayed dates remain local.
  const [y, m, d] = semester.startDate.split('-').map(Number);
  const day = Date.UTC(moment.getFullYear(), moment.getMonth(), moment.getDate());
  const week = Math.floor((day - Date.UTC(y, m - 1, d)) / (7 * 86400000)) + 1;
  return week >= 1 && week <= semester.totalWeeks ? week : null;
}
export function todayClasses(data, moment) {
  const timetable = data.timetable, week = currentTeachingWeek(timetable, moment);
  if (!timetable || week === null) return [];
  return (timetable.slots || []).filter((s) => s.day === weekdayOf(moment) && s.weeks?.includes(week))
    .sort((a, b) => a.periodStart - b.periodStart).map((slot) => ({
      ...slot,
      course: (data.courses || []).find((c) => c.key === slot.courseKey),
      start: timetable.periods?.find((p) => p.no === slot.periodStart)?.start,
      end: timetable.periods?.find((p) => p.no === slot.periodEnd)?.end,
    }));
}
export function safeLmsUrl(raw) {
  try {
    const url = new URL(raw);
    return url.protocol === 'https:' && url.hostname === 'lms.xjtu.edu.cn' && !url.username && !url.password ? url.href : null;
  } catch { return null; }
}
