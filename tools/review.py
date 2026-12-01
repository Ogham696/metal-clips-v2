#!/usr/bin/env python3
"""
Interface de revue, sur ton PC :  python tools/review.py

Ouvre une page dans le navigateur pour :
  - choisir le bon groupe Metal Archives (homonymes), ou chercher/coller un ID à la main ;
  - corriger le groupe / le titre / l'ID d'une vidéo, ou l'ignorer ;
  - remettre en jeu une vidéo ignorée ;
  - créer ou modifier la fiche d'un groupe absent de Metal Archives (pays, ville, année, genre, thèmes, statut, logo…).

Tout est écrit dans input/corrections.txt et input/extra_bands.csv (les mêmes fichiers que tu peux éditer à la main).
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
    if d.get("link_name"):               # le nom du groupe dans les titres pointe désormais vers cette fiche
        save_band({"name": d["link_name"], "id": bid})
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


# ---------------------------------------------------------------- état affiché
def state():
    recs = C.records()
    band_ids = C.load_json(C.BAND_IDS_FILE)
    _, bc = C.parse_corrections()
    by_band = {}
    for r in recs:
        if r["band"]:
            by_band.setdefault(I.key(r["band"]), []).append(r)
    vid = lambda r: {"id": r["id"], "title": r["title"], "channel": r["channel"], "band": r["band"], "song": r["song"],
                     "ma_id": r["ma_id"], "reason": r["ignore"] if isinstance(r["ignore"], str) else ""}
    out = {"titles": [vid(r) for r in recs if r["status"] == "review"][:400],
           "ignored": [vid(r) for r in recs if r["status"] == "ignored" and not r["forced"]][:400],
           "undecided": [], "decided": [], "extra": read_extra()}
    for k, v in sorted(band_ids.items(), key=lambda kv: kv[1].get("name", "").lower()):
        vids = [{"id": r["id"], "title": r["title"]} for r in by_band.get(k, [])][:4]
        item = {"key": k, "name": v.get("name", k), "how": v.get("how"), "id": bc.get(k) if k in bc else v.get("id", ""),
                "candidates": v.get("candidates", []), "note": v.get("note", ""), "videos": vids,
                "n": len(by_band.get(k, [])), "manual": k in bc}
        if k not in by_band:
            continue
        if (v.get("how") in ("ambiguous", "none", "unconfirmed") or v.get("flag")) and k not in bc:
            out["undecided"].append(item)
        elif v.get("how") in ("song", "status") or k in bc:
            out["decided"].append(item)
    for k, v in bc.items():                  # choix faits pour un groupe encore absent de la base
        if k not in band_ids and k in by_band:
            out["decided"].append({"key": k, "name": by_band[k][0]["band"], "how": "manual", "id": v or "aucun", "candidates": [],
                                   "note": "", "videos": [{"id": r["id"], "title": r["title"]} for r in by_band[k][:4]],
                                   "n": len(by_band[k]), "manual": True})
    out["names"] = sorted({r["band"] for r in recs if r["band"]}, key=str.lower)
    return out


def rebuild(_):
    build_data.main()
    return {"ok": True}


ROUTES = {"/api/video": save_video, "/api/band": save_band, "/api/extra": save_extra, "/api/extra_delete": delete_extra,
          "/api/search": ma_search, "/api/rebuild": rebuild}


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
