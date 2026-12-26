// Registering, logging in and the account page.
//
// Everyone can have an account. Admins are the accounts whose confirmed address is in ADMIN_EMAILS. isAdmin() is the one
// place that decides, and it is asked again on every request.
import { renderSVG } from 'uqr'
import { clean, now, transaction } from './db.js'
import { folder, html, notice, raw } from './html.js'
import { readBrowser } from './stats.js'
import { allow, base32, checkPassword, emailCode, hashPassword, passwordProblem, recoveryCode, same, sha256, token, totpStep } from './security.js'
import { randomBytes } from 'node:crypto'

const MINUTE = 60
const FLOW = 15 * MINUTE // how long a code or a half finished login works
const RECENT = 15 * MINUTE // how long after logging in you can change important things
const TRIES = 5
export const SLOW_DOWN = 'Too many tries. Wait a while, then try again.'
const WRONG_CODE = "That code isn't right, or it's too old."
const WRONG_LOGIN = "That email and password don't match."

export const isAdmin = (config, email) => config.admins.includes(email.toLowerCase())
const readEmail = (text) => {
  const email = String(text ?? '').trim().toLowerCase()
  return email.length <= 254 && /^[^\s@<>"',;:]+@[^\s@<>"',;:]+\.[^\s@<>"',;:]+$/.test(email) ? email : undefined
}
const date = (at) => new Date(at * 1000).toISOString().slice(0, 16).replace('T', ' ')

export const log = (c, userId, action) =>
  c.db.prepare('INSERT INTO audit(at,user_id,action) VALUES(?,?,?)').run(now(), userId ?? null, action)

// Flows: the browser holds a random token in a cookie, the database only its hash.
export function startFlow(c, kind, { user, email, data, code } = {}) {
  const secret = token()
  c.db.prepare('DELETE FROM flows WHERE token=? OR expires<?').run(sha256(c.cookies.flow ?? ''), now())
  c.db.prepare('INSERT INTO flows(token,kind,user_id,email,data,code,expires) VALUES(?,?,?,?,?,?,?)').run(sha256(secret), kind,
    user?.id ?? null, email ?? null, data ? JSON.stringify(data) : null, code ? c.keys.sign(`${secret} ${code}`) : null, now() + FLOW)
  c.setCookie('flow', secret, FLOW)
}
export const getFlow = (c, kind) => c.cookies.flow &&
  c.db.prepare('SELECT * FROM flows WHERE token=? AND kind=? AND expires>? AND tries<?').get(sha256(c.cookies.flow), kind, now(), TRIES)
// Counts the try before looking at it, so many guesses at the same moment don't get extra ones.
export const tryFlow = (c, kind) => c.cookies.flow && c.db.prepare(
  'UPDATE flows SET tries=tries+1 WHERE token=? AND kind=? AND expires>? AND tries<? RETURNING *').get(sha256(c.cookies.flow), kind, now(), TRIES)
// True for one caller only, so a code can't be used twice.
export function endFlow(c, flow) {
  c.setCookie('flow', '', 0)
  return c.db.prepare('DELETE FROM flows WHERE token=?').run(flow.token).changes === 1
}
const codeFits = (c, flow, code) => Boolean(flow?.code) &&
  same(flow.code, c.keys.sign(`${c.cookies.flow} ${String(code ?? '').replace(/\D/g, '')}`))

// Also a limit for everyone together, so nobody can use us to send a flood of email.
const mayMail = (c, email) => c.allowAddress('mail', 10, 3600) && allow(c.db, limitKeys(c, email)[MAIL], 5, 3600) && allow(c.db, 'mail', 300, 3600)
const userByEmail = (c, email) => c.db.prepare('SELECT * FROM users WHERE email=?').get(email)
const limitKeys = (c, email) => ['mail', 'login', 'second'].map((what) => c.keys.sign(`${what} ${email}`))
const [MAIL, LOGIN, SECOND] = [0, 1, 2]

