from pathlib import Path
import pandas as pd

# Etape 1 : Organisation des fichiers

LABELS = Path("../data/dataset")/"labels.csv"
PREDICTIONS = Path("../data/dataset/results")/"predictions_baseline.csv"

labels = pd.read_csv(LABELS, sep=";", dtype=str).fillna("")
predictions = pd.read_csv(PREDICTIONS, sep=";", dtype=str).fillna("")

df = labels.merge(predictions, on="fichier", suffixes=("_attendu", "_predit"))

print(len(df), "documents comparés")
print(df[["fichier", "categorie_attendu", "categorie_predit"]].head())

# Etape 2 : Métriques de classifications
bonnes = (df["categorie_attendu"]==df["categorie_predit"]).sum()
print(f"Exactitude : {bonnes}/{len(df)} = {bonnes/len(df):.0%}")

print(f"{'categorie':<24}{'précision':>10}{'rappel':>8}{'F1':>6}")
f1s = []

for cat in sorted(df["categorie_attendu"].unique()):
    vp = ((df["categorie_predit"]==cat) & (df["categorie_attendu"]==cat)).sum()
    predits = (df["categorie_predit"]==cat).sum()
    reels = (df["categorie_attendu"]==cat).sum()

    precision =  vp/predits if predits > 0 else 0
    rappel = vp/reels if reels > 0 else 0
    f1 = 2 * precision * rappel / (precision + rappel) if precision + rappel > 0 else 0
    f1s.append(f1)
    print(f"{cat:<24}{precision:>10.2f}{rappel:>8.2f}{f1:>6.2f}")

print(f"F1 moyen (macro) : {sum(f1s)/len(f1s):.2f}")
# 3. Exactitude des champs
print("\nEXTRACTION (bonnes réponses)")
for champ in ["montant_ttc", "date", "numero", "emetteur"]:
    juste = df[f"{champ}_attendu"] == df[f"{champ}_predit"]
    a_extraire = df[f"{champ}_attendu"] != ""
    print(f"  {champ:<12} tous : {juste.mean():.0%}   "
          f"seulement là où il y a une valeur : {juste[a_extraire].mean():.0%}")
# 4. Résultats par difficulté et par format
df["categorie_juste"] = df["categorie_attendu"] == df["categorie_predit"]

print("\nPAR DIFFICULTÉ (exactitude catégorie)")
print(df.groupby("difficulte")["categorie_juste"].mean().round(2))

print("\nPAR FORMAT")
print(df.groupby("format")["categorie_juste"].mean().round(2))