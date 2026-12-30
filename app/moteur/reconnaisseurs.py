"""Détecteurs français par règles (sous-étape 3.1) : tout ce qui n'est pas un nom seul.

NIR, IBAN (tous pays), RIB, SIREN/SIRET, téléphones (français et étrangers), e-mails,
adresses (code postal compris, la ville reste visible), dates de naissance, numéros de
contrat, de compte ou de client, numéro fiscal, pièces d'identité (passeport, carte
d'identité, titre de séjour), et civilité + nom (« Madame Martin » : seul le nom est
masqué, la civilité reste visible ; un titre comme « Monsieur le Directeur » n'est pas un nom).

Un code ISIN valide (fonds, actions) n'est jamais masqué.

Règle des clés de contrôle (NIR, IBAN, SIREN/SIRET) :
- clé juste : masqué ;
- clé fausse : masqué, coché, et marqué « à vérifier » si le numéro a la bonne forme
  (NIR, IBAN) ou si son nom est écrit juste avant (« IBAN », « sécurité sociale »,
  « SIRET »...) ; une suite de 9 ou 14 chiffres à la clé fausse, sans ce mot, reste visible.

Aucune exception propre à un cabinet n'est codée ici : c'est le rôle de la liste
« jamais masqués » (sous-étape 3.4).

Chaque détecteur a une méthode `trouver(texte)` utilisable seule (tests unitaires,
sans charger spaCy) ; `analyze` la branche dans Presidio. `detecter(texte, contexte, nlp)`
lance tous les détecteurs, ajoute les personnes trouvées par spaCy si `nlp` est donné
(sous-étape 3.2, voir personnes.py) et garde, quand deux résultats se chevauchent, le plus sûr.
"""

import re
import unicodedata
from dataclasses import dataclass
from datetime import date

from presidio_analyzer import EntityRecognizer, RecognizerResult

from app.moteur.validations import (LONGUEURS_IBAN, chiffres, cle_iban_valide, cle_nir_valide,
                                    cle_rib_valide, cle_siren_siret_valide, isin_valide)


@dataclass
class Trouvaille:
    type: str
    debut: int
    fin: int
    valeur: str
    score: float
    a_verifier: str = ""  # raison, vide si rien à vérifier
    coche: bool = True    # décoché : montré au CGP, mais pas masqué tant qu'il ne le coche pas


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
                             recognition_metadata={"a_verifier": t.a_verifier, "coche": t.coche})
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


# Civilités (utilisées par les dates de naissance et par « civilité + nom »).
CIVILITE = (r"(?:(?i:monsieur|madame|mademoiselle|messieurs|mesdames|mmes|mme\.?|mlle\.?|"
            r"melle\.?)|MM\.?|Mr\.?|MR\.?|M\.|M(?=[ \u00a0][A-ZÀ-Ý])|Maître|MAÎTRE|Docteur|"
            r"DOCTEUR|Me|Dr\.?|DR\.?|Pr\.?|PR\.)")
# « veuve » reste visible, comme une civilité : « Madame veuve [CLIENT_1] ».
VEUVE = r"(?i:veuve|vve\.?|veuf)"

# ---------------------------------------------------------------------------
# Adresses : numéro + voie + nom, puis le code postal s'il suit (« [ADRESSE_1] Lyon » :
# la ville reste visible) ; complément (« Résidence Les Tilleuls - Bât. B »), lieu-dit,
# boîte postale, et code postal seul en début de ligne ou annoncé (« Code postal »).
# ---------------------------------------------------------------------------

VOIES = (r"rue|avenue|av\.|boulevard|bd|place|pl\.|all[ée]e|impasse|imp\.|chemin|ch\.|route|"
         r"rte|quai|cours|square|sq|passage|cit[ée]|lotissement|lieu-dit|voie|sentier|faubourg|"
         r"fg|rond-point|esplanade|promenade|villa|hameau|parvis|mail|mont[ée]e|traverse|"
         r"ruelle|venelle|clos|r[ée]sidence|r[ée]s\.|domaine")
