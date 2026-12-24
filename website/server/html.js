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

const foot = (user) => html`<footer class="wrap">
  <p>Coldcase is free and open source, under the MIT License</p>
  <nav aria-label="Footer">
    <a href="/">Home</a>
    <a href="/wiki.html">Wiki</a>
    <a href="/terms.html">Terms</a>
    <a href="/privacy.html">Privacy</a>
    <a href="/cookies.html">Cookies</a>
    <a href="/contact.html">Contact</a>
    ${user ? html`<a href="/account">Account</a>` : html`<a href="/login">Log in</a>`}
  </nav>
</footer>`

// Every page made here is private or about logging in, so search engines are told to skip it.
export function page({ title, body, user, here, csrf, script, wide }) {
  const link = (href, name) => html`<a href="${href}"${here === href ? raw(' aria-current="page"') : ''}>${name}</a>`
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
  <nav aria-label="Main" class="keep">
    ${user ? html`${link('/admin', 'Statistics')}${link('/account', 'Account')}
    <form method="post" action="/logout"><input type="hidden" name="csrf" value="${csrf}"><button class="link">Log out</button></form>`
      : html`${link('/wiki.html', 'Wiki')}<a href="https://github.com/BeatsByTrobi/coldcase">GitHub</a>`}
  </nav>
</header>
<main id="main" class="${wide ? 'wrap app' : 'wrap desk'}">
${body}
</main>
${foot(user)}
</body>
</html>`}\n`
}

// One case file with a form or a message in it.
export const folder = (tab, body, stamp) => html`<div class="file"><div class="tab">${tab}</div>
<div class="folder"><div class="sheet">${stamp && html`<span class="stamp">${stamp}</span>`}${body}</div></div></div>`
export const notice = (text, bad) => text && html`<p class="notice${bad ? ' bad' : ''}" role="${bad ? 'alert' : 'status'}">${text}</p>`
