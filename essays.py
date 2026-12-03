"""
Essays: chapter files -> a typeset PDF, content deciding the typesetting
itself rather than a person choosing it per chapter. See RULES.md "Bjook".

Two real, named typesetting systems, not an invented blend — every chapter
is assigned one of them from its own prose:

- Manutius (the Aldine press, Venice, ~1495-1515): justified, hyphenated,
  serif, single narrow column, a rubricated-pink initial. The default --
  most essay writing is discursive, citation-or-quotation-leaning prose.
- Brockmann (Swiss International Typographic Style -- Ruder, Muller-
  Brockmann): strict grid, flush-left ragged-right, sans, hierarchy from
  weight alone, a large grid-module numeral. Picked when a chapter reads
  as more instructional/enumerable (labeled moves, bulleted steps) than
  it leans on quotation or citation.

Five metrics, computed from each chapter's own text and normalized against
the book's own range, decide the template (direct-address vs. instructional
vs. apparatus density) and modulate within it (sentence rhythm -> leading,
chapter length -> title size). A dial only ever produces dial-sized
differences, so the template choice is discrete; everything else inside
one template is continuous. Full reasoning: lectureScripts' book/README.md,
where this was prototyped before moving here.

Needs pandoc (footnotes, blockquotes, tables -- more than the plain
bold/italic inliner poems.py and shelf.py use). Footnote numbering has to
stay global across the whole book, so this runs pandoc once over the whole
assembled document, not per chapter.
"""
import re

from book import (alias, all_faces, die, document, margin_box, page_of_anchors,
                  rasterize, slugify, snapshot, frontmatter, pandoc, stamp_now,
                  write_preview)

DEFAULTS = {
    "page": {                            # 6x9, no bleed
        "width": "6in", "height": "9in",
        "top": "0.62in", "bottom": "0.88in",
        "inside": "0.75in", "outside": "0.55in",   # "outside" is a per-book
                                                    # fallback; apparatus
                                                    # density overrides it
                                                    # per chapter (see below)
    },
    "type": {
        "text": "Gentium",          # Manutius body serif
        "text_alt": "Libre Franklin",  # Brockmann body sans
        "mono": "Space Mono",       # kickers, running head, folio
        "size": "11pt",
    },
    "essays": {
        "accent": "#c53965",       # the one accent color (rubrication, the
                                   # Brockmann numeral, cross-references)
        "ink": "#191513",
        "source": "",              # a git repo the book is drawn from; its
                                   # last commit dates the edition
        "date": "",                # the edition's date; empty = the source's
                                   # last commit, or no date without a source
    },
}

CHAPTER_RE = re.compile(r'\.md$')
TODO_BLOCK_RE = re.compile(r'\n<!--\s*\nTO DO.*\Z', re.S)
WORD_RE = re.compile(r"[A-Za-z']+")
SENTENCE_SPLIT_RE = re.compile(r'(?<=[.!?])\s+')
SECOND_PERSON_RE = re.compile(r"\b(you|your|yours|yourself|you're|youre)\b", re.I)
BOLD_LEAD_RE = re.compile(r'^\*\*[^*]+\*\*', re.M)
BLOCKQUOTE_LINE_RE = re.compile(r'^>\s?(.*)$', re.M)
FOOTNOTE_LABEL_RE = re.compile(r'\[\^([\w-]+)\]')

BROWN_6 = (88, 81, 78)


# ---------------------------------------------------------------- edition

