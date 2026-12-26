"""Détecteurs français par règles (sous-étape 3.1) : tout ce qui n'est pas un nom seul.

NIR, IBAN (tous pays), SIREN/SIRET, téléphones (français et étrangers), e-mails,
adresses, dates de naissance, numéros de contrat ou de compte, numéro fiscal, et
civilité + nom (« Madame Martin » : seul le nom est masqué, la civilité reste visible).

Règle des clés de contrôle (NIR, IBAN, SIREN/SIRET) :
- clé juste : masqué ;
- clé fausse : masqué, coché, et marqué « à vérifier » si le numéro a la bonne forme
  (NIR, IBAN) ou si son nom est écrit juste avant (« IBAN », « sécurité sociale »,
  « SIRET »...) ; une suite de 9 ou 14 chiffres à la clé fausse, sans ce mot, reste visible.

Aucune exception propre à un cabinet n'est codée ici : c'est le rôle de la liste
« jamais masqués » (sous-étape 3.4).

Chaque détecteur a une méthode `trouver(texte)` utilisable seule (tests unitaires,
sans charger spaCy) ; `analyze` la branche dans Presidio. `detecter(texte)` lance
tous les détecteurs et garde, quand deux résultats se chevauchent, le plus sûr.
"""

import re
import unicodedata
from dataclasses import dataclass

from presidio_analyzer import EntityRecognizer, RecognizerResult

from app.moteur.validations import (LONGUEURS_IBAN, chiffres, cle_iban_valide, cle_nir_valide,
                                    cle_siren_siret_valide)


@dataclass
class Trouvaille:
    type: str
    debut: int
    fin: int
    valeur: str
    score: float
    a_verifier: str = ""  # raison, vide si rien à vérifier


# Séparateurs admis dans un numéro : espace, espaces insécables, point, tiret.
SEP = r"[ \u00a0\u202f.\-]?"
ESPACE = r"[ \u00a0\u202f]"
SUIVI_MONTANT = re.compile(r"\s*(?:€|euros?\b|EUR\b|%|ans\b)", re.IGNORECASE)


def plier(texte: str) -> str:
    """Minuscules sans accents, pour chercher un mot avant un numéro."""
    sans = unicodedata.normalize("NFD", texte)
    return "".join(c for c in sans if unicodedata.category(c) != "Mn").lower()


def mot_avant(texte: str, debut: int, motif: re.Pattern, fenetre: int = 40) -> bool:
    """Vrai si le motif (texte plié) apparaît dans les `fenetre` caractères avant `debut`."""
    return motif.search(plier(texte[max(0, debut - fenetre):debut])) is not None


def suivi_d_un_montant(texte: str, fin: int) -> bool:
    return SUIVI_MONTANT.match(texte, fin) is not None


class ReconnaisseurFrancais(EntityRecognizer):
    """Base : un type d'élément, une méthode `trouver` ; l'adaptation à Presidio est commune."""

    TYPE = ""

    def __init__(self):
        super().__init__(supported_entities=[self.TYPE], supported_language="fr",
                         name=type(self).__name__)

    def load(self) -> None:  # rien à charger : ce ne sont que des règles
        pass

    def trouver(self, texte: str) -> list[Trouvaille]:
        raise NotImplementedError

    def analyze(self, text, entities, nlp_artifacts=None):
        return [
            RecognizerResult(t.type, t.debut, t.fin, t.score,
                             recognition_metadata={"a_verifier": t.a_verifier})
            for t in self.trouver(text)
        ]

    def _trouvaille(self, texte, debut, fin, score, a_verifier="", type_=None):
        return Trouvaille(type_ or self.TYPE, debut, fin, texte[debut:fin], score, a_verifier)


# ---------------------------------------------------------------------------
# NIR (n° de sécurité sociale)
# ---------------------------------------------------------------------------