# « 18 Grande Rue » : un adjectif avant la voie ; la voie est alors le nom lui-même.
ADJECTIFS_VOIE = r"(?:Grande?|Petite?|Vieille|Vieux|Ancienne?|Haute?|Basse?|Nouvelle?|Grand['’])"
PARTICULES = r"(?:des|de|du|les|la|le|aux|au|à|en|sur|sous|et)"
MOT_PROPRE = r"(?:[dlDL]['’])?[A-ZÀ-ÖØ-Ý0-9][\w'’\-]*\.?"
NOM_LIEU = rf"(?:{ESPACE}+(?:(?:de|du|des|d['’]|de la){ESPACE}+)?[A-ZÀ-Ý][\w'’\-]*)"


class ReconnaisseurAdresse(ReconnaisseurFrancais):
    TYPE = "ADRESSE"
    VOIE = re.compile(
        rf"(?<![\w,.])\d{{1,4}}(?:{ESPACE}?(?:bis|ter|quater|[A-Da-d])\b)?,?{ESPACE}+"
        rf"(?:(?P<adj>{ADJECTIFS_VOIE}){ESPACE}?)?(?:{VOIES})\.?(?![\w])", re.IGNORECASE)
    MOT = re.compile(rf"{ESPACE}+({PARTICULES}(?={ESPACE})|{MOT_PROPRE})", re.IGNORECASE)
    PROPRE = re.compile(MOT_PROPRE)
    CODE_POSTAL = re.compile(r"\d{5}\.?$")
    COMPLEMENT = re.compile(
        r"(?<![\w])(?:Résidence|RÉSIDENCE|Residence|Immeuble|IMMEUBLE|Lotissement|"
        rf"Lieu-dit|Lieudit|LIEU-DIT|Hameau|Domaine|Villa|VILLA|Mas|MAS|Chalet|Bastide)"
        rf"{NOM_LIEU}{{1,4}}"
        rf"(?:{ESPACE}*[-,]{ESPACE}*(?:Bât(?:iment)?\.?|Esc(?:alier)?\.?|Appt\.?|Appartement|"
        rf"Porte){ESPACE}*[A-Z0-9]{{1,4}}\b)*")
    BOITE = re.compile(rf"(?<![\w])(?:BP|B\.P\.|CS|TSA|Bo[îi]te postale){ESPACE}*\d{{1,6}}(?![\w])")
    # Voie sans numéro (« route de la Plage ») : prise seulement si un code postal suit,
    # sur la même ligne ou la suivante (sinon « la route de Lyon » serait masquée).
    SANS_NUMERO = re.compile(rf"(?<![\w])(?:{VOIES})\.?(?![\w])", re.IGNORECASE)
    # Complément après la voie : « , appt 14 », « - Bât. B », « 3e étage ».
    SUITE_COMPLEMENT = re.compile(
        rf"{ESPACE}*[,\-–]?{ESPACE}*(?:(?:appt|apt|app|appartement|bât(?:iment)?|bat|"
        rf"esc(?:alier)?|[ée]tage|porte|logement|lot)\.?{ESPACE}*(?:n°{ESPACE}*)?[A-Z0-9]{{1,4}}"
        rf"|\d{{1,2}}(?:e|er|ème|eme){ESPACE}+[ée]tage)(?![\w])", re.IGNORECASE)
    # Code postal juste après l'adresse : « , 69003 », « - 69003 », ou à la ligne.
    SUITE_CP = re.compile(rf"{ESPACE}*[,\-–]?{ESPACE}*\n?{ESPACE}*(\d{{5}})(?![\w])")
    # Entre deux morceaux d'une même adresse : virgule, tiret ou retour à la ligne.
    JOINTURE = re.compile(rf"{ESPACE}*[,\-–]?{ESPACE}*\n?{ESPACE}*")
    # Code postal seul : en début de ligne ou de cellule, suivi d'une ville.
    CP_SEUL = re.compile(rf"(?:^|(?<=[|;\n]))[ \u00a0]*(\d{{5}})(?={ESPACE}+[A-ZÀ-Ý])", re.M)
    CP_ANNONCE = re.compile(r"(?<![\w])\d{5}(?![\w])")
    MOTS_CP = re.compile(r"code.postal|\bcp\b")

    def _avec_code_postal(self, texte, fin):
        """Ajoute les compléments (« appt 14 ») puis le code postal qui suivent."""
        while s := self.SUITE_COMPLEMENT.match(texte, fin):
            fin = s.end()
        s = self.SUITE_CP.match(texte, fin)
        return s.end(1) if s else fin

    def _fin_du_nom(self, texte, fin):
        """Fin du nom de la voie (dernier mot propre), ou None s'il n'y en a pas."""
        mots, fin_propre = 0, None
        while mots < 7:
            s = self.MOT.match(texte, fin)
            if not s:
                break
            mot = s.group(1)
            if self.CODE_POSTAL.match(mot):  # le code postal est ajouté plus bas
                break
            # Un mot qui commence par une majuscule ou un chiffre est un mot du nom ;
            # une particule (« de la ») n'est gardée que si un vrai mot suit.
            if not re.fullmatch(PARTICULES, mot, re.IGNORECASE):
                if not self.PROPRE.fullmatch(mot):
                    break
                fin_propre = s.end()
            fin, mots = s.end(), mots + 1
        if fin_propre and texte[fin_propre - 1] == "." \
                and not re.search(r"\b\w{1,4}\.$", texte[:fin_propre]):
            fin_propre -= 1  # point final de la phrase, pas une abréviation
        return fin_propre

    def trouver(self, texte):
        resultats = []
        for m in self.VOIE.finditer(texte):
            fin = self._fin_du_nom(texte, m.end())
            if fin or m.group("adj"):
                fin = self._avec_code_postal(texte, fin or m.end())
                resultats.append(self._trouvaille(texte, m.start(), fin, 0.85))
        for m in self.SANS_NUMERO.finditer(texte):
            if any(r.debut <= m.start() < r.fin for r in resultats):
                continue
            fin = self._fin_du_nom(texte, m.end())
            if fin:
                avec_cp = self._avec_code_postal(texte, fin)
                cp = self.SUITE_CP.search(texte, fin, avec_cp)
                if cp and avec_cp > fin:
                    resultats.append(self._trouvaille(texte, m.start(), avec_cp, 0.75))
        for motif, score in ((self.COMPLEMENT, 0.8), (self.BOITE, 0.8)):
            for m in motif.finditer(texte):
                resultats.append(self._trouvaille(
                    texte, m.start(), self._avec_code_postal(texte, m.end()), score))
        for m in self.CP_SEUL.finditer(texte):
            resultats.append(self._trouvaille(texte, *m.span(1), 0.6))
        for m in self.CP_ANNONCE.finditer(texte):
            if mot_avant(texte, m.start(), self.MOTS_CP, fenetre=25):
                resultats.append(self._trouvaille(texte, *m.span(), 0.6))
        # Un même code postal peut être vu deux fois : on ne garde que le plus long.
        resultats = garder_les_plus_surs(resultats)
        # Morceaux qui se suivent (« Villa Mon Repos, route de la Plage, 83120 ») : une
        # seule adresse.
        fusion = []
        for r in resultats:
            precedent = fusion[-1] if fusion else None
            if precedent and self.JOINTURE.fullmatch(texte, precedent.fin, r.debut):
                fusion[-1] = self._trouvaille(texte, precedent.debut, r.fin,
                                              max(precedent.score, r.score))
            else:
                fusion.append(r)
        return fusion


