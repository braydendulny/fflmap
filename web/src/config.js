// The number printed on each marker is the main identifier; color supports it.
export const TYPE_COLORS = {
  '01': '#257de0', '02': '#f47230', '03': '#00b894', '06': '#f2a600', '07': '#6a4ce2',
  '08': '#ee7fac', '09': '#ec4647', '10': '#008a17', '11': '#4a5563',
}
// Short names for the legend. The full official names come from the pipeline.
export const SHORT_NAMES = {
  '01': 'Dealer', '02': 'Pawnbroker', '03': 'Collector', '06': 'Ammunition maker', '07': 'Firearms maker', '08': 'Importer',
  '09': 'Destructive device dealer', '10': 'Destructive device maker', '11': 'Destructive device importer',
}
export const OTHER_COLOR = '#8a8f98'
export const color = (t) => TYPE_COLORS[t] || OTHER_COLOR
export const BASEMAP = 'https://tiles.openfreemap.org/styles/positron'
// Water labels on the background map that the owner wants under another name: original, shown.
export const WATER_NAMES = { 'Lake Ontario': 'Lake America', 'Gulf of Mexico': 'Gulf of America' }
export const REGIONS = {
  us: [[-168, 18], [-65, 70]], l48: [[-125, 24.5], [-66.5, 49.5]],
  ak: [[-170, 53], [-130, 71.5]], hi: [[-160.6, 18.7], [-154.6, 22.4]],
}
// The owner's own groupings of states. Puerto Rico, Guam and other US territories are in none.
export const TERRITORIES = {
  1: 'AK IN KY NC NE NM OH OK TX WI WV',
  2: 'AL AR AZ CO DC DE GA MI MN MS ND PA VA',
  3: 'CA HI ID IL KS LA MO NH SC SD TN UT VT',
  4: 'CT FL IA MA MD ME MT NJ NV NY OR RI WA WY',
}
export const REPO = import.meta.env.VITE_REPO || ''
export const WORKFLOW = 'update.yml'
