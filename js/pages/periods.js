/* 作息编辑页（界面设计 §9 `#/settings/periods`，REQ-021 / 022 / 027）。
 * 仅本机可进入：节次钟点（夏季 / 冬季）与冬夏切换日期，保存走 PUT，恢复缺省走 DELETE。 */

import { el } from '../core/dom.js';
import { api } from '../core/api.js';
import { copy } from '../core/copy.js';
import { rerender as rerenderPage } from '../core/render.js';
import { navigate } from '../core/router.js';
import { state } from '../core/store.js';
import { dateField, editRow, editRowHeader, profileSelect, timeField } from '../templates/edit-row.js';
import { button, overlay } from '../templates/form-row.js';
import { sectionTitle, shell } from '../templates/shell.js';
import { statusBar } from '../templates/status-bar.js';

const MAX_PERIODS = 16;
const MAX_SWITCHES = 8;

const view = {
  settings: null,
  tab: 'summer',
  draft: null,
  fieldErrors: {},
  message: '',
  error: '',
  confirmReset: false,
};

function cloneProfile(profile) {
  return {
    summer: { ...(profile.summer || {}) },
    winter: { ...(profile.winter || {}) },
    switch: (profile.switch || []).map((item) => ({ ...item })),
  };
}

function keysOf(table) {
  return Object.keys(table).sort((a, b) => Number(a) - Number(b));
}

function touch() {
  rerenderPage();
}

async function load() {
  try {
    view.settings = await api.settings();
    view.draft = cloneProfile(view.settings.periodProfile.value);
    view.error = '';
  } catch (error) {
    view.error = error.message;
  }
  rerenderPage();
}

function fieldErrorsFrom(fields) {
  const map = {};
  for (const item of fields || []) {
    if (item && item.path) map[item.path] = item.message;
  }
  return map;
}

async function save() {
  try {
    view.settings = await api.savePeriodProfile(view.draft);
    view.draft = cloneProfile(view.settings.periodProfile.value);
    view.fieldErrors = {};
    view.error = '';
    view.message = copy.settings.saved;
  } catch (error) {
    view.error = error.message;
    view.fieldErrors = fieldErrorsFrom(error.fields);
    view.message = '';
  }
  rerenderPage();
}

async function resetProfile() {
  try {
    await api.clearPeriodProfile();
    view.confirmReset = false;
    await load();
    view.message = copy.settings.saved;
    rerenderPage();
  } catch (error) {
    view.error = error.message;
    view.confirmReset = false;
    rerenderPage();
  }
}

function addMinutes(text, minutes) {
  const match = /^(\d{1,2}):(\d{2})$/.exec(String(text || ''));
  if (!match) return '08:00';
  const total = Number(match[1]) * 60 + Number(match[2]) + minutes;
  const hour = Math.floor((total % (24 * 60)) / 60);
  const minute = total % 60;
  return `${String(hour).padStart(2, '0')}:${String(minute).padStart(2, '0')}`;
}

function addPeriod() {
  const table = view.draft[view.tab];
  const keys = keysOf(table);
  if (keys.length >= MAX_PERIODS) return;
  const last = keys.length ? table[keys[keys.length - 1]] : ['08:00', '08:50'];
  table[String(keys.length + 1)] = [addMinutes(last[1], 10), addMinutes(last[1], 60)];
  touch();
}

function removePeriod() {
  const table = view.draft[view.tab];
  const keys = keysOf(table);
  if (keys.length <= 1) return;
  delete table[keys[keys.length - 1]];
  touch();
}

function addSwitch() {
  if (view.draft.switch.length >= MAX_SWITCHES) return;
  const today = (view.settings && view.settings.serverTime ? view.settings.serverTime : '')
    .slice(0, 10);
  const target = view.tab === 'summer' ? 'winter' : 'summer';
  view.draft.switch.push({ from: today, profile: target });
  touch();
}

function removeSwitch(index) {
  view.draft.switch.splice(index, 1);
  touch();
}

function segmented() {
  const options = [
    { value: 'summer', label: copy.settings.summer },
    { value: 'winter', label: copy.settings.winter },
  ];
  return el(
    'div',
    { className: 'segmented', role: 'tablist' },
    options.map((option) => {
      const node = el('button', {
        className: 'seg',
        type: 'button',
        text: option.label,
        onClick: () => {
          view.tab = option.value;
          view.fieldErrors = {};
          touch();
        },
      });
      node.setAttribute('aria-selected', option.value === view.tab ? 'true' : 'false');
      return node;
    })
  );
}

