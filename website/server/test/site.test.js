import assert from 'node:assert/strict'
import { createHmac } from 'node:crypto'
import { existsSync, readFileSync } from 'node:fs'
import { join } from 'node:path'
import { DatabaseSync } from 'node:sqlite'
import { test } from 'node:test'
import { flag } from '../admin.js'
import { addressOf } from '../app.js'
import { CHECKOUT_OPEN, createBilling } from '../billing.js'
import { missing, readConfig } from '../config.js'
import { backup, clean, now, openDatabase } from '../db.js'
import { createMailer } from '../mail.js'
import { createPaddle } from '../paddle.js'
import { openCountries, today } from '../stats.js'
import { ADMIN, NORMAL, registered, start, words } from './helpers.js'

const ROOT = new URL('../../', import.meta.url).pathname
const PAGES = ['', 'cloud.html', 'wiki.html', 'terms.html', 'privacy.html', 'cookies.html', 'contact.html']
const counts = (site, kind) => {
  site.stats.flush()
  return Object.fromEntries(site.db.prepare('SELECT name,views,visitors FROM stats WHERE kind=?').all(kind).map((r) => [r.name, [r.views, r.visitors]]))
}

test('visits are counted as totals, with unique visitors', async (t) => {
  const site = await start(t)
  const [one, two] = [site.visitor(), site.visitor({ agent: 'Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) Version/18.0 Mobile/15E148 Safari/604.1' })]
  await one.get('/')
  await one.get('/', { headers: { referer: 'https://www.reddit.com/r/secret-place?id=5' } })
  await one.get('/wiki.html', { headers: { referer: `${site.base}/` } })
  await two.get('/')
  await two.get('/style.css')
  await two.get('/login')
  assert.deepEqual(counts(site, 'all'), { '': [4, 2] })
  assert.deepEqual(counts(site, 'page'), { Home: [3, 2], 'wiki.html': [1, 1] })
  assert.deepEqual(counts(site, 'referrer'), { 'Direct or unknown': [2, 2], 'reddit.com': [1, 1], 'Coldcase itself': [1, 1] })
  assert.deepEqual(counts(site, 'browser'), { Firefox: [3, 1], Safari: [1, 1] })
  assert.deepEqual(counts(site, 'system'), { Windows: [3, 1], 'iPhone or iPad': [1, 1] })
  assert.deepEqual(counts(site, 'country'), { NL: [4, 2] })
  assert.ok(!site.everything().includes('secret-place'))
})

test('no IP address ends up in the database, its files, the logs or the backup', async (t) => {
  const logged = []
  for (const name of ['log', 'error', 'warn', 'info']) t.mock.method(console, name, (...all) => logged.push(all.join(' ')))
  const site = await start(t)
  const addresses = ['203.0.113.77', '2a02:a440:1234:5678::9', '198.51.100.23']
  for (const ip of addresses) {
    const me = site.visitor({ ip, agent: 'Unusual/1.0 (Very Special) Firefox/140.0' })
    await me.get('/')
    await me.get('/wiki.html', { headers: { referer: `http://${ip.includes(':') ? `[${ip}]` : ip}/` } })
    await me.post('/login', { email: 'admin@example.com', password: 'wrong' })
    await me.post('/register', { email: 'nobody@example.com', password: 'seven quiet lanterns' })
    await me.get('/nothing-here')
    await me.send('POST', '/webhooks/billing', { body: 'x' })
  }
  const me = await registered(site)
  await me.get('/admin')
  site.stats.flush()
  const everything = site.everything() + readFileSync(backup(site.db, join(site.folder, 'backups')), 'latin1') + logged.join('\n')
  assert.ok(everything.includes('wiki.html'), 'the scan looks in the right place')
  for (const ip of [...addresses, me.ip, 'Very Special']) assert.ok(!everything.includes(ip), ip)
  // And no text that looks like an address at all, in any column.
  for (const { name } of site.db.prepare("SELECT name FROM sqlite_master WHERE type='table'").all()) {
    for (const row of site.db.prepare(`SELECT * FROM ${name}`).all()) assert.doesNotMatch(Object.values(row).join(' '), /\b\d{1,3}(\.\d{1,3}){3}\b|\b[0-9a-f]{1,4}(:[0-9a-f]{0,4}){3,}/i, name)
  }
  const columns = site.db.prepare("SELECT m.name || '.' || c.name AS name FROM sqlite_master m, pragma_table_info(m.name) c WHERE m.type='table'").all().map((r) => r.name)
  assert.ok(columns.every((name) => !/\bip\b|_ip|address|agent/i.test(name)), columns.join())
})

