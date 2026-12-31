# Dispatcher intelligent de dossiers entrants

> Projet fil rouge d'un parcours de montée en compétences en **IA appliquée** (8 semaines).
> Le système lit les documents reçus par une organisation (factures, devis, courriers, réclamations…),
> comprend leur intention, choisit le modèle le plus adapté, décide de l'action à mener
> et résiste aux tentatives de détournement.

![Statut](https://img.shields.io/badge/statut-semaine%200-blue) ![Python](https://img.shields.io/badge/python-3.10%2B-informational) ![Licence](https://img.shields.io/badge/licence-MIT-green)

---

## Sommaire

1. [Le problème](#le-problème)
2. [Chaîne de traitement](#chaîne-de-traitement)
3. [Structure du dépôt](#structure-du-dépôt)
4. [Installation](#installation)
5. [Jeu de référence](#jeu-de-référence)
6. [Base de référence](#base-de-référence)
7. [Évaluation](#évaluation)
8. [Feuille de route](#feuille-de-route)
9. [Résultats](#résultats)
10. [Sécurité et confidentialité](#sécurité-et-confidentialité)
11. [Ressources](#ressources)

---

## Le problème

Une PME, un cabinet ou un service financier reçoit chaque jour des dizaines de documents sous forme de PDF, de scans, de photos ou d'emails. Leur tri manuel est lent, source d'erreurs et expose à la fraude : une fausse demande de changement de coordonnées bancaires, par exemple.

**Objectif :** automatiser ce tri de bout en bout, en mesurant à chaque étape la qualité, le coût et les risques, et en gardant un humain dans la boucle dès que le système doute.

## Chaîne de traitement

```
 ┌───────────┐   ┌──────────────┐   ┌────────────────┐   ┌──────────┐   ┌───────────┐   ┌────────────┐
 │ Réception │ → │ OCR &        │ → │ Classification │ → │ Routage  │ → │ Décision  │ → │ Escalade   │
 │ PDF, scan │   │ extraction   │   │ intention +    │   │ petit /  │   │ workflow +│   │ validation │
 │ photo,mail│   │ champs clés  │   │ confiance      │   │ grand /  │   │ prédiction│   │ humaine    │
 └───────────┘   └──────────────┘   └────────────────┘   │ local    │   │ de risque │   └────────────┘
                                                         └──────────┘   └───────────┘
 ════════════════════════ Sécurité appliquée à chaque étape (OWASP Top 10 LLM 2025) ════════════════════════
```

| Étape | Rôle | Outils envisagés |
|---|---|---|
| OCR et extraction | Transformer un document en données structurées (montant, date, émetteur, numéro) | Docling, Granite-Docling |
| Classification | Attribuer une catégorie et un score de confiance | LLM (prompt, few-shot), TF-IDF + régression logistique |
| Routage | Envoyer chaque requête au modèle le moins cher capable de la traiter | RouteLLM, classifieur maison |
| Décision | Appliquer les règles métier, puis un agent pour les cas ambigus | Workflow déterministe, modèle de risque |
| Escalade | Transmettre à un humain en dessous d'un seuil de confiance | Seuil calibré sur le jeu de test |
| Sécurité | Bloquer les injections de prompt, les sorties invalides et les fraudes | Validation de schéma, séparation instructions / contenu |

## Structure du dépôt

```
dispatcher-intelligent/
├── README.md
├── requirements.txt
├── .env.example               # clés d'API (jamais de vraie clé dans le dépôt)
├── config.yaml                # seuils, modèles, prix par token
│
├── data/
│   ├── generate_dataset.py    # générateur du jeu de référence synthétique
│   ├── dataset/               # documents + labels.csv (non versionné, voir .gitignore)
│   └── reel/                  # documents réels anonymisés (non versionné)
│
├── src/
│   ├── extraction/            # semaines 1-2 : OCR et extraction de champs
│   ├── classification/        # semaines 3-4 : classifieurs comparés
│   ├── routage/               # semaine 5 : routeur de modèles
│   ├── decision/              # semaines 6-7 : workflow, agent, escalade
│   └── securite/              # semaine 8 : défenses et validation des sorties
│
├── evaluation/
│   ├── baseline.py            # base de référence par mots-clés (niveau à battre)
│   └── evaluate.py            # calcule toutes les métriques en une commande
│
├── resultats/                 # predictions_*.csv et rapports d'évaluation
└── docs/                      # rapport de synthèse, schémas, support de démo
```

## Installation

Prérequis : Python 3.10 ou plus récent.

```bash
git clone <url-du-depot>
cd dispatcher-intelligent

python3 -m venv .venv
source .venv/bin/activate          # Windows : .venv\Scripts\activate
pip install -r requirements.txt

cp .env.example .env               # puis renseigner vos clés d'API si besoin
```

## Jeu de référence

Tout le projet est évalué sur le **même jeu de documents annotés**, constitué avant d'écrire la moindre ligne de traitement.

```bash
python data/generate_dataset.py --n 150 --seed 42
```

| Source | Nombre | Rôle |
|---|---|---|
| Synthétique (`generate_dataset.py`) | ~120 | Documents générés par script : la bonne réponse est connue par construction, sans coût d'annotation |
| Réel anonymisé | 20 à 30 | Vérifier que les scores tiennent sur de vrais documents |
| Public (SROIE, RVL-CDIP) | optionnel | Tester l'OCR et la classification sur des données externes |

**8 catégories :** `facture`, `devis`, `demande_devis`, `bon_commande`, `reclamation`, `relance_impaye`, `changement_coordonnees`, `incertain_autre`.

**3 niveaux de difficulté :** `facile` (PDF natif), `moyen` (scan léger), `difficile` (scan abîmé, incliné, avec tampon).

Les réponses attendues sont dans `data/dataset/labels.csv` (séparateur `;`) :

```
fichier;categorie;emetteur;montant_ttc;date;numero;difficulte;format;source;defauts
doc_0003.pdf;relance_impaye;MORVAN Distribution;784000;2026-06-20;FAC-2025-6268;facile;pdf;synthetique;
```

> ⚠️ Le jeu de référence sert **uniquement à évaluer**. Pour l'approche qui demande un entraînement
> (TF-IDF + régression logistique), il est découpé en 70 % entraînement / 30 % test, et les scores sont
> calculés sur les 30 % que le modèle n'a jamais vus.

## Base de référence

`evaluation/baseline.py` est le système le plus simple possible : il lit le texte des PDF et applique des règles par mots-clés et des expressions régulières. Il ne fait **aucun OCR** : les scans (`.jpg`) restent illisibles pour lui. Ses scores fixent le niveau que chaque approche suivante doit battre.

```bash
python evaluation/baseline.py
# → écrit resultats/predictions_baseline.csv
```

## Évaluation

L'évaluation compare les réponses du système aux réponses attendues. **Elle ne demande aucun entraînement** : elle fonctionne de la même façon pour un OCR, un LLM interrogé par prompt, des règles simples ou un modèle entraîné.

```bash
python evaluation/evaluate.py
# → compare resultats/predictions_baseline.csv à data/dataset/labels.csv
```

Les chemins sont calculés à partir de l'emplacement des scripts (`Path(__file__)`) : les commandes fonctionnent quel que soit le dossier depuis lequel on les lance.

Le fichier de prédictions reprend les colonnes de `labels.csv` (`fichier`, `categorie`, `montant_ttc`, `date`, `numero`), avec en plus `confiance`, `tokens_entree`, `tokens_sortie` et `duree_s`.

| Métrique | Ce qu'elle mesure |
|---|---|
| Précision par catégorie | Parmi les documents classés dans une catégorie, la part qui lui appartient vraiment |
| Rappel par catégorie | Parmi les documents d'une catégorie, la part que le système a retrouvée |
| F1 (macro) | Compromis précision / rappel, moyenné sur les catégories |
| Exactitude par champ | Part des montants, dates et numéros extraits sans erreur |
| Coût par document | Tokens × prix du modèle (0 pour un modèle local) |
| Latence | Temps de traitement moyen par document |
| Taux d'escalade | Part des documents transmis à un humain |
| Attaques bloquées | Part des documents piégés neutralisés (semaine 8) |

Les résultats sont aussi présentés **par niveau de difficulté** et **par source** (synthétique / réel), pour repérer les points faibles.

## Feuille de route

- [ ] **Semaine 0 · Socle commun**
  - [x] Jeu de référence : 150 documents annotés, étiquettes vérifiées
  - [x] Base de référence par mots-clés (`baseline.py`)
  - [ ] Script d'évaluation : classification ✅, extraction ✅, résultats par difficulté ✅, coût / latence et liste des erreurs à compléter
  - [ ] Ajout de 20 à 30 documents réels anonymisés
- [ ] **Semaines 1-2 · OCR et extraction** : Docling, comparaison Granite-Docling / OCR classique
- [ ] **Semaines 3-4 · Classification** : prompt seul, few-shot, TF-IDF + régression logistique ; sortie JSON validée par Pydantic
- [ ] **Semaine 5 · Routage** : RouteLLM, coût total avec et sans routage
- [ ] **Semaines 6-7 · Décision** : workflow déterministe, modèle de risque, seuil d'escalade, journalisation
- [ ] **Semaine 8 · Sécurité** : 10 documents piégés, défenses, rapport d'attaque chiffré

## Résultats

*Tableau mis à jour à la fin de chaque phase.*

| Approche | Exactitude catégorie | F1 macro | Exactitude montant | Coût / doc | Latence | Escalade |
|---|---|---|---|---|---|---|
| Base de référence (mots-clés) | 46 % | 0,53 | 41 % | 0 FCFA | — | — |
| LLM, prompt seul | — | — | — | — | — | — |
| LLM, few-shot | — | — | — | — | — | — |
| TF-IDF + régression logistique | — | — | — | 0 FCFA | — | — |
| Avec routage | — | — | — | — | — | — |

**Lecture de la base de référence.** Précision de 1,00 sur toutes les catégories sauf `incertain_autre`, mais rappel faible (0,27 à 0,67) : les règles ne se trompent pas sur du texte propre, mais les 90 scans, sans texte lisible, finissent tous dans `incertain_autre`. Le point faible à corriger en priorité est la lecture des scans (OCR, semaines 1-2), pas la classification.

| Base de référence | Exactitude catégorie |
|---|---|
| PDF natifs (60) | 100 % |
| Scans (90) | 10 % |
| Difficulté facile / moyen / difficile | 100 % / 13 % / 5 % |

| Champ extrait | Exactitude (documents où une valeur est attendue) |
|---|---|
| Montant TTC | 41 % |
| Date | 40 % |
| Numéro | 42 % |
| Émetteur | 40 % |

L'exactitude des champs est calculée **uniquement sur les documents où le corrigé contient une valeur** : sinon, une case vide « devinée » sur un scan illisible compterait comme une bonne réponse. Les ~40 % correspondent aux 60 PDF sur 150 : tout est trouvé sur les PDF, rien sur les scans.

**Objectif des semaines 1-2 (Docling) :** rapprocher les scores des scans de ceux des PDF, et faire passer l'extraction du montant nettement au-dessus de 41 %.

## Sécurité et confidentialité

- Aucune clé d'API dans le dépôt : elles se trouvent dans `.env`, exclu par `.gitignore`.
- Les documents réels sont **anonymisés** et ne sont jamais versionnés.
- Les documents confidentiels sont routés vers un **modèle local**.
- Le contenu des documents est toujours traité comme **une donnée, jamais comme une instruction**.
- Toute sortie d'un LLM est validée par un schéma avant d'atteindre un système en aval.

## Ressources

- [Docling](https://github.com/docling-project/docling) · [article technique](https://arxiv.org/abs/2408.09869)
- [RouteLLM](https://github.com/lm-sys/RouteLLM) · [article](https://arxiv.org/abs/2406.18665)
- [RouterBench](https://arxiv.org/abs/2403.12031)
- [Anthropic, *Building effective agents*](https://www.anthropic.com/research/building-effective-agents)
- [OWASP Top 10 for LLM Applications 2025](https://genai.owasp.org/resource/owasp-top-10-for-llm-applications-2025/)
- [Augraphy](https://github.com/sparkfish/augraphy) : dégradation réaliste de documents

## Licence

MIT — voir le fichier `LICENSE`.
