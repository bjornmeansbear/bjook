"""
The website every kind of book shares: the page wrapper, the book's fonts
cut down for the web, the top of a book's page, and the pages at the front
of the site (the shelf of every book, and the page about Bjook).
"""
import datetime
import html
import json
import re
import shutil
from pathlib import Path

from book import HERE, alias, die, find_family, inline, slugify, to_pt


def book_folder(root, cfg, out=None):
    """Where a book's pages go: <out>/<path>, emptied, with a fonts/ folder.
    Refuses a folder this tool didn't write. Returns the site folder, the
    book's path in it, and the book's folder."""
    out = Path(out).expanduser().resolve() if out else root / "build" / "site"
    path = cfg["site"]["path"] or slugify(cfg["title"])
    dest = out / path
    if dest.exists() and not (dest / "book.json").is_file():
        die(f"{dest} exists and isn't a book this tool wrote — not replacing it")
    shutil.rmtree(dest, ignore_errors=True)
    (dest / "fonts").mkdir(parents=True)
    return out, path, dest


def finish_book(out, dest, cfg, pages, card, shelf_title, smart):
    """The rest of every book's folder: its pages, its fonts cut to the
    characters those pages use, and book.json, which is what the shelf at
    the front reads. `card` is what that kind of book adds to book.json
    (its count, and how its cover is drawn). Then the shelf, rewritten."""
    for name, text in pages.items():
        (dest / name).write_text(text)
    chars = {ord(c) for text in pages.values() for c in html.unescape(text)} | set(range(0x20, 0x7F))
    (dest / "fonts.css").write_text(web_fonts(cfg, dest / "fonts", chars) + "\n")
    (dest / "book.json").write_text(json.dumps({
        "title": cfg["title"], "author": cfg["author"], "number": cfg["number"],
        "path": dest.name, "updated": datetime.date.today().isoformat(),
        "inches": [round(to_pt(cfg["page"][k]) / 72, 3) for k in ("width", "height")],
        **card}, indent=2) + "\n")
    write_shelf(out, shelf_title, smart)


def series_head(href, shelf_title, number, smart=True):
    """The top of a book's web page: the shelf's name, linking back to it,
    then the book's number in the series."""
    n = f'<span class="number">{html.escape(number)}</span>' if number else ""
    return f'<header class="head"><a href="{href}">{inline(shelf_title, smart)}</a>{n}</header>'


