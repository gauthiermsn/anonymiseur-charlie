"""Score du moteur de masquage sur le corpus de test (tests/corpus/).

Lancer depuis la racine du projet :
    .venv\\Scripts\\python -m tests.score --moteur temoin
    .venv\\Scripts\\python -m tests.score --moteur simule
Options :
    --document A01 C02   ne traiter que ces documents (début du nom)
    --comparer           comparer au rapport précédent (ou --comparer <fichier.json>)
    --controle           utiliser les documents de contrôle (tests/controle/) au lieu du corpus.
                         Ces documents ne servent jamais à régler le moteur : on ne les lance
                         qu'en fin d'étape, pour vérifier qu'il marche sur des documents inconnus.

Pour chaque document, le moteur produit un fichier masqué. On relit le texte de ce
fichier et on le compare à la vérité terrain (<document>.json) :
- rappel : part des passages à masquer qui ont disparu (compté par passage) ;
- oublis : chaque passage resté visible, avec l'endroit (tableau, en-tête, métadonnées...) ;
- faux positifs : passages de la liste « ne_pas_masquer » qui ont disparu
  (la liste « indifferent » ne compte pas) ;
- masquages en trop : codes trouvés dans le fichier produit, au-delà des passages attendus ;
- anti-fuite : aucune valeur à masquer ne doit rester (majuscules, accents et séparateurs
  des numéros ignorés : voir tests/passages.py) ;
- temps : alerte au-delà de 0,5 s par page de texte (5 s pour 10 pages).
Les formes marquées « difficile » (la faute de frappe « Martn ») sont comptées à part.

Le rapport est enregistré dans tests/rapports/ (ignoré par git), en .json et en .md.
"""

import argparse
import bisect
import json
import re
import shutil
import sys
import tempfile
import time
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path

from tests.extraction import extraire_zones, nombre_de_pages
from tests.passages import TYPES_NUMEROS, cle_souple, compter_souple, normaliser, plier

DOSSIER_CORPUS = Path(__file__).parent / "corpus"
DOSSIER_CONTROLE = Path(__file__).parent / "controle"
DOSSIER_RAPPORTS = Path(__file__).parent / "rapports"
SECONDES_PAR_PAGE = 0.5  # 5 secondes pour 10 pages de texte
CODE = re.compile(r"\[[A-Z][A-Z_]*_\d+\]")


# ---------------------------------------------------------------------------
# Moteurs
# ---------------------------------------------------------------------------
# Un moteur reçoit le document d'origine, sa vérité terrain et un dossier de sortie.
# Il renvoie le chemin du fichier masqué, ou None s'il ne sait pas traiter ce format.
# Le vrai moteur (étapes 3 à 5) sera ajouté ici.

def moteur_temoin(entree: Path, verite: dict, sortie: Path) -> Path:
    """Ne masque rien : recopie le fichier. Le rappel attendu est 0 %."""
    produit = sortie / entree.name
    shutil.copy2(entree, produit)
    return produit


PREFIXES = {
    "DATE_NAISSANCE": "DATE", "NUM_FISCAL": "FISCAL",
}


