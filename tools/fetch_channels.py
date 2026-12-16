#!/usr/bin/env python3
"""
Récupère les vidéos des chaînes YouTube listées dans input/channels.txt (et les clips de input/manual_clips.txt)
et les range dans data/videos.json.

 - Chaîne jamais vue : tout l'historique est récupéré (avec une clé d'API YouTube).
 - Chaîne déjà connue : seulement les vidéos plus récentes que celles déjà en base.
 - Sans clé d'API : repli sur le flux RSS de la chaîne (les 15 dernières vidéos seulement, sans durée).

La clé gratuite se met dans la variable YOUTUBE_API_KEY (secret GitHub) ou dans le fichier tools/.youtube_key.

    python tools/fetch_channels.py
    python tools/fetch_channels.py --dry-run          # montre ce qui serait fait
    python tools/fetch_channels.py --full             # re-parcourt tout l'historique de toutes les chaînes
    python tools/fetch_channels.py --only "@MetalBladeRecords"
"""
import argparse
import html
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET

import mc_common as C
from progress import Progress

API_BASE = os.environ.get("YT_API_BASE", "https://www.googleapis.com/youtube/v3")
RSS_BASE = os.environ.get("YT_RSS_BASE", "https://www.youtube.com/feeds/videos.xml")
WEB_BASE = os.environ.get("YT_WEB_BASE", "https://www.youtube.com")
UA = "Mozilla/5.0 (compatible; metal-clips-bot/1.0)"
MAX_PAGES_UPDATE = 10          # pages de 50 vidéos parcourues au plus pour une chaîne déjà connue
SHORT_SECONDS = 45             # en dessous : probablement un Short, ignoré
EXIT_QUOTA = 3


class ApiError(Exception):
    def __init__(self, code, body=""):
        super().__init__(f"HTTP {code} {body[:200]}")
        self.code, self.body = code, body


def http_get(url, retries=4, backoff=3):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Language": "en-US,en;q=0.9"})
    for i in range(retries):
        try:
            with urllib.request.urlopen(req, timeout=40) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            body = e.read().decode("utf-8", "replace")
            if e.code in (429, 500, 502, 503, 504) and i < retries - 1:
                time.sleep(backoff * 2 ** i)
                continue
            raise ApiError(e.code, body)
        except (urllib.error.URLError, TimeoutError) as e:
            if i == retries - 1:
                raise ApiError(0, str(e))
            time.sleep(backoff * 2 ** i)


class Api:
    def __init__(self, key):
        self.key = key
        self.units = 0          # appels faits (1 appel = 1 unité de quota, sauf recherches, qu'on n'utilise pas)

    def get(self, endpoint, **params):
        params["key"] = self.key
        self.units += 1
        try:
            return json.loads(http_get(f"{API_BASE}/{endpoint}?{urllib.parse.urlencode(params)}"))
        except ApiError as e:
            if e.code == 403 and "quota" in e.body.lower():
                print("\nQuota de l'API YouTube épuisé pour aujourd'hui : on reprend demain (rien n'est perdu).", file=sys.stderr)
                raise SystemExit(EXIT_QUOTA)
            raise

    def channel(self, **by):
        data = self.get("channels", part="snippet,contentDetails", **by)
        items = data.get("items") or []
        if not items:
            return None
        it = items[0]
        return {"id": it["id"], "title": it["snippet"]["title"],
                "uploads": it.get("contentDetails", {}).get("relatedPlaylists", {}).get("uploads", "")}

    def playlist_page(self, playlist, token=""):
        p = {"part": "contentDetails", "playlistId": playlist, "maxResults": 50}
        if token:
            p["pageToken"] = token
        data = self.get("playlistItems", **p)
        ids = [it["contentDetails"]["videoId"] for it in data.get("items", [])]
        return ids, data.get("nextPageToken", "")

    def details(self, ids):
        """ids -> {id: fiche}. Les vidéos privées ou supprimées n'apparaissent pas."""
        out = {}
        for i in range(0, len(ids), 50):
            data = self.get("videos", part="snippet,contentDetails,status", id=",".join(ids[i:i + 50]))
            for it in data.get("items", []):
                sn, cd, st = it.get("snippet", {}), it.get("contentDetails", {}), it.get("status", {})
                out[it["id"]] = {
                    "id": it["id"], "title": sn.get("title", ""), "channel_id": sn.get("channelId", ""),
                    "channel": sn.get("channelTitle", ""), "published": sn.get("publishedAt", ""),
                    "duration": iso_duration(cd.get("duration", "")), "embeddable": st.get("embeddable", True),
                    "live": sn.get("liveBroadcastContent", "none"), "privacy": st.get("privacyStatus", "public"),
                }
        return out


