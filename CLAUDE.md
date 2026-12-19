# Miga website

Static site for https://miga.calamares.org (GitHub Pages, `CNAME`), in Spanish (`/`) and English
(`/en/`). A short home page plus one page per section (`PAGES` in `tools/build.py`: features,
health, assistant, family/sync, packs, FAQ), each with breadcrumb, previous/next links and the
download block (`#descargar` / `#download`). Anchors of the old one-page site (`#salud`...) are
sent to their page by `assets/main.js` (`LEGACY_ANCHORS`). Recipe pages: see "Recipe pages" below.

## Conventions

- Commits, pull requests, code comments and technical docs are written in **English**. Site texts
  stay in Spanish and English.
- Do not edit the generated HTML by hand: change `tools/build.py` (texts of both languages live
  there) or `content/*.md`, then run `python3 tools/build.py` (needs the `markdown` package) and
  commit the regenerated pages together with the source change.
- The site must not link to the `calamares00/miga-app` repository or offer APK downloads: the app
  is installed from Google Play (`PLAY_URL` in `tools/build.py`). `calamares00/miga-server` and
  `calamares00/miga-packs` are linked.
- `content/privacy-es.md` and `content/privacy-en.md` are the privacy policy linked from Google
  Play. Keep them identical to `PRIVACY.md` and `app/src/main/assets/docs/privacy-*.md` in
  `calamares00/miga-app`.
- `assets/img/screens/{es,en}/*.webp` are real screenshots of the app: `StoreShotsEsTest` and
  `StoreShotsEnTest` in `calamares00/miga-app` install recipe packs from miga-packs and drive the
  app's interface; `tools/screens.py` turns their PNGs into these WebP files (see its docstring).
  `assets/img/og.png`, the preview when the site is shared, is drawn from them by `tools/og.mjs`
  (Playwright).

## Recipe pack catalogue

`packs/catalog.json` is the app's default catalogue. It is the `catalog.json` built in
`calamares00/miga-packs`, with `downloadUrl` and `coverImageUrl` made absolute
(`https://raw.githubusercontent.com/calamares00/miga-packs/main/...`). Update it whenever a pack
is added or its version changes there, and copy its `cover.jpg` to `assets/img/packs/<id>.jpg`
(the build fails without it).

## Recipe pages

`tools/recipes.py` (called by `tools/build.py`) writes one page per recipe of the packs in
`packs/catalog.json`, read from a checkout of `calamares00/miga-packs`: `recetas/<slug>/` for
Spanish packs, `en/recipes/<slug>/` for English ones, plus an index per language (`recetas/`,
`en/recipes/`) grouped by series and pack. The checkout is `../miga-packs` by default; use
`python3 tools/build.py --packs PATH` (or `$MIGA_PACKS`) for another one, and pull it first so the
pages match the catalogue (the build fails if a catalogue pack is missing there). Needs `pyyaml`
and `pillow` as well as `markdown`.

- Recipes are only taken from miga-packs (Miga's own, CC BY 4.0). Never add recipes from other
  sites or books.
- Each page has schema.org `Recipe` and `BreadcrumbList` JSON-LD (checked at build time by
  `check_recipe_data`), hreflang to the other language when the two recipes of a family match
  (same position in both packs, same photo, nutrition, servings, times and difficulty), and a
  "Save this recipe in Miga" block linking to Google Play with
  `referrer=utm_source=web&utm_medium=recipe&utm_campaign=<slug>`.
- The slug comes from the recipe name (renaming a recipe in miga-packs changes its URL); pages of
  recipes that no longer exist are deleted by the build.
- Photos become 640x480 WebP files in `assets/img/recipes/<topic>/<dish>-<hash>.webp`, shared by
  both languages, with the author and licence under the photo (required for CC BY / BY-SA). They
  are only converted when missing; unused ones are deleted.
- After updating `packs/catalog.json`, rebuild so the recipe pages and `sitemap.xml` follow.

## OpenRouter return page

`openrouter/index.html` is hand-written (not built by `tools/build.py`): the `callback_url` of the
app's "Connect with OpenRouter" (OAuth PKCE). It hands `?code=` to the app (`miga://openrouter`)
and shows it to paste by hand. Keep it out of the sitemap.

## Google Search Console

`googleed2ce576c1a50c3a.html` at the root verifies the site in Google Search Console. Keep it
(verification is lost without it) and out of the sitemap.
