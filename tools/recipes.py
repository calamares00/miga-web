"""Recipe pages: one page per recipe of the official packs, built from a checkout of miga-packs.

Spanish packs give /recetas/<slug>/ and English packs /en/recipes/<slug>/, plus an index per
language (/recetas/, /en/recipes/) grouped by series and pack. Each page carries schema.org Recipe
and BreadcrumbList data so search engines can show it as a recipe result, and links to Google Play
with a campaign per recipe. The Spanish and English versions of a recipe are linked with hreflang
when they can be matched reliably (see match_recipes).

Recipe photos (photos/<topic>/<dish>.jpg in miga-packs, shared by both languages) are copied as
small WebP files to assets/img/recipes/<topic>/<dish>-<hash>.webp; the hash changes with the photo
or the conversion settings, so browsers never keep an old copy. Pages and images of recipes that no
longer exist are deleted.

Only packs listed in packs/catalog.json (the catalogue the app reads) get pages: the pages tell
people to install the pack from the app.

Called by tools/build.py (python3 tools/build.py --packs ../miga-packs); needs PyYAML and Pillow.
"""
import hashlib
import io
import json
import re
import shutil
import unicodedata
from html import escape
from pathlib import Path

import yaml
from PIL import Image

PHOTO_SIZE = (640, 480)
PHOTO_QUALITY = 62
# Changing the conversion changes every file name, so cached copies are replaced.
PHOTO_VERSION = f"{PHOTO_SIZE[0]}x{PHOTO_SIZE[1]}q{PHOTO_QUALITY}"
RELATED = 6  # other recipes of the same pack linked at the end of a page

TEXT = {
    "es": {
        "index_name": "Recetas",
        "index_title": "Recetas de cocina · Miga",
        "index_h1": "Recetas de los packs de Miga",
        "index_chip": "Recetas",
        "index_lead": "{count} recetas probadas de cocina española, latinoamericana y del mundo, de cada día, para la Thermomix, la freidora de aire y más. Todas están en los packs de recetas de Miga: instala el que quieras desde la app y tenlas siempre en tu móvil, también sin conexión.",
        "index_description": "{count} recetas con ingredientes, pasos, tiempos e información nutricional: cocina española, latinoamericana y del mundo, Thermomix, freidora de aire y más.",
        "index_pack": "Pack «{name}» · {count} recetas",
        "index_jump": "Series de packs",
        "save_title": "Guarda esta receta en Miga",
        "save_text": "Está en el pack «{pack}». Instala Miga, ve a Ajustes › Packs de recetas e instala el pack: tendrás esta receta y {others} más en tu móvil, con modo cocina paso a paso, temporizadores y su lista de la compra.",
        "save_button": "Descargar Miga en Google Play",
        "save_small": "Gratis, sin cuentas ni anuncios. Android 8.0 o superior.",
        "prep": "Preparación", "cook": "Cocción", "total": "Total",
        "servings": "{n} raciones", "serving": "1 ración",
        "difficulty": {"EASY": "Fácil", "MEDIUM": "Dificultad media", "HARD": "Difícil"},
        "origin": "Origen",
        "ingredients": "Ingredientes", "steps": "Preparación", "notes": "Notas",
        "utensils": "Utensilios",
        "optional": "opcional",
        "nutrition": "Salud y nutrición",
        "per_serving": "Por ración",
        "kcal": "kcal", "protein": "proteína", "carbs": "hidratos", "fat": "grasa",
        "nutrition_note": "Orientativo, calculado a partir de los ingredientes.",
        "photo": "Foto", "public_domain": "dominio público",
        "more_from": "Más recetas del pack «{pack}»",
        "all_recipes": "Ver todas las recetas",
        "description": "Receta de {name}: {facts}.",
        "license": "Receta del pack «{pack}» de Miga, publicada bajo CC BY 4.0.",
        "minutes": "{m} min", "hours": "{h} h", "hours_minutes": "{h} h {m} min",
        "campaign_index": "recetas",
    },
    "en": {
        "index_name": "Recipes",
        "index_title": "Recipes · Miga",
        "index_h1": "Recipes from Miga's packs",
        "index_chip": "Recipes",
        "index_lead": "{count} tried-and-tested recipes from Spain, Latin America and around the world, everyday cooking, Thermomix, air fryer and more. They all come from Miga's recipe packs: install the ones you like from the app and keep them on your phone, even offline.",
        "index_description": "{count} recipes with ingredients, steps, times and nutrition: Spanish, Latin American and world cooking, Thermomix, air fryer and more.",
        "index_pack": "“{name}” pack · {count} recipes",
        "index_jump": "Pack series",
        "save_title": "Save this recipe in Miga",
        "save_text": "It's in the “{pack}” pack. Install Miga, go to Settings › Recipe packs and install the pack: you'll have this recipe and {others} more on your phone, with step-by-step cooking mode, timers and its shopping list.",
        "save_button": "Get Miga on Google Play",
        "save_small": "Free, no accounts or ads. Android 8.0 or later.",
        "prep": "Prep", "cook": "Cook", "total": "Total",
        "servings": "{n} servings", "serving": "1 serving",
        "difficulty": {"EASY": "Easy", "MEDIUM": "Medium difficulty", "HARD": "Hard"},
        "origin": "Origin",
        "ingredients": "Ingredients", "steps": "Method", "notes": "Notes",
        "utensils": "Equipment",
        "optional": "optional",
        "nutrition": "Health and nutrition",
        "per_serving": "Per serving",
        "kcal": "kcal", "protein": "protein", "carbs": "carbs", "fat": "fat",
        "nutrition_note": "A guide, worked out from the ingredients.",
        "photo": "Photo", "public_domain": "public domain",
        "more_from": "More recipes from the “{pack}” pack",
        "all_recipes": "See all recipes",
        "description": "{name} recipe: {facts}.",
        "license": "Recipe from Miga's “{pack}” pack, published under CC BY 4.0.",
        "minutes": "{m} min", "hours": "{h} hr", "hours_minutes": "{h} hr {m} min",
        "campaign_index": "recipes",
    },
}