class ReconnaisseurNIR(ReconnaisseurFrancais):
    TYPE = "NIR"
    MOTIF = re.compile(
        rf"(?<![\w.])[12]{SEP}\d{{2}}{SEP}\d{{2}}{SEP}(?:\d{{2}}|2[AB]){SEP}\d{{3}}{SEP}\d{{3}}"
        rf"{SEP}\d{{2}}(?![\w]|{SEP}\d)")
    MOTS = re.compile(r"\bnir\b|securite sociale|\bsecu\b|\binsee\b|\bn°\s?ss\b|\bss\b")

    @staticmethod
    def bonne_forme(nir: str) -> bool:
        """Mois de naissance plausible : 01 à 12, ou 20 à 42 et 50 à 99 (cas particuliers)."""
        mois = int(chiffres(nir)[3:5])
        return 1 <= mois <= 12 or 20 <= mois <= 42 or 50 <= mois <= 99

    def trouver(self, texte):
        resultats = []
        for m in self.MOTIF.finditer(texte):
            if cle_nir_valide(m.group()):
                resultats.append(self._trouvaille(texte, *m.span(), 1.0))
            elif self.bonne_forme(m.group()) or mot_avant(texte, m.start(), self.MOTS):
                resultats.append(self._trouvaille(texte, *m.span(), 0.8,
                                                  "clé de contrôle fausse"))
        return resultats


# ---------------------------------------------------------------------------
# IBAN (tous les pays du registre, chacun avec sa longueur)
# ---------------------------------------------------------------------------

class ReconnaisseurIBAN(ReconnaisseurFrancais):
    TYPE = "IBAN"
    DEBUT = re.compile(r"(?<![\w])([A-Z]{2})\d{2}" + ESPACE + r"?[A-Z0-9]")
    MOTS = re.compile(r"\biban\b|\brib\b|\bbic\b|compte")

    def trouver(self, texte):
        resultats = []
        for m in self.DEBUT.finditer(texte):
            longueur = LONGUEURS_IBAN.get(m.group(1))
            if not longueur:
                continue
            # On avance caractère par caractère (lettres, chiffres, une espace isolée)
            # jusqu'à la longueur du pays : un mot en majuscules collé après n'est pas pris.
            i, n = m.start(), 0
            while i < len(texte) and n < longueur:
                c = texte[i]
                if c.isascii() and c.isalnum():
                    n += 1
                elif c in " \u00a0\u202f" and i + 1 < len(texte) and texte[i + 1].isalnum() \
                        and texte[i - 1].isalnum():
                    pass
                else:
                    break
                i += 1
            if n != longueur or (i < len(texte) and texte[i].isalnum()):
                continue
            if cle_iban_valide(texte[m.start():i]):
                resultats.append(self._trouvaille(texte, m.start(), i, 1.0))
            else:
                # Bonne forme (pays connu, bonne longueur) : masqué, mais à vérifier.
                resultats.append(self._trouvaille(texte, m.start(), i, 0.85,
                                                  "clé de contrôle fausse"))
        return resultats


# ---------------------------------------------------------------------------
# SIREN (9 chiffres) et SIRET (14 chiffres)
# ---------------------------------------------------------------------------

class ReconnaisseurSIRET(ReconnaisseurFrancais):
    TYPE = "SIRET"
    MOTIF = re.compile(
        rf"(?<![\w.,])\d{{3}}{SEP}\d{{3}}{SEP}\d{{3}}(?:{SEP}\d{{5}})?(?![\w]|{SEP}\d)")
    MOTS = re.compile(r"\bsiren\b|\bsiret\b|\brcs\b")

    def __init__(self):
        EntityRecognizer.__init__(self, supported_entities=["SIREN", "SIRET"],
                                  supported_language="fr", name="ReconnaisseurSIRET")

    def trouver(self, texte):
        resultats = []
        for m in self.MOTIF.finditer(texte):
            if suivi_d_un_montant(texte, m.end()):
                continue
            type_ = "SIRET" if len(chiffres(m.group())) == 14 else "SIREN"
            if cle_siren_siret_valide(m.group()):
                resultats.append(self._trouvaille(texte, *m.span(), 0.95, type_=type_))
            elif mot_avant(texte, m.start(), self.MOTS, fenetre=25):
                resultats.append(self._trouvaille(texte, *m.span(), 0.7,
                                                  "clé de contrôle fausse", type_=type_))
        return resultats


# ---------------------------------------------------------------------------
# Téléphones
# ---------------------------------------------------------------------------

# Indicatifs acceptés après « 00 » (après « + », tout indicatif est accepté).
INDICATIFS_00 = ("1", "7", "27", "30", "31", "32", "34", "36", "39", "40", "41", "43", "44",
                 "45", "46", "47", "48", "49", "212", "213", "216", "262", "351", "352", "353",
                 "376", "377", "590", "594", "596", "687", "689", "971", "972", "974")