# ---------------------------------------------------------------------------
# Dates de naissance : une date n'est prise que si « né(e) le », « naissance », « DDN »...
# la précède. Une date entre parenthèses juste après un nom est prise « à vérifier ».
# ---------------------------------------------------------------------------

MOIS = (r"janvier|janv\.?|f[ée]vrier|f[ée]vr?\.?|mars|avril|avr\.?|mai|juin|juillet|juil\.?|"
        r"ao[uû]t|septembre|sept\.?|octobre|oct\.?|novembre|nov\.?|d[ée]cembre|d[ée]c\.?")
DATE = (rf"(?:0?[1-9]|[12]\d|3[01])[/.\-](?:0?[1-9]|1[0-2])[/.\-](?:(?:19|20)\d{{2}}|\d{{2}})"
        rf"|(?:19|20)\d{{2}}-(?:0[1-9]|1[0-2])-(?:0[1-9]|[12]\d|3[01])"
        rf"|(?:1er|0?[1-9]|[12]\d|3[01]){ESPACE}+(?:{MOIS}){ESPACE}+(?:19|20)\d{{2}}"
        rf"|(?:{MOIS}){ESPACE}+(?:19|20)\d{{2}}")
AGE_MINIMUM = 14  # une date entre parenthèses plus récente n'est pas une date de naissance