def iso_duration(s):
    m = re.fullmatch(r"P(?:(\d+)D)?(?:T(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?)?", s or "")
    if not m:
        return None
    d, h, mi, se = (int(x or 0) for x in m.groups())
    return d * 86400 + h * 3600 + mi * 60 + se


# ---------------------------------------------------------------- chaînes à surveiller
def parse_channels():
    """input/channels.txt : une chaîne par ligne  ->  [{key, raw, band_channel, band_name}]"""
    out = []
    for line in C.read_lines(C.INPUT / "channels.txt"):
        parts = [p.strip() for p in line.split("|")]
        raw = parts[0]
        band_channel, band_name = False, ""
        for opt in parts[1:]:
            low = opt.lower()
            if low.startswith(("groupe", "band")):
                band_channel = True
                if "=" in opt:
                    band_name = opt.split("=", 1)[1].strip()
        out.append({"key": raw.lower().rstrip("/"), "raw": raw, "band_channel": band_channel, "band_name": band_name})
    return out


def web_resolve(raw):
    """Sans clé d'API : retrouve l'identifiant UC… d'une chaîne en lisant sa page."""
    url = raw if raw.startswith("http") else f"{WEB_BASE}/{raw.lstrip('/')}"
    page = http_get(url).decode("utf-8", "replace")
    m = (re.search(r'"externalId":"(UC[\w-]{22})"', page) or re.search(r'channel_id=(UC[\w-]{22})', page)
         or re.search(r'/channel/(UC[\w-]{22})', page))
    if not m:
        return None
    t = re.search(r'<meta property="og:title" content="([^"]*)"', page)
    return {"id": m.group(1), "title": html.unescape(t.group(1)) if t else "", "uploads": ""}


def resolve_channel(entry, api):
    raw = entry["raw"]
    m = re.search(r"(UC[\w-]{22})", raw)
    if api:
        if m:
            return api.channel(id=m.group(1))
        h = re.search(r"/(@[^/?#\s]+)", raw) or re.fullmatch(r"(@[^/\s]+)", raw)
        if h:
            return api.channel(forHandle=h.group(1))
        u = re.search(r"/user/([^/?#\s]+)", raw)
        if u:
            return api.channel(forUsername=u.group(1))
        return web_resolve(raw)          # /c/NomPersonnalisé : on lit la page
    if m:
        return {"id": m.group(1), "title": "", "uploads": ""}
    return web_resolve(raw)


def rss_videos(channel_id):
    root = ET.fromstring(http_get(f"{RSS_BASE}?channel_id={channel_id}", retries=5, backoff=0.5))   # le RSS de YouTube répond 503 une fois sur deux par moments : plusieurs essais rapprochés (0,5 s, 1 s, 2 s, 4 s)
    ns = {"a": "http://www.w3.org/2005/Atom", "yt": "http://www.youtube.com/xml/schemas/2015"}
    out = []
    for e in root.findall("a:entry", ns):
        vid = e.findtext("yt:videoId", default="", namespaces=ns)
        if vid:
            out.append({"id": vid, "title": e.findtext("a:title", default="", namespaces=ns),
                        "channel_id": channel_id, "channel": e.findtext("a:author/a:name", default="", namespaces=ns),
                        "published": e.findtext("a:published", default="", namespaces=ns), "duration": None,
                        "embeddable": True, "live": "none", "privacy": "public"})
    return out


def to_record(d, source, added, short=False):
    rec = {"id": d["id"], "title": d["title"], "channel_id": d["channel_id"], "channel": d["channel"],
           "published": d["published"], "duration": d["duration"], "embeddable": d["embeddable"],
           "source": source, "added": added}
    if short:
        rec["short"] = True                      # vraie vidéo « Short » (liste officielle des Shorts de la chaîne)
        rec["ignore"] = "short"
    elif d.get("duration") is not None and 0 < d["duration"] < SHORT_SECONDS:
        rec["ignore"] = "short"
    return rec


