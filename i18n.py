"""Textes de l'interface, en français (langue de référence) et en néerlandais.

Chaque entrée de UI donne la même clé dans les deux langues, avec les mêmes {paramètres} :
test_build.py vérifie cette symétrie. Le contenu éditorial (objectifs, mesures, bandeau) est
traduit à part, dans traduction_nl.json. Les citations de l'accord restent celles de la version
française du texte : aucune citation néerlandaise n'est inventée."""
from __future__ import annotations

LANGS = ("fr", "nl")
_state = {"lang": "fr"}


def set_lang(lang: str) -> None:
    if lang not in LANGS:
        raise ValueError(f"langue inconnue : {lang}")
    _state["lang"] = lang


def lang() -> str:
    return _state["lang"]


def tr(key: str, **kw) -> str:
    """Texte de l'interface dans la langue courante ; les {paramètres} sont remplacés."""
    text = UI[key][_state["lang"]]
    return text.format(**kw) if kw else text


def text(key: str, langue: str) -> str:
    """Texte brut d'une langue donnée, sans toucher à la langue courante."""
    return UI[key][langue]


def trn(key: str, n: int, **kw) -> str:
    """Singulier (« key.one », n ≤ 1) ou pluriel (« key.other »)."""
    return tr(f"{key}.one" if n <= 1 else f"{key}.other", n=n, **kw)


def _(fr: str, nl: str) -> dict:
    return {"fr": fr, "nl": nl}


MOIS = {
    "fr": ["janvier", "février", "mars", "avril", "mai", "juin", "juillet",
           "août", "septembre", "octobre", "novembre", "décembre"],
    "nl": ["januari", "februari", "maart", "april", "mei", "juni", "juli",
           "augustus", "september", "oktober", "november", "december"],
}

