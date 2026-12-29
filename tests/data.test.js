import { expect, test } from 'vitest'
import { TERRITORIES } from '../web/src/config.js'
import { Store, decodeExpiry, notices } from '../web/src/data.js'

// Invented rows for testing the filter engine only.
const status = { states: { TX: 'Texas', NJ: 'New Jersey' }, version: 1 }
const store = new Store({
  id: ['5-74-1-01-7A-00001', '5-74-1-07-7A-00002', '8-22-1-01-7A-00003'], name: ['ACME ARMS', 'JOE SMITH', 'SHORE LLC'],
  biz: ['', "JOE'S GUNS", ''], type: ['01', '07', '01'], city: [0, 0, 1], cities: ['AUSTIN', 'TEXAS CITY'],
  state: ['TX', 'TX', 'NJ'], zip: ['78701', '78701', '07030-1234'], lat: [30, 30, 40], lon: [-97, -97, -74], prec: [0, 1, 0],
}, status)
const f = (o) => store.filter({ types: new Set(['01', '07']), states: new Set(), query: '', scope: null, ...o })

test('type and state filters combine, with counts for each option', () => {
  const r = f({ types: new Set(['01']), states: new Set(['TX']) })
  expect(r.rows).toEqual([0])
  expect(r.byType).toEqual({ '01': 1, '07': 1 })
  expect(r.byState).toEqual({ TX: 1, NJ: 1 })
  expect(f({ types: new Set() }).rows).toEqual([])
})
test('search covers name, city, state, ZIP and license number', () => {
  for (const [q, rows] of [['acme', [0]], ["joe's", [1]], ['austin', [0, 1]], ['new jersey', [2]], ['07030', [2]], ['5-74-1-07', [1]], ['574101', [0]], ['austin acme', [0]], ['zzz', []]])
    expect(f({ query: q }).rows, q).toEqual(rows)
})
test('suggestions and scopes', () => {
  expect(store.suggest('tx')[0]).toMatchObject({ kind: 'State', state: 'TX' })
  expect(store.suggest('austin, tx')[0]).toMatchObject({ kind: 'City', city: 'AUSTIN', count: 2 })
  expect(f({ scope: { state: 'TX' } }).rows).toEqual([0, 1])
})
test('expiry code', () => {
  const now = new Date('2026-12-29')
  expect(decodeExpiry('7A', now)).toBe('January 2027')
  expect(decodeExpiry('9M', now)).toBe('December 2029')
  expect(decodeExpiry('0J', new Date('2028-01-01'))).toBe('September 2030')
  expect(decodeExpiry('7I', now)).toBe(null)
})
test('overdue and failure warnings', () => {
  const s = { next_due: '2026-01-15T00:00:00Z', last_success: '2026-01-01T00:00:00Z', overdue_grace_days: 1, stale_source_days: 75, dataset: {}, geocoding: { pending: 0 }, last_run: { status: 'success' } }
  expect(notices(s, new Date('2026-01-15T12:00:00Z'))).toEqual([])
  expect(notices(s, new Date('2026-01-17T00:00:00Z'))[0][1]).toMatch(/overdue/)
  expect(notices({ ...s, last_run: { status: 'failed' } }, new Date('2026-01-02'))[0][1]).toMatch(/failed/)
})
test('territories cover the 50 states and DC exactly once', () => {
  const all = Object.values(TERRITORIES).flatMap((s) => s.split(' '))
  expect(all.length).toBe(51)
  expect(new Set(all).size).toBe(51)
})