# Units written without "of" in English ("200 g flour", but "2 cloves of garlic").
EN_SYMBOLS = {"g", "kg", "ml", "l", "cm", "tbsp", "tsp"}
EN_PLURALS = {"leaf": "leaves", "pinch": "pinches", "bunch": "bunches"}
SYMBOLS = {"g", "kg", "ml", "l", "cm", "tbsp", "tsp"}
FRACTIONS = {0.25: "¼", 0.5: "½", 0.75: "¾"}
HEALTH_COLOURS = {"GREEN": "green", "YELLOW": "yellow", "RED": "red"}
CC_LICENSE = re.compile(r"^CC (BY(?:-SA)?) (\d\.\d)$")
DURATION = re.compile(r"^PT(?:\d+H)?(?:\d+M)?$")


def slug(text):
    plain = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "-", plain.lower()).strip("-")


def fail(message):
    raise SystemExit(f"recipes: {message}")


# ---------------------------------------------------------------------------------------------
# Data
# ---------------------------------------------------------------------------------------------

def load_packs(packs_dir, catalog_ids):
    """The packs of the checkout that the app's catalogue offers, in the catalogue's order."""
    found = {}
    for path in sorted((packs_dir / "packs").glob("*/pack.yaml")):
        pack = yaml.safe_load(path.read_text(encoding="utf-8"))
        found[pack["id"]] = pack
    missing = [i for i in catalog_ids if i not in found]
    if missing:
        fail(f"packs in packs/catalog.json but not in {packs_dir}: {', '.join(missing)} (is the checkout up to date?)")
    skipped = sorted(set(found) - set(catalog_ids))
    for pack_id in skipped:
        print(f"recipes: skipping {pack_id}, not in packs/catalog.json")
    return [found[i] for i in catalog_ids], skipped


def load_credits(packs_dir):
    credits = {}
    for path in sorted((packs_dir / "photos").glob("*/credits.yaml")):
        for name, credit in (yaml.safe_load(path.read_text(encoding="utf-8")) or {}).items():
            credits[f"{path.parent.name}/{name}"] = credit
    return credits


