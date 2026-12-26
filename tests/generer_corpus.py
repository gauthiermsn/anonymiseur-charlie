"""Fabrique le corpus de test fictif (tests/corpus/) et la vérité terrain (.json).

Lancer depuis la racine du projet :  .venv\\Scripts\\python -m tests.generer_corpus

Toutes les personnes, adresses et numéros sont inventés :
- IBAN, NIR et SIRET ont des clés de contrôle valides, mais des codes banque fictifs (9999x) ;
- les téléphones sont dans les plages réservées à la fiction par l'ARCEP
  (01 99 00 xx xx et 06 39 98 xx xx) ;
- les e-mails sont en @example.com.

Chaque document a son .json : la liste exacte des données à masquer (avec le nombre
de passages, compté dans le texte extrait du fichier), la liste « ne_pas_masquer »
et la liste « indifferent ».
"""

import io
import json
import sys
from datetime import datetime
from pathlib import Path

import pymupdf as fitz
import openpyxl
from docx import Document
from docx.shared import Pt

from tests.extraction import extraire_texte
from tests.passages import compter, mots_non_couverts, normaliser

DOSSIER_CORPUS = Path(__file__).parent / "corpus"
MENTION_FICTIF = "Document fictif - corpus de test"


# ---------------------------------------------------------------------------
# Numéros fictifs avec clés de contrôle valides
# ---------------------------------------------------------------------------

def iban_fr(banque: str, guichet: str, compte: str) -> str:
    """IBAN français : clé RIB puis clé IBAN (modulo 97)."""
    cle_rib = 97 - ((89 * int(banque) + 15 * int(guichet) + 3 * int(compte)) % 97)
    bban = f"{banque}{guichet}{compte}{cle_rib:02d}"
    cle_iban = 98 - int(bban + "152700") % 97  # F=15, R=27
    return f"FR{cle_iban:02d}{bban}"


def iban_valide(iban: str) -> bool:
    iban = iban.replace(" ", "")
    tourne = iban[4:] + iban[:4]
    chiffres = "".join(str(int(c, 36)) for c in tourne)
    return int(chiffres) % 97 == 1


def par_quatre(iban: str) -> str:
    return " ".join(iban[i:i + 4] for i in range(0, len(iban), 4))


def nir(base13: str) -> str:
    """NIR : 13 chiffres + clé = 97 - (nombre modulo 97)."""
    return base13 + f"{97 - int(base13) % 97:02d}"


def nir_espaces(n: str, sep: str = " ") -> str:
    morceaux = (n[0], n[1:3], n[3:5], n[5:7], n[7:10], n[10:13], n[13:15])
    return sep.join(morceaux)


def luhn_valide(chiffres: str) -> bool:
    total = 0
    for i, c in enumerate(reversed(chiffres)):
        d = int(c) * (2 if i % 2 else 1)
        total += d - 9 if d > 9 else d
    return total % 10 == 0


def avec_cle_luhn(debut: str) -> str:
    for cle in "0123456789":
        if luhn_valide(debut + cle):
            return debut + cle
    raise ValueError(debut)


def siren(base8: str) -> str:
    return avec_cle_luhn(base8)


def siret(siren9: str, nic4: str) -> str:
    return avec_cle_luhn(siren9 + nic4)


def siren_espaces(s: str) -> str:
    return f"{s[0:3]} {s[3:6]} {s[6:9]}"


def siret_espaces(s: str) -> str:
    return f"{siren_espaces(s[:9])} {s[9:]}"


# ---------------------------------------------------------------------------
# Registre des valeurs connues d'un dossier
# ---------------------------------------------------------------------------

class Registre:
    """Toutes les formes écrites des données d'un dossier.

    a_masquer : forme exacte -> (type, personne, entite)
      - personne : à qui appartient la donnée (P1, P2...) ou la famille (F1...) ;
      - entite : les formes qui ont la même entité doivent recevoir le même code.
    ne_pas_masquer : formes qui doivent rester visibles.
    indifferent : formes que l'outil peut masquer ou non sans pénalité
      (code postal + ville juste après une adresse).
    mots_sensibles : noms et prénoms (minuscules, sans accents) dont chaque passage
      doit être couvert par une forme listée : le générateur s'arrête sinon.
    difficiles : forme -> explication, pour les cas difficiles (faute de frappe...).
    """

    def __init__(self, nom: str):
        self.nom = nom
        self.a_masquer: dict[str, tuple[str, str, str]] = {}
        self.ne_pas_masquer: set[str] = set()
        self.indifferent: set[str] = set()
        self.mots_sensibles: set[str] = set()
        self.difficiles: dict[str, str] = {}

    def masquer(self, type_: str, personne: str, entite: str, *formes: str, difficile: str = ""):
        for forme in formes:
            ancien = self.a_masquer.get(forme)
            if ancien and ancien != (type_, personne, entite):
                raise ValueError(f"{self.nom} : « {forme} » déjà enregistrée autrement")
            self.a_masquer[forme] = (type_, personne, entite)
            if difficile:
                self.difficiles[forme] = difficile

    def personne(self, type_: str, pid: str, *formes: str, difficile: str = ""):
        self.masquer(type_, pid, pid, *formes, difficile=difficile)

    def garder(self, *formes: str):
        self.ne_pas_masquer.update(formes)

    def tolerer(self, *formes: str):
        self.indifferent.update(formes)

    def sensibles(self, *mots: str):
        self.mots_sensibles.update(mots)

    def fusion(self, nom: str, *autres: "Registre", exclure: tuple[str, ...] = ()) -> "Registre":
        r = Registre(nom)
        for source in (self, *autres):
            for forme, info in source.a_masquer.items():
                if forme not in exclure:
                    r.masquer(*info, forme)
            r.ne_pas_masquer |= source.ne_pas_masquer
            r.indifferent |= source.indifferent
            r.mots_sensibles |= source.mots_sensibles
            r.difficiles |= {f: d for f, d in source.difficiles.items() if f not in exclure}
        return r


# --- Commun à tous les dossiers : le cabinet (fictif) et le vocabulaire métier ---

CABINET = "Horizon Patrimoine Conseil"
CONSEILLER = "Julien Marchand"
ADRESSE_CABINET = "25 avenue Victor-Hugo"
TEL_CABINET = "01 99 00 10 20"
MAIL_CABINET = "contact.horizon@example.com"
ORIAS_CABINET = "99 000 123"
SIREN_CABINET = siren("90012345")
SIRET_CABINET = siret(SIREN_CABINET, "0001")

COMMUN = Registre("commun")
COMMUN.garder(
    CABINET, CABINET.upper(), CONSEILLER, "Julien MARCHAND", "M. Marchand", "Julien",
    ADRESSE_CABINET, "69002 Lyon", TEL_CABINET, MAIL_CABINET, ORIAS_CABINET,
    siren_espaces(SIREN_CABINET), siret_espaces(SIRET_CABINET), "RCS Lyon",
    "ORIAS", "AMF", "Autorité des marchés financiers", "ACPR", "CNCGP",
    "Generali", "AXA", "Swiss Life", "Spirica", "Suravenir", "Cardif",
    "Carmignac Patrimoine", "Comgest Monde", "SCPI Primopierre",
    "Lyon", "Bordeaux", "Nantes", "Toulouse", "Lille", "Villeurbanne",
    "Saint-Émilion", "Chamonix", "Rennes", "Brest",
)


# ---------------------------------------------------------------------------
# Dossier A : couple Martin (Lyon)
# ---------------------------------------------------------------------------

A = Registre("A - Martin")
A.personne("CLIENT", "P1", "Camille MARTIN", "Camille Martin", "MARTIN Camille", "Madame Martin",
           "Mme Martin", "mme martin", "Camille", "camille", "camille martin", "Dupont")
A.personne("CONJOINT", "P2", "Laurent MARTIN", "Laurent Martin", "MARTIN Laurent",
           "Monsieur Martin", "M. Martin", "Laurent", "laurent")
A.personne("CLIENT", "F1", "M. et Mme Martin", "M. et Mme MARTIN", "MARTIN", "Martin")
A.personne("ENFANT", "P3", "Léa Martin", "Léa", "léa")
A.personne("ENFANT", "P4", "Hugo Martin", "Hugo", "hugo")
A.masquer("EMAIL", "P1", "P1-EMAIL", "camille.martin@example.com")
A.masquer("EMAIL", "P2", "P2-EMAIL", "l.martin@example.com")
A.masquer("TEL", "P1", "P1-TEL", "06 39 98 12 34", "06.39.98.12.34", "+33 6 39 98 12 34")
A.masquer("TEL", "P2", "P2-TEL", "06 39 98 56 78", "+33 6 39 98 56 78", "0639985678")
A.masquer("TEL", "F1", "F1-TEL", "01 99 00 34 56")
A.masquer("ADRESSE", "F1", "F1-ADR", "Résidence Les Tilleuls - Bât. B", "12 rue des Lilas",
          "12 RUE DES LILAS")
A.tolerer("69003 Lyon", "69003 LYON", "69003")
IBAN_A = iban_fr("99990", "00123", "45678901234")
A.masquer("IBAN", "F1", "F1-IBAN", par_quatre(IBAN_A), IBAN_A)
NIR_P1 = nir("2720369266045")
NIR_P2 = nir("1700975112008")
A.masquer("NIR", "P1", "P1-NIR", nir_espaces(NIR_P1), nir_espaces(NIR_P1, "."))
A.masquer("NIR", "P2", "P2-NIR", NIR_P2)
A.masquer("DATE_NAISSANCE", "P1", "P1-DN", "14 mars 1972", "14/03/1972")
A.masquer("DATE_NAISSANCE", "P2", "P2-DN", "2 septembre 1970", "02/09/1970")
A.masquer("CONTRAT", "P1", "P1-AV", "AV-2019-004521")
A.masquer("CONTRAT", "P2", "P2-PER", "PER-2023-117830")
A.masquer("CONTRAT", "F1", "F1-CT", "CT 0045 2217 88")
A.masquer("NUM_FISCAL", "P1", "P1-FISC", "31 23 456 789 012")
A.masquer("NUM_FISCAL", "P2", "P2-FISC", "21 98 765 432 109")
A.masquer("NUM_FISCAL", "F1", "F1-AVIS", "26 69 A123456 78")
A.personne("CLIENT", "P1", "Martn", difficile="faute de frappe pour « Martin » : une recherche exacte ne la trouve pas")
A.masquer("ENTREPRISE", "F1", "F1-SCI", "SCI Martin Famille")
SIREN_SCI = siren("79345612")
A.masquer("SIRET", "F1", "F1-SIREN-SCI", siren_espaces(SIREN_SCI))
A.garder("Saint-Martin-d'Hères", "Martinique", "54 ans", "56 ans", "22 ans", "18 ans",
         "12 novembre 2026", "10 décembre 2026", "120 000 €", "520 000 €", "250 000 €",
         "98 450 €", "pharmacienne")
