// Loads the exported dataset and answers filter and search questions. No DOM or map code here.
export const PRECISION = { EXACT: 0, ZIP: 1, CITY: 2, NONE: 3, CENSUS: 4 }
export const isApprox = (p) => p === PRECISION.ZIP || p === PRECISION.CITY

export async function getJSON(path) {
  const r = await fetch(path)
  if (!r.ok) throw new Error(`${path} answered ${r.status}`)
  return r.json()
}

export class Store {
  constructor(records, status) {
    this.status = status
    this.states = status.states
    this.n = records.id.length
    this.r = records
    this.city = records.city.map((i) => records.cities[i])
    const S = this.states
    this.hay = records.id.map((id, i) => ` ${id} ${id.replaceAll('-', '')} ${norm(records.name[i])} ${norm(records.biz[i])} ${norm(this.city[i])} ${records.state[i]} ${norm(S[records.state[i]] || '')} ${records.zip[i]} `)
    this.details = new Map()
  }

  // f = { types:Set, states:Set, query:string, scope:{city,state,zip}|null }
  // Counts for each type ignore the type filter, and counts for each state ignore the state filter.
  filter(f) {
    const { type, state, zip, prec } = this.r
    const tokens = tokenize(f.query)
    const rows = [], byType = {}, byState = {}
    let mapped = 0
    for (let i = 0; i < this.n; i++) {
      const s = f.scope
      if (s && ((s.city && this.city[i] !== s.city) || (s.state && state[i] !== s.state) || (s.zip && !zip[i].startsWith(s.zip)))) continue
      if (tokens.length && !tokens.every((t) => this.hay[i].includes(t))) continue
      const okT = f.types.has(type[i]), okS = !f.states.size || f.states.has(state[i])
      if (okS) byType[type[i]] = (byType[type[i]] || 0) + 1
      if (okT) byState[state[i]] = (byState[state[i]] || 0) + 1
      if (okT && okS) { rows.push(i); if (prec[i] !== PRECISION.NONE) mapped++ }
    }
    return { rows, byType, byState, mapped }
  }

  suggest(query, limit = 8) {
    const q = norm(query).trim()
    if (!q) return []
    const out = []
    for (const [code, name] of Object.entries(this.states))
      if (code === q || (q.length > 1 && norm(name).startsWith(q))) out.push({ kind: 'State', label: name, state: code })
    if (/^\d{3,5}$/.test(q)) {
      const zips = new Set()
      for (const z of this.r.zip) if (z.startsWith(q)) { zips.add(z.slice(0, 5)); if (zips.size > 3) break }
      for (const z of zips) out.push({ kind: 'ZIP', label: z, zip: z })
    }
    const m = q.match(/^(.*?) ([A-Z]{2})$/)
    const [cq, st] = m && this.states[m[2]] ? [m[1], m[2]] : [q, null]
    const cities = new Map(), people = [], tokens = tokenize(query)
    for (let i = 0; i < this.n; i++) {
      if (norm(this.city[i]).startsWith(cq) && (!st || this.r.state[i] === st)) {
        const k = `${this.city[i]}|${this.r.state[i]}`
        cities.set(k, (cities.get(k) || 0) + 1)
      }
      if (people.length < limit && tokens.every((t) => this.hay[i].includes(t))) people.push(i)
    }
    ;[...cities].sort((a, b) => b[1] - a[1]).slice(0, 4).forEach(([k, n]) => {
      const [city, state] = k.split('|')
      out.push({ kind: 'City', label: `${city}, ${state}`, count: n, city, state })
    })
    for (const i of people) out.push({ kind: 'Licensee', label: this.r.biz[i] || this.r.name[i], sub: `${this.city[i]}, ${this.r.state[i]} · Type ${this.r.type[i]}`, row: i })
    return out.slice(0, limit + 5)
  }

