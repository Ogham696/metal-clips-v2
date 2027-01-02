#!/usr/bin/env python3
"""
Interface de revue, sur ton PC :  python tools/review.py

Ouvre une page dans le navigateur pour :
  - confirmer le groupe des vidéos « À confirmer » (groupe trouvé sur Metal Archives, chanson non retrouvée) :
    on choisit le bon groupe pour les vidéos cochées, ou on cherche / colle un ID à la main ;
  - lier à la main les vidéos des groupes introuvables sur Metal Archives ;
  - corriger le groupe / le titre / l'ID d'une vidéo, ou l'ignorer ;
  - remettre en jeu une vidéo ignorée ;
  - créer ou modifier la fiche d'un groupe absent de Metal Archives (pays, ville, année, genre, thèmes, statut, logo…) ;
  - gérer les profils des amis et leurs favoris (groupes, styles, pays) : data/profiles.json.

Les liens vidéo → groupe sont écrits dans data/links.json ; les corrections de titres dans input/corrections.txt ; les fiches manuelles
dans input/extra_bands.csv (fichiers que tu peux aussi éditer à la main).
Quand tu as fini :  python tools/update_all.py --push      (Ctrl+C ici pour arrêter l'interface)
"""
import argparse
import csv
import http.server
import json
import re
import sys
import threading
import unicodedata
import webbrowser
from pathlib import Path
from urllib.parse import urlparse

import build_data
import mc_common as C
import mc_identify as I
import merge_band
from import_old import EXTRA_COLUMNS

HTML = Path(__file__).with_name("review.html")
CORR = C.INPUT / "corrections.txt"
EXTRA = C.INPUT / "extra_bands.csv"
_getter = {}


def clean(v):
    return re.sub(r"[|\r\n]+", " ", str(v or "")).strip()


# ---------------------------------------------------------------- corrections.txt
def _fields(line):
    s = line.strip()
    if not s or s.startswith("#"):
        return None
    return [x.strip() for x in s.split("|")]


def rewrite(match, new=None):
    lines = CORR.read_text(encoding="utf-8-sig").splitlines() if CORR.exists() else []
    kept = [l for l in lines if not ((f := _fields(l)) and match(f))]
    if new:
        kept.append(new)
    CORR.parent.mkdir(parents=True, exist_ok=True)
    CORR.write_text("\n".join(kept) + "\n", encoding="utf-8")


def is_band_line(f, key):
    return f[0].lower() in ("groupe", "group", "band") and len(f) > 1 and I.key(f[1]) == key


def save_video(d):
    vid = C.video_id_of(d.get("id", ""))
    if not vid:
        raise ValueError("vidéo inconnue")
    match = lambda f: not f[0].lower() in ("groupe", "group", "band") and C.video_id_of(f[0]) == vid
    if d.get("remove"):
        rewrite(match)
    elif d.get("ignore"):
        rewrite(match, f"{vid} | ignorer")
    else:
        band, song = clean(d.get("band")), clean(d.get("song"))
        if not band or not song:
            raise ValueError("groupe et titre obligatoires")
        mid = ma_id_of(d.get("ma_id"))
        rewrite(match, f"{vid} | {band} | {song} | {mid}" if mid else f"{vid} | {band} | {song} |")


def ma_id_of(text):
    """Accepte « 3540 », « X-monbandlocal », « aucun » ou une adresse Metal Archives."""
    t = clean(text)
    m = re.search(r"/bands/[^/\s]*/(\d+)", t)
    if m:
        return m.group(1)
    if t.lower() in ("aucun", "none", "non"):
        return "aucun"
    return t


def save_band(d):
    name, key = clean(d.get("name")), I.key(d.get("name", ""))
    if not key:
        raise ValueError("nom manquant")
    match = lambda f: is_band_line(f, key)
    if d.get("remove"):
        rewrite(match)
        return
    mid = ma_id_of(d.get("id"))
    if not mid:
        raise ValueError("ID manquant")
    rewrite(match, f"groupe | {name} | {mid}")


# ---------------------------------------------------------------- liens vidéo -> groupe (data/links.json)
def unlinked_ids(key):
    """Vidéos de ce nom de groupe qui n'ont pas (encore) de groupe."""
    return [r["id"] for r in C.records() if r["status"] == "ok" and not r["ma_id"] and I.key(r["band"]) == key]


