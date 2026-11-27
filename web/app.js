const STATUTS = {
  recu: { libelle: "Reçu", couleur: "#6A8FB5" },
  pris_en_charge: { libelle: "Pris en charge", couleur: "#D9A441" },
  resolu: { libelle: "Résolu", couleur: "#4E9A7B" },
  rejete: { libelle: "Rejeté", couleur: "#C4604F" },
};
const CENTRE = [6.8276, -5.2893];

let carte = null;
let groupe = null;
let signalements = [];
let selection = null;
let premierChargement = true;
let utilisateurCourant = null;
const adresses = new Map();
const adressesEnCours = new Map();

const el = (id) => document.getElementById(id);

function creer(balise, classe, texte) {
  const noeud = document.createElement(balise);
  if (classe) noeud.className = classe;
  if (texte !== undefined) noeud.textContent = texte;
  return noeud;
}

function formaterDate(brut) {
  if (!brut) return "";
  const date = new Date(brut);
  return Number.isNaN(date.getTime())
    ? ""
    : date.toLocaleString("fr-FR", { dateStyle: "short", timeStyle: "short" });
}

function messageErreur(erreur) {
  if (erreur instanceof TypeError) {
    return "Impossible de joindre le serveur. Vérifie ta connexion.";
  }
  return erreur instanceof Error ? erreur.message : "Une erreur inattendue est survenue.";
}

async function api(chemin, options = {}) {
  const entetes = { ...(options.headers || {}) };
  const token = sessionStorage.getItem("token");
  if (token) entetes["Authorization"] = "Bearer " + token;
  if (options.body && !(options.body instanceof FormData)) {
    entetes["Content-Type"] = "application/json";
  }
  const reponse = await fetch(chemin, { ...options, headers: entetes });
  if (reponse.status === 401 && token) {
    deconnecter();
    throw new Error("Session expirée");
  }
  return reponse;
}

function deconnecter() {
  sessionStorage.removeItem("token");
  signalements = [];
  selection = null;
  utilisateurCourant = null;
  el("vue-app").hidden = true;
  el("vue-connexion").hidden = false;
  el("tab-administration").hidden = true;
  el("vue-app").classList.remove("admin-actif");
}

function initCarte() {
  if (carte) return;
  if (!window.L) {
    throw new Error("La carte n'a pas pu être chargée. Vérifie ta connexion puis actualise la page.");
  }
  carte = L.map("carte").setView(CENTRE, 13);
  L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
    maxZoom: 19,
    attribution: "© OpenStreetMap",
  }).addTo(carte);
  groupe = L.layerGroup().addTo(carte);

  const filtre = el("filtre-statut");
  const choix = el("select-statut");
  for (const [code, info] of Object.entries(STATUTS)) {
    filtre.append(new Option(info.libelle, code));
    choix.append(new Option(info.libelle, code));
  }
}

function afficherResume() {
  const conteneur = el("resume");
  conteneur.replaceChildren();
  for (const [code, info] of Object.entries(STATUTS)) {
    const nombre = signalements.filter((s) => s.statut === code).length;
    const bloc = creer("div", "resume-item");
    const point = creer("span", "point");
    point.style.backgroundColor = info.couleur;
    bloc.append(point, creer("strong", "", String(nombre)), creer("span", "", info.libelle));
    conteneur.append(bloc);
  }
}

function afficherMarqueurs(visibles) {
  groupe.clearLayers();
  const points = [];
  for (const s of visibles) {
    if (s.latitude == null || s.longitude == null) continue;
    const info = STATUTS[s.statut] || STATUTS.recu;
    const choisi = s.id_signalement === selection;
    const marqueur = L.circleMarker([s.latitude, s.longitude], {
      radius: choisi ? 12 : 9,
      color: choisi ? "#26302B" : "#FFFFFF",
      weight: choisi ? 3 : 2,
      fillColor: info.couleur,
      fillOpacity: 1,
    });
    marqueur.bindTooltip(creer("span", "", info.libelle + " : " + s.description.slice(0, 40)));
    marqueur.on("click", () => choisir(s.id_signalement));
    marqueur.addTo(groupe);
    points.push([s.latitude, s.longitude]);
  }
  return points;
}

