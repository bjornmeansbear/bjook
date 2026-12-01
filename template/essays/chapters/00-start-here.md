---
title: Start Here
part: Introduction
status: drafting
---

# Start Here

Replace this with your first chapter. Frontmatter above (`title`, `part`,
`status`) sets the chapter's heading and where it sits in the table of
contents — `part` groups chapters into sections; a divider page prints
whenever it changes between consecutive chapters.

Everything else about how this page looks is computed from the prose you
write here, not set by hand: whether this chapter reads as a flowing essay
or something more instructional, how tight the leading runs, how wide the
margin sits. Write a few paragraphs, run `bjook build`, and the report
printed to the terminal shows the numbers it computed and why.

Footnotes work the normal Markdown way.[^example] So do blockquotes:

> A quoted passage gets a left rule and no first-line indent.

`themes.txt` in this book's root (optional) lists phrases that recur
across chapters — the first chapter to use one is left alone, and every
later chapter gets a link back to it with a real, computed page number.

[^example]: Footnote text goes here. Numbering stays correct across the
    whole book even though every chapter file uses its own short labels.