def match_recipes(packs):
    """Pairs the Spanish and English version of each recipe: {(pack id, index): (other pack id, index)}.

    Both packs of a family list the same recipes in the same order (miga-packs' convention). A pair
    is only trusted when the two recipes also share photo, nutrition, servings and times; anything
    else gets no hreflang rather than a wrong one."""
    families = {}
    for pack in packs:
        families.setdefault(pack["family"], {})[pack["language"]] = pack
    pairs = {}
    for pair in families.values():
        if set(pair) != {"es", "en"} or len(pair["es"]["recipes"]) != len(pair["en"]["recipes"]):
            continue
        for i, (a, b) in enumerate(zip(pair["es"]["recipes"], pair["en"]["recipes"])):
            same = all(a.get(k) == b.get(k) for k in ("photo", "nutrition", "servings", "prep", "cook", "difficulty"))
            if same:
                pairs[(pair["es"]["id"], i)] = (pair["en"]["id"], i)
                pairs[(pair["en"]["id"], i)] = (pair["es"]["id"], i)
    return pairs


def assign_slugs(packs):
    """URL slug of every recipe, unique per language: its name, or name and pack on a clash."""
    slugs, taken = {}, {}
    for pack in packs:
        for i, raw in enumerate(pack["recipes"]):
            s = slug(raw["name"])
            key = (pack["language"], s)
            if key in taken:
                s = f"{s}-{pack['id']}"
            taken[(pack["language"], s)] = True
            slugs[(pack["id"], i)] = s
    return slugs


# ---------------------------------------------------------------------------------------------
# Formatting
# ---------------------------------------------------------------------------------------------

def number(value, lang):
    whole, part = int(value), round(value - int(value), 2)
    if part in FRACTIONS:
        return f"{whole} {FRACTIONS[part]}" if whole else FRACTIONS[part]
    text = f"{value:g}"
    return text.replace(".", ",") if lang == "es" else text


def plural_unit(unit, lang):
    if unit in SYMBOLS:
        return unit
    if lang == "en":
        return EN_PLURALS.get(unit, unit + "s")
    if unit.endswith("ón"):
        return unit[:-2] + "ones"
    if unit[-1] in "aeiouáéó":
        return unit + "s"
    return unit + "es"


def ingredient_text(item, lang):
    name, quantity, unit = item[0], item[1], item[2]
    optional = len(item) == 4
    name = str(name)
    if quantity is None:
        text = name
        if unit:
            text = f"{unit} {'de ' if lang == 'es' else 'of '}{name}"
    else:
        amount = number(quantity, lang)
        if unit:
            u = plural_unit(unit, lang) if quantity > 1 else unit
            if lang == "es":
                text = f"{amount} {u} de {name}"
            elif unit in EN_SYMBOLS:
                text = f"{amount} {u} {name}"
            else:
                text = f"{amount} {u} of {name}"
        else:
            text = f"{amount} {name}"
    if optional:
        text += f" ({TEXT[lang]['optional']})"
    return text


def duration_text(minutes, lang):
    t = TEXT[lang]
    h, m = divmod(int(minutes), 60)
    if not h:
        return t["minutes"].format(m=m)
    return t["hours"].format(h=h) if not m else t["hours_minutes"].format(h=h, m=m)


def iso_duration(minutes):
    h, m = divmod(int(minutes), 60)
    return "PT" + (f"{h}H" if h else "") + (f"{m}M" if m or not h else "")


def step_groups(steps):
    if all(isinstance(s, str) for s in steps):
        return [(None, steps)]
    return [(g.get("group"), g["items"]) for g in steps]


def first_sentence(text, limit=150):
    text = " ".join(str(text).split())
    match = re.match(r"(.+?[.!?])(\s|$)", text)
    sentence = match.group(1) if match else text
    return sentence if len(sentence) <= limit else sentence[: limit - 1].rsplit(" ", 1)[0] + "…"


def license_link(name):
    match = CC_LICENSE.match(name or "")
    if match:
        return f"https://creativecommons.org/licenses/{match.group(1).lower()}/{match.group(2)}/"
    if name == "CC0 1.0":
        return "https://creativecommons.org/publicdomain/zero/1.0/"
    return None