export function startSession(c, user, how) {
  const secret = token()
  if (c.cookies.session) c.db.prepare('DELETE FROM sessions WHERE token=?').run(sha256(c.cookies.session))
  c.db.prepare('INSERT INTO sessions(id,token,user_id,browser,created,seen,confirmed) VALUES(?,?,?,?,?,?,?)')
    .run(token(9), sha256(secret), user.id, readBrowser(c.req.headers['user-agent']).join(' on '), now(), now(), now())
  c.setCookie('session', secret, 30 * 86400)
  log(c, user.id, how)
}

export function readSession(c) {
  if (!c.cookies.session) return
  const found = c.db.prepare('SELECT * FROM sessions WHERE token=? AND created>? AND seen>?')
    .get(sha256(c.cookies.session), now() - 30 * 86400, now() - 14 * 86400)
  const user = found && c.db.prepare('SELECT * FROM users WHERE id=?').get(found.user_id)
  if (!user) return
  if (found.seen < now() - 5 * MINUTE) c.db.prepare('UPDATE sessions SET seen=? WHERE id=?').run(now(), found.id)
  return { session: found, user, admin: isAdmin(c.config, user.email) }
}
export const isRecent = (c) => c.session.confirmed > now() - RECENT

// Pages

const field = (name, label, more) => html`<label for="${name}">${label}</label><input id="${name}" name="${name}" required ${raw(more)}>`
const EMAIL = 'type="email" autocomplete="username" maxlength="254"'
const NEW_PASSWORD = 'type="password" autocomplete="new-password" minlength="12" maxlength="200" aria-describedby="rule"'
const CODE = 'inputmode="numeric" autocomplete="one-time-code" maxlength="12"'
const RULE = html`<p class="fine" id="rule">At least 12 characters. A few random words work well.</p>`
const csrf = (c) => html`<input type="hidden" name="csrf" value="${c.csrf}">`
const show = (c, title, tab, body, { bad, stamp, script, status } = {}) => c.page({ title, script, body: html`<div class="narrow">
  ${folder(tab, html`<h1>${title}</h1>${notice(bad, true)}${body}`, stamp)}</div>` }, status ?? (bad ? 400 : 200))

// Where someone goes after logging in: the page they asked for, or else Cloud.
const AFTER = ['/account', '/admin', '/admin/log']
const wanted = (c) => AFTER.find((path) => path === c.query.get('next'))
export const landing = (c) => wanted(c) ?? '/cloud.html'
export const loginPath = (path) => (AFTER.includes(path) ? `/login?next=${encodeURIComponent(path)}` : '/login')
const keepNext = (c) => (wanted(c) ? `?next=${encodeURIComponent(wanted(c))}` : '')

export const registerPage = (c, bad, status) => show(c, 'Sign up', 'New file', html`<p>For Coldcase Cloud. An account costs nothing. Cloud itself isn't open yet, and you don't need an account to <a href="/#install">play on your own computer</a>.</p>
  <form method="post" action="/register">${field('email', 'Email', EMAIL)}${field('password', 'Password', NEW_PASSWORD)}${RULE}
  <p class="fine">By signing up you agree to our <a href="/terms.html">terms</a>. The <a href="/privacy.html">privacy policy</a> says what we keep.</p>
  <button class="button main">Sign up</button></form>
  <p class="fine">Already have an account? <a href="/login">Log in</a></p>`, { bad, status })

export const loginPage = (c, bad, status) => show(c, 'Log in', 'Accounts', html`${!c.config.open && html`<p>New accounts are not open yet. This page is only for people who already have one.</p>`}
  ${notice(c.query.get('done') === 'reset' && 'Your password is changed. Log in with the new one.')}
  <form method="post" action="/login${keepNext(c)}">${field('email', 'Email', EMAIL)}
  ${field('password', 'Password', 'type="password" autocomplete="current-password" maxlength="200"')}
  <button class="button main">Log in</button></form>
  <button class="button" data-passkey="login" hidden>Use a passkey</button><p class="notice bad" id="passkey-problem" role="alert" hidden></p>
  ${c.config.open && html`<p class="fine"><a href="/reset">Forgot your password?</a> · New here? <a href="/register">Sign up</a></p>`}`, { bad, status, script: '/assets/passkeys.js' })

