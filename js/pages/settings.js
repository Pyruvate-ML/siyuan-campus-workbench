/* 设置页（界面设计 §9，REQ-002 / 009 / 021 / 022 / 027）：
 * 局域网状态、配对码、已配对设备、学期开始日期（按 Settings.semester 驱动）、
 * 作息（整行进入 #/settings/periods，仅本机）、退出并清除。 */

import { el, icon } from '../core/dom.js';
import { api, tokenStore } from '../core/api.js';
import { cache } from '../core/cache.js';
import { copy } from '../core/copy.js';
import { rerender as rerenderPage } from '../core/render.js';
import { navigate } from '../core/router.js';
import { loadAccess, state } from '../core/store.js';
import { isSkyMotionEnabled, setSkyMotionEnabled, isTextureEnabled, setTextureEnabled } from '../core/scene.js';
import { badge } from '../templates/badge.js';
import { button, checkRow, form, formRow, overlay, textInput } from '../templates/form-row.js';
import { list, listRow } from '../templates/list-row.js';
import { sectionTitle, shell } from '../templates/shell.js';
import { statusBar } from '../templates/status-bar.js';

const view = {
  code: null,
  devices: null,
  settings: null,
  credential: null,
  confirmClear: false,
  message: '',
  error: '',
};

async function loadDevices() {
  try {
    view.devices = await api.devices();
  } catch (error) {
    view.devices = [];
  }
  rerenderPage();
}

async function loadSettings() {
  try {
    view.settings = await api.settings();
  } catch (error) {
    view.settings = null;
  }
  rerenderPage();
}

async function loadCredential() {
  try {
    view.credential = await api.credentials();
  } catch (error) {
    view.credential = null;
  }
  rerenderPage();
}

async function deleteCredential() {
  try {
    await api.deleteCredentials();
    view.credential = { saved: false, account: null, savedAt: null };
    view.message = copy.settings.credentialNone;
    view.error = '';
  } catch (error) {
    view.error = error.message;
  }
  rerenderPage();
}

async function createCode() {
  try {
    view.code = (await api.createPairingCode()).code;
    view.error = '';
  } catch (error) {
    view.error = error.message;
  }
  rerenderPage();
}

async function revoke(deviceId) {
  try {
    await api.revokeDevice(deviceId);
    await loadDevices();
  } catch (error) {
    view.error = error.message;
    rerenderPage();
  }
}

async function saveSemester(input) {
  const value = input.value.trim();
  if (!value) return;
  const semester = view.settings && view.settings.semester;
  try {
    view.settings = await api.saveSemesterStart({
      code: semester ? semester.code : null,
      startDate: value,
      totalWeeks: null,
    });
    view.message = copy.settings.semesterSaved;
    view.error = '';
  } catch (error) {
    view.error = error.message;
    view.message = '';
  }
  rerenderPage();
}

async function clearAll() {
  try {
    await api.clearAll();
    cache.clear();
    tokenStore.clear();
    view.confirmClear = false;
    state.data = null;
    // 必须重读访问状态：否则内存里还是「已登录」，用 hash 回到作业页会绕过登录守卫
    await loadAccess();
    navigate('/login');
  } catch (error) {
    view.error = error.message;
    view.confirmClear = false;
    rerenderPage();
  }
}

function trailingGroup(nodes) {
  return el('div', { className: 'badge-group' }, nodes);
}

function lanRow(access) {
  return list([
    listRow({
      leading: el('div', { className: 'icon-box icon-box--sm' }, [icon('device', 'sm')]),
      title: copy.settings.lan,
      trailing: badge(access.lanEnabled ? copy.settings.lanOn : copy.settings.lanOff, access.lanEnabled ? 'ok' : ''),
    }),
  ]);
}

/* 背景动态：必要偏好操作，默认开启、本地保存。
 * 复用既有 form / checkRow 模板，不新增介绍或流程文案（前端硬性规范 ②）。 */
function skyMotionSection() {
  const row = checkRow({
    label: copy.settings.skyMotion,
    checked: isSkyMotionEnabled(),
    onChange: (event) => setSkyMotionEnabled(event.target.checked),
  });
  row.node.classList.add('appearance-switch');
  row.input.setAttribute('role', 'switch');
  const texture = checkRow({ label: '纸张纹理', name: 'campusTexture', checked: isTextureEnabled(), onChange: (event) => setTextureEnabled(event.target.checked) });
  texture.node.classList.add('appearance-switch');
  texture.input.setAttribute('role', 'switch');
  return form([row.node, texture.node]);
}

function pairingSection() {
  if (view.code) {
    return el('div', { className: 'stack' }, [
      sectionTitle(copy.settings.pairCode, copy.settings.codeExpires),
      list([
        listRow({
          leading: el('div', { className: 'icon-box icon-box--sm' }, [icon('clock', 'sm')]),
          title: view.code,
          trailing: button('复制配对码', { onClick: async () => {
            try { await navigator.clipboard.writeText(String(view.code)); view.message = '配对码已复制'; }
            catch { view.message = '无法自动复制，请选中配对码手动复制'; }
            rerenderPage();
          } }),
        }),
      ]),
    ]);
  }
  return el('div', { className: 'stack' }, [
    sectionTitle(copy.settings.pairCode),
    button(copy.settings.pairCode, { variant: 'primary', block: true, iconName: 'device', onClick: createCode }),
  ]);
}