def link_videos(d):
    mid = ma_id_of(d.get("ma_id"))
    if not mid or mid.lower() == "aucun":
        raise ValueError("ID manquant")
    ids = list(dict.fromkeys(d.get("ids") or []))
    if d.get("rest") and d.get("key"):
        skip = set(d.get("skip") or [])           # vidéos affichées mais décochées : on n'y touche pas
        ids += [i for i in unlinked_ids(d["key"]) if i not in ids and i not in skip]
    if not ids:
        raise ValueError("aucune vidéo cochée")
    links = C.load_json(C.LINKS_FILE)
    for vid in ids:
        links[vid] = {"id": mid, "how": "manual", "t": C.today()}
    C.save_json(C.LINKS_FILE, links)
    return len(ids)


def unlink_videos(d):
    """Retire le lien d'une ou plusieurs vidéos (elles seront revérifiées au prochain passage)."""
    links = C.load_json(C.LINKS_FILE)
    ids = set(d.get("ids") or [])
    if d.get("key"):
        ids |= {r["id"] for r in C.records() if I.key(r["band"]) == d["key"] and (links.get(r["id"]) or {}).get("how") == "manual"}
    for vid in ids:
        links.pop(vid, None)
    C.save_json(C.LINKS_FILE, links)
    return len(ids)


def group_videos(d):
    """Toutes les vidéos non liées d'un nom de groupe (onglet Sans groupe, à l'ouverture d'un groupe) + ses candidats Metal Archives s'il y en a."""
    key = d.get("key") or ""
    out = []
    for r in C.records():
        if r["status"] == "ok" and r["band"] and not r["ma_id"] and I.key(r["band"]) == key:
            out.append({"id": r["id"], "title": r["title"], "song": r["song"], "channel": r["channel"], "published": (r["published"] or "")[:10]})
    out.sort(key=lambda v: v["published"], reverse=True)
    cands = [{x: c.get(x, "") for x in ("id", "name", "country", "genre", "status", "years", "formed")}
             for c in (C.load_json(C.NAMES_FILE).get(key) or {}).get("cands", [])]
    return {"vids": out, "cands": cands}


def inspect(d):
    q = I.key(d.get("query", ""))
    if len(q) < 2:
        return []
    out = []
    for r in C.records():
        if r["status"] == "ok" and q in I.key(r["band"]):
            out.append({"id": r["id"], "title": r["title"], "band": r["band"], "ma_id": r["ma_id"], "link": r["link"]})
            if len(out) >= 60:
                break
    return out


# ---------------------------------------------------------------- groupes hors Metal Archives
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


def slug(name):
    s = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "-", s).strip("-") or "groupe"


def save_extra(d):
    rows = read_extra()
    name = clean(d.get("Band"))
    if not name:
        raise ValueError("nom du groupe obligatoire")
    bid = clean(d.get("ID metal-archives"))
    if not bid:
        base = "X-" + slug(name)
        bid, n = base, 1
        used = {r.get("ID metal-archives") for r in rows}
        while bid in used:
            n += 1
            bid = f"{base}-{n}"
    row = {c: clean(d.get(c)) for c in EXTRA_COLUMNS}
    row["ID metal-archives"] = bid
    for i, r in enumerate(rows):
        if r.get("ID metal-archives") == bid:
            rows[i] = row
            break
    else:
        rows.append(row)
    write_extra(rows)
    if d.get("link_ids") or d.get("link_rest"):          # les vidéos cochées pointent désormais vers cette fiche
        link_videos({"ids": d.get("link_ids") or [], "key": d.get("link_key", ""), "rest": d.get("link_rest"),
                     "skip": d.get("link_skip") or [], "ma_id": bid})
    return bid


def delete_extra(d):
    write_extra([r for r in read_extra() if r.get("ID metal-archives") != d.get("id")])


# ---------------------------------------------------------------- Metal Archives (recherche à la demande)
def ma_search(d):
    import resolve_bands as R
    q = clean(d.get("query"))
    mid = ma_id_of(q)
    if "get" not in _getter:
        _getter["get"] = R.polite(R.make_getter(), 1.0)
    get = _getter["get"]
    if re.fullmatch(r"\d+", mid):
        cands = [{"id": mid, "name": "ID " + mid, "genre": "", "country": ""}]
    else:
        cands = R.search(get, q)[:12]
    for c in cands:
        try:
            R.band_details(get, c)
        except Exception as e:      # noqa: BLE001
            c["error"] = str(e)
    return cands


# ---------------------------------------------------------------- profils (data/profiles.json)
PROFILES = C.DATA / "profiles.json"


def _fold(x):
    return re.sub(r"[^a-z0-9]+", " ", unicodedata.normalize("NFKD", str(x or "")).encode("ascii", "ignore").decode().lower()).strip()


def load_profiles():
    d = C.load_json(PROFILES)
    lst = d.get("profiles") if isinstance(d, dict) else None
    return [p for p in (lst or []) if isinstance(p, dict) and p.get("id")]


