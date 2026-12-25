// Passwords, tokens, codes and limits.
import { createCipheriv, createDecipheriv, createHash, createHmac, hkdfSync, randomBytes, randomInt, scrypt, timingSafeEqual } from 'node:crypto'
import { now } from './db.js'

export const token = (bytes = 32) => randomBytes(bytes).toString('base64url')
export const sha256 = (text) => createHash('sha256').update(text).digest('base64url')
export function same(a, b) {
  const [x, y] = [a, b].map((v) => createHash('sha256').update(String(v)).digest())
  return timingSafeEqual(x, y)
}

// scrypt with 64 MB per password. Two at a time, so many logins together can't eat all memory.
const COST = { N: 2 ** 16, r: 8, p: 2 }
const waiting = []
let running = 0
async function derive(password, salt, { N, r, p }) {
  if (waiting.length >= 60) throw new Error('Too many passwords to check at once.')
  if (running >= 2) await new Promise((go) => waiting.push(go))
  running++
  try {
    return await new Promise((done, fail) => scrypt(password.normalize('NFKC'), salt, 32, { N, r, p, maxmem: 256 * N * r },
      (error, key) => (error ? fail(error) : done(key))))
  } finally {
    running--
    waiting.shift()?.()
  }
}
export async function hashPassword(password) {
  const salt = randomBytes(16)
  const key = await derive(password, salt, COST)
  return ['scrypt', COST.N, COST.r, COST.p, salt.toString('base64url'), key.toString('base64url')].join('$')
}
// Without an account it still does the work, so the answer takes as long and gives nothing away.
const NOBODY = `scrypt$${COST.N}$${COST.r}$${COST.p}$${token(16)}$${token(32)}`
export async function checkPassword(password, stored) {
  const [, N, r, p, salt, key] = (stored ?? NOBODY).split('$')
  const found = await derive(password, Buffer.from(salt, 'base64url'), { N: +N, r: +r, p: +p })
  return timingSafeEqual(found, Buffer.from(key, 'base64url')) && Boolean(stored)
}

export function passwordProblem(password, email = '') {
  if (password.length < 12) return 'Use at least 12 characters. A few random words work well.'
  if (password.length > 200) return 'That is too long. Use at most 200 characters.'
  const low = password.toLowerCase()
  const name = email.split('@')[0].toLowerCase()
  if (new Set(low).size < 6 || /password|wachtwoord|coldcase|qwerty|12345678/.test(low) || (name.length > 3 && low.includes(name))) {
    return 'That one is too easy to guess. A few random words work well.'
  }
}

// Keys made from APP_SECRET, one for each use.
export function secrets(secret) {
  const key = (use) => Buffer.from(hkdfSync('sha256', secret, '', `coldcase ${use}`, 32))
  const [seal, sign] = [key('seal'), key('sign')]
  return {
    sign: (text) => createHmac('sha256', sign).update(text).digest('base64url'),
    seal(text) {
      const iv = randomBytes(12)
      const cipher = createCipheriv('aes-256-gcm', seal, iv)
      return Buffer.concat([iv, cipher.update(text, 'utf8'), cipher.final(), cipher.getAuthTag()]).toString('base64url')
    },
    open(sealed) {
      const all = Buffer.from(sealed, 'base64url')
      const cipher = createDecipheriv('aes-256-gcm', seal, all.subarray(0, 12))
      cipher.setAuthTag(all.subarray(-16))
      return Buffer.concat([cipher.update(all.subarray(12, -16)), cipher.final()]).toString('utf8')
    },
  }
}

export const emailCode = () => String(randomInt(1e8)).padStart(8, '0')
export const recoveryCode = () => randomBytes(10).toString('hex').match(/.{5}/g).join('-')

// The six digits of an authenticator app (RFC 6238).
const ALPHABET = 'ABCDEFGHIJKLMNOPQRSTUVWXYZ234567'
export function base32(bytes) {
  let bits = ''
  for (const byte of bytes) bits += byte.toString(2).padStart(8, '0')
  return bits.match(/.{1,5}/g).map((five) => ALPHABET[parseInt(five.padEnd(5, '0'), 2)]).join('')
}
const unbase32 = (text) => Buffer.from([...text].map((c) => ALPHABET.indexOf(c).toString(2).padStart(5, '0')).join('')
  .match(/.{8}/g).map((byte) => parseInt(byte, 2)))
export function totp(secret, step) {
  const counter = Buffer.alloc(8)
  counter.writeBigUInt64BE(BigInt(step))
  const mac = createHmac('sha1', unbase32(secret)).update(counter).digest()
  return String((mac.readUInt32BE(mac[19] & 15) & 0x7fffffff) % 1e6).padStart(6, '0')
}
// The step that fits, or nothing. A step at or before the last one used doesn't count: each code works once.
export function totpStep(secret, code, last = 0) {
  const current = Math.floor(now() / 30)
  return [current, current - 1, current + 1].find((step) => step > (last ?? 0) && same(totp(secret, step), code))
}

// How often something may happen. True while it is still allowed.
export function allow(db, key, max, seconds) {
  const t = now()
  const { count } = db.prepare(`INSERT INTO limits(key,count,resets) VALUES(?,1,?) ON CONFLICT(key) DO UPDATE SET
    count=CASE WHEN resets<? THEN 1 ELSE count+1 END, resets=CASE WHEN resets<? THEN ? ELSE resets END RETURNING count`)
    .get(key, t + seconds, t, t, t + seconds)
  return count <= max
}

// The same per address, but only in memory: IP addresses are never written down, not even scrambled.
export class AddressLimits {
  #seen = new Map()
  #key = randomBytes(32)

  allow(ip, what, max, seconds) {
    const t = now()
    if (this.#seen.size > 50_000) for (const [key, { resets }] of this.#seen) if (resets < t || this.#seen.size > 100_000) this.#seen.delete(key)
    const key = createHmac('sha256', this.#key).update(`${what} ${network(ip)}`).digest('base64')
    const found = this.#seen.get(key)
    if (!found || found.resets < t) return Boolean(this.#seen.set(key, { count: 1, resets: t + seconds }))
    return ++found.count <= max
  }
}
// One home usually gets a whole IPv6 network, so its first half counts as one address.
export function network(ip) {
  if (!ip?.includes(':')) return ip
  const [head, tail] = ip.split('::')
  const left = head.split(':').filter(Boolean)
  const right = tail === undefined ? [] : tail.split(':').filter(Boolean)
  const all = tail === undefined ? left : [...left, ...Array(Math.max(0, 8 - left.length - right.length)).fill('0'), ...right]
  return all.slice(0, 4).map((part) => part.toLowerCase().replace(/^0+(?=.)/, '')).join(':')
}
