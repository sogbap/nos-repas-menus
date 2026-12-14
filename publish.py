#!/usr/bin/env python3
"""Met à jour menus.json, le fichier que l'app iOS « Nos repas » lit toute seule, avec les nouveautés de la semaine.

Usage : python3 publish.py <dossier d'export> <menus.json>
        python3 publish.py --manquants <dossier d'export> <menus.json>   liste les ingrédients sans fiche produit connue
        python3 publish.py --verifier <dossier d'export>                 relit les étapes réécrites selon GUIDE-ETAPES.md

Le dossier d'export contient config/etat.json et, un fichier JSON par document, recettes/ et produits/ (les nouveautés suffisent : ce
qui est déjà dans menus.json reste). Ce dépôt est public : seuls les recettes et les prix estimés en sortent, sans rien de ce qui
concerne le foyer (couverts, notes, soirs prévus, réglages, poids, commandes, placard, bilans). Le script refuse de publier s'il
trouve un nom, un plat incomplet, ou une semaine plus ancienne que celle déjà publiée.
"""
import datetime
import json
import os
import re
import sys

# Un iPhone resté sans ouvrir l'app rattrape jusqu'à 8 semaines de plats.
WEEKS_KEPT = 8
MIN_DISHES = 5
HOUSEHOLD_FIELDS = ("achete", "choisiLe", "couverts", "fait", "jour")
PERSONAL = re.compile(r"Baptiste|Rapha[eë]lle|Simonneau|Soul[eé]\b|Dammarie|@[a-z0-9-]+\.[a-z]", re.I)
WEEK = re.compile(r"^(\d{4})-W(\d{2})$")
# Le vocabulaire de cuisinier, à remplacer par ce qu'il faut faire réellement (voir GUIDE-ETAPES.md).
JARGON = re.compile(
    r"\b(éminc\w*|cisel\w*|réserv\w*|déglac\w*|déglaç\w*|su(?:er|ez)|nacr\w*|sais(?:ir|issez|i|ie|ies|is)\b|torréfi\w*|égren\w*|égrain\w*"
    r"|julienne\w*|rectifi\w*|délay\w*|faites revenir|faire revenir|mijot\w*|blanchi\w*|concass\w*|effeuill\w*|effiloch\w*|abaiss\w*|napp\w*)\b", re.I)
# Les grammes d'eau par gramme de féculent (voir GUIDE-ETAPES.md).
WATER = {"Riz basmati": 2, "Riz rond": 1.5, "Semoule complète": 1.4, "Boulgour": 2, "Farine de sarrasin": 2}
# Le sel et le poivre dosés dans « i » (voir GUIDE-ETAPES.md) : « Sel=0.009*Cuisses de poulet », « Sel=0.007*Carotte+Chou blanc »,
# « Sel=eau », « Poivre=0.0006*Cuisses de poulet ». Les bornes repèrent une virgule mal placée, pas un goût.
SEASONING = re.compile(r"(Sel|Poivre)=(.+)")
DOSE = re.compile(r"([\d.]+)\*(.+)")
DOSE_RANGE = {"Sel": (0.001, 0.03), "Poivre": (0.0001, 0.002)}
NOT_SALTED = re.compile(r"ne (?:sale|poivre)z pas[^.]*|sans (?:saler|poivrer|sel)[^,.]*|non salée?s?|demi-?\s?sel", re.I)
SALTS = re.compile(r"\b(sel|salez|saler|salée|salées)\b", re.I)
PEPPERS = re.compile(r"\b(poivre|poivrez|poivrer|poivrée|poivrées)\b", re.I)
PINCH = re.compile(r"\b(une|1|deux|2|trois|3) pincées? de sel\b", re.I)
TECHNIQUES = {"mesures", "sel", "feu", "four", "coupes", "oignon", "ail", "gingembre", "citron", "herbes", "courge", "poireau", "chou", "champignons",
              "pommes-de-terre", "frites", "riz", "pates", "semoule", "oeufs", "volaille", "dorer", "sucs", "reduire", "poisson", "moules", "epinards",
              "bouillon", "boites"}


def fail(message):
    sys.exit("Publication refusée : " + message)


def unwrap(doc):
    """Un document tel que le rend ArtifactData : {"id": …, "data": {…}}."""
    if isinstance(doc.get("data"), dict) and set(doc) <= {"id", "data", "version"}:
        return doc["data"]
    return doc