UI: dict[str, dict[str, str]] = {
    "sep.colon": _(" : ", ": "),

    # ---- textes affichés par app.js (transmis dans la charge utile JSON)
    "js.touch": _("Touchez le graphique pour lire une valeur", "Tik op de grafiek om een waarde af te lezen"),
    "js.arrows": _("Flèches gauche et droite pour parcourir les années.",
                   "Gebruik de pijltjestoetsen links en rechts om door de jaren te bladeren."),
    "js.compare": _("Comparaison : ", "Vergelijking: "),

    # ---- unités et fournisseurs
    "unit.pt": _("pt", "ppt"),
    "unit.pts": _("pts", "ppt"),
    "unit.pt_an": _("pt/an", "ppt/jaar"),
    "unit.par_an": _("/an", "/jaar"),
    "fournisseur.eurostat": _("Eurostat", "Eurostat"),
    "fournisseur.worldbank": _("la Banque mondiale", "de Wereldbank"),
    "flag.p": _("provisoire", "voorlopig"),
    "flag.b": _("rupture de série", "reeksbreuk"),
    "flag.e": _("estimation", "schatting"),
    "date.premier": _("1er", "1"),
    "src.label": _("Source : ", "Bron: "),
    "src.sources": _("Sources : {liens}", "Bronnen: {liens}"),

    # ---- statuts des objectifs (libellés, résumés, explications)
    "statut.atteint.libelle": _("Atteint", "Bereikt"),
    "statut.atteint.un": _("atteint ou respecté", "bereikt of nageleefd"),
    "statut.atteint.many": _("atteints ou respectés", "bereikt of nageleefd"),
    "statut.dans_les_temps.libelle": _("Dans les temps", "Op schema"),
    "statut.dans_les_temps.un": _("dans les temps", "op schema"),
    "statut.dans_les_temps.many": _("dans les temps", "op schema"),
    "statut.en_retard.libelle": _("En retard", "Achter op schema"),
    "statut.en_retard.un": _("en retard ou dépassé", "achter op schema of overschreden"),
    "statut.en_retard.many": _("en retard ou dépassés", "achter op schema of overschreden"),
    "statut.pas_encore.libelle": _("Pas encore mesurable", "Nog niet meetbaar"),
    "statut.pas_encore.un": _("pas encore mesurable", "nog niet meetbaar"),
    "statut.pas_encore.many": _("pas encore mesurables", "nog niet meetbaar"),
    "statut.pas_atteint.libelle": _("Pas encore atteint", "Nog niet bereikt"),
    "statut.pas_atteint.un": _("pas encore atteint, sans échéance", "nog niet bereikt, zonder einddatum"),
    "statut.pas_atteint.many": _("pas encore atteints, sans échéance", "nog niet bereikt, zonder einddatum"),
    "statut.respecte": _("Respecté", "Nageleefd"),
    "statut.depasse": _("Dépassé", "Overschreden"),
    "statut.d.pas_encore": _("Aucun chiffre postérieur à {depart} n'est encore publié : rien à comparer.",
                             "Er is nog geen cijfer na {depart} gepubliceerd: er valt niets te vergelijken."),
    "statut.d.mesure": _("{valeur} en {annee}", "{valeur} in {annee}"),
    "statut.d.respecte": _("{mesure} : au niveau de {depart} ({valdep}) ou en dessous.",
                           "{mesure}: op het niveau van {depart} ({valdep}) of eronder."),
    "statut.d.depasse": _("{mesure} : {ecart} au-dessus du niveau de {depart} ({valdep}).",
                          "{mesure}: {ecart} boven het niveau van {depart} ({valdep})."),
    "statut.d.quand": _(" d'ici {annee}", " tegen {annee}"),
    "statut.d.atteint": _("{mesure} : l'objectif de {objectif}{quand} est déjà atteint.",
                          "{mesure}: de doelstelling van {objectif}{quand} is al bereikt."),
    "statut.d.pas_atteint": _("{mesure}. L'accord ne fixe pas d'échéance : {ecart} à parcourir.",
                              "{mesure}. Het akkoord legt geen einddatum vast: nog {ecart} af te leggen."),
    "statut.d.echeance": _("L'échéance ({annee}) est passée : {mesure}, objectif {objectif}.",
                           "De einddatum ({annee}) is verstreken: {mesure}, doelstelling {objectif}."),
    "statut.d.repere": _("{mesure}, contre {ligne} sur la ligne droite de {depart} à {annee}",
                         "{mesure}, tegenover {ligne} op de rechte lijn van {depart} naar {annee}"),
    "statut.d.avance": _("{repere} : {delta} d'avance.", "{repere}: {delta} voorsprong."),
    "statut.d.sur_ligne": _("{mesure} : sur la ligne droite de {depart} à {annee}.",
                            "{mesure}: op de rechte lijn van {depart} naar {annee}."),
    "statut.d.retard": _("{repere} : {delta} de retard.", "{repere}: {delta} achterstand."),

    # ---- étiquettes d'objectif, légende, statistiques, rythmes
    "obj.niveau_depart": _("Niveau de {depart} : {valeur}", "Niveau van {depart}: {valeur}"),
    "obj.en": _(" en {annee}", " in {annee}"),
    "obj.sans_echeance": _(" (sans échéance)", " (zonder einddatum)"),
    "obj.label": _("Objectif : {valeur}{quand}", "Doelstelling: {valeur}{quand}"),
    "key.dernier": _("Dernier chiffre", "Laatste cijfer"),
    "key.depart": _("Départ ({annee})", "Start ({annee})"),
    "key.objectif": _("Objectif", "Doelstelling"),
    "key.niveau_depart": _("Niveau de départ ({annee})", "Startniveau ({annee})"),
    "stats.depart": _("Départ ({annee})", "Start ({annee})"),
    "stats.reference": _("Référence ({annee})", "Referentie ({annee})"),
    "stats.dernier": _("Dernier chiffre ({annee})", "Laatste cijfer ({annee})"),
    "stats.reste": _("Reste à parcourir", "Nog af te leggen"),
    "stats.marge": _("Objectif · marge {delta}", "Doelstelling · marge {delta}"),
    "stats.atteint": _("atteint", "bereikt"),
    "stats.ecart_depart": _("Écart au niveau de départ", "Afwijking van het startniveau"),
    "stats.variation": _("Variation depuis {depart}", "Verandering sinds {depart}"),
    "pace.requis": _("Rythme requis à partir de {annee} : <strong>{rate}</strong> (moyenne linéaire jusqu'en {fin})",
                     "Vereist tempo vanaf {annee}: <strong>{rate}</strong> (lineair gemiddelde tot {fin})"),
    "pace.observe": _("Rythme observé depuis {depart} : <strong>{rate}</strong>",
                      "Waargenomen tempo sinds {depart}: <strong>{rate}</strong>"),
    "table.voir": _("Voir les données", "Gegevens bekijken"),
    "table.annee": _("Année", "Jaar"),
    "table.valeur": _("Valeur", "Waarde"),
    "table.remarque": _("Remarque", "Opmerking"),

    # ---- récapitulatif des statuts
    "resume.lead.one": _("{n} objectif chiffré comparé à une statistique officielle :",
                         "{n} cijfermatige doelstelling vergeleken met een officiële statistiek:"),
    "resume.lead.other": _("{n} objectifs chiffrés comparés à une statistique officielle :",
                           "{n} cijfermatige doelstellingen vergeleken met een officiële statistiek:"),
    "resume.note": _("Position du dernier chiffre par rapport à l'objectif, ou à une ligne droite entre 2024 et "
                     "l'échéance. C'est un repère calculé par ce site, pas un verdict ni une prévision : "
                     "<a href=\"#methode\">comment c'est calculé</a>.",
                     "Positie van het laatste cijfer ten opzichte van de doelstelling, of van een rechte lijn "
                     "tussen 2024 en de einddatum. Het is een door deze site berekend referentiepunt, geen oordeel "
                     "en geen voorspelling: <a href=\"#methode\">zo wordt het berekend</a>."),

    # ---- comparaison avec les voisins
    "cmp.titre": _("Et chez nos voisins ?", "En bij onze buren?"),
    "cmp.voir": _("Voir les données de comparaison", "Vergelijkingsgegevens bekijken"),
    "cmp.section_aria": _("Comparaison avec d'autres pays : {titre}", "Vergelijking met andere landen: {titre}"),
    "cmp.aria": _("Graphique en lignes : {titre} ({noms}). Les valeurs figurent dans le tableau « Voir les données de comparaison ».",
                  "Lijngrafiek: {titre} ({noms}). De waarden staan in de tabel “Vergelijkingsgegevens bekijken”."),
    "cmp.note_agrege": _("UE : l'Union européenne à 27 États membres, agrégat calculé par la source.",
                         "EU: de Europese Unie met 27 lidstaten, een door de bron berekend aggregaat."),
    "cmp.note_dates": _("Tous les pays n'ont pas publié leur dernier chiffre à la même date.",
                        "Niet alle landen hebben hun laatste cijfer op dezelfde datum gepubliceerd."),
    "cmp.origine_ok": _("Séries récupérées automatiquement à chaque mise à jour.",
                        "Reeksen die bij elke update automatisch worden opgehaald."),
    "cmp.origine_cache": _("Séries récupérées automatiquement ; pour {pays}, l'API n'a pas répondu à la dernière mise à jour : derniers chiffres valides conservés.",
                           "Automatisch opgehaalde reeksen; voor {pays} reageerde de API niet bij de laatste update: de laatste geldige cijfers zijn bewaard."),

    # ---- origine des données
    "orig.maj": _(", jeu de données mis à jour par {nom} le {date}", ", gegevensreeks bijgewerkt door {nom} op {date}"),
    "orig.quand": _(" le {date}", " op {date}"),
    "orig.api": _("récupéré automatiquement{maj}", "automatisch opgehaald{maj}"),
    "orig.cache": _("dernier jeu valide conservé (récupéré{quand}){maj} ; l'API n'a pas répondu à la dernière mise à jour",
                    "laatste geldige reeks bewaard (opgehaald{quand}){maj}; de API reageerde niet bij de laatste update"),
    "orig.seed": _("valeurs initiales relevées{quand}{maj} ; elles seront remplacées automatiquement dès la prochaine mise à jour",
                   "startwaarden genoteerd{quand}{maj}; ze worden bij de volgende update automatisch vervangen"),
    "chart.aria": _("Graphique en ligne : {titre}, de {debut} en {an0} à {fin} en {an1}.",
                    "Lijngrafiek: {titre}, van {debut} in {an0} naar {fin} in {an1}."),
    "chart.aria_suite": _(" Les valeurs figurent dans le tableau « Voir les données ».",
                          " De waarden staan in de tabel “Gegevens bekijken”."),
    "chart.ecart_objectif": _("Écart à l'objectif", "Afwijking van de doelstelling"),
    "chart.ecart_depart": _("Écart au niveau de départ", "Afwijking van het startniveau"),

    # ---- cartes et tuiles
    "card.objectif": _("Objectif de l'accord", "Doelstelling van het akkoord"),
    "card.contexte": _("Contexte", "Context"),
    "card.cite": _("« {citation} » ({page})", "<span lang=\"fr\">« {citation} »</span> (Franse versie, {page})"),
    "tile.contexte": _("Contexte : pas d'objectif chiffré", "Context: geen cijfermatige doelstelling"),
    "tile.niveau": _("Niveau de {depart} : {valeur} · écart {ecart}", "Niveau van {depart}: {valeur} · afwijking {ecart}"),
    "tile.goal": _("Objectif {valeur}{quand} · {reste}", "Doelstelling {valeur}{quand} · {reste}"),
    "tile.reste": _("reste {delta}", "nog {delta}"),
    "tile.atteint": _("atteint", "bereikt"),

    # ---- échéancier
    "state.constate": _("Constaté", "Vastgesteld"),
    "state.constate.sens": _("vérifié sur des sources citées", "gecontroleerd aan de hand van geciteerde bronnen"),
    "state.adopte": _("Adopté", "Goedgekeurd"),
    "state.adopte.sens": _("voté, pas encore appliqué", "gestemd, nog niet toegepast"),
    "state.en_cours": _("En cours", "Lopend"),
    "state.en_cours.sens": _("mise en œuvre commencée", "uitvoering begonnen"),
    "state.avenir": _("À venir", "Komend"),
    "state.avenir.sens": _("échéance pas encore atteinte", "einddatum nog niet bereikt"),
    "state.a_confirmer": _("À confirmer", "Te bevestigen"),
    "state.a_confirmer.sens": _("échéance passée, pas encore vérifiée", "einddatum verstreken, nog niet gecontroleerd"),
    "state.carte": _("Suivi par un graphique", "Gevolgd via een grafiek"),
    "state.carte.sens": _("voir les objectifs ci-dessus", "zie de doelstellingen hierboven"),
    "state.sans_date": _("Sans échéance", "Zonder einddatum"),
    "state.sans_date.sens": _("aucune date dans l'accord", "geen datum in het akkoord"),
    "tl.note_a_confirmer": _("L'échéance annoncée est passée. Nous n'avons pas encore pu confirmer si la mesure est en vigueur.",
                             "De aangekondigde einddatum is verstreken. We hebben nog niet kunnen bevestigen of de maatregel van kracht is."),
    "tl.echeance": _("Échéance annoncée", "Aangekondigde einddatum"),
    "tl.page": _("(accord, {page})", "(akkoord, Franse versie, {page})"),
    "tl.today": _("Aujourd'hui · {date}", "Vandaag · {date}"),
    "tl.sans_echeance": _("Sans échéance précisée", "Zonder vermelde einddatum"),
    "filters.aria": _("Filtrer par statut", "Filteren op status"),
    "filters.hint": _("Touchez un statut pour filtrer la liste ; touchez-le à nouveau pour tout réafficher.",
                      "Tik op een status om de lijst te filteren; tik er nog eens op om alles opnieuw te tonen."),
    "filters.msg_un": _(" engagement affiché", " verbintenis weergegeven"),
    "filters.msg_n": _(" engagements affichés", " verbintenissen weergegeven"),
    "filters.msg_tous": _("Tous les engagements sont affichés", "Alle verbintenissen worden weergegeven"),
    "mesures.resume": _("{total} engagements listés, statuts vérifiés le {date}.",
                        "{total} verbintenissen opgelijst, statussen gecontroleerd op {date}."),

    # ---- bandeau, pied de page, partage, chiffres clés
    "banner.aria": _("Contexte politique", "Politieke context"),
    "footer.outils": _("Autres outils gratuits : {outils}", "Andere gratis tools: {outils}"),
    "footer.editeur": _("Un outil gratuit de {editeur}{soutien}", "Een gratis tool van {editeur}{soutien}"),
    "footer.soutien": _("Soutenir le projet", "Het project steunen"),
    "footer.audience": _("Mesure d'audience anonyme, sans cookie (<a href=\"https://www.goatcounter.com\" rel=\"noopener\">GoatCounter</a>).",
                         "Anonieme bezoekersmeting, zonder cookies (<a href=\"https://www.goatcounter.com\" rel=\"noopener\">GoatCounter</a>)."),
    "social.description": _("{sous_titre} Indicateurs mis à jour automatiquement, sources et limites indiquées.",
                            "{sous_titre} Indicatoren die automatisch worden bijgewerkt, met bronnen en beperkingen."),
    "social.alt": _("{titre} : trois mini-graphiques (taux d'emploi, solde public, morts sur les routes) avec leur objectif en pointillés.",
                    "{titre}: drie minigrafieken (werkzaamheidsgraad, overheidssaldo, verkeersdoden) met hun doelstelling in stippellijn."),
    "social.locale": _("fr_BE", "nl_BE"),
    "hero.objectifs.one": _("objectif chiffré suivi", "gevolgde cijfermatige doelstelling"),
    "hero.objectifs.other": _("objectifs chiffrés suivis", "gevolgde cijfermatige doelstellingen"),
    "hero.engagements.one": _("engagement listé", "opgelijste verbintenis"),
    "hero.engagements.other": _("engagements listés", "opgelijste verbintenissen"),
    "hero.hebdo": _("1×/semaine", "1×/week"),
    "hero.maj": _("mise à jour automatique des données", "automatische update van de gegevens"),

    # ---- gabarit de la page (page.html)
    "page.brand_top": _("haut de page", "naar boven"),
    "page.nav_aria": _("Sections", "Secties"),
    "page.nav_objectifs": _("Objectifs", "Doelstellingen"),
    "page.nav_echeancier": _("Échéancier", "Tijdlijn"),
    "page.nav_methode": _("Méthode", "Methode"),
    "page.lang_aria": _("Langue", "Taal"),
    "page.kicker": _("Belgique · accord de coalition fédéral du 31 janvier 2025",
                     "België · federaal regeerakkoord van 31 januari 2025"),
    "page.neutral": _("Ce site ne juge pas l'action politique. Il met en regard des objectifs écrits dans l'accord et des statistiques officielles, avec leurs sources et leurs limites. Un écart n'est pas un verdict : voir <a href=\"#methode\">Méthode et limites</a>.",
                      "Deze site oordeelt niet over het politieke handelen. Hij zet de doelstellingen uit het akkoord naast officiële statistieken, met hun bronnen en beperkingen. Een afwijking is geen oordeel: zie <a href=\"#methode\">Methode en beperkingen</a>."),
    "page.maj": _("Dernière mise à jour du site : {date}", "Laatste update van de site: {date}"),
    "page.h_glance": _("En un coup d'œil", "In één oogopslag"),
    "page.h_objectifs": _("Les objectifs chiffrés, un par un", "De cijfermatige doelstellingen, één voor één"),
    "page.intro_objectifs": _("Ces engagements de l'accord peuvent être comparés à une série statistique publique. Chaque carte donne l'objectif, le point de départ, le dernier chiffre connu et le périmètre de la comparaison. La dette publique, sans objectif chiffré dans l'accord, figure en dernier pour le contexte.",
                              "Deze verbintenissen uit het akkoord kunnen worden vergeleken met een openbare statistische reeks. Elke kaart geeft de doelstelling, het vertrekpunt, het laatst bekende cijfer en de afbakening van de vergelijking. De overheidsschuld, waarvoor het akkoord geen cijfermatige doelstelling bevat, staat ter context helemaal onderaan."),
    "page.h_echeancier": _("Échéancier des engagements", "Tijdlijn van de verbintenissen"),
    "page.intro_echeancier": _("Contrairement aux objectifs ci-dessus, ces engagements ne se suivent pas avec une statistique : ce sont des décisions datées, vérifiées une par une sur des sources citées. Le repère « Aujourd'hui » sépare les échéances passées de celles à venir.",
                               "In tegenstelling tot de doelstellingen hierboven laten deze verbintenissen zich niet met een statistiek volgen: het zijn beslissingen met een datum, één voor één gecontroleerd aan de hand van geciteerde bronnen. De markering “Vandaag” scheidt de verstreken einddata van de komende."),
    "page.h_methode": _("Méthode et limites", "Methode en beperkingen"),

    # ---- méthode
    "methode.depart": _("<strong>Point de départ.</strong> 2024 est la dernière année complète avant la législature, qui a débuté début 2025.",
                        "<strong>Vertrekpunt.</strong> 2024 is het laatste volledige jaar vóór de regeerperiode, die begin 2025 van start ging."),
    "methode.pastilles": _("<strong>Pastilles « atteint », « dans les temps », « en retard ».</strong> Elles sont recalculées par ce site à chaque mise à jour, avec une règle mécanique. « Atteint » : le dernier chiffre est au niveau de l'objectif ou au-delà. Sinon, on trace une ligne droite entre la valeur de 2024 et l'objectif à son échéance : « dans les temps » si le dernier chiffre est du bon côté de cette ligne, « en retard » s'il ne l'est pas (ou si l'échéance est passée). « Pas encore mesurable » : aucun chiffre postérieur à 2024 n'est publié. Pour les recettes, l'accord fixe un plafond (le niveau de 2024) : « respecté » ou « dépassé ». Cette ligne droite n'est ni une trajectoire officielle ni une prévision : l'effet d'une réforme est rarement linéaire, et un seul chiffre annuel peut être révisé. La couleur n'est jamais seule : chaque pastille porte une icône et un mot.",
                           "<strong>Labels ‘bereikt’, ‘op schema’, ‘achter op schema’.</strong> Ze worden bij elke update door deze site herberekend, volgens een mechanische regel. ‘Bereikt’: het laatste cijfer ligt op het niveau van de doelstelling of erboven. Zo niet, dan trekken we een rechte lijn tussen de waarde van 2024 en de doelstelling op haar einddatum: ‘op schema’ als het laatste cijfer aan de goede kant van die lijn ligt, ‘achter op schema’ als dat niet zo is (of als de einddatum verstreken is). ‘Nog niet meetbaar’: er is geen cijfer na 2024 gepubliceerd. Voor de ontvangsten legt het akkoord een plafond vast (het niveau van 2024): ‘nageleefd’ of ‘overschreden’. Die rechte lijn is geen officieel traject en geen voorspelling: het effect van een hervorming is zelden lineair en een enkel jaarcijfer kan nog worden herzien. De kleur staat nooit alleen: elk label heeft een icoon en een woord."),
    "methode.rythmes": _("<strong>Rythmes requis.</strong> Ce sont des moyennes linéaires calculées par ce site, pas une trajectoire officielle ni une prévision.",
                         "<strong>Vereiste tempo’s.</strong> Het zijn lineaire gemiddelden die deze site berekent, geen officieel traject en geen voorspelling. ‘ppt’ staat voor procentpunt."),
    "methode.verdict": _("<strong>Un écart n'est pas un verdict.</strong> Ces indicateurs dépendent de la conjoncture, des entités fédérées et de décisions antérieures. Le site ne désigne pas de responsable et ne prédit pas si un objectif sera atteint.",
                         "<strong>Een afwijking is geen oordeel.</strong> Deze indicatoren hangen af van de conjunctuur, van de deelstaten en van eerdere beslissingen. De site wijst geen verantwoordelijke aan en voorspelt niet of een doelstelling gehaald zal worden."),
    "methode.voisins": _("<strong>Comparaison avec les voisins.</strong> Sous chaque carte, un second graphique met la Belgique en regard de la France, des Pays-Bas, de l'Allemagne et de l'Union européenne (UE à 27, un agrégat calculé par la source), avec le même indicateur et la même source. L'objectif de l'accord ne figure que sur le graphique belge. Les pays n'ont ni les mêmes institutions ni le même périmètre public, et ne publient pas tous leur dernier chiffre à la même date : une différence de niveau n'indique ni une réussite ni un échec. Pour les routes, la comparaison se fait en décès pour 100 000 habitants, alors que l'objectif belge porte sur le nombre de décès. Si l'API ne répond pas pour un pays, le dernier jeu valide est conservé ; à défaut, le pays est absent du graphique.",
                         "<strong>Vergelijking met de buren.</strong> Onder elke kaart zet een tweede grafiek België naast Frankrijk, Nederland, Duitsland en de Europese Unie (EU-27, een door de bron berekend aggregaat), met dezelfde indicator en dezelfde bron. De doelstelling van het akkoord staat alleen op de Belgische grafiek. De landen hebben niet dezelfde instellingen of hetzelfde overheidsbereik en publiceren hun laatste cijfer niet allemaal op dezelfde datum: een verschil in niveau wijst niet op succes of mislukking. Voor de verkeersdoden gebeurt de vergelijking in doden per 100.000 inwoners, terwijl de Belgische doelstelling over het aantal doden gaat. Reageert de API voor een land niet, dan blijft de laatste geldige reeks bewaard; anders ontbreekt het land in de grafiek."),
    "methode.perimetres": _("<strong>Périmètres.</strong> Quand l'indicateur ne recouvre pas exactement l'objectif (solde public, recettes, investissements, défense), la carte le dit.",
                            "<strong>Afbakening.</strong> Wanneer de indicator niet exact overeenkomt met de doelstelling (overheidssaldo, ontvangsten, investeringen, defensie), zegt de kaart dat."),
    "methode.choix": _("<strong>Choix de lecture.</strong> Quand l'accord ne précise pas une année de référence ou un agrégat, la carte indique le choix retenu et son effet.",
                       "<strong>Leeskeuzes.</strong> Wanneer het akkoord geen referentiejaar of aggregaat vermeldt, geeft de kaart de gemaakte keuze en het effect ervan aan."),
    "methode.maj": _("<strong>Mise à jour.</strong> Les séries (Belgique et pays de comparaison) sont récupérées chaque semaine sur l'API d'Eurostat et, pour les dépenses de défense, sur celle de la Banque mondiale. Si une API ne répond pas, le dernier jeu valide est conservé et son origine est indiquée sous chaque graphique.",
                     "<strong>Updates.</strong> De reeksen (België en de vergelijkingslanden) worden elke week opgehaald via de API van Eurostat en, voor de defensie-uitgaven, via die van de Wereldbank. Reageert een API niet, dan blijft de laatste geldige reeks bewaard en wordt de herkomst onder elke grafiek vermeld."),
    "methode.echeancier": _("<strong>Échéancier.</strong> Chaque statut est vérifié à la main sur des sources citées, à la date indiquée. « Constaté » : la mesure est en vigueur. « Adopté » : votée, pas encore appliquée. « En cours » : mise en œuvre commencée. « À confirmer » : l'échéance annoncée est passée et le contrôle n'a pas encore été fait. Aucune mesure n'est déclarée réalisée sans source.",
                            "<strong>Tijdlijn.</strong> Elke status wordt op de vermelde datum met de hand gecontroleerd aan de hand van geciteerde bronnen. ‘Vastgesteld’: de maatregel is van kracht. ‘Goedgekeurd’: gestemd, nog niet toegepast. ‘Lopend’: de uitvoering is begonnen. ‘Te bevestigen’: de aangekondigde einddatum is verstreken en de controle is nog niet gebeurd. Geen enkele maatregel wordt zonder bron als uitgevoerd bestempeld."),
    "methode.texte": _("<strong>Ce site suit un texte, pas un gouvernement.</strong> Les statistiques se mettent à jour seules. La liste des objectifs et des mesures est tenue à la main à partir de l'accord de coalition du 31 janvier 2025 : elle reste valable quel que soit l'avenir du gouvernement, et un nouvel accord demanderait un nouveau travail de lecture.",
                       "<strong>Deze site volgt een tekst, geen regering.</strong> De statistieken worden vanzelf bijgewerkt. De lijst met doelstellingen en maatregelen wordt met de hand bijgehouden op basis van het regeerakkoord van 31 januari 2025: ze blijft geldig, wat er ook met de regering gebeurt, en een nieuw akkoord zou nieuw leeswerk vergen."),
    "methode.non_suivi": _("<strong>Ce qui n'est pas suivi.</strong> Les engagements sans statistique officielle gratuite et exploitable (par exemple le rail belge, confidentiel chez Eurostat) apparaissent dans l'échéancier, sans courbe.",
                           "<strong>Wat niet wordt gevolgd.</strong> Verbintenissen zonder gratis en bruikbare officiële statistiek (bijvoorbeeld het Belgische spoor, vertrouwelijk bij Eurostat) staan wel in de tijdlijn, maar zonder curve."),
    "methode.langue": _("",
                        "<strong>Taal van de bronnen.</strong> Het regeerakkoord wordt geciteerd uit de Franse versie van de tekst en de paginanummers verwijzen naar die versie. Veel geciteerde persbronnen zijn Franstalig."),
    "methode.accord": _("<strong>Texte de l'accord :</strong> <a href=\"{page}\" rel=\"noopener\">page officielle</a> · <a href=\"{pdf}\" rel=\"noopener\">PDF utilisé pour les citations</a> (numéros de page imprimés du document).",
                        "<strong>Tekst van het akkoord:</strong> <a href=\"{page}\" rel=\"noopener\">officiële pagina (Frans)</a> · <a href=\"{pdf}\" rel=\"noopener\">pdf gebruikt voor de citaten</a> (Franse versie; paginanummers zoals gedrukt in het document)."),
    "methode.donnees": _("<strong>Données :</strong> Eurostat et Banque mondiale (d'après SIPRI pour la défense), réutilisation libre avec mention de la source.",
                         "<strong>Gegevens:</strong> Eurostat en de Wereldbank (volgens SIPRI voor defensie), vrij te hergebruiken mits bronvermelding."),
}
