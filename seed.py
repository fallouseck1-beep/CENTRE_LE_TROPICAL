"""
SGRDMS v13 - Script de seeding initial de la base de donnees PostgreSQL.

Peut etre utilise de deux facons :
1. Importe automatiquement par app.py au premier demarrage si la base est vide
   (utile sur le plan Free de Render, qui n'offre pas d'acces Shell)
2. Lance manuellement en ligne de commande si besoin : python seed.py
"""
from models import (db, Centre, Service, User, Medecin, MedecinCentre, Patient,
    Dossier, Creneau, Medicament, Stock, ContratAssurance, AllergiePatient,
    InteractionMedicamenteuse, Notification, Historique)
from datetime import date


def run_seed():
    """Cree les donnees initiales. Doit etre appele a l'interieur d'un app.app_context()."""
    c1 = Centre(nom="LE TROPICAL", ville="Thies", adresse="Diaxao, Thies", telephone="33 951 00 00")
    db.session.add(c1); db.session.flush()

    svcs = [
        Service(libelle="Pediatrie", description="Soins pour enfants (0-15 ans)", tarif=10000, id_centre=c1.id),
        Service(libelle="Medecine Generaliste", description="Consultation adulte generale", tarif=12000, id_centre=c1.id),
        Service(libelle="Gynecologie", description="Sante de la femme et maternite", tarif=15000, id_centre=c1.id),
        Service(libelle="Cardiologie", description="Maladies du coeur et vaisseaux", tarif=18000, id_centre=c1.id),
        Service(libelle="Urgences", description="Prise en charge urgente 24h/24", tarif=20000, id_centre=c1.id),
        Service(libelle="Laboratoire", description="Analyses biologiques et medicales", tarif=8000, id_centre=c1.id),
    ]
    db.session.add_all(svcs); db.session.flush()
    s_ped, s_gen, s_gyn, s_car, s_urg, s_lab = svcs

    users = [
        User(username="admin", password="admin123", role="admin", nom="Systeme", prenom="Admin"),
        User(username="receptionniste", password="recep123", role="receptionniste", nom="Ndiaye", prenom="Fatou"),
        User(username="pharmacien", password="pharma123", role="pharmacien", nom="Fall", prenom="Mamadou"),
        User(username="dr.ndiaye", password="med123", role="medecin", nom="Ndiaye", prenom="Rokhaya", id_ref="MED001", status_med="Disponible", teleconsult_actif=False),
        User(username="dr.diallo", password="med123", role="medecin", nom="Diallo", prenom="Cheikh", id_ref="MED002", status_med="Disponible", teleconsult_actif=True),
        User(username="dr.toure", password="med123", role="medecin", nom="Toure", prenom="Fatou", id_ref="MED003", status_med="Disponible", teleconsult_actif=True),
        User(username="dr.sarr", password="med123", role="medecin", nom="Sarr", prenom="Abdoulaye", id_ref="MED004", status_med="Disponible", teleconsult_actif=True),
        User(username="dr.fall", password="med123", role="medecin", nom="Fall", prenom="Mariama", id_ref="MED005", status_med="Disponible", teleconsult_actif=False),
        User(username="ibra.sow", password="patient123", role="patient", nom="Sow", prenom="Ibrahima"),
        User(username="aminata.d", password="patient123", role="patient", nom="Diallo", prenom="Aminata"),
    ]
    db.session.add_all(users); db.session.flush()

    medecins = [
        Medecin(matricule="MED001", nom="Ndiaye", prenom="Rokhaya", specialite="Pediatrie", username="dr.ndiaye", est_chef=True, teleconsult_actif=False),
        Medecin(matricule="MED002", nom="Diallo", prenom="Cheikh", specialite="Medecine Generaliste", username="dr.diallo", est_chef=True, teleconsult_actif=True),
        Medecin(matricule="MED003", nom="Toure", prenom="Fatou", specialite="Medecine Generaliste", username="dr.toure", est_chef=False, teleconsult_actif=True),
        Medecin(matricule="MED004", nom="Sarr", prenom="Abdoulaye", specialite="Gynecologie", username="dr.sarr", est_chef=True, teleconsult_actif=True),
        Medecin(matricule="MED005", nom="Fall", prenom="Mariama", specialite="Cardiologie", username="dr.fall", est_chef=True, teleconsult_actif=False),
    ]
    db.session.add_all(medecins); db.session.flush()

    # Point 3 : affectation initiale de chaque medecin a un centre + service
    db.session.add_all([
        MedecinCentre(matricule="MED001", id_centre=c1.id, id_service=s_ped.id),
        MedecinCentre(matricule="MED002", id_centre=c1.id, id_service=s_gen.id),
        MedecinCentre(matricule="MED003", id_centre=c1.id, id_service=s_gen.id),
        MedecinCentre(matricule="MED004", id_centre=c1.id, id_service=s_gyn.id),
        MedecinCentre(matricule="MED005", id_centre=c1.id, id_service=s_car.id),
    ])

    # Point 8 : quelques creneaux d'exemple
    db.session.add_all([
        Creneau(matricule="MED002", id_centre=c1.id, id_service=s_gen.id, jour_semaine="Lundi", heure_debut="08:00", heure_fin="12:00"),
        Creneau(matricule="MED002", id_centre=c1.id, id_service=s_gen.id, jour_semaine="Mercredi", heure_debut="14:00", heure_fin="18:00"),
        Creneau(matricule="MED001", id_centre=c1.id, id_service=s_ped.id, jour_semaine="Mardi", heure_debut="08:00", heure_fin="12:00"),
    ])

    p1 = Patient(nom="Sow", prenom="Ibrahima", sexe="M", date_naissance=date(1990, 5, 12), telephone="77 123 45 67",
                 email="ibra@email.com", adresse="Dakar, Plateau", assurance="IPRES", groupe_sanguin="O+", username="ibra.sow")
    p2 = Patient(nom="Diallo", prenom="Aminata", sexe="F", date_naissance=date(1985, 11, 23), telephone="76 234 56 78",
                 email="aminata@email.com", adresse="Thies", assurance="CSS", groupe_sanguin="A+", username="aminata.d")
    db.session.add_all([p1, p2]); db.session.flush()

    db.session.add_all([
        Dossier(num_dossier="DOS-0001", id_patient=p1.id),
        Dossier(num_dossier="DOS-0002", id_patient=p2.id),
    ])

    meds = [
        Medicament(libelle="Amlodipine 5mg", type="Antihypertenseur", dosage="5mg", prix=900, contre_indication="Insuffisance hepatique"),
        Medicament(libelle="Amoxicilline 250mg", type="Antibiotique", dosage="250mg", prix=1200, contre_indication="Allergie penicilline"),
        Medicament(libelle="Paracetamol 500mg", type="Antalgique", dosage="500mg", prix=500, contre_indication="Insuffisance hepatique"),
        Medicament(libelle="Ibuprofene 400mg", type="Anti-inflammatoire", dosage="400mg", prix=800, contre_indication="Ulcere gastrique"),
    ]
    db.session.add_all(meds); db.session.flush()

    db.session.add_all([
        Stock(id_medicament=meds[0].id, quantite=80, statut="Normal", seuil_alerte=20),
        Stock(id_medicament=meds[1].id, quantite=15, statut="Faible", seuil_alerte=20),
        Stock(id_medicament=meds[2].id, quantite=200, statut="Normal", seuil_alerte=30),
        Stock(id_medicament=meds[3].id, quantite=0, statut="Epuise", seuil_alerte=20),
    ])

    db.session.add_all([
        AllergiePatient(id_patient=p1.id, libelle="Ibuprofene", type="Medicament", severite="Elevee", date_constatee=date(2025, 1, 15)),
        AllergiePatient(id_patient=p2.id, libelle="Penicilline", type="Medicament", severite="Critique", date_constatee=date(2024, 6, 1)),
    ])

    db.session.add(InteractionMedicamenteuse(id_med1=meds[1].id, id_med2=meds[3].id, niveau="eleve", description="Amoxicilline + Ibuprofene : risque hemorragie digestive"))

    db.session.add_all([
        ContratAssurance(id_patient=p1.id, assureur="IPRES", num_contrat="IPRES-2024-001", date_debut=date(2024, 1, 1), date_fin=date(2026, 12, 31), plafond_annuel=500000, taux_prise_en_charge=40),
        ContratAssurance(id_patient=p2.id, assureur="CSS", num_contrat="CSS-2025-002", date_debut=date(2025, 1, 1), date_fin=date(2027, 12, 31), plafond_annuel=750000, taux_prise_en_charge=50),
    ])

    db.session.commit()
    print("Base de donnees v13 initialisee avec succes !")
    print("Comptes : admin/admin123, receptionniste/recep123, pharmacien/pharma123, dr.diallo/med123, ibra.sow/patient123")


if __name__ == "__main__":
    from app import app
    with app.app_context():
        run_seed()
