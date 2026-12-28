#!/usr/bin/env python3
"""
Surveille la chaîne YouTube de chaque groupe et ajoute ses nouvelles vidéos (data/videos.json).
Les vidéos d'une chaîne de groupe sont « confirmées par chaîne » : elles sont liées au groupe sans autre vérification.

D'où vient la chaîne d'un groupe :
    1. la colonne « YouTube » de sa fiche manuelle (input/extra_bands.csv)   <- ta saisie PRIME toujours
    2. le lien YouTube relevé sur Metal Archives (data/ma_cache.json)
  Seules les adresses de CHAÎNE comptent (/@nom, /channel/UC…, /c/nom, /user/nom) : une vidéo, une playlist… sont ignorées.

Contrôle du nom (chaînes venant de Metal Archives seulement) : le nom du groupe doit se retrouver dans l'adresse ou dans le nom de
la chaîne. Sinon la chaîne est mise « à vérifier » (onglet « Chaînes à vérifier » de la revue) et n'est PAS suivie tant que tu ne l'as
pas acceptée. Une chaîne refusée n'est plus jamais reproposée (sauf si l'adresse change). Une chaîne saisie à la main n'est pas contrôlée.

Suivi :
    - première fois         : tout l'historique (API YouTube), 1 unité de quota pour 50 vidéos
    - ensuite, chaque jour  : flux RSS de la chaîne (sans quota) ; l'API ne sert qu'à lire les vidéos nouvelles
    - une fois par mois     : un passage API pour rattraper ce que le flux RSS (15 dernières vidéos) aurait pu manquer
  Les chaînes de labels (fetch_channels.py) passent toujours avant : ce script ne s'occupe que du quota restant (--max-units).

    python tools/band_channels.py --dry-run         # liste ce qui serait fait, sans rien écrire ni appeler YouTube
    python tools/band_channels.py                   # au plus 600 unités de quota et 400 chaînes par lancement
    python tools/band_channels.py --limit 50        # palier de test : 50 nouvelles chaînes au plus
    python tools/band_channels.py --max-units 200
"""
import argparse
import csv
import datetime as dt
import re
import sys
import time
import unicodedata
import zlib

import fetch_channels as F
import mc_common as C
from progress import Progress

CHANNEL_URL = re.compile(r"^https?://(?:www\.|m\.|[a-z]{2}\.)?youtube\.com/(@[^/?#\s]+|channel/UC[\w-]{22}|c/[^/?#\s]+|user/[^/?#\s]+)(?:[/?#].*)?$", re.I)
SUFFIXES = ("official", "band", "music", "metal", "tv", "yt", "channel", "tube", "topic", "vevo", "officiel", "oficial")
EXIT_BLOCKED = 4            # YouTube refuse le flux RSS (503) malgré les pauses : on arrête, le reste reprendra au prochain lancement
MAX_PAUSES = 3              # pauses de 60 s sans aucun succès entre-temps avant d'abandonner
MONTHLY_DAYS = 30           # un passage API de rattrapage par mois et par chaîne
RETRY_ERROR_DAYS = 14       # chaîne introuvable : on réessaie après ce délai
SAVE_EVERY = 25


# ---------------------------------------------------------------- aides
def nk(s):
    """Nom réduit à ses lettres et chiffres, sans accents, en minuscules."""
    t = unicodedata.normalize("NFD", str(s or ""))
    return re.sub(r"[^a-z0-9]", "", "".join(c for c in t if not unicodedata.combining(c)).lower())


RESERVED = {"watch", "playlist", "results", "feed", "embed", "shorts", "live", "hashtag", "channel", "user", "c", "post", "about", "premium",
            "gaming", "music", "podcasts", "redirect", "attribution_link", "oembed", "s", "t", "v", "clip", "playables", "intl", "tv",
            "movies", "channels", "account", "reporthistory", "howyoutubeworks", "t", "kids", "yt", "supported_browsers"}
OLD_URL = re.compile(r"^https?://(?:www\.|m\.|[a-z]{2}\.)?youtube\.com/([A-Za-z0-9._-]{3,100})/?(?:[?#].*)?$", re.I)      # ancienne adresse : youtube.com/nom


