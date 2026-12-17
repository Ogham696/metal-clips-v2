"""Lecture du titre d'une vidéo YouTube : groupe, titre de la chanson, type de vidéo, vidéos à ignorer."""
import html
import re
from pathlib import Path

# groupes de parenthèses / crochets qui ne font pas partie du titre (« (Official Video) », « [4K] »…)
NOISE = re.compile(
    r"official|video|vid[eé]o|lyric|visuali[sz]er|audio|music|clip|\b4k\b|\bhd\b|\bhq\b|remaster|stream|premiere|"
    r"new song|new single|single|out now|\blive\b|album|play-?through|teaser|full |version|performance|session|"
    r"\bmv\b|animated|animation|vertical|out on|taken from|from the|pre-?order|available|\b(?:19|20)\d\d\b", re.I)
BRACKETS = re.compile(r"[(\[{【（][^()\[\]{}【】（）]{0,80}[)\]}】）]")
FEAT = re.compile(r"[(\[]?\b(?:feat\.?|ft\.?|featuring)\s+((?:(?!\s['‘])[^)\]\-–—|\"“”«»])+)[)\]]?", re.I)
TRAIL = re.compile(r"[\s\-–—:|]*(?:official\s+)?(?:music\s+|lyric\s+|animated\s+)?(?:video|clip|visuali[sz]er|audio|lyrics?)\s*$", re.I)
DASH = re.compile(r"\s+[-–—―]\s+")
# « Groupe | Titre Official Video (Réalisateur…) » (ex. earMUSIC) : tout ce qui suit la mention « Official Video » n'est pas le titre
VIDEO_TAIL = re.compile(r"\s*[|\-–—:]*\s*\b(?:official\s+(?:music\s+|lyric\s+|animated\s+|lyrics?\s+)?(?:video|clip|visuali[sz]er|audio|(?:song|album)\s+stream|(?:album\s+|cd\s*\d\s+)?pre-?listening)|lyric\s+video|music\s+video|visuali[sz]er|official\s+audio|song\s+stream)\b.*$", re.I)
# deuxième partie d'un titre « X | Y » qui est un label / une chaîne, pas un titre de chanson
LABELISH = re.compile(r"\b(?:records?|recordings|label|entertainment|media|productions?|distribution|promotions?|agency|tv|channel|merch|store|shop|pre-?orders?|out now)\b|\bmusic$", re.I)
QUOTED_SQ = re.compile(r"^(.+?)\s+['‘](.+?)['’]\s*$")            # Groupe 'Titre' (apostrophes droites, seulement si séparées par des espaces)
QUOTED = re.compile(r"^(.+?)\s+[“\"‘«„](.+?)[”\"’»“]\s*$")

# flèches / triangles « play » / émojis décoratifs de certains titres (ex. « ▶ Groupe ➤ Titre ») : pas de la ponctuation de nom de groupe
ARROWS = re.compile("[\u2190-\u21ff\u2794-\u27bf\u27f0-\u27ff\u2900-\u297f\u2b00-\u2bff\u25b6-\u25b8\u25ba\u25c0\u25c2\u25c4\u23e9-\u23ed\u23f5]+")
EMOJI = re.compile("[\U0001F300-\U0001FAFF\uFE0E\uFE0F\u200d]")


def strip_symbols(t):
    t = EMOJI.sub("", t)
    if ARROWS.search(t):
        t = ARROWS.sub(" - ", t)                       # « Groupe ➤ Titre » -> « Groupe - Titre »
        t = re.sub(r"(?:\s+[-–—]\s+){2,}", " - ", t).strip(" -–—\t")
    return re.sub(r"\s{2,}", " ", t).strip()


IGNORE = [
    ("trailer", r"\btrailers?\b"), ("teaser", r"\bteasers?\b"), ("interview", r"\binterviews?\b|\btalks? about\b|\breflects? on\b|in the record store with"),
    ("podcast", r"\bpodcasts?\b"), ("réaction", r"\breactions?\b|\breacts? to\b"), ("unboxing", r"unboxing"),
    ("album complet", r"full album|album stream|complete album"),
    ("coulisses", r"behind the scenes|making of|studio (?:diary|report|update|vlog|log)|tour (?:diary|vlog|update|report)|\bvlog\b"),
    ("direct", r"live ?stream|listening (?:party|session)|\bq ?& ?a\b"),
    ("documentaire", r"documentary"), ("annonce", r"\bannounce(?:s|ment)?\b|\bgiveaway\b|\bcontest\b|\bwinners?\b|\bcoming soon\b|\bbox set\b"),
    ("extrait", r"\bsnippets?\b|\bpreview\b|\bsampler\b"),
]
IGNORE = [(why, re.compile(rx, re.I)) for why, rx in IGNORE]


