# Coldcase website

The public website: plain HTML and CSS, with nothing to build. It is separate from
the dashboard and isn't part of the program people install.

`index.html` is the home page and `wiki.html` is the wiki. When a command or a rule in the
game changes, update the wiki too.

To host it, upload this folder to any web host. To see it on your own computer:

```sh
python -m http.server 8000 --directory website
```

Then open <http://localhost:8000>. All links are relative, so it also works in a
subfolder such as `example.com/coldcase/`.
