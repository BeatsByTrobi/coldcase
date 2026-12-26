// Starts the website.
import { mkdirSync } from 'node:fs'
import { join } from 'node:path'
import { createApp } from './app.js'
import { broken, missing, readConfig } from './config.js'
import { backup, clean, openDatabase } from './db.js'
import { createPaddle } from './paddle.js'
import { openCountries } from './stats.js'

process.umask(0o077) // only this user may read the database and its backups
let config, db
try {
  config = readConfig(process.env)
  mkdirSync(config.data, { recursive: true })
  db = openDatabase(join(config.data, 'coldcase.db'))
} catch (error) {
  console.error(`The website can't start: ${error.message}`)
  console.error('Is the volume mounted on /data, and may the user node (1000) write there?')
  process.exit(1)
}
for (const words of missing(config)) {
  if (broken(config).includes(words)) console.error(`ERROR: ${words}. The website says that accounts are not open yet.`)
  else console.log(`Note: ${words}.`)
}

const { server, stats } = createApp({ config, db, countryOf: openCountries(), provider: config.paddle && createPaddle(config.paddle) })
const attempt = (what, work) => () => {
  try { work() } catch (error) { console.error(`${what} failed:`, error.message) }
}
const save = attempt('Saving the statistics', () => stats.flush())
const daily = attempt('The backup', () => { clean(db); backup(db, join(config.data, 'backups')) })
daily()
setInterval(save, 10_000)
setInterval(daily, 3600_000)

server.listen(config.port, () => console.log(`The website is on port ${config.port}, for ${config.base}`))
for (const signal of ['SIGINT', 'SIGTERM']) {
  process.once(signal, () => {
    server.close(() => { save(); db.close(); process.exit(0) })
    server.closeIdleConnections()
    setTimeout(() => { save(); process.exit(0) }, 8000).unref()
  })
}
