# Fonts used by the certificate PDF (`events/pdf.py`)

| File | Family and style | Licence |
|---|---|---|
| `Geist-Regular.ttf` | Geist 400 | SIL Open Font License 1.1 (`OFL-Geist.txt`) |
| `Geist-SemiBold.ttf` | Geist 600 | SIL OFL 1.1 |
| `PlayfairDisplay-MediumItalic.ttf` | Playfair Display italic 500 | SIL OFL 1.1 (`OFL-PlayfairDisplay.txt`) |

The OFL allows bundling, embedding in documents and redistribution, provided the licence text travels with the fonts (it does, here) and the fonts are not sold on their own.

**Provenance.** Converted from the `@fontsource/geist` and `@fontsource/playfair-display` WOFF files already in `node_modules` (same files the web pages use): WOFF to TTF with `fontTools` (`flavor = None`), and the `latin` and `latin-ext` subsets merged with `fontTools.merge` so Latin, Latin Extended and Vietnamese-adjacent letters share one file. No glyph was edited. Re-create with `pip install fonttools` and a short script; fontTools is a one-off tool, not a runtime dependency.

**Glyph coverage and fallback.** About 390 to 400 glyphs: Basic Latin, Latin-1, Latin Extended-A/B subset, common punctuation. Cyrillic, Greek, Arabic, Hebrew, CJK and emoji are not in these files. ReportLab does no text shaping, so for the certificate name the code (1) normalises to NFC, (2) removes control and bidi/format characters, (3) drops any character the font has no glyph for (emoji, unsupported scripts, stray combining marks), (4) caps the length, and (5) shrinks the font size to fit the width and finally truncates with "...". If fewer than two letters survive, the Student ID is printed instead of the name, so the certificate is never blank or garbled. Right-to-left names are not shaped (their letters are not in the font, so they fall under rule 5's fallback).

**Reserved Font Name caveat (Playfair Display).** Its OFL declares the Reserved Font Name "Playfair Display". Merging the two subsets and converting the format is a modification, so a modified copy should not be redistributed as a standalone font under that name. Here the TTF is only read by the server and embedded (as a subset) in generated PDFs, which the OFL permits, but `static/fonts/` is also reachable by `collectstatic`. If the society wants to be strict: move the three TTFs out of `static/` (set `CERT_FONT_DIR`) or replace the Playfair file with the unmodified upstream Google Fonts file. Not a legal opinion.
