/* 展示格式化（接口设计 §4.4 倒计时契约，AC-10）。判定一律由后端给出，这里只格式化。
 * 零秒口径见 规则决策记录 RD-01：s <= 0 即已逾期，与后端 due <= now 同一秒切换，
 * 正向最小显示「剩余 1 分钟」，永不出「剩余 0 分钟」。 */

const DAY = 86400;
const HOUR = 3600;
const MINUTE = 60;
// 倒计时用的是秒，时间差用的是毫秒，两个量纲不能混用
const MINUTE_MS = MINUTE * 1000;

export function countdownText(dueInSeconds, elapsedSeconds = 0) {
  if (typeof dueInSeconds !== 'number') return null;
  const s = dueInSeconds - Math.max(0, Math.floor(elapsedSeconds));
  if (s >= DAY) {
    const days = Math.floor(s / DAY);
    const hours = Math.floor((s % DAY) / HOUR);
    return `剩余 ${days} 天 ${hours} 小时`;
  }
  if (s >= HOUR) return `剩余 ${Math.floor(s / HOUR)} 小时`;
  if (s > 0) return `剩余 ${Math.max(1, Math.ceil(s / MINUTE))} 分钟`;
  const late = -s;
  if (late >= DAY) return `已逾期 ${Math.floor(late / DAY)} 天`;
  if (late >= HOUR) return `已逾期 ${Math.floor(late / HOUR)} 小时`;
  return `已逾期 ${Math.max(1, Math.ceil(late / MINUTE))} 分钟`;
}

export function isOverdue(dueInSeconds, elapsedSeconds = 0) {
  if (typeof dueInSeconds !== 'number') return false;
  return dueInSeconds - Math.max(0, Math.floor(elapsedSeconds)) <= 0;
}

export function timeText(value) {
  if (!value) return '';
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return '';
  return `${pad(date.getHours())}:${pad(date.getMinutes())}`;
}

export function dateText(value) {
  if (!value) return '';
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return '';
  return `${pad(date.getMonth() + 1)}-${pad(date.getDate())}`;
}

export function periodTimeText(period) {
  if (!period) return '';
  return `${period.start}-${period.end}`;
}

export function relativeMinutes(isoText, serverTime) {
  if (!isoText || !serverTime) return '';
  const captured = new Date(isoText).getTime();
  const reference = new Date(serverTime).getTime();
  if (Number.isNaN(captured) || Number.isNaN(reference)) return '';
  const minutes = Math.max(0, Math.round((reference - captured) / MINUTE_MS));
  return minutes;
}

export function weekdayLabel(day) {
  return ['一', '二', '三', '四', '五', '六', '日'][day - 1] || '';
}

export function weekdayOf(value) {
  const date = new Date(value);
  const index = date.getDay();
  return index === 0 ? 7 : index;
}

export function addDays(value, days) {
  const date = new Date(value);
  date.setDate(date.getDate() + days);
  return date;
}

export function isoDate(date) {
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}`;
}

export function pad(value) {
  return String(value).padStart(2, '0');
}

export function percentText(rate) {
  if (typeof rate !== 'number') return '';
  return `${Math.round(rate * 100)}%`;
}
