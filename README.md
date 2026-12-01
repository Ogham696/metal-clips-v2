# Metal Clips

Site statique (GitHub Pages) : il lit `data/clips.csv` et `data/bands.csv`, fabriqués automatiquement à partir des chaînes YouTube que tu surveilles. Pas de base de données.

## Comment ça marche

```
input/channels.txt      <- les chaînes YouTube à surveiller (tu ajoutes une ligne)
input/manual_clips.txt  <- les clips ajoutés à la main (une adresse par ligne)
input/corrections.txt   <- tes corrections (groupe, titre, ID Metal Archives, vidéos à ignorer)
input/extra_bands.csv   <- les groupes absents de Metal Archives (fiche complète)
input/legacy_clips.txt  <- clips repris de l'ancienne feuille (import_old.py, une seule fois)
        |
        v   robot GitHub chaque jour  +  python tools/update_all.py sur ton PC
data/videos.json        <- la « base » : toutes les vidéos récupérées
data/band_ids.json      <- nom de groupe -> ID Metal Archives
data/ma_cache.json      <- infos des groupes relevées sur Metal Archives
data/clips.csv, bands.csv   <- ce que lit le site
data/to_review.txt      <- ce qui demande ton coup d'œil
```

Deux moments de mise à jour :
- **Chaque jour, automatiquement (GitHub Actions)** : le robot récupère les nouvelles vidéos de tes chaînes et met à jour `data/clips.csv`. Les nouveaux groupes apparaissent déjà dans le site, simplement sans infos Metal Archives.
- **Quand tu veux, sur ton PC** (`python tools/update_all.py --push`) : cherche les nouveaux groupes sur Metal Archives, relève leurs infos (pays, ville, genre, logo…), met à jour le site et le fichier Lumia. Metal Archives refuse les serveurs de GitHub, c'est pourquoi cette partie reste sur ton PC.

## Mise en route (une seule fois)

1. **Clé gratuite de l'API YouTube** (nécessaire pour récupérer tout l'historique d'une chaîne, avec durées exactes) :
   console.cloud.google.com → nouveau projet → « API et services » → activer **YouTube Data API v3** → « Identifiants » → créer une **clé API**.
   - Pour le robot GitHub : dépôt → Settings → Secrets and variables → Actions → **New repository secret**, nom `YOUTUBE_API_KEY`, valeur = la clé.
   - Pour ton PC : crée le fichier `tools/.youtube_key` contenant seulement la clé (il est ignoré par Git), ou définis la variable `YOUTUBE_API_KEY`.
   - Sans clé, le robot se rabat sur les flux RSS : seulement les 15 dernières vidéos de chaque chaîne, sans durée.
2. Settings → Actions → General → Workflow permissions → **Read and write permissions**.
3. Le dossier `.github` est caché : sur GitHub, utilise « Add file → Create new file » et tape `.github/workflows/fetch-videos.yml` comme nom, puis colle le contenu. Supprime l'ancien `.github/workflows/update-ma.yml`.
4. Ajoute tes chaînes dans `input/channels.txt` (modifier le fichier sur GitHub lance tout de suite le robot) ou lance-le à la main : onglet **Actions** → « Récupération des vidéos YouTube » → **Run workflow**.
5. Sur ton PC : `pip install enmet==0.9.1 curl_cffi`, puis `python tools/update_all.py --push`.

## Reprendre l'ancienne feuille Google (une seule fois)

Exporte tes deux onglets en CSV (Fichier → Télécharger → CSV : un fichier pour les clips, un pour les groupes), puis :

```
python tools/import_old.py "clips.csv" "groupes.csv"        (--dry-run pour essayer sans écrire)
python tools/update_all.py --push
```

Les clips (groupe, titre, lien, ID Metal Archives) vont dans `input/legacy_clips.txt` et les groupes hors Metal Archives (ID `X-…`) dans `input/extra_bands.csv`. Les dates et durées sont relues sur YouTube. Après ça, la feuille ne sert plus.

## L'interface de revue

```
python tools/review.py
```

