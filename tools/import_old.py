#!/usr/bin/env python3
"""
À lancer UNE SEULE FOIS : reprend les données de l'ancienne feuille Google (exportée en CSV).

    python tools/import_old.py "ancien clips.csv" "ancien groupes.csv"

 - les clips (groupe, titre, lien YouTube, ID Metal Archives)  ->  input/legacy_clips.txt
   (ils sont ajoutés à la base comme des clips manuels, avec leur groupe, titre et ID d'origine) ;
 - les groupes dont l'ID commence par X- (hors Metal Archives)  ->  input/extra_bands.csv
   avec tous leurs champs (pays, ville, année, genre, thèmes, logo…).

Les fichiers peuvent être donnés dans n'importe quel ordre : le script reconnaît lequel est lequel.
Rien n'est écrasé : les lignes déjà présentes sont conservées.   Option : --dry-run
"""
import argparse
import csv
import re
import sys

import mc_common as C

EXTRA_COLUMNS = ["ID metal-archives", "Band", "Country of origin", "Location", "Formed in", "Genre", "Themes",
                 "Status", "Years active", "Label", "URL Logo", "Spotify", "YouTube", "Facebook", "Instagram", "Twitter", "TikTok", "Bandcamp", "Website"]


def norm(h):
    return re.sub(r"[^a-z0-9]", "", (h or "").lower())


def read_csv(path):
    with open(path, newline="", encoding="utf-8-sig") as f:
        return list(csv.reader(f))


def find(headers, *names, contains=()):
    nh = [norm(h) for h in headers]
    for n in names:
        if norm(n) in nh:
            return nh.index(norm(n))
    for i, h in enumerate(nh):
        if contains and all(c in h for c in contains):
            return i
    return -1


def main():
    ap = argparse.ArgumentParser(description="Importe l'ancienne feuille Google (CSV).")
    ap.add_argument("files", nargs="+")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    clip_lines, extra = {}, {}
    for path in args.files:
        rows = read_csv(path)
        if not rows:
            continue
        head, body = rows[0], rows[1:]
        i_id = find(head, "ID METAL ARCHIVES", "ID metal-archives", contains=("id", "metal"))
        i_band = find(head, "BAND", "Band", "Groupe")
        if find(head, "Country of origin") >= 0 and i_band >= 0:          # table des groupes
            cols = {c: find(head, c) for c in EXTRA_COLUMNS}
            n = 0
            for r in body:
                g = lambda c: (r[cols[c]].strip() if 0 <= cols[c] < len(r) else "")
                if g("ID metal-archives").upper().startswith("X-") and g("Band"):
                    extra[g("ID metal-archives")] = {c: g(c) for c in EXTRA_COLUMNS}
                    n += 1
            print(f"{path} : table des groupes, {n} groupe(s) hors Metal Archives repris.")
            continue
        # table des clips : la colonne qui contient le plus d'adresses YouTube
        best, best_n = -1, 0
        for j in range(len(head)):
            cnt = sum(1 for r in body if j < len(r) and C.video_id_of(r[j]))
            if cnt > best_n:
                best, best_n = j, cnt
        if best < 0:
            print(f"{path} : ni table de groupes ni de clips reconnue, ignoré.")
            continue
        i_song = find(head, "SONG", "Titre", "Title")
        n = 0
        for r in body:
            vid = C.video_id_of(r[best]) if best < len(r) else ""
            if not vid:
                continue
            g = lambda i: r[i].strip().replace("|", "/") if 0 <= i < len(r) else ""
            clip_lines[vid] = f"https://www.youtube.com/watch?v={vid} | {g(i_band)} | {g(i_song)} | {g(i_id)}".rstrip(" |") if (g(i_band) or g(i_song) or g(i_id)) else f"https://www.youtube.com/watch?v={vid}"
            n += 1
        print(f"{path} : table des clips, {n} clip(s) avec un lien YouTube.")

    if args.dry_run:
        print(f"[essai] {len(clip_lines)} clips, {len(extra)} groupes hors Metal Archives : rien n'est écrit.")
        return 0

    if clip_lines:
        target = C.INPUT / "legacy_clips.txt"
        have = {C.video_id_of(l.split("|")[0]) for l in C.read_lines(target)}
        new = [l for v, l in clip_lines.items() if v not in have]
        head = "" if target.exists() else ("# Clips repris de l'ancienne feuille (import_old.py). Même format que manual_clips.txt.\n"
                                           "# Tu peux modifier ces lignes ; manual_clips.txt reste prioritaire.\n")
        with open(target, "a", encoding="utf-8") as f:
            f.write(head + "".join(l + "\n" for l in new))
        print(f"-> {target.name} : {len(new)} clip(s) ajouté(s) ({len(have)} déjà présents).")
    if extra:
        target = C.INPUT / "extra_bands.csv"
        existing = []
        if target.exists():
            with open(target, newline="", encoding="utf-8-sig") as f:
                existing = list(csv.DictReader(f))
        have = {r.get("ID metal-archives", "") for r in existing}
        added = [v for k, v in extra.items() if k not in have]
        with open(target, "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=EXTRA_COLUMNS, extrasaction="ignore")
            w.writeheader()
            w.writerows(existing + added)
        print(f"-> {target.name} : {len(added)} groupe(s) ajouté(s).")
    print("Ensuite : python tools/update_all.py --push")
    return 0


if __name__ == "__main__":
    sys.exit(main())