function afficherListe() {
  const filtre = el("filtre-statut").value;
  const visibles = signalements.filter((s) => !filtre || s.statut === filtre);
  const liste = el("liste");
  liste.replaceChildren();
  el("message-liste").textContent = visibles.length ? "" : "Aucun signalement à afficher.";

  for (const s of visibles) {
    const info = STATUTS[s.statut] || STATUTS.recu;
    const bouton = creer("button", "element");
    bouton.type = "button";
    if (s.id_signalement === selection) bouton.setAttribute("aria-current", "true");

    const point = creer("span", "point");
    point.style.backgroundColor = info.couleur;
    const meta = creer("span", "meta");
    meta.append(point, creer("strong", "", info.libelle), creer("span", "", formaterDate(s.date_creation)));
    const categorie = categories.find((item) => item.id_categorie === s.id_categorie);
    if (categorie) {
      meta.append(creer("span", "categorie", categorie.nom_categorie));
    } else if (s.categorie_ia) {
      meta.append(creer("span", "categorie", s.categorie_ia));
    }

    bouton.append(creer("span", "element-texte", s.description), meta);
    bouton.addEventListener("click", () => choisir(s.id_signalement));

    const ligne = creer("li");
    ligne.append(bouton);
    liste.append(ligne);
  }
  return afficherMarqueurs(visibles);
}

function filtrerSignalements() {
  const filtre = el("filtre-statut").value;
  const selectionVisible = signalements.some(
    (s) => s.id_signalement === selection && (!filtre || s.statut === filtre),
  );
  if (!selectionVisible) selection = null;
  afficherListe();
  afficherDetail();
}

function positionGps(s) {
  return "Coordonnées GPS : " + Number(s.latitude).toFixed(6) + " ; " + Number(s.longitude).toFixed(6);
}

async function chargerAdresse(s) {
  const position = el("detail-position");
  const attribution = el("detail-attribution");
  attribution.hidden = true;
  if (s.latitude == null || s.longitude == null) {
    position.textContent = "Position non renseignée";
    return;
  }

  const latitude = Number(s.latitude);
  const longitude = Number(s.longitude);
  const cle = latitude.toFixed(5) + "," + longitude.toFixed(5);
  const afficherAdresse = (adresse) => {
    if (selection !== s.id_signalement) return;
    if (adresse) {
      position.textContent = "Adresse : " + adresse + " · " + positionGps(s);
      attribution.hidden = false;
    } else {
      position.textContent = "Adresse introuvable. " + positionGps(s);
    }
  };
  if (adresses.has(cle)) {
    afficherAdresse(adresses.get(cle));
    return;
  }

  position.textContent = "Recherche de l’adresse…";
  let demande = adressesEnCours.get(cle);
  if (!demande) {
    const params = new URLSearchParams({ latitude: String(latitude), longitude: String(longitude) });
    demande = (async () => {
      const reponse = await api("/geocodage/inverse?" + params.toString());
      if (!reponse.ok) {
        throw new Error("Géocodage indisponible (code " + reponse.status + ").");
      }
      const resultat = await reponse.json();
      if (!resultat || (resultat.adresse !== null && typeof resultat.adresse !== "string")) {
        throw new Error("Réponse de géocodage invalide.");
      }
      adresses.set(cle, resultat.adresse);
      return resultat.adresse;
    })();
    adressesEnCours.set(cle, demande);
  }

  try {
    afficherAdresse(await demande);
  } catch (erreur) {
    if (selection === s.id_signalement) {
      position.textContent = messageErreur(erreur) + " " + positionGps(s);
    }
  } finally {
    if (adressesEnCours.get(cle) === demande) adressesEnCours.delete(cle);
  }
}

