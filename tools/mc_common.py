"""Briques communes : chemins, fichiers JSON, clé d'API, formats, lecture des corrections, fusion des données."""
import datetime as dt
import json
import os
import re
import time
from pathlib import Path

import mc_identify as ident

# Metal Archives (robots.txt) : « Crawl-delay: 3 » -> jamais deux demandes à moins de 3 secondes d'intervalle, tous scripts confondus
MA_MIN_DELAY = 3.0
_MA_LAST = [0.0]


def ma_throttle():
    """À appeler juste avant CHAQUE demande envoyée à metal-archives.com."""
    wait = MA_MIN_DELAY - (time.monotonic() - _MA_LAST[0])
    if wait > 0:
        time.sleep(wait)
    _MA_LAST[0] = time.monotonic()

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
INPUT = ROOT / "input"
VIDEOS_FILE = DATA / "videos.json"
CHANNELS_FILE = DATA / "channels.json"
LINKS_FILE = DATA / "links.json"        # vidéo -> groupe Metal Archives (confirmé ou « à confirmer »)
NAMES_FILE = DATA / "ma_names.json"      # résultat de la recherche Metal Archives pour chaque nom de groupe
MA_CACHE_FILE = DATA / "ma_cache.json"
BAND_CHANNELS_FILE = DATA / "band_channels.json"   # chaîne YouTube de chaque groupe (source, contrôle du nom, état du suivi)
VIEWS_FILE = DATA / "views.json"        # vidéo -> nombre de vues YouTube et date du relevé (écrit seulement depuis le PC)
CLIPS_CSV = DATA / "clips.csv"
BANDS_CSV = DATA / "bands.csv"
REVIEW_FILE = DATA / "to_review.txt"
KEY_FILE = ROOT / "tools" / ".youtube_key"

VIDEO_ID = re.compile(
    r"(?:youtu\.be/|youtube(?:-nocookie)?\.com/(?:watch\?(?:[^#\s]*&)?v=|shorts/|embed/|live/|v/))([A-Za-z0-9_-]{11})")
MONTHS_FR = ["janv.", "févr.", "mars", "avr.", "mai", "juin", "juil.", "août", "sept.", "oct.", "nov.", "déc."]


def today():
    return dt.date.today().isoformat()


def now_iso():
    return dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def video_id_of(text):
    text = (text or "").strip()
    m = VIDEO_ID.search(text)
    if m:
        return m.group(1)
    return text if re.fullmatch(r"[A-Za-z0-9_-]{11}", text) else ""


def load_json(path, default=None):
    path = Path(path)
    if not path.exists():
        return {} if default is None else default
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        print(f"{path.name} illisible : ignoré (copie .bak créée).")
        path.replace(path.with_suffix(".json.bak"))
        return {} if default is None else default


