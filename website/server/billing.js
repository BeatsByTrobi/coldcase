// The groundwork for Coldcase Cloud. Nothing can be bought: there is no checkout and no price.
//
// Paddle is the provider we chose, and paddle.js speaks its language. The rest of the website never sees its details.
// A provider is an object like this, so another one could take its place:
//   name                          'example'
//   read(body, headers)           checks the signature of a webhook over the raw body, and returns an event,
//                                 null for one that doesn't matter to us, or undefined if the signature is wrong
//   cancel(subscription)          stops a subscription
// An event is { id, at, userId, customer, subscription, status, paidUntil }, with times in seconds and
// status 'none' (never paid, or refunded), 'active' or 'cancelled' (stops at paidUntil).
import { now, transaction } from './db.js'

export const CHECKOUT_OPEN = false
const NONE = { status: 'none' }

export function createBilling(db, provider) {
  const subscription = (userId) => db.prepare('SELECT * FROM subscriptions WHERE user_id=?').get(userId) ?? NONE
  return {
    subscription,

    // The only question the rest of the website asks. Someone who cancelled keeps what they paid for.
    hasCloud(userId) {
      const { status, paid_until: until } = subscription(userId)
      return status === 'active' || (status === 'cancelled' && (until ?? 0) > now())
    },

    // Providers send events more than once and not always in order. Each one counts once, and an older one changes nothing.
    webhook(body, headers) {
      if (!provider) return 404
      const event = provider.read(body, headers)
      if (event === undefined) return 400
      if (!event) return 200
      transaction(db, () => {
        if (!db.prepare('INSERT OR IGNORE INTO billing_events(provider,id,at) VALUES(?,?,?)').run(provider.name, event.id, now()).changes) return
        if (!db.prepare('SELECT 1 FROM users WHERE id=?').get(event.userId)) return
        db.prepare(`INSERT INTO subscriptions(user_id,provider,customer,subscription,status,paid_until,changed) VALUES(?,?,?,?,?,?,?)
          ON CONFLICT(user_id) DO UPDATE SET provider=excluded.provider, customer=excluded.customer, subscription=excluded.subscription,
          status=excluded.status, paid_until=excluded.paid_until, changed=excluded.changed WHERE excluded.changed>=subscriptions.changed
          AND (excluded.status='active' OR excluded.subscription IS subscriptions.subscription)`) // the end of an old one can't end a new one
          .run(event.userId, provider.name, event.customer ?? null, event.subscription ?? null, event.status, event.paidUntil ?? null, event.at)
      })
      return 200
    },

    async stop(userId) {
      const found = subscription(userId)
      if (found.status === 'active') await provider.cancel(found.subscription)
    },
  }
}