function devicesSection() {
  const devices = view.devices || [];
  return el('div', { className: 'stack' }, [
    sectionTitle(copy.settings.devices),
    list(
      devices.length
        ? devices.map((device) =>
            listRow({
              leading: el('div', { className: 'icon-box icon-box--sm' }, [icon('device', 'sm')]),
              title: device.name,
              meta: device.lastSeenAt || device.createdAt,
              trailing: button(copy.settings.revoke, { variant: 'sm', onClick: () => revoke(device.id) }),
            })
          )
        : [listRow({ leading: null, title: copy.settings.noDevices })],
    ),
  ]);
}

function semesterSection() {
  const semester = view.settings && view.settings.semester;
  if (!semester || !semester.code) return null;
  const { effective, manual } = semester;
  const marks = [];
  if (effective.source === 'calendar') {
    marks.push(badge(copy.settings.semesterFromCalendar, 'primary'));
  }
  if (manual && manual.state === 'expired') {
    marks.push(badge(copy.settings.semesterExpired));
  }

  if (semester.editable) {
    const input = textInput({
      type: 'date',
      name: 'semesterStart',
      value: effective.startDate || '',
    });
    return el('div', { className: 'stack' }, [
      sectionTitle(copy.settings.semesterStart),
      form([
        formRow({ label: copy.settings.semesterStart, control: input, error: view.error }),
        button(copy.common.confirm, {
          variant: 'primary',
          block: true,
          onClick: () => saveSemester(input),
        }),
      ]),
    ]);
  }

  return list([
    listRow({
      leading: el('div', { className: 'icon-box icon-box--sm' }, [icon('clock', 'sm')]),
      title: copy.settings.semesterStart,
      meta: effective.startDate || copy.common.unknown,
      trailing: marks.length ? trailingGroup(marks) : null,
    }),
  ]);
}

/* 自动续期凭据（ISS-DS-124）：只显示脱敏学号，删除入口在这里，
 * 用户不必记 API 也能撤回「把密码存在本机」这件事。 */
function credentialSection() {
  const credential = view.credential;
  if (!credential) return null;
  const saved = Boolean(credential.saved);
  return el('div', { className: 'stack' }, [
    sectionTitle(copy.settings.credentialTitle),
    list([
      listRow({
        leading: el('div', { className: 'icon-box icon-box--sm' }, [icon('lock', 'sm')]),
        title: copy.settings.credential,
        meta: saved ? credential.account : copy.settings.credentialHint,
        trailing: saved
          ? button(copy.settings.credentialClear, { variant: 'sm', onClick: deleteCredential })
          : badge(copy.settings.credentialNone),
      }),
    ]),
  ]);
}

function periodSection() {
  const profile = view.settings && view.settings.periodProfile;
  if (!profile) return null;
  const local = Boolean(state.access && state.access.isLocal);
  const label = profile.source === 'custom' ? copy.settings.periodCustom : copy.settings.periodDefault;
  const trailing = [badge(label, profile.source === 'custom' ? 'primary' : '')];
  if (local) trailing.push(icon('chevron-right', 'sm'));
  return list([
    listRow({
      leading: el('div', { className: 'icon-box icon-box--sm' }, [icon('clock', 'sm')]),
      title: copy.settings.period,
      meta: profile.active === 'winter' ? copy.settings.winter : copy.settings.summer,
      trailing: trailingGroup(trailing),
      onClick: local ? () => navigate('/settings/periods') : null,
    }),
  ]);
}

export function render() {
  const data = state.data || {};
  const access = state.access || {};
  const group = (title, name, children) => el('section', { className: 'settings-group' }, [
    el('h2', { className: 'settings-group__title' }, [icon(name, 'sm'), el('span', { text: title })]), ...children.filter(Boolean),
    children.some(Boolean) ? null : el('p', { className: 'card__meta', text: '暂无可用信息' }),
  ]);
  const content = [el('div', { className: 'settings-columns' }, [
    el('div', { className: 'stack' }, [
      group('同步与访问', 'refresh', [lanRow(access), access.isLocal ? pairingSection() : null]),
      group('学期信息', 'timetable', [semesterSection(), periodSection()]),
    ]),
    el('div', { className: 'stack' }, [
      group('账户与设备', 'user', [access.isLocal ? credentialSection() : null, access.isLocal ? devicesSection() : null]),
      group('外观', 'settings', [skyMotionSection()]),
    ]),
  ])];

  if (access.isLocal) {
    content.push(
      button(copy.settings.clear, {
        variant: 'danger',
        block: true,
        iconName: 'logout',
        onClick: () => {
          view.confirmClear = true;
          rerenderPage();
        },
      })
    );
  }

  if (view.message) {
    content.push(el('div', { className: 'card__meta', text: view.message }));
  }

  const root = shell({
    statusBar: statusBar(data),
    title: copy.settings.title,
    content,
    activeNav: 'settings',
  });

  if (view.confirmClear) {
    root.appendChild(
      overlay({
        title: copy.settings.clearTitle,
        text: copy.settings.clearText,
        actions: [
          button(copy.common.cancel, {
            onClick: () => {
              view.confirmClear = false;
              rerenderPage();
            },
          }),
          button(copy.common.confirm, { variant: 'danger', onClick: clearAll }),
        ],
      })
    );
  }
  return root;
}

export function enter() {
  if (view.devices === null) loadDevices();
  if (view.credential === null) loadCredential();
  loadSettings();
}