def moteur_simule(entree: Path, verite: dict, sortie: Path) -> Path | None:
    """Masqueur « parfait » qui triche : il remplace exactement les formes du .json.

    Sert seulement à vérifier le script de score (rappel attendu : 100 %).
    Fichiers texte uniquement (.txt, .md, .csv).
    """
    if entree.suffix.lower() not in (".txt", ".md", ".csv"):
        return None
    brut = entree.read_bytes()
    bom = brut.startswith(b"\xef\xbb\xbf")
    texte = brut.decode("utf-8-sig")

    # Un code par entité : [CLIENT_1], [IBAN_1]...
    codes, compteurs = {}, Counter()
    for forme in verite["a_masquer"]:
        if forme["entite"] not in codes:
            prefixe = PREFIXES.get(forme["type"], forme["type"])
            compteurs[prefixe] += 1
            codes[forme["entite"]] = f"[{prefixe}_{compteurs[prefixe]}]"
    remplacements = {f["valeur"]: codes[f["entite"]] for f in verite["a_masquer"]}
    a_garder = [f["valeur"] for f in verite["ne_pas_masquer"] + verite["indifferent"]]

    # Même règle que le comptage du corpus : la forme la plus longue d'abord, mot entier.
    pris = [False] * len(texte)
    trouves = []
    for valeur in sorted(set(remplacements) | set(a_garder), key=lambda v: (-len(v), v)):
        mots = [re.escape(m) for m in normaliser(valeur).split(" ")]
        motif = re.compile(r"(?<!\w)" + r"[\s  ]+".join(mots) + r"(?!\w)")
        for t in motif.finditer(texte):
            debut, fin = t.span()
            if any(pris[debut:fin]):
                continue
            pris[debut:fin] = [True] * (fin - debut)
            if valeur in remplacements:
                trouves.append((debut, fin, remplacements[valeur]))
    for debut, fin, code in sorted(trouves, reverse=True):
        texte = texte[:debut] + code + texte[fin:]

    produit = sortie / entree.name
    produit.write_bytes((b"\xef\xbb\xbf" if bom else b"") + texte.encode("utf-8"))
    return produit


def moteur_regles(entree: Path, verite: dict, sortie: Path, nlp=None) -> tuple[Path, dict]:
    """Moteur provisoire de la sous-étape 3.1 : les détecteurs par règles seuls (sans spaCy).
    Avec `nlp` (moteur « regles_spacy », sous-étape 3.2), spaCy trouve aussi les noms.

    Tous les formats lisibles : on extrait le texte (corps, tableaux, en-têtes, pieds de
    page, métadonnées), on masque, et on écrit un .txt qui est noté. Le vrai masquage
    dans le format d'origine arrive à l'étape 4.
    Dans un CSV, le nom de la colonne sert de contexte (« date_naissance » annonce une
    date de naissance).
    Seuls les éléments cochés sont masqués ; les décochés sont rendus à part.
    """
    import csv

    from app.moteur.personnes import attribuer_roles
    from app.moteur.reconnaisseurs import detecter

    codes, compteurs = {}, Counter()

    def coder(t) -> str:
        cle = (t.type, normaliser(t.valeur).lower())
        if cle not in codes:
            prefixe = PREFIXES.get(t.type, t.type)
            compteurs[prefixe] += 1
            codes[cle] = f"[{prefixe}_{compteurs[prefixe]}]"
        return codes[cle]

    # Les morceaux de texte, chacun avec son contexte (nom de colonne d'un CSV).
    if entree.suffix.lower() == ".csv":
        brut = entree.read_text(encoding="utf-8-sig")
        separateur = csv.Sniffer().sniff(brut.split("\n", 1)[0], delimiters=";,\t").delimiter
        lignes = list(csv.reader(brut.splitlines(), delimiter=separateur))
        entete = lignes[0] if lignes else []
        grille = [[(c, "") for c in entete]] + [
            [(c, entete[i] if i < len(entete) else "") for i, c in enumerate(ligne)]
            for ligne in lignes[1:]]
    else:
        separateur, grille = None, [[(t, "")] for _, t in extraire_zones(entree)]

    # Détection sur tout le document, puis rôles dans l'ordre du document.
    zones = [(texte, detecter(texte, contexte, nlp)) for ligne in grille for texte, contexte in ligne]
    attribuer_roles(zones)
    decoches = [dict(valeur=t.valeur, type=t.type, raison=t.a_verifier)
                for _, trouvailles in zones for t in trouvailles if not t.coche]

    masques = iter(zones)

    def masquer() -> str:
        texte, trouvailles = next(masques)
        for t in reversed([t for t in trouvailles if t.coche]):
            texte = texte[:t.debut] + coder(t) + texte[t.fin:]
        return texte

    texte = "\n".join((separateur or "").join(masquer() for _ in ligne) for ligne in grille)
    produit = sortie / (entree.name + ".txt")
    produit.write_text(texte, encoding="utf-8")
    return produit, dict(decoches=decoches)


