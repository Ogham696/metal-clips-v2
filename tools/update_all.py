#!/usr/bin/env python3
"""Tout mettre à jour d'une commande, sur ton PC :

    1. récupère les nouvelles vidéos des chaînes YouTube de labels (fetch_channels.py), puis celles des chaînes de groupes
       (band_channels.py), puis relève le nombre de vues (update_views.py) : dans cet ordre si le quota YouTube manque
    2. cherche les groupes sur Metal Archives (resolve_bands.py), puis vérifie si les fiches saisies à la main y existent
       maintenant (check_manual_bands.py ; à fusionner dans la revue, onglet « Fiches manuelles à fusionner »)
    3. fabrique les fichiers du site (build_data.py)
    4. relève les infos des groupes sur Metal Archives (update_ma_cache.py)
    5. refabrique les fichiers du site avec ces infos, puis le fichier de questions Lumia (make_lumia_quiz.py)
       (si update_ma_cache trouve de nouvelles chaînes YouTube de groupes : second passage de band_channels.py puis update_views.py)
    6. envoie le tout sur GitHub (commit + push), toujours, même si une étape s'est arrêtée en route
       (la progression est gardée) ; --no-push pour tout faire sans envoyer

    python tools/update_all.py
    python tools/update_all.py --no-push               # sans envoyer sur GitHub
    python tools/update_all.py --limit 100      # au plus 100 groupes cherchés / relevés (test)
    python tools/update_all.py --full                  # re-parcourt tout l'historique des chaînes

L'envoi demande que le dossier soit un dépôt Git (cloné avec GitHub Desktop, par exemple).
(--push est toujours accepté : c'est maintenant le comportement par défaut.)
"""
import glob
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
# fichiers envoyés sur GitHub (ni le dossier export/, ni la clé d'API)
PUSH_PATHS = ["data/videos.json", "data/channels.json", "data/links.json", "data/ma_names.json", "data/views.json", "data/band_channels.json", "data/ma_cache.json",
              "data/clips.csv", "data/shorts.csv", "data/bands.csv", "data/to_review.txt", "data/profiles.json", "input"]


def find_git():
    """git du PATH, sinon celui livré avec GitHub Desktop (Windows)."""
    g = shutil.which("git")
    if g:
        return g
    base = os.environ.get("LOCALAPPDATA", "")
    for pattern in (rf"{base}\GitHubDesktop\app-*\resources\app\git\cmd\git.exe",
                    r"C:\Program Files\Git\cmd\git.exe", r"C:\Program Files (x86)\Git\cmd\git.exe"):
        found = sorted(glob.glob(pattern))
        if found:
            return found[-1]
    return None


def git(g, *args, check=True):
    r = subprocess.run([g, "-C", str(ROOT), *args], capture_output=True, text=True)
    if check and r.returncode != 0:
        raise RuntimeError(f"git {' '.join(args)} : {(r.stderr or r.stdout).strip()}")
    return r


def is_repo(g):
    return bool(g) and git(g, "rev-parse", "--is-inside-work-tree", check=False).stdout.strip() == "true"


def pull():
    """Récupère d'abord ce que le robot GitHub a ajouté (vidéos du jour) pour éviter les conflits."""
    g = find_git()
    if not is_repo(g):
        return
    print("===== Récupération des dernières données GitHub =====", flush=True)
    r = git(g, "pull", "--rebase", "--autostash", check=False)
    print((r.stdout or r.stderr).strip() or "À jour.")


def push():
    print("\n===== Envoi sur GitHub =====", flush=True)
    g = find_git()
    if not g:
        print("Git est introuvable. Installe Git (git-scm.com) ou envoie les fichiers avec GitHub Desktop.", file=sys.stderr)
        return 1
    try:
        if not is_repo(g):
            print("Ce dossier n'est pas un dépôt Git. Clone ton dépôt avec GitHub Desktop et lance le script depuis ce dossier.", file=sys.stderr)
            return 1
        existing = [p for p in PUSH_PATHS if (ROOT / p).exists()]
        git(g, "add", "--", *existing)
        if git(g, "diff", "--cached", "--quiet", check=False).returncode == 0:
            print("Rien de nouveau à envoyer.")
            return 0
        git(g, "commit", "-m", "Mise à jour des vidéos, groupes et infos Metal Archives", "--", *existing)
        pull_r = git(g, "pull", "--rebase", "--autostash", check=False)
        if pull_r.returncode != 0:
            print("git pull a échoué (envoi tenté quand même) :", (pull_r.stderr or pull_r.stdout).strip(), file=sys.stderr)
        git(g, "push")
        print("Envoyé : le site se met à jour dans une ou deux minutes.")
        return 0
    except RuntimeError as e:
        print(f"Échec de l'envoi : {e}", file=sys.stderr)
        print("Tu peux envoyer les fichiers à la main avec GitHub Desktop (Commit puis Push origin).", file=sys.stderr)
        return 1