class ReconnaisseurDateNaissance(ReconnaisseurFrancais):
    TYPE = "DATE_NAISSANCE"
    MOTIF = re.compile(rf"(?<![\w/.\-])(?:{DATE})(?![\w/])", re.IGNORECASE)
    MOTS = re.compile(r"(?<!\w)(?:née?s?|née?\(e\)|ddn|d\.d\.n\.?)(?!\w)|naiss|anniversaire",
                      re.IGNORECASE)
    # Jour et mois sans l'année (« anniversaire le 12 février ») : à vérifier.
    SANS_ANNEE = re.compile(rf"(?<![\w/.\-])(?:1er|0?[1-9]|[12]\d|3[01]){ESPACE}+(?:{MOIS})"
                            rf"(?![\w])(?!{ESPACE}*(?:19|20)?\d{{2}}(?!\d))", re.IGNORECASE)
    # Deuxième date reliée à une date de naissance : « nés le 4 mai 1961 et le 9 juin 1963 ».
    LIEN = re.compile(rf"{ESPACE}*(?:,|et|ou|&){ESPACE}*(?:(?:le|en){ESPACE}+)?", re.IGNORECASE)
    COUPURE = re.compile(rf"(?:{DATE})|[.!?;](?:\s|$)", re.IGNORECASE)
    PARENTHESE = re.compile(rf"\({ESPACE}*({DATE}){ESPACE}*\)", re.IGNORECASE)
    # Un vrai nom juste avant : civilité + nom, Prénom Nom, ou NOM en majuscules.
    NOM_AVANT = re.compile(
        rf"(?:(?<![\w.]){CIVILITE}{ESPACE}+[A-ZÀ-Ý][\w'’\-]+"
        rf"|[A-ZÀ-Ý][\w'’\-]+{ESPACE}+[A-ZÀ-Ý][\w'’\-]+"
        rf"|(?<![\w])[A-ZÀ-Ý][A-ZÀ-Ý'’\-]+){ESPACE}*$")

    @staticmethod
    def annee(date: str) -> int:
        quatre = re.search(r"(?:19|20)\d{2}", date)
        if quatre:
            return int(quatre.group())
        return 1900 + int(date[-2:])

    def _annoncee(self, texte, debut):
        """Vrai si « né(e) », « naissance », « DDN »... est juste avant (même phrase)."""
        avant = texte[max(0, debut - 45):debut]
        mots = list(self.MOTS.finditer(avant))
        # Le mot doit être proche, sans autre date ni fin de phrase entre les deux.
        return bool(mots) and not self.COUPURE.search(avant[mots[-1].end():])

    def trouver(self, texte):
        resultats = []
        for m in self.MOTIF.finditer(texte):
            precedente = resultats[-1] if resultats else None
            if self._annoncee(texte, m.start()) or (
                    precedente and self.LIEN.fullmatch(texte, precedente.fin, m.start())):
                resultats.append(self._trouvaille(texte, *m.span(), 0.95))
        for m in self.SANS_ANNEE.finditer(texte):
            if self._annoncee(texte, m.start()):
                resultats.append(self._trouvaille(texte, *m.span(), 0.6, "date sans l'année"))
        limite = date.today().year - AGE_MINIMUM
        for m in self.PARENTHESE.finditer(texte):
            if any(r.debut == m.start(1) for r in resultats):
                continue
            if self.NOM_AVANT.search(texte, 0, m.start()) and self.annee(m.group(1)) <= limite:
                resultats.append(self._trouvaille(texte, *m.span(1), 0.6,
                                                  "date entre parenthèses après un nom"))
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
# RIB français : banque (5) + guichet (5) + compte (11) + clé (2).
# ---------------------------------------------------------------------------

class ReconnaisseurRIB(ReconnaisseurFrancais):
    TYPE = "RIB"
    MOTIF = re.compile(rf"(?<![\w])(\d{{5}})({ESPACE}?)(\d{{5}}){ESPACE}?([0-9A-Z]{{11}})"
                       rf"{ESPACE}?(\d{{2}})(?![\w])")
    MOTS = re.compile(r"\brib\b|identite bancaire|compte")

    def trouver(self, texte):
        resultats = []
        for m in self.MOTIF.finditer(texte):
            banque, espace, guichet, compte, cle = m.groups()
            if cle_rib_valide(banque, guichet, compte, cle):
                resultats.append(self._trouvaille(texte, *m.span(), 1.0))
            elif espace or mot_avant(texte, m.start(), self.MOTS):
                # Bonne forme (blocs séparés) ou « RIB » juste avant : masqué, à vérifier.
                resultats.append(self._trouvaille(texte, *m.span(), 0.8,
                                                  "clé de contrôle fausse"))
        return resultats


