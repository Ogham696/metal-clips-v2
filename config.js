// ============================================================
//  CONFIG — seul fichier à toucher si tu renommes des colonnes
//  Les noms de colonnes ne tiennent pas compte des majuscules.
// ============================================================
const CONFIG = {
  // noms affichés à la place des noms de colonnes (affichage seulement : les données ne changent pas)
  labels: { "STYLE FROM SOURCES": "STYLE" },
  clips: {
    // fichier généré par tools/build_data.py à partir des chaînes YouTube surveillées (voir le README)
    file: "data/clips.csv",
    allowEmpty: true,   // avant le premier passage du robot, le fichier ne contient que les titres de colonnes
    // colonne du nom du groupe (sert à faire le lien avec la table des groupes)
    bandCol: "BAND",
    // colonne titre du morceau
    titleCol: "SONG",
    // colonne contenant l'URL du clip (affichée comme bouton ▶)
    urlCol: "CLIP'S URL",
    // colonne favori (valeur non vide / TRUE / 1 = favori) — ignorée si elle n'existe pas
    favCol: "Favorite",
    // tri par défaut : plus récent d'abord (les dates vides vont à la fin)
    defaultSort: { col: "DATE", desc: true },
    // colonne de date, utilisée pour "les derniers clips" de la page d'accueil
    dateCol: "DATE",
    // colonne d'ID Metal Archives : sert au lien avec la table des groupes (vide = pas de lien)
    maIdCol: "ID METAL ARCHIVES",
    // colonnes cachées dans le tableau (toujours visibles dans la fiche détail)
    hide: ["Colonne 1", "ACTION", "DOUBLON?", "Column 1", "Dans l'ém", "SOURCE", "WEEK", "ID METAL ARCHIVES", "EXTRA INFO"],
    // filtres : colonne + séparateur éventuel pour les cellules multi-valeurs
    filters: [
      { col: "VIDEO'S TYPE" },
      { col: "COUNTRY" },
      { col: "STYLE FROM SOURCES", split: /[\n,\/]+/ },
    ],
    // colonnes manquantes (#N/A, vide) complétées depuis la table des groupes
    fillFromBands: { "COUNTRY": "Country of origin", "STYLE FROM SOURCES": "Genre" },
  },
  // Shorts YouTube (fil vertical de l'accueil) ; facultatif : sans ce fichier, la section n'apparaît pas
  shorts: {
    file: "data/shorts.csv",
    urlCol: "SHORT'S URL", titleCol: "TITLE", channelCol: "CHANNEL", bandCol: "BAND", maIdCol: "ID METAL ARCHIVES", dateCol: "DATE",
    maxDays: 7,           // jamais de Short plus vieux que ça (le robot applique la même limite : SHORTS_DAYS dans tools/build_data.py)
    railCount: 24,        // nombre de Shorts dans la bande de l'accueil (le fil complet en contient plus)
  },
  bands: {
    // groupes saisis à la main (input/extra_bands.csv) ; les autres groupes viennent de Metal Archives. Peut être vide.
    file: "data/bands.csv",
    allowEmpty: true,
    // colonnes possibles pour le nom du groupe (la 1re non vide est utilisée)
    nameCols: ["Band"],
    // tri par défaut : ordre alphabétique (conservé quand on filtre)
    defaultSort: { col: "Band", desc: false },
    hide: ["ID metal-archives", "URL Logo", "Status", "Years active", "Label",
           "Spotify", "YouTube", "Facebook", "Instagram", "Twitter", "TikTok", "Bandcamp", "Website"],
    // réseaux affichés en icônes (colonne « Réseaux » du tableau et fiche du groupe) : [colonne, classe, nom affiché, texte de l'icône]
    social: [["Spotify", "sp", "Spotify", "Sp"], ["YouTube", "yt", "YouTube", "▶"], ["Facebook", "fb", "Facebook", "f"],
             ["Instagram", "ig", "Instagram", "Ig"], ["Twitter", "tw", "X / Twitter", "X"], ["TikTok", "tk", "TikTok", "Tk"],
             ["Bandcamp", "bc", "Bandcamp", "Bc"], ["Website", "web", "Site officiel", "🌐"]],
    // colonne contenant l'URL du logo (affiché en haut de la fiche du groupe)
    logoCol: "URL Logo",
    // colonne du pays (carte et quiz des pays)
    countryCol: "Country of origin",
    // colonnes utilisées par la carte pour placer les groupes et décrire leur fenêtre
    locationCol: "Location",
    genreCol: "Genre",
    // colonne de la feuille <- champ du cache Metal Archives (priorité à Metal Archives quand il a une valeur).
    // Les colonnes absentes de la feuille (Status, Years active, Label) sont ajoutées automatiquement.
    // Le nom du groupe (colonne Band) n'est volontairement pas remplacé : tu gardes ta façon de l'écrire.
    maFields: {
      "Country of origin": "country",
      "Location": "location",
      "Formed in": "formed_in",
      "Genre": "genre",
      "Themes": "themes",
      "URL Logo": "logo",
      "Status": "status",
      "Years active": "years_active",
      "Label": "label",
      "Spotify": "spotify", "YouTube": "youtube", "Facebook": "facebook", "Instagram": "instagram",
      "Twitter": "twitter", "TikTok": "tiktok", "Bandcamp": "bandcamp", "Website": "website",
    },
    filters: [
      { col: "Country of origin" },
      { col: "Genre", split: /[\/,]+/ },
      { col: "Themes", split: /[,;]+/ },
    ],
    // lien Metal Archives construit depuis cette colonne d'ID (optionnel)
    maIdCol: "ID metal-archives",
  },
  // jeu « Quel morceau ? » (extrait de clip) : points et durées
  song: { extractSeconds: 45, bandPoints: 100, hintCost: 20, wrongCost: 10, minBand: 20, titleBonus: 30, tries: 3 },
  pageSize: 50,
  // nombre de clips récents affichés sur la page d'accueil
  homeCount: 12,           // clips affichés au départ sur l'accueil (grille de 3 colonnes : un multiple de 3)
  homeMore: 9,             // clips ajoutés à chaque clic sur « Voir plus »
  homeMax: 60,             // nombre maximum de clips récents proposés sur l'accueil
  topCount: 10,            // vidéos dans « Les plus vues » de l'accueil
  playlistBatch: 50,       // bouton « ▶ Playlist » : nombre de vidéos ajoutées d'un coup
  topDaysShort: 7,         // période du court top (onglet « Sorties : 7 jours »)
  topDays: 30,             // … publiées ces N derniers jours
  discoverCount: 8,        // groupes « À découvrir » sur l'accueil
  // infos Metal Archives récupérées par tools/update_ma_cache.py (laisse vide pour tout désactiver)
  maCacheFile: "data/ma_cache.json",
  // (la date et la durée viennent maintenant directement de YouTube, via tools/fetch_channels.py)
  ytCacheFile: "",
  ytDateCol: "DATE",
  ytDurationCol: "DURATION",
  // villes et coordonnées (généré une fois, ne change pas)
  citiesFile: "data/cities.json",
  naValues: ["#N/A", "N/A", "#REF!", "#VALUE!", "undefined", "null"],
};
