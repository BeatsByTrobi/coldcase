// Asks the browser for a passkey. Everything else on these pages works without JavaScript.
const problem = document.getElementById('passkey-problem')
const csrf = document.querySelector('meta[name=csrf]')?.content
const bytes = (text) => Uint8Array.from(atob(text.replace(/-/g, '+').replace(/_/g, '/')), (c) => c.charCodeAt())
const text = (buffer) => btoa(String.fromCharCode(...new Uint8Array(buffer))).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '')
const PATHS = { login: '/login/passkey', confirm: '/confirm/passkey', add: '/account/passkeys' }

async function send(path, data) {
  const answer = await fetch(path, { method: 'POST', headers: { 'content-type': 'application/json', ...(csrf && { 'x-csrf': csrf }) }, body: JSON.stringify(data ?? {}) })
  const found = await answer.json()
  if (answer.ok) return found
  if (found.next) location.href = found.next
  throw new Error(found.error ?? '')
}
const ids = (list = []) => list.map((item) => ({ ...item, id: bytes(item.id) }))

async function run(kind) {
  const options = await send(`${PATHS[kind]}/options`)
  options.challenge = bytes(options.challenge)
  let made
  if (kind === 'add') {
    made = await navigator.credentials.create({ publicKey: { ...options, user: { ...options.user, id: bytes(options.user.id) }, excludeCredentials: ids(options.excludeCredentials) } })
  } else made = await navigator.credentials.get({ publicKey: { ...options, allowCredentials: ids(options.allowCredentials) } })
  const { response } = made
  const result = { id: made.id, rawId: text(made.rawId), type: made.type, clientExtensionResults: {}, response: { clientDataJSON: text(response.clientDataJSON) } }
  if (kind === 'add') Object.assign(result.response, { attestationObject: text(response.attestationObject), transports: response.getTransports?.() ?? [] })
  else Object.assign(result.response, { authenticatorData: text(response.authenticatorData), signature: text(response.signature), userHandle: response.userHandle && text(response.userHandle) })
  location.href = (await send(PATHS[kind] + (kind === 'login' ? location.search : ''), result)).next
}

for (const button of document.querySelectorAll('[data-passkey]')) {
  if (!window.PublicKeyCredential) continue
  button.hidden = false
  button.addEventListener('click', async () => {
    problem.hidden = true
    button.disabled = true
    try {
      await run(button.dataset.passkey)
    } catch (error) {
      const stopped = error.name === 'NotAllowedError' ? 'That was cancelled, or it took too long.' : error.name === 'InvalidStateError' ? 'This device already has a passkey for you.' : error.message
      problem.textContent = stopped || "That didn't work. Try again."
      problem.hidden = false
    }
    button.disabled = false
  })
}