def channel_url(raw):
    """Adresse normalisée d'une chaîne, ou None si ce n'est pas une adresse de chaîne.
    youtube.com/nom (ancien format sans /@ ni /c/) est accepté et devient youtube.com/c/nom."""
    raw = (raw or "").strip()
    m = CHANNEL_URL.match(raw)
    if m:
        return "https://www.youtube.com/" + m.group(1)
    m = OLD_URL.match(raw)
    if m and m.group(1).lower() not in RESERVED:
        return "https://www.youtube.com/c/" + m.group(1)
    return None


def handle_of(url):
    """Partie « nom » de l'adresse (vide pour /channel/UC…, qui ne contient aucun nom)."""
    m = re.search(r"youtube\.com/(?:@|c/|user/)([^/?#\s]+)", url or "", re.I)
    return m.group(1) if m else ""


def name_ok(band, *texts):
    """Le nom du groupe se retrouve-t-il dans l'adresse / le nom de la chaîne ?
    Noms courts (≤ 5 lettres : Ghost, Dark…) : égalité, ou avec un suffixe du genre « official »."""
    b = nk(band)
    if not b:
        return False
    for t in texts:
        h = nk(t)
        if not h:
            continue
        if len(b) <= 5:
            if h == b or any(h in (b + s, "the" + b, "the" + b + s) for s in SUFFIXES):
                return True
        elif b in h or (len(h) >= 5 and b.startswith(h)):
            return True
    return False


def days_since(iso):
    try:
        return (dt.date.fromisoformat(C.today()) - dt.date.fromisoformat((iso or "")[:10])).days
    except ValueError:
        return 10 ** 6


# ---------------------------------------------------------------- d'où viennent les chaînes
def read_extra():
    f = C.INPUT / "extra_bands.csv"
    if not f.exists():
        return []
    with open(f, newline="", encoding="utf-8-sig") as fh:
        return list(csv.DictReader(fh))


def candidates():
    """-> (dict ID groupe -> {name, url, source}, liste des adresses refusées pour leur forme [(ID, nom, adresse)])"""
    out, bad = {}, []
    for bid, rec in C.load_json(C.MA_CACHE_FILE).items():
        raw = (rec.get("youtube") or "").strip()
        if not raw:
            continue
        url = channel_url(raw)
        if url:
            out[bid] = {"name": rec.get("name") or bid, "url": url, "source": "ma"}
        else:
            bad.append((bid, rec.get("name") or bid, raw))
    for row in read_extra():
        low = {(k or "").strip().lower(): (v or "").strip() for k, v in row.items()}
        bid, raw = low.get("id metal-archives", ""), low.get("youtube", "")
        if not bid or not raw:
            continue
        url = channel_url(raw)
        if url:
            out[bid] = {"name": low.get("band") or bid, "url": url, "source": "manual"}      # la saisie manuelle prime
        else:
            bad.append((bid, low.get("band") or bid, raw))
    f2 = C.INPUT / "chaines_manuelles.txt"          # « ID Metal Archives | adresse | nom » : écrit par la fusion d'une fiche manuelle
    for line in C.read_lines(f2):
        p = [x.strip() for x in line.split("|")]
        if len(p) < 2 or not p[0] or not p[1]:
            continue
        url = channel_url(p[1])
        if url:
            base = p[0].split("+")[0]          # « 4220+2 » : 2e chaîne du groupe 4220 (le groupe peut en avoir plusieurs)
            out[p[0]] = {"name": (p[2] if len(p) > 2 and p[2] else "") or (out.get(base) or {}).get("name") or base, "url": url, "source": "manual"}
        else:
            bad.append((p[0], p[2] if len(p) > 2 else p[0], p[1]))
    return out, bad


# ---------------------------------------------------------------- une chaîne
def resolve(url, api):
    """Identifiant UC… de la chaîne. Pour /c/nom (et youtube.com/nom) : l'API ne sait pas lire ces adresses ;
    on essaie le @nom (le même nom est souvent devenu son @), puis l'ancien nom d'utilisateur, puis la page web."""
    m = re.search(r"/c/([^/?#\s]+)", url)
    if api and m:
        for by in ({"forHandle": "@" + m.group(1)}, {"forUsername": m.group(1)}):
            try:
                info = api.channel(**by)
            except F.ApiError:
                info = None
            if info:
                return info
        try:
            return F.web_resolve(url)
        except F.ApiError:
            return None
    try:
        return F.resolve_channel({"raw": url}, api)
    except F.ApiError:
        return None


