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
