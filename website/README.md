# Coldcase website

The public website, with accounts and statistics behind it. It is separate from the dashboard and
isn't part of the program people install.

- The files in this folder are the public pages: plain HTML and CSS, with nothing to build
- `server/` is a small Node server that sends them, and has the accounts, the admin page and the
  groundwork for payments through Paddle. Once `APP_SECRET`, `RESEND_API_KEY` and `MAIL_FROM` are
  set everyone can make an account; until then the pages say accounts are not open yet. The addresses in
  `ADMIN_EMAILS` are the admins, and nothing can be bought
- [DEPLOY.md](DEPLOY.md) explains how to run it and which settings it needs

`index.html` is the home page and `wiki.html` is the wiki. When a command or a rule in the
game changes, update the wiki too. `terms.html`, `privacy.html`, `cookies.html` and `contact.html`
describe what the server does, so change them together with it, and the date at the top too. A new
page also goes in `sitemap.xml`. The menu at the top of each page is a copy for GitHub Pages. The one
people see comes from `menu()` in `server/html.js`, and a test compares the two.

The server puts a version in the address of each stylesheet and script, so browsers never show a new page
with an old one. Link to them by their plain name.

It lives at <https://coldcase.lol>, on our own server, which deploys this folder from `main`.

`.github/workflows/website.yml` also puts a copy of the public pages on GitHub Pages after every change on `main`. Its
pages name coldcase.lol as the real address, so search engines show that one.

To see only the public pages on your own computer:

```sh
python -m http.server 8000 --directory website
```

Then open <http://localhost:8000>. All links are relative, so it also works in a
subfolder such as `example.com/coldcase/`.

The exception is the link preview that Discord and other apps show. It needs full addresses, so if
the site moves, change the `canonical`, `og:url` and `og:image` lines at the top of every page.
`social-card.png` is the picture in that preview.

## What we use

- [IP to country list](https://github.com/sapics/ip-location-db) of ip-location-db, CC0. It is on the
  server, so no address is sent to anyone. Update it now and then with `npm update` in `server/`
- Country shapes from [Natural Earth](https://www.naturalearthdata.com), public domain
- Flags from [Twemoji](https://github.com/jdecked/twemoji), CC BY 4.0, in the font of
  [country-flag-emoji-polyfill](https://github.com/talkjs/country-flag-emoji-polyfill), because Windows
  has no flag emojis