A.sensibles("martin", "martn", "camille", "laurent", "dupont", "lea", "hugo")


# ---------------------------------------------------------------------------
# Dossier B : couple de La Tour (Bordeaux)
# ---------------------------------------------------------------------------

B = Registre("B - de La Tour")
B.personne("CLIENT", "P5", "Jean-Pierre de La Tour", "Jean Pierre DE LA TOUR", "J.-P. de La Tour",
           "M. de La Tour", "Monsieur de La Tour", "Jean-Pierre", "jp.delatour")
B.personne("CONJOINT", "P6", "Hélène de La Tour", "Mme de La Tour", "Madame de La Tour",
           "Hélène", "HELENE", "DE LA TOUR HELENE", "Blanc")
B.personne("CLIENT", "F2", "M. et Mme de La Tour", "de La Tour", "DE LA TOUR")
B.personne("ENFANT", "P7", "Rose de La Tour", "Rose")
B.personne("ENFANT", "P11", "Arnaud de La Tour", "Arnaud")
B.masquer("EMAIL", "P5", "P5-EMAIL", "jp.delatour@example.com")
B.masquer("EMAIL", "P6", "P6-EMAIL", "helene.delatour@example.com")
B.masquer("TEL", "P5", "P5-TEL", "+33 (0)6 39 98 23 45", "06 39 98 23 45")
B.masquer("TEL", "P6", "P6-TEL", "06 39 98 23 46")
B.masquer("ADRESSE", "F2", "F2-ADR", "14 allée des Platanes")
B.tolerer("33000 Bordeaux", "33000 BORDEAUX", "33000")
IBAN_B = iban_fr("99991", "00456", "12345678901")
B.masquer("IBAN", "P5", "P5-IBAN", par_quatre(IBAN_B))
NIR_P5 = nir("1580633063112")
B.masquer("NIR", "P5", "P5-NIR", nir_espaces(NIR_P5))
B.masquer("DATE_NAISSANCE", "P5", "P5-DN", "21 juin 1958", "21/06/1958")
B.masquer("DATE_NAISSANCE", "P6", "P6-DN", "3 octobre 1961", "03/10/1961")
B.masquer("CONTRAT", "P5", "P5-AV", "0012 7745 213")
B.masquer("CONTRAT", "P6", "P6-AV", "CA-88 0142 557")
B.garder("Mont-Blanc", "mandat en blanc", "vin blanc", "rosé", "le tour de la question",
         "68 ans", "65 ans", "35 ans", "32 ans", "18 novembre 2026", "850 000 €",
         "1 200 000 €", "410 000 €")
B.sensibles("tour", "jean", "pierre", "helene", "blanc", "rose", "arnaud", "delatour")


# ---------------------------------------------------------------------------
# Dossier C : Sophie Petit, dirigeante, et Marc Lebon (Nantes)
# ---------------------------------------------------------------------------

C = Registre("C - Petit")
C.personne("CLIENT", "P8", "Sophie PETIT", "Sophie Petit", "Mme Petit", "Madame Petit",
           "PETIT", "Sophie")
C.personne("CONJOINT", "P9", "Marc Lebon", "Marc LEBON", "M. Lebon", "LEBON", "Marc")
C.personne("ENFANT", "P12", "Jules Lebon-Petit", "Jules LEBON-PETIT", "Jules")
C.masquer("ENTREPRISE", "P8", "P8-SOC", "SAS Petit Créations", "Petit Créations")
C.masquer("ENTREPRISE", "P9", "P9-SOC", "Holding Lebon")
SIREN_SOC = siren("81234567")
SIRET_SOC = siret(SIREN_SOC, "0002")
SIRET_HOLDING = siret(siren("85298765"), "0001")
C.masquer("SIRET", "P8", "P8-SIRET", siret_espaces(SIRET_SOC), SIRET_SOC)
C.masquer("SIRET", "P8", "P8-SIRET2", siret_espaces(SIRET_HOLDING))
C.masquer("EMAIL", "P8", "P8-EMAIL", "sophie.petit@example.com")
C.masquer("EMAIL", "P8", "P8-EMAIL2", "s.petit@example.com")
C.masquer("EMAIL", "P9", "P9-EMAIL", "marc.lebon@example.com")
C.masquer("TEL", "P8", "P8-TEL", "06 39 98 34 56", "+33 6 39 98 34 56")
C.masquer("TEL", "P8", "P8-TEL2", "01 99 00 56 78")
C.masquer("TEL", "P9", "P9-TEL", "+33 6 39 98 34 57")
C.masquer("ADRESSE", "P8", "P8-ADR", "5 impasse des Mouettes")
C.tolerer("44000 Nantes", "44000")
IBAN_C = iban_fr("99992", "00789", "23456789012")
IBAN_C_SOC = iban_fr("99992", "00789", "98765432109")
C.masquer("IBAN", "P8", "P8-IBAN", par_quatre(IBAN_C))
C.masquer("IBAN", "P8", "P8-IBAN-SOC", par_quatre(IBAN_C_SOC))
NIR_P8 = nir("2810244109033")
C.masquer("NIR", "P8", "P8-NIR", nir_espaces(NIR_P8), NIR_P8)
C.masquer("DATE_NAISSANCE", "P8", "P8-DN", "9 février 1981", "09/02/1981")
C.masquer("DATE_NAISSANCE", "P9", "P9-DN", "17/05/1979")
C.masquer("CONTRAT", "P8", "P8-PER", "PER-IND-77812")
C.masquer("CONTRAT", "P8", "P8-AV", "SP-2021-889034")
C.garder("Petit rappel", "petit capital", "Petit à petit", "bon de capitalisation",
         "SL Holding", "45 ans", "47 ans", "8 ans", "85 000 €", "300 000 €", "150 000 €")
C.sensibles("petit", "sophie", "lebon", "marc", "jules")


# ---------------------------------------------------------------------------
# Dossier D : Bernard Rose, veuf (Toulouse)
# ---------------------------------------------------------------------------

D = Registre("D - Rose")
D.personne("CLIENT", "P10", "Bernard ROSE", "Bernard Rose", "M. Rose", "Monsieur Rose",
           "M. ROSE", "ROSE", "Bernard")
D.personne("CONJOINT", "P13", "Monique Rose")
D.personne("ENFANT", "P14", "Claire Fabre", "Mme Fabre", "Claire", "Rose")
D.personne("ENFANT", "P15", "Thomas Rose", "Thomas")
D.personne("PERSONNE", "P16", "Maître Isabelle Girard", "Me Girard")
D.personne("PERSONNE", "P17", "Lucas Fabre", "Lucas")
D.masquer("EMAIL", "P10", "P10-EMAIL", "bernard.rose@example.com")
D.masquer("TEL", "P10", "P10-TEL", "01 99 00 23 45", "01.99.00.23.45")
D.masquer("TEL", "P14", "P14-TEL", "06 39 98 45 67")
D.masquer("TEL", "P16", "P16-TEL", "01 99 00 67 89")
D.masquer("ADRESSE", "P10", "P10-ADR", "27 chemin des Vignes")
D.tolerer("31500 Toulouse", "31500 TOULOUSE", "31500")
IBAN_D = iban_fr("99993", "00321", "56789012345")
D.masquer("IBAN", "P10", "P10-IBAN", par_quatre(IBAN_D))
NIR_P10 = nir("1471131555078")
D.masquer("NIR", "P10", "P10-NIR", nir_espaces(NIR_P10))
D.masquer("DATE_NAISSANCE", "P10", "P10-DN", "30 novembre 1947", "30/11/1947")
D.masquer("CONTRAT", "P10", "P10-AV", "4455-0098-12")
D.garder("la Ville rose", "petit-fils", "79 ans", "52 ans", "49 ans", "19 ans",
         "180 000 €", "26/11/2026")
D.sensibles("rose", "bernard", "monique", "claire", "fabre", "thomas", "girard", "isabelle", "lucas")

# ---------------------------------------------------------------------------
# Dossier E : couple Lefèvre (Rennes) : accents et numéros de contrat
# ---------------------------------------------------------------------------

E = Registre("E - Lefèvre")
E.personne("CLIENT", "P18", "Nathalie Lefèvre", "Mme Nathalie Lefèvre", "Madame Lefevre",
           "Mme LEFÈVRE Nathalie", "LEFEVRE NATHALIE", "Nathalie")
