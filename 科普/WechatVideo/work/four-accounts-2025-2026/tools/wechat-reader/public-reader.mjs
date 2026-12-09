// For the Windows Computer Use node_repl with @oai/sky already initialized.
// Read only public WeChat articles, using the client window and the visible article byline.
await (async () => {
  const archiveRoot = globalThis.wxArchiveRoot || 'F:/codex/WechatVideo/work/four-accounts-2025-2026'
  const archiveFiles = await import('node:fs/promises')
  const collectionScope = JSON.parse(await archiveFiles.readFile(archiveRoot + '/collection-scope.json', 'utf8'))
  if (collectionScope.operating_mode === 'cli-anything-only') {
    throw Error('当前批次使用 cli-anything-wechat-public 命令行入口')
  }
  if (!globalThis.sky) {
    const { sky } = await import('@oai/sky')
    globalThis.sky = sky
  }
  const wins = (await sky.list_windows()).filter(
    (x) => x.title === 'WeChat' && /WeChatAppEx/.test(x.app),
  )
  if (wins.length !== 1) throw Error('未识别到唯一微信阅读器')
  globalThis.reader = await sky.get_window({ id: wins[0].id, app: wins[0].app })
  globalThis.wxState = await sky.get_window_state({
    window: reader,
    include_text: true,
    include_screenshot: false,
  })
  globalThis.FS = await import('node:fs/promises')
  globalThis.PATH = await import('node:path')
  globalThis.CRYPTO = await import('node:crypto')
  globalThis.batchRoot = archiveRoot
  const scope = collectionScope
  const nyClock = new Intl.DateTimeFormat('sv-SE', {
    timeZone: 'America/New_York', year: 'numeric', month: '2-digit', day: '2-digit',
    hour: '2-digit', minute: '2-digit', hourCycle: 'h23',
  })
  const beijingDate = new Intl.DateTimeFormat('sv-SE', {
    timeZone: scope.timezone, year: 'numeric', month: '2-digit', day: '2-digit',
  })
  function beijingDay(value) {
    const local = value.slice(0, 16).replace(' ', 'T')
    if (!/^\d{4}-\d\d-\d\dT\d\d:\d\d$/.test(local)) return null
    if (/(?:Z|[+-]\d\d:\d\d)$/.test(value)) return beijingDate.format(new Date(value))
    // Recover the instant from the client clock using the actual time-zone rules.
    const face = Date.parse(local + ':00Z')
    let instant = face
    for (let pass = 0; pass < 3; pass++) {
      const shown = nyClock.format(instant).replace(' ', 'T')
      if (shown === local) return beijingDate.format(instant)
      instant += face - Date.parse(shown + ':00Z')
    }
    return null
  }
  globalThis.wxDateScope = (k, value) => {
    const range = scope.accounts[k]
    if (!range || !value) throw Error('缺少账号时间范围或微信原发日期')
    const day = value.slice(0, 10)
    const exact = beijingDay(value)
    if (exact) return exact < range.collect_from || exact > range.collect_through ? 'outside' : 'inside'
    const following = new Date(Date.parse(day + 'T00:00:00Z') + 86400000).toISOString().slice(0, 10)
    if (following < range.collect_from || day > range.collect_through) return 'outside'
    if (day < range.collect_from || following > range.collect_through) return 'boundary'
    return 'inside'
  }
  globalThis.namesWx = {
    xiaoma: '小马看跨境电商',
    kankan: '侃侃跨境那些事儿',
    analysis: '进口跨境分析',
    baixiaomiao: '跨境进口百晓喵',
  }
  globalThis.bizWx = {
    xiaoma: 'MzkwNTY1NzQ3MA==',
    kankan: 'MzY0MDEzMDgyNQ==',
    analysis: 'MzkzOTYzNDE5Ng==',
    baixiaomiao: 'Mzk0NjcwODQ4NQ==',
  }
  globalThis.wobs = async (screenshot = false) => {
    wxState = await sky.get_window_state({
      window: reader,
      include_text: true,
      include_screenshot: screenshot,
    })
    reader = wxState.window
    return wxState
  }
  globalThis.treeWx = () => String(wxState?.accessibility?.tree || '')
  globalThis.docWx = () =>
    String(wxState?.accessibility?.document_text || '').replaceAll('\uFFFC', '')
  globalThis.wprofile = (k) =>
    treeWx().includes(
      'document ' +
        namesWx[k] +
        ' Value: weixin://resourceid/SubscriptionProfile/',
    )
  globalThis.wurl = () => {
    const m = treeWx().match(
      /\d+ document [^\n]*? Value: (https:\/\/mp\.weixin\.qq\.com\/s(?:\?|\/)[^\s\n]+)/,
    )
    if (!m) return null
    const u = new URL(m[1].replaceAll('&amp;', '&'))
    if (u.pathname === '/s') {
      const out = new URL('https://mp.weixin.qq.com/s')
      for (const key of ['__biz', 'mid', 'idx', 'sn']) {
        if (!u.searchParams.get(key)) return null
        out.searchParams.set(key, u.searchParams.get(key))
      }
      return out
    } else if (/^\/s\/[\w-]+$/.test(u.pathname))
      return new URL(u.origin + u.pathname)
    return null
  }
  globalThis.wnorm = (s) =>
    s
      .replace(/\u00a0/g, ' ')
      .trim()
      .replace(/\s+/g, '')
      .normalize('NFKC')
  globalThis.wjson = async (p, x) => {
    await FS.mkdir(PATH.dirname(p), { recursive: true })
    await FS.writeFile(p + '.save', JSON.stringify(x, null, 2) + '\n', 'utf8')
    await FS.rename(p + '.save', p)
  }
  globalThis.wmeta = (k) => {
    const ls = docWx()
      .split('\n')
      .map((l) => l.trim())
      .filter(Boolean)
    const u = wurl()
    if (
      !u ||
      !ls[0] ||
      !namesWx[k] ||
      (u.searchParams.has('__biz') && u.searchParams.get('__biz') !== bizWx[k])
    )
      return null
    const d = ls
      .slice(0, 18)
      .map((l, i) => ({
        m: l.match(
          /^(20\d{2})年(\d{1,2})月(\d{1,2})日(?:\s+(\d{1,2}):(\d{2}))?\s*$/,
        ),
        i,
      }))
      .find(
        (x) => x.i > 0 && x.m && ls.slice(1, x.i).join('').includes(namesWx[k]),
      )
    if (
      !d ||
      !ls
        .slice(0, d.i + 1)
        .join('')
        .includes(namesWx[k]) ||
      /环境异常|完成验证|访问过于频繁/.test(ls.slice(0, 3).join(''))
    )
      return null
    const m = d.m
    const iso =
      m[1] +
      '-' +
      m[2].padStart(2, '0') +
      '-' +
      m[3].padStart(2, '0') +
      (m[4] ? 'T' + m[4].padStart(2, '0') + ':' + m[5] : '')
    const cut = ls.findIndex(
      (l, i) =>
        i > d.i + 1 &&
        /^(?:喜欢作者|喜歡作者|不喜欢|不喜歡|写留言|寫留言|阅读\s*[\d.,+]+[万萬w+]*|閱讀\s*[\d.,+]+[万萬w+]*)$/.test(
          l,
        ),
    )
    const body = ls
      .slice(d.i + 1, cut > 0 ? cut : undefined)
      .filter((l) => !['听全文', '聽全文'].includes(l))
      .join('\n')
    const id = u.searchParams.has('mid')
      ? u.searchParams.get('mid') + '-' + u.searchParams.get('idx')
      : CRYPTO.createHash('sha256').update(u.href).digest('hex').slice(0, 20)
    return {
      title: ls[0],
      account: namesWx[k],
      url: u.href,
      source_id: id,
      body_path: 'texts/' + id + '.txt',
      published_at: iso,
      displayed_date: m[0],
      body_chars: body.length,
      source: '微信原生公众号原文阅读页',
      body,
      cut,
      clipped: wxState.accessibility.document_text?.length >= 20000 && cut < 0,
    }
  }
  globalThis.wsave = async (k, expected) => {
    for (let i = 0; i < 2; i++) {
      await wobs()
      const m = wmeta(k)
      if (m) {
        if (expected && wnorm(expected) !== wnorm(m.title))
          return { different: m.title }
        const membership = wxDateScope(k, m.published_at)
        if (membership === 'boundary') return { defer: '跨日期边界，微信原发时分待核' }
        if (membership === 'outside') {
          // Preserve only the byline that resolves this catalogue boundary.
          const { title, account, url, source_id, published_at, displayed_date, source } = m
          const file = PATH.join(batchRoot, 'reader', k, 'items', source_id + '.json')
          try {
            await FS.access(file)
          } catch (error) {
            if (error.code !== 'ENOENT') throw error
            await wjson(file, { title, account, url, source_id, published_at, displayed_date, source,
              body_path: null, scope_note: '已核原发时刻，超出本号新收集范围' })
          }
          return { excluded: source_id, title, date: published_at }
        }
        if (m.clipped || m.body.length < 35)
          return { incomplete: true, title: m.title, len: m.body.length }
        const { body, cut, clipped, ...a } = m
        const file = PATH.join(batchRoot, 'sources', k, a.body_path)
        await FS.mkdir(PATH.dirname(file), { recursive: true })
        await FS.writeFile(file + '.save', body + '\n', 'utf8')
        await FS.rename(file + '.save', file)
        await wjson(
          PATH.join(batchRoot, 'reader', k, 'items', a.source_id + '.json'),
          a,
        )
        return {
          saved: a.source_id,
          title: a.title,
          date: a.published_at,
          body: a.body_chars,
          cutAt: cut,
        }
      }
      if (/环境异常|完成验证后|访问过于频繁/.test(docWx().slice(0, 160)))
        return { challenge: true }
      await new Promise((r) => setTimeout(r, 230))
    }
    return {
      notReady: true,
      doc: treeWx()
        .split('\n')
        .filter((l) => /\d+ document /.test(l))
        .map((l) => l.split(' Value:')[0].trim())
        .slice(0, 2),
    }
  }
  globalThis.wdoKey = async (key) => {
    const w = wxState.window
    wxState = null
    await sky.press_key({ window: w, key })
    await wobs()
  }
  globalThis.wclick = async (idx) => {
    const w = wxState.window
    if (
      !treeWx()
        .split('\n')
        .some((l) => l.trimStart().startsWith(String(idx) + ' '))
    )
      throw Error('索引已变化')
    wxState = null
    await sky.click({ window: w, element_index: idx })
    await wobs()
  }
  globalThis.wscreen = () => ({
    head: treeWx()
      .split('\n')
      .filter((l) => /\d+ document /.test(l))
      .map((l) => l.split(' Value:')[0].trim())
      .slice(0, 2),
    focus: (wxState.accessibility?.focused_element || '').split(' Value:')[0],
    count: docWx().length,
  })

  globalThis.wWhich = async () => {
    await wobs()
    for (const k of Object.keys(namesWx)) {
      if (wprofile(k)) return { k, profile: true }
      const m = wmeta(k)
      if (m) return { k, article: m.source_id, title: m.title }
    }
    return {
      unknown: true,
      head: wscreen().head,
      challenge: /环境异常|完成验证后|访问过于频繁/.test(docWx().slice(0, 180)),
    }
  }

  globalThis.wOwnRecent = async (k, id) => {
    try {
      const a = JSON.parse(
        await FS.readFile(
          PATH.join(batchRoot, 'reader', k, 'items', id + '.json'),
          'utf8',
        ),
      )
      return a.source_id === id && !!a.body_path
    } catch {
      return false
    }
  }

  globalThis.wOrigMeta = globalThis.wOrigMeta || wmeta
  globalThis.wmeta = (k) => {
    const zh = wOrigMeta(k)
    if (zh) return zh
    const raw = wxState?.accessibility?.document_text ?? ''
    const rows = raw.split('\n').slice(0, 23)
    const re =
      /^\s*(Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|Jun(?:e)?|Jul(?:y)?|Aug(?:ust)?|Sep(?:t(?:ember)?)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)\s+(\d{1,2}),?\s+(20\d\d),?\s+(\d{1,2}):(\d{2})\s*([AP])M\s*$/i
    const src = rows.find((l) => re.test(l))
    if (!src) return null
    const m = src.match(re)
    const month =
      [
        'jan',
        'feb',
        'mar',
        'apr',
        'may',
        'jun',
        'jul',
        'aug',
        'sep',
        'oct',
        'nov',
        'dec',
      ].indexOf(m[1].slice(0, 3).toLowerCase()) + 1
    if (!month) return null
    const hr = (+m[4] % 12) + (m[6].toLowerCase() === 'p' ? 12 : 0),
      cn =
        m[3] +
        '年' +
        month +
        '月' +
        m[2] +
        '日 ' +
        String(hr).padStart(2, '0') +
        ':' +
        m[5]
    const saved = wxState
    try {
      wxState = {
        ...saved,
        accessibility: {
          ...saved.accessibility,
          document_text: raw.replace(src, cn),
        },
      }
      const a = wOrigMeta(k)
      if (a) {
        a.displayed_date = src.trim()
        a.date_display_basis = '微信原文页显示，时区以收录时的客户端为准'
      }
      return a
    } finally {
      wxState = saved
    }
  }

  globalThis.wxBodyTree = () => {
    const lines = treeWx().split('\n')
    const start = lines.findIndex((l) =>
      /^\s*\d+ group ID: js_content\s*$/.test(l),
    )
    if (start < 0) return null
    const depth = lines[start].match(/^\s*/)[0].length
    const after = lines.findIndex(
      (l, i) =>
        i > start && /^\s*\d+ /.test(l) && l.match(/^\s*/)[0].length <= depth,
    )
    if (after < 0) return null
    const nodes = lines.slice(start + 1, after)
    const texts = [],
      imageLabels = []
    for (let i = 0; i < nodes.length; i++) {
      const s = nodes[i]
      const match = s.match(/^\s*\d+ text (?:\(heading\) )?(.+)$/)
      if (match) {
        const v = match[1].replace(/ ID: [a-zA-Z][a-zA-Z0-9_-]*$/, '').trim()
        if (v) texts.push(v)
        continue
      }
      const photo = s.match(/^\s*\d+ image (.+)$/)
      if (photo) {
        imageLabels.push(photo[1].split(' ID:')[0])
        continue
      }
      const link = s.match(/^(\s*)\d+ hyperlink \(link\) (.+)$/)
      if (
        link &&
        !(nodes[i + 1] && nodes[i + 1].match(/^\s*/)[0].length > link[1].length)
      ) {
        const v = link[2].split(' Value:')[0].split(' ID:')[0].trim()
        if (v) texts.push(v)
      }
    }
    return {
      body: texts.join('\n'),
      texts: texts.length,
      images: imageLabels.length,
      closed: true,
    }
  }
  globalThis.wxBaseTextMeta = globalThis.wxBaseTextMeta || wmeta
  globalThis.wmeta = (k) => {
    const m = wxBaseTextMeta(k)
    if (!m || !m.clipped) return m
    const node = wxBodyTree()
    if (!node || !node.closed || !node.texts) return m
    const norm = (v) => v.normalize('NFKC').replace(/\s/g, '')
    const candidate = norm(node.body),
      sample = norm(m.body)
    if (
      candidate.length <= sample.length ||
      !norm(docWx()).includes(candidate.slice(0, 60)) ||
      !candidate.includes(sample.slice(-84, -12))
    )
      return m
    return {
      ...m,
      body: node.body,
      body_chars: node.body.length,
      clipped: false,
      source: '微信原生公众号原文阅读页 · 正文节点',
      text_extent: '已读到微信正文容器结束',
      source_image_nodes: node.images,
    }
  }

  globalThis.wxSearchPage = () =>
    treeWx()
      .split('\n')
      .some((l) =>
        /\d+ document .+ - Search Value: weixin:\/\/resourceid\/Search\//.test(
          l,
        ),
      )
  globalThis.wxSearchField = () => {
    const l = treeWx()
      .split('\n')
      .find((l) => /text field \(edit\).*ID: weixin-search-input/.test(l))
    if (!l) return {}
    return {
      id: Number(l.match(/\b(\d+) text field/)[1]),
      value: l.match(/ Value: (.*?) ID: weixin-search-input/)?.[1] || '',
      line: l.trim().slice(0, 155),
    }
  }
  globalThis.wxSRState = async () => {
    await wobs()
    const t = treeWx(),
      d = docWx()
    return {
      page: wxSearchPage(),
      field: wxSearchField(),
      doc: wscreen().head,
      focus: wxState.accessibility?.focused_element
        ?.split(' Value:')[0]
        ?.slice(0, 115),
      selected: (wxState.accessibility?.selected_text || '').slice(0, 60),
      challenge:
        /环境异常|访问过于频繁|完成验证后|unusual activity|too many requests|complete the verification/i.test(
          d.slice(0, 140),
        ),
      first: d.slice(0, 60),
    }
  }
  globalThis.wxSRClick = async (id) => {
    if (!wxSearchPage() || wxSearchField().id !== id)
      throw Error('微信搜索输入框已变化')
    await wclick(id)
    return {
      page: wxSearchPage(),
      field: wxSearchField(),
      sel: (wxState.accessibility?.selected_text || '').slice(0, 55),
    }
  }
  globalThis.wxSRSelect = async () => {
    if (!wxSearchPage() || !wxSearchField().id)
      throw Error('当前非微信公开搜索')
    await wdoKey('Control_L+a')
    return {
      page: wxSearchPage(),
      field: wxSearchField(),
      sel: (wxState.accessibility?.selected_text || '').slice(0, 55),
    }
  }
  globalThis.wxSRType = async (term) => {
    if (!wxSearchPage() || !wxSearchField().id)
      throw Error('非微信结果页专属文章搜索框')
    const w = wxState.window
    wxState = null
    await sky.type_text({ window: w, text: term })
    await wobs()
    return wxSearchField()
  }
  globalThis.wxSRSubmit = async (term) => {
    if (!wxSearchPage() || wxSearchField().value !== term)
      throw Error('公开文章搜索框内文字不符')
    await wdoKey('Return')
    return { page: wxSearchPage(), doc: wscreen().head }
  }
  globalThis.wxSRResults = async (k, title) => {
    await wobs()
    const t = treeWx(),
      d = docWx(),
      ls = t.split('\n')
    const rows = []
    for (let i = 0; i < ls.length; i++) {
      const m = ls[i].match(
        /^(\s*)(\d+) (button|text|list item \(option\) \(selectable\)) (.+)$/,
      )
      if (!m || wnorm(m[4]) !== wnorm(title)) continue
      const start = Math.max(0, i - 9),
        end = Math.min(ls.length, i + 12)
      rows.push({
        i: Number(m[2]),
        type: m[3],
        own: ls.slice(start, end).some((l) => l.includes(namesWx[k])),
        value: m[4],
      })
    }
    return {
      page: wxSearchPage(),
      field: wxSearchField().value,
      doc: wscreen().head,
      owner:
        t.includes('Published by ' + namesWx[k]) ||
        t.includes('由' + namesWx[k] + '发表'),
      hits: rows.slice(0, 12),
      challenge:
        /环境异常|访问过于频繁|完成验证后|unusual activity|too many requests|complete the verification/i.test(
          d.slice(0, 140),
        ),
      nores: /No results|没有搜到|找不到相关|未找到相关/.test(d),
      ready:
        ls.some((l) =>
          /Published by|Related Results|确实没有|No results/.test(l),
        ) || d.length > 130,
    }
  }
  globalThis.wxSROpen = async (title, id) => {
    if (
      !wxSearchPage() ||
      !treeWx()
        .split('\n')
        .some(
          (l) =>
            l.trimStart().startsWith(id + ' ') &&
            wnorm(l).endsWith(wnorm(title)),
        )
    )
      throw Error('公开题名匹配已经改变')
    await wclick(id)
    return wscreen()
  }

  globalThis.wxSearchScrollView = async () => {
    wxState = await sky.get_window_state({
      window: reader,
      include_text: true,
      include_screenshot: true,
    })
    const s = wxState.screenshots?.[0]
    return {
      page: wxSearchPage(),
      width: s?.width,
      height: s?.height,
      id: reader.id,
      field: wxSearchField().value,
    }
  }
  globalThis.wxSearchScroll = async (dy) => {
    if (!wxSearchPage() || !wxState?.screenshots?.[0])
      throw Error('非检索结果页')
    const s = wxState,
      v = s.screenshots[0]
    wxState = null
    await sky.scroll({
      window: s.window,
      screenshotId: v.id,
      x: Math.round(v.width * 0.41),
      y: Math.round(v.height * 0.55),
      scrollX: 0,
      scrollY: dy,
    })
    await wobs()
    return { page: wxSearchPage(), field: wxSearchField().value }
  }

  globalThis.wxTODO = async (ignoreDeferred = true) => {
    let candidates = []
    let pending = {}
    if (ignoreDeferred) {
      try {
        pending = JSON.parse(
          await FS.readFile(
            PATH.join(batchRoot, 'reader', '待在历史列表复核.json'),
            'utf8',
          ),
        )
      } catch (e) {
        if (e.code !== 'ENOENT') throw e
      }
    }
    for (const [k, name] of Object.entries(namesWx)) {
      const rows = JSON.parse(
        await FS.readFile(
          PATH.join(batchRoot, 'sources', k, 'articles.json'),
          'utf8',
        ),
      )
      const fold = PATH.join(batchRoot, 'reader', k, 'items')
      const have = new Map()
      for (const f of await FS.readdir(fold)) {
        if (!f.endsWith('.json')) continue
        const m = JSON.parse(await FS.readFile(PATH.join(fold, f), 'utf8'))
        if (!m.published_at || (!m.body_path && !(m.scope_note && wxDateScope(k, m.published_at) === 'outside'))) continue
        const id = m.published_at.slice(0, 10) + '/' + wnorm(m.title)
        have.set(id, (have.get(id) || 0) + 1)
      }
      for (const r of rows) {
        if (r.order == null && r.body_path && r.url) continue
        if (!r.published_at || !r.title) continue
        const date = (r.published_at_original || r.published_at).slice(0, 10)
        if (wxDateScope(k, r.published_at) === 'outside') continue
        const id = date + '/' + wnorm(r.title)
        if (have.get(id)) {
          have.set(id, have.get(id) - 1)
          continue
        }
        if (
          pending[
            k + '|' + date + '|' + wnorm(r.title) + '|' + (r.order ?? 99999)
          ]
        )
          continue
        candidates.push({ k, title: r.title, date, order: r.order ?? 99999 })
      }
    }
    const keys = Object.keys(namesWx)
    candidates.sort(
      (a, b) =>
        a.date.localeCompare(b.date) ||
        keys.indexOf(a.k) - keys.indexOf(b.k) ||
        a.order - b.order,
    )
    return { first: candidates[0], count: candidates.length }
  }
  globalThis.wxMarkDeferred = async (t, issue) => {
    const f = PATH.join(batchRoot, 'reader', '待在历史列表复核.json')
    let a
    try {
      a = JSON.parse(await FS.readFile(f, 'utf8'))
    } catch (e) {
      if (e.code !== 'ENOENT') throw e
      a = {}
    }
    const key = t.k + '|' + t.date + '|' + wnorm(t.title) + '|' + t.order
    a[key] = {
      ...t,
      status: '微信搜索后需要在历史列表核对',
      detail: issue,
      at: new Date().toISOString(),
    }
    await wjson(f, a)
    return Object.keys(a).length
  }
  globalThis.wxActivePublic = async (t) => {
    await wobs()
    const d = docWx(),
      u = wurl(),
      m = wmeta(t.k)
    return {
      role: wxSearchPage()
        ? 'search'
        : u
          ? 'article'
          : wprofile(t.k)
            ? 'profile'
            : 'pending',
      challenge:
        /环境异常|完成验证后|访问过于频繁|too many requests|unusual activity|complete the verification|频繁.*稍后/i.test(
          d.slice(0, 220),
        ),
      closed:
        /此内容已不可见|该内容已被发布者删除|此内容因违规无法查看|内容已被作者删除|此内容已删除|此内容暂时无法查看/.test(
          d.slice(0, 300),
        ),
      title: u ? d.trim().split('\n')[0]?.trim() : null,
      article: m
        ? {
            id: m.source_id,
            title: m.title,
            date: m.published_at.slice(0, 10),
            time: m.published_at,
            membership: wxDateScope(t.k, m.published_at),
            n: m.body_chars,
            clipped: m.clipped,
          }
        : null,
      canonical: u ? u.href : null,
    }
  }
  globalThis.wxCloseOwnedTab = async (link) => {
    const u = wurl()
    if (!u || u.href !== link || u.hostname !== 'mp.weixin.qq.com')
      throw Error('待关闭的已开公开原文标签不一致')
    await wdoKey('Control_L+w')
    return wscreen().head
  }

  globalThis.wxSearchScope = async () => {
    await wobs()
    const t = treeWx()
    const accounts = Object.entries(namesWx)
      .filter(
        ([k, n]) =>
          t.includes('Published by ' + n) ||
          t.includes('No content published by "' + n + '"') ||
          t.includes('由' + n + '发表') ||
          t.includes('来自' + n + '的内容'),
      )
      .map(([k]) => k)
    return { page: wxSearchPage(), field: wxSearchField().value, accounts }
  }
  globalThis.wxSwitchSearchTab = async (num) => {
    if (!wxSearchPage() || ![2, 4, 6, 8].includes(num))
      throw Error('无法确认来源检索标签')
    await wdoKey('Control_L+' + num)
    return {
      page: wxSearchPage(),
      field: wxSearchField().value,
      doc: wscreen().head,
    }
  }
  globalThis.wxClearResolved = async () => {
    const f = PATH.join(batchRoot, 'reader', '待在历史列表复核.json')
    let a
    try {
      a = JSON.parse(await FS.readFile(f, 'utf8'))
    } catch (e) {
      if (e.code === 'ENOENT') return 0
      throw e
    }
    let cleared = 0
    for (const [key, t] of Object.entries(a)) {
      const files = await FS.readdir(
        PATH.join(batchRoot, 'reader', t.k, 'items'),
      )
      for (const s of files.filter((n) => n.endsWith('.json'))) {
        const v = JSON.parse(
          await FS.readFile(
            PATH.join(batchRoot, 'reader', t.k, 'items', s),
            'utf8',
          ),
        )
        if (
          v.published_at.slice(0, 10) === t.date &&
          wnorm(v.title) === wnorm(t.title)
        ) {
          delete a[key]
          cleared++
          break
        }
      }
    }
    if (cleared) await wjson(f, a)
    return cleared
  }
})()
