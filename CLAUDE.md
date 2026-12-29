# Projet : Anonymiseur Charlie (Charlie Club)

## Le but
Application locale, gratuite, pour CGP (conseillers en gestion de patrimoine). Avant d'utiliser une IA (Claude, ChatGPT, Mistral…) sans contrat de sous-traitance (DPA), le CGP masque les données personnelles de ses documents (compte rendu, DER, lettre de mission, rapport d'adéquation, avis d'imposition…). L'IA ne voit que des codes ([CLIENT_1], [EMAIL_1]…). Ensuite, l'outil réinjecte les vraies valeurs dans le document rendu par l'IA.
Juridiquement, c'est une pseudonymisation : une mesure de minimisation, pas une sortie du RGPD. Ne jamais écrire « 100 % anonyme » ni « 100 % sécurisé » dans l'interface ou la documentation.

## Qui je suis
Je débute en code. Explique chaque étape en une ou deux phrases simples, en français. Avant chaque commande, dis ce qu'elle fait. Réponses courtes.

## Règles de travail
- Toujours présenter un plan avant de coder et attendre mon accord. Une étape à la fois, avec un test que je peux faire moi-même.
- Travailler uniquement dans ce dossier et ne pousser que vers github.com/gauthiermsn/anonymiseur-charlie.
- Ne jamais supprimer un fichier sans me demander.
- Données fictives uniquement dans le dépôt (tests compris). Aucune clé, aucun mot de passe.
- Après chaque étape réussie : commit avec un message clair en français, puis push.
- Si quelque chose n'est pas clair, me poser la question plutôt que deviner.

## Principes non négociables
1. 100 % local : aucun appel réseau pendant le traitement, aucune télémétrie, aucune IA générative.
2. Le CGP valide ce qui est masqué : liste des éléments trouvés, à cocher ou décocher, avec ajout manuel d'un élément oublié. Rien n'est exporté sans cette validation.
3. Propagation : chaque élément est remplacé partout, avec ses variantes (« Camille MARTIN », « Madame Martin », « MARTIN », « Martin », accents et majuscules), y compris dans les tableaux, en-têtes, pieds de page et métadonnées du fichier.
4. Contrôle anti-fuite obligatoire : après masquage, relire le texte extrait du fichier produit. Si une valeur cochée y est encore présente, l'export est bloqué et l'élément est signalé.
5. Uniquement des codes réversibles ([CLIENT_1], [CONJOINT_1], [EMAIL_1], [TEL_1], [ADRESSE_1], [IBAN_1], [NIR_1], [CONTRAT_1]…), jamais de faux noms. Le même élément garde le même code dans tous les documents d'un même dossier.
6. Dans les PDF, effacement réel (redaction PyMuPDF avec apply_redactions), pas un simple rectangle par-dessus. Le texte caché et les métadonnées sont nettoyés.
7. La table de correspondance reste sur le PC, chiffrée (clé gardée dans le coffre Windows via keyring), et est supprimée automatiquement après la durée choisie (30 jours par défaut).
8. Liste « jamais masqués » (nom du cabinet, conseiller, assureurs, AMF, ORIAS…).
9. Par défaut, les âges, montants, objectifs et villes restent visibles, car l'IA en a besoin pour le conseil. Chaque type peut être activé dans Réglages.

