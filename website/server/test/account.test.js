import assert from 'node:assert/strict'
import { test } from 'node:test'
import { ADMIN, lastCode, passkeyDevice, PASSWORD, registered, start, withTwoFactor } from './helpers.js'

test('sessions can be seen and ended', async (t) => {
  const site = await start(t)
  const me = await registered(site)
  const other = site.visitor()
  await other.post('/login', { email: ADMIN, password: PASSWORD })
  const page = (await me.get('/account')).text
  assert.match(page, /Firefox on Windows/)
  const id = page.match(/name="id" value="([\w-]{12})">\s*<button class="link" aria-label="Log out/)[1]
  await me.post('/account/sessions/remove', { id })
  assert.equal((await other.get('/account')).location, '/login?next=%2Faccount')
  assert.equal((await me.get('/account')).status, 200)
  site.db.prepare('UPDATE sessions SET seen=seen-14*86400-1').run()
  assert.equal((await me.get('/account')).location, '/login?next=%2Faccount', 'two weeks without a visit')
})

test('changing the email needs a code from the new address, and works for everyone', async (t) => {
  const site = await start(t)
  const me = await registered(site)
  assert.equal((await me.post('/account/email', { email: 'second@example.com' })).location, '/account/email/code')
  assert.equal(site.mails.at(-1).to, 'second@example.com')
  assert.equal((await me.post('/account/email/code', { code: lastCode(site) })).location, '/account?done=email')
  assert.equal(site.mails.at(-1).to, ADMIN, 'the old address hears about it')
  assert.equal((await site.visitor().post('/login', { email: 'second@example.com', password: PASSWORD })).location, '/cloud.html')
})

function pretendDiscord(id) {
  const calls = []
  return { calls, fetch: async (url, options) => {
    calls.push([url, String(options.body ?? '')])
    return Response.json(url.endsWith('/token') ? { access_token: 'secret-access' } : { id, username: 'someone' })
  } }
}
test('Discord: link, keep only the ID, unlink', async (t) => {
  const discord = pretendDiscord('123456789012345678')
  const site = await start(t, { env: { DISCORD_CLIENT_ID: '42', DISCORD_CLIENT_SECRET: 'client-secret' }, fetch: discord.fetch })
  const me = await registered(site)
  const go = new URL((await me.post('/account/discord')).location)
  assert.equal(go.origin + go.pathname, 'https://discord.com/oauth2/authorize')
  assert.equal(go.searchParams.get('scope'), 'identify')
  assert.equal(go.searchParams.get('redirect_uri'), `${site.base}/account/discord/callback`)
  const state = go.searchParams.get('state')
  assert.equal((await me.get(`/account/discord/callback?code=abc&state=${state}`)).location, '/account?done=discord')
  assert.match((await me.get('/account')).text, /Linked to Discord user ID 123456789012345678/)
  assert.ok(discord.calls.some(([url]) => url.endsWith('/token/revoke')))
  assert.ok(!/secret-access|someone|client-secret/.test(site.everything()))
  assert.equal((await me.post('/account/discord/unlink')).location, '/account?done=unlinked')
  assert.equal(site.db.prepare('SELECT discord_id FROM users').get().discord_id, null)

  await me.post('/account/discord')
  assert.equal((await me.get('/account/discord/callback?code=abc&state=wrong')).location, '/account?failed=discord')
})

test('you can download your data, without secrets in it', async (t) => {
  const site = await start(t)
  const me = await registered(site)
  await withTwoFactor(site, me)
  const { headers, text } = await me.post('/account/export')
  assert.match(headers['content-disposition'], /attachment/)
  const data = JSON.parse(text)
  assert.equal(data.email, ADMIN)
  assert.equal(data.twoFactor, true)
  assert.equal(data.sessions.length, 1)
  assert.ok(data.activity.length >= 3)
  assert.doesNotMatch(text, /scrypt|token|secret/)
})

test('deleting the account removes everything about the person', async (t) => {
  const site = await start(t, { env: { DISCORD_CLIENT_ID: '42', DISCORD_CLIENT_SECRET: 'x' }, fetch: pretendDiscord('123456789012345678').fetch })
  const other = await registered(site, 'second@example.com')
  const me = await registered(site)
  const { state } = Object.fromEntries(new URL((await me.post('/account/discord')).location).searchParams)
  await me.get(`/account/discord/callback?code=a&state=${state}`)
  const device = passkeyDevice(site.base)
  await me.json('/account/passkeys', device.create((await me.json('/account/passkeys/options')).data))
  await withTwoFactor(site, me)
  await me.post('/account/email', { email: 'second@example.com' })
  const { id, password } = site.db.prepare('SELECT * FROM users WHERE email=?').get(ADMIN)
  assert.equal((await me.post('/account/delete', { word: 'no' })).status, 400)
  assert.equal((await me.post('/account/delete', { word: 'Delete' })).status, 200)
  assert.equal(me.cookies.has('session'), false)
  for (const table of ['sessions', 'passkeys', 'recovery_codes', 'flows', 'audit', 'subscriptions']) {
    assert.equal(site.db.prepare(`SELECT count(*) AS n FROM ${table} WHERE user_id=?`).get(id).n, 0, table)
  }
  // Not in the files either, so also not in freed space.
  const files = site.everything()
  for (const trace of [ADMIN, id, password, '123456789012345678']) assert.ok(!files.includes(trace), trace)
  assert.equal((await other.get('/account')).status, 200, 'someone else keeps theirs')
  assert.ok(files.includes('An account was deleted'))
})

test('a missing setting gives a friendly error, and the public pages still work', async (t) => {
  for (const [name, broken] of [['APP_SECRET', ['/login', '/register', '/reset']], ['RESEND_API_KEY', ['/register', '/reset']]]) {
    const site = await start(t, { env: { [name]: '' } })
    for (const path of ['/', '/cloud.html']) assert.equal((await site.visitor().get(path)).status, 200)
    for (const path of broken) {
      const { status, text } = await site.visitor().get(path)
      assert.equal(status, 503, `${name} ${path}`)
      assert.match(text, /Please try again later/)
      assert.doesNotMatch(text, /not open|APP_SECRET|RESEND/)
    }
  }
  const { broken } = await import('../config.js')
  assert.equal(broken({ admins: [] }).length, 2)
  assert.equal(broken({ secret: 'x', resend: 'y', admins: [] }).length, 0)
})
