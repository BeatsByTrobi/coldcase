// The database: one SQLite file on the volume. Each migration runs once, in order, and is never changed afterwards.
import { existsSync, mkdirSync, readdirSync, rmSync } from 'node:fs'
import { join } from 'node:path'
import { DatabaseSync } from 'node:sqlite'

export const now = () => Math.floor(Date.now() / 1000)
const DAY = 86400

const MIGRATIONS = [`
  CREATE TABLE users(
    id TEXT PRIMARY KEY, email TEXT NOT NULL UNIQUE COLLATE NOCASE, password TEXT NOT NULL,
    totp TEXT, totp_step INTEGER, discord_id TEXT UNIQUE, created INTEGER NOT NULL);
  CREATE TABLE sessions(
    id TEXT PRIMARY KEY, token TEXT NOT NULL UNIQUE, user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    browser TEXT, created INTEGER NOT NULL, seen INTEGER NOT NULL, confirmed INTEGER NOT NULL);
  CREATE INDEX sessions_user ON sessions(user_id);
  CREATE TABLE passkeys(
    id TEXT PRIMARY KEY, user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    public_key BLOB NOT NULL, counter INTEGER NOT NULL, transports TEXT, name TEXT NOT NULL,
    created INTEGER NOT NULL, used INTEGER);
  CREATE INDEX passkeys_user ON passkeys(user_id);
  CREATE TABLE recovery_codes(
    user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE, code TEXT NOT NULL, PRIMARY KEY(user_id, code));
  -- Something that is halfway: an email code that was sent, a passkey challenge, a login that still needs its second step.
  CREATE TABLE flows(
    token TEXT PRIMARY KEY, kind TEXT NOT NULL, user_id TEXT REFERENCES users(id) ON DELETE CASCADE,
    email TEXT, data TEXT, code TEXT, tries INTEGER NOT NULL DEFAULT 0, expires INTEGER NOT NULL);
  CREATE TABLE limits(key TEXT PRIMARY KEY, count INTEGER NOT NULL, resets INTEGER NOT NULL);
  CREATE TABLE audit(
    id INTEGER PRIMARY KEY, at INTEGER NOT NULL, user_id TEXT REFERENCES users(id) ON DELETE SET NULL,
    action TEXT NOT NULL);
  CREATE INDEX audit_user ON audit(user_id);
  -- For Coldcase Cloud, later. Nothing can be bought yet.
  CREATE TABLE subscriptions(
    user_id TEXT PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE, provider TEXT NOT NULL, customer TEXT, subscription TEXT UNIQUE,
    status TEXT NOT NULL CHECK(status IN ('none','active','cancelled')), paid_until INTEGER, changed INTEGER NOT NULL);
  CREATE TABLE billing_events(provider TEXT NOT NULL, id TEXT NOT NULL, at INTEGER NOT NULL, PRIMARY KEY(provider, id));
  -- Counts per day and nothing about a person. There is no table with single visits.
  CREATE TABLE stats(
    day TEXT NOT NULL, kind TEXT NOT NULL, name TEXT NOT NULL, views INTEGER NOT NULL, visitors INTEGER NOT NULL,
    PRIMARY KEY(day, kind, name)) WITHOUT ROWID;
`]

export function openDatabase(file) {
  const db = new DatabaseSync(file)
  // During a deploy the old and the new version have the file open at the same time.
  db.exec('PRAGMA busy_timeout=5000; PRAGMA journal_mode=WAL; PRAGMA synchronous=FULL; PRAGMA foreign_keys=ON; PRAGMA secure_delete=ON')
  transaction(db, () => {
    const { user_version: version } = db.prepare('PRAGMA user_version').get()
    if (version > MIGRATIONS.length) throw new Error('This database belongs to a newer version of the website.')
    MIGRATIONS.slice(version).forEach((sql) => db.exec(sql))
    db.exec(`PRAGMA user_version=${MIGRATIONS.length}`)
  })
  return db
}

export function transaction(db, work) {
  db.exec('BEGIN IMMEDIATE')
  try {
    const result = work()
    db.exec('COMMIT')
    return result
  } catch (error) {
    db.exec('ROLLBACK')
    throw error
  }
}

// How long things stay. The privacy policy names these periods, so change them together.
export const KEEP = { session: 30 * DAY, idle: 14 * DAY, audit: 365 * DAY, events: 90 * DAY, hours: 30, stats: 760, backups: 7 }

const dayAgo = (days) => new Date(Date.now() - days * DAY * 1000).toISOString().slice(0, 10)

export function clean(db) {
  const t = now()
  db.prepare('DELETE FROM flows WHERE expires<?').run(t)
  db.prepare('DELETE FROM limits WHERE resets<?').run(t)
  db.prepare('DELETE FROM sessions WHERE created<? OR seen<?').run(t - KEEP.session, t - KEEP.idle)
  db.prepare('DELETE FROM audit WHERE at<?').run(t - KEEP.audit)
  db.prepare('DELETE FROM billing_events WHERE at<?').run(t - KEEP.events)
  db.prepare("DELETE FROM stats WHERE day<? OR (kind='hour' AND day<?)").run(dayAgo(KEEP.stats), dayAgo(KEEP.hours))
}

// One copy per day next to the database, for the last seven days. DEPLOY.md says how to keep one somewhere else.
export function backup(db, folder) {
  mkdirSync(folder, { recursive: true, mode: 0o700 })
  const file = join(folder, `coldcase-${dayAgo(0)}.db`)
  if (!existsSync(file)) db.prepare('VACUUM INTO ?').run(file)
  for (const name of readdirSync(folder)) {
    const day = name.match(/^coldcase-(\d{4}-\d\d-\d\d)\.db$/)?.[1]
    if (day && day <= dayAgo(KEEP.backups)) rmSync(join(folder, name))
  }
  return file
}
