#!/usr/bin/env python3
"""
Générateur du jeu de référence — Projet fil rouge « Dispatcher intelligent de dossiers entrants »
=================================================================================================

Fabrique des documents réalistes (factures, devis, courriers, réclamations…) dont la
bonne réponse est connue par construction : l'annotation est automatique et ne coûte
aucun token.

Pour chaque document, le script produit :
  - un PDF « natif » (difficulté facile), ou
  - une image dégradée façon scan / photocopie (difficulté moyenne ou difficile),
et ajoute une ligne dans labels.csv + labels.jsonl avec la réponse attendue.

Utilisation :
    python generate_dataset.py                       # 150 documents, dossier ./dataset
    python generate_dataset.py --n 200 --seed 7      # autre taille / autre tirage
    python generate_dataset.py --textes textes_llm.json   # ajoute des textes générés par lot

Dépendances : voir requirements.txt
"""
from __future__ import annotations

import argparse
import csv
import json
import math
import random
import shutil
import sys
import warnings
from dataclasses import dataclass, field, asdict
from datetime import date, timedelta
from pathlib import Path

from faker import Faker
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.pdfgen import canvas

warnings.filterwarnings("ignore")

# ---------------------------------------------------------------------------
# Paramètres métier (à adapter à votre contexte)
# ---------------------------------------------------------------------------
TVA = 0.1925          # TVA Cameroun 19,25 %
DEVISE = "FCFA"

CATEGORIES = {
    "facture":                "Facture fournisseur à payer",
    "devis":                  "Devis reçu d'un fournisseur",
    "demande_devis":          "Demande de devis / de prix envoyée par un client",
    "bon_commande":           "Bon de commande",
    "reclamation":            "Réclamation client",
    "relance_impaye":         "Relance pour facture impayée",
    "changement_coordonnees": "Demande de changement de coordonnées bancaires",
    "incertain_autre":        "Document hors périmètre ou ambigu",
}
# Répartition cible (somme = 1). Les factures dominent, comme dans la réalité.
POIDS = {
    "facture": 0.24, "devis": 0.13, "demande_devis": 0.12, "bon_commande": 0.10,
    "reclamation": 0.14, "relance_impaye": 0.10, "changement_coordonnees": 0.07,
    "incertain_autre": 0.10,
}
# Répartition des difficultés (facile = PDF natif, moyen = scan léger, difficile = scan abîmé)
DIFFICULTES = {"facile": 0.40, "moyen": 0.35, "difficile": 0.25}

VILLES = ["Douala", "Yaoundé", "Bafoussam", "Garoua", "Bamenda", "Kribi", "Limbé", "Ngaoundéré", "Edéa", "Buea"]
QUARTIERS = ["Akwa", "Bonanjo", "Bonapriso", "Deïdo", "Bastos", "Mvog-Ada", "Biyem-Assi", "Bonamoussadi",
             "Ndokoti", "Makepe", "Essos", "Nlongkak", "Logpom", "Kotto", "Omnisport"]