def write_profiles(lst):
    lines = [json.dumps(p, ensure_ascii=False, separators=(",", ":")) for p in lst]
    tmp = PROFILES.with_suffix(".tmp")
    tmp.write_text('{"profiles":[\n' + ",\n".join(lines) + "\n]}\n", encoding="utf-8")
    tmp.replace(PROFILES)


def band_table():
    """ID -> {id, name, country, genre} d'après data/bands.csv (les groupes du site)."""
    out = {}
    if C.BANDS_CSV.exists():
        with open(C.BANDS_CSV, encoding="utf-8-sig", newline="") as f:
            for r in csv.DictReader(f):
                i = (r.get("ID metal-archives") or "").strip()
                if i:
                    out[i] = {"id": i, "name": r.get("Band", ""), "country": r.get("Country of origin", ""), "genre": r.get("Genre", "")}
    return out


def profiles_state():
    bt = band_table()
    countries = sorted({b["country"] for b in bt.values() if b["country"]})
    genres = {}
    for b in bt.values():
        for g in re.split(r"[/,]+", b["genre"]):
            g = g.strip()
            if g:
                genres[g] = genres.get(g, 0) + 1
    out = []
    for p in load_profiles():
        out.append({"id": p["id"], "pseudo": p.get("pseudo", ""), "bands": [str(b) for b in p.get("bands", [])],
                    "styles": p.get("styles", []), "countries": p.get("countries", []),
                    "bandNames": {str(b): (bt.get(str(b)) or {}).get("name", "ID " + str(b)) for b in p.get("bands", [])}})
    return {"list": out, "countries": countries, "genres": [g for g, _ in sorted(genres.items(), key=lambda kv: -kv[1])[:150]]}


def profile_find(d):
    q = _fold(d.get("query"))
    if len(q) < 2:
        return []
    hits = [b for b in band_table().values() if q in _fold(b["name"])]
    hits.sort(key=lambda b: (_fold(b["name"]) != q, not _fold(b["name"]).startswith(q), len(b["name"])))
    return hits[:15]


def profile_save(d):
    pseudo = clean(d.get("pseudo"))
    if not pseudo:
        raise ValueError("pseudo manquant")
    lst = load_profiles()
    pid = clean(d.get("id")) or slug(pseudo)
    exists = next((p for p in lst if p["id"] == pid), None)
    if d.get("new") and exists:
        raise ValueError(f"l'identifiant « {pid} » existe déjà")
    bands, seen = [], set()
    for b in d.get("bands") or []:
        b = clean(b)
        if b and b not in seen:
            seen.add(b); bands.append(b)
    styles = []
    for x in d.get("styles") or []:
        g = clean(x.get("genre"))
        if g:
            styles.append({"genre": g, "keywords": [k for k in (clean(k) for k in x.get("keywords") or []) if k]})
    countries = sorted({clean(c) for c in d.get("countries") or [] if clean(c)})
    prof = {"id": pid, "pseudo": pseudo, "bands": bands, "styles": styles, "countries": countries}
    if exists:
        lst = [prof if p["id"] == pid else p for p in lst]
    else:
        lst.append(prof)
    write_profiles(lst)
    return {"id": pid}


def profile_delete(d):
    write_profiles([p for p in load_profiles() if p["id"] != clean(d.get("id"))])
    return {}


# ---------------------------------------------------------------- Metalstorm (clips listés sur metalstorm.net, collés à la main)
MS_MD = re.compile(r"^\s*\d+\s+\[(?P<band>[^\]]+)\]\([^)]*\)\s+-\s+\[(?P<song>.+?)\]\([^)]*video_id=(?P<vid>\d+)[^)]*\)(?P<rest>.*)$")
MS_PLAIN = re.compile(r"^\s*(?:\d+[\t .)]+)?(?P<band>[^\t|]+?)\s+-\s+(?P<song>[^\t|]+?)\s*(?:\t.*)?$")
YT_URL = re.compile(r"https?://(?:www\.|m\.|music\.)?(?:youtube\.com|youtu\.be)/\S+")


def yt_video_id(u):
    m = re.search(r"(?:[?&]v=|youtu\.be/|/shorts/|/embed/|/live/)([\w-]{11})", u or "")
    return m.group(1) if m else ""


