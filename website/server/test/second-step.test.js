import assert from 'node:assert/strict'
import { test } from 'node:test'
import { totp } from '../security.js'
import { ADMIN, passkeyDevice, PASSWORD, registered, start, step, withTwoFactor } from './helpers.js'

test('two-factor: a second step, codes that work once, and recovery codes', async (t) => {
  const site = await start(t)
  const me = await registered(site)
  assert.equal((await me.post('/account/2fa', { code: '000000' })).location, '/account/2fa')
  const { secret, codes } = await withTwoFactor(site, me)
  assert.equal(codes.length, 10)
  assert.ok(!site.everything().includes(secret) && !site.everything().includes(codes[0]))
  const login = async (code) => {
    const browser = site.visitor()
    assert.equal((await browser.post('/login', { email: ADMIN, password: PASSWORD })).location, '/login/code')
    assert.equal((await browser.get('/admin')).location, '/login?next=%2Fadmin', 'the password alone is not enough')
    return (await browser.post('/login/code', { code })).location
  }
  const code = totp(secret, step())
  assert.equal(await login(code), '/cloud.html')
  assert.equal(await login(code), undefined, 'the same code again')
  assert.equal(await login(totp(secret, step() - 5)), undefined, 'an old code')
  assert.equal(await login(codes[0].toUpperCase()), '/cloud.html')
  assert.equal(await login(codes[0]), undefined, 'a used recovery code')
  assert.match((await me.get('/account')).text, /9 recovery codes left/)
  assert.equal((await me.post('/account/2fa/off')).location, '/account?done=twofactor')
  assert.equal((await site.visitor().post('/login', { email: ADMIN, password: PASSWORD })).location, '/cloud.html')
})

test('the second step stops after five wrong codes', async (t) => {
  const site = await start(t)
  const { secret } = await withTwoFactor(site, await registered(site))
  const me = site.visitor()
  await me.post('/login', { email: ADMIN, password: PASSWORD })
  for (let n = 0; n < 5; n++) await me.post('/login/code', { code: 'nope' })
  assert.equal((await me.post('/login/code', { code: totp(secret, step()) })).location, undefined)
})

test('passkeys: add, log in, confirm and remove', async (t) => {
  const site = await start(t)
  const me = await registered(site)
  const device = passkeyDevice(site.base)
  const { data: options } = await me.json('/account/passkeys/options')
  assert.equal(options.authenticatorSelection.userVerification, 'required')
  const made = device.create(options)
  assert.equal((await me.json('/account/passkeys', made)).data.next, '/account?done=passkey')
  assert.equal((await me.json('/account/passkeys', made)).status, 400, 'the same answer again')

  const other = site.visitor()
  const { data: ask } = await other.json('/login/passkey/options')
  assert.deepEqual(ask.allowCredentials ?? [], [])
  const answer = device.get(ask)
  const flow = other.cookies.get('flow')
  assert.equal((await other.json('/login/passkey', answer)).data.next, '/cloud.html')
  assert.equal((await other.get('/admin')).status, 200)
  const admin = site.visitor()
  const { data: third } = await admin.json('/login/passkey/options')
  assert.equal((await admin.json('/login/passkey?next=%2Fadmin', device.get(third))).data.next, '/admin')
  const thief = site.visitor()
  thief.cookies.set('flow', flow)
  assert.equal((await thief.json('/login/passkey', answer)).status, 400, 'replayed')

  site.db.prepare('UPDATE sessions SET confirmed=0').run()
  assert.equal((await me.json('/account/passkeys/options')).data.next, '/confirm?next=%2Faccount')
  const { data: again } = await me.json('/confirm/passkey/options')
  assert.equal(again.allowCredentials.length, 1)
  assert.equal((await me.json('/confirm/passkey', device.get(again))).status, 200)
  assert.equal((await me.post('/account/passkeys/remove', { id: made.id })).location, '/account?done=removed')
  const { data: last } = await other.json('/confirm/passkey/options')
  assert.equal((await other.json('/confirm/passkey', device.get(last))).status, 400)
})

test('passkeys from another website, without a PIN or with a wrong signature are refused', async (t) => {
  const site = await start(t)
  const me = await registered(site)
  for (const device of [passkeyDevice('https://evil.example'), passkeyDevice(site.base, { verified: false })]) {
    const { data } = await me.json('/account/passkeys/options')
    assert.equal((await me.json('/account/passkeys', device.create(data))).status, 400)
  }
  const [mine, fake] = [passkeyDevice(site.base), passkeyDevice(site.base)]
  const { data } = await me.json('/account/passkeys/options')
  const { id } = mine.create(data)
  await me.json('/account/passkeys', mine.create(data))
  const stranger = site.visitor()
  const { data: ask } = await stranger.json('/login/passkey/options')
  assert.equal((await stranger.json('/login/passkey', { ...fake.get(ask), id, rawId: id })).status, 400)
  assert.equal((await stranger.get('/admin')).location, '/login?next=%2Fadmin')
})