function afficherDetail() {
  const s = signalements.find((x) => x.id_signalement === selection);
  const detail = el("detail");
  if (!s) {
    detail.hidden = true;
    return;
  }
  const info = STATUTS[s.statut] || STATUTS.recu;
  detail.hidden = false;
  el("detail-titre").textContent = "Signalement n° " + s.id_signalement;
  el("detail-statut-texte").textContent = info.libelle;
  el("detail-point").style.backgroundColor = info.couleur;
  el("detail-date").textContent = "Envoyé le " + formaterDate(s.date_creation);
  el("detail-description").textContent = s.description;
  const categorieDetail = categories.find((item) => item.id_categorie === s.id_categorie);
  el("detail-categorie").textContent = categorieDetail
    ? "Catégorie retenue : " + categorieDetail.nom_categorie
    : s.categorie_ia
      ? "Catégorie proposée par l'IA : " + s.categorie_ia
      : "Catégorie non déterminée";
  void chargerAdresse(s);

  const galerie = el("detail-photos");
  const noms = s.photos && s.photos.length ? s.photos : (s.photo ? [s.photo] : []);
  galerie.replaceChildren();
  noms.forEach((nom, i) => {
    const lien = document.createElement("a");
    lien.href = "/photos/" + encodeURIComponent(nom);
    lien.target = "_blank";
    lien.rel = "noopener noreferrer";
    const image = document.createElement("img");
    image.src = "/photos/" + encodeURIComponent(nom);
    image.alt = "Photo " + (i + 1) + " sur " + noms.length;
    lien.appendChild(image);
    galerie.appendChild(lien);
  });
  galerie.hidden = noms.length === 0;
  el("select-statut").value = s.statut;
  el("message-statut").textContent = "";
}

function choisir(id) {
  selection = id;
  afficherListe();
  afficherDetail();
  const s = signalements.find((x) => x.id_signalement === id);
  if (s && s.latitude != null && s.longitude != null) {
    carte.setView([s.latitude, s.longitude], Math.max(carte.getZoom(), 15));
  }
}

async function charger() {
  el("message-liste").textContent = "Chargement…";
  try {
    const reponse = await api("/signalements");
    if (!reponse.ok) {
      el("message-liste").textContent = reponse.status === 403
        ? "Accès réservé aux agents et aux administrateurs."
        : "Impossible de charger les signalements (code " + reponse.status + ").";
      return;
    }
    const donnees = await reponse.json();
    if (!Array.isArray(donnees)) {
      throw new Error("Réponse invalide du serveur");
    }
    signalements = donnees;
    const filtre = el("filtre-statut").value;
    if (!signalements.some(
      (s) => s.id_signalement === selection && (!filtre || s.statut === filtre),
    )) selection = null;
    afficherResume();
    const points = afficherListe();
    afficherDetail();
    if (premierChargement && points.length > 0) {
      carte.fitBounds(points, { padding: [40, 40], maxZoom: 16 });
    }
    premierChargement = false;
  } catch (erreur) {
    el("message-liste").textContent = messageErreur(erreur);
  }
}

async function ouvrirApp() {
  const reponse = await api("/moi");
  if (!reponse.ok) {
    throw new Error(reponse.status === 403
      ? "Impossible de vérifier les droits de ce compte."
      : "Profil indisponible (code " + reponse.status + ").");
  }
  const moi = await reponse.json();
  if (!["agent", "administrateur"].includes(moi.role)) {
    sessionStorage.removeItem("token");
    return false;
  }
  utilisateurCourant = moi;
  const estAdministrateur = moi.role === "administrateur";
  el("role-agent").textContent = estAdministrateur ? "Administrateur" : "Agent";
  el("menu-legende").textContent = estAdministrateur
    ? "ESPACE ADMINISTRATEUR"
    : "ESPACE AGENT";
  el("tab-administration").hidden = !estAdministrateur;
  el("vue-app").classList.toggle("admin-actif", estAdministrateur);
  el("nom-agent").textContent = moi.prenom + " " + moi.nom;
  el("vue-connexion").hidden = true;
  el("vue-app").hidden = false;
  initCarte();
  carte.invalidateSize();
  await chargerCategories();
  await charger();
  afficherOnglet(estAdministrateur ? "administration" : "tableau");
  return true;
}

