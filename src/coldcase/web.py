"""The page shell every screen shares: styles, icon and security headers."""
import json
from html import escape

HEADERS = {
    "Content-Security-Policy": "default-src 'none'; style-src 'self'; form-action 'self'; "
                               "img-src 'self'; manifest-src 'self'; "
                               "frame-ancestors 'none'; base-uri 'none'",
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "same-origin",
    "Cache-Control": "no-store",
}

CSS = """
:root{color-scheme:dark;--side:#0f0f10;--bg:#141415;--raised:#232325;--line:rgba(237,237,237,.08);
--text:#ededed;--dim:#a1a1a6;--muted:#85858b;--accent:#d9a441;--ok:#4cc38a;--bad:#e5716f;
--folder:#cfae74;--edge:#bd9b60;--paper:#f2eada;--ink:#231e16;--soft:#655a48;
--type:"Courier Prime","Courier New",Courier,monospace;--ease:150ms cubic-bezier(.22,1,.36,1)}
*{box-sizing:border-box}
body{margin:0;min-height:100vh;background:var(--bg);color:var(--text);
font:14px/20px ui-sans-serif,system-ui,-apple-system,"Segoe UI",sans-serif;font-variant-numeric:tabular-nums}
a{color:inherit;text-decoration:none}
p{margin:0}
:focus-visible{outline:2px solid var(--accent);outline-offset:2px}
input,button{font:inherit;color:inherit}
button{cursor:pointer}
code,pre,.type{font-family:var(--type)}
.dim{color:var(--dim)}
.app{display:grid;grid-template-columns:256px minmax(0,1fr);min-height:100vh}
.side{position:sticky;top:0;height:100vh;overflow-y:auto;display:flex;flex-direction:column;
padding:16px;background:var(--side);border-right:1px solid var(--line)}
.brand{display:flex;align-items:center;gap:8px;height:32px;padding:0 8px;font-size:16px;font-weight:500}
.search{display:flex;margin-top:16px;background:var(--raised);border:1px solid var(--line);border-radius:8px}
.search input{flex:1;min-width:0;height:34px;padding:0 0 0 12px;background:none;border:0;border-radius:8px}
.search button{width:36px;padding:0;background:none;border:0;border-radius:8px;color:var(--muted);
display:grid;place-items:center;transition:color var(--ease)}
.search button:hover{color:var(--text)}
nav h2{margin:24px 0 8px;padding:0 8px;font-size:12px;line-height:16px;font-weight:400;color:var(--muted)}
nav a,.out button{display:flex;align-items:center;justify-content:space-between;gap:8px;width:100%;height:32px;
padding:0 8px;border-radius:8px;color:var(--dim);transition:color var(--ease),background-color var(--ease)}
nav a+a{margin-top:2px}
nav a span:first-child{overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
nav a span:last-child{color:var(--muted);font-size:12px}
nav a:hover,.out button:hover{color:var(--text)}
nav a[aria-current]{background:var(--raised);color:var(--text)}
nav a[aria-current] span:last-child{color:var(--accent)}
.out{margin-top:auto;padding-top:24px}
.out button{background:none;border:0}
main{width:100%;max-width:1440px;padding:32px}
.head{display:flex;align-items:baseline;justify-content:space-between;flex-wrap:wrap;gap:8px 24px;margin-bottom:24px}
h1{margin:0;font-size:28px;line-height:32px;font-weight:500}
.row{display:grid;grid-template-columns:40px minmax(0,5fr) minmax(0,6fr) 144px 56px 112px;gap:24px;
align-items:center;height:48px;padding:0 12px;border-top:1px solid var(--line);transition:background-color var(--ease)}
.many .row{grid-template-columns:40px minmax(0,5fr) minmax(0,5fr) 104px 144px 56px 112px}
a.row:hover{background:var(--raised)}
.row>*{overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.labels{height:32px;border:0;font-size:12px}
.labels span{color:var(--muted)}
.num{color:var(--muted)}
.title{font-weight:500}
.brief,.where,.status{color:var(--dim)}
.pips{letter-spacing:2px;color:var(--dim)}
.pips .off{color:var(--muted)}
.status.solved{color:var(--ok)}
.status.revealed{color:var(--muted)}
.bar{display:inline-block;vertical-align:middle;width:120px;height:16px;background:#000;
border:1px solid var(--line)}
.empty{padding:24px 12px;border-top:1px solid var(--line);color:var(--dim)}
.empty a,.back:hover{text-decoration:underline;text-underline-offset:4px}
.back{display:inline-block;margin-bottom:24px;color:var(--dim)}
.file{max-width:960px}
.tab{display:inline-block;max-width:80%;padding:8px 20px 4px;background:var(--folder);color:var(--ink);
border-radius:12px 12px 0 0;font-family:var(--type);overflow-wrap:anywhere}
.folder{padding:16px;background:linear-gradient(var(--folder),var(--edge));border-radius:0 16px 16px 16px}
.sheet{padding:32px 40px 40px;background:var(--paper);color:var(--ink);border-radius:4px;
box-shadow:0 1px 2px rgba(0,0,0,.24)}
.facts{display:flex;flex-wrap:wrap;gap:4px 24px;margin-top:12px;color:var(--soft)}
.sheet .pips,.sheet .pips .off,.sheet .status{color:inherit}
.sheet dl{display:grid;grid-template-columns:120px minmax(0,1fr);gap:20px 24px;margin:32px 0 0;
padding-top:24px;border-top:1px solid rgba(35,30,22,.2)}
.sheet dt{color:var(--soft)}
.sheet dd{margin:0;font-family:var(--type);font-size:15px;overflow-wrap:anywhere}
.sheet dd div+div{margin-top:4px}
.sheet .bar{width:240px;border:0}
.next{margin-top:24px;color:var(--dim)}
.next code{color:var(--text)}
.fix{max-width:960px;margin-top:40px}
.fix h2{margin:0 0 12px;font-size:16px;line-height:24px;font-weight:500}
.fix h2 .num{margin-left:8px;font-size:13px;font-weight:400}
pre{margin:0;font-size:13px;line-height:20px;white-space:pre-wrap;overflow-wrap:anywhere}
.fix .diff{margin-top:16px;padding:16px 20px;background:var(--side);border:1px solid var(--line);border-radius:12px}
.add{color:var(--ok)}.del{color:var(--bad)}.hunk{color:var(--muted)}
.login{width:min(400px,100% - 32px);margin:0 auto;padding-top:20vh}
.login .folder{padding:32px;color:var(--ink)}
.login p{margin-top:8px}
.login .bad{font-weight:500;color:#7a1712}
.login input,.login button{display:block;width:100%;height:44px;border-radius:8px}
.login label{display:block;margin-top:16px}
.login input{margin-top:4px;padding:0 12px;background:var(--paper);color:var(--ink);border:1px solid rgba(35,30,22,.3)}
.login button{margin-top:24px;background:var(--ink);color:var(--paper);border:0;font-weight:500}
.login :focus-visible{outline-color:var(--ink)}
.out a{display:flex;align-items:center;height:32px;padding:0 8px;border-radius:8px;color:var(--dim);
transition:color var(--ease)}
.out a:hover,.out a[aria-current]{color:var(--text)}
.tabs{display:flex;gap:24px;margin-bottom:24px;border-bottom:1px solid var(--line)}
.tabs a{padding:8px 0;color:var(--dim);border-bottom:2px solid transparent}
.tabs a:hover{color:var(--text)}
.tabs a[aria-current]{color:var(--text);border-color:var(--accent)}
.note{max-width:640px;margin-bottom:24px;padding:12px 16px;background:var(--raised);border-radius:8px}
.note.bad{color:var(--bad)}
.people .row{grid-template-columns:minmax(0,2fr) minmax(0,1fr) minmax(0,2fr)}
.repos .row{grid-template-columns:minmax(0,1fr) 96px 152px;height:56px}
.repos .row form{overflow:visible;justify-self:end}
.link{color:var(--text);text-decoration:underline;text-underline-offset:4px}
h2.title{margin:0 0 4px;font-size:16px;line-height:24px}
ol{margin:16px 0 0;padding-left:20px;line-height:28px}
form.block{margin-top:24px}
.block{max-width:640px;margin-top:48px}
.block h2{margin:0 0 4px;font-size:16px;line-height:24px;font-weight:500}
.block p{color:var(--dim)}
.about{margin:-16px 0 32px}
.foot{margin-top:16px}
progress{display:block;width:100%;height:8px;border:0;border-radius:4px;overflow:hidden;
appearance:none;background:var(--raised)}
progress::-webkit-progress-bar{background:var(--raised)}
progress::-webkit-progress-value{background:var(--dim);border-radius:4px}
progress::-moz-progress-bar{background:var(--dim);border-radius:4px}
.spots .row{grid-template-columns:minmax(0,2fr) minmax(0,1fr) 56px 72px 112px}
.spots .row:nth-child(2) progress::-webkit-progress-value{background:var(--accent)}
.spots .row:nth-child(2) progress::-moz-progress-bar{background:var(--accent)}
.lessons,.trail,.badges{margin:0;padding:0;list-style:none;line-height:20px}
.lessons li,.badges li{padding:20px 0;border-top:1px solid var(--line)}
.lessons,.badges{max-width:760px}
.lesson{margin-bottom:8px;font:16px/24px var(--type);overflow-wrap:anywhere}
.block progress{margin:16px 0}
.trail{margin-bottom:16px;counter-reset:t}
.trail li{display:grid;grid-template-columns:32px minmax(0,1fr) auto;gap:8px;padding:12px 0;
border-top:1px solid var(--line);counter-increment:t}
.trail li::before{content:counter(t);color:var(--muted)}
.badges li{display:grid;grid-template-columns:24px minmax(0,1fr) auto;gap:16px;align-items:center}
.badges h2{margin:0;font-size:14px;line-height:20px;font-weight:500;color:var(--dim)}
.badges .done h2{color:var(--text)}
.mark{width:24px;height:16px;border:1px solid var(--muted);border-radius:2px 6px 2px 2px}
.done .mark{background:var(--folder);border-color:var(--folder)}
.fields{display:grid;gap:16px;margin-top:20px}
.fields label.field{display:grid;gap:8px}
.fields input:not([type=checkbox]),.fields select,.find input{width:100%;height:40px;padding:0 12px;
background:var(--raised);color:var(--text);border:1px solid var(--line);border-radius:8px;font:inherit}
fieldset{margin:0;padding:0;border:0}
legend{padding:0;margin-bottom:8px}
.check{display:flex;align-items:center;gap:8px;min-height:32px}
.check input{flex:none;width:16px;height:16px;margin:0;accent-color:var(--accent)}
.check span{color:var(--muted);overflow-wrap:anywhere}
.button{height:36px;padding:0 16px;border:1px solid var(--line);border-radius:8px;background:var(--raised);
color:var(--text);transition:border-color var(--ease)}
.button:hover{border-color:var(--muted)}
.button.main{justify-self:start;background:var(--accent);color:#1b1408;border-color:transparent;font-weight:500}
.button.danger{color:var(--bad)}
.find .button{height:40px}
.find{display:flex;gap:8px;max-width:480px;margin-bottom:24px}
.steps{margin-top:12px;padding:12px 16px;background:var(--side);border:1px solid var(--line);border-radius:8px}
@media(max-width:1640px){.brief{display:none}
.row{grid-template-columns:40px minmax(0,1fr) 144px 56px 112px;gap:16px}
.many .row{grid-template-columns:40px minmax(0,1fr) 104px 144px 56px 112px}}
@media(max-width:960px){.app{display:block}
.side{position:relative;height:auto;padding:12px 16px;border-right:0;border-bottom:1px solid var(--line)}
.search{margin:12px 0 4px}
.search input{height:42px;font-size:16px}
nav h2,.reading nav{display:none}
nav div{display:flex;gap:4px;overflow-x:auto}
nav a,nav a+a{width:auto;height:40px;margin:4px 0 0;flex:none}
.out{position:absolute;top:12px;right:16px;display:flex;margin:0;padding:0}
main{padding:24px 16px}
.labels,.row .culprit,.row .where{display:none}
.row,.many .row{grid-template-columns:40px minmax(0,1fr) auto;grid-template-rows:20px 20px;gap:4px 8px;
height:auto;padding:12px 0}
.row .title{grid-column:2/4}
.row .pips{grid-column:2;grid-row:2}
.row .status{grid-column:3;grid-row:2}
.people .row{grid-template-columns:minmax(0,1fr) auto;grid-template-rows:auto}
.people .row .title{grid-column:1}
.people .row span:last-child{grid-column:1/3}
.repos .row{grid-template-columns:minmax(0,1fr) auto;grid-template-rows:auto;height:auto}
.repos .row .where{display:none}
.spots .row{grid-template-columns:minmax(0,1fr) 40px 96px;grid-template-rows:auto}
.spots progress,.spots .row span:nth-child(4){display:none}
.spots .row code{white-space:normal;overflow-wrap:anywhere}
.fields input:not([type=checkbox]),.fields select,.find input{font-size:16px}
.folder{padding:8px}
.sheet{padding:24px 16px}
.sheet dl{grid-template-columns:minmax(0,1fr);gap:4px}
.sheet dd{margin-bottom:16px}
.sheet .bar{width:200px}}
@media(prefers-reduced-motion:reduce){*{transition:none!important}}
"""

