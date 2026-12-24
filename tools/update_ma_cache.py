#!/usr/bin/env python3
"""
Met à jour data/ma_cache.json avec les infos de Metal Archives.

Principe
--------
1. Lit data/clips.csv (colonne « ID METAL ARCHIVES ») puis data/bands.csv
   (fichiers générés par build_data.py ; adresses dans config.js).
2. Garde les ID Metal Archives distincts : il suffit de renseigner l'ID sur la ligne du clip.
3. Pour chaque ID qui n'est pas encore dans le cache, interroge Metal Archives avec la
   bibliothèque enmet et enregistre : pays, ville, année de formation, genre, thèmes,
   statut, label, logo.
4. Le site utilise ensuite ces infos EN PRIORITÉ ; si un groupe n'a pas d'ID (ou n'est pas
   trouvé), il garde les valeurs de ta feuille.

Usage
-----
    pip install enmet==0.9.1 curl_cffi
    python tools/update_ma_cache.py                 # nouveaux groupes seulement
    python tools/update_ma_cache.py --dry-run       # montre ce qui serait demandé, sans rien envoyer
    python tools/update_ma_cache.py --limit 0       # sans limite (premier remplissage)
    python tools/update_ma_cache.py --only 521,150  # forcer quelques IDs
    python tools/update_ma_cache.py --csv "data/Stream_Metal_Setlist - band.csv"   # fichier local

Le script est poli avec Metal Archives : une requête environ par seconde, et il s'arrête
tout seul si le site commence à refuser les demandes.
"""
import argparse
from urllib.parse import urlparse
import csv
import datetime as dt
import io
import json
import re
import sys
import time
import urllib.request
from pathlib import Path

import mc_common as C

ROOT = Path(__file__).resolve().parent.parent
CONFIG_JS = ROOT / "config.js"
CACHE_FILE = ROOT / "data" / "ma_cache.json"
LOCAL_FALLBACK = ROOT / "data" / "bands.csv"
LOCAL_CLIPS = ROOT / "data" / "clips.csv"
ID_COLUMN = "ID metal-archives"
MAX_CONSECUTIVE_FAILURES = 5
EXIT_BLOCKED = 3
RATE_LIMIT_WAITS = (20, 60, 120)  # secondes, pour les erreurs 429

TIME_TAG = re.compile(r"\((?:early|late|later|mid|present|current|formerly|originally)[^)]*\)", re.I)


# ---------------------------------------------------------------- utilitaires
def today():
    return dt.date.today().isoformat()


def squash(text):
    """Espaces normalisés ; 'N/A' devient vide."""
    t = re.sub(r"\s+", " ", (text or "").replace("\xa0", " ")).strip()
    return "" if t.upper() in {"N/A", "?"} else t


def latest_genre(raw):
    """
    « Progressive/Death/Doom Metal (early); Melodic Heavy Metal/Rock (later) »
        -> « Melodic Heavy Metal/Rock » (le style le plus récent, sans les mentions entre parenthèses).
    Sans mention d'époque (« Thrash Metal, Groove Metal »), le texte est gardé tel quel.
    """
    raw = squash(raw)
    if not raw or not TIME_TAG.search(raw):
        return raw.replace(";", ",") if raw else ""
    segments = [s.strip() for s in re.split(r"(?<=\))\s*[,;]\s*|;\s*", raw) if s.strip()]
    chosen = segments[-1] if segments else raw
    return squash(re.sub(r"\s*\([^)]*\)", "", chosen))


def read_text(source):
    if re.match(r"https?://", source):
        req = urllib.request.Request(source, headers={"User-Agent": "Mozilla/5.0 (metal-clips cache updater)"})
        with urllib.request.urlopen(req, timeout=60) as r:
            return r.read().decode("utf-8-sig")
    p = Path(source)
    if not p.is_absolute() and not p.exists() and (ROOT / p).exists():
        p = ROOT / p                      # chemin relatif (ex. « data/clips.csv ») : cherché depuis le dossier du site
    return p.read_text(encoding="utf-8-sig")


