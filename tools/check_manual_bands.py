#!/usr/bin/env python3
"""
Les groupes saisis à la main (fiches X-…) existent-ils maintenant sur Metal Archives ?

Pour chaque fiche manuelle, on cherche son nom sur Metal Archives (au plus une fois par mois et par fiche).
S'il y a un ou plusieurs groupes exactement de ce nom, on le NOTE dans data/manual_merge.json : l'interface de revue
(onglet « Fiches manuelles à fusionner ») te le propose, avec le pays, le genre et les années pour que tu compares.
Rien n'est fusionné sans ton accord.

À lancer sur ton PC (Metal Archives bloque les serveurs de GitHub), comme resolve_bands.py.  Nécessite : pip install curl_cffi

    python check_manual_bands.py                   # les fiches pas vérifiées depuis 30 jours
    python check_manual_bands.py --force           # toutes les fiches, même vérifiées récemment
    python check_manual_bands.py --only korn       # une seule fiche (ID ou morceau du nom)
    python check_manual_bands.py --dry-run         # liste ce qui serait vérifié, sans rien demander à Metal Archives
"""
import argparse
import sys

import mc_common as C
import merge_band as M
import resolve_bands as R

RETRY_DAYS = 30
WAITING = ("proposed", "multiple")          # propositions en attente de ta décision : pas de nouvelle recherche


def main():
    ap = argparse.ArgumentParser(description="Cherche sur Metal Archives les groupes saisis à la main.")
    ap.add_argument("--limit", type=int, default=100, help="nombre maximum de fiches par lancement (0 = sans limite)")
    ap.add_argument("--delay", type=float, default=0.0, help="pause SUPPLÉMENTAIRE (secondes) ; 3 s minimum sont déjà imposées entre deux demandes (robots.txt de Metal Archives)")
    ap.add_argument("--retry-days", type=int, default=RETRY_DAYS, help="revérifier une fiche au bout de ce nombre de jours")
    ap.add_argument("--force", action="store_true", help="vérifier aussi les fiches vues récemment")
    ap.add_argument("--only", help="une seule fiche (ID ou morceau du nom)")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    state = M.load_state()
    todo = []
    for row in M.read_extra():
        x = (row.get("ID metal-archives") or "").strip()
        name = (row.get("Band") or "").strip()
        if not x.upper().startswith("X-") or not name:
            continue
        if args.only and not (args.only.lower() == x.lower() or args.only.lower() in name.lower()):
            continue
        st = state.get(x) or {}
        if st.get("status") in ("refused", "merged") and not args.only:
            continue
        if st.get("status") in WAITING and not args.only:
            continue
        if not args.force and not args.only and R.days_since(st.get("checked")) < args.retry_days:
            continue
        todo.append((x, name, row))
    if args.limit:
        todo = todo[: args.limit]
    waiting = sum(1 for v in state.values() if v.get("status") in WAITING)
    print(f"Fiches manuelles à vérifier sur Metal Archives : {len(todo)} ; propositions en attente dans la revue : {waiting}.")
    if args.dry_run:
        for x, name, _ in todo[:30]:
            print(f"    {x}  {name}")
        print("(essai : rien n'a été demandé ni écrit)")
        return 0
    if not todo:
        return 0

    get = R.polite(R.make_getter(), args.delay)
    found_n = 0
    try:
        for i, (x, name, row) in enumerate(todo, 1):
            try:
                cands = R.exact_candidates(name, R.search(get, name))
                if cands:
                    cands = cands[:6]
                    R.load_details(get, cands)
            except R.Blocked as e:
                print(f"Metal Archives bloque pour le moment ({e}) : on reprendra au prochain lancement.", file=sys.stderr)
                return R.EXIT_BLOCKED
            st = state.get(x) or {}
            st.update({"checked": C.today(), "name": name})
            if not cands:
                st["status"], st["cands"] = "none", []
                print(f"[{i}/{len(todo)}] {name} -> pas sur Metal Archives")
            else:
                st["status"] = "proposed" if len(cands) == 1 else "multiple"
                st["cands"] = [{k: c.get(k, "") for k in ("id", "name", "country", "genre", "status", "years", "formed")} for c in cands]
                found_n += 1
                print(f"[{i}/{len(todo)}] {name} -> {len(cands)} groupe(s) sur Metal Archives : " + ", ".join(c["id"] for c in cands) + "  (à voir dans la revue)")
            state[x] = st
            if i % 10 == 0:
                M.save_state(state)
    finally:
        M.save_state(state)
    print(f"Terminé : {found_n} fiche(s) trouvée(s) sur Metal Archives. Ouvre la revue (onglet « Fiches manuelles à fusionner ») pour décider.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
