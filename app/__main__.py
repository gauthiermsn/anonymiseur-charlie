"""Point d'entrée : `python -m app` lance le serveur et ouvre le navigateur."""

import sys

from app.main import lancer

if __name__ == "__main__":
    lancer(ouvrir_navigateur="--sans-navigateur" not in sys.argv)
