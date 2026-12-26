// A real server on a real port with a database in a temporary folder. Only email and Discord are pretend.
import { createHash, generateKeyPairSync, randomBytes, sign } from 'node:crypto'
import { mkdtempSync, readdirSync, readFileSync, rmSync } from 'node:fs'
import { createServer } from 'node:net'
import { request } from 'node:http'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { createApp } from '../app.js'
import { readConfig } from '../config.js'
import { now, openDatabase } from '../db.js'
import { totp } from '../security.js'

export const PASSWORD = 'seven quiet lanterns'
export const ADMIN = 'admin@example.com'
export const NORMAL = 'visitor@example.com'
const FIREFOX = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:140.0) Gecko/20100101 Firefox/140.0'

export const freePort = () => new Promise((done) => {
  const server = createServer().listen(0, () => { const { port } = server.address(); server.close(() => done(port)) })
})

export async function start(t, { env = {}, ...options } = {}) {
  const folder = mkdtempSync(join(tmpdir(), 'coldcase-'))
  const port = env.PORT ? Number(env.PORT) : await freePort()
  const base = `http://localhost:${port}`
  const config = readConfig({ BASE_URL: base, PORT: String(port), DATA_DIR: folder, APP_SECRET: 'only-for-tests-'.repeat(3),
    ADMIN_EMAILS: ADMIN, RESEND_API_KEY: 'pretend', MAIL_FROM: 'Coldcase <noreply@example.com>', ...env })
  const db = openDatabase(join(folder, 'coldcase.db'))
  const mails = []
  const app = createApp({ config, db, countryOf: (ip) => (ip.startsWith('203.') ? 'NL' : 'XX'), mail: async (to, message) => { return Boolean(mails.push({ to, ...message })) }, ...options })
  await new Promise((done) => app.server.listen(port, done))
  t.after(async () => {
    app.server.closeAllConnections()
    await new Promise((done) => app.server.close(done))
    db.close()
    rmSync(folder, { recursive: true })
  })
  const everything = () => readdirSync(folder).filter((n) => !n.startsWith('backups')).map((n) => readFileSync(join(folder, n)).toString('latin1')).join('')
  return { ...app, base, db, mails, folder, everything, visitor: (more) => visitor(base, more) }
}

// A browser with its own cookies and address.
let next = 1
export function visitor(base, { ip = `203.0.113.${next++ % 250}`, agent = FIREFOX, headers: always = {} } = {}) {
  const cookies = new Map()
  const me = {
    cookies, ip,
    send: (method, path, { body, headers = {}, origin = base } = {}) => new Promise((done, fail) => {
      const req = request(base + path, { method, headers: { 'user-agent': agent, 'x-forwarded-for': ip, cookie: [...cookies].map((pair) => pair.join('=')).join('; '),
        ...(method === 'POST' && origin && { origin }), ...always, ...headers } }, (res) => {
        const parts = []
        res.on('data', (part) => parts.push(part)).on('end', () => {
          for (const line of res.headers['set-cookie'] ?? []) {
            const [, name, value] = line.match(/^([^=]+)=([^;]*)/)
            if (value) cookies.set(name, value)
            else cookies.delete(name)
          }
          const text = Buffer.concat(parts).toString()
          done({ status: res.statusCode, headers: res.headers, text, location: res.headers.location })
        })
      }).on('error', fail)
      req.end(body)
    }),
    get: (path, options) => me.send('GET', path, options),
    async csrf() { return (await me.get('/account')).text.match(/name="csrf" content="([^"]+)"/)?.[1] },
    async post(path, form = {}, options = {}) {
      const csrf = cookies.has('session') && options.csrf === undefined ? await me.csrf() : options.csrf
      return me.send('POST', path, { ...options, headers: { 'content-type': 'application/x-www-form-urlencoded', ...options.headers }, body: String(new URLSearchParams({ ...(csrf && { csrf }), ...form })) })
    },
    async json(path, data = {}) {
      const answer = await me.send('POST', path, { headers: { 'content-type': 'application/json', 'x-csrf': cookies.has('session') ? await me.csrf() : '' }, body: JSON.stringify(data) })
      return { ...answer, data: JSON.parse(answer.text) }
    },
  }
  return me
}