def parse_ms(text):
    """Lignes collées depuis metalstorm.net (liens Markdown) ou « Groupe - Titre [| lien YouTube] » -> [{band, song, year, ms, yt}]."""
    out, seen = [], set()
    for line in (text or "").splitlines():
        if not line.strip() or line[:1] in " \t" or line.lstrip().startswith("["):
            continue                                    # lignes de style / réalisateur qui suivent une entrée
        my = YT_URL.search(line)
        yt = my.group(0) if my else ""
        m = MS_MD.match(line)
        if m:
            year = re.search(r"\[(\d{4})\]", m["rest"])
            row = {"band": m["band"].strip(), "song": m["song"].strip(), "year": year.group(1) if year else "", "ms": m["vid"], "yt": yt}
        else:
            m = None if "](" in line else MS_PLAIN.match(YT_URL.sub("", line).replace("|", "\t"))
            if not m:
                continue
            row = {"band": m["band"].strip(), "song": m["song"].strip(), "year": "", "ms": "", "yt": yt}
        key = (C.ident.key(row["band"]), C.ident.key(row["song"]))
        if key[0] and key[1] and key not in seen:
            seen.add(key)
            out.append(row)
    return out


def ms_analyse(d):
    rows = parse_ms(d.get("text"))
    K = C.ident.key
    bt = band_table()
    by_name = {}
    for b in bt.values():
        by_name.setdefault(K(b["name"]), []).append(b)
    recs = C.records()
    chans = C.load_json(C.BAND_CHANNELS_FILE)
    res = []
    for r in rows:
        bk, sk = K(r["band"]), K(r["song"])
        cands = by_name.get(bk, [])
        ids = {c["id"] for c in cands}
        mine = [x for x in recs if x.get("ma_id") in ids or K(x["band"]) == bk]

        def same(x):
            t = K(x["song"])
            return bool(sk) and (t == sk or (len(sk) > 3 and sk in t) or (len(t) > 3 and t in sk) or (len(sk) > 3 and sk in K(x["title"])))
        hit = [x for x in mine if same(x)]
        ok = [x for x in hit if x["status"] == "ok"]
        if ok:
            state, found = "present", {"id": ok[0]["id"], "title": ok[0]["title"]}
        elif hit:
            state, found = "filtre", {"id": hit[0]["id"], "title": hit[0]["title"], "why": hit[0]["status"]}
        else:
            state, found = ("absent" if mine or cands else "inconnu"), None
        row = dict(r, state=state, found=found, cands=[],
                   clips=[{"id": x["id"], "song": x["song"]} for x in mine if x["status"] == "ok"][:5])
        for c in cands[:6]:
            ch = [v.get("url") for k, v in chans.items() if (k == c["id"] or k.startswith(c["id"] + "+")) and v.get("url")]
            row["cands"].append(dict(c, channels=ch))
        res.append(row)
    return res


def ms_yt(d):
    """Lien YouTube d'un clip -> sa chaîne (1 unité de quota) + qui la suit déjà."""
    import urllib.request
    import band_channels as B
    u = clean(d.get("url"))
    vid = yt_video_id(u)
    if not vid:
        cu = B.channel_url(u)
        if not cu:
            raise ValueError("lien non reconnu : colle l'adresse d'une vidéo YouTube (ou d'une chaîne)")
        return {"channel_url": cu, "channel": "", "title": "", "known": ""}
    key = C.api_key()
    if not key:
        raise ValueError("clé YouTube absente (tools/.youtube_key)")
    with urllib.request.urlopen(f"https://www.googleapis.com/youtube/v3/videos?part=snippet&id={vid}&key={key}", timeout=20) as f:
        items = json.loads(f.read().decode("utf-8")).get("items") or []
    if not items:
        raise ValueError("vidéo introuvable ou privée")
    sn = items[0]["snippet"]
    cid = sn.get("channelId", "")
    known = ""
    for c in C.load_json(C.CHANNELS_FILE).values():
        if c.get("id") == cid:
            known = "chaîne de label déjà suivie : " + (c.get("title") or cid)
    for k, v in C.load_json(C.BAND_CHANNELS_FILE).items():
        if v.get("id") == cid:
            known = f"chaîne déjà suivie pour le groupe « {v.get('name', k)} » (ID {k}, statut {v.get('status', '?')})"
    return {"channel_url": f"https://www.youtube.com/channel/{cid}", "channel": sn.get("channelTitle", ""), "title": sn.get("title", ""),
            "published": (sn.get("publishedAt") or "")[:10], "known": known}


def ms_attach(d):
    """Ajoute une chaîne à un groupe en gardant ses chaînes actuelles (le même fichier que « Chaînes à vérifier »)."""
    bid, url = clean(d.get("id")), clean(d.get("url"))
    if not bid or not url:
        raise ValueError("groupe ou chaîne manquant")
    data = C.load_json(C.BAND_CHANNELS_FILE)
    mine = sorted(((k, v) for k, v in data.items() if (k == bid or k.startswith(bid + "+")) and v.get("url")),
                  key=lambda kv: int(kv[0].split("+")[1]) if "+" in kv[0] else 1)
    urls = [v["url"] for _, v in mine]
    if url not in urls:
        urls.append(url)
    return chan_set({"id": bid, "urls": urls, "name": d.get("name")})


