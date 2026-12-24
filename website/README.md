# Coldcase website

The public website: plain HTML and CSS, with nothing to build. It is separate from
the dashboard and isn't part of the program people install.

`index.html` is the home page and `wiki.html` is the wiki. When a command or a rule in the
game changes, update the wiki too.

It lives at <https://coldcase.lol>, on our own server. After a change here, copy this folder to
that server too.

`.github/workflows/website.yml` also puts a copy on GitHub Pages after every change on `main`. Its
pages name coldcase.lol as the real address, so search engines show that one.

To host it somewhere else, upload this folder to any web host. To see it on your own computer:

```sh
python -m http.server 8000 --directory website
```

Then open <http://localhost:8000>. All links are relative, so it also works in a
subfolder such as `example.com/coldcase/`.

The exception is the link preview that Discord and other apps show. It needs full addresses, so if
the site moves, change the `canonical`, `og:url` and `og:image` lines at the top of both pages.
`social-card.png` is the picture in that preview.