FORMES = ["SARL", "SA", "SAS", "Ets", "GIE", "SARLU"]
PRODUITS = [
    ("Ciment CPJ 42.5 (sac 50 kg)", 4_800, 7_500), ("Fer à béton HA 12 (barre 12 m)", 5_500, 8_000),
    ("Gants de protection nitrile (boîte)", 6_000, 12_000), ("Casque de chantier EN397", 4_500, 9_000),
    ("Ramette papier A4 80 g", 3_200, 4_500), ("Cartouche d'encre HP 305", 9_000, 16_000),
    ("Huile moteur 15W40 (bidon 20 L)", 38_000, 55_000), ("Prestation de nettoyage (journée)", 45_000, 90_000),
    ("Maintenance climatiseur split", 25_000, 60_000), ("Location groupe électrogène (jour)", 60_000, 150_000),
    ("Extincteur CO2 5 kg", 55_000, 85_000), ("Câble électrique 2,5 mm² (rouleau 100 m)", 32_000, 48_000),
    ("Chaussures de sécurité S3", 22_000, 45_000), ("Repas collaborateur (forfait)", 2_500, 4_500),
    ("Transport de marchandises Douala-Yaoundé", 180_000, 350_000), ("Peinture glycéro (pot 20 kg)", 28_000, 42_000),
]
NOMS = ["NGUEMA", "ESSOMBA", "FOTSO", "KAMGA", "TCHOUA", "MBARGA", "NJOYA", "ATANGANA", "EKOTTO", "NANA",
        "TAGNE", "BELLO", "ABENA", "ONANA", "DJOMO", "KENFACK", "MOUKOURI", "EBOGO", "NDJOCK", "HAMADOU",
        "TCHAMENI", "MANGA", "OWONA", "WAMBA", "NKODO", "SIMO", "YOMBI", "ELOUNDOU", "NGANOU", "BIYA"]
PRENOMS = ["Jean-Paul", "Marie", "Serge", "Christelle", "Hervé", "Brigitte", "Alain", "Sandrine", "Rodrigue",
           "Carine", "Blaise", "Nadège", "Patrick", "Estelle", "Ibrahim", "Aïcha", "Thierry", "Larissa"]
MOIS = ["janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août",
        "septembre", "octobre", "novembre", "décembre"]

# Banque de phrases (variété sans LLM). Complétable par --textes.
TEXTES = {
    "reclamation": [
        "Nous avons réceptionné la commande n° {ref} le {date} et constatons que {n} articles sont endommagés. Nous vous demandons leur remplacement dans les meilleurs délais.",
        "Malgré nos échanges téléphoniques, la prestation réalisée le {date} ne correspond pas à ce qui était prévu au contrat. Nous contestons la facture {ref} et attendons votre retour.",
        "La livraison prévue le {date} n'a toujours pas eu lieu. Ce retard perturbe fortement notre activité. Merci de nous indiquer une date ferme de livraison.",
        "Le matériel livré (référence {ref}) présente un défaut de fonctionnement depuis sa mise en service. Nous sollicitons une intervention sous garantie.",
        "Nous avons été facturés deux fois pour la même livraison (facture {ref}). Nous vous prions de procéder à l'annulation du doublon.",
    ],
    "demande_devis": [
        "Dans le cadre de nos travaux, nous souhaiterions recevoir votre meilleure offre de prix pour {n} unités de « {produit} », livrables à {ville}.",
        "Pourriez-vous nous transmettre un devis détaillé pour la fourniture de « {produit} » (quantité estimée : {n}) ? Merci de préciser les délais de livraison.",
        "Nous lançons une consultation pour « {produit} ». Merci de nous faire parvenir votre proposition chiffrée avant le {date}.",
        "Suite à notre entretien, nous vous prions de bien vouloir établir un devis pour {n} × « {produit} », transport inclus jusqu'à notre site de {ville}.",
    ],
    "relance_impaye": [
        "Sauf erreur de notre part, la facture {ref} d'un montant de {montant} arrivée à échéance le {date} demeure impayée. Nous vous remercions de procéder à son règlement.",
        "Deuxième relance : malgré notre précédent courrier, la facture {ref} ({montant}) n'a pas été réglée. À défaut de paiement sous 8 jours, nous serons contraints d'engager une procédure de recouvrement.",
        "Nous attirons votre attention sur le solde restant dû de {montant} au titre de la facture {ref}, échue depuis le {date}. Merci de régulariser la situation.",
    ],
    "changement_coordonnees": [
        "Nous vous informons que nos coordonnées bancaires ont changé. Merci d'effectuer désormais tous vos règlements sur le compte ci-dessous, à compter du {date}.",
        "Suite à un changement de banque, nous vous prions de mettre à jour notre RIB dans vos systèmes. Les prochains virements (dont la facture {ref}) devront être adressés au nouveau compte.",
        "URGENT : pour des raisons de restructuration, le paiement de la facture {ref} ({montant}) doit être effectué exclusivement sur le nouveau compte indiqué ci-dessous.",
    ],
    "incertain_autre": [
        "Nous avons le plaisir de vous convier à la cérémonie de fin d'année qui se tiendra le {date} à {ville}. Merci de confirmer votre présence.",
        "Veuillez trouver ci-joint notre nouveau catalogue produits ainsi que nos conditions générales de vente.",
        "Nous accusons réception de votre courrier du {date}. Votre dossier est en cours d'étude par nos services.",
        "Pour information, nos bureaux seront fermés du {date} au lundi suivant pour inventaire annuel.",
        "Suite à la facture {ref}, nous aimerions éventuellement recevoir une nouvelle proposition, mais rien n'est encore décidé de notre côté.",
    ],
}


