# Putting the website on ServerOS

The website is one container: a small Node server that sends the public pages, and behind them the
accounts, the admin page and the statistics. It keeps everything in one SQLite file on a volume.

## Settings of the app

| Setting | Value |
| --- | --- |
| Repository, branch | `BeatsByTrobi/coldcase`, `main` |
| Folder | `website` |
| Build with | Its Dockerfile (it was a static site before, so change this once) |
| Port | `3000` |
| Health check path | `/healthz` |
| Volume | `/data`, kept between deploys |
| Domains | `coldcase.lol` and `www.coldcase.lol`, with HTTPS |
| Copies | One. Visitors and limits are counted in memory, so don't run two for long |

The program runs as user `node` (1000), and that user must be able to write to `/data`. If it can't,
the new version stops with a clear message and ServerOS keeps the old one running.

## Environment variables

Set these on the server only. Tick **Runtime** and untick **Build**: build values can stay readable in
the image. Never put a value in this repository, a commit message or a chat.

| Name | Needed for | What to fill in |
| --- | --- | --- |
| `APP_SECRET` | Accounts | At least 32 random characters. Keep it: with another one, two-factor stops working |
| `ADMIN_EMAILS` | Accounts | The addresses that can open the admin pages, with commas between them. Everyone else gets a normal account |
| `RESEND_API_KEY` | Accounts | An API key from Resend that may only send |
| `MAIL_FROM` | Accounts | The sender, such as `Coldcase <noreply@coldcase.lol>`, on a domain verified at Resend |
| `CONTACT_EMAIL` | Legal pages | A public address. Everyone can see it |
| `OPERATOR_NAME` | Legal pages | Who runs Coldcase. Everyone can see it |
| `HOSTING_PROVIDER` | Legal pages | The company that runs the server, and its country |
| `DISCORD_CLIENT_ID` | Discord | From the OAuth2 page of the Discord application |
| `DISCORD_CLIENT_SECRET` | Discord | From the same page |
| `BASE_URL` | Optional | Only if it isn't `https://coldcase.lol` |
| `PORT` | Optional | Only if it isn't `3000` |
| `DATA_DIR` | Optional | Only if it isn't `/data` |
| `PROXY_HOPS` | Optional | Leave it empty on ServerOS: its own proxies are recognised. Only with a proxy that has a public address in front, such as Cloudflare: how many proxies there are in total |
| `PADDLE_API_KEY` | Later | Leave it empty until Cloud opens |
| `PADDLE_WEBHOOK_SECRET` | Later | Leave it empty until Cloud opens |

To make `APP_SECRET`, run this on the server:

```sh
openssl rand -base64 48
```

Accounts open by themselves after a restart with `APP_SECRET`, `RESEND_API_KEY` and `MAIL_FROM` all filled in.
Until then every page says that accounts are not open yet, and nothing links to signing up. The website can't
see if Resend has verified the domain, so fill in `RESEND_API_KEY` only after that.

While one is missing, the log starts with a line with `ERROR` that names the setting, never a
value. The admin page lists what else is missing.

## First time

1. Set the app up as above and deploy
2. Open `https://coldcase.lol/healthz`. It says `ok`
3. Sign up at `/register` with an address from `ADMIN_EMAILS`. The menu then shows Admin
4. Add a passkey and turn on two-factor on the account page
5. Visit the home page from your phone and look at `/admin`: your own country should show up. If it
   says Unknown for everyone, clear `PROXY_HOPS`, and check that the proxy passes on `X-Forwarded-For`

To make someone a normal user again, remove their address from `ADMIN_EMAILS` and restart. It works at once,
also where they are still logged in.

## Resend and Discord

- Resend: add `coldcase.lol` as a domain, put the DNS records it shows at your DNS provider, and wait
  until it says verified. Before that, Resend refuses the emails, so leave `RESEND_API_KEY` empty.
  Everyone who signs up costs at least one email, so check the limit of your plan. The website itself sends
  at most 300 codes an hour. Turn off open and click tracking for the domain
- Discord: on the OAuth2 page of the application, add the redirect
  `https://coldcase.lol/account/discord/callback`

## Payments, later

Paddle is the provider for Coldcase Cloud. It is the seller to the customer, takes care of VAT, and has
cards, PayPal, Apple Pay and Google Pay for subscriptions. Wero and iDEAL only work there for one-time
payments. It pays out once a month, from $100.

Cloud is not open. There is no checkout, no product and no price in the code, and without the two Paddle
settings `/webhooks/billing` doesn't exist. `server/paddle.js` can already check and read Paddle's messages and
cancel a subscription. Before Cloud can open, it still needs:

- A Paddle account that is approved, with the product and its price
- A checkout that the server starts, with `custom_data.user_id` set to the ID of the account
- The webhook `https://coldcase.lol/webhooks/billing` in Paddle, for all `subscription.` events, and an API key that
  may only change subscriptions
- Terms for Cloud, and Paddle in the privacy policy

## IP addresses

This program never writes one down. The proxy of ServerOS sits in front of it and has its own logs. Set
those to hide addresses under Settings, Machine policies.

## Updates and backups

- A new version starts next to the old one and takes over when `/healthz` answers. For a moment both use
  the same database, which is fine
- Changes to the database run by themselves when the new version starts
- Every day the server puts a copy in `/data/backups` and keeps seven
- Those copies are on the same machine. Check that the ServerOS backup includes this volume, and keep
  copies elsewhere for at most 30 days, because the privacy policy promises that
- To go back to a copy: stop the app, remove `coldcase.db-wal` and `coldcase.db-shm`, put the copy in place
  of `coldcase.db`, and start the app

## Trying it on your own computer

You need Node 22.13 or newer. This runs it without email, so you can see the public pages:

```sh
cd website/server
npm ci
DATA_DIR=./data BASE_URL=http://localhost:3000 PROXY_HOPS=0 npm start
```

Run the tests with `npm test`.
