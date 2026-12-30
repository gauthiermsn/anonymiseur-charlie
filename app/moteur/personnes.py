"""Noms de personnes : spaCy + règles, puis rôles (sous-étape 3.2).

Principe : dans le doute, on montre au CGP ; on n'écarte jamais un nom en silence.

1. spaCy propose des personnes (étiquette PER). On retire la civilité du début (« Madame »,
   « M. », « veuve » restent visibles) et on sépare « Durand et Roche » en deux noms.
2. Filtres, pour limiter les faux positifs (fonds, assureurs, villes) :
   - un sigle connu (listes/sigles.txt : AMF, ORIAS, SCPI...) n'est jamais un nom ;
   - un nom qui contient un mot du vocabulaire financier (listes/vocabulaire_financier.txt)
     ou qui suit un mot comme « fonds », « SICAV », « assureur »
     (listes/mots_avant_produit.txt), un nom qui commence par Saint-/Sainte-, ou qui
     contient un chiffre, sort « à vérifier », décoché, avec la raison ;
   - précédé d'une civilité, un nom est toujours masqué.
3. Règles et spaCy trouvent parfois des morceaux différents d'un même nom : quand deux
   noms se chevauchent, on garde l'ensemble (le plus long), sans la civilité.
4. Un nom qui chevauche un autre type (adresse, e-mail...) : l'autre type gagne sur sa
   partie, le reste du nom reste masqué.
5. Rôles : CLIENT, CONJOINT, ENFANT ou PERSONNE (voir `attribuer_roles`).
"""

import re
from pathlib import Path

from app.moteur.reconnaisseurs import (ARTICLES, CIVILITE, ESPACE, MOTS_COURANTS,
                                       PARTICULES_NOM, TITRES_FONCTION, VEUVE, Trouvaille, plier)

DOSSIER_LISTES = Path(__file__).parent / "listes"
TYPES_PERSONNES = ("PERSONNE", "CLIENT", "CONJOINT", "ENFANT")


def lire_liste(nom: str) -> set[str]:
    """Une liste modifiable : un mot par ligne, « # » pour les commentaires."""
    lignes = (DOSSIER_LISTES / nom).read_text(encoding="utf-8").splitlines()
    return {plier(ligne.split("#", 1)[0].strip()) for ligne in lignes} - {""}


SIGLES = lire_liste("sigles.txt")
VOCABULAIRE_FINANCIER = lire_liste("vocabulaire_financier.txt")
MOTS_AVANT_PRODUIT = lire_liste("mots_avant_produit.txt")
MOTS_NON_NOMS = lire_liste("mots_non_noms.txt")
MOT_SUIVANT = re.compile(rf"{ESPACE}+([^\W\d_][\w'’\-]*)")
PRODUIT_AVANT = re.compile(
    r"(?<![\w])(" + "|".join(re.escape(m) for m in sorted(MOTS_AVANT_PRODUIT, key=len,
                                                          reverse=True)) + r")[\s:«\"]*$")

DEBUT_CIVILITE = re.compile(rf"(?:{CIVILITE}|{VEUVE}|et|ou|&)(?:{ESPACE}+|$)")
CIVILITE_AVANT = re.compile(rf"(?<![\w.])(?:{CIVILITE}|{VEUVE}){ESPACE}+$")
# Entre deux noms : « et », virgule, barre ou tabulation de tableau, tiret entouré d'espaces.
SEPARATEURS = re.compile(rf"{ESPACE}+(?:et|ou|&){ESPACE}+|{ESPACE}*[,;/|+\t\n]{ESPACE}*"
                         rf"|{ESPACE}+[-–—]{ESPACE}+")
BORDS = " \u00a0\u202f\t\n,;:()[]\"«»'’-–—+*•|"
SAINT = re.compile(r"(?i:saint|sainte|st|ste)-")


# ---------------------------------------------------------------------------
# Candidats de spaCy
# ---------------------------------------------------------------------------

