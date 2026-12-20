const $ = id => document.getElementById(id),
    esc = s => String(s ?? '').replace(/[&<>"']/g, x => ({
        '&': '&amp;',
        '<': '&lt;',
        '>': '&gt;',
        '"': '&quot;',
        "'": '&#39;'
    } [x])),
    fmt = n => n == null ? '—' : (n / 100).toLocaleString('zh-CN', {
        minimumFractionDigits: n % 100 ? 2 : 0,
        maximumFractionDigits: 2
    }),
    opt = (v, t) => '<option value="' + esc(v) + '">' + esc(t) + '</option>',
    options = (list, all) => opt('', all) + [...new Set(list)].map(v => opt(v, v)).join(''),
    tbl = (head, rows) => '<table><tr>' + head.map(x => '<th>' + esc(x) + '</th>').join('') + '</tr>' + rows.map(r => '<tr>' + r.map(x => '<td>' + x + '</td>').join('') + '</tr>').join('') + '</table>'
let ready = false,
    focus = '',
    item = '',
    turns = [];
let token = '',
    shops = [],
    last, offset = 0,
    files = [],
    pending = false
async function api(action, data = {}) {
    let r = await fetch('/api/' + action, {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json'
            },
            body: JSON.stringify({
                token,
                ...data
            })
        }),
        a = await r.json();
    if (!r.ok) throw Error(a.error || '请求失败');
    return a
}
async function work(fn) {
    if (pending) return;
    pending = true;
    $('error').textContent = '';
    $('busy').hidden = false;
    document.body.classList.add('wait');
    try {
        await fn()
    } catch (e) {
        if ($('drawer').open) $('status').textContent = e.message;
        else if ($('panel').open) $('content').textContent = e.message;
        else $('error').textContent = e.message;
        window.scrollTo(0, 0)
    } finally {
        pending = false;
        $('busy').hidden = true;
        document.body.classList.remove('wait')
    }
}

function shoplist() {
    $('shop').innerHTML = options(shops.filter(s => !$('platform').value || s[0] == $('platform').value).map(s => s[1]), '全部店铺')
}

function resetFiles() {
    ready = false;
    files = [];
    $('maps').replaceChildren();
    $('files').value = '';
    $('ok').checked = false
}

function openBook(r, demo) {
    item = '';
    focus = '';
    turns = [];
    $('history').hidden = !r.history;
    token = r.token;
    shops = r.shops;
    offset = 0;
    $('platform').innerHTML = options(shops.map(s => s[0]), '全部平台');
    shoplist();
    $('period').selectedIndex = 0
    $('audit').innerHTML = tbl(['来源', '平台', '店铺', '类型', '有效', '跳过', '去重'], r.audit.map(x => [x.source, esc(x.platform), esc(x.shop), x.kind, x.ok, x.skip, x.duplicates]))
    $('notes').textContent = r.notes.join(' ');
    $('mode').textContent = demo ? '模拟数据' : '本机账本';
    $('model').textContent = r.model ? '已配置本地模型' : '规则模式'
    $('importer').hidden = true;
    tab = 'home';
    metric = r.metric;
    dim = 4;
    context = null;
    $('records').replaceChildren();
    $('chat').replaceChildren();
    $('search').value = '';
    resetFiles();
    $('q').value = '';
    render(r)
}