el("btn-afficher").addEventListener("click", () => {
  const champ = el("mot-de-passe");
  const visible = champ.type === "text";
  champ.type = visible ? "password" : "text";
  el("btn-afficher").textContent = visible ? "Afficher" : "Masquer";
  el("btn-afficher").setAttribute("aria-pressed", String(!visible));
});

el("form-connexion").addEventListener("submit", async (evenement) => {
  evenement.preventDefault();
  const erreur = el("erreur-connexion");
  const bouton = el("btn-connexion");
  erreur.textContent = "";
  bouton.disabled = true;
  bouton.textContent = "Connexion…";
  try {
    const reponse = await fetch("/connexion", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        email: el("email").value.trim(),
        mot_de_passe: el("mot-de-passe").value,
      }),
    });
    if (!reponse.ok) {
      erreur.textContent = reponse.status === 429
        ? "Trop de tentatives. Réessaie dans 10 minutes."
        : reponse.status === 401
          ? "Email ou mot de passe incorrect."
          : "Connexion impossible (code " + reponse.status + ").";
      return;
    }
    const donnees = await reponse.json();
    sessionStorage.setItem("token", donnees.access_token);
    const accepte = await ouvrirApp();
    if (!accepte) erreur.textContent = "Cet espace est réservé aux agents et aux administrateurs.";
  } catch (erreurConnexion) {
    el("vue-app").hidden = true;
    el("vue-connexion").hidden = false;
    erreur.textContent = messageErreur(erreurConnexion);
  } finally {
    bouton.disabled = false;
    bouton.textContent = "Se connecter";
  }
});

el("form-statut").addEventListener("submit", async (evenement) => {
  evenement.preventDefault();
  const s = signalements.find((x) => x.id_signalement === selection);
  if (!s) return;
  const bouton = el("btn-statut");
  const message = el("message-statut");
  bouton.disabled = true;
  message.textContent = "Enregistrement…";
  try {
    const reponse = await api("/signalements/" + s.id_signalement + "/statut", {
      method: "PATCH",
      body: JSON.stringify({ nouveau_statut: el("select-statut").value }),
    });
    if (reponse.ok) {
      Object.assign(s, await reponse.json());
      afficherResume();
      afficherListe();
      afficherDetail();
      el("message-statut").textContent = "Statut enregistré.";
      el("select-categorie").value = s.id_categorie != null ? String(s.id_categorie) : "";
      el("message-categorie").textContent = "";
      el("message-commentaire").textContent = "";
      chargerCommentaires(s.id_signalement);
    } else {
      message.textContent = "Le statut n'a pas pu être enregistré (code " + reponse.status + ").";
    }
  } catch (e) {
    message.textContent = messageErreur(e);
  } finally {
    bouton.disabled = false;
  }
});

el("filtre-statut").addEventListener("change", filtrerSignalements);
el("btn-actualiser").addEventListener("click", charger);
el("btn-deconnexion").addEventListener("click", deconnecter);

if (sessionStorage.getItem("token")) {
  ouvrirApp().then((ok) => {
    if (!ok) {
      deconnecter();
      el("erreur-connexion").textContent = "Cet espace est réservé aux agents et aux administrateurs.";
    }
  }).catch((erreur) => {
    el("vue-app").hidden = true;
    el("vue-connexion").hidden = false;
    el("erreur-connexion").textContent = messageErreur(erreur);
  });
}

const COULEUR_GRAPHIQUE = "#2F6B57";
const graphiques = {};
const sansAnimation = window.matchMedia("(prefers-reduced-motion: reduce)").matches;

function afficherOnglet(nom) {
  if (nom === "administration" && utilisateurCourant?.role !== "administrateur") {
    nom = "tableau";
  }
  const tableau = nom === "tableau";
  const signalementsActifs = nom === "signalements";
  const administrationActive = nom === "administration";
  el("onglet-tableau").hidden = !tableau;
  el("onglet-signalements").hidden = !signalementsActifs;
  el("onglet-administration").hidden = !administrationActive;
  el("titre-page").textContent = tableau
    ? "Tableau de bord"
    : signalementsActifs
      ? "Signalements"
      : "Administration";
  for (const [section, bouton] of [
    ["tableau", "tab-tableau"],
    ["signalements", "tab-signalements"],
    ["administration", "tab-administration"],
  ]) {
    if (section === nom) el(bouton).setAttribute("aria-current", "page");
    else el(bouton).removeAttribute("aria-current");
  }
  if (tableau) {
    chargerTableau();
  } else if (signalementsActifs && carte) {
    carte.invalidateSize();
  } else if (administrationActive) {
    chargerAdministration();
  }
}

