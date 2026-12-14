#!/usr/bin/env python3
"""
Fusion d'une fiche manuelle (X-…) avec un groupe de Metal Archives.

Utilisé par l'interface de revue (onglet « Fiches manuelles à fusionner ») ; peut aussi se lancer à la main :

    python merge_band.py X-korn 1234            # fusionne la fiche X-korn avec le groupe Metal Archives n° 1234
    python merge_band.py X-korn 1234 --dry-run  # montre ce qui serait changé, sans rien écrire

Ce que fait la fusion (après sauvegarde dans data/backup/) :
  - les liens vidéo -> groupe (data/links.json) et les corrections (input/*.txt) qui pointent vers X-… pointent vers le vrai ID ;
  - la chaîne YouTube suivie pour la fiche passe sous le vrai ID (historique conservé, rien n'est re-téléchargé) ;
  - la fiche manuelle est retirée de input/extra_bands.csv.
Il reste à lancer update_all (ou « Mettre à jour » dans la revue) pour refabriquer les fichiers du site.
"""
import argparse
import csv
import datetime as dt
import re
import shutil
import sys

import mc_common as C
from import_old import EXTRA_COLUMNS

EXTRA = C.INPUT / "extra_bands.csv"
MERGE_FILE = C.DATA / "manual_merge.json"          # propositions de fusion et décisions (reste sur ton PC)
MANUAL_CHANNELS = C.INPUT / "chaines_manuelles.txt"   # « ID Metal Archives | adresse de chaîne » : chaîne choisie à la main pour un groupe MA
TEXT_FILES = ("corrections.txt", "manual_clips.txt", "legacy_clips.txt")