export const lastCode = (site) => site.mails.at(-1).code
export async function registered(site, email = ADMIN) {
  const me = site.visitor()
  await me.post('/register', { email, password: PASSWORD })
  const { location } = await me.post('/verify', { code: lastCode(site) })
  if (location !== '/cloud.html') throw new Error('Registering failed')
  return me
}

export const words = (text) => text.replace(/<[^>]+>/g, ' ').replace(/&#39;/g, "'").replace(/\s+/g, ' ')
export const step = () => Math.floor(now() / 30)
export async function withTwoFactor(site, me) {
  const secret = words((await me.get('/account/2fa')).text).match(/key in the app: ([A-Z2-7 ]+?) Code/)[1].replace(/ /g, '')
  const page = await me.post('/account/2fa', { code: totp(secret, step() - 1) })
  return { secret, codes: [...page.text.matchAll(/<code>([a-f0-9-]{23})<\/code>/g)].map((m) => m[1]) }
}

// A passkey device, written out so the server's own checks are what gets tested.
const cbor = (value) => {
  const head = (kind, n) => (n < 24 ? Buffer.from([(kind << 5) | n]) : n < 256 ? Buffer.from([(kind << 5) | 24, n]) : Buffer.from([(kind << 5) | 25, n >> 8, n & 255]))
  if (typeof value === 'number') return value >= 0 ? head(0, value) : head(1, -1 - value)
  if (typeof value === 'string') return Buffer.concat([head(3, Buffer.byteLength(value)), Buffer.from(value)])
  if (value instanceof Uint8Array) return Buffer.concat([head(2, value.length), value])
  return Buffer.concat([head(5, value.size), ...[...value].flatMap(([k, v]) => [cbor(k), cbor(v)])])
}
const hash = (data) => createHash('sha256').update(data).digest()
export function passkeyDevice(origin, { verified = true } = {}) {
  const { publicKey, privateKey } = generateKeyPairSync('ec', { namedCurve: 'P-256' })
  const jwk = publicKey.export({ format: 'jwk' })
  const id = randomBytes(16)
  const flags = verified ? 0x05 : 0x01
  let count = 0
  const parts = (type, challenge, extra = Buffer.alloc(0), more = 0) => {
    const counter = Buffer.alloc(4)
    counter.writeUInt32BE(++count)
    return { client: Buffer.from(JSON.stringify({ type, challenge, origin, crossOrigin: false })), auth: Buffer.concat([hash('localhost'), Buffer.from([flags | more]), counter, extra]) }
  }
  const shape = (response) => ({ id: id.toString('base64url'), rawId: id.toString('base64url'), type: 'public-key', clientExtensionResults: {},
    response: Object.fromEntries(Object.entries(response).map(([k, v]) => [k, Buffer.isBuffer(v) ? v.toString('base64url') : v])) })
  return {
    create({ challenge }) {
      const key = cbor(new Map([[1, 2], [3, -7], [-1, 1], [-2, Buffer.from(jwk.x, 'base64url')], [-3, Buffer.from(jwk.y, 'base64url')]]))
      const { client, auth } = parts('webauthn.create', challenge, Buffer.concat([Buffer.alloc(16), Buffer.from([0, 16]), id, key]), 0x40)
      return shape({ clientDataJSON: client, attestationObject: cbor(new Map([['fmt', 'none'], ['attStmt', new Map()], ['authData', auth]])), transports: ['internal'] })
    },
    get({ challenge }) {
      const { client, auth } = parts('webauthn.get', challenge)
      return shape({ clientDataJSON: client, authenticatorData: auth, signature: sign('sha256', Buffer.concat([auth, hash(client)]), privateKey) })
    },
  }
}