const codePage = (c, { title, action, text, extra, button = 'Continue', back }, bad, status) => show(c, title, 'Accounts', html`<p>${text}</p>
  <form method="post" action="${action}">${c.user && csrf(c)}${field('code', 'Code', `${CODE} autofocus`)}${extra}
  <button class="button main">${button}</button></form><p class="fine"><a href="${back}">Start again</a></p>`, { bad, status })

export const verifyPage = (c, bad, status) => codePage(c, { title: 'Check your email', action: '/verify', back: '/register',
  text: "We've sent you an email with a code. It works for 15 minutes. Nothing there? Look in your spam folder too." }, bad, status)
export const resetPage = (c, bad, status) => show(c, 'Reset your password', 'Accounts', html`<p>We'll send a code to your email address.</p>
  <form method="post" action="/reset">${field('email', 'Email', EMAIL)}<button class="button main">Send a code</button></form>
  <p class="fine"><a href="/login">Back to log in</a></p>`, { bad, status })
export const resetCodePage = (c, bad, status) => codePage(c, { title: 'Choose a new password', action: '/reset/code', back: '/reset',
  text: "If this address has an account, we've sent it a code. It works for 15 minutes.", button: 'Change password',
  extra: html`${field('password', 'New password', NEW_PASSWORD)}${RULE}` }, bad, status)
export const secondPage = (c, bad, status) => show(c, 'One more step', 'Accounts', html`<p>Type the code from your authenticator app. You can also use a recovery code.</p>
  <form method="post" action="/login/code${keepNext(c)}">${field('code', 'Code', 'autocomplete="one-time-code" maxlength="40" autofocus')}<button class="button main">Log in</button></form>
  <p class="fine"><a href="/login">Start again</a></p>`, { bad, status })

// Registering

export async function register(c) {
  const email = readEmail(c.form.get('email'))
  const password = c.form.get('password') ?? ''
  if (!email) return registerPage(c, "That doesn't look like an email address.")
  const problem = passwordProblem(password, email)
  if (problem) return registerPage(c, problem)
  if (!mayMail(c, email)) return registerPage(c, SLOW_DOWN, 429)
  // From here every address gets the same answer after the same work, so nobody learns who has an account.
  const hash = await hashPassword(password)
  let sent
  if (userByEmail(c, email)) {
    startFlow(c, 'register')
    sent = c.mail(email, { subject: 'You already have an account', lines: ['Someone tried to sign up at Coldcase with your email address, but you already have an account.',
      `Forgot your password? Choose a new one at ${c.config.base}/reset. If this wasn't you, you don't have to do anything.`] })
  } else {
    const code = emailCode()
    startFlow(c, 'register', { email, data: { password: hash }, code })
    sent = c.mail(email, { subject: 'Your Coldcase code', code, lines: ['Use this code to finish signing up. It works for 15 minutes.', "If this wasn't you, you can ignore this email."] })
  }
  if (!await sent) return registerPage(c, "We couldn't send the email. Check the address, or try again later.", 503)
  return c.redirect('/verify')
}

export function verify(c) {
  if (!c.allowAddress('code', 30, 900)) return verifyPage(c, SLOW_DOWN, 429)
  const flow = tryFlow(c, 'register')
  if (!codeFits(c, flow, c.form.get('code')) || !endFlow(c, flow)) return verifyPage(c, WRONG_CODE)
  if (userByEmail(c, flow.email)) return verifyPage(c, WRONG_CODE)
  const user = { id: token(16) }
  c.db.prepare('INSERT INTO users(id,email,password,created) VALUES(?,?,?,?)').run(user.id, flow.email, JSON.parse(flow.data).password, now())
  startSession(c, user, 'Registered')
  return c.redirect(landing(c))
}

// Logging in

