// Passkeys (WebAuthn). The browser part is in assets/passkeys.js.
import { generateAuthenticationOptions, generateRegistrationOptions, verifyAuthenticationResponse, verifyRegistrationResponse } from '@simplewebauthn/server'
import { endFlow, log, mayHaveAccount, SLOW_DOWN, startFlow, startSession, tryFlow } from './accounts.js'
import { now } from './db.js'
import { readBrowser } from './stats.js'

const FAILED = { error: "That passkey didn't work. Try again." }
const own = (c) => c.db.prepare('SELECT * FROM passkeys WHERE user_id=?').all(c.user.id)

export async function addOptions(c) {
  const options = await generateRegistrationOptions({
    rpName: 'Coldcase', rpID: c.config.hostname, userName: c.user.email, userID: Buffer.from(c.user.id), attestationType: 'none',
    excludeCredentials: own(c).map(({ id }) => ({ id })), authenticatorSelection: { residentKey: 'required', userVerification: 'required' },
  })
  startFlow(c, 'passkey-add', { user: c.user, data: { challenge: options.challenge } })
  return c.json(options)
}

export async function add(c) {
  const flow = tryFlow(c, 'passkey-add')
  if (!flow || flow.user_id !== c.user.id || !endFlow(c, flow) || own(c).length >= 20) return c.json(FAILED, 400)
  const result = await verifyRegistrationResponse({ response: c.data, expectedChallenge: JSON.parse(flow.data).challenge,
    expectedOrigin: c.config.base, expectedRPID: c.config.hostname, requireUserVerification: true }).catch(() => ({}))
  if (!result.verified) return c.json(FAILED, 400)
  const { credential } = result.registrationInfo
  const added = c.db.prepare('INSERT OR IGNORE INTO passkeys(id,user_id,public_key,counter,transports,name,created) VALUES(?,?,?,?,?,?,?)')
    .run(credential.id, c.user.id, credential.publicKey, credential.counter, JSON.stringify(credential.transports ?? []),
      `Passkey from ${readBrowser(c.req.headers['user-agent']).join(' on ')}`, now())
  if (!added.changes) return c.json(FAILED, 400)
  log(c, c.user.id, 'Passkey added')
  c.mail(c.user.email, { subject: 'A passkey was added', lines: ['A new passkey can now log in to your Coldcase account.', `Wasn't this you? Remove it at ${c.config.base}/account and choose a new password.`] })
  return c.json({ next: '/account?done=passkey' })
}

export function remove(c) {
  const gone = c.db.prepare('DELETE FROM passkeys WHERE user_id=? AND id=?').run(c.user.id, c.form.get('id') ?? '').changes
  if (gone) log(c, c.user.id, 'Passkey removed')
  return c.redirect('/account?done=removed')
}

// For logging in there is no list of passkeys to give away: the device knows which ones it has.
export async function useOptions(c) {
  if (!c.allowAddress('passkey', 30, 900)) return c.json({ error: SLOW_DOWN }, 429)
  const options = await generateAuthenticationOptions({ rpID: c.config.hostname, userVerification: 'required',
    allowCredentials: c.user ? own(c).map(({ id, transports }) => ({ id, transports: JSON.parse(transports) })) : [] })
  startFlow(c, 'passkey-use', { user: c.user, data: { challenge: options.challenge } })
  return c.json(options)
}

async function check(c) {
  if (!c.allowAddress('passkey', 30, 900)) return
  const flow = tryFlow(c, 'passkey-use')
  const passkey = c.db.prepare('SELECT * FROM passkeys WHERE id=?').get(String(c.data?.id ?? ''))
  if (!flow || !endFlow(c, flow) || !passkey || (c.user && passkey.user_id !== c.user.id)) return
  const result = await verifyAuthenticationResponse({ response: c.data, expectedChallenge: JSON.parse(flow.data).challenge,
    expectedOrigin: c.config.base, expectedRPID: c.config.hostname, requireUserVerification: true,
    credential: { id: passkey.id, publicKey: new Uint8Array(passkey.public_key), counter: passkey.counter, transports: JSON.parse(passkey.transports) } }).catch(() => ({}))
  if (!result.verified) return
  c.db.prepare('UPDATE passkeys SET counter=?, used=? WHERE id=?').run(result.authenticationInfo.newCounter, now(), passkey.id)
  return c.db.prepare('SELECT * FROM users WHERE id=?').get(passkey.user_id)
}

// A passkey is something you have, unlocked with something you know or are. That already is two steps.
export async function use(c) {
  const user = await check(c)
  if (!user || !mayHaveAccount(c.config, user.email)) return c.json(FAILED, 400)
  startSession(c, user, 'Logged in with a passkey')
  return c.json({ next: '/admin' })
}
export async function confirmWith(c) {
  if (!await check(c)) return c.json(FAILED, 400)
  c.db.prepare('UPDATE sessions SET confirmed=? WHERE id=?').run(now(), c.session.id)
  return c.json({ next: '/account?done=confirmed' })
}
