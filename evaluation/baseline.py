
from pathlib import Path
import pandas as pd
import time
# Etape 1 : Charger les données
DOSSIER = Path("../data/dataset/")
DOCS = DOSSIER / "docs"
RESULTATS = Path("../data/dataset/results")
#labels = pd.read_csv(DOSSIER / "labels.csv", sep=";", dtype=str).fillna("")
#print(len(labels), "documents")
#print(labels["format"].value_counts())

# Etape 2 : lire le texte d'un document pdf
import pymupdf

def lire_texte(nom_fichier):
    chemin = DOCS / nom_fichier
    if chemin.suffix == ".pdf":
        doc = pymupdf.open(chemin)
        return "\n".join(page.get_text() for page in doc)
    return ""

#premier_pdf = labels[labels["format"]=="pdf"].iloc[0]["fichier"]
#print(premier_pdf)
#print(lire_texte(premier_pdf))
# Etape 3 : nettoyer le texte
import re
import unicodedata
def normaliser(texte):
    texte = texte.lower()
    texte = unicodedata.normalize("NFKD", texte)
    texte = "".join(c for c in texte if not unicodedata.combining(c))
    return texte

REGLES = [
    ("changement_coordonnees", r"coordonnees bancaires|nouveau compte|\brib\b"),
    ("relance_impaye",         r"relance|impaye|rappel de paiement"),
    ("reclamation",            r"reclamation|endommag|contest|defaut"),
    ("demande_devis",          r"cotation|offre de prix|devis pour|devis detaille|proposition chiffree"),
    ("bon_commande",           r"bon de commande"),
    ("devis",                  r"devis n"),
    ("facture",                r"facture n"),
]
def predire_categorie(texte):
    t = normaliser(texte)
    if t.strip() == "":
        return "incertain_autre"
    for categorie, motif in REGLES:
        if re.search(motif, t):
            return categorie
    return "incertain_autre"

"""pdfs = labels[labels["format"] == "pdf"]
bonnes = 0
for _, ligne in pdfs.iterrows():
    prediction = predire_categorie(lire_texte(ligne["fichier"]))
    print(repr(lire_texte(ligne["fichier"])[:80]))
    if prediction == ligne["categorie"]:
        bonnes += 1
    else:
        print(f"{ligne['fichier']} : attendu {ligne['categorie']}, prédit {prediction}")

print(f"{bonnes}/{len(pdfs)} catégories correctes sur les PDF")
"""
# Etape 4 extraction des éléments imortants
# 4.a Montant
def extraire_montant(texte):
    m = re.search(r"(\d{1,3}(?:[ .]\d{3})*)\s*(?:FCFA|F CFA|XAF)", texte)
    if m is None:
        return ""
    return m.group(1).replace(" ", "").replace(".", "")
MOIS = ["janvier", "fevrier", "mars", "avril", "mai", "juin", "juillet", "aout",
        "septembre", "octobre", "novembre", "decembre"]
# 4.b Date
def extraire_date(texte):
    t = normaliser(texte)
    m = re.search(r"le (\d{1,2})[/.-](\d{1,2})[/.-](\d{2,4})", t)
    if m:
        jour, mois, annee = m.groups()
        if len(annee) == 2:
            annee = "20" + annee
        return f"{annee}-{int(mois):02d}-{int(jour):02d}"
    m = re.search(r"le (\d{1,2}) (" + "|".join(MOIS) + r") (\d{4})", t)
    if m:
        jour, nom_mois, annee = m.groups()
        mois = MOIS.index(nom_mois) + 1
        return f"{annee}-{mois:02d}-{int(jour):02d}"
    return ""
# 4.c Numéro
def extraire_numero(texte, categorie):
    if categorie in ("facture", "devis", "bon_commande"):
        m = re.search(r"N°\s*([A-Z]{2,3}-\d{4}-\d{4})", texte)
    elif categorie in ("relance_impaye", "changement_coordonnees"):
        m = re.search(r"\b([A-Z]{2,3}-\d{4}-\d{4})\b", texte)
    else:
        return ""
    return m.group(1) if m else ""

# 4.d Emetteur
def extraire_emetteur(texte):
    for ligne in texte.split("\n"):
        if ligne.strip() != "":
            return ligne.strip()
    return ""

"""
pdfs = labels[labels["format"] == "pdf"]
scores = {"montant_ttc": 0, "date": 0, "numero": 0, "emetteur": 0}

for _, ligne in pdfs.iterrows():
    texte = lire_texte(ligne["fichier"])
    categorie = predire_categorie(texte)
    reponses = {
        "montant_ttc": extraire_montant(texte),
        "date": extraire_date(texte),
        "numero": extraire_numero(texte, categorie),
        "emetteur": extraire_emetteur(texte),
    }
    for champ, valeur in reponses.items():
        if valeur == ligne[champ]:
            scores[champ] += 1
        else:
            print(f"{ligne['fichier']} {champ} : attendu '{ligne[champ]}', trouvé '{valeur}'")

for champ, n in scores.items():
    print(f"{champ:<12} {n}/{len(pdfs)}")
"""
def predire_document(nom_fichier):
    debut = time.perf_counter()
    texte = lire_texte(nom_fichier)
    categorie = predire_categorie(texte)

    if texte.strip() == "":
        confiance = 0.0
    elif categorie == "incertain_autre":
        confiance = 0.5
    else:
        confiance = 1.0

    return {
        "fichier": nom_fichier,
        "categorie": categorie,
        "emetteur": extraire_emetteur(texte),
        "montant_ttc": extraire_montant(texte),
        "date": extraire_date(texte),
        "numero": extraire_numero(texte, categorie),
        "confiance": confiance,
        "tokens_entree": 0,
        "tokens_sortie": 0,
        "duree_s": round(time.perf_counter() - debut, 4),
    }

def main():
    labels = pd.read_csv(DOSSIER / "labels.csv", sep=";", dtype=str).fillna("")

    predictions = []
    for nom_fichier in labels["fichier"]:
        predictions.append(predire_document(nom_fichier))

    resultat = pd.DataFrame(predictions)
    RESULTATS.mkdir(exist_ok=True)
    sortie = RESULTATS / "predictions_baseline.csv"
    resultat.to_csv(sortie, sep=";", index=False)

    print(f"{len(resultat)} documents traités -> {sortie}")
    print(resultat["categorie"].value_counts())


if __name__ == "__main__":
    main()