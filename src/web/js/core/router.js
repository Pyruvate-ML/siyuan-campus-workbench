/* 路由（hash）：路由守卫在 main.js 统一处理（界面设计 §9）。 */

const ROUTES = [
  { name: 'workbench', pattern: /^\/workbench$/ },
  { name: 'assignments', pattern: /^\/assignments$/ },
  { name: 'seats', pattern: /^\/seats$/ },
  { name: 'floor', pattern: /^\/seats\/([^/]+)$/ },
  { name: 'timetable', pattern: /^\/timetable$/ },
  { name: 'login', pattern: /^\/login$/ },
  { name: 'periods', pattern: /^\/settings\/periods$/ },
  { name: 'settings', pattern: /^\/settings$/ },
  { name: 'pair', pattern: /^\/pair$/ },
];

export function parse(hash) {
  const raw = (hash || '').replace(/^#/, '') || '/workbench';
  const [path, queryString] = raw.split('?');
  const query = new URLSearchParams(queryString || '');
  const params = (match) => ({
    floorId: match && match[1] ? decodeURIComponent(match[1]) : null,
    course: query.get('course'),
  });
  for (const route of ROUTES) {
    const match = route.pattern.exec(path);
    if (match) {
      return { name: route.name, params: params(match) };
    }
  }
  return { name: 'assignments', params: params(null) };
}

export function current() {
  return parse(window.location.hash);
}

export function navigate(path, options = {}) {
  const target = `#${path}`;
  if (window.location.hash === target) {
    // hash 相同不代表界面已是该路由：路由守卫会改写实际渲染（未登录时首屏被改写成
    // 登录页，而地址栏 hash 仍是 #/assignments）。此时必须重新走一次守卫渲染，
    // 否则登录成功后 navigate('/assignments') 会因 hash 相同直接返回，页面停在登录页。
    window.dispatchEvent(new HashChangeEvent('hashchange'));
    return;
  }
  window.location.hash = target;
}

export function onChange(handler) {
  window.addEventListener('hashchange', () => handler(current()));
  return () => handler(current());
}
