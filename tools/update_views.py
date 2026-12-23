#!/usr/bin/env python3
"""
Rafraîchit les données YouTube des vidéos : nombre de vues (data/views.json, fichier à part : il change beaucoup) ET titre, chaîne, durée,
« intégrable » (data/videos.json). Un seul appel renvoie tout : 1 unité de quota pour 50 vidéos.

Règle YouTube (conditions d'utilisation de l'API) : les données de l'API ne se gardent pas plus de 30 jours sans être rafraîchies.
On vise donc 25 jours au maximum (marge pour les jours sans lancement) :
    vidéo de moins de 30 jours  -> chaque jour
    de 30 jours à 1 an          -> chaque semaine
    plus ancienne               -> tous les 25 jours
Les vidéos jamais relevées passent en premier (les plus récentes d'abord), puis les données les plus anciennes.
Une vidéo que YouTube ne renvoie plus (supprimée ou privée) est marquée « gone » : elle disparaît du site et ses données
(titre, chaîne, durée) sont effacées ; si elle réapparaît, elle est remise à la prochaine échéance.

Coût moyen : environ 12 000 à 18 000 vidéos par jour = 250 à 400 unités de quota.

    python tools/update_views.py                    # au plus 600 appels (30 000 vidéos) par lancement
    python tools/update_views.py --max-calls 1500   # rattrapage (premier lancement après cette mise à jour)
    python tools/update_views.py --dry-run          # montre aussi l'âge de la donnée la plus ancienne
"""
import argparse
import datetime as dt
import sys
import time

import fetch_channels as F
import mc_common as C

META_DAYS = 25                                         # âge maximal d'une donnée YouTube avant rafraîchissement (la règle dit 30)
EVERY_DAYS = ((30, 1), (365, 7), (10 ** 9, META_DAYS))      # (âge de la vidéo en jours jusqu'à, relevé tous les N jours)
KEEP_WHEN_GONE = ("id", "added", "source", "published", "channel_id", "via", "short", "ignore", "manual", "gone")


def days_between(a, b):
    try:
        return (dt.date.fromisoformat(a[:10]) - dt.date.fromisoformat(b[:10])).days
    except (TypeError, ValueError):
        return 10 ** 6


def fresh_date(v, cur):
    """Date du dernier rafraîchissement des données de cette vidéo (le plus ancien des deux : vues, titre/durée)."""
    t = cur.get("t", "")
    m = cur.get("m") or v.get("added") or ""            # avant cette mise à jour, rien ne disait quand titre/durée avaient été lus : date d'ajout
    return min(t, m) if t and m else (t or m)


def due_list(videos, views, today):
    """-> liste d'ID à relever, du plus urgent au moins urgent."""
    new, old = [], []
    for vid, v in videos.items():
        cur = views.get(vid)
        pub = v.get("published") or ""
        if not cur:
            new.append((pub or v.get("added") or "", vid))
            continue
        age = days_between(today, pub) if pub else 10 ** 6
        every = next(n for limit, n in EVERY_DAYS if age <= limit)
        wait_views = days_between(today, cur.get("t", ""))
        wait_meta = days_between(today, cur.get("m") or v.get("added") or "")
        if wait_views >= every or wait_meta >= META_DAYS:
            old.append((fresh_date(v, cur), vid))
    new.sort(reverse=True)         # jamais relevées : les plus récentes d'abord
    old.sort()                     # puis les données les plus anciennes
    return [vid for _, vid in new] + [vid for _, vid in old]


def oldest_age(videos, views, today):
    """Âge en jours de la donnée YouTube la plus ancienne du site (indicateur de conformité : doit rester sous 30)."""
    worst, who = -1, ""
    for vid, v in videos.items():
        cur = views.get(vid)
        d = days_between(today, fresh_date(v, cur) if cur else (v.get("added") or ""))
        if d > worst and d < 10 ** 5:
            worst, who = d, vid
    return worst, who


def make_gone(v, today):
    for k in [k for k in v if k not in KEEP_WHEN_GONE]:
        del v[k]
    v["gone"] = today


