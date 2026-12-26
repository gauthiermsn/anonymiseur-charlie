# Corpus de test fictif

Fabriqué par `tests/generer_corpus.py` : ne pas modifier les fichiers à la main, modifier le
script puis relancer `.venv\Scripts\python -m tests.generer_corpus`.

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
| `A01_compte_rendu_martin.docx` | A - Martin | 38 | nom coupé en plusieurs « runs » Word ; nom dans un tableau ; nom en majuscules ; nom seul (« Martin », « MARTIN ») ; couple « M. et Mme » ; « née Dupont » ; enfants du couple ; nom dans l'en-tête et le pied de page ; nom dans l'auteur du fichier (métadonnées) ; téléphone en +33 ; IBAN avec espaces ; « Saint-Martin-d'Hères » et « Martinique » à garder ; « avenue Victor-Hugo » (cabinet) à garder alors que Hugo est un enfant ; société au nom du client (« SCI Martin Famille ») |
| `A02_lettre_mission_martin.docx` | A - Martin | 15 | adresse sur plusieurs lignes ; dates de naissance au format jj/mm/aaaa ; noms dans le tableau des signatures ; nom dans le pied de page et le titre du fichier ; en-tête du cabinet (ORIAS, adresse) à garder ; SIREN du cabinet à garder |
| `A03_der_martin.pdf` | A - Martin | 6 | beaucoup de mentions réglementaires à garder (ORIAS, AMF, ACPR, CNCGP, assureurs) ; nom du client dans le pied de page de chaque page ; nom dans les métadonnées PDF ; téléphone et e-mail du cabinet à garder |
| `A04_rapport_adequation_martin.pdf` | A - Martin | 10 | noms de fonds et d'assureurs à garder ; téléphone avec des points ; âges, montants et pourcentages à garder ; nom dans l'en-tête de chaque page ; nom dans les métadonnées PDF (auteur) ; « Saint-Martin-d'Hères » à garder |
| `A05_avis_imposition_martin_scanne.pdf` | A - Martin | 8 | PDF scanné : aucun texte, il faut l'OCR ; noms inversés en majuscules (« MARTIN Camille ») ; adresse en majuscules ; numéros fiscaux et référence de l'avis ; montants à garder |
| `A06_notes_rdv_martin.txt` | A - Martin | 17 | tout en minuscules (« camille martin », « mme martin », « léa ») ; téléphones avec points et sans espaces ; NIR avec des points ; NIR collé ; IBAN sans espaces ; faute de frappe dans le nom (« Mme Martn ») |
| `B01_compte_rendu_de_la_tour.md` | B - de La Tour | 29 | particule (« de La Tour », « DE LA TOUR ») ; prénom composé (Jean-Pierre) ; « née Blanc » (nom qui est un mot courant) ; enfants (« Rose » est aussi un mot courant) ; « Mont-Blanc », « vin blanc », « mandat en blanc », « le tour de la question » à garder ; téléphone au format +33 (0)6 ; nom dans un tableau Markdown ; NIR avec espaces |
| `B02_lettre_mission_de_la_tour.docx` | B - de La Tour | 17 | particule en majuscules dans l'en-tête (« DE LA TOUR ») ; prénom composé sans trait d'union (« Jean Pierre DE LA TOUR ») dans le pied de page ; initiales (« J.-P. de La Tour ») ; identifiant dérivé du nom dans les métadonnées (« jp.delatour », dernier auteur) ; adresse sur plusieurs lignes ; IBAN avec espaces |
| `B03_rapport_adequation_de_la_tour.pdf` | B - de La Tour | 15 | particule dans l'en-tête et les métadonnées PDF ; prénoms seuls dans une clause bénéficiaire (« Rose et Arnaud ») ; dates de naissance jj/mm/aaaa ; noms de fonds et d'assureurs à garder ; prénom en majuscules sans accent (« DE LA TOUR HELENE », style bancaire) |
| `C01_compte_rendu_petit.docx` | C - Petit | 28 | nom qui est un mot courant (Petit) : « Petit rappel », « petit capital » à garder ; « Lebon » (nom qui ressemble à un mot) et « bon de capitalisation » à garder ; nom composé de l'enfant (Lebon-Petit) ; partenaire de PACS au nom différent ; nom de société contenant le nom (SAS Petit Créations) ; SIRET (Luhn) avec espaces ; nom dans l'en-tête et les métadonnées (commentaires) ; deux IBAN ; NIR avec espaces ; société au nom du conjoint (« Holding Lebon ») |
| `C02_bilan_patrimonial_petit.xlsx` | C - Petit | 30 | nom dans le nom de l'onglet (« Synthèse PETIT ») ; date de naissance stockée en date Excel ; NIR collé ; noms en majuscules dans des cellules (« PETIT / LEBON ») ; prénoms seuls dans un tableau ; nom dans les métadonnées du classeur (créateur, titre) ; nom composé en majuscules (LEBON-PETIT) ; SIRET collé ; société au nom du conjoint (« Holding Lebon ») |
| `C03_echange_mails_petit.txt` | C - Petit | 12 | nom et e-mail dans les en-têtes du message (« De : ») ; prénoms seuls (« Marc », « Sophie ») ; signature avec SIRET et téléphone ; message cité avec « > » ; « Petit à petit » en début de phrase à garder ; téléphone en +33 |
| `D01_compte_rendu_rose.txt` | D - Rose | 23 | nom qui est un mot courant (Rose) : « la Ville rose » à garder ; conjoint décédé ; « née Rose » (fille mariée) ; tiers : notaire et son téléphone ; petit-fils ; téléphone avec des points ; nom en majuscules dans le titre ; NIR et IBAN avec espaces |
| `D02_lettre_mission_rose.pdf` | D - Rose | 17 | adresse sur plusieurs lignes ; nom en majuscules dans le pied de page ; « Cher Monsieur Rose » ; nom dans le sujet des métadonnées PDF ; date de naissance jj/mm/aaaa |
| `D03_rapport_adequation_rose.md` | D - Rose | 12 | prénoms seuls (Claire, Thomas, Lucas) ; nom en majuscules dans le titre ; « la Ville rose » à garder ; notaire (tiers) ; montants et âges à garder |
| `E01_compte_rendu_lefevre.docx` | E - Lefèvre | 27 | accents : Lefèvre, LEFÈVRE, LEFEVRE, Lefevre ; accent manquant dans le titre du fichier ; date de naissance écrite (« née le 3 mars 1968 ») ; numéros de contrat et de compte sans préfixe (assurance vie, PER, compte-titres, PEA) ; numéros dans un tableau ; société au nom du client (« SARL Lefèvre Menuiserie ») ; « M. et Mme LEFÈVRE » dans l'en-tête et dans un tableau ; enfant (Inès) |
| `E02_releve_situation_lefevre.pdf` | E - Lefèvre | 14 | nom et prénom en majuscules sans accent (« LEFEVRE NATHALIE ») ; date de naissance au format jj/mm/aaaa (« née le 03/03/1968 ») ; numéro de contrat avec et sans espaces ; adresse en majuscules ; société au nom du client en majuscules sans accent ; IBAN avec espaces |
| `X01_export_crm_clients.csv` | X - Export CRM | 42 | nom et prénom dans des colonnes séparées ; noms en majuscules (MARTIN, DE LA TOUR, ROSE) ; plusieurs clients dans un même fichier ; séparateur « ; » et BOM (export Excel) ; villes et conseiller à garder |
