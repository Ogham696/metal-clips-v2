#!/usr/bin/env python3
"""
Où sont passées les vidéos d'une chaîne ? Compare ce qui est en base avec ce que le site affiche.

    python diag_channel.py earMUSIC                      # bilan de la chaîne dont le nom contient « earMUSIC »
    python diag_channel.py earMUSIC --find "once human"  # + liste des vidéos dont le titre contient ce texte, avec leur état
    python diag_channel.py earMUSIC --review 60          # + liste des titres illisibles (pour trouver les formats à apprendre)
    python diag_channel.py earMUSIC --yt                 # + compare avec le total annoncé par YouTube (coûte 1 unité de quota)

Ne modifie rien.
"""
import argparse
import collections
import sys
import unicodedata

import mc_common as C


def _plain(t):
    return "".join(c for c in unicodedata.normalize("NFD", str(t or "").lower()) if not unicodedata.combining(c))


def show_tracking(want):
    """Ce que dit le suivi des chaînes de groupes (data/band_channels.json) pour ce nom."""
    st = C.load_json(C.BAND_CHANNELS_FILE, {}) or {}
    hits = {b: s for b, s in st.items() if _plain(want) in _plain(s.get("name")) or want == b.lower() or want == str(s.get("id", "")).lower()}
    print(f"Suivi des chaînes de groupes pour « {want} » : {len(hits)} entrée(s)")
    for b, s in hits.items():
        print(f"  groupe {b} · {s.get('name')} · état : {s.get('status')} · source : {s.get('source')}")
        print(f"      adresse : {s.get('url')}  ·  chaîne : {s.get('id') or '?'}  ·  historique complet fait : {bool(s.get('full_done'))}  ·  dernier passage : {s.get('last_run') or '?'}")
        for k in ("note", "error", "title"):
            if s.get(k):
                print(f"      {k} : {str(s[k])[:160]}")
    if not hits:
        print("  (aucune : la chaîne n'est pas dans le suivi. Soit Metal Archives n'a pas d'adresse YouTube pour ce groupe, soit elle a été ignorée.)")
    print()


def main():
    ap = argparse.ArgumentParser(description="Bilan des vidéos d'une chaîne : en base, affichées, ignorées, à vérifier.")
    ap.add_argument("chaine", help="nom (ou partie du nom) de la chaîne YouTube, ou son identifiant UC…")
    ap.add_argument("--find", default="", help="liste les vidéos dont le titre contient ce texte")
    ap.add_argument("--review", type=int, nargs="?", const=40, default=0, metavar="N", help="liste N titres illisibles de la chaîne (40 par défaut)")
    ap.add_argument("--yt", action="store_true", help="compare avec le total annoncé par YouTube (1 unité de quota)")
    a = ap.parse_args()

    videos = C.load_json(C.VIDEOS_FILE)
    want = a.chaine.lower()
    show_tracking(want)
    mine = {i: v for i, v in videos.items() if want in (v.get("channel") or "").lower() or want == (v.get("channel_id") or "").lower()}
    if not mine:
        print(f"Aucune vidéo en base pour une chaîne contenant « {a.chaine} ».")
        return
    names = collections.Counter(v.get("channel") for v in mine.values())
    print("Chaîne(s) trouvée(s) :", ", ".join(f"{n} ({c})" for n, c in names.most_common()))

    recs = {r["id"]: r for r in C.records()}
    shown = review = nogroup = 0
    ign = collections.Counter()
    for i, v in mine.items():
        r = recs.get(i)
        if not r:
            continue
        if r["status"] == "ok":
            shown += 1
            nogroup += 0 if r["ma_id"] else 1
        elif r["status"] == "review":
            review += 1
        else:
            ign[r["ignore"] or "ignorée"] += 1
    n = len(mine)
    print(f"\nEn base                       : {n}")
    print(f"  affichées sur le site       : {shown}   (dont {nogroup} sans groupe pour l'instant)")
    print(f"  titres illisibles (review)  : {review}")
    print(f"  ignorées                    : {sum(ign.values())}")
    for k, c in ign.most_common():
        print(f"      {c:5d}  {k}")

    if a.find:
        t = a.find.lower()
        hits = [(i, v) for i, v in mine.items() if t in (v.get("title") or "").lower()]
        print(f"\nTitres contenant « {a.find} » : {len(hits)}")
        for i, v in sorted(hits, key=lambda x: x[1].get("published", ""), reverse=True)[:60]:
            r = recs.get(i, {})
            etat = {"ok": "affichée" + (f" → groupe {r.get('ma_id')}" if r.get("ma_id") else " (sans groupe)"), "review": "TITRE ILLISIBLE"}.get(r.get("status"), "ignorée : " + str(r.get("ignore")))
            print(f"  {v.get('published', '')[:10]}  {etat:38s} {v.get('title')}  [{i} · {v.get('channel')}{' · via ' + v['via'] if v.get('via') else ''}]")

    if a.review:
        bad = [(i, v) for i, v in mine.items() if (recs.get(i) or {}).get("status") == "review"]
        bad.sort(key=lambda x: x[1].get("published", ""), reverse=True)
        print(f"\nTitres illisibles ({len(bad)} au total), les {min(a.review, len(bad))} plus récents :")
        for i, v in bad[:a.review]:
            print(f"  {v.get('published', '')[:10]}  {v.get('title')}")

    if a.yt:
        import fetch_channels as F
        key = C.api_key()
        if not key:
            print("\nPas de clé d'API : impossible de comparer avec YouTube.")
            return
        cid = next((v.get("channel_id") for v in mine.values() if v.get("channel_id")), "")
        data = F.Api(key).get("channels", part="statistics", id=cid)
        stat = ((data.get("items") or [{}])[0]).get("statistics", {})
        print(f"\nYouTube annonce {stat.get('videoCount', '?')} vidéos pour cette chaîne (Shorts, directs et vidéos terminées compris).")
        print("Écart avec la base :", int(stat.get("videoCount", 0) or 0) - n, "(un petit écart est normal : vidéos privées ou supprimées entre-temps)")


if __name__ == "__main__":
    sys.exit(main())