function formaterDelai(heures) {
  if (heures == null) return "–";
  if (heures < 48) return Math.round(heures) + " h";
  return (heures / 24).toFixed(1).replace(".", ",") + " jours";
}

function dessiner(idCanvas, config) {
  if (graphiques[idCanvas]) graphiques[idCanvas].destroy();
  graphiques[idCanvas] = new Chart(el(idCanvas), config);
}

function afficherIndicateurs(stats) {
  el("kpi-total").textContent = stats.total;
  el("kpi-resolus").textContent = stats.resolus;
  el("kpi-attente").textContent = stats.en_attente;
  el("kpi-delai").textContent = formaterDelai(stats.delai_moyen_heures);
}

function dessinerCategories(lignes) {
  dessiner("graph-categories", {
    type: "bar",
    data: {
      labels: lignes.map((l) => l.categorie),
      datasets: [{
        label: "Signalements",
        data: lignes.map((l) => l.nombre),
        backgroundColor: COULEUR_GRAPHIQUE,
        borderRadius: 4,
      }],
    },
    options: {
      indexAxis: "y",
      responsive: true,
      maintainAspectRatio: false,
      animation: !sansAnimation,
      plugins: { legend: { display: false } },
      scales: {
        x: {
          beginAtZero: true,
          ticks: { precision: 0 },
          title: { display: true, text: "Nombre de signalements" },
        },
      },
    },
  });

  const corps = el("table-categories");
  corps.replaceChildren();
  for (const l of lignes) {
    const ligne = creer("tr");
    ligne.append(creer("td", "", l.categorie), creer("td", "nombre", String(l.nombre)));
    corps.append(ligne);
  }
}

function dessinerJours(jours) {
  dessiner("graph-jours", {
    type: "bar",
    data: {
      labels: jours.map((j) => j.date.slice(8, 10) + "/" + j.date.slice(5, 7)),
      datasets: [{
        label: "Signalements",
        data: jours.map((j) => j.nombre),
        backgroundColor: COULEUR_GRAPHIQUE,
        borderRadius: 3,
      }],
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      animation: !sansAnimation,
      plugins: { legend: { display: false } },
      scales: {
        y: {
          beginAtZero: true,
          ticks: { precision: 0 },
          title: { display: true, text: "Signalements par jour" },
        },
        x: { ticks: { maxTicksLimit: 10 } },
      },
    },
  });
  const total = jours.reduce((somme, j) => somme + j.nombre, 0);
  el("resume-jours").textContent = total + " signalement(s) sur les " + jours.length + " derniers jours.";
}

async function chargerTableau() {
  const message = el("message-tableau");
  message.textContent = "Chargement…";
  try {
    const reponse = await api("/statistiques?jours=30");
    if (!reponse.ok) {
      message.textContent = "Impossible de charger les statistiques (code " + reponse.status + ").";
      return;
    }
    const stats = await reponse.json();
    message.textContent = "";
    afficherIndicateurs(stats);
    dessinerCategories(stats.par_categorie);
    dessinerJours(stats.par_jour);
  } catch (erreur) {
    message.textContent = "Impossible de joindre le serveur. Vérifie ta connexion.";
  }
}

el("tab-signalements").addEventListener("click", () => afficherOnglet("signalements"));
el("tab-tableau").addEventListener("click", () => afficherOnglet("tableau"));
el("tab-administration").addEventListener("click", () => afficherOnglet("administration"));

let categories = [];

