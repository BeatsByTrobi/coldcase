// Email through Resend. Says if it was accepted. Every message is plain and short, and never holds more than it needs.
import { escape } from './html.js'

export function createMailer(config, fetch = globalThis.fetch) {
  return async function send(to, { subject, lines, code }) {
    if (!config.resend || !config.mailFrom) {
      console.error('An email was not sent: RESEND_API_KEY or MAIL_FROM is not set.')
      return false
    }
    const spaced = code?.replace(/(\d{4})(\d{4})/, '$1 $2')
    const text = [...lines.slice(0, 1), ...(code ? [spaced] : []), ...lines.slice(1), `Coldcase, ${config.base}`].join('\n\n')
    const p = (words) => `<p style="margin:0 0 16px">${escape(words)}</p>`
    const html = `<div style="background:#141415;padding:32px 16px;font:16px/26px system-ui,sans-serif">
<div style="max-width:480px;margin:0 auto;padding:12px;background:#cfae74;border-radius:12px"><div style="padding:28px 24px 12px;background:#f2eada;color:#231e16;border-radius:4px">
<h1 style="margin:0 0 16px;font-size:22px;line-height:28px;font-weight:500">${escape(subject)}</h1>
${p(lines[0])}${code ? `<p style="margin:0 0 16px;font:700 28px/36px 'Courier New',monospace;color:#a3301f">${spaced}</p>` : ''}${lines.slice(1).map(p).join('')}
<p style="margin:0 0 16px;font-size:14px;color:#655a48">Coldcase, ${escape(config.base)}</p></div></div></div>`
    try {
      const answer = await fetch('https://api.resend.com/emails', {
        method: 'POST', signal: AbortSignal.timeout(15_000),
        headers: { authorization: `Bearer ${config.resend}`, 'content-type': 'application/json' },
        body: JSON.stringify({ from: config.mailFrom, to: [to], subject, text, html }),
      })
      // Only the status: the answer could name the person.
      if (!answer.ok) console.error(`Resend refused an email with status ${answer.status}.`)
      return answer.ok
    } catch (error) {
      console.error(`Could not reach Resend: ${error.name}`)
      return false
    }
  }
}
