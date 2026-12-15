"""Comptage des passages d'une liste de valeurs dans un texte.

Règles (les mêmes pour le générateur du corpus et pour le score) :
- les espaces, sauts de ligne et espaces insécables sont ramenés à une seule espace ;
- la recherche respecte les majuscules et les accents (chaque forme est listée) ;
- une valeur est cherchée comme un « mot entier » (pas de lettre ou chiffre collé) ;
- la valeur la plus longue passe en premier et « consomme » le texte : dans
  « Saint-Martin-d'Hères », c'est la commune qui est comptée, pas « Martin ».
"""

import re
import unicodedata

ESPACES = re.compile(r"[\s  ]+")


def normaliser(texte: str) -> str:
    return ESPACES.sub(" ", texte).strip()


def _motif(valeur: str) -> re.Pattern:
    return re.compile(r"(?<!\w)" + re.escape(normaliser(valeur)) + r"(?!\w)")


def compter(texte: str, valeurs: list[str]) -> tuple[dict[str, int], list[bool]]:
    """Compte chaque valeur (la plus longue d'abord, sans chevauchement).

    Renvoie le nombre de passages par valeur et, pour chaque caractère du texte
    normalisé, s'il fait partie d'un passage trouvé.
    """
    texte = normaliser(texte)
    pris = [False] * len(texte)
    comptes = {}
    for valeur in sorted(set(valeurs), key=lambda v: (-len(normaliser(v)), v)):
        n = 0
        for trouve in _motif(valeur).finditer(texte):
            debut, fin = trouve.span()
            if any(pris[debut:fin]):
                continue
            pris[debut:fin] = [True] * (fin - debut)
            n += 1
        comptes[valeur] = n
    return comptes, pris


def sans_accents(texte: str) -> str:
    """Minuscules sans accents, en gardant la même longueur que le texte."""
    return "".join(unicodedata.normalize("NFD", c)[0] for c in texte).lower()


def mots_non_couverts(texte: str, pris: list[bool], mots: list[str]) -> list[str]:
    """Passages d'un mot sensible (nom, prénom) qui ne sont couverts par aucune valeur listée.

    Sert à vérifier qu'aucune variante d'un nom n'a été oubliée dans la liste.
    """
    texte = normaliser(texte)
    simple = sans_accents(texte)
    oublis = []
    for mot in mots:
        for trouve in re.finditer(r"(?<!\w)" + re.escape(mot) + r"(?!\w)", simple):
            debut, fin = trouve.span()
            if not all(pris[debut:fin]):
                oublis.append(texte[max(0, debut - 30):fin + 30])
    return oublis


# ---------------------------------------------------------------------------
# Comptage tolérant (score et contrôle anti-fuite)
# ---------------------------------------------------------------------------
# Une fuite doit être vue même si sa forme a changé : majuscules et accents ne comptent
# pas (« MARTIN », « Martin », « martin » sont la même fuite), et pour les numéros les
# espaces, points et tirets non plus (« FR76 9999… » = « FR769999… »).
# Mot entier : ni lettre, ni chiffre, ni trait d'union collé. « Martin » n'est donc
# compté ni dans « Martinique » ni dans « Saint-Martin ».

TYPES_NUMEROS = {"IBAN", "NIR", "TEL", "SIRET", "CONTRAT", "NUM_FISCAL"}
SEPARATEURS_NUMEROS = re.compile(r"[\s  .\-]+")
AVANT, APRES = r"(?<![\w-])", r"(?![\w-])"


def plier(texte: str) -> str:
    """Texte normalisé, en minuscules et sans accents (même longueur que normaliser(texte))."""
    return sans_accents(normaliser(texte))


def minuscules(texte: str) -> str:
    """Texte normalisé, en minuscules, accents gardés (même longueur que normaliser(texte))."""
    return "".join(c.lower() if len(c.lower()) == 1 else c for c in normaliser(texte))


# Mode de comparaison d'une forme :
#   "plie"    : sans majuscules ni accents (le cas normal) ;
#   "accents" : sans majuscules, accents gardés, quand deux formes ne diffèrent que
#               par un accent et qu'une seule est à masquer (« Rose » / « rosé ») ;
#   "numero"  : sans majuscules ni séparateurs (espaces, points, tirets).
def cle_souple(valeur: str, mode: str) -> str:
    """Deux formes de même clé (et même mode) sont la même donnée pour le comptage tolérant."""
    if mode == "accents":
        return minuscules(valeur)
    cle = plier(valeur)
    if mode == "numero":
        cle = SEPARATEURS_NUMEROS.sub("", cle)
    return cle


def motif_souple(cle: str, mode: str) -> re.Pattern:
    if mode == "numero":
        corps = r"[\s.\-]*".join(re.escape(c) for c in cle)
    else:
        corps = re.escape(cle)
    return re.compile(AVANT + corps + APRES)


def compter_souple(texte: str, cles: dict[tuple[str, str], object]) -> dict[tuple[str, str], list[int]]:
    """Positions (dans normaliser(texte)) de chaque clé (cle, mode).

    La clé la plus longue passe en premier et consomme le texte, comme dans compter().
    """
    versions = {"plie": plier(texte), "numero": plier(texte), "accents": minuscules(texte)}
    pris = [False] * len(versions["plie"])
    positions = {}
    for cle, mode in sorted(cles, key=lambda c: (-len(c[0]), c)):
        trouves = []
        for trouve in motif_souple(cle, mode).finditer(versions[mode]):
            debut, fin = trouve.span()
            if any(pris[debut:fin]):
                continue
            pris[debut:fin] = [True] * (fin - debut)
            trouves.append(debut)
        positions[(cle, mode)] = trouves
    return positions
