"""Teste le flux RSS YouTube d'une chaîne avec plusieurs « User-Agent » pour savoir ce qui provoque les erreurs 503.

    python test_rss.py                 # chaîne de test de YouTube
    python test_rss.py Avaland         # chaîne d'un groupe suivi (cherche son identifiant dans band_channels.json)
    python test_rss.py UCxxxxxxxxxxxxxxxxxxxxxx
"""
import sys
import time
import urllib.error
import urllib.request

import fetch_channels as F
import mc_common as C

TEST = "UCBR8-60-B28hp2BmDPdntcQ"
AGENTS = {
    "celui du script (bot)": F.UA,
    "Python par défaut": "Python-urllib/3.14",
    "navigateur": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36",
    "PowerShell": "Mozilla/5.0 (Windows NT; Windows NT 10.0; fr-FR) WindowsPowerShell/5.1",
}


def find(q):
    if q.startswith("UC") and len(q) == 24:
        return q, q
    for b, st in C.load_json(C.BAND_CHANNELS_FILE).items():
        if q.lower() in (st.get("name") or "").lower() and st.get("id"):
            return st["id"], st["name"]
    sys.exit(f"Chaîne « {q} » introuvable dans band_channels.json.")


def main():
    cid, name = find(sys.argv[1]) if len(sys.argv) > 1 else (TEST, "chaîne de test YouTube")
    url = f"{F.RSS_BASE}?channel_id={cid}"
    print(f"{name} -> {url}\n")
    for label, ua in AGENTS.items():
        for essai in (1, 2):
            t0 = time.time()
            try:
                req = urllib.request.Request(url, headers={"User-Agent": ua})
                with urllib.request.urlopen(req, timeout=30) as r:
                    res = f"OK {r.status} ({len(r.read())} octets)"
            except urllib.error.HTTPError as e:
                res = f"ERREUR HTTP {e.code}"
            except Exception as e:
                res = f"ERREUR {e}"[:80]
            print(f"  {label:24} essai {essai} : {res}  [{time.time() - t0:.1f} s]")
            time.sleep(1)


if __name__ == "__main__":
    main()