# ---------------------------------------------------------------- état affiché
def state():
    recs = C.records()
    names = C.load_json(C.NAMES_FILE)
    links = C.load_json(C.LINKS_FILE)
    _, bc = C.parse_corrections()
    todo, nogroup, manual = {}, {}, {}
    for r in recs:
        if r["status"] != "ok" or not r["band"]:
            continue
        k = I.key(r["band"])
        if r["ma_id"]:
            if r["link"] == "manual" or k in bc:
                manual.setdefault(k, []).append(r)
        elif r["link"] == "todo":
            todo.setdefault(k, []).append(r)
        elif k in names and not names[k].get("cands"):
            nogroup.setdefault(k, []).append(r)
    vid = lambda r: {"id": r["id"], "title": r["title"], "channel": r["channel"], "band": r["band"], "song": r["song"],
                     "ma_id": r["ma_id"], "reason": r["ignore"] if isinstance(r["ignore"], str) else ""}

    def card(k, rs, with_cands):
        lk = lambda r: links.get(r["id"]) or {}
        sug = {}
        for r in rs:
            if lk(r).get("suggest"):
                sug[lk(r)["suggest"]] = sug.get(lk(r)["suggest"], 0) + 1
        cands = []
        if with_cands:
            for c in (names.get(k) or {}).get("cands", []):
                cands.append({**{x: c.get(x, "") for x in ("id", "name", "country", "genre", "status", "years", "formed")},
                              "suggest": c["id"] in sug})
        vs = [{"id": r["id"], "title": r["title"], "song": r["song"], "note": lk(r).get("note", ""), "ma_id": r["ma_id"],
               "suggest": lk(r).get("suggest", "")} for r in rs[:40]]
        return {"key": k, "name": rs[0]["band"], "n": len(rs), "videos": vs, "candidates": cands}

    out = {"titles": [vid(r) for r in recs if r["status"] == "review"][:400],
           "ignored": [vid(r) for r in recs if r["status"] == "ignored" and not r["forced"]][:400],
           "todo": [card(k, rs, True) for k, rs in sorted(todo.items(), key=lambda kv: -len(kv[1]))[:150]],
           "nogroup": [{"key": k, "name": rs[0]["band"], "n": len(rs), "todo": k in todo, "nc": len((names.get(k) or {}).get("cands", []))}
                       for k, rs in sorted({**nogroup, **{k: v for k, v in todo.items() if k not in nogroup}}.items(), key=lambda kv: (-len(kv[1]), kv[0]))],   # liste légère : les vidéos d'un groupe sont chargées à l'ouverture (group_videos)
           "decided": [], "extra": extra_rows(recs), "channels": band_channels_state(), "failed": failed_channels_state(), "merges": merge_state(recs), "vevo": vevo_state(), "profiles": profiles_state()}
    for k, rs in sorted(manual.items(), key=lambda kv: kv[1][0]["band"].lower()):
        c = card(k, rs, False)
        c.update({"id": rs[0]["ma_id"], "via_text": k in bc})
        out["decided"].append(c)
    out["counts"] = {"todo": sum(len(v) for v in todo.values()), "nogroup": sum(len(v) for v in nogroup.values()) + sum(len(v) for k, v in todo.items() if k not in nogroup)}
    out["names"] = sorted({r["band"] for r in recs if r["band"]}, key=str.lower)
    return out


def extra_rows(recs):
    """Fiches hors Metal Archives + nombre de vidéos liées et état de la chaîne suivie (colonnes de l'onglet)."""
    count = {}
    for r in recs:
        if r["status"] == "ok" and r["ma_id"]:
            count[r["ma_id"]] = count.get(r["ma_id"], 0) + 1
    chans = C.load_json(C.BAND_CHANNELS_FILE) or {}
    out = []
    for row in read_extra():
        bid = row.get("ID metal-archives", "")
        out.append({**row, "_videos": count.get(bid, 0), "_chan": (chans.get(bid) or {}).get("status", "")})
    return out