function fieldbox(f, meta, box) {
    let kind = box.querySelector('.kind').value
    box.querySelector('.fields').innerHTML = meta.types[kind].map(k => '<label>' + meta.labels[k] + (meta.required[kind].includes(k) ? ' *' : '') + '<select data-field="' + k + '">' + opt('', '未映射') + meta.heads.map((v, i) => opt(i, (i + 1) + ' · ' + v)).join('') + '</select></label>').join('')
    box.querySelectorAll('[data-field]').forEach(el => el.value = meta.map[el.dataset.field] ?? '')
}
async function preview(f, box) {
    box.querySelector('.fields').replaceChildren();
    f.meta = null
    let meta = await api('preview', {
        name: f.name,
        data: f.data,
        sheet: f.sheet,
        header: f.header
    });
    f.meta = meta
    let sheet = box.querySelector('.sheet'),
        head = box.querySelector('.head'),
        kind = box.querySelector('.kind')
    sheet.innerHTML = meta.sheets.map((s, i) => opt(i, s)).join('');
    sheet.hidden = !meta.sheets.length;
    sheet.value = f.sheet
    head.value = f.header = meta.header;
    kind.value = meta.map.rid != null ? '退款' : meta.map.id == null && meta.map.cost != null ? '成本' : '订单'
    sheet.onchange = () => work(async () => {
        f.sheet = +sheet.value;
        f.header = 0;
        await preview(f, box)
    })
    head.onchange = () => work(async () => {
        f.header = +head.value;
        await preview(f, box)
    })
    kind.onchange = () => fieldbox(f, meta, box);
    fieldbox(f, meta, box)
}
$('files').onchange = () => work(async () => {
    let list = [...$('files').files];
    resetFiles()
    if (list.length > 16 || list.reduce((s, f) => s + f.size, 0) > 42 * 1024 ** 2 || list.some(f => f.size > 20 * 1024 ** 2)) throw Error('最多 16 张表，每张 20 MB，合计 42 MB')
    for (let file of list) {
        let box = document.createElement('article'),
            platform = file.name.match(/淘宝|天猫|抖音|京东|拼多多|快手|小红书/)?.[0] || ''
        box.innerHTML = '<b>表' + (files.length + 1) + ' · ' + esc(file.name) + '</b><div class="flex"><select class="sheet"></select><label>表头行 <input type="number" class="head" min="1" max="25" style="width:67px"></label><select class="kind"><option>订单</option><option>退款</option><option>成本</option></select><input class="platform" placeholder="平台" value="' + esc(platform) + '"><input class="store" placeholder="店铺名称"><select class="unit"><option>元</option><option>分</option></select></div><div class="fields"></div>'
        $('maps').append(box)
        let data = await new Promise((resolve, reject) => {
            let reader = new FileReader();
            reader.onload = () => resolve(reader.result.split(',')[1]);
            reader.onerror = () => reject(Error('读取失败'));
            reader.readAsDataURL(file)
        })
        let f = {
            name: file.name,
            data,
            sheet: 0,
            header: 0,
            box
        };
        files.push(f);
        await preview(f, box)
    }
    ready = true
})
$('maps').oninput = () => $('ok').checked = false
$('submit').onclick = () => work(async () => {
    if (!ready || !$('ok').checked || !files.length || files.some(f => !f.meta)) throw Error('请选择完整报表并勾选确认')
    let bundle = files.map(({
        name,
        data,
        sheet,
        header,
        box
    }) => {
        let v = c => box.querySelector('.' + c).value;
        return {
            name,
            data,
            sheet,
            header,
            platform: v('platform'),
            shop: v('store'),
            unit: v('unit'),
            kind: v('kind'),
            map: Object.fromEntries([...box.querySelectorAll('[data-field]')].map(x => [x.dataset.field, x.value]))
        }
    })
    openBook(await api('import', {
        files: bundle
    }), false);
    window.scrollTo(0, 0)
})
let tab = 'home',
    metric = 'net',
    dim = 4,
    context = null
const labels = {
    net: '净收',
    paid: '实付',
    refund: '成功退款',
    margin: '贡献余额'
}
const signed = x => x == null ? '—' : (x > 0 ? '+' : '') + fmt(x)
const params = () => ({
    month: $('month').value,
    platform: $('platform').value,
    shop: $('shop').value,
    year: !!$('period').selectedIndex,
    dim,
    metric,
    search: tab === 'products' ? $('search').value.trim() : ''
})

function layout() {
    const overview = ['home', 'products'].includes(tab)
    document.querySelectorAll('[data-tab]').forEach(el => {
        el.classList.toggle('on', el.dataset.tab === tab);
        if (el.dataset.tab === tab) $('title').textContent = el.textContent
    })
    $('filters').hidden = $('report').hidden = !overview
    for (let id of ['records', 'sources']) $(id).hidden = tab !== id
    $('charts').hidden = $('switch').hidden = tab === 'products'
    $('search').hidden = tab !== 'products'
    if (tab === 'records') records()
}

function query(start = 0) {
    work(async () => {
        const r = await api('report', {
            ...params(),
            offset: start
        })
        offset = start;
        render(r)
    })
}

