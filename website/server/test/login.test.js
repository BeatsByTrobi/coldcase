import assert from 'node:assert/strict'
import { test } from 'node:test'
import { ROUTES } from '../app.js'
import { ADMIN, lastCode, NORMAL, PASSWORD, registered, start, withTwoFactor, words } from './helpers.js'

test('anyone can sign up, confirm, log out, log in and reset a password', async (t) => {
  const site = await start(t)
  const me = await registered(site, NORMAL)
  assert.match((await me.get('/account')).text, /visitor@example\.com/)
  assert.equal((await me.post('/logout')).location, '/login')
  assert.equal((await me.get('/account')).location, '/login?next=%2Faccount')
  assert.equal((await me.post('/login', { email: NORMAL, password: PASSWORD })).location, '/cloud.html')
  await me.post('/logout')
  await me.post('/reset', { email: NORMAL })
  assert.equal((await me.post('/reset/code', { code: lastCode(site), password: 'five brown teapots' })).location, '/login?done=reset')
  assert.equal((await me.post('/login', { email: NORMAL, password: 'five brown teapots' })).location, '/cloud.html')
})

test('a normal user never gets into the admin pages, an admin does', async (t) => {
  const site = await start(t)
  const [me, admin] = [await registered(site, NORMAL), await registered(site)]
  const pages = Object.entries(ROUTES).filter(([key, [, needs]]) => /admin/.test(key) || needs === 'admin')
  assert.equal(pages.length, 2)
  for (const [key, [, needs]] of pages) {
    const [method, path] = key.split(' ')
    assert.equal(needs, 'admin', key)
    const answer = await me.send(method, path)
    assert.equal(answer.status, 403, key)
    assert.doesNotMatch(answer.text, /Views|Audit|admin@example/, key)
    assert.equal((await admin.send(method, path)).status, 200, key)
  }
  // Also not by asking for it, or by changing to an admin's address without being able to read its mail.
  assert.equal((await me.get('/admin?range=week&admin=true', { headers: { 'x-admin': '1' } })).status, 403)
  await me.post('/account/email', { email: ADMIN })
  assert.equal((await me.post('/account/email/code', { code: '12345678' })).status, 400)
  assert.equal((await me.get('/admin')).status, 403)
  assert.doesNotMatch((await me.get('/account')).text, /href="\/admin"/)
  assert.match((await admin.get('/account')).text, /href="\/admin"/)
})

test('an admin who is taken off the list is a normal user at once', async (t) => {
  const site = await start(t)
  const me = await registered(site)
  assert.equal((await me.get('/admin')).status, 200)
  site.db.prepare("UPDATE users SET email='former@example.com'").run()
  assert.equal((await me.get('/admin')).status, 403)
  assert.equal((await me.get('/account')).status, 200)
})

test('after logging in you get back to the page you asked for, but never to another site', async (t) => {
  const site = await start(t)
  await registered(site)
  const { location } = await site.visitor().get('/admin')
  assert.equal(location, '/login?next=%2Fadmin')
  const me = site.visitor()
  assert.match((await me.get(location)).text, /action="\/login\?next=%2Fadmin"/)
  assert.equal((await me.post(location, { email: ADMIN, password: PASSWORD })).location, '/admin')
  for (const next of ['https://evil.example', '//evil.example', '/logout', '/admin/../x']) {
    const other = site.visitor()
    const path = `/login?next=${encodeURIComponent(next)}`
    assert.doesNotMatch((await other.get(path)).text, /action="[^"]*next/)
    assert.equal((await other.post(path, { email: ADMIN, password: PASSWORD })).location, '/cloud.html')
  }
})

