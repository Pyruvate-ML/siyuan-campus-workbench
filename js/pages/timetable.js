/* 课表页（界面设计 §9，REQ-021 / REQ-022）：今日时间线 + 本周网格，按教学周过滤。 */

import { el } from '../core/dom.js';
import { copy } from '../core/copy.js';
import { navigate } from '../core/router.js';
import { addDays, isoDate, weekdayOf } from '../core/format.js';
import { rerender } from '../core/render.js';
import { goLogin, needsLogin } from '../core/session.js';
import { refresh, state } from '../core/store.js';
import { badge } from '../templates/badge.js';
import { emptyState } from '../templates/card.js';
import { weekGrid } from '../templates/course-block.js';
import { button } from '../templates/form-row.js';
import { list, listRow } from '../templates/list-row.js';
import { refreshButton, iconButton, sectionTitle, shell } from '../templates/shell.js';
import { statusBar } from '../templates/status-bar.js';

const mobileView = { day: null, week: false };

function periodLabel(timetable, slot) {
  const periods = timetable.periods || [];
  const start = periods.find((period) => period.no === slot.periodStart);
  const end = periods.find((period) => period.no === slot.periodEnd);
  const range = slot.periodStart === slot.periodEnd ? `${slot.periodStart}` : `${slot.periodStart}-${slot.periodEnd}`;
  const time = start ? `${start.start}${end ? `-${end.end}` : ''}` : '';
  return `${range} 节 ${time}`.trim();
}

function detailRow(label, value) {
  return listRow({
    leading: el('span', { className: 'row__label', text: label }),
    title: value || copy.common.unknown,
  });
}

/** 课程详情（REQ-024）：教室 / 教师 / 上课周次 + 跳到作业页看该课作业（REQ-025）。
 * 完成度只用 scope=course 的 available 全量计数；清单口径（courseStats）在这里也不冒充全量。 */
function courseDetail(timetable, slot, course, data) {
  const completion = ((data.assignments && data.assignments.courseCompletion) || []).find(
    (item) => item.courseKey === slot.courseKey && item.scope === 'course' && item.state === 'available'
  );
  const actions = [];
  if (
    completion &&
    Number.isInteger(completion.submitted) &&
    Number.isInteger(completion.total) &&
    completion.submitted <= completion.total
  ) {
    actions.push(badge(copy.assign.completion(completion.submitted, completion.total), 'neutral', ''));
  }
  if (course) {
    actions.push(
      button(copy.timetable.openAssignments, {
        iconName: 'assignment',
        onClick: () => navigate(`/assignments?course=${encodeURIComponent(course.key)}`),
      })
    );
  }
  actions.push(
    button(copy.timetable.close, {
      onClick: () => {
        state.selectedSlot = null;
        rerender();
      },
    })
  );

  return el('div', { className: 'stack course-detail', tabindex: '-1' }, [
    sectionTitle(course ? course.name : slot.courseKey, periodLabel(timetable, slot)),
    list([
      detailRow(copy.timetable.room, slot.room),
      detailRow(copy.timetable.teacher, course ? course.teacher : null),
      detailRow(copy.timetable.weeks, slot.weeksText),
    ]),
    el('div', { className: 'badge-group' }, actions),
  ]);
}

