// Load in the Codex functions runtime. This file registers functions without starting a job.
const archiveCall = async (code, title) => {
  const f = await tools.mcp__node_repl__js({
    code: 'nodeRepl.write(JSON.stringify(' + code + '))',
    title,
    timeout_ms: 30000,
  })
  const t = (f.content || [])
    .filter((c) => c.type === 'text')
    .map((c) => c.text)
    .join('')
  try {
    return JSON.parse(t)
  } catch (e) {
    throw Error(t.slice(0, 420))
  }
}

const submitQuery = async function submit(term) {
  const norm = (s) => (s || '').normalize('NFKC').replace(/\s+/g, ' ').trim(),
    c = eval('(' + load('wxCtlV2') + ')')
  const f = (n, args, label) =>
    c(
      'await ' + n + '(' + args.map((a) => JSON.stringify(a)).join(',') + ')',
      label,
    )
  const entry = await f('wxSRState', [], '核对当前微信的公开文章搜索框')
  if (entry.challenge) throw Error('微信要求验证或提示访问频繁')
  if (!entry.page || !entry.field?.id) throw Error('未进入微信公号标题搜索')
  const focused = await f(
    'wxSRClick',
    [entry.field.id],
    '聚焦已核对的公号文章搜索框',
  )
  if (!focused.page || !focused.field?.id)
    throw Error('公开文章搜索焦点发生变化')
  const marked = await f('wxSRSelect', [], '选中上一条公号检索词并核对所选文字')
  if (
    !marked.page ||
    !marked.field?.id ||
    (marked.field.value && norm(marked.sel) !== norm(marked.field.value))
  )
    throw Error('旧检索词未被选中')
  let field = await f('wxSRType', [term], '在公号搜索框内填写并核对文章题名')
  for (let i = 0; i < 5 && field.value !== term; i++) {
    await new Promise((r) => setTimeout(r, 250))
    const t = await f('wxSRState', [], '核对微信已经显示的题名')
    if (!t.page || t.challenge) throw Error('微信公开检索页发生变化')
    field = t.field
  }
  if (!field.id || field.value !== term) throw Error('实际显示的题名与目录不符')
  await f('wxSRSubmit', [term], '提交已核实的微信公开文章检索')
}

const openResult = async (t, index, term) => {
  const c = eval('(' + load('wxCtlV2') + ')'),
    q = JSON.stringify,
    nap = (m) => new Promise((r) => setTimeout(r, m)),
    f = (n, args, label) =>
      c('await ' + n + '(' + args.map(q).join(',') + ')', label)
  let last = ''
  for (let tries = 0; tries < 12; tries++) {
    const l = await f(
      'wxSRResults',
      [t.k, t.title],
      '核对公开结果中的实际卡片按钮',
    )
    if (!l.page || l.field !== term) throw Error('搜索页或关键字发生变化')
    const b = l.hits
      .filter((v) => v.type === 'button')
      .sort((a, b) => Number(b.own) - Number(a.own))[index]
    if (!b) throw Error('结果卡片消失')
    try {
      return await f('wxSROpen', [t.title, b.i], '打开匹配的公众号原文')
    } catch (e) {
      last = String(e)
      const p = last.match(
        /point \((-?[\d.]+),\s*(-?[\d.]+)\) is outside window bounds.*height:\s*([\d.]+)/s,
      )
      if (!p) throw e
      const y = Number(p[2]),
        h = Number(p[3])
      const v = await f(
        'wxSearchScrollView',
        [],
        '确认将滚动的是微信公众号结果列表',
      )
      if (!v.page || v.field !== term || v.height !== h)
        throw Error('检索窗口视口发生变化')
      const delta = y - v.height * 0.49
      const dy =
        Math.sign(delta) * Math.min(560, Math.max(150, Math.abs(delta)))
      await f('wxSearchScroll', [dy], '滚动微信的文章结果使已核对的标题可见')
      await nap(420)
    }
  }
  throw Error('目标公号卡片未进入视口 ' + last.slice(0, 150))
}

