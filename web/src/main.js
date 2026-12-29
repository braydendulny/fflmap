import { Store, isApprox, day, edition, esc, getJSON, notices, num, PRECISION, when } from './data.js'
import { SHORT_NAMES, TERRITORIES, color } from './config.js'
import { createMap } from './map.js'
import { showRecord, showStack } from './panel.js'

const $ = (id) => document.getElementById(id)
const f = { types: new Set(), states: new Set(), query: '', scope: null }
let store, view, result, allTypes

async function start() {
  let status
  try { status = await getJSON(`./data/status.json?t=${Date.now()}`) } catch {
    return fail('The dataset could not be loaded. Reload the page to try again.')
  }
  $('notices').innerHTML = notices(status).map(([k, t]) => `<p class="${k}">${esc(t)}</p>`).join('')
  if (!status.dataset) { $('edition').textContent = 'No ATF data loaded yet'; return fail('No ATF list has been loaded yet. Run the update job from the admin page.') }
  let records
  try { records = await getJSON(`./data/records.json?v=${status.version}`) } catch {
    return fail('The licensee records could not be loaded. Reload the page to try again.')
  }
  store = new Store(records, status)
  allTypes = [...new Set([...Object.keys(status.license_types), ...records.type])].sort()
  allTypes.forEach((t) => f.types.add(t))
  stats(status)
  buildLists()
  view = await createMap($('map'), { types: allTypes, onSelect: select, onStack: stack, onMove: inView })
  if (!view.full) $('notices').insertAdjacentHTML('beforeend', '<p class="info">Street map tiles are unavailable, so only state outlines are shown.</p>')
  wire()
  apply()
  $('loading').hidden = true
  window.__ffl = { store, view, f, apply, get result() { return result } }   // used by the browser tests
}
function fail(t) { $('loading').innerHTML = esc(t); $('loading').classList.add('err') }

function stats(s) {
  const d = s.dataset, first = d.new_count == null
  $('edition').textContent = `ATF list of ${edition(d.edition)} · checked ${day(s.last_success)}`
  const cell = (k, v, t = '') => `<div title="${esc(t)}"><dt>${k}</dt><dd>${v}</dd></div>`
  $('stats').innerHTML = cell('Records', num(d.record_count)) +
    cell('Geocoded', `${num(s.precision.atf + s.precision.census)} <small>${Math.round(100 * (s.precision.atf + s.precision.census) / d.record_count)}%</small>`, 'Matched to a street address') +
    cell('Approximate', num(s.precision.zip + s.precision.city), 'Shown at a ZIP or city center') +
    cell('New', first ? '—' : num(d.new_count), first ? 'First list loaded, so there is nothing to compare with yet' : `Compared with the previous list`) +
    cell('Removed', first ? '—' : num(d.removed_count), first ? 'First list loaded, so there is nothing to compare with yet' : `Compared with the previous list`) +
    cell('Last ATF update', day(s.last_success), when(s.last_success))
}

function buildLists() {
  const present = new Set(store.r.type)
  $('types').innerHTML = allTypes.map((t) => `<li data-t="${esc(t)}" style="--c:${color(t)}"><label><input type="checkbox" checked><i>${esc(t)}</i><span>${esc(store.status.license_types[t] || 'Unrecognized type')}${present.has(t) ? '' : ' <em>(none in ATF’s list)</em>'}</span></label><button class="n" title="Show only this type"></button></li>`).join('')
  $('key').innerHTML = allTypes.map((t) => `<li data-t="${esc(t)}" style="--c:${color(t)}" title="${esc(store.status.license_types[t] || '')}"><i>${esc(t)}</i><span>${SHORT_NAMES[t] || 'Unrecognized'}</span><button class="n" title="Show only this type"></button></li>`).join('')
  $('terrs').innerHTML = Object.entries(TERRITORIES).map(([t, s]) => `<li data-r="${t}"><label><input type="checkbox"><span>Territory ${t}<small>${s}</small></span></label><button class="n" title="Show only Territory ${t}"></button></li>`).join('')
  $('states').innerHTML = Object.entries(store.states).sort((a, b) => a[1].localeCompare(b[1])).map(([c, n]) => `<li data-s="${c}"><label><input type="checkbox"><span>${n}</span></label><button class="n" title="Zoom to ${n} only"></button></li>`).join('')
}