def find_csv_sources(arg):
    """Liste de (adresse, fichier de secours) : d'abord la feuille des CLIPS (colonne « ID METAL ARCHIVES »),
    puis la feuille des groupes. Avec --csv, seule la feuille indiquée est lue."""
    if arg:
        return [(arg, None)]
    out = []
    cfg = CONFIG_JS.read_text(encoding="utf-8") if CONFIG_JS.exists() else ""
    for key, local in (("clips", LOCAL_CLIPS), ("bands", LOCAL_FALLBACK)):
        m = re.search(key + r':\s*\{.*?file:\s*"([^"]+)"', cfg, re.S)
        if m:
            out.append((m.group(1), str(local)))
        elif local.exists():
            out.append((str(local), None))
    return out


def _norm_header(h):
    return re.sub(r"[\s\-_]+", " ", (h or "").strip().lower())


def read_ids(source, fallback=None):
    """Renvoie [(id, nom), …] pour les lignes qui ont un ID numérique."""
    try:
        text = read_text(source)
    except Exception as e:  # noqa: BLE001
        print(f"Impossible de lire la feuille ({e}).", file=sys.stderr)
        if fallback and Path(fallback).exists() and fallback != source:
            print(f"-> utilisation du fichier local {Path(fallback).name}", file=sys.stderr)
            text = read_text(fallback)
        else:
            raise
    rows = list(csv.DictReader(io.StringIO(text)))
    if not rows:
        print("  (feuille vide)")
        return []
    headers = {_norm_header(h): h for h in rows[0].keys() if h}
    id_h = headers.get(_norm_header(ID_COLUMN))
    name_h = headers.get("band")
    if not id_h:
        print(f"  colonne « {ID_COLUMN} » introuvable, feuille ignorée. Colonnes : {list(rows[0].keys())}", file=sys.stderr)
        return []
    seen, out = set(), []
    for r in rows:
        i = re.sub(r"\s", "", (r.get(id_h) or ""))
        if i.isdigit() and i not in seen:
            seen.add(i)
            out.append((i, (r.get(name_h) or "").strip() if name_h else ""))
    return out


def load_cache():
    if CACHE_FILE.exists():
        try:
            return json.loads(CACHE_FILE.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            print("ma_cache.json illisible : il est ignoré (sauvegarde .bak créée).", file=sys.stderr)
            CACHE_FILE.replace(CACHE_FILE.with_suffix(".json.bak"))
    return {}


def save_cache(cache):
    CACHE_FILE.parent.mkdir(parents=True, exist_ok=True)
    tmp = CACHE_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(cache, ensure_ascii=False, sort_keys=True, separators=(",", ":")), encoding="utf-8")
    tmp.replace(CACHE_FILE)


def days_since(iso):
    try:
        return (dt.date.today() - dt.date.fromisoformat(iso)).days
    except (TypeError, ValueError):
        return 10 ** 6


# ---------------------------------------------------------------- Metal Archives
_HTTP = {}      # session curl_cffi partagée (remplie par install_browser_http) : sert aussi à lire l'onglet « liens »
LINKS_URL = "https://www.metal-archives.com/link/ajax-list/type/band/id/{id}"
PLATFORMS = ("spotify", "youtube", "facebook", "instagram", "twitter", "tiktok", "bandcamp", "website")


def platform_of(url):
    host = re.sub(r"^(www|m|open|mobile)\.", "", (urlparse(url).netloc or "").lower())
    for plat, doms in (("spotify", ("spotify.com",)), ("youtube", ("youtube.com", "youtu.be")), ("facebook", ("facebook.com", "fb.com")),
                       ("instagram", ("instagram.com",)), ("twitter", ("twitter.com", "x.com")), ("tiktok", ("tiktok.com",)),
                       ("bandcamp", ("bandcamp.com",))):
        if any(host == d or host.endswith("." + d) for d in doms):
            return plat
    return None