def edition(cfg):
    """The edition's date and the source commit it was drawn from, so a book
    rebuilt after its source changes is visibly a new edition (as A Library
    carries the date of its catalog). [essays] date wins when set; otherwise
    the date of the source repo's last commit. Without a source, no date."""
    import subprocess
    from pathlib import Path
    e = cfg["essays"]
    date, commit = e["date"], ""
    if e["source"]:
        repo = Path(e["source"]).expanduser()
        try:
            out = subprocess.run(["git", "-C", str(repo), "log", "-1", "--format=%cs %h"],
                                 capture_output=True, text=True, check=True).stdout.split()
        except (OSError, subprocess.CalledProcessError):
            die(f"[essays] source = {e['source']!r} isn't a git repo with a commit")
        date = date or out[0]
        commit = out[1]
        dirty = subprocess.run(["git", "-C", str(repo), "status", "--porcelain"],
                               capture_output=True, text=True).stdout.strip()
        if dirty:
            print(f"   note: {repo.name} has uncommitted changes; the edition "
                  f"names commit {commit}, which doesn't include them")
    return date, commit


def fill(body, date, commit):
    return body.replace("{date}", date or "TK").replace("{commit}", commit or "TK")


# --------------------------------------------------------------- sequence

def ordered_chapters(root):
    """order.txt: one chapter path per line, top to bottom. A bare filename
    resolves inside chapters/; a path containing a "/" resolves relative to
    the book's own root instead, so an entry can point at a file that lives
    elsewhere entirely -- another project's folder, a lecture script --
    without copying it in. # starts a comment or drops a line from the book."""
    order = root / "chapters" / "order.txt"
    if not order.is_file():
        die("no chapters/order.txt — list chapter filenames in it, one per line")
    out = []
    for line in order.read_text().splitlines():
        name = line.split("#", 1)[0].split()
        if not name:
            continue
        entry = name[0]
        path = root / entry if "/" in entry else root / "chapters" / entry
        if not path.is_file():
            die(f"order.txt lists {entry}, but {path} doesn't exist")
        out.append(path)
    if not out:
        die("chapters/order.txt lists no chapters")
    return out


# --------------------------------------------------------------- frontmatter

def namespace_footnotes(body, chapter_id):
    """Each chapter file is drafted standalone, so short footnote labels
    like [^a] repeat across chapters. Concatenated into one document those
    collide -- pandoc keeps only the first definition and silently reuses
    it for every later reference of the same label. Prefixing every label
    with the chapter id keeps each chapter's footnotes scoped to itself."""
    return FOOTNOTE_LABEL_RE.sub(rf'[^{chapter_id}-\1]', body)


def strip_todo_block(body):
    """Drop a trailing HTML-comment TO DO block -- pandoc would drop it
    from the rendered output anyway, but stripping it here keeps it out of
    the word/sentence counts that drive the typesetting."""
    return TODO_BLOCK_RE.sub("", body).rstrip() + "\n"


# ------------------------------------------------------------ text analysis

def prose_only(body):
    """The chapter's prose, without the things that aren't prose: fenced
    code, HTML tags (raw HTML examples keep their visible text, which a
    reader does read), and inline code. Without this a chapter full of
    drawn examples scores as long rambling sentences of markup."""
    body = re.sub(r'^```.*?^```[ \t]*$', '', body, flags=re.S | re.M)
    body = re.sub(r'<[^>]+>', ' ', body)
    return re.sub(r'`[^`]*`', 'code', body)


def analyze(body):
    """Raw per-chapter metrics, all computed from the chapter's own prose."""
    body = prose_only(body)
    words = WORD_RE.findall(body)
    word_count = len(words) or 1
    sentences = [s for s in SENTENCE_SPLIT_RE.split(body) if s.strip()]
    sentence_count = len(sentences) or 1
    avg_sentence_len = word_count / sentence_count
    second_person_pct = 100 * len(SECOND_PERSON_RE.findall(body)) / word_count
    question_pct = 100 * body.count("?") / sentence_count
    direct_address_score = second_person_pct + question_pct
    bold_lead_per_1000 = 1000 * len(BOLD_LEAD_RE.findall(body)) / word_count
    bq_chars = sum(len(m) for m in BLOCKQUOTE_LINE_RE.findall(body))
    blockquote_pct = 100 * bq_chars / max(len(body), 1)
    return {
        "register": "SPOKEN" if direct_address_score >= 2.0 else "WRITTEN",
        "word_count": len(words),
        "avg_sentence_len": avg_sentence_len,
        "direct_address_score": direct_address_score,
        "bold_lead_per_1000": bold_lead_per_1000,
        "blockquote_pct": blockquote_pct,
    }


