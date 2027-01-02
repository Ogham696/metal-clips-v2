#!/usr/bin/env python3
"""
Relie chaque VIDÉO à son groupe Metal Archives, seulement quand c'est vérifié.

Pour chaque vidéo dont le groupe n'est pas encore lié :
 - on cherche sur Metal Archives les groupes qui portent exactement ce nom (résultat gardé dans data/ma_names.json) ;
 - le titre de la chanson est cherché dans les morceaux de ces groupes (recherche par morceau de Metal Archives) :
     · trouvé chez un seul groupe  -> vidéo liée à ce groupe (« confirmé par chanson »)
     · pas trouvé / trouvé chez plusieurs -> statut « À CONFIRMER » : aucun lien tant que tu n'as pas confirmé dans
       l'interface de revue (python tools/review.py) ; si la chanson apparaît plus tard chez le groupe, le lien se fait seul ;
 - aucun groupe de ce nom -> les vidéos restent sans groupe ; la recherche est retentée toutes les semaines.

Les liens sont dans data/links.json (une entrée par vidéo). Rien n'est regroupé « par nom » : deux groupes homonymes
ont chacun leurs vidéos.

À lancer sur ton PC (Metal Archives bloque les serveurs de GitHub).  Nécessite :  pip install curl_cffi

    python tools/resolve_bands.py                # un lot de 300 groupes (les plus récents d'abord)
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
NET_WAITS = (10, 30)       # pannes réseau (délai dépassé…) : deux nouveaux essais avant de compter un échec
MAX_FAILURES = 5
EXIT_BLOCKED = 3
RETRY_NONE_DAYS = 7        # groupe introuvable : on retente chaque semaine
RETRY_TODO_DAYS = 30       # « À confirmer » : on revérifie les morceaux au bout de 30 jours (la discographie a pu changer)
AUTO = ("song", "channel", "manual")   # liens qui comptent comme confirmés


# « MISCREATION (CA) » : le code entre parenthèses est le pays ; « Loudness 'HUNGER for MORE' » : le titre est collé au nom du groupe.
COUNTRY_CODES = {
    "US": "United States", "USA": "United States", "UK": "United Kingdom", "GB": "United Kingdom", "CA": "Canada", "DE": "Germany",
    "FR": "France", "BE": "Belgium", "NL": "Netherlands", "SE": "Sweden", "NO": "Norway", "FI": "Finland", "DK": "Denmark",
    "IS": "Iceland", "IT": "Italy", "ES": "Spain", "PT": "Portugal", "CH": "Switzerland", "AT": "Austria", "PL": "Poland",
    "CZ": "Czech Republic", "SK": "Slovakia", "HU": "Hungary", "RO": "Romania", "BG": "Bulgaria", "GR": "Greece", "TR": "Turkey",
    "RU": "Russia", "UA": "Ukraine", "BY": "Belarus", "LT": "Lithuania", "LV": "Latvia", "EE": "Estonia", "SI": "Slovenia",
    "HR": "Croatia", "RS": "Serbia", "BA": "Bosnia and Herzegovina", "IE": "Ireland", "LU": "Luxembourg", "JP": "Japan",
    "CN": "China", "KR": "South Korea", "TW": "Taiwan", "HK": "Hong Kong", "SG": "Singapore", "MY": "Malaysia", "ID": "Indonesia",
    "PH": "Philippines", "TH": "Thailand", "VN": "Vietnam", "IN": "India", "IL": "Israel", "LB": "Lebanon", "AU": "Australia",
    "NZ": "New Zealand", "MX": "Mexico", "BR": "Brazil", "AR": "Argentina", "CL": "Chile", "CO": "Colombia", "PE": "Peru",
    "UY": "Uruguay", "VE": "Venezuela", "ZA": "South Africa", "EG": "Egypt", "PR": "Puerto Rico", "CU": "Cuba",
}
COUNTRY_NAMES = {v.lower(): v for v in COUNTRY_CODES.values()}
QUOTED = re.compile(r"^(?P<band>.*?\S)\s+['\"‘“«](?P<song>.{2,})['\"’”»]\s*$")
PAREN = re.compile(r"^(?P<band>.*?\S)\s*\((?P<what>[^()]{2,25})\)\s*$")


def split_band(raw):
    """-> (nom nettoyé, pays MA ou "", titre trouvé entre guillemets ou "")."""
    name, country, song = (raw or "").strip(), "", ""
    m = QUOTED.match(name)
    if m:
        name, song = m["band"].strip(), m["song"].strip()
    m = PAREN.match(name)
    if m:
        w = m["what"].strip()
        c = COUNTRY_CODES.get(w.upper()) if len(w) <= 3 else COUNTRY_NAMES.get(w.lower())
        if c:
            name, country = m["band"].strip(), c
    return name, country, song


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
        net_waits = list(NET_WAITS)
        for wait in RATE_WAITS + (None,):
            while True:
                try:
                    C.ma_throttle()                      # robots.txt : 3 secondes au minimum entre deux demandes
                    r = session.get(url, headers={"Accept-Language": "en-US,en;q=0.9", "X-Requested-With": "XMLHttpRequest"}, timeout=30)
                    break
                except cr.exceptions.RequestException as e:       # délai dépassé, connexion coupée… : on réessaie, puis on signale un échec
                    if not net_waits:
                        raise Blocked(f"réseau : {str(e)[:80]}") from e
                    w = net_waits.pop(0)
                    print(f"   (réseau : {str(e)[:60]} ; nouvel essai dans {w} s)", flush=True)
                    time.sleep(w)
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
        main, _, rest = label.partition("(a.k.a.")      # « Machine Head (a.k.a. MH) » : nom principal + autres noms
        akas = [a.strip() for a in re.split(r"[,;]", rest.rstrip(") ")) if a.strip()] if rest else []
        out.append({"id": m.group(1), "name": main.strip() or label, "akas": akas,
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
    """True / False si le groupe existait cette année-là, None si on ne sait pas (ex. « 1991-? »)."""
    rng = re.findall(r"(\d{4})\s*-\s*(\d{4}|present|\?)", c.get("years", ""), re.I)
    if not rng and c.get("formed") and re.match(r"active|on hold", c.get("status", ""), re.I):
        rng = [(c["formed"], "present")]
    if not rng:
        return None
    unknown = False
    for a, b in rng:
        a = int(a)
        if b == "?":
            unknown = unknown or year >= a - 1
        elif a - 1 <= year <= (9999 if b.lower() == "present" else int(b)) + 1:
            return True
    return None if unknown else False


def pick_by_years(cands, years):
    """Un seul candidat existait, de façon CERTAINE, à la date de TOUTES les vidéos ?  -> lui.  Sinon None."""
    if not years:
        return None
    chosen = None
    for y in years:
        alive = [c for c in cands if alive_in(c, y) is not False]      # « on ne sait pas » compte comme possible
        if len(alive) != 1 or alive_in(alive[0], y) is not True or (chosen and alive[0]["id"] != chosen["id"]):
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


def exact_candidates(band, found):
    """Parmi les résultats de recherche : même nom, ou même « a.k.a. » (ex. « Machine Head (a.k.a. MH) »)."""
    return [c for c in found if I.key(band) in {I.key(c["name"])} | {I.key(a) for a in c.get("akas", [])}]


def load_details(get, cands):
    for c in cands:
        if c.get("detailed"):
            continue
        try:
            band_details(get, c)
            c["detailed"] = True
        except Blocked as e:
            print(f"     (détails de l'ID {c['id']} indisponibles : {e})")


def main():
    ap = argparse.ArgumentParser(description="Relie les vidéos à leur groupe Metal Archives (vérification par chanson).")
    ap.add_argument("--limit", type=int, default=300, help="nombre maximum de groupes par lot (0 = sans limite)")
    ap.add_argument("--delay", type=float, default=0.0, help="pause SUPPLÉMENTAIRE entre deux demandes (secondes) ; 3 s minimum sont déjà imposées (robots.txt de Metal Archives)")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    names = C.load_json(C.NAMES_FILE)
    links = C.load_json(C.LINKS_FILE)
    bcorr = C.parse_corrections()[1]
    pending = {}                        # clé du nom -> [vidéos à vérifier]
    labels = {}
    hints = {}                          # id de vidéo -> (pays, titre entre guillemets) déduits du nom
    for r in C.records():
        if r["status"] != "ok" or r["ma_id"]:
            continue
        clean_name, ctry, qsong = split_band(r["band"])
        k = I.key(clean_name)
        if not k or k in bcorr or I.key(r["band"]) in bcorr:
            continue
        lk = links.get(r["id"])
        if lk and lk.get("how") in AUTO:
            continue
        if lk and lk.get("how") == "todo" and days_since(lk.get("t")) < RETRY_TODO_DAYS:
            continue
        nm = names.get(k)
        if nm and not nm.get("cands") and days_since(nm.get("checked")) < RETRY_NONE_DAYS:
            continue                     # introuvable, déjà cherché cette semaine
        if nm and ctry and nm.get("cands") and days_since(nm.get("checked")) < RETRY_NONE_DAYS \
                and not any(I.key(c.get("country", "")) == I.key(ctry) for c in nm["cands"]):
            continue                     # aucun groupe de ce nom dans ce pays, déjà cherché cette semaine
        pending.setdefault(k, []).append(r)
        labels.setdefault(k, clean_name)
        hints[r["id"]] = (ctry, qsong)
    # les groupes dont la vidéo la plus récente est la plus récente passent d'abord (à égalité : le plus de vidéos)
    newest = {k: max((r["published"] or "") for r in pending[k]) for k in pending}
    todo = sorted(pending, key=lambda k: (newest[k], len(pending[k])), reverse=True)
    n_vid = sum(len(v) for v in pending.values())
    print(f"{n_vid} vidéo(s) à vérifier, dans {len(todo)} groupe(s).")
    if args.limit and len(todo) > args.limit:
        print(f"Lot limité à {args.limit} groupes (relance pour la suite).")
        todo = todo[: args.limit]
    if args.dry_run or not todo:
        for k in todo[:40]:
            print(f"  {labels[k]}  ({len(pending[k])} vidéo(s))")
        return 0

    get = make_getter()
    slow = polite(get, args.delay)
    counts = {"song": 0, "todo": 0, "none": 0}
    fail = streak = since_save = 0

    import copy
    orig = copy.deepcopy(links)          # état au démarrage : sert à repérer ce que review.py change pendant le lot

    def save():
        # review.py peut modifier links.json pendant qu'un lot tourne : on reprend ses changements avant d'écrire
        disk = C.load_json(C.LINKS_FILE)
        for vid, v in disk.items():
            if v != orig.get(vid):
                links[vid] = v           # lien ajouté / modifié à la main : il gagne
        for vid in list(orig):
            if vid not in disk and links.get(vid) == orig[vid]:
                links.pop(vid, None)     # lien retiré à la main (et non retouché par le lot)
        orig.clear(); orig.update(copy.deepcopy(links))
        C.save_json(C.LINKS_FILE, links)
        C.save_json(C.NAMES_FILE, names)

    try:
        for n, k in enumerate(todo, 1):
            name, vids = labels[k], pending[k]
            try:
                nm = names.get(k)
                stale = nm and nm.get("cands") and days_since(nm.get("checked")) >= 30
                if nm is None or (nm and not nm.get("cands")) or stale:
                    nm = {"name": name, "cands": exact_candidates(name, search(slow, name)), "checked": C.today()}
                    names[k] = nm
                cands = nm["cands"]
                if not cands:
                    counts["none"] += len(vids)
                    print(f"[{n}/{len(todo)}] {name} -> introuvable sur Metal Archives ({len(vids)} vidéo(s) sans groupe)")
                    streak = 0
                    continue
                by_id = {c["id"]: c for c in cands}
                memo, res, used = {}, {"song": 0, "todo": 0}, {}
                for r in sorted(vids, key=lambda x: x["published"], reverse=True):
                    ctry, qsong = hints.get(r["id"], ("", ""))
                    rc = [c for c in cands if I.key(c.get("country", "")) == I.key(ctry)] if ctry else cands
                    mismatch = bool(ctry) and not rc            # « (CA) » : aucun groupe de ce nom au Canada
                    if mismatch:
                        rc = cands                              # on cherche quand même la chanson ; le lien ne se fait que si elle le confirme
                    used.update({c["id"]: c for c in rc})
                    rids = {c["id"] for c in rc}
                    hits = set()
                    for sg in [r["song"]] + ([qsong] if qsong and I.key(qsong) != I.key(r["song"]) else []):
                        sk = I.key(sg)                          # le titre de la vidéo d'abord, puis celui entre guillemets
                        if sk not in memo:
                            memo[sk] = song_search(slow, name, sg) & set(by_id)
                        h = memo[sk] & rids
                        if len(h) == 1:
                            hits = h
                            break
                        if h and not hits:
                            hits = h
                    if len(hits) == 1:
                        links[r["id"]] = {"id": next(iter(hits)), "how": "song", "t": C.today()}
                        res["song"] += 1
                    elif mismatch:                              # pays différent et chanson non confirmée : la vidéo reste sans groupe
                        counts["none"] += 1
                        ctries = ", ".join(sorted({c.get("country") or "?" for c in cands}))
                        print(f"     {r['band']} : pas de groupe de ce nom en {ctry} (Metal Archives : {ctries}), chanson non confirmée -> reste sans groupe")
                        continue
                    else:
                        ids = sorted(hits) if hits else [c["id"] for c in rc]
                        rec = {"id": "", "how": "todo", "cands": ids, "t": C.today(),
                               "note": "chanson trouvée chez plusieurs groupes de ce nom" if hits else
                                       ("chanson non trouvée sur Metal Archives" if len(rc) == 1 else "homonymes, chanson non trouvée")}
                        if not hits:
                            if len(rc) == 1:
                                rec["suggest"] = rc[0]["id"]
                            else:
                                load_details(slow, rc)
                                year = int(r["published"][:4]) if r["published"][:4].isdigit() else None
                                pick = pick_by_years(rc, [year] if year else [])
                                if pick:
                                    rec["suggest"] = pick["id"]
                        links[r["id"]] = rec
                        res["todo"] += 1
                    since_save += 1
                    if since_save >= 25:
                        save()
                        since_save = 0
                if res["todo"]:
                    load_details(slow, list(used.values()))          # les propositions de la revue montrent pays, statut, années
                counts["song"] += res["song"]
                counts["todo"] += res["todo"]
                streak = 0
                print(f"[{n}/{len(todo)}] {name} ({len(cands)} candidat{'s' if len(cands) > 1 else ''}) -> "
                      f"{res['song']} confirmée(s) par chanson, {res['todo']} à confirmer")
            except Blocked as e:
                fail += 1
                streak += 1
                print(f"[{n}/{len(todo)}] {name} -> ÉCHEC : {e}", file=sys.stderr)
                if streak >= MAX_FAILURES:
                    print(f"\n{streak} échecs d'affilée : Metal Archives refuse les demandes. Arrêt (reprise au prochain lancement).", file=sys.stderr)
                    return EXIT_BLOCKED
            time.sleep(max(0.0, args.delay))
    finally:
        save()
        print(f"\nTerminé : {counts['song']} vidéos confirmées par chanson, {counts['todo']} à confirmer, "
              f"{counts['none']} sans groupe trouvé, {fail} échecs.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
