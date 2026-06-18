# SGRDMS LE TROPICAL v13
**Systeme de Gestion des Rendez-vous et Dossiers Medicaux**
Universite Iba Der Thiam de Thies - Licence 2 Genie Logiciel

---

## ATTENTION - Migration importante (v12 -> v13)

Cette version remplace **entierement** le stockage en memoire (dictionnaire Python) par une
**vraie base de donnees PostgreSQL** via SQLAlchemy. Si vous avez deja une base PostgreSQL
sur Render issue d'une version precedente, il faut **reinitialiser les tables** :

```bash
# Dans le Shell Render (ou en local)
python -c "from app import app; from models import db; app.app_context().push(); db.drop_all(); db.create_all()"
python seed.py
```

## Nouveautes v13 (12 points fonctionnels)

1. **Facturation** : le medecin n'a plus aucun acces a la facturation. Seul le receptionniste
   cree les factures/tickets, dont le montant est **toujours recupere automatiquement** depuis
   le tarif fixe du service (jamais saisi a la main).
2. **Administration avancee** : CRUD complet (ajout/retrait) pour centres, medecins,
   receptionnistes, pharmaciens et services depuis l'espace admin.
3. **Medecin multi-centres** : table d'association `medecin_centre` (many-to-many). Un medecin
   peut travailler dans plusieurs centres simultanement, chacun avec son propre service.
4. **Matricule medecin automatique** : genere par le systeme (format `MEDxxx`), jamais saisi.
5. **Synchronisation temps reel** : consequence directe du passage a une vraie base de
   donnees -- toute modification est immediatement visible par tous les roles.
6. **Statuts teleconsultation** : `Planifiee` / `En_cours` / `Terminee`, geres exclusivement
   par le medecin.
7. **Lien teleconsultation partage** : un seul lien, identique pour medecin et patient. Le
   patient ne peut le rejoindre que lorsque le medecin a demarre la session.
8. **Gestion des creneaux** : table `creneaux` dediee, visible par receptionniste et admin.
   Verification automatique de disponibilite a la creation d'un RDV ; liberation automatique
   du creneau (+ proposition a la liste d'attente, RG12) en cas d'annulation.
9. **Paiements detailles** : champs specifiques par mode (Carte bancaire, Wave, Orange Money)
   avec logos/icones. Le CVV n'est jamais stocke en base (norme PCI-DSS).
10. **Modes de paiement nettoyes** : "Especes" retire de l'interface patient (reste disponible
    cote receptionniste pour paiement sur place) ; "Free Money" supprime entierement.
11. **Module Urgences** : remplace l'ancien `Triage`. Numero et horodatage automatiques,
    priorite (Critique/Elevee/Moyenne/Faible) avec tri Critique-en-premier, affectation
    medecin, statuts geres par le personnel, integration automatique au dossier medical a la
    cloture, puis facturation classique par le receptionniste.
12. Toutes les fonctionnalites ont ete testees unitairement et en integration (voir section
    Tests ci-dessous).

---

## Deploiement sur Render

### Etape 1 - Pousser sur GitHub
```bash
git init
git add .
git commit -m "SGRDMS v13 - 12 fonctionnalites + migration SQLAlchemy"
git branch -M main
git remote add origin https://github.com/fallouseck1511-cpu/TROPICAL.git
git push -u origin main
```

### Etape 2 - Render
1. [render.com](https://render.com) -> **New** -> **Blueprint**
2. Connecter le depot `TROPICAL`
3. Render lit `render.yaml` et cree le Web Service + la base PostgreSQL
4. **Apply**

### Etape 3 - Initialiser/reinitialiser la base
Dans **Shell** du service Render :
```bash
python seed.py
```

---

## Lancement en local

```bash
git clone https://github.com/fallouseck1511-cpu/TROPICAL.git
cd TROPICAL
pip install -r requirements.txt
cp .env.example .env   # editer DATABASE_URL et SECRET_KEY
python seed.py
python app.py
```

---

## Comptes de connexion (donnees initiales)

| Role | Identifiant | Mot de passe |
|---|---|---|
| Admin | `admin` | `admin123` |
| Receptionniste | `receptionniste` | `recep123` |
| Pharmacien | `pharmacien` | `pharma123` |
| Medecin (Dr. Diallo, teleconsult active) | `dr.diallo` | `med123` |
| Medecin (Dr. Ndiaye) | `dr.ndiaye` | `med123` |
| Patient (Ibrahima Sow) | `ibra.sow` | `patient123` |
| Patient (Aminata Diallo) | `aminata.d` | `patient123` |

---

## Architecture

```
sgrdms/
├── app.py              # Application Flask (toutes les routes, ~2400 lignes)
├── models.py           # 29 modeles SQLAlchemy
├── seed.py             # Initialisation de la base
├── requirements.txt
├── Procfile
├── render.yaml
├── .env.example
└── .gitignore
```

## Base de donnees (29 tables)
`centres` · `services` (avec tarif) · `users` · `medecins` · `medecin_centre` (NOUVEAU,
many-to-many) · `patients` · `dossiers` · `creneaux` (NOUVEAU) · `rdvs` · `demandes_rdv` ·
`consultations` · `ordonnances` · `lignes_ordonnance` · `medicaments` · `stocks` ·
`ventes_pharmacie` · `factures` · `paiements` (champs CB/Wave/OM) · `contrats_assurance` ·
`teleconsultations` (statuts enrichis) · `resultats_examens` · `documents_patient` ·
`liste_attente` · `urgences` (NOUVEAU, remplace `triage`) · `interactions_medicamenteuses` ·
`allergies_patient` · `notifications` · `historiques` · `sms_envoyes` · `tickets`

## Regles de gestion couvertes
RG1 a RG14 (cahier des charges initial) + les 12 points du second cahier des charges
(facturation, administration, multi-centres, matricule auto, synchronisation, teleconsultation,
creneaux, paiements, urgences).

## Tests
Chaque section (admin, receptionniste, medecin, pharmacien, patient) a ete testee
individuellement via le client de test Flask, puis une verification d'integration globale a
ete executee couvrant : permissions par role, coherence medecin/centre, verification de
creneaux, absence de Free Money, masquage des numeros de carte bancaire.

---

*SGRDMS v13 - Centre de Sante LE TROPICAL, Thies, Senegal*
