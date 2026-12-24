// Counting visits without following anyone.
//
// The IP address is used twice while a page is being sent, and then it is gone: to look up the country in a list on
// this server, and to see if this visitor was already counted today. For that second part, the address and browser are
// scrambled with a random key. The key and the scrambled values are only in memory and are thrown away every day (UTC).
// What gets saved are totals per day, such as "wiki.html, 12 views". Browsers that send Do Not Track or
// Global Privacy Control are not counted at all.
import { createHmac, randomBytes } from 'node:crypto'
import { readFileSync } from 'node:fs'
import { createRequire } from 'node:module'
import { BlockList, isIP } from 'node:net'
import { Reader } from 'mmdb-lib'
import { transaction } from './db.js'

const BOTS = /bot|crawl|spider|slurp|preview|fetch|monitor|uptime|curl|wget|python|java\/|go-http|headless|lighthouse|axios|scrap|scan|facebookexternal|embedly|validator|^$/i
const BROWSERS = [['Edge', /Edg(e|A|iOS)?\//], ['Opera', /OPR\/|Opera/], ['Samsung Internet', /SamsungBrowser/], ['Vivaldi', /Vivaldi/],
  ['Firefox', /Firefox\/|FxiOS/], ['Chrome', /Chrome\/|CriOS/], ['Safari', /Safari\//]]
const SYSTEMS = [['Android', /Android/], ['iPhone or iPad', /iPhone|iPad|iPod/], ['Windows', /Windows/], ['ChromeOS', /CrOS/], ['macOS', /Mac OS X/], ['Linux', /Linux/]]
const MANY = 300 // different names of one kind in one day; the rest is counted together

// Only the names. The full user agent can make someone stand out, so it isn't kept.
export function readBrowser(agent = '') {
  const find = (list) => list.find(([, test]) => test.test(agent))?.[0] ?? 'Unknown'
  return [find(BROWSERS), find(SYSTEMS)]
}
export const today = (at = Date.now()) => new Date(at).toISOString().slice(0, 10)

// Home and office networks don't belong to a country, whatever the list says.
const PRIVATE = new BlockList()
for (const [start, size] of [['10.0.0.0', 8], ['100.64.0.0', 10], ['127.0.0.0', 8], ['169.254.0.0', 16], ['172.16.0.0', 12], ['192.168.0.0', 16]]) PRIVATE.addSubnet(start, size)
for (const [start, size] of [['::1', 128], ['fc00::', 7], ['fe80::', 10]]) PRIVATE.addSubnet(start, size, 'ipv6')

export const isPrivate = (ip) => PRIVATE.check(ip, `ipv${isIP(ip)}`)

export function openCountries() {
  const reader = new Reader(readFileSync(createRequire(import.meta.url).resolve('@ip-location-db/geo-whois-asn-country-mmdb/geo-whois-asn-country.mmdb')))
  return (ip) => {
    if (!isIP(ip) || isPrivate(ip)) return 'XX'
    try {
      return reader.get(ip)?.country_code ?? 'XX'
    } catch {
      return 'XX'
    }
  }
}

export class Stats {
  #counts = new Map()
  #names = new Map()
  #seen = new Set()
  #key = randomBytes(32)
  #day = today()

  constructor(db, { countryOf, host, links }) {
    Object.assign(this, { db, countryOf, host, links })
  }

  // Asked not to be counted.
  static refuses = (headers) => headers.dnt === '1' || headers['sec-gpc'] === '1'

  #turn() {
    if (this.#day === today()) return
    this.flush()
    this.#day = today()
    this.#key = randomBytes(32)
    this.#seen.clear()
    this.#names.clear()
  }

  #add(kind, name, visitor) {
    const names = this.#names.get(kind) ?? this.#names.set(kind, new Set()).get(kind)
    if (names.size >= MANY && !names.has(name)) name = 'Other'
    names.add(name)
    const key = `${kind}\n${name}`
    const count = this.#counts.get(key) ?? this.#counts.set(key, [0, 0]).get(key)
    count[0]++
    const once = `${visitor}\n${key}`
    if (visitor && this.#seen.size < 500_000 && !this.#seen.has(once)) {
      this.#seen.add(once)
      count[1]++
    }
  }

  view(path, headers, ip) {
    if (Stats.refuses(headers)) return
    this.#turn()
    const agent = headers['user-agent'] ?? ''
    if (BOTS.test(agent)) return this.#add('bots', '')
    const visitor = createHmac('sha256', this.#key).update(`${ip}\n${agent}`).digest('base64url')
    const [browser, system] = readBrowser(agent)
    this.#add('all', '', visitor)
    this.#add('hour', new Date().toISOString().slice(11, 13), visitor)
    this.#add('page', path, visitor)
    this.#add('browser', browser, visitor)
    this.#add('system', system, visitor)
    this.#add('country', this.countryOf(ip), visitor)
    this.#add('referrer', this.#from(headers.referer), visitor)
  }

  // Only the site someone came from, never the exact page: that can say too much about a person.
  #from(referer) {
    try {
      const { hostname, protocol } = new URL(referer)
      if (!/^https?:$/.test(protocol)) return 'Direct or unknown'
      const host = hostname.replace(/^www\./, '')
      if (isIP(host.replace(/^\[|\]$/g, ''))) return 'A site without a name' // it could be someone's own address
      return host === this.host ? 'Coldcase itself' : host.slice(0, 100)
    } catch {
      return 'Direct or unknown'
    }
  }

  // Only links that are really on our pages, so nobody can fill the list with something else.
  click(url, headers) {
    if (Stats.refuses(headers) || BOTS.test(headers['user-agent'] ?? '') || !this.links.has(url)) return
    this.#turn()
    this.#add('link', url)
  }

  flush() {
    if (!this.#counts.size) return
    const counts = [...this.#counts]
    transaction(this.db, () => {
      const add = this.db.prepare(`INSERT INTO stats(day,kind,name,views,visitors) VALUES(?,?,?,?,?)
        ON CONFLICT(day,kind,name) DO UPDATE SET views=views+excluded.views, visitors=visitors+excluded.visitors`)
      for (const [key, [views, visitors]] of counts) add.run(this.#day, ...key.split('\n'), views, visitors)
    })
    this.#counts.clear()
  }
}