# Lets browsers install the dashboard as an app with its own window and icon.
ICON = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64" width="512" height="512">'
        '<rect width="64" height="64" rx="14" fill="#232325"/>'
        '<path d="M12 20a4 4 0 0 1 4-4h12l5 6h15a4 4 0 0 1 4 4v20a4 4 0 0 1-4 4H16a4 4 0 0 1-4-4z" '
        'fill="#cfae74"/><path d="M20 33h24v7H20z" fill="#000"/></svg>')
MANIFEST = json.dumps({
    "name": "Coldcase", "short_name": "Coldcase", "start_url": "/", "display": "standalone",
    "background_color": "#141415", "theme_color": "#141415",
    "icons": [{"src": "/icon.svg", "sizes": "any", "type": "image/svg+xml"}]})
PUBLIC = {"/style.css": (CSS, "text/css"), "/icon.svg": (ICON, "image/svg+xml"),
          "/manifest.webmanifest": (MANIFEST, "application/manifest+json")}


def page(title, body, side="", refresh=False):
    if side:
        body = f'<div class="app">{side}<main>{body}</main></div>'
    return (f'<!doctype html><html lang="en"><meta charset="utf-8">'
            f'<meta name="viewport" content="width=device-width,initial-scale=1">'
            f'<title>{escape(title)} - Coldcase</title><link rel="stylesheet" href="/style.css">'
            + ('<meta http-equiv="refresh" content="3">' if refresh else "") +
            '<link rel="icon" href="/icon.svg"><link rel="manifest" href="/manifest.webmanifest">'
            f"{body}</html>")