test('Do Not Track and Global Privacy Control are respected, and bots counted apart', async (t) => {
  const site = await start(t)
  await site.visitor({ headers: { dnt: '1' } }).get('/')
  await site.visitor({ headers: { 'sec-gpc': '1' } }).get('/')
  await site.visitor({ agent: 'Mozilla/5.0 (compatible; Googlebot/2.1)' }).get('/')
  assert.deepEqual(counts(site, 'all'), {})
  assert.deepEqual(counts(site, 'bots'), { '': [1, 0] })
})

test('only clicks on links from our own pages are counted', async (t) => {
  const site = await start(t)
  const me = site.visitor()
  const click = (body, options) => me.send('POST', '/api/click', { body, ...options })
  assert.equal((await click('https://github.com/BeatsByTrobi/coldcase')).status, 204)
  await click('https://evil.example/')
  await click('https://github.com/BeatsByTrobi/coldcase', { headers: { dnt: '1' } })
  assert.equal((await click('https://github.com/BeatsByTrobi/coldcase', { origin: 'https://evil.example' })).status, 403)
  assert.deepEqual(counts(site, 'link'), { 'https://github.com/BeatsByTrobi/coldcase': [1, 0] })
})

test('the country comes from a list on this server', () => {
  const countryOf = openCountries()
  assert.equal(countryOf('193.0.6.139'), 'NL')
  assert.equal(countryOf('8.8.8.8'), 'US')
  assert.equal(countryOf('192.168.1.1'), 'XX')
  assert.equal(countryOf(''), 'XX')
  assert.equal(flag('NL'), '🇳🇱')
})

test('only the address added by our own proxy is believed', () => {
  const req = (value) => ({ headers: { 'x-forwarded-for': value }, socket: { remoteAddress: '::ffff:172.18.0.2' } })
  // Caddy and nginx on our own server, without any setting.
  for (const chain of ['203.0.113.5', '1.1.1.1, 203.0.113.5', '203.0.113.5, 172.18.0.3', '1.1.1.1, 203.0.113.5, 172.18.0.3, 10.0.0.1']) assert.equal(addressOf(req(chain)), '203.0.113.5')
  assert.equal(addressOf(req('192.168.1.20')), '192.168.1.20')
  assert.equal(addressOf(req('')), '172.18.0.2')
  assert.equal(addressOf(req('1.1.1.1, 203.0.113.5'), 1), '203.0.113.5')
  assert.equal(addressOf(req('1.1.1.1, 203.0.113.5, 10.0.0.1'), 2), '203.0.113.5')
  assert.equal(addressOf(req('1.1.1.1'), 0), '172.18.0.2')
  assert.equal(addressOf(req('<script>'), 1), '172.18.0.2')
})

test('the admin page shows every statistic, also when names contain code', async (t) => {
  const site = await start(t)
  const me = await registered(site)
  const add = site.db.prepare('INSERT INTO stats VALUES(?,?,?,?,?)')
  for (const [kind, name] of [['all', ''], ['hour', '09'], ['page', 'wiki.html'], ['link', 'https://github.com/x'], ['referrer', '<b>evil</b>'], ['browser', 'Firefox'], ['system', 'Linux'], ['country', 'NL'], ['country', 'MT']]) add.run(today(), kind, name, 1234, 56)
  for (const range of ['day', 'week', 'month', 'year', 'constructor']) {
    const { status, text } = await me.get(`/admin?range=${range}`)
    assert.equal(status, 200)
    for (const part of ['1,234', '🇳🇱', 'Netherlands', 'Malta', 'wiki.html', 'github.com/x', '&lt;b&gt;evil', 'class="map"', 'class="chart"', 'Firefox']) assert.ok(text.includes(part), `${range}: ${part}`)
    assert.ok(!/NaN|undefined|<b>evil/.test(text), range)
  }
  assert.match((await me.get('/admin/log')).text, /Registered/)
})

