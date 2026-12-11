"""Serveur local de l'Anonymiseur Charlie.

Étape 1 : il sert les 4 écrans avec des données fictives écrites en dur.
Le serveur n'écoute que sur 127.0.0.1 : il est invisible depuis le réseau.
"""

import os

# Par précaution : aucune télémétrie OpenTelemetry (bibliothèque exigée par FastAPI).
os.environ.setdefault("OTEL_SDK_DISABLED", "true")

import threading
import webbrowser
from pathlib import Path

import uvicorn
from fastapi import FastAPI, Request
from fastapi.responses import RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from app import donnees_demo

HOTE = "127.0.0.1"  # Uniquement cet ordinateur. Jamais 0.0.0.0.
PORT = 8765

DOSSIER_APP = Path(__file__).parent

# Pas de pages de documentation automatiques : elles chargeraient des fichiers sur internet.
app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
app.mount("/static", StaticFiles(directory=DOSSIER_APP / "static"), name="static")
modeles = Jinja2Templates(directory=DOSSIER_APP / "templates")

# Règle de sécurité envoyée au navigateur : la page n'a le droit de charger
# que des fichiers venant de ce serveur local (aucune police, aucun script externe).
POLITIQUE_CONTENU = (
    "default-src 'self'; "
    "script-src 'self' 'unsafe-eval'; "  # 'unsafe-eval' est nécessaire à Alpine.js
    "style-src 'self' 'unsafe-inline'; "
    "img-src 'self' data:; "
    "font-src 'self'; "
    "connect-src 'self'; "
    "form-action 'self'; "
    "frame-ancestors 'none'"
)


@app.middleware("http")
async def entetes_securite(request: Request, call_next):
    reponse = await call_next(request)
    reponse.headers["Content-Security-Policy"] = POLITIQUE_CONTENU
    reponse.headers["X-Content-Type-Options"] = "nosniff"
    reponse.headers["Referrer-Policy"] = "no-referrer"
    # Toujours redemander les fichiers au serveur local : jamais d'ancienne version affichée.
    reponse.headers["Cache-Control"] = "no-cache"
    return reponse


ECRANS = {
    "anonymiser": "Anonymiser",
    "reinjecter": "Réinjecter",
    "dossiers": "Mes dossiers",
    "reglages": "Réglages",
}


def afficher(request: Request, ecran: str):
    return modeles.TemplateResponse(
        request,
        f"{ecran}.html",
        {"ecran": ecran, "titre": ECRANS[ecran], "demo": donnees_demo.DEMO},
    )


@app.get("/")
def accueil():
    return RedirectResponse("/anonymiser")


@app.get("/anonymiser")
def anonymiser(request: Request):
    return afficher(request, "anonymiser")


@app.get("/reinjecter")
def reinjecter(request: Request):
    return afficher(request, "reinjecter")


@app.get("/dossiers")
def dossiers(request: Request):
    return afficher(request, "dossiers")


@app.get("/reglages")
def reglages(request: Request):
    return afficher(request, "reglages")


def lancer(ouvrir_navigateur: bool = True):
    adresse = f"http://{HOTE}:{PORT}/"
    print(f"Anonymiseur Charlie : {adresse}  (Ctrl+C pour arrêter)")
    if ouvrir_navigateur:
        threading.Timer(1.0, webbrowser.open, args=[adresse]).start()
    uvicorn.run(app, host=HOTE, port=PORT, log_level="warning")
