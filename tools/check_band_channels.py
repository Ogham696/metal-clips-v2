#!/usr/bin/env python3
"""Contrôle de cohérence des chaînes de groupes (ne modifie rien) :   python check_band_channels.py"""
import collections

import mc_common as C


def main():
    state = C.load_json(C.BAND_CHANNELS_FILE)
    videos = C.load_json(C.VIDEOS_FILE)
    print(f"Chaînes de groupes connues : {len(state)}")
    for k, n in collections.Counter(s.get("status") for s in state.values()).most_common():
        print(f"   {n:5d}  {k}")
    ok = {b: s for b, s in state.items() if s.get("status") == "ok"}
    no_hist = [b for b, s in ok.items() if not s.get("full_done")]
    print(f"\nChaînes « ok » dont l'historique complet n'est PAS fait : {len(no_hist)}  (devrait être 0 si tout est passé)")
    for b in no_hist[:10]:
        print("   ", ok[b].get("name"), ok[b].get("error", ""))
    ids = {s.get("id"): b for b, s in ok.items() if s.get("id")}
    per = collections.Counter(v.get("channel_id") for v in videos.values() if v.get("channel_id") in ids)
    total_state = sum(int(s.get("videos") or 0) for s in ok.values())
    print(f"\nVidéos en base venant de ces chaînes : {sum(per.values())}  (compteur du suivi : {total_state})")
    print(f"Chaînes « ok » sans aucune vidéo en base : {sum(1 for i in ids if per.get(i, 0) == 0)}")
    errs = collections.Counter((s.get("note") or s.get("error") or "?")[:70] for s in state.values() if s.get("status") == "error")
    if errs:
        print("\nMotifs des erreurs :")
        for t, n in errs.most_common(8):
            print(f"   {n:4d}  {t}")


if __name__ == "__main__":
    main()