def parse_links(html):
    """Page « liens » d'un groupe sur Metal Archives -> {spotify: url, youtube: url, …}.
    On prend en priorité les liens de la section « Official », sinon « Unofficial » ; marchandise, labels, tablatures… sont ignorés."""
    found = {}
    has_headers = bool(re.search(r'id="header_', html))
    section = "" if has_headers else "official"
    for row in re.split(r"(?i)<tr", html):
        m = re.search(r'id="header_([^"]+)"', row)
        if m:
            section = m.group(1).strip().lower()
            continue
        rank = 0 if section.startswith("official") and "merch" not in section else 1 if section.startswith("unofficial") else None
        if rank is None:
            continue
        for url in re.findall(r'href="(https?://[^"]+)"', row):
            if "metal-archives.com" in url:
                continue
            plat = platform_of(url) or ("website" if rank == 0 else None)
            if plat and (plat not in found or rank < found[plat][0]):
                found[plat] = (rank, url.replace("&amp;", "&"))
    return {p: u for p, (_, u) in found.items()}


def fetch_links(band_id):
    """Réseaux sociaux et chaîne YouTube du groupe (une requête). None si la connexion type Chrome n'est pas en place."""
    if not _HTTP:
        return None
    for wait in RATE_LIMIT_WAITS + (None,):
        C.ma_throttle()                                   # robots.txt : 3 secondes au minimum entre deux demandes
        r = _HTTP["session"].get(LINKS_URL.format(id=band_id), headers={**_HTTP["headers"], "X-Requested-With": "XMLHttpRequest"}, timeout=30)
        if r.status_code != 429 or wait is None:
            break
        print(f"   (429 : Metal Archives demande de ralentir, pause de {wait} s)", flush=True)
        time.sleep(wait)
    r.raise_for_status()
    return parse_links(r.text)


def add_links(rec, band_id):
    """Ajoute les liens à la fiche ; sans erreur, la date « links_checked » est posée (sinon on réessaiera au prochain passage)."""
    try:
        lk = fetch_links(band_id)
    except Exception as e:  # noqa: BLE001
        print(f"   (liens indisponibles : {type(e).__name__}: {str(e)[:80]})", file=sys.stderr)
        return False
    if lk is None:
        return False
    for p in PLATFORMS:
        rec.pop(p, None)
    rec.update(lk)
    rec["links_checked"] = today()
    return True


def install_browser_http(cookie=""):
    """Metal Archives (Cloudflare) refuse les requêtes Python classiques (403).
    On remplace la couche HTTP d'enmet par curl_cffi, qui imite l'empreinte d'un vrai Chrome.
    Renvoie True si c'est en place, False si curl_cffi manque (enmet utilisera alors requests)."""
    try:
        from curl_cffi import requests as cr
    except ImportError:
        return False
    from urllib.parse import urljoin

    from bs4 import BeautifulSoup
    import enmet.pages as pages

    session = cr.Session(impersonate="chrome")
    headers = {"Accept-Language": "en-US,en;q=0.9"}
    if cookie:
        headers["Cookie"] = cookie
    _HTTP["session"], _HTTP["headers"] = session, headers

    def _get(self, resource):
        url = urljoin(pages._METALLUM_URL, resource)
        # 429 = trop de requêtes : on patiente de plus en plus longtemps avant d'abandonner
        for wait in RATE_LIMIT_WAITS + (None,):
            C.ma_throttle()                               # robots.txt : 3 secondes au minimum entre deux demandes
            r = session.get(url, headers=headers, timeout=30)
            if r.status_code != 429 or wait is None:
                break
            retry_after = str(r.headers.get("Retry-After", "")).strip()
            pause = min(300, int(retry_after)) if retry_after.isdigit() else wait
            print(f"   (429 : Metal Archives demande de ralentir, pause de {pause} s)", flush=True)
            time.sleep(pause)
        r.raise_for_status()
        return BeautifulSoup(r.content, features="html.parser")

    pages._CachedSite._cached_get = _get
    return True