def spans_spacy(nlp, texte: str) -> list[tuple[int, int]]:
    """Positions des personnes trouvées par spaCy (seul l'étage « ner » est lancé)."""
    if not texte.strip():
        return []
    with nlp.select_pipes(enable=["ner"]):
        doc = nlp(texte)
    return [(e.start_char, e.end_char) for e in doc.ents if e.label_ == "PER"]


def _morceaux(texte: str, debut: int, fin: int):
    """« Durand et Roche », « Paul, Marie » : un morceau par nom."""
    position = debut
    for s in SEPARATEURS.finditer(texte, debut, fin):
        yield position, s.start()
        position = s.end()
    yield position, fin


def filtrer_candidats(texte: str, spans: list[tuple[int, int]]) -> list[Trouvaille]:
    """Transforme les propositions de spaCy en Trouvailles (cochées ou non, avec raison)."""
    resultats = []
    for debut_span, fin_span in spans:
        # Une civilité devant le groupe vaut pour chaque nom (« Mmes Durand et Roche »).
        _fin_precedente = debut_span
        civilite = bool(DEBUT_CIVILITE.match(texte, debut_span, fin_span)
                        or CIVILITE_AVANT.search(texte, max(0, debut_span - 30), debut_span))
        for d, f in _morceaux(texte, debut_span, fin_span):
            # Elle ne passe pas un retour à la ligne, une barre de tableau ou un tiret.
            if d > debut_span and not re.fullmatch(rf"{ESPACE}*(?:,|et|ou|&){ESPACE}*",
                                                   texte[_fin_precedente:d]):
                civilite = False
            t = _candidat(texte, d, f, civilite)
            _fin_precedente = f
            if t:
                resultats.append(t)
    return resultats


def _candidat(texte: str, d: int, f: int, civilite: bool = False) -> Trouvaille | None:
    # Civilité au début : elle reste visible (« Madame [CLIENT_1] »).
    while (c := DEBUT_CIVILITE.match(texte, d, f)) and c.end() > d:
        civilite, d = True, c.end()
    while d < f and texte[d] in BORDS:
        d += 1
    while f > d and (texte[f - 1] in BORDS or (texte[f - 1] == "." and
                                               not re.search(r"\b\w\.$", texte[d:f]))):
        f -= 1
    mots = texte[d:f].split()
    # Mots avec chiffres en bordure (« 54 ans » d'une cellule voisine) : retirés ; s'il ne
    # reste que des minuscules, ce n'était pas un nom.
    if any(ch.isdigit() for ch in texte[d:f]):
        while mots and any(ch.isdigit() for ch in mots[0]):
            d = texte.index(mots[0], d) + len(mots[0])
            mots = mots[1:]
        while mots and any(ch.isdigit() for ch in mots[-1]):
            f = texte.rindex(mots[-1], d, f)
            mots = mots[:-1]
        while d < f and texte[d] in BORDS:
            d += 1
        while f > d and texte[f - 1] in BORDS:
            f -= 1
        if not any(ch.isupper() for ch in texte[d:f]):
            return None
    # Mots en minuscules au début (« veuve », « fils ») : ils ne font pas partie du nom,
    # si un mot à majuscule suit.
    while mots and mots[0][0].islower() and plier(mots[0]) not in PARTICULES_NOM \
            and any(m[0].isupper() for m in mots[1:]):
        if plier(mots[0]) in ARTICLES | TITRES_FONCTION:
            return None  # « le Directeur » : un titre n'est pas un nom
        d = texte.index(mots[0], d) + len(mots[0])
        while d < f and texte[d] in BORDS:
            d += 1
        mots = mots[1:]
    # Particules seules à la fin : retirées.
    while mots and plier(mots[-1]) in PARTICULES_NOM:
        f = texte.rindex(mots[-1], d, f)
        while f > d and texte[f - 1] in BORDS:
            f -= 1
        mots = mots[:-1]
    if not mots or not re.search(r"[^\W\d_]{2,}", texte[d:f]):
        return None
    if any(plier(m.strip(".")) in TITRES_FONCTION for m in mots):
        return None  # « Monsieur le Directeur », « Madame la Présidente »
    valeur = texte[d:f]
    # Un sigle connu (AMF, ORIAS, SCPI) n'est jamais un nom ; écarté sans bruit.
    if all(plier(m.strip(".")) in SIGLES for m in mots):
        return None
    civilite = civilite or bool(CIVILITE_AVANT.search(texte, max(0, d - 30), d))

    raison, coche = "", True
    mots_plies = set(re.split(r"[\s\-'’]+", plier(valeur)))
    financier = sorted(mots_plies & VOCABULAIRE_FINANCIER)
    # Le mot qui suit compte aussi : « Horizon » dans « Horizon Patrimoine Conseil ».
    suivant = MOT_SUIVANT.match(texte, f)
    suivi_financier = suivant and plier(suivant.group(1)) in VOCABULAIRE_FINANCIER
    produit = PRODUIT_AVANT.search(plier(texte[max(0, d - 30):d]))
    if not civilite:
        if any(ch.isdigit() for ch in valeur):
            raison, coche = "contient un chiffre", False
        elif SAINT.match(valeur):
            raison, coche = "nom de lieu (Saint-…)", False
        elif financier:
            raison, coche = f"vocabulaire financier (« {financier[0]} »)", False
        elif suivi_financier:
            raison, coche = f"suivi de « {plier(suivant.group(1))} »", False
        elif produit:
            raison, coche = f"après « {produit.group(1)} »", False
        elif len(mots) == 1 and plier(valeur) in MOTS_NON_NOMS:
            raison, coche = "mot courant des documents (rôle, document)", False
        elif not any(ch.isupper() for ch in valeur):
            # Notes prises vite (« rdv avec camille martin ») : masqué, mais à vérifier.
            if all(plier(m) in MOTS_COURANTS for m in mots):
                return None
            raison = "nom sans majuscule"
        elif len(mots) == 1:
            raison = "nom seul trouvé par spaCy"
    score = 0.75 if not raison else (0.5 if coche else 0.3)
    return Trouvaille("PERSONNE", d, f, valeur, score, raison, coche)


