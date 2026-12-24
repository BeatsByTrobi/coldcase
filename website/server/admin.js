// The admin page: statistics, what still has to be set up, and what happened lately.
import { readFileSync } from 'node:fs'
import { missing } from './config.js'
import { html, notice, raw } from './html.js'
import { today } from './stats.js'

const world = JSON.parse(readFileSync(new URL('assets/world.json', import.meta.url)))
const country = new Intl.DisplayNames(['en'], { type: 'region' })
const number = new Intl.NumberFormat('en')
const DAY = 86400_000
const RANGES = { day: ['Today', 1], week: ['7 days', 7], month: ['30 days', 30], year: ['12 months', 365] }

export const flag = (code) => (/^[A-Z]{2}$/.test(code) && code !== 'XX' ? String.fromCodePoint(...[...code].map((c) => 127397 + c.charCodeAt())) : '🏳️')
const countryName = (code) => {
  if (code === 'XX' || !/^[A-Z]{2}$/.test(code)) return 'Unknown'
  try { return country.of(code) } catch { return code }
}
const back = (days, from = Date.now()) => today(from - days * DAY)
const label = (day) => new Date(`${day}T00:00Z`).toLocaleDateString('en-GB', { day: 'numeric', month: 'short', timeZone: 'UTC' })

export function read(db, range) {
  const days = RANGES[range][1]
  const [from, before] = [back(days - 1), back(2 * days - 1)]
  const sum = (since, until) => ({ views: 0, visitors: 0, ...db.prepare(
    "SELECT coalesce(sum(views),0) AS views, coalesce(sum(visitors),0) AS visitors FROM stats WHERE kind='all' AND day>=? AND day<?").get(since, until) })
  const top = (kind) => db.prepare('SELECT name, sum(views) AS views, sum(visitors) AS visitors FROM stats WHERE kind=? AND day>=? GROUP BY name ORDER BY views DESC, name LIMIT 300').all(kind, from)
  return { ...sum(from, '9999'), previous: sum(before, from), points: points(db, range, from),
    page: top('page'), link: top('link'), referrer: top('referrer'), browser: top('browser'), system: top('system'), country: top('country'),
    bots: top('bots')[0]?.views ?? 0 }
}

// One point for each hour, day or month, also when nothing happened.
function points(db, range, from) {
  const [kind, key, slots] = range === 'day'
    ? ['hour', 'name', Array.from({ length: 24 }, (_, h) => [String(h).padStart(2, '0'), `${String(h).padStart(2, '0')}:00`])]
    : range === 'year' ? ['all', 'substr(day,1,7)', months()]
      : ['all', 'day', Array.from({ length: RANGES[range][1] }, (_, n) => back(RANGES[range][1] - 1 - n)).map((d) => [d, label(d)])]
  const since = range === 'year' ? `${slots[0][0]}-01` : from
  const found = new Map(db.prepare(`SELECT ${key} AS slot, sum(views) AS views, sum(visitors) AS visitors FROM stats WHERE kind=? AND day>=? GROUP BY slot`)
    .all(kind, since).map((r) => [r.slot, r]))
  return slots.map(([slot, name]) => ({ name, views: found.get(slot)?.views ?? 0, visitors: found.get(slot)?.visitors ?? 0 }))
}
function months() {
  const date = new Date()
  return Array.from({ length: 12 }, (_, n) => {
    const at = new Date(Date.UTC(date.getUTCFullYear(), date.getUTCMonth() - 11 + n, 1))
    return [at.toISOString().slice(0, 7), at.toLocaleDateString('en-GB', { month: 'short', year: '2-digit', timeZone: 'UTC' })]
  })
}

