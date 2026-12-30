"""Chargement du modèle français spaCy et de l'analyseur Presidio, sans aucun téléchargement.

Deux pièges de Presidio sont évités ici :
- son chargeur télécharge le modèle spaCy s'il ne le trouve pas : on charge nous-mêmes
  le modèle installé dans le projet (paquet fr_core_news_md), sinon on s'arrête avec un
  message clair ;
- avec une liste de détecteurs vide, il charge ses détecteurs anglais, dont celui des
  e-mails qui va chercher une liste de domaines sur internet (tldextract) : on lui donne
  toujours nos propres détecteurs.
"""

import time

from presidio_analyzer import AnalyzerEngine, RecognizerRegistry
from presidio_analyzer.nlp_engine import NerModelConfiguration, SpacyNlpEngine
from presidio_analyzer.predefined_recognizers import SpacyRecognizer

LANGUE = "fr"
MODELE = "fr_core_news_md"


class ModeleAbsent(RuntimeError):
    """Le modèle français n'est pas installé dans le projet."""


class MoteurSpacyLocal(SpacyNlpEngine):
    """Moteur spaCy de Presidio qui charge le modèle installé, sans jamais le télécharger."""

    def __init__(self):
        super().__init__(
            models=[{"lang_code": LANGUE, "model_name": MODELE}],
            # spaCy ne sert qu'à trouver des personnes (étiquette PER du modèle français).
            ner_model_configuration=NerModelConfiguration(
                model_to_presidio_entity_mapping={"PER": "PERSON"},
                labels_to_ignore=["LOC", "ORG", "MISC"],
                low_score_entity_names=[],
            ),
        )

    def load(self) -> None:
        self.nlp = {LANGUE: charger_spacy()}


_SPACY = None


def charger_spacy():
    """Le modèle spaCy français, chargé une seule fois depuis le projet (jamais téléchargé)."""
    global _SPACY
    if _SPACY is None:
        try:
            import fr_core_news_md
        except ImportError as erreur:
            raise ModeleAbsent(
                f"Le modèle français {MODELE} n'est pas installé dans le projet. "
                "Relancez l'installation : uv pip install -r requirements.txt"
            ) from erreur
        _SPACY = fr_core_news_md.load()
    return _SPACY


def creer_analyseur(reconnaisseurs=()) -> tuple[AnalyzerEngine, float]:
    """Crée l'analyseur Presidio en français. Renvoie (analyseur, secondes de chargement)."""
    debut = time.perf_counter()
    moteur_nlp = MoteurSpacyLocal()
    moteur_nlp.load()
    registre = RecognizerRegistry(
        recognizers=[SpacyRecognizer(supported_language=LANGUE, supported_entities=["PERSON"]),
                     *reconnaisseurs],
        supported_languages=[LANGUE],
    )
    analyseur = AnalyzerEngine(registry=registre, nlp_engine=moteur_nlp,
                               supported_languages=[LANGUE])
    return analyseur, time.perf_counter() - debut