def fetch_band(band_id):
    """Interroge Metal Archives (enmet) et renvoie un dict prêt à être mis en cache."""
    from enmet import Band  # import tardif : --dry-run fonctionne sans enmet

    page = Band(band_id)._band_page
    name = page.name  # première lecture : déclenche la requête (404, blocage… remontent ici)

    def raw(label):
        try:
            el = page._get_header_item(label)
            return squash(el.text) if el is not None else ""
        except Exception:  # noqa: BLE001  champ absent sur la fiche
            return ""

    try:
        logo = page.logo_image_link
    except Exception:  # noqa: BLE001
        logo = ""
    if not isinstance(logo, str) or not logo:
        logo = ""
    elif logo.startswith("//"):
        logo = "https:" + logo
    elif logo.startswith("/"):
        logo = "https://www.metal-archives.com" + logo

    genre_full = raw("Genre:")
    formed = re.search(r"\d{4}", raw("Formed in:"))
    record = {
        "name": squash(name),
        "country": raw("Country of origin:"),
        "location": raw("Location:"),
        "formed_in": formed.group(0) if formed else "",
        "genre": latest_genre(genre_full),
        "genre_full": genre_full,
        "themes": raw("Themes:"),
        "status": raw("Status:"),
        "years_active": raw("Years active:"),
        "label": raw("Current label:") or raw("Last label:"),
        "logo": logo,
        "checked": today(),
    }
    if not record["country"] and not record["genre"]:
        raise RuntimeError("fiche vide (page de vérification ou limite atteinte ?)")
    return {k: v for k, v in record.items() if v != ""} | {"checked": today()}


def classify(exc):
    """'not_found' : le groupe n'existe pas (404) ; 'failure' : refus/blocage/panne (on réessaiera)."""
    resp = getattr(exc, "response", None)
    if resp is not None and getattr(resp, "status_code", None) == 404:
        return "not_found"
    return "failure"