E.personne("CONJOINT", "P19", "Olivier LEFEVRE", "Olivier Lefèvre", "M. Lefèvre", "Olivier")
E.personne("CLIENT", "F5", "M. et Mme LEFÈVRE", "LEFÈVRE", "LEFEVRE", "Lefevre", "Lefèvre")
E.personne("ENFANT", "P20", "Inès Lefèvre", "INES LEFEVRE", "Inès")
E.masquer("ENTREPRISE", "P19", "P19-SOC", "SARL Lefèvre Menuiserie", "SARL LEFEVRE MENUISERIE")
SIRET_E = siret(siren("49876543"), "0018")
E.masquer("SIRET", "P19", "P19-SIRET", siret_espaces(SIRET_E))
E.masquer("EMAIL", "P18", "P18-EMAIL", "nathalie.lefevre@example.com")
E.masquer("TEL", "P18", "P18-TEL", "06 39 98 67 89", "+33 6 39 98 67 89")
E.masquer("ADRESSE", "F5", "F5-ADR", "9 rue de la Monnaie", "9 RUE DE LA MONNAIE")
E.tolerer("35000 Rennes", "35000 RENNES", "35000")
IBAN_E = iban_fr("99994", "00654", "34567890123")
E.masquer("IBAN", "F5", "F5-IBAN", par_quatre(IBAN_E))
E.masquer("DATE_NAISSANCE", "P18", "P18-DN", "3 mars 1968", "03/03/1968")
E.masquer("DATE_NAISSANCE", "P19", "P19-DN", "21/11/1966")
E.masquer("CONTRAT", "P18", "P18-AV", "2019 445 871 06", "201944587106")
E.masquer("CONTRAT", "P19", "P19-AV", "GV-55 018 472")
E.masquer("CONTRAT", "P18", "P18-PER", "PER 7781 2290")
E.masquer("CONTRAT", "P19", "P19-CT", "00045 87120 33")
E.masquer("CONTRAT", "P18", "P18-PEA", "00045 87121 34")
E.masquer("CONTRAT", "F5", "F5-CPT", "77001 00078 901")
E.garder("58 ans", "60 ans", "25 ans", "2 décembre 2026", "15 janvier 2027", "64 000 €",
         "48 000 €", "30/11/2026")
E.sensibles("lefevre", "nathalie", "olivier", "ines")

# Export CRM : plusieurs dossiers dans un même fichier. « Rose » n'a pas le même
# sens dans B (prénom) et D (nom) : la forme est exclue, et absente du fichier.
X = A.fusion("X - Export CRM", B, C, D, exclure=("Rose",))


# ---------------------------------------------------------------------------
# Contenu des documents
# ---------------------------------------------------------------------------
# Blocs : ("h1", t) ("h2", t) ("p", t) ("runs", [(texte, gras)]) ("lignes", [..])
#         ("liste", [..]) ("table", [[..], ..])

def doc_a01():
    return dict(
        nom="A01_compte_rendu_martin.docx", registre=A,
        description="Compte rendu de rendez-vous (Word) du couple Martin.",
        pieges=["nom coupé en plusieurs « runs » Word", "nom dans un tableau", "nom en majuscules",
                "nom seul (« Martin », « MARTIN »)", "couple « M. et Mme »", "« née Dupont »",
                "enfants du couple", "nom dans l'en-tête et le pied de page",
                "nom dans l'auteur du fichier (métadonnées)", "téléphone en +33",
                "IBAN avec espaces", "« Saint-Martin-d'Hères » et « Martinique » à garder",
                "« avenue Victor-Hugo » (cabinet) à garder alors que Hugo est un enfant",
                "société au nom du client (« SCI Martin Famille »)"],
        entete=f"{CABINET.upper()} - Dossier M. et Mme MARTIN - Confidentiel",
        pied=f"Compte rendu de rendez-vous - Camille MARTIN - {MENTION_FICTIF}",
        meta=dict(author="Laurent Martin", title="Compte rendu - M. et Mme MARTIN",
                  subject="Bilan patrimonial", last_modified_by=CONSEILLER),
        blocs=[
            ("h1", "Compte rendu de rendez-vous"),
            ("p", f"Date du rendez-vous : 12 novembre 2026, au cabinet {CABINET} "
                  f"({ADRESSE_CABINET}, 69002 Lyon)."),
            ("p", f"Participants : Madame Camille MARTIN, Monsieur Laurent MARTIN et {CONSEILLER}, "
                  "conseiller en gestion de patrimoine."),
            ("h2", "1. Situation familiale"),
            ("runs", [("Madame ", False), ("Camille MAR", True), ("TIN", True),
                      (", née Dupont le 14 mars 1972 à Villeurbanne (54 ans), est pharmacienne. "
                       "Son époux, Laurent Martin, né le 2 septembre 1970 (56 ans), est ingénieur.", False)]),
            ("p", "M. et Mme Martin sont mariés sous le régime de la communauté réduite aux acquêts. "
                  "Ils ont deux enfants : Léa (22 ans), étudiante, et Hugo (18 ans), lycéen."),
            ("table", [["Membre", "Lien", "Âge", "Situation"],
                       ["Camille MARTIN", "Cliente", "54 ans", "Pharmacienne"],
                       ["Laurent MARTIN", "Époux", "56 ans", "Ingénieur"],
                       ["Léa Martin", "Fille", "22 ans", "Étudiante"],
                       ["Hugo Martin", "Fils", "18 ans", "Lycéen"]]),
            ("h2", "2. Coordonnées"),
            ("p", "Adresse : Résidence Les Tilleuls - Bât. B, 12 rue des Lilas, 69003 Lyon."),
            ("p", "Téléphone de Madame Martin : 06 39 98 12 34 ; de Monsieur Martin : "
                  "+33 6 39 98 56 78 ; domicile : 01 99 00 34 56."),
            ("p", "E-mails : camille.martin@example.com et l.martin@example.com."),
            ("h2", "3. Patrimoine"),
            ("p", "Résidence principale à Lyon estimée à 520 000 €, sans crédit en cours. "
                  "Un appartement locatif à Saint-Martin-d'Hères, détenu par la SCI Martin Famille "
                  f"(SIREN {siren_espaces(SIREN_SCI)}), estimé à 180 000 €, rapporte 7 800 € de "
                  "loyers par an."),
            ("p", "Placements : assurance vie Generali (contrat n° AV-2019-004521) pour 120 000 €, "
                  "investie sur le fonds euros et sur Carmignac Patrimoine ; PER de Laurent ouvert "
                  "chez Swiss Life (n° PER-2023-117830) pour 35 000 € ; compte-titres "
                  "n° CT 0045 2217 88 pour 42 000 €."),
            ("p", f"Compte joint : IBAN {par_quatre(IBAN_A)}."),
            ("h2", "4. Objectifs"),
            ("p", "Le couple souhaite préparer la retraite de Laurent, aider Léa à acheter son premier "
                  "logement et financer les études de Hugo. Un projet de résidence secondaire en "
                  "Martinique est envisagé à horizon 5 ans, pour un budget d'environ 250 000 €."),
            ("p", "Profil de risque : équilibré. Horizon de placement : 10 ans et plus."),
            ("h2", "5. Prochaines étapes"),
            ("p", f"{CONSEILLER} adressera à M. et Mme MARTIN une lettre de mission et un rapport "
                  "d'adéquation. Prochain rendez-vous fixé au 10 décembre 2026."),
        ],
    )


def doc_a02():
    return dict(
        nom="A02_lettre_mission_martin.docx", registre=A,
        description="Lettre de mission (Word) du couple Martin.",
        pieges=["adresse sur plusieurs lignes", "dates de naissance au format jj/mm/aaaa",
                "noms dans le tableau des signatures", "nom dans le pied de page et le titre du fichier",
                "en-tête du cabinet (ORIAS, adresse) à garder", "SIREN du cabinet à garder"],
        entete=f"{CABINET} - {ADRESSE_CABINET}, 69002 Lyon - ORIAS n° {ORIAS_CABINET}",
        pied=f"Lettre de mission - M. et Mme MARTIN - Paraphe : ____ - {MENTION_FICTIF}",
        meta=dict(author=CONSEILLER, title="Lettre de mission MARTIN", subject="Lettre de mission"),
        blocs=[
            ("lignes", ["Monsieur et Madame MARTIN", "Résidence Les Tilleuls - Bât. B",
                        "12 rue des Lilas", "69003 LYON"]),
            ("p", "Lyon, le 13 novembre 2026"),
            ("p", "Objet : lettre de mission de conseil en investissements financiers"),
            ("p", "Madame, Monsieur,"),
            ("p", "Suite à notre rendez-vous du 12 novembre 2026, nous avons le plaisir de vous adresser "
                  "la présente lettre de mission. Elle est établie entre :"),
            ("liste", [f"le cabinet {CABINET}, SAS au capital de 10 000 €, SIREN "
                       f"{siren_espaces(SIREN_CABINET)}, RCS Lyon, conseiller en investissements "
                       "financiers adhérent de la CNCGP, association agréée par l'Autorité des marchés "
                       f"financiers (AMF), immatriculé à l'ORIAS sous le n° {ORIAS_CABINET}, représenté "
                       f"par {CONSEILLER} ;",
                       "Madame Camille MARTIN, née le 14/03/1972, et Monsieur Laurent MARTIN, né le "
                       "02/09/1970, demeurant ensemble 12 rue des Lilas, 69003 Lyon, ci-après "
                       "« les clients »."]),
            ("h2", "Article 1 - Objet de la mission"),
            ("p", "Le cabinet réalise un bilan patrimonial, prépare la retraite de M. Martin et étudie "
                  "la transmission d'une partie du patrimoine aux enfants, Léa et Hugo."),
            ("h2", "Article 2 - Rémunération"),
            ("p", "Honoraires forfaitaires de 1 800 € TTC, payables à la remise du rapport. Le cabinet "
                  "peut aussi percevoir des rétrocessions des assureurs partenaires (Generali, "
                  "Swiss Life), détaillées dans le document d'entrée en relation."),
            ("h2", "Article 3 - Données personnelles"),
            ("p", "Les données des clients sont utilisées uniquement pour cette mission. Ils peuvent "
                  f"exercer leurs droits en écrivant à {MAIL_CABINET}."),
            ("h2", "Signatures"),
            ("table", [["Le conseiller", "Les clients"],
                       [CONSEILLER, "Camille MARTIN / Laurent MARTIN"]]),
        ],
    )