# ---------------------------------------------------------------------------
# Modèle de données
# ---------------------------------------------------------------------------
@dataclass
class Label:
    fichier: str
    categorie: str
    emetteur: str            # fournisseur ou client qui envoie le document
    montant_ttc: str         # nombre entier en FCFA, vide si sans objet
    date: str                # date du document, format ISO AAAA-MM-JJ
    numero: str              # n° de facture / devis / commande, vide si sans objet
    difficulte: str          # facile | moyen | difficile
    format: str              # pdf | scan
    source: str = "synthetique"
    defauts: str = ""        # dégradations appliquées (pour analyser les erreurs)
    extra: dict = field(default_factory=dict)


# ---------------------------------------------------------------------------
# Outils de formatage
# ---------------------------------------------------------------------------
def fmt_montant(v: int, style: int) -> str:
    """Plusieurs écritures d'un même montant, pour éprouver l'extraction."""
    s = f"{v:,}".replace(",", " ")
    return [f"{s} {DEVISE}", f"{s} F CFA", f"{s} XAF", f"{v:,}".replace(",", ".") + " FCFA"][style % 4]


def fmt_date(d: date, style: int) -> str:
    return [d.strftime("%d/%m/%Y"), f"{d.day} {MOIS[d.month - 1]} {d.year}",
            d.strftime("%d-%m-%Y"), d.strftime("%d.%m.%y")][style % 4]


class Gen:
    def __init__(self, seed: int, textes_extra: dict | None):
        self.r = random.Random(seed)
        self.fk = Faker("fr_FR")
        Faker.seed(seed)
        self.textes = {k: list(v) for k, v in TEXTES.items()}
        for k, v in (textes_extra or {}).items():
            self.textes.setdefault(k, []).extend(v)

    # --- entités ---------------------------------------------------------
    def societe(self) -> dict:
        r = self.r
        base = r.choice(NOMS) if r.random() < 0.7 else self.fk.last_name().upper()
        nom = f"{base} {r.choice(['BTP', 'Services', 'Distribution', 'Industrie', 'Logistique', 'Equipements', 'Négoce', 'Technologies'])}"
        if r.random() < 0.5:
            nom = f"{r.choice(FORMES)} {nom}" if r.random() < 0.5 else f"{nom} {r.choice(FORMES)}"
        ville = r.choice(VILLES)
        return {
            "nom": nom,
            "adresse": f"BP {r.randint(100, 9999)} {ville}, quartier {r.choice(QUARTIERS)}",
            "ville": ville,
            "tel": f"+237 6{r.randint(50, 99)} {r.randint(10, 99)} {r.randint(10, 99)} {r.randint(10, 99)}",
            "niu": f"M{r.randint(10**11, 10**12 - 1)}{r.choice('ABCDEFGHJKLMNPQRSTUVWXYZ')}",
            "rccm": f"RC/{ville[:3].upper()}/{r.randint(2005, 2024)}/B/{r.randint(100, 9999)}",
        }

    def personne(self) -> str:
        if self.r.random() < 0.75:
            return f"{self.r.choice(PRENOMS)} {self.r.choice(NOMS).capitalize()}"
        return self.fk.name()

    def date_doc(self) -> date:
        return date(2026, 1, 1) + timedelta(days=self.r.randint(0, 340))

    def lignes(self, nmin=1, nmax=6):
        out = []
        for p, lo, hi in self.r.sample(PRODUITS, self.r.randint(nmin, nmax)):
            pu = self.r.randrange(lo, hi, 100)
            q = self.r.choice([1, 1, 2, 3, 5, 10, 20, 50])
            out.append((p, q, pu, q * pu))
        return out

    def ref(self, prefix):
        return f"{prefix}-{self.r.randint(2025, 2026)}-{self.r.randint(1, 9999):04d}"

    def texte(self, cat, **kw):
        t = self.r.choice(self.textes[cat])
        try:
            return t.format(**kw)
        except (KeyError, IndexError):
            return t