def band_channels_state():
    """Chaînes de groupes à vérifier (le nom du groupe n'est pas dans l'adresse ni dans le nom de la chaîne) et chaînes refusées."""
    out = []
    manual = {}                                           # chaînes encodées à la main (chaines_manuelles.txt) : ID, ID+2…
    for line in C.read_lines(merge_band.MANUAL_CHANNELS):
        p = [x.strip() for x in line.split("|")]
        if len(p) >= 2 and p[0] and p[1]:
            manual.setdefault(p[0].split("+")[0], []).append(p[1])
    for bid, st in C.load_json(C.BAND_CHANNELS_FILE).items():
        if st.get("status") in ("review", "refused"):
            out.append({"pending": manual.get(bid, []), "id": bid, "name": st.get("name", bid), "url": st.get("url", ""), "title": st.get("title", ""),
                        "note": st.get("note", ""), "source": st.get("source", ""), "status": st["status"]})
    out.sort(key=lambda x: (x["status"] != "review", x["name"].lower()))
    return out


def failed_channels_state():
    """Chaînes de groupes qui n'ont pas pu être relevées : adresse introuvable, liste des vidéos en 404 (souvent une chaîne
    générée par YouTube, type « - Topic »), et celles que tu as marquées « vide » (plus relevées)."""
    manual = {}
    for line in C.read_lines(merge_band.MANUAL_CHANNELS):
        p = [x.strip() for x in line.split("|")]
        if len(p) >= 2 and p[0] and p[1]:
            manual.setdefault(p[0].split("+")[0], []).append(p[1])
    out = []
    for bid, st in (C.load_json(C.BAND_CHANNELS_FILE) or {}).items():
        err = " ".join(str(st.get("error") or "").split())
        if st.get("empty"):
            kind = "vide"
        elif st.get("status") == "error":
            kind = "introuvable"
        elif st.get("status") == "ok" and "404" in err:
            kind = "404"
        else:
            continue
        out.append({"id": bid, "name": st.get("name", bid), "url": st.get("url", ""), "title": st.get("title", ""), "kind": kind,
                    "error": err[:160], "since": st.get("empty") or st.get("checked") or st.get("last_run") or "", "videos": st.get("videos", 0),
                    "source": st.get("source", ""), "pending": manual.get(bid.split("+")[0], []) if "+" not in bid else []})
    order = {"introuvable": 0, "404": 1, "vide": 2}
    out.sort(key=lambda x: (order[x["kind"]], x["name"].lower()))
    return out


def chan_fail(d):
    """Décision sur une chaîne en échec : « empty » (ne plus la relever, ses vidéos déjà en base restent), « refuse » (adresse introuvable :
    ne plus réessayer), « retry » (réessayer au prochain passage)."""
    bid, how = clean(d.get("id")), clean(d.get("decision"))
    data = C.load_json(C.BAND_CHANNELS_FILE)
    st = data.get(bid)
    if st is None:
        raise ValueError("chaîne inconnue")
    if how == "empty":
        st["empty"] = C.today()
    elif how == "refuse":
        st["status"], st["decided"] = "refused", C.today()
    elif how == "retry":
        st.pop("empty", None)
        st.pop("error", None)
        if st.get("status") == "error":
            st["checked"] = ""                          # échéance dépassée : réexaminée au prochain passage
    else:
        raise ValueError("décision inconnue")
    C.save_json(C.BAND_CHANNELS_FILE, data)
    return how


VEVO_FILE = C.DATA / "vevo_review.json"            # chaînes VEVO que tu as décidé de garder (reste sur ton PC)


def _manual_channels():
    """input/chaines_manuelles.txt -> {ID: adresse}."""
    out = {}
    for line in C.read_lines(merge_band.MANUAL_CHANNELS):
        p = [x.strip() for x in line.split("|")]
        if len(p) >= 2 and p[0] and p[1]:
            out[p[0]] = p[1]
    return out


def vevo_state():
    """Chaînes de groupes dont l'adresse ou le nom contient « VEVO » : souvent une chaîne secondaire, pas la chaîne officielle du groupe."""
    kept = C.load_json(VEVO_FILE, {}) or {}
    manual = _manual_channels()
    hits = {b: st for b, st in (C.load_json(C.BAND_CHANNELS_FILE) or {}).items()
            if "vevo" in (str(st.get("url", "")) + " " + str(st.get("title", ""))).lower() and st.get("status") in ("ok", "review")}
    count = {}
    if hits:
        ids = {st.get("id"): b for b, st in hits.items() if st.get("id")}
        for v in (C.load_json(C.VIDEOS_FILE) or {}).values():
            b = ids.get(v.get("channel_id")) or ids.get(v.get("via"))
            if b:
                count[b] = count.get(b, 0) + 1
    out = []
    for b, st in hits.items():
        if kept.get(b) == "kept":
            continue
        out.append({"id": b, "name": st.get("name", b), "url": st.get("url", ""), "title": st.get("title", ""), "status": st.get("status"),
                    "videos": count.get(b, 0), "pending": manual.get(b, "") if manual.get(b, "") != st.get("url") else ""})
    out.sort(key=lambda x: (-x["videos"], x["name"].lower()))
    return out


