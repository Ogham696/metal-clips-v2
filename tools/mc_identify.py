"""Lecture du titre d'une vidéo YouTube : groupe, titre de la chanson, type de vidéo, vidéos à ignorer."""
import html
import re

# groupes de parenthèses / crochets qui ne font pas partie du titre (« (Official Video) », « [4K] »…)
NOISE = re.compile(
    r"official|video|vid[eé]o|lyric|visuali[sz]er|audio|music|clip|\b4k\b|\bhd\b|\bhq\b|remaster|stream|premiere|"
    r"new song|new single|single|out now|\blive\b|album|play-?through|teaser|full |version|performance|session|"
    r"\bmv\b|animated|animation|vertical|out on|taken from|from the|pre-?order|available|\b(?:19|20)\d\d\b", re.I)
BRACKETS = re.compile(r"[(\[{【（][^()\[\]{}【】（）]{0,80}[)\]}】）]")
FEAT = re.compile(r"[(\[]?\b(?:feat\.?|ft\.?|featuring)\s+([^)\]\-–—|]+)[)\]]?", re.I)
TRAIL = re.compile(r"[\s\-–—:|]*(?:official\s+)?(?:music\s+|lyric\s+|animated\s+)?(?:video|clip|visuali[sz]er|audio|lyrics?)\s*$", re.I)
DASH = re.compile(r"\s+[-–—―]\s+")
QUOTED = re.compile(r"^(.+?)\s+[“\"‘«„](.+?)[”\"’»“]\s*$")

IGNORE = [
    ("trailer", r"\btrailers?\b"), ("teaser", r"\bteasers?\b"), ("interview", r"\binterviews?\b"),
    ("podcast", r"\bpodcasts?\b"), ("réaction", r"\breactions?\b|\breacts? to\b"), ("unboxing", r"unboxing"),
    ("album complet", r"full album|album stream|complete album"),
    ("coulisses", r"behind the scenes|making of|studio (?:diary|report|update|vlog|log)|tour (?:diary|vlog|update|report)|\bvlog\b"),
    ("direct", r"live ?stream|listening (?:party|session)|\bq ?& ?a\b"),
    ("documentaire", r"documentary"), ("annonce", r"\bannounce(?:s|ment)?\b|\bgiveaway\b|\bcontest\b|\bwinners?\b"),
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
    if re.search(r"official audio|\baudio\b|full song|single stream|song premiere|\bstream\b|new single|\bsingle\b", low):
        return "Audio"
    return "Video"


def detect_ignore(low):
    for why, rx in IGNORE:
        if rx.search(low):
            return why
    return ""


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


def analyze(title, channel="", band_channel=False, band_name=""):
    """-> dict(band, song, feat, kind, ignore, status)  ;  status : ok | review | ignored"""
    raw = html.unescape(title or "")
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
    if parts:
        t = parts[0]
    t = squash(TRAIL.sub("", squash(t)))

    band = song = ""
    if band_channel:
        band = squash(band_name or channel)
        d = DASH.split(t, maxsplit=1)
        if len(d) == 2 and key(d[0]) == key(band):
            song = strip_quotes(d[1])
        else:
            song = strip_quotes(t)
    else:
        d = DASH.split(t, maxsplit=1)
        if len(d) == 2 and squash(d[0]) and squash(d[1]):
            band, song = squash(d[0]), strip_quotes(d[1])
        else:
            q = QUOTED.match(t)
            if q:
                band, song = squash(q.group(1)), strip_quotes(q.group(2))
            else:
                song = strip_quotes(t)
    status = "ignored" if ignore else ("ok" if band and song else "review")
    return {"band": band, "song": song, "feat": feat, "kind": kind, "ignore": ignore, "status": status}