def moteur_regles_spacy(entree: Path, verite: dict, sortie: Path) -> tuple[Path, dict]:
    """Sous-étape 3.2 : les règles, plus spaCy pour les noms de personnes."""
    from app.moteur.nlp import charger_spacy

    return moteur_regles(entree, verite, sortie, nlp=charger_spacy())


MOTEURS = {"temoin": moteur_temoin, "simule": moteur_simule, "regles": moteur_regles,
           "regles_spacy": moteur_regles_spacy}


def classer_decoches(decoches: list[dict], verite: dict) -> list[dict]:
    """Un élément décoché n'est pas masqué : un vrai nom décoché est un oubli."""
    a_masquer = {plier(f["valeur"]) for f in verite["a_masquer"]}
    a_garder = {plier(f["valeur"]) for f in verite["ne_pas_masquer"] + verite["indifferent"]}
    for d in decoches:
        v = plier(d["valeur"])
        d["verdict"] = ("vrai nom : oubli" if v in a_masquer
                        else "à juste titre" if v in a_garder else "hors liste")
    return decoches


# ---------------------------------------------------------------------------
# Comptage dans un fichier
# ---------------------------------------------------------------------------

def construire_groupes(verite: dict) -> tuple[dict, list[str]]:
    """Regroupe les formes qui sont la même donnée pour le comptage tolérant.

    « Martin » et « MARTIN » forment un seul groupe. Renvoie les groupes, indexés par
    (clé, mode), et la liste des anomalies de la vérité terrain.
    """
    formes = []
    for liste in ("a_masquer", "ne_pas_masquer", "indifferent"):
        for f in verite[liste]:
            mode = "numero" if f.get("type") in TYPES_NUMEROS else "plie"
            formes.append(dict(f, liste=liste, mode=mode))

    # Deux formes qui ne diffèrent que par un accent, l'une à masquer et l'autre non
    # (« Rose » / « rosé ») : pour elles, on garde les accents.
    listes_par_cle = defaultdict(set)
    for f in formes:
        listes_par_cle[(cle_souple(f["valeur"], f["mode"]), f["mode"])].add(f["liste"])
    for f in formes:
        if len(listes_par_cle[(cle_souple(f["valeur"], f["mode"]), f["mode"])]) > 1:
            f["mode"] = "accents"

    groupes, anomalies = {}, []
    for f in formes:
        cle = (cle_souple(f["valeur"], f["mode"]), f["mode"])
        g = groupes.setdefault(cle, dict(
            liste=f["liste"], type=f.get("type"), formes=[], passages_json=0, difficile=None))
        if g["liste"] != f["liste"]:
            anomalies.append(f"« {f['valeur']} » est à la fois dans {g['liste']} et {f['liste']}")
            continue
        g["formes"].append(f["valeur"])
        g["passages_json"] += f["passages"]
        if f.get("difficile"):
            g["difficile"] = f["difficile"]
    return groupes, anomalies


def compter_dans_fichier(chemin: Path, groupes: dict) -> tuple[dict, str]:
    """Pour chaque groupe, la liste des endroits où il apparaît ; et le texte complet."""
    zones = extraire_zones(chemin)
    # Le texte normalisé du fichier est la suite des zones normalisées, jointes par une
    # espace : on retient où commence chaque zone pour retrouver l'endroit d'un passage.
    morceaux, debuts, endroits, position = [], [], [], 0
    for endroit, texte in zones:
        texte = normaliser(texte)
        if not texte:
            continue
        debuts.append(position)
        endroits.append(endroit)
        morceaux.append(texte)
        position += len(texte) + 1
    texte = " ".join(morceaux)
    positions = compter_souple(texte, groupes)
    trouves = {
        cle: [endroits[bisect.bisect_right(debuts, p) - 1] for p in liste]
        for cle, liste in positions.items()
    }
    return trouves, texte


