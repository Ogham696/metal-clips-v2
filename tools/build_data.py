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
                "ID METAL ARCHIVES", "STYLE FROM SOURCES", "COUNTRY", "DATE", "DURATION"]
SHORT_COLUMNS = ["SHORT'S URL", "TITLE", "CHANNEL", "BAND", "ID METAL ARCHIVES", "DATE", "DURATION"]
MAX_SHORTS = 500
SHORTS_DAYS = 7        # on ne propose que les Shorts des 7 derniers jours, jamais plus
BAND_COLUMNS = ["ID metal-archives", "Band", "Country of origin", "Location", "Formed in", "Genre", "Themes",
                "Status", "Years active", "Label", "URL Logo"]


def main():
    recs = C.records()
    ma_cache = C.load_json(C.MA_CACHE_FILE)
    band_ids = C.load_json(C.BAND_IDS_FILE)
    channels = C.load_json(C.CHANNELS_FILE)

    # ---- clips.csv
    shown = [r for r in recs if r["status"] == "ok"]
    C.DATA.mkdir(parents=True, exist_ok=True)
    with open(C.CLIPS_CSV, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(CLIP_COLUMNS)
        for r in shown:
            ma = ma_cache.get(r["ma_id"]) if r["ma_id"] else None
            band = (ma or {}).get("name") if ma and not ma.get("error") and ma.get("name") else r["band"]
            w.writerow([band, r["song"], r["feat"], "", f"https://www.youtube.com/watch?v={r['id']}", r["kind"], r["channel"],
                        r["ma_id"], "", "", C.fmt_date_fr(r["published"]), C.fmt_duration(r["duration"])])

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
    amb = {k: v for k, v in band_ids.items() if v.get("how") in ("ambiguous", "unconfirmed")}
    amb.update({k: v for k, v in band_ids.items() if v.get("flag")})
    pending = [k for k, v in amb.items() if k not in parse_band_keys()]
    out.append(f"## Groupes à choisir ou à confirmer (homonymes, ou morceau non retrouvé) : choisis le bon ({len(pending)})  ->  groupe | NOM | ID")
    for k in sorted(pending):
        v = amb[k]
        out.append(f"# {v['name']} :")
        if v.get("note"):
            out.append(f"#    ({v['note']})")
        for c in v.get("candidates", []):
            out.append(f"#    {c['id']}  {c['country']}  {c['genre']}  [{c.get('status', '?')}, {c.get('years') or c.get('formed') or '?'}]")
        one = v.get("candidates", [])
        out.append(f"groupe | {v['name']} | {one[0]['id'] if v.get('how') == 'unconfirmed' and len(one) == 1 else ''}")
    out.append("")
    smart = sorted(((v["name"], v) for k, v in band_ids.items() if v.get("how") in ("song", "status") and k not in parse_band_keys()),
                   key=lambda t: t[0].lower())
    out.append(f"## Groupes confirmés automatiquement (morceau retrouvé) ({len(smart)}) : à vérifier si tu as un doute  ->  groupe | NOM | bon ID")
    for n, v in smart[:300]:
        out.append(f"# {n} -> ID {v['id']} ({v.get('country', '')}) : {v.get('note', '')}")
    out.append("")
    none = sorted(v["name"] for k, v in band_ids.items() if v.get("how") == "none" and k not in parse_band_keys())
    out.append(f"## Groupes introuvables sur Metal Archives ({len(none)}) : absents, ou orthographe différente ?")
    out.append("# Si le groupe existe sous un autre nom :  groupe | NOM_DU_TITRE | ID     ;  s'il n'y est pas, rien à faire.")
    for n in none[:400]:
        out.append(f"# {n}")
    out.append("")
    ign = [r for r in recs if r["status"] == "ignored" and not r["forced"]]
    out.append(f"## Vidéos ignorées automatiquement ({len(ign)}) : trailers, interviews, Shorts…  ->  pour en garder une : VIDEO | Groupe | Titre")
    for r in ign[:300]:
        out.append(f"# {r['ignore']:<13} {r['title']}   [{r['channel']}]  {r['id']}")
    C.REVIEW_FILE.write_text("\n".join(out) + "\n", encoding="utf-8")

    n_id = sum(1 for r in shown if r["ma_id"])
    print(f"{len(shown)} clips ({n_id} liés à Metal Archives), {len(review)} titres à vérifier, "
          f"{len(pending)} homonymes, {len(ign)} vidéos ignorées. Fichiers : data/clips.csv, data/bands.csv, data/to_review.txt")
    return 0


def parse_band_keys():
    return C.parse_corrections()[1].keys()


if __name__ == "__main__":
    sys.exit(main())