def load(root, collection):
    folder = os.path.join(root, collection)
    docs = {}
    if os.path.isdir(folder):
        for name in sorted(os.listdir(folder)):
            if name.endswith(".json"):
                try:
                    with open(os.path.join(folder, name), encoding="utf-8") as f:
                        docs[name[:-5]] = unwrap(json.load(f))
                except ValueError as error:
                    fail(f"{collection}/{name} n'est pas du JSON valide ({error}).")
    return docs


def monday(week):
    match = WEEK.match(week or "")
    if not match:
        fail("semaine illisible (" + repr(week) + ").")
    return datetime.date.fromisocalendar(int(match[1]), int(match[2]), 1)


def recipe(doc):
    r = {k: v for k, v in doc.items() if k not in HOUSEHOLD_FIELDS}
    r["notes"] = {"b": 0, "c": 0}
    r["photos"] = []
    r["fois"] = 0
    r["cumul"] = 0
    return r


def product(doc):
    p = dict(doc)
    # Un prix saisi à la main sur la page : l'iPhone garde le sien, souvent plus récent.
    if str((p.get("prix") or {}).get("src", "")).startswith("Votre prix"):
        p.pop("prix")
    return p


def build(root, previous):
    state = load(root, "config").get("etat")
    if not state:
        fail("config/etat.json manque dans l'export.")
    week = state.get("semaine")
    start = monday(week)
    known = (previous.get("config", {}).get("etat") or {}).get("semaine")
    if known and monday(known) > start:
        fail(f"{week} est plus ancienne que la semaine déjà publiée ({known}).")

    recipes = dict(previous.get("recettes", {}))
    recipes.update({k: recipe(v) for k, v in load(root, "recettes").items()})
    products = dict(previous.get("produits", {}))
    products.update({k: product(v) for k, v in load(root, "produits").items()})

    oldest = start - datetime.timedelta(weeks=WEEKS_KEPT - 1)
    kept = {}
    for key, r in recipes.items():
        dish = r.get("type") == "plat"
        if dish and not (WEEK.match(r.get("semaine") or "") and oldest <= monday(r["semaine"]) <= start):
            continue
        kept[key] = {**r, "statut": "archive" if dish and r.get("semaine") != week else "propose"}

    dishes = [r for r in kept.values() if r.get("type") == "plat" and r.get("semaine") == week]
    if len(dishes) < MIN_DISHES:
        fail(f"{len(dishes)} plats seulement pour {week}.")
    for r in kept.values():
        if not r.get("nom") or not r.get("ingredients") or not r.get("etapes"):
            fail("recette incomplète : " + str(r.get("id")) + ".")
        if not isinstance(r["etapes"], list) or not all(isinstance(e, dict) and e.get("t") for e in r["etapes"]):
            fail("étapes illisibles : " + str(r.get("id")) + ".")
    out = {
        "config": {"etat": {k: state.get(k) for k in ("semaine", "theme", "defi")}},
        "produits": products,
        "recettes": kept,
    }
    text = json.dumps(out, ensure_ascii=False, indent=1, sort_keys=True) + "\n"
    found = PERSONAL.search(text)
    if found:
        fail("donnée personnelle dans le fichier : « " + text[max(0, found.start() - 40):found.end() + 40].replace("\n", " ") + " ».")
    return text, week, len(dishes), len(kept), len(products)


