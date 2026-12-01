#!/usr/bin/env python3
"""
Cherche sur Metal Archives l'identifiant de chaque groupe repéré dans les titres des vidéos
et le range dans data/band_ids.json  (nom du groupe -> ID).

 - un seul groupe porte exactement ce nom  -> ID enregistré automatiquement ;
 - plusieurs groupes homonymes             -> le robot essaie de trancher : (1) le titre du clip est cherché dans les morceaux
                                              de chaque candidat (recherche par morceau de Metal Archives), (2) un seul candidat
                                              existait aux dates des vidéos (statut, formation, années d'activité).
                                              Sinon « ambigu » : candidats (pays, genre, statut, années) dans data/to_review.txt
                                              ou, mieux, dans l'interface  python tools/review.py ;
 - aucun groupe de ce nom                  -> « introuvable » (groupe absent de Metal Archives, ou orthographe différente).

À lancer sur ton PC (Metal Archives bloque les serveurs de GitHub).  Nécessite :  pip install curl_cffi

    python tools/resolve_bands.py
    python tools/resolve_bands.py --limit 50
"""
import argparse
import datetime as dt
import html
import json
import os
import re
import sys
import time
import urllib.parse

import mc_common as C
import mc_identify as I

MA_BASE = os.environ.get("MA_BASE", "https://www.metal-archives.com")
RATE_WAITS = (20, 60, 120)
MAX_FAILURES = 5
EXIT_BLOCKED = 3
RETRY_NONE_DAYS, RETRY_AMBIGUOUS_DAYS = 60, 30


def days_since(iso):
    try:
        return (dt.date.today() - dt.date.fromisoformat(iso)).days
    except (TypeError, ValueError):
        return 10 ** 6


class Blocked(Exception):
    pass


def make_getter():
    try:
        from curl_cffi import requests as cr
    except ImportError:
        print("curl_cffi manque :  pip install curl_cffi  (Metal Archives refuse les requêtes Python classiques)", file=sys.stderr)
        raise SystemExit(1)
    session = cr.Session(impersonate="chrome")

    def get(url):
        for wait in RATE_WAITS + (None,):
            r = session.get(url, headers={"Accept-Language": "en-US,en;q=0.9", "X-Requested-With": "XMLHttpRequest"}, timeout=30)
            if r.status_code != 429 or wait is None:
                break
            print(f"   (429 : Metal Archives demande de ralentir, pause de {wait} s)", flush=True)
            time.sleep(wait)
        if r.status_code != 200:
            raise Blocked(f"HTTP {r.status_code}")
        return r.text
    return get


def search(get, name):
    """-> [{id, name, genre, country}] des groupes dont le nom contient la recherche."""
    url = (f"{MA_BASE}/search/ajax-band-search/?field=name&query={urllib.parse.quote(name)}"
           "&sEcho=1&iColumns=3&iDisplayStart=0&iDisplayLength=200")
    try:
        data = json.loads(get(url))
    except json.JSONDecodeError as e:
        raise Blocked("réponse illisible (page de vérification ?)") from e
    out = []
    for row in data.get("aaData", []):
        m = re.search(r"/bands/[^/\"']*/(\d+)", row[0])
        if not m:
            continue
        label = html.unescape(re.sub(r"<!--.*?-->|<[^>]+>", "", row[0])).strip()
        out.append({"id": m.group(1), "name": label,
                    "genre": html.unescape(re.sub(r"<[^>]+>", "", row[1] if len(row) > 1 else "")).strip(),
                    "country": html.unescape(re.sub(r"<[^>]+>", "", row[2] if len(row) > 2 else "")).strip()})
    return out


def clean(x):
    return html.unescape(re.sub(r"<!--.*?-->|<[^>]+>", "", x or "")).strip()


def polite(get, delay):
    """Le même téléchargeur, avec une pause avant chaque demande."""
    def slow(url):
        time.sleep(max(0.0, delay))
        return get(url)
    return slow


