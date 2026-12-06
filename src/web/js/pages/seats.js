/* 座位页（界面设计 §9，REQ-017 / REQ-020）：楼层按空座率降序，点击进入楼层。
 *
 * 会话口径（ISS-DS-123 / ISS-DS-124）：座位走 WebVPN，比学堂先过期。过期时若本机存了
 * 学号密码，后端会自己重登一次，这里只负责把「正在自动登录」如实显示出来，不让用户
 * 以为页面坏了；自动登录失败才退回手动入口，并给出失败原因（不含密码）。 */

import { copy } from '../core/copy.js';
import { el, icon } from '../core/dom.js';
import { percentText } from '../core/format.js';
import { rerender } from '../core/render.js';
import { navigate } from '../core/router.js';
import { goLogin, needsLogin } from '../core/session.js';
import { refresh, state } from '../core/store.js';
import { badge } from '../templates/badge.js';
import { card, emptyState, emptyText, metaText, progressBar, stat } from '../templates/card.js';
import { button } from '../templates/form-row.js';
import { refreshButton, shell } from '../templates/shell.js';
import { statusBar } from '../templates/status-bar.js';

function loginAction(label) {
  return button(label, {
    variant: 'primary',
    iconName: 'lock',
    onClick: () => goLogin('/seats'),
  });
}

export function render() {
  const data = state.data || {};
  const library = data.library;
  // 只有「这一源明确需要登录」才给登录入口；其它失败（超时、部分未读取）走刷新
  const loginNeeded = needsLogin(data, 'library');
  const renewal = (data.session && data.session.renewal) || null;
  const renewing = Boolean(loginNeeded && renewal && renewal.state === 'running');
  const renewFailed = Boolean(loginNeeded && renewal && renewal.state === 'failed' && renewal.message);

  const actions = [
    // 自动登录期间也禁用刷新：那时点刷新只会再打一次失效会话
    refreshButton(copy.common.refresh, () => refresh().then(rerender), state.refreshing || renewing),
  ];
  if (renewing) actions.unshift(badge(copy.seats.renewing, 'warn', 'clock'));
  if (loginNeeded && !renewing) actions.push(loginAction(copy.common.relogin));

  const content = [];
  const floors = (library && library.floors) || [];
  if (!floors.length) {
    if (renewing) {
      content.push(emptyState({ iconName: 'clock', text: copy.seats.renewing }));
    } else if (loginNeeded) {
      content.push(
        emptyState({
          iconName: 'lock',
          text: copy.seats.needLogin,
          action: loginAction(copy.common.login),
        })
      );
    } else {
      content.push(emptyState({ iconName: 'seat', text: copy.seats.empty }));
    }
    if (renewFailed) content.push(emptyText(renewal.message));
  } else {
    const read = floors.reduce((sum, f) => sum + (Number(f.readTotal) || 0), 0);
    const available = floors.reduce((sum, f) => sum + (Number(f.available) || 0), 0);
    const unknown = floors.reduce((sum, f) => sum + (Number(f.unknown) || 0), 0);
    content.push(el('div', { className: 'seat-summary' }, [
      ['可用座位', available], ['已占用', Math.max(0, read - unknown - available)], ['已读取座位', read], ['状态未知', unknown],
    ].map(([label, value]) => el('div', { className: 'seat-stat' }, [stat(value, label)]))));
    const floorList = el('div', { className: 'seat-floor-list' });
    floors.forEach((floor) => {
      const rateText = typeof floor.rate === 'number' ? percentText(floor.rate) : copy.common.unknown;
      const variant = typeof floor.rate !== 'number' ? 'warn' : floor.rate >= 0.3 ? 'ok' : floor.rate >= 0.1 ? 'warn' : 'danger';
      // 展示口径（REQ-017）= 空座 / 已读取；判定口径（REQ-018）= rate 的分母不含未知，
      // 未知条数单列一行，避免同一张卡片上两个分母对不上（规则决策记录 RD-02）。
      const body = [stat(`${floor.available} / ${floor.readTotal}`, copy.seats.metric)];
      if (floor.unknown > 0) body.push(metaText(`${copy.seats.unknownCount}：${floor.unknown}`));
      const progress = progressBar(floor.rate);
      progress.classList.add(`progress--${variant}`);
      body.push(progress);
      const floorCard = card({
          title: floor.name,
          trailing: badge(`${rateText} 空座 · ${typeof floor.rate !== 'number' ? '状态未知' : variant === 'ok' ? '空座充足' : variant === 'warn' ? '空座较少' : '座位紧张'}`, variant, 'seat'),
          body,
          footer: floor.coverage === 'partial' ? copy.seats.partialTip : null,
          onClick: () => navigate(`/seats/${floor.id}`),
        });
      floorCard.classList.add('seat-floor');
      floorCard.querySelector('.card__header').appendChild(icon('chevron-right', 'sm'));
      floorList.appendChild(floorCard);
    });
    content.push(floorList);
  }

  return shell({
    statusBar: statusBar(data),
    title: copy.seats.title,
    actions,
    content,
    activeNav: 'seats',
  });
}
