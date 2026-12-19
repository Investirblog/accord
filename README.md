# L'accord de gouvernement en chiffres (prototype)

Une page unique qui met en regard les **objectifs chiffrés de l'accord de coalition fédéral** (De Wever, 31 janvier 2025) et des **statistiques officielles** (Eurostat), avec sources, périmètres et limites. Elle ne juge pas : un écart n'est pas un verdict.

- Trois objectifs comparables à une série publique : taux d'emploi (80 % en 2029), solde public (sous −3 % en 2030), recettes publiques (pas de hausse de la pression fiscale).
- La dette publique figure pour le contexte (pas d'objectif chiffré).
- Un échéancier liste les engagements datés, avec un statut : **Constaté** (vérifié sur des sources citées), **À venir**, ou **Échéance passée · à vérifier**. Aucune mesure n'est déclarée réalisée sans source.

## Fichiers (tous à la racine du dépôt, aucun dossier à créer)

```
objectifs.json   objectifs, citations de l'accord (avec page), jeux Eurostat, limites
mesures.json     échéancier et statuts (à tenir à jour à la main)
site.json        titre, liens, éditeur, Ko-fi, GoatCounter (facultatif)
seed.json        valeurs initiales (relevées à la main le 19/12/2026)
page.html        gabarit de la page
style.css        styles
app.js           graphiques (SVG), survol, clavier
build.py         récupère les séries, calcule les écarts, écrit site/index.html
test_build.py    tests
netlify.toml     indique à Netlify de publier le dossier site/
```

Créés automatiquement par le workflow, à ne pas téléverser : le dossier `site/` (la page publiée) et `cache.json` (dernier jeu de données valide).

Ordre de repli pour chaque série : **API Eurostat → cache.json → seed.json**. L'origine est indiquée sous chaque graphique : un graphique n'affiche jamais des chiffres dont on ne connaît pas la provenance.

## Mettre en ligne

1. **GitHub** : créer un dépôt, puis *Add file → Upload files* et glisser tous les fichiers de cette liste (sélectionnez-les ensemble ; ce sont uniquement des fichiers, pas de dossiers).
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

- **L'échéancier** (`mesures.json`) : une mesure passe de « à vérifier » à « constaté » seulement avec au moins une source (le test `test_verified_measures_have_sources` l'impose).
- **Les citations de l'accord** : chaque objectif cite le texte et la page du PDF utilisé. Si un objectif est reformulé ou précisé (par exemple la définition de « l'entité I »), mettre à jour `objectifs.json` et les `limites`.
- **Ajouter un indicateur** : ajouter un bloc dans `objectifs.json` (jeu Eurostat, paramètres isolant une seule série, objectif) et une ligne dans `seed.json`. Le calcul d'écart et le graphique sont génériques.

## Limites connues

- Les rythmes « requis » sont des moyennes linéaires calculées par le site, pas une trajectoire officielle.
- Le solde public d'Eurostat couvre toutes les administrations publiques ; l'accord parle de « l'entité I », non définie dans le texte : la comparaison est indicative.
- L'agrégat de « pression fiscale » n'est pas précisé : les recettes totales servent de repère.
- Une série peut être révisée par Eurostat ; la mention « provisoire » des tableaux vient des drapeaux Eurostat.
