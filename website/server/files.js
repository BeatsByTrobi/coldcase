// The public pages: plain files, read once when the server starts and sent from memory.
import { createHash } from 'node:crypto'
import { readdirSync, readFileSync } from 'node:fs'
import { extname, join } from 'node:path'
import { brotliCompressSync, constants, gzipSync } from 'node:zlib'
import { escape, html, loginLink, menu } from './html.js'

const TYPES = { '.html': 'text/html; charset=utf-8', '.css': 'text/css; charset=utf-8', '.js': 'text/javascript; charset=utf-8', '.svg': 'image/svg+xml',
  '.txt': 'text/plain; charset=utf-8', '.xml': 'application/xml; charset=utf-8', '.png': 'image/png', '.webp': 'image/webp', '.mp4': 'video/mp4', '.woff2': 'font/woff2' }

// The legal pages say who runs the site and how to reach them. Those come from the server's settings. The files hold
// wording that is right without them, and <!--with-contact ... --> has what to say once there is an address. It works the
// same for accounts: the files say they are not open yet, and <!--accounts-open ... --> is for when they are.
function fill(text, { contact, operator, hosting, open }) {
  const put = (name, value) => { text = text.replace(new RegExp(`<!--${name}-->([\\s\\S]*?)<!--/${name}-->`, 'g'), (_, words) => value ?? words) }
  const mail = contact && `<a href="mailto:${escape(contact)}">${escape(contact)}</a>`
  text = text.replace(/<!--with-contact([\s\S]*?)-->/g, (_, words) => (mail ? words.trim().replaceAll('{contact}', () => mail) : ''))
  put('without-contact', mail && '')
  text = text.replace(/<!--accounts-open([\s\S]*?)-->/g, (_, words) => (open ? words.trim() : ''))
  put('accounts-closed', open ? '' : undefined)
  put('operator', operator && escape(operator))
  put('hosting', hosting && `a server at ${escape(hosting)}`)
  return text
}

// What depends on who is looking: the menu, the link in the footer, and a part of the Cloud page.
export function personal(text, { user, admin, csrf, here, open } = {}) {
  const put = (name, value) => { text = text.replace(new RegExp(`<!--${name}-->([\\s\\S]*?)<!--/${name}-->`), (_, words) => value ?? words) }
  put('nav', menu({ user, admin, csrf, here, open }))
  put('login', loginLink(user, open))
  put('member', user && html`<section id="account">
<h2>Your Cloud</h2>
<p>You're logged in as ${user.email}. There is no dashboard here yet, because Cloud isn't open. Once it opens, you'll find yours on this page.</p>
<table class="state"><tbody>
<tr><th scope="row">Your account</th><td>Ready</td></tr>
<tr><th scope="row">Your dashboard</th><td>Not available yet</td></tr>
<tr><th scope="row">Paid plan</th><td>None. Nothing can be bought</td></tr>
</tbody></table>
<div class="actions"><a class="button main" href="/account">Account settings</a><a class="button" href="/wiki.html#dashboard-install">Host the dashboard yourself</a></div>
</section>`)
  return text
}

// Puts a piece of the content of every stylesheet and script in its address: style.css?v=Ab12Cd34. When one changes, so
// does its address. Otherwise a browser would show a new page with the old stylesheet it still had.
export const withVersions = (text, files, from = '/') => text.replace(/(href|src)="([^"?:]+\.(?:css|js))"/g, (all, name, path) => {
  const file = files.get(new URL(path, `http://x${from}`).pathname)
  return file ? `${name}="${path}?v=${file.version}"` : all
})

// Only files straight in these folders with a type from the list. The server's own code is never one of them.
export function loadFiles(folders, config) {
  const files = new Map()
  const all = folders.flatMap(([folder, prefix]) => readdirSync(folder, { withFileTypes: true })
    .filter((entry) => entry.isFile() && TYPES[extname(entry.name)]).map(({ name }) => [prefix + name, join(folder, name)]))
  const isPage = ([path]) => path.endsWith('.html')
  // Pages come last, because they need the versions of the others.
  for (const [path, source] of [...all.filter((f) => !isPage(f)), ...all.filter(isPage)]) {
    const type = TYPES[extname(path)]
    let body = readFileSync(source)
    const text = isPage([path]) ? withVersions(fill(body.toString(), config), files, path) : undefined
    if (text) body = Buffer.from(personal(text, { here: path, open: config.open }))
    const small = /text|xml|javascript/.test(type) && { br: brotliCompressSync(body, { params: { [constants.BROTLI_PARAM_QUALITY]: 9 } }), gzip: gzipSync(body) }
    const hash = createHash('sha256').update(body).digest('base64url')
    files.set(path, { type, body, small, text, page: Boolean(text), etag: `"${hash.slice(0, 22)}"`, version: hash.slice(0, 8) })
  }
  return files
}

// For someone who is logged in. It has their name in it, so nothing may keep a copy.
export function sendPersonal(req, res, file, who) {
  const zip = /\bgzip\b/.test(req.headers['accept-encoding'] ?? '')
  const text = personal(file.text, who)
  res.writeHead(200, { 'content-type': file.type, 'cache-control': 'private, no-store', ...(zip && { 'content-encoding': 'gzip' }) })
    .end(req.method === 'HEAD' ? undefined : zip ? gzipSync(text) : text)
}

export function sendFile(req, res, file, version) {
  // With the right version a file never changes. Without it, a browser has to ask each time if its copy is still good.
  const keep = version === file.version ? 'public, max-age=31536000, immutable' : /html|css|javascript/.test(file.type) ? 'no-cache' : 'public, max-age=3600'
  const headers = { 'content-type': file.type, 'cache-control': keep, vary: 'accept-encoding' }
  const accepts = req.headers['accept-encoding'] ?? ''
  const coding = file.small && (/\bbr\b/.test(accepts) ? 'br' : /\bgzip\b/.test(accepts) ? 'gzip' : undefined)
  const etag = coding ? file.etag.replace(/"$/, `-${coding}"`) : file.etag
  headers.etag = etag
  if (req.headers['if-none-match']?.split(/,\s*/).includes(etag)) return void res.writeHead(304, headers).end()
  let body = coding ? file.small[coding] : file.body
  let status = 200
  if (coding) headers['content-encoding'] = coding
  if (!file.small) {
    headers['accept-ranges'] = 'bytes' // Safari only plays videos it can ask for in parts
    const [, first, last] = req.headers.range?.match(/^bytes=(\d*)-(\d*)$/) ?? []
    if (first || last) {
      const start = first ? +first : Math.max(0, body.length - last)
      const end = first && last ? Math.min(+last, body.length - 1) : body.length - 1
      if (start > end) return void res.writeHead(416, { 'content-range': `bytes */${body.length}` }).end()
      headers['content-range'] = `bytes ${start}-${end}/${body.length}`
      body = body.subarray(start, end + 1)
      status = 206
    }
  }
  res.writeHead(status, { ...headers, 'content-length': body.length }).end(req.method === 'HEAD' ? undefined : body)
}

// Every outside link on the public pages, for counting clicks.
export function outsideLinks(files, base) {
  const links = new Set()
  for (const { page, body } of files.values()) {
    if (page) for (const [, url] of body.toString().matchAll(/<a\b[^>]*href="(https?:[^"]+)"/g)) links.add(url.replace(/&amp;/g, '&'))
  }
  return new Set([...links].filter((url) => !url.startsWith(base)).map((url) => new URL(url).href))
}
