import { day, edition, esc, getJSON, notices, num, when } from './data.js'
import { REPO, WORKFLOW } from './config.js'

const $ = (id) => document.getElementById(id)
const LABEL = { success: 'Updated', no_change: 'No new edition', failed: 'Failed', running: 'Running' }

async function load() {
  const [s, runs] = await Promise.all([getJSON(`./data/status.json?t=${Date.now()}`), getJSON(`./data/runs.json?t=${Date.now()}`)])
  $('notices').innerHTML = notices(s).map(([k, t]) => `<p class="${k}">${esc(t)}</p>`).join('')
  const d = s.dataset, run = s.last_run
  $('sub').textContent = d ? `${edition(d.edition)} edition · ${num(d.record_count)} records` : 'No dataset loaded yet'
  const card = (k, v, t = '') => `<div><dt>${k}</dt><dd>${v}</dd><small>${t}</small></div>`
  $('cards').innerHTML = card('Last successful update', when(s.last_success)) +
    card('Next scheduled update', day(s.next_due), `Every ${s.refresh_days} days`) +
    card('Latest attempt', run ? LABEL[run.status] || run.status : '—', esc(run?.message)) +
    card('Records processed', num(d?.record_count), d ? `Retrieved ${when(d.retrieved_at)}` : '') +
    card('Geocoding failures', num(s.geocoding.failed), `${num(s.geocoding.pending)} still waiting`) +
    card('ATF publication date', d?.published_at ? day(d.published_at) : 'Not stated', d ? `Edition ${esc(d.edition)}` : '')
  $('runs').innerHTML = `<thead><tr>${['Started', 'Trigger', 'Result', 'Edition', 'Records', 'New', 'Removed', 'Modified', 'Message'].map((h) => `<th>${h}</th>`).join('')}</tr></thead><tbody>` +
    runs.map((r) => { const w = JSON.parse(r.warnings || '[]')
      return `<tr><td>${when(r.started_at)}</td><td>${r.trigger === 'schedule' ? 'Scheduled' : 'Manual'}</td><td><span class="st ${r.status}">${LABEL[r.status] || r.status}</span></td><td>${esc(r.edition || '—')}</td><td>${num(r.records)}</td><td>${num(r.new_count)}</td><td>${num(r.removed_count)}</td><td>${num(r.modified_count)}</td><td>${esc(r.message)}${w.length ? `<br><small>${w.map(esc).join('<br>')}</small>` : ''}</td></tr>` }).join('') + '</tbody>'
  $('fail').innerHTML = d ? `${num(s.geocoding.failed)} records could not be matched to a street address. <a href="./data/geocoding-failures.csv" download>Download the list with reasons (CSV)</a>` : 'No dataset loaded yet.'
}
load().catch((e) => ($('sub').textContent = `Status could not be loaded: ${e.message}`))

$('gh').href = `https://github.com/${REPO}/actions/workflows/${WORKFLOW}`
$('token').value = sessionStorage.getItem('gh-token') || ''
const say = (t) => ($('refresh-status').textContent = t)
$('refresh').onsubmit = async (e) => {
  e.preventDefault()
  const token = $('token').value.trim()
  if (!REPO) return say('This build does not know its GitHub repository, so it cannot start the job.')
  if (!token) return say('Enter a token, or use the Actions page.')
  sessionStorage.setItem('gh-token', token)
  const api = (path, init) => fetch(`https://api.github.com/repos/${REPO}/actions/${path}`, { ...init, headers: { Authorization: `Bearer ${token}`, Accept: 'application/vnd.github+json' } })
  say('Asking GitHub to start the update…')
  try {
    const t0 = Date.now()
    const { default_branch } = await (await api('../')).json()
    const r = await api(`workflows/${WORKFLOW}/dispatches`, { method: 'POST', body: JSON.stringify({ ref: default_branch || 'main' }) })
    if (!r.ok) return say(r.status === 401 || r.status === 403 || r.status === 404 ? 'GitHub refused the token. It needs Actions: read and write on this repository.' : `GitHub answered ${r.status}.`)
    say('Update started. Waiting for it to finish…')
    const poll = setInterval(async () => {
      try {
        const { workflow_runs = [] } = await (await api(`workflows/${WORKFLOW}/runs?event=workflow_dispatch&per_page=5`)).json()
        const run = workflow_runs.find((w) => new Date(w.created_at) > t0 - 60000)
        if (!run) return
        if (run.status !== 'completed') return say(`Update is ${run.status.replace('_', ' ')}. The first geocoding run can take hours; later ones take minutes.`)
        clearInterval(poll)
        say(run.conclusion === 'success' ? 'Update finished. Showing the new status.' : 'The update failed. The details are in the history below.')
        load()
      } catch { /* a missed poll is retried on the next tick */ }
    }, 15000)
  } catch { say('GitHub could not be reached. Check your connection and try again.') }
}