test('when an email cannot be sent, the page says so', async (t) => {
  const site = await start(t, { mail: async () => false })
  const { status, text } = await site.visitor().post('/register', { email: NORMAL, password: PASSWORD })
  assert.equal(status, 503)
  assert.match(words(text), /We couldn't send the email/)
})

test('every page that needs a login sends strangers away', async (t) => {
  const site = await start(t)
  const stranger = site.visitor()
  const closed = Object.entries(ROUTES).filter(([, [, needs]]) => needs).map(([key]) => key.split(' '))
  assert.ok(closed.length > 20)
  for (const [method, path] of closed) assert.equal((await stranger.send(method, path)).location.split('?')[0], '/login', `${method} ${path}`)
  const open = Object.keys(ROUTES).filter((key) => !ROUTES[key][1])
  assert.ok(open.every((key) => /^(GET|POST) \/(register|verify|login|reset)/.test(key)), open.join())
})

test('passwords and sessions are not readable in the database', async (t) => {
  const site = await start(t)
  const me = await registered(site)
  assert.match((await me.get('/account')).text, /admin@example\.com/)
  const old = me.cookies.get('session')
  assert.equal((await me.post('/logout')).location, '/login')
  me.cookies.set('session', old)
  assert.equal((await me.get('/account')).location, '/login?next=%2Faccount')
  assert.equal((await me.post('/login', { email: ADMIN, password: 'not this one' }, { csrf: '' })).status, 400)
  const answer = await me.post('/login', { email: 'Admin@Example.com ', password: PASSWORD }, { csrf: '' })
  assert.equal(answer.location, '/cloud.html')
  assert.match(answer.headers['set-cookie'].join(), /HttpOnly; SameSite=Lax/)
  const { password } = site.db.prepare('SELECT password FROM users').get()
  assert.match(password, /^scrypt\$65536\$8\$2\$/)
  assert.ok(!site.everything().includes(PASSWORD))
  assert.ok(!site.everything().includes(me.cookies.get('session')))
})

test('on the real site the cookies are only for https and this host', async (t) => {
  const site = await start(t, { env: { BASE_URL: 'https://coldcase.lol' } })
  const answer = await site.visitor().post('/reset', { email: ADMIN }, { origin: 'https://coldcase.lol' })
  assert.match(answer.headers['set-cookie'][0], /^__Host-flow=[\w-]{43}; Path=\/; HttpOnly; SameSite=Lax; Max-Age=900; Secure$/)
  assert.match(answer.headers['strict-transport-security'], /max-age=31536000/)
})

test('registering again only sends a mail that says you have an account', async (t) => {
  const site = await start(t)
  await registered(site)
  assert.equal((await site.visitor().post('/register', { email: ADMIN, password: PASSWORD })).location, '/verify')
  assert.equal(site.mails.at(-1).subject, 'You already have an account')
  assert.equal(site.mails.at(-1).code, undefined)
})

test('a code stops working after 15 minutes, after 5 wrong tries and after it was used', async (t) => {
  const site = await start(t)
  const me = site.visitor()
  const ask = async () => { await me.post('/register', { email: ADMIN, password: PASSWORD }); return lastCode(site) }
  let code = await ask()
  assert.match(code, /^\d{8}$/)
  site.db.prepare('UPDATE flows SET expires=expires-901').run()
  assert.equal((await me.post('/verify', { code })).status, 400)
  code = await ask()
  const wrong = code === '00000000' ? '11111111' : '00000000'
  for (let n = 0; n < 5; n++) assert.equal((await me.post('/verify', { code: wrong })).status, 400)
  assert.equal((await me.post('/verify', { code })).status, 400)
  code = await ask()
  assert.equal((await site.visitor().post('/verify', { code })).status, 400, 'in another browser')
  const flow = me.cookies.get('flow')
  assert.equal((await me.post('/verify', { code })).location, '/cloud.html')
  const again = site.visitor()
  again.cookies.set('flow', flow)
  assert.equal((await again.post('/verify', { code })).status, 400)
  assert.ok(!site.everything().includes(code))
})

test('many guesses at the same moment still count', async (t) => {
  const site = await start(t)
  const me = site.visitor()
  await me.post('/register', { email: ADMIN, password: PASSWORD })
  await Promise.all(Array.from({ length: 20 }, (_, n) => me.post('/verify', { code: String(n).padStart(8, '0') })))
  assert.equal(site.db.prepare('SELECT tries FROM flows').get().tries, 5)
})

test('codes, logins and resets are limited', async (t) => {
  const site = await start(t)
  // Per address of the account, wherever it comes from.
  const mails = []
  for (let n = 0; n < 7; n++) mails.push((await site.visitor().post('/reset', { email: ADMIN })).status)
  assert.deepEqual(mails, [303, 303, 303, 303, 303, 429, 429])
  // Per IP address, whatever the account.
  const one = site.visitor()
  const logins = []
  for (let n = 0; n < 12; n++) logins.push((await one.post('/login', { email: `n${n}@example.com`, password: 'wrong' })).status)
  assert.deepEqual(logins, [...Array(10).fill(400), 429, 429])
  // A made up address in front changes nothing: only what the proxy adds counts.
  assert.equal((await one.post('/login', { email: ADMIN, password: 'wrong' }, { headers: { 'x-forwarded-for': `1.2.3.4, ${one.ip}` } })).status, 429)
})

test('a wrong email and a wrong password get the same answer', async (t) => {
  const site = await start(t)
  await registered(site)
  const texts = []
  for (const email of [ADMIN, 'nobody@example.com']) texts.push((await site.visitor().post('/login', { email, password: 'something else' })).text)
  assert.equal(texts[0], texts[1])
})

test('resetting the password logs out everywhere and keeps two-factor on', async (t) => {
  const site = await start(t)
  const me = await registered(site)
  await withTwoFactor(site, me)
  const other = site.visitor()
  await other.post('/reset', { email: ADMIN })
  const code = lastCode(site)
  assert.equal((await other.post('/reset/code', { code: '1', password: 'five brown teapots' })).status, 400)
  assert.equal((await other.post('/reset/code', { code, password: 'short' })).status, 400)
  assert.equal((await other.post('/reset/code', { code: `${code.slice(0, 4)} ${code.slice(4)}`, password: 'five brown teapots' })).location, '/login?done=reset')
  assert.equal((await me.get('/account')).location, '/login?next=%2Faccount')
  assert.equal((await other.post('/login', { email: ADMIN, password: PASSWORD })).status, 400)
  assert.equal((await other.post('/login', { email: ADMIN, password: 'five brown teapots' })).location, '/login/code')
})

test('forms from another website or without the token are refused', async (t) => {
  const site = await start(t)
  const me = await registered(site)
  assert.equal((await me.post('/account/sessions/remove', { id: 'others' }, { origin: 'https://evil.example' })).status, 403)
  assert.equal((await me.post('/account/sessions/remove', { id: 'others' }, { origin: null })).status, 403)
  assert.equal((await me.post('/account/sessions/remove', { id: 'others' }, { csrf: 'wrong' })).status, 403)
  assert.equal((await site.visitor().post('/login', { email: ADMIN, password: PASSWORD }, { origin: 'https://evil.example' })).status, 403)
  assert.equal((await me.post('/account/sessions/remove', { id: 'others' })).status, 303)
})

test('important changes need a recent login', async (t) => {
  const site = await start(t)
  const me = await registered(site)
  site.db.prepare('UPDATE sessions SET confirmed=confirmed-901').run()
  assert.equal((await me.post('/account/password', { password: 'five brown teapots' })).location, '/confirm?next=%2Faccount')
  assert.equal((await me.get('/account/delete')).location, '/confirm?next=%2Faccount%2Fdelete')
  assert.equal((await me.post('/confirm', { password: 'wrong', next: '/account' })).status, 400)
  assert.equal((await me.post('/confirm', { password: PASSWORD, next: 'https://evil.example' })).location, '/account')
  assert.equal((await me.post('/account/password', { password: 'five brown teapots' })).location, '/account?done=password')
})

test('weak passwords are refused', async (t) => {
  const site = await start(t)
  for (const password of ['short', 'aaaaaaaaaaaaaaaa', 'password12345678', 'admin-admin-admin', 'x'.repeat(201)]) {
    assert.equal((await site.visitor().post('/register', { email: ADMIN, password })).status, 400, password.slice(0, 20))
  }
})

test('the reset page does not give away who has an account', async (t) => {
  const site = await start(t)
  await registered(site, 'second@example.com')
  const answers = []
  for (const email of ['second@example.com', 'nobody@example.com']) {
    const me = site.visitor()
    const asked = await me.post('/reset', { email })
    for (const password of ['my second home is blue', 'nobody lives in here', 'five brown teapots']) answers.push([email, asked.location, (await me.post('/reset/code', { code: '12345678', password })).text])
  }
  assert.deepEqual(answers.slice(0, 3).map((a) => a.slice(1)), answers.slice(3).map((a) => a.slice(1)))
})

test('strange requests get an answer, not a crash', async (t) => {
  const site = await start(t)
  const headers = { 'content-type': 'application/json' }
  for (const path of ['/login', '/register', '/reset', '/verify', '/login/passkey']) {
    for (const body of ['null', '{', '[]']) assert.ok((await site.visitor().send('POST', path, { headers, body })).status < 500, `${path} ${body}`)
  }
  assert.equal((await site.visitor().send('POST', '/login', { body: 'x'.repeat(70_000) })).status, 413)
})