test('old data goes away by itself', async (t) => {
  const { db } = await start(t)
  const day = (n) => today(Date.now() - n * 86400_000)
  for (const [n, kind] of [[800, 'all'], [100, 'all'], [100, 'hour'], [1, 'hour']]) db.prepare('INSERT INTO stats VALUES(?,?,?,1,1)').run(day(n), kind, 'x')
  db.prepare('INSERT INTO audit(at,action) VALUES(?,?),(?,?)').run(now() - 366 * 86400, 'old', now(), 'new')
  db.prepare("INSERT INTO flows(token,kind,expires) VALUES('a','x',1)").run()
  clean(db)
  assert.deepEqual(db.prepare('SELECT kind,day FROM stats ORDER BY day').all().map((r) => r.day), [day(100), day(1)])
  assert.deepEqual(db.prepare('SELECT action FROM audit').all().map((r) => r.action), ['new'])
  assert.equal(db.prepare('SELECT count(*) AS n FROM flows').get().n, 0)
})

test('data survives a restart, and a backup can be opened', async (t) => {
  const site = await start(t)
  await registered(site)
  const again = openDatabase(join(site.folder, 'coldcase.db'))
  assert.equal(again.prepare('SELECT count(*) AS n FROM users').get().n, 1)
  again.close()
  const copy = new DatabaseSync(backup(site.db, join(site.folder, 'backups')))
  assert.equal(copy.prepare('SELECT count(*) AS n FROM users').get().n, 1)
  copy.close()
})