function remplirSelectCategories() {
  const select = el("select-categorie");
  if (!select) return;
  select.replaceChildren();
  select.append(new Option("Non classé", ""));
  for (const categorie of categories) {
    select.append(new Option(categorie.nom_categorie, String(categorie.id_categorie)));
  }
}

async function chargerCategories() {
  const reponse = await api("/categories");
  if (!reponse.ok) return;
  categories = await reponse.json();
  remplirSelectCategories();
}

async function chargerCommentaires(id) {
  const liste = el("liste-commentaires");
  const vide = el("vide-commentaires");
  try {
    const reponse = await api("/signalements/" + id + "/commentaires");
    if (selection !== id) return;
    liste.replaceChildren();
    if (!reponse.ok) {
      vide.textContent = "Impossible de charger les commentaires.";
      vide.hidden = false;
      return;
    }
    const commentaires = await reponse.json();
    vide.textContent = "Aucun commentaire pour le moment.";
    vide.hidden = commentaires.length > 0;
    for (const c of commentaires) {
      const item = creer("li", "commentaire");
      item.append(
        creer("p", "", c.texte),
        creer("p", "meta", c.auteur + " · " + formaterDate(c.date_commentaire))
      );
      liste.append(item);
    }
  } catch (erreur) {
    vide.textContent = "Impossible de joindre le serveur.";
    vide.hidden = false;
  }
}

el("form-categorie").addEventListener("submit", async (evenement) => {
  evenement.preventDefault();
  const s = signalements.find((x) => x.id_signalement === selection);
  if (!s) return;
  const message = el("message-categorie");
  const choix = el("select-categorie").value;
  if (choix === "") {
    message.textContent = "Choisis une catégorie dans la liste.";
    return;
  }
  const bouton = el("btn-categorie");
  bouton.disabled = true;
  message.textContent = "Enregistrement…";
  try {
    const reponse = await api("/signalements/" + s.id_signalement + "/categorie", {
      method: "PATCH",
      body: JSON.stringify({ id_categorie: Number(choix) }),
    });
    if (reponse.ok) {
      Object.assign(s, await reponse.json());
      message.textContent = "Catégorie enregistrée.";
    } else {
      message.textContent = "La catégorie n'a pas pu être enregistrée (code " + reponse.status + ").";
    }
  } catch (erreur) {
    message.textContent = "Impossible de joindre le serveur.";
  } finally {
    bouton.disabled = false;
  }
});

el("form-commentaire").addEventListener("submit", async (evenement) => {
  evenement.preventDefault();
  const s = signalements.find((x) => x.id_signalement === selection);
  if (!s) return;
  const champ = el("texte-commentaire");
  const message = el("message-commentaire");
  const texte = champ.value.trim();
  if (!texte) {
    message.textContent = "Écris un commentaire avant de publier.";
    return;
  }
  const bouton = el("btn-commentaire");
  bouton.disabled = true;
  message.textContent = "Publication…";
  try {
    const reponse = await api("/signalements/" + s.id_signalement + "/commentaires", {
      method: "POST",
      body: JSON.stringify({ texte }),
    });
    if (reponse.ok) {
      champ.value = "";
      message.textContent = "Commentaire publié.";
      chargerCommentaires(s.id_signalement);
    } else {
      message.textContent = "Le commentaire n'a pas pu être publié (code " + reponse.status + ").";
    }
  } catch (erreur) {
    message.textContent = "Impossible de joindre le serveur.";
  } finally {
    bouton.disabled = false;
  }
});

async function erreurReponseAdmin(reponse, action) {
  try {
    const donnees = await reponse.json();
    if (typeof donnees.detail === "string") return donnees.detail;
  } catch (erreur) {
    if (!(erreur instanceof SyntaxError)) throw erreur;
  }
  return action + " (code " + reponse.status + ").";
}

