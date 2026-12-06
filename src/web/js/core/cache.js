/* 本地缓存：首屏先用缓存渲染（G5 ≤ 1.2 s），随后用最新数据替换。 */

const KEY = 'siyuan.cache';
const MAX_AGE = 24 * 60 * 60;

export const cache = {
  read() {
    try {
      const raw = localStorage.getItem(KEY);
      if (!raw) return null;
      const data = JSON.parse(raw);
      if (!data || !data.savedAt) return null;
      if (Date.now() / 1000 - data.savedAt > MAX_AGE) return null;
      return data.payload;
    } catch (error) {
      return null;
    }
  },
  write(payload) {
    try {
      localStorage.setItem(KEY, JSON.stringify({ savedAt: Date.now() / 1000, payload }));
    } catch (error) {
      /* 配额不足时忽略：缓存只是加速 */
    }
  },
  clear() {
    try {
      localStorage.removeItem(KEY);
    } catch (error) {
      /* 忽略 */
    }
  },
};
