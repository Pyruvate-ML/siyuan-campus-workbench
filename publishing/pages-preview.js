// GitHub Pages serves a fixed snapshot of the built-in demo adapters.
let snapshot;

export async function previewRequest(path, options = {}) {
  if (path === '/access') {
    return { isLocal: false, paired: true, lanEnabled: false, session: 'active' };
  }
  if (path === '/sync') return { accepted: [], skipped: [] };
  if (options.method && options.method !== 'GET') {
    throw new Error('请在 Windows 本机版进行账户与设备管理。');
  }
  if (!snapshot) {
    const response = await fetch(new URL('../../demo-data.json', import.meta.url));
    if (!response.ok) throw new Error('演示数据加载失败');
    snapshot = await response.json();
  }
  if (!(path in snapshot)) throw new Error('未找到演示数据');
  return structuredClone(snapshot[path]);
}