# ---------------------------------------------------------------------------
# Pièces d'identité : passeport, carte d'identité, titre de séjour.
# ---------------------------------------------------------------------------

class ReconnaisseurPieceIdentite(ReconnaisseurFrancais):
    TYPE = "PIECE_IDENTITE"
    MOTS = re.compile(r"passeport|carte d.identite|\bcni\b|carte nationale|titre de sejour|"
                      r"carte de sejour|piece d.identite|\bagdref\b|permis de conduire|"
                      r"numero etranger|n° etranger")
    # Un bloc de 8 à 12 lettres majuscules et chiffres, ou des chiffres en groupes.
    NUMERO = re.compile(r"(?<![\w\-])(?:[A-Z0-9]{8,12}|\d+(?:[ \u00a0]\d+){1,4})(?![\w\-])")
    PASSEPORT = re.compile(r"(?<![\w\-])\d{2}[A-Z]{2}\d{5}(?![\w\-])")

    def trouver(self, texte):
        resultats = []
        for m in self.NUMERO.finditer(texte):
            n = chiffres(m.group())
            if 8 <= len(n) <= 12 and sum(c.isdigit() for c in n) >= 2 \
                    and mot_avant(texte, m.start(), self.MOTS, fenetre=35):
                resultats.append(self._trouvaille(texte, *m.span(), 0.9))
        for m in self.PASSEPORT.finditer(texte):
            if not any(r.debut == m.start() for r in resultats):
                resultats.append(self._trouvaille(texte, *m.span(), 0.6,
                                                  "forme d'un n° de passeport, sans le mot"))
        return resultats


# ---------------------------------------------------------------------------
# Numéros de contrat, de compte ou de client
# ---------------------------------------------------------------------------

class ReconnaisseurContrat(ReconnaisseurFrancais):
    """Trois formes :
    - lettres + chiffres : « AV-2019-004521 », « PER 7781 2290 », « CA-88 0142 557 » ;
    - un bloc de majuscules et de chiffres mêlés : « P0098812 », « 7H-55120 » (au moins
      4 chiffres si un mot comme « réf. » ou « police » est juste avant, 8 sinon) ;
    - groupes de chiffres : au moins 10 chiffres, ou 6 si un mot comme « contrat »,
      « compte », « police », « client », « réf. » est juste avant.
    Un nombre suivi de « € », « euros », « % » ou « ans » n'est jamais pris."""

    TYPE = "CONTRAT"
    # « AV-2019-004521 », « GF/2021/0045 » (le « / » est admis, mais pas une date).
    LETTRES = re.compile(rf"(?<![\w\-/])[A-Z]{{2,4}}(?:-[A-Z]{{2,4}})?[ \-/]?(?P<num>\d(?:[\d]|"
                         r"[ \u00a0\u202f.\-/]?\d)*)(?![\w\-/])")
    DATE_SEULE = re.compile(rf"(?:{DATE})$", re.IGNORECASE)
    MELANGE = re.compile(r"(?<![\w\-])(?=[A-Z0-9\-]*[A-Z])(?=[A-Z0-9\-]*\d)"
                         r"[A-Z0-9](?:[A-Z0-9]|-(?=[A-Z0-9]))*(?![\w\-])")
    CHIFFRES = re.compile(rf"(?<![\w.,/\-])\d+(?:[ \u00a0\-]\d+)*(?![\w,/]|\.\d)")
    MOTS = re.compile(r"contrat|police|adhesion|compte|reference|\bref\b|\bpea\b|\bper\b|"
                      r"livret|souscription|assurance vie|client|dossier|adherent|societaire|"
                      r"abonne")

    def trouver(self, texte):
        resultats = []

        def deja_pris(m):
            return any(r.debut <= m.start() < r.fin for r in resultats)

        for m in self.LETTRES.finditer(texte):
            if len(chiffres(m.group()).lstrip("ABCDEFGHIJKLMNOPQRSTUVWXYZ")) >= 5 \
                    and not suivi_d_un_montant(texte, m.end()) \
                    and not self.DATE_SEULE.match(m.group("num")):
                resultats.append(self._trouvaille(texte, *m.span(), 0.6))
        for m in self.MELANGE.finditer(texte):
            n = sum(c.isdigit() for c in m.group())
            if deja_pris(m) or len(m.group()) > 20:
                continue
            if n >= 8 or (n >= 4 and mot_avant(texte, m.start(), self.MOTS, fenetre=30)):
                resultats.append(self._trouvaille(texte, *m.span(), 0.5))
        for m in self.CHIFFRES.finditer(texte):
            if deja_pris(m):
                continue
            n = len(chiffres(m.group()))
            if suivi_d_un_montant(texte, m.end()) or n > 20:
                continue
            if n >= 10 or (n >= 6 and mot_avant(texte, m.start(), self.MOTS, fenetre=30)):
                resultats.append(self._trouvaille(texte, *m.span(), 0.5))
        return resultats