def doc_a03():
    return dict(
        nom="A03_der_martin.pdf", registre=A,
        description="Document d'entrée en relation (PDF texte) remis au couple Martin.",
        pieges=["beaucoup de mentions réglementaires à garder (ORIAS, AMF, ACPR, CNCGP, assureurs)",
                "nom du client dans le pied de page de chaque page", "nom dans les métadonnées PDF",
                "téléphone et e-mail du cabinet à garder"],
        entete=f"{CABINET} - Document d'entrée en relation",
        pied=f"DER remis à M. et Mme MARTIN - {MENTION_FICTIF}",
        meta=dict(author=CONSEILLER, title="DER - Horizon Patrimoine Conseil - MARTIN"),
        blocs=[
            ("h1", "Document d'entrée en relation"),
            ("p", "Remis le 12 novembre 2026 à Madame Camille MARTIN et Monsieur Laurent MARTIN."),
            ("h2", "Le cabinet"),
            ("p", f"{CABINET}, SAS au capital de 10 000 €, {ADRESSE_CABINET}, 69002 Lyon. "
                  f"SIRET {siret_espaces(SIRET_CABINET)}, RCS Lyon. Téléphone : {TEL_CABINET}. "
                  f"E-mail : {MAIL_CABINET}."),
            ("p", f"Conseiller : {CONSEILLER}."),
            ("h2", "Statuts réglementaires"),
            ("liste", [f"Conseiller en investissements financiers (CIF), adhérent de la CNCGP, "
                       "association agréée par l'Autorité des marchés financiers (AMF).",
                       f"Courtier en assurance (catégorie B), immatriculé à l'ORIAS sous le n° "
                       f"{ORIAS_CABINET}, sous le contrôle de l'ACPR.",
                       "Intermédiaire en opérations de banque et en services de paiement (IOBSP)."]),
            ("h2", "Partenaires"),
            ("p", "Le cabinet travaille notamment avec Generali, AXA, Swiss Life, Spirica, Suravenir "
                  "et Cardif. Aucun partenaire ne détient de participation dans le cabinet."),
            ("h2", "Rémunération"),
            ("p", "Le conseil est facturé en honoraires. Le cabinet peut aussi percevoir une partie des "
                  "frais versés aux assureurs. Le détail est communiqué avant toute souscription."),
            ("h2", "Réclamations"),
            ("p", f"Toute réclamation peut être adressée à {MAIL_CABINET}. Une réponse est apportée "
                  "sous deux mois. À défaut, le client peut saisir le médiateur de l'AMF ou celui "
                  "de la CNCGP."),
            ("h2", "Accusé de réception"),
            ("table", [["Client", "Date", "Signature"],
                       ["Camille MARTIN", "12/11/2026", ""],
                       ["Laurent MARTIN", "12/11/2026", ""]]),
        ],
    )


def doc_a04():
    return dict(
        nom="A04_rapport_adequation_martin.pdf", registre=A,
        description="Rapport d'adéquation (PDF texte) pour Camille Martin.",
        pieges=["noms de fonds et d'assureurs à garder", "téléphone avec des points",
                "âges, montants et pourcentages à garder", "nom dans l'en-tête de chaque page",
                "nom dans les métadonnées PDF (auteur)", "« Saint-Martin-d'Hères » à garder"],
        entete="Rapport d'adéquation - Camille MARTIN",
        pied=f"{CABINET} - ORIAS n° {ORIAS_CABINET} - {MENTION_FICTIF}",
        meta=dict(author="Camille Martin", title="Rapport d'adéquation - MARTIN Camille"),
        blocs=[
            ("h1", "Rapport d'adéquation"),
            ("p", "Fait à Lyon, le 20 novembre 2026, pour Mme Martin (née le 14/03/1972)."),
            ("p", "Contact : camille.martin@example.com - 06.39.98.12.34."),
            ("h2", "Votre situation"),
            ("p", "Madame Martin, 54 ans, pharmacienne, mariée, deux enfants. Patrimoine net estimé "
                  "à 870 000 €, dont 520 000 € de résidence principale et un appartement locatif "
                  "à Saint-Martin-d'Hères."),
            ("p", "Profil de risque : équilibré. Horizon : 10 ans et plus. Objectif : compléter la "
                  "retraite et aider les enfants."),
            ("h2", "Nos recommandations"),
            ("p", "Versement de 30 000 € sur le contrat Generali n° AV-2019-004521, réparti comme suit :"),
            ("table", [["Support", "Part", "Montant"],
                       ["Fonds euros Generali", "40 %", "12 000 €"],
                       ["Carmignac Patrimoine", "30 %", "9 000 €"],
                       ["Comgest Monde", "30 %", "9 000 €"]]),
            ("p", "Acquisition de parts de SCPI Primopierre pour 20 000 €, en direct."),
            ("h2", "Pourquoi ces conseils vous correspondent"),
            ("p", "Ces supports respectent le profil équilibré de Camille Martin. Le fonds euros "
                  "garantit le capital ; Carmignac Patrimoine et Comgest Monde apportent la "
                  "diversification. La SCPI complète les revenus à la retraite."),
            ("p", f"Conseiller : {CONSEILLER}."),
        ],
    )


def doc_a05():
    return dict(
        nom="A05_avis_imposition_martin_scanne.pdf", registre=A, scanne=True,
        description="Avis d'imposition FICTIF, scanné (PDF image, sans texte) : nécessite l'OCR.",
        pieges=["PDF scanné : aucun texte, il faut l'OCR", "noms inversés en majuscules (« MARTIN Camille »)",
                "adresse en majuscules", "numéros fiscaux et référence de l'avis",
                "montants à garder"],
        entete=None, pied=None, meta={},
        blocs=[
            ("p", "DOCUMENT FICTIF - CORPUS DE TEST - SANS AUCUNE VALEUR"),
            ("h1", "AVIS D'IMPÔT 2026 SUR LES REVENUS DE L'ANNÉE 2025 (modèle fictif)"),
            ("lignes", ["M. et Mme MARTIN", "Résidence Les Tilleuls - Bât. B", "12 RUE DES LILAS",
                        "69003 LYON"]),
            ("table", [["Déclarant 1", "MARTIN Camille", "N° fiscal : 31 23 456 789 012"],
                       ["Déclarant 2", "MARTIN Laurent", "N° fiscal : 21 98 765 432 109"]]),
            ("p", "Référence de l'avis : 26 69 A123456 78"),
            ("table", [["Revenus et impôt", "Montant"],
                       ["Salaires déclarant 1", "62 000 €"],
                       ["Salaires déclarant 2", "58 000 €"],
                       ["Revenus fonciers nets", "4 200 €"],
                       ["Revenu fiscal de référence", "98 450 €"],
                       ["Nombre de parts", "3"],
                       ["Impôt sur le revenu net", "9 870 €"]]),
            ("p", "Date de mise en recouvrement : 31/07/2026. Ce document est un exemple fictif créé "
                  "pour tester un logiciel."),
        ],
    )


def doc_a06():
    return dict(
        nom="A06_notes_rdv_martin.txt", registre=A,
        description="Notes brutes prises pendant le rendez-vous (texte), sans mise en forme.",
        pieges=["tout en minuscules (« camille martin », « mme martin », « léa »)",
                "téléphones avec points et sans espaces", "NIR avec des points", "NIR collé",
                "IBAN sans espaces", "faute de frappe dans le nom (« Mme Martn »)"],
        entete=None, pied=None, meta={},
        blocs=[
            ("lignes", [
                "notes rdv 12/11 - camille martin + laurent",
                "",
                "tel camille 06.39.98.12.34 / laurent 0639985678",
                "mail perso camille.martin@example.com",
                f"NIR camille (pour souscription PER) : {nir_espaces(NIR_P1, '.')}",
                f"NIR laurent : {NIR_P2}",
                f"IBAN compte joint : {IBAN_A}",
                "",
                "- léa veut acheter un studio à Lyon d'ici 2 ans, apport 30k",
                "- hugo : bac cette année, études à Lille ?",
                "- laurent inquiet pour sa retraite (56 ans)",
                "- appart Saint-Martin-d'Hères : locataire en place, ok",
                "- rappeler mme martin avant le 30/11 pour le PER",
                "- envoyer le DER signé à Mme Martn",
            ]),
        ],
    )


def doc_b01():
    return dict(
        nom="B01_compte_rendu_de_la_tour.md", registre=B,
        description="Compte rendu de rendez-vous (Markdown) du couple de La Tour.",
        pieges=["particule (« de La Tour », « DE LA TOUR »)", "prénom composé (Jean-Pierre)",
                "« née Blanc » (nom qui est un mot courant)", "enfants (« Rose » est aussi un mot courant)",
                "« Mont-Blanc », « vin blanc », « mandat en blanc », « le tour de la question » à garder",
                "téléphone au format +33 (0)6", "nom dans un tableau Markdown", "NIR avec espaces"],
        entete=None, pied=None, meta={},
        blocs=[
            ("h1", "Compte rendu de rendez-vous - Jean-Pierre de La Tour"),
            ("p", f"Date : 18 novembre 2026 - Conseiller : {CONSEILLER}"),
            ("h2", "Situation"),
            ("p", "Jean-Pierre de La Tour, né le 21 juin 1958 (68 ans), médecin retraité, et son épouse "
                  "Hélène de La Tour, née Blanc le 3 octobre 1961 (65 ans), sont mariés sous le régime "
                  "de la séparation de biens."),
            ("p", "M. de La Tour souhaite organiser la transmission de son patrimoine à ses deux enfants, "
                  "Rose de La Tour (35 ans) et Arnaud de La Tour (32 ans). Rose est architecte à "
                  "Bordeaux, Arnaud vit à Lille."),
            ("p", "Mme de La Tour possède en propre un domaine viticole (vin blanc et rosé) hérité de "
                  "la famille Blanc, près de Saint-Émilion. Le couple passe ses vacances à Chamonix, "
                  "au pied du Mont-Blanc."),
            ("h2", "Coordonnées"),
            ("liste", ["Adresse : 14 allée des Platanes, 33000 Bordeaux",
                       "Téléphone : +33 (0)6 39 98 23 45 (M.) ; 06 39 98 23 46 (Mme)",
                       "E-mails : jp.delatour@example.com ; helene.delatour@example.com",
                       f"NIR de M. de La Tour : {nir_espaces(NIR_P5)}"]),
            ("h2", "Patrimoine"),
            ("table", [["Actif", "Détenteur", "Valeur"],
                       ["Résidence principale", "M. et Mme de La Tour", "850 000 €"],
                       ["Domaine viticole", "Hélène", "1 200 000 €"],
                       ["Assurance vie Swiss Life n° 0012 7745 213", "Jean-Pierre", "410 000 €"],
                       ["Assurance vie Cardif n° CA-88 0142 557", "Hélène", "95 000 €"]]),
            ("h2", "Points d'attention"),
            ("liste", ["Les enfants ne connaissent pas le montant du patrimoine : ne pas mettre Rose ni "
                       "Arnaud en copie des échanges.",
                       "M. de La Tour refuse de signer un mandat en blanc : prévoir une procuration précise.",
                       "Faire le tour de la question de la donation-partage au prochain rendez-vous."]),
        ],
    )