# ---------------------------------------------------------------- clips ajoutés à la main
def manual_entries():
    """Clips saisis à la main : input/legacy_clips.txt (import de l'ancienne feuille) puis input/manual_clips.txt (prioritaire)."""
    out = {}
    for fname in ("legacy_clips.txt", "manual_clips.txt"):
        for line in C.read_lines(C.INPUT / fname):
            p = [x.strip() for x in line.split("|")]
            vid = C.video_id_of(p[0])
            if not vid:
                print(f"{fname} : ligne ignorée (vidéo non reconnue) : {line}")
                continue
            ov = {k: v for k, v in (("band", p[1] if len(p) > 1 else ""), ("song", p[2] if len(p) > 2 else ""),
                                    ("id", p[3] if len(p) > 3 else "")) if v}
            out[vid] = ov
    return out


def oembed(vid):
    url = f"{WEB_BASE}/oembed?url=" + urllib.parse.quote(f"https://www.youtube.com/watch?v={vid}") + "&format=json"
    d = json.loads(http_get(url))
    return {"id": vid, "title": d.get("title", ""), "channel_id": "", "channel": d.get("author_name", ""),
            "published": C.now_iso(), "duration": None, "embeddable": True, "live": "none", "privacy": "public"}


def fetch_new(ch, raw, api, videos, full=False):
    """Vidéos nouvelles d'UNE chaîne déjà résolue (ch["id"]) -> (liste de fiches, première_fois).
    Avec la clé d'API : historique complet la première fois, ensuite seulement ce qui est plus récent que ce qu'on a déjà.
    Sans clé : flux RSS (15 dernières vidéos)."""
    e = {"raw": raw}
    first_time = full or not ch.get("full_done")
    new = []
    if api:
        # Shorts : liste officielle « UUSH… » de la chaîne (une page de 50 par jour suffit après la première fois)
        short_ids = set()
        first_shorts = first_time or not ch.get("shorts_done")
        try:
            token, pages = "", 0
            while True:
                page_ids, token = api.playlist_page("UUSH" + ch["id"][2:], token)
                pages += 1
                short_ids.update(page_ids)
                unknown = [i for i in page_ids if not (videos.get(i) or {}).get("short")]
                if not token or (not first_shorts and (not unknown or pages >= MAX_PAGES_UPDATE)):
                    break
            ch["shorts_done"] = True
        except ApiError as err:
            if err.code not in (400, 404):         # 404 : chaîne sans Shorts
                print(f"[{e['raw']}] Shorts indisponibles ({err})", file=sys.stderr)
        for sid in short_ids:
            v = videos.get(sid)
            if v and v.get("source") != "manual" and not v.get("short"):
                v["short"], v["ignore"] = True, "short"
        playlist = ch.get("uploads") or "UU" + ch["id"][2:]
        token, pages, ids = "", 0, []
        while True:
            page_ids, token = api.playlist_page(playlist, token)
            pages += 1
            ids += page_ids
            unknown = [i for i in page_ids if i not in videos]
            if not token or (not first_time and (not unknown or pages >= MAX_PAGES_UPDATE)):
                break
        todo = [i for i in dict.fromkeys(ids) if i not in videos]
        for d in api.details(todo).values():
            if d["live"] in ("upcoming", "live") or d["privacy"] == "private":
                continue                          # première / direct pas encore terminé : repris au prochain passage
            new.append(to_record(d, "channel", C.today(), short=d["id"] in short_ids))
    else:
        if first_time:
            print(f"[{e['raw']}] sans clé d'API : seulement les 15 dernières vidéos.")
        for d in rss_videos(ch["id"]):
            if d["id"] not in videos and d["published"] <= C.now_iso():
                new.append(to_record(d, "channel", C.today()))
    return new, first_time