export async function login(c) {
  const email = readEmail(c.form.get('email'))
  const password = String(c.form.get('password') ?? '').slice(0, 200)
  if (!c.allowAddress('login', 10, 900) || !allow(c.db, limitKeys(c, email ?? '')[LOGIN], 30, 3600)) return loginPage(c, SLOW_DOWN, 429)
  const user = email ? userByEmail(c, email) : undefined
  if (!await checkPassword(password, user?.password)) {
    if (user) log(c, user.id, 'Login failed')
    return loginPage(c, WRONG_LOGIN)
  }
  if (user.totp) {
    startFlow(c, 'second', { user })
    return c.redirect(`/login/code${keepNext(c)}`)
  }
  startSession(c, user, 'Logged in')
  return c.redirect(landing(c))
}

export function loginCode(c) {
  const flow = tryFlow(c, 'second')
  const user = flow && c.db.prepare('SELECT * FROM users WHERE id=?').get(flow.user_id)
  if (!user) return loginPage(c, 'That took too long. Log in again.')
  if (!c.allowAddress('code', 30, 900) || !allow(c.db, limitKeys(c, user.email)[SECOND], 20, 3600)) return secondPage(c, SLOW_DOWN, 429)
  const how = secondStep(c, user, c.form.get('code'))
  if (!how) {
    log(c, user.id, 'Second step failed')
    return secondPage(c, WRONG_CODE)
  }
  if (!endFlow(c, flow)) return loginPage(c, WRONG_CODE)
  startSession(c, user, how)
  return c.redirect(landing(c))
}

function secondStep(c, user, given) {
  const code = String(given ?? '').toLowerCase().replace(/\s/g, '')
  if (/^\d{6}$/.test(code)) {
    const step = totpStep(c.keys.open(user.totp), code, user.totp_step)
    // The step only goes up, so two logins can't use the same code.
    return step && c.db.prepare('UPDATE users SET totp_step=? WHERE id=? AND coalesce(totp_step,0)<?').run(step, user.id, step).changes === 1
      ? 'Logged in with a second step' : undefined
  }
  return c.db.prepare('DELETE FROM recovery_codes WHERE user_id=? AND code=?').run(user.id, sha256(code.replace(/-/g, ''))).changes === 1
    ? 'Logged in with a recovery code' : undefined
}

export function logout(c) {
  c.db.prepare('DELETE FROM sessions WHERE id=?').run(c.session.id)
  c.setCookie('session', '', 0)
  return c.redirect('/login')
}

// Resetting a password

export function reset(c) {
  const email = readEmail(c.form.get('email'))
  if (!email) return resetPage(c, "That doesn't look like an email address.")
  if (!mayMail(c, email)) return resetPage(c, SLOW_DOWN, 429)
  const user = userByEmail(c, email)
  const code = emailCode()
  startFlow(c, 'reset', user ? { user, email, code } : {})
  if (user) c.mail(email, { subject: 'Reset your password', code, lines: ['Use this code to choose a new password. It works for 15 minutes.', "If this wasn't you, you can ignore this email. Your password stays the same."] })
  return c.redirect('/reset/code')
}

export async function resetCode(c) {
  if (!c.allowAddress('code', 30, 900)) return resetCodePage(c, SLOW_DOWN, 429)
  const password = c.form.get('password') ?? ''
  const problem = passwordProblem(password) // without looking at the email: that would tell if there is an account
  if (problem) return resetCodePage(c, problem)
  const flow = tryFlow(c, 'reset')
  const hash = await hashPassword(password)
  if (!codeFits(c, flow, c.form.get('code')) || !endFlow(c, flow)) return resetCodePage(c, WRONG_CODE)
  transaction(c.db, () => {
    c.db.prepare('UPDATE users SET password=? WHERE id=?').run(hash, flow.user_id)
    c.db.prepare('DELETE FROM sessions WHERE user_id=?').run(flow.user_id)
    c.db.prepare('DELETE FROM flows WHERE user_id=?').run(flow.user_id)
    log(c, flow.user_id, 'Password reset')
  })
  tell(c, flow.email, 'Your password was changed', 'The password of your Coldcase account was changed with a code from this address. You are logged out everywhere.')
  return c.redirect('/login?done=reset')
}

const tell = (c, email, subject, text) =>
  c.mail(email, { subject, lines: [text, `Wasn't this you? Choose a new password at ${c.config.base}/reset right away.`] })