def lerp(a, b, t):
    t = max(0.0, min(1.0, t))
    return a + (b - a) * t


def lerp_color(c1, c2, t):
    t = max(0.0, min(1.0, t))
    return tuple(round(c1[i] + (c2[i] - c1[i]) * t) for i in range(3))


def normalize(x, lo, hi):
    return 0.5 if hi - lo < 1e-9 else (x - lo) / (hi - lo)


def hex_to_rgb(h):
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def compute_visual_params(chapters, accent_rgb):
    """Normalizes each metric against this book's own range (excluding
    placeholder chapters) and turns the five resulting 0-1 scores into
    concrete CSS values -- literal numbers, no calc()/mix() relied on in
    essays.css, so every number in the PDF traces back to this function."""
    reals = [c for c in chapters if c["word_count"] > 0]
    if not reals:
        die("no chapter has any content to analyze")
    bounds = {
        key: (min(c[key] for c in reals), max(c[key] for c in reals))
        for key in ("word_count", "avg_sentence_len", "direct_address_score",
                    "bold_lead_per_1000")
    }
    apparatus_scores = {
        c["id"]: c["note_count"] * 1000 / c["word_count"] + c["blockquote_pct"]
        for c in reals
    }
    lo_ap, hi_ap = min(apparatus_scores.values()), max(apparatus_scores.values())

    for c in chapters:
        placeholder = c["word_count"] == 0
        if placeholder:
            da_t = sr_t = len_t = instr_t = appar_t = 0.5
        else:
            lo, hi = bounds["direct_address_score"]
            da_t = normalize(c["direct_address_score"], lo, hi)
            lo, hi = bounds["avg_sentence_len"]
            sr_t = normalize(c["avg_sentence_len"], lo, hi)
            lo, hi = bounds["word_count"]
            len_t = normalize(c["word_count"], lo, hi)
            lo, hi = bounds["bold_lead_per_1000"]
            instr_t = normalize(c["bold_lead_per_1000"], lo, hi)
            appar_t = normalize(apparatus_scores[c["id"]], lo_ap, hi_ap)

        template = "brockmann" if instr_t > appar_t else "manutius"
        label_color = lerp_color(BROWN_6, accent_rgb, instr_t)

        if template == "manutius":
            vis = {
                "leading": lerp(1.30, 1.14, sr_t),
                "indent_em": 1.25,
                "para_gap_em": 0.0,
                "rule_pt": lerp(3.0, 1.0, da_t),
                "h1_size_rem": 2.1 * lerp(1.18, 1.0, len_t),
                "outer_margin_in": lerp(0.55, 1.15, appar_t),
                "columns": 1,
            }
        else:
            leading = lerp(1.28, 1.18, sr_t)
            vis = {
                "leading": leading,
                "indent_em": 0.0,
                "para_gap_em": leading,   # a full line-return, not a sliver
                "rule_pt": 0.0,
                "h1_size_rem": 1.9 * lerp(1.12, 1.0, len_t),
                "outer_margin_in": 0.6,   # structural, not content-driven
                "columns": 2,
            }
        vis["template"] = template
        vis["label_color"] = "rgb(%d,%d,%d)" % label_color
        vis["label_border_pt"] = lerp(0.0, 3.0, instr_t)
        c["vis"] = vis


# ----------------------------------------------------------- cross-references

def load_themes(root):
    path = root / "themes.txt"
    if not path.is_file():
        return []
    lines = [l.strip() for l in path.read_text().splitlines()
             if l.strip() and not l.strip().startswith("#")]
    return sorted(set(lines), key=len, reverse=True)