def main():
    ap = argparse.ArgumentParser(description="Récupère les vidéos des chaînes YouTube surveillées.")
    ap.add_argument("--dry-run", action="store_true", help="n'écrit rien, montre ce qui serait fait")
    ap.add_argument("--full", action="store_true", help="re-parcourt tout l'historique de chaque chaîne")
    ap.add_argument("--only", help="ne traite que la chaîne dont la ligne contient ce texte")
    args = ap.parse_args()

    key = C.api_key()
    api = Api(key) if key else None
    print("Mode : API YouTube (historique complet)" if api else
          "Mode : flux RSS (SANS clé d'API : seulement les 15 dernières vidéos par chaîne, sans durée)")
    entries = parse_channels()
    if args.only:
        entries = [e for e in entries if args.only.lower() in e["raw"].lower()]
    state, videos = C.load_json(C.CHANNELS_FILE), C.load_json(C.VIDEOS_FILE)
    added_total, problems = 0, 0
    if not entries:
        print("input/channels.txt est vide : aucune chaîne à surveiller.")

    prog = Progress("Chaînes de labels", len(entries))
    for e in entries:
        prog.start(e["raw"])
        ch = state.setdefault(e["key"], {})
        ch.update({"input": e["raw"], "band_channel": e["band_channel"], "band_name": e["band_name"]})
        try:
            if not ch.get("id"):
                info = resolve_channel(e, api)
                if not info:
                    prog.log(f"[{e['raw']}] chaîne introuvable : vérifie l'adresse.", err=True)
                    problems += 1
                    prog.finish_item(e["raw"])
                    continue
                ch.update({"id": info["id"], "title": info["title"], "uploads": info["uploads"]})
            new, first_time = fetch_new(ch, e["raw"], api, videos, full=args.full)
            if new and not ch.get("title"):
                ch["title"] = new[0]["channel"]
            for r in new:
                videos[r["id"]] = r
            added_total += len(new)
            if not args.dry_run:
                ch["full_done"] = True
                ch["last_run"] = C.today()
                pubs = [v["published"] for v in videos.values() if v.get("channel_id") == ch["id"] and v.get("published")]
                if pubs:
                    ch["last_published"] = max(pubs)
            prog.finish_item(ch.get("title") or e["raw"] , len(new))
            if first_time and api and new:
                prog.log(f"   ({ch.get('title') or e['raw']} : historique complet récupéré)")
            if not args.dry_run:                      # progression conservée : si le quota s'épuise plus loin, on reprend ici, pas au début
                C.save_json(C.VIDEOS_FILE, videos)
                C.save_json(C.CHANNELS_FILE, state)
        except ApiError as err:
            prog.log(f"[{e['raw']}] erreur : {err}", err=True)
            problems += 1
            prog.finish_item(e["raw"])
    prog.close(f"{len(entries)} chaîne(s) de labels contrôlée(s).")

    # clips manuels
    manual = manual_entries()
    need = [v for v in manual if v not in videos]
    fetched = {}
    if need and api:
        try:
            fetched = api.details(need)
        except ApiError as err:
            print(f"clips manuels : erreur {err}", file=sys.stderr)
    for vid, ov in manual.items():
        if vid not in videos:
            d = fetched.get(vid)
            if not d:
                try:
                    d = oembed(vid)
                except (ApiError, ValueError) as err:
                    print(f"[manuel {vid}] impossible de lire la vidéo ({err}) : réessayé au prochain passage.", file=sys.stderr)
                    continue
            videos[vid] = to_record(d, "manual", C.today())
            videos[vid].pop("ignore", None)
            added_total += 1
            print(f"[manuel] {d['title'] or vid} ajouté")
        videos[vid]["manual"] = ov
    for vid, v in videos.items():              # un clip retiré de manual_clips.txt n'a plus de réglages manuels
        if v.get("manual") is not None and vid not in manual:
            v.pop("manual")

    print(f"\nTotal : {added_total} vidéo(s) ajoutée(s), {C.base_summary(videos)}." + (f" {problems} problème(s)." if problems else ""))
    if args.dry_run:
        print("(essai : rien n'a été écrit)")
        return 0
    C.save_json(C.VIDEOS_FILE, videos)
    C.save_json(C.CHANNELS_FILE, state)
    return 1 if problems and not added_total else 0


if __name__ == "__main__":
    sys.exit(main())