def web_page(title, body, css, author="", description="", frame="page"):
    """One page of the site. `css` is the stylesheets to link, in order;
    `frame` is the class on the wrapper: "page" is one reading column,
    "page wide" runs the width of the window, "" leaves the body bare."""
    meta = "".join(f'\n<meta name="{k}" content="{html.escape(v)}">'
                   for k, v in (("author", author), ("description", description)) if v)
    links = "".join(f'\n<link rel="stylesheet" href="{href}">' for href in css)
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{html.escape(title)}</title>{meta}{links}
</head><body><div class="{frame}">
{body}
</div></body></html>
"""


def web_fonts(cfg, dest, chars):
    """The book's fonts as .woff2 files holding only the characters the site
    uses, and the @font-face rules for them. The text face keeps regular and
    bold, upright and italic; the others keep every cut they have."""
    from fontTools import subset
    t = cfg["type"]
    body = {t["text"], t["display"]}
    rules = []
    for family in dict.fromkeys([t["text"], t["display"], t["title"],
                                 cfg["head"]["font"], cfg["folio"]["font"]]):
        done = set()
        for _, weight, italic, wght, path in find_family(family, t["fonts_dir"]):
            key = (wght or weight, italic)
            if key in done or (family in body and not wght and weight not in (400, 700)):
                continue
            done.add(key)
            name = f"{alias(family)}-{weight}{'i' if italic else ''}.woff2"
            opts = subset.Options(flavor="woff2", layout_features=["*"])
            opts.drop_tables += ["Silf", "Silt", "Sill", "Glat", "Gloc", "Feat"]  # Graphite: unused on the web
            font = subset.load_font(str(path), opts)
            cut = subset.Subsetter(opts)
            cut.populate(unicodes=chars)
            cut.subset(font)
            subset.save_font(font, str(dest / name), opts)
            w = f"{wght[0]} {wght[1]}" if wght else weight
            rules.append(
                f"@font-face {{ font-family: '{alias(family)}'; "
                f"src: url('fonts/{name}') format('woff2'); font-weight: {w}; "
                f"font-style: {'italic' if italic else 'normal'}; font-display: swap; }}")
    return "\n".join(rules)


def linked(text):
    """Web addresses in already-escaped text, made into links."""
    return re.sub(r"(?:https?://|(?<![\w/.])(?=[\w-]+\.(?:com|org|net|co)/))[^\s<]+[^\s<.,;:!?)”’]",
                  lambda m: '<a href="{0}{1}">{1}</a>'.format(
                      "" if m.group(0).startswith("http") else "https://", m.group(0)),
                  text)


# The shelf's "Made with Bjook" page. Written by him; edit here, not in the
# built site.
ABOUT = [
    "I made these books with Bjook, a tool I wrote for myself. I write each "
    "poem as a plain text file. Bjook sets them in a typeface, lays out the "
    "pages, and makes three things: a PDF of the book, a booklet to print "
    "double-sided, fold and staple, and this website. It makes newspapers too.",
    'The code is on GitHub: <a href="https://github.com/bjornmeansbear/bjook">'
    "github.com/bjornmeansbear/bjook</a>",
    "It fits how I make books and probably nobody else\u2019s. Fork it if it is "
    "useful to you. I can\u2019t offer support.",
]


def write_shelf(out, shelf_title="Bjorn Means Book", smart=True):
    """The pages every book in a site folder shares: the shelf at the front,
    listing each book that has a book.json, newest first, and the page about
    Bjook. Rewritten by whichever book was published last."""
    shutil.copy2(HERE / "kit.css", out / "kit.css")
    shutil.copy2(HERE / "site.css", out / "bjook.css")
    books = sorted((json.loads(p.read_text()) for p in out.glob("*/book.json")),
                   key=lambda b: b["updated"], reverse=True)
    # Numbered books first, in series order; the rest after, newest first.
    books.sort(key=lambda b: (not b.get("number"), b.get("number", "")))
    def label(b):
        # The book's number on a card on the shelf's edge, as a library labels its shelves.
        return f'<span class="label">{html.escape(b["number"])}</span>' if b.get("number") else ""

    def cover(b):
        # A book whose site made a picture of its cover stands as that picture.
        if b.get("cover_image"):
            return (f'<li><a class="cover cover-image" href="{b["path"]}/index.html" '
                    f'style="--w: {b["inches"][0]}; --h: {b["inches"][1]}">'
                    f'<img src="{b["path"]}/{b["cover_image"]}" alt="{html.escape(b["title"])}"></a>{label(b)}</li>')
        return (f'<li><a class="cover" href="{b["path"]}/index.html" style="--w: {b["inches"][0]}; '
        f'--h: {b["inches"][1]}; --cover: var(--{b["cover"]}); --font-title: \'{b["title_font"]}\'; '
        f'--font-head: \'{b["head_font"]}\'; --head-weight: {b["head_weight"]}">'
        f'<span class="cover-title">{inline(b["title"], smart)}</span>'
        f'<span class="cover-author" style="{html.escape(b["head_css"])}">{inline(b["author"], smart)}</span>'
        f"</a>{label(b)}</li>")
    shelf = "".join(cover(b) for b in books)
    # Numbers below the highest with no book here yet stand as empty spines,
    # labelled, in front of the books: the series as it will be.
    numbered = [m for b in books if (m := re.fullmatch(r"(.*?)(\d+)", b.get("number", "")))]
    if numbered:
        prefix, width = numbered[0][1], len(numbered[0][2])
        have = {int(m[2]) for m in numbered}
        shelf = "".join(
            f'<li class="ghost"><span class="cover" style="--w: 0.75; --h: 8.5" aria-hidden="true"></span>'
            f'<span class="label"><span class="visually-hidden">{html.escape(prefix)}</span>{n:0{width}d}'
            f'<span class="visually-hidden">: not here yet</span></span></li>'
            for n in range(1, max(have)) if n not in have) + shelf
    (out / "index.html").write_text(web_page(
        shelf_title,
        f'<main><h1 class="site-title">{inline(shelf_title, smart)}</h1>'
        f'<ul class="shelf">{shelf}<li class="rest" role="presentation"></li></ul>'
        '<p class="shelf-note"><a href="bjook.html">Made with Bjook</a></p></main>',
        ["kit.css", "bjook.css"] + [f'{b["path"]}/fonts.css' for b in books], frame=""))
    (out / "bjook.html").write_text(web_page(
        "Bjook", "\n".join([
            f'<header class="head"><a href="index.html">{inline(shelf_title, smart)}</a></header>',
            "<main><h1>Bjook</h1>",
            *(f"<p>{p}</p>" for p in ABOUT),
            "</main>"]),
        ["kit.css", "bjook.css"], description="The tool that makes these books."))
    print(f"-> {out / 'index.html'}\n   the shelf: {len(books)} book{'s' if len(books) != 1 else ''}")
