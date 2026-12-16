#!/usr/bin/env python3
"""
Crée le fichier de questions « Quel est ce logo ? » pour l'overlay Lumia (format JSON).

Même logique que le jeu du site : une question par groupe qui a un logo, 4 propositions dont la bonne,
les 3 mauvaises étant des noms de groupes de ta liste proches du bon (même nombre de mots, mêmes initiales,
même fin du dernier mot…). Les infos viennent de Metal Archives (data/ma_cache.json) puis de ta feuille.

Le fichier est écrit dans  export/lumia_logo_quiz.json  (dossier ignoré par Git : il reste sur ton PC).

    python tools/make_lumia_quiz.py
    python tools/make_lumia_quiz.py --max 100          # seulement 100 questions
    python tools/make_lumia_quiz.py --out "C:/chemin/quiz.json"
"""
import argparse
import csv
import io
import json
import random
import re
import sys
import unicodedata
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import update_ma_cache as ma  # noqa: E402  (réutilise la lecture de la feuille et du cache)

ROOT = ma.ROOT
DEFAULT_OUT = ROOT / "export" / "lumia_logo_quiz.json"

# ---- réglages de l'overlay (modifiables ici) ----
TITLE = "LOGO METAL"
USERNAME = "LocalHost"
QUESTION = "Quel est ce logo ?"
SHOW_TIMER_ICON = True
LEADERBOARD_SIZE = 5
TIME_LIMIT_SECONDS = 15
PROMPT = "Tapez 1, 2 ,3 ou 4 dans le chat !"
HIGHLIGHT_SECONDS = 5
UPPERCASE_NAMES = True      # les noms sont écrits en MAJUSCULES, comme dans ton exemple


# ---------------------------------------------------------------- ressemblance des noms (comme views.js)
def name_key(s):
    t = unicodedata.normalize("NFD", str(s))
    t = "".join(c for c in t if not unicodedata.combining(c)).lower().replace("&", " and ")
    t = re.sub(r"[^\w\s]|_", " ", t)
    return re.sub(r"\s+", " ", t).strip()


def words(s):
    k = name_key(s)
    return k.split(" ") if k else []


def common_prefix(a, b):
    i = 0
    while i < len(a) and i < len(b) and a[i] == b[i]:
        i += 1
    return i


def common_suffix(a, b):
    i = 0
    while i < len(a) and i < len(b) and a[-1 - i] == b[-1 - i]:
        i += 1
    return i


_WORDS = {}


def _info(s):
    """(clé normalisée, mots) calculés une seule fois par nom : c'est ce qui rendait le script si lent."""
    r = _WORDS.get(s)
    if r is None:
        k = name_key(s)
        r = _WORDS[s] = (k, k.split(" ") if k else [])
    return r


def similarity(a, b):
    ka, wa = _info(a)
    kb, wb = _info(b)
    if not wa or not wb:
        return 0.0
    sc = 6.0 if len(wa) == len(wb) else -2.0 * min(3, abs(len(wa) - len(wb)))
    if wa[0][0] == wb[0][0]:
        sc += 5
    sc += 1.5 * min(4, common_prefix(wa[0], wb[0]))
    if wa[0] == wb[0] and len(wa) > 1:
        sc += 4
    for i in range(1, min(len(wa), len(wb))):
        if wa[i][0] == wb[i][0]:
            sc += 2
        sc += 0.8 * min(3, common_prefix(wa[i], wb[i]))
    la, lb = wa[-1], wb[-1]
    sc += 1.5 * min(4, common_suffix(la, lb))
    if la == lb and len(wa) > 1:
        sc += 2
    sc -= 0.4 * abs(len(wa[0]) - len(wb[0])) + 0.4 * abs(len(la) - len(lb)) + 0.15 * abs(len(ka) - len(kb))
    return sc


class Pool:
    """Noms classés par (nombre de mots, première lettre) : les ressemblances les plus fortes viennent presque toujours
    de là, inutile de comparer chaque groupe avec les ~10 000 autres."""

    def __init__(self, names):
        self.names, self.by = names, {}
        for n in names:
            w = _info(n)[1]
            if w:
                self.by.setdefault((len(w), w[0][0]), []).append(n)

    def near(self, correct):
        w = _info(correct)[1]
        if not w:
            return self.names
        c = []
        for dn in (0, 1, -1):
            c += self.by.get((len(w) + dn, w[0][0]), [])
        return c if len(c) >= 40 else self.names


def close_names(correct, names, rng, count=3, pool=None):
    seen = {name_key(correct)}
    scored = []
    for n in (pool.near(correct) if pool else names):
        k = _info(n)[0]
        if not k or k in seen:
            continue
        seen.add(k)
        scored.append((similarity(correct, n) + rng.random() * 1.5, n))
    scored.sort(key=lambda x: -x[0])
    return [n for _, n in scored[:count]]