const readArticle = async function collect(t) {
  const c = eval('(' + load('wxCtlV2') + ')'),
    q = JSON.stringify,
    nap = (m) => new Promise((r) => setTimeout(r, m)),
    norm = (s) => (s || '').replace(/\s+/g, '').normalize('NFKC')
  const f = async (n, args, label) => {
    try {
      return await c('await ' + n + '(' + args.map(q).join(',') + ')', label)
    } catch (e) {
      throw Error(label + ' ' + String(e).slice(0, 270))
    }
  }
  const knownBiz = {
    xiaoma: 'MzkwNTY1NzQ3MA==',
    kankan: 'MzY0MDEzMDgyNQ==',
    analysis: 'MzkzOTYzNDE5Ng==',
    baixiaomiao: 'Mzk0NjcwODQ4NQ==',
  }
  const otherBiz = (src) => {
    if (!src) return false
    const raw = src.match(/[?&]__biz=([^&]+)/)?.[1]
    const id = raw ? decodeURIComponent(raw) : null
    return !!id && id !== knownBiz[t.k]
  }
  const state = () =>
    f('wxActivePublic', [t], '核对微信当前打开的公开文章和账号')
  async function back(a) {
    if (!a.canonical) throw Error('待返回的公开文章地址缺失')
    await f('wxCloseOwnedTab', [a.canonical], '返回本次文章搜索结果')
    for (let i = 0; i < 12; i++) {
      let s = await state()
      if (s.challenge) throw Error('微信要求验证或提示访问频繁')
      if (s.role === 'search') return
      await nap(300)
    }
    throw Error('未回到本次搜索结果页')
  }
  let a = await state()
  for (let i = 0; i < 60 && a.role === 'pending' && !a.challenge; i++) {
    await nap(i < 8 ? 350 : 650)
    a = await state()
  }
  if (a.challenge) throw Error('微信要求验证或提示访问频繁')
  if (a.role === 'article' && !a.article && !otherBiz(a.canonical)) {
    for (let j = 0; j < 36 && !a.article && !a.challenge && !a.closed; j++) {
      await nap(700)
      a = await state()
    }
  }
  if (a.challenge) throw Error('微信要求验证或提示访问频繁')
  if (a.role === 'article') {
    if (
      a.article?.date === t.date &&
      norm(a.article.title) === norm(t.title) &&
      !(await f('wOwnRecent', [t.k, a.article.id], '核对已存来源'))
    ) {
      const z = await f('wsave', [t.k, t.title], '保存刚恢复的微信正文')
      if (z.saved || z.excluded || z.defer) {
        await back(a)
        return z
      }
    }
    const w = await f('wWhich', [], '核实待返回文章的身份')
    if (
      !w.article ||
      !(await f('wOwnRecent', [w.k, w.article], '确认此篇已归档'))
    )
      throw Error('活动标签属于尚未保存的其他文章')
    await back(a)
  } else if (a.role !== 'search') throw Error('尚未连接已有的公开文章搜索标签')
  const tabs = load('wxScopeTabs') || { xiaoma: 2, kankan: 4 }
  if (!tabs[t.k]) throw Error('需打开并核对本号专属文章检索标签 ' + t.k)
  if (tabs[t.k]) {
    const scope = await f('wxSearchScope', [], '核对当前微信公号文章搜索范围')
    if (!scope.accounts.includes(t.k)) {
      await f(
        'wxSwitchSearchTab',
        [tabs[t.k]],
        '切换到相应公众号的专属文章搜索标签',
      )
      let checked
      for (let j = 0; j < 10; j++) {
        checked = await f('wxSearchScope', [], '核对专属检索页已加载')
        if (checked.page && checked.field) break
        await nap(300)
      }
      if (!checked?.page) throw Error('专属公号检索页未恢复')
    }
  }
  let why = '微信搜索未精确命中标题'
  const title = t.title.trim().replace(/\s+/g, ' '),
    s = Array.from(title)
  const terms = [
    ...new Set([
      s.length > 34 ? s.slice(0, 24).join('') : title,
      s.slice(0, 13).join(''),
      s
        .slice(-13)
        .join('')
        .replace(/[！。！？，？]+$/, ''),
    ]),
  ].filter((x) => x.length > 2)
  for (const term of terms) {
    const initial = await f(
      'wxSRResults',
      [t.k, t.title],
      '核对是否已在当前题目的公开结果',
    )
    if (
      !initial.page ||
      initial.field !== term ||
      !initial.hits.some((v) => v.type === 'button')
    )
      await eval('(' + load('wxSearchSubmit') + ')')(term)
    let h
    for (let i = 0; i < 21; i++) {
      await nap(i < 5 ? 330 : 620)
      h = await f(
        'wxSRResults',
        [t.k, t.title],
        '核对微信公众号搜索结果与完整文章标题',
      )
      if (h.challenge) throw Error('微信要求验证或提示访问频繁')
      if (
        h.page &&
        h.field === term &&
        (h.hits.some((v) => v.type === 'button') || (h.ready && i > 5))
      )
        break
    }
    if (!h?.page) throw Error('结果页未成功载入')
    let hits = h.hits.filter((v) => v.type === 'button')
    if (!hits.length) continue
    for (let i = 0; i < Math.min(5, hits.length); i++) {
      const rr = await f(
        'wxSRResults',
        [t.k, t.title],
        '核对实时的公开题名按钮',
      )
      hits = rr.hits
        .filter((v) => v.type === 'button')
        .sort((a, b) => Number(b.own) - Number(a.own))
      if (!hits[i]) break
      await eval('(' + load('wxOpenSearched') + ')')(t, i, term)
      let a
      for (let j = 0; j < 55; j++) {
        await nap(j < 6 ? 300 : 650)
        a = await state()
        if (a.challenge) throw Error('微信要求验证或提示访问频繁')
        if (
          a.closed ||
          a.article ||
          (a.role === 'article' && otherBiz(a.canonical))
        )
          break
      }
      if (!a?.canonical) throw Error('微信原文尚未加载到可核实的地址或正文')
      if (
        a.article &&
        a.article.date === t.date &&
        norm(a.article.title) === norm(t.title)
      ) {
        if (a.article.membership !== 'inside') {
          const z = await f('wsave', [t.k, t.title], '核对时间边界并仅登记原发时分')
          if (!z.excluded && !z.defer) throw Error('文章时间边界未能核定')
          await back(a)
          return z
        }
        if (a.article.clipped || a.article.n < 35) {
          for (let w = 0; w < 7; w++) {
            await nap(540)
            const refreshed = await state()
            if (refreshed.challenge) throw Error('微信要求验证或提示访问频繁')
            if (
              !refreshed.article ||
              refreshed.canonical !== a.canonical ||
              refreshed.article.date !== t.date ||
              norm(refreshed.article.title) !== norm(t.title)
            )
              throw Error('等待图文加载时原文身份变化')
            a = refreshed
            if (!a.article.clipped && a.article.n >= 35) break
          }
        }
        if (a.article.clipped || a.article.n < 35) {
          const evidence = await c(
            "await (async(t,id)=>{await wobs();const m=wmeta(t.k);if(!m||m.source_id!==id||wnorm(t.title)!==wnorm(m.title)||m.published_at.slice(0,10)!==t.date)throw Error('公开图文身份发生变化');const path=PATH.join(batchRoot,'reader',t.k,'待补正文',m.source_id+'.json');const obj={title:m.title,account:m.account,source_id:m.source_id,url:m.url,published_at:m.published_at,displayed_date:m.displayed_date,body_chars:m.body_chars,clipped:m.clipped,visible_article_text:m.body,footer_detected:m.cut>=0,kind:'微信原文页已核到，正文图文尚待补齐'};await wjson(path,obj);return {n:m.body_chars,end:m.cut>=0,clipped:m.clipped,id:m.source_id}})(" +
              q(t) +
              ',' +
              q(a.article.id) +
              ')',
            '保留已核实的原文地址和页面上可读的短文或节选',
          )
          await back(a)
          return {
            defer: evidence.clipped
              ? '长文已定位，待从原页面补全'
              : '短文或图文已定位，待核对图片与正文',
          }
        }
        if (
          !(await f(
            'wOwnRecent',
            [t.k, a.article.id],
            '区分同名卡片的微信标识',
          ))
        ) {
          const z = await f(
            'wsave',
            [t.k, t.title],
            '保存核对过发布账号和日期的真正微信正文',
          )
          if (!z.saved) throw Error('微信正文未完整保存 ' + JSON.stringify(z))
          await back(a)
          return z
        }
        why = '同一标识已归档，另一同题卡片待核'
      } else {
        why = a.closed
          ? '微信提示此内容已不可见'
          : '同题转载或原文日期不符，待从公众号历史列表补查'
      }
      await back(a)
      await nap(330)
    }
  }
  return { defer: why }
}