# ---------------------------------------------------------------------------------------------
# Photos
# ---------------------------------------------------------------------------------------------

def photo_webp(site, packs_dir, name, written):
    """Converts photos/<name> to a WebP in assets/img/recipes/ (once) and returns its path from assets/img/."""
    if name in written:
        return written[name]
    source = packs_dir / "photos" / name
    if not source.is_file():
        fail(f"missing photo {source}")
    data = source.read_bytes()
    digest = hashlib.sha256(data + PHOTO_VERSION.encode()).hexdigest()[:10]
    topic, file = name.split("/", 1)
    relative = f"recipes/{topic}/{Path(file).stem}-{digest}.webp"
    target = site.ROOT / "assets" / "img" / relative
    if not target.exists():
        target.parent.mkdir(parents=True, exist_ok=True)
        image = Image.open(io.BytesIO(data)).convert("RGB")
        # Photos are 4:3 already; crop the centre in case one is not.
        w, h = image.size
        if w * 3 != h * 4:
            cw, ch = (w, w * 3 // 4) if w * 3 < h * 4 else (h * 4 // 3, h)
            image = image.crop(((w - cw) // 2, (h - ch) // 2, (w - cw) // 2 + cw, (h - ch) // 2 + ch))
        image = image.resize(PHOTO_SIZE, Image.LANCZOS)
        buffer = io.BytesIO()
        image.save(buffer, "WEBP", quality=PHOTO_QUALITY, method=6)
        target.write_bytes(buffer.getvalue())
    written[name] = relative
    return relative


# ---------------------------------------------------------------------------------------------
# Structured data
# ---------------------------------------------------------------------------------------------

def check_recipe_data(data, where):
    """Structural check of the Recipe JSON-LD against Google's recipe rich result requirements."""
    problems = []
    if data.get("@context") != "https://schema.org" or data.get("@type") != "Recipe":
        problems.append("@context/@type")
    for key in ("name", "description", "recipeIngredient", "recipeInstructions", "author", "inLanguage", "url"):
        if not data.get(key):
            problems.append(f"missing {key}")
    for key in ("prepTime", "cookTime", "totalTime"):
        if key in data and not DURATION.match(data[key]):
            problems.append(f"bad {key} {data[key]}")
    if not all(isinstance(i, str) and i.strip() for i in data.get("recipeIngredient", [])):
        problems.append("empty ingredient")

    def steps_ok(items):
        for item in items:
            if item.get("@type") == "HowToSection":
                if not item.get("name") or not steps_ok(item.get("itemListElement", [])):
                    return False
            elif item.get("@type") != "HowToStep" or not str(item.get("text", "")).strip():
                return False
        return bool(items)
    if not steps_ok(data.get("recipeInstructions", [])):
        problems.append("recipeInstructions must be HowToStep/HowToSection with text")
    for image in data.get("image", []):
        if image.get("@type") != "ImageObject" or not image.get("url", "").startswith("https://") \
                or image.get("width", 0) * image.get("height", 0) < 50000:
            problems.append("image")
    if data.get("author", {}).get("@type") != "Organization":
        problems.append("author")
    json.loads(json.dumps(data))
    if problems:
        fail(f"{where}: invalid Recipe data: {', '.join(problems)}")


def ld(data):
    # "</" inside a string would close the script element.
    return f'<script type="application/ld+json">{json.dumps(data, ensure_ascii=False).replace("</", "<\\/")}</script>\n'


# ---------------------------------------------------------------------------------------------
# Pages
# ---------------------------------------------------------------------------------------------

def play_url(site, campaign):
    return f"{site.PLAY_URL}&referrer=utm_source%3Dweb%26utm_medium%3Drecipe%26utm_campaign%3D{campaign}"


class Recipe:
    def __init__(self, pack, index, raw, slug_, lang):
        self.pack, self.index, self.raw, self.slug, self.lang = pack, index, raw, slug_, lang
        self.prefix = "recetas/" if lang == "es" else "recipes/"
        self.path = f"{self.prefix}{slug_}/"


def recipe_page(site, recipe, others, other_path, photo, credit, pack_size):
    t, rt, raw, pack = (site.ES if recipe.lang == "es" else site.EN), TEXT[recipe.lang], recipe.raw, recipe.pack
    lang = recipe.lang
    alternates = {lang: recipe.path}
    if other_path:
        alternates["en" if lang == "es" else "es"] = other_path
    pg = site.Page(t, "recipes", path=recipe.path, alternates=alternates)
    pg.play_url = play_url(site, recipe.slug)
    url = site.page_url(lang, recipe.path)
    index_url = site.page_url(lang, site.PAGES["recipes"][lang])
    name = raw["name"]
    defaults = pack.get("defaults", {})
    cuisine = defaults.get("origin")
    origin = raw.get("origin")
    origin_text = f"{origin}, {cuisine}" if origin and cuisine and origin != cuisine else (origin or cuisine)
    prep, cook = raw.get("prep") or 0, raw.get("cook") or 0
    servings = raw.get("servings", 4)
    kcal, protein, carbs, fat = raw["nutrition"]
    ingredients = [(g.get("group"), [ingredient_text(i, lang) for i in g["items"]]) for g in raw["ingredients"]]
    steps = step_groups(raw["steps"])

    facts = []
    if prep:
        facts.append((rt["prep"], duration_text(prep, lang)))
    if cook:
        facts.append((rt["cook"], duration_text(cook, lang)))
    if prep or cook:
        facts.append((rt["total"], duration_text(prep + cook, lang)))
    summary = [raw["category"].lower(), rt["servings"].format(n=servings)]
    if prep or cook:
        summary.append(duration_text(prep + cook, lang))
    if origin_text:
        summary.append(origin_text)
    description = rt["description"].format(name=name, facts=", ".join(summary))
    if raw.get("notes"):
        description += " " + first_sentence(raw["notes"])
    else:
        description += " " + first_sentence(raw["health"][1])

    image_url = f"{site.SITE_URL}assets/img/{photo}" if photo else None
    data = {
        "@context": "https://schema.org",
        "@type": "Recipe",
        "name": name,
        "description": description,
        "url": url,
        "inLanguage": lang,
        "author": {"@type": "Organization", "name": "Miga", "url": site.page_url(lang, "")},
        "publisher": {"@type": "Organization", "name": "Miga", "url": site.page_url(lang, "")},
        "datePublished": str(pack.get("updated", "2026-01-01")),
        "license": "https://creativecommons.org/licenses/by/4.0/",
        "recipeCategory": raw["category"],
        "recipeYield": [str(servings), rt["servings"].format(n=servings)],
        "keywords": ", ".join(dict.fromkeys([*raw.get("tags", []), raw["category"].lower(), *(x for x in (origin, cuisine) if x)])),
        "recipeIngredient": [item for _, items in ingredients for item in items],
        "nutrition": {
            "@type": "NutritionInformation", "servingSize": rt["serving"],
            "calories": f"{kcal} kcal", "proteinContent": f"{protein:g} g",
            "carbohydrateContent": f"{carbs:g} g", "fatContent": f"{fat:g} g",
        },
    }
    if image_url:
        image = {"@type": "ImageObject", "url": image_url, "width": PHOTO_SIZE[0], "height": PHOTO_SIZE[1]}
        if credit:
            image["creditText"] = credit["author"]
            if license_link(credit.get("license")):
                image["license"] = license_link(credit["license"])
            image["acquireLicensePage"] = credit["source"]
        data["image"] = [image]
    if cuisine:
        data["recipeCuisine"] = cuisine
    if prep:
        data["prepTime"] = iso_duration(prep)
    if cook:
        data["cookTime"] = iso_duration(cook)
    if prep or cook:
        data["totalTime"] = iso_duration(prep + cook)
    n = 0
    instructions = []
    for group, items in steps:
        how = []
        for text in items:
            n += 1
            how.append({"@type": "HowToStep", "text": " ".join(str(text).split()), "url": f"{url}#{'paso' if lang == 'es' else 'step'}-{n}"})
        if group:
            instructions.append({"@type": "HowToSection", "name": group, "itemListElement": how})
        else:
            instructions.extend(how)
    data["recipeInstructions"] = instructions
    check_recipe_data(data, f"{pack['id']} / {name}")

    pack_anchor = f"{pg.link('recipes')}#{pack['id']}"
    crumbs = {
        "@context": "https://schema.org",
        "@type": "BreadcrumbList",
        "itemListElement": [
            {"@type": "ListItem", "position": 1, "name": "Miga", "item": site.page_url(lang, "")},
            {"@type": "ListItem", "position": 2, "name": rt["index_name"], "item": index_url},
            {"@type": "ListItem", "position": 3, "name": name, "item": url},
        ],
    }
    title = f"{name} · {rt['index_name']} · Miga" if len(name) < 40 else f"{name} · Miga"
    out = [site.head(pg, title, description, ld(data) + ld(crumbs), image=image_url, og_type="article"), site.nav(pg), '<main id="main">']

    chips = "".join(f'<span class="chip outline">{site.icon("timer")}<b>{escape(k)}</b>&nbsp;{escape(v)}</span>' for k, v in facts)
    chips += f'<span class="chip outline">{site.icon("users")}{escape(rt["servings"].format(n=servings))}</span>'
    chips += f'<span class="chip outline">{site.icon("utensils")}{escape(rt["difficulty"][raw.get("difficulty", "MEDIUM")])}</span>'
    if origin_text:
        chips += f'<span class="chip outline">{site.icon("globe")}{escape(origin_text)}</span>'
    lead = first_sentence(raw["notes"], 260) if raw.get("notes") else ""
    out.append(f"""<section class="page-hero recipe-hero">
  <div class="wrap">
    <nav class="crumbs" aria-label="{escape(t['breadcrumb'])}"><ol><li><a href="{pg.link('home')}">{escape(t['home_label'])}</a></li><li><a href="{pg.link('recipes')}">{escape(rt['index_name'])}</a></li><li><a href="{pack_anchor}">{escape(pack['name'])}</a></li><li><span aria-current="page">{escape(name)}</span></li></ol></nav>
    <span class="chip primary">{escape(raw['category'])}</span>
    <h1>{escape(name)}</h1>
    {f'<p class="lead">{escape(lead)}</p>' if lead else ''}
    <div class="recipe-facts">{chips}</div>
  </div>
</section>
""")

    if photo:
        license_name = credit.get("license", "")
        link = license_link(license_name)
        lic = f'<a href="{link}" rel="license noopener">{escape(license_name)}</a>' if link else escape(rt["public_domain"] if license_name == "Public domain" else license_name)
        figure = f"""<figure class="recipe-photo">
      <img src="{pg.img}{photo}" alt="{escape(name)}" width="{PHOTO_SIZE[0]}" height="{PHOTO_SIZE[1]}" loading="lazy" decoding="async">
      <figcaption>{escape(rt['photo'])}: <a href="{escape(credit['source'])}" rel="noopener">{escape(credit['author'])}</a> · {lic}</figcaption>
    </figure>"""
    else:
        figure = ""
    save = f"""<aside class="save-card">
      <span class="chip accent">{site.icon('package')}{escape(pack['name'])}</span>
      <h2>{escape(rt['save_title'])}</h2>
      <p>{escape(rt['save_text'].format(pack=pack['name'], others=pack_size - 1))}</p>
      <a class="btn primary" href="{escape(pg.play_url)}">{site.icon('play')}{escape(rt['save_button'])}</a>
      <small>{escape(rt['save_small'])}</small>
    </aside>"""
    out.append(f'<section class="wrap recipe-top{"" if photo else " no-photo"}">\n    {figure}\n    {save}\n</section>\n')

    ingredient_html = ""
    for group, items in ingredients:
        if group:
            ingredient_html += f"<h3>{escape(group)}</h3>"
        ingredient_html += "<ul>" + "".join(f"<li>{escape(i)}</li>" for i in items) + "</ul>"
    if raw.get("utensils"):
        ingredient_html += f'<p class="muted"><b>{escape(rt["utensils"])}:</b> {escape(", ".join(raw["utensils"]))}</p>'
    step_html, n = "", 0
    for group, items in steps:
        if group:
            step_html += f"<h3>{escape(group)}</h3>"
        lis = []
        for text in items:
            n += 1
            lis.append(f'<li id="{"paso" if lang == "es" else "step"}-{n}" value="{n}">{escape(" ".join(str(text).split()))}</li>')
        step_html += f'<ol class="recipe-steps">{"".join(lis)}</ol>'
    notes = ""
    if raw.get("notes"):
        paragraphs = "".join(f"<p>{escape(p.strip())}</p>" for p in str(raw["notes"]).split("\n\n") if p.strip())
        notes = f'<h2>{escape(rt["notes"])}</h2>{paragraphs}'
    level = raw["health"][0]
    health = f"""<div class="recipe-nutrition">
      <h2>{escape(rt['nutrition'])}</h2>
      <p><span class="health-dot {HEALTH_COLOURS[level]}" aria-hidden="true"></span>{escape(' '.join(raw['health'][1].split()))}</p>
      <p><b>{escape(rt['per_serving'])}:</b> {kcal} {rt['kcal']} · {protein:g} g {rt['protein']} · {carbs:g} g {rt['carbs']} · {fat:g} g {rt['fat']}</p>
      <p class="muted small">{escape(rt['nutrition_note'])}</p>
    </div>"""
    out.append(f"""<section class="wrap recipe-body">
  <div class="recipe-ingredients"><h2>{escape(rt['ingredients'])}</h2>{ingredient_html}</div>
  <div class="recipe-method"><h2>{escape(rt['steps'])}</h2>{step_html}{notes}{health}
    <p class="muted small">{escape(rt['license'].format(pack=pack['name']))}</p>
  </div>
</section>
""")
    related = "".join(f'<li><a href="{pg.root}{"en/" if lang == "en" else ""}{o.path}">{escape(o.raw["name"])}</a></li>' for o in others)
    out.append(f"""<section class="wrap recipe-more">
  <h2 class="subhead">{escape(rt['more_from'].format(pack=pack['name']))}</h2>
  <ul class="recipe-list">{related}</ul>
  <a class="btn small" href="{pg.link('recipes')}">{escape(rt['all_recipes'])} →</a>
</section>
""")
    out.append(site.cta(pg))
    out.append("</main>\n")
    out.append(site.footer(pg))
    return "".join(out)


def index_page(site, lang, packs, recipes_by_pack, total):
    t, rt = (site.ES if lang == "es" else site.EN), TEXT[lang]
    pg = site.Page(t, "recipes")
    pg.play_url = play_url(site, rt["campaign_index"])
    series = {}
    for pack in packs:
        if pack["language"] != lang:
            continue
        items = "".join(
            f'<li><a href="{r.slug}/">{escape(r.raw["name"])}</a> <small>{escape(r.raw["category"])}</small></li>'
            for r in recipes_by_pack[pack["id"]])
        series.setdefault(pack["series"], []).append(f"""<div class="recipe-pack" id="{pack['id']}">
      <h3>{escape(pack['name'])}</h3>
      <p class="muted">{escape(rt['index_pack'].format(name=pack['name'], count=len(recipes_by_pack[pack['id']])))}</p>
      <ul class="recipe-list">{items}</ul>
    </div>""")
    groups = sorted(series.items(), key=lambda kv: (-len(kv[1]), kv[0]))

    def anchor(name):
        return "serie-" + slug(name)
    jumps = "".join(f'<a class="chip outline" href="#{anchor(name)}">{escape(name)} · {len(cards)}</a>' for name, cards in groups)
    body = "".join(f'<h2 class="pack-series" id="{anchor(name)}">{escape(name)}</h2>{"".join(cards)}' for name, cards in groups)
    count = f"{total:,}".replace(",", "." if lang == "es" else ",")
    description = rt["index_description"].format(count=count)
    crumbs = {
        "@context": "https://schema.org",
        "@type": "BreadcrumbList",
        "itemListElement": [
            {"@type": "ListItem", "position": 1, "name": "Miga", "item": site.page_url(lang, "")},
            {"@type": "ListItem", "position": 2, "name": rt["index_name"], "item": site.page_url(lang, pg.path)},
        ],
    }
    out = [site.head(pg, rt["index_title"], description, ld(crumbs)), site.nav(pg), '<main id="main">']
    out.append(f"""<section class="page-hero">
  <div class="wrap">
    <nav class="crumbs" aria-label="{escape(t['breadcrumb'])}"><ol><li><a href="{pg.link('home')}">{escape(t['home_label'])}</a></li><li><span aria-current="page">{escape(rt['index_name'])}</span></li></ol></nav>
    <span class="chip primary">{escape(rt['index_chip'])}</span>
    <h1>{escape(rt['index_h1'])}</h1>
    <p class="lead">{escape(rt['index_lead'].format(count=count))}</p>
  </div>
</section>
<section class="wrap recipe-index">
  <nav class="series-nav" aria-label="{escape(rt['index_jump'])}">{jumps}</nav>
  {body}
</section>
""")
    out.append(site.cta(pg))
    out.append("</main>\n")
    out.append(site.footer(pg))
    return "".join(out)


def build_pages(site, packs_dir):
    """All recipe pages and their sitemap paths: ({file: html}, [(lang, path)])."""
    packs_dir = Path(packs_dir).resolve()
    if not (packs_dir / "packs").is_dir():
        fail(f"{packs_dir} is not a checkout of calamares00/miga-packs (use --packs PATH)")
    catalog = json.loads((site.ROOT / "packs" / "catalog.json").read_text(encoding="utf-8"))
    packs, _ = load_packs(packs_dir, [p["id"] for p in catalog["packs"]])
    credits = load_credits(packs_dir)
    pairs = match_recipes(packs)
    slugs = assign_slugs(packs)
    recipes = {}
    by_pack = {}
    for pack in packs:
        by_pack[pack["id"]] = []
        for i, raw in enumerate(pack["recipes"]):
            r = Recipe(pack, i, raw, slugs[(pack["id"], i)], pack["language"])
            recipes[(pack["id"], i)] = r
            by_pack[pack["id"]].append(r)

    pages, sitemap, written = {}, [], {}
    unmatched = []
    for key, r in recipes.items():
        other = pairs.get(key)
        other_path = recipes[other].path if other else None
        if not other:
            unmatched.append(f"{r.pack['id']} / {r.raw['name']}")
        photo = photo_webp(site, packs_dir, r.raw["photo"], written) if r.raw.get("photo") else None
        credit = credits.get(r.raw["photo"]) if photo else None
        if photo and not credit:
            fail(f"{key}: photo {r.raw['photo']} has no credit")
        siblings = by_pack[r.pack["id"]]
        others = [siblings[(r.index + k) % len(siblings)] for k in range(1, min(RELATED, len(siblings) - 1) + 1)]
        html = recipe_page(site, r, others, other_path, photo, credit, len(siblings))
        base = site.ROOT / ("en" if r.lang == "en" else "")
        pages[base / r.path / "index.html"] = html
        sitemap.append((r.lang, r.path))
    for lang in ("es", "en"):
        total = sum(len(by_pack[p["id"]]) for p in packs if p["language"] == lang)
        base = site.ROOT / ("en" if lang == "en" else "")
        pages[base / site.PAGES["recipes"][lang] / "index.html"] = index_page(site, lang, packs, by_pack, total)
        print(f"recipes: {lang}: {total} recipe pages")
    if unmatched:
        print(f"recipes: {len(unmatched)} recipes without a matched translation (no hreflang)")

    # Pages and photos of recipes that are gone.
    for lang in ("es", "en"):
        folder = site.ROOT / ("en" if lang == "en" else "") / site.PAGES["recipes"][lang]
        if folder.is_dir():
            for page_dir in folder.iterdir():
                if page_dir.is_dir() and (page_dir / "index.html") not in pages:
                    shutil.rmtree(page_dir)
                    print("removed", page_dir.relative_to(site.ROOT))
    keep = {site.ROOT / "assets" / "img" / p for p in written.values()}
    for old in (site.ROOT / "assets" / "img" / "recipes").rglob("*.webp"):
        if old not in keep:
            old.unlink()
            print("removed", old.relative_to(site.ROOT))
    return pages, sitemap
