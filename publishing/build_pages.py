"""Build a GitHub Pages preview from the loopback demo service on port 8096."""
import json
import shutil
import sys
from pathlib import Path
from urllib.request import urlopen

root = Path(__file__).resolve().parents[1]
output = Path(sys.argv[1]).resolve()
web = root / 'src/web'


def read(route):
    with urlopen('http://127.0.0.1:8096/api/v1' + route, timeout=20) as response:
        return json.load(response)


def replace(filename, old, new):
    file = output / filename
    source = file.read_text(encoding='utf-8')
    if source.count(old) != 1:
        raise ValueError(f'Expected one match in {filename}')
    file.write_text(source.replace(old, new), encoding='utf-8')


if read('/health')['mode'] != 'demo':
    raise SystemExit('Start an isolated --demo instance on port 8096.')
bootstrap = read('/bootstrap')
assert bootstrap['mode'] == 'demo' and bootstrap['session']['account'] is None
data = {'/bootstrap': bootstrap, '/status': read('/status'), '/settings': read('/settings'),
        '/auth/credentials': {'saved': False}, '/access/devices': []}
data['/settings']['semester']['editable'] = False
for floor in bootstrap['library']['floors']:
    route = '/seats/floors/' + floor['id']
    data[route] = read(route)

output.mkdir(parents=True, exist_ok=True)
for folder in ['js', 'icons', 'styles', 'assets/campus']:
    shutil.copytree(web / folder, output / folder, dirs_exist_ok=True)
shutil.copy2(web / 'index.html', output / 'index.html')
shutil.copy2(root / 'publishing/pages-preview.js', output / 'js/core/pages-preview.js')
api = output / 'js/core/api.js'
source = api.read_text(encoding='utf-8')
start = source.index('export async function request(')
end = source.index('export const api =', start)
api.write_text(source[:start] + "import { previewRequest as request } from './pages-preview.js';\nexport { request };\n" + source[end:], encoding='utf-8')
replace('js/main.js', "if (access.isLocal && access.session !== 'none')", "if (access.paired && access.session !== 'none')")
replace('js/main.js', 'const access = state.access;', "if (['login', 'pair', 'periods'].includes(route.name)) return { name: 'settings', params: {} };\n  const access = state.access;")
replace('js/templates/shell.js', "[sync, withNav ?", "[el('span', { className: 'badge', text: '演示数据' }), sync, withNav ?")
(output / 'demo-data.json').write_text(json.dumps(data, ensure_ascii=False), encoding='utf-8')
(output / '.nojekyll').touch()