def youtube_by_band():
    """{ID Metal Archives : adresse YouTube} d'après data/ma_cache.json (pour repérer les chaînes de groupes nouvelles)."""
    try:
        cache = json.loads((ROOT / "data" / "ma_cache.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return {k: (v.get("youtube") or "").strip() for k, v in cache.items() if isinstance(v, dict) and (v.get("youtube") or "").strip()}


def run(script, *args):
    print(f"\n===== {script} =====", flush=True)
    return subprocess.call([sys.executable, str(HERE / script), *args])


def main():
    argv = sys.argv[1:]
    do_push = "--no-push" not in argv
    full = "--full" in argv
    limit = []
    if "--limit" in argv:
        i = argv.index("--limit")
        limit = ["--limit", argv[i + 1]] if i + 1 < len(argv) else []
    codes = []
    if do_push:
        pull()
    fetched = run("fetch_channels.py", *(["--full"] if full else []))
    codes.append(fetched)
    # priorité du quota YouTube : 1) chaînes de labels  2) chaînes de groupes  3) nombre de vues
    quota_out = fetched == 3
    if "--no-bands" in argv:
        print("\n(Chaînes de groupes non relevées : option --no-bands.)")
    elif quota_out:
        print("\n(Chaînes de groupes NON relevées cette fois : quota YouTube épuisé. Elles reprendront au prochain lancement.)")
    else:
        bc = run("band_channels.py")
        codes.append(bc)
        quota_out = bc == 3
        if bc == 4:
            print("\n(Chaînes de groupes : YouTube freine le flux RSS, relevé interrompu. On continue avec la suite ; le reste reprendra au prochain lancement.)")
    if "--no-views" in argv:
        print("\n(Vues YouTube non relevées : option --no-views.)")
    elif quota_out:
        print("\n(Vues YouTube NON relevées cette fois : quota YouTube épuisé. Elles reprendront au prochain lancement.)")
    else:
        codes.append(run("update_views.py"))
    codes.append(run("resolve_bands.py", *limit))
    codes.append(run("check_manual_bands.py"))       # une fiche manuelle (X-…) existe-t-elle maintenant sur Metal Archives ? (au plus 1 fois par mois et par fiche)
    codes.append(run("build_data.py"))
    before = youtube_by_band()
    codes.append(run("update_ma_cache.py", *limit))
    # update_ma_cache vient peut-être de trouver des chaînes YouTube de groupes (ou d'en changer) : band_channels est déjà passé
    # plus haut, il ne les a pas vues. On le relance une seconde fois (puis les vues) pour ne pas attendre le lendemain.
    after = youtube_by_band()
    new = [k for k, u in after.items() if before.get(k) != u]
    if new and "--no-bands" not in argv and not quota_out:
        print(f"\n({len(new)} chaîne(s) YouTube de groupe nouvelle(s) ou modifiée(s) trouvée(s) sur Metal Archives : second passage des chaînes de groupes.)")
        bc2 = run("band_channels.py")
        codes.append(bc2)
        quota_out = bc2 == 3
        if "--no-views" not in argv and not quota_out:
            codes.append(run("update_views.py"))
    elif new:
        print(f"\n({len(new)} chaîne(s) YouTube de groupe nouvelle(s) trouvée(s) : relevées au prochain lancement"
              f"{', quota YouTube épuisé' if quota_out else ''}.)")
    codes.append(run("build_data.py"))
    codes.append(run("make_lumia_quiz.py"))
    if do_push:
        codes.append(push())
    else:
        print("\nTerminé (sans envoi, comme demandé avec --no-push). Relance sans cette option pour envoyer sur GitHub.")
    return max(codes)


if __name__ == "__main__":
    sys.exit(main())
