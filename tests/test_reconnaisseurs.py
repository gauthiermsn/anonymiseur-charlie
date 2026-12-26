"""Tests unitaires des détecteurs français par règles (sous-étape 3.1).

Lancer depuis la racine du projet :
    .venv\\Scripts\\python -m unittest tests.test_reconnaisseurs -v

Données fictives uniquement : numéros du corpus de test (clés calculées), exemples
d'IBAN publiés dans les normes (ECBS, banques centrales), téléphones dans les plages
réservées à la fiction (01 99 00 xx xx, 06 39 98 xx xx), e-mails en @example.com.
"""

import unittest

from app.moteur import validations as v
from app.moteur.reconnaisseurs import (ReconnaisseurAdresse, ReconnaisseurCivilite,
                                       ReconnaisseurContrat, ReconnaisseurDateNaissance,
                                       ReconnaisseurEmail, ReconnaisseurIBAN, ReconnaisseurNIR,
                                       ReconnaisseurNumFiscal, ReconnaisseurSIRET,
                                       ReconnaisseurTelephone, detecter)


def valeurs(reconnaisseur, texte):
    return [t.valeur for t in reconnaisseur.trouver(texte)]


def nir_corse(debut13: str) -> str:
    """Fabrique un NIR corse fictif avec sa clé (2A compte 19 dans le calcul)."""
    cle = 97 - int(debut13.replace("2A", "19")) % 97
    return f"{debut13}{cle:02d}"


class TestValidations(unittest.TestCase):
    def test_nir(self):
        self.assertTrue(v.cle_nir_valide("2 81 02 44 109 033 08"))
        self.assertTrue(v.cle_nir_valide("170097511200801"))
        self.assertFalse(v.cle_nir_valide("2 81 02 44 109 033 09"))
        self.assertTrue(v.cle_nir_valide(nir_corse("181022A109033")))

    def test_iban(self):
        for iban in ["FR14 2004 1010 0505 0001 3M02 606", "FR76 9999 3003 2156 7890 1234 564",
                     "BE68 5390 0754 7034", "LU28 0019 4006 4475 0000",
                     "CH93 0076 2011 6238 5295 7", "MC58 1122 2000 0101 2345 6789 030",
                     "DE89 3704 0044 0532 0130 00"]:
            self.assertTrue(v.cle_iban_valide(iban), iban)
        self.assertFalse(v.cle_iban_valide("FR76 9999 3003 2156 7890 1234 565"))
        self.assertFalse(v.cle_iban_valide("BE68 5390 0754 703"))  # trop court

    def test_luhn(self):
        self.assertTrue(v.cle_siren_siret_valide("812 345 676 00025"))
        self.assertTrue(v.cle_siren_siret_valide("793 456 120"))
        self.assertFalse(v.cle_siren_siret_valide("812 345 676 00026"))
        self.assertTrue(v.cle_siren_siret_valide("35600000000001"))  # La Poste : somme des chiffres ÷ 5


class TestNIR(unittest.TestCase):
    r = ReconnaisseurNIR()

    def test_formats(self):
        for nir in ["2 81 02 44 109 033 08", "2.72.03.69.266.045.15", "170097511200801",
                    nir_corse("181022A109033")]:
            t = self.r.trouver(f"NIR : {nir}.")
            self.assertEqual([x.valeur for x in t], [nir])
            self.assertEqual(t[0].a_verifier, "")

    def test_cle_fausse_bonne_forme(self):
        t = self.r.trouver("Numéro : 2 81 02 44 109 033 09")
        self.assertEqual(t[0].valeur, "2 81 02 44 109 033 09")
        self.assertEqual(t[0].a_verifier, "clé de contrôle fausse")

    def test_cle_fausse_mot_avant(self):
        # Mois 13 : mauvaise forme, mais « sécurité sociale » est écrit juste avant.
        t = self.r.trouver("N° de sécurité sociale : 1 47 13 31 555 078 46")
        self.assertEqual(len(t), 1)
        self.assertTrue(t[0].a_verifier)

    def test_mauvaise_forme_sans_mot(self):
        self.assertEqual(self.r.trouver("Référence 1 47 13 31 555 078 46"), [])