S'ouvre dans le navigateur (sur ton PC uniquement) :
- **Groupes à choisir** : pour les homonymes, chaque candidat avec pays, genre, **statut, année de formation et années d'activité** ; un clic pour choisir. Tu peux aussi chercher un autre nom, coller un ID ou une adresse Metal Archives, ou dire « pas sur Metal Archives ».
- **Titres illisibles** : corriger groupe / titre / ID, ou ignorer la vidéo.
- **Groupes décidés** : ce que le robot a tranché seul (voir plus bas) et tes choix ; tu peux les changer.
- **Hors Metal Archives** : créer ou modifier la fiche complète d'un groupe absent de Metal Archives : pays, ville, année, genre, thèmes, statut, années d'activité, label, logo. Un identifiant `X-…` est créé tout seul. Ces groupes ont leur place sur la carte et dans les jeux.
- **Vidéos ignorées** : remettre en jeu une vidéo écartée par erreur.

Tout est écrit dans `input/corrections.txt` et `input/extra_bands.csv` (tu peux aussi les éditer à la main). Ensuite : `python tools/update_all.py --push`.

**Méthode prudente : groupe + morceau.** Un groupe n'est pris tout seul que si un des morceaux de tes clips est retrouvé chez lui sur Metal Archives (recherche par morceau). Les noms alternatifs « (a.k.a. …) » sont pris en compte pour trouver les candidats.
- Un seul groupe porte le nom mais aucun morceau n'est retrouvé (single récent pas encore sur Metal Archives, reprise…) : le groupe est **« à confirmer »**, sans ID, avec la ligne prête à valider dans l'interface.
- Plusieurs homonymes : le morceau doit désigner un seul candidat. Sinon, tu choisis ; si un seul candidat existait de façon certaine aux dates des vidéos, il est simplement **suggéré** (mention « suggéré »).
- Les cas à confirmer sont réessayés tous les 30 jours (le morceau finit parfois par apparaître sur Metal Archives).
- Moins prudent : `python tools/resolve_bands.py --no-strict` (nom unique accepté sans morceau, les dates seules peuvent trancher).

**Quand un nouveau clip arrive pour un groupe déjà connu :** si le groupe avait été tranché par morceau ou par statut, le robot refait la vérification avec le nouveau clip. Même résultat : rien ne change. Résultat différent : l'ID actuel est conservé mais le groupe est signalé « ⚠ à revérifier » (interface et `to_review.txt`) pour que tu décides. Les infos Metal Archives du groupe (statut, logo, label…) sont aussi relues dès qu'un clip plus récent que la dernière lecture arrive, au plus une fois par mois (`--new-clip-days`), et de toute façon tous les 180 jours. Ses choix automatiques sont listés dans « Groupes décidés » et dans `data/to_review.txt`.

## Au quotidien

- **Ajouter une chaîne** : une ligne dans `input/channels.txt` (`@nom`, adresse de la chaîne ou identifiant UC…). La première fois, tout son historique est récupéré ; ensuite seulement les nouvelles vidéos (le robot s'arrête dès qu'il retrouve une vidéo déjà connue). Pour la chaîne d'un seul groupe, ajoute `| groupe` (ou `| groupe=Nom exact`).
- **Ajouter un clip à la main** : une ligne dans `input/manual_clips.txt`, avec si tu veux `| Groupe | Titre | ID Metal Archives`.
- **Corriger** : regarde `data/to_review.txt` (titres illisibles, groupes homonymes, vidéos ignorées…), recopie les lignes utiles dans `input/corrections.txt` en les complétant, puis relance `update_all.py` (ou attends le robot).
- Le robot ignore tout seul : trailers, teasers, interviews, podcasts, albums complets, coulisses, directs, annonces, Shorts (moins de 45 s), premières pas encore sorties et vidéos privées. Une ligne `VIDEO | Groupe | Titre` dans `corrections.txt` remet une vidéo en jeu.
- **Groupe et titre** sont lus dans le titre de la vidéo (« GROUPE - TITRE (Official Video) », avec `feat.`, `[Lyric Video]`, `| Label` retirés). Si le groupe porte exactement le nom d'un seul groupe de Metal Archives, son ID est pris automatiquement ; plusieurs homonymes = à choisir dans `corrections.txt` (`groupe | NOM | ID`).
- Un groupe absent de Metal Archives peut quand même avoir sa fiche complète : le plus simple est l'interface `python tools/review.py` (onglet « Hors Metal Archives »), sinon un ID `X-…` dans `corrections.txt` + une ligne dans `input/extra_bands.csv`.
- Les clips sans ID restent affichés, sans fiche de groupe (pas de carte ni de jeux pour eux).

