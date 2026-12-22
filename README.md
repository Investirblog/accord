# GovMonitor — L'accord Arizona à l'épreuve des chiffres (prototype)

Une page unique qui met en regard les **objectifs chiffrés de l'accord de coalition fédéral** (De Wever, 31 janvier 2025) et des **statistiques officielles** (Eurostat, et Banque mondiale pour la défense), avec sources, périmètres et limites. Elle ne juge pas : un écart n'est pas un verdict.

- Six objectifs comparables à une série publique, regroupés par thème (une seule couleur pour les données, le bleu ; le dégradé bleu-violet-rose du site est purement décoratif : la couleur ne signifie ni « bon » ni « mauvais ») : taux d'emploi (80 % en 2029), solde public (sous −3 % en 2030), recettes publiques (pas de hausse de la pression fiscale), investissements publics (norme de 3 % du PIB) morts sur les routes (réduction de moitié d'ici 2030) et dépenses de défense (2 % du PIB d'ici 2029).
- La dette publique figure pour le contexte (pas d'objectif chiffré).
- Un échéancier en frise chronologique (par année, avec un repère « Aujourd'hui ») liste les engagements datés ou sans date. Statuts : **Constaté** (vérifié sur des sources citées), **Adopté** (voté, pas encore appliqué), **En cours**, **À venir**, **À confirmer** (échéance passée, pas encore vérifiée) et **Suivi par un graphique**. Aucune mesure n'est déclarée réalisée sans source. Les statuts se filtrent d'un toucher.
- Un bandeau « Contexte politique » (dans `site.json`, clé `bandeau`) donne la situation à une date précise : à mettre à jour à la main quand elle change, ou à supprimer.
- Le titre, le nom du site et le sous-titre se changent dans `site.json`.

## Fichiers

```
objectifs.json   objectifs, citations de l'accord (avec page), jeux de données (Eurostat ou Banque mondiale), limites
mesures.json     échéancier et statuts (à tenir à jour à la main)
site.json        nom du site, titre, sous-titre, adresse du site (url), liens, éditeur, Ko-fi, GoatCounter (facultatif)
seed.json        valeurs initiales (relevées à la main le 20/12/2026)
page.html        gabarit de la page (les textes fixes sont des clés « %%T:... %%» de i18n.py)
i18n.py          textes de l'interface en français et en néerlandais (même clé, mêmes {paramètres})
traduction_nl.json  traduction néerlandaise du contenu : objectifs, mesures, pays, thèmes, titre et bandeau
style.css        styles
app.js           graphiques (SVG), survol, toucher, clavier
build.py         récupère les séries, calcule les écarts, écrit site/index.html
test_build.py    tests
netlify.toml     indique à Netlify de publier le dossier site/
assets/          images d'aperçu des partages sociaux (apercu.png et apercu-nl.png, 1200 × 630) et le script qui les génère
```

Créés automatiquement par le workflow, à ne pas téléverser : le dossier `site/` (la page française, la page néerlandaise `site/nl/` et les images d'aperçu) et `cache.json` (dernier jeu de données valide).

**Version néerlandaise** (`/nl/`) : chaque build écrit les deux pages. Le français reste la langue de référence.
- *Textes de l'interface* : `i18n.py`, un dictionnaire `clé → {"fr": …, "nl": …}`. Une clé doit exister dans les deux langues avec les mêmes `{paramètres}` (un test le vérifie, ainsi que l'existence de toutes les clés utilisées par `build.py` et `page.html`). Pour ajouter une langue, ajouter son code dans `LANGS`, ses mois dans `MOIS`, une entrée par clé, puis un fichier `traduction_xx.json`.
- *Contenu* : `traduction_nl.json` reprend, par identifiant, les textes à traduire de `objectifs.json` (titres, sous-titres, libellés d'objectif, limites, notes, unités), de `mesures.json` (échéance en toutes lettres, titre, résumé, titres des sources) et de `site.json` (titre, sous-titre, bandeau). Ce qui manque retombe sur le français, et un test refuse un fichier incomplet : quand on ajoute un objectif ou une mesure en français, il faut donc aussi sa traduction. Les chiffres, les identifiants, les adresses et les jeux de données ne se traduisent pas.
- *Citations de l'accord* : le texte néerlandais de l'accord n'a pas été consulté. Les citations restent donc celles de la version française (balise `lang="fr"`, mention « Franse versie ») et les numéros de page renvoient à cette version. Si le texte néerlandais est fourni, il suffira d'ajouter les citations et pages néerlandaises dans `traduction_nl.json` et d'adapter les deux clés `card.cite` et `tl.page`.
- *Pas de mise à jour manuelle en double* : les séries, les statuts et les couleurs sont calculés une seule fois ; `site/data.json` reste en français.
- Les deux pages se renvoient l'une à l'autre (sélecteur FR/NL dans l'en-tête, balises `hreflang`) ; `og:image` est `apercu-nl.png` pour le néerlandais (`python assets/apercu.py --lang nl`).

**Mesure d'audience** : `"goatcounter": "govmonitor"` dans `site.json` ajoute le script GoatCounter (anonyme, sans cookie) et une ligne dans le pied de page. Vider la valeur le retire.

**Image d'aperçu** (Facebook, X, LinkedIn, Substack…) : `assets/apercu.png` (et `apercu-nl.png` pour la page néerlandaise) est copiée dans `site/` à chaque build et déclarée par les balises `og:image` (l'adresse absolue vient de `url` dans `site.json`). Pour la refaire après un changement de titre : `python assets/apercu.py` (Playwright et Chrome requis), puis commit. Les réseaux gardent l'ancienne image en mémoire ; leurs outils de débogage permettent de la rafraîchir.

Ordre de repli pour chaque série : **API (Eurostat ou Banque mondiale) → cache.json → seed.json**. L'origine est indiquée sous chaque graphique : un graphique n'affiche jamais des chiffres dont on ne connaît pas la provenance.

## Mettre en ligne

1. **GitHub** : créer un dépôt, puis *Add file → Upload files* et glisser tous les fichiers de cette liste (sélectionnez-les ensemble ; ce sont uniquement des fichiers, pas de dossiers). `assets/apercu.png` est facultatif : sans lui, le site fonctionne, sans image d'aperçu.
2. **Workflow** : *Add file → Create new file*, taper exactement `.github/workflows/update.yml` dans le champ du nom (les `/` créent les dossiers), coller le contenu du fichier `update.yml` fourni, puis *Commit changes*.
3. **Première exécution** : onglet *Actions → Mise à jour des données → Run workflow*. Elle lance les tests, remplace les valeurs initiales par les données Eurostat en direct, crée `site/index.html` et le publie dans le dépôt. Ensuite elle recommence chaque lundi. Si l'API ne répond pas, le job échoue (GitHub vous prévient par e-mail) au lieu de republier d'anciens chiffres.
4. **Netlify** : *Add new site → Import from Git*, choisir le dépôt. `netlify.toml` indique déjà le dossier publié (`site`), sans commande de build. À faire après l'étape 3, car le dossier `site/` n'existe qu'une fois le workflow passé.

Si l'étape 3 échoue sur « permission denied » au moment du *push* : *Settings → Actions → General → Workflow permissions → Read and write permissions*.

## En local (facultatif)

```
python3 -m unittest discover -s . -p "test_*.py" -v   # tests
python3 build.py --offline                            # build sans réseau (cache, puis valeurs initiales)
python3 build.py                                      # build avec récupération Eurostat
python3 build.py --require-live                       # comme la CI : code 2 si une série n'est pas récupérée
```

Python 3.10+ suffit, sans dépendance externe. Ouvrir ensuite `site/index.html`.

## Maintenance : ce qui reste manuel

- **L'échéancier** (`mesures.json`) : une mesure passe de « à vérifier » à « constaté » (ou « adopté », « en cours ») seulement avec au moins une source (le test `test_verified_measures_have_sources` l'impose).
- **Les citations de l'accord** : chaque objectif cite le texte et la page du PDF utilisé. Si un objectif est reformulé ou précisé (par exemple la définition de « l'entité I »), mettre à jour `objectifs.json` et les `limites`.
- **Ajouter un indicateur** : ajouter un bloc dans `objectifs.json` (jeu Eurostat avec des paramètres isolant une seule série ; ou, pour la Banque mondiale, `"source": {"fournisseur": "worldbank", "indicateur": "…", "pays": "BE", "libelle": "…"}` ; thème, objectif de type `seuil_min`, `seuil_max` ou `plafond_depart`, et `format` si ce n'est pas un pourcentage) et une ligne dans `seed.json`. Le calcul d'écart, la tuile et le graphique sont génériques.

## Limites connues

- Les rythmes « requis » sont des moyennes linéaires calculées par le site, pas une trajectoire officielle.
- **Comparaison avec les voisins** : la liste des pays est dans `objectifs.json` (clé `pays` : code Eurostat, nom, code court, code Banque mondiale ; l'UE est marquée `agrege`). Un indicateur est comparé s'il a une clé `comparaison` (un objet vide suffit : même jeu de données, autre `geo`). Pour changer d'unité, la clé peut porter `titre`, `decimales`, `format` et `source` (c'est le cas des routes : taux pour 100 000 habitants) ; `note` ajoute une mise en garde sous le graphique. Les séries sont récupérées à chaque build, une requête par pays ; une panne sur un pays n'empêche pas la mise à jour des cartes (dernier jeu valide du `cache.json`, sinon le pays est absent). Il n'y a volontairement pas de valeurs initiales pour les voisins : le graphique n'apparaît que si la Belgique et au moins un autre pays ont des données. Les couleurs de pays sont les quatre premières de la palette catégorielle validée (`--c-be`, `--c-fr`, `--c-nl`, `--c-de`), l'UE reste neutre et en tirets.
- **Pastilles de statut** (tuiles et cartes) : recalculées à chaque build par `statut()` dans `build.py`, sans rien saisir à la main. « Atteint » (ou « Respecté » pour un plafond) si le dernier chiffre est au niveau de l'objectif ou au-delà ; sinon on compare le dernier chiffre à une ligne droite entre la valeur de l'année de départ et l'objectif à son échéance (« Dans les temps » ou « En retard », « En retard » aussi si l'échéance est passée) ; « Pas encore mesurable » s'il n'existe aucun chiffre postérieur au départ ; « Pas encore atteint » pour un objectif sans échéance. L'écart à la ligne est jugé à la précision affichée. Chaque pastille porte une icône et un mot, jamais la couleur seule. La ligne droite est un repère du site, pas une trajectoire officielle ; la règle est expliquée dans la section « Méthode » de la page. Les couleurs de statut (`--ok`, `--ko` et leurs variantes de texte) sont réservées à ces pastilles.
- Le solde public d'Eurostat couvre toutes les administrations publiques ; l'accord parle de « l'entité I », non définie dans le texte : la comparaison est indicative.
- L'agrégat de « pression fiscale » n'est pas précisé : les recettes totales servent de repère.
- Pour les morts sur les routes, l'accord ne précise pas l'année de référence : 2019 (référence européenne) est retenue, soit une cible de 323 décès ; c'est un choix de lecture, signalé sur la carte.
- Les engagements sans statistique officielle gratuite exploitable (rail belge, notamment) figurent dans l'échéancier sans courbe.
- Les dépenses de défense suivent la définition de l'institut SIPRI (via la Banque mondiale), proche de celle de l'OTAN mais pas identique.
- Une série peut être révisée par Eurostat ; la mention « provisoire » des tableaux vient des drapeaux Eurostat.