class ReconnaisseurTelephone(ReconnaisseurFrancais):
    TYPE = "TEL"
    SEP_TEL = r"[ \u00a0\u202f.\-]?"
    FRANCAIS = re.compile(
        rf"(?<![\w+])(?:(?:\+|00)33{SEP_TEL}(?:\(0\){SEP_TEL})?|0)[1-9](?:{SEP_TEL}\d{{2}}){{4}}"
        r"(?![\w])")
    ETRANGER = re.compile(
        rf"(?<![\w+])(?:\+(?!33)\d{{1,3}}|00(?:{'|'.join(INDICATIFS_00)})(?=[ \u00a0.\-(]))"
        rf"(?:{SEP_TEL}\(0\))?(?:{SEP_TEL}\d{{1,4}}){{2,6}}(?![\w])")

    def trouver(self, texte):
        resultats = [self._trouvaille(texte, *m.span(), 0.9) for m in self.FRANCAIS.finditer(texte)]
        for m in self.ETRANGER.finditer(texte):
            if 8 <= len(chiffres(m.group())) <= 15:
                resultats.append(self._trouvaille(texte, *m.span(), 0.85))
        return resultats


# ---------------------------------------------------------------------------
# E-mails (règle simple, sans liste de domaines tirée d'internet)
# ---------------------------------------------------------------------------

class ReconnaisseurEmail(ReconnaisseurFrancais):
    TYPE = "EMAIL"
    MOTIF = re.compile(r"(?<![\w.+\-])[\w.+\-]+@[\w\-]+(?:\.[\w\-]+)*\.[A-Za-z]{2,}(?![\w])")

    def trouver(self, texte):
        return [self._trouvaille(texte, *m.span(), 1.0) for m in self.MOTIF.finditer(texte)]


# ---------------------------------------------------------------------------
# Adresses : numéro + type de voie + nom ; complément (« Résidence Les Tilleuls - Bât. B »).
# Le code postal et la ville restent visibles : les villes sont gardées par défaut.
# ---------------------------------------------------------------------------

VOIES = (r"rue|avenue|av\.|boulevard|bd|place|pl\.|all[ée]e|impasse|imp\.|chemin|ch\.|route|"
         r"rte|quai|cours|square|passage|cit[ée]|lotissement|lieu-dit|voie|sentier|faubourg|"
         r"fg|rond-point|esplanade|promenade|villa|hameau|parvis|mail|mont[ée]e|traverse|"
         r"ruelle|venelle|clos|r[ée]sidence")
PARTICULES = r"(?:des|de|du|les|la|le|aux|au|à|en|sur|sous|et)"
MOT_PROPRE = r"(?:[dlDL]['’])?[A-ZÀ-ÖØ-Ý0-9][\w'’\-]*\.?"


class ReconnaisseurAdresse(ReconnaisseurFrancais):
    TYPE = "ADRESSE"
    VOIE = re.compile(
        rf"(?<![\w,.])\d{{1,4}}(?:{ESPACE}?(?:bis|ter|quater|[A-Da-d])\b)?,?{ESPACE}+"
        rf"(?:{VOIES})\b", re.IGNORECASE)
    MOT = re.compile(rf"{ESPACE}+({PARTICULES}(?={ESPACE})|{MOT_PROPRE})", re.IGNORECASE)
    PROPRE = re.compile(MOT_PROPRE)
    CODE_POSTAL = re.compile(r"\d{5}\.?$")
    COMPLEMENT = re.compile(
        r"(?<![\w])(?:Résidence|RÉSIDENCE|Residence|Immeuble|IMMEUBLE|Domaine|Lotissement)"
        rf"(?:{ESPACE}+[A-ZÀ-Ý][\w'’\-]*){{1,4}}"
        rf"(?:{ESPACE}*[-,]{ESPACE}*(?:Bât(?:iment)?\.?|Esc(?:alier)?\.?|Appt\.?|Appartement|"
        rf"Porte){ESPACE}*[A-Z0-9]{{1,4}}\b)*")

    def trouver(self, texte):
        resultats = []
        for m in self.VOIE.finditer(texte):
            fin, mots, fin_propre = m.end(), 0, None
            while mots < 7:
                s = self.MOT.match(texte, fin)
                if not s:
                    break
                mot = s.group(1)
                if self.CODE_POSTAL.match(mot):  # le code postal n'est pas pris
                    break
                # Un mot qui commence par une majuscule ou un chiffre est un mot du nom ;
                # une particule (« de la ») n'est gardée que si un vrai mot suit.
                if not re.fullmatch(PARTICULES, mot, re.IGNORECASE):
                    if not self.PROPRE.fullmatch(mot):
                        break
                    fin_propre = s.end()
                fin, mots = s.end(), mots + 1
            if fin_propre:
                fin = fin_propre
                if texte[fin - 1] == "." and not re.search(r"\b\w{1,4}\.$", texte[:fin]):
                    fin -= 1  # point final de la phrase, pas une abréviation
                resultats.append(self._trouvaille(texte, m.start(), fin, 0.85))
        for m in self.COMPLEMENT.finditer(texte):
            resultats.append(self._trouvaille(texte, *m.span(), 0.8))
        return resultats