# ---------------------------------------------------------------------------
# Fusion avec les règles et avec les autres types
# ---------------------------------------------------------------------------

def fusionner_personnes(texte: str, personnes: list[Trouvaille]) -> list[Trouvaille]:
    """Deux noms qui se chevauchent n'en font qu'un : on garde l'ensemble.

    Il est coché si l'un des deux l'est ; « à vérifier » seulement si aucune source
    cochée n'est sûre."""
    groupes: list[list[Trouvaille]] = []
    for t in sorted(personnes, key=lambda t: (t.debut, -t.fin)):
        if groupes and t.debut < max(g.fin for g in groupes[-1]):
            groupes[-1].append(t)
        else:
            groupes.append([t])
    resultats = []
    for g in groupes:
        debut, fin = min(t.debut for t in g), max(t.fin for t in g)
        coches = [t for t in g if t.coche]
        sources = coches or g
        raison = "" if any(not t.a_verifier for t in sources) else sources[0].a_verifier
        resultats.append(Trouvaille(g[0].type, debut, fin, texte[debut:fin],
                                    max(t.score for t in g), raison, bool(coches)))
    return resultats


def couper(texte: str, personne: Trouvaille, autres: list[Trouvaille]) -> list[Trouvaille]:
    """Retire du nom les parties prises par un autre type ; le reste du nom est gardé."""
    morceaux = [(personne.debut, personne.fin)]
    for a in autres:
        suite = []
        for d, f in morceaux:
            if a.fin <= d or a.debut >= f:
                suite.append((d, f))
                continue
            if a.debut > d:
                suite.append((d, a.debut))
            if a.fin < f:
                suite.append((a.fin, f))
        morceaux = suite
    resultats = []
    for d, f in morceaux:
        while d < f and (texte[d] in BORDS or texte[d].isdigit()):
            d += 1
        while f > d and (texte[f - 1] in BORDS or texte[f - 1].isdigit()):
            f -= 1
        if re.search(r"[^\W\d_]{2,}", texte[d:f]):
            resultats.append(Trouvaille(personne.type, d, f, texte[d:f], personne.score,
                                        personne.a_verifier, personne.coche))
    return resultats