function apply() {
  result = store.filter(f)
  view.show(store.geojson(result.rows))
  for (const li of $('types').children) {
    li.querySelector('input').checked = f.types.has(li.dataset.t)
    li.querySelector('.n').textContent = num(result.byType[li.dataset.t] || 0)
  }
  for (const li of $('key').children) {
    li.classList.toggle('off', !f.types.has(li.dataset.t))
    li.querySelector('.n').textContent = num(result.byType[li.dataset.t] || 0)
  }
  for (const li of $('states').children) {
    li.querySelector('input').checked = f.states.has(li.dataset.s)
    li.querySelector('.n').textContent = num(result.byState[li.dataset.s] || 0)
  }
  for (const li of $('terrs').children) {
    const st = terrStates(li), on = st.filter((s) => f.states.has(s)).length, box = li.querySelector('input')
    box.checked = on === st.length
    box.indeterminate = on > 0 && on < st.length
    li.querySelector('.n').textContent = num(st.reduce((n, s) => n + (result.byState[s] || 0), 0))
  }
  const terrs = [...$('terrs').children].filter((li) => li.querySelector('input').checked).map((li) => li.dataset.r)
  const part = [...$('terrs').children].some((li) => li.querySelector('input').indeterminate)
  $('types-sum').textContent = f.types.size === allTypes.length ? 'All types' : pickText([...f.types].sort().map((t) => `Type ${t}`), 'types', 'No types selected')
  $('terrs-sum').textContent = terrs.length ? `Territory ${terrs.join(', ')}${part ? ' and other states' : ''}` : part ? 'Custom states' : 'All territories'
  $('states-sum').textContent = pickText([...f.states].map((s) => store.states[s]).sort(), 'states', 'All states')
  $('q-clear').hidden = !$('q').value
  inView(view.view())
}

const pickText = (names, what, none) => (!names.length ? none : names.length <= 2 ? names.join(', ') : `${names.length} ${what} selected`)

function inView(b) {
  if (!result) return
  const off = result.rows.length - result.mapped
  $('count').innerHTML = `<b>${num(result.rows.length)}</b> matching · <b>${num(store.countIn(result.rows, b))}</b> in view${off ? ` · ${num(off)} without a location` : ''}`
}

const terrStates = (li) => TERRITORIES[li.dataset.r].split(' ')
const fit = () => view.fit(store.bounds(result.rows))
function closePanel() { $('panel').hidden = true; delete $('panel').dataset.row; view.highlight() }
function select(i) {
  $('panel').dataset.row = i
  view.highlight(store.r.lon[i], store.r.lat[i])
  showRecord($('panel'), store, i, closePanel)
}
function stack(rows) {
  view.highlight(store.r.lon[rows[0]], store.r.lat[rows[0]])
  showStack($('panel'), store, rows, select, closePanel)
}
function clearSearch() { $('q').value = ''; f.query = ''; f.scope = null; hideSuggest() }
function hideSuggest() { $('suggest').hidden = true; $('q').setAttribute('aria-expanded', 'false') }