const collectNext = async function batch(max = 10) {
  const c = eval('(' + load('wxCtlV2') + ')'),
    q = JSON.stringify,
    nap = (m) => new Promise((r) => setTimeout(r, m))
  const done = [],
    deferred = [],
    excluded = []
  let fail = 0
  for (let i = 0; i < max; i++) {
    const { first: t, count } = await c(
      'await wxTODO()',
      '读取按日期排列的下一条公众号原文',
    )
    if (!t) return { done, deferred, excluded, allSearchable: true }
    try {
      let z = await eval('(' + load('wxSearchCollect') + ')')(t)
      if (z.saved) {
        let row = { k: t.k, id: z.saved, local: z.date, title: t.title }
        done.push(row)
        store('wxSearchLastSaved', row)
        fail = 0
      } else if (z.excluded) {
        excluded.push({ k: t.k, id: z.excluded, local: z.date })
        fail = 0
      } else if (z.defer) {
        await c(
          'await wxMarkDeferred(' + q(t) + ',' + q(z.defer) + ')',
          '登记需要在微信历史列表补核的文章',
        )
        deferred.push({ t: t.title, issue: z.defer })
        if (++fail >= 4)
          return { done, deferred, excluded, issue: '连续四个检索条目待核' }
      } else throw Error('没有生成有效的归档或待核记录')
      await nap(650)
    } catch (e) {
      return {
        done,
        deferred,
        excluded,
        issue: String(e).slice(0, 450),
        pending: t,
        remaining: count,
      }
    }
  }
  return { done, deferred, excluded }
}