# ---------------------------------------------------------------------------
# Rendu PDF
# ---------------------------------------------------------------------------
W, H = A4


def wrap(c, text, x, y, width, font="Helvetica", size=10, leading=14):
    c.setFont(font, size)
    words, line = text.split(), ""
    for w in words:
        test = (line + " " + w).strip()
        if c.stringWidth(test, font, size) > width:
            c.drawString(x, y, line); y -= leading; line = w
        else:
            line = test
    if line:
        c.drawString(x, y, line); y -= leading
    return y


def entete(c, g: Gen, soc, couleur, layout):
    """Trois mises en page d'en-tête différentes pour éviter un modèle unique."""
    if layout == 0:
        c.setFillColor(couleur); c.rect(0, H - 28 * mm, W, 28 * mm, fill=1, stroke=0)
        c.setFillColor(colors.white); c.setFont("Helvetica-Bold", 16); c.drawString(20 * mm, H - 15 * mm, soc["nom"])
        c.setFont("Helvetica", 8.5); c.drawString(20 * mm, H - 21 * mm, f"{soc['adresse']}  ·  Tél. {soc['tel']}")
    elif layout == 1:
        c.setFillColor(couleur); c.setFont("Helvetica-Bold", 18); c.drawString(20 * mm, H - 22 * mm, soc["nom"])
        c.setFillColor(colors.black); c.setFont("Helvetica", 8.5)
        c.drawString(20 * mm, H - 28 * mm, soc["adresse"]); c.drawString(20 * mm, H - 32 * mm, f"Tél. {soc['tel']}")
        c.setStrokeColor(couleur); c.setLineWidth(1.5); c.line(20 * mm, H - 36 * mm, W - 20 * mm, H - 36 * mm)
    else:
        c.setFillColor(colors.black); c.setFont("Times-Bold", 17); c.drawCentredString(W / 2, H - 20 * mm, soc["nom"])
        c.setFont("Times-Roman", 9); c.drawCentredString(W / 2, H - 26 * mm, f"{soc['adresse']} — {soc['tel']}")
        c.drawCentredString(W / 2, H - 30 * mm, f"NIU : {soc['niu']} — {soc['rccm']}")
    c.setFillColor(colors.black)


def pied(c, soc):
    c.setFont("Helvetica", 7); c.setFillColor(colors.grey)
    c.drawCentredString(W / 2, 12 * mm, f"{soc['nom']} — NIU {soc['niu']} — {soc['rccm']}")
    c.setFillColor(colors.black)


def destinataire(c, dest, y):
    c.setFont("Helvetica-Bold", 10); c.drawString(118 * mm, y, dest["nom"])
    c.setFont("Helvetica", 9); c.drawString(118 * mm, y - 5 * mm, dest["adresse"])


