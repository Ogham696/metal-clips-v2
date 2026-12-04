#!/usr/bin/env python3
"""
Fabrique les fichiers lus par le site à partir de la base de vidéos :

    data/clips.csv      les clips (groupe, titre, lien, type, date, durée, ID Metal Archives…)
    data/shorts.csv     les Shorts YouTube des chaînes (fil vertical de l'accueil)
    data/bands.csv      les groupes saisis à la main (input/extra_bands.csv) ; les autres viennent de Metal Archives
    data/to_review.txt  ce qui demande ton coup d'œil (titres illisibles, homonymes, vidéos ignorées…)

Rapide et sans réseau : peut être relancé n'importe quand (après une correction dans input/corrections.txt, par exemple).
"""
import csv
import datetime as dt
import re
import sys

import mc_common as C
import mc_identify as I

CLIP_COLUMNS = ["BAND", "SONG", "FEAT", "EXTRA INFO", "CLIP'S URL", "VIDEO'S TYPE", "CHANNEL",
                "ID METAL ARCHIVES", "STYLE FROM SOURCES", "COUNTRY", "DATE", "DURATION",
                "VIEWS", "VIEWS DATE", "ALT OF", "VERSIONS"]
# ordre de préférence entre les versions d'une même chanson : la première est affichée, les autres sont « autres versions »
KIND_ORDER = {"Official Video": 0, "Lyric Video": 1, "Visualizer": 2, "Video": 3, "Audio": 4, "Playthrough": 5, "Live": 6}
SHORT_COLUMNS = ["SHORT'S URL", "TITLE", "CHANNEL", "BAND", "ID METAL ARCHIVES", "DATE", "DURATION"]
MAX_SHORTS = 500
SHORTS_DAYS = 7        # on ne propose que les Shorts des 7 derniers jours, jamais plus
BAND_COLUMNS = ["ID metal-archives", "Band", "Country of origin", "Location", "Formed in", "Genre", "Themes",
                "Status", "Years active", "Label", "URL Logo", "Spotify", "YouTube", "Facebook", "Instagram", "Twitter", "TikTok", "Bandcamp", "Website"]


