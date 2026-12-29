// The number printed on each marker is the main identifier; color supports it.
export const TYPE_COLORS = {
  '01': '#257de0', '02': '#f47230', '03': '#00b894', '06': '#f2a600', '07': '#6a4ce2',
  '08': '#ee7fac', '09': '#ec4647', '10': '#008a17', '11': '#4a5563',
}
export const OTHER_COLOR = '#8a8f98'
export const color = (t) => TYPE_COLORS[t] || OTHER_COLOR
export const BASEMAP = 'https://tiles.openfreemap.org/styles/positron'
export const REGIONS = {
  us: [[-168, 18], [-65, 70]], l48: [[-125, 24.5], [-66.5, 49.5]],
  ak: [[-170, 53], [-130, 71.5]], hi: [[-160.6, 18.7], [-154.6, 22.4]],
}
export const REPO = import.meta.env.VITE_REPO || ''
export const WORKFLOW = 'update.yml'
