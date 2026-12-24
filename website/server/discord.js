// Linking a Discord account. We ask Discord who you are, keep the user ID and throw the access away.
import { endFlow, log, startFlow, tryFlow } from './accounts.js'
import { same, token } from './security.js'

const API = 'https://discord.com/api/v10'
const callback = (c) => `${c.config.base}/account/discord/callback`

export function link(c) {
  if (!c.config.discord || c.user.discord_id) return c.redirect('/account')
  const state = token()
  startFlow(c, 'discord', { user: c.user, data: { state } })
  return c.redirect(`https://discord.com/oauth2/authorize?${new URLSearchParams({
    client_id: c.config.discord.id, response_type: 'code', scope: 'identify', redirect_uri: callback(c), state, prompt: 'consent' })}`)
}

export async function linked(c) {
  const flow = tryFlow(c, 'discord')
  if (!c.config.discord || !flow || flow.user_id !== c.user.id || !endFlow(c, flow) || !same(JSON.parse(flow.data).state, c.query.get('state') ?? '') || !c.query.get('code')) {
    return c.redirect('/account?failed=discord')
  }
  let id
  try {
    const auth = { client_id: c.config.discord.id, client_secret: c.config.discord.secret }
    const send = (path, body) => c.fetch(`${API}${path}`, { method: 'POST', body: new URLSearchParams({ ...auth, ...body }), signal: AbortSignal.timeout(10_000) })
    const { access_token: access } = await (await send('/oauth2/token', { grant_type: 'authorization_code', code: c.query.get('code'), redirect_uri: callback(c) })).json()
    if (!access) throw new Error('no access')
    ;({ id } = await (await c.fetch(`${API}/users/@me`, { headers: { authorization: `Bearer ${access}` }, signal: AbortSignal.timeout(10_000) })).json())
    await send('/oauth2/token/revoke', { token: access, token_type_hint: 'access_token' }).catch(() => {})
  } catch {
    console.error('Linking a Discord account failed.')
  }
  if (!/^\d{15,22}$/.test(id ?? '')) return c.redirect('/account?failed=discord')
  if (c.db.prepare('SELECT 1 FROM users WHERE discord_id=? AND id<>?').get(id, c.user.id)) return c.redirect('/account?failed=taken')
  c.db.prepare('UPDATE users SET discord_id=? WHERE id=?').run(id, c.user.id)
  log(c, c.user.id, 'Discord linked')
  return c.redirect('/account?done=discord')
}

export function unlink(c) {
  c.db.prepare('UPDATE users SET discord_id=NULL WHERE id=?').run(c.user.id)
  log(c, c.user.id, 'Discord unlinked')
  return c.redirect('/account?done=unlinked')
}