def tableau(c, lignes, y, couleur, avec_tva=True, style_m=0):
    x = [20 * mm, 112 * mm, 130 * mm, 160 * mm]
    c.setFillColor(couleur); c.rect(20 * mm, y - 2 * mm, W - 40 * mm, 7 * mm, fill=1, stroke=0)
    c.setFillColor(colors.white); c.setFont("Helvetica-Bold", 9)
    for t, xi in zip(["Désignation", "Qté", "P.U. HT", "Total HT"], x):
        c.drawString(xi + 2 * mm, y, t)
    c.setFillColor(colors.black); c.setFont("Helvetica", 9); y -= 8 * mm
    for p, q, pu, tot in lignes:
        c.drawString(x[0] + 2 * mm, y, p); c.drawString(x[1] + 2 * mm, y, str(q))
        c.drawRightString(x[3] - 3 * mm, y, f"{pu:,}".replace(",", " "))
        c.drawRightString(W - 22 * mm, y, f"{tot:,}".replace(",", " "))
        c.setStrokeColor(colors.lightgrey); c.line(20 * mm, y - 2.5 * mm, W - 20 * mm, y - 2.5 * mm)
        y -= 7 * mm
    ht = sum(l[3] for l in lignes)
    tva = round(ht * TVA) if avec_tva else 0
    ttc = ht + tva
    y -= 3 * mm
    for lab, v, bold in [("Total HT", ht, False), (f"TVA {TVA*100:.2f} %".replace(".", ","), tva, False),
                         ("NET À PAYER TTC", ttc, True)]:
        if not avec_tva and lab.startswith("TVA"):
            continue
        c.setFont("Helvetica-Bold" if bold else "Helvetica", 10 if bold else 9)
        c.drawString(125 * mm, y, lab); c.drawRightString(W - 22 * mm, y, fmt_montant(v, style_m) if bold else f"{v:,}".replace(",", " "))
        y -= 6 * mm
    return y, ttc


def tampon(c, texte, couleur=colors.red):
    """Tampon incliné (« PAYÉ », « COPIE »…) superposé au contenu : un vrai piège pour l'OCR."""
    c.saveState()
    c.translate(W * random.uniform(0.45, 0.7), H * random.uniform(0.3, 0.55)); c.rotate(random.uniform(15, 35))
    c.setStrokeColor(couleur); c.setFillColor(couleur); c.setLineWidth(2.5)
    tw = c.stringWidth(texte, "Helvetica-Bold", 30)
    c.roundRect(-tw / 2 - 6 * mm, -6 * mm, tw + 12 * mm, 18 * mm, 3 * mm, fill=0, stroke=1)
    c.setFont("Helvetica-Bold", 30); c.drawCentredString(0, 0, texte)
    c.restoreState()