function periodSection() {
  const table = view.draft[view.tab];
  const keys = keysOf(table);
  const rows = [
    editRowHeader('period', [copy.settings.colStart, copy.settings.colEnd]),
  ];
  keys.forEach((key, index) => {
    const span = table[key];
    const rowError = view.fieldErrors[`${view.tab}.${key}`] || '';
    const action =
      index === keys.length - 1
        ? button('', {
            variant: 'icon',
            iconName: 'minus',
            ariaLabel: copy.settings.remove,
            onClick: removePeriod,
          })
        : null;
    rows.push(
      editRow({
        variant: 'period',
        lead: key,
        controlA: timeField(span[0], (value) => {
          table[key][0] = value;
        }),
        controlB: timeField(span[1], (value) => {
          table[key][1] = value;
        }),
        action,
        error: rowError,
      })
    );
  });
  rows.push(
    button(copy.settings.addPeriod, {
      block: true,
      onClick: addPeriod,
      disabled: keys.length >= MAX_PERIODS,
    })
  );
  return el('div', { className: 'stack' }, [
    sectionTitle(copy.settings.sectionPeriods),
    el('div', { className: 'list' }, rows),
  ]);
}

function switchSection() {
  const rows = [editRowHeader('switch', [copy.settings.colDate, copy.settings.colProfile])];
  view.draft.switch.forEach((item, index) => {
    const rowError = view.fieldErrors[`switch.${index}`] || view.fieldErrors[`switch.${index}.from`] || '';
    rows.push(
      editRow({
        variant: 'switch',
        controlA: dateField(item.from, (value) => {
          item.from = value;
        }),
        controlB: profileSelect(
          item.profile,
          [
            { value: 'summer', label: copy.settings.summer },
            { value: 'winter', label: copy.settings.winter },
          ],
          (value) => {
            item.profile = value;
          }
        ),
        action: button('', {
          variant: 'icon',
          iconName: 'minus',
          ariaLabel: copy.settings.remove,
          onClick: () => removeSwitch(index),
        }),
        error: rowError,
      })
    );
  });
  rows.push(
    button(copy.settings.addSwitch, {
      block: true,
      onClick: addSwitch,
      disabled: view.draft.switch.length >= MAX_SWITCHES,
    })
  );
  return el('div', { className: 'stack' }, [
    sectionTitle(copy.settings.sectionSwitch),
    el('div', { className: 'list' }, rows),
  ]);
}

export function render() {
  const data = state.data || {};
  const content = [];

  if (!view.draft) {
    content.push(el('div', { className: 'empty', text: copy.common.loading }));
  } else {
    content.push(segmented(), periodSection(), switchSection());
    if (view.error) content.push(el('div', { className: 'card__meta', text: view.error }));
    if (view.message) content.push(el('div', { className: 'card__meta', text: view.message }));
    content.push(
      el('div', { className: 'stack' }, [
        button(copy.settings.save, { variant: 'primary', block: true, onClick: save }),
        button(copy.settings.reset, {
              block: true,
          disabled: !view.settings || view.settings.periodProfile.source !== 'custom',
          onClick: () => {
            view.confirmReset = true;
            rerenderPage();
          },
        }),
      ])
    );
  }

  const root = shell({
    statusBar: statusBar(data),
    title: copy.settings.periodsTitle,
    back: true,
    onBack: () => navigate('/settings'),
    content,
    activeNav: 'settings',
  });

  if (view.confirmReset) {
    root.appendChild(
      overlay({
        title: copy.settings.resetTitle,
        text: copy.settings.resetText,
        actions: [
          button(copy.common.cancel, {
            onClick: () => {
              view.confirmReset = false;
              rerenderPage();
            },
          }),
          button(copy.common.confirm, { variant: 'danger', onClick: resetProfile }),
        ],
      })
    );
  }
  return root;
}

export function enter() {
  if (view.settings === null) load();
}

export function leave() {
  view.settings = null;
  view.draft = null;
  view.fieldErrors = {};
  view.message = '';
  view.error = '';
}