# ---------------------------------------------------------------------------
# Dates de naissance : une date n'est prise que si « né(e) le », « naissance »... la précède.
# ---------------------------------------------------------------------------

MOIS = (r"janvier|janv\.?|f[ée]vrier|f[ée]vr?\.?|mars|avril|avr\.?|mai|juin|juillet|juil\.?|"
        r"ao[uû]t|septembre|sept\.?|octobre|oct\.?|novembre|nov\.?|d[ée]cembre|d[ée]c\.?")
DATE = (rf"(?:0?[1-9]|[12]\d|3[01])[/.\-](?:0?[1-9]|1[0-2])[/.\-](?:19|20)\d{{2}}"
        rf"|(?:1er|0?[1-9]|[12]\d|3[01]){ESPACE}+(?:{MOIS}){ESPACE}+(?:19|20)\d{{2}}")


class ReconnaisseurDateNaissance(ReconnaisseurFrancais):
    TYPE = "DATE_NAISSANCE"
    MOTIF = re.compile(rf"(?<![\w/.\-])(?:{DATE})(?![\w/])", re.IGNORECASE)
    MOTS = re.compile(r"(?<!\w)(?:née?s?|née?\(e\))(?!\w)|naiss", re.IGNORECASE)
    COUPURE = re.compile(rf"(?:{DATE})|[.!?;](?:\s|$)", re.IGNORECASE)

    def trouver(self, texte):
        resultats = []
        for m in self.MOTIF.finditer(texte):
            avant = texte[max(0, m.start() - 45):m.start()]
            mots = list(self.MOTS.finditer(avant))
            # Le mot doit être proche, sans autre date ni fin de phrase entre les deux.
            if mots and not self.COUPURE.search(avant[mots[-1].end():]):
                resultats.append(self._trouvaille(texte, *m.span(), 0.95))
        return resultats


# ---------------------------------------------------------------------------
# Numéro fiscal (avis d'imposition) : 13 chiffres, annoncé par son nom.
# ---------------------------------------------------------------------------

class ReconnaisseurNumFiscal(ReconnaisseurFrancais):
    TYPE = "NUM_FISCAL"
    MOTIF = re.compile(rf"(?<![\w.])[0-3]\d{SEP}\d{{2}}{SEP}\d{{3}}{SEP}\d{{3}}{SEP}\d{{3}}"
                       rf"(?![\w]|{SEP}\d)")
    MOTS = re.compile(r"fiscal|\bspi\b")

    def trouver(self, texte):
        return [self._trouvaille(texte, *m.span(), 0.9) for m in self.MOTIF.finditer(texte)
                if mot_avant(texte, m.start(), self.MOTS, fenetre=50)]


# ---------------------------------------------------------------------------
# Numéros de contrat ou de compte
# ---------------------------------------------------------------------------

class ReconnaisseurContrat(ReconnaisseurFrancais):
    """Deux formes :
    - lettres + chiffres : « AV-2019-004521 », « PER 7781 2290 », « CA-88 0142 557 » ;
    - groupes de chiffres : au moins 10 chiffres, ou 6 si un mot comme « contrat »,
      « compte », « police », « PEA » est juste avant.
    Un nombre suivi de « € », « euros », « % » ou « ans » n'est jamais pris."""

    TYPE = "CONTRAT"
    LETTRES = re.compile(rf"(?<![\w\-])[A-Z]{{2,4}}(?:-[A-Z]{{2,4}})?[ \-]?\d(?:[\d]|{SEP}\d)*"
                         r"(?![\w\-])")
    CHIFFRES = re.compile(rf"(?<![\w.,/\-])\d+(?:[ \u00a0\-]\d+)*(?![\w,/]|\.\d)")
    MOTS = re.compile(r"contrat|police|adhesion|compte|reference|\bpea\b|\bper\b|livret|"
                      r"souscription|assurance vie")

    def trouver(self, texte):
        resultats = []
        for m in self.LETTRES.finditer(texte):
            if len(chiffres(m.group()).lstrip("ABCDEFGHIJKLMNOPQRSTUVWXYZ")) >= 5 \
                    and not suivi_d_un_montant(texte, m.end()):
                resultats.append(self._trouvaille(texte, *m.span(), 0.6))
        for m in self.CHIFFRES.finditer(texte):
            if any(r.debut <= m.start() < r.fin for r in resultats):
                continue  # déjà dans un numéro « lettres + chiffres »
            n = len(chiffres(m.group()))
            if suivi_d_un_montant(texte, m.end()) or n > 20:
                continue
            if n >= 10 or (n >= 6 and mot_avant(texte, m.start(), self.MOTS, fenetre=30)):
                resultats.append(self._trouvaille(texte, *m.span(), 0.5))
        return resultats


