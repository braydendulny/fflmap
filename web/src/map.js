// Map rendering only. Talks to the rest of the app through callbacks.
import * as maplibregl from 'maplibre-gl'
import 'maplibre-gl/dist/maplibre-gl.css'
import workerUrl from 'maplibre-gl/dist/maplibre-gl-worker.mjs?worker&url'
import { feature, mesh } from 'topojson-client'
import atlas from 'us-atlas/states-10m.json'
import { BASEMAP, REGIONS, TYPE_COLORS, WATER_NAMES, color } from './config.js'

maplibregl.setWorkerUrl(workerUrl)
const PAD = { top: 100, bottom: 80, left: 20, right: 50 }
const MAX = 18
const FALLBACK = { version: 8, sources: { land: { type: 'geojson', data: feature(atlas, atlas.objects.nation) } }, layers: [
  { id: 'bg', type: 'background', paint: { 'background-color': '#dfe5ea' } },
  { id: 'land', type: 'fill', source: 'land', paint: { 'fill-color': '#f6f6f4' } }] }

function marker(type, approx) {
  const c = document.createElement('canvas'), s = 48, x = c.getContext('2d')
  c.width = c.height = s
  x.beginPath(); x.arc(24, 24, 19, 0, 7)
  x.fillStyle = approx ? '#fff' : color(type); x.fill()
  x.lineWidth = 5; x.strokeStyle = approx ? color(type) : '#fff'; x.stroke()
  x.fillStyle = approx || ['02', '03', '06', '08'].includes(type) ? '#191919' : '#fff'
  x.font = '700 20px system-ui, sans-serif'; x.textAlign = 'center'; x.textBaseline = 'middle'
  x.fillText(type, 24, 25)
  return x.getImageData(0, 0, s, s)
}

// Only the background map's own water labels change. Licensee data is never touched.
export function renameWater(style) {
  for (const l of style.layers) if (l['source-layer'] === 'water_name' && l.layout?.['text-field'])
    l.layout['text-field'] = ['match', ['coalesce', ['get', 'name_en'], ['get', 'name']], ...Object.entries(WATER_NAMES).flat(), l.layout['text-field']]
  return style
}

async function baseStyle() {
  try {
    const r = await fetch(BASEMAP, { signal: AbortSignal.timeout(8000) })
    if (r.ok) return { style: renameWater(await r.json()), full: true }
  } catch { /* fall through to the built-in outline map */ }
  return { style: FALLBACK, full: false }
}

export async function createMap(el, { types, onSelect, onStack, onMove }) {
  const { style, full } = await baseStyle()
  const map = new maplibregl.Map({ container: el, style, bounds: REGIONS.us, maxZoom: MAX, minZoom: 1.5,
    fitBoundsOptions: { padding: PAD }, dragRotate: false, pitchWithRotate: false, attributionControl: false })
  map.touchZoomRotate.disableRotation()
  map.addControl(new maplibregl.AttributionControl({ compact: true, customAttribution: 'Licensee data: ATF · Positions: ATF, US Census Bureau' }))
  map.addControl(new maplibregl.NavigationControl({ showCompass: false }), 'top-right')
  map.addControl(new maplibregl.FullscreenControl({ container: document.getElementById('mapwrap') }), 'top-right')
  map.addControl(new maplibregl.ScaleControl({ unit: 'imperial' }), 'bottom-left')
  await new Promise((ok) => map.once('load', ok))

  for (const t of new Set([...Object.keys(TYPE_COLORS), ...types])) {
    map.addImage(t, marker(t, false), { pixelRatio: 2 })
    map.addImage(t + 'a', marker(t, true), { pixelRatio: 2 })
  }
  map.addSource('states', { type: 'geojson', data: mesh(atlas, atlas.objects.states) })
  map.addLayer({ id: 'states', type: 'line', source: 'states', paint: { 'line-color': '#7b8794', 'line-width': ['interpolate', ['linear'], ['zoom'], 3, 0.7, 8, 1.6], 'line-opacity': 0.8 } })
  map.addSource('ffl', { type: 'geojson', data: { type: 'FeatureCollection', features: [] }, cluster: true, clusterRadius: 46, clusterMaxZoom: MAX, maxzoom: MAX + 1 })
  map.addLayer({ id: 'clusters', type: 'circle', source: 'ffl', filter: ['has', 'point_count'], paint: {
    'circle-color': '#33404f', 'circle-opacity': 0.88, 'circle-stroke-color': '#fff', 'circle-stroke-width': 1.5,
    'circle-radius': ['interpolate', ['linear'], ['log10', ['get', 'point_count']], 0.3, 12, 2, 17, 3, 22, 4.5, 32] } })
  map.addLayer({ id: 'cluster-n', type: 'symbol', source: 'ffl', filter: ['has', 'point_count'], layout: {
    'text-field': ['get', 'point_count_abbreviated'], 'text-size': 12, 'text-allow-overlap': true, 'text-ignore-placement': true,
    'text-font': ['Noto Sans Bold'] }, paint: { 'text-color': '#fff' } })
  map.addLayer({ id: 'points', type: 'symbol', source: 'ffl', filter: ['!', ['has', 'point_count']], layout: {
    'icon-image': ['get', 'k'], 'icon-allow-overlap': true, 'icon-ignore-placement': true } })
  map.addSource('sel', { type: 'geojson', data: { type: 'FeatureCollection', features: [] } })
  map.addLayer({ id: 'sel', type: 'circle', source: 'sel', paint: { 'circle-radius': 17, 'circle-color': 'transparent', 'circle-stroke-color': '#111', 'circle-stroke-width': 3 } })

  const src = map.getSource('ffl')
  map.on('click', 'clusters', async (e) => {
    const f = e.features[0], id = f.properties.cluster_id
    const zoom = await src.getClusterExpansionZoom(id)
    if (zoom > MAX) {
      const leaves = await src.getClusterLeaves(id, 1000, 0)
      onStack(leaves.map((l) => l.properties.i))
    } else map.easeTo({ center: f.geometry.coordinates, zoom: Math.max(zoom, map.getZoom() + 1) })
  })
  map.on('click', 'points', (e) => onSelect(e.features[0].properties.i))
  for (const l of ['clusters', 'points']) {
    map.on('mouseenter', l, () => (map.getCanvas().style.cursor = 'pointer'))
    map.on('mouseleave', l, () => (map.getCanvas().style.cursor = ''))
  }
  const view = () => { const b = map.getBounds(); return { w: b.getWest(), e: b.getEast(), s: b.getSouth(), n: b.getNorth() } }
  map.on('moveend', () => onMove(view()))

  return {
    map, full, view,
    show: (fc) => src.setData(fc),
    fit: (b, opts) => b && map.fitBounds(b, { padding: 60, maxZoom: 13, ...opts }),
    region: (r) => map.fitBounds(REGIONS[r], { padding: PAD }),
    fly: (lon, lat, zoom) => map.flyTo({ center: [lon, lat], zoom, duration: 1200 }),
    highlight: (lon, lat) => map.getSource('sel').setData({ type: 'FeatureCollection', features: lon == null ? [] : [{ type: 'Feature', properties: {}, geometry: { type: 'Point', coordinates: [lon, lat] } }] }),
  }
}
