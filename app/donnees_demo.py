"""Données de démonstration de l'étape 1, toutes FICTIVES (reprises de la maquette).

Elles seront remplacées par les vrais résultats du moteur aux étapes suivantes.
"""

DEMO = {
    "anonymiser": {
        "documents": [
            {"nom": "CR MAR-07 - Rendez-vous.pdf", "info": "1 page", "alerte": False},
            {"nom": "Avis d'imposition 2026.pdf", "info": "scanné · lu par OCR", "alerte": True},
        ],
        "nom_dossier": "MAR-07",
        "elements": [
            {"coche": True, "valeur": "Camille MARTIN", "variantes": "« Madame Martin », « Martin »",
             "type": "Personne", "code": "[CLIENT_1]", "passages": 6},
            {"coche": True, "valeur": "Paul MARTIN", "variantes": "« son conjoint Paul »",
             "type": "Personne", "code": "[CONJOINT_1]", "passages": 2},
            {"coche": True, "valeur": "camille.martin@exemple.fr", "variantes": "",
             "type": "E-mail", "code": "[EMAIL_1]", "passages": 2},
            {"coche": True, "valeur": "06 11 22 33 44", "variantes": "",
             "type": "Téléphone", "code": "[TEL_1]", "passages": 1},
            {"coche": True, "valeur": "12 rue Exemple, 75015 Paris", "variantes": "",
             "type": "Adresse", "code": "[ADRESSE_1]", "passages": 2},
            {"coche": True, "valeur": "FR76 3000 6000 0112 3456 7890 189", "variantes": "",
             "type": "IBAN", "code": "[IBAN_1]", "passages": 1},
            {"coche": True, "valeur": "Contrat n° 4589 2211", "variantes": "",
             "type": "N° de contrat", "code": "[CONTRAT_1]", "passages": 1},
            {"coche": False, "valeur": "Paris", "variantes": "", "a_verifier": "à vérifier : ville du cabinet ?",
             "type": "Lieu", "code": "[LIEU_1]", "passages": 3},
        ],
    },
    "reinjecter": {
        "dossier": {"nom": "MAR-07", "elements": 8, "cree_le": "11 déc. 2026"},
        "document": "DER - MAR-07 (rendu par Claude).docx",
        "codes_remplaces": 11,
        "elements_remplaces": 6,
        "code_inconnu": "[CLIENT_2]",
    },
    "dossiers": [
        {"nom": "MAR-07", "documents": 3, "elements": 8, "cree_le": "11 déc. 2026", "jours_restants": 30},
        {"nom": "DUP-01", "documents": 2, "elements": 5, "cree_le": "9 déc. 2026", "jours_restants": 28},
        {"nom": "LEF-12", "documents": 1, "elements": 4, "cree_le": "2 déc. 2026", "jours_restants": 21},
        {"nom": "BER-03", "documents": 4, "elements": 11, "cree_le": "20 nov. 2026", "jours_restants": 9},
    ],
    "reglages": {
        "types": [
            {"nom": "Personnes (noms, prénoms)", "actif": True},
            {"nom": "E-mails", "actif": True},
            {"nom": "Téléphones", "actif": True},
            {"nom": "Adresses", "actif": True},
            {"nom": "Dates de naissance", "actif": True},
            {"nom": "N° de sécurité sociale", "actif": True},
            {"nom": "IBAN et RIB", "actif": True},
            {"nom": "N° de contrat, de compte", "actif": True},
            {"nom": "SIREN, SIRET", "actif": True},
            {"nom": "Lieux (villes)", "actif": False},
            {"nom": "Montants", "actif": False},
            {"nom": "Employeurs", "actif": False},
        ],
        "jamais_masques": ["Thomas Patrimoine", "Thomas HIGADÈRE", "Generali", "Spirica", "AMF", "ORIAS"],
        "ocr": True,
        "bloquer_fuite": True,
        "duree_jours": 30,
        "durees_possibles": [7, 15, 30, 60, 90],
    },
}