// Typing your password again before something important

const NEXT = ['/account', '/account/2fa', '/account/delete']
export const confirmPage = (c, bad, status) => show(c, "Confirm it's you", 'Account', html`<p>You're about to change something important, so show us it's really you.</p>
  <form method="post" action="/confirm">${csrf(c)}<input type="hidden" name="next" value="${c.form?.get('next') ?? c.query.get('next')}">
  ${field('password', 'Password', 'type="password" autocomplete="current-password" maxlength="200" autofocus')}<button class="button main">Confirm</button></form>
  <button class="button" data-passkey="confirm" hidden>Use a passkey</button><p class="notice bad" id="passkey-problem" role="alert" hidden></p>
  <p class="fine"><a href="/account">Back to your account</a></p>`, { bad, status, script: '/assets/passkeys.js' })
export async function confirm(c) {
  if (!c.allowAddress('login', 10, 900) || !allow(c.db, limitKeys(c, c.user.email)[LOGIN], 30, 3600)) return confirmPage(c, SLOW_DOWN, 429)
  if (!await checkPassword(String(c.form.get('password') ?? '').slice(0, 200), c.user.password)) return confirmPage(c, "That password isn't right.")
  c.db.prepare('UPDATE sessions SET confirmed=? WHERE id=?').run(now(), c.session.id)
  return c.redirect(NEXT.includes(c.form.get('next')) ? c.form.get('next') : '/account')
}

// The account page

const DONE = {
  password: 'Your password is changed. Other devices are logged out.', email: 'Your email address is changed.', twofactor: 'Two-factor authentication is off.',
  passkey: 'Your passkey is added.', removed: 'The passkey is removed.', sessions: 'Logged out there.', discord: 'Your Discord account is linked.',
  unlinked: 'Your Discord account is unlinked.', confirmed: "Thanks. You can make changes for the next 15 minutes.",
}
const FAILED = { discord: "Linking Discord didn't work. Try again.", taken: 'That Discord account is already linked to another account.' }
const small = (c, action, name, label, id) => html`<form method="post" action="${action}">${csrf(c)}<input type="hidden" name="id" value="${id}">
  <button class="link" aria-label="${label}: ${name}">${label}</button></form>`