# ---------------------------------------------------------------- programme principal
def main():
    ap = argparse.ArgumentParser(description="Met à jour data/ma_cache.json depuis Metal Archives (enmet).")
    ap.add_argument("--csv", help="adresse ou fichier de la feuille des groupes (par défaut : celle de config.js)")
    ap.add_argument("--limit", type=int, default=1500, help="nombre maximum de groupes interrogés (0 = sans limite)")
    ap.add_argument("--only", help="IDs à forcer, séparés par des virgules")
    ap.add_argument("--refresh-days", type=int, default=180, help="réinterroge les fiches plus vieilles que N jours (0 = jamais)")
    ap.add_argument("--new-clip-days", type=int, default=30,
                    help="relit la fiche d'un groupe dès qu'un clip plus récent que sa dernière lecture arrive, si celle-ci a plus de N jours (0 = désactivé)")
    ap.add_argument("--retry-days", type=int, default=30, help="réessaie les groupes introuvables après N jours")
    ap.add_argument("--delay", type=float, default=0.0, help="pause SUPPLÉMENTAIRE (secondes) entre deux groupes ; 3 s minimum sont déjà imposées entre deux demandes (robots.txt de Metal Archives)")
    ap.add_argument("--cookie", default="", help="en secours : cookies copiés de ton navigateur (ex. \"cf_clearance=...\")")
    ap.add_argument("--dry-run", action="store_true", help="n'interroge rien, affiche seulement la liste")
    args = ap.parse_args()

    entries, names = [], {}
    for source, fallback in find_csv_sources(args.csv):
        print(f"Lecture : {source[:90]}{'…' if len(source) > 90 else ''}")
        found = read_ids(source, fallback)
        new = [(i, n) for i, n in found if i not in names]
        for i, n in new:
            names[i] = n
        entries += new
        print(f"  {len(found)} ID Metal Archives ({len(new)} nouveaux).")
    print(f"{len(entries)} groupes distincts avec un ID Metal Archives.")

    cache = load_cache()
    newest = {}                       # ID -> date du clip le plus récent (pour relire la fiche quand un nouveau clip arrive)
    try:
        import mc_common as _C
        for r in _C.records():
            if r["status"] == "ok" and r["ma_id"] and r["published"][:10] > newest.get(r["ma_id"], ""):
                newest[r["ma_id"]] = r["published"][:10]
    except Exception as e:  # noqa: BLE001
        print(f"(dates des clips indisponibles : {e})")
    if args.only:
        todo = [i.strip() for i in args.only.split(",") if i.strip()]
    else:
        todo = []
        for i, _ in entries:
            rec = cache.get(i)
            if rec is None:
                todo.append(i)
            elif not rec.get("error") and not rec.get("country") and not rec.get("genre"):
                todo.append(i)  # fiche incomplète d'un passage précédent
            elif rec.get("error"):
                if days_since(rec.get("checked")) >= args.retry_days:
                    todo.append(i)
            elif args.refresh_days and days_since(rec.get("checked")) >= args.refresh_days:
                todo.append(i)
            elif (args.new_clip_days and newest.get(i, "") > (rec.get("checked") or "")
                  and days_since(rec.get("checked")) >= args.new_clip_days):
                todo.append(i)  # nouveau clip : statut, logo, label… ont peut-être changé
        # d'abord les groupes jamais interrogés
        todo.sort(key=lambda i: i in cache)
    links_only = [] if args.only else [i for i, _ in entries if i not in todo and (cache.get(i) or {}).get("country") is not None
                                       and not (cache.get(i) or {}).get("error") and not (cache.get(i) or {}).get("links_checked")]
    todo += links_only                   # fiches déjà relevées mais sans les liens : une seule requête chacune
    if args.limit and len(todo) > args.limit:
        print(f"{len(todo)} à interroger ; limité à {args.limit} pour cette fois (le reste suivra au prochain passage).")
        todo = todo[: args.limit]
    else:
        print(f"{len(todo)} à interroger.")

    if args.dry_run:
        for i in todo[:50]:
            print(f"  {i}  {names.get(i, '')}")
        if len(todo) > 50:
            print(f"  … et {len(todo) - 50} autres")
        return 0
    if not todo:
        print("Rien à faire : le cache est à jour.")
        return 0

    try:
        import enmet  # noqa: F401
    except ImportError:
        print("La bibliothèque enmet manque :  pip install enmet==0.9.1", file=sys.stderr)
        return 1

    if install_browser_http(args.cookie):
        print("Connexion type Chrome (curl_cffi) activée.")
    else:
        print("curl_cffi absent : connexion Python classique (souvent refusée en 403). "
              "Installe-le :  pip install curl_cffi", file=sys.stderr)

    ok = missing = failed = streak = 0
    try:
        for n, band_id in enumerate(todo, 1):
            label = f"[{n}/{len(todo)}] {band_id} {names.get(band_id, '')}".strip()
            try:
                if band_id in links_only:
                    rec = dict(cache[band_id])
                    ok_links = add_links(rec, band_id)
                    cache[band_id] = rec
                    print(f"{label} -> liens : {(', '.join(p for p in PLATFORMS if p in rec) or 'aucun') if ok_links else 'ÉCHEC'}")
                    streak = 0 if ok_links else streak + 1
                    if streak >= MAX_CONSECUTIVE_FAILURES:
                        print(f"\n{streak} échecs d'affilée : arrêt (reprise au prochain passage).", file=sys.stderr)
                        return EXIT_BLOCKED
                    if n % 25 == 0:
                        save_cache(cache)
                    time.sleep(max(0.0, args.delay))
                    continue
                cache[band_id] = fetch_band(band_id)
                time.sleep(min(1.0, args.delay))
                add_links(cache[band_id], band_id)
                ok += 1
                streak = 0
                print(f"{label} -> {cache[band_id].get('country', '?')} ({', '.join(p for p in PLATFORMS if p in cache[band_id]) or 'pas de liens'})")
            except Exception as e:  # noqa: BLE001
                if classify(e) == "not_found":
                    cache[band_id] = {"error": "not_found", "checked": today()}
                    missing += 1
                    streak = 0
                    print(f"{label} -> introuvable sur Metal Archives (404)")
                else:
                    failed += 1
                    streak += 1
                    print(f"{label} -> ÉCHEC : {type(e).__name__}: {str(e)[:120]}", file=sys.stderr)
                    if streak >= MAX_CONSECUTIVE_FAILURES:
                        print(f"\n{streak} échecs d'affilée : Metal Archives refuse peut-être les demandes "
                              "(protection anti-robots ou limite atteinte). Arrêt pour ne pas insister.", file=sys.stderr)
                        return EXIT_BLOCKED
            if n % 25 == 0:
                save_cache(cache)
            time.sleep(max(0.0, args.delay))
    finally:
        save_cache(cache)
        print(f"\nTerminé : {ok} mis à jour, {missing} introuvables, {failed} en échec. Cache : {len(cache)} groupes.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