## Les commandes

```
python tools/update_all.py              # tout mettre à jour
python tools/update_all.py --push       # ... puis envoyer sur GitHub
python tools/update_all.py --full       # re-parcourir tout l'historique des chaînes
python tools/fetch_channels.py          # seulement les vidéos (--dry-run pour voir sans écrire)
python tools/resolve_bands.py           # seulement la recherche des groupes sur Metal Archives
python tools/update_ma_cache.py         # seulement le relevé des infos Metal Archives
python tools/build_data.py              # reconstruit data/clips.csv après une correction
python tools/make_lumia_quiz.py         # fichier de questions pour l'overlay Lumia
python tools/review.py                  # interface de revue (ID Metal Archives, fiches manuelles)
python tools/import_old.py a.csv b.csv # reprise de l'ancienne feuille, une seule fois
```

Le robot GitHub (et `fetch_channels.py`) s'arrête proprement si le quota quotidien de l'API est épuisé (10 000 unités : très largement suffisant, un historique complet de plusieurs milliers de vidéos coûte quelques dizaines d'unités) et reprend le lendemain.

## Infos Metal Archives

`tools/update_ma_cache.py` (bibliothèque `enmet`) relève pour chaque groupe qui a un ID : pays, ville, année de formation, genre, thèmes, statut, années d'activité, label et logo, et les range dans `data/ma_cache.json`, que le site lit. Le site crée la fiche de chaque groupe depuis ces infos ; les groupes saisis à la main dans `input/extra_bands.csv` gardent les leurs.
- Metal Archives refuse les requêtes Python classiques (403) : les scripts imitent un vrai Chrome grâce à `curl_cffi`. En cas de 429 (« trop de requêtes »), ils patientent puis réessayent ; après 5 échecs de suite ils s'arrêtent et reprennent au passage suivant.
- Options : `--limit N`, `--only ID`, `--refresh-days` (relire un groupe après N jours, 180 par défaut), `--retry-days`, `--dry-run`, `--cookie "..."` (cookies du navigateur, en secours).
- Pour désactiver : `maCacheFile: ""` dans `config.js`.

## Questions pour l'overlay Lumia

`python tools/make_lumia_quiz.py` (lancé aussi par `update_all.py`) écrit `export/lumia_logo_quiz.json` : une question « Quel est ce logo ? » par groupe qui a un logo, avec 4 propositions dont 3 noms proches du bon (comme dans le jeu du site). Le logo vient de Metal Archives en priorité, puis de la feuille. Le dossier `export/` est ignoré par Git (`.gitignore`) : le fichier reste sur ton PC, tu le copies dans Lumia. Options : `--max 100` (nombre de questions), `--out chemin.json`. Titre, durée, nombre du classement, etc. se règlent en haut de `tools/make_lumia_quiz.py`.

## Pages

- **Accueil** : en-tête avec chiffres animés, **fil de Shorts** (bande de cartes verticales ; un clic ouvre un fil plein écran où l'on fait défiler avec la molette, le doigt ou les flèches ↑↓, et où ▶ lance la vidéo ; Échap ferme), derniers clips en vignettes, groupes à découvrir tirés au hasard. Le nombre de clips se règle avec `homeCount` et celui de Shorts de la bande avec `shorts.railCount` dans `config.js`.
- **Shorts** : le robot lit la liste officielle des Shorts de chaque chaîne (nécessite la clé d'API) et les range dans `data/shorts.csv` ; ils n'apparaissent pas dans l'onglet Clips. On ne garde que ceux des **7 derniers jours** (réglage `SHORTS_DAYS` dans `tools/build_data.py` et `shorts.maxDays` dans `config.js`) : le fichier reste léger et le fil ne propose jamais de vieux Shorts. Sans clé d'API ou sans Shorts récents, la section disparaît toute seule. Les Shorts déjà récupérés comme « clips courts » sont reclassés au prochain passage du robot.
- **Carte** : chaque groupe est placé dans sa ville d'après la colonne `Location` et son pays (ex. « Cleveland, Ohio » + United States). Les groupes proches se regroupent en bulles qui se séparent quand on zoome. Si la ville n'est pas reconnue, le groupe est placé au centre de son pays (cercle creux). Quand une ligne indique plusieurs villes, la plus récente est utilisée. Les coordonnées viennent de `data/cities.json` (fichier généré une fois : ne le modifie pas). Pour corriger ou ajouter une ville, utilise `CITY_EXTRA` dans `countries.js`.
- **Jeux** : « Quel groupe ? » (un logo, 4 noms) et « Quel pays ? » (un nom de groupe, 4 pays). Vert/rouge puis « Suivant ». Les touches 1 à 4 répondent, Entrée passe à la suite. Le bouton **⏱ Chrono** lance une manche de 10 questions à 5 secondes : passage automatique à la question suivante, 100 points par bonne réponse + jusqu'à 50 selon la rapidité, record gardé dans le navigateur. Pour changer les durées : `ROUND_LEN`, `TIME_LIMIT`, `BONUS_MAX` en haut de la partie Jeux de `views.js`. Dans le jeu des logos, les mauvaises réponses sont des noms proches de la bonne (même nombre de mots, mêmes initiales, même fin).
- **Quel morceau ?** : un extrait d'environ 45 secondes d'un clip YouTube est joué (la vidéo reste cachée), il faut écrire le nom du groupe et, en bonus, le titre. Champs libres, sans choix multiple : majuscules, accents, apostrophes, ponctuation, « the » au début, lettres doublées oubliées et fautes de frappe sont tolérés (de 0 faute pour 4 lettres ou moins jusqu'à 3 pour les longs noms). Tous les points viennent du groupe : 100 points, −20 par indice demandé (style, année de formation, pays, thèmes, au choix du joueur) et −10 par mauvaise réponse (3 essais), avec un minimum de 20. Le titre rapporte +30 en bonus, même si le groupe n'est pas trouvé. À la fin de la manche, la vidéo est révélée. Pendant l'extrait, la vidéo est visible (avec un bandeau noir sur le haut du lecteur pour cacher le titre que YouTube y affiche) ; en pause ou avant l'écoute, elle est recachée. Réglages : clé `song` dans `config.js`. Le jeu utilise tous les clips qui ont un lien YouTube.

## Colonnes

- Les noms de colonnes de `data/clips.csv` et `data/bands.csv` sont dans `config.js`.
- Le lien clip ↔ groupe se fait uniquement par l'ID Metal Archives (colonne `ID METAL ARCHIVES`), pour éviter les homonymes. ID vide : le nom s'affiche en texte simple, sans fiche.
- La date (`DATE`) et la durée (`DURATION`) viennent directement de YouTube. Pays et style des clips sont complétés depuis la fiche du groupe.
- Favoris : toute valeur non vide dans une colonne `Favorite` (sauf FALSE/0/non), si tu en ajoutes une.

## Tester en local

Ouvrir `index.html` directement ne marche pas (le navigateur bloque la lecture des CSV). Lance :

```
python3 -m http.server
```

puis ouvre http://localhost:8000.

## Mettre en ligne (GitHub Pages)

1. Crée un dépôt GitHub et envoie-y tous ces fichiers.
2. Settings → Pages → Source : branche `main`, dossier `/ (root)`.
3. Le site est disponible sur `https://<ton-user>.github.io/<repo>/`.