const SIZE = { w: 960, h: 280, left: 48, right: 16, top: 16, bottom: 32 }
export function lines(list) {
  const { w, h, left, right, top, bottom } = SIZE
  const highest = Math.max(...list.map((p) => Math.max(p.views, p.visitors)), 1)
  const step = [1, 2, 5].flatMap((n) => Array.from({ length: 10 }, (_, e) => n * 10 ** e)).sort((a, b) => a - b).find((s) => s * 4 >= highest)
  const max = step * Math.max(1, Math.ceil(highest / step))
  const x = (n) => +(left + (n * (w - left - right)) / (list.length - 1)).toFixed(1)
  const y = (v) => +(h - bottom - (v / max) * (h - top - bottom)).toFixed(1)
  const path = (key) => list.map((p, n) => `${n ? 'L' : 'M'}${x(n)} ${y(p[key])}`).join('')
  const band = (w - left - right) / (list.length - 1)
  const every = Math.ceil(list.length / 8)
  return html`<svg class="chart" viewBox="0 0 ${w} ${h}" role="group" aria-label="Views and visitors over time. The table below has the same numbers.">
  ${Array.from({ length: max / step + 1 }, (_, n) => html`<line class="grid" x1="${left}" x2="${w - right}" y1="${y(n * step)}" y2="${y(n * step)}"/><text x="${left - 10}" y="${y(n * step) + 4}" text-anchor="end">${number.format(n * step)}</text>`)}
  ${list.map((p, n) => n % every === 0 && html`<text x="${x(n)}" y="${h - 8}" text-anchor="${n === 0 ? 'start' : 'middle'}">${p.name}</text>`)}
  <path class="area" d="${path('views')}L${x(list.length - 1)} ${y(0)}L${x(0)} ${y(0)}Z"/>
  <path class="line visitors" d="${path('visitors')}"/><path class="line views" d="${path('views')}"/>
  ${list.map((p, n) => {
    const box = Math.min(Math.max(x(n) - 72, left), w - right - 144)
    return html`<g class="point" tabindex="0" role="img" aria-label="${p.name}: ${p.views} views, ${p.visitors} visitors">
    <rect class="hit" x="${(x(n) - band / 2).toFixed(1)}" y="${top}" width="${band.toFixed(1)}" height="${h - top - bottom}"/>
    <g class="tip"><line class="cross" x1="${x(n)}" x2="${x(n)}" y1="${top}" y2="${h - bottom}"/>
    <circle class="visitors" cx="${x(n)}" cy="${y(p.visitors)}" r="4"/><circle class="views" cx="${x(n)}" cy="${y(p.views)}" r="4"/>
    <rect class="box" x="${box}" y="${top}" width="144" height="76" rx="8"/><text x="${box + 12}" y="${top + 20}">${p.name}</text>
    <line class="line views" x1="${box + 12}" x2="${box + 24}" y1="${top + 38}" y2="${top + 38}"/><text class="strong" x="${box + 32}" y="${top + 42}">${number.format(p.views)} views</text>
    <line class="line visitors" x1="${box + 12}" x2="${box + 24}" y1="${top + 58}" y2="${top + 58}"/><text class="strong" x="${box + 32}" y="${top + 62}">${number.format(p.visitors)} visitors</text></g></g>`
  })}</svg>`
}

// Five steps of one color. The square root keeps small countries visible next to a big one.
const step = (views, most) => (views ? Math.min(5, Math.max(1, Math.ceil(Math.sqrt(views / most) * 5))) : 0)
export function map(list) {
  const views = new Map(list.map((c) => [c.name, c.views]))
  const most = Math.max(...views.values(), 1)
  const about = (code) => html`<title>${countryName(code)}: ${number.format(views.get(code) ?? 0)} views</title>`
  return html`<svg class="map" viewBox="0 0 960 460" role="img" aria-label="Map of the world with views per country. The list has the same numbers."><path class="s0" d="${world.rest}"/>
  ${Object.entries(world.shapes).map(([code, d]) => html`<path class="s${step(views.get(code), most)}" d="${d}">${about(code)}</path>`)}
  ${Object.entries(world.dots).map(([code, [x, y]]) => views.get(code) && html`<circle class="s${step(views.get(code), most)}" cx="${x}" cy="${y}" r="5">${about(code)}</circle>`)}</svg>
  <p class="legend" aria-hidden="true">Fewer ${[1, 2, 3, 4, 5].map((n) => html`<i class="k${n}"></i>`)} More</p>`
}

function ranking(title, list, { name = (n) => n, empty = 'Nothing yet', visitors = true } = {}) {
  const most = list[0]?.views ?? 1
  const id = title.toLowerCase().replace(/\W+/g, '-')
  const item = (r) => html`<tr><th scope="row">${name(r.name)}<svg class="share" viewBox="0 0 100 1" preserveAspectRatio="none" aria-hidden="true"><rect width="${((100 * r.views) / most).toFixed(1)}" height="1"/></svg></th>
    <td>${number.format(r.views)}</td>${visitors && html`<td>${number.format(r.visitors)}</td>`}</tr>`
  const table = (rows) => html`<table><thead><tr><th scope="col">Name</th><th scope="col">${visitors ? 'Views' : 'Clicks'}</th>${visitors && html`<th scope="col">Visitors</th>`}</tr></thead><tbody>${rows.map(item)}</tbody></table>`
  return html`<section aria-labelledby="${id}"><h2 id="${id}">${title}</h2>${list.length ? table(list.slice(0, 8)) : html`<p>${empty}</p>`}
  ${list.length > 8 && html`<details><summary>Show ${list.length - 8} more</summary>${table(list.slice(8))}</details>`}</section>`
}