def tag_recurrences(body, chapter_id, themes, first_seen):
    """The first time a phrase appears anywhere in the book it's left
    alone; every later chapter gets ONE marked recurrence, linked back to
    the chapter it started in."""
    for theme in themes:
        pattern = re.compile(r'\b' + re.escape(theme) + r'\b', re.I)
        key = theme.lower()
        if key not in first_seen:
            if pattern.search(body):
                first_seen[key] = chapter_id
            continue
        origin = first_seen[key]
        if origin == chapter_id:
            continue

        def link_once(m, origin=origin):
            return f"[{m.group(0)}](#{origin})"
        body = pattern.sub(link_once, body, count=1)
    return body


# --------------------------------------------------------------- footnotes

def group_footnotes(html_text, chapters):
    """pandoc collects every footnote in the whole document into one flat
    <ol> at the end, ids renumbered fn1, fn2... in document order,
    discarding whatever label the Markdown used. This splits that flat
    list back into one <ol> per chapter (by consuming chapters[i]'s
    note_count items at a time, in order) with a heading naming the
    chapter, continuing the numbering across groups via a CSS counter
    (WeasyPrint ignores the HTML `start` attribute on <ol>, confirmed)."""
    # pandoc 3 wraps the notes in <section id="footnotes">; older ones
    # used <aside>. Either way it becomes the <aside> built below.
    m = re.search(r'<(aside|section) id="footnotes"[^>]*>.*?<ol>(.*?)</ol>\s*</\1>',
                 html_text, re.S)
    if not m:
        return html_text
    lis = re.findall(r'<li id="fn\d+".*?</li>', m.group(2), re.S)
    if not lis:
        return html_text
    out = ['<h2 class="notes-heading">Notes</h2>']
    i = n = 0
    for c in chapters:
        count = c.get("note_count", 0)
        if not count:
            continue
        group, i = lis[i:i + count], i + count
        out.append(f'<h3 class="notes-chapter">{c["title"]}</h3>')
        out.append(f'<ol style="counter-reset: list-item {n}">')
        out.extend(group)
        out.append('</ol>')
        n += len(group)
    if i != len(lis):
        die(f"footnote grouping accounts for {i} notes but the document has "
            f"{len(lis)} -- a chapter's note_count drifted from pandoc's output")
    replacement = ('<aside id="footnotes" class="footnotes" role="doc-endnotes">'
                  + "".join(out) + '</aside>')
    return html_text[:m.start()] + replacement + html_text[m.end():]


# --------------------------------------------------------------- assembly

def section(tag_open, title_line, body):
    return f"{tag_open}\n\n{title_line}\n\n{body}\n\n</section>\n\n"


def load_chapters(root):
    themes = load_themes(root)
    first_seen = {}
    chapters = []
    for n, path in enumerate(ordered_chapters(root), 1):
        chapter_id = f"ch-{slugify(path.stem)}"
        meta, raw_body = frontmatter(path.read_text(encoding="utf-8"))
        body = strip_todo_block(raw_body)
        body = namespace_footnotes(body, chapter_id)
        title = meta.get("title", path.stem)
        part = meta.get("part", "")
        status = meta.get("status", "")
        body = re.sub(r'^\s*#\s+.*\n', '', body, count=1)   # regenerated below

        if status.startswith("canonical") or status == "empty":
            stats = {"register": "WRITTEN", "word_count": 0,
                     "avg_sentence_len": 0, "direct_address_score": 0,
                     "bold_lead_per_1000": 0, "blockquote_pct": 0}
            canonical = meta.get("canonical", "")
            body = (f"*This chapter's finished prose lives at `{canonical or 'a canonical source'}` "
                    f"and has not been folded into this build yet (status: {status}).*\n")
        else:
            stats = analyze(body)
            body = tag_recurrences(body, chapter_id, themes, first_seen)

        defined = set(re.findall(rf'^\[\^({re.escape(chapter_id)}-[\w-]+)\]:', body, re.M))
        referenced = set(re.findall(rf'\[\^({re.escape(chapter_id)}-[\w-]+)\](?!:)', body))
        note_count = len(defined & referenced)

        chapters.append({"id": chapter_id, "num": n, "title": title, "part": part,
                         "status": status, "body": body, "note_count": note_count,
                         **stats})
    return chapters