def detect_kind(low):
    if "lyric" in low:
        return "Lyric Video"
    if "visuali" in low:
        return "Visualizer"
    if re.search(r"play-?through|guitar play|bass play|drum play", low):
        return "Playthrough"
    if re.search(r"official (?:music )?video|music video|video clip|official clip|\bmv\b|official animated", low):
        return "Official Video"
    if re.search(r"\blive (?:at|in|from|@|video|session|performance)\b|\((?:live)\)|\[live\]", low):
        return "Live"
    if re.search(r"official audio|pre-?listening|\baudio\b|full song|single stream|song premiere|\bstream\b|new single|\bsingle\b", low):
        return "Audio"
    return "Video"


def detect_ignore(low):
    for why, rx in IGNORE:
        if rx.search(low):
            return why
    return ""


def quoted_without_tail(t):
    """« Groupe "Titre" Official Music Video (Réalisateur) » : on retire ce qui suit le titre entre guillemets, puis on réessaie."""
    u = VIDEO_TAIL.sub("", t)
    u = re.sub(r"(?<=[”\"’»'])\s*[(\[][^()\[\]]*[)\]]\s*$", "", u)
    u = re.sub(r"(?<=[”\"’»'])\s+(?:with|from|taken\s+from|by)\s+.*$", "", u, flags=re.I)
    u = re.sub(r"(?<=[”\"’»'])\s+(?:19|20)\d\d\b.*$", "", u)
    u = re.sub(r"[\s\-–—:|]+$", "", u)
    u = re.sub(r"\s+", " ", u).strip()
    return QUOTED.match(u) or QUOTED_SQ.match(u)


def squash(s):
    return re.sub(r"\s+", " ", s or "").strip(" \t-–—:|·•")


def strip_quotes(s):
    s = squash(s)
    m = re.match(r"^[“\"‘'«„](.+)[”\"’'»“]$", s)
    return squash(m.group(1)) if m else s


def key(s):
    import unicodedata
    t = unicodedata.normalize("NFD", str(s))
    t = "".join(c for c in t if not unicodedata.combining(c)).lower().replace("&", " and ")
    return re.sub(r"\s+", " ", re.sub(r"[^\w\s]|_", " ", t)).strip()


COLON = re.compile(r"^([^:]{1,50}?)\s*:\s+(\S.*)$")
COLON_NOT_BAND = re.compile(r"^(?:why|how|what|when|who|watch|listen|new|official|exclusive|premiere|album|ep|single|tour|live|part|episode|ep\.?|vol\.?|chapter|story|news|update|announcement|review|reaction|interview|trailer|teaser|documentary)\b", re.I)


def colon_split(t, channel=""):
    """« Groupe: Titre » (deux-points au lieu du tiret). -> (groupe, titre) ou None. Prudent : partie gauche courte,
    qui n'est pas un mot d'étiquette (Official, Live, Interview…) ; sans espace après « : » (heures, Vol:1) on ne coupe pas."""
    m = COLON.match(squash(t))
    if not m:
        return None
    left, right = squash(m.group(1)), strip_quotes(m.group(2))
    if not left or not right or len(left.split()) > 5 or COLON_NOT_BAND.match(left):
        return None
    if detect_ignore(left.lower()) or detect_kind(left.lower()) != "Video":
        return None
    return left, right


# ---------------------------------------------------------------- règles propres à une chaîne (input/regles_chaines.txt)
RULES_FILE = Path(__file__).resolve().parent.parent / "input" / "regles_chaines.txt"
_RULES = {"mtime": None, "rules": []}


def _chan_key(s):
    return re.sub(r"\s+", " ", re.sub(r"[^\w\s]", " ", (s or "").lower())).strip()


def channel_rules():
    """Lignes « chaîne | action | valeur » (rechargées si le fichier change). Une ligne invalide est ignorée."""
    try:
        mt = RULES_FILE.stat().st_mtime
    except OSError:
        _RULES.update(mtime=None, rules=[])
        return _RULES["rules"]
    if _RULES["mtime"] != mt:
        rules = []
        for line in RULES_FILE.read_text(encoding="utf-8-sig").splitlines():
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            p = [x.strip() for x in line.split("|", 2)]
            if len(p) < 3 or not p[0] or not p[2]:
                continue
            act, val = p[1].lower(), p[2]
            if act == "regex":
                pat, _, rep = val.partition("=>")
                try:
                    val = (re.compile(pat.strip(), re.I), rep.strip())
                except re.error:
                    continue
            elif act not in ("supprimer", "fin", "debut", "apres"):
                continue
            rules.append(("*" if p[0] == "*" else _chan_key(p[0]), act, val))
        _RULES.update(mtime=mt, rules=rules)
    return _RULES["rules"]