def vevo_set(d):
    """Choisit à la main la chaîne officielle d'un groupe (prise en compte au prochain passage de band_channels.py)."""
    import band_channels as B
    bid, raw = clean(d.get("id")), clean(d.get("url"))
    url = B.channel_url(raw)
    if not url:
        raise ValueError("adresse non reconnue : colle l'adresse de la chaîne (https://www.youtube.com/@nom ou /channel/UC…)")
    if bid.upper().startswith("X-"):                     # fiche manuelle : la chaîne se range dans la fiche
        rows = read_extra()
        row = next((r for r in rows if (r.get("ID metal-archives") or "").strip().lower() == bid.lower()), None)
        if row is None:
            raise ValueError("fiche manuelle introuvable")
        row["YouTube"] = url
        write_extra(rows)
        return {"where": "fiche manuelle", "url": url}
    name = (C.load_json(C.BAND_CHANNELS_FILE).get(bid) or {}).get("name", bid)
    f = merge_band.MANUAL_CHANNELS
    lines = [l for l in (f.read_text(encoding="utf-8-sig").splitlines() if f.exists() else []) if not l.strip().startswith(bid + " ")]
    lines.append(f"{bid} | {url} | {name}")
    f.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return {"where": "input/chaines_manuelles.txt", "url": url}


def chan_set(d):
    """Encode une ou plusieurs chaînes YouTube pour un groupe (« Chaînes à vérifier »). Première -> ID | adresse | nom,
    suivantes -> ID+2, ID+3… (un groupe peut avoir plusieurs chaînes). keep : garder aussi la chaîne proposée."""
    import band_channels as B
    bid = clean(d.get("id"))
    raws = [x for x in re.split(r"[\s,;]+", d.get("urls") if isinstance(d.get("urls"), str) else " ".join(d.get("urls") or [])) if x]
    data = C.load_json(C.BAND_CHANNELS_FILE)
    if d.get("keep") and (data.get(bid) or {}).get("url"):
        raws.insert(0, data[bid]["url"])
    urls, bad = [], []
    for r in raws:
        u = B.channel_url(r)
        if not u:
            bad.append(r)
        elif u not in urls:
            urls.append(u)
    if bad:
        raise ValueError("adresse non reconnue : " + ", ".join(bad[:3]) + " (attendu : https://www.youtube.com/@nom ou /channel/UC…)")
    if not urls:
        raise ValueError("colle au moins une adresse de chaîne")
    name = (data.get(bid) or {}).get("name") or clean(d.get("name")) or bid
    f = merge_band.MANUAL_CHANNELS
    first = lambda l: l.split("|")[0].strip()
    lines = [l for l in (f.read_text(encoding="utf-8-sig").splitlines() if f.exists() else [])
             if first(l) != bid and not first(l).startswith(bid + "+")]
    if bid.upper().startswith("X-"):                     # fiche manuelle : la 1re chaîne se range dans la fiche
        rows = read_extra()
        row = next((r for r in rows if (r.get("ID metal-archives") or "").strip().lower() == bid.lower()), None)
        if row is None:
            raise ValueError("fiche manuelle introuvable")
        row["YouTube"] = urls[0]
        write_extra(rows)
    else:
        lines.append(f"{bid} | {urls[0]} | {name}")
    lines += [f"{bid}+{k} | {u}" for k, u in enumerate(urls[1:], 2)]
    f.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return {"n": len(urls), "urls": urls}


def vevo_keep(d):
    """« Garder celle-ci » : cette chaîne VEVO n'est plus signalée."""
    bid = clean(d.get("id"))
    k = C.load_json(VEVO_FILE, {}) or {}
    k[bid] = "kept"
    C.save_json(VEVO_FILE, k)
    return "kept"


def merge_state(recs):
    """Fiches manuelles (X-…) dont le nom existe maintenant sur Metal Archives : à fusionner ou à laisser."""
    ms = merge_band.load_state()
    extra = {(r.get("ID metal-archives") or "").strip(): r for r in read_extra()}
    n_vid = {}
    for r in recs:
        if r["ma_id"] in ms:
            n_vid[r["ma_id"]] = n_vid.get(r["ma_id"], 0) + 1
    norm = lambda t: re.sub(r"[^a-z]", "", str(t or "").lower())
    out = []
    for x, st in ms.items():
        if st.get("status") not in ("proposed", "multiple") or x not in extra:
            continue
        row = extra[x]
        cands = []
        for c in st.get("cands", []):
            same = (norm(row.get("Country of origin")) == norm(c.get("country"))) if row.get("Country of origin") and c.get("country") else None
            cands.append({**c, "same_country": same})
        out.append({"x_id": x, "name": row.get("Band", x), "status": st["status"], "videos": n_vid.get(x, 0),
                    "country": row.get("Country of origin", ""), "genre": row.get("Genre", ""), "formed": row.get("Formed in", ""),
                    "youtube": row.get("YouTube", ""), "checked": st.get("checked", ""), "cands": cands})
    out.sort(key=lambda m: (m["status"] != "proposed", m["name"].lower()))
    return out