async function chargerAdministration() {
  if (utilisateurCourant?.role !== "administrateur") return;
  const message = el("message-administration");
  message.textContent = "Chargement de l’administration…";
  try {
    const [reponseUtilisateurs, reponseCategories] = await Promise.all([
      api("/admin/utilisateurs"),
      api("/categories"),
    ]);
    if (!reponseUtilisateurs.ok) {
      message.textContent = await erreurReponseAdmin(
        reponseUtilisateurs,
        "Impossible de charger les comptes",
      );
      return;
    }
    if (!reponseCategories.ok) {
      message.textContent = await erreurReponseAdmin(
        reponseCategories,
        "Impossible de charger les catégories",
      );
      return;
    }
    const [utilisateurs, listeCategories] = await Promise.all([
      reponseUtilisateurs.json(),
      reponseCategories.json(),
    ]);
    if (!Array.isArray(utilisateurs) || !Array.isArray(listeCategories)) {
      throw new Error("Réponse d’administration invalide.");
    }
    categories = listeCategories;
    remplirSelectCategories();
    afficherUtilisateursAdmin(utilisateurs);
    afficherCategoriesAdmin(listeCategories);
    message.textContent = "";
  } catch (erreur) {
    message.textContent = messageErreur(erreur);
  }
}

function afficherUtilisateursAdmin(utilisateurs) {
  const liste = el("liste-admin-utilisateurs");
  liste.replaceChildren();
  for (const utilisateur of utilisateurs) {
    const ligne = creer("tr");
    ligne.append(
      creer("td", "", utilisateur.prenom),
      creer("td", "", utilisateur.nom),
      creer("td", "", utilisateur.email),
      creer("td", "", utilisateur.telephone || "—"),
    );

    const choixRole = document.createElement("select");
    choixRole.setAttribute("aria-label", "Rôle de " + utilisateur.prenom + " " + utilisateur.nom);
    choixRole.append(new Option("Agent", "agent"), new Option("Administrateur", "administrateur"));
    choixRole.value = utilisateur.role;
    const estSonPropreCompte = utilisateur.id_utilisateur === utilisateurCourant.id_utilisateur;
    choixRole.disabled = estSonPropreCompte;
    const celluleRole = creer("td");
    celluleRole.append(choixRole);

    const enregistrer = creer("button", "bouton secondaire", "Enregistrer");
    enregistrer.type = "button";
    enregistrer.disabled = estSonPropreCompte || choixRole.value === utilisateur.role;
    choixRole.addEventListener("change", () => {
      enregistrer.disabled = estSonPropreCompte || choixRole.value === utilisateur.role;
    });
    enregistrer.addEventListener("click", () => {
      modifierRoleAdmin(utilisateur, choixRole.value, enregistrer);
    });
    const actions = creer("div", "admin-actions");
    actions.append(enregistrer);
    const celluleAction = creer("td");
    celluleAction.append(actions);
    ligne.append(celluleRole, celluleAction);
    liste.append(ligne);
  }
}

function afficherCategoriesAdmin(listeCategories) {
  const liste = el("liste-admin-categories");
  liste.replaceChildren();
  for (const categorie of listeCategories) {
    const ligne = creer("tr");
    const champ = document.createElement("input");
    champ.type = "text";
    champ.maxLength = 100;
    champ.value = categorie.nom_categorie;
    champ.setAttribute("aria-label", "Nom de la catégorie " + categorie.nom_categorie);
    const celluleNom = creer("td");
    celluleNom.append(champ);

    const renommer = creer("button", "bouton secondaire", "Renommer");
    renommer.type = "button";
    renommer.addEventListener("click", () => {
      modifierCategorieAdmin(categorie, champ, renommer);
    });
    const supprimer = creer("button", "bouton secondaire admin-supprimer", "Supprimer");
    supprimer.type = "button";
    supprimer.addEventListener("click", () => {
      supprimerCategorieAdmin(categorie, supprimer);
    });
    const actions = creer("div", "admin-actions");
    actions.append(renommer, supprimer);
    const celluleActions = creer("td");
    celluleActions.append(actions);
    ligne.append(celluleNom, celluleActions);
    liste.append(ligne);
  }
}