def save_json(path, obj):
    """Une entrée par ligne : les fichiers restent lisibles et les conflits Git rares."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = [f"{json.dumps(k, ensure_ascii=False)}:{json.dumps(v, ensure_ascii=False, separators=(',', ':'), sort_keys=True)}"
             for k, v in sorted(obj.items())]
    tmp = path.with_suffix(".tmp")
    tmp.write_text(("{\n" + ",\n".join(lines) + "\n}\n") if lines else "{}\n", encoding="utf-8")
    tmp.replace(path)


def api_key():
    k = os.environ.get("YOUTUBE_API_KEY", "").strip()
    if not k and KEY_FILE.exists():
        k = KEY_FILE.read_text(encoding="utf-8").strip()
    return k


def read_lines(path):
    """Lignes utiles d'un fichier d'entrée (commentaires # et lignes vides ignorés)."""
    path = Path(path)
    if not path.exists():
        return []
    out = []
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        line = re.sub(r"(?:^|\s)#.*$", "", line).strip()
        if line:
            out.append(line)
    return out


def fmt_date_fr(iso):
    m = re.match(r"(\d{4})-(\d{2})-(\d{2})", iso or "")
    return f"{int(m.group(3))} {MONTHS_FR[int(m.group(2)) - 1]} {m.group(1)}" if m else ""


def fmt_duration(seconds):
    try:
        s = int(seconds)
    except (TypeError, ValueError):
        return ""
    if s <= 0:
        return ""
    h, mi, se = s // 3600, s % 3600 // 60, s % 60
    return f"{h}:{mi:02d}:{se:02d}" if h else f"{mi:02d}:{se:02d}"


# ---------------------------------------------------------------- corrections saisies à la main
def parse_corrections():
    """input/corrections.txt ->  (corrections par vidéo, correspondances groupe -> ID)

    VIDEO | Groupe | Titre | ID      (champs vides = on garde la valeur trouvée)
    VIDEO | ignorer
    groupe | NOM | ID               (ID Metal Archives, ou X-quelquechose, ou « aucun »)
    """
    vids, bands = {}, {}
    for line in read_lines(INPUT / "corrections.txt"):
        p = [x.strip() for x in line.split("|")]
        if p[0].lower() in ("groupe", "group", "band"):
            if len(p) >= 2 and p[1]:
                target = p[2] if len(p) > 2 else ""
                bands[ident.key(p[1])] = None if target.lower() in ("aucun", "none", "non", "-") else target
            continue
        vid = video_id_of(p[0])
        if not vid:
            print(f"corrections.txt : ligne ignorée (vidéo non reconnue) : {line}")
            continue
        if len(p) >= 2 and p[1].lower() in ("ignorer", "ignore", "skip", "non"):
            vids[vid] = {"ignore": True}
        else:
            vids[vid] = {"band": p[1] if len(p) > 1 else "", "song": p[2] if len(p) > 2 else "", "id": p[3] if len(p) > 3 else ""}
    return vids, bands


# ---------------------------------------------------------------- fusion : base de vidéos + titres + corrections
def base_summary(videos):
    """« 118 830 en base (dont 21 000 Shorts et vidéos ignorées) » : ce que contient videos.json, pour les messages du terminal."""
    n = len(videos)
    out = sum(1 for v in videos.values() if v.get("short") or v.get("ignore"))
    return f"{n} en base" + (f" (dont {out} Shorts ou vidéos ignorées, non affichées)" if out else "")


def records():
    """Toutes les vidéos de la base avec groupe / titre / ID Metal Archives décidés, les plus récentes d'abord."""
    videos = load_json(VIDEOS_FILE)
    channels = load_json(CHANNELS_FILE)
    links = load_json(LINKS_FILE)
    vcorr, bcorr = parse_corrections()
    by_channel = {c.get("id"): c for c in channels.values() if c.get("id")}
    # chaînes de groupes suivies (acceptées) : leurs vidéos sont attribuées au groupe, « confirmées par chaîne »
    for bid, bc in load_json(BAND_CHANNELS_FILE).items():
        if bc.get("id") and bc.get("status") == "ok":
            by_channel[bc["id"]] = {"band_channel": True, "band_name": bc.get("name", ""), "band_id": str(bid).split("+")[0]}   # « 4220+2 » = 2e chaîne du groupe 4220
    out = []
    for vid, v in videos.items():
        if v.get("gone") or v.get("old_short"):
            continue                              # supprimée / privée côté YouTube, ou vieux Short réduit à son identifiant (update_views) : plus affichée
        ch = by_channel.get(v.get("channel_id")) or by_channel.get(v.get("via")) or {}      # via : publiée par une autre chaîne (VEVO…) mais listée par la chaîne suivie
        a = ident.analyze(v.get("title", ""), v.get("channel", ""), bool(ch.get("band_channel")), ch.get("band_name", ""))
        rec = {"id": vid, "title": v.get("title", ""), "channel": v.get("channel", ""), "published": v.get("published", ""),
               "duration": v.get("duration"), "embeddable": v.get("embeddable", True), "source": v.get("source", "channel"),
               "short": bool(v.get("short")), "band": a["band"], "song": a["song"], "feat": a["feat"], "kind": a["kind"], "ignore": a["ignore"], "ma_id": "",
               "forced": False}
        if v.get("ignore") and not rec["ignore"]:
            rec["ignore"] = v["ignore"]          # ex. « short » décidé au moment de la récupération
        for ov in (v.get("manual") or {}, vcorr.get(vid) or {}):
            if ov.get("ignore"):
                rec["ignore"], rec["forced"] = "ignoré à la main", True
                continue
            changed = False
            for k_src, k_dst in (("band", "band"), ("song", "song"), ("id", "ma_id")):
                if ov.get(k_src):
                    rec[k_dst] = ov[k_src]
                    changed = True
            if changed:
                rec["ignore"] = ""               # une correction remet la vidéo en jeu
                rec["forced"] = True
        lk = links.get(vid) or {}
        rec["link"] = lk.get("how", "")           # song / channel / manual = confirmé ; todo = à confirmer ; "" = pas encore vu
        if not rec["ma_id"] and rec["band"]:
            k_band = ident.key(rec["band"])
            if lk.get("id") and lk.get("how") in ("song", "channel", "manual"):
                rec["ma_id"] = lk["id"]            # lien vérifié pour CETTE vidéo
            elif k_band in bcorr:
                rec["ma_id"] = bcorr[k_band] or ""  # choix fait à la main pour tout ce nom (corrections.txt)
        if not rec["ma_id"] and ch.get("band_id") and not rec["ignore"]:
            rec["ma_id"], rec["link"] = ch["band_id"], "channel"      # vidéo de la chaîne du groupe : lien confirmé par la chaîne
        rec["status"] = "ignored" if rec["ignore"] else ("ok" if rec["band"] and rec["song"] else "review")
        out.append(rec)
    out.sort(key=lambda r: r["published"], reverse=True)
    return out
