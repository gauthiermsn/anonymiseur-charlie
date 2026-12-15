# Licences des composants inclus

L'Anonymiseur Charlie est distribué sous licence **GNU AGPL-3.0** (voir `../LICENSE`).
Ce dossier liste les composants de tiers inclus dans l'application et dans le `.exe`, avec leur licence.
Chaque composant ajouté au projet doit être inscrit ici, avec le texte de sa licence quand elle l'exige.

## Inclus dans le dépôt (fichiers copiés dans `app/static/`)

| Composant | Version | Licence | Texte | Usage |
|---|---|---|---|---|
| Inter (police, Rasmus Andersson) | 4.1 | SIL Open Font License 1.1 | `Inter-OFL-1.1.txt` | Police de l'interface (`InterVariable.woff2`) |
| Alpine.js | 3.14.9 | MIT | `Alpine.js-MIT.md` | Interactions des écrans |

## Bibliothèques Python (installées par `requirements.txt`)

| Composant | Licence | Depuis l'étape |
|---|---|---|
| FastAPI | MIT | 1 |
| Starlette | BSD-3-Clause | 1 |
| Uvicorn | BSD-3-Clause | 1 |
| Jinja2, MarkupSafe | BSD-3-Clause | 1 |
| Pydantic, pydantic-core | MIT | 1 |
| anyio, idna, h11, click, annotated-types, annotated-doc, typing-extensions, typing-inspection | MIT / BSD / PSF | 1 |
| opentelemetry-api (exigé par FastAPI, désactivé) | Apache-2.0 | 1 |
| PyMuPDF (pymupdf, avec les paquets vides pymupdf-layout et pymupdf4llm) | AGPL-3.0 (ou licence commerciale Artifex) | 2 |
| python-docx | MIT | 2 |
| openpyxl, et-xmlfile | MIT | 2 |
| lxml | BSD-3-Clause | 2 |
| onnxruntime (analyse de mise en page de PyMuPDF) | MIT | 2 |
| numpy | BSD-3-Clause (et 0BSD, MIT, Zlib, CC0-1.0 pour des parties) | 2 |
| networkx, psutil, protobuf | BSD-3-Clause | 2 |
| flatbuffers | Apache-2.0 | 2 |
| packaging | Apache-2.0 ou BSD-2-Clause | 2 |
| pyyaml, tabulate | MIT | 2 |
| presidio-analyzer (Microsoft Presidio) | MIT | 3 |
| spaCy, thinc, spacy-legacy, spacy-loggers, srsly, confection, catalogue, cymem, preshed, murmurhash, wasabi, weasel | MIT | 3 |
| blis | BSD-3-Clause | 3 |
| rapidfuzz | MIT | 3 |
| phonenumbers | Apache-2.0 | 3 |
| regex | Apache-2.0 et CNRI-Python | 3 |
| tldextract (tiré par Presidio, jamais appelé) | BSD-3-Clause | 3 |
| requests, requests-file | Apache-2.0 | 3 |
| urllib3, charset-normalizer, truststore, filelock, smart-open, cloudpathlib, typer, rich, markdown-it-py, mdurl, setuptools | MIT | 3 |
| httpx2, httpcore2 | BSD-3-Clause | 3 |
| certifi | MPL-2.0 | 3 |
| tqdm | MPL-2.0 et MIT | 3 |
| colorama | BSD-3-Clause | 3 |
| pygments, wrapt | BSD-2-Clause | 3 |
| shellingham | ISC | 3 |

## Modèle de langue

| Composant | Version | Licence | Texte | Usage |
|---|---|---|---|---|
| fr_core_news_md (modèle français de spaCy, Explosion) | 3.8.0 | LGPL-LR | `fr_core_news_md-LGPL-LR.txt` | Repérer les noms de personnes |

Embarqué **sans modification**, avec le texte de sa licence. La LGPL-LR autorise la
distribution d'une copie non modifiée si le texte de la licence l'accompagne ; l'utilisation
du modèle par un programme n'est pas restreinte, et ce que produit le programme n'est pas
couvert par elle. Sources du modèle et leurs licences (`fr_core_news_md-sources.md`) :
UD French Sequoia v2.8 (LGPL-LR ; Candito, Seddah, Perrier, Guillaume), WikiNER
(CC BY 4.0 ; Nothman, Ringland, Radford, Murphy, Curran), spaCy lookups data (MIT),
vecteurs fastText d'Explosion (CC0).

## Prévus (à compléter quand ils seront ajoutés)

| Composant | Licence | Remarque |
|---|---|---|
| Microsoft Presidio (anonymizer, image-redactor) | MIT | |
| Tesseract OCR | Apache-2.0 | Embarqué dans le .exe |
| pytesseract | Apache-2.0 | |
| keyring | MIT | |
| cryptography | Apache-2.0 ou BSD | |
| PyInstaller | GPL-2.0 avec exception (le .exe produit n'est pas concerné) | Outil de construction |

Les textes complets des licences des bibliothèques Python seront rassemblés ici à l'étape 9, au moment de construire le `.exe`.
