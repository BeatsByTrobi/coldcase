// Everything the server reads from its environment. .env.example explains each name.
const list = (value) => (value ?? '').split(',').map((v) => v.trim().toLowerCase()).filter(Boolean)
const text = (value) => value?.trim() || undefined

export function readConfig(env) {
  const base = new URL(text(env.BASE_URL) ?? 'https://coldcase.lol')
  const config = {
    port: Number(env.PORT) || 3000,
    data: text(env.DATA_DIR) ?? '/data',
    base: base.origin, host: base.host, hostname: base.hostname, https: base.protocol === 'https:',
    secret: text(env.APP_SECRET), admins: list(env.ADMIN_EMAILS),
    resend: text(env.RESEND_API_KEY), mailFrom: text(env.MAIL_FROM),
    discord: text(env.DISCORD_CLIENT_ID) && text(env.DISCORD_CLIENT_SECRET)
      ? { id: text(env.DISCORD_CLIENT_ID), secret: text(env.DISCORD_CLIENT_SECRET) } : undefined,
    contact: text(env.CONTACT_EMAIL), operator: text(env.OPERATOR_NAME), hosting: text(env.HOSTING_PROVIDER),
    // Only for a proxy with a public address in front, such as Cloudflare: how many add to X-Forwarded-For.
    proxies: text(env.PROXY_HOPS) === undefined ? undefined : Number(env.PROXY_HOPS),
    // For Coldcase Cloud, later. Without both of them the website knows no payment provider.
    paddle: text(env.PADDLE_API_KEY) && text(env.PADDLE_WEBHOOK_SECRET)
      ? { key: text(env.PADDLE_API_KEY), secret: text(env.PADDLE_WEBHOOK_SECRET) } : undefined,
  }
  if (config.secret && config.secret.length < 32) throw new Error('APP_SECRET is too short. Use at least 32 random characters.')
  if (config.proxies !== undefined && (!Number.isInteger(config.proxies) || config.proxies < 0)) throw new Error('PROXY_HOPS must be a number, such as 1.')
  // Accounts need all of these. Until then every page says that they are not open yet.
  config.open = broken(config).length === 0
  return config
}

// What is still missing, in words for the log and the admin page. Never the values.
const NEEDED = [
  ['secret', 'APP_SECRET is not set, so nobody can sign up or log in'],
  ['resend', 'RESEND_API_KEY is not set, so nobody can sign up or reset a password'],
  ['mailFrom', 'MAIL_FROM is not set, so nobody can sign up or reset a password'],
]
const OPTIONAL = [
  ['admins', 'ADMIN_EMAILS is not set, so nobody can open the admin pages'],
  ['discord', 'Discord is not set up, so accounts cannot be linked to it'],
  ['contact', 'CONTACT_EMAIL is not set, so the legal pages show no email address'],
  ['operator', 'OPERATOR_NAME is not set, so the legal pages show the GitHub name of who runs Coldcase'],
  ['hosting', 'HOSTING_PROVIDER is not set, so the privacy policy does not name the hosting company'],
]
const without = (config, list) => list.filter(([name]) => !config[name]?.length && !config[name]?.id).map(([, words]) => words)
export const broken = (config) => without(config, NEEDED)
export const missing = (config) => [...broken(config), ...without(config, OPTIONAL)]