export function render() {
  const data = state.data || {};
  const timetable = data.timetable;
  const courses = {};
  (data.courses || []).forEach((course) => {
    courses[course.key] = course;
  });

  const actions = [
    refreshButton(copy.common.refresh, () => refresh().then(rerender), state.refreshing),
    iconButton('chevron-left', copy.timetable.prev, () => shiftWeek(-1)),
    iconButton('clock', copy.timetable.current, () => {
      state.weekOffset = 0;
      rerender();
    }),
    iconButton('chevron-right', copy.timetable.next, () => shiftWeek(1)),
  ];
  // 课表走综合服务平台会话，同样会单独过期（ISS-DS-123）：明确给出登录入口，登录后回到本页
  const loginNeeded = needsLogin(data, 'timetable');
  if (loginNeeded) {
    actions.push(
      button(copy.common.relogin, {
        variant: 'primary',
        iconName: 'lock',
        onClick: () => goLogin('/timetable'),
      })
    );
  }

  if (!timetable) {
    return shell({
      statusBar: statusBar(data),
      title: copy.timetable.title,
      actions,
      content: [
        loginNeeded
          ? emptyState({
              iconName: 'lock',
              text: copy.timetable.needLogin,
              action: button(copy.common.login, {
                variant: 'primary',
                onClick: () => goLogin('/timetable'),
              }),
            })
          : emptyState({ iconName: 'timetable', text: copy.timetable.noWeekData }),
      ],
      activeNav: 'timetable',
    });
  }

  const currentWeek = timetable.semester.currentWeek;
  const baseWeek = currentWeek || 1;
  const week = Math.max(1, baseWeek + state.weekOffset);
  const title = currentWeek ? copy.timetable.week(week) : timetable.semester.code || copy.timetable.title;
  const weekSlots = (timetable.slots || []).filter((slot) => (slot.weeks || []).includes(week));
  const today = state.weekOffset === 0 ? weekdayOf(new Date()) : 0;

  const content = [];
  const selected = state.selectedSlot;
  if (selected) {
    const slot = (timetable.slots || []).find(
      (item) =>
        item.courseKey === selected.courseKey &&
        item.day === selected.day &&
        item.periodStart === selected.periodStart
    );
    if (slot) content.push(courseDetail(timetable, slot, courses[slot.courseKey], data));
  }
  if (state.weekOffset === 0) {
    const todaySlots = weekSlots
      .filter((slot) => slot.day === today)
      .sort((a, b) => a.periodStart - b.periodStart);
    content.push(
      el('div', { className: 'stack timetable-today' }, [
        sectionTitle(copy.timetable.today),
        todaySlots.length
          ? list(
              todaySlots.map((slot) => {
                const course = courses[slot.courseKey];
                return listRow({
                  leading: el('div', { className: 'timeline__time' }, [
                    el('span', { text: periodLabel(timetable, slot) }),
                  ]),
                  title: course ? course.name : slot.courseKey,
                  meta: slot.room || '',
                  trailing: null,
                });
              })
            )
          : emptyState({ iconName: 'timetable', text: copy.timetable.noToday }),
      ])
    );
  }

  const weekStart = timetable.semester.startDate
    ? addDays(new Date(`${timetable.semester.startDate}T00:00:00`), (week - 1) * 7)
    : null;

  const selectedDay = mobileView.day || weekdayOf(new Date());
  const daySlots = weekSlots.filter((slot) => slot.day === selectedDay).sort((a, b) => a.periodStart - b.periodStart);
  const selectSlot = (slot) => {
    state.selectedSlot = { courseKey: slot.courseKey, day: slot.day, periodStart: slot.periodStart };
    rerender();
    document.querySelector('.course-detail')?.scrollIntoView({ block: 'nearest' });
    document.querySelector('.course-detail')?.focus({ preventScroll: true });
  };
  content.unshift(el('section', { className: 'mobile-course-view' }, [
    el('div', { className: 'mobile-course-toolbar' }, [
      button('今天', { onClick: () => { mobileView.day = weekdayOf(new Date()); state.weekOffset = 0; state.selectedSlot = null; rerender(); } }),
      button(mobileView.week ? '单日列表' : '周视图', { onClick: () => { mobileView.week = !mobileView.week; rerender(); } }),
    ]),
    el('div', { className: 'mobile-day-strip', role: 'group', 'aria-label': '选择上课日期' }, Array.from({length: 7}, (_, index) => {
      const day = index + 1;
      const date = weekStart ? addDays(weekStart, index) : null;
      return el('button', { type: 'button', className: 'mobile-day', 'aria-pressed': String(selectedDay === day), onClick: () => { mobileView.day = day; state.selectedSlot = null; rerender(); } }, [
        el('span', { text: ['一','二','三','四','五','六','日'][index] }), el('strong', { text: date ? String(date.getDate()) : String(day) }),
      ]);
    })),
    el('div', { className: 'mobile-day-courses' }, daySlots.length ? daySlots.map((slot) => button('', {
      onClick: () => selectSlot(slot),
    })).map((node, index) => {
      const slot = daySlots[index];
      node.className = 'mobile-course-card';
      node.append(el('strong', { text: courses[slot.courseKey]?.name || slot.courseKey }), el('span', { text: periodLabel(timetable, slot) }), el('span', { text: slot.room || copy.common.unknown }));
      return node;
    }) : [emptyState({ iconName: 'timetable', text: '当日无课' })]),
  ]));

  content.push(
    el('div', { className: 'stack timetable-week' }, [
      sectionTitle(copy.timetable.weekView, weekStart ? isoDate(weekStart) : ''),
      weekSlots.length
        ? weekGrid({
            periods: timetable.periods || [],
            slots: weekSlots,
            courses,
            today,
            weekStart: weekStart ? weekStart.getTime() : null,
            selectedSlot: state.selectedSlot,
            onSelect: (slot) => {
              const current = state.selectedSlot;
              const same =
                current &&
                current.courseKey === slot.courseKey &&
                current.day === slot.day &&
                current.periodStart === slot.periodStart;
              state.selectedSlot = same
                ? null
                : {
                    courseKey: slot.courseKey,
                    day: slot.day,
                    periodStart: slot.periodStart,
                  };
              rerender();
            },
          })
        : emptyState({ iconName: 'timetable', text: copy.timetable.noWeek }),
    ])
  );

  const app = shell({
    statusBar: statusBar(data),
    title: `课程表 · ${title}`,
    actions,
    content,
    activeNav: 'timetable',
  });
  app.classList.toggle('show-mobile-week', mobileView.week);
  return app;
}

function shiftWeek(delta) {
  state.weekOffset += delta;
  state.selectedSlot = null;
  rerender();
}