# ---------------------------------------------------------------------------
# Score d'un document
# ---------------------------------------------------------------------------

def scorer_document(chemin: Path, verite: dict, moteur, sortie: Path) -> dict:
    resultat = dict(document=chemin.name, format=chemin.suffix.lstrip(".").lower(), alertes=[])
    if verite.get("scanne"):
        resultat["statut"] = "non mesurable"
        resultat["alertes"].append("PDF scanné : non mesurable avant l'OCR (étape 5)")
        return resultat

    groupes, anomalies = construire_groupes(verite)
    resultat["alertes"] += [f"vérité terrain : {a}" for a in anomalies]

    debut = time.perf_counter()
    produit = moteur(chemin, verite, sortie)
    duree = time.perf_counter() - debut
    if produit is None:
        resultat["statut"] = "non traité"
        return resultat
    infos = {}
    if isinstance(produit, tuple):
        produit, infos = produit
    resultat["decoches"] = classer_decoches(infos.get("decoches", []), verite)

    avant, texte_avant = compter_dans_fichier(chemin, groupes)
    apres, texte_apres = compter_dans_fichier(produit, groupes)
    pages = nombre_de_pages(chemin, texte_avant)
    limite = SECONDES_PAR_PAGE * pages
    resultat.update(statut="mesuré", temps=round(duree, 3), pages=pages,
                    temps_alerte=duree > limite)
    if duree > limite:
        resultat["alertes"].append(f"trop lent : {duree:.1f} s pour {pages} page(s) "
                                   f"(limite {limite:.1f} s)")
    if texte_avant and not plier(texte_apres):
        resultat["alertes"].append("le fichier produit ne contient aucun texte lisible")

    principal = dict(attendus=0, restants=0)
    difficiles = []
    par_type = defaultdict(lambda: dict(attendus=0, restants=0))
    oublis, faux_positifs = [], []
    for cle, g in groupes.items():
        n_avant, n_apres = len(avant[cle]), len(apres[cle])
        if g["liste"] == "a_masquer":
            if n_avant != g["passages_json"]:
                resultat["alertes"].append(
                    f"vérité terrain : {' / '.join(g['formes'])} compté {n_avant} fois "
                    f"(tolérant) au lieu de {g['passages_json']}")
            restants = min(n_apres, n_avant)
            ligne = dict(valeur=" / ".join(g["formes"]), type=g["type"], attendus=n_avant,
                         restants=restants, endroits=dict(Counter(apres[cle])))
            if g["difficile"]:
                ligne["raison"] = g["difficile"]
                difficiles.append(ligne)
            else:
                principal["attendus"] += n_avant
                principal["restants"] += restants
                par_type[g["type"]]["attendus"] += n_avant
                par_type[g["type"]]["restants"] += restants
            if restants and not g["difficile"]:
                oublis.append(ligne)
        elif g["liste"] == "ne_pas_masquer" and n_apres < n_avant:
            faux_positifs.append(dict(valeur=" / ".join(g["formes"]),
                                      perdus=n_avant - n_apres, attendus=n_avant))

    codes = len(CODE.findall(texte_apres)) - len(CODE.findall(texte_avant))
    attendus_total = principal["attendus"] + sum(d["attendus"] for d in difficiles)
    fuite_difficile = any(d["restants"] for d in difficiles)
    resultat.update(
        attendus=principal["attendus"], restants=principal["restants"],
        par_type=dict(par_type), oublis=oublis, difficiles=difficiles,
        faux_positifs=faux_positifs,
        codes=codes, attendus_total=attendus_total,
        en_trop=max(0, codes - attendus_total),
        fuite="FUITE" if oublis else ("FUITE (cas difficile)" if fuite_difficile else "OK"),
    )
    return resultat