def main():
    recs = C.records()
    ma_cache = C.load_json(C.MA_CACHE_FILE)
    links = C.load_json(C.LINKS_FILE)
    names = C.load_json(C.NAMES_FILE)
    channels = C.load_json(C.CHANNELS_FILE)
    views = C.load_json(C.VIEWS_FILE)

    # ---- clips.csv
    shown = [r for r in recs if r["status"] == "ok"]

    # ---- doublons : même groupe + même chanson = une seule vidéo mise en avant, les autres deviennent « autres versions »
    def nviews(r):
        return (views.get(r["id"]) or {}).get("v", -1)

    groups = {}
    for r in shown:
        sk = I.key(r["song"])
        if sk:
            groups.setdefault((r["ma_id"] or "n:" + I.key(r["band"]), sk), []).append(r)
    alt_of, n_alts = {}, {}
    for members in groups.values():
        if len(members) < 2:
            continue
        members.sort(key=lambda r: (KIND_ORDER.get(r["kind"], 3), -nviews(r), r["published"] or "", r["id"]))
        main = members[0]
        for r in members[1:]:
            alt_of[r["id"]] = main["id"]
        n_alts[main["id"]] = len(members) - 1
    C.DATA.mkdir(parents=True, exist_ok=True)
    with open(C.CLIPS_CSV, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(CLIP_COLUMNS)
        for r in shown:
            ma = ma_cache.get(r["ma_id"]) if r["ma_id"] else None
            band = (ma or {}).get("name") if ma and not ma.get("error") and ma.get("name") else r["band"]
            w.writerow([band, r["song"], r["feat"], "", f"https://www.youtube.com/watch?v={r['id']}", r["kind"], r["channel"],
                        r["ma_id"], "", "", C.fmt_date_fr(r["published"]), C.fmt_duration(r["duration"]),
                        nviews(r) if nviews(r) >= 0 else "", (views.get(r["id"]) or {}).get("t", "") if nviews(r) >= 0 else "",
                        f"https://www.youtube.com/watch?v={alt_of[r['id']]}" if r["id"] in alt_of else "", n_alts.get(r["id"], "")])

    # ---- shorts.csv : les Shorts (liste officielle YouTube), pour le fil vertical de l'accueil
    cutoff = (dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=SHORTS_DAYS)).strftime("%Y-%m-%dT%H:%M:%SZ")
    hashtags = re.compile(r"\s*#\w+")
    with open(C.DATA / "shorts.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(SHORT_COLUMNS)
        n_short = 0
        for r in recs:
            if not r["short"] or r["forced"] or not r["embeddable"] or n_short >= MAX_SHORTS or (r["published"] or "") < cutoff:
                continue
            title = hashtags.sub("", r["title"]).strip(" -|") or r["title"]
            ma = ma_cache.get(r["ma_id"]) if r["ma_id"] else None
            band = (ma or {}).get("name") if ma and not ma.get("error") and ma.get("name") else r["band"]
            w.writerow([f"https://www.youtube.com/shorts/{r['id']}", title, r["channel"], band, r["ma_id"],
                        C.fmt_date_fr(r["published"]), C.fmt_duration(r["duration"])])
            n_short += 1

    # ---- bands.csv : seulement les groupes saisis à la main (absents de Metal Archives)
    extra = C.INPUT / "extra_bands.csv"
    rows = []
    if extra.exists():
        with open(extra, newline="", encoding="utf-8-sig") as f:
            rows = list(csv.DictReader(f))
    with open(C.BANDS_CSV, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(BAND_COLUMNS)
        for r in rows:
            low = {I.key(k): v for k, v in r.items() if k}
            w.writerow([low.get(I.key(c), "") for c in BAND_COLUMNS])

    # ---- to_review.txt
    out = ["# À vérifier. Recopie les lignes utiles dans input/corrections.txt en les complétant, puis relance update_all.",
           "# (les lignes commençant par # sont des informations)", ""]
    review = [r for r in recs if r["status"] == "review"]
    out.append(f"## Titres que je n'ai pas su lire ({len(review)})  ->  VIDEO | Groupe | Titre | ID Metal Archives (facultatif)")
    for r in review[:300]:
        out.append(f"# {r['title']}   [{r['channel']}]")
        out.append(f"{r['id']} | {r['band']} | {r['song']} |")
    out += ["", ]
    # ---- À confirmer : vidéos dont le groupe est trouvé sur Metal Archives mais la chanson non (aucun lien tant que tu n'as pas confirmé)
    todo_by_name = {}
    for r in recs:
        if r["status"] == "ok" and not r["ma_id"] and r["link"] == "todo":
            todo_by_name.setdefault(I.key(r["band"]), []).append(r)
    out.append(f"## À confirmer ({sum(len(v) for v in todo_by_name.values())} vidéos, {len(todo_by_name)} groupes) : groupe trouvé sur Metal Archives mais chanson non retrouvée -> interface : python tools/review.py")
    for k, v in sorted(todo_by_name.items(), key=lambda kv: -len(kv[1]))[:300]:
        cands = (names.get(k) or {}).get("cands", [])
        out.append(f"# {v[0]['band']} ({len(v)} vidéos) :")
        for c in cands:
            out.append(f"#    {c['id']}  {c.get('country', '')}  {c.get('genre', '')}  [{c.get('status', '?')}, {c.get('years') or c.get('formed') or '?'}]")
    out.append("")
    smart = sum(1 for r in recs if r["status"] == "ok" and r["link"] == "song")
    out.append(f"## Vidéos confirmées par chanson : {smart}")
    out.append("")
    nogroup = {}
    for r in recs:
        if r["status"] == "ok" and not r["ma_id"] and r["link"] != "todo":
            k = I.key(r["band"])
            if k in names and not names[k].get("cands"):
                nogroup.setdefault(k, []).append(r)
    out.append(f"## Groupes introuvables sur Metal Archives ({len(nogroup)}) : absents, ou orthographe différente ? (réessayé chaque semaine) -> fiche à la main dans l'interface")
    for k, v in sorted(nogroup.items(), key=lambda kv: -len(kv[1]))[:400]:
        out.append(f"# {v[0]['band']} ({len(v)} vidéos)")
    out.append("")
    ign = [r for r in recs if r["status"] == "ignored" and not r["forced"]]
    out.append(f"## Vidéos ignorées automatiquement ({len(ign)}) : trailers, interviews, Shorts…  ->  pour en garder une : VIDEO | Groupe | Titre")
    for r in ign[:300]:
        out.append(f"# {r['ignore']:<13} {r['title']}   [{r['channel']}]  {r['id']}")
    C.REVIEW_FILE.write_text("\n".join(out) + "\n", encoding="utf-8")

    n_id = sum(1 for r in shown if r["ma_id"])
    print(f"{len(shown) - len(alt_of)} clips affichés + {len(alt_of)} autres versions ({n_id} liés à Metal Archives), {len(review)} titres à vérifier, "
          f"{sum(len(v) for v in todo_by_name.values())} vidéos à confirmer, {len(ign)} vidéos ignorées. Fichiers : data/clips.csv, data/bands.csv, data/to_review.txt")
    return 0


if __name__ == "__main__":
    sys.exit(main())