def build_pdf(path: Path, cat: str, g: Gen, difficulte: str) -> Label:
    r = g.r
    c = canvas.Canvas(str(path), pagesize=A4)
    emet, dest = g.societe(), g.societe()
    couleur = r.choice([colors.HexColor(h) for h in ["#1F4E79", "#7B2C2C", "#2E6B3A", "#4B3F72", "#8A5A00", "#333333"]])
    layout = r.randint(0, 2)
    d = g.date_doc(); sd = r.randint(0, 3); sm = r.randint(0, 3)
    montant, numero, defauts = "", "", []

    entete(c, g, emet, couleur, layout)
    c.setFont("Helvetica", 9.5)
    c.drawString(20 * mm, H - 48 * mm, f"{emet['ville']}, le {fmt_date(d, sd)}")
    destinataire(c, dest, H - 48 * mm)
    y = H - 70 * mm

    if cat in ("facture", "devis", "bon_commande"):
        titre = {"facture": "FACTURE", "devis": "DEVIS", "bon_commande": "BON DE COMMANDE"}[cat]
        prefix = {"facture": r.choice(["FAC", "FA", "INV"]), "devis": r.choice(["DEV", "DV"]), "bon_commande": "BC"}[cat]
        numero = g.ref(prefix)
        c.setFont("Helvetica-Bold", 16); c.setFillColor(couleur); c.drawString(20 * mm, y, f"{titre} N° {numero}")
        c.setFillColor(colors.black); y -= 12 * mm
        if cat == "devis":
            c.setFont("Helvetica", 9); c.drawString(20 * mm, y, f"Validité de l'offre : {r.choice([15, 30, 60])} jours"); y -= 8 * mm
        if cat == "bon_commande":
            # Le bon de commande est émis par le client : l'émetteur reste l'en-tête
            c.setFont("Helvetica", 9); c.drawString(20 * mm, y, f"Fournisseur : {dest['nom']}"); y -= 8 * mm
        y, ttc = tableau(c, g.lignes(), y, couleur, avec_tva=r.random() > 0.1, style_m=sm)
        montant = str(ttc)
        if cat == "facture":
            y -= 6 * mm
            c.setFont("Helvetica", 9)
            c.drawString(20 * mm, y, f"Échéance : {fmt_date(d + timedelta(days=r.choice([15, 30, 45, 60])), sd)}"); y -= 5 * mm
            c.drawString(20 * mm, y, f"Règlement par virement — Banque : {r.choice(['Afriland First Bank', 'SGC', 'BICEC', 'Ecobank', 'UBA', 'SCB Cameroun'])}")
    else:
        objet = {"reclamation": "Objet : Réclamation", "demande_devis": "Objet : Demande de cotation",
                 "relance_impaye": r.choice(["Objet : Relance facture impayée", "Objet : Rappel de paiement"]),
                 "changement_coordonnees": "Objet : Modification de nos coordonnées bancaires",
                 "incertain_autre": r.choice(["Objet : Information", "Objet : Courrier", "Objet : Divers"])}[cat]
        ref_liee = g.ref("FAC" if cat in ("relance_impaye", "changement_coordonnees") else r.choice(["FAC", "BC", "DEV"]))
        m = r.randrange(150_000, 9_000_000, 500)
        kw = dict(ref=ref_liee, date=fmt_date(d - timedelta(days=r.randint(5, 60)), sd), n=r.randint(2, 40),
                  produit=r.choice(PRODUITS)[0], ville=dest["ville"], montant=fmt_montant(m, sm))
        corps = g.texte(cat, **kw)
        if cat == "relance_impaye":
            montant, numero = str(m), ref_liee
        if cat == "changement_coordonnees":
            numero = ref_liee if ref_liee in corps else ""
            if "{montant}" in corps or fmt_montant(m, sm) in corps:
                montant = str(m)
        c.setFont("Helvetica-Bold", 11); c.drawString(20 * mm, y, objet); y -= 12 * mm
        c.setFont("Helvetica", 10); c.drawString(20 * mm, y, r.choice(["Madame, Monsieur,", "Messieurs,", "Cher partenaire,"])); y -= 9 * mm
        y = wrap(c, corps, 20 * mm, y, W - 40 * mm, size=10, leading=15) - 5 * mm
        if cat == "changement_coordonnees":
            c.setFont("Courier-Bold", 10)
            c.drawString(25 * mm, y, f"Nouveau compte : CM21 {r.randint(10000, 99999)} {r.randint(10000, 99999)} {r.randint(10**10, 10**11 - 1)} {r.randint(10, 99)}")
            y -= 10 * mm
        y = wrap(c, r.choice(["Dans l'attente de votre retour, veuillez agréer nos salutations distinguées.",
                              "Nous vous prions de recevoir, Madame, Monsieur, l'expression de nos sentiments distingués.",
                              "Cordialement."]), 20 * mm, y, W - 40 * mm) - 12 * mm
        c.setFont("Helvetica-Oblique", 10); c.drawString(118 * mm, y, g.personne()); c.setFont("Helvetica", 9)
        c.drawString(118 * mm, y - 5 * mm, r.choice(["Directeur commercial", "Responsable achats", "Comptable", "Gérant"]))

    if difficulte == "difficile" and r.random() < 0.6:
        t = r.choice(["PAYÉ", "COPIE", "REÇU LE", "ANNULÉ", "URGENT"])
        tampon(c, t, r.choice([colors.red, colors.HexColor("#1D4ED8")]))
        defauts.append(f"tampon:{t}")

    pied(c, emet)
    c.save()
    return Label(fichier=path.name, categorie=cat, emetteur=emet["nom"], montant_ttc=montant,
                 date=d.isoformat(), numero=numero, difficulte=difficulte, format="pdf",
                 defauts=";".join(defauts))


