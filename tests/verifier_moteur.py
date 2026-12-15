"""Vérifie que le moteur se charge et analyse un texte sans aucun accès réseau.

Lancer depuis la racine du projet :
    .venv\\Scripts\\python -m tests.verifier_moteur

Le réseau est coupé AVANT d'importer Presidio et spaCy : la moindre tentative de
connexion (téléchargement du modèle, liste de domaines...) fait échouer la vérification.
"""

import sys
import time

from tests.hors_ligne import bloquer_reseau

# Phrase fictive.
PHRASE = ("Compte rendu du 12 mars : Madame Camille Martin et son époux Paul Martin "
          "souhaitent préparer leur retraite.")


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    with bloquer_reseau() as tentatives:
        try:
            from app.moteur.nlp import MODELE, creer_analyseur

            analyseur, chargement = creer_analyseur()
            debut = time.perf_counter()
            resultats = analyseur.analyze(text=PHRASE, language="fr")
            analyse = time.perf_counter() - debut
        except Exception as erreur:  # on affiche l'erreur telle quelle
            print(f"ÉCHEC : {erreur}")
            return 1

    if tentatives:
        print("ÉCHEC : accès réseau tenté :")
        print("\n".join(f"  - {t}" for t in tentatives))
        return 1

    print(f"Modèle français chargé : {MODELE} ({chargement:.1f} s)")
    print(f"Phrase de test analysée en {analyse * 1000:.0f} ms. Personnes trouvées :")
    for r in sorted(resultats, key=lambda r: r.start):
        print(f"  - {PHRASE[r.start:r.end]}")
    print("Aucun accès réseau.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