class TestIBAN(unittest.TestCase):
    r = ReconnaisseurIBAN()

    def test_pays(self):
        for iban in ["FR76 9999 3003 2156 7890 1234 564", "FR7699990001234567890123485",
                     "BE68 5390 0754 7034", "LU28 0019 4006 4475 0000",
                     "CH93 0076 2011 6238 5295 7", "MC58 1122 2000 0101 2345 6789 030"]:
            t = self.r.trouver(f"IBAN : {iban}.")
            self.assertEqual([x.valeur for x in t], [iban])
            self.assertEqual(t[0].a_verifier, "")

    def test_mot_en_majuscules_colle_apres(self):
        self.assertEqual(valeurs(self.r, "FR76 9999 3003 2156 7890 1234 564 TITULAIRE"),
                         ["FR76 9999 3003 2156 7890 1234 564"])

    def test_cle_fausse(self):
        t = self.r.trouver("Compte : FR76 9999 3003 2156 7890 1234 565")
        self.assertEqual(t[0].valeur, "FR76 9999 3003 2156 7890 1234 565")
        self.assertEqual(t[0].a_verifier, "clé de contrôle fausse")

    def test_pays_inconnu_ou_mauvaise_longueur(self):
        self.assertEqual(self.r.trouver("XX12 3456 7890 1234"), [])
        self.assertEqual(self.r.trouver("BE68 5390 0754 70"), [])


class TestSIRET(unittest.TestCase):
    r = ReconnaisseurSIRET()

    def test_valides(self):
        self.assertEqual([(t.type, t.valeur) for t in self.r.trouver(
            "SAS (SIRET 812 345 676 00025), SCI (SIREN 793 456 120), 81234567600025")],
            [("SIRET", "812 345 676 00025"), ("SIREN", "793 456 120"),
             ("SIRET", "81234567600025")])

    def test_cle_fausse_annoncee(self):
        t = self.r.trouver("SIRET : 812 345 676 00026")
        self.assertEqual(t[0].valeur, "812 345 676 00026")
        self.assertEqual(t[0].a_verifier, "clé de contrôle fausse")

    def test_cle_fausse_sans_mot(self):
        self.assertEqual(self.r.trouver("Dossier 812 345 676 00026 et 793 456 121"), [])

    def test_montant(self):
        self.assertEqual(self.r.trouver("Patrimoine : 793 456 120 €"), [])


class TestTelephone(unittest.TestCase):
    r = ReconnaisseurTelephone()

    def test_francais(self):
        for tel in ["06 39 98 12 34", "06.39.98.12.34", "0639985678", "01 99 00 23 45",
                    "+33 6 39 98 34 56", "+33 (0)6 39 98 23 45", "0033 6 39 98 12 34",
                    "06-39-98-12-34"]:
            self.assertEqual(valeurs(self.r, f"Tél. : {tel}."), [tel], tel)

    def test_etrangers(self):
        for tel in ["+352 621 123 456", "+32 470 12 34 56", "+41 79 123 45 67",
                    "+377 6 12 34 56 78", "0041 79 123 45 67"]:
            self.assertEqual(valeurs(self.r, f"Tél. : {tel}."), [tel], tel)

    def test_pas_un_telephone(self):
        for texte in ["PEA n° 00045 87120 33", "le 26/11/2026", "120 000 €", "ORIAS 99 000 123"]:
            self.assertEqual(self.r.trouver(texte), [], texte)


class TestEmail(unittest.TestCase):
    def test(self):
        self.assertEqual(valeurs(ReconnaisseurEmail(),
                                 "Écrire à jp.delatour@example.com, ou l.martin@example.com."),
                         ["jp.delatour@example.com", "l.martin@example.com"])


class TestAdresse(unittest.TestCase):
    r = ReconnaisseurAdresse()

    def test_voies(self):
        cas = {
            "demeurant 12 rue des Lilas, 69003 Lyon": "12 rue des Lilas",
            "9 RUE DE LA MONNAIE\n35000 RENNES": "9 RUE DE LA MONNAIE",
            "vit au 27 chemin des Vignes, 31500 Toulouse.": "27 chemin des Vignes",
            "Adresse : 14 allée des Platanes": "14 allée des Platanes",
            "au 3 bis avenue Victor-Hugo et souhaite": "3 bis avenue Victor-Hugo",
            "5 impasse des Mouettes 44000 Nantes": "5 impasse des Mouettes",
        }
        for texte, attendu in cas.items():
            self.assertEqual(valeurs(self.r, texte), [attendu], texte)

    def test_complement(self):
        self.assertEqual(valeurs(self.r, "Résidence Les Tilleuls - Bât. B, 12 rue des Lilas"),
                         ["12 rue des Lilas", "Résidence Les Tilleuls - Bât. B"])

    def test_pas_une_adresse(self):
        for texte in ["2 cours de piano par semaine", "3 places de parking",
                      "sa résidence principale au centre"]:
            self.assertEqual(self.r.trouver(texte), [], texte)