# ---------------------------------------------------------------------------
# Civilité + nom : « Madame Martin », « M. et Mme Dupont », « Mr Durand », « Mme. Durand ».
# La civilité reste visible : seul le nom est pris. Un titre (« Madame la Présidente »,
# « Monsieur le Directeur ») n'est pas un nom. Un nom en minuscules (« monsieur durand »)
# est pris « à vérifier ».
# ---------------------------------------------------------------------------

PARTICULES_NOM = {"de", "du", "des", "d'", "d’", "van", "von", "da", "di"}
ARTICLES = {"le", "la", "les", "l'", "l’"}
TITRES_FONCTION = {
    "president", "presidente", "directeur", "directrice", "maire", "ministre", "juge",
    "prefet", "prefete", "procureur", "procureure", "conseiller", "conseillere", "batonnier",
    "batonniere", "notaire", "professeur", "professeure", "docteur", "recteur", "rectrice",
    "doyen", "doyenne", "depute", "deputee", "senateur", "senatrice", "commissaire", "gerant",
    "gerante", "tresorier", "tresoriere", "secretaire", "responsable", "chef", "cheffe",
    "administrateur", "administratrice", "inspecteur", "inspectrice", "general", "generale",
    "colonel", "capitaine", "abbe", "cure", "ambassadeur", "ambassadrice", "consul", "delegue",
    "deleguee", "avocat", "avocate", "expert", "experte", "comptable", "liquidateur",
    "liquidatrice", "mandataire", "huissier", "huissiere", "redacteur", "redactrice", "vice",
}
# Mots courants qui suivent souvent une civilité en minuscules : ce ne sont pas des noms.
MOTS_COURANTS = set("""
a ai as avait aura est etait sera serait sont ont et ou mais donc or ni car ne n y en
un une des du de d au aux se s sa son ses leur leurs vous nous il elle ils elles on qui que
quoi dont pour par sur sous avec sans dans chez vers entre contre ce cet cette ces votre
notre vos nos tout tous toute aussi egalement deja encore bien tres plus moins pas jamais
toujours ici lors apres avant depuis pendant selon comme si oui non merci bonjour
souhaite souhaitent souhaiterait veut veulent voudrait desire aimerait pense dit indique
precise explique demande confirme signale travaille habite vit part prend recoit envisage
prevoit fait peut doit va vient reste possede detient dispose percoit gagne verse investit
achete vend etait avait sait connait prefere accepte refuse rappelle viendra
""".split())


# Colonne de tableau dont chaque cellule est un nom (le nom de la colonne est le contexte).
COLONNE_NOM = re.compile(r"(?<![a-z])(?:noms?|prenoms?|conjoint|client|titulaire|enfants?|"
                         r"beneficiaires?|souscripteur|epou(?:x|se)|nom_\w+|\w+_nom)(?![a-z])")
CELLULE_NOM = re.compile(r"[^\W\d_][\w'’\- .]{1,60}")


def cellule_nom(texte: str, contexte: str) -> list[Trouvaille]:
    """Cellule courte, sans chiffre ni @, sous une colonne « nom », « prénom »... : un nom."""
    if not contexte or not COLONNE_NOM.search(plier(contexte).replace(" ", "_")):
        return []
    valeur = texte.strip()
    if not CELLULE_NOM.fullmatch(valeur) or len(valeur.split()) > 5:
        return []
    debut = texte.index(valeur)
    return [Trouvaille("PERSONNE", debut, debut + len(valeur), valeur, 0.8)]