def doc_b02():
    return dict(
        nom="B02_lettre_mission_de_la_tour.docx", registre=B,
        description="Lettre de mission (Word) du couple de La Tour.",
        pieges=["particule en majuscules dans l'en-tête (« DE LA TOUR »)",
                "prénom composé sans trait d'union (« Jean Pierre DE LA TOUR ») dans le pied de page",
                "initiales (« J.-P. de La Tour »)", "identifiant dérivé du nom dans les métadonnées "
                "(« jp.delatour », dernier auteur)", "adresse sur plusieurs lignes", "IBAN avec espaces"],
        entete="Dossier DE LA TOUR - Lettre de mission",
        pied=f"Jean Pierre DE LA TOUR - {MENTION_FICTIF}",
        meta=dict(author=CONSEILLER, last_modified_by="jp.delatour",
                  title="Lettre de mission - M. et Mme de La Tour"),
        blocs=[
            ("lignes", ["Monsieur Jean-Pierre de La Tour", "Madame Hélène de La Tour",
                        "14 allée des Platanes", "33000 BORDEAUX"]),
            ("p", "Bordeaux, le 20 novembre 2026"),
            ("p", "Cher Monsieur de La Tour, chère Madame de La Tour,"),
            ("p", "Vous nous avez confié une mission d'accompagnement pour la transmission de votre "
                  "patrimoine à vos enfants, Rose et Arnaud. La présente lettre en précise le contenu."),
            ("h2", "Contenu de la mission"),
            ("liste", ["Audit des contrats d'assurance vie (Swiss Life n° 0012 7745 213 et "
                       "Cardif n° CA-88 0142 557) et de leurs clauses bénéficiaires.",
                       "Étude d'une donation-partage avec le notaire du couple.",
                       "Simulation des droits de succession."]),
            ("h2", "Honoraires"),
            ("p", "2 400 € TTC, prélevés sur le compte de M. de La Tour : IBAN "
                  f"{par_quatre(IBAN_B)}."),
            ("h2", "Signatures"),
            ("table", [["Le conseiller", "Les clients"],
                       [CONSEILLER, "J.-P. de La Tour - Hélène de La Tour"]]),
        ],
    )


def doc_b03():
    return dict(
        nom="B03_rapport_adequation_de_la_tour.pdf", registre=B,
        description="Rapport d'adéquation (PDF texte) du couple de La Tour.",
        pieges=["particule dans l'en-tête et les métadonnées PDF", "prénoms seuls dans une clause "
                "bénéficiaire (« Rose et Arnaud »)", "dates de naissance jj/mm/aaaa",
                "noms de fonds et d'assureurs à garder",
                "prénom en majuscules sans accent (« DE LA TOUR HELENE », style bancaire)"],
        entete="Rapport d'adéquation - M. et Mme de La Tour",
        pied=f"{CABINET} - {MENTION_FICTIF}",
        meta=dict(author=CONSEILLER, title="Rapport DE LA TOUR", subject="Transmission"),
        blocs=[
            ("h1", "Rapport d'adéquation - transmission"),
            ("p", "Clients : Jean-Pierre de La Tour (né le 21/06/1958) et Hélène de La Tour "
                  "(née le 03/10/1961)."),
            ("h2", "Votre objectif"),
            ("p", "Transmettre une partie du patrimoine à vos enfants en limitant les droits, tout en "
                  "gardant des revenus suffisants. Mme de La Tour (65 ans) souhaite conserver le "
                  "domaine viticole."),
            ("h2", "Nos recommandations"),
            ("liste", ["Modifier la clause bénéficiaire du contrat Swiss Life n° 0012 7745 213 : "
                       "« mes enfants, Rose et Arnaud, par parts égales, à défaut mes héritiers ».",
                       "Donation-partage de la nue-propriété de la résidence principale (850 000 €).",
                       "Arbitrage partiel vers Comgest Monde pour 50 000 €."]),
            ("table", [["Contrat", "Titulaire", "Action"],
                       ["Swiss Life 0012 7745 213", "Jean-Pierre de La Tour", "Clause à modifier"],
                       ["Cardif CA-88 0142 557", "DE LA TOUR HELENE", "Conserver"]]),
            ("p", f"Conseiller : {CONSEILLER}. Contact du client : jp.delatour@example.com."),
        ],
    )


def doc_c01():
    return dict(
        nom="C01_compte_rendu_petit.docx", registre=C,
        description="Compte rendu de rendez-vous (Word) de Sophie Petit, chef d'entreprise.",
        pieges=["nom qui est un mot courant (Petit) : « Petit rappel », « petit capital » à garder",
                "« Lebon » (nom qui ressemble à un mot) et « bon de capitalisation » à garder",
                "nom composé de l'enfant (Lebon-Petit)", "partenaire de PACS au nom différent",
                "nom de société contenant le nom (SAS Petit Créations)", "SIRET (Luhn) avec espaces",
                "nom dans l'en-tête et les métadonnées (commentaires)", "deux IBAN",
                "NIR avec espaces", "société au nom du conjoint (« Holding Lebon »)"],
        entete="Sophie PETIT - SAS Petit Créations - Compte rendu confidentiel",
        pied=f"{CABINET} - {MENTION_FICTIF}",
        meta=dict(author=CONSEILLER, title="CR Sophie PETIT", comments="Client : Sophie Petit"),
        blocs=[
            ("p", "Petit rappel : ce compte rendu est confidentiel et ne doit pas être transmis."),
            ("h1", "Compte rendu de rendez-vous du 24 novembre 2026"),
            ("h2", "Situation"),
            ("p", f"Sophie PETIT, 45 ans, née le 9 février 1981, dirige la SAS Petit Créations "
                  f"(SIRET {siret_espaces(SIRET_SOC)}), studio de design basé à Nantes. Elle vit avec "
                  "Marc Lebon, son partenaire de PACS, 47 ans, enseignant. Leur fils, Jules Lebon-Petit, "
                  "a 8 ans."),
            ("p", "Mme Petit souhaite se constituer un petit capital pour sa retraite et protéger "
                  "M. Lebon en cas de décès, car le PACS ne lui donne pas droit à la succession."),
            ("table", [["Société", "SIRET", "Détention"],
                       ["SAS Petit Créations", siret_espaces(SIRET_SOC), "100 %"],
                       ["SL Holding", siret_espaces(SIRET_HOLDING), "100 %"]]),
            ("p", "Rémunération : 85 000 € par an plus des dividendes. Trésorerie excédentaire de "
                  "300 000 € dans la société."),
            ("p", "De son côté, Marc Lebon détient la Holding Lebon, qui possède un local commercial "
                  "loué à une librairie."),
            ("h2", "Propositions"),
            ("liste", ["bon de capitalisation Spirica pour la trésorerie de la société ;",
                       "PER individuel (n° PER-IND-77812) ;",
                       "assurance vie n° SP-2021-889034 avec clause bénéficiaire au profit de Marc Lebon."]),
            ("h2", "Coordonnées"),
            ("p", "5 impasse des Mouettes, 44000 Nantes - 06 39 98 34 56 - sophie.petit@example.com. "
                  "Professionnel : 01 99 00 56 78, s.petit@example.com."),
            ("p", f"IBAN personnel : {par_quatre(IBAN_C)}. IBAN de la société : {par_quatre(IBAN_C_SOC)}."),
            ("p", f"NIR : {nir_espaces(NIR_P8)}."),
        ],
    )


def doc_c03():
    return dict(
        nom="C03_echange_mails_petit.txt", registre=C,
        description="Échange d'e-mails copié en texte (en-têtes, signature, message cité).",
        pieges=["nom et e-mail dans les en-têtes du message (« De : »)", "prénoms seuls (« Marc », « Sophie »)",
                "signature avec SIRET et téléphone", "message cité avec « > »",
                "« Petit à petit » en début de phrase à garder", "téléphone en +33"],
        entete=None, pied=None, meta={},
        blocs=[
            ("lignes", [
                "De : Sophie Petit <sophie.petit@example.com>",
                f"À : {CONSEILLER} <{MAIL_CABINET}>",
                "Date : 25 novembre 2026 09:14",
                "Objet : RE: Retraite et PACS",
                "",
                "Bonjour Julien,",
                "",
                "Merci pour votre compte rendu. Marc est d'accord pour être bénéficiaire de l'assurance vie.",
                "Vous pouvez le joindre au +33 6 39 98 34 57 ou sur marc.lebon@example.com.",
                "Petit à petit, nous avançons !",
                "",
                "Bien à vous,",
                "Sophie",
                "",
                "--",
                "Sophie PETIT | Présidente | SAS Petit Créations",
                f"01 99 00 56 78 | SIRET {siret_espaces(SIRET_SOC)}",
                "",
                f"> De : {CONSEILLER} <{MAIL_CABINET}>",
                "> Bonjour Madame Petit,",
                "> Vous trouverez ci-joint le compte rendu de notre rendez-vous.",
                "> Pour la clause bénéficiaire, merci de me confirmer l'accord de M. Lebon.",
                f"> {CONSEILLER} - {CABINET}",
            ]),
        ],
    )


