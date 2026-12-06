/* 登录页（界面设计 §9，REQ-001 / REQ-008）：密码只提交给本机后端，不落盘、不回填。 */

import { el, icon } from '../core/dom.js';
import { api } from '../core/api.js';
import { copy } from '../core/copy.js';
import { rerender as rerenderPage } from '../core/render.js';
import { navigate } from '../core/router.js';
import { loadAccess, loadBootstrap, state } from '../core/store.js';
import { badge } from '../templates/badge.js';
import { emptyState } from '../templates/card.js';
import { button, checkRow, form, formRow, textInput } from '../templates/form-row.js';
import { shell } from '../templates/shell.js';

// remember：勾选后由后端保存到本机（DPAPI 加密），会话过期时自动重登（ISS-DS-124）
const view = { running: false, captcha: false, error: '', remember: true };

function sleep(ms) {
  return new Promise((resolve) => {
    setTimeout(resolve, ms);
  });
}

async function waitJob(jobId) {
  for (let attempt = 0; attempt < 120; attempt += 1) {
    const job = await api.job(jobId);
    if (job.state !== 'running') return job;
    await sleep(1000);
  }
  return { state: 'failed', message: copy.login.failed };
}

function submitWith(userInput, passInput, rememberInput) {
  return async () => {
    const username = userInput.value.trim();
    const password = passInput.value;
    // 先取值再重渲染：重渲染会换掉整棵表单，旧节点不应再被读
    const remember = Boolean(rememberInput && rememberInput.checked);
    view.remember = remember;
    if (!username) {
      view.error = copy.login.userRequired;
      rerenderPage();
      return;
    }
    if (!password) {
      view.error = copy.login.passwordRequired;
      rerenderPage();
      return;
    }
    view.running = true;
    view.error = '';
    view.captcha = false;
    rerenderPage();
    try {
      const accepted = await api.login(username, password, remember);
      passInput.value = '';
      const job = await waitJob(accepted.jobId);
      if (job.state === 'succeeded') {
        await loadAccess();
        await loadBootstrap({ useCache: false });
        // 从座位/课表页跳来时回到原页面（ISS-DS-123），默认仍是作业页
        const next = state.loginNext;
        state.loginNext = null;
        navigate(next || '/assignments');
        return;
      }
      if (job.state === 'captcha') {
        view.captcha = true;
        view.error = job.message || copy.login.captcha;
      } else {
        view.error = job.message || copy.login.failed;
      }
    } catch (error) {
      view.error = error.message || copy.login.failed;
    } finally {
      view.running = false;
      rerenderPage();
    }
  };
}

async function manualLogin() {
  try {
    await api.manualLogin();
    view.error = copy.login.captcha;
  } catch (error) {
    view.error = error.message;
  }
  rerenderPage();
}

export function render() {
  const access = state.access || {};
  const content = [];

  if (access.isLocal === false) {
    content.push(emptyState({ iconName: 'lock', text: copy.login.localOnly }));
  } else {
    const userInput = textInput({ name: 'username', autocomplete: 'username' });
    const passInput = textInput({ name: 'password', type: 'password', autocomplete: 'current-password' });
    const remember = checkRow({
      label: copy.login.remember,
      hint: copy.login.rememberHint,
      name: 'remember',
      checked: view.remember,
      onChange: (event) => {
        // 只记状态，不重渲染：否则正在输入的学号密码会被清掉
        view.remember = Boolean(event.target.checked);
      },
    });
    const submit = button(copy.login.submit, {
      variant: 'primary',
      block: true,
      disabled: view.running,
      onClick: submitWith(userInput, passInput, remember.input),
    });
    const panel = [
      form([
        formRow({ label: copy.login.user, control: userInput, error: view.error }),
        formRow({ label: copy.login.password, control: passInput, error: '' }),
        remember.node,
        submit,
      ]),
    ];
    if (view.captcha) {
      panel.push(
        el('div', { className: 'inline' }, [
          badge(copy.login.captcha, 'warn', 'alert'),
          button(copy.login.manual, { onClick: manualLogin }),
        ])
      );
    }
    content.push(
      el('div', { className: 'login' }, [
        el('div', { className: 'login__brand' }, [
          el('span', { className: 'login__brand-mark', 'aria-hidden': 'true' }, icon('book')),
          el('span', { className: 'login__brand-name', text: copy.common.brand }),
        ]),
      ].concat(panel))
    );
  }

  return shell({
    statusBar: null,
    title: copy.login.title,
    content,
    activeNav: '',
    withNav: false,
  });
}