function wire() {
  $('types').addEventListener('change', (e) => {
    const t = e.target.closest('li').dataset.t
    e.target.checked ? f.types.add(t) : f.types.delete(t); apply()
  })
  for (const id of ['types', 'key']) $(id).addEventListener('click', (e) => { if (e.target.matches('.n')) { f.types = new Set([e.target.closest('li').dataset.t]); apply() } })
  $('types-all').onclick = () => { f.types = new Set(allTypes); apply() }
  $('types-none').onclick = () => { f.types = new Set(); apply() }
  $('states').addEventListener('change', (e) => {
    const s = e.target.closest('li').dataset.s
    e.target.checked ? f.states.add(s) : f.states.delete(s); apply(); f.states.size ? fit() : view.region('us')
  })
  $('states').addEventListener('click', (e) => { if (e.target.matches('.n')) { f.states = new Set([e.target.closest('li').dataset.s]); apply(); fit() } })
  // A territory is a shortcut for its states, so the state list below always shows what is selected.
  $('terrs').addEventListener('change', (e) => {
    for (const s of terrStates(e.target.closest('li'))) e.target.checked ? f.states.add(s) : f.states.delete(s)
    apply(); f.states.size ? fit() : view.region('us')
  })
  $('terrs').addEventListener('click', (e) => { if (e.target.matches('.n')) { f.states = new Set(terrStates(e.target.closest('li'))); apply(); fit() } })
  $('states-clear').onclick = () => { f.states = new Set(); apply(); view.region('us') }
  $('state-find').oninput = (e) => { const q = e.target.value.toUpperCase(); for (const li of $('states').children) li.hidden = !(li.textContent.toUpperCase().includes(q) || li.dataset.s === q) }
  $('reset').onclick = () => { clearSearch(); f.types = new Set(allTypes); f.states = new Set(); closePanel(); apply(); view.region('us') }
  // The shared name in index.html keeps one dropdown open at a time. Close on click, not on
  // press: closing moves the legend, so an early close would make its counts miss the click.
  const drops = [...document.querySelectorAll('.dd')]
  document.addEventListener('click', (e) => { if (!e.target.closest('.dd')) drops.forEach((d) => (d.open = false)) })
  $('sidebar').addEventListener('keydown', (e) => {
    const d = e.key === 'Escape' && drops.find((x) => x.open)
    if (d) { d.open = false; d.querySelector('summary').focus() }
  })
  $('menu').onclick = () => { const on = document.body.classList.toggle('side-open'); $('menu').setAttribute('aria-expanded', on) }
  document.querySelector('.regions').onclick = (e) => e.target.dataset.r && view.region(e.target.dataset.r)

  let timer, items = [], at = -1
  const draw = () => {
    $('suggest').innerHTML = items.map((s, k) => `<li role="option" data-k="${k}" aria-selected="${k === at}"><small>${s.kind}</small><b>${esc(s.label)}</b><span>${s.count ? num(s.count) : esc(s.sub || '')}</span></li>`).join('')
    $('suggest').hidden = !items.length
    $('q').setAttribute('aria-expanded', String(!!items.length))
  }
  $('q').oninput = () => {
    clearTimeout(timer)
    timer = setTimeout(() => { f.query = $('q').value; f.scope = null; at = -1; items = store.suggest(f.query); draw(); apply() }, 150)
  }
  $('q').onkeydown = (e) => {
    if (e.key === 'Escape') return hideSuggest()
    if (e.key === 'Enter') { clearTimeout(timer); f.query = $('q').value; items = store.suggest(f.query); if (at >= 0 && items[at]) pick(items[at]); else { f.scope = null; hideSuggest(); apply(); fit() } }
    if (e.key === 'ArrowDown' || e.key === 'ArrowUp') { e.preventDefault(); at = (at + (e.key === 'ArrowDown' ? 1 : -1) + items.length) % (items.length || 1); draw() }
  }
  $('suggest').onmousedown = (e) => { const li = e.target.closest('li'); if (li) { e.preventDefault(); pick(items[li.dataset.k]) } }
  $('q').onblur = hideSuggest
  $('q-clear').onclick = () => { clearSearch(); apply(); view.region('us') }

  function pick(s) {
    clearTimeout(timer)
    hideSuggest()
    $('q').value = s.label
    if (s.row != null) {
      f.query = store.r.id[s.row]; f.scope = null
      f.types.add(store.r.type[s.row])
      if (f.states.size) f.states.add(store.r.state[s.row])
      apply(); select(s.row)
      const p = store.r.prec[s.row]
      if (p !== PRECISION.NONE) view.fly(store.r.lon[s.row], store.r.lat[s.row], isApprox(p) ? 11 : 15)
    } else {
      f.query = ''; f.scope = { state: s.state, city: s.city, zip: s.zip }
      if (s.state && f.states.size) f.states = new Set()
      apply(); fit()
    }
  }
}
start()