def doc_d01():
    return dict(
        nom="D01_compte_rendu_rose.txt", registre=D,
        description="Compte rendu (texte) de Bernard Rose, veuf, 79 ans.",
        pieges=["nom qui est un mot courant (Rose) : « la Ville rose » à garder", "conjoint décédé",
                "« née Rose » (fille mariée)", "tiers : notaire et son téléphone", "petit-fils",
                "téléphone avec des points", "nom en majuscules dans le titre", "NIR et IBAN avec espaces"],
        entete=None, pied=None, meta={},
        blocs=[
            ("lignes", ["COMPTE RENDU - M. Bernard ROSE - 26/11/2026", ""]),
            ("p", "M. Rose, 79 ans, né le 30 novembre 1947, veuf de Monique Rose (décédée en 2024), "
                  "retraité de l'aéronautique, vit seul au 27 chemin des Vignes, 31500 Toulouse. "
                  "Il est très attaché à la Ville rose, où il a toujours vécu."),
            ("p", "Il a deux enfants : Claire Fabre (née Rose), 52 ans, mariée, et Thomas Rose, 49 ans. "
                  "Il souhaite aider son petit-fils, Lucas Fabre (19 ans), à financer ses études."),
            ("p", "La succession de Monique Rose a été réglée par Maître Isabelle Girard, notaire à "
                  "Toulouse (étude : 01 99 00 67 89)."),
            ("p", "Coordonnées : 01 99 00 23 45 (fixe, pas de portable), aussi noté 01.99.00.23.45 "
                  "dans l'ancien dossier - bernard.rose@example.com (géré par sa fille). "
                  "Claire : 06 39 98 45 67."),
            ("p", f"NIR : {nir_espaces(NIR_P10)}. IBAN : {par_quatre(IBAN_D)}."),
            ("p", "Contrat Suravenir n° 4455-0098-12 : 180 000 €, clause « mes enfants, nés ou à naître, "
                  "vivants ou représentés »."),
            ("p", "À noter : rendez-vous à domicile, M. Rose ne conduit plus. Rappeler Claire avant "
                  "chaque visite. Thomas vit à l'étranger et sera tenu informé par e-mail."),
        ],
    )


def doc_d02():
    return dict(
        nom="D02_lettre_mission_rose.pdf", registre=D,
        description="Lettre de mission (PDF texte) de Bernard Rose.",
        pieges=["adresse sur plusieurs lignes", "nom en majuscules dans le pied de page",
                "« Cher Monsieur Rose »", "nom dans le sujet des métadonnées PDF",
                "date de naissance jj/mm/aaaa"],
        entete=f"{CABINET} - {ADRESSE_CABINET}, 69002 Lyon",
        pied=f"Lettre de mission - M. ROSE - {MENTION_FICTIF}",
        meta=dict(author=CONSEILLER, title="Lettre de mission", subject="Lettre de mission Bernard ROSE"),
        blocs=[
            ("lignes", ["Monsieur Bernard ROSE", "27 chemin des Vignes", "31500 TOULOUSE"]),
            ("p", "Lyon, le 27 novembre 2026"),
            ("p", "Cher Monsieur Rose,"),
            ("p", "Vous nous avez confié une mission de conseil pour préparer la transmission de votre "
                  "patrimoine à vos enfants, Claire et Thomas, et pour aider votre petit-fils Lucas."),
            ("h2", "Parties"),
            ("p", f"Le cabinet {CABINET}, immatriculé à l'ORIAS sous le n° {ORIAS_CABINET}, et "
                  "M. Bernard ROSE, né le 30/11/1947, demeurant 27 chemin des Vignes, 31500 Toulouse."),
            ("h2", "Contenu de la mission"),
            ("liste", ["Analyse du contrat Suravenir n° 4455-0098-12 et de sa clause bénéficiaire.",
                       "Étude d'un don familial de somme d'argent à Lucas Fabre.",
                       "Coordination avec Maître Isabelle Girard, notaire."]),
            ("h2", "Honoraires"),
            ("p", "1 500 € TTC. Compte tenu de son âge (79 ans), M. Rose a souhaité que sa fille, "
                  "Mme Fabre, assiste aux rendez-vous."),
            ("table", [["Le conseiller", "Le client"], [CONSEILLER, "Bernard ROSE"]]),
        ],
    )


def doc_d03():
    return dict(
        nom="D03_rapport_adequation_rose.md", registre=D,
        description="Rapport d'adéquation (Markdown) de Bernard Rose, client âgé.",
        pieges=["prénoms seuls (Claire, Thomas, Lucas)", "nom en majuscules dans le titre",
                "« la Ville rose » à garder", "notaire (tiers)", "montants et âges à garder"],
        entete=None, pied=None, meta={},
        blocs=[
            ("h1", "Rapport d'adéquation - Bernard ROSE"),
            ("p", f"Date : 26/11/2026 - Conseiller : {CONSEILLER}"),
            ("h2", "Situation"),
            ("p", "Bernard Rose, 79 ans, veuf, vit à Toulouse, la Ville rose. Rendez-vous tenu en "
                  "présence de sa fille, Mme Fabre. Client âgé : attention particulière à la "
                  "compréhension des conseils."),
            ("h2", "Recommandations"),
            ("liste", ["Conserver le contrat Suravenir n° 4455-0098-12 (180 000 €) et préciser la clause : "
                       "« Claire Fabre et Thomas Rose, par parts égales ».",
                       "Don familial de 30 000 € à Lucas pour ses études (19 ans).",
                       "Faire valider l'ensemble par Maître Isabelle Girard."]),
            ("table", [["Bénéficiaire", "Lien", "Part"],
                       ["Claire", "Fille", "50 %"],
                       ["Thomas", "Fils", "50 %"]]),
            ("p", "Contact : 01 99 00 23 45 - bernard.rose@example.com"),
        ],
    )


def doc_e01():
    return dict(
        nom="E01_compte_rendu_lefevre.docx", registre=E,
        description="Compte rendu (Word) du couple Lefèvre : accents et numéros de contrat.",
        pieges=["accents : Lefèvre, LEFÈVRE, LEFEVRE, Lefevre", "accent manquant dans le titre du fichier",
                "date de naissance écrite (« née le 3 mars 1968 »)",
                "numéros de contrat et de compte sans préfixe (assurance vie, PER, compte-titres, PEA)",
                "numéros dans un tableau", "société au nom du client (« SARL Lefèvre Menuiserie »)",
                "« M. et Mme LEFÈVRE » dans l'en-tête et dans un tableau", "enfant (Inès)"],
        entete="Dossier M. et Mme LEFÈVRE - Compte rendu confidentiel",
        pied=f"{CABINET} - {MENTION_FICTIF}",
        meta=dict(author=CONSEILLER, title="CR Lefevre decembre 2026"),
        blocs=[
            ("h1", "Compte rendu de rendez-vous du 2 décembre 2026"),
            ("h2", "Situation"),
            ("p", "Mme Nathalie Lefèvre, née le 3 mars 1968 (58 ans), cadre de santé à Rennes, et son "
                  "mari Olivier LEFEVRE, né le 21/11/1966 (60 ans), artisan menuisier. Le couple a une "
                  "fille, Inès Lefèvre (25 ans), installée à Brest."),
            ("p", "Madame Lefevre (sa banque écrit le nom sans accent) souhaite faire le point sur "
                  "l'ensemble de ses contrats avant la retraite d'Olivier."),
            ("p", f"Olivier dirige la SARL Lefèvre Menuiserie (SIRET {siret_espaces(SIRET_E)}), "
                  "qu'il envisage de céder dans cinq ans."),
            ("h2", "Contrats et comptes"),
            ("table", [["Produit", "Établissement", "Numéro", "Titulaire", "Valeur"],
                       ["Assurance vie", "AXA", "2019 445 871 06", "Nathalie", "64 000 €"],
                       ["Assurance vie", "Generali", "GV-55 018 472", "Olivier", "38 500 €"],
                       ["PER individuel", "Suravenir", "PER 7781 2290", "Nathalie", "21 000 €"],
                       ["Compte-titres", "Banque fictive", "00045 87120 33", "Olivier", "17 300 €"],
                       ["PEA", "Banque fictive", "00045 87121 34", "Nathalie", "48 000 €"],
                       ["Compte courant", "Banque fictive", "77001 00078 901", "M. et Mme LEFÈVRE",
                        "5 200 €"]]),
            ("h2", "Coordonnées"),
            ("p", "9 rue de la Monnaie, 35000 Rennes - 06 39 98 67 89 - nathalie.lefevre@example.com"),
            ("p", "Prochain rendez-vous : 15 janvier 2027."),
        ],
    )


def doc_e02():
    return dict(
        nom="E02_releve_situation_lefevre.pdf", registre=E,
        description="Relevé de situation (PDF texte) de Nathalie Lefèvre, au style bancaire.",
        pieges=["nom et prénom en majuscules sans accent (« LEFEVRE NATHALIE »)",
                "date de naissance au format jj/mm/aaaa (« née le 03/03/1968 »)",
                "numéro de contrat avec et sans espaces", "adresse en majuscules",
                "société au nom du client en majuscules sans accent", "IBAN avec espaces"],
        entete="Relevé de situation au 30/11/2026 - LEFEVRE NATHALIE",
        pied=MENTION_FICTIF,
        meta=dict(author="Banque fictive", title="Releve LEFEVRE", subject="Situation au 30/11/2026"),
        blocs=[
            ("h1", "Relevé de situation"),
            ("lignes", ["Mme LEFÈVRE Nathalie", "9 RUE DE LA MONNAIE", "35000 RENNES"]),
            ("p", "Titulaire : Mme Nathalie Lefèvre, née le 03/03/1968."),
            ("table", [["Contrat", "Numéro", "Valeur au 30/11/2026"],
                       ["Assurance vie AXA", "2019 445 871 06", "64 000 €"],
                       ["PER Suravenir", "PER 7781 2290", "21 000 €"],
                       ["PEA", "00045 87121 34", "48 000 €"]]),
            ("p", "Référence interne du contrat d'assurance vie : 201944587106."),
            ("p", f"Compte de versement : IBAN {par_quatre(IBAN_E)}, titulaire M. et Mme LEFÈVRE."),
            ("p", "Employeur du conjoint : SARL LEFEVRE MENUISERIE. Contact : +33 6 39 98 67 89."),
        ],
    )