async function modifierRoleAdmin(utilisateur, role, bouton) {
  const message = el("message-administration");
  bouton.disabled = true;
  try {
    const reponse = await api("/admin/utilisateurs/" + utilisateur.id_utilisateur, {
      method: "PATCH",
      body: JSON.stringify({ role }),
    });
    if (!reponse.ok) {
      message.textContent = await erreurReponseAdmin(reponse, "Impossible de modifier le rôle");
      return;
    }
    await chargerAdministration();
    message.textContent = "Le rôle de " + utilisateur.prenom + " " + utilisateur.nom + " a été mis à jour.";
  } catch (erreur) {
    message.textContent = messageErreur(erreur);
  } finally {
    bouton.disabled = false;
  }
}

async function modifierCategorieAdmin(categorie, champ, bouton) {
  const message = el("message-administration");
  const nom = champ.value.trim();
  if (!nom) {
    message.textContent = "Le nom de catégorie est obligatoire.";
    champ.focus();
    return;
  }
  bouton.disabled = true;
  try {
    const reponse = await api("/admin/categories/" + categorie.id_categorie, {
      method: "PATCH",
      body: JSON.stringify({ nom_categorie: nom }),
    });
    if (!reponse.ok) {
      message.textContent = await erreurReponseAdmin(reponse, "Impossible de renommer la catégorie");
      return;
    }
    await chargerAdministration();
    message.textContent = "La catégorie a été renommée.";
  } catch (erreur) {
    message.textContent = messageErreur(erreur);
  } finally {
    bouton.disabled = false;
  }
}

async function supprimerCategorieAdmin(categorie, bouton) {
  if (!window.confirm("Supprimer la catégorie « " + categorie.nom_categorie + " » ?")) return;
  const message = el("message-administration");
  bouton.disabled = true;
  try {
    const reponse = await api("/admin/categories/" + categorie.id_categorie, {
      method: "DELETE",
    });
    if (!reponse.ok) {
      message.textContent = await erreurReponseAdmin(reponse, "Impossible de supprimer la catégorie");
      return;
    }
    await chargerAdministration();
    message.textContent = "La catégorie a été supprimée.";
  } catch (erreur) {
    message.textContent = messageErreur(erreur);
  } finally {
    bouton.disabled = false;
  }
}

el("btn-actualiser-admin").addEventListener("click", chargerAdministration);

el("form-admin-utilisateur").addEventListener("submit", async (evenement) => {
  evenement.preventDefault();
  const formulaire = evenement.currentTarget;
  const bouton = el("btn-creer-compte");
  const message = el("message-administration");
  bouton.disabled = true;
  message.textContent = "Création du compte…";
  try {
    const reponse = await api("/admin/utilisateurs", {
      method: "POST",
      body: JSON.stringify({
        prenom: el("admin-prenom").value.trim(),
        nom: el("admin-nom").value.trim(),
        email: el("admin-email").value.trim(),
        telephone: el("admin-telephone").value.trim() || null,
        mot_de_passe: el("admin-mot-de-passe").value,
        role: el("admin-role").value,
      }),
    });
    if (!reponse.ok) {
      message.textContent = await erreurReponseAdmin(reponse, "Impossible de créer le compte");
      return;
    }
    formulaire.reset();
    await chargerAdministration();
    message.textContent = "Le compte a été créé.";
  } catch (erreur) {
    message.textContent = messageErreur(erreur);
  } finally {
    bouton.disabled = false;
  }
});

el("form-admin-categorie").addEventListener("submit", async (evenement) => {
  evenement.preventDefault();
  const formulaire = evenement.currentTarget;
  const bouton = el("btn-creer-categorie");
  const champ = el("admin-nom-categorie");
  const message = el("message-administration");
  bouton.disabled = true;
  message.textContent = "Ajout de la catégorie…";
  try {
    const reponse = await api("/admin/categories", {
      method: "POST",
      body: JSON.stringify({ nom_categorie: champ.value.trim() }),
    });
    if (!reponse.ok) {
      message.textContent = await erreurReponseAdmin(reponse, "Impossible d’ajouter la catégorie");
      return;
    }
    formulaire.reset();
    await chargerAdministration();
    message.textContent = "La catégorie a été ajoutée.";
  } catch (erreur) {
    message.textContent = messageErreur(erreur);
  } finally {
    bouton.disabled = false;
  }
});