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
data/links.json         <- vidéo -> groupe Metal Archives (confirmé par chanson / à la main, ou « à confirmer »)
data/ma_names.json      <- résultat de la recherche Metal Archives pour chaque nom de groupe
data/ma_cache.json      <- infos des groupes relevées sur Metal Archives
data/clips.csv, bands.csv   <- ce que lit le site
data/to_review.txt      <- ce qui demande ton coup d'œil
```

Deux moments de mise à jour :
- **Chaque jour, automatiquement (GitHub Actions)** : le robot récupère les nouvelles vidéos de tes chaînes et met à jour `data/clips.csv`. Les nouveaux groupes apparaissent déjà dans le site, simplement sans infos Metal Archives.
- **Quand tu veux, sur ton PC** (`python tools/update_all.py`) : cherche les nouveaux groupes sur Metal Archives, relève leurs infos (pays, ville, genre, logo…), met à jour le site et le fichier Lumia. Metal Archives refuse les serveurs de GitHub, c'est pourquoi cette partie reste sur ton PC.

## Mise en route (une seule fois)

1. **Clé gratuite de l'API YouTube** (nécessaire pour récupérer tout l'historique d'une chaîne, avec durées exactes) :
   console.cloud.google.com → nouveau projet → « API et services » → activer **YouTube Data API v3** → « Identifiants » → créer une **clé API**.
   - Pour le robot GitHub : dépôt → Settings → Secrets and variables → Actions → **New repository secret**, nom `YOUTUBE_API_KEY`, valeur = la clé.
   - Pour ton PC : crée le fichier `tools/.youtube_key` contenant seulement la clé (il est ignoré par Git), ou définis la variable `YOUTUBE_API_KEY`.
   - Sans clé, le robot se rabat sur les flux RSS : seulement les 15 dernières vidéos de chaque chaîne, sans durée.
2. Settings → Actions → General → Workflow permissions → **Read and write permissions**.
3. Le dossier `.github` est caché : sur GitHub, utilise « Add file → Create new file » et tape `.github/workflows/fetch-videos.yml` comme nom, puis colle le contenu. Supprime l'ancien `.github/workflows/update-ma.yml`.
4. Ajoute tes chaînes dans `input/channels.txt` (modifier le fichier sur GitHub lance tout de suite le robot) ou lance-le à la main : onglet **Actions** → « Récupération des vidéos YouTube » → **Run workflow**.
5. Sur ton PC : `pip install enmet==0.9.1 curl_cffi`, puis `python tools/update_all.py`.

## Reprendre l'ancienne feuille Google (une seule fois)

Exporte tes deux onglets en CSV (Fichier → Télécharger → CSV : un fichier pour les clips, un pour les groupes), puis :

```
python tools/import_old.py "clips.csv" "groupes.csv"        (--dry-run pour essayer sans écrire)
python tools/update_all.py
```

Les clips (groupe, titre, lien, ID Metal Archives) vont dans `input/legacy_clips.txt` et les groupes hors Metal Archives (ID `X-…`) dans `input/extra_bands.csv`. Les dates et durées sont relues sur YouTube. Après ça, la feuille ne sert plus.

## L'interface de revue

```
python tools/review.py
```

S'ouvre dans le navigateur (sur ton PC uniquement) :
- **À confirmer** : le groupe existe sur Metal Archives mais la chanson de la vidéo n'y a pas été retrouvée. **Aucun lien n'est fait tant que tu n'as pas confirmé.** Chaque candidat s'affiche avec pays, genre, statut, année de formation et années d'activité (« suggéré » quand un seul candidat est possible). Coche les vidéos concernées puis clique « Lier les vidéos cochées » sur le bon groupe. Tu peux aussi chercher un autre nom, coller un ID ou une adresse Metal Archives, ou créer une fiche à la main.
- **Sans groupe** : aucun groupe de ce nom sur Metal Archives (retenté chaque semaine). Lier les vidéos à un groupe (autre orthographe) ou créer une fiche à la main.
- **Titres illisibles** : corriger groupe / titre / ID, ou ignorer la vidéo.
- **Choix manuels** : les liens que tu as faits ; « Annuler » remet les vidéos en vérification.
- **Chercher un groupe** : retrouver les vidéos d'un groupe, voir comment elles sont liées (par chanson, par chaîne, à la main), délier ou lier une vidéo.
- **Fiches hors Metal Archives** : fiche complète d'un groupe absent de Metal Archives : pays, ville, année, genre, thèmes, statut, années d'activité, label, logo. Un identifiant `X-…` est créé tout seul ; les vidéos cochées y sont liées.
- **Vidéos ignorées** : remettre en jeu une vidéo écartée par erreur.

Les liens vidéo → groupe sont dans `data/links.json` ; les corrections de titres dans `input/corrections.txt` ; les fiches manuelles dans `input/extra_bands.csv`. Ensuite : `python tools/update_all.py`.

**Le lien groupe se fait par vidéo, jamais « par nom ».** Une vidéo n'est liée à un groupe Metal Archives que si sa chanson est retrouvée dans les morceaux de ce groupe (recherche par morceau), ou si tu l'as confirmée. Deux groupes homonymes ont donc chacun leurs vidéos.
- Groupe trouvé mais chanson non retrouvée (single récent pas encore sur Metal Archives, titre différent, live, reprise…) : statut **« À confirmer »**, sans lien. Si la chanson apparaît plus tard chez ce groupe, le lien se fait tout seul (revérification tous les 30 jours).
- Aucun groupe de ce nom : les vidéos restent sans groupe ; la recherche est retentée chaque semaine.
- Les recherches se font par lots (`python tools/resolve_bands.py --limit 300`, les groupes les plus fournis en vidéos d'abord) ; on peut interrompre et reprendre : seules les vidéos pas encore vérifiées sont traitées.
- Fichiers : `data/links.json` (une entrée par vidéo) et `data/ma_names.json` (résultat de la recherche pour chaque nom de groupe). L'ancien `data/band_ids.json` n'est plus utilisé : tu peux le supprimer.

## Au quotidien

- **Ajouter une chaîne** : une ligne dans `input/channels.txt` (`@nom`, adresse de la chaîne ou identifiant UC…). La première fois, tout son historique est récupéré ; ensuite seulement les nouvelles vidéos (le robot s'arrête dès qu'il retrouve une vidéo déjà connue). Pour la chaîne d'un seul groupe, ajoute `| groupe` (ou `| groupe=Nom exact`).
- **Ajouter un clip à la main** : une ligne dans `input/manual_clips.txt`, avec si tu veux `| Groupe | Titre | ID Metal Archives`.
- **Corriger** : regarde `data/to_review.txt` (titres illisibles, groupes homonymes, vidéos ignorées…), recopie les lignes utiles dans `input/corrections.txt` en les complétant, puis relance `update_all.py` (ou attends le robot).
- Le robot ignore tout seul : trailers, teasers, interviews, podcasts, albums complets, coulisses, directs, annonces, Shorts (moins de 45 s), premières pas encore sorties et vidéos privées. Une ligne `VIDEO | Groupe | Titre` dans `corrections.txt` remet une vidéo en jeu.
- **Groupe et titre** sont lus dans le titre de la vidéo (« GROUPE - TITRE (Official Video) », avec `feat.`, `[Lyric Video]`, `| Label` retirés). Le groupe n'est lié à Metal Archives que si la chanson est retrouvée chez lui ; sinon la vidéo est « à confirmer » dans l'interface de revue.
- Un groupe absent de Metal Archives peut quand même avoir sa fiche complète : le plus simple est l'interface `python tools/review.py` (onglet « Fiches hors Metal Archives »), sinon un ID `X-…` dans `corrections.txt` + une ligne dans `input/extra_bands.csv`.
- Les clips sans ID restent affichés, sans fiche de groupe (pas de carte ni de jeux pour eux).

## Les commandes

```
python tools/update_all.py              # tout mettre à jour, puis envoyer sur GitHub
python tools/update_all.py --no-push    # ... sans envoyer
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