const change = (value, old, words) => {
  if (!old) return 'Nothing to compare with yet'
  const percent = Math.round(((value - old) / old) * 100)
  return `${percent > 0 ? '+' : ''}${percent}% vs the ${words} before`
}

export function adminPage(c) {
  const range = Object.hasOwn(RANGES, c.query.get('range') ?? '') ? c.query.get('range') : 'week'
  c.stats.flush()
  const data = read(c.db, range)
  const words = { day: 'day', week: '7 days', month: '30 days', year: '12 months' }[range]
  const todo = missing(c.config)
  const tile = (title, value, note) => html`<div><p>${title}</p><p class="figure">${number.format(value)}</p><p class="fine">${note}</p></div>`
  return c.page({ title: 'Statistics', wide: true, body: html`
  <div class="heading"><h1>Statistics</h1><nav class="ranges" aria-label="Period">${Object.entries(RANGES).map(([key, [name]]) =>
    html`<a href="/admin?range=${key}"${key === range ? raw(' aria-current="true"') : ''}>${name}</a>`)}</nav></div>
  ${todo.length > 0 && html`<div class="notice"><p>Still to set up on the server:</p><ul>${todo.map((t) => html`<li>${t}</li>`)}</ul></div>`}
  <div class="tiles">${tile('Views', data.views, change(data.views, data.previous.views, words))}
  ${tile(range === 'day' ? 'Unique visitors' : 'Daily unique visitors, added up', data.visitors, change(data.visitors, data.previous.visitors, words))}
  ${tile('Views by known bots', data.bots, 'Not counted in anything else')}</div>
  <section class="panel" aria-labelledby="over-time"><h2 id="over-time">Views over time</h2>
  <p class="legend"><i class="views"></i> Views <i class="visitors"></i> Visitors</p><div class="scroll">${lines(data.points)}</div>
  <details><summary>Show as a table</summary><table><thead><tr><th scope="col">When (UTC)</th><th scope="col">Views</th><th scope="col">Visitors</th></tr></thead>
  <tbody>${data.points.map((p) => html`<tr><th scope="row">${p.name}</th><td>${number.format(p.views)}</td><td>${number.format(p.visitors)}</td></tr>`)}</tbody></table></details></section>
  <section class="panel" aria-labelledby="where"><h2 id="where">Where visitors are</h2>${map(data.country)}</section>
  <div class="lists">
  ${ranking('Countries', data.country, { name: (code) => html`<span class="flag" aria-hidden="true">${flag(code)}</span> ${countryName(code)}` })}
  ${ranking('Pages', data.page)}
  ${ranking('Links people click', data.link, { visitors: false, name: (url) => url.replace(/^https?:\/\//, '') })}
  ${ranking('Where they come from', data.referrer)}
  ${ranking('Browsers', data.browser)}
  ${ranking('Systems', data.system)}
  </div>
  <p class="fine">Days run from midnight to midnight UTC. A visitor who comes back on another day counts again, because we don't recognise anyone the next day. Browsers that ask not to be tracked aren't in here. Flags by <a href="https://github.com/jdecked/twemoji">Twemoji</a>, CC BY 4.0.</p>
  <p class="fine"><a href="/admin/log">See the audit log</a></p>` })
}

export function logPage(c) {
  const rows = c.db.prepare('SELECT a.at, a.action, u.email FROM audit a LEFT JOIN users u ON u.id=a.user_id ORDER BY a.id DESC LIMIT 200').all()
  return c.page({ title: 'Audit log', wide: true, body: html`<h1>Audit log</h1><p class="fine">The last 200 actions. They are kept for one year.</p>
  ${rows.length ? html`<table><thead><tr><th scope="col">When (UTC)</th><th scope="col">What</th><th scope="col">Who</th></tr></thead><tbody>
  ${rows.map((r) => html`<tr><td>${new Date(r.at * 1000).toISOString().slice(0, 16).replace('T', ' ')}</td><td>${r.action}</td><td>${r.email ?? 'Nobody'}</td></tr>`)}</tbody></table>` : notice('Nothing happened yet.')}
  <p class="fine"><a href="/admin">Back to the statistics</a></p>` })
}
