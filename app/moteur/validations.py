"""Clés de contrôle des numéros : NIR, IBAN, SIREN et SIRET.

Une clé juste prouve qu'un numéro est bien formé ; une clé fausse ne suffit pas à
l'ignorer (faute de frappe, numéro recopié) : c'est le détecteur qui décide, en
regardant sa forme et le mot qui le précède (voir reconnaisseurs.py).
"""

import re

# Longueur de l'IBAN par pays (registre SWIFT des IBAN).
LONGUEURS_IBAN = {
    "AD": 24, "AE": 23, "AT": 20, "BE": 16, "BG": 22, "BR": 29, "CH": 21, "CY": 28,
    "CZ": 24, "DE": 22, "DK": 18, "EE": 20, "ES": 24, "FI": 18, "FO": 18, "FR": 27,
    "GB": 22, "GI": 23, "GL": 18, "GR": 27, "HR": 21, "HU": 28, "IE": 22, "IL": 23,
    "IS": 26, "IT": 27, "LB": 28, "LI": 21, "LT": 20, "LU": 20, "LV": 21, "MC": 27,
    "MT": 31, "MU": 30, "NL": 18, "NO": 15, "PL": 28, "PT": 25, "QA": 29, "RO": 24,
    "SA": 24, "SE": 24, "SI": 19, "SK": 24, "SM": 27, "TN": 24, "TR": 26, "VA": 22,
}


def chiffres(texte: str) -> str:
    """Garde les chiffres et les lettres (2A, 2B de la Corse), sans les séparateurs."""
    return re.sub(r"[^0-9A-Za-z]", "", texte).upper()


def cle_nir_valide(nir: str) -> bool:
    """NIR (n° de sécurité sociale) : 13 caractères + clé = 97 - (numéro modulo 97).

    Corse : 2A vaut 19 et 2B vaut 18 pour le calcul.
    """
    n = chiffres(nir)
    if len(n) != 15:
        return False
    corps, cle = n[:13], n[13:]
    corps = corps.replace("2A", "19").replace("2B", "18")
    if not (corps.isdigit() and cle.isdigit()):
        return False
    return 97 - int(corps) % 97 == int(cle)


def cle_iban_valide(iban: str) -> bool:
    """IBAN : on déplace les 4 premiers caractères à la fin, chaque lettre devient un
    nombre (A = 10 ... Z = 35), et le tout modulo 97 doit valoir 1."""
    n = chiffres(iban)
    if len(n) != LONGUEURS_IBAN.get(n[:2], -1):
        return False
    nombre = "".join(str(int(c, 36)) for c in n[4:] + n[:4])
    return int(nombre) % 97 == 1


def luhn_valide(numero: str) -> bool:
    """Algorithme de Luhn (SIREN, SIRET) : un chiffre sur deux doublé en partant de la droite."""
    n = chiffres(numero)
    if not n.isdigit():
        return False
    total = 0
    for i, c in enumerate(reversed(n)):
        d = int(c)
        if i % 2:
            d = d * 2 - 9 if d > 4 else d * 2
        total += d
    return total % 10 == 0


def cle_siren_siret_valide(numero: str) -> bool:
    """SIREN (9 chiffres) ou SIRET (14) : Luhn. Exception : les SIRET de La Poste
    (SIREN 356 000 000) suivent une autre règle, la somme des chiffres multiple de 5."""
    n = chiffres(numero)
    if len(n) == 14 and n.startswith("356000000"):
        return sum(map(int, n)) % 5 == 0
    return luhn_valide(n)


# Lettres d'un n° de compte RIB : A et J valent 1, B, K et S valent 2, etc.
_LETTRES_RIB = {c: str(i % 9 + 1) for i, c in enumerate("ABCDEFGHIJKLMNOPQRSTUVWXYZ")}
_LETTRES_RIB.update({c: str("STUVWXYZ".index(c) + 2) for c in "STUVWXYZ"})


def cle_rib_valide(banque: str, guichet: str, compte: str, cle: str) -> bool:
    """RIB français : clé = 97 - ((89 × banque + 15 × guichet + 3 × compte) modulo 97)."""
    compte = "".join(_LETTRES_RIB.get(c, c) for c in compte.upper())
    if not (banque + guichet + compte + cle).isdigit():
        return False
    return 97 - (89 * int(banque) + 15 * int(guichet) + 3 * int(compte)) % 97 == int(cle)


def isin_valide(code: str) -> bool:
    """Code ISIN (fonds, actions) : 2 lettres de pays, 9 caractères, 1 chiffre de contrôle.
    Chaque lettre devient un nombre (A = 10 ... Z = 35), puis Luhn sur l'ensemble."""
    code = code.upper()
    if not re.fullmatch(r"[A-Z]{2}[A-Z0-9]{9}\d", code):
        return False
    return luhn_valide("".join(str(int(c, 36)) for c in code))
