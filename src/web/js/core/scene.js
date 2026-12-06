/* Local appearance preferences; independent from business data. */
const STORAGE_KEY = 'sky.motion';
const TEXTURE_KEY = 'campus.texture';
function read(key) { try { return localStorage.getItem(key) !== 'off'; } catch { return true; } }
function write(key, value) { try { localStorage.setItem(key, value ? 'on' : 'off'); } catch {} sync(); }
export function isSkyMotionEnabled() { return read(STORAGE_KEY); }
export function setSkyMotionEnabled(value) { write(STORAGE_KEY, value); }
export function isTextureEnabled() { return read(TEXTURE_KEY); }
export function setTextureEnabled(value) { write(TEXTURE_KEY, value); }
function sync() {
  const reduced = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  document.body.classList.toggle('sky--paused', !isSkyMotionEnabled() || reduced || document.hidden);
  document.body.classList.toggle('textures--off', !isTextureEnabled());
}
export function initSky() {
  window.matchMedia('(prefers-reduced-motion: reduce)').addEventListener('change', sync);
  document.addEventListener('visibilitychange', sync);
  sync();
}