function render(r) {
    last = r;
    layout()
    $('month').innerHTML = r.trend.map(t => opt(t.month, t.month)).join('')
    $('month').value = r.month
    $('warning').textContent = r.warnings.join(' ')
    let prev = $('period').selectedIndex ? '去年同期' : '上月'
    $('metrics').innerHTML = Object.entries(labels).map(([k, label]) => {
        const a = r.current[k],
            b = r.previous[k],
            d = a == null || b == null ? null : a - b
        return '<button data-k="' + k + '" class="' + (metric === k ? 'on' : '') + '">' + label + '（元）<b class="amount">' + fmt(a) + '</b><small>较' + prev + '　<i style="color:' + (!d ? 'inherit' : (k === 'refund' ? d > 0 : d < 0) ? '#b64b1a' : '#137255') + '">' + signed(d) + '</i></small></button>'
    }).join('')
    $('chartTitle').textContent = '累计' + labels[metric] + '（元）'
    $('legend').innerHTML = '<span class="dot"></span>本月　<span class="dot pale"></span>' + prev
    draw(r)
    const t = r.alert
    $('signal').innerHTML = '<h2>退款排查</h2>' + (t ? '<div><h3>' + esc(t.key.slice(0, 3).join(' · ')) + '</h3><p>本月 ' + t.count + ' 笔，共 ' + fmt(t.amount) + ' 元' + (t.change == null ? '' : '，较' + prev + ' ' + signed(t.change) + ' 元') + '</p></div><div>' + t.reasons.map(([why, n], i) => '<div class="row">' + esc(why) + '<b>' + n + ' 笔</b></div><div class="line"><span class="' + (i ? 'second' : '') + '" style="width:' + 100 * n / t.count + '%"></span></div>').join('') + '</div><button class="link" id="refunds">查看 ' + t.count + ' 笔退款 →</button>' : '<p>' + (r.current.refund == null ? '缺少退款数据' : '本月无成功退款') + '</p>')
    if (t) $('refunds').onclick = () => orders(t.key, true)
    $('tableTitle').textContent = labels[metric] + '变动明细'
    document.querySelectorAll('[data-dim]').forEach(b => b.classList.toggle('on', +b.dataset.dim === dim))
    $('table').innerHTML = tbl([{
        1: '平台',
        2: '平台 / 店铺',
        4: '平台 / 店铺 / 商品'
    } [dim], prev + '（元）', '本月（元）', '变化（元）', '退款占比', ''], r.groups.map((g, i) => [esc(g.key.filter(Boolean).join(' · ')), fmt(g.previous[metric]), fmt(g.current[metric]), '<b>' + signed(g.delta) + '</b>', g.current.rate == null ? '—' : g.current.rate.toFixed(1) + '%', '<button class="link" data-row="' + i + '">查订单</button>']))
    $('count').textContent = '共 ' + r.total + ' 组' + (r.total > 50 ? ' · 第 ' + (offset / 50 + 1) + ' 页' : '')
    $('pages').hidden = r.total <= 50;
    $('back').disabled = !offset;
    $('next').disabled = offset + 50 >= r.total
}

function draw(r) {
    const series = r.daily.map((days, i) => {
        if ((i ? r.previous : r.current)[metric] == null) return []
        let n = 0;
        return days.map(d => n += d[metric] ?? 0)
    })
    if (!series[0].length) {
        $('chart').textContent = '本月缺少计算所需字段';
        return
    }
    let min = Math.min(0, ...series.flat()),
        max = Math.max(0, ...series.flat()),
        step = Math.max(100, Math.ceil((max - min) / 40000) * 10000)
    if (max - min < 40000) step = Math.max(1, Math.ceil((max - min) / 4))
    const end = Math.max(...r.daily.map(a => a.length)),
        x = d => 64 + (d - 1) * 541 / (end - 1),
        y = n => 185 - 158 * (n - min) / (step * 4)
    let svg = '<svg class="plot" viewBox="0 0 630 218" font-size="12" fill="#69778a">'
    for (let j = 0; j <= 4; j++) {
        let n = min + j * step;
        svg += '<path d="M64 ' + y(n) + 'h541" stroke="#e8edf2"/><text x="55" y="' + (y(n) + 4) + '" text-anchor="end">' + (n / 100).toLocaleString('zh-CN', {
            notation: 'compact',
            maximumFractionDigits: 2
        }) + '</text>'
    }
    for (let d of [1, 5, 10, 15, 20, 25, end]) svg += '<text x="' + x(d) + '" y="209" text-anchor="middle">' + d + '日</text>'
    for (let i of [1, 0]) svg += '<polyline points="' + series[i].map((v, j) => x(j + 1) + ',' + y(v)).join(' ') + '" stroke="' + (i ? '#a5b5ce' : '#205ce1') + '" stroke-width="2.7" fill="none"/>'
    for (let d = 1; d <= end; d++) svg += '<rect x="' + (x(d) - 9) + '" width="18" height="190" fill="transparent"><title>' + d + '日 · 本月 ' + fmt(series[0][d - 1]) + ' / 对比期 ' + fmt(series[1][d - 1]) + '</title></rect>'
    $('chart').innerHTML = svg + '</svg>'
}