def assembler(texte: str, trouvailles: list[Trouvaille],
              spans_personnes: list[tuple[int, int]] = ()) -> list[Trouvaille]:
    """Combine les résultats des règles et les personnes de spaCy."""
    from app.moteur.reconnaisseurs import garder_les_plus_surs

    personnes = [t for t in trouvailles if t.type in TYPES_PERSONNES]
    autres = garder_les_plus_surs([t for t in trouvailles if t.type not in TYPES_PERSONNES])
    # Les parties prises par un autre type sont retirées avant les contrôles :
    # « Camille Martin 14 rue des Lilas » donne un nom et une adresse.
    spans = [(t.debut, t.fin) for d, f in spans_personnes
             for t in couper(texte, Trouvaille("PERSONNE", d, f, "", 0), autres)]
    personnes += filtrer_candidats(texte, spans)
    noms = [m for p in fusionner_personnes(texte, personnes) for m in couper(texte, p, autres)]
    return sorted(autres + noms, key=lambda t: t.debut)


# ---------------------------------------------------------------------------
# Rôles
# ---------------------------------------------------------------------------

CONJOINT = re.compile(r"(?<![\w])(?:mariee?s?\s+(?:a|avec)|epoux|epouse|conjointe?|"
                      r"pacsee?\s+avec|concubine?|compagnon|compagne|partenaire|son mari|"
                      r"sa femme)(?![\w])")
ENFANT = re.compile(r"(?<![\w])(?:fils|filles?|enfants?|petite?s?-(?:fils|filles?|enfants?)|"
                    r"beaux?-fils|belles?-filles?)(?![\w])")
CLIENT = re.compile(r"(?<![\w])(?:clients?|clientes?|souscripteurs?|souscriptrices?|"
                    r"adherente?s?|investisseurs?)(?![\w])")
PAS_CLIENT = re.compile(r"conseill|cabinet|redige|interlocut|signataire|notaire|expert|"
                        r"comptable|avocat|gerant|charge de")
FIN_DE_PHRASE = re.compile(r".*[.!?\n]", re.S)


def attribuer_roles(zones: list[tuple[str, list[Trouvaille]]]) -> None:
    """Donne un rôle à chaque nom, dans l'ordre du document (les types sont modifiés).

    - après « marié(e) à », « époux », « épouse », « conjoint »... : CONJOINT ;
    - après « fils », « fille », « enfant(s) »... : ENFANT ;
    - après « client(e) », ou première personne citée (hors conseiller, cabinet...) : CLIENT ;
    - les autres : PERSONNE.
    Un même nom garde le même rôle dans tout le document. Le rôle est modifiable à
    l'écran 2 ; le score ne pénalise pas un mauvais rôle."""
    roles, client_vu = {}, False
    for texte, trouvailles in zones:
        for t in trouvailles:
            if t.type not in TYPES_PERSONNES:
                continue
            cle = plier(t.valeur)
            if cle in roles:
                t.type = roles[cle]
                continue
            avant = plier(texte[max(0, t.debut - 60):t.debut])
            avant = FIN_DE_PHRASE.sub("", avant)  # même phrase seulement
            if CONJOINT.search(avant):
                role = "CONJOINT"
            elif ENFANT.search(avant):
                role = "ENFANT"
            elif PAS_CLIENT.search(avant):
                role = "PERSONNE"
            elif CLIENT.search(avant) or not client_vu:
                role = "CLIENT"
            else:
                role = "PERSONNE"
            client_vu = client_vu or role == "CLIENT"
            roles[cle] = t.type = role