def read_extra():
    if not EXTRA.exists():
        return []
    with open(EXTRA, newline="", encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


def write_extra(rows):
    with open(EXTRA, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=EXTRA_COLUMNS, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)


def load_state():
    return C.load_json(MERGE_FILE, {}) or {}


def save_state(st):
    C.save_json(MERGE_FILE, st)


def _same(a, b):
    return str(a or "").strip().lower() == str(b or "").strip().lower()


def _rewrite_lines(text, old, new):
    """Remplace l'ID `old` par `new` dans le champ « ID » des lignes d'un fichier d'entrée. -> (nouveau texte, nombre de lignes changées)."""
    out, n = [], 0
    for line in text.splitlines():
        s = line.strip()
        if not s or s.startswith("#"):
            out.append(line)
            continue
        p = [x.strip() for x in s.split("|")]
        idx = 2 if p[0].lower() in ("groupe", "group", "band") else 3        # groupe | NOM | ID   /   VIDÉO | groupe | titre | ID
        if len(p) > idx and _same(p[idx], old):
            p[idx] = new
            n += 1
            out.append(" | ".join(p))
        else:
            out.append(line)
    return "\n".join(out) + ("\n" if text.endswith("\n") else ""), n


def backup(paths):
    """Copie les fichiers (qui existent) dans data/backup/fusion-DATE-HEURE/ ; -> dossier."""
    d = C.DATA / "backup" / ("fusion-" + dt.datetime.now().strftime("%Y%m%d-%H%M%S"))
    d.mkdir(parents=True, exist_ok=True)
    for p in paths:
        if p.exists():
            shutil.copy2(p, d / (p.parent.name + "__" + p.name))
    return d


def merge(x_id, ma_id, dry_run=False):
    """-> dict de comptes. Lève ValueError si la fusion est impossible."""
    x_id, ma_id = str(x_id or "").strip(), str(ma_id or "").strip()
    if not re.fullmatch(r"[Xx]-[\w-]+", x_id):
        raise ValueError("la fiche à fusionner doit avoir un ID du type X-…")
    if not re.fullmatch(r"\d+", ma_id):
        raise ValueError("l'ID Metal Archives doit être un nombre")
    rows = read_extra()
    row = next((r for r in rows if _same(r.get("ID metal-archives"), x_id)), None)
    if row is None:
        raise ValueError(f"la fiche {x_id} n'existe pas dans input/extra_bands.csv")
    if any(_same(r.get("ID metal-archives"), ma_id) for r in rows):
        raise ValueError(f"l'ID {ma_id} existe déjà dans input/extra_bands.csv : à vérifier à la main")

    res = {"liens": 0, "corrections": 0, "videos_manuelles": 0, "chaine": False}
    links = C.load_json(C.LINKS_FILE, {}) or {}
    res["liens"] = sum(1 for v in links.values() if _same((v or {}).get("id"), x_id))
    texts = {}
    for name in TEXT_FILES:
        p = C.INPUT / name
        if p.exists():
            new_text, n = _rewrite_lines(p.read_text(encoding="utf-8-sig"), x_id, ma_id)
            if n:
                texts[p] = new_text
                res["corrections"] += n
    videos = C.load_json(C.VIDEOS_FILE, {}) or {}
    touched = [v for v in videos.values() if _same((v.get("manual") or {}).get("id"), x_id)]
    res["videos_manuelles"] = len(touched)
    bc = C.load_json(C.BAND_CHANNELS_FILE, {}) or {}
    res["chaine"] = x_id in bc
    if dry_run:
        return res

    files = [C.LINKS_FILE, EXTRA, C.BAND_CHANNELS_FILE, MANUAL_CHANNELS, MERGE_FILE, *[C.INPUT / n for n in TEXT_FILES]]
    if touched:
        files.append(C.VIDEOS_FILE)
    res["sauvegarde"] = str(backup(files))

    for v in links.values():
        if _same((v or {}).get("id"), x_id):
            v["id"] = ma_id
    if res["liens"]:
        C.save_json(C.LINKS_FILE, links)
    for p, t in texts.items():
        p.write_text(t, encoding="utf-8")
    if touched:
        for v in touched:
            v["manual"]["id"] = ma_id
        C.save_json(C.VIDEOS_FILE, videos)

    # chaîne YouTube : le suivi passe sous le vrai ID (historique et état conservés)
    import band_channels as B
    url = B.channel_url((row.get("YouTube") or "").strip())
    if x_id in bc:
        st = bc.pop(x_id)
        bc.pop(ma_id, None)                               # l'entrée proposée par Metal Archives (souvent « déjà suivie pour … ») disparaît
        st["source"], st["merged_from"] = "manual", x_id
        bc[ma_id] = st
        C.save_json(C.BAND_CHANNELS_FILE, bc)
        url = url or st.get("url")
    if url:
        lines = [l for l in (MANUAL_CHANNELS.read_text(encoding="utf-8-sig").splitlines() if MANUAL_CHANNELS.exists() else [])
                 if not l.strip().startswith(ma_id + " ")]
        lines.append(f"{ma_id} | {url} | {row.get('Band', '')}")
        MANUAL_CHANNELS.write_text("\n".join(lines) + "\n", encoding="utf-8")

    write_extra([r for r in rows if not _same(r.get("ID metal-archives"), x_id)])
    ms = load_state()
    ms[x_id] = {"status": "merged", "ma_id": ma_id, "t": C.today(), "name": row.get("Band", "")}
    save_state(ms)
    return res


def main():
    ap = argparse.ArgumentParser(description="Fusionne une fiche manuelle X-… avec un groupe de Metal Archives.")
    ap.add_argument("x_id")
    ap.add_argument("ma_id")
    ap.add_argument("--dry-run", action="store_true", help="montre ce qui serait changé, sans rien écrire")
    a = ap.parse_args()
    try:
        res = merge(a.x_id, a.ma_id, a.dry_run)
    except ValueError as e:
        print("Fusion impossible :", e)
        return 1
    print(("Essai (rien n'est écrit) : " if a.dry_run else "Fusion faite : ") + ", ".join(f"{k} = {v}" for k, v in res.items()))
    if not a.dry_run:
        print("Lance maintenant update_all (ou « Mettre à jour » dans la revue) pour refabriquer les fichiers du site.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
