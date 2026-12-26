// The web server: the public pages, and behind them the accounts and the admin page.
import { createServer } from 'node:http'
import { isIP } from 'node:net'
import { fileURLToPath } from 'node:url'
import * as accounts from './accounts.js'
import { adminPage, logPage } from './admin.js'
import { createBilling } from './billing.js'
import * as discord from './discord.js'
import { loadFiles, outsideLinks, sendFile, sendPersonal, withVersions } from './files.js'
import { folder, html, page } from './html.js'
import { createMailer } from './mail.js'
import * as passkeys from './passkeys.js'
import { AddressLimits, same, secrets, sha256 } from './security.js'
import { isPrivate, Stats } from './stats.js'

// Who may open what: nothing for everyone, 'user' after logging in, 'recent' if that was less than 15 minutes ago,
// 'admin' for the addresses in ADMIN_EMAILS.
const ROUTES = {
  'GET /register': [accounts.registerPage], 'POST /register': [accounts.register],
  'GET /verify': [accounts.verifyPage], 'POST /verify': [accounts.verify],
  'GET /login': [accounts.loginPage], 'POST /login': [accounts.login],
  'GET /login/code': [accounts.secondPage], 'POST /login/code': [accounts.loginCode],
  'POST /login/passkey/options': [passkeys.useOptions], 'POST /login/passkey': [passkeys.use],
  'GET /reset': [accounts.resetPage], 'POST /reset': [accounts.reset],
  'GET /reset/code': [accounts.resetCodePage], 'POST /reset/code': [accounts.resetCode],
  'POST /logout': [accounts.logout, 'user'],
  'GET /confirm': [accounts.confirmPage, 'user'], 'POST /confirm': [accounts.confirm, 'user'],
  'POST /confirm/passkey/options': [passkeys.useOptions, 'user'], 'POST /confirm/passkey': [passkeys.confirmWith, 'user'],
  'GET /account': [accounts.accountPage, 'user'],
  'POST /account/password': [accounts.changePassword, 'recent'],
  'POST /account/email': [accounts.changeEmail, 'recent'],
  'GET /account/email/code': [accounts.emailCodePage, 'user'], 'POST /account/email/code': [accounts.changeEmailCode, 'recent'],
  'POST /account/passkeys/options': [passkeys.addOptions, 'recent'], 'POST /account/passkeys': [passkeys.add, 'recent'],
  'POST /account/passkeys/remove': [passkeys.remove, 'recent'],
  'GET /account/2fa': [accounts.twoFactorPage, 'recent'], 'POST /account/2fa': [accounts.turnOnTwoFactor, 'recent'],
  'POST /account/2fa/codes': [accounts.newRecoveryCodes, 'recent'], 'POST /account/2fa/off': [accounts.turnOffTwoFactor, 'recent'],
  'POST /account/discord': [discord.link, 'recent'], 'GET /account/discord/callback': [discord.linked, 'user'],
  'POST /account/discord/unlink': [discord.unlink, 'recent'],
  'POST /account/sessions/remove': [accounts.removeSession, 'user'],
  'POST /account/export': [accounts.exportData, 'recent'],
  'GET /account/delete': [accounts.deletePage, 'recent'], 'POST /account/delete': [accounts.deleteAccount, 'recent'],
  'GET /admin': [adminPage, 'admin'], 'GET /admin/log': [logPage, 'admin'],
}

const POLICY = "default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self' data:; font-src 'self'; media-src 'self'; " +
  "connect-src 'self'; form-action 'self' https://discord.com; base-uri 'none'; frame-ancestors 'none'"