def band_details(get, cand):
    """Complète un candidat avec le statut, l'année de formation et les années d'activité (page du groupe)."""
    page = get(f"{MA_BASE}/bands/_/{cand['id']}")

    def dd(label):
        m = re.search(rf"<dt>\s*{re.escape(label)}\s*</dt>\s*<dd[^>]*>(.*?)</dd>", page, re.S | re.I)
        return re.sub(r"\s+", " ", clean(m.group(1))) if m else ""
    year = re.search(r"\d{4}", dd("Formed in:"))
    cand.update({"status": dd("Status:"), "formed": year.group(0) if year else "", "years": dd("Years active:")})
    if not cand.get("country"):
        cand["country"] = dd("Country of origin:")
    if not cand.get("genre"):
        cand["genre"] = dd("Genre:")
    if cand.get("name", "").startswith("ID "):             # ID collé à la main : on lit le nom sur la page
        m = re.search(r'class="band_name"[^>]*>(.*?)</h1>', page, re.S)
        if m:
            cand["name"] = clean(m.group(1))
    return cand


def alive_in(c, year):
    """True / False si le groupe existait cette année-là, None si on ne sait pas."""
    ranges = [(int(a), 9999 if b.lower() == "present" else int(b))
              for a, b in re.findall(r"(\d{4})\s*-\s*(\d{4}|present)", c.get("years", ""), re.I)]
    if not ranges and c.get("formed") and re.match(r"active|on hold", c.get("status", ""), re.I):
        ranges = [(int(c["formed"]), 9999)]
    if not ranges:
        return None
    return any(a - 1 <= year <= b + 1 for a, b in ranges)


def pick_by_years(cands, years):
    """Un seul candidat existait à la date de TOUTES les vidéos ?  -> lui.  Sinon None (le doute reste)."""
    if not years:
        return None
    chosen = None
    for y in years:
        alive = [c for c in cands if alive_in(c, y) is not False]      # « on ne sait pas » compte comme possible
        if len(alive) != 1 or (chosen and alive[0]["id"] != chosen["id"]):
            return None
        chosen = alive[0]
    return chosen


def song_search(get, band, song):
    """IDs des groupes (parmi ceux de ce nom) qui ont un morceau de ce titre, d'après la recherche par morceau."""
    url = (f"{MA_BASE}/search/ajax-advanced/searching/songs/?bandName={urllib.parse.quote(band)}&exactBandMatch=1"
           f"&songTitle={urllib.parse.quote(song)}&sEcho=1&iDisplayStart=0&iDisplayLength=200")
    try:
        data = json.loads(get(url))
    except json.JSONDecodeError as e:
        raise Blocked("réponse illisible") from e
    sk, ids = I.key(song), set()
    for row in data.get("aaData", []):
        m = re.search(r"/bands/[^/\"']*/(\d+)", row[0])
        if not m or not sk:
            continue
        cells = [I.key(clean(c)) for c in row[1:]]
        if any(sk == c or (len(sk) > 3 and sk in c) or (len(c) > 3 and c in sk) for c in cells):
            ids.add(m.group(1))
    return ids


def decide(band, cands):
    exact = [c for c in cands if I.key(c["name"]) == I.key(band)]
    if len(exact) == 1:
        c = exact[0]
        return {"id": c["id"], "how": "auto", "name": c["name"], "country": c["country"], "genre": c["genre"]}
    if len(exact) > 1:
        return {"id": "", "how": "ambiguous", "name": band, "candidates": exact[:8]}
    return {"id": "", "how": "none", "name": band}


def settle(get, res, songs, years):
    """Tranche un groupe ambigu : 1) morceau des clips trouvé chez un seul candidat, 2) un seul candidat actif aux dates des vidéos."""
    cands = res["candidates"]
    for c in cands:
        try:
            band_details(get, c)
        except Blocked as e:
            print(f"     (détails de l'ID {c['id']} indisponibles : {e})")
    found = {c["id"]: 0 for c in cands}
    searched = 0
    for song in songs[:4]:
        try:
            hits = song_search(get, res["name"], song) & set(found)
        except Blocked as e:
            print(f"     (recherche du morceau « {song} » impossible : {e})")
            continue
        searched += 1
        for i in hits:
            found[i] += 1
    winners = [i for i, n in found.items() if n]
    if searched and len(winners) == 1:
        c = next(c for c in cands if c["id"] == winners[0])
        return {**res, "id": c["id"], "how": "song", "country": c["country"], "genre": c["genre"],
                "note": f"morceau trouvé chez ce groupe ({found[c['id']]}/{searched})"}
    c = pick_by_years(cands, years)
    if c:
        return {**res, "id": c["id"], "how": "status", "country": c["country"], "genre": c["genre"],
                "note": f"seul candidat actif aux dates des vidéos ({c.get('years') or c.get('status')})"}
    return res