function show(title, html) {
    $('heading').textContent = title;
    $('content').innerHTML = html
    if (!$('panel').open) $('panel').showModal()
    $('panel').scrollTop = 0
}

function orders(key, refundOnly = false, page = 0, scope = params()) {
    work(async () => {
        const r = await api('report', {
            ...scope,
            dim: key.length,
            key,
            refundOnly,
            page
        })
        show(key.filter(Boolean).join(' · ') + ' ｜ ' + (refundOnly ? '本月退款' : '两期订单') + ' ' + r.total + ' 笔', '<div class="scroll">' + tbl(['日期', '订单尾号', '实付', '退款', '原因', '订单表·行', '售后表·行', '成本表·行'], r.rows.map(t => [t.day, esc(t.ref), fmt(t.paid), fmt(t.refund), esc(t.reason), t.source, t.refundSources.join('、'), t.costSource || '—'])) + '</div>' + [page - 1, page + 1].filter(n => n >= 0 && n * 50 < r.total).map(n => '<button data-page="' + n + '">' + (n < page ? '上一页' : '下一页') + '</button>').join(''))
        $('content').querySelectorAll('[data-page]').forEach(b => b.onclick = () => orders(key, refundOnly, +b.dataset.page, scope))
    })
}

function save(r, question = '') {
    const a = document.createElement('a')
    const body = [$('mode').textContent, question, r.month + ' / ' + r.prev, r.answer || r.summary, ...r.warnings, ...r.drivers, '当前页 · ' + labels[r.metric], ...r.groups.map(g => g.key.join(' / ') + '　' + fmt(g.current[r.metric]) + '　变化 ' + signed(g.delta)), r.knowledge || ''].join('\n')
    a.href = URL.createObjectURL(new Blob([body], {
        type: 'text/plain'
    }));
    a.download = '回声-' + r.month + '.txt';
    a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 5000)
}

function scopeName(p) {
    return [p.month || last.month, p.year ? '同比' : '环比', p.platform || '全部平台', p.shop, p.item].filter(Boolean).join(' · ')
}

function card(t, i) {
    const r = t.r
    const lines = r.answer.split('。')
    const impact = Object.entries(r.parts).sort((a, b) => a[1] - b[1])
    const sum = impact.reduce((v, x) => v + x[1], 0)
    const share = sum && impact.every(x => x[1] * sum >= 0)
    let html = '<p>' + esc(lines.slice(0, 2).join('。')) + '。</p>'
    if (r.focus === r.metric && impact.length > 1) {
        html += tbl(['影响项', '金额（元）', ...(share ? ['占比'] : [])], impact.map(([key, v]) => [({
            paid: '实付变化',
            refund: '退款变化',
            cost: '成本变化',
            fee: '费用变化'
        })[key], signed(v), ...(share ? [(v / sum * 100).toFixed(1) + '%'] : [])]))
    }
    if (r.leaders.length && lines[2]) html += '<p>' + esc(lines[2]) + '。</p>'
    if (r.answer.includes('当前范围退款原因')) html += '<p class="muted">' + esc(r.answer.slice(r.answer.indexOf('当前范围退款原因')).split('。')[0]) + '</p>'
    if (r.warnings.length) html += '<p class="muted">' + esc(r.warnings.join(' ')) + '</p>'
    return '<article><small>' + esc(scopeName(r.scope)) + '</small><h3>' + esc(t.q) + '</h3>' + html + '<div class="flex"><button class="link" data-proof="' + i + '">计算依据</button><button class="link" data-save="' + i + '">导出</button>' + (r.leaders.length ? '<button class="link" data-orders="' + i + '">查首项订单</button>' : '') + '</div></article>'
}

function records() {
    $('records').innerHTML = '<h2>本次账本 · ' + turns.length + ' 条</h2>' + (turns.length ? turns.map(card).reverse().join('') : '<p class="muted">暂无记录。使用「问数据」后会显示在这里。</p>')
}