# ---------------------------------------------------------------------------
# Civilité + nom : « Madame Martin », « M. et Mme Dupont », « Madame Camille MARTIN ».
# La civilité reste visible : seul le nom est pris.
# ---------------------------------------------------------------------------

CIVILITE = (r"(?:Monsieur|Madame|Mademoiselle|Maître|Docteur|Messieurs|Mesdames|Mmes|Mme|Mlle|"
            r"MM\.|M\.|Me|Dr\.?)")


class ReconnaisseurCivilite(ReconnaisseurFrancais):
    TYPE = "PERSONNE"
    CIVILITES = re.compile(rf"(?<![\w.]){CIVILITE}(?:{ESPACE}+(?:et|ou|&){ESPACE}+{CIVILITE})*")
    MOT = re.compile(rf"{ESPACE}+((?:de|du|des|d['’]|la|le|van|von)(?=[ \u00a0A-ZÀ-Ý])"
                     rf"|[A-ZÀ-ÖØ-Ý][\w'’\-]+)")
    TITRES = re.compile(rf"{CIVILITE}$")

    def trouver(self, texte):
        resultats = []
        for m in self.CIVILITES.finditer(texte):
            fin, debut, dernier_propre = m.end(), None, None
            for _ in range(4):
                s = self.MOT.match(texte, fin)
                if not s or self.TITRES.match(s.group(1)):
                    break
                if debut is None:
                    debut = s.start(1)
                if s.group(1)[0].isupper():
                    dernier_propre = s.end()
                fin = s.end()
            if debut is not None and dernier_propre:
                resultats.append(self._trouvaille(texte, debut, dernier_propre, 0.7))
        return resultats


# ---------------------------------------------------------------------------
# Tous les détecteurs ensemble
# ---------------------------------------------------------------------------

def reconnaisseurs_francais() -> list[ReconnaisseurFrancais]:
    return [ReconnaisseurNIR(), ReconnaisseurIBAN(), ReconnaisseurSIRET(),
            ReconnaisseurTelephone(), ReconnaisseurEmail(), ReconnaisseurAdresse(),
            ReconnaisseurDateNaissance(), ReconnaisseurNumFiscal(), ReconnaisseurContrat(),
            ReconnaisseurCivilite()]


_TOUS = None


def garder_les_plus_surs(trouvailles: list[Trouvaille]) -> list[Trouvaille]:
    """Quand deux résultats se chevauchent, on garde le plus sûr (puis le plus long)."""
    gardes = []
    for t in sorted(trouvailles, key=lambda t: (-t.score, -(t.fin - t.debut), t.debut)):
        if all(t.fin <= g.debut or t.debut >= g.fin for g in gardes):
            gardes.append(t)
    return sorted(gardes, key=lambda t: t.debut)


def detecter(texte: str, contexte: str = "") -> list[Trouvaille]:
    """Lance tous les détecteurs par règles sur `texte`.

    `contexte` est placé devant le texte pour la recherche des mots (« date_naissance »
    en tête d'une colonne de tableau, par exemple) ; les positions rendues sont celles
    de `texte`, et rien n'est pris dans le contexte lui-même."""
    global _TOUS
    if _TOUS is None:
        _TOUS = reconnaisseurs_francais()
    prefixe = f"{contexte} : " if contexte else ""
    complet = prefixe + texte
    trouvailles = []
    for r in _TOUS:
        for t in r.trouver(complet):
            if t.debut >= len(prefixe):
                t.debut -= len(prefixe)
                t.fin -= len(prefixe)
                trouvailles.append(t)
    return garder_les_plus_surs(trouvailles)