def main():
    ap = argparse.ArgumentParser(description="Trouve l'ID Metal Archives des groupes des vidéos.")
    ap.add_argument("--limit", type=int, default=300, help="nombre maximum de groupes recherchés (0 = sans limite)")
    ap.add_argument("--delay", type=float, default=2.5, help="pause entre deux recherches (secondes)")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    band_ids = C.load_json(C.BAND_IDS_FILE)
    counts, names, songs, years = {}, {}, {}, {}
    for r in C.records():
        if r["status"] == "ok" and not r["ma_id"]:
            k = I.key(r["band"])
            counts[k] = counts.get(k, 0) + 1
            names.setdefault(k, r["band"])
            if r["song"] and r["song"] not in songs.setdefault(k, []):
                songs[k].append(r["song"])
            if r["published"][:4].isdigit():
                years.setdefault(k, set()).add(int(r["published"][:4]))
    todo = []
    for k in counts:
        rec = band_ids.get(k)
        if rec is None:
            todo.append(k)
        elif rec.get("how") == "none" and days_since(rec.get("checked")) >= RETRY_NONE_DAYS:
            todo.append(k)
        elif rec.get("how") == "ambiguous" and days_since(rec.get("checked")) >= RETRY_AMBIGUOUS_DAYS:
            todo.append(k)
    todo.sort(key=lambda k: -counts[k])             # les groupes les plus présents d'abord
    print(f"{len(counts)} groupes sans ID dans les vidéos, {len(todo)} à chercher.")
    if args.limit and len(todo) > args.limit:
        print(f"Limité à {args.limit} pour cette fois.")
        todo = todo[: args.limit]
    if args.dry_run or not todo:
        for k in todo[:40]:
            print(f"  {names[k]}  ({counts[k]} vidéo(s))")
        return 0

    get = make_getter()
    slow = polite(get, args.delay)
    ok = fail = streak = 0
    try:
        for n, k in enumerate(todo, 1):
            name = names[k]
            try:
                res = decide(name, search(get, name))
                if res["how"] == "ambiguous":
                    res = settle(slow, res, songs.get(k, []), sorted(years.get(k, ())))
                res["checked"] = C.today()
                band_ids[k] = res
                ok, streak = ok + 1, 0
                if res["how"] in ("auto", "song", "status"):
                    tag = f"-> {res.get('country', '')} (ID {res['id']}{'' if res['how'] == 'auto' else ', ' + res['note']})"
                elif res["how"] == "ambiguous":
                    tag = f"-> AMBIGU ({len(res['candidates'])} homonymes)"
                else:
                    tag = "-> introuvable sur Metal Archives"
                print(f"[{n}/{len(todo)}] {name} {tag}")
            except Blocked as e:
                fail += 1
                streak += 1
                print(f"[{n}/{len(todo)}] {name} -> ÉCHEC : {e}", file=sys.stderr)
                if streak >= MAX_FAILURES:
                    print(f"\n{streak} échecs d'affilée : Metal Archives refuse les demandes. Arrêt (reprise au prochain lancement).", file=sys.stderr)
                    return EXIT_BLOCKED
            if n % 25 == 0:
                C.save_json(C.BAND_IDS_FILE, band_ids)
            time.sleep(max(0.0, args.delay))
    finally:
        C.save_json(C.BAND_IDS_FILE, band_ids)
        print(f"\nTerminé : {ok} groupes traités, {fail} échecs. Base : {len(band_ids)} noms.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