def assembled_markdown(cfg, chapters, date=""):
    out = ['<section class="titlepage">\n\n',
          f"# {cfg['title']} {{.book-title}}\n\n",
          f"*{cfg['author']}*\n\n" if cfg["author"] else "",
          f'<p class="edition">{date}</p>\n\n' if date else "",
          "</section>\n\n",
          '<nav class="toc">\n\n', "## Contents {.toc-heading}\n\n"]
    prev_part = None
    for c in chapters:
        if c["part"] != prev_part:
            out.append(f'<p class="toc-part">{c["part"]}</p>\n\n')
            prev_part = c["part"]
        out.append(f'- [{c["title"]}](#{c["id"]})\n')
    out.append("\n</nav>\n\n")

    prev_part = None
    for c in chapters:
        if c["part"] != prev_part:
            out.append(section(f'<section class="part-divider" data-part="{c["part"]}">',
                               f'# {c["part"]} {{.part-title}}', ""))
            prev_part = c["part"]
        v = c["vis"]
        kicker = f'<p class="kicker">{c["part"]} &middot; Chapter {c["num"]}</p>\n\n'
        heading = f'# {c["title"]} {{#{c["id"]} data-index="{c["num"]}"}}'
        style = (f'--leading:{v["leading"]:.3f}; --indent:{v["indent_em"]}em; '
                f'--para-gap:{v["para_gap_em"]:.3f}em; --rule-weight:{v["rule_pt"]:.2f}pt; '
                f'--h1-size:{v["h1_size_rem"]:.3f}rem; --label-color:{v["label_color"]}; '
                f'--label-border:{v["label_border_pt"]:.2f}pt;')
        out.append(section(
            f'<section class="chapter" data-template="{v["template"]}" '
            f'data-register="{c["register"]}" data-index="{c["num"]}" style="{style}">',
            kicker + heading, c["body"]))
    return "".join(out)


# ------------------------------------------------------------------- CSS

def essays_page_css(cfg, chapters):
    """@page rules this kind can't get from book.py's shared page_css():
    two independent running-head strings (chapter title, register tag) in
    place of one head token, and apparatus density's per-chapter outer
    margin via one named @page per chapter (margins are a page-box
    property, unreachable from an element's own inline style)."""
    p, t = cfg["page"], cfg["type"]
    font_text, font_alt, font_mono = alias(t["text"]), alias(t["text_alt"]), alias(t["mono"])
    folio_l, folio_r, folio_style = margin_box({**cfg["folio"], "font": t["mono"]})
    css = [f"""
:root {{
  --ink: {cfg['essays']['ink']}; --accent: {cfg['essays']['accent']};
  --brown-6: #585451;
  --font-text: '{font_text}'; --font-text-alt: '{font_alt}'; --font-mono: '{font_mono}';
}}
@page {{ size: {p['width']} {p['height']}; }}
@page :left {{
  margin: {p['top']} {p['inside']} {p['bottom']} {p['outside']};
  @top-right {{ content: string(registertag); font-family: var(--font-mono);
    font-size: 6.5pt; letter-spacing: 0.08em; text-transform: uppercase; color: var(--brown-6); }}
  @top-left {{ content: string(chaptertitle); font-family: var(--font-mono);
    font-size: 7.5pt; color: var(--brown-6); }}
  {folio_l} {{ content: counter(page); {folio_style} }}
}}
@page :right {{
  margin: {p['top']} {p['outside']} {p['bottom']} {p['inside']};
  @top-right {{ content: string(registertag); font-family: var(--font-mono);
    font-size: 6.5pt; letter-spacing: 0.08em; text-transform: uppercase; color: var(--brown-6); }}
  @top-left {{ content: string(chaptertitle); font-family: var(--font-mono);
    font-size: 7.5pt; color: var(--brown-6); }}
  {folio_r} {{ content: counter(page); {folio_style} }}
}}
@page :first {{ @top-left {{ content: none; }} @top-right {{ content: none; }} }}
section.titlepage, nav.toc, section.part-divider {{ page: quiet; }}
@page quiet {{ @top-left {{ content: none; }} @top-right {{ content: none; }} }}
"""]
    for c in chapters:
        outer = c["vis"]["outer_margin_in"]
        css.append(f"""
@page ch-page-{c['num']} {{}}
@page ch-page-{c['num']}:right {{ margin-right: {outer:.3f}in; }}
@page ch-page-{c['num']}:left  {{ margin-left: {outer:.3f}in; }}
section.chapter[data-index="{c['num']}"] {{ page: ch-page-{c['num']}; }}
""")
    return "".join(css)