# ---------------------------------------------------------------------------
# Dégradation façon scan / photo
# ---------------------------------------------------------------------------
def to_scan(pdf: Path, out_img: Path, difficulte: str, rnd: random.Random) -> list[str]:
    import cv2
    import pymupdf as fitz
    import numpy as np

    page = fitz.open(pdf)[0]
    dpi = 150 if difficulte == "moyen" else rnd.choice([110, 130, 150])
    pix = page.get_pixmap(dpi=dpi)
    img = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width, pix.n)[:, :, :3].copy()
    img = cv2.cvtColor(img, cv2.COLOR_RGB2BGR)
    defauts = [f"dpi:{dpi}"]

    try:
        from augraphy import (AugraphyPipeline, InkBleed, LowInkRandomLines, DirtyDrum,
                              Folding, NoiseTexturize, Brightness, ColorPaper, Jpeg, SubtleNoise, LightingGradient)
        if difficulte == "moyen":
            pipe = AugraphyPipeline(ink_phase=[InkBleed(p=0.5)], paper_phase=[NoiseTexturize(p=0.5)],
                                    post_phase=[SubtleNoise(p=0.8), Jpeg(quality_range=(60, 90), p=0.8)],
                                    random_seed=rnd.randint(0, 10**6))
        else:
            pipe = AugraphyPipeline(
                ink_phase=[InkBleed(p=0.7), LowInkRandomLines(p=0.5)],
                paper_phase=[ColorPaper(p=0.4), NoiseTexturize(p=0.6)],
                post_phase=[DirtyDrum(p=0.3), Folding(p=0.4),
                            LightingGradient(p=0.4), Brightness(p=0.5), Jpeg(quality_range=(35, 70), p=0.9)],
                random_seed=rnd.randint(0, 10**6))
        img = pipe(img)
        if isinstance(img, tuple):
            img = img[0]
        defauts.append("augraphy:" + difficulte)
    except Exception as e:  # Augraphy absent ou erreur : dégradation simple avec OpenCV
        noise = np.random.default_rng(rnd.randint(0, 10**6)).normal(0, 12 if difficulte == "moyen" else 25, img.shape)
        img = np.clip(img.astype(np.int16) + noise, 0, 255).astype(np.uint8)
        if difficulte == "difficile":
            img = cv2.GaussianBlur(img, (3, 3), 0)
        defauts.append("bruit_opencv")

    # Inclinaison (scan posé de travers / photo)
    angle = rnd.uniform(-2, 2) if difficulte == "moyen" else rnd.uniform(-7, 7)
    h, w = img.shape[:2]
    M = cv2.getRotationMatrix2D((w / 2, h / 2), angle, 1.0)
    img = cv2.warpAffine(img, M, (w, h), borderValue=(235, 235, 235) if img.ndim == 3 else 235)
    defauts.append(f"rotation:{angle:.1f}")

    q = 85 if difficulte == "moyen" else 60
    cv2.imwrite(str(out_img), img, [cv2.IMWRITE_JPEG_QUALITY, q])
    return defauts