def apply_items(items, batch, videos, views, today):
    """Range le résultat d'un appel. -> (nb rafraîchies, nb disparues)"""
    seen, gone = set(), 0
    for it in items:
        vid = it["id"]
        v = videos.get(vid)
        if v is None:
            continue
        sn, cd, st, stats = it.get("snippet") or {}, it.get("contentDetails") or {}, it.get("status") or {}, it.get("statistics") or {}
        if st.get("privacyStatus") == "private":
            continue                                       # traitée comme disparue plus bas
        seen.add(vid)
        v.pop("gone", None)
        if sn.get("title"):
            v["title"] = sn["title"]
        if sn.get("channelTitle"):
            v["channel"] = sn["channelTitle"]
        if sn.get("channelId") and not v.get("channel_id"):
            v["channel_id"] = sn["channelId"]
        dur = F.iso_duration(cd.get("duration", ""))
        if dur is not None:
            v["duration"] = dur
        if "embeddable" in st:
            v["embeddable"] = st["embeddable"]
        n = stats.get("viewCount")
        views[vid] = {"v": int(n) if n is not None and str(n).isdigit() else -1, "t": today, "m": today}      # -1 : nombre de vues masqué
    for vid in batch:
        if vid not in seen and vid in videos:
            if not videos[vid].get("gone"):
                gone += 1
            make_gone(videos[vid], today)
            views[vid] = {"v": -1, "t": today, "m": today}
    return len(seen), gone


def main():
    ap = argparse.ArgumentParser(description="Rafraîchit vues, titres et durées (data/views.json, data/videos.json).")
    ap.add_argument("--max-calls", type=int, default=600, help="appels API au maximum (1 appel = 50 vidéos = 1 unité de quota)")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    videos = C.load_json(C.VIDEOS_FILE)
    views = C.load_json(C.VIEWS_FILE)
    today = C.today()
    todo = due_list(videos, views, today)
    n_new = sum(1 for vid in todo if vid not in views)
    n_meta = sum(1 for vid in todo if vid in views and days_between(today, views[vid].get("m") or videos[vid].get("added") or "") >= META_DAYS)
    print(f"{len(todo)} vidéo(s) à relever ({n_new} jamais relevées, {n_meta} dont titre/durée à rafraîchir), {C.base_summary(videos)}.")
    worst, who = oldest_age(videos, views, today)
    if worst >= 0:
        print(f"Donnée YouTube la plus ancienne du site : {worst} jour(s) (limite des conditions d'utilisation : 30)"
              + ("  ⚠ à rattraper : relance avec --max-calls plus grand" if worst >= 29 else "") + ".")
    todo = todo[: args.max_calls * 50]
    calls = (len(todo) + 49) // 50
    print(f"Ce lancement : {len(todo)} vidéo(s) = {calls} appel(s) = {calls} unité(s) de quota.")
    if args.dry_run or not todo:
        return 0
    key = C.api_key()
    if not key:
        print("Pas de clé d'API YouTube (variable YOUTUBE_API_KEY ou fichier tools/.youtube_key) : relevé ignoré.", file=sys.stderr)
        return 0
    api = F.Api(key)
    done, gone_total, dirty = 0, 0, False

    def save(all_files=True):
        C.save_json(C.VIEWS_FILE, views)
        if dirty and all_files:
            C.save_json(C.VIDEOS_FILE, videos)

    try:
        for i in range(0, len(todo), 50):
            batch = todo[i:i + 50]
            part = "snippet,contentDetails,status,statistics"
            data = api.get("videos", part=part, id=",".join(batch))
            items = data.get("items", [])
            if not items:                                  # aucune vidéo sur 50 : panne passagère possible, on redemande une fois
                time.sleep(2)
                items = api.get("videos", part=part, id=",".join(batch)).get("items", [])
            ok, gone = apply_items(items, batch, videos, views, today)
            dirty = True
            gone_total += gone
            done += len(batch)
            if (i // 50) % 100 == 99:
                save()
                print(f"  {done}/{len(todo)}…", flush=True)
    except SystemExit as e:                       # quota épuisé : on garde ce qui est fait
        save()
        print(f"Quota atteint après {done} vidéo(s) : reprise au prochain lancement.", file=sys.stderr)
        return e.code or 3
    finally:
        save()
    print(f"Terminé : {done} vidéo(s) relevées" + (f", dont {gone_total} disparue(s) de YouTube (retirées du site)" if gone_total else "")
          + ". Fichiers : data/views.json, data/videos.json")
    worst, _ = oldest_age(videos, views, today)
    if worst >= 0:
        print(f"Donnée YouTube la plus ancienne : {worst} jour(s).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