export function accountPage(c, bad, status) {
  const all = (sql) => c.db.prepare(sql).all(c.user.id)
  const passkeys = all('SELECT * FROM passkeys WHERE user_id=? ORDER BY created')
  const sessions = all('SELECT * FROM sessions WHERE user_id=? ORDER BY seen DESC')
  const actions = all('SELECT * FROM audit WHERE user_id=? ORDER BY id DESC LIMIT 15')
  const [{ codes }] = all('SELECT count(*) AS codes FROM recovery_codes WHERE user_id=?')
  const post = (action, body, button, more = '') => html`<form method="post" action="${action}">${csrf(c)}${body}<button class="button"${raw(more)}>${button}</button></form>`
  return c.page({ title: 'Your account', script: '/assets/passkeys.js', body: html`<h1>Your account</h1>
  ${notice(DONE[c.query.get('done')])}${notice(bad ?? FAILED[c.query.get('failed')], true)}
  <div class="cards">
  <section aria-labelledby="t-email"><h2 id="t-email">Email</h2><p>${c.user.email}</p>
    ${post('/account/email', field('email', 'New email address', 'type="email" autocomplete="email" maxlength="254"'), 'Change email')}</section>
  <section aria-labelledby="t-password"><h2 id="t-password">Password</h2><p>Changing it logs you out on your other devices.</p>
    ${post('/account/password', html`${field('password', 'New password', NEW_PASSWORD)}${RULE}`, 'Change password')}</section>
  <section aria-labelledby="t-passkeys"><h2 id="t-passkeys">Passkeys</h2><p>Log in with your fingerprint, face or device PIN.</p>
    ${passkeys.length > 0 && html`<ul class="rows">${passkeys.map((k) => html`<li><span>${k.name}<small>Added ${date(k.created)}${k.used && `, last used ${date(k.used)}`}</small></span>${small(c, '/account/passkeys/remove', k.name, 'Remove', k.id)}</li>`)}</ul>`}
    <button class="button" data-passkey="add" hidden>Add a passkey</button><noscript><p>Adding a passkey needs JavaScript.</p></noscript>
    <p class="notice bad" id="passkey-problem" role="alert" hidden></p></section>
  <section aria-labelledby="t-2fa"><h2 id="t-2fa">Two-factor authentication</h2>
    ${c.user.totp ? html`<p>On. You have ${codes} recovery ${codes === 1 ? 'code' : 'codes'} left.</p><div class="actions">
      ${post('/account/2fa/codes', '', 'New recovery codes')}${post('/account/2fa/off', '', 'Turn off')}</div>`
      : html`<p>Off. Turn it on to also need a code from an app when you log in with your password.</p><a class="button" href="/account/2fa">Turn on</a>`}</section>
  <section aria-labelledby="t-discord"><h2 id="t-discord">Discord</h2>
    ${c.user.discord_id ? html`<p>Linked to Discord user ID ${c.user.discord_id}.</p>${post('/account/discord/unlink', '', 'Unlink')}`
      : c.config.discord ? html`<p>Not linked. We only save your Discord user ID.</p>${post('/account/discord', '', 'Link Discord')}`
        : html`<p>Not linked. You can't link Discord right now.</p>`}</section>
  <section aria-labelledby="t-cloud"><h2 id="t-cloud">Coldcase Cloud</h2><p>Not open yet, and there is nothing to buy. <a href="/cloud.html">See what it will be</a></p></section>
  <section aria-labelledby="t-sessions" class="full"><h2 id="t-sessions">Where you're logged in</h2>
    <ul class="rows">${sessions.map((s) => html`<li><span>${s.browser}${s.id === c.session.id && html` <b>This device</b>`}<small>Since ${date(s.created)}, last seen ${date(s.seen)} UTC</small></span>
      ${s.id !== c.session.id && small(c, '/account/sessions/remove', s.browser, 'Log out', s.id)}</li>`)}</ul>
    ${sessions.length > 1 && post('/account/sessions/remove', html`<input type="hidden" name="id" value="others">`, 'Log out everywhere else')}</section>
  <section aria-labelledby="t-log" class="full"><h2 id="t-log">What happened lately</h2>
    <ul class="rows">${actions.map((a) => html`<li><span>${a.action}</span><small>${date(a.at)} UTC</small></li>`)}</ul></section>
  <section aria-labelledby="t-data" class="full"><h2 id="t-data">Your data</h2><p>Download everything we have about you, or delete your account and its data.</p><div class="actions">
    ${post('/account/export', '', 'Download my data')}<a class="button danger" href="/account/delete">Delete account</a></div></section>
  </div>` }, status ?? (bad ? 400 : 200))
}

export async function changePassword(c) {
  const password = c.form.get('password') ?? ''
  const problem = passwordProblem(password, c.user.email)
  if (problem) return accountPage(c, problem)
  const hash = await hashPassword(password)
  c.db.prepare('UPDATE users SET password=? WHERE id=?').run(hash, c.user.id)
  c.db.prepare('DELETE FROM sessions WHERE user_id=? AND id<>?').run(c.user.id, c.session.id)
  log(c, c.user.id, 'Password changed')
  tell(c, c.user.email, 'Your password was changed', 'The password of your Coldcase account was changed.')
  return c.redirect('/account?done=password')
}

const emailCodePage = (c, bad, status) => codePage(c, { title: 'Check your new email', action: '/account/email/code', back: '/account',
  text: "If this address can be used, we've sent it a code. It works for 15 minutes." }, bad, status)
export { emailCodePage }
export function changeEmail(c) {
  const email = readEmail(c.form.get('email'))
  if (!email) return accountPage(c, "That doesn't look like an email address.")
  if (!mayMail(c, email)) return accountPage(c, SLOW_DOWN, 429)
  const code = emailCode()
  const free = !userByEmail(c, email)
  startFlow(c, 'email', free ? { user: c.user, email, code } : { user: c.user })
  if (free) c.mail(email, { subject: 'Confirm your new email address', code, lines: ['Use this code to connect this address to your Coldcase account. It works for 15 minutes.', "If this wasn't you, you can ignore this email."] })
  return c.redirect('/account/email/code')
}
export function changeEmailCode(c) {
  const flow = tryFlow(c, 'email')
  if (!codeFits(c, flow, c.form.get('code')) || flow.user_id !== c.user.id || !endFlow(c, flow) || userByEmail(c, flow.email)) return emailCodePage(c, WRONG_CODE)
  c.db.prepare('UPDATE users SET email=? WHERE id=?').run(flow.email, c.user.id)
  c.db.prepare('DELETE FROM sessions WHERE user_id=? AND id<>?').run(c.user.id, c.session.id)
  c.db.prepare("DELETE FROM flows WHERE user_id=?").run(c.user.id)
  log(c, c.user.id, 'Email address changed')
  c.mail(c.user.email, { subject: 'Your email address was changed', lines: ['Your Coldcase account now uses another email address.', "Wasn't this you? Contact us right away."] })
  return c.redirect('/account?done=email')
}

// Two-factor authentication

export function twoFactorPage(c, bad) {
  if (c.user.totp) return c.redirect('/account')
  let flow = getFlow(c, 'totp')
  let secret = flow?.user_id === c.user.id ? c.keys.open(JSON.parse(flow.data).secret) : undefined
  if (!secret) {
    secret = base32(randomBytes(20))
    startFlow(c, 'totp', { user: c.user, data: { secret: c.keys.seal(secret) } })
  }
  const uri = `otpauth://totp/Coldcase:${encodeURIComponent(c.user.email)}?secret=${secret}&issuer=Coldcase`
  return show(c, 'Turn on two-factor', 'Account', html`<p>Scan this with an authenticator app, then type the six digits it shows.</p>
  <div class="qr" role="img" aria-label="QR code for your authenticator app">${raw(renderSVG(uri, { border: 2 }))}</div>
  <p class="fine">Can't scan it? Type this key in the app: <code>${secret.match(/.{4}/g).join(' ')}</code></p>
  <form method="post" action="/account/2fa">${csrf(c)}${field('code', 'Code', CODE)}<button class="button main">Turn on</button></form>
  <p class="fine"><a href="/account">Back to your account</a></p>`, { bad })
}
export function turnOnTwoFactor(c) {
  const flow = tryFlow(c, 'totp')
  if (!flow || flow.user_id !== c.user.id || c.user.totp) return c.redirect('/account/2fa')
  const { secret } = JSON.parse(flow.data)
  const step = totpStep(c.keys.open(secret), String(c.form.get('code') ?? '').replace(/\s/g, ''))
  if (!step) return twoFactorPage(c, WRONG_CODE)
  endFlow(c, flow)
  c.db.prepare('UPDATE users SET totp=?, totp_step=? WHERE id=?').run(secret, step, c.user.id)
  log(c, c.user.id, 'Two-factor turned on')
  tell(c, c.user.email, 'Two-factor authentication is on', 'Your Coldcase account now asks for a code from your authenticator app.')
  return newRecoveryCodes(c)
}
export function newRecoveryCodes(c) {
  const codes = Array.from({ length: 10 }, recoveryCode)
  transaction(c.db, () => {
    c.db.prepare('DELETE FROM recovery_codes WHERE user_id=?').run(c.user.id)
    for (const code of codes) c.db.prepare('INSERT INTO recovery_codes(user_id,code) VALUES(?,?)').run(c.user.id, sha256(code.replace(/-/g, '')))
    log(c, c.user.id, 'New recovery codes made')
  })
  return show(c, 'Save your recovery codes', 'Account', html`<p>Each code works once, for when you lose your phone. Keep them somewhere safe. <strong>You won't see them again.</strong></p>
  <ul class="codes">${codes.map((code) => html`<li><code>${code}</code></li>`)}</ul><a class="button main" href="/account">I saved them</a>`)
}
export function turnOffTwoFactor(c) {
  c.db.prepare('UPDATE users SET totp=NULL, totp_step=NULL WHERE id=?').run(c.user.id)
  c.db.prepare('DELETE FROM recovery_codes WHERE user_id=?').run(c.user.id)
  log(c, c.user.id, 'Two-factor turned off')
  tell(c, c.user.email, 'Two-factor authentication is off', 'Your Coldcase account no longer asks for a code from an app.')
  return c.redirect('/account?done=twofactor')
}

export function removeSession(c) {
  const id = c.form.get('id')
  if (id === 'others') c.db.prepare('DELETE FROM sessions WHERE user_id=? AND id<>?').run(c.user.id, c.session.id)
  else c.db.prepare('DELETE FROM sessions WHERE user_id=? AND id=?').run(c.user.id, id)
  log(c, c.user.id, 'Logged out another device')
  return c.redirect('/account?done=sessions')
}

// Your data

export function exportData(c) {
  const all = (sql) => c.db.prepare(sql).all(c.user.id)
  const time = (at) => (at ? new Date(at * 1000).toISOString() : null)
  log(c, c.user.id, 'Data downloaded')
  return { status: 200, type: 'application/json; charset=utf-8', headers: { 'content-disposition': 'attachment; filename="coldcase-account.json"' }, body: JSON.stringify({
    email: c.user.email, created: time(c.user.created), twoFactor: Boolean(c.user.totp), discordUserId: c.user.discord_id,
    passkeys: all('SELECT name,created,used FROM passkeys WHERE user_id=?').map((k) => ({ name: k.name, added: time(k.created), lastUsed: time(k.used) })),
    sessions: all('SELECT browser,created,seen FROM sessions WHERE user_id=?').map((s) => ({ browser: s.browser, since: time(s.created), lastSeen: time(s.seen) })),
    activity: all('SELECT at,action FROM audit WHERE user_id=? ORDER BY id').map((a) => ({ at: time(a.at), action: a.action })),
    subscription: c.billing.subscription(c.user.id).status,
  }, null, 2) }
}

export const deletePage = (c, bad) => show(c, 'Delete your account', 'Account', html`<p>This deletes your account, your email address, passkeys, sessions, activity and Discord link. It can't be undone.</p>
  <p class="fine">Backups still hold them for a short while. The <a href="/privacy.html#keep">privacy policy</a> says how long.</p>
  <form method="post" action="/account/delete">${csrf(c)}${field('word', 'Type delete to confirm', 'autocomplete="off" autocapitalize="none"')}<button class="button danger">Delete my account</button></form>
  <p class="fine"><a href="/account">Keep my account</a></p>`, { bad })
export async function deleteAccount(c) {
  if (String(c.form.get('word') ?? '').trim().toLowerCase() !== 'delete') return deletePage(c, 'Type the word delete to confirm.')
  await c.billing.stop(c.user.id) // a running subscription first; if that fails, nothing is deleted
  transaction(c.db, () => {
    c.db.prepare('DELETE FROM audit WHERE user_id=?').run(c.user.id)
    c.db.prepare('DELETE FROM flows WHERE email=?').run(c.user.email)
    c.db.prepare('DELETE FROM users WHERE id=?').run(c.user.id) // takes everything else with it
    for (const key of limitKeys(c, c.user.email)) c.db.prepare('DELETE FROM limits WHERE key=?').run(key)
    log(c, null, 'An account was deleted')
  })
  clean(c.db)
  c.db.exec('PRAGMA wal_checkpoint(TRUNCATE)') // so nothing stays behind in the write-ahead file
  c.setCookie('session', '', 0)
  c.mail(c.user.email, { subject: 'Your account is deleted', lines: ['Your Coldcase account and its data are deleted.', 'Thanks for working the case with us.'] })
  return { ...show({ ...c, user: undefined, page: c.publicPage }, 'Your account is deleted', 'Accounts', html`<p>Your account and its data are gone.</p><a class="button main" href="/">Back to the home page</a>`, { stamp: 'CASE CLOSED' }) }
}