def check_steps(root):
    """Ce qui ne respecte pas GUIDE-ETAPES.md dans les recettes de l'export. Rien de bloquant : c'est une relecture."""
    problems = []
    for key, r in load(root, "recettes").items():
        def say(message):
            problems.append(f"{key} : {message}")
        names = [i.get("n") for i in r.get("ingredients") or []]
        steps = r.get("etapes") or []
        if not r.get("etapesVersion"):
            say("etapesVersion manque, les étapes ne seraient jamais prises pour plus récentes")
        if r.get("type") == "plat" and not r.get("ustensiles"):
            say("ustensiles manque")
        if r.get("type") == "plat" and len(steps) < 5:
            say(f"{len(steps)} étapes seulement")
        parts = {}
        for n, e in enumerate(steps, 1):
            where = f"étape {n}"
            if not isinstance(e, dict):
                say(f"{where} illisible")
                continue
            if not e.get("n"):
                say(f"{where} sans titre (n)")
            if not e.get("t"):
                say(f"{where} sans texte (t)")
            if e.get("r") not in ("chef", "commis", "ensemble"):
                say(f"{where} : rôle inconnu ({e.get('r')})")
            if e.get("m") and not e.get("p"):
                say(f"{where} : minuteur sans repère (p)")
            seasoned = set()
            for use in e.get("i") or []:
                season = SEASONING.fullmatch(use)
                if season:
                    kind, rest = season[1], season[2].strip()
                    seasoned.add(kind)
                    if rest == "eau":
                        if kind != "Sel":
                            say(f"{where} : « {use} » : seule l'eau de cuisson se sale au litre, elle ne se poivre pas")
                        continue
                    dose = DOSE.fullmatch(rest)
                    if not dose:
                        say(f"{where} : dose illisible dans « {use} »")
                        continue
                    low, high = DOSE_RANGE[kind]
                    if not low <= float(dose[1]) <= high:
                        say(f"{where} : « {use} » : dose de {kind.lower()} inhabituelle (entre {low} et {high} du poids)")
                    for ref in dose[2].split("+"):
                        if ref.strip() not in names:
                            say(f"{where} : « {ref.strip()} » n'est pas un ingrédient de la recette")
                    continue
                water = re.fullmatch(r"(.+?)=([\d.]+)\*(.+)", use)
                if water:
                    if water[3] not in names:
                        say(f"{where} : « {water[3]} » n'est pas un ingrédient de la recette")
                    elif water[3] in WATER and abs(float(water[2]) - WATER[water[3]]) > 0.01:
                        say(f"{where} : pour « {water[3]} », compter {WATER[water[3]]} d'eau, pas {water[2]}")
                    continue
                name, _, share = use.partition("|")
                if name not in names:
                    say(f"{where} : « {name} » n'est pas un ingrédient de la recette")
                    continue
                try:
                    parts[name] = parts.get(name, 0) + (float(share) if share else 1)
                except ValueError:
                    say(f"{where} : part illisible dans « {use} »")
            text = NOT_SALTED.sub(" ", e.get("t") or "")
            if SALTS.search(text) and "Sel" not in seasoned:
                say(f"{where} : le texte sale sans dose dans i (« Sel=… »)")
            if PEPPERS.search(text) and "Poivre" not in seasoned:
                say(f"{where} : le texte poivre sans dose dans i (« Poivre=… »)")
            if PINCH.search(e.get("t") or ""):
                say(f"{where} : « {PINCH.search(e.get('t'))[0]} » : écrivez « le sel », la dose va dans i")
            for g in e.get("g") or []:
                if g not in TECHNIQUES:
                    say(f"{where} : geste inconnu ({g})")
            for text in (e.get("n"), e.get("t"), e.get("p"), e.get("a")):
                found = JARGON.search(text or "")
                if found:
                    say(f"{where} : mot de cuisinier à remplacer (« {found[0]} »)")
        for name in names:
            if name not in parts:
                say(f"« {name} » n'apparaît dans aucune étape")
            elif abs(parts[name] - 1) > 0.05:
                say(f"« {name} » : les parts font {round(parts[name], 2)}, pas 1")
    return problems


def missing_products(root, previous):
    """Les ingrédients des nouvelles recettes qui n'ont pas encore de fiche (les épices en cuillères n'en ont pas toutes)."""
    known = {p.get("nom") for p in previous.get("produits", {}).values()}
    known |= {p.get("nom") for p in load(root, "produits").values()}
    names = set()
    for r in load(root, "recettes").values():
        for i in (r.get("ingredients") or []) + ((r.get("midi") or {}).get("extras") or []):
            names.add(i.get("n"))
    return sorted(n for n in names - known if n)


if __name__ == "__main__":
    if "--verifier" in sys.argv:
        problems = check_steps([a for a in sys.argv[1:] if a != "--verifier"][0])
        print("\n".join(problems) if problems else "Étapes conformes.")
        sys.exit(1 if problems else 0)
    args = [a for a in sys.argv[1:] if a != "--manquants"]
    if len(args) != 2:
        sys.exit(__doc__)
    previous = {}
    if os.path.exists(args[1]):
        with open(args[1], encoding="utf-8") as f:
            previous = json.load(f)
    if "--manquants" in sys.argv:
        print(json.dumps(missing_products(args[0], previous), ensure_ascii=False))
        sys.exit(0)
    text, week, dishes, recipes, products = build(args[0], previous)
    with open(args[1], "w", encoding="utf-8") as f:
        f.write(text)
    print(f"{week} : {dishes} plats de la semaine, {recipes} recettes, {products} produits, {len(text.encode()) // 1024} Ko")
