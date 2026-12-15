# Documents de contrôle

Documents fictifs que le moteur n'a **jamais vus** : ils servent à vérifier qu'il marche
sur des documents nouveaux, pas seulement sur le corpus qui a servi à le régler.

Règles :
- ils sont fournis par le responsable du projet, pas écrits par la personne qui règle le moteur ;
- on ne les utilise **jamais** pour régler le moteur : en cas d'oubli, on corrige le moteur de
  façon générale, sans viser ces documents ;
- on ne les lance qu'en fin d'étape :
  `.venv\Scripts\python -m tests.score --moteur <moteur> --controle`
  (rapports dans `tests/rapports/`, nom terminé par `_controle`).

Chaque document est accompagné de son `<document>.json`, au même format que le corpus
(voir `tests/corpus/README.md`). Données fictives uniquement (IBAN, NIR, SIRET avec clés
valides, téléphones 01 99 00 xx xx ou 06 39 98 xx xx, e-mails en @example.com).
