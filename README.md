# L'accord de gouvernement en chiffres (prototype)

Une page unique qui met en regard les **objectifs chiffrés de l'accord de coalition fédéral** (De Wever, 31 janvier 2025) et des **statistiques officielles** (Eurostat), avec sources, périmètres et limites. Elle ne juge pas : un écart n'est pas un verdict.

- Trois objectifs comparables à une série publique : taux d'emploi (80 % en 2029), solde public (sous −3 % en 2030), recettes publiques (pas de hausse de la pression fiscale).
- La dette publique figure pour le contexte (pas d'objectif chiffré).
- Un échéancier liste les engagements datés, avec un statut : **Constaté** (vérifié sur des sources citées), **À venir**, ou **Échéance passée · à vérifier**. Aucune mesure n'est déclarée réalisée sans source.

## Fonctionnement

```
config/objectifs.json   objectifs, citations de l'accord (avec page), jeux Eurostat, limites
config/mesures.json     échéancier et statuts (à tenir à jour à la main)
config/site.json        titre, liens, éditeur, Ko-fi, GoatCounter (facultatif)
data/seed.json          valeurs initiales (relevées à la main le 19/12/2026)
data/cache.json         dernier jeu valide récupéré en direct (créé par le build)
template/               page.html, style.css, app.js (assemblés en un seul fichier)
build.py                récupère les séries, calcule les écarts, écrit site/
site/                   index.html (autonome) + data.json (publié)
```

Ordre de repli pour chaque série : **API Eurostat → data/cache.json → data/seed.json**. L'origine est indiquée sous chaque graphique. Un graphique n'affiche donc jamais des chiffres dont on ne connaît pas la provenance.

## Mettre en ligne

1. Créer un dépôt GitHub avec ce dossier et le pousser sur la branche `main`.
2. Sur Netlify : *Add new site → Import from Git*, choisir le dépôt. Le fichier `netlify.toml` indique déjà le dossier publié (`site`), sans commande de build.
3. Dans GitHub : *Actions → Mise à jour des données → Run workflow* pour une première exécution. Elle remplace les valeurs initiales par les données Eurostat en direct, puis recommence chaque lundi. Si l'API ne répond pas, le job échoue (vous êtes prévenu) au lieu de republier d'anciens chiffres.

## En local

```
python3 -m unittest discover -s tests -v   # tests
python3 build.py --offline                 # build sans réseau (cache, puis valeurs initiales)
python3 build.py                           # build avec récupération Eurostat
python3 build.py --require-live            # comme la CI : code 2 si une série n'est pas récupérée
```

Python 3.10+ suffit, sans dépendance externe. Ouvrir ensuite `site/index.html`.

## Maintenance : ce qui reste manuel

- **L'échéancier** (`config/mesures.json`) : une mesure passe de « à vérifier » à « constaté » seulement avec au moins une source (le test `test_verified_measures_have_sources` l'impose).
- **Les citations de l'accord** : chaque objectif cite le texte et la page du PDF utilisé. Si un objectif est reformulé ou précisé (par exemple la définition de « l'entité I »), mettre à jour `objectifs.json` et les `limites`.
- **Ajouter un indicateur** : ajouter un bloc dans `objectifs.json` (jeu Eurostat, paramètres isolant une seule série, objectif) et une ligne dans `data/seed.json`. Le calcul d'écart et le graphique sont génériques.

## Limites connues

- Les rythmes « requis » sont des moyennes linéaires calculées par le site, pas une trajectoire officielle.
- Le solde public d'Eurostat couvre toutes les administrations publiques ; l'accord parle de « l'entité I », non définie dans le texte : la comparaison est indicative.
- L'agrégat de « pression fiscale » n'est pas précisé : les recettes totales servent de repère.
- Une série peut être révisée par Eurostat ; la mention « provisoire » des tableaux vient des drapeaux Eurostat.
