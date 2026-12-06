/* 配对页（界面设计 §9，REQ-002）：局域网设备用一次性配对码换取只读令牌。 */

import { api, tokenStore } from '../core/api.js';
import { copy } from '../core/copy.js';
import { rerender as rerenderPage } from '../core/render.js';
import { navigate } from '../core/router.js';
import { loadAccess, loadBootstrap } from '../core/store.js';
import { button, form, formRow, textInput } from '../templates/form-row.js';
import { shell } from '../templates/shell.js';

const view = { error: '', running: false };

function submit(codeInput) {
  return async () => {
    const code = codeInput.value.trim();
    if (code.length !== 6) {
      view.error = copy.pair.invalid;
      rerenderPage();
      return;
    }
    view.running = true;
    view.error = '';
    rerenderPage();
    try {
      const result = await api.pair(code, copy.pair.deviceName);
      tokenStore.set(result.token);
      await loadAccess();
      await loadBootstrap({ useCache: false });
      navigate('/assignments');
    } catch (error) {
      view.error = error.message || copy.pair.failed;
    } finally {
      view.running = false;
      rerenderPage();
    }
  };
}

export function render() {
  const codeInput = textInput({ name: 'code', placeholder: copy.pair.code, autocomplete: 'one-time-code' });
  const submitButton = button(copy.pair.submit, {
    variant: 'primary',
    block: true,
    disabled: view.running,
    onClick: submit(codeInput),
  });

  return shell({
    statusBar: null,
    title: copy.pair.title,
    content: [form([formRow({ label: copy.pair.code, control: codeInput, error: view.error }), submitButton])],
    activeNav: '',
    withNav: false,
  });
}