# ---------------------------------------------------------------------------
# Rendu dans chaque format
# ---------------------------------------------------------------------------

def texte_bloc(bloc) -> list[str]:
    genre, contenu = bloc
    if genre in ("h1", "h2", "p"):
        return [contenu]
    if genre == "runs":
        return ["".join(t for t, _ in contenu)]
    if genre == "lignes":
        return list(contenu)
    if genre == "liste":
        return [f"- {item}" for item in contenu]
    if genre == "table":
        return [" | ".join(rang) for rang in contenu]
    raise ValueError(genre)


def ecrire_txt(chemin: Path, doc: dict):
    lignes = []
    for bloc in doc["blocs"]:
        lignes.extend(texte_bloc(bloc))
        if bloc[0] != "lignes":
            lignes.append("")
    chemin.write_text("\n".join(lignes).rstrip() + "\n", encoding="utf-8")


def ecrire_md(chemin: Path, doc: dict):
    lignes = []
    for genre, contenu in doc["blocs"]:
        if genre == "h1":
            lignes.append(f"# {contenu}")
        elif genre == "h2":
            lignes.append(f"## {contenu}")
        elif genre == "p":
            lignes.append(contenu)
        elif genre == "lignes":
            lignes.append("  \n".join(contenu))
        elif genre == "liste":
            lignes.append("\n".join(f"- {item}" for item in contenu))
        elif genre == "table":
            entete, *rangs = contenu
            tableau = ["| " + " | ".join(entete) + " |", "|" + "---|" * len(entete)]
            tableau += ["| " + " | ".join(r) + " |" for r in rangs]
            lignes.append("\n".join(tableau))
        lignes.append("")
    chemin.write_text("\n".join(lignes).rstrip() + "\n", encoding="utf-8")


def ecrire_docx(chemin: Path, doc: dict):
    d = Document()
    normal = d.styles["Normal"]
    normal.font.name = "Calibri"
    normal.font.size = Pt(11)
    section = d.sections[0]
    section.header.paragraphs[0].text = doc["entete"]
    section.footer.paragraphs[0].text = doc["pied"]
    for genre, contenu in doc["blocs"]:
        if genre == "h1":
            d.add_heading(contenu, level=1)
        elif genre == "h2":
            d.add_heading(contenu, level=2)
        elif genre == "p":
            d.add_paragraph(contenu)
        elif genre == "runs":
            p = d.add_paragraph()
            for texte, gras in contenu:
                p.add_run(texte).bold = gras
        elif genre == "lignes":
            for ligne in contenu:
                d.add_paragraph(ligne).paragraph_format.space_after = Pt(0)
        elif genre == "liste":
            for item in contenu:
                d.add_paragraph(item, style="List Bullet")
        elif genre == "table":
            tableau = d.add_table(rows=len(contenu), cols=len(contenu[0]))
            tableau.style = "Table Grid"
            for i, rang in enumerate(contenu):
                for j, valeur in enumerate(rang):
                    tableau.cell(i, j).text = valeur
    proprietes = d.core_properties
    for nom in ("author", "title", "subject", "keywords", "comments", "last_modified_by", "category"):
        setattr(proprietes, nom, doc["meta"].get(nom, ""))
    proprietes.created = proprietes.modified = datetime(2026, 11, 12, 10, 0)
    d.save(chemin)


def _html(texte: str) -> str:
    return texte.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def html_blocs(blocs) -> str:
    morceaux = []
    for genre, contenu in blocs:
        if genre in ("h1", "h2", "p"):
            morceaux.append(f"<{genre}>{_html(contenu)}</{genre}>")
        elif genre == "lignes":
            morceaux.append("<p>" + "<br/>".join(_html(l) for l in contenu) + "</p>")
        elif genre == "liste":
            morceaux.append("<ul>" + "".join(f"<li>{_html(i)}</li>" for i in contenu) + "</ul>")
        elif genre == "table":
            rangs = "".join("<tr>" + "".join(f"<td>{_html(c)}</td>" for c in r) + "</tr>" for r in contenu)
            morceaux.append(f"<table>{rangs}</table>")
    return "\n".join(morceaux)


CSS_PDF = """
* { font-family: sans-serif; font-size: 10pt; line-height: 1.4; }
h1 { font-size: 16pt; margin-bottom: 8pt; }
h2 { font-size: 12pt; margin-top: 10pt; margin-bottom: 4pt; }
p { margin-bottom: 6pt; }
table { border-collapse: collapse; width: 100%; margin-bottom: 8pt; }
td { border: 0.5pt solid #888; padding: 3pt; }
"""


def pdf_texte(doc: dict) -> fitz.Document:
    """PDF « texte » (le texte est sélectionnable), mis en page par PyMuPDF."""
    page_a4 = fitz.paper_rect("a4")
    zone = page_a4 + (56, 70, -56, -64)
    histoire = fitz.Story(html=html_blocs(doc["blocs"]), user_css=CSS_PDF)
    tampon = io.BytesIO()
    ecrivain = fitz.DocumentWriter(tampon)
    suite = True
    while suite:
        appareil = ecrivain.begin_page(page_a4)
        suite, _ = histoire.place(zone)
        histoire.draw(appareil)
        ecrivain.end_page()
    ecrivain.close()
    pdf = fitz.open("pdf", tampon.getvalue())
    style = "font-family: sans-serif; font-size: 8pt; color: #555555;"
    for page in pdf:
        if doc["entete"]:
            page.insert_htmlbox(fitz.Rect(56, 30, page_a4.width - 56, 60),
                                f"<p style='{style}'>{_html(doc['entete'])}</p>")
        if doc["pied"]:
            page.insert_htmlbox(fitz.Rect(56, page_a4.height - 50, page_a4.width - 56, page_a4.height - 20),
                                f"<p style='{style}'>{_html(doc['pied'])}</p>")
    return pdf


def ecrire_pdf(chemin: Path, doc: dict):
    pdf = pdf_texte(doc)
    pdf.set_metadata({"author": doc["meta"].get("author", ""), "title": doc["meta"].get("title", ""),
                      "subject": doc["meta"].get("subject", ""), "creator": "Corpus de test",
                      "producer": "PyMuPDF", "creationDate": "D:20261112100000",
                      "modDate": "D:20261112100000"})
    pdf.save(chemin, garbage=3, deflate=True)


def ecrire_pdf_scanne(chemin: Path, doc: dict):
    """Simule un scan : la page est transformée en image en niveaux de gris, sans texte."""
    source = pdf_texte(doc)
    if source.page_count != 1:
        raise ValueError("Le document scanné doit tenir sur une page.")
    image = source[0].get_pixmap(dpi=150, colorspace=fitz.csGRAY)
    scan = fitz.open()
    page = scan.new_page(width=source[0].rect.width, height=source[0].rect.height)
    page.insert_image(page.rect, pixmap=image)
    scan.set_metadata({"creator": "Scanner", "producer": "Scanner",
                       "creationDate": "D:20261112100000", "modDate": "D:20261112100000"})
    scan.save(chemin, garbage=3, deflate=True)


def ecrire_xlsx(chemin: Path):
    """C02 : bilan patrimonial de Sophie Petit sous Excel."""
    classeur = openpyxl.Workbook()
    synthese = classeur.active
    synthese.title = "Synthèse PETIT"
    lignes = [
        ("Bilan patrimonial 2026", None),
        ("Cliente", "Sophie PETIT"),
        ("Date de naissance", datetime(1981, 2, 9)),
        ("NIR", NIR_P8),
        ("Partenaire (PACS)", "Marc LEBON"),
        ("Date de naissance du partenaire", "17/05/1979"),
        ("Enfant", "Jules LEBON-PETIT"),
        ("Adresse", "5 impasse des Mouettes"),
        ("Code postal et ville", "44000 Nantes"),
        ("Téléphone", "+33 6 39 98 34 56"),
        ("E-mail", "sophie.petit@example.com"),
        ("Société", "SAS Petit Créations"),
        ("SIRET", SIRET_SOC),
    ]
    for ligne in lignes:
        synthese.append(ligne)
    synthese["B3"].number_format = "DD/MM/YYYY"
    synthese.column_dimensions["A"].width = 32
    synthese.column_dimensions["B"].width = 30

    actifs = classeur.create_sheet("Actifs")
    actifs.append(("Actif", "Détenteur", "Valeur (€)"))
    for ligne in [("Résidence principale", "PETIT / LEBON", 420000),
                  ("Parts de la SAS Petit Créations", "Sophie", 900000),
                  ("Assurance vie SP-2021-889034", "Sophie", 150000),
                  ("PER PER-IND-77812", "Sophie", 45000),
                  ("Livret A", "Marc", 22950),
                  ("Parts de la Holding Lebon", "Marc", 120000),
                  ("SCPI Primopierre", "Sophie", 30000)]:
        actifs.append(ligne)

    contrats = classeur.create_sheet("Contrats")
    contrats.append(("Assureur", "N° de contrat", "Bénéficiaire"))
    contrats.append(("Spirica", "SP-2021-889034", "Marc Lebon"))
    contrats.append(("Swiss Life", "PER-IND-77812", "Jules Lebon-Petit"))

    proprietes = classeur.properties
    proprietes.creator = "Sophie Petit"
    proprietes.lastModifiedBy = CONSEILLER
    proprietes.title = "Bilan PETIT 2026"
    proprietes.created = proprietes.modified = datetime(2026, 11, 24, 10, 0)
    classeur.save(chemin)


def doc_c02():
    return dict(
        nom="C02_bilan_patrimonial_petit.xlsx", registre=C, ecrire=ecrire_xlsx,
        description="Bilan patrimonial (Excel, 3 onglets) de Sophie Petit.",
        pieges=["nom dans le nom de l'onglet (« Synthèse PETIT »)", "date de naissance stockée en date Excel",
                "NIR collé", "noms en majuscules dans des cellules (« PETIT / LEBON »)",
                "prénoms seuls dans un tableau", "nom dans les métadonnées du classeur (créateur, titre)",
                "nom composé en majuscules (LEBON-PETIT)", "SIRET collé",
                "société au nom du conjoint (« Holding Lebon »)"],
        blocs=[],
    )