class TestDateNaissance(unittest.TestCase):
    r = ReconnaisseurDateNaissance()

    def test_avec_mot(self):
        cas = {
            "Madame Martin, née Dupont le 14 mars 1972 à Villeurbanne": "14 mars 1972",
            "M. Rose, 79 ans, né le 30/11/1947, veuf": "30/11/1947",
            "Date de naissance | 09/02/1981": "09/02/1981",
            "Date de naissance du partenaire | 17/05/1979": "17/05/1979",
            "Hélène (née le 1er octobre 1961)": "1er octobre 1961",
        }
        for texte, attendu in cas.items():
            self.assertEqual(valeurs(self.r, texte), [attendu], texte)

    def test_sans_mot(self):
        for texte in ["Rendez-vous le 26/11/2026.", "Lyon, le 12 novembre 2026",
                      "Laurent, né le 2 septembre 1970. Prochain point le 10 décembre 2026."]:
            self.assertNotIn("10 décembre 2026", valeurs(self.r, texte))
            self.assertNotIn("26/11/2026", valeurs(self.r, texte))
            self.assertNotIn("12 novembre 2026", valeurs(self.r, texte))

    def test_contexte_colonne(self):
        self.assertEqual([t.valeur for t in detecter("14/03/1972", contexte="date_naissance")],
                         ["14/03/1972"])
        self.assertEqual(detecter("14/03/1972", contexte="derniere_maj"), [])


class TestNumFiscal(unittest.TestCase):
    r = ReconnaisseurNumFiscal()

    def test(self):
        self.assertEqual(valeurs(self.r, "Numéro fiscal : 21 98 765 432 109"),
                         ["21 98 765 432 109"])
        self.assertEqual(self.r.trouver("Référence 21 98 765 432 109"), [])


class TestContrat(unittest.TestCase):
    r = ReconnaisseurContrat()

    def test_formes(self):
        for numero in ["AV-2019-004521", "PER-IND-77812", "CA-88 0142 557", "GV-55 018 472",
                       "CT 0045 2217 88", "PER 7781 2290", "0012 7745 213", "4455-0098-12",
                       "00045 87120 33", "201944587106"]:
            self.assertEqual(valeurs(self.r, f"Contrat : {numero} |"), [numero], numero)

    def test_court_avec_mot(self):
        self.assertEqual(valeurs(self.r, "Contrat n° 4589 2211"), ["4589 2211"])
        self.assertEqual(self.r.trouver("Dossier 4589 2211"), [])

    def test_pas_un_contrat(self):
        for texte in ["contrat de 1 200 000 € investi", "PEA 48 000 €", "ORIAS n° 99 000 123",
                      "69003 Lyon", "Rendement 4 500 000 euros", "compte 250 000 %"]:
            self.assertEqual(self.r.trouver(texte), [], texte)


class TestCivilite(unittest.TestCase):
    r = ReconnaisseurCivilite()

    def test_nom_sans_civilite(self):
        cas = {
            "Madame Camille MARTIN, née Dupont": ["Camille MARTIN"],
            "M. et Mme Dupont souhaitent": ["Dupont"],
            "Monsieur et Madame MARTIN": ["MARTIN"],
            "le compte de M. de La Tour : IBAN": ["de La Tour"],
            "M. Rose ne conduit plus": ["Rose"],
            "Mme LEFÈVRE Nathalie": ["LEFÈVRE Nathalie"],
        }
        for texte, attendu in cas.items():
            self.assertEqual(valeurs(self.r, texte), attendu, texte)

    def test_formule_de_politesse(self):
        self.assertEqual(self.r.trouver("Madame, Monsieur, veuillez agréer"), [])


class TestEnsemble(unittest.TestCase):
    def test_le_plus_sur_gagne(self):
        # L'IBAN contient des suites de chiffres : seul l'IBAN est gardé.
        t = detecter("IBAN FR76 9999 3003 2156 7890 1234 564 ; tél. 01 99 00 23 45")
        self.assertEqual([x.type for x in t], ["IBAN", "TEL"])

    def test_presidio(self):
        r = ReconnaisseurIBAN()
        resultat = r.analyze("Compte : FR76 9999 3003 2156 7890 1234 565", ["IBAN"])[0]
        self.assertEqual(resultat.entity_type, "IBAN")
        self.assertEqual(resultat.recognition_metadata["a_verifier"], "clé de contrôle fausse")


if __name__ == "__main__":
    unittest.main()