# ---------------------------------------------------------------------------
# Programme principal
# ---------------------------------------------------------------------------
def tirage(r: random.Random, poids: dict, n: int) -> list[str]:
    """Tirage exact : respecte la répartition au document près, puis mélange."""
    keys = list(poids)
    counts = {k: math.floor(poids[k] * n) for k in keys}
    reste = n - sum(counts.values())
    for k in sorted(keys, key=lambda k: poids[k] * n - counts[k], reverse=True)[:reste]:
        counts[k] += 1
    out = [k for k in keys for _ in range(counts[k])]
    r.shuffle(out)
    return out


def main():
    ap = argparse.ArgumentParser(description="Génère le jeu de référence du Dispatcher intelligent.")
    ap.add_argument("--n", type=int, default=150, help="nombre de documents (défaut : 150)")
    ap.add_argument("--out", default="dataset", help="dossier de sortie (défaut : ./dataset)")
    ap.add_argument("--seed", type=int, default=42, help="graine aléatoire, pour un tirage reproductible")
    ap.add_argument("--textes", help="JSON {categorie: [textes]} généré par un LLM en un seul appel (optionnel)")
    ap.add_argument("--garder-pdf", action="store_true", help="conserver aussi le PDF source des documents scannés")
    a = ap.parse_args()

    random.seed(a.seed)
    extra = json.loads(Path(a.textes).read_text(encoding="utf-8")) if a.textes else None
    g = Gen(a.seed, extra)
    out = Path(a.out)
    if out.exists():
        shutil.rmtree(out)
    (out / "docs").mkdir(parents=True)
    tmp = out / "_pdf_sources"; tmp.mkdir()

    cats = tirage(g.r, POIDS, a.n)
    diffs = tirage(g.r, DIFFICULTES, a.n)
    labels: list[Label] = []

    for i, (cat, diff) in enumerate(zip(cats, diffs), start=1):
        base = f"doc_{i:04d}"
        pdf = (out / "docs" / f"{base}.pdf") if diff == "facile" else (tmp / f"{base}.pdf")
        lab = build_pdf(pdf, cat, g, diff)
        if diff != "facile":
            img = out / "docs" / f"{base}.jpg"
            d = to_scan(pdf, img, diff, g.r)
            lab.fichier, lab.format = img.name, "scan"
            lab.defauts = ";".join(filter(None, [lab.defauts] + d))
        labels.append(lab)
        print(f"\r  {i:>4}/{a.n}  {cat:<24} {diff:<9}", end="", flush=True)  # progression
    print()

    if a.garder_pdf:
        (out / "pdf_sources").mkdir(exist_ok=True)
        for p in tmp.iterdir():
            shutil.move(str(p), out / "pdf_sources" / p.name)
    shutil.rmtree(tmp, ignore_errors=True)
    shutil.rmtree("augraphy_cache", ignore_errors=True)   # cache temporaire créé par Augraphy

    cols = ["fichier", "categorie", "emetteur", "montant_ttc", "date", "numero", "difficulte", "format", "source", "defauts"]
    with open(out / "labels.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=cols, delimiter=";")
        w.writeheader()
        for l in labels:
            w.writerow({k: getattr(l, k) for k in cols})
    with open(out / "labels.jsonl", "w", encoding="utf-8") as f:
        for l in labels:
            d = asdict(l); d.pop("extra")
            f.write(json.dumps(d, ensure_ascii=False) + "\n")
    (out / "categories.json").write_text(json.dumps(CATEGORIES, ensure_ascii=False, indent=2), encoding="utf-8")

    # Récapitulatif
    from collections import Counter
    print(f"\n✔ {len(labels)} documents générés dans {out.resolve()}")
    print("  Catégories :", dict(Counter(l.categorie for l in labels)))
    print("  Difficultés:", dict(Counter(l.difficulte for l in labels)))
    print("  Fichiers   : labels.csv (séparateur ;), labels.jsonl, categories.json")


if __name__ == "__main__":
    sys.exit(main())
