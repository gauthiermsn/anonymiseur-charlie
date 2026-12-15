"""Extraction du texte d'un document, dans tous les formats du corpus.

On lit tout ce qui peut contenir une donnée personnelle : le corps, les tableaux,
les en-têtes, les pieds de page, les noms des onglets Excel et les métadonnées
du fichier (auteur, titre...). Ce module sert au générateur du corpus, puis au
script de score et au contrôle anti-fuite.

`extraire_zones` découpe ce texte par endroit (« tableau 1, ligne 3 », « en-tête »,
« métadonnées (auteur) »...) : le score s'en sert pour dire où un passage a été oublié.
`extraire_texte` recolle les zones : c'est le texte utilisé pour compter les passages.

Un PDF scanné n'a pas de texte : il faudra l'OCR (étape 5).
"""

from datetime import date, datetime
from pathlib import Path

import pymupdf as fitz
import openpyxl
from docx import Document
from docx.table import Table
from docx.text.paragraph import Paragraph

# Propriétés du fichier lues, avec leur nom en français pour le rapport.
PROPRIETES_WORD = {
    "author": "auteur", "title": "titre", "subject": "sujet", "keywords": "mots-clés",
    "comments": "commentaires", "last_modified_by": "dernier auteur",
    "category": "catégorie", "content_status": "statut", "identifier": "identifiant",
}
PROPRIETES_EXCEL = {
    "creator": "créateur", "title": "titre", "subject": "sujet", "description": "description",
    "keywords": "mots-clés", "lastModifiedBy": "dernier auteur", "category": "catégorie",
    "identifier": "identifiant",
}
PROPRIETES_PDF = {
    "author": "auteur", "title": "titre", "subject": "sujet", "keywords": "mots-clés",
    "creator": "créateur",
}

# Une zone : (endroit, texte). Le texte d'un fichier = les textes des zones, joints par « \n ».
Zone = tuple[str, str]


def _zones_tableau_word(tableau: Table, nom: str) -> list[Zone]:
    zones = []
    for i, rang in enumerate(tableau.rows, start=1):
        vues, cellules = set(), []
        for cellule in rang.cells:
            if id(cellule._tc) in vues:  # cellule fusionnée : une seule fois
                continue
            vues.add(id(cellule._tc))
            cellules.append(cellule.text)
        zones.append((f"{nom}, ligne {i}", " | ".join(cellules)))
    return zones


def _zones_bloc_word(conteneur, partie: str, compteur: list[int]) -> list[Zone]:
    """Paragraphes et tableaux d'un corps, d'un en-tête ou d'un pied de page, dans l'ordre."""
    zones = []
    for element in conteneur.iter_inner_content():
        if isinstance(element, Paragraph):
            zones.append((partie, element.text))
        elif isinstance(element, Table):
            compteur[0] += 1
            nom = f"tableau {compteur[0]}" if partie == "corps" else f"{partie}, tableau"
            zones.extend(_zones_tableau_word(element, nom))
    return zones


def zones_word(chemin: Path) -> list[Zone]:
    doc = Document(chemin)
    compteur = [0]
    zones = _zones_bloc_word(doc, "corps", compteur)
    for s, section in enumerate(doc.sections, start=1):
        suffixe = f" (section {s})" if len(doc.sections) > 1 else ""
        for partie, nom in (
            (section.header, "en-tête"), (section.first_page_header, "en-tête de 1re page"),
            (section.even_page_header, "en-tête des pages paires"),
            (section.footer, "pied de page"), (section.first_page_footer, "pied de 1re page"),
            (section.even_page_footer, "pied des pages paires"),
        ):
            if not partie.is_linked_to_previous:
                zones.extend(_zones_bloc_word(partie, nom + suffixe, compteur))
    proprietes = doc.core_properties
    for nom, francais in PROPRIETES_WORD.items():
        valeur = getattr(proprietes, nom, None)
        if valeur:
            zones.append((f"métadonnées ({francais})", str(valeur)))
    return zones


def _valeur_cellule(valeur) -> str:
    if valeur is None:
        return ""
    if isinstance(valeur, (datetime, date)):
        return valeur.strftime("%d/%m/%Y")
    return str(valeur)


def zones_excel(chemin: Path) -> list[Zone]:
    classeur = openpyxl.load_workbook(chemin, data_only=True)
    zones = []
    for feuille in classeur.worksheets:
        zones.append((f"nom de l'onglet « {feuille.title} »", feuille.title))
        for i, rang in enumerate(feuille.iter_rows(values_only=True), start=1):
            cellules = [_valeur_cellule(v) for v in rang]
            if any(cellules):
                zones.append((f"onglet « {feuille.title} », ligne {i}", " | ".join(cellules)))
    for nom, francais in PROPRIETES_EXCEL.items():
        valeur = getattr(classeur.properties, nom, None)
        if valeur:
            zones.append((f"métadonnées ({francais})", str(valeur)))
    return zones


def zones_pdf(chemin: Path) -> list[Zone]:
    with fitz.open(chemin) as pdf:
        # Ligatures défaites : « ﬁ » devient « fi », sinon « ﬁls » ne correspond pas à « fils ».
        options = fitz.TEXTFLAGS_TEXT & ~fitz.TEXT_PRESERVE_LIGATURES
        zones = [(f"page {i}", page.get_text("text", flags=options))
                 for i, page in enumerate(pdf, start=1)]
        for nom, francais in PROPRIETES_PDF.items():
            valeur = (pdf.metadata or {}).get(nom)
            if valeur:
                zones.append((f"métadonnées ({francais})", valeur))
    return zones


def zones_brut(chemin: Path) -> list[Zone]:
    texte = chemin.read_text(encoding="utf-8-sig")
    return [(f"ligne {i}", ligne) for i, ligne in enumerate(texte.split("\n"), start=1)]


def extraire_zones(chemin: str | Path) -> list[Zone]:
    """Renvoie le texte lisible d'un fichier du corpus, découpé par endroit."""
    chemin = Path(chemin)
    extension = chemin.suffix.lower()
    if extension == ".docx":
        return zones_word(chemin)
    if extension == ".xlsx":
        return zones_excel(chemin)
    if extension == ".pdf":
        return zones_pdf(chemin)
    if extension in (".txt", ".md", ".csv"):
        return zones_brut(chemin)
    raise ValueError(f"Format non pris en charge : {chemin.name}")


def extraire_texte(chemin: str | Path) -> str:
    """Renvoie tout le texte lisible d'un fichier du corpus."""
    return "\n".join(texte for _, texte in extraire_zones(chemin))


def nombre_de_pages(chemin: str | Path, texte: str) -> int:
    """Pages réelles d'un PDF ; ailleurs, une page pour 3 000 caractères (au moins une)."""
    chemin = Path(chemin)
    if chemin.suffix.lower() == ".pdf":
        with fitz.open(chemin) as pdf:
            return pdf.page_count
    return max(1, -(-len(texte) // 3000))