## Réseaux sociaux des groupes

`python tools/update_ma_cache.py` lit, en plus de la fiche de chaque groupe, l'onglet « liens » de Metal Archives (une requête de plus par groupe) et garde **Spotify, YouTube, Facebook, Instagram, X/Twitter, TikTok, Bandcamp et le site officiel** dans `data/ma_cache.json`. Les liens de la section « Official » passent avant ceux de « Unofficial » ; marchandise, labels et tablatures sont ignorés.
- Les fiches déjà dans le cache sans leurs liens sont complétées au passage suivant (une seule requête chacune, rien d'autre n'est relu). Les groupes sans liens sont marqués « relevés » et ne sont pas redemandés.
- Sur le site : colonne **Réseaux** (icônes cliquables) dans l'onglet Groupes, et une ligne d'icônes avec les noms dans la fiche du groupe.
- Groupes hors Metal Archives : les mêmes champs existent dans leur fiche (interface de revue, onglet « Fiches hors Metal Archives »).
- La chaîne YouTube du groupe est gardée pour la surveillance des chaînes de groupes (étape suivante).

## Vues YouTube et doublons de titre

**Vues** : `python tools/update_views.py` (lancé aussi par `update_all.py`, sauf avec `--no-views`) relève le nombre de vues dans `data/views.json`, un fichier à part, écrit seulement depuis ton PC (le robot GitHub n'y touche pas : pas de conflit). Coût : 1 unité de quota pour 50 vidéos. Relevés de moins en moins fréquents : chaque jour pour les vidéos de moins de 30 jours, chaque semaine jusqu'à 1 an, chaque mois au-delà. Chaque lancement relève au plus 400 appels (20 000 vidéos), les jamais relevées d'abord ; `--max-calls N` pour changer. Sur le site : pastille « 👁 1,2 M » sur chaque vidéo (survol ou appui = « Mis à jour il y a X jours »), tri par vues, et section **🏆 Les plus vues · 30 derniers jours** sur l'accueil (`topCount` et `topDays` dans `config.js`).

**Doublons** : pour un même groupe et une même chanson, une seule vidéo est affichée, choisie par type (Official Video, puis Lyric Video, Visualizer, Video, Audio, Playthrough, Live), puis par nombre de vues. Les autres sont des « autres versions » : bouton « ▾ N autres versions » sur la carte, et case **Autres versions** dans l'onglet Vidéos pour tout voir. Rien n'est supprimé : tout est calculé à chaque `build_data.py` (colonnes `ALT OF` et `VERSIONS` de `data/clips.csv`). L'ordre de préférence est la constante `KIND_ORDER` de `tools/build_data.py`.

## Chaînes YouTube des groupes

Chaque groupe peut avoir sa chaîne YouTube suivie : ses vidéos arrivent toutes seules et sont liées au groupe (« confirmées par chaîne »), sans vérification par chanson.

- **D'où vient la chaîne** : la colonne *YouTube* de la fiche manuelle (ta saisie **prime toujours**), sinon le lien YouTube relevé sur Metal Archives. Seules les adresses de chaîne comptent (`/@nom`, `/channel/UC…`, `/c/nom`, `/user/nom`) ; une vidéo ou une playlist est ignorée.
- **Contrôle du nom** (chaînes venant de Metal Archives) : le nom du groupe doit se retrouver dans l'adresse ou dans le nom de la chaîne. Sinon la chaîne va dans l'onglet **« Chaînes à vérifier »** de la revue : elle n'est pas suivie tant que tu ne cliques pas « Suivre cette chaîne ». Une chaîne **refusée** n'est plus reproposée (sauf si son adresse change). Les chaînes saisies dans une fiche ne sont pas contrôlées.
- **Créer la fiche d'abord** fonctionne : fiche hors Metal Archives avec sa chaîne → les vidéos arrivent au prochain `update_all`.
- **Suivi** : première fois = tout l'historique (API YouTube, ~1 unité de quota pour 50 vidéos) ; ensuite flux RSS chaque jour (sans quota) ; un passage API par mois pour rattraper ce que le flux aurait manqué. Données dans `data/band_channels.json`.
- **Priorité du quota** : chaînes de labels, puis chaînes de groupes, puis nombre de vues. Si le quota manque, `update_all` le dit et reprend au prochain lancement.

```
python tools/band_channels.py --dry-run     # ce qui serait fait, sans appeler YouTube
python tools/band_channels.py --limit 50    # palier de test : 50 nouvelles chaînes au plus
python tools/band_channels.py --max-units 200
python tools/update_all.py --no-bands       # sauter les chaînes de groupes
```

## Fiches manuelles qui arrivent sur Metal Archives

Un groupe saisi à la main (fiche `X-…`) peut apparaître plus tard sur Metal Archives. `check_manual_bands.py` (lancé par `update_all`, au plus une fois par mois et par fiche) cherche chaque fiche manuelle sur Metal Archives et note ce qu'il trouve dans `data/manual_merge.json`.

Dans la revue, l'onglet **Fiches manuelles à fusionner** montre côte à côte ta fiche (pays, genre, année, nombre de vidéos liées) et le ou les groupes trouvés, avec « même pays / pays différent ». Rien n'est fusionné sans ton clic :

- **Fusionner avec celui-ci** : les liens et corrections qui pointent vers `X-…` pointent vers le vrai ID, la chaîne YouTube suivie passe sous le vrai ID (rien n'est re-téléchargé, elle est notée dans `input/chaines_manuelles.txt`) et la fiche manuelle est retirée de `input/extra_bands.csv`. Une sauvegarde est faite avant dans `data/backup/`. Lance ensuite `update_all`.
- **Ce n'est pas lui** : la fiche n'est plus jamais proposée (homonyme).

En ligne de commande : `python check_manual_bands.py [--force] [--only nom] [--dry-run]` et `python merge_band.py X-korn 1234 [--dry-run]`.

## Règles de nettoyage propres à une chaîne

Certaines chaînes ont leurs habitudes (AFM Records termine ses titres par « // »). Le fichier `input/regles_chaines.txt` contient une règle par ligne : `nom de la chaîne | action | valeur`.
Actions : `supprimer` (retire un texte), `fin`, `debut`, `apres` (retire le texte et tout ce qui suit), `regex` (`motif => remplacement`). Le nom de la chaîne est celui affiché sur le site ; `*` vise toutes les chaînes.
Les règles sont appliquées avant la lecture du titre ; relance ensuite `update_all.py` (ou `build_data.py`).