def decide(bid, cand, api, state):
    """Résout la chaîne (identifiant UC…) et décide : ok / review. Met à jour state[bid]. Renvoie False si introuvable."""
    st = state.setdefault(bid, {})
    st.update({"name": cand["name"], "url": cand["url"], "source": cand["source"]})
    info = resolve(cand["url"], api)
    if not info:
        st.update({"status": "error", "note": "chaîne introuvable", "checked": C.today()})
        return False
    if st.get("id") and st["id"] != info["id"]:                # la chaîne a changé (adresse corrigée) : historique complet à refaire pour la nouvelle
        for k in ("full_done", "api_checked", "last_run", "via_done"):
            st.pop(k, None)
    st.update({"id": info["id"], "title": info.get("title", ""), "uploads": info.get("uploads", ""), "checked": C.today()})
    st.pop("note", None)
    st.pop("empty", None)                                       # adresse (re)examinée : on repart de zéro
    st.pop("error", None)
    twin = next((b for b, o in state.items() if b != bid and o.get("id") == info["id"] and o.get("status") == "ok"), None)
    if cand["source"] == "manual":
        st["status"] = "ok"                                     # ton choix : pas de contrôle
    elif twin:
        st["status"], st["note"] = "review", f"cette chaîne est déjà suivie pour {state[twin].get('name', twin)}"
    elif name_ok(cand["name"], handle_of(cand["url"]), info.get("title", "")):
        st["status"] = "ok"
    else:
        st["status"], st["note"] = "review", "le nom du groupe n'apparaît ni dans l'adresse ni dans le nom de la chaîne"
    return True


class YtBlocked(Exception):
    pass


def poll_rss(st, api, videos, fallback=True):
    """Chaîne suivie, jour ordinaire : flux RSS (gratuit) ; l'API ne lit que les vidéos nouvelles.
    Si le RSS reste en panne (503 de YouTube) : repli sur l'API (1 unité = les 50 dernières vidéos de la chaîne)."""
    try:
        feed = [d for d in F.rss_videos(st["id"]) if d["id"] not in videos and d["published"] <= C.now_iso()]
    except F.ApiError as err:
        if not (api and fallback and err.code in (0, 429, 500, 502, 503, 504)):
            raise
        ids, _ = api.playlist_page("UU" + st["id"][2:])
        det = api.details([i for i in ids if i not in videos]) if ids else {}
        feed = [d for d in det.values() if d["published"] <= C.now_iso()]
        st["via_api"] = C.today()
        return [F.to_record(d, "channel", C.today()) for d in feed if d["live"] not in ("upcoming", "live") and d["privacy"] != "private"]
    if not feed:
        return []
    if not api:
        return [F.to_record(d, "channel", C.today()) for d in feed]
    new = []
    for d in api.details([d["id"] for d in feed]).values():
        if d["live"] in ("upcoming", "live") or d["privacy"] == "private":
            continue
        new.append(F.to_record(d, "channel", C.today()))
    return new


def update(bid, st, api, videos, full=False, sweep=True, fallback=None):
    """Nouvelles vidéos d'une chaîne suivie -> liste de fiches. sweep=False : pas de contrôle mensuel par l'API (quota du lancement épuisé)."""
    first = not st.get("full_done")
    if api and (first or full or (sweep and days_since(st.get("api_checked")) >= MONTHLY_DAYS)):
        new, _ = F.fetch_new(st, st.get("url", ""), api, videos, full=first or full)
        st["api_checked"] = C.today()
    else:
        new = poll_rss(st, api, videos, fallback=sweep if fallback is None else fallback)
    for r in new:                                    # vidéo publiée par une autre chaîne (ex. KornVEVO) mais listée par la chaîne du groupe
        if st.get("id") and r.get("channel_id") and r["channel_id"] != st["id"]:
            r["via"] = st["id"]
    if api:
        st["full_done"] = True           # sans clé d'API, seul le flux RSS a été lu : l'historique reste à faire
    st["last_run"] = C.today()
    st.pop("error", None)                # dernier relevé réussi : l'erreur d'un jour précédent ne compte plus
    return new