export function createApp({ config, db, countryOf, provider, fetch = globalThis.fetch, mail = createMailer(config, fetch) }) {
  const files = loadFiles([[fileURLToPath(new URL('..', import.meta.url)), '/'], [fileURLToPath(new URL('assets', import.meta.url)), '/assets/']], config)
  const stats = new Stats(db, { countryOf, host: config.hostname, links: outsideLinks(files, config.base) })
  const limits = new AddressLimits()
  const billing = createBilling(db, provider)
  // Without a secret nothing can be signed, so accounts stay off. The public pages still work.
  const keys = config.secret && secrets(config.secret)
  const cookieName = (name) => (config.https ? `__Host-${name}` : name)

  function readCookies(req) {
    const cookies = {}
    for (const pair of (req.headers.cookie ?? '').split(/;\s*/)) {
      const at = pair.indexOf('=')
      for (const name of ['session', 'flow']) if (pair.slice(0, at) === cookieName(name)) cookies[name] = pair.slice(at + 1)
    }
    return cookies
  }
  function whoIs(cookies) {
    const found = keys && accounts.readSession({ config, db, cookies })
    return found && { ...found, csrf: keys.sign(`csrf ${sha256(cookies.session)}`) }
  }

  async function handle(req, res) {
    if (!URL.canParse(req.url, config.base)) return void res.writeHead(400).end()
    const url = new URL(req.url, config.base)
    const path = url.pathname
    const { headers } = req
    res.setHeader('x-content-type-options', 'nosniff')
    res.setHeader('referrer-policy', 'strict-origin-when-cross-origin')
    res.setHeader('permissions-policy', 'camera=(), microphone=(), geolocation=(), browsing-topics=()')
    res.setHeader('cross-origin-opener-policy', 'same-origin')
    res.setHeader('content-security-policy', POLICY)
    if (config.https) res.setHeader('strict-transport-security', 'max-age=31536000')

    if (path === '/healthz') {
      db.prepare('SELECT 1').get()
      return void res.writeHead(200, { 'content-type': 'text/plain', 'cache-control': 'no-store' }).end('ok')
    }
    if (headers.host === `www.${config.host}`) return void res.writeHead(301, { location: config.base + url.pathname + url.search }).end()
    if (path === '/cloud') return void res.writeHead(301, { location: '/cloud.html' }).end()
    if (path === '/index.html') return void res.writeHead(301, { location: '/' }).end()

    const ip = addressOf(req, config.proxies)
    const file = files.get(path === '/' ? '/index.html' : path)
    if (file) {
      if (req.method !== 'GET' && req.method !== 'HEAD') return void res.writeHead(405, { allow: 'GET, HEAD' }).end()
      if (file.page && req.method === 'GET' && headers['sec-purpose'] === undefined && limits.allow(ip, 'views', 300, 3600)) stats.view(path === '/' ? 'Home' : path.slice(1), headers, ip)
      const who = file.page && whoIs(readCookies(req))
      if (who) return sendPersonal(req, res, file, { ...who, here: path, open: config.open })
      return sendFile(req, res, file, url.searchParams.get('v'))
    }

    res.setHeader('cache-control', 'no-store')
    res.setHeader('x-robots-tag', 'noindex')
    const answer = await answerFor(req, url, ip)
    if (answer.location) answer.headers = { location: answer.location }
    if (answer.cookies?.length) res.setHeader('set-cookie', answer.cookies)
    res.writeHead(answer.status, { 'content-type': answer.type ?? 'text/html; charset=utf-8', ...answer.headers }).end(answer.body)
  }

  async function answerFor(req, url, ip) {
    const c = { config, db, keys, stats, billing, mail, fetch, req, query: url.searchParams, cookies: readCookies(req), form: new URLSearchParams() }
    const cookies = []
    const done = (answer) => ({ ...answer, cookies })
    c.setCookie = (name, value, age) => cookies.push(`${cookieName(name)}=${value}; Path=/; HttpOnly; SameSite=Lax; Max-Age=${age}${config.https ? '; Secure' : ''}`)
    c.redirect = (location) => ({ status: 303, location })
    c.json = (data, status = 200) => ({ status, type: 'application/json', body: JSON.stringify(data) })
    c.publicPage = (parts, status = 200) => ({ status, body: withVersions(page({ ...parts, open: config.open }), files) })
    c.page = (parts, status = 200) => ({ status, body: withVersions(page({ ...parts, user: c.user, admin: c.admin, csrf: c.csrf, here: url.pathname, open: config.open }), files) })
    c.allowAddress = (what, max, seconds) => limits.allow(ip, what, max, seconds)
    const message = (title, text, status) => c.page({ title, body: html`<div class="narrow">${folder('Coldcase', html`<h1>${title}</h1><p>${text}</p><a class="button main" href="/">Go to the home page</a>`)}</div>` }, status)

    Object.assign(c, whoIs(c.cookies))

    if (req.method === 'POST' && url.pathname === '/webhooks/billing') {
      const body = await readBody(req)
      return { status: body === undefined ? 413 : billing.webhook(body, req.headers), type: 'text/plain', body: '' }
    }
    const route = ROUTES[`${req.method} ${url.pathname}`]
    const isClick = req.method === 'POST' && url.pathname === '/api/click'
    if (!route && !isClick) return message('This file is missing', "We looked in every drawer, but there's nothing at this address.", 404)
    // Accounts open by themselves once the settings are there. The log says which ones are missing. If only the mail
    // doesn't work, people who already have an account can still log in.
    if (!isClick && (!keys || (!config.open && /^\/(register|verify|reset)/.test(url.pathname)))) {
      return c.page({ title: 'Accounts are not open yet', body: html`<div class="narrow">${folder('Accounts', html`<h1>Accounts are not open yet</h1>
  <p>You don't need one to play. Coldcase is free and runs on your own computer.</p>
  <a class="button main" href="/#install">Install Coldcase</a>
  <p class="fine">Here for the hosted dashboard? <a href="/cloud.html">See Coldcase Cloud</a></p>`, 'NOT OPEN YET')}</div>` }, req.method === 'GET' ? 200 : 503)
    }

    const wantsJson = /json/.test(req.headers['content-type'] ?? '')
    if (req.method === 'POST') {
      // Another website can't send a form here in your name: browsers always say where a form comes from.
      const { origin, 'sec-fetch-site': site } = req.headers
      if (origin ? origin !== config.base : site !== 'same-origin') return message("That didn't work", 'This form came from somewhere else. Open the page again and try once more.', 403)
      const body = await readBody(req)
      if (body === undefined) return message("That didn't work", 'That was too much text.', 413)
      if (isClick) {
        if (limits.allow(ip, 'clicks', 200, 3600)) stats.click(body.toString(), req.headers)
        return { status: 204 }
      }
      try {
        if (wantsJson) c.data = JSON.parse(body)
        else c.form = new URLSearchParams(body.toString())
      } catch {
        return c.json({ error: "That didn't work." }, 400)
      }
    }

    const [act, needs] = route
    if (needs) {
      if (!c.user) return done(wantsJson ? c.json({ next: '/login' }, 401) : c.redirect(accounts.loginPath(req.method === 'GET' ? url.pathname : '')))
      if (needs === 'admin' && !c.admin) return message('This drawer is locked', 'Only the people who run Coldcase can open it.', 403)
      if (req.method === 'POST' && !same(c.csrf, (c.form.get('csrf') ?? req.headers['x-csrf']) || '')) return message("That didn't work", 'This page was open for too long. Open it again and try once more.', 403)
      if (needs === 'recent' && !accounts.isRecent(c)) {
        const next = `/confirm?next=${encodeURIComponent(req.method === 'GET' ? url.pathname : '/account')}`
        return done(wantsJson ? c.json({ next }, 403) : c.redirect(next))
      }
    } else if (c.user && req.method === 'GET') return c.redirect(accounts.landing(c))
    return done(await act(c))
  }

  const server = createServer({ requestTimeout: 30_000, headersTimeout: 15_000 }, (req, res) => handle(req, res).catch((error) => {
    // The path without its question part, and nothing about the visitor.
    console.error(`${req.method} ${req.url.split('?')[0].slice(0, 100)} failed:`, error.message)
    if (!res.headersSent) res.writeHead(500, { 'content-type': 'text/plain' })
    res.end('Something went wrong. Try again in a moment.')
  }))
  return { server, stats, billing, files }
}
export { ROUTES }

async function readBody(req, max = 64 * 1024) {
  const parts = []
  let size = 0
  for await (const part of req) {
    size += part.length
    if (size > max) return
    parts.push(part)
  }
  return Buffer.concat(parts)
}

// Each proxy adds the address it saw at the end, and a visitor can make up the ones before that. Our own proxies have
// private addresses, so the last public one is the visitor. PROXY_HOPS says exactly which one to take instead.
export function addressOf(req, proxies) {
  const seen = (req.headers['x-forwarded-for'] ?? '').split(',').map((v) => v.trim().replace(/^::ffff:/i, '')).filter((v) => isIP(v))
  const found = proxies === undefined ? seen.findLast((ip) => !isPrivate(ip)) ?? seen.at(-1) : proxies > 0 ? seen.at(-proxies) : undefined
  return found ?? (req.socket.remoteAddress ?? '').replace(/^::ffff:/i, '')
}