# ---------------------------------------------------------------- lecture des groupes
def rows_of(source, fallback):
    try:
        text = ma.read_text(source)
    except Exception as e:  # noqa: BLE001
        print(f"Impossible de lire la feuille ({e}).", file=sys.stderr)
        if fallback and Path(fallback).exists():
            print(f"-> utilisation du fichier local {Path(fallback).name}", file=sys.stderr)
            text = ma.read_text(fallback)
        else:
            return [], {}
    rows = list(csv.DictReader(io.StringIO(text)))
    if not rows:
        return [], {}
    return rows, {ma._norm_header(h): h for h in rows[0].keys() if h}


def clean(v):
    v = re.sub(r"\s+", " ", (v or "").replace("\xa0", " ")).strip()
    return "" if v.upper() in {"#N/A", "N/A", "#REF!", "#VALUE!", "NULL", "UNDEFINED"} else v


def collect_bands():
    cache = ma.load_cache()
    bands = {}   # clé (ID ou ligne) -> {name, logo}
    srcs = ma.find_csv_sources(None)
    clips_src = srcs[0] if srcs else None
    bands_src = srcs[1] if len(srcs) > 1 else None

    def add(key, name, logo, rec):
        if rec and not rec.get("error") and rec.get("logo"):
            logo = rec["logo"]
        if key not in bands:
            bands[key] = {"name": name, "logo": logo}
        elif not bands[key]["logo"] and logo:
            bands[key]["logo"] = logo

    # 1. table des groupes (ton nom, ton logo ; Metal Archives prioritaire pour le logo)
    if bands_src:
        rows, h = rows_of(*bands_src)
        id_h, name_h, logo_h = h.get("id metal archives"), h.get("band"), h.get("url logo")
        for n, r in enumerate(rows):
            name = clean(r.get(name_h)) if name_h else ""
            if not name:
                continue
            i = re.sub(r"\s", "", clean(r.get(id_h)) if id_h else "")
            add(i if i.isdigit() else f"row-{n}", name, clean(r.get(logo_h)) if logo_h else "", cache.get(i) if i.isdigit() else None)
    # 2. groupes qui n'ont un ID que sur les clips
    if clips_src:
        rows, h = rows_of(*clips_src)
        id_h, name_h = h.get("id metal archives"), h.get("band")
        for r in rows:
            i = re.sub(r"\s", "", clean(r.get(id_h)) if id_h else "")
            name = clean(r.get(name_h)) if name_h else ""
            if i.isdigit() and name and i not in bands and cache.get(i) and not cache[i].get("error"):
                add(i, name, "", cache[i])
    return list(bands.values())


def main():
    ap = argparse.ArgumentParser(description="Crée le fichier de questions pour l'overlay Lumia.")
    ap.add_argument("--out", help=f"fichier à écrire (par défaut : {DEFAULT_OUT})")
    ap.add_argument("--max", type=int, default=0, help="nombre maximum de questions (0 = tous les groupes avec logo)")
    ap.add_argument("--seed", type=int, help="graine du hasard (pour obtenir toujours le même fichier)")
    args = ap.parse_args()

    rng = random.Random(args.seed)
    all_bands = collect_bands()
    names = []
    seen = set()
    for b in all_bands:   # noms uniques, sans tenir compte de la casse ni des accents
        k = name_key(b["name"])
        if k and k not in seen:
            seen.add(k)
            names.append(b["name"])
    with_logo = [b for b in all_bands if re.match(r"https?://", b["logo"] or "", re.I)]
    # un même nom (homonymes) ne donne qu'une question
    unique, used = [], set()
    for b in with_logo:
        k = name_key(b["name"])
        if k not in used:
            used.add(k)
            unique.append(b)
    print(f"{len(all_bands)} groupes, dont {len(unique)} avec un logo.")
    if len(names) < 4 or not unique:
        print("Pas assez de groupes avec logo pour créer des questions.", file=sys.stderr)
        return 1
    rng.shuffle(unique)
    if args.max:
        unique = unique[: args.max]

    fmt = (lambda s: s.upper()) if UPPERCASE_NAMES else (lambda s: s)
    questions = []
    pool = Pool(names)
    for b in unique:
        options = [b["name"]] + close_names(b["name"], names, rng, pool=pool)
        rng.shuffle(options)
        letters = "abcd"
        questions.append({
            "image": b["logo"],
            "correct": letters[options.index(b["name"])],
            "options": {letters[i]: fmt(o) for i, o in enumerate(options)},
            "question": QUESTION,
        })
    data = {
        "title": TITLE,
        "username": USERNAME,
        "questions": questions,
        "showTimerIcon": SHOW_TIMER_ICON,
        "leaderboardSize": LEADERBOARD_SIZE,
        "timeLimitSeconds": TIME_LIMIT_SECONDS,
        "promptInstructions": PROMPT,
        "highlightDurationSeconds": HIGHLIGHT_SECONDS,
    }
    out = Path(args.out) if args.out else DEFAULT_OUT
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"{len(questions)} questions écrites dans {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