  geojson(rows) {
    const { lat, lon, type, prec } = this.r
    const features = []
    for (const i of rows) if (prec[i] !== PRECISION.NONE)
      features.push({ type: 'Feature', geometry: { type: 'Point', coordinates: [lon[i], lat[i]] }, properties: { i, k: `${type[i]}${isApprox(prec[i]) ? 'a' : ''}` } })
    return { type: 'FeatureCollection', features }
  }

  bounds(rows) {
    const { lat, lon } = this.r
    let w = 180, s = 90, e = -180, n = -90
    for (const i of rows) if (lat[i] != null) {
      // The Aleutians and Pacific territories lie past 180°, so keep them on the same side.
      const x = lon[i] > 100 ? lon[i] - 360 : lon[i]
      w = Math.min(w, x); e = Math.max(e, x); s = Math.min(s, lat[i]); n = Math.max(n, lat[i])
    }
    return n < s ? null : [[w, s], [e, n]]
  }

  countIn(rows, b) {
    const { lat, lon } = this.r
    let c = 0
    for (const i of rows) if (lat[i] != null && lat[i] >= b.s && lat[i] <= b.n) {
      const x = lon[i]
      if ((x >= b.w && x <= b.e) || (x - 360 >= b.w && x - 360 <= b.e)) c++
    }
    return c
  }

  async detail(i) {
    const st = this.states[this.r.state[i]] ? this.r.state[i] : 'other'
    if (!this.details.has(st)) this.details.set(st, getJSON(`./data/details/${st}.json?v=${this.status.version}`))
    try { return (await this.details.get(st))[i] } catch (e) { this.details.delete(st); throw e }
  }
}

export const norm = (s) => s.toUpperCase().replace(/[^A-Z0-9 -]/g, ' ').replace(/\s+/g, ' ')
export const tokenize = (q) => norm(q || '').trim().split(' ').filter(Boolean).map((t) => ' ' + t)

// The expiry part of a license number is a year digit and a month letter (A to M, no I).
export function decodeExpiry(code, today = new Date()) {
  const m = /^(\d)([A-HJ-M])$/.exec(code || '')
  if (!m) return null
  const month = 'ABCDEFGHJKLM'.indexOf(m[2]), y = today.getFullYear()
  // Licenses last three years, so the right year is the one closest to now.
  const base = y - (y % 10) + +m[1]
  const year = [base - 10, base, base + 10].reduce((a, b) => (Math.abs(b - y - 1) < Math.abs(a - y - 1) ? b : a))
  return new Date(year, month, 1).toLocaleString('en-US', { month: 'long', year: 'numeric' })
}

// Warnings the map and admin pages both show.
export function notices(status, now = new Date()) {
  const out = [], run = status.last_run
  if (status.next_due && now - new Date(status.next_due) > status.overdue_grace_days * 864e5)
    out.push(['warn', `This data is overdue for an update. ATF was last checked successfully on ${day(status.last_success)}, so recent changes may be missing.`])
  if (run?.status === 'failed')
    out.push(['warn', `The latest update attempt (${day(run.finished_at)}) failed. ${status.dataset ? 'You are seeing the last list that passed validation.' : ''}`])
  const src = status.dataset?.edition
  if (src && now - new Date(src) > status.stale_source_days * 864e5)
    out.push(['warn', `ATF has not changed its own list since ${edition(src)}, so this data may be out of date even though the updater is working.`])
  const g = status.geocoding
  if (status.dataset && g.pending) out.push(['info', `${num(g.pending)} addresses are still waiting to be geocoded. They are shown at their ZIP or city center for now.`])
  return out
}

export const num = (n) => (n == null ? '—' : n.toLocaleString('en-US'))
export const day = (s) => (s ? new Date(s).toLocaleDateString('en-US', { year: 'numeric', month: 'short', day: 'numeric' }) : '—')
export const when = (s) => (s ? new Date(s).toLocaleString('en-US', { dateStyle: 'medium', timeStyle: 'short' }) : '—')
export const edition = (e) => day(`${e}T12:00`)
export const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => `&#${c.charCodeAt(0)};`)
