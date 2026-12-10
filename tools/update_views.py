#!/usr/bin/env python3
"""
Relève le nombre de vues YouTube des vidéos et le range dans data/views.json (fichier à part : il change beaucoup,
le garder séparé évite les conflits avec les vidéos récupérées par le robot).

Coût : 1 unité de quota pour 50 vidéos (80 000 vidéos = environ 1 600 unités). Les relevés sont de moins en moins fréquents :
    vidéo de moins de 30 jours  -> chaque jour
    de 30 jours à 1 an          -> chaque semaine
    plus ancienne               -> chaque mois
Les vidéos jamais relevées passent en premier (les plus récentes d'abord), puis les relevés les plus anciens.

    python tools/update_views.py                    # au plus 400 appels (20 000 vidéos) par lancement
    python tools/update_views.py --max-calls 100
    python tools/update_views.py --dry-run
"""
import argparse
import datetime as dt
import sys

import fetch_channels as F
import mc_common as C

EVERY_DAYS = ((30, 1), (365, 7), (10 ** 9, 30))      # (âge de la vidéo en jours jusqu'à, relevé tous les N jours)


def days_between(a, b):
    try:
        return (dt.date.fromisoformat(a[:10]) - dt.date.fromisoformat(b[:10])).days
    except (TypeError, ValueError):
        return 10 ** 6


def due_list(videos, views, today):
    """-> liste d'ID à relever, du plus urgent au moins urgent."""
    new, old = [], []
    for vid, v in videos.items():
        if v.get("short"):
            continue
        cur = views.get(vid)
        pub = v.get("published") or ""
        if not cur:
            new.append((pub, vid))
            continue
        age = days_between(today, pub) if pub else 10 ** 6
        every = next(n for limit, n in EVERY_DAYS if age <= limit)
        wait = days_between(today, cur.get("t", ""))
        if wait >= every:
            old.append((cur.get("t", ""), vid))
    new.sort(reverse=True)         # jamais relevées : les plus récentes d'abord
    old.sort()                     # puis les relevés les plus anciens
    return [vid for _, vid in new] + [vid for _, vid in old]


def main():
    ap = argparse.ArgumentParser(description="Relève le nombre de vues YouTube (data/views.json).")
    ap.add_argument("--max-calls", type=int, default=400, help="appels API au maximum (1 appel = 50 vidéos = 1 unité de quota)")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    videos = C.load_json(C.VIDEOS_FILE)
    views = C.load_json(C.VIEWS_FILE)
    today = C.today()
    todo = due_list(videos, views, today)
    n_new = sum(1 for vid in todo if vid not in views)
    print(f"{len(todo)} vidéo(s) à relever ({n_new} jamais relevées), {C.base_summary(videos)}.")
    todo = todo[: args.max_calls * 50]
    calls = (len(todo) + 49) // 50
    print(f"Ce lancement : {len(todo)} vidéo(s) = {calls} appel(s) = {calls} unité(s) de quota.")
    if args.dry_run or not todo:
        return 0
    key = C.api_key()
    if not key:
        print("Pas de clé d'API YouTube (variable YOUTUBE_API_KEY ou fichier tools/.youtube_key) : relevé des vues ignoré.", file=sys.stderr)
        return 0
    api = F.Api(key)
    done = 0
    try:
        for i in range(0, len(todo), 50):
            batch = todo[i:i + 50]
            data = api.get("videos", part="statistics", id=",".join(batch))
            seen = set()
            for it in data.get("items", []):
                n = (it.get("statistics") or {}).get("viewCount")
                views[it["id"]] = {"v": int(n) if n is not None and str(n).isdigit() else -1, "t": today}   # -1 : nombre de vues masqué
                seen.add(it["id"])
            for vid in batch:
                if vid not in seen:               # vidéo supprimée ou privée : on n'insiste pas avant la prochaine échéance
                    views[vid] = {"v": -1, "t": today}
            done += len(batch)
            if (i // 50) % 20 == 19:
                C.save_json(C.VIEWS_FILE, views)
                print(f"  {done}/{len(todo)}…", flush=True)
    except SystemExit as e:                       # quota épuisé : on garde ce qui est fait
        C.save_json(C.VIEWS_FILE, views)
        print(f"Quota atteint après {done} vidéo(s) : reprise au prochain lancement.", file=sys.stderr)
        return e.code or 3
    finally:
        C.save_json(C.VIEWS_FILE, views)
    print(f"Terminé : {done} vidéo(s) relevées. Fichier : data/views.json")
    return 0


if __name__ == "__main__":
    sys.exit(main())