test('every public page is there, with its own title, description, canonical and footer', async (t) => {
  const site = await start(t)
  const titles = new Set()
  for (const name of PAGES) {
    const { status, text } = await site.visitor().get(`/${name}`)
    assert.equal(status, 200, name)
    titles.add(text.match(/<title>(.+)<\/title>/)[1])
    assert.ok(text.match(/<meta name="description" content="(.{50,170})">/), `${name} description`)
    assert.ok(text.includes(`<link rel="canonical" href="https://coldcase.lol/${name}">`), `${name} canonical`)
    for (const tag of ['og:title', 'og:description', 'og:image', 'twitter:card']) assert.ok(text.includes(`"${tag}"`), `${name} ${tag}`)
    assert.equal(text.match(/<h1/g).length, 1, `${name} h1`)
    for (const link of ['terms', 'privacy', 'cookies', 'contact']) assert.ok(text.match(/<footer[\s\S]+/)[0].includes(`${link}.html`), `${name} ${link}`)
    for (const [, url] of text.matchAll(/(?:href|src)="(?!https?:|mailto:|#|data:)([^"#?]+)/g)) assert.ok(url.startsWith('/') ? (await site.visitor().get(url)).status === 200 : existsSync(join(ROOT, url)), `${name} links to ${url}`)
  }
  assert.equal(titles.size, PAGES.length)
})

test('robots.txt and the sitemap match the pages', async (t) => {
  const site = await start(t)
  const { text: robots, headers } = await site.visitor().get('/robots.txt')
  assert.match(headers['content-type'], /text\/plain/)
  assert.match(robots, /Disallow: \/admin/)
  assert.match(robots, /Sitemap: https:\/\/coldcase\.lol\/sitemap\.xml/)
  const { text: sitemap } = await site.visitor().get('/sitemap.xml')
  assert.deepEqual([...sitemap.matchAll(/<loc>https:\/\/coldcase\.lol\/(.*?)<\/loc>/g)].map((m) => m[1]), PAGES)
  const { text } = await site.visitor().get('/')
  const data = JSON.parse(text.match(/ld\+json">([\s\S]+?)<\/script>/)[1])
  assert.doesNotMatch(JSON.stringify(data), /offers|price|aggregateRating|review/i)
  assert.match((await site.visitor().get('/login')).headers['x-robots-tag'], /noindex/)
})

test('the legal pages show who and how from the settings, and are honest without them', async (t) => {
  const empty = await start(t)
  const contact = (await empty.visitor().get('/contact.html')).text
  assert.doesNotMatch(contact, /being set up|not set|email address|address above|with-contact|\{contact\}/)
  assert.match(contact, /<h2>How to reach us<\/h2>\s*<p><a href="https:\/\/github\.com\/BeatsByTrobi\/coldcase\/issues">Open an issue/)
  for (const page of ['privacy', 'terms']) assert.doesNotMatch((await empty.visitor().get(`/${page}.html`)).text, /being set up|not set|write to|\{contact\}/)
  assert.match(contact, /not a registered company/)
  const site = await start(t, { env: { CONTACT_EMAIL: 'hello@example.com', OPERATOR_NAME: 'Jo <Tester>', HOSTING_PROVIDER: 'A Host' } })
  for (const page of ['contact', 'privacy']) {
    const { text } = await site.visitor().get(`/${page}.html`)
    assert.match(text, /mailto:hello@example\.com/)
    assert.match(text, /Jo &lt;Tester&gt;/)
    assert.doesNotMatch(text, /with-?(out)?-contact|\{contact\}|Open an issue on GitHub<\/a>\. That/)
  }
  assert.match((await site.visitor().get('/contact.html')).text, /<h2>Bugs and ideas<\/h2>/)
  assert.match((await site.visitor().get('/privacy.html')).text, /a server at A Host/)
})

test('files: nothing private is served, and videos, caching and compression work', async (t) => {
  const site = await start(t)
  const me = site.visitor()
  for (const path of ['/server/app.js', '/Dockerfile', '/.env.example', '/README.md', '/DEPLOY.md', '/server/package.json', '/..%2f..%2fetc/passwd', '/assets/world.json', '//evil.example/x']) assert.equal((await me.get(path)).status, 404, path)
  const video = await me.get('/demo.mp4', { headers: { range: 'bytes=0-99' } })
  assert.equal(video.status, 206)
  assert.match(video.headers['content-range'], /^bytes 0-99\/\d+$/)
  const page = await me.get('/', { headers: { 'accept-encoding': 'gzip, br' } })
  assert.equal(page.headers['content-encoding'], 'br')
  assert.equal((await me.get('/', { headers: { 'accept-encoding': 'gzip, br', 'if-none-match': page.headers.etag } })).status, 304)
  assert.match(page.headers['content-security-policy'], /default-src 'none'; script-src 'self'; style-src 'self'/)
  assert.equal((await me.get('/index.html')).location, '/')
  assert.equal((await me.get('/wiki.html?a=1', { headers: { host: `www.${new URL(site.base).host}` } })).location, `${site.base}/wiki.html?a=1`)
  assert.equal((await me.get('/healthz')).text, 'ok')
})

// A provider that only exists here.
const pretend = () => ({ name: 'pretend', cancelled: [], read: (body, headers) => (headers.signature === 'good' ? JSON.parse(body) : undefined), async cancel(id) { this.cancelled.push(id) } })
test('billing: events count once, in order, and decide who has Cloud', async (t) => {
  const { db } = await start(t)
  const provider = pretend()
  const billing = createBilling(db, provider)
  db.prepare("INSERT INTO users(id,email,password,created) VALUES('u','a@example.com','x',1)").run()
  const send = (event, signature = 'good') => billing.webhook(JSON.stringify({ userId: 'u', subscription: 's', customer: 'c', ...event }), { signature })
  assert.equal(billing.hasCloud('u'), false)
  assert.equal(send({ id: '1', at: 10, status: 'active' }, 'bad'), 400)
  assert.equal(billing.hasCloud('u'), false)
  assert.equal(send({ id: '1', at: 10, status: 'active' }), 200)
  assert.equal(billing.hasCloud('u'), true)
  send({ id: '3', at: 30, status: 'cancelled', paidUntil: now() + 60 })
  send({ id: '2', at: 20, status: 'active' })
  assert.equal(billing.subscription('u').status, 'cancelled', 'an older event changes nothing')
  assert.equal(billing.hasCloud('u'), true, 'until the end of what was paid')
  send({ id: '4', at: 40, status: 'cancelled', paidUntil: now() - 1 })
  assert.equal(billing.hasCloud('u'), false)
  assert.equal(send({ id: '5', at: 50, status: 'active', userId: 'gone' }), 200)
  send({ id: '6', at: 60, status: 'active' })
  await billing.stop('u')
  assert.deepEqual(provider.cancelled, ['s'])
})

const SECRET = 'pdl_ntfset_only_for_tests'
const signed = (event, { secret = SECRET, at = now() } = {}) => {
  const body = JSON.stringify(event)
  return [Buffer.from(body), { 'paddle-signature': `ts=${at};h1=${createHmac('sha256', secret).update(`${at}:${body}`).digest('hex')}` }]
}
test('Paddle: only messages with its signature count, and each state is read right', async (t) => {
  const site = await start(t)
  await registered(site)
  const { id } = site.db.prepare('SELECT id FROM users').get()
  const asked = []
  const paddle = createPaddle({ key: 'pdl_sdbx_apikey_test', secret: SECRET }, async (url, options) => { asked.push([url, options.headers.authorization, options.body]); return new Response('{}', { status: asked.length > 1 ? 500 : 200 }) })
  const billing = createBilling(site.db, paddle)
  let n = 0
  const event = (data, type = 'subscription.updated') => ({ event_id: `evt_${++n}`, event_type: type, occurred_at: new Date(Date.now() + n).toISOString(), data: { id: 'sub_1', customer_id: 'ctm_1', status: 'active', scheduled_change: null, custom_data: { user_id: id }, ...data } })
  const send = (...all) => billing.webhook(...signed(...all))
  assert.equal(send(event(), { secret: 'another' }), 400)
  assert.equal(send(event(), { at: now() - 3600 }), 400, 'an old message')
  assert.equal(billing.webhook(Buffer.from('{}'), {}), 400)
  assert.equal(send(event({}, 'transaction.completed')), 200)
  assert.equal(send(event({ custom_data: null })), 200)
  assert.equal(billing.subscription(id).status, 'none')
  send(event({}, 'subscription.created'))
  assert.equal(billing.hasCloud(id), true)
  send(event({ status: 'past_due' }))
  assert.equal(billing.hasCloud(id), true)
  const end = new Date(Date.now() + 60_000).toISOString()
  send(event({ scheduled_change: { action: 'cancel', effective_at: end } }))
  assert.equal(billing.subscription(id).status, 'cancelled')
  assert.equal(billing.hasCloud(id), true, 'paid until the end')
  send(event({ status: 'canceled', canceled_at: new Date(Date.now() - 1000).toISOString() }, 'subscription.canceled'))
  assert.equal(billing.hasCloud(id), false)
  send(event({ id: 'sub_2' }, 'subscription.created'))
  send(event({ status: 'canceled', canceled_at: new Date(0).toISOString() }, 'subscription.canceled'))
  assert.equal(billing.hasCloud(id), true, 'the old subscription cannot end the new one')
  await billing.stop(id)
  assert.deepEqual(asked, [['https://sandbox-api.paddle.com/subscriptions/sub_2/cancel', 'Bearer pdl_sdbx_apikey_test', '{"effective_from":"immediately"}']])
  await assert.rejects(billing.stop(id), /status 500/)
})

test('the footer always leads to the account, and labels are read apart', async (t) => {
  const site = await start(t)
  for (const path of ['/login', '/register', '/reset', '/nothing-here']) assert.match((await site.visitor().get(path)).text, /<footer[\s\S]+href="\/login">Log in</, path)
  assert.match((await (await registered(site)).get('/account')).text, /<footer[\s\S]+href="\/account">Account</)
  assert.match((await site.visitor().get('/')).text, /<p>Paid only<\/p><p class="state">Not open yet<\/p>/)
})

const menuOf = (text) => text.match(/<header[\s\S]*?<nav aria-label="Main">([\s\S]*?)<\/nav>/)[1]
const links = (part) => [...part.matchAll(/<a[^>]*href="([^"]*)"[^>]*>([^<]*)<\/a>/g)].map(([, href, name]) => [name, href])
test('the menu has Cloud on every page, and shows what fits who is looking', async (t) => {
  const site = await start(t)
  const [stranger, me, admin] = [site.visitor(), await registered(site, NORMAL), await registered(site)]
  const everywhere = [...PAGES.map((name) => `/${name}`), '/nothing-here']
  const check = async (who, paths, has, not) => {
    for (const path of paths) {
      const menu = menuOf((await who.get(path)).text)
      const [wide, narrow] = menu.split('id="menu"')
      for (const part of [wide, narrow]) {
        const names = links(part).map(([name]) => name)
        assert.equal(names[0], 'Cloud', path)
        for (const name of has) assert.ok(names.includes(name), `${path}: ${name}`)
        for (const name of not) assert.ok(!names.includes(name), `${path}: no ${name}`)
        assert.equal(/>Log out</.test(part), !has.includes('Log in'), path)
      }
      assert.match(wide, /<a href="\/cloud\.html"/, `${path}: Cloud is not hidden on a phone`)
    }
  }
  await check(stranger, [...everywhere, '/login', '/register', '/reset'], ['Log in', 'Sign up'], ['Account settings', 'Admin'])
  await check(me, [...everywhere, '/account'], ['Account settings'], ['Log in', 'Sign up', 'Admin'])
  await check(admin, [...everywhere, '/account', '/admin'], ['Account settings', 'Admin'], ['Log in', 'Sign up'])
  // The copy in the files says the same as the one from the server while accounts are not open.
  const closed = (await start(t, { env: { RESEND_API_KEY: '' } })).visitor()
  const full = (href) => new URL(href, 'https://coldcase.lol/').href
  for (const name of PAGES) {
    const file = links(menuOf(readFileSync(join(ROOT, name || 'index.html'), 'utf8'))).map(([n, h]) => [n, full(h)])
    assert.deepEqual(file, links(menuOf((await closed.get(`/${name}`)).text)).map(([n, h]) => [n, full(h)]), name)
  }
})

test('pages for someone who is logged in are never kept or mixed up', async (t) => {
  const site = await start(t)
  const me = await registered(site, NORMAL)
  const headers = { 'accept-encoding': 'gzip' }
  const { headers: open } = await site.visitor().get('/cloud.html', { headers })
  const mine = await me.get('/cloud.html', { headers: { 'if-none-match': open.etag } })
  assert.equal(mine.status, 200)
  assert.equal(mine.headers['cache-control'], 'private, no-store')
  assert.equal(mine.headers.etag, undefined)
  assert.match(mine.text, /logged in as visitor@example\.com/)
  const stranger = (await site.visitor().get('/cloud.html')).text
  assert.doesNotMatch(stranger, /visitor@example|Log out/)
  await me.post('/logout')
  assert.equal((await me.get('/cloud.html')).text, stranger)
})

test('Cloud says plainly that it is not open, and accounts are never called closed', async (t) => {
  const site = await start(t)
  assert.equal((await site.visitor().get('/cloud')).location, '/cloud.html')
  const me = await registered(site, NORMAL)
  for (const who of [site.visitor(), me]) {
    const text = words((await who.get('/cloud.html')).text.replace(/<head>[\s\S]*<\/head>/, ''))
    assert.match(text, /paid service without a free plan\. It isn't open yet, and nothing can be bought/)
    assert.doesNotMatch(text, /[€$£]\s?\d|\b20\d\d\b|soon|waitlist|per month|early access/i)
  }
  assert.match(words((await site.visitor().get('/cloud.html')).text), /There is no dashboard behind it yet/)
  assert.match(words((await me.get('/cloud.html')).text), /Your dashboard Not available yet/)
  for (const path of [...PAGES.map((name) => `/${name}`), '/login', '/register', '/account']) {
    for (const who of [site.visitor(), me]) assert.doesNotMatch(words((await who.get(path)).text), /accounts are not open|accounts are closed|only the people who run Coldcase can have/i, path)
  }
})

test('while a setting is missing, no page says you can sign up, and with all of them every page does', async (t) => {
  const paths = [...PAGES.map((name) => `/${name}`), '/register', '/reset', '/nothing-here']
  const promise = /href="[^"]*\/(login|register|reset)"|can (already )?make (your|an) account|make your account|get your account ready|>\s*sign up\s*<|>\s*log in\s*</i
  for (const name of ['APP_SECRET', 'RESEND_API_KEY', 'MAIL_FROM']) {
    const who = (await start(t, { env: { [name]: '' } })).visitor()
    for (const path of paths) {
      const { text } = await who.get(path)
      assert.doesNotMatch(text, promise, `${name} ${path}`)
      assert.doesNotMatch(text, /accounts-(open|closed)/, path)
      assert.equal(links(menuOf(text))[0][0], 'Cloud', path)
    }
    for (const path of ['/', '/cloud.html', '/wiki.html', '/terms.html', '/privacy.html', '/register']) assert.match(words((await who.get(path)).text), /accounts (on coldcase\.lol )?are not open yet/i, path)
    const cloud = words((await who.get('/cloud.html')).text)
    assert.match(cloud, /It isn't open yet, and nothing can be bought/)
    assert.doesNotMatch(cloud, /[€$£]\s?\d|\b20\d\d\b|soon|waitlist|per month|early access/i)
  }
  const open = (await start(t)).visitor()
  for (const path of paths) assert.match((await open.get(path)).text, promise, path)
  // The plain files, as GitHub Pages shows them.
  for (const name of PAGES) assert.doesNotMatch(readFileSync(join(ROOT, name || 'index.html'), 'utf8').replace(/<!--accounts-open[\s\S]*?-->/g, ''), promise, name)
})

test('every stylesheet and script has its version in its address', async (t) => {
  const site = await start(t)
  const [stranger, me] = [site.visitor(), await registered(site, NORMAL)]
  for (const who of [stranger, me]) {
    for (const path of [...PAGES.map((name) => `/${name}`), '/login', '/register', '/nothing-here', '/account']) {
      const { text, headers } = await who.get(path)
      if (!text) continue
      assert.match(headers['cache-control'], /no-cache|no-store/, path)
      const used = [...text.matchAll(/<(?:link rel="stylesheet" href|script src)="([^"]+)"/g)].map((m) => new URL(m[1], 'http://x/'))
      assert.ok(used.length > 0, path)
      for (const url of used) {
        const file = await stranger.get(url.pathname + url.search)
        assert.equal(file.status, 200, url.href)
        assert.match(file.headers['cache-control'], /immutable/, `${path}: ${url}`)
      }
    }
  }
  // Without the right version nobody may keep it, for example during a deploy.
  for (const path of ['/style.css', '/style.css?v=old', '/assets/app.css']) assert.equal((await stranger.get(path)).headers['cache-control'], 'no-cache', path)
})

test('nothing can be bought', async (t) => {
  const site = await start(t)
  assert.equal((await site.visitor().send('POST', '/webhooks/billing', { body: '{}' })).status, 404)
  assert.equal(CHECKOUT_OPEN, false)
  for (const path of ['/checkout', '/buy', '/pricing', '/billing']) assert.equal((await site.visitor().get(path)).status, 404)
  for (const name of PAGES) assert.doesNotMatch((await site.visitor().get(`/${name}`)).text, /[€$£]\s?\d|\d\s?(euro|EUR|USD)\b/, name)
})

test('emails escape what goes in, and problems never log an address', async (t) => {
  const logged = []
  t.mock.method(console, 'error', (...all) => logged.push(all.join(' ')))
  const config = readConfig({ RESEND_API_KEY: 'test-key', MAIL_FROM: 'Coldcase <noreply@example.com>' })
  let sent
  await createMailer(config, async (url, options) => { sent = { url, ...options, body: JSON.parse(options.body) }; return new Response('to person@example.com', { status: 422 }) })('person@example.com', { subject: '<b>Hi</b>', lines: ['One'], code: '12345678' })
  assert.equal(sent.url, 'https://api.resend.com/emails')
  assert.equal(sent.headers.authorization, 'Bearer test-key')
  assert.ok(sent.body.html.includes('&lt;b&gt;Hi') && sent.body.text.includes('1234 5678'))
  await createMailer(config, async () => { throw new TypeError('person@example.com') })('person@example.com', { subject: 'x', lines: ['y'] })
  assert.deepEqual(logged, ['Resend refused an email with status 422.', 'Could not reach Resend: TypeError'])
})

test('settings: a short secret is refused, and missing ones are named without values', () => {
  assert.throws(() => readConfig({ APP_SECRET: 'short' }), /at least 32/)
  assert.equal(missing(readConfig({})).length, 8)
  assert.equal(missing(readConfig({ APP_SECRET: 'x'.repeat(32), RESEND_API_KEY: 'x', MAIL_FROM: 'x', ADMIN_EMAILS: ADMIN, CONTACT_EMAIL: 'x', OPERATOR_NAME: 'x', HOSTING_PROVIDER: 'x', DISCORD_CLIENT_ID: 'x', DISCORD_CLIENT_SECRET: 'x' })).length, 0)
  const names = readFileSync(join(ROOT, '.env.example'), 'utf8').split('\n').filter((line) => line && !line.startsWith('#'))
  assert.ok(names.every((line) => /^[A-Z_]+=$/.test(line)), 'the example has names only')
  const used = [...readFileSync(new URL('../config.js', import.meta.url), 'utf8').matchAll(/env\.([A-Z_]+)/g)].map((m) => m[1])
  assert.deepEqual([...new Set(used)].sort(), names.map((line) => line.slice(0, -1)).sort())
})