# ---------------------------------------------------------------------------
# Affichage et rapport
# ---------------------------------------------------------------------------

def pourcent(attendus: int, restants: int) -> str:
    if not attendus:
        return "-"
    return f"{100 * (attendus - restants) / attendus:.1f} %"


def totaliser(resultats: list[dict]) -> dict:
    mesures = [r for r in resultats if r["statut"] == "mesuré"]
    par_type = defaultdict(lambda: dict(attendus=0, restants=0))
    for r in mesures:
        for t, n in r["par_type"].items():
            par_type[t]["attendus"] += n["attendus"]
            par_type[t]["restants"] += n["restants"]
    difficiles = [d for r in mesures for d in r["difficiles"]]
    return dict(
        documents_mesures=len(mesures),
        documents_non_mesures=[r["document"] for r in resultats if r["statut"] != "mesuré"],
        attendus=sum(r["attendus"] for r in mesures),
        restants=sum(r["restants"] for r in mesures),
        par_type=dict(sorted(par_type.items())),
        difficiles_attendus=sum(d["attendus"] for d in difficiles),
        difficiles_restants=sum(d["restants"] for d in difficiles),
        faux_positifs=sum(f["perdus"] for r in mesures for f in r["faux_positifs"]),
        codes=sum(r["codes"] for r in mesures),
        en_trop=sum(r["en_trop"] for r in mesures),
        fuites=sum(1 for r in mesures if r["fuite"] != "OK"),
        decoches=sum(len(r.get("decoches", [])) for r in mesures),
        decoches_oublis=sum(1 for r in mesures for d in r.get("decoches", [])
                            if d["verdict"] == "vrai nom : oubli"),
        temps=round(sum(r["temps"] for r in mesures), 3),
        alertes_temps=sum(1 for r in mesures if r["temps_alerte"]),
    )


def tableau(lignes: list[list[str]], entete: list[str], a_gauche: int = 1) -> list[str]:
    """Tableau en texte simple : les `a_gauche` premières colonnes (texte) alignées à
    gauche, les suivantes (nombres) à droite ; la dernière colonne d'un tableau de
    texte (a_gauche < 0) reste à gauche."""
    largeurs = [max(len(str(x)) for x in col) for col in zip(entete, *lignes)]
    def fmt(ligne):
        return "  ".join(
            str(x).ljust(l) if i < a_gauche or (a_gauche < 0 and i != len(largeurs) + a_gauche)
            else str(x).rjust(l)
            for i, (x, l) in enumerate(zip(ligne, largeurs))).rstrip()
    return [fmt(entete), "  ".join("-" * l for l in largeurs), *map(fmt, lignes)]