const collectPublicHistory = async function collected(max = 100) {
  const c = eval('(' + load('wxCtlV2') + ')'),
    nap = (m) => new Promise((r) => setTimeout(r, m))
  let done = 0,
    defer = 0,
    excluded = 0,
    last,
    same = 0,
    key = ''
  async function sync() {
    const r = await tools.exec_command({
      cmd: `$py='F:/codex/WechatVideo/_kit/runtime/python/python.exe'\n$batchRoot='F:/codex/WechatVideo/work/four-accounts-2025-2026'\n& $py -B -X utf8 (Join-Path $batchRoot 'sync_reader.py')\nif($LASTEXITCODE -ne 0){exit $LASTEXITCODE}\n& $py -B -X utf8 (Join-Path $batchRoot 'queue.py') status\nif($LASTEXITCODE -ne 0){exit $LASTEXITCODE}\n& $py -B -X utf8 (Join-Path $batchRoot 'generate_article_index.py')`,
      max_output_tokens: 100,
    })
    if (r.exit_code !== 0)
      throw Error('本地目录刷新失败 ' + r.output.slice(-230))
  }
  for (let step = 0; step < max + 20 && done + defer + excluded < max; step++) {
    let y
    try {
      y = await eval('(' + load('wxSearchBatchV1') + ')')(
        Math.min(8, max - done - defer - excluded),
      )
    } catch (e) {
      y = { issue: String(e).slice(0, 460), done: [], deferred: [] }
    }
    done += y.done.length
    defer += y.deferred.length
    excluded += y.excluded?.length || 0
    if (y.done.length || y.deferred.length || y.excluded?.length) await sync()
    last = y
    if (y.allSearchable) break
    if (!y.issue) continue
    const k = y.pending?.title || y.issue
    if (k === key && !(y.done.length || y.deferred.length || y.excluded?.length)) same++
    else same = 1
    key = k
    if (
      /微信要求验证|访问过于频繁|locked|user stopped Computer Use|turn ended|连续四个/.test(
        y.issue,
      ) ||
      same >= 3
    )
      break
    await nap(1000)
    try {
      const a = await c(
        "await (async()=>{const w=(await sky.list_windows()).filter(w=>w.title==='WeChat'&&/WeChatAppEx/.test(w.app));if(w.length!==1)return {present:false};reader=await sky.get_window({id:w[0].id,app:w[0].app});await sky.activate_window({window:reader});reader=await sky.get_window({id:w[0].id,app:w[0].app});return {present:true,stage:await wxSRState()}})()",
        '重新核对微信公开阅读器并恢复中断的检索',
      )
      if (!a.present || a.stage?.challenge) break
    } catch (e) {
      last = { ...y, recovery: String(e).slice(0, 230) }
      if (same >= 2) break
    }
  }
  return {
    done,
    defer,
    excluded,
    last: load('wxSearchLastSaved'),
    pending: last?.pending,
    issue: last?.issue,
    recovery: last?.recovery,
    failed: same,
  }
}

store('wxCtlV2', archiveCall.toString())
store('wxSearchSubmit', submitQuery.toString())
store('wxOpenSearched', openResult.toString())
store('wxSearchCollect', readArticle.toString())
store('wxSearchBatchV1', collectNext.toString())
store('wxSourceRun', collectPublicHistory.toString())
