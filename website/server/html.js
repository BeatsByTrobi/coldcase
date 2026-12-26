// Pages made on the server. html`` escapes every value, unless it was made with html`` or raw().
const ENTITIES = { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }
export const escape = (value) => String(value).replace(/[&<>"']/g, (c) => ENTITIES[c])

class Safe {
  constructor(text) { this.text = text }
  toString() { return this.text }
}
export const raw = (text) => new Safe(text)
const show = (value) => {
  if (value === undefined || value === null || value === false) return ''
  if (Array.isArray(value)) return value.map(show).join('')
  return value instanceof Safe ? value.text : escape(value)
}
export const html = (parts, ...values) => raw(parts.reduce((all, part, n) => all + show(values[n - 1]) + part))

// The menu of every page. The public pages hold a copy for GitHub Pages, from when accounts are not open; the
// server always puts this one in its place. On a narrow screen everything except Cloud moves into the menu.
export function menu({ user, admin, csrf, here, open } = {}) {
  const link = ([href, name], kind) => html`<a${kind && html` class="${kind}"`} href="${href}"${href === here && raw(' aria-current="page"')}>${name}</a>`
  const cloud = ['/cloud.html', 'Cloud']
  const about = [['/#how', 'How it works'], ['/wiki.html', 'Wiki'], ['https://github.com/BeatsByTrobi/coldcase', 'GitHub'], ['/#install', 'Install']]
  const settings = ['/account', 'Account settings']
  const logout = html`<form method="post" action="/logout"><input type="hidden" name="csrf" value="${csrf}"><button>Log out</button></form>`
  const own = user ? [...(admin ? [['/admin', 'Admin']] : []), settings] : open ? [['/login', 'Log in'], ['/register', 'Sign up']] : []
  return html`<nav aria-label="Main">
    ${link(cloud)}${about.map((l) => link(l, 'far'))}
    ${user ? html`${admin && link(own[0], 'far')}<button class="far" popovertarget="account-menu">Account</button>
    <div class="menu" id="account-menu" popover>${link(settings)}${logout}</div>` : open && html`${link(own[0], 'far')}${link(own[1], 'button main small far')}`}
    <button class="near" popovertarget="menu">Menu</button>
    <div class="menu" id="menu" popover>${[cloud, ...about, ...own].map((l) => link(l))}${user && logout}</div>
  </nav>`
}
export const loginLink = (user, open) => (user ? html`<a href="/account">Account</a>` : open ? html`<a href="/login">Log in</a>` : '')

const foot = (user, open) => html`<footer class="wrap">
  <p>Coldcase is free and open source, under the MIT License</p>
  <nav aria-label="Footer">
    <a href="/">Home</a>
    <a href="/wiki.html">Wiki</a>
    <a href="/cloud.html">Cloud</a>
    <a href="/terms.html">Terms</a>
    <a href="/privacy.html">Privacy</a>
    <a href="/cookies.html">Cookies</a>
    <a href="/contact.html">Contact</a>
    ${loginLink(user, open)}
  </nav>
</footer>`

// Every page made here is private or about logging in, so search engines are told to skip it.
export function page({ title, body, user, admin, here, csrf, script, wide, open }) {
  return `<!doctype html>\n${html`<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>${title} · Coldcase</title>
<meta name="robots" content="noindex">
<meta name="theme-color" content="#141415">
${csrf && html`<meta name="csrf" content="${csrf}">`}
<link rel="icon" href="/icon.svg">
<link rel="stylesheet" href="/style.css">
<link rel="stylesheet" href="/assets/app.css">
${script && html`<script src="${script}" defer></script>`}
</head>
<body>
<a class="skip" href="#main">Skip to content</a>
<header class="wrap top">
  <a class="brand" href="/"><img src="/icon.svg" width="28" height="28" alt="">Coldcase</a>
  ${menu({ user, admin, csrf, here, open })}
</header>
<main id="main" class="${wide ? 'wrap app' : 'wrap desk'}">
${body}
</main>
${foot(user, open)}
</body>
</html>`}\n`
}

// One case file with a form or a message in it.
export const folder = (tab, body, stamp) => html`<div class="file"><div class="tab">${tab}</div>
<div class="folder"><div class="sheet">${stamp && html`<span class="stamp">${stamp}</span>`}${body}</div></div></div>`
export const notice = (text, bad) => text && html`<p class="notice${bad ? ' bad' : ''}" role="${bad ? 'alert' : 'status'}">${text}</p>`