def lignes_resume(rapport: dict) -> list[str]:
    resultats, total = rapport["documents"], rapport["total"]
    serie = " (documents de contrôle)" if rapport.get("corpus") == "controle" else ""
    sortie = [f"Score du moteur « {rapport['moteur']} »{serie} — {rapport['date']}", ""]

    lignes = []
    for r in resultats:
        if r["statut"] != "mesuré":
            lignes.append([r["document"], r["statut"], "", "", "", "", ""])
            continue
        temps = f"{r['temps']:.2f} s / {r['pages']} p" + (" !" if r["temps_alerte"] else "")
        lignes.append([r["document"], pourcent(r["attendus"], r["restants"]),
                       f"{r['restants']}/{r['attendus']}",
                       sum(f["perdus"] for f in r["faux_positifs"]),
                       f"{r['codes']} (+{r['en_trop']})", r["fuite"], temps])
    lignes.append(["TOTAL", pourcent(total["attendus"], total["restants"]),
                   f"{total['restants']}/{total['attendus']}", total["faux_positifs"],
                   f"{total['codes']} (+{total['en_trop']})",
                   f"{total['fuites']} fuite(s)", f"{total['temps']:.2f} s"])
    sortie += tableau(lignes, ["Document", "Rappel", "Oubliés", "Faux pos.",
                               "Codes (en trop)", "Anti-fuite", "Temps"])

    sortie += ["", "Rappel par type"]
    sortie += tableau([[t, pourcent(n["attendus"], n["restants"]), f"{n['restants']}/{n['attendus']}"]
                       for t, n in total["par_type"].items()], ["Type", "Rappel", "Oubliés"])

    sortie += ["", f"Cas difficiles (hors rappel principal) : "
               f"{pourcent(total['difficiles_attendus'], total['difficiles_restants'])} "
               f"({total['difficiles_restants']}/{total['difficiles_attendus']} oublié(s))"]
    for r in resultats:
        for d in r.get("difficiles", []):
            etat = "oublié" if d["restants"] else "masqué"
            sortie.append(f"  {r['document']} · {d['valeur']} · {etat} — {d['raison']}")

    oublis = [(r["document"], o) for r in resultats for o in r.get("oublis", [])]
    sortie += ["", f"Passages oubliés ({sum(o['restants'] for _, o in oublis)})"]
    if oublis:
        sortie += tableau(
            [[doc, o["valeur"], o["type"], o["restants"],
              ", ".join(f"{e} ×{n}" if n > 1 else e for e, n in o["endroits"].items())]
             for doc, o in oublis],
            ["Document", "Valeur", "Type", "Nb", "Endroit"], a_gauche=-2)
    else:
        sortie.append("  aucun")

    fps = [(r["document"], f) for r in resultats for f in r.get("faux_positifs", [])]
    sortie += ["", f"Faux positifs (liste ne_pas_masquer) : {total['faux_positifs']}"]
    sortie += [f"  {doc} · {f['valeur']} · {f['perdus']}/{f['attendus']} masqué(s) à tort"
               for doc, f in fps] or ["  aucun"]

    decoches = [(r["document"], d) for r in resultats for d in r.get("decoches", [])]
    sortie += ["", f"Éléments décochés (montrés au CGP, non masqués) : {total.get('decoches', 0)}, "
               f"dont {total.get('decoches_oublis', 0)} vrai(s) nom(s) = oubli(s)"]
    sortie += [f"  {doc} · {d['valeur']} · {d['raison']} · {d['verdict']}"
               for doc, d in decoches] or ["  aucun"]

    alertes = [(r["document"], a) for r in resultats for a in r["alertes"]]
    sortie += ["", "Alertes"]
    sortie += [f"  {doc} · {a}" for doc, a in alertes] or ["  aucune"]
    return sortie


def lignes_comparaison(actuel: dict, ancien: dict, nom_ancien: str) -> list[str]:
    sortie = ["", f"Comparaison avec {nom_ancien} (moteur « {ancien['moteur']} »)"]
    anciens = {r["document"]: r for r in ancien["documents"]}

    def ecart(a, b, suffixe=""):
        d = a - b
        return "=" if d == 0 else f"{d:+g}{suffixe}"

    def rappel(r):
        return 100 * (r["attendus"] - r["restants"]) / r["attendus"] if r["attendus"] else 100.0

    lignes = []
    for r in actuel["documents"] + [dict(actuel["total"], document="TOTAL", statut="mesuré")]:
        a = anciens.get(r["document"]) if r["document"] != "TOTAL" else dict(ancien["total"], statut="mesuré")
        if not a or r["statut"] != "mesuré" or a["statut"] != "mesuré":
            continue
        fp = lambda x: x["faux_positifs"] if isinstance(x["faux_positifs"], int) else \
            sum(f["perdus"] for f in x["faux_positifs"])
        lignes.append([r["document"], ecart(round(rappel(r), 1), round(rappel(a), 1), " pt"),
                       ecart(r["restants"], a["restants"]), ecart(fp(r), fp(a)),
                       ecart(r["en_trop"], a["en_trop"]), ecart(r["temps"], a["temps"], " s")])
    sortie += tableau(lignes, ["Document", "Rappel", "Oubliés", "Faux pos.", "En trop", "Temps"])
    mesures = lambda rapport: {r["document"] for r in rapport["documents"] if r["statut"] == "mesuré"}
    if mesures(actuel) != mesures(ancien):
        sortie.append("Attention : les deux rapports ne portent pas sur les mêmes documents, "
                      "le TOTAL n'est pas comparable.")
    return sortie