# ----------------------------------------------------------------- build

def build(root, cfg, snap=None, quiet=False):
    chapters = load_chapters(root)
    date, commit = edition(cfg)
    for c in chapters:
        c["body"] = fill(c["body"], date, commit)
    compute_visual_params(chapters, hex_to_rgb(cfg["essays"]["accent"]))

    if not quiet:
        print(f"{'chapter':<32} {'template':<10} words  avg-sent  da-score  "
              "instr/1k  leading  h1-rem")
        for c in chapters:
            v = c["vis"]
            print(f"{c['id']:<32} {v['template']:<10} {c['word_count']:<6} "
                  f"{c['avg_sentence_len']:<9.1f} {c['direct_address_score']:<9.2f} "
                  f"{c['bold_lead_per_1000']:<9.2f} {v['leading']:<8.3f} {v['h1_size_rem']:.3f}")

    smart = True
    markdown_text = assembled_markdown(cfg, chapters, date)
    body = pandoc(markdown_text, smart, "+pipe_tables+hard_line_breaks+autolink_bare_uris")
    body = group_footnotes(body, chapters)

    faces = all_faces([cfg["type"]["text"], cfg["type"]["text_alt"], cfg["type"]["mono"]],
                      cfg["type"]["fonts_dir"])
    head_css = essays_page_css(cfg, chapters)
    page_html = document(cfg, body, faces, root, "essays.css", head_css)

    from book import render
    doc = render(page_html, root)
    out = root / "build"
    out.mkdir(exist_ok=True)
    (out / "essays.html").write_text(page_html)
    pdf = out / (f"{cfg['slug']}-{date}.pdf" if date else f"{cfg['slug']}.pdf")
    doc.write_pdf(pdf)

    stamp = stamp_now()
    t = cfg["type"]
    spec = f'{cfg["page"]["width"]} x {cfg["page"]["height"]} - {t["text"]}/{t["text_alt"]} {t["size"]}'
    write_preview(cfg, out, rasterize(pdf, out / "pages", dpi=72), stamp, spec)

    page_of = page_of_anchors(doc)
    brockmann = sum(1 for c in chapters if c["vis"]["template"] == "brockmann")
    if not quiet:
        if date:
            print(f"   edition {date}" + (f", source commit {commit}" if commit else ""))
        print(f"-> {pdf}  ({len(doc.pages)} pages, {brockmann} brockmann / "
              f"{len(chapters) - brockmann} manutius)")
        print(f"-> {out / 'preview.html'}")
    if snap is not None:
        snapshot(root, (pdf,), stamp, snap)
    return cfg


def sources(root):
    return [root / "book.toml", root / "chapters" / "order.txt", root / "style.css",
            root / "themes.txt", *ordered_chapters(root)]
