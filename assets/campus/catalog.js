import { el, icon } from '../../js/core/dom.js';
import { button, checkRow, formRow, textInput } from '../../js/templates/form-row.js';
import { badge } from '../../js/templates/badge.js';
import { progressBar, emptyState } from '../../js/templates/card.js';
import { segmented, selectInput } from '../../js/templates/filter-bar.js';
import { detailPanel } from '../../js/templates/workbench.js';
const root = document.getElementById('catalog');
const sprite = document.createElement('div');
sprite.setAttribute('aria-hidden', 'true');
sprite.innerHTML = await (await fetch('../../icons/sprite.svg')).text();
document.body.prepend(sprite);
const manifest = await (await fetch('manifest.json')).json();
const section = (title, children, className = 'catalog-grid') => el('section', { className: 'catalog-section' }, [el('h2', { text: title }), el('div', { className }, children)]);
const asset = (src, label) => el('a', { className: 'catalog-asset', href: src, target: '_blank', rel: 'noopener' }, [el('div', { className: 'catalog-preview' }, [el('img', { src, alt: label, loading: 'lazy' })]), el('strong', { text: label }), el('small', { text: src })]);
root.append(el('header', { className: 'catalog-header' }, [el('img', { src: 'brand/xjtu-logo-official.png', alt: '西安交通大学' }), el('h1', { text: '校园素材与组件库' }), el('p', { text: '独立素材 · 统一 Token · 可复用控件' }), el('a', { href: '/#/workbench', text: '返回学习工作台' })]));
const palette = ['xjtu-red','paper','paper-light','paper-deep','sand','sepia','ink','ink-muted','success','warning','danger'];
root.append(section('01 / 颜色 Token', palette.map(name => {
  const swatch = el('span', { className: 'catalog-swatch' });swatch.style.background = `var(--${name})`;
  return el('div', { className: 'catalog-token' }, [swatch, el('strong', { text: name }), el('small', { text: getComputedStyle(document.documentElement).getPropertyValue(`--${name}`).trim() })]);
})));
const message = el('p', { className: 'catalog-feedback', role: 'status', text: '操作控件可直接试用' });
const toggle = checkRow({ label: '纸张纹理', checked: true, onChange: event => { message.textContent = event.target.checked ? '纹理已开启' : '纹理已关闭'; } });
toggle.node.classList.add('appearance-switch');toggle.input.setAttribute('role', 'switch');
const showDetail = () => detailPanel({ title: '作业详情', eyebrow: '组件预览', fields: [['课程','系统分析实验'],['状态','待提交']], actions: [] });
root.append(section('02 / 按钮与交互', [
  button('主要按钮', { variant: 'primary', onClick: showDetail }), button('次要按钮', { onClick: () => { message.textContent = '次要操作已触发'; } }), button('禁用按钮', { disabled: true }), button('危险操作', { variant: 'danger', onClick: () => { message.textContent = '示例控件，不执行数据删除'; } }),
  badge('未提交','primary'),badge('正常','ok'),badge('临近截止','warn'),badge('已逾期','danger'),toggle.node,
  segmented([{value:'all',label:'全部'},{value:'pending',label:'未提交'},{value:'done',label:'已提交'}], 'all', value => { message.textContent = `选中：${value}`; }),
  formRow({label:'搜索作业', control:textInput({type:'search',placeholder:'输入作业名称'})}),
  selectInput([{value:'all',label:'全部课程'},{value:'analysis',label:'系统分析实验'}],'all', value => { message.textContent = `课程：${value}`; },'课程'),
  formRow({label:'学期开始日期',control:textInput({type:'date',value:'2026-09-14'})}),progressBar(.6),message,
], 'catalog-controls'));
root.append(section('03 / 官方标识', [asset('brand/xjtu-logo-official.png','校徽与校名 · 官方原始组合图')]));
root.append(section('04 / 独立校园插画', manifest.illustrations.files.map((file,index) => asset(`illustrations/${file}`, ({'campus-gate-sepia.png':'校园校门','campus-silhouette.png':'校园远景','ginkgo-branch.png':'银杏枝叶','main-building-sepia.png':'主楼','tengfei-tower-sepia.png':'塔 · 参考图装饰演绎'})[file] || file))));
root.append(section('05 / 纹理', manifest.textures.files.map(file => asset(`textures/${file}`,file))));
const icons = ['home','book','seat','assignment','settings','timetable','bell','search','user','check','clock','refresh','logout'];
root.append(section('06 / 统一线性图标', icons.map(name => el('a', { className:'catalog-icon',href:`icons/${name}.svg`,target:'_blank',rel:'noopener' }, [icon(name),el('span',{text:name})]))));
root.append(section('07 / 空状态', [emptyState({iconName:'timetable',text:'今日无课'}),emptyState({iconName:'assignment',text:'暂无作业'}),emptyState({iconName:'seat',text:'暂无座位数据'})]));
