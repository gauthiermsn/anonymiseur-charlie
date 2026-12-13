"""Extraction du texte d'un document, dans tous les formats du corpus.

On lit tout ce qui peut contenir une donnée personnelle : le corps, les tableaux,
les en-têtes, les pieds de page, les noms des onglets Excel et les métadonnées
du fichier (auteur, titre...). Ce module sert au générateur du corpus, puis au
script de score et au contrôle anti-fuite.

Un PDF scanné n'a pas de texte : il faudra l'OCR (étape 5).
"""

from datetime import date, datetime
from pathlib import Path

import pymupdf as fitz
import openpyxl
from docx import Document
from docx.table import Table
from docx.text.paragraph import Paragraph

PROPRIETES_WORD = (
    "author", "title", "subject", "keywords", "comments",
    "last_modified_by", "category", "content_status", "identifier",
)
PROPRIETES_EXCEL = (
    "creator", "title", "subject", "description", "keywords",
    "lastModifiedBy", "category", "identifier",
)


def _texte_tableau_word(tableau: Table) -> list[str]:
    lignes = []
    for rang in tableau.rows:
        vues, cellules = set(), []
        for cellule in rang.cells:
            if id(cellule._tc) in vues:  # cellule fusionnée : une seule fois
                continue
            vues.add(id(cellule._tc))
            cellules.append(cellule.text)
        lignes.append(" | ".join(cellules))
    return lignes


def _texte_bloc_word(conteneur) -> list[str]:
    """Paragraphes et tableaux d'un corps, d'un en-tête ou d'un pied de page, dans l'ordre."""
    lignes = []
    for element in conteneur.iter_inner_content():
        if isinstance(element, Paragraph):
            lignes.append(element.text)
        elif isinstance(element, Table):
            lignes.extend(_texte_tableau_word(element))
    return lignes


def texte_word(chemin: Path) -> str:
    doc = Document(chemin)
    lignes = _texte_bloc_word(doc)
    for section in doc.sections:
        for partie in (
            section.header, section.first_page_header, section.even_page_header,
            section.footer, section.first_page_footer, section.even_page_footer,
        ):
            if not partie.is_linked_to_previous:
                lignes.extend(_texte_bloc_word(partie))
    proprietes = doc.core_properties
    for nom in PROPRIETES_WORD:
        valeur = getattr(proprietes, nom, None)
        if valeur:
            lignes.append(str(valeur))
    return "\n".join(lignes)


def _valeur_cellule(valeur) -> str:
    if valeur is None:
        return ""
    if isinstance(valeur, (datetime, date)):
        return valeur.strftime("%d/%m/%Y")
    return str(valeur)


def texte_excel(chemin: Path) -> str:
    classeur = openpyxl.load_workbook(chemin, data_only=True)
    lignes = []
    for feuille in classeur.worksheets:
        lignes.append(feuille.title)
        for rang in feuille.iter_rows(values_only=True):
            cellules = [_valeur_cellule(v) for v in rang]
            if any(cellules):
                lignes.append(" | ".join(cellules))
    for nom in PROPRIETES_EXCEL:
        valeur = getattr(classeur.properties, nom, None)
        if valeur:
            lignes.append(str(valeur))
    return "\n".join(lignes)


def texte_pdf(chemin: Path) -> str:
    with fitz.open(chemin) as pdf:
        # Ligatures défaites : « ﬁ » devient « fi », sinon « ﬁls » ne correspond pas à « fils ».
        options = fitz.TEXTFLAGS_TEXT & ~fitz.TEXT_PRESERVE_LIGATURES
        lignes = [page.get_text("text", flags=options) for page in pdf]
        for nom in ("author", "title", "subject", "keywords", "creator"):
            valeur = (pdf.metadata or {}).get(nom)
            if valeur:
                lignes.append(valeur)
    return "\n".join(lignes)


def texte_brut(chemin: Path) -> str:
    return chemin.read_text(encoding="utf-8-sig")


def extraire_texte(chemin: str | Path) -> str:
    """Renvoie tout le texte lisible d'un fichier du corpus."""
    chemin = Path(chemin)
    extension = chemin.suffix.lower()
    if extension == ".docx":
        return texte_word(chemin)
    if extension == ".xlsx":
        return texte_excel(chemin)
    if extension == ".pdf":
        return texte_pdf(chemin)
    if extension in (".txt", ".md", ".csv"):
        return texte_brut(chemin)
    raise ValueError(f"Format non pris en charge : {chemin.name}")