class ReconnaisseurCivilite(ReconnaisseurFrancais):
    """Le nom est pris en entier : prénom composé, particules (« Marie-Hélène de
    Saint-Aubin », « de la Tour »), deux noms après une civilité au pluriel (« Mmes Durand
    et Roche »), nom de naissance ou d'épouse (« née Roche », « épouse Durand »).
    « veuve » reste visible, comme la civilité (« Madame veuve [CLIENT_1] »)."""

    TYPE = "PERSONNE"
    CIVILITES = re.compile(rf"(?<![\w.]){CIVILITE}(?:{ESPACE}+(?:et|ou|&){ESPACE}+{CIVILITE})*"
                           rf"(?:{ESPACE}+{VEUVE})?(?={ESPACE})")
    # Mots qui annoncent un autre nom de la même personne, ou son conjoint.
    AUTRE_NOM = re.compile(rf"(?<![\w])(?i:née?|ép\.|épouse|époux|{VEUVE})(?={ESPACE}+[A-ZÀ-Ý])")
    PLURIEL = re.compile(r"(?i:messieurs|mesdames|mmes)|MM\.?")
    MINUSCULES_PERMISES = re.compile(r"(?i:monsieur|madame|mademoiselle|mme\.?|mlle\.?|melle\.?)$")
    SUITE_DE_NOMS = re.compile(rf"(?:,|{ESPACE}+(?:et|&)){ESPACE}+(?=[A-ZÀ-Ý])")
    MOT = re.compile(rf"{ESPACE}+([^\W\d_][\w'’\-]*\.?)")
    TITRES = re.compile(rf"(?:{CIVILITE}|{VEUVE})$")
    ARTICLE_APRES_PARTICULE = re.compile(rf"{ESPACE}+(?:(?i:la|le){ESPACE}+)?(?:[dl]['’])?[A-ZÀ-Ý]")

    def lire_nom(self, texte, fin, minuscules=False):
        """Lit le nom qui commence après `fin`.

        Renvoie une Trouvaille, « titre » (« Madame la Présidente » n'est pas un nom) ou None."""
        debut, dernier_propre, apres_particule = None, None, False
        for i in range(6):
            s = self.MOT.match(texte, fin)
            if not s or self.TITRES.match(s.group(1)):
                break
            mot = s.group(1)
            plie = plier(mot.rstrip("."))
            if mot[0].isupper() or re.match(r"[dl]['’][A-ZÀ-Ý]", mot):
                if plie in TITRES_FONCTION:
                    return "titre"  # « Monsieur le Directeur », « Madame Présidente »
                if debut is None:
                    debut = s.start(1)
                dernier_propre = s.end()
                if mot.endswith(".") and len(mot) > 2:
                    dernier_propre -= 1  # « Fabre. » : fin de phrase, pas une initiale
                    break
                apres_particule = False
            elif i == 0 and plie in ARTICLES:
                return "titre"  # « Madame la Présidente »
            elif plie in PARTICULES_NOM or (apres_particule and plie in ARTICLES):
                # « de La Tour », « de la Tour », « Marie-Hélène de Saint-Aubin » : une
                # particule n'est gardée que si un mot à majuscule suit.
                if not self.ARTICLE_APRES_PARTICULE.match(texte, s.end()):
                    break
                if debut is None:
                    debut = s.start(1)
                apres_particule = True
            elif i == 0 and minuscules:
                # Nom en minuscules : « monsieur durand » (un seul mot, pas un mot courant).
                if mot.isalpha() and len(mot) >= 3 and plie not in MOTS_COURANTS:
                    return self._trouvaille(texte, s.start(1), s.end(), 0.5, "nom en minuscules")
                return None
            else:
                break
            fin = s.end()
        if debut is None or not dernier_propre:
            return None
        return self._trouvaille(texte, debut, dernier_propre, 0.7)

    def trouver(self, texte):
        resultats = []
        for m in self.CIVILITES.finditer(texte):
            derniere = re.split(rf"{ESPACE}+(?:et|ou|&){ESPACE}+", m.group())[-1]
            nom = self.lire_nom(texte, m.end(),
                               minuscules=bool(self.MINUSCULES_PERMISES.match(derniere)))
            if not isinstance(nom, Trouvaille):
                continue
            resultats.append(nom)
            # « Mmes Durand et Roche », « MM. Durand, Roche et Petit » : chaque nom est pris.
            if self.PLURIEL.match(m.group()):
                while s := self.SUITE_DE_NOMS.match(texte, nom.fin):
                    nom = self.lire_nom(texte, s.end() - 1)
                    if not isinstance(nom, Trouvaille):
                        break
                    resultats.append(nom)
        for m in self.AUTRE_NOM.finditer(texte):
            nom = self.lire_nom(texte, m.end())
            if isinstance(nom, Trouvaille) and plier(nom.valeur) not in ARTICLES \
                    and not re.fullmatch(MOIS, nom.valeur, re.IGNORECASE):
                resultats.append(nom)
        # Un même nom peut être lu deux fois (« Madame veuve Durand ») : une seule fois.
        uniques = {(r.debut, r.fin): r for r in resultats}
        return sorted(uniques.values(), key=lambda r: r.debut)


