/* API 客户端（接口设计 §1 / §2）：Bearer 令牌、统一错误包络。 */

import { copy } from './copy.js';

const TOKEN_KEY = 'siyuan.token';
const BASE = '/api/v1';

export class ApiError extends Error {
  constructor(status, code, message, fields = null) {
    super(message || copy.error.generic);
    this.status = status;
    this.code = code;
    this.fields = fields;
  }
}

export const tokenStore = {
  get() {
    try {
      return localStorage.getItem(TOKEN_KEY) || '';
    } catch (error) {
      return '';
    }
  },
  set(value) {
    try {
      localStorage.setItem(TOKEN_KEY, value);
    } catch (error) {
      /* 隐私模式下忽略 */
    }
  },
  clear() {
    try {
      localStorage.removeItem(TOKEN_KEY);
    } catch (error) {
      /* 忽略 */
    }
  },
};

export async function request(path, options = {}) {
  const headers = { accept: 'application/json' };
  const token = tokenStore.get();
  if (token) headers.authorization = `Bearer ${token}`;
  const init = { method: options.method || 'GET', headers };
  if (options.body !== undefined) {
    headers['content-type'] = 'application/json';
    init.body = JSON.stringify(options.body);
  }
  let response;
  try {
    response = await fetch(`${BASE}${path}`, init);
  } catch (error) {
    throw new ApiError(0, 'NETWORK', copy.error.network);
  }
  if (response.status === 204) return null;
  const text = await response.text();
  let payload = null;
  if (text) {
    try {
      payload = JSON.parse(text);
    } catch (error) {
      payload = null;
    }
  }
  if (!response.ok) {
    const error = payload && payload.error ? payload.error : {};
    throw new ApiError(
      response.status,
      error.code || 'UNKNOWN',
      error.message,
      error.fields || null
    );
  }
  return payload;
}

export const api = {
  access: () => request('/access'),
  bootstrap: () => request('/bootstrap'),
  status: () => request('/status'),
  floor: (floorId) => request(`/seats/floors/${encodeURIComponent(floorId)}`),
  sync: (sources) => request('/sync', { method: 'POST', body: sources ? { sources } : {} }),
  login: (username, password, remember = true) =>
    request('/auth/login', { method: 'POST', body: { username, password, remember } }),
  manualLogin: () => request('/auth/manual', { method: 'POST', body: {} }),
  job: (jobId) => request(`/auth/jobs/${encodeURIComponent(jobId)}`),
  credentials: () => request('/auth/credentials'),
  saveCredentials: (username, password) =>
    request('/auth/credentials', { method: 'PUT', body: { username, password } }),
  deleteCredentials: () => request('/auth/credentials', { method: 'DELETE' }),
  renew: () => request('/auth/renew', { method: 'POST', body: {} }),
  createPairingCode: () => request('/access/pairing-codes', { method: 'POST', body: {} }),
  pair: (code, deviceName) => request('/access/pair', { method: 'POST', body: { code, deviceName } }),
  devices: () => request('/access/devices'),
  revokeDevice: (deviceId) =>
    request(`/access/devices/${encodeURIComponent(deviceId)}`, { method: 'DELETE' }),
  settings: () => request('/settings'),
  saveSemesterStart: (payload) =>
    request('/settings/semester-start', { method: 'PUT', body: payload }),
  clearSemesterStart: () => request('/settings/semester-start', { method: 'DELETE' }),
  savePeriodProfile: (payload) =>
    request('/settings/period-profile', { method: 'PUT', body: payload }),
  clearPeriodProfile: () => request('/settings/period-profile', { method: 'DELETE' }),
  clearAll: () => request('/settings/clear', { method: 'POST', body: { confirm: 'CLEAR' } }),
};