def repair_via(args):
    """Relit la liste des vidéos de chaque chaîne suivie (sans détails : 1 unité par 50 vidéos) et marque `via`
    sur les vidéos publiées par une AUTRE chaîne (ex. KornVEVO sur la chaîne officielle de Korn)."""
    key = C.api_key()
    if not key:
        print("Il faut la clé d'API YouTube pour cette réparation.")
        return 1
    api = F.Api(key)
    state = C.load_json(C.BAND_CHANNELS_FILE)
    videos = C.load_json(C.VIDEOS_FILE)
    todo = [b for b, st in state.items() if st.get("status") == "ok" and st.get("id") and not st.get("via_done") and not st.get("empty")]
    if args.only:
        q = args.only.lower()
        todo = [b for b in todo if q == b.lower() or q in (state[b].get("name") or "").lower()]
    print(f"Réparation « via » : {len(todo)} chaîne(s) à relire (1 unité de quota par page de 50 vidéos).")
    prog = Progress("Chaînes relues", len(todo))
    tagged, since = 0, 0

    def save():
        C.save_json(C.BAND_CHANNELS_FILE, {**C.load_json(C.BAND_CHANNELS_FILE), **{b: state[b] for b in state if state[b].get("via_done")}})
        if tagged:
            C.save_json(C.VIDEOS_FILE, videos)

    stopped = ""
    try:
        for bid in todo:
            if args.max_units and api.units >= args.max_units:
                stopped = f"limite de {args.max_units} unités atteinte : relance la même commande pour continuer."
                break
            st = state[bid]
            prog.start(st.get("name") or bid)
            n, token = 0, ""
            try:
                while True:
                    ids, token = api.playlist_page("UU" + st["id"][2:], token)
                    for i in ids:
                        v = videos.get(i)
                        if v and v.get("channel_id") and v["channel_id"] != st["id"] and not v.get("via"):
                            v["via"] = st["id"]
                            n += 1
                    if not token:
                        break
                st["via_done"] = True
            except F.ApiError as err:
                prog.log(f"[{st.get('name')}] erreur : {' '.join(str(err).split())[:100]}", err=True)
            tagged += n
            prog.finish_item(st.get("name") or bid, n, "vidéo rattachée")
            since += 1
            if since >= SAVE_EVERY:
                save()
                since = 0
    except SystemExit as e:
        save()
        prog.close()
        print("Quota YouTube épuisé : relance la même commande demain pour continuer.", file=sys.stderr)
        return e.code or 3
    save()
    prog.close(f"Terminé : {tagged} vidéo(s) rattachée(s) à la chaîne du groupe qui les liste. {stopped}")
    return 0


