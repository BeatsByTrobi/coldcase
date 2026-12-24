// Paddle, the payment provider for Coldcase Cloud. It is the seller to the customer and takes care of VAT.
// https://developer.paddle.com/webhooks/about/signature-verification/
//
// The checkout doesn't exist yet. When it does, the server has to start the payment and put custom_data.user_id on it.
// If the browser could fill that in, someone could change the subscription of another person.
import { createHmac } from 'node:crypto'
import { same } from './security.js'

const MAX_AGE = 300 // seconds
const seconds = (time) => (time ? Date.parse(time) / 1000 : undefined)

export function createPaddle({ key, secret }, fetch = globalThis.fetch) {
  const api = key.includes('_sdbx_') ? 'https://sandbox-api.paddle.com' : 'https://api.paddle.com'
  return {
    name: 'paddle',

    read(body, headers) {
      const parts = String(headers['paddle-signature'] ?? '').split(';').map((part) => part.split('='))
      const time = parts.find(([name]) => name === 'ts')?.[1]
      const right = createHmac('sha256', secret).update(`${time}:`).update(body).digest('hex')
      // There can be two signatures while the secret is being changed.
      if (!parts.some(([name, value]) => name === 'h1' && same(value, right)) || !(Math.abs(Date.now() / 1000 - time) < MAX_AGE)) return undefined

      const { event_id: id, event_type: type, occurred_at: at, data } = JSON.parse(body)
      if (!type.startsWith('subscription.') || !data.custom_data?.user_id) return null
      const event = { id, at: seconds(at), userId: String(data.custom_data.user_id), customer: data.customer_id, subscription: data.id }
      if (data.status === 'canceled') return { ...event, status: 'cancelled', paidUntil: seconds(data.canceled_at) }
      if (data.status === 'paused') return { ...event, status: 'cancelled', paidUntil: seconds(data.paused_at) }
      // Cancelled, but paid until the end of the period.
      if (data.scheduled_change?.action === 'cancel') return { ...event, status: 'cancelled', paidUntil: seconds(data.scheduled_change.effective_at) }
      return { ...event, status: 'active' } // also past_due: Paddle tries the payment again first
    },

    // For someone who deletes their account, so it stops right away.
    async cancel(subscription) {
      const answer = await fetch(`${api}/subscriptions/${encodeURIComponent(subscription)}/cancel`, {
        method: 'POST', signal: AbortSignal.timeout(15_000),
        headers: { authorization: `Bearer ${key}`, 'content-type': 'application/json' }, body: JSON.stringify({ effective_from: 'immediately' }),
      })
      if (!answer.ok) throw new Error(`Paddle did not cancel a subscription, status ${answer.status}`)
    },
  }
}
