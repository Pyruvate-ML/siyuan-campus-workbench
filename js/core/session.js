/* 会话入口（REQ-001 / REQ-008）：判断哪个数据源需要重新登录，并带着返回路径跳登录页。
 *
 * 背景（ISS-DS-123）：会话按源各自过期（座位走 WebVPN，比学堂先失效）。旧实现里
 * 只有「整体未登录」才会被守卫送到登录页，单源过期时页面只显示空数据、没有任何登录
 * 入口，用户只能猜。这里把「哪一源需要登录」和「登录后回哪一页」收敛成两个小函数，
 * 页面不再各自拼导航。只做状态判断与跳转，不做业务判定（KD-02）。 */

import { navigate } from './router.js';
import { state } from './store.js';

export function sourceOf(data, id) {
  return ((data && data.sources) || []).find((source) => source.id === id) || null;
}

export function needsLogin(data, id) {
  const source = sourceOf(data, id);
  return Boolean(source && source.state === 'needs_login');
}

export function goLogin(next) {
  state.loginNext = next || '';
  navigate('/login');
}