def do_merge(d):
    """Fusionne la fiche manuelle avec le groupe Metal Archives choisi (sauvegarde faite avant)."""
    return merge_band.merge(d.get("x_id"), d.get("ma_id"))


def merge_decide(d):
    """« Ce n'est pas lui » : la fiche manuelle n'est plus proposée à la fusion."""
    x = clean(d.get("x_id"))
    ms = merge_band.load_state()
    if x not in ms:
        raise ValueError("fiche inconnue")
    ms[x]["status"] = "refused" if d.get("decision") == "refused" else "none"
    ms[x]["decided"] = C.today()
    merge_band.save_state(ms)
    return ms[x]["status"]


def decide_channel(d):
    """Accepter (« ok »), refuser (« refused ») ou remettre à vérifier (« review ») la chaîne proposée pour un groupe."""
    bid, how = clean(d.get("id")), clean(d.get("decision"))
    if how not in ("ok", "refused", "review"):
        raise ValueError("décision inconnue")
    data = C.load_json(C.BAND_CHANNELS_FILE)
    if bid not in data:
        raise ValueError("chaîne inconnue")
    data[bid]["status"] = how
    data[bid]["decided"] = C.today()
    C.save_json(C.BAND_CHANNELS_FILE, data)
    return how


def rebuild(_):
    build_data.main()
    return {"ok": True}


ROUTES = {"/api/video": save_video, "/api/band": save_band, "/api/link": link_videos, "/api/unlink": unlink_videos, "/api/inspect": inspect, "/api/group_videos": group_videos, "/api/extra": save_extra, "/api/extra_delete": delete_extra,
          "/api/search": ma_search, "/api/bchan": decide_channel, "/api/chan_fail": chan_fail, "/api/merge": do_merge, "/api/merge_decide": merge_decide, "/api/vevo_set": vevo_set, "/api/chan_set": chan_set, "/api/vevo_keep": vevo_keep, "/api/rebuild": rebuild,
          "/api/ms_analyse": ms_analyse, "/api/ms_yt": ms_yt, "/api/ms_attach": ms_attach, "/api/profile_save": profile_save, "/api/profile_delete": profile_delete, "/api/profile_find": profile_find}


SITE_FILES = {"/site/countries.js": C.DATA.parent / "countries.js", "/site/cities.json": C.DATA / "cities.json"}


class Handler(http.server.BaseHTTPRequestHandler):
    def _send(self, obj, code=200, ctype="application/json"):
        body = obj if isinstance(obj, bytes) else json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype + "; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        p = urlparse(self.path).path
        if p == "/":
            return self._send(HTML.read_bytes(), ctype="text/html")
        if p == "/api/state":
            return self._send(state())
        if p in SITE_FILES:                                  # mêmes fichiers que la carte du site (pays, villes) pour vérifier les fiches
            f = SITE_FILES[p]
            return self._send(f.read_bytes() if f.exists() else b"{}", ctype="application/javascript" if f.suffix == ".js" else "application/json")
        self._send({"error": "inconnu"}, 404)

    def do_POST(self):
        p = urlparse(self.path).path
        if p not in ROUTES or self.headers.get("X-MC") != "1":
            return self._send({"error": "refusé"}, 403)
        try:
            n = int(self.headers.get("Content-Length") or 0)
            res = ROUTES[p](json.loads(self.rfile.read(n) or b"{}"))
            self._send({"ok": True, "result": res})
        except Exception as e:      # noqa: BLE001
            self._send({"ok": False, "error": str(e)}, 200)

    def log_message(self, *a):
        pass


def main():
    ap = argparse.ArgumentParser(description="Interface de revue (groupes, ID Metal Archives, fiches manuelles).")
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--no-browser", action="store_true")
    args = ap.parse_args()
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", args.port), Handler)
    url = f"http://127.0.0.1:{args.port}/"
    print(f"Interface de revue : {url}   (Ctrl+C pour arrêter)")
    if not args.no_browser:
        threading.Timer(0.5, lambda: webbrowser.open(url)).start()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("\nArrêt. Lance maintenant :  python tools/update_all.py --push")
    return 0


if __name__ == "__main__":
    sys.exit(main())