def apply_channel_rules(title, channel):
    """Nettoie le titre brut selon les règles de sa chaîne (ex. AFM Records ajoute « // » à la fin de ses titres)."""
    rules = channel_rules()
    if not rules:
        return title
    ck = _chan_key(channel)
    for who, act, val in rules:
        if who != "*" and who != ck:
            continue
        if act == "supprimer":
            title = title.replace(val, " ")
        elif act == "fin":
            while title.rstrip().endswith(val):
                title = title.rstrip()[: -len(val)]
        elif act == "debut":
            while title.lstrip().startswith(val):
                title = title.lstrip()[len(val):]
        elif act == "apres":
            i = title.find(val)
            if i > 0:
                title = title[:i]
        elif act == "regex":
            title = val[0].sub(val[1], title)
        title = re.sub(r"\s+", " ", title).strip()
    return title


def analyze(title, channel="", band_channel=False, band_name=""):
    """-> dict(band, song, feat, kind, ignore, status)  ;  status : ok | review | ignored"""
    raw = strip_symbols(apply_channel_rules(html.unescape(title or ""), channel))
    low = raw.lower()
    kind, ignore = detect_kind(low), detect_ignore(low)
    t = raw
    feat = ""
    m = FEAT.search(t)
    if m:
        feat = squash(m.group(1))
        t = t[: m.start()] + t[m.end():]
    # on enlève les parenthèses « bruit »
    t = BRACKETS.sub(lambda mm: " " if NOISE.search(mm.group(0)) else mm.group(0), t)
    # « Titre | Label » : on garde la partie avant la barre verticale
    parts = [p for p in re.split(r"\s+[|｜]\s+", t) if squash(p)]
    bar_band = bar_song = ""
    if len(parts) >= 2 and not band_channel and not DASH.search(parts[0]) and not QUOTED.match(squash(parts[0])):
        # « Groupe | Titre (| Official Video) » : barre verticale utilisée comme séparateur groupe / titre
        cand = squash(TRAIL.sub("", squash(VIDEO_TAIL.sub("", squash(parts[1])))))
        if cand and not LABELISH.search(cand):
            bar_band, bar_song = squash(parts[0]), strip_quotes(cand)
    if parts:
        t = parts[0]
    t = squash(TRAIL.sub("", squash(t)))
    # « Groupe 'Titre' - Official Music Video (Réalisateur) » : tout ce qui suit « Official … Video » est retiré
    m = VIDEO_TAIL.search(t)
    if m and m.start() > 0 and re.search(r"official|song\s+stream", m.group(0), re.I):
        t = squash(t[: m.start()])
    # « Groupe "Titre" from "Album" » : la mention de l'album est retirée
    t = squash(re.sub(r"(?<=[”\"’»'])\s+(?:taken\s+)?from\s+(?:the\s+)?(?:\w+\s+)?[“\"‘«„'][^”\"’»']*[”\"’»']?\s*$", "", t, flags=re.I))
    # « PREMIERE - Groupe - Titre » : une étiquette de chaîne en tête de titre est retirée
    segs = DASH.split(t)
    if len(segs) >= 3 and re.fullmatch(r"(?:\W*(?:world |extreme |metal |exclusive |official |video )*(?:premiere|premiere!?|exclusive|stream|new song|new video)\W*)", segs[0].strip(), re.I):
        t = " - ".join(segs[1:])

    band = song = ""
    if band_channel:
        band = squash(band_name or channel)
        d = DASH.split(t, maxsplit=1)
        c = colon_split(t)
        if len(d) == 2 and key(d[0]) == key(band):
            song = strip_quotes(d[1])
        elif c and key(c[0]) == key(band):          # « Metallica: One »
            song = c[1]
        else:
            song = strip_quotes(t)
    else:
        d = DASH.split(t, maxsplit=1)
        if len(d) == 2 and squash(d[0]) and squash(d[1]):
            band, song = squash(d[0]), strip_quotes(d[1])
        else:
            q = QUOTED.match(t) or QUOTED_SQ.match(t)
            sl = re.split(r"\s+/\s+", t) if not q else []
            if bar_band and bar_song:
                band, song = bar_band, bar_song
            elif not q and (q2 := quoted_without_tail(t)):
                band, song = squash(q2.group(1)), strip_quotes(q2.group(2))
            elif len(sl) >= 2 and squash(sl[0]) and squash(sl[1]) and not q:
                band, song = squash(sl[0]), strip_quotes(re.sub(r"[\s/'’‘\"\-–—]+$", "", squash(sl[1])))
            elif q:
                band, song = squash(q.group(1)), strip_quotes(q.group(2))
            elif (c := colon_split(t)):
                band, song = c
            else:
                song = strip_quotes(t)
    band = re.sub(r"\s+(?:performs?|performing|plays?|playing)$", "", band, flags=re.I)
    status = "ignored" if ignore else ("ok" if band and song else "review")
    return {"band": band, "song": song, "feat": feat, "kind": kind, "ignore": ignore, "status": status}