## Moteur (Presidio)
- Microsoft Presidio (licence MIT) : presidio-analyzer pour détecter, presidio-anonymizer pour remplacer, presidio-image-redactor (OCR Tesseract) pour les PDF scannés et les images.
- Moteur de langue : spaCy avec le modèle français fr_core_news_md (vérifie et indique-moi sa licence avant de l'embarquer).
- Reconnaisseurs français à écrire (règles et validations) : NIR avec clé de contrôle, IBAN avec clé (tous pays, chacun avec sa longueur : au moins LU, BE, CH, MC), SIREN/SIRET (Luhn), téléphones français et étrangers (+352, +32, +41…), e-mails, adresses françaises (numéro + type de voie + code postal), dates de naissance (« né le… », « DDN », formats courts et ISO), numéros de contrat, de compte ou de client, RIB, pièces d'identité, civilité + nom (« Madame Martin », « M. et Mme Dupont »).
- Clé de contrôle fausse (IBAN, NIR, SIREN/SIRET) : le numéro n'est pas ignoré. S'il a la bonne forme (IBAN : pays connu et bonne longueur ; NIR : structure et mois plausibles) ou si son nom est écrit juste avant (« IBAN », « sécurité sociale », « SIRET »…), il est masqué, coché par défaut et marqué « à vérifier ». Sans ce mot, une suite de 9 ou 14 chiffres à la clé fausse reste visible.
- Adresse : on masque numéro + voie + nom **et le code postal** ; la ville reste visible (« [ADRESSE_1] Lyon »). Aussi : complément (« Résidence Les Tilleuls - Bât. B »), lieu-dit sans numéro, boîte postale (BP, CS), et code postal seul en début de ligne ou annoncé (« Code postal »).
- Un code ISIN valide (fonds, actions) n'est jamais masqué.
- Types ajoutés : RIB (clé vérifiée, même règle des clés fausses) et PIECE_IDENTITE (passeport, carte d'identité, titre de séjour : numéro annoncé par son nom ; forme de passeport sans le mot → à vérifier).
- Civilité : un titre n'est pas un nom (« Madame la Présidente », « Monsieur le Directeur ») ; un nom en minuscules après une civilité (« monsieur durand ») est masqué « à vérifier ». Une date entre parenthèses juste après un nom (« Mme Durand (03/03/1968) ») est une date de naissance « à vérifier ».
- Aucune exception propre à un cabinet codée en dur dans les détecteurs : le cabinet et le conseiller sont masqués à tort jusqu'à la liste blanche (3.4).
- Détection = règles + spaCy, puis fusion, puis propagation des variantes (rapidfuzz pour les formes proches), puis liste blanche.
- Rôles : spaCy ne trouve que des personnes. La première personne citée comme client = CLIENT ; après « marié(e) à », « époux », « épouse », « conjoint » = CONJOINT ; les autres = PERSONNE. Rôle modifiable à l'écran 2. Le score ne pénalise pas un mauvais rôle, seulement un oubli.
- Nom seul qui est aussi un mot courant (Petit, Blanc, Rose, Lebon) : propagé seulement avec une majuscule et hors des expressions protégées ; en cas de doute, l'élément est marqué « à vérifier ».
- Civilité visible : Madame, M., Mme, Monsieur, Maître, Dr… ne sont jamais masqués (« Madame [CLIENT_1] », pas « [CLIENT_1] ») ; on les retire de ce que spaCy renvoie (il donne « Madame Camille Martin »).
- rapidfuzz : seuil strict, noms d'au moins 5 lettres seulement ; les formes trouvées ainsi sont marquées « à vérifier » et décochées par défaut.
- Aucun téléchargement pendant le traitement : le modèle est chargé depuis le projet (app/moteur/nlp.py), jamais par le chargeur de Presidio ; les détecteurs anglais de Presidio ne sont pas chargés (celui des e-mails appelle tldextract, qui va sur internet). Vérification réseau coupé : `python -m tests.verifier_moteur`.
- Documents de contrôle (tests/controle/) : fournis par moi, jamais écrits par Claude, jamais utilisés pour régler le moteur ; lancés en fin d'étape seulement (`--controle`).

## Formats
- Entrée V1 : PDF (texte et scanné), Word (.docx), .txt, .md, Excel (.xlsx), CSV.
- Sortie : le même format que l'entrée, ou du texte à copier-coller.
- Word : remplacer dans les paragraphes, tableaux, en-têtes et pieds de page en gardant la mise en forme (python-docx, remplacement sur l'ensemble des « runs » d'un paragraphe).
- PDF texte : redaction PyMuPDF avec le code écrit à la place, dans une taille de police lisible.
- PDF scanné : OCR, puis effacement des pixels (sortie en PDF image).
- Écriture manuscrite, signatures et tampons sont mal lus : le CGP les masque à la main dans l'écran de relecture.

## Réinjection
- Entrée : la réponse de l'IA, document avec les codes (Word, PDF texte, .txt, .md, ou texte collé).
- Tous les dossiers ont un [CLIENT_1] : les codes seuls ne suffisent pas à retrouver le bon dossier. Donc :
  - chaque copie masquée porte la référence du dossier (ligne « Réf. dossier : MAR-07 » en tête + référence dans le nom du fichier) — étape 6 ;
  - à la réinjection, l'outil propose le dossier (grâce à la référence), mais le CGP doit le confirmer : jamais de choix silencieux — étape 7 ;
  - alerte si la réponse contient des codes absents du dossier choisi — étape 7.
- Remplacer chaque code par sa vraie valeur en gardant la mise en forme.
- Signaler les codes inconnus (inventés par l'IA) : les laisser tels quels, surlignés.
- Rappeler que le document final contient de nouveau les vraies données.

## Les 4 écrans (fidèles à docs/maquette/maquette.pdf)
1. Anonymiser : en haut, un fil en 3 étapes « 1. Masquez → 2. Donnez à votre IA → 3. Réinjectez ». 1 · Documents à masquer (dépôt multiple, « + Ajouter un document de ce client », nom du dossier sans nom de client) · 2 · Ce qui sera masqué (tableau : case, élément, type, code, nombre de passages, variantes ; ajout manuel) · 3 · Aperçu (ce que verra l'IA, codes surlignés) · 4 · Contrôle et export (contrôles, format de sortie, bouton « Créer les copies masquées (à donner à l'IA) »).
2. Réinjecter : dossier (proposé, à confirmer), « La réponse de l'IA (document avec les codes) », contrôle (codes remplacés, codes inconnus, codes absents du dossier), aperçu final, « Remettre les vraies données ».
3. Mes dossiers : tableau des dossiers (documents, éléments, dates, suppression auto), Réinjecter / Supprimer, export d'un journal pour le dossier de preuve (sans aucune donnée client).
4. Réglages : types masqués, liste « jamais masqués », OCR, blocage en cas de fuite, durée de conservation.
Style (comme charliewealth.fr) : thème clair, fond #f7f8f9, cartes blanches bord #e5e5e5 arrondi 16 px, texte #0a0a0a, secondaire #606672, accent vert #14715a, police Inter uniquement, titres 40 px poids 500 avec un mot en vert, petites étiquettes en majuscules grises, barre d'icônes fine à gauche, barre du haut avec le nom de l'écran.

## Choix techniques
- Python 3.12, FastAPI sur localhost, ouvert automatiquement dans le navigateur. Interface HTML/CSS + Alpine.js.
- PyMuPDF, python-docx, openpyxl, presidio-analyzer, presidio-anonymizer, presidio-image-redactor, pytesseract, spaCy fr_core_news_md, rapidfuzz, keyring, cryptography.
- Données locales dans donnees/ (ignoré par git).
- Vitesse visée : moins de 5 secondes pour un document texte de 10 pages.
- Livraison finale : .exe (PyInstaller, version dossier) avec Tesseract et le modèle français inclus, construit par GitHub Actions, téléchargeable sur le site Charlie Club. Le CGP n'installe rien d'autre.

## Tests (le cœur de la qualité)
- tests/corpus/ : au moins 15 documents fictifs de CGP (comptes rendus, DER, lettres de mission, rapports, avis d'imposition fictif scanné, tableau Excel), avec pour chacun la liste exacte des données à masquer.
- Un script de score : rappel (part des données masquées, objectif 100 % sur le corpus), faux positifs (mots ordinaires masqués à tort, à réduire), temps par document.
- Test de fuite systématique : chaque valeur de la liste ne doit plus apparaître dans le texte extrait du fichier produit.
- Test aller-retour : masquer → simuler une réponse d'IA → réinjecter → retrouver exactement les vraies valeurs.
- Cas pièges à inclure : nom dans un tableau, nom en majuscules, nom seul (« Martin »), couple (« M. et Mme »), nom dans l'en-tête ou le pied de page, adresse sur deux lignes, IBAN avec espaces.
- Autres cas pièges : noms qui sont des mots courants (Petit, Blanc, Rose, Lebon) ; prénom composé (Jean-Pierre) ; particule (de La Tour) ; « née Dupont » ; enfants du couple ; nom dans une adresse e-mail ; nom dans l'auteur du fichier Word (métadonnées) ; NIR et téléphone avec espaces, points ou +33.
- Données fictives au bon format : IBAN, NIR et SIRET avec clés de contrôle valides ; téléphones dans les plages ARCEP réservées à la fiction (01 99 00 xx xx, 06 39 98 xx xx) ; e-mails en @example.com.
- Faux positifs à prévoir (ne doivent PAS être masqués) : nom du cabinet, conseiller, assureurs, AMF, ORIAS, noms de fonds, villes, montants, âges, « Saint-Martin », « Martinique ».
- Format des .json du corpus : pour chaque donnée, la valeur, le type et un identifiant de personne (les variantes d'une même personne doivent recevoir le même code) ; plus une liste « ne_pas_masquer ».
- Le score compte chaque passage, pas seulement chaque valeur unique.

## Licence
- Le projet est sous GNU AGPL-3.0 (fichier LICENSE), car PyMuPDF est sous AGPL-3.0. Le code source reste public sur GitHub.
- fr_core_news_md est sous LGPL-LR : embarqué sans modification, avec sa licence.
- Tout composant ajouté (bibliothèque, police, script, binaire) doit être inscrit dans licences/README.md, avec le texte de sa licence si elle l'exige. Vérifier sa compatibilité avec l'AGPL-3.0 avant de l'ajouter.
- Aucun fichier chargé depuis internet par l'interface : polices et scripts sont copiés dans app/static/.

## Plan des étapes
1. Squelette : serveur + 4 écrans HTML/CSS fidèles à la maquette, données fictives en dur.
2. Corpus de test fictif + script de score (avant le moteur).
3. Moteur de détection : Presidio + spaCy français + reconnaisseurs français + liste blanche + propagation des variantes.
4. Masquage texte, Word et Excel + contrôle anti-fuite. À ajouter alors au script de score : le contrôle des codes cohérents (les formes d'une même `entite` du .json reçoivent le même code, et deux entités différentes des codes différents). Ajouter aussi le vrai moteur à `MOTEURS` dans tests/score.py.
5. Masquage PDF texte (redaction réelle) puis PDF scanné (OCR). À ajouter alors au script de score : l'OCR du fichier produit (le scan A05 est « non mesurable » d'ici là).
6. Table de correspondance chiffrée + Mes dossiers + suppression automatique + référence du dossier sur chaque copie masquée.
7. Réinjection (Word, PDF, texte) + codes inconnus + confirmation du dossier par le CGP + alerte codes absents du dossier.
8. Écrans branchés : relecture, aperçu, contrôles, réglages, journal.
9. .exe avec Tesseract et le modèle inclus, GitHub Actions, mise en ligne.

## Où on en est
Étape 1 faite : serveur FastAPI (127.0.0.1:8765, lancé par `python -m app`) et 4 écrans fidèles à la maquette, données fictives dans app/donnees_demo.py. Licence passée en AGPL-3.0.
Étape 2 faite : corpus fictif (18 fichiers, tests/corpus/, fabriqué par `python -m tests.generer_corpus`) et script de score (`python -m tests.score --moteur temoin|simule [--comparer] [--document A01]`, rapports dans tests/rapports/, ignoré par git). Détection des fuites tolérante (majuscules, accents, séparateurs des numéros ; mot entier, trait d'union compris). Repères : témoin 0 % (351 passages), simulé 100 % sur les fichiers texte. Étape 3 en cours (sous-étapes 3.0 préparation, 3.1 reconnaisseurs français + tests unitaires, 3.2 spaCy, 3.3 fusion + propagation + cohérence des codes dans le score, 3.4 liste blanche, 3.5 contrôle final ; score lancé après chacune). 3.0 faite : Presidio, spaCy, rapidfuzz et fr_core_news_md 3.8.0 installés (uv, versions dans requirements.txt), licences inscrites, `tests.verifier_moteur`, option `--controle` du score (dossier tests/controle/ vide, en attente de mes 4 documents). Sortie attendue du moteur pour l'écran 2 : par élément, valeur, type, code, passages, variantes (avec leurs passages), coché, à vérifier, positions. Temps : chargement du modèle mesuré à part ; objectif < 5 s pour 10 pages de texte (document fictif de 10 pages à ajouter). 3.1 faite : détecteurs par règles (app/moteur/validations.py, app/moteur/reconnaisseurs.py, `detecter(texte, contexte)`), tests unitaires (`python -m unittest tests.test_reconnaisseurs`), moteur provisoire « regles » du score (tous les formats lisibles : texte extrait, masqué, écrit en .txt et noté ; le nom de colonne d'un CSV sert de contexte). Repère regles : 100 % sur ADRESSE, CONTRAT, DATE_NAISSANCE, EMAIL, IBAN, NIR, SIRET, TEL ; 57 % au total (personnes et entreprises restent pour 3.2-3.3) ; 12 faux positifs, tous du cabinet. Presidio ne départage pas les résultats qui se chevauchent (IBAN aussi vu comme CONTRAT) : `detecter` garde le plus sûr, la vraie fusion est en 3.3. 3.1 bis faite : tournures absentes du corpus (adresses, naissances, contrats, RIB, pièces d'identité, civilités, titres, ISIN), 44 tests unitaires. Repère regles : 57,3 %, 16 faux positifs, tous du cabinet. Prochaine sous-étape : 3.2.
