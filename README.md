# Anonymiseur Charlie

Application locale et gratuite pour les CGP (conseillers en gestion de patrimoine), proposée par Charlie Club.

Avant d'utiliser une IA (Claude, ChatGPT, Mistral…), le CGP masque les données personnelles de ses documents : l'IA ne voit que des codes comme `[CLIENT_1]` ou `[EMAIL_1]`. Ensuite, l'outil remet les vraies valeurs dans le document rendu par l'IA.

C'est une **pseudonymisation** : une mesure de minimisation des données, pas une sortie du RGPD. Tout se passe sur l'ordinateur du CGP, sans envoi sur internet.

## État

En construction : étape 1 (squelette des 4 écrans, données fictives). Voir `CLAUDE.md` pour le plan complet.

## Lancer l'application (développement)

Prérequis : Python 3.12.

```
py -3.12 -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
.venv\Scripts\python -m app
```

Le navigateur s'ouvre sur http://127.0.0.1:8765. Le serveur n'écoute que sur cet ordinateur.

## Licence

Copyright (C) 2026 GM12.

Ce programme est un logiciel libre, distribué sous licence **GNU Affero General Public License v3.0** (voir le fichier `LICENSE`). Il est fourni sans aucune garantie.

Les composants de tiers inclus et leurs licences sont listés dans le dossier `licences/`.