def rapport_precedent(chemin: str | None, controle: bool) -> Path | None:
    """Le dernier rapport de la même série (corpus ou contrôle)."""
    if chemin:
        return Path(chemin)
    rapports = sorted(r for r in DOSSIER_RAPPORTS.glob("score_*.json")
                      if r.stem.endswith("_controle") == controle)
    return rapports[-1] if rapports else None


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    parseur = argparse.ArgumentParser(description="Score du moteur sur le corpus de test.")
    parseur.add_argument("--moteur", choices=sorted(MOTEURS), default="temoin")
    parseur.add_argument("--document", nargs="*", default=[],
                         help="ne traiter que les documents dont le nom commence ainsi")
    parseur.add_argument("--comparer", nargs="?", const="", default=None,
                         help="comparer au rapport précédent, ou au rapport indiqué")
    parseur.add_argument("--controle", action="store_true",
                         help="documents de contrôle (tests/controle/) au lieu du corpus")
    args = parseur.parse_args()

    dossier = DOSSIER_CONTROLE if args.controle else DOSSIER_CORPUS
    documents = sorted(dossier.glob("*.json"))
    if not documents:
        print(f"Aucun document dans {dossier.relative_to(dossier.parent.parent)} "
              "(il faut le document et son .json).")
        return
    precedent = (rapport_precedent(args.comparer, args.controle)
                 if args.comparer is not None else None)

    if args.moteur.startswith("regles"):
        # Chargement de Presidio (et de spaCy) mesuré à part, hors du temps par document.
        debut = time.perf_counter()
        import app.moteur.reconnaisseurs  # noqa: F401
        if args.moteur == "regles_spacy":
            from app.moteur.nlp import charger_spacy
            charger_spacy()
        print(f"Chargement du moteur : {time.perf_counter() - debut:.1f} s")

    resultats = []
    with tempfile.TemporaryDirectory() as sortie:
        for chemin_json in documents:
            chemin = chemin_json.with_suffix("")
            if args.document and not chemin.name.startswith(tuple(args.document)):
                continue
            verite = json.loads(chemin_json.read_text(encoding="utf-8"))
            resultats.append(scorer_document(chemin, verite, MOTEURS[args.moteur], Path(sortie)))

    maintenant = datetime.now()
    rapport = dict(moteur=args.moteur, corpus="controle" if args.controle else "corpus",
                   date=maintenant.strftime("%Y-%m-%d %H:%M:%S"),
                   documents=resultats, total=totaliser(resultats))
    sortie = lignes_resume(rapport)
    if precedent:
        sortie += lignes_comparaison(rapport, json.loads(precedent.read_text(encoding="utf-8")),
                                     precedent.name)
    elif args.comparer is not None:
        sortie += ["", "Comparaison : aucun rapport précédent."]

    DOSSIER_RAPPORTS.mkdir(exist_ok=True)
    base = DOSSIER_RAPPORTS / (f"score_{maintenant:%Y-%m-%d_%H%M%S}_{args.moteur}"
                               + ("_controle" if args.controle else ""))
    base.with_suffix(".json").write_text(
        json.dumps(rapport, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    base.with_suffix(".md").write_text(
        "# " + sortie[0] + "\n\n```\n" + "\n".join(sortie[2:]) + "\n```\n", encoding="utf-8")
    sortie += ["", f"Rapport enregistré : {base.with_suffix(".md").relative_to(DOSSIER_CORPUS.parent.parent)} (et .json)"]
    print("\n".join(sortie))


if __name__ == "__main__":
    main()