def ecrire_csv(chemin: Path):
    """X01 : export de la base clients (CSV au format Excel français : « ; » et BOM)."""
    colonnes = "id;civilite;nom;prenom;date_naissance;telephone;email;adresse;code_postal;ville;conseiller;derniere_maj"
    lignes = [
        "1042;Mme;MARTIN;Camille;14/03/1972;06 39 98 12 34;camille.martin@example.com;12 rue des Lilas;69003;Lyon;Julien Marchand;12/11/2026",
        "1043;M.;MARTIN;Laurent;02/09/1970;06 39 98 56 78;l.martin@example.com;12 rue des Lilas;69003;Lyon;Julien Marchand;12/11/2026",
        "1077;M.;DE LA TOUR;Jean-Pierre;21/06/1958;+33 (0)6 39 98 23 45;jp.delatour@example.com;14 allée des Platanes;33000;Bordeaux;Julien Marchand;18/11/2026",
        "1078;Mme;DE LA TOUR;Hélène;03/10/1961;06 39 98 23 46;helene.delatour@example.com;14 allée des Platanes;33000;Bordeaux;Julien Marchand;18/11/2026",
        "1103;Mme;PETIT;Sophie;09/02/1981;06 39 98 34 56;sophie.petit@example.com;5 impasse des Mouettes;44000;Nantes;Julien Marchand;24/11/2026",
        "1104;M.;LEBON;Marc;17/05/1979;+33 6 39 98 34 57;marc.lebon@example.com;5 impasse des Mouettes;44000;Nantes;Julien Marchand;24/11/2026",
        "1120;M.;ROSE;Bernard;30/11/1947;01 99 00 23 45;bernard.rose@example.com;27 chemin des Vignes;31500;Toulouse;Julien Marchand;26/11/2026",
    ]
    chemin.write_text("\n".join([colonnes, *lignes]) + "\n", encoding="utf-8-sig")


def doc_x01():
    return dict(
        nom="X01_export_crm_clients.csv", registre=X, ecrire=ecrire_csv,
        description="Export CSV de la base clients (plusieurs dossiers dans un fichier).",
        pieges=["nom et prénom dans des colonnes séparées", "noms en majuscules (MARTIN, DE LA TOUR, ROSE)",
                "plusieurs clients dans un même fichier", "séparateur « ; » et BOM (export Excel)",
                "villes et conseiller à garder"],
        blocs=[],
    )


DOCUMENTS = [doc_a01, doc_a02, doc_a03, doc_a04, doc_a05, doc_a06,
             doc_b01, doc_b02, doc_b03,
             doc_c01, doc_c02, doc_c03,
             doc_d01, doc_d02, doc_d03,
             doc_e01, doc_e02,
             doc_x01]


# ---------------------------------------------------------------------------
# Vérité terrain
# ---------------------------------------------------------------------------

def texte_source(doc: dict) -> str:
    """Texte « logique » du document (pour le PDF scanné, qui n'a pas de texte)."""
    lignes = []
    for bloc in doc["blocs"]:
        lignes.extend(texte_bloc(bloc))
    return "\n".join(lignes)


def verite_terrain(doc: dict, texte: str) -> dict:
    registre: Registre = doc["registre"]
    toutes = [*registre.a_masquer, *registre.ne_pas_masquer, *registre.indifferent]
    comptes, pris = compter(texte, toutes)

    oublis = mots_non_couverts(texte, pris, sorted(registre.mots_sensibles))
    if oublis:
        raise SystemExit(f"{doc['nom']} : variante de nom non listée :\n  " + "\n  ".join(oublis))

    a_masquer = [
        dict(valeur=forme, type=t, personne=p, entite=e, passages=comptes[forme],
             **({"difficile": registre.difficiles[forme]} if forme in registre.difficiles else {}))
        for forme, (t, p, e) in sorted(registre.a_masquer.items(), key=lambda kv: (kv[1][2], kv[0]))
        if comptes[forme]
    ]
    garder = [dict(valeur=f, passages=comptes[f]) for f in sorted(registre.ne_pas_masquer) if comptes[f]]
    indifferent = [dict(valeur=f, passages=comptes[f]) for f in sorted(registre.indifferent) if comptes[f]]
    return dict(
        document=doc["nom"],
        dossier=registre.nom,
        format=Path(doc["nom"]).suffix.lstrip("."),
        scanne=doc.get("scanne", False),
        description=doc["description"],
        pieges=doc["pieges"],
        total_passages_a_masquer=sum(d["passages"] for d in a_masquer),
        a_masquer=a_masquer,
        ne_pas_masquer=garder,
        indifferent=indifferent,
    )


def verifier_numeros():
    for iban in (IBAN_A, IBAN_B, IBAN_C, IBAN_C_SOC, IBAN_D):
        assert iban_valide(iban), iban
    for n in (NIR_P1, NIR_P2, NIR_P5, NIR_P8, NIR_P10):
        assert len(n) == 15 and (int(n[:13]) + int(n[13:])) % 97 == 0, n
    for s in (SIREN_CABINET, SIREN_SOC):
        assert len(s) == 9 and luhn_valide(s), s
    for s in (SIRET_CABINET, SIRET_SOC, SIRET_HOLDING):
        assert len(s) == 14 and luhn_valide(s), s


README = """# Corpus de test fictif

Fabriqué par `tests/generer_corpus.py` : ne pas modifier les fichiers à la main, modifier le
script puis relancer `.venv\\Scripts\\python -m tests.generer_corpus`.

Toutes les données sont **inventées** : IBAN, NIR et SIRET ont des clés de contrôle valides
(codes banque fictifs 9999x), les téléphones sont dans les plages ARCEP réservées à la fiction
(01 99 00 xx xx, 06 39 98 xx xx) et les e-mails sont en @example.com. L'avis d'imposition
est un modèle fictif, marqué comme tel.

Tous les noms sont **inventés** : clients, proches, sociétés, notaire, et aussi le cabinet
« Horizon Patrimoine Conseil » et son conseiller « Julien Marchand ». Toute ressemblance
avec une personne ou un cabinet réels serait fortuite.

## Format des fichiers .json (vérité terrain)

Chaque document a un fichier `<document>.json` :

- `a_masquer` : chaque forme écrite d'une donnée, avec
  - `valeur` : la forme exacte, telle qu'elle apparaît (majuscules et accents compris) ;
  - `type` : CLIENT, CONJOINT, ENFANT, PERSONNE, EMAIL, TEL, ADRESSE, IBAN, NIR, SIRET,
    DATE_NAISSANCE, CONTRAT, NUM_FISCAL, ENTREPRISE ;
  - `personne` : à qui appartient la donnée (P1, P2... ; F1... pour le nom de famille d'un couple) ;
  - `entite` : les formes qui ont la même entité doivent recevoir **le même code**
    (« Camille MARTIN », « Madame Martin » et « Dupont » : entité P1) ;
  - `passages` : nombre de passages dans le texte du fichier (corps, tableaux, en-têtes,
    pieds de page, onglets, métadonnées) ;
  - `difficile` (facultatif) : la raison pour laquelle cette forme est un cas difficile
    (par exemple une faute de frappe, « Martn »). Le score l'affiche à part.
- `ne_pas_masquer` : formes qui doivent rester visibles, avec leur nombre de passages.
- `indifferent` : formes que l'outil peut masquer ou non sans pénalité (code postal et
  ville juste après une adresse masquée).
- `pieges` : les cas difficiles présents dans le document.

Règles de comptage (`tests/passages.py`) : espaces et sauts de ligne ramenés à une espace,
recherche par mot entier, la forme la plus longue passe en premier. Ainsi
« Saint-Martin-d'Hères » compte pour la commune (à garder), pas pour « Martin ».
Le score compte chaque passage, pas seulement chaque valeur unique.

## Documents

| Document | Dossier | Passages à masquer | Pièges |
|---|---|---|---|
"""


def ecrire_readme(verites: list[dict]):
    lignes = [README.rstrip("\n")]
    for v in verites:
        lignes.append(f"| `{v['document']}` | {v['dossier']} | {v['total_passages_a_masquer']} | "
                      + " ; ".join(v["pieges"]) + " |")
    (DOSSIER_CORPUS / "README.md").write_text("\n".join(lignes) + "\n", encoding="utf-8")


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    verifier_numeros()
    DOSSIER_CORPUS.mkdir(exist_ok=True)
    verites = []
    print(f"{'Document':42} {'Données':>8} {'Passages':>9} {'À garder':>9}")
    for fabrique in DOCUMENTS:
        doc = fabrique()
        doc["registre"] = doc["registre"].fusion(doc["registre"].nom, COMMUN)
        chemin = DOSSIER_CORPUS / doc["nom"]
        if "ecrire" in doc:
            doc["ecrire"](chemin)
        elif doc.get("scanne"):
            ecrire_pdf_scanne(chemin, doc)
        else:
            {".txt": ecrire_txt, ".md": ecrire_md, ".docx": ecrire_docx,
             ".pdf": ecrire_pdf}[chemin.suffix](chemin, doc)

        texte = texte_source(doc) if doc.get("scanne") else extraire_texte(chemin)
        if doc.get("scanne"):
            with fitz.open(chemin) as scan:
                if normaliser("".join(page.get_text() for page in scan)):
                    raise SystemExit(f"{doc['nom']} : le scan contient du texte, il ne devrait pas.")
        verite = verite_terrain(doc, texte)
        chemin.with_name(chemin.name + ".json").write_text(
            json.dumps(verite, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(f"{doc['nom']:42} {len(verite['a_masquer']):>8} "
              f"{verite['total_passages_a_masquer']:>9} {len(verite['ne_pas_masquer']):>9}")
        verites.append(verite)
    ecrire_readme(verites)


if __name__ == "__main__":
    main()
