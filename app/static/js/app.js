// Petites interactions des écrans (étape 1 : données fictives, aucun traitement réel).
// Rien ne quitte le navigateur : aucun envoi, ni vers le serveur local, ni ailleurs.

document.addEventListener("alpine:init", () => {
  const demo = JSON.parse(document.getElementById("donnees-demo").textContent);

  Alpine.data("ecranAnonymiser", () => ({
    documents: demo.anonymiser.documents.map((d) => ({ ...d })),
    nomDossier: demo.anonymiser.nom_dossier,
    elements: demo.anonymiser.elements.map((e) => ({ ...e })),
    nouveau: "",
    format: "meme",
    survol: false,

    get totalPassages() {
      return this.elements.reduce((somme, e) => somme + e.passages, 0);
    },
    get aVerifier() {
      return this.elements.filter((e) => e.a_verifier && !e.coche);
    },
    ajouterElement() {
      const valeur = this.nouveau.trim();
      if (!valeur) return;
      const n = this.elements.filter((e) => e.type === "Ajout manuel").length + 1;
      this.elements.push({
        coche: true, valeur, variantes: "", type: "Ajout manuel",
        code: `[AUTRE_${n}]`, passages: 1,
      });
      this.nouveau = "";
    },
    // Étape 1 : on affiche seulement le nom des fichiers choisis, sans les lire.
    ajouterFichiers(liste) {
      for (const f of liste) this.documents.push({ nom: f.name, info: "à analyser", alerte: false });
      this.survol = false;
    },
    creer() {
      alert("Démonstration (étape 1) : le masquage réel arrivera aux étapes suivantes.");
    },
  }));

  Alpine.data("ecranReinjecter", () => ({
    infos: demo.reinjecter,
    collerTexte: false,
    dossierConfirme: false, // jamais de choix silencieux : le CGP confirme le dossier
    texteColle: "",
    creer() {
      alert("Démonstration (étape 1) : la réinjection réelle arrivera à l'étape 7.");
    },
  }));

  Alpine.data("ecranDossiers", () => ({
    dossiers: demo.dossiers.map((d) => ({ ...d })),
    pluriel(n, mot) {
      return `${n} ${mot}${n > 1 ? "s" : ""}`;
    },
    supprimer(d) {
      if (confirm(`Supprimer la table du dossier ${d.nom} ? (démonstration : rien n'est effacé sur le disque)`)) {
        this.dossiers = this.dossiers.filter((x) => x !== d);
      }
    },
    exporterJournal() {
      alert("Démonstration (étape 1) : l'export du journal arrivera à l'étape 8.");
    },
  }));

  Alpine.data("ecranReglages", () => ({
    types: demo.reglages.types.map((t) => ({ ...t })),
    jamaisMasques: [...demo.reglages.jamais_masques],
    nouveau: "",
    ocr: demo.reglages.ocr,
    bloquerFuite: demo.reglages.bloquer_fuite,
    duree: demo.reglages.duree_jours,
    durees: demo.reglages.durees_possibles,
    ajouter() {
      const nom = this.nouveau.trim();
      if (nom && !this.jamaisMasques.includes(nom)) this.jamaisMasques.push(nom);
      this.nouveau = "";
    },
    retirer(nom) {
      this.jamaisMasques = this.jamaisMasques.filter((x) => x !== nom);
    },
  }));
});
