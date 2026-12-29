// The licensee details panel, and the list shown when several records share one point.
import { PRECISION, isApprox, decodeExpiry, edition, esc, day, when } from './data.js'
import { color } from './config.js'

const FLAGS = { unrecognised_type: 'License type is not a recognized ATF type', incomplete_license_number: 'License number is incomplete',
  missing_name: 'No name in the ATF file', missing_street: 'No street address in the ATF file', missing_city: 'No city in the ATF file',
  invalid_state: 'State code is not valid', invalid_zip: 'ZIP code is not valid', duplicate_license: 'Another record in the ATF file has the same license number' }
const MATCH = { PointAddress: 'Building or parcel', Subaddress: 'Unit within a building', StreetAddress: 'Estimated along the street', StreetAddressExt: 'Estimated along the street' }
const row = (k, v) => `<div><dt>${k}</dt><dd>${v ? esc(v) : '<em>Not in the ATF file</em>'}</dd></div>`
const tag = (t) => `<span class="tag" style="--c:${color(t)}"><i></i>Type ${esc(t)}</span>`

export async function showRecord(el, store, i, onClose) {
  const r = store.r, st = store.status
  open(el, `<h2>${esc(r.biz[i] || r.name[i] || 'Unnamed licensee')}</h2><p>Loading details…</p>`, onClose)
  let d
  try { d = await store.detail(i) } catch { d = null }
  if (el.dataset.row !== String(i)) return
  const exp = decodeExpiry(r.id[i].split('-')[4])
  const mail = d && [d.mail[0], d.mail[1], [d.mail[2], d.mail[3]].filter(Boolean).join(' ')].filter(Boolean).join(', ')
  const place = { [PRECISION.EXACT]: 'Street address, position supplied by ATF', [PRECISION.CENSUS]: 'Street address, matched by this site', [PRECISION.ZIP]: 'Approximate: center of the ZIP code',
    [PRECISION.CITY]: 'Approximate: center of the city', [PRECISION.NONE]: 'Not on the map: no usable location' }[r.prec[i]]
  open(el, `<h2>${esc(r.biz[i] || r.name[i] || 'Unnamed licensee')}</h2>${tag(r.type[i])}
    <h3>From ATF</h3><dl>${row('Licensee name', r.name[i])}${row('Business name', r.biz[i] || r.name[i])}${row('License number', r.id[i])}
    ${row('License type', `${r.type[i]}: ${st.license_types[r.type[i]] || 'Unrecognized type'}`)}
    ${d ? row('Street address', d.street) : '<div><dt>Street address</dt><dd><em>Could not be loaded</em></dd></div>'}${row('City', store.city[i])}${row('State', store.states[r.state[i]] || r.state[i])}${row('ZIP code', r.zip[i])}
    ${d ? row('Mailing address', mail) + row('Phone', d.phone.replace(/^(\d{3})(\d{3})(\d{4})$/, '($1) $2-$3')) : ''}
    <div><dt>License status</dt><dd><em>Not published in this file</em></dd></div></dl>
    ${d?.flags.length ? `<ul class="flags">${d.flags.map((f) => `<li>${FLAGS[f] || esc(f)}</li>`).join('')}</ul>` : ''}
    <h3>Location, from geocoding</h3><dl>${row('Map position', place)}
    ${d?.matched && !isApprox(r.prec[i]) ? row('Matched address', d.matched) + (r.prec[i] === PRECISION.CENSUS ? row('Match quality', d.match === 'Exact' ? 'Exact, placed along the street segment' : 'Close match, placed along the street segment') + row('Geocoded', `US Census Geocoder, ${day(d.geocoded_at)}`) : row('Match type', MATCH[d.match])) : ''}
    ${d?.reason ? row('Why not exact', d.reason) : ''}
    ${r.lat[i] != null ? row('Coordinates', `${r.lat[i]}, ${r.lon[i]}`) : ''}${exp ? row('Expires (read from the license number)', exp) : ''}</dl>
    <p class="src">Source: <a href="${esc(st.source_page)}" target="_blank" rel="noopener">ATF open data, Federal Firearms Licensees</a>, last changed by ATF ${edition(st.dataset.edition)}. This site last updated ${when(st.last_success)}.</p>`, onClose)
}

export function showStack(el, store, rows, onPick, onClose) {
  delete el.dataset.row
  open(el, `<h2>${rows.length.toLocaleString()} licensees at this point</h2><p class="hint">Each license is listed as its own record. Some share an address; others are placed at the same ZIP or city center.</p>
    <ul class="stack">${rows.map((i) => `<li><button data-i="${i}">${tag(store.r.type[i])}<b>${esc(store.r.biz[i] || store.r.name[i])}</b><small>${esc(store.city[i])}, ${esc(store.r.state[i])}</small></button></li>`).join('')}</ul>`, onClose)
  el.querySelector('.stack').onclick = (e) => { const b = e.target.closest('button'); if (b) onPick(+b.dataset.i) }
}

function open(el, html, onClose) {
  el.innerHTML = `<button class="close" aria-label="Close details">×</button>${html}`
  el.hidden = false
  el.querySelector('.close').onclick = onClose
}