# ---------------------------------------------------------------- programme
def main():
    ap = argparse.ArgumentParser(description="Suit les chaînes YouTube des groupes.")
    ap.add_argument("--dry-run", action="store_true", help="liste ce qui serait fait, sans appeler YouTube ni rien écrire")
    ap.add_argument("--limit", type=int, default=400, help="nouvelles chaînes (examen + historique complet) traitées au plus par lancement ; les relevés RSS quotidiens ne sont pas limités (0 = sans limite)")
    ap.add_argument("--lent", type=float, default=8.0, help="signale les chaînes qui ont pris plus de N secondes (0 = jamais)")
    ap.add_argument("--rss-delay", type=float, default=0.3, help="pause (secondes) entre deux flux RSS, pour ne pas se faire freiner par YouTube (0 = aucune)")
    ap.add_argument("--max-fallback", type=int, default=400, help="si le flux RSS d'une chaîne est refusé (503), nombre maximum de chaînes relevées à la place par l'API (1 à 2 unités chacune) par lancement")
    ap.add_argument("--max-units", type=int, default=600, help="quota YouTube utilisé au plus par lancement (1 appel = 1 unité)")
    ap.add_argument("--only", help="ne traite que le groupe (ID Metal Archives ou morceau du nom) correspondant")
    ap.add_argument("--repair-via", action="store_true", help="réparation (une fois) : relie aux chaînes de groupes les vidéos publiées par une autre chaîne (VEVO…) ; coûte environ 1 unité par 50 vidéos")
    args = ap.parse_args()
    if args.repair_via:
        return repair_via(args)

    cands, bad = candidates()
    state = C.load_json(C.BAND_CHANNELS_FILE)
    if args.only:
        q = args.only.lower()
        cands = {b: c for b, c in cands.items() if q == b.lower() or q in c["name"].lower()}

    # ce qui change depuis la dernière fois : adresse modifiée -> on réévalue ; refusée / à vérifier -> on n'y touche pas
    todo_decide, todo_fetch = [], []
    for bid, c in cands.items():
        st = state.get(bid) or {}
        if st.get("url") != c["url"] or st.get("source") != c["source"]:
            todo_decide.append(bid)
        elif st.get("status") == "error":
            if days_since(st.get("checked")) >= RETRY_ERROR_DAYS:
                todo_decide.append(bid)
        elif st.get("status") == "off":
            st["status"] = "ok"                                  # l'adresse est revenue : on reprend le suivi
            todo_fetch.append(bid)
        elif st.get("status") == "ok" and st.get("last_run") != C.today() and not st.get("empty"):   # « vide » (décidé dans la revue) : plus relevée
            todo_fetch.append(bid)
    for bid in list(state):                                      # fiche retirée / adresse supprimée : on arrête de suivre
        if bid not in cands and not args.only and state[bid].get("status") == "ok" and state[bid].get("source"):
            state[bid]["status"] = "off"
    # contrôle mensuel par l'API : les chaînes qui n'en ont jamais eu sont étalées sur 30 jours (sinon elles tombent toutes
    # à échéance le même jour, mangent le quota et bloquent le relevé RSS quotidien des autres)
    for b in todo_fetch:
        st = state[b]
        if st.get("full_done") and not st.get("api_checked"):
            st["api_checked"] = (dt.date.today() - dt.timedelta(days=zlib.crc32(b.encode()) % MONTHLY_DAYS)).isoformat()
    never = [b for b in todo_fetch if not state[b].get("full_done")]
    status = {}
    for st in state.values():
        status[st.get("status")] = status.get(st.get("status"), 0) + 1

    n_man = sum(1 for c in cands.values() if c["source"] == "manual")
    print(f"{len(cands)} chaîne(s) de groupes trouvée(s) ({n_man} saisie(s) à la main, {len(cands) - n_man} via Metal Archives).")
    if bad:
        print(f"{len(bad)} adresse(s) YouTube ignorée(s) : ce n'est pas une adresse de chaîne (vidéo, playlist…).")
        for bid, name, raw in bad[:5]:
            print(f"    {name} : {raw}")
    print(f"À examiner : {len(todo_decide)} nouvelle(s) ; à relever aujourd'hui : {len(todo_fetch)} ({len(never)} jamais relevée(s), historique complet).")
    print("État connu : " + (", ".join(f"{n} {k}" for k, n in sorted(status.items(), key=lambda x: str(x[0]))) or "rien encore"))
    if args.dry_run:
        for bid in (todo_decide + never)[:20]:
            c = cands[bid]
            print(f"    {c['name']}  ->  {c['url']}  [{'à la main' if c['source'] == 'manual' else 'Metal Archives'}]")
        est = len(todo_decide) + (len(never) + len(todo_decide)) * 3
        print(f"Quota estimé : au moins {est} unité(s) (examen d'une chaîne = 1, historique complet = 3 et plus selon sa taille ; "
              "les relevés quotidiens passent par RSS, sans quota).")
        print("(essai : rien n'a été écrit)")
        return 0

    key = C.api_key()
    api = F.Api(key) if key else None
    if not api:
        print("Pas de clé d'API YouTube : adresses @… / UC… / chaîne web lues sans quota, mais seulement les 15 dernières vidéos par chaîne.")
    videos = C.load_json(C.VIDEOS_FILE)
    # les chaînes nouvelles (examen + historique complet, qui coûtent du quota) sont limitées par --limit ;
    # les relevés quotidiens par RSS (gratuits) se font pour toutes les chaînes dues
    heavy = todo_decide + [b for b in todo_fetch if not state[b].get("full_done")]
    light = sorted((b for b in todo_fetch if state[b].get("full_done")), key=lambda b: state[b].get("last_run", ""))
    queue = (heavy[: args.limit] if args.limit else heavy) + light
    prog = Progress("Chaînes de groupes", len(queue))
    added, problems, since_save, stopped, busy, pauses, fb_used = 0, 0, 0, "", 0, 0, 0

    def save():
        for bid, d in C.load_json(C.BAND_CHANNELS_FILE).items():          # décision prise dans la revue pendant le lancement : elle gagne
            if bid in state and d.get("decided") and d.get("decided") != state[bid].get("decided"):
                state[bid]["status"], state[bid]["decided"] = d.get("status"), d["decided"]
        C.save_json(C.BAND_CHANNELS_FILE, state)
        if added:
            C.save_json(C.VIDEOS_FILE, videos)

    try:
        for bid in queue:
            over = bool(api and api.units >= args.max_units)
            if over and (bid in todo_decide or not (state.get(bid) or {}).get("full_done")):
                stopped = f"limite de {args.max_units} unités de quota atteinte pour ce lancement : les nouvelles chaînes reprendront au prochain (les relevés RSS ont continué)."
                continue                                  # examen / historique complet = quota : on saute, mais le RSS gratuit des autres continue
            c = cands[bid]
            st0 = state.get(bid) or {}                  # chaîne nouvelle : pas encore d'état
            if bid in todo_decide:
                mode = "API · examen"
            elif not st0.get("full_done"):
                mode = "API · historique complet"
            elif not over and days_since(st0.get("api_checked")) >= MONTHLY_DAYS:
                mode = "API · contrôle mensuel"
            else:
                mode = "RSS"
            label = f"{c['name']}  [{mode}]"
            prog.start(label)
            t0 = time.time()
            try:
                if bid in todo_decide:
                    if not decide(bid, c, api, state):
                        prog.log(f"[{c['name']}] chaîne introuvable ({c['url']})", err=True)
                        problems += 1
                        prog.finish_item(c["name"])
                        continue
                    if state[bid]["status"] != "ok":
                        prog.log(f"   à vérifier : {c['name']} -> {state[bid].get('title') or c['url']}")
                        prog.finish_item(c["name"])
                        continue
                st = state[bid]
                via_before = st.get("via_api")
                new = update(bid, st, api, videos, sweep=not over, fallback=fb_used < args.max_fallback)
                if st.get("via_api") == C.today() and via_before != C.today():
                    fb_used += 1                              # RSS refusé : relevée par l'API à la place
                busy = pauses = 0
                if mode == "RSS" and args.rss_delay:
                    time.sleep(args.rss_delay)
                if args.lent and time.time() - t0 > args.lent:
                    prog.log(f"[{c['name']}] lent : {time.time() - t0:.0f} s ({mode})")
                for r in new:
                    videos[r["id"]] = r
                added += len(new)
                if new:
                    st["last_published"] = max([st.get("last_published", "")] + [r["published"] for r in new])
                    st["videos"] = st.get("videos", 0) + len(new)
                prog.finish_item(c["name"], len(new))
            except F.ApiError as err:
                why = " ".join(str(err).split())[:120]
                prog.log(f"[{c['name']} · {mode}] erreur : {why}", err=True)
                problems += 1
                if err.code in (429, 503):                  # YouTube freine : après 5 refus d'affilée, pause pour le laisser respirer
                    busy += 1
                    if busy >= 5:
                        prog.log("   YouTube refuse plusieurs requêtes d'affilée (503) : pause de 60 s")
                        time.sleep(60)
                        busy = 0
                        pauses += 1
                        if pauses >= MAX_PAUSES:
                            raise YtBlocked()
                state[bid]["last_run"], state[bid]["error"] = C.today(), why          # pas de nouvel essai avant demain
                prog.finish_item(c["name"])
            since_save += 1
            if since_save >= SAVE_EVERY:
                save()
                since_save = 0
    except YtBlocked:
        save()
        prog.close()
        print(f"YouTube refuse toujours le flux RSS après {MAX_PAUSES} pauses : relevé interrompu (ce qui est fait est gardé). "
              "Les chaînes restantes reprendront au prochain lancement.", file=sys.stderr)
        return EXIT_BLOCKED
    except SystemExit as e:                                      # quota épuisé : on garde ce qui est fait
        save()
        prog.close()
        print("Quota YouTube épuisé : les chaînes restantes reprendront au prochain lancement.", file=sys.stderr)
        return e.code or 3
    finally:
        save()
    prog.close()
    if stopped:
        print(stopped)
    review = sum(1 for s in state.values() if s.get("status") == "review")
    print(f"Terminé : {added} vidéo(s) ajoutée(s)" + (f", {problems} problème(s)" if problems else "") +
          (f". {review} chaîne(s) à vérifier dans la revue (onglet « Chaînes à vérifier »)." if review else "."))
    return 0


if __name__ == "__main__":
    sys.exit(main())