function chat() {
    $('scope').textContent = scopeName(context || params())
    $('chat').innerHTML = turns.map(card).slice(-4).join('')
    $('drawer').scrollTop = $('drawer').scrollHeight
}

function ask() {
    if (!last || pending) return
    $('status').textContent = '';
    $('drawer').showModal();
    chat();
    $('q').focus()
}
$('ask').onsubmit = e => {
    e.preventDefault()
    let q = $('q').value.trim()
    if (!q || pending) return
    $('status').textContent = '正在分析…'
    work(async () => {
        const r = await api('report', {
            ...(context || params()),
            q,
            fast: $('fast').checked
        })
        context = r.scope;
        turns.push({
            q,
            r
        });
        $('q').value = '';
        $('status').textContent = ''
        chat();
        if (tab === 'records') records()
    })
}
for (let id of ['chat', 'records']) $(id).onclick = e => {
    const d = e.target.dataset,
        i = d.proof ?? d.save ?? d.orders
    if (i == null) return
    const {
        q,
        r
    } = turns[i]
    if (d.save != null) save(r, q)
    else if (d.orders != null) orders(r.leaders[0][0], false, 0, {
        ...r.scope,
        metric: r.metric
    })
    else show('计算依据', '<h3>' + esc(q) + '</h3><p>' + esc(r.knowledge) + '</p><p>' + esc(r.trace.join(' → ')) + ' · ' + r.ms + ' ms</p>' + r.queries.map(x => '<pre>' + esc(x.sql + '\n' + JSON.stringify(x.params) + ' · ' + x.rows + ' 行' + (x.cached ? ' · 缓存' : '')) + '</pre>').join(''))
}
$('reset').onclick = () => {
    context = null;
    $('q').value = '';
    $('status').textContent = '';
    chat()
}
$('closeAI').onclick = () => $('drawer').close()
$('closePanel').onclick = () => $('panel').close()
$('help').onclick = () => show('数据口径', '<p>净收 = 实付 − 成功退款</p><p>贡献余额 = 净收 − 商品成本 − 费用，不含退货回库及未列支出。</p><p>退款按原单付款月归属。退款占比 = 成功退款额 ÷ 实付金额。</p><p>变化按本期减对比期计算。缺少金额时显示 —。累计图中无订单日延续前一日金额。</p><p>退款排查展示本月退款总额最高的商品及前三项原因。笔数按子单统计。</p>')
$('ai').onclick = $('askOpen').onclick = ask
$('metrics').onclick = e => {
    let b = e.target.closest('button');
    if (b) {
        metric = b.dataset.k;
        query()
    }
}
$('switch').onclick = e => {
    if (e.target.dataset.dim) {
        dim = +e.target.dataset.dim;
        query()
    }
}
$('filters').onchange = e => {
    context = null
    if (['platform', 'shop'].includes(e.target.id)) {
        if (e.target.id === 'platform') shoplist()
        $('month').value = ''
    }
    query()
}
$('table').onclick = e => {
    if (e.target.dataset.row != null) orders(last.groups[e.target.dataset.row].key)
}
$('next').onclick = () => query(offset + 50);
$('back').onclick = () => query(offset - 50)
$('save').onclick = () => save(last, scopeName(params()))
let timer
$('search').oninput = () => {
    clearTimeout(timer);
    timer = setTimeout(() => {
        if (tab === 'products') query()
    }, 260)
}

function navigate(id) {
    tab = id;
    layout()
    if (['home', 'products'].includes(tab)) {
        dim = 4;
        $('search').value = '';
        query()
    }
}
document.querySelectorAll('[data-tab]').forEach(b => b.onclick = () => navigate(b.dataset.tab))
$('upload').onclick = () => {
    navigate('sources');
    $('importer').hidden = false;
    window.scrollTo(0, 0)
}
$('close').onclick = () => {
    $('importer').hidden = true;
    resetFiles()
}
$('demo').onclick = () => {
    if (confirm('用示范数据替换当前账本和分析记录？')) work(async () => openBook(await api('demo'), true))
}
$('clear').onclick = () => {
    if (confirm('清空当前账本和分析记录？')) work(async () => {
        await api('delete');
        location.reload()
    })
}
work(async () => openBook(await api('demo'), true))