# ---------------------------------------------------------------------------
# Tous les détecteurs ensemble
# ---------------------------------------------------------------------------

def reconnaisseurs_francais() -> list[ReconnaisseurFrancais]:
    return [ReconnaisseurNIR(), ReconnaisseurIBAN(), ReconnaisseurRIB(), ReconnaisseurSIRET(),
            ReconnaisseurTelephone(), ReconnaisseurEmail(), ReconnaisseurAdresse(),
            ReconnaisseurDateNaissance(), ReconnaisseurNumFiscal(),
            ReconnaisseurPieceIdentite(), ReconnaisseurContrat(), ReconnaisseurCivilite()]


_TOUS = None
ISIN = re.compile(r"(?<![\w])[A-Z]{2}[A-Z0-9]{9}\d(?![\w])")


def garder_les_plus_surs(trouvailles: list[Trouvaille]) -> list[Trouvaille]:
    """Quand deux résultats se chevauchent, on garde le plus sûr (puis le plus long)."""
    gardes = []
    for t in sorted(trouvailles, key=lambda t: (-t.score, -(t.fin - t.debut), t.debut)):
        if all(t.fin <= g.debut or t.debut >= g.fin for g in gardes):
            gardes.append(t)
    return sorted(gardes, key=lambda t: t.debut)


def codes_isin(texte: str) -> list[tuple[int, int]]:
    """Positions des codes ISIN valides : un fonds n'est pas une donnée personnelle."""
    return [m.span() for m in ISIN.finditer(texte) if isin_valide(m.group())]


def detecter(texte: str, contexte: str = "", nlp=None) -> list[Trouvaille]:
    """Lance tous les détecteurs sur `texte` : les règles, et spaCy si `nlp` est donné.

    `contexte` est placé devant le texte pour la recherche des mots (« date_naissance »
    en tête d'une colonne de tableau, par exemple) ; les positions rendues sont celles
    de `texte`, et rien n'est pris dans le contexte lui-même.
    Un code ISIN valide n'est jamais masqué. Les noms sont combinés par
    `personnes.assembler` (le plus long gagne ; un autre type gagne sur sa partie)."""
    from app.moteur import personnes

    spans = personnes.spans_spacy(nlp, texte) if nlp is not None else []
    proteges = codes_isin(texte)
    spans = [s for s in spans if not any(s[0] < f and s[1] > d for d, f in proteges)]
    return personnes.assembler(texte, detecter_regles(texte, contexte), spans)


def detecter_regles(texte: str, contexte: str = "") -> list[Trouvaille]:
    """Résultats bruts des détecteurs par règles (avant le choix entre chevauchements)."""
    global _TOUS
    if _TOUS is None:
        _TOUS = reconnaisseurs_francais()
    prefixe = f"{contexte} : " if contexte else ""
    complet = prefixe + texte
    proteges = codes_isin(complet)
    trouvailles = []
    for r in _TOUS:
        for t in r.trouver(complet):
            if t.debut < len(prefixe):
                continue
            if any(t.debut < fin and t.fin > debut for debut, fin in proteges):
                continue
            t.debut -= len(prefixe)
            t.fin -= len(prefixe)
            trouvailles.append(t)
    return trouvailles + cellule_nom(texte, contexte)
