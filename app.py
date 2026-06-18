#!/usr/bin/env python3
# =============================================================
# SGRDMS LE TROPICAL v13 - Application Flask + SQLAlchemy/PostgreSQL
# Deploiement : Render
# =============================================================
from flask import Flask, request, redirect, url_for, session, flash, jsonify, Response
from functools import wraps
from datetime import datetime, date
import json, os, random, string
from dotenv import load_dotenv
from models import (db, Centre, Service, User, Medecin, MedecinCentre, Patient,
    Dossier, Creneau, Rdv, DemandeRdv, Consultation, Ordonnance, LigneOrdonnance,
    Medicament, Stock, VentePharmacie, Facture, Paiement, ContratAssurance,
    Teleconsultation, ResultatExamen, DocumentPatient, ListeAttente, Urgence,
    InteractionMedicamenteuse, AllergiePatient, Notification, Historique,
    SmsEnvoye, Ticket)

load_dotenv()

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY", "tropical_sgrdms_v13_2026_change_me")

db_url = os.environ.get("DATABASE_URL", "sqlite:///sgrdms_local.db")
if db_url.startswith("postgres://"):
    db_url = db_url.replace("postgres://", "postgresql://", 1)
app.config["SQLALCHEMY_DATABASE_URI"] = db_url
app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False
db.init_app(app)

SMS_CONFIG = {
    "provider":   os.environ.get("SMS_PROVIDER", ""),
    "api_key":    os.environ.get("SMS_API_KEY", ""),
    "api_secret": os.environ.get("SMS_API_SECRET", ""),
    "sender_id":  os.environ.get("SMS_SENDER_ID", "LE TROPICAL"),
    "base_url":   os.environ.get("SMS_BASE_URL", ""),
}

def send_sms(numero, message):
    if not SMS_CONFIG.get("provider") or not SMS_CONFIG.get("api_key"):
        return {"success": False, "status": "non_configure", "detail": "Provider SMS non configure (renseigner SMS_CONFIG)."}
    try:
        import requests
        return {"success": False, "status": "non_implemente", "detail": "Logique d'envoi a implementer pour ce provider."}
    except Exception as e:
        return {"success": False, "status": "erreur", "detail": str(e)}

# ---------------------------------------------------------------
# Decorateurs d'authentification
# ---------------------------------------------------------------
def login_required(f):
    @wraps(f)
    def wrapper(*a, **kw):
        if "user" not in session:
            return redirect(url_for("login"))
        return f(*a, **kw)
    return wrapper

def role_required(*roles):
    def deco(f):
        @wraps(f)
        def wrapper(*a, **kw):
            if session.get("role") not in roles:
                flash("Acces non autorise pour votre role.", "danger")
                return redirect(url_for("dashboard"))
            return f(*a, **kw)
        return wrapper
    return deco

# ---------------------------------------------------------------
# Generation automatique du matricule medecin (point 4)
# Format MEDxxx, garanti unique, jamais saisi manuellement
# ---------------------------------------------------------------
def generer_matricule():
    last = Medecin.query.order_by(Medecin.matricule.desc()).all()
    nums = []
    for m in last:
        try:
            nums.append(int(m.matricule.replace("MED", "")))
        except ValueError:
            continue
    next_num = (max(nums) + 1) if nums else 1
    candidat = f"MED{next_num:03d}"
    # garde-fou anti-collision (cas improbable de suppression/recreation)
    while Medecin.query.get(candidat) is not None:
        next_num += 1
        candidat = f"MED{next_num:03d}"
    return candidat

def generer_num_urgence():
    today_str = date.today().strftime("%Y%m%d")
    count_today = Urgence.query.filter(Urgence.num_urgence.like(f"URG-{today_str}-%")).count()
    return f"URG-{today_str}-{count_today+1:03d}"

def generer_num_ticket():
    count = Ticket.query.count()
    return f"TKT-{count+1:04d}"

def generer_num_facture():
    count = Facture.query.count()
    return f"FAC-{count+1:04d}"

def generer_num_dossier():
    count = Dossier.query.count()
    return f"DOS-{count+1:04d}"

# ---------------------------------------------------------------
# Helpers de reference (lecture depuis la base, plus depuis un dict)
# ---------------------------------------------------------------
def pname(pid):
    p = Patient.query.get(pid)
    return f"{p.prenom} {p.nom}" if p else "?"

def mname(matricule):
    m = Medecin.query.get(matricule)
    return f"Dr. {m.prenom} {m.nom}" if m else "?"

def sname(sid):
    s = Service.query.get(sid)
    return s.libelle if s else "?"

def cname(cid):
    c = Centre.query.get(cid)
    return c.nom if c else "?"

def _allergie_badge(a):
    """Genere le badge HTML d'une allergie patient (evite l'imbrication f-string a guillemets identiques)."""
    couleur = "#dc3545" if a.severite in ("Elevee", "Critique") else "#ffc107"
    return (f'<span class="badge" style="background:{couleur};color:#fff;margin:2px;padding:4px 8px;'
            f'border-radius:6px;font-size:.75rem;display:inline-block;">'
            f'<i class="fas fa-exclamation-triangle"></i> {a.libelle} ({a.severite})</span>')

def get_pat(username):
    return Patient.query.filter_by(username=username).first()

def get_med(username):
    return Medecin.query.filter_by(username=username).first()

def get_user(username):
    return User.query.filter_by(username=username).first()

def add_hist(desc, typ, username, id_patient=None, matricule=None):
    h = Historique(description=desc, type=typ, id_user=username, id_patient=id_patient, matricule=matricule)
    db.session.add(h)

def add_notif(id_patient, typ, objet, contenu, dest_user=None, dest_role=None, expediteur=None):
    n = Notification(type=typ, objet=objet, contenu=contenu, id_patient=id_patient,
                      dest_user=dest_user, dest_role=dest_role, expediteur=expediteur)
    db.session.add(n)

def get_notifs_user(username, role, id_patient=None):
    q = Notification.query
    conds = [Notification.dest_user == username]
    if role and not id_patient:
        conds.append(db.and_(Notification.dest_role == role, Notification.dest_user.is_(None)))
    if role == "patient" and id_patient:
        conds.append(db.and_(Notification.id_patient == id_patient,
                              Notification.dest_role.is_(None), Notification.dest_user.is_(None)))
    res = Notification.query.filter(db.or_(*conds)).order_by(Notification.id.desc()).all()
    return res

def unread_count(username, role, id_patient=None):
    return len([n for n in get_notifs_user(username, role, id_patient) if not n.lu])

# ---------------------------------------------------------------
# Assurance
# ---------------------------------------------------------------
def get_contrat_assurance(id_patient):
    return ContratAssurance.query.filter_by(id_patient=id_patient, statut="Actif").first()

def reste_plafond(id_patient):
    c = get_contrat_assurance(id_patient)
    if not c:
        return 0
    return max(0, c.plafond_annuel - c.montant_utilise)

def verifier_plafond_assurance(id_patient, montant_nouveau):
    c = get_contrat_assurance(id_patient)
    if not c:
        return {"couvert": False, "part_assurance": 0, "part_patient": montant_nouveau}
    dispo = reste_plafond(id_patient)
    part_taux = int(montant_nouveau * c.taux_prise_en_charge / 100)
    part_assurance = min(part_taux, dispo)
    part_patient = montant_nouveau - part_assurance
    return {"couvert": part_assurance > 0, "part_assurance": part_assurance, "part_patient": part_patient}

# ---------------------------------------------------------------
# Interactions medicamenteuses + allergies (RG13)
# ---------------------------------------------------------------
def verifier_interactions_ordonnance(id_patient, ids_medicaments):
    alertes = []
    # Interactions entre medicaments prescrits
    for i in range(len(ids_medicaments)):
        for j in range(i+1, len(ids_medicaments)):
            m1, m2 = ids_medicaments[i], ids_medicaments[j]
            inter = InteractionMedicamenteuse.query.filter(
                db.or_(
                    db.and_(InteractionMedicamenteuse.id_med1 == m1, InteractionMedicamenteuse.id_med2 == m2),
                    db.and_(InteractionMedicamenteuse.id_med1 == m2, InteractionMedicamenteuse.id_med2 == m1),
                )
            ).first()
            if inter:
                alertes.append({"type": "interaction", "niveau": inter.niveau, "description": inter.description,
                                 "med1": Medicament.query.get(m1).libelle, "med2": Medicament.query.get(m2).libelle})
    # Allergies du patient vs medicaments prescrits
    allergies = AllergiePatient.query.filter_by(id_patient=id_patient).all()
    for med_id in ids_medicaments:
        med = Medicament.query.get(med_id)
        for a in allergies:
            if a.libelle.lower() in med.libelle.lower():
                alertes.append({"type": "allergie", "niveau": a.severite, "description": f"Patient allergique a {a.libelle}",
                                 "med1": med.libelle, "med2": None})
    bloquant = any(al["niveau"] in ("eleve", "Elevee", "critique", "Critique") for al in alertes)
    return {"alertes": alertes, "bloquant": bloquant}

# ---------------------------------------------------------------
# Gestion des creneaux (point 8)
# ---------------------------------------------------------------
def verifier_disponibilite(matricule, date_rdv, heure_rdv, exclude_rdv_id=None):
    """Retourne True si le medecin est libre a cette date/heure (pas de RDV confirme existant)."""
    q = Rdv.query.filter_by(matricule=matricule, date=date_rdv, heure=heure_rdv, statut="Confirme")
    if exclude_rdv_id:
        q = q.filter(Rdv.id != exclude_rdv_id)
    return q.first() is None

def liberer_creneau(rdv):
    """Point 8 : quand un RDV est annule, le creneau associe redevient disponible."""
    if rdv.id_creneau:
        cr = Creneau.query.get(rdv.id_creneau)
        if cr:
            cr.disponible = True
    # RG12 : proposer automatiquement au premier patient prioritaire en liste d'attente
    if rdv.id_service:
        premier = ListeAttente.query.filter_by(id_service=rdv.id_service, statut="En attente") \
            .order_by(db.case((ListeAttente.priorite == "Urgent", 0),
                               (ListeAttente.priorite == "Prioritaire", 1),
                               else_=2), ListeAttente.numero_ordre).first()
        if premier:
            add_notif(premier.id_patient, "Creneau disponible", "Un creneau s'est libere",
                       f"Un creneau vient de se liberer le {rdv.date} a {rdv.heure}. Contactez le centre rapidement.",
                       expediteur="system")
            premier.statut = "Propose"
CSS="""<style>
:root{--g1:#16a34a;--g2:#15803d;--g3:#14532d;--gl:#dcfce7;--gm:#bbf7d0;--gd:#86efac;--acc:#0ea5e9;--warn:#f59e0b;--err:#ef4444;--bg:#f0fdf4;--card:#ffffff;--txt:#1a2e1a;--muted:#4b7a4b;--sw:260px;}
*{box-sizing:border-box;margin:0;padding:0;}
body{background:var(--bg);font-family:'Segoe UI',system-ui,sans-serif;color:var(--txt);}
#sb{position:fixed;top:0;left:0;width:var(--sw);height:100vh;background:var(--g3);overflow-y:auto;z-index:1040;display:flex;flex-direction:column;}
#sb .logo{padding:20px 16px 14px;border-bottom:1px solid rgba(255,255,255,.15);}
#sb .logo .brand{display:flex;align-items:center;gap:10px;}
#sb .logo .ico{width:38px;height:38px;background:var(--g1);border-radius:10px;display:flex;align-items:center;justify-content:center;flex-shrink:0;}
#sb .logo h6{color:#fff;font-size:.95rem;font-weight:700;margin:0;}
#sb .logo small{color:#86efac;font-size:.68rem;}
#sb .sec{padding:12px 14px 4px;font-size:.6rem;letter-spacing:1.8px;color:#86efac;text-transform:uppercase;}
#sb a.nl{display:flex;align-items:center;gap:9px;padding:9px 14px;color:#dcfce7;border-radius:8px;margin:1px 8px;font-size:.83rem;text-decoration:none;transition:.15s;}
#sb a.nl:hover,#sb a.nl.active{background:var(--g1);color:#fff;}
#sb a.nl i{width:16px;text-align:center;font-size:.85rem;}
#sb .sb-foot{padding:14px;border-top:1px solid rgba(255,255,255,.15);margin-top:auto;}
#tb{position:fixed;top:0;left:var(--sw);right:0;height:56px;background:#fff;border-bottom:1px solid #d1fae5;display:flex;align-items:center;padding:0 22px;z-index:1030;justify-content:space-between;box-shadow:0 1px 4px rgba(0,0,0,.06);}
#tb .pt{font-weight:600;color:var(--g3);font-size:.95rem;display:flex;align-items:center;gap:8px;}
#mc{margin-left:var(--sw);margin-top:56px;padding:24px 26px;min-height:calc(100vh - 56px);}
.card{background:var(--card);border:1px solid #d1fae5;border-radius:12px;box-shadow:0 1px 6px rgba(0,0,0,.05);}
.card-hdr{padding:14px 18px;border-bottom:1px solid #d1fae5;display:flex;align-items:center;justify-content:space-between;background:#f0fdf4;border-radius:12px 12px 0 0;}
.card-hdr .title{font-weight:600;color:var(--g3);font-size:.9rem;display:flex;align-items:center;gap:8px;}
.card-body{padding:18px;}
.sc{border-radius:12px;padding:18px;color:#fff;border:none;}
.sc .sv{font-size:1.9rem;font-weight:700;line-height:1;}
.sc .sl{font-size:.74rem;opacity:.9;margin-top:3px;}
.bg-g{background:linear-gradient(135deg,#16a34a,#15803d);}
.bg-b{background:linear-gradient(135deg,#0ea5e9,#0284c7);}
.bg-o{background:linear-gradient(135deg,#f59e0b,#d97706);}
.bg-r{background:linear-gradient(135deg,#ef4444,#dc2626);}
.bg-v{background:linear-gradient(135deg,#8b5cf6,#7c3aed);}
.bg-t{background:linear-gradient(135deg,#06b6d4,#0891b2);}
.bg-pk{background:linear-gradient(135deg,#ec4899,#db2777);}
.table{width:100%;border-collapse:collapse;}
.table th{background:#f0fdf4;font-size:.72rem;letter-spacing:.6px;text-transform:uppercase;color:var(--g2);padding:10px 12px;border-bottom:2px solid #d1fae5;text-align:left;}
.table td{padding:10px 12px;font-size:.85rem;border-bottom:1px solid #f0fdf4;vertical-align:middle;}
.table tr:hover td{background:#f0fdf4;}
.bk{display:inline-block;font-size:.7rem;padding:3px 10px;border-radius:20px;font-weight:600;}
.ok{background:#dcfce7;color:#14532d;}.att{background:#fef3c7;color:#78350f;}
.err{background:#fee2e2;color:#7f1d1d;}.inf{background:#dbeafe;color:#1e3a8a;}
.vio{background:#ede9fe;color:#3b0764;}.grey{background:#f3f4f6;color:#374151;}
.form-label{font-size:.82rem;font-weight:600;color:var(--g3);margin-bottom:4px;display:block;}
.form-control,.form-select{border:1.5px solid #d1fae5;border-radius:8px;padding:9px 12px;font-size:.87rem;width:100%;transition:.15s;background:#fff;color:var(--txt);}
.form-control:focus,.form-select:focus{border-color:var(--g1);outline:none;box-shadow:0 0 0 3px rgba(22,163,74,.12);}
.ig-text{background:#f0fdf4;border:1.5px solid #d1fae5;border-right:none;border-radius:8px 0 0 8px;padding:9px 12px;}
.btn{display:inline-flex;align-items:center;gap:6px;padding:8px 16px;border-radius:8px;font-size:.83rem;font-weight:600;cursor:pointer;border:none;transition:.15s;text-decoration:none;}
.btn:hover{filter:brightness(.94);}
.btn-g{background:var(--g1);color:#fff;}.btn-r{background:var(--err);color:#fff;}
.btn-o{background:var(--warn);color:#fff;}.btn-b{background:var(--acc);color:#fff;}
.btn-v{background:#8b5cf6;color:#fff;}
.btn-outline-g{background:transparent;border:1.5px solid var(--g1);color:var(--g1);}
.btn-outline-g:hover{background:var(--g1);color:#fff;}
.btn-outline-b{background:transparent;border:1.5px solid var(--acc);color:var(--acc);}
.btn-outline-b:hover{background:var(--acc);color:#fff;}
.btn-outline-r{background:transparent;border:1.5px solid var(--err);color:var(--err);}
.btn-outline-r:hover{background:var(--err);color:#fff;}
.btn-sm{padding:5px 10px;font-size:.76rem;border-radius:6px;}
.al{border-radius:8px;padding:10px 14px;font-size:.85rem;margin-bottom:10px;display:flex;align-items:center;gap:8px;}
.al-s{background:#dcfce7;border:1px solid #86efac;color:#14532d;}
.al-e{background:#fee2e2;border:1px solid #fca5a5;color:#7f1d1d;}
.al-w{background:#fef3c7;border:1px solid #fde047;color:#78350f;}
.al-i{background:#dbeafe;border:1px solid #93c5fd;color:#1e3a8a;}
.notif-wrap{position:relative;}
.notif-dot{position:absolute;top:-4px;right:-4px;width:18px;height:18px;background:var(--err);border-radius:50%;font-size:.6rem;color:#fff;display:flex;align-items:center;justify-content:center;font-weight:700;border:2px solid #fff;}
.avatar{width:42px;height:42px;border-radius:50%;object-fit:cover;background:var(--gm);display:flex;align-items:center;justify-content:center;border:2px solid var(--gd);}
.nav-tabs{display:flex;gap:4px;border-bottom:2px solid var(--gd);margin-bottom:16px;}
.nav-tab{padding:8px 16px;border-radius:8px 8px 0 0;font-size:.84rem;font-weight:600;cursor:pointer;border:none;background:transparent;color:var(--muted);border-bottom:2px solid transparent;margin-bottom:-2px;}
.nav-tab.active{background:#fff;color:var(--g1);border:2px solid var(--gd);border-bottom:2px solid #fff;}
.urg-1{background:#7f1d1d;color:#fff;}.urg-2{background:#ef4444;color:#fff;}
.urg-3{background:#f59e0b;color:#fff;}.urg-4{background:#16a34a;color:#fff;}.urg-5{background:#dbeafe;color:#1e3a8a;}
.stat-dispo{background:#dcfce7;color:#14532d;}.stat-occ{background:#fef3c7;color:#78350f;}.stat-conge{background:#dbeafe;color:#1e3a8a;}
/* Charts */
.chart-bar{display:flex;align-items:flex-end;gap:8px;height:120px;padding:8px 0;}
.bar{flex:1;border-radius:6px 6px 0 0;min-width:20px;transition:.3s;position:relative;}
.bar-lbl{font-size:.6rem;color:var(--muted);text-align:center;margin-top:4px;}
.donut-wrap{display:inline-flex;align-items:center;gap:16px;}
@media(max-width:992px){
  #sb{transform:translateX(-100%);transition:transform .25s ease;}
  #sb.show{transform:translateX(0);}
  #tb,#mc{margin-left:0;}
  #tb .pt button{display:inline-flex!important;}
  .sb-overlay{display:none;position:fixed;inset:0;background:rgba(0,0,0,.4);z-index:1035;}
  .sb-overlay.show{display:block;}
}
@media(max-width:768px){
  #mc{padding:14px;}
  #tb{padding:0 12px;height:52px;}
  #tb .pt{font-size:.85rem;gap:6px;}
  #tb .pt i.fa-heartbeat{display:none;}
  #tb > div:last-child > span{display:none;}
  .card-body{padding:12px;}
  .card-hdr{padding:10px 12px;flex-wrap:wrap;gap:8px;}
  .card-hdr .title{font-size:.85rem;}
  .row.g-3>[class*="col-"]{margin-bottom:10px;}
  .table{font-size:.78rem;}
  .table th,.table td{padding:7px 8px;}
  .nav-tabs{flex-wrap:wrap;}
  .sc .sv{font-size:1.5rem;}
  .form-control,.form-select{font-size:.85rem;padding:8px 10px;}
  .btn{padding:7px 12px;font-size:.8rem;}
}
@media(max-width:576px){
  .table-responsive-stack table, .table-responsive-stack thead, .table-responsive-stack tbody, .table-responsive-stack th, .table-responsive-stack td, .table-responsive-stack tr{display:block;}
  .table-responsive-stack thead tr{position:absolute;top:-9999px;left:-9999px;}
  .table-responsive-stack tr{border:1px solid #d1fae5;border-radius:8px;margin-bottom:8px;padding:6px;}
  .table-responsive-stack td{border:none;border-bottom:1px solid #f0fdf4;position:relative;padding-left:45%;}
  .table-responsive-stack td:before{position:absolute;left:8px;width:40%;white-space:nowrap;font-weight:600;font-size:.7rem;color:var(--g2);content:attr(data-label);}
}
::-webkit-scrollbar{width:4px;}::-webkit-scrollbar-track{background:#f0fdf4;}::-webkit-scrollbar-thumb{background:var(--gd);border-radius:4px;}
</style>"""

JS_BASE="""<script src="https://cdnjs.cloudflare.com/ajax/libs/bootstrap/5.3.3/js/bootstrap.bundle.min.js"></script>
<script src="https://cdnjs.cloudflare.com/ajax/libs/Chart.js/4.4.1/chart.umd.min.js"></script>
<script>
function srch(tid,fid){const v=document.getElementById(fid).value.toLowerCase();document.querySelectorAll('#'+tid+' tbody tr').forEach(r=>{r.style.display=r.textContent.toLowerCase().includes(v)?'':'none';});}
document.querySelectorAll('#sb a.nl').forEach(a=>{try{if(window.location.pathname===new URL(a.href,window.location.origin).pathname)a.classList.add('active');}catch(e){}});
function toggleSB(){document.getElementById('sb').classList.toggle('show');document.getElementById('sbOverlay').classList.toggle('show');}
function showTab(id,btn){document.querySelectorAll('.tab-pane').forEach(t=>t.style.display='none');document.querySelectorAll('.nav-tab').forEach(b=>b.classList.remove('active'));document.getElementById(id).style.display='block';btn.classList.add('active');}
document.querySelectorAll('.al:not(.al-keep)').forEach(a=>{setTimeout(()=>{a.style.transition='opacity .5s';a.style.opacity='0';setTimeout(()=>a.remove(),500);},5000);});
function confirmAction(msg,form){if(confirm(msg)){form.submit();}return false;}
</script>"""


def fhtml():
    msgs = []
    for cat, msg in session.pop("_flashes", []):
        cls = {"success": "al-s", "danger": "al-e", "warning": "al-w", "info": "al-i"}.get(cat, "al-i")
        ic = {"success": "check-circle", "danger": "times-circle", "warning": "exclamation-triangle", "info": "info-circle"}.get(cat, "info-circle")
        keep = " al-keep" if "IDENTIFIANT" in msg or "MOT DE PASSE" in msg else ""
        close_btn = ' <button type="button" onclick="this.parentElement.remove()" style="float:right;background:none;border:none;font-size:1rem;cursor:pointer;color:inherit;line-height:1;">&times;</button>' if keep else ""
        msgs.append(f'<div class="al {cls}{keep}"><i class="fas fa-{ic}"></i>{msg}{close_btn}</div>')
    return "\n".join(msgs)

def sidebar(role, username):
    ud = get_user(username)
    nom = f"{ud.prenom or ''} {ud.nom or ''}".strip() or username if ud else username
    rl = {"patient": "Patient", "medecin": "Medecin", "receptionniste": "Receptionniste",
          "pharmacien": "Pharmacien", "admin": "Administrateur"}.get(role, role)
    menus = {
        "patient": [
            ("", "Tableau de bord", "tachometer-alt", "dashboard"), ("", "Mon espace", "---", ""),
            ("", "Mon Dossier", "folder-open", "p_dossier"), ("", "Mes Documents", "file-pdf", "p_documents"),
            ("", "Mes RDV", "calendar-check", "p_rdvs"), ("", "Mes Consultations", "stethoscope", "p_consultations"),
            ("", "Mes Teleconsultations", "video", "p_teleconsult"), ("", "Mes Resultats", "microscope", "p_resultats"),
            ("", "Mes Factures", "file-invoice-dollar", "p_factures"), ("", "Mes Paiements", "credit-card", "p_paiements"),
            ("", "Acheter un ticket", "ticket-alt", "p_tickets"), ("", "Notifications", "bell", "p_notifs"),
            ("", "Mon Profil", "user-cog", "profil"),
        ],
        "medecin": [
            ("", "Tableau de bord", "tachometer-alt", "dashboard"), ("", "Mon espace", "---", ""),
            ("", "Mes Patients", "users", "m_patients"), ("", "Mes RDV", "calendar-check", "m_rdvs"),
            ("", "Mes Creneaux", "calendar-alt", "m_creneaux"),
            ("", "Mes Consultations", "stethoscope", "m_consultations"),
            ("", "Mes Urgences", "ambulance", "m_urgences"),
            ("", "Mes Teleconsultations", "video", "m_teleconsult"),
            ("", "Mes Centres", "hospital", "m_centres"), ("", "Messagerie", "paper-plane", "m_notifs"),
            ("", "Mon Profil", "user-cog", "profil"),
        ],
        "receptionniste": [
            ("", "Tableau de bord", "tachometer-alt", "dashboard"), ("", "Gestion", "---", ""),
            ("", "Patients", "users", "r_patients"), ("", "Rendez-vous", "calendar-check", "r_rdvs"),
            ("", "Creneaux medecins", "calendar-alt", "r_creneaux"),
            ("", "Demandes RDV", "inbox", "r_demandes"), ("", "Tickets", "ticket-alt", "r_tickets"),
            ("", "Liste d'attente", "clock", "r_attente"), ("", "Urgences", "ambulance", "r_urgences"),
            ("", "Teleconsultations", "video", "r_teleconsult"), ("", "Facturation", "file-invoice", "r_facturation"),
            ("", "Paiements", "cash-register", "r_paiements"), ("", "Messagerie", "paper-plane", "r_notifs"),
            ("", "Historique", "history", "r_historique"), ("", "Mon Profil", "user-cog", "profil"),
        ],
        "pharmacien": [
            ("", "Tableau de bord", "tachometer-alt", "dashboard"), ("", "Pharmacie", "---", ""),
            ("", "Medicaments & Stock", "pills", "ph_medicaments"), ("", "Vente medicaments", "shopping-cart", "ph_ventes"),
            ("", "Historique ventes", "receipt", "ph_historique_ventes"),
            ("", "Alertes Stock", "exclamation-triangle", "ph_alertes"), ("", "Ordonnances", "prescription", "ph_ordonnances"),
            ("", "Notifications", "bell", "ph_notifs"), ("", "Mon Profil", "user-cog", "profil"),
        ],
        "admin": [
            ("", "Tableau de bord", "tachometer-alt", "dashboard"), ("", "Administration", "---", ""),
            ("", "Medecins", "user-md", "a_medecins"), ("", "Receptionnistes", "user-tie", "a_receptionnistes"),
            ("", "Pharmaciens", "user-md", "a_pharmaciens"),
            ("", "Services & Tarifs", "building", "a_services"), ("", "Centres", "hospital", "a_centres"),
            ("", "Patients", "users", "a_patients"), ("", "Toutes factures", "file-invoice", "a_factures"),
            ("", "Assurances", "shield-alt", "a_assurances"),
            ("", "Notifications globales", "bell", "a_notifs"),
            ("", "Historiques", "history", "a_historiques"), ("", "Mon Profil", "user-cog", "profil"),
        ],
    }
    pat = get_pat(username); pid = pat.id if pat else None
    nc = unread_count(username, role, pid)
    links = ""
    for _, label, icon, ep in menus.get(role, []):
        if icon == "---":
            links += f'<div class="sec">{label}</div>'; continue
        notif_eps = ("p_notifs", "m_notifs", "r_notifs", "ph_notifs", "a_notifs")
        nb = f'<span style="background:var(--err);color:#fff;border-radius:10px;font-size:.6rem;padding:1px 6px;margin-left:auto;">{nc}</span>' if ep in notif_eps and nc > 0 else ""
        href = f"/{ep.replace('_', '-')}"
        links += f'<a href="{href}" class="nl"><i class="fas fa-{icon}"></i>{label}{nb}</a>\n'
    ph = f'<img src="{ud.photo}" style="width:34px;height:34px;border-radius:50%;object-fit:cover;border:2px solid var(--gd);" alt="">' if ud and ud.photo else f'<div style="width:34px;height:34px;background:var(--g1);border-radius:50%;display:flex;align-items:center;justify-content:center;"><i class="fas fa-user" style="color:#fff;font-size:.85rem;"></i></div>'
    return f"""<nav id="sb"><div class="logo"><div class="brand"><div class="ico"><i class="fas fa-heartbeat" style="color:#fff;font-size:1rem;"></i></div><div><h6>LE TROPICAL</h6><small>Centre de Sante LE TROPICAL</small></div></div></div><div style="flex:1;overflow-y:auto;padding-bottom:10px;">{links}</div><div class="sb-foot"><div style="display:flex;align-items:center;gap:8px;margin-bottom:10px;">{ph}<div><div style="font-size:.82rem;color:#fff;font-weight:600;">{nom}</div><div style="font-size:.68rem;color:#86efac;text-transform:uppercase;">{rl}</div></div></div><a href="/logout" class="btn btn-sm" style="background:rgba(255,255,255,.15);color:#fff;width:100%;justify-content:center;"><i class="fas fa-sign-out-alt"></i>Deconnexion</a></div></nav>"""

def topbar(title, role, username):
    ud = get_user(username)
    nom = f"{ud.prenom or ''} {ud.nom or ''}".strip() or username if ud else username
    pat = get_pat(username); pid = pat.id if pat else None
    nc = unread_count(username, role, pid)
    ep = {"patient": "p-notifs", "medecin": "m-notifs", "receptionniste": "r-notifs", "pharmacien": "ph-notifs", "admin": "a-notifs"}.get(role, "")
    nb = f'<div class="notif-wrap"><a href="/{ep}" class="btn btn-sm btn-outline-g"><i class="fas fa-bell"></i><span class="notif-dot">{nc}</span></a></div>' if ep and nc > 0 else (f'<a href="/{ep}" class="btn btn-sm btn-outline-g"><i class="fas fa-bell"></i></a>' if ep else "")
    ph = f'<img src="{ud.photo}" class="avatar" alt="">' if ud and ud.photo else f'<div class="avatar"><i class="fas fa-user" style="color:var(--g2);font-size:.9rem;"></i></div>'
    return f'<div id="tb"><div class="pt"><button class="btn btn-sm btn-outline-g" onclick="toggleSB()" style="display:none;" id="sbToggleBtn"><i class="fas fa-bars"></i></button><i class="fas fa-heartbeat" style="color:var(--g1);"></i>{title}</div><div style="display:flex;align-items:center;gap:10px;">{nb}{ph}<span style="font-size:.82rem;font-weight:600;color:var(--g3);">{nom}</span></div></div>'

def page(title, role, username, body, extra_js=""):
    return f"""<!DOCTYPE html><html lang="fr"><head><meta charset="UTF-8"><meta name="viewport" content="width=device-width,initial-scale=1"><link href="https://cdnjs.cloudflare.com/ajax/libs/bootstrap/5.3.3/css/bootstrap.min.css" rel="stylesheet"><link href="https://cdnjs.cloudflare.com/ajax/libs/font-awesome/6.5.0/css/all.min.css" rel="stylesheet"><title>{title} — LE TROPICAL</title>{CSS}</head><body>{sidebar(role, username)}<div id="sbOverlay" class="sb-overlay" onclick="toggleSB()"></div>{topbar(title, role, username)}<div id="mc">{fhtml()}{body}</div>{JS_BASE}{extra_js}</body></html>"""
def gen_pdf(titre,lignes):
    """Genere un PDF brut (multi-pages) - positionnement absolu via Tm corrige."""
    all_lines=["CENTRE DE SANTE LE TROPICAL","Thies, Senegal | Tel: +221 33 000 00 00","="*58,"",f"  {titre}","="*58,""]+[f"  {l}" for l in lignes]+["","-"*58,"  Genere par SGRDMS v7 | "+date.today().strftime("%d/%m/%Y")]

    LINES_PER_PAGE = 54  # ~ (800-40)/14
    pages_lines = [all_lines[i:i+LINES_PER_PAGE] for i in range(0, len(all_lines), LINES_PER_PAGE)] or [[]]

    def build_content(lines_chunk):
        ops=b"BT\n/F1 10 Tf\n"
        y=800
        for line in lines_chunk:
            clean=line.replace("(","[").replace(")","]").replace("\\","")
            try: enc=clean.encode("latin-1","replace")
            except: enc=b""
            # Tm = positionnement ABSOLU (corrige le bug Td cumulatif)
            ops+=f"1 0 0 1 50 {y} Tm\n".encode()+b"("+enc+b") Tj\n"
            y-=14
        ops+=b"ET\n"
        return ops

    n_pages=len(pages_lines)
    # Numerotation des objets PDF (contigue, 1-indexee):
    # 1 = Catalog, 2 = Pages
    # 3..(2+n_pages)            -> objets Page
    # (3+n_pages)..(2+2*n_pages) -> objets Content (stream) associes
    # dernier objet              -> Font
    page_obj_nums=[3+i for i in range(n_pages)]
    content_obj_nums=[3+n_pages+i for i in range(n_pages)]
    font_obj=3+2*n_pages

    p=b"%PDF-1.4\n"
    objects={}  # num -> bytes

    kids=" ".join(f"{n} 0 R" for n in page_obj_nums)
    objects[1]=b"1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n"
    objects[2]=f"2 0 obj\n<< /Type /Pages /Kids [{kids}] /Count {n_pages} >>\nendobj\n".encode()

    for i, chunk in enumerate(pages_lines):
        ops=build_content(chunk)
        page_num=page_obj_nums[i]
        content_num=content_obj_nums[i]
        objects[page_num]=f"{page_num} 0 obj\n<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 842] /Contents {content_num} 0 R /Resources << /Font << /F1 {font_obj} 0 R >> >> >>\nendobj\n".encode()
        objects[content_num]=f"{content_num} 0 obj\n<< /Length {len(ops)} >>\nstream\n".encode()+ops+b"\nendstream\nendobj\n"

    objects[font_obj]=f"{font_obj} 0 obj\n<< /Type /Font /Subtype /Type1 /BaseFont /Courier >>\nendobj\n".encode()

    total_objs=font_obj  # nombre d objets reels (1..font_obj)
    offs={}; pos=len(p)
    for num in range(1, total_objs+1):
        offs[num]=pos
        pos+=len(objects[num])

    xr=f"xref\n0 {total_objs+1}\n0000000000 65535 f \n".encode()
    for num in range(1, total_objs+1):
        xr+=f"{offs[num]:010d} 00000 n \n".encode()
    tr=f"trailer\n<< /Size {total_objs+1} /Root 1 0 R >>\nstartxref\n{pos}\n%%EOF\n".encode()

    out=p
    for num in range(1, total_objs+1):
        out+=objects[num]
    out+=xr+tr
    return out

LOGIN_HTML=f"""<!DOCTYPE html><html lang="fr"><head><meta charset="UTF-8"><meta name="viewport" content="width=device-width,initial-scale=1"><link href="https://cdnjs.cloudflare.com/ajax/libs/bootstrap/5.3.3/css/bootstrap.min.css" rel="stylesheet"><link href="https://cdnjs.cloudflare.com/ajax/libs/font-awesome/6.5.0/css/all.min.css" rel="stylesheet"><title>Connexion — LE TROPICAL</title>{CSS}<style>.lw{{min-height:100vh;display:flex;align-items:center;justify-content:center;background:linear-gradient(135deg,#14532d,#16a34a 60%,#0d9488);}}.lc{{background:#fff;border-radius:20px;box-shadow:0 25px 60px rgba(0,0,0,.3);width:100%;max-width:420px;overflow:hidden;}}.lh{{background:linear-gradient(135deg,#14532d,#16a34a);padding:30px;text-align:center;color:#fff;}}.li{{width:70px;height:70px;background:rgba(255,255,255,.2);border-radius:50%;display:inline-flex;align-items:center;justify-content:center;font-size:1.8rem;margin-bottom:10px;}}</style></head><body><div class="lw"><div class="lc"><div class="lh"><div class="li"><i class="fas fa-heartbeat"></i></div><h4 class="mb-0 fw-bold">LE TROPICAL</h4><p class="mb-0 mt-1" style="opacity:.8;font-size:.82rem;">SGRDMS — Centre de Sante</p></div><div style="padding:28px 30px;">{{ERR}}<div class="mb-3"><label class="form-label fw-semibold" style="font-size:.83rem;">Identifiant</label><div style="display:flex;"><span class="ig-text"><i class="fas fa-user" style="color:#16a34a;"></i></span><input type="text" id="usr" class="form-control" placeholder="Votre identifiant" required autofocus style="border-radius:0 8px 8px 0;border-left:none;"></div></div><div class="mb-3"><label class="form-label fw-semibold" style="font-size:.83rem;">Mot de passe</label><div style="display:flex;"><span class="ig-text"><i class="fas fa-lock" style="color:#16a34a;"></i></span><input type="password" id="pwd" class="form-control" placeholder="Mot de passe" required style="border-radius:0 8px 8px 0;border-left:none;"><button type="button" onclick="tp()" class="btn btn-sm btn-outline-g" style="margin-left:6px;"><i class="fas fa-eye" id="ei"></i></button></div></div><button type="button" onclick="doLogin()" class="btn btn-g w-100 mt-1" style="justify-content:center;padding:11px;font-size:.92rem;"><i class="fas fa-sign-in-alt"></i>Se connecter</button><p style="text-align:center;font-size:.74rem;color:var(--muted);margin-top:16px;"><i class="fas fa-shield-alt me-1"></i>Acces reserve au personnel autorise</p></div></div></div><script src="https://cdnjs.cloudflare.com/ajax/libs/bootstrap/5.3.3/js/bootstrap.bundle.min.js"></script><script>function doLogin(){{const u=document.getElementById('usr').value,p=document.getElementById('pwd').value;if(!u||!p){{alert('Remplir tous les champs');return;}}const f=document.createElement('form');f.method='POST';f.action='/login';[['username',u],['password',p]].forEach(([k,v])=>{{const i=document.createElement('input');i.name=k;i.value=v;f.appendChild(i);}});document.body.appendChild(f);f.submit();}}document.addEventListener('keydown',e=>{{if(e.key==='Enter')doLogin();}});function tp(){{const p=document.getElementById('pwd'),e=document.getElementById('ei');p.type=p.type==='password'?'text':'password';e.className='fas fa-eye'+(p.type==='text'?'-slash':'');}}</script></body></html>"""

# =================================================================
# Routes : Login / Logout / Dashboard
# =================================================================

@app.route("/")
def index():
    return redirect(url_for("dashboard") if "user" in session else url_for("login"))

@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        u = request.form.get("username", "").strip()
        p = request.form.get("password", "")
        user = get_user(u)
        if user and user.password == p and user.actif:
            session["user"] = u
            session["role"] = user.role
            return redirect(url_for("dashboard"))
        err = '<div class="al al-e"><i class="fas fa-times-circle"></i>Identifiant ou mot de passe incorrect.</div>'
        return LOGIN_HTML.replace("{ERR}", err)
    return LOGIN_HTML.replace("{ERR}", "")

@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("login"))

@app.route("/dashboard")
@login_required
def dashboard():
    role = session["role"]; username = session["user"]
    if role == "admin":
        nb_patients = Patient.query.count()
        nb_medecins = Medecin.query.filter_by(actif=True).count()
        nb_rdv_jour = Rdv.query.filter_by(date=date.today()).count()
        nb_urgences_attente = Urgence.query.filter_by(statut="En attente").count()
        ca_total = db.session.query(db.func.sum(Facture.montant_paye)).scalar() or 0
        body = f"""<div class="row g-3">
  <div class="col-md-3"><div class="card sc"><div class="card-body"><div class="sv">{nb_patients}</div><div class="sl"><i class="fas fa-users"></i>Patients</div></div></div></div>
  <div class="col-md-3"><div class="card sc"><div class="card-body"><div class="sv">{nb_medecins}</div><div class="sl"><i class="fas fa-user-md"></i>Medecins actifs</div></div></div></div>
  <div class="col-md-3"><div class="card sc"><div class="card-body"><div class="sv">{nb_rdv_jour}</div><div class="sl"><i class="fas fa-calendar-check"></i>RDV aujourd'hui</div></div></div></div>
  <div class="col-md-3"><div class="card sc"><div class="card-body"><div class="sv">{nb_urgences_attente}</div><div class="sl"><i class="fas fa-ambulance"></i>Urgences en attente</div></div></div></div>
  <div class="col-12"><div class="card"><div class="card-body"><h6>Chiffre d'affaires encaisse</h6><div style="font-size:1.8rem;font-weight:700;color:var(--g1);">{ca_total:,} FCFA</div></div></div></div>
</div>"""
    elif role == "medecin":
        med = get_med(username)
        mes_rdv = Rdv.query.filter_by(matricule=med.matricule, date=date.today()).count() if med else 0
        mes_urgences = Urgence.query.filter_by(matricule=med.matricule).filter(Urgence.statut.in_(["En attente", "En cours de prise en charge"])).count() if med else 0
        body = f"""<div class="row g-3">
  <div class="col-md-4"><div class="card sc"><div class="card-body"><div class="sv">{mes_rdv}</div><div class="sl"><i class="fas fa-calendar-check"></i>RDV aujourd'hui</div></div></div></div>
  <div class="col-md-4"><div class="card sc"><div class="card-body"><div class="sv">{mes_urgences}</div><div class="sl"><i class="fas fa-ambulance"></i>Urgences affectees</div></div></div></div>
</div>"""
    elif role == "receptionniste":
        nb_attente = ListeAttente.query.filter_by(statut="En attente").count()
        nb_urgences = Urgence.query.filter_by(statut="En attente").count()
        nb_factures_impayees = Facture.query.filter_by(statut="Impayee").count()
        body = f"""<div class="row g-3">
  <div class="col-md-4"><div class="card sc"><div class="card-body"><div class="sv">{nb_attente}</div><div class="sl"><i class="fas fa-clock"></i>En liste d'attente</div></div></div></div>
  <div class="col-md-4"><div class="card sc"><div class="card-body"><div class="sv">{nb_urgences}</div><div class="sl"><i class="fas fa-ambulance"></i>Urgences en attente</div></div></div></div>
  <div class="col-md-4"><div class="card sc"><div class="card-body"><div class="sv">{nb_factures_impayees}</div><div class="sl"><i class="fas fa-file-invoice"></i>Factures impayees</div></div></div></div>
</div>"""
    elif role == "pharmacien":
        nb_alertes = Stock.query.filter(Stock.statut.in_(["Faible", "Epuise"])).count()
        body = f"""<div class="row g-3">
  <div class="col-md-4"><div class="card sc"><div class="card-body"><div class="sv">{nb_alertes}</div><div class="sl"><i class="fas fa-exclamation-triangle"></i>Alertes stock</div></div></div></div>
</div>"""
    else:  # patient
        pat = get_pat(username)
        nb_rdv = Rdv.query.filter_by(id_patient=pat.id).filter(Rdv.statut == "Confirme").count() if pat else 0
        body = f"""<div class="row g-3">
  <div class="col-md-4"><div class="card sc"><div class="card-body"><div class="sv">{nb_rdv}</div><div class="sl"><i class="fas fa-calendar-check"></i>Mes RDV a venir</div></div></div></div>
</div>"""
    return page("Tableau de bord", role, username, body)

# =================================================================
# ADMINISTRATION (points 1, 2, 3, 4)
# =================================================================

@app.route("/a-centres", methods=["GET", "POST"])
@login_required
@role_required("admin")
def a_centres():
    if request.method == "POST":
        action = request.form.get("action", "creer")
        if action == "creer":
            d = request.form
            nc = Centre(nom=d["nom"], ville=d.get("ville", ""), adresse=d.get("adresse", ""), telephone=d.get("telephone", ""))
            db.session.add(nc); db.session.flush()
            add_hist(f"Nouveau centre : {nc.nom}", "Creation centre", session["user"])
            db.session.commit()
            flash(f"Centre '{nc.nom}' cree.", "success")
        elif action == "modifier":
            cid = int(request.form["id_centre"])
            c = Centre.query.get(cid)
            if c:
                c.nom = request.form["nom"]; c.ville = request.form.get("ville", "")
                c.adresse = request.form.get("adresse", ""); c.telephone = request.form.get("telephone", "")
                add_hist(f"Centre modifie : {c.nom}", "Modification centre", session["user"])
                db.session.commit()
                flash("Centre modifie.", "success")
        elif action == "supprimer":
            cid = int(request.form["id_centre"])
            c = Centre.query.get(cid)
            if c:
                if MedecinCentre.query.filter_by(id_centre=cid).count() > 0 or Service.query.filter_by(id_centre=cid).count() > 0:
                    flash("Impossible de supprimer ce centre : des medecins ou services y sont encore rattaches.", "danger")
                else:
                    nom = c.nom
                    db.session.delete(c)
                    add_hist(f"Centre supprime : {nom}", "Suppression centre", session["user"])
                    db.session.commit()
                    flash("Centre supprime.", "success")
        return redirect(url_for("a_centres"))

    rows = ""
    for c in Centre.query.all():
        nb_med = MedecinCentre.query.filter_by(id_centre=c.id).count()
        nb_srv = Service.query.filter_by(id_centre=c.id).count()
        rows += f"""<tr><td><strong>{c.nom}</strong></td><td>{c.ville}</td><td>{c.adresse}</td><td>{c.telephone}</td>
          <td><span class="bk inf">{nb_med} medecin(s)</span></td><td><span class="bk inf">{nb_srv} service(s)</span></td>
          <td>
            <button class="btn btn-sm btn-outline-g" onclick='document.getElementById("edit{c.id}").classList.toggle("d-none")'><i class="fas fa-edit"></i></button>
            <form method="POST" style="display:inline;" onsubmit="return confirmAction('Supprimer ce centre ?', this)">
              <input type="hidden" name="action" value="supprimer"><input type="hidden" name="id_centre" value="{c.id}">
              <button type="submit" class="btn btn-sm btn-outline-g" style="color:var(--err);"><i class="fas fa-trash"></i></button>
            </form>
          </td></tr>
          <tr id="edit{c.id}" class="d-none"><td colspan="7">
            <form method="POST" class="row g-2 p-2">
              <input type="hidden" name="action" value="modifier"><input type="hidden" name="id_centre" value="{c.id}">
              <div class="col-md-3"><input type="text" name="nom" class="form-control form-control-sm" value="{c.nom}" placeholder="Nom"></div>
              <div class="col-md-3"><input type="text" name="ville" class="form-control form-control-sm" value="{c.ville or ''}" placeholder="Ville"></div>
              <div class="col-md-3"><input type="text" name="adresse" class="form-control form-control-sm" value="{c.adresse or ''}" placeholder="Adresse"></div>
              <div class="col-md-2"><input type="text" name="telephone" class="form-control form-control-sm" value="{c.telephone or ''}" placeholder="Telephone"></div>
              <div class="col-md-1"><button type="submit" class="btn btn-sm btn-g"><i class="fas fa-save"></i></button></div>
            </form>
          </td></tr>"""
    body = f"""<div class="row g-3">
  <div class="col-lg-8"><div class="card"><div class="card-hdr"><div class="title"><i class="fas fa-hospital"></i>Centres ({Centre.query.count()})</div>
    <button class="btn btn-sm btn-g" onclick="document.getElementById('fc').classList.toggle('d-none')"><i class="fas fa-plus"></i>Nouveau</button>
  </div><div style="overflow-x:auto;"><table class="table"><thead><tr><th>Nom</th><th>Ville</th><th>Adresse</th><th>Telephone</th><th>Medecins</th><th>Services</th><th>Actions</th></tr></thead><tbody>{rows}</tbody></table></div></div></div>
  <div class="col-lg-4"><div id="fc" class="card"><div class="card-hdr"><div class="title">Nouveau centre</div></div><div class="card-body">
    <form method="POST"><input type="hidden" name="action" value="creer"><div class="row g-2">
      <div class="col-12"><label class="form-label">Nom *</label><input type="text" name="nom" class="form-control" required></div>
      <div class="col-12"><label class="form-label">Ville</label><input type="text" name="ville" class="form-control"></div>
      <div class="col-12"><label class="form-label">Adresse</label><input type="text" name="adresse" class="form-control"></div>
      <div class="col-12"><label class="form-label">Telephone</label><input type="text" name="telephone" class="form-control"></div>
      <div class="col-12"><button type="submit" class="btn btn-g w-100" style="justify-content:center;"><i class="fas fa-save"></i>Creer</button></div>
    </div></form>
  </div></div></div>
</div>"""
    return page("Centres", "admin", session["user"], body)

@app.route("/a-services", methods=["GET", "POST"])
@login_required
@role_required("admin")
def a_services():
    if request.method == "POST":
        action = request.form.get("action", "creer")
        d = request.form
        if action == "creer":
            ns = Service(libelle=d["libelle"], description=d.get("desc", ""),
                         tarif=int(d.get("tarif", 0)), id_centre=int(d.get("centre", 1)))
            db.session.add(ns); db.session.flush()
            add_hist(f"Nouveau service : {ns.libelle} (tarif {ns.tarif} FCFA)", "Creation service", session["user"])
            db.session.commit()
            flash(f"Service '{ns.libelle}' cree avec un tarif de {ns.tarif} FCFA.", "success")
        elif action == "modifier":
            sid = int(d["id_service"])
            s = Service.query.get(sid)
            if s:
                s.libelle = d["libelle"]; s.description = d.get("desc", "")
                ancien_tarif = s.tarif
                s.tarif = int(d.get("tarif", s.tarif))
                add_hist(f"Service modifie : {s.libelle} (tarif {ancien_tarif} -> {s.tarif} FCFA)", "Modification service", session["user"])
                db.session.commit()
                flash("Service modifie. Le nouveau tarif s'applique immediatement a tous les futurs tickets et factures.", "success")
        elif action == "supprimer":
            sid = int(d["id_service"])
            s = Service.query.get(sid)
            if s:
                if MedecinCentre.query.filter_by(id_service=sid).count() > 0:
                    flash("Impossible de supprimer ce service : des medecins y sont encore affectes.", "danger")
                else:
                    libelle = s.libelle
                    db.session.delete(s)
                    add_hist(f"Service supprime : {libelle}", "Suppression service", session["user"])
                    db.session.commit()
                    flash("Service supprime.", "success")
        return redirect(url_for("a_services"))

    filtre_centre = request.args.get("centre", "")
    opts_c = "".join(f'<option value="{c.id}">{c.nom}</option>' for c in Centre.query.all())
    services_list = Service.query
    if filtre_centre:
        services_list = services_list.filter_by(id_centre=int(filtre_centre))
    services_list = services_list.all()
    rows = ""
    for s in services_list:
        nb_med = MedecinCentre.query.filter_by(id_service=s.id).count()
        rows += f"""<tr><td><strong>{s.libelle}</strong></td><td>{s.description or '-'}</td>
          <td><span class="bk inf">{cname(s.id_centre)}</span></td>
          <td><strong style="color:var(--g1);">{s.tarif:,} FCFA</strong></td>
          <td>{nb_med} medecin(s)</td>
          <td>
            <button class="btn btn-sm btn-outline-g" onclick='document.getElementById("edits{s.id}").classList.toggle("d-none")'><i class="fas fa-edit"></i></button>
            <form method="POST" style="display:inline;" onsubmit="return confirmAction('Supprimer ce service ?', this)">
              <input type="hidden" name="action" value="supprimer"><input type="hidden" name="id_service" value="{s.id}">
              <button type="submit" class="btn btn-sm btn-outline-g" style="color:var(--err);"><i class="fas fa-trash"></i></button>
            </form>
          </td></tr>
          <tr id="edits{s.id}" class="d-none"><td colspan="6">
            <form method="POST" class="row g-2 p-2">
              <input type="hidden" name="action" value="modifier"><input type="hidden" name="id_service" value="{s.id}">
              <div class="col-md-3"><input type="text" name="libelle" class="form-control form-control-sm" value="{s.libelle}"></div>
              <div class="col-md-4"><input type="text" name="desc" class="form-control form-control-sm" value="{s.description or ''}" placeholder="Description"></div>
              <div class="col-md-2"><input type="number" name="tarif" class="form-control form-control-sm" value="{s.tarif}" placeholder="Tarif FCFA"></div>
              <div class="col-md-2"><button type="submit" class="btn btn-sm btn-g w-100"><i class="fas fa-save"></i>Enregistrer</button></div>
            </form>
          </td></tr>"""
    body = f"""<div class="row g-3">
  <div class="col-lg-9"><div class="card"><div class="card-hdr"><div class="title"><i class="fas fa-building"></i>Services & Tarifs ({len(services_list)})</div>
    <form method="GET" style="display:flex;gap:6px;align-items:center;">
      <select name="centre" class="form-select form-select-sm" style="width:auto;" onchange="this.form.submit()">
        <option value="">Tous les centres</option>
        {"".join((f'<option value="{c.id}" selected>{c.nom}</option>' if filtre_centre==str(c.id) else f'<option value="{c.id}">{c.nom}</option>') for c in Centre.query.all())}
      </select>
    </form>
    <button class="btn btn-sm btn-g" onclick="document.getElementById('fs').classList.toggle('d-none')"><i class="fas fa-plus"></i>Nouveau</button>
  </div><div style="overflow-x:auto;"><table class="table"><thead><tr><th>Libelle</th><th>Description</th><th>Centre</th><th>Tarif</th><th>Medecins</th><th>Actions</th></tr></thead><tbody>{rows}</tbody></table></div></div></div>
  <div class="col-lg-3"><div id="fs" class="card"><div class="card-hdr"><div class="title">Nouveau service</div></div><div class="card-body">
    <form method="POST"><input type="hidden" name="action" value="creer"><div class="row g-2">
      <div class="col-12"><label class="form-label">Libelle *</label><input type="text" name="libelle" class="form-control" required></div>
      <div class="col-12"><label class="form-label">Description</label><textarea name="desc" class="form-control" rows="2"></textarea></div>
      <div class="col-12"><label class="form-label">Tarif (FCFA) *</label><input type="number" name="tarif" class="form-control" required min="0"></div>
      <div class="col-12"><label class="form-label">Centre</label><select name="centre" class="form-select">{opts_c}</select></div>
      <div class="col-12"><button type="submit" class="btn btn-g w-100" style="justify-content:center;"><i class="fas fa-save"></i>Creer</button></div>
    </div></form>
    <div class="al al-i mt-3" style="font-size:.76rem;"><i class="fas fa-info-circle"></i>Le tarif defini ici est recupere automatiquement lors de la creation de tickets et factures (point 1). Seul l'admin peut le modifier.</div>
  </div></div></div>
</div>"""
    return page("Services & Tarifs", "admin", session["user"], body)

@app.route("/a-medecins", methods=["GET", "POST"])
@login_required
@role_required("admin")
def a_medecins():
    if request.method == "POST":
        action = request.form.get("action", "creer")
        d = request.form
        if action == "creer":
            # Point 4 : matricule genere automatiquement, jamais saisi
            matricule = generer_matricule()
            uname = d.get("uname", "")
            nu = User(username=uname, password=d.get("pwd", "med123"), role="medecin",
                      nom=d["nom"], prenom=d["prenom"], email=d.get("email", ""), telephone=d.get("telephone", ""),
                      id_ref=matricule, status_med="Disponible", teleconsult_actif=False)
            db.session.add(nu)
            nm = Medecin(matricule=matricule, nom=d["nom"], prenom=d["prenom"], specialite=d.get("specialite", ""),
                         telephone=d.get("telephone", ""), email=d.get("email", ""), username=uname,
                         est_chef=d.get("chef") == "on", teleconsult_actif=False)
            db.session.add(nm); db.session.flush()
            # Point 3 : affectation initiale a un centre (au moins un, via la table d'association)
            id_centre = int(d.get("centre", 1))
            id_service = int(d.get("service")) if d.get("service") else None
            mc = MedecinCentre(matricule=matricule, id_centre=id_centre, id_service=id_service)
            db.session.add(mc)
            add_hist(f"Nouveau medecin : Dr. {nm.prenom} {nm.nom} (matricule {matricule} genere automatiquement)", "Creation medecin", session["user"])
            db.session.commit()
            flash(f"Medecin cree. Matricule genere automatiquement : {matricule}.", "success")
        elif action == "affecter_centre":
            # Point 3 : ajouter le medecin dans un NOUVEAU centre, sans retirer les precedents
            matricule = d["matricule"]; id_centre = int(d["id_centre"])
            existe = MedecinCentre.query.filter_by(matricule=matricule, id_centre=id_centre).first()
            if existe:
                flash("Ce medecin est deja affecte a ce centre.", "warning")
            else:
                id_service = int(d.get("id_service")) if d.get("id_service") else None
                mc = MedecinCentre(matricule=matricule, id_centre=id_centre, id_service=id_service)
                db.session.add(mc)
                med = Medecin.query.get(matricule)
                add_hist(f"Dr. {med.prenom} {med.nom} affecte au centre {cname(id_centre)}", "Affectation centre", session["user"], matricule=matricule)
                db.session.commit()
                flash(f"Medecin affecte au centre {cname(id_centre)}.", "success")
        elif action == "retirer_centre":
            mc_id = int(d["mc_id"])
            mc = MedecinCentre.query.get(mc_id)
            if mc:
                if len(mc.medecin.centre_liens) <= 1:
                    flash("Impossible de retirer le seul centre de ce medecin. Affectez-le a un autre centre d'abord.", "danger")
                else:
                    matricule = mc.matricule; centre_nom = mc.centre.nom
                    db.session.delete(mc)
                    add_hist(f"Medecin retire du centre {centre_nom}", "Retrait centre", session["user"], matricule=matricule)
                    db.session.commit()
                    flash("Affectation au centre retiree.", "success")
        elif action == "supprimer":
            matricule = d["matricule"]
            med = Medecin.query.get(matricule)
            if med:
                if Rdv.query.filter_by(matricule=matricule).filter(Rdv.statut == "Confirme").filter(Rdv.date >= date.today()).count() > 0:
                    flash("Impossible de supprimer ce medecin : il a des RDV confirmes a venir.", "danger")
                else:
                    nom_complet = f"Dr. {med.prenom} {med.nom}"
                    u = get_user(med.username) if med.username else None
                    if u:
                        u.actif = False  # desactivation plutot que suppression brute (preserve historique)
                    med.actif = False
                    add_hist(f"Medecin desactive : {nom_complet}", "Suppression medecin", session["user"])
                    db.session.commit()
                    flash(f"{nom_complet} a ete desactive (les donnees historiques sont preservees).", "success")
        return redirect(url_for("a_medecins"))

    filtre_centre = request.args.get("centre", "")
    opts_s = "".join(f'<option value="{s.id}">{s.libelle}</option>' for s in Service.query.all())
    opts_c = "".join(f'<option value="{c.id}">{c.nom}</option>' for c in Centre.query.all())
    meds_list = Medecin.query.filter_by(actif=True)
    if filtre_centre:
        meds_list = meds_list.join(MedecinCentre).filter(MedecinCentre.id_centre == int(filtre_centre))
    meds_list = meds_list.all()

    rows = ""
    for m in meds_list:
        ud = get_user(m.username) if m.username else None
        st = ud.status_med if ud else "Disponible"
        tc = m.teleconsult_actif
        st_c = "ok" if st == "Disponible" else "inf" if "conge" in st.lower() else "att"
        centres_badges = "".join(f'<span class="bk inf" style="margin:1px;">{lien.centre.nom}</span>' for lien in m.centre_liens)

        def _centre_lien_row(lien):
            service_nom = lien.service.libelle if lien.service else "-"
            return (f'<tr><td>{lien.centre.nom}</td><td>{service_nom}</td><td>'
                    f'<form method="POST" style="display:inline;" '
                    f'onsubmit="return confirmAction(&quot;Retirer ce medecin de ce centre ?&quot;, this)">'
                    f'<input type="hidden" name="action" value="retirer_centre">'
                    f'<input type="hidden" name="mc_id" value="{lien.id}">'
                    f'<button type="submit" class="btn btn-sm btn-outline-g" style="color:var(--err);">'
                    f'<i class="fas fa-times"></i> Retirer</button></form></td></tr>')
        centre_lien_rows = "".join(_centre_lien_row(lien) for lien in m.centre_liens)

        rows += f"""<tr>
          <td><strong>{m.matricule}</strong></td>
          <td><strong>Dr. {m.prenom} {m.nom}</strong></td>
          <td>{m.specialite or '-'}</td>
          <td>{m.telephone or '-'}</td>
          <td>{centres_badges}</td>
          <td><span class="bk {'vio' if m.est_chef else 'grey'}">{'Chef' if m.est_chef else 'Med.'}</span></td>
          <td><span class="bk {st_c}">{st}</span></td>
          <td><span class="bk {'ok' if tc else 'err'}">{'Oui' if tc else 'Non'}</span></td>
          <td>
            <button class="btn btn-sm btn-outline-g" onclick='document.getElementById("centres{m.matricule}").classList.toggle("d-none")'><i class="fas fa-hospital"></i></button>
            <form method="POST" style="display:inline;" onsubmit="return confirmAction('Desactiver ce medecin ?', this)">
              <input type="hidden" name="action" value="supprimer"><input type="hidden" name="matricule" value="{m.matricule}">
              <button type="submit" class="btn btn-sm btn-outline-g" style="color:var(--err);"><i class="fas fa-user-slash"></i></button>
            </form>
          </td>
        </tr>
        <tr id="centres{m.matricule}" class="d-none"><td colspan="9">
          <div class="p-2">
            <strong style="font-size:.8rem;">Centres affectes (point 3 — un medecin peut travailler dans plusieurs centres) :</strong>
            <table class="table table-sm mt-2"><tbody>
            {centre_lien_rows}
            </tbody></table>
            <form method="POST" class="row g-2 mt-2">
              <input type="hidden" name="action" value="affecter_centre"><input type="hidden" name="matricule" value="{m.matricule}">
              <div class="col-md-4"><select name="id_centre" class="form-select form-select-sm" required><option value="">-- Nouveau centre --</option>{opts_c}</select></div>
              <div class="col-md-4"><select name="id_service" class="form-select form-select-sm"><option value="">-- Service dans ce centre --</option>{opts_s}</select></div>
              <div class="col-md-4"><button type="submit" class="btn btn-sm btn-g"><i class="fas fa-plus"></i>Affecter a ce centre</button></div>
            </form>
          </div>
        </td></tr>"""
    body = f"""<div class="row g-3">
  <div class="col-lg-8"><div class="card"><div class="card-hdr"><div class="title"><i class="fas fa-user-md"></i>Medecins ({len(meds_list)})</div>
    <form method="GET" style="display:flex;gap:6px;align-items:center;">
      <select name="centre" class="form-select form-select-sm" style="width:auto;" onchange="this.form.submit()">
        <option value="">Tous les centres</option>
        {"".join((f'<option value="{c.id}" selected>{c.nom}</option>' if filtre_centre==str(c.id) else f'<option value="{c.id}">{c.nom}</option>') for c in Centre.query.all())}
      </select>
    </form>
    <button class="btn btn-sm btn-g" onclick="document.getElementById('fm').classList.toggle('d-none')"><i class="fas fa-plus"></i>Ajouter</button>
  </div><div style="overflow-x:auto;"><table class="table"><thead><tr><th>Matricule</th><th>Nom complet</th><th>Specialite</th><th>Telephone</th><th>Centres</th><th>Fonction</th><th>Statut</th><th>Teleconsult</th><th>Actions</th></tr></thead><tbody>{rows}</tbody></table></div></div></div>
  <div class="col-lg-4"><div id="fm" class="card"><div class="card-hdr"><div class="title">Nouveau medecin</div></div><div class="card-body">
    <div class="al al-i mb-2" style="font-size:.76rem;"><i class="fas fa-info-circle"></i>Le matricule est genere automatiquement (point 4) — il n'est jamais saisi manuellement.</div>
    <form method="POST"><input type="hidden" name="action" value="creer"><div class="row g-2">
      <div class="col-6"><label class="form-label">Nom *</label><input type="text" name="nom" class="form-control" required></div>
      <div class="col-6"><label class="form-label">Prenom *</label><input type="text" name="prenom" class="form-control" required></div>
      <div class="col-12"><label class="form-label">Specialite</label><input type="text" name="specialite" class="form-control"></div>
      <div class="col-12"><label class="form-label">Telephone</label><input type="text" name="telephone" class="form-control"></div>
      <div class="col-12"><label class="form-label">Email</label><input type="email" name="email" class="form-control"></div>
      <div class="col-12"><label class="form-label">Centre initial</label><select name="centre" class="form-select">{opts_c}</select></div>
      <div class="col-12"><label class="form-label">Service dans ce centre</label><select name="service" class="form-select">{opts_s}</select></div>
      <div class="col-8"><label class="form-label">Identifiant</label><input type="text" name="uname" class="form-control" placeholder="dr.prenom"></div>
      <div class="col-4 d-flex align-items-end"><div class="form-check"><input type="checkbox" name="chef" class="form-check-input"><label class="form-check-label" style="font-size:.78rem;">Chef</label></div></div>
      <div class="col-12"><button type="submit" class="btn btn-g w-100" style="justify-content:center;"><i class="fas fa-save"></i>Creer</button></div>
    </div></form>
  </div></div></div>
</div>"""
    return page("Medecins", "admin", session["user"], body)

def _crud_personnel(role_cible, titre_singulier, titre_pluriel, icone):
    """Generique pour Receptionnistes et Pharmaciens (point 2) - ajout/retrait."""
    if request.method == "POST":
        action = request.form.get("action", "creer")
        d = request.form
        if action == "creer":
            uname = d.get("uname", "")
            if get_user(uname):
                flash("Cet identifiant existe deja.", "danger")
                return redirect(request.path)
            nu = User(username=uname, password=d.get("pwd", "user123"), role=role_cible,
                      nom=d["nom"], prenom=d["prenom"], email=d.get("email", ""), telephone=d.get("telephone", ""))
            db.session.add(nu)
            add_hist(f"Nouveau {titre_singulier.lower()} : {d['prenom']} {d['nom']}", f"Creation {titre_singulier.lower()}", session["user"])
            db.session.commit()
            flash(f"{titre_singulier} cree.", "success")
        elif action == "supprimer":
            uname = d["username"]
            u = get_user(uname)
            if u:
                nom_complet = f"{u.prenom} {u.nom}"
                u.actif = False
                add_hist(f"{titre_singulier} desactive : {nom_complet}", f"Suppression {titre_singulier.lower()}", session["user"])
                db.session.commit()
                flash(f"{nom_complet} a ete desactive.", "success")
        return redirect(request.path)

    users_list = User.query.filter_by(role=role_cible, actif=True).all()
    rows = "".join(f"""<tr><td><strong>{u.prenom} {u.nom}</strong></td><td>{u.username}</td><td>{u.email or '-'}</td><td>{u.telephone or '-'}</td>
      <td><form method="POST" style="display:inline;" onsubmit="return confirmAction('Desactiver ce compte ?', this)">
        <input type="hidden" name="action" value="supprimer"><input type="hidden" name="username" value="{u.username}">
        <button type="submit" class="btn btn-sm btn-outline-g" style="color:var(--err);"><i class="fas fa-user-slash"></i></button>
      </form></td></tr>""" for u in users_list)
    body = f"""<div class="row g-3">
  <div class="col-lg-8"><div class="card"><div class="card-hdr"><div class="title"><i class="fas fa-{icone}"></i>{titre_pluriel} ({len(users_list)})</div>
    <button class="btn btn-sm btn-g" onclick="document.getElementById('fp').classList.toggle('d-none')"><i class="fas fa-plus"></i>Ajouter</button>
  </div><div style="overflow-x:auto;"><table class="table"><thead><tr><th>Nom complet</th><th>Identifiant</th><th>Email</th><th>Telephone</th><th>Actions</th></tr></thead><tbody>{rows or "<tr><td colspan=5 class='text-center' style='color:var(--muted);padding:20px;'>Aucun</td></tr>"}</tbody></table></div></div></div>
  <div class="col-lg-4"><div id="fp" class="card"><div class="card-hdr"><div class="title">Nouveau {titre_singulier.lower()}</div></div><div class="card-body">
    <form method="POST"><input type="hidden" name="action" value="creer"><div class="row g-2">
      <div class="col-6"><label class="form-label">Nom *</label><input type="text" name="nom" class="form-control" required></div>
      <div class="col-6"><label class="form-label">Prenom *</label><input type="text" name="prenom" class="form-control" required></div>
      <div class="col-12"><label class="form-label">Identifiant *</label><input type="text" name="uname" class="form-control" required></div>
      <div class="col-12"><label class="form-label">Mot de passe</label><input type="text" name="pwd" class="form-control" placeholder="Defaut si vide"></div>
      <div class="col-12"><label class="form-label">Email</label><input type="email" name="email" class="form-control"></div>
      <div class="col-12"><label class="form-label">Telephone</label><input type="text" name="telephone" class="form-control"></div>
      <div class="col-12"><button type="submit" class="btn btn-g w-100" style="justify-content:center;"><i class="fas fa-save"></i>Creer</button></div>
    </div></form>
  </div></div></div>
</div>"""
    return page(titre_pluriel, "admin", session["user"], body)

@app.route("/a-receptionnistes", methods=["GET", "POST"])
@login_required
@role_required("admin")
def a_receptionnistes():
    return _crud_personnel("receptionniste", "Receptionniste", "Receptionnistes", "user-tie")

@app.route("/a-pharmaciens", methods=["GET", "POST"])
@login_required
@role_required("admin")
def a_pharmaciens():
    return _crud_personnel("pharmacien", "Pharmacien", "Pharmaciens", "user-md")

@app.route("/a-patients")
@login_required
@role_required("admin")
def a_patients():
    patients = Patient.query.all()
    rows = "".join(f"""<tr><td><strong>{p.prenom} {p.nom}</strong></td><td>{p.telephone or '-'}</td><td>{p.email or '-'}</td>
      <td>{p.assurance or 'Aucune'}</td><td><span class="bk {'ok' if p.statut=='Actif' else 'inf'}">{p.statut}</span></td>
      <td><a href="/m-dossier/{p.id}" class="btn btn-sm btn-outline-g"><i class="fas fa-folder-open"></i></a></td></tr>""" for p in patients)
    body = f"""<div class="card"><div class="card-hdr"><div class="title"><i class="fas fa-users"></i>Patients ({len(patients)})</div></div>
<div style="overflow-x:auto;"><table class="table"><thead><tr><th>Nom complet</th><th>Telephone</th><th>Email</th><th>Assurance</th><th>Statut</th><th>Dossier</th></tr></thead><tbody>{rows}</tbody></table></div></div>"""
    return page("Patients", "admin", session["user"], body)

@app.route("/a-factures")
@login_required
@role_required("admin")
def a_factures():
    factures = Facture.query.order_by(Facture.id.desc()).all()
    rows = "".join(f"""<tr><td><strong>{f.num_facture}</strong></td><td>{pname(f.id_patient)}</td>
      <td>{f.montant:,} FCFA</td><td><span class="bk {'ok' if f.statut=='Payee' else 'att' if f.statut=='Partielle' else 'err'}">{f.statut}</span></td>
      <td>{f.date}</td></tr>""" for f in factures)
    body = f"""<div class="card"><div class="card-hdr"><div class="title"><i class="fas fa-file-invoice"></i>Toutes les factures ({len(factures)})</div></div>
<div style="overflow-x:auto;"><table class="table"><thead><tr><th>N&deg;</th><th>Patient</th><th>Montant</th><th>Statut</th><th>Date</th></tr></thead><tbody>{rows}</tbody></table></div></div>"""
    return page("Toutes factures", "admin", session["user"], body)

@app.route("/a-notifs", methods=["GET", "POST"])
@login_required
@role_required("admin")
def a_notifs():
    if request.method == "POST":
        d = request.form
        add_notif(None, d["type"], d["objet"], d["contenu"], dest_role=d.get("dest_role"), expediteur=session["user"])
        db.session.commit()
        flash("Notification envoyee.", "success")
        return redirect(url_for("a_notifs"))
    notifs = get_notifs_user(session["user"], "admin")
    rows = "".join(f"<tr><td><small>{n.date}</small></td><td>{n.type}</td><td>{n.objet}</td><td>{n.contenu[:60]}</td></tr>" for n in notifs)
    body = f"""<div class="row g-3">
  <div class="col-lg-8"><div class="card"><div class="card-hdr"><div class="title"><i class="fas fa-bell"></i>Notifications ({len(notifs)})</div></div>
  <div style="overflow-x:auto;"><table class="table"><thead><tr><th>Date</th><th>Type</th><th>Objet</th><th>Message</th></tr></thead><tbody>{rows or "<tr><td colspan=4 class='text-center' style='color:var(--muted);padding:20px;'>Aucune</td></tr>"}</tbody></table></div></div></div>
  <div class="col-lg-4"><div class="card"><div class="card-hdr"><div class="title">Diffuser un message</div></div><div class="card-body">
    <form method="POST"><div class="row g-2">
      <div class="col-12"><label class="form-label">Destinataires</label><select name="dest_role" class="form-select"><option value="medecin">Tous les medecins</option><option value="receptionniste">Tous les receptionnistes</option><option value="pharmacien">Tous les pharmaciens</option></select></div>
      <div class="col-12"><label class="form-label">Type</label><input type="text" name="type" class="form-control" value="Information"></div>
      <div class="col-12"><label class="form-label">Objet *</label><input type="text" name="objet" class="form-control" required></div>
      <div class="col-12"><label class="form-label">Message *</label><textarea name="contenu" class="form-control" rows="3" required></textarea></div>
      <div class="col-12"><button type="submit" class="btn btn-g w-100" style="justify-content:center;"><i class="fas fa-paper-plane"></i>Envoyer</button></div>
    </div></form>
  </div></div></div>
</div>"""
    return page("Notifications globales", "admin", session["user"], body)

@app.route("/a-historiques")
@login_required
@role_required("admin")
def a_historiques():
    hists = Historique.query.order_by(Historique.id.desc()).limit(200).all()
    rows = "".join(f"<tr><td><small>{h.date_action}</small></td><td>{h.type}</td><td>{h.description}</td><td>{h.id_user or '-'}</td></tr>" for h in hists)
    body = f"""<div class="card"><div class="card-hdr"><div class="title"><i class="fas fa-history"></i>Historiques ({len(hists)})</div></div>
<div style="overflow-x:auto;"><table class="table"><thead><tr><th>Date</th><th>Type</th><th>Description</th><th>Par</th></tr></thead><tbody>{rows}</tbody></table></div></div>"""
    return page("Historiques", "admin", session["user"], body)

@app.route("/a-assurances", methods=["GET", "POST"])
@login_required
@role_required("admin")
def a_assurances():
    if request.method == "POST":
        d = request.form
        nc = ContratAssurance(id_patient=int(d["id_patient"]), assureur=d["assureur"],
                               num_contrat=d["num_contrat"], plafond_annuel=int(d.get("plafond", 0)),
                               taux_prise_en_charge=int(d.get("taux", 0)))
        db.session.add(nc); db.session.commit()
        flash("Contrat d'assurance ajoute.", "success")
        return redirect(url_for("a_assurances"))
    contrats = ContratAssurance.query.all()
    rows = "".join(f"""<tr><td>{pname(c.id_patient)}</td><td>{c.assureur}</td><td>{c.num_contrat}</td>
      <td>{c.plafond_annuel:,} FCFA</td><td>{c.taux_prise_en_charge}%</td><td><span class="bk ok">{c.statut}</span></td></tr>""" for c in contrats)
    opts_p = "".join(f'<option value="{p.id}">{p.prenom} {p.nom}</option>' for p in Patient.query.all())
    body = f"""<div class="row g-3">
  <div class="col-lg-8"><div class="card"><div class="card-hdr"><div class="title"><i class="fas fa-shield-alt"></i>Contrats assurance ({len(contrats)})</div></div>
  <div style="overflow-x:auto;"><table class="table"><thead><tr><th>Patient</th><th>Assureur</th><th>N&deg; Contrat</th><th>Plafond</th><th>Taux</th><th>Statut</th></tr></thead><tbody>{rows}</tbody></table></div></div></div>
  <div class="col-lg-4"><div class="card"><div class="card-hdr"><div class="title">Nouveau contrat</div></div><div class="card-body">
    <form method="POST"><div class="row g-2">
      <div class="col-12"><label class="form-label">Patient *</label><select name="id_patient" class="form-select" required>{opts_p}</select></div>
      <div class="col-12"><label class="form-label">Assureur *</label><input type="text" name="assureur" class="form-control" required></div>
      <div class="col-12"><label class="form-label">N&deg; Contrat *</label><input type="text" name="num_contrat" class="form-control" required></div>
      <div class="col-12"><label class="form-label">Plafond annuel (FCFA)</label><input type="number" name="plafond" class="form-control"></div>
      <div class="col-12"><label class="form-label">Taux prise en charge (%)</label><input type="number" name="taux" class="form-control" max="100"></div>
      <div class="col-12"><button type="submit" class="btn btn-g w-100" style="justify-content:center;"><i class="fas fa-save"></i>Creer</button></div>
    </div></form>
  </div></div></div>
</div>"""
    return page("Assurances", "admin", session["user"], body)

@app.route("/profil", methods=["GET", "POST"])
@login_required
def profil():
    username = session["user"]; role = session["role"]
    u = get_user(username)
    if request.method == "POST":
        d = request.form
        u.telephone = d.get("telephone", u.telephone)
        u.email = d.get("email", u.email)
        db.session.commit()
        flash("Profil mis a jour.", "success")
        return redirect(url_for("profil"))
    med = get_med(username) if role == "medecin" else None
    centres_html = ""
    if med:
        def _centre_row(lien):
            suffixe = f" ({lien.service.libelle})" if lien.service else ""
            return (f'<div style="display:flex;justify-content:space-between;padding:4px 0;'
                    f'border-bottom:1px solid var(--gl);"><span style="color:var(--muted);">Centre</span>'
                    f'<span>{lien.centre.nom}{suffixe}</span></div>')
        centres_html = "".join(_centre_row(lien) for lien in med.centre_liens)
    body = f"""<div class="row g-3"><div class="col-lg-6"><div class="card"><div class="card-body p-4">
      <h5 class="mb-3"><i class="fas fa-user-circle"></i> {u.prenom} {u.nom}</h5>
      <div style="display:flex;justify-content:space-between;padding:4px 0;border-bottom:1px solid var(--gl);"><span style="color:var(--muted);">Identifiant</span><span>{u.username}</span></div>
      <div style="display:flex;justify-content:space-between;padding:4px 0;border-bottom:1px solid var(--gl);"><span style="color:var(--muted);">Email</span><span>{u.email or '-'}</span></div>
      <div style="display:flex;justify-content:space-between;padding:4px 0;border-bottom:1px solid var(--gl);"><span style="color:var(--muted);">Telephone</span><span>{u.telephone or '-'}</span></div>
      <div style="display:flex;justify-content:space-between;padding:4px 0;{'border-bottom:1px solid var(--gl);' if med else ''}"><span style="color:var(--muted);">Role</span><span>{role}</span></div>
      {centres_html}
    </div></div></div></div>"""
    return page("Mon Profil", role, username, body)

# =================================================================
# RECEPTIONNISTE : Patients, RDV, Creneaux (point 8)
# =================================================================

@app.route("/r-patients", methods=["GET", "POST"])
@login_required
@role_required("receptionniste")
def r_patients():
    if request.method == "POST":
        d = request.form
        uname = d.get("uname", "")
        if uname and not get_user(uname):
            nu = User(username=uname, password="patient123", role="patient", nom=d["nom"], prenom=d["prenom"])
            db.session.add(nu)
        np = Patient(nom=d["nom"], prenom=d["prenom"], sexe=d.get("sexe", "M"), telephone=d.get("telephone", ""),
                     email=d.get("email", ""), adresse=d.get("adresse", ""), assurance=d.get("assurance", "Aucune"),
                     username=uname or None)
        db.session.add(np); db.session.flush()
        nd = Dossier(num_dossier=generer_num_dossier(), id_patient=np.id)
        db.session.add(nd)
        add_hist(f"Nouveau patient : {np.prenom} {np.nom}", "Creation patient", session["user"], id_patient=np.id)
        db.session.commit()
        flash(f"Patient {np.prenom} {np.nom} cree (dossier {nd.num_dossier}).", "success")
        return redirect(url_for("r_patients"))
    patients = Patient.query.all()
    rows = "".join(f"""<tr><td><strong>{p.prenom} {p.nom}</strong></td><td>{p.telephone or '-'}</td>
      <td>{p.assurance or 'Aucune'}</td><td><a href="/m-dossier/{p.id}" class="btn btn-sm btn-outline-g"><i class="fas fa-folder-open"></i></a></td></tr>""" for p in patients)
    body = f"""<div class="row g-3">
  <div class="col-lg-8"><div class="card"><div class="card-hdr"><div class="title"><i class="fas fa-users"></i>Patients ({len(patients)})</div>
    <button class="btn btn-sm btn-g" onclick="document.getElementById('fp').classList.toggle('d-none')"><i class="fas fa-plus"></i>Nouveau</button>
  </div><div style="overflow-x:auto;"><table class="table"><thead><tr><th>Nom</th><th>Telephone</th><th>Assurance</th><th>Dossier</th></tr></thead><tbody>{rows}</tbody></table></div></div></div>
  <div class="col-lg-4"><div id="fp" class="card"><div class="card-hdr"><div class="title">Nouveau patient</div></div><div class="card-body">
    <form method="POST"><div class="row g-2">
      <div class="col-6"><label class="form-label">Nom *</label><input type="text" name="nom" class="form-control" required></div>
      <div class="col-6"><label class="form-label">Prenom *</label><input type="text" name="prenom" class="form-control" required></div>
      <div class="col-12"><label class="form-label">Sexe</label><select name="sexe" class="form-select"><option value="M">Masculin</option><option value="F">Feminin</option></select></div>
      <div class="col-12"><label class="form-label">Telephone</label><input type="text" name="telephone" class="form-control"></div>
      <div class="col-12"><label class="form-label">Email</label><input type="email" name="email" class="form-control"></div>
      <div class="col-12"><label class="form-label">Adresse</label><input type="text" name="adresse" class="form-control"></div>
      <div class="col-12"><label class="form-label">Assurance</label><input type="text" name="assurance" class="form-control"></div>
      <div class="col-12"><label class="form-label">Identifiant compte (optionnel)</label><input type="text" name="uname" class="form-control"></div>
      <div class="col-12"><button type="submit" class="btn btn-g w-100" style="justify-content:center;"><i class="fas fa-save"></i>Creer</button></div>
    </div></form>
  </div></div></div>
</div>"""
    return page("Patients", "receptionniste", session["user"], body)

@app.route("/r-creneaux", methods=["GET", "POST"])
@login_required
@role_required("receptionniste")
def r_creneaux():
    """Point 8 : creneaux/horaires des medecins visibles par receptionniste."""
    if request.method == "POST":
        d = request.form
        nc = Creneau(jour_semaine=d["jour"], heure_debut=d["heure_debut"], heure_fin=d["heure_fin"],
                     matricule=d["matricule"], id_centre=int(d["id_centre"]),
                     id_service=int(d["id_service"]) if d.get("id_service") else None, disponible=True)
        db.session.add(nc); db.session.commit()
        flash("Creneau ajoute.", "success")
        return redirect(url_for("r_creneaux"))

    filtre_med = request.args.get("medecin", "")
    creneaux_q = Creneau.query
    if filtre_med:
        creneaux_q = creneaux_q.filter_by(matricule=filtre_med)
    creneaux = creneaux_q.order_by(Creneau.jour_semaine, Creneau.heure_debut).all()
    jours_ordre = {"Lundi": 0, "Mardi": 1, "Mercredi": 2, "Jeudi": 3, "Vendredi": 4, "Samedi": 5, "Dimanche": 6}
    creneaux.sort(key=lambda c: jours_ordre.get(c.jour_semaine, 9))
    rows = "".join(f"""<tr><td>{c.jour_semaine}</td><td>{c.heure_debut} - {c.heure_fin}</td>
      <td>{mname(c.matricule)}</td><td>{cname(c.id_centre)}</td><td>{sname(c.id_service) if c.id_service else '-'}</td>
      <td><span class="bk {'ok' if c.disponible else 'err'}">{'Disponible' if c.disponible else 'Occupe'}</span></td></tr>""" for c in creneaux)
    opts_m = "".join(f'<option value="{m.matricule}">{mname(m.matricule)}</option>' for m in Medecin.query.filter_by(actif=True).all())
    opts_c = "".join(f'<option value="{c.id}">{c.nom}</option>' for c in Centre.query.all())
    opts_s = "".join(f'<option value="{s.id}">{s.libelle}</option>' for s in Service.query.all())
    body = f"""<div class="row g-3">
  <div class="col-lg-8"><div class="card"><div class="card-hdr"><div class="title"><i class="fas fa-calendar-alt"></i>Creneaux medecins ({len(creneaux)})</div>
    <form method="GET" style="display:flex;gap:6px;">
      <select name="medecin" class="form-select form-select-sm" onchange="this.form.submit()">
        <option value="">Tous les medecins</option>
        {"".join((f'<option value="{m.matricule}" selected>{mname(m.matricule)}</option>' if filtre_med==m.matricule else f'<option value="{m.matricule}">{mname(m.matricule)}</option>') for m in Medecin.query.filter_by(actif=True).all())}
      </select>
    </form>
    <button class="btn btn-sm btn-g" onclick="document.getElementById('fcr').classList.toggle('d-none')"><i class="fas fa-plus"></i>Ajouter</button>
  </div><div style="overflow-x:auto;"><table class="table"><thead><tr><th>Jour</th><th>Horaire</th><th>Medecin</th><th>Centre</th><th>Service</th><th>Statut</th></tr></thead><tbody>{rows or "<tr><td colspan=6 class='text-center' style='color:var(--muted);padding:20px;'>Aucun creneau</td></tr>"}</tbody></table></div></div></div>
  <div class="col-lg-4"><div id="fcr" class="card"><div class="card-hdr"><div class="title">Nouveau creneau</div></div><div class="card-body">
    <form method="POST"><div class="row g-2">
      <div class="col-12"><label class="form-label">Medecin *</label><select name="matricule" class="form-select" required>{opts_m}</select></div>
      <div class="col-12"><label class="form-label">Jour *</label><select name="jour" class="form-select" required><option>Lundi</option><option>Mardi</option><option>Mercredi</option><option>Jeudi</option><option>Vendredi</option><option>Samedi</option></select></div>
      <div class="col-6"><label class="form-label">Heure debut *</label><input type="time" name="heure_debut" class="form-control" required></div>
      <div class="col-6"><label class="form-label">Heure fin *</label><input type="time" name="heure_fin" class="form-control" required></div>
      <div class="col-12"><label class="form-label">Centre *</label><select name="id_centre" class="form-select" required>{opts_c}</select></div>
      <div class="col-12"><label class="form-label">Service</label><select name="id_service" class="form-select">{opts_s}</select></div>
      <div class="col-12"><button type="submit" class="btn btn-g w-100" style="justify-content:center;"><i class="fas fa-save"></i>Ajouter</button></div>
    </div></form>
  </div></div></div>
</div>"""
    return page("Creneaux medecins", "receptionniste", session["user"], body)

@app.route("/r-rdvs", methods=["GET", "POST"])
@login_required
@role_required("receptionniste")
def r_rdvs():
    if request.method == "POST":
        action = request.form.get("action", "creer")
        d = request.form
        if action == "creer":
            matricule = d["medecin"]; date_rdv = datetime.strptime(d["date"], "%Y-%m-%d").date(); heure_rdv = d["heure"]
            rdv_type = d.get("type", "Presentiel")
            id_centre = int(d.get("centre")) if d.get("centre") else None
            id_service = int(d.get("service")) if d.get("service") else None

            # Point 8 : verification automatique de la disponibilite reelle
            if not verifier_disponibilite(matricule, date_rdv, heure_rdv):
                flash(f"Creneau indisponible : {mname(matricule)} a deja un RDV confirme le {date_rdv} a {heure_rdv}. Veuillez choisir un autre creneau.", "danger")
                return redirect(url_for("r_rdvs"))

            # RG11 : teleconsultation seulement si medecin l'a activee
            if rdv_type == "Teleconsultation":
                med_check = Medecin.query.get(matricule)
                if not (med_check and med_check.teleconsult_actif):
                    flash("Ce medecin n'a pas active la teleconsultation. Choisissez un RDV presentiel ou un autre medecin.", "danger")
                    return redirect(url_for("r_rdvs"))

            nr = Rdv(id_patient=int(d["patient"]), matricule=matricule, date=date_rdv, heure=heure_rdv,
                     type=rdv_type, statut="Confirme", motif=d.get("motif", ""), id_centre=id_centre, id_service=id_service)
            db.session.add(nr); db.session.flush()
            add_hist(f"RDV cree : {pname(nr.id_patient)} / {mname(matricule)} le {date_rdv}", "Rendez-vous", session["user"], id_patient=nr.id_patient, matricule=matricule)
            add_notif(nr.id_patient, "RDV confirme", "Votre RDV est confirme", f"RDV le {date_rdv} a {heure_rdv} avec {mname(matricule)}.", expediteur=session["user"])
            db.session.commit()
            flash("RDV cree avec succes.", "success")
        elif action == "annuler":
            rdv = Rdv.query.get(int(d["id_rdv"]))
            if rdv:
                rdv.statut = "Annule"
                liberer_creneau(rdv)  # point 8 : creneau redevient disponible + RG12
                add_hist(f"RDV annule : {pname(rdv.id_patient)} / {mname(rdv.matricule)}", "Annulation RDV", session["user"])
                add_notif(rdv.id_patient, "RDV annule", "Votre RDV a ete annule", f"Le RDV du {rdv.date} a {rdv.heure} a ete annule.", expediteur=session["user"])
                db.session.commit()
                flash("RDV annule. Le creneau a ete liberer.", "success")
        return redirect(url_for("r_rdvs"))

    rdvs = Rdv.query.filter(Rdv.statut != "Annule").order_by(Rdv.date.desc()).all()
    rows = "".join(f"""<tr><td>{r.date} {r.heure}</td><td>{pname(r.id_patient)}</td><td>{mname(r.matricule)}</td>
      <td><span class="bk {'inf' if r.type=='Teleconsultation' else 'grey'}">{r.type}</span></td>
      <td><span class="bk {'ok' if r.statut=='Confirme' else 'att'}">{r.statut}</span></td>
      <td><form method="POST" style="display:inline;" onsubmit="return confirmAction('Annuler ce RDV ?', this)">
        <input type="hidden" name="action" value="annuler"><input type="hidden" name="id_rdv" value="{r.id}">
        <button type="submit" class="btn btn-sm btn-outline-g" style="color:var(--err);"><i class="fas fa-times"></i></button>
      </form></td></tr>""" for r in rdvs)
    opts_p = "".join(f'<option value="{p.id}">{p.prenom} {p.nom}</option>' for p in Patient.query.all())
    opts_m = "".join(f'<option value="{m.matricule}">{mname(m.matricule)}</option>' for m in Medecin.query.filter_by(actif=True).all())
    opts_c = "".join(f'<option value="{c.id}">{c.nom}</option>' for c in Centre.query.all())
    opts_s = "".join(f'<option value="{s.id}">{s.libelle}</option>' for s in Service.query.all())
    body = f"""<div class="row g-3">
  <div class="col-lg-8"><div class="card"><div class="card-hdr"><div class="title"><i class="fas fa-calendar-check"></i>Rendez-vous ({len(rdvs)})</div>
    <button class="btn btn-sm btn-g" onclick="document.getElementById('fr').classList.toggle('d-none')"><i class="fas fa-plus"></i>Nouveau</button>
  </div><div style="overflow-x:auto;"><table class="table"><thead><tr><th>Date</th><th>Patient</th><th>Medecin</th><th>Type</th><th>Statut</th><th>Actions</th></tr></thead><tbody>{rows}</tbody></table></div></div></div>
  <div class="col-lg-4"><div id="fr" class="card"><div class="card-hdr"><div class="title">Nouveau RDV</div></div><div class="card-body">
    <form method="POST"><input type="hidden" name="action" value="creer"><div class="row g-2">
      <div class="col-12"><label class="form-label">Patient *</label><select name="patient" class="form-select" required>{opts_p}</select></div>
      <div class="col-12"><label class="form-label">Medecin *</label><select name="medecin" class="form-select" required>{opts_m}</select></div>
      <div class="col-12"><label class="form-label">Centre</label><select name="centre" class="form-select">{opts_c}</select></div>
      <div class="col-12"><label class="form-label">Service</label><select name="service" class="form-select">{opts_s}</select></div>
      <div class="col-6"><label class="form-label">Date *</label><input type="date" name="date" class="form-control" required></div>
      <div class="col-6"><label class="form-label">Heure *</label><input type="time" name="heure" class="form-control" required></div>
      <div class="col-12"><label class="form-label">Type</label><select name="type" class="form-select"><option>Presentiel</option><option>Teleconsultation</option></select></div>
      <div class="col-12"><label class="form-label">Motif</label><input type="text" name="motif" class="form-control"></div>
      <div class="col-12"><button type="submit" class="btn btn-g w-100" style="justify-content:center;"><i class="fas fa-save"></i>Creer le RDV</button></div>
    </div></form>
    <div class="al al-i mt-2" style="font-size:.76rem;"><i class="fas fa-info-circle"></i>Le systeme verifie automatiquement la disponibilite reelle du medecin (point 8).</div>
  </div></div></div>
</div>"""
    return page("Rendez-vous", "receptionniste", session["user"], body)

# =================================================================
# RECEPTIONNISTE : Module Urgences (point 11)
# =================================================================

@app.route("/r-urgences", methods=["GET", "POST"])
@login_required
@role_required("receptionniste")
def r_urgences():
    if request.method == "POST":
        action = request.form.get("action", "creer")
        d = request.form
        if action == "creer":
            num = generer_num_urgence()
            nu = Urgence(num_urgence=num, motif=d["motif"], priorite=d["priorite"],
                         id_patient=int(d["patient"]), id_centre=int(d.get("centre", 1)),
                         tension=d.get("tension", ""), enregistre_par=session["user"])
            db.session.add(nu); db.session.flush()
            add_hist(f"Urgence enregistree : {num} - {pname(nu.id_patient)} (priorite {nu.priorite})", "Urgence", session["user"], id_patient=nu.id_patient)
            db.session.commit()
            flash(f"Urgence {num} enregistree. Affectez maintenant un medecin disponible.", "success")
        elif action == "affecter_medecin":
            urg = Urgence.query.get(int(d["id_urgence"]))
            if urg:
                urg.matricule = d["matricule"]
                urg.statut = "En cours de prise en charge"
                add_hist(f"Urgence {urg.num_urgence} affectee a {mname(urg.matricule)}", "Affectation urgence", session["user"])
                add_notif(None, "Urgence affectee", f"Urgence {urg.num_urgence}",
                           f"Urgence {urg.num_urgence} ({urg.priorite}) vous est affectee : {urg.motif}",
                           dest_user=Medecin.query.get(urg.matricule).username, expediteur=session["user"])
                db.session.commit()
                flash(f"Medecin {mname(urg.matricule)} affecte a l'urgence {urg.num_urgence}.", "success")
        elif action == "changer_statut":
            urg = Urgence.query.get(int(d["id_urgence"]))
            if urg:
                urg.statut = d["statut"]
                if d["statut"] == "Transferee" and d.get("service_transfert"):
                    urg.id_service_transfert = int(d["service_transfert"])
                add_hist(f"Urgence {urg.num_urgence} -> statut {urg.statut}", "Statut urgence", session["user"])
                db.session.commit()
                flash("Statut mis a jour.", "success")
        return redirect(url_for("r_urgences"))

    # Tri : Critique en premier (cahier des charges)
    ordre_priorite = db.case((Urgence.priorite == "Critique", 0), (Urgence.priorite == "Elevee", 1),
                              (Urgence.priorite == "Moyenne", 2), else_=3)
    urgences = Urgence.query.filter(Urgence.statut != "Terminee").order_by(ordre_priorite, Urgence.id.desc()).all()

    medecins_dispo = Medecin.query.filter_by(actif=True).join(User, Medecin.username == User.username).filter(User.status_med == "Disponible").all()
    if not medecins_dispo:
        medecins_dispo = Medecin.query.filter_by(actif=True).all()  # fallback : tous si aucun marque "Disponible"

    rows = ""
    for u in urgences:
        pr_color = {"Critique": "err", "Elevee": "att", "Moyenne": "inf", "Faible": "grey"}.get(u.priorite, "grey")
        opts_m = "".join((f'<option value="{m.matricule}" selected>{mname(m.matricule)}</option>' if u.matricule==m.matricule else f'<option value="{m.matricule}">{mname(m.matricule)}</option>') for m in medecins_dispo)
        if not medecins_dispo:
            affect_html = '<span class="bk err">Aucun medecin disponible</span>'
        else:
            affect_html = f"""<form method="POST" style="display:flex;gap:4px;">
              <input type="hidden" name="action" value="affecter_medecin"><input type="hidden" name="id_urgence" value="{u.id}">
              <select name="matricule" class="form-select form-select-sm" required><option value="">-- Medecin --</option>{opts_m}</select>
              <button type="submit" class="btn btn-sm btn-g"><i class="fas fa-user-md"></i></button>
            </form>"""
        rows += f"""<tr><td><strong>{u.num_urgence}</strong></td><td>{pname(u.id_patient)}</td>
          <td><span class="bk {pr_color}">{u.priorite}</span></td><td>{u.motif[:40]}</td>
          <td><small>{u.date_arrivee}</small></td>
          <td><span class="bk {'att' if u.statut=='En attente' else 'inf'}">{u.statut}</span></td>
          <td>{mname(u.matricule) if u.matricule else affect_html}</td></tr>"""
    opts_p = "".join(f'<option value="{p.id}">{p.prenom} {p.nom}</option>' for p in Patient.query.all())
    opts_c = "".join(f'<option value="{c.id}">{c.nom}</option>' for c in Centre.query.all())
    body = f"""<div class="row g-3">
  <div class="col-lg-8"><div class="card"><div class="card-hdr"><div class="title"><i class="fas fa-ambulance"></i>Urgences en cours ({len(urgences)})</div>
    <button class="btn btn-sm btn-g" onclick="document.getElementById('fu').classList.toggle('d-none')"><i class="fas fa-plus"></i>Nouvelle urgence</button>
  </div><div style="overflow-x:auto;"><table class="table"><thead><tr><th>N&deg;</th><th>Patient</th><th>Priorite</th><th>Motif</th><th>Arrivee</th><th>Statut</th><th>Medecin</th></tr></thead><tbody>{rows or "<tr><td colspan=7 class='text-center' style='color:var(--muted);padding:20px;'>Aucune urgence en cours</td></tr>"}</tbody></table></div></div></div>
  <div class="col-lg-4"><div id="fu" class="card"><div class="card-hdr"><div class="title">Enregistrer une urgence</div></div><div class="card-body">
    <form method="POST"><input type="hidden" name="action" value="creer"><div class="row g-2">
      <div class="col-12"><label class="form-label">Patient *</label><select name="patient" class="form-select" required>{opts_p}</select></div>
      <div class="col-12"><label class="form-label">Centre</label><select name="centre" class="form-select">{opts_c}</select></div>
      <div class="col-12"><label class="form-label">Priorite *</label><select name="priorite" class="form-select" required><option value="Critique">Critique</option><option value="Elevee">Elevee</option><option value="Moyenne" selected>Moyenne</option><option value="Faible">Faible</option></select></div>
      <div class="col-12"><label class="form-label">Motif *</label><textarea name="motif" class="form-control" rows="2" required></textarea></div>
      <div class="col-12"><label class="form-label">Tension</label><input type="text" name="tension" class="form-control" placeholder="ex: 120/80"></div>
      <div class="col-12"><button type="submit" class="btn btn-g w-100" style="justify-content:center;"><i class="fas fa-save"></i>Enregistrer (num&deg; auto + horodatage auto)</button></div>
    </div></form>
  </div></div></div>
</div>"""
    return page("Urgences", "receptionniste", session["user"], body)

# =================================================================
# RECEPTIONNISTE : Facturation (point 1 - tarif automatique uniquement)
# =================================================================

@app.route("/r-facturation", methods=["GET", "POST"])
@login_required
@role_required("receptionniste")
def r_facturation():
    if request.method == "POST":
        d = request.form
        cons_id = int(d["consultation"]) if d.get("consultation") else None
        urg_id = int(d["urgence"]) if d.get("urgence") else None
        id_service = int(d["service"])  # point 1 : le service determine le montant, jamais saisi a la main
        service = Service.query.get(id_service)
        montant = service.tarif  # point 1 : recupere automatiquement, jamais modifiable ici

        id_patient = int(d["patient"])
        verif = verifier_plafond_assurance(id_patient, montant)
        nf = Facture(num_facture=generer_num_facture(), montant=montant,
                     part_assurance=verif["part_assurance"], part_patient=verif["part_patient"],
                     reste_a_payer=verif["part_patient"], statut="Impayee",
                     id_patient=id_patient, id_consultation=cons_id, id_urgence=urg_id,
                     cree_par=session["user"])
        db.session.add(nf); db.session.flush()
        if verif["part_assurance"] > 0:
            contrat = get_contrat_assurance(id_patient)
            if contrat:
                contrat.montant_utilise += verif["part_assurance"]
        add_hist(f"Facture {nf.num_facture} creee pour {pname(id_patient)} ({montant:,} FCFA - tarif service {service.libelle})", "Facturation", session["user"], id_patient=id_patient)
        add_notif(id_patient, "Facture", f"Nouvelle facture {nf.num_facture}", f"Facture de {montant:,} FCFA emise. Reste a payer : {verif['part_patient']:,} FCFA.", expediteur=session["user"])
        db.session.commit()
        flash(f"Facture {nf.num_facture} creee : {montant:,} FCFA (tarif {service.libelle}, recupere automatiquement).", "success")
        return redirect(url_for("r_facturation"))

    factures = Facture.query.order_by(Facture.id.desc()).limit(50).all()
    rows = "".join(f"""<tr><td><strong>{f.num_facture}</strong></td><td>{pname(f.id_patient)}</td>
      <td>{f.montant:,} FCFA</td><td>{f.reste_a_payer:,} FCFA</td>
      <td><span class="bk {'ok' if f.statut=='Payee' else 'att' if f.statut=='Partielle' else 'err'}">{f.statut}</span></td></tr>""" for f in factures)
    opts_p = "".join(f'<option value="{p.id}">{p.prenom} {p.nom}</option>' for p in Patient.query.all())
    opts_s = "".join(f'<option value="{s.id}">{s.libelle} — {s.tarif:,} FCFA</option>' for s in Service.query.all())
    cons_sans_facture = Consultation.query.filter(~Consultation.id.in_(db.session.query(Facture.id_consultation).filter(Facture.id_consultation.isnot(None)))).all()
    opts_cons = "".join(f'<option value="{c.id}">{pname(c.id_patient)} - {c.date}</option>' for c in cons_sans_facture)
    urg_sans_facture = Urgence.query.filter(Urgence.statut == "Terminee").filter(~Urgence.id.in_(db.session.query(Facture.id_urgence).filter(Facture.id_urgence.isnot(None)))).all()
    opts_urg = "".join(f'<option value="{u.id}">{u.num_urgence} - {pname(u.id_patient)}</option>' for u in urg_sans_facture)
    body = f"""<div class="row g-3">
  <div class="col-lg-8"><div class="card"><div class="card-hdr"><div class="title"><i class="fas fa-file-invoice"></i>Factures recentes ({len(factures)})</div></div>
  <div style="overflow-x:auto;"><table class="table"><thead><tr><th>N&deg;</th><th>Patient</th><th>Montant</th><th>Reste a payer</th><th>Statut</th></tr></thead><tbody>{rows}</tbody></table></div></div></div>
  <div class="col-lg-4"><div class="card"><div class="card-hdr"><div class="title">Nouvelle facture</div></div><div class="card-body">
    <form method="POST"><div class="row g-2">
      <div class="col-12"><label class="form-label">Patient *</label><select name="patient" class="form-select" required>{opts_p}</select></div>
      <div class="col-12"><label class="form-label">Service (tarif automatique) *</label><select name="service" class="form-select" required>{opts_s}</select></div>
      <div class="col-12"><label class="form-label">Consultation liee (optionnel)</label><select name="consultation" class="form-select"><option value="">-- Aucune --</option>{opts_cons}</select></div>
      <div class="col-12"><label class="form-label">Urgence liee (optionnel)</label><select name="urgence" class="form-select"><option value="">-- Aucune --</option>{opts_urg}</select></div>
      <div class="col-12"><button type="submit" class="btn btn-g w-100" style="justify-content:center;"><i class="fas fa-save"></i>Generer la facture</button></div>
    </div></form>
    <div class="al al-i mt-2" style="font-size:.76rem;"><i class="fas fa-info-circle"></i>Le montant est recupere automatiquement depuis le tarif du service. Aucune saisie manuelle de prix n'est possible (point 1).</div>
  </div></div></div>
</div>"""
    return page("Facturation", "receptionniste", session["user"], body)

# =================================================================
# RECEPTIONNISTE : Paiements (point 9 : champs detailles, point 10 : Especes/FreeMoney)
# Note : cote receptionniste, Especes reste autorise (seul le patient ne doit pas pouvoir
# choisir Especes - point 10 precise "dans l'interface Patient").
# =================================================================

MODES_PAIEMENT_RECEPTION = ["Especes", "CarteBancaire", "Wave", "OrangeMoney"]  # FreeMoney supprime (point 10)

@app.route("/r-paiements", methods=["GET", "POST"])
@login_required
@role_required("receptionniste")
def r_paiements():
    if request.method == "POST":
        d = request.form
        fid = int(d["facture"])
        facture = Facture.query.get(fid)
        montant = int(d["montant"])
        mode = d["mode"]

        np = Paiement(montant=montant, mode=mode, id_facture=fid, id_patient=facture.id_patient, statut="Valide")
        # Point 9 : champs detailles selon le mode
        if mode == "CarteBancaire":
            np.cb_nom_titulaire = d.get("cb_nom", "")
            num = d.get("cb_numero", "").replace(" ", "")
            np.cb_numero_masque = f"**** **** **** {num[-4:]}" if len(num) >= 4 else "****"
            np.cb_date_expiration = d.get("cb_expiration", "")
            # CVV jamais stocke (norme PCI-DSS), uniquement valide cote formulaire
        elif mode == "Wave":
            np.wave_numero = d.get("wave_numero", "")
        elif mode == "OrangeMoney":
            np.om_numero = d.get("om_numero", "")

        db.session.add(np)
        facture.montant_paye += montant
        facture.reste_a_payer = max(0, facture.montant - facture.montant_paye)
        facture.statut = "Payee" if facture.reste_a_payer == 0 else "Partielle"
        facture.mode_paiement = mode
        add_hist(f"Paiement de {montant:,} FCFA ({mode}) sur facture {facture.num_facture}", "Paiement", session["user"], id_patient=facture.id_patient)
        add_notif(facture.id_patient, "Paiement enregistre", f"Paiement recu pour {facture.num_facture}", f"Paiement de {montant:,} FCFA recu via {mode}. Statut : {facture.statut}.", expediteur=session["user"])
        db.session.commit()
        flash(f"Paiement de {montant:,} FCFA enregistre via {mode}.", "success")
        return redirect(url_for("r_paiements"))

    factures_impayees = Facture.query.filter(Facture.statut != "Payee").all()
    paiements = Paiement.query.order_by(Paiement.id.desc()).limit(30).all()

    mode_icons = {"Especes": "money-bill-wave", "CarteBancaire": "credit-card", "Wave": "mobile-alt", "OrangeMoney": "mobile-alt"}
    rows = "".join(f"""<tr><td>{p.date}</td><td>{pname(p.id_patient)}</td><td>{p.montant:,} FCFA</td>
      <td><i class="fas fa-{mode_icons.get(p.mode, 'wallet')}"></i> {p.mode}</td></tr>""" for p in paiements)

    opts_f = "".join(f'<option value="{f.id}">{f.num_facture} — {pname(f.id_patient)} ({f.reste_a_payer:,} FCFA restant)</option>' for f in factures_impayees)

    body = f"""<div class="row g-3">
  <div class="col-lg-7"><div class="card"><div class="card-hdr"><div class="title"><i class="fas fa-cash-register"></i>Paiements recents</div></div>
  <div style="overflow-x:auto;"><table class="table"><thead><tr><th>Date</th><th>Patient</th><th>Montant</th><th>Mode</th></tr></thead><tbody>{rows}</tbody></table></div></div></div>
  <div class="col-lg-5"><div class="card"><div class="card-hdr"><div class="title">Enregistrer un paiement</div></div><div class="card-body">
    <form method="POST" id="payForm"><div class="row g-2">
      <div class="col-12"><label class="form-label">Facture *</label><select name="facture" class="form-select" required>{opts_f}</select></div>
      <div class="col-12"><label class="form-label">Montant *</label><input type="number" name="montant" class="form-control" required></div>
      <div class="col-12"><label class="form-label">Mode de paiement *</label>
        <select name="mode" class="form-select" required onchange="document.querySelectorAll('.mode-fields').forEach(e=>e.style.display='none');const f=document.getElementById('fields-'+this.value);if(f)f.style.display='block';">
          <option value="">-- Choisir --</option>
          <option value="Especes"><i class="fas fa-money-bill-wave"></i> Especes</option>
          <option value="CarteBancaire">Carte bancaire</option>
          <option value="Wave">Wave</option>
          <option value="OrangeMoney">Orange Money</option>
        </select>
      </div>
      <div class="col-12 mode-fields" id="fields-CarteBancaire" style="display:none;">
        <label class="form-label">Nom du titulaire</label><input type="text" name="cb_nom" class="form-control mb-2">
        <label class="form-label">Numero de carte</label><input type="text" name="cb_numero" class="form-control mb-2" placeholder="1234 5678 9012 3456" maxlength="19">
        <div class="row g-2"><div class="col-6"><label class="form-label">Expiration</label><input type="text" name="cb_expiration" class="form-control" placeholder="MM/AAAA"></div>
        <div class="col-6"><label class="form-label">CVV</label><input type="text" name="cb_cvv" class="form-control" maxlength="3" placeholder="***"></div></div>
      </div>
      <div class="col-12 mode-fields" id="fields-Wave" style="display:none;">
        <label class="form-label">Numero Wave</label><input type="text" name="wave_numero" class="form-control" placeholder="77 XXX XX XX">
      </div>
      <div class="col-12 mode-fields" id="fields-OrangeMoney" style="display:none;">
        <label class="form-label">Numero Orange Money</label><input type="text" name="om_numero" class="form-control" placeholder="78 XXX XX XX">
      </div>
      <div class="col-12"><button type="submit" class="btn btn-g w-100" style="justify-content:center;"><i class="fas fa-save"></i>Valider le paiement</button></div>
    </div></form>
  </div></div></div>
</div>"""
    return page("Paiements", "receptionniste", session["user"], body)

@app.route("/r-demandes")
@login_required
@role_required("receptionniste")
def r_demandes():
    demandes = DemandeRdv.query.filter_by(statut="En attente").all()
    rows = "".join(f"<tr><td>{pname(d.id_patient)}</td><td>{d.type}</td><td>{d.motif}</td><td>{d.date_demande}</td></tr>" for d in demandes)
    body = f"""<div class="card"><div class="card-hdr"><div class="title"><i class="fas fa-inbox"></i>Demandes RDV en attente ({len(demandes)})</div></div>
<div style="overflow-x:auto;"><table class="table"><thead><tr><th>Patient</th><th>Type</th><th>Motif</th><th>Date</th></tr></thead><tbody>{rows or "<tr><td colspan=4 class='text-center' style='color:var(--muted);padding:20px;'>Aucune</td></tr>"}</tbody></table></div></div>"""
    return page("Demandes RDV", "receptionniste", session["user"], body)

@app.route("/r-tickets", methods=["GET", "POST"])
@login_required
@role_required("receptionniste")
def r_tickets():
    if request.method == "POST":
        d = request.form
        id_service = int(d["service"])
        service = Service.query.get(id_service)
        nt = Ticket(num_ticket=generer_num_ticket(), type_ticket=service.libelle, prix=service.tarif,
                    id_patient=int(d["patient"]), id_service=id_service, statut="Emis")
        db.session.add(nt); db.session.commit()
        flash(f"Ticket {nt.num_ticket} emis pour {service.libelle} ({service.tarif:,} FCFA - tarif automatique).", "success")
        return redirect(url_for("r_tickets"))
    tickets = Ticket.query.order_by(Ticket.id.desc()).limit(30).all()
    rows = "".join(f"<tr><td>{t.num_ticket}</td><td>{pname(t.id_patient)}</td><td>{t.type_ticket}</td><td>{t.prix:,} FCFA</td><td><span class='bk inf'>{t.statut}</span></td></tr>" for t in tickets)
    opts_p = "".join(f'<option value="{p.id}">{p.prenom} {p.nom}</option>' for p in Patient.query.all())
    opts_s = "".join(f'<option value="{s.id}">{s.libelle} — {s.tarif:,} FCFA</option>' for s in Service.query.all())
    body = f"""<div class="row g-3">
  <div class="col-lg-8"><div class="card"><div class="card-hdr"><div class="title"><i class="fas fa-ticket-alt"></i>Tickets ({len(tickets)})</div></div>
  <div style="overflow-x:auto;"><table class="table"><thead><tr><th>N&deg;</th><th>Patient</th><th>Service</th><th>Prix</th><th>Statut</th></tr></thead><tbody>{rows}</tbody></table></div></div></div>
  <div class="col-lg-4"><div class="card"><div class="card-hdr"><div class="title">Emettre un ticket</div></div><div class="card-body">
    <form method="POST"><div class="row g-2">
      <div class="col-12"><label class="form-label">Patient *</label><select name="patient" class="form-select" required>{opts_p}</select></div>
      <div class="col-12"><label class="form-label">Service (prix automatique) *</label><select name="service" class="form-select" required>{opts_s}</select></div>
      <div class="col-12"><button type="submit" class="btn btn-g w-100" style="justify-content:center;"><i class="fas fa-save"></i>Emettre</button></div>
    </div></form>
  </div></div></div>
</div>"""
    return page("Tickets", "receptionniste", session["user"], body)

@app.route("/r-attente", methods=["GET", "POST"])
@login_required
@role_required("receptionniste")
def r_attente():
    if request.method == "POST":
        d = request.form
        max_ordre = db.session.query(db.func.max(ListeAttente.numero_ordre)).filter_by(id_service=int(d["service"])).scalar() or 0
        na = ListeAttente(id_patient=int(d["patient"]), id_service=int(d["service"]), numero_ordre=max_ordre + 1,
                          priorite=d.get("priorite", "Normal"), motif=d.get("motif", ""))
        db.session.add(na); db.session.commit()
        flash("Patient ajoute a la liste d'attente.", "success")
        return redirect(url_for("r_attente"))
    attente = ListeAttente.query.filter_by(statut="En attente").order_by(
        db.case((ListeAttente.priorite == "Urgent", 0), (ListeAttente.priorite == "Prioritaire", 1), else_=2),
        ListeAttente.numero_ordre).all()
    rows = "".join(f"<tr><td>{a.numero_ordre}</td><td>{pname(a.id_patient)}</td><td>{sname(a.id_service)}</td><td><span class='bk {'err' if a.priorite=='Urgent' else 'att' if a.priorite=='Prioritaire' else 'grey'}'>{a.priorite}</span></td></tr>" for a in attente)
    opts_p = "".join(f'<option value="{p.id}">{p.prenom} {p.nom}</option>' for p in Patient.query.all())
    opts_s = "".join(f'<option value="{s.id}">{s.libelle}</option>' for s in Service.query.all())
    body = f"""<div class="row g-3">
  <div class="col-lg-8"><div class="card"><div class="card-hdr"><div class="title"><i class="fas fa-clock"></i>Liste d'attente ({len(attente)})</div></div>
  <div style="overflow-x:auto;"><table class="table"><thead><tr><th>N&deg;</th><th>Patient</th><th>Service</th><th>Priorite</th></tr></thead><tbody>{rows or "<tr><td colspan=4 class='text-center' style='color:var(--muted);padding:20px;'>Aucun</td></tr>"}</tbody></table></div></div></div>
  <div class="col-lg-4"><div class="card"><div class="card-hdr"><div class="title">Ajouter a la liste</div></div><div class="card-body">
    <form method="POST"><div class="row g-2">
      <div class="col-12"><label class="form-label">Patient *</label><select name="patient" class="form-select" required>{opts_p}</select></div>
      <div class="col-12"><label class="form-label">Service *</label><select name="service" class="form-select" required>{opts_s}</select></div>
      <div class="col-12"><label class="form-label">Priorite</label><select name="priorite" class="form-select"><option>Normal</option><option>Prioritaire</option><option>Urgent</option></select></div>
      <div class="col-12"><button type="submit" class="btn btn-g w-100" style="justify-content:center;"><i class="fas fa-save"></i>Ajouter</button></div>
    </div></form>
  </div></div></div>
</div>"""
    return page("Liste d'attente", "receptionniste", session["user"], body)

@app.route("/r-teleconsult")
@login_required
@role_required("receptionniste")
def r_teleconsult():
    """Point 7 : receptionniste voit le STATUT du lien, jamais le lien lui-meme."""
    rdvs_tc = Rdv.query.filter_by(type="Teleconsultation", statut="Confirme").all()
    def statut_lien(r):
        t = Teleconsultation.query.filter_by(id_rdv=r.id).first()
        if t and t.lien_envoye:
            return f'<span class="bk ok"><i class="fas fa-check"></i> Lien cree ({t.statut})</span>'
        return '<span class="bk att"><i class="fas fa-clock"></i> En attente du medecin</span>'
    rows = "".join(f"<tr><td>{r.date} {r.heure}</td><td>{pname(r.id_patient)}</td><td>{mname(r.matricule)}</td><td>{statut_lien(r)}</td></tr>" for r in rdvs_tc)
    body = f"""<div class="card"><div class="card-hdr"><div class="title"><i class="fas fa-video"></i>Teleconsultations programmees</div></div>
<div class="al al-i" style="margin:12px 18px 0;"><i class="fas fa-info-circle"></i>Le lien de visioconference est genere par le medecin (point 7). Le receptionniste ne voit que le statut.</div>
<div style="overflow-x:auto;"><table class="table"><thead><tr><th>Date</th><th>Patient</th><th>Medecin</th><th>Statut</th></tr></thead><tbody>{rows or "<tr><td colspan=4 class='text-center' style='color:var(--muted);padding:20px;'>Aucune</td></tr>"}</tbody></table></div></div>"""
    return page("Teleconsultations", "receptionniste", session["user"], body)

@app.route("/r-notifs", methods=["GET", "POST"])
@login_required
@role_required("receptionniste")
def r_notifs():
    if request.method == "POST":
        d = request.form
        dest = d.get("dest", "")
        envoyer_sms = d.get("envoyer_sms") == "on"
        if dest in [u.username for u in User.query.all()]:
            add_notif(None, d["type"], d["objet"], d["contenu"], dest_user=dest, expediteur=session["user"])
        elif d.get("id_patient"):
            pid = int(d["id_patient"])
            add_notif(pid, d["type"], d["objet"], d["contenu"], expediteur=session["user"])
            if envoyer_sms:
                pat = Patient.query.get(pid)
                if pat and pat.telephone:
                    res = send_sms(pat.telephone, d["contenu"])
                    sms = SmsEnvoye(id_patient=pid, numero=pat.telephone, message=d["contenu"], statut=res["status"], detail=res["detail"], par=session["user"])
                    db.session.add(sms)
        db.session.commit()
        flash("Message envoye.", "success")
        return redirect(url_for("r_notifs"))
    notifs = get_notifs_user(session["user"], "receptionniste")
    rows = "".join(f"<tr><td><small>{n.date}</small></td><td>{n.expediteur or '-'}</td><td>{n.type}</td><td>{n.objet}</td></tr>" for n in notifs)
    opts_p = "".join(f'<option value="{p.id}">{p.prenom} {p.nom}</option>' for p in Patient.query.all())
    sms_hist = SmsEnvoye.query.order_by(SmsEnvoye.id.desc()).limit(20).all()
    def _sms_row(s):
        badge = "ok" if s.statut == "success" else "att"
        return f'<tr><td><small>{s.date}</small></td><td>{pname(s.id_patient)}</td><td><span class="bk {badge}">{s.statut}</span></td></tr>'
    sms_rows = "".join(_sms_row(s) for s in sms_hist) if sms_hist else "<tr><td colspan=3 class='text-center' style='color:var(--muted);padding:20px;'>Aucun</td></tr>"
    body = f"""<div class="row g-3">
  <div class="col-lg-8">
  <div class="card mb-3"><div class="card-hdr"><div class="title"><i class="fas fa-inbox"></i>Messages recus ({len(notifs)})</div></div>
  <div style="overflow-x:auto;"><table class="table"><thead><tr><th>Date</th><th>Expediteur</th><th>Type</th><th>Objet</th></tr></thead><tbody>{rows or "<tr><td colspan=4 class='text-center' style='color:var(--muted);padding:20px;'>Aucun</td></tr>"}</tbody></table></div></div>
  <div class="card"><div class="card-hdr"><div class="title"><i class="fas fa-sms"></i>Historique SMS</div></div>
  <div style="overflow-x:auto;"><table class="table"><thead><tr><th>Date</th><th>Patient</th><th>Statut</th></tr></thead><tbody>{sms_rows}</tbody></table></div></div>
  </div>
  <div class="col-lg-4"><div class="card"><div class="card-hdr"><div class="title">Nouveau message</div></div><div class="card-body">
    <form method="POST"><div class="row g-2">
      <div class="col-12"><label class="form-label">Patient *</label><select name="id_patient" class="form-select" required>{opts_p}</select></div>
      <div class="col-12"><label class="form-label">Type</label><input type="text" name="type" class="form-control" value="Information"></div>
      <div class="col-12"><label class="form-label">Objet *</label><input type="text" name="objet" class="form-control" required></div>
      <div class="col-12"><label class="form-label">Message *</label><textarea name="contenu" class="form-control" rows="3" required></textarea></div>
      <div class="col-12"><label style="display:flex;align-items:center;gap:8px;font-size:.82rem;"><input type="checkbox" name="envoyer_sms"> Envoyer aussi par SMS</label></div>
      <div class="col-12"><button type="submit" class="btn btn-g w-100" style="justify-content:center;"><i class="fas fa-paper-plane"></i>Envoyer</button></div>
    </div></form>
  </div></div></div>
</div>"""
    return page("Messagerie", "receptionniste", session["user"], body)

@app.route("/r-historique")
@login_required
@role_required("receptionniste")
def r_historique():
    hists = Historique.query.filter_by(id_user=session["user"]).order_by(Historique.id.desc()).limit(100).all()
    rows = "".join(f"<tr><td><small>{h.date_action}</small></td><td>{h.type}</td><td>{h.description}</td></tr>" for h in hists)
    body = f"""<div class="card"><div class="card-hdr"><div class="title"><i class="fas fa-history"></i>Mon historique ({len(hists)})</div></div>
<div style="overflow-x:auto;"><table class="table"><thead><tr><th>Date</th><th>Type</th><th>Description</th></tr></thead><tbody>{rows}</tbody></table></div></div>"""
    return page("Historique", "receptionniste", session["user"], body)

@app.route("/r-facture-pdf/<int:fid>")
@login_required
@role_required("receptionniste")
def r_facture_pdf(fid):
    f = Facture.query.get(fid)
    if not f:
        return "Facture non trouvee", 404
    p = Patient.query.get(f.id_patient)
    lignes = [f"Patient      : {p.prenom} {p.nom}", "", f"FACTURE {f.num_facture}", "=" * 55,
              f"Date            : {f.date}", f"Montant total   : {f.montant:,} FCFA",
              f"Part assurance  : {f.part_assurance:,} FCFA", f"Part patient    : {f.part_patient:,} FCFA",
              f"Reste a payer   : {f.reste_a_payer:,} FCFA", f"Statut          : {f.statut}"]
    pdf_bytes = gen_pdf(f"FACTURE {f.num_facture}", lignes)
    return Response(pdf_bytes, mimetype="application/pdf", headers={"Content-Disposition": f"inline; filename=facture_{f.num_facture}.pdf"})

# =================================================================
# MEDECIN : Patients, RDV, Creneaux (point 8)
# =================================================================

@app.route("/m-patients")
@login_required
@role_required("medecin")
def m_patients():
    med = get_med(session["user"])
    ids_patients = db.session.query(Rdv.id_patient).filter_by(matricule=med.matricule).distinct().all()
    ids_patients = [i[0] for i in ids_patients]
    patients = Patient.query.filter(Patient.id.in_(ids_patients)).all()
    rows = "".join(f"""<tr><td><strong>{p.prenom} {p.nom}</strong></td><td>{p.telephone or '-'}</td>
      <td><a href="/m-dossier/{p.id}" class="btn btn-sm btn-g"><i class="fas fa-folder-open"></i> Dossier</a></td></tr>""" for p in patients)
    body = f"""<div class="card"><div class="card-hdr"><div class="title"><i class="fas fa-users"></i>Mes Patients ({len(patients)})</div></div>
<div style="overflow-x:auto;"><table class="table"><thead><tr><th>Nom</th><th>Telephone</th><th>Dossier</th></tr></thead><tbody>{rows or "<tr><td colspan=3 class='text-center' style='color:var(--muted);padding:20px;'>Aucun patient</td></tr>"}</tbody></table></div></div>"""
    return page("Mes Patients", "medecin", session["user"], body)

@app.route("/m-rdvs")
@login_required
@role_required("medecin")
def m_rdvs():
    med = get_med(session["user"])
    rdvs = Rdv.query.filter_by(matricule=med.matricule).filter(Rdv.statut != "Annule").order_by(Rdv.date.desc()).all()
    rows = "".join(f"""<tr><td>{r.date} {r.heure}</td><td>{pname(r.id_patient)}</td>
      <td><span class="bk {'inf' if r.type=='Teleconsultation' else 'grey'}">{r.type}</span></td>
      <td><span class="bk {'ok' if r.statut=='Confirme' else 'att'}">{r.statut}</span></td></tr>""" for r in rdvs)
    body = f"""<div class="card"><div class="card-hdr"><div class="title"><i class="fas fa-calendar-check"></i>Mes RDV ({len(rdvs)})</div></div>
<div style="overflow-x:auto;"><table class="table"><thead><tr><th>Date</th><th>Patient</th><th>Type</th><th>Statut</th></tr></thead><tbody>{rows or "<tr><td colspan=4 class='text-center' style='color:var(--muted);padding:20px;'>Aucun</td></tr>"}</tbody></table></div></div>"""
    return page("Mes RDV", "medecin", session["user"], body)

@app.route("/m-creneaux", methods=["GET", "POST"])
@login_required
@role_required("medecin")
def m_creneaux():
    """Point 8 : le medecin gere ses propres creneaux."""
    med = get_med(session["user"])
    if request.method == "POST":
        d = request.form
        nc = Creneau(jour_semaine=d["jour"], heure_debut=d["heure_debut"], heure_fin=d["heure_fin"],
                     matricule=med.matricule, id_centre=int(d["id_centre"]),
                     id_service=int(d["id_service"]) if d.get("id_service") else None, disponible=True)
        db.session.add(nc); db.session.commit()
        flash("Creneau ajoute.", "success")
        return redirect(url_for("m_creneaux"))
    creneaux = Creneau.query.filter_by(matricule=med.matricule).all()
    jours_ordre = {"Lundi": 0, "Mardi": 1, "Mercredi": 2, "Jeudi": 3, "Vendredi": 4, "Samedi": 5, "Dimanche": 6}
    creneaux.sort(key=lambda c: jours_ordre.get(c.jour_semaine, 9))
    rows = "".join(f"""<tr><td>{c.jour_semaine}</td><td>{c.heure_debut} - {c.heure_fin}</td><td>{cname(c.id_centre)}</td>
      <td><span class="bk {'ok' if c.disponible else 'err'}">{'Disponible' if c.disponible else 'Occupe'}</span></td></tr>""" for c in creneaux)
    opts_c = "".join(f'<option value="{lien.centre.id}">{lien.centre.nom}</option>' for lien in med.centre_liens)
    opts_s = "".join(f'<option value="{s.id}">{s.libelle}</option>' for s in Service.query.all())
    body = f"""<div class="row g-3">
  <div class="col-lg-8"><div class="card"><div class="card-hdr"><div class="title"><i class="fas fa-calendar-alt"></i>Mes Creneaux ({len(creneaux)})</div>
    <button class="btn btn-sm btn-g" onclick="document.getElementById('fc').classList.toggle('d-none')"><i class="fas fa-plus"></i>Ajouter</button>
  </div><div style="overflow-x:auto;"><table class="table"><thead><tr><th>Jour</th><th>Horaire</th><th>Centre</th><th>Statut</th></tr></thead><tbody>{rows or "<tr><td colspan=4 class='text-center' style='color:var(--muted);padding:20px;'>Aucun creneau defini</td></tr>"}</tbody></table></div></div></div>
  <div class="col-lg-4"><div id="fc" class="card"><div class="card-hdr"><div class="title">Nouveau creneau</div></div><div class="card-body">
    <form method="POST"><div class="row g-2">
      <div class="col-12"><label class="form-label">Jour *</label><select name="jour" class="form-select" required><option>Lundi</option><option>Mardi</option><option>Mercredi</option><option>Jeudi</option><option>Vendredi</option><option>Samedi</option></select></div>
      <div class="col-6"><label class="form-label">Debut *</label><input type="time" name="heure_debut" class="form-control" required></div>
      <div class="col-6"><label class="form-label">Fin *</label><input type="time" name="heure_fin" class="form-control" required></div>
      <div class="col-12"><label class="form-label">Centre *</label><select name="id_centre" class="form-select" required>{opts_c}</select></div>
      <div class="col-12"><label class="form-label">Service</label><select name="id_service" class="form-select">{opts_s}</select></div>
      <div class="col-12"><button type="submit" class="btn btn-g w-100" style="justify-content:center;"><i class="fas fa-save"></i>Ajouter</button></div>
    </div></form>
  </div></div></div>
</div>"""
    return page("Mes Creneaux", "medecin", session["user"], body)

@app.route("/m-centres")
@login_required
@role_required("medecin")
def m_centres():
    """Point 3 : le medecin voit tous les centres ou il travaille."""
    med = get_med(session["user"])
    rows = "".join(f"""<tr><td><strong>{lien.centre.nom}</strong></td><td>{lien.centre.ville or '-'}</td>
      <td>{lien.centre.adresse or '-'}</td><td>{lien.service.libelle if lien.service else '-'}</td>
      <td>{lien.date_affectation}</td></tr>""" for lien in med.centre_liens)
    body = f"""<div class="card"><div class="card-hdr"><div class="title"><i class="fas fa-hospital"></i>Mes Centres ({len(med.centre_liens)})</div></div>
<div class="al al-i" style="margin:12px 18px 0;"><i class="fas fa-info-circle"></i>Vous pouvez etre affecte a plusieurs centres simultanement.</div>
<div style="overflow-x:auto;"><table class="table"><thead><tr><th>Centre</th><th>Ville</th><th>Adresse</th><th>Service exerce</th><th>Depuis</th></tr></thead><tbody>{rows}</tbody></table></div></div>"""
    return page("Mes Centres", "medecin", session["user"], body)

@app.route("/m-dossier/<int:pid>")
@login_required
@role_required("medecin")
def m_dossier(pid):
    pat = Patient.query.get(pid)
    if not pat:
        return "Patient non trouve", 404
    consultations = Consultation.query.filter_by(id_patient=pid).order_by(Consultation.date.desc()).all()
    ords = Ordonnance.query.filter_by(id_patient=pid).all()
    allergies = AllergiePatient.query.filter_by(id_patient=pid).all()
    gs = pat.groupe_sanguin or "Non connu"; gc = "att" if gs == "Non connu" else "ok"
    infos = f"""<div style="display:flex;justify-content:space-between;padding:4px 0;border-bottom:1px solid var(--gl);"><span style="color:var(--muted);">Telephone</span><span>{pat.telephone or '-'}</span></div>
      <div style="display:flex;justify-content:space-between;padding:4px 0;border-bottom:1px solid var(--gl);"><span style="color:var(--muted);">Groupe sanguin</span><span class="bk {gc}">{gs}</span></div>
      <div style="display:flex;justify-content:space-between;padding:4px 0;"><span style="color:var(--muted);">Assurance</span><span>{pat.assurance or 'Aucune'}</span></div>"""
    if allergies:
        allergies_html = "".join(_allergie_badge(a) for a in allergies)
    else:
        allergies_html = '<span style="color:var(--muted);font-size:.8rem;">Aucune allergie connue</span>'
    cons_rows = "".join(f"<tr><td>{c.date}</td><td>{c.diagnostic or '-'}</td><td>{c.observation or '-'}</td></tr>" for c in consultations)
    body = f"""<div class="row g-3">
  <div class="col-md-4"><div class="card"><div class="card-body p-4">
    <h5><i class="fas fa-user-circle"></i> {pat.prenom} {pat.nom}</h5>
    <div style="margin-top:12px;text-align:left;">{infos}</div>
    <div style="margin-top:12px;text-align:left;">
      <div style="font-size:.8rem;color:var(--muted);font-weight:600;margin-bottom:4px;"><i class="fas fa-allergies"></i> Allergies</div>
      {allergies_html}
    </div>
    <a href="/m-nouvelle-consultation?pid={pid}" class="btn btn-g w-100 mt-3" style="justify-content:center;"><i class="fas fa-stethoscope"></i>Nouvelle Consultation</a>
  </div></div></div>
  <div class="col-md-8"><div class="card"><div class="card-hdr"><div class="title">Historique consultations ({len(consultations)})</div></div>
  <div style="overflow-x:auto;"><table class="table"><thead><tr><th>Date</th><th>Diagnostic</th><th>Observation</th></tr></thead><tbody>{cons_rows or "<tr><td colspan=3 class='text-center' style='color:var(--muted);padding:20px;'>Aucune consultation</td></tr>"}</tbody></table></div></div></div>
</div>"""
    return page(f"Dossier - {pat.prenom} {pat.nom}", session["role"], session["user"], body)

@app.route("/m-nouvelle-consultation", methods=["GET", "POST"])
@login_required
@role_required("medecin")
def m_nouvelle_consultation():
    """Point 1 : le medecin enregistre les actes medicaux, JAMAIS la facturation (qui revient au receptionniste)."""
    med = get_med(session["user"])
    pid = request.args.get("pid", type=int) or (int(request.form.get("pid")) if request.form.get("pid") else None)
    if request.method == "POST":
        d = request.form
        nc = Consultation(id_patient=pid, matricule=med.matricule, observation=d.get("observation", ""),
                          diagnostic=d.get("diagnostic", ""), type=d.get("type", "Presentiel"))
        db.session.add(nc); db.session.flush()

        ids_meds = request.form.getlist("medicament")
        if ids_meds:
            verif = verifier_interactions_ordonnance(pid, [int(m) for m in ids_meds])
            if verif["bloquant"]:
                db.session.rollback()
                alertes_txt = "; ".join(f"{a['description']}" for a in verif["alertes"])
                flash(f"Ordonnance BLOQUEE : risque eleve detecte ({alertes_txt}). Consultation enregistree sans ordonnance.", "danger")
                db.session.add(nc); db.session.commit()
                return redirect(url_for("m_dossier", pid=pid))
            no = Ordonnance(id_patient=pid, matricule=med.matricule, id_consultation=nc.id)
            db.session.add(no); db.session.flush()
            posologies = request.form.getlist("posologie")
            for i, med_id in enumerate(ids_meds):
                lo = LigneOrdonnance(id_ordonnance=no.id, id_medicament=int(med_id),
                                     posologie=posologies[i] if i < len(posologies) else "")
                db.session.add(lo)
            add_notif(pid, "Ordonnance", "Nouvelle ordonnance", f"Ordonnance prescrite par {mname(med.matricule)}.", expediteur=session["user"])

        add_hist(f"Consultation enregistree pour {pname(pid)}", "Consultation", session["user"], id_patient=pid, matricule=med.matricule)
        db.session.commit()
        flash("Consultation enregistree. La facturation sera realisee par le receptionniste (point 1).", "success")
        return redirect(url_for("m_dossier", pid=pid))

    pat = Patient.query.get(pid)
    medicaments = Medicament.query.all()
    meds_options = "".join(f"""<div class="col-12 mb-2"><div class="row g-2 align-items-center">
      <div class="col-6"><div class="form-check"><input type="checkbox" name="medicament" value="{m.id}" class="form-check-input"><label class="form-check-label">{m.libelle}</label></div></div>
      <div class="col-6"><input type="text" name="posologie" class="form-control form-control-sm" placeholder="Posologie"></div>
    </div></div>""" for m in medicaments)
    body = f"""<div class="card"><div class="card-hdr"><div class="title"><i class="fas fa-stethoscope"></i>Nouvelle consultation — {pat.prenom} {pat.nom}</div></div>
<div class="card-body">
<form method="POST"><input type="hidden" name="pid" value="{pid}">
  <div class="row g-3">
    <div class="col-12"><label class="form-label">Type</label><select name="type" class="form-select"><option>Presentiel</option><option>Teleconsultation</option></select></div>
    <div class="col-12"><label class="form-label">Observation</label><textarea name="observation" class="form-control" rows="3"></textarea></div>
    <div class="col-12"><label class="form-label">Diagnostic</label><textarea name="diagnostic" class="form-control" rows="2"></textarea></div>
    <div class="col-12"><label class="form-label">Ordonnance (optionnel)</label><div class="row">{meds_options}</div></div>
    <div class="col-12"><button type="submit" class="btn btn-g w-100" style="justify-content:center;"><i class="fas fa-save"></i>Enregistrer la consultation</button></div>
  </div>
</form>
<div class="al al-i mt-3" style="font-size:.78rem;"><i class="fas fa-info-circle"></i>Vous enregistrez les actes medicaux. La facturation sera realisee separement par le receptionniste, selon le tarif fixe du service (point 1).</div>
</div></div>"""
    return page("Nouvelle Consultation", "medecin", session["user"], body)

@app.route("/m-consultations")
@login_required
@role_required("medecin")
def m_consultations():
    med = get_med(session["user"])
    consultations = Consultation.query.filter_by(matricule=med.matricule).order_by(Consultation.date.desc()).all()
    rows = "".join(f"<tr><td>{c.date}</td><td>{pname(c.id_patient)}</td><td>{c.diagnostic or '-'}</td></tr>" for c in consultations)
    body = f"""<div class="card"><div class="card-hdr"><div class="title"><i class="fas fa-stethoscope"></i>Mes Consultations ({len(consultations)})</div></div>
<div style="overflow-x:auto;"><table class="table"><thead><tr><th>Date</th><th>Patient</th><th>Diagnostic</th></tr></thead><tbody>{rows or "<tr><td colspan=3 class='text-center' style='color:var(--muted);padding:20px;'>Aucune</td></tr>"}</tbody></table></div></div>"""
    return page("Mes Consultations", "medecin", session["user"], body)

@app.route("/m-urgences", methods=["GET", "POST"])
@login_required
@role_required("medecin")
def m_urgences():
    """Point 11 : le medecin voit immediatement ses urgences affectees, avant les consultations ordinaires."""
    med = get_med(session["user"])
    if request.method == "POST":
        d = request.form
        urg = Urgence.query.get(int(d["id_urgence"]))
        action = d.get("action")
        if action == "demarrer":
            urg.statut = "En cours de prise en charge"
        elif action == "terminer":
            d2 = request.form
            urg.diagnostic = d2.get("diagnostic", "")
            urg.traitement_effectue = d2.get("traitement", "")
            urg.compte_rendu = d2.get("compte_rendu", "")
            urg.statut = "Terminee"
            # Integration au dossier medical (point 11)
            nc = Consultation(id_patient=urg.id_patient, matricule=med.matricule,
                              observation=urg.compte_rendu, diagnostic=urg.diagnostic,
                              type="Presentiel", id_urgence=urg.id)
            db.session.add(nc)
            add_hist(f"Urgence {urg.num_urgence} terminee - integree au dossier de {pname(urg.id_patient)}", "Urgence", session["user"], id_patient=urg.id_patient, matricule=med.matricule)
        db.session.commit()
        flash("Urgence mise a jour.", "success")
        return redirect(url_for("m_urgences"))

    ordre_priorite = db.case((Urgence.priorite == "Critique", 0), (Urgence.priorite == "Elevee", 1),
                              (Urgence.priorite == "Moyenne", 2), else_=3)
    mes_urgences = Urgence.query.filter_by(matricule=med.matricule).filter(Urgence.statut != "Terminee").order_by(ordre_priorite, Urgence.id.desc()).all()

    cards = ""
    for u in mes_urgences:
        pr_color = {"Critique": "err", "Elevee": "att", "Moyenne": "inf", "Faible": "grey"}.get(u.priorite, "grey")
        if u.statut == "En attente":
            action_btn = f"""<form method="POST"><input type="hidden" name="action" value="demarrer"><input type="hidden" name="id_urgence" value="{u.id}">
              <button type="submit" class="btn btn-sm btn-g"><i class="fas fa-play"></i> Demarrer la prise en charge</button></form>"""
        else:
            action_btn = f"""<button class="btn btn-sm btn-g" onclick="document.getElementById('term{u.id}').classList.toggle('d-none')"><i class="fas fa-check"></i> Terminer</button>
            <div id="term{u.id}" class="d-none mt-2"><form method="POST"><input type="hidden" name="action" value="terminer"><input type="hidden" name="id_urgence" value="{u.id}">
              <textarea name="diagnostic" class="form-control form-control-sm mb-1" placeholder="Diagnostic" rows="2"></textarea>
              <textarea name="traitement" class="form-control form-control-sm mb-1" placeholder="Traitement effectue" rows="2"></textarea>
              <textarea name="compte_rendu" class="form-control form-control-sm mb-1" placeholder="Compte-rendu medical" rows="2"></textarea>
              <button type="submit" class="btn btn-sm btn-g w-100"><i class="fas fa-save"></i>Cloturer et integrer au dossier</button></form></div>"""
        cards += f"""<div class="card mb-2"><div class="card-body">
          <div style="display:flex;justify-content:space-between;align-items:center;">
            <div><strong>{u.num_urgence}</strong> — {pname(u.id_patient)} <span class="bk {pr_color}">{u.priorite}</span></div>
            <span class="bk {'att' if u.statut=='En attente' else 'inf'}">{u.statut}</span>
          </div>
          <p style="margin:6px 0;font-size:.85rem;color:var(--muted);">{u.motif}</p>
          {action_btn}
        </div></div>"""
    body = f"""<div class="al al-w" style="margin-bottom:14px;"><i class="fas fa-ambulance"></i>Les urgences sont prioritaires sur vos consultations ordinaires.</div>
{cards or '<div class="card"><div class="card-body text-center" style="color:var(--muted);padding:30px;">Aucune urgence affectee actuellement</div></div>'}"""
    return page("Mes Urgences", "medecin", session["user"], body)

@app.route("/m-teleconsult", methods=["GET", "POST"])
@login_required
@role_required("medecin")
def m_teleconsult():
    """
    Point 6 : statuts Planifiee / En_cours / Terminee geres UNIQUEMENT par le medecin.
    Point 7 : le medecin cree le lien, le meme lien sert au medecin et au patient,
              et le patient ne peut rejoindre que lorsque le medecin a active/demarre.
    """
    med = get_med(session["user"])
    if request.method == "POST":
        d = request.form
        action = d.get("action", "creer_lien")
        if action == "creer_lien":
            rdv_id = int(d["rdv"]); lien = d["lien"]
            rdv = Rdv.query.filter_by(id=rdv_id, matricule=med.matricule).first()
            if rdv and lien:
                existing = Teleconsultation.query.filter_by(id_rdv=rdv_id).first()
                if existing:
                    existing.lien = lien; existing.lien_envoye = True
                else:
                    nt = Teleconsultation(id_patient=rdv.id_patient, matricule=med.matricule, id_rdv=rdv_id,
                                          date_debut=f"{rdv.date} {rdv.heure}", statut="Planifiee",
                                          lien=lien, lien_envoye=True, lien_active=False)
                    db.session.add(nt)
                rdv.lien_teleconsult = lien
                # Point 7 : le patient recoit automatiquement une notification avec le LIEN dedans
                add_notif(rdv.id_patient, "Lien teleconsultation", f"Lien du {rdv.date}",
                          f"Votre teleconsultation du {rdv.date} a {rdv.heure} avec {mname(med.matricule)} est planifiee. "
                          f"Lien (actif au moment de la consultation) : {lien}", expediteur=session["user"])
                flash("Lien cree et patient notifie. Le patient pourra rejoindre lorsque vous demarrerez la session.", "success")
            else:
                flash("RDV ou lien invalide.", "danger")
        elif action == "demarrer":
            # Point 6 : statut -> En_cours. Point 7 : active le lien pour le patient.
            t = Teleconsultation.query.get(int(d["id_tele"]))
            if t and t.matricule == med.matricule:
                t.statut = "En_cours"
                t.lien_active = True
                t.date_debut_reelle = datetime.now().strftime("%Y-%m-%d %H:%M")
                add_notif(t.id_patient, "Teleconsultation demarree", "Votre medecin vous attend",
                          f"La teleconsultation a demarre. Vous pouvez rejoindre maintenant : {t.lien}", expediteur=session["user"])
                flash("Teleconsultation demarree. Le patient peut desormais rejoindre.", "success")
        elif action == "terminer":
            t = Teleconsultation.query.get(int(d["id_tele"]))
            if t and t.matricule == med.matricule:
                t.statut = "Terminee"
                t.lien_active = False
                t.date_fin_reelle = datetime.now().strftime("%Y-%m-%d %H:%M")
                flash("Teleconsultation terminee.", "success")
        db.session.commit()
        return redirect(url_for("m_teleconsult"))

    teles = Teleconsultation.query.filter_by(matricule=med.matricule).all()
    rdv_sans_lien = Rdv.query.filter_by(matricule=med.matricule, type="Teleconsultation", statut="Confirme").filter(
        ~Rdv.id.in_(db.session.query(Teleconsultation.id_rdv).filter(Teleconsultation.id_rdv.isnot(None)))).all()
    opts_r = "".join(f'<option value="{r.id}">{r.date} {r.heure} — {pname(r.id_patient)}</option>' for r in rdv_sans_lien)

    statut_badges = {"Planifiee": "att", "En_cours": "ok", "Terminee": "grey"}
    rows = ""
    for t in teles:
        badge = statut_badges.get(t.statut, "grey")
        actions = ""
        if t.statut == "Planifiee":
            actions = f"""<form method="POST" style="display:inline;"><input type="hidden" name="action" value="demarrer"><input type="hidden" name="id_tele" value="{t.id}">
              <button type="submit" class="btn btn-sm btn-g"><i class="fas fa-play"></i> Demarrer</button></form>"""
        elif t.statut == "En_cours":
            actions = f"""<a href="{t.lien}" target="_blank" class="btn btn-sm btn-b"><i class="fas fa-video"></i> Rejoindre</a>
              <form method="POST" style="display:inline;"><input type="hidden" name="action" value="terminer"><input type="hidden" name="id_tele" value="{t.id}">
              <button type="submit" class="btn btn-sm btn-outline-g"><i class="fas fa-stop"></i> Terminer</button></form>"""
        rows += f"""<tr><td>{t.date_debut}</td><td>{pname(t.id_patient)}</td><td><span class="bk {badge}">{t.statut}</span></td><td>{actions}</td></tr>"""

    form_html = ""
    if rdv_sans_lien:
        form_html = f"""<div class="card mb-3"><div class="card-hdr"><div class="title"><i class="fas fa-link"></i>Creer un lien de visioconference</div></div><div class="card-body">
  <form method="POST"><input type="hidden" name="action" value="creer_lien"><div class="row g-2">
    <div class="col-md-6"><label class="form-label">RDV teleconsultation *</label><select name="rdv" class="form-select" required><option value="">-- Choisir --</option>{opts_r}</select></div>
    <div class="col-md-6"><label class="form-label">Lien Meet/Zoom *</label><input type="url" name="lien" class="form-control" placeholder="https://meet.google.com/..." required></div>
    <div class="col-12"><button type="submit" class="btn btn-g"><i class="fas fa-video"></i>Creer le lien et notifier le patient</button></div>
  </div></form>
</div></div>"""
    body = f"""{form_html}<div class="card"><div class="card-hdr"><div class="title"><i class="fas fa-video"></i>Mes Teleconsultations</div></div>
<div class="al al-i" style="margin:12px 18px 0;"><i class="fas fa-info-circle"></i>Le patient ne peut rejoindre que lorsque vous demarrez la session (point 7). Vous seul gerez les statuts Planifiee / En cours / Terminee (point 6).</div>
<div style="overflow-x:auto;"><table class="table"><thead><tr><th>Date</th><th>Patient</th><th>Statut</th><th>Actions</th></tr></thead><tbody>{rows or "<tr><td colspan=4 class='text-center' style='color:var(--muted);padding:20px;'>Aucune teleconsultation</td></tr>"}</tbody></table></div></div>"""
    return page("Mes Teleconsultations", "medecin", session["user"], body)

@app.route("/m-notifs", methods=["GET", "POST"])
@login_required
@role_required("medecin")
def m_notifs():
    if request.method == "POST":
        d = request.form
        add_notif(int(d["id_patient"]), d["type"], d["objet"], d["contenu"], expediteur=session["user"])
        db.session.commit()
        flash("Message envoye.", "success")
        return redirect(url_for("m_notifs"))
    notifs = get_notifs_user(session["user"], "medecin")
    rows = "".join(f"<tr><td><small>{n.date}</small></td><td>{n.expediteur or '-'}</td><td>{n.objet}</td></tr>" for n in notifs)
    med = get_med(session["user"])
    ids_patients = db.session.query(Rdv.id_patient).filter_by(matricule=med.matricule).distinct().all()
    opts_p = "".join(f'<option value="{p.id}">{p.prenom} {p.nom}</option>' for p in Patient.query.filter(Patient.id.in_([i[0] for i in ids_patients])).all())
    body = f"""<div class="row g-3">
  <div class="col-lg-8"><div class="card"><div class="card-hdr"><div class="title"><i class="fas fa-inbox"></i>Messages ({len(notifs)})</div></div>
  <div style="overflow-x:auto;"><table class="table"><thead><tr><th>Date</th><th>De</th><th>Objet</th></tr></thead><tbody>{rows or "<tr><td colspan=3 class='text-center' style='color:var(--muted);padding:20px;'>Aucun</td></tr>"}</tbody></table></div></div></div>
  <div class="col-lg-4"><div class="card"><div class="card-hdr"><div class="title">Nouveau message</div></div><div class="card-body">
    <form method="POST"><div class="row g-2">
      <div class="col-12"><label class="form-label">Patient *</label><select name="id_patient" class="form-select" required>{opts_p}</select></div>
      <div class="col-12"><label class="form-label">Type</label><input type="text" name="type" class="form-control" value="Information"></div>
      <div class="col-12"><label class="form-label">Objet *</label><input type="text" name="objet" class="form-control" required></div>
      <div class="col-12"><label class="form-label">Message *</label><textarea name="contenu" class="form-control" rows="3" required></textarea></div>
      <div class="col-12"><button type="submit" class="btn btn-g w-100" style="justify-content:center;"><i class="fas fa-paper-plane"></i>Envoyer</button></div>
    </div></form>
  </div></div></div>
</div>"""
    return page("Messagerie", "medecin", session["user"], body)

# =================================================================
# PHARMACIEN
# =================================================================

@app.route("/ph-medicaments", methods=["GET", "POST"])
@login_required
@role_required("pharmacien")
def ph_medicaments():
    if request.method == "POST":
        action = request.form.get("action", "creer")
        d = request.form
        if action == "creer":
            nm = Medicament(libelle=d["libelle"], type=d.get("type", ""), dosage=d.get("dosage", ""),
                            prix=int(d.get("prix", 0)), contre_indication=d.get("contre_indication", ""))
            db.session.add(nm); db.session.flush()
            ns = Stock(id_medicament=nm.id, quantite=int(d.get("quantite", 0)), seuil_alerte=int(d.get("seuil", 20)))
            ns.statut = "Normal" if ns.quantite > ns.seuil_alerte else "Faible" if ns.quantite > 0 else "Epuise"
            db.session.add(ns); db.session.commit()
            flash(f"Medicament '{nm.libelle}' ajoute.", "success")
        elif action == "restock":
            sid = int(d["id_stock"]); qte = int(d["quantite_ajout"])
            s = Stock.query.get(sid)
            s.quantite += qte
            s.statut = "Normal" if s.quantite > s.seuil_alerte else "Faible" if s.quantite > 0 else "Epuise"
            db.session.commit()
            flash(f"Stock mis a jour (+{qte}).", "success")
        return redirect(url_for("ph_medicaments"))
    medicaments = Medicament.query.all()
    rows = "".join(f"""<tr><td>{m.libelle}</td><td>{m.dosage or '-'}</td><td>{m.prix:,} FCFA</td>
      <td>{m.stock.quantite if m.stock else 0}</td>
      <td><span class="bk {'ok' if m.stock and m.stock.statut=='Normal' else 'att' if m.stock and m.stock.statut=='Faible' else 'err'}">{m.stock.statut if m.stock else 'N/A'}</span></td>
      <td><form method="POST" style="display:flex;gap:4px;"><input type="hidden" name="action" value="restock"><input type="hidden" name="id_stock" value="{m.stock.id if m.stock else ''}">
        <input type="number" name="quantite_ajout" class="form-control form-control-sm" style="width:80px;" placeholder="+Qte">
        <button type="submit" class="btn btn-sm btn-g"><i class="fas fa-plus"></i></button></form></td></tr>""" for m in medicaments)
    body = f"""<div class="row g-3">
  <div class="col-lg-8"><div class="card"><div class="card-hdr"><div class="title"><i class="fas fa-pills"></i>Medicaments & Stock ({len(medicaments)})</div>
    <button class="btn btn-sm btn-g" onclick="document.getElementById('fm').classList.toggle('d-none')"><i class="fas fa-plus"></i>Nouveau</button>
  </div><div style="overflow-x:auto;"><table class="table"><thead><tr><th>Libelle</th><th>Dosage</th><th>Prix</th><th>Stock</th><th>Statut</th><th>Reappro</th></tr></thead><tbody>{rows}</tbody></table></div></div></div>
  <div class="col-lg-4"><div id="fm" class="card"><div class="card-hdr"><div class="title">Nouveau medicament</div></div><div class="card-body">
    <form method="POST"><input type="hidden" name="action" value="creer"><div class="row g-2">
      <div class="col-12"><label class="form-label">Libelle *</label><input type="text" name="libelle" class="form-control" required></div>
      <div class="col-12"><label class="form-label">Type</label><input type="text" name="type" class="form-control"></div>
      <div class="col-12"><label class="form-label">Dosage</label><input type="text" name="dosage" class="form-control"></div>
      <div class="col-6"><label class="form-label">Prix</label><input type="number" name="prix" class="form-control"></div>
      <div class="col-6"><label class="form-label">Quantite initiale</label><input type="number" name="quantite" class="form-control"></div>
      <div class="col-12"><label class="form-label">Seuil alerte</label><input type="number" name="seuil" class="form-control" value="20"></div>
      <div class="col-12"><label class="form-label">Contre-indication</label><textarea name="contre_indication" class="form-control" rows="2"></textarea></div>
      <div class="col-12"><button type="submit" class="btn btn-g w-100" style="justify-content:center;"><i class="fas fa-save"></i>Ajouter</button></div>
    </div></form>
  </div></div></div>
</div>"""
    return page("Medicaments & Stock", "pharmacien", session["user"], body)

@app.route("/ph-ventes", methods=["GET", "POST"])
@login_required
@role_required("pharmacien")
def ph_ventes():
    if request.method == "POST":
        d = request.form
        med = Medicament.query.get(int(d["medicament"]))
        qte = int(d["quantite"])
        if med.stock.quantite < qte:
            flash("Stock insuffisant.", "danger")
            return redirect(url_for("ph_ventes"))
        med.stock.quantite -= qte
        med.stock.statut = "Normal" if med.stock.quantite > med.stock.seuil_alerte else "Faible" if med.stock.quantite > 0 else "Epuise"
        nv = VentePharmacie(id_medicament=med.id, quantite=qte, prix_unitaire=med.prix, montant_total=med.prix * qte,
                            vendeur=session["user"], nom_acheteur=d.get("acheteur", ""))
        db.session.add(nv); db.session.commit()
        flash(f"Vente enregistree : {qte} x {med.libelle} = {med.prix*qte:,} FCFA.", "success")
        return redirect(url_for("ph_ventes"))
    opts_m = "".join(f'<option value="{m.id}">{m.libelle} ({m.stock.quantite if m.stock else 0} dispo)</option>' for m in Medicament.query.all())
    body = f"""<div class="card"><div class="card-hdr"><div class="title"><i class="fas fa-shopping-cart"></i>Vente de medicaments</div></div><div class="card-body">
<form method="POST"><div class="row g-2">
  <div class="col-12"><label class="form-label">Medicament *</label><select name="medicament" class="form-select" required>{opts_m}</select></div>
  <div class="col-12"><label class="form-label">Quantite *</label><input type="number" name="quantite" class="form-control" required min="1"></div>
  <div class="col-12"><label class="form-label">Acheteur</label><input type="text" name="acheteur" class="form-control"></div>
  <div class="col-12"><button type="submit" class="btn btn-g w-100" style="justify-content:center;"><i class="fas fa-save"></i>Valider la vente</button></div>
</div></form></div></div>"""
    return page("Vente medicaments", "pharmacien", session["user"], body)

@app.route("/ph-historique-ventes")
@login_required
@role_required("pharmacien")
def ph_historique_ventes():
    ventes = VentePharmacie.query.order_by(VentePharmacie.id.desc()).limit(50).all()
    rows = "".join(f"<tr><td>{v.date}</td><td>{v.medicament.libelle}</td><td>{v.quantite}</td><td>{v.montant_total:,} FCFA</td></tr>" for v in ventes)
    body = f"""<div class="card"><div class="card-hdr"><div class="title"><i class="fas fa-receipt"></i>Historique ventes ({len(ventes)})</div></div>
<div style="overflow-x:auto;"><table class="table"><thead><tr><th>Date</th><th>Medicament</th><th>Quantite</th><th>Montant</th></tr></thead><tbody>{rows}</tbody></table></div></div>"""
    return page("Historique ventes", "pharmacien", session["user"], body)

@app.route("/ph-alertes")
@login_required
@role_required("pharmacien")
def ph_alertes():
    alertes = Stock.query.filter(Stock.statut.in_(["Faible", "Epuise"])).all()
    rows = "".join(f"<tr><td>{s.medicament.libelle}</td><td>{s.quantite}</td><td>{s.seuil_alerte}</td><td><span class='bk {'err' if s.statut=='Epuise' else 'att'}'>{s.statut}</span></td></tr>" for s in alertes)
    body = f"""<div class="card"><div class="card-hdr"><div class="title"><i class="fas fa-exclamation-triangle"></i>Alertes Stock ({len(alertes)})</div></div>
<div style="overflow-x:auto;"><table class="table"><thead><tr><th>Medicament</th><th>Stock</th><th>Seuil</th><th>Statut</th></tr></thead><tbody>{rows or "<tr><td colspan=4 class='text-center' style='color:var(--muted);padding:20px;'>Aucune alerte</td></tr>"}</tbody></table></div></div>"""
    return page("Alertes Stock", "pharmacien", session["user"], body)

@app.route("/ph-ordonnances")
@login_required
@role_required("pharmacien")
def ph_ordonnances():
    ordonnances = Ordonnance.query.order_by(Ordonnance.id.desc()).limit(30).all()
    rows = "".join(f"<tr><td>{o.date}</td><td>{pname(o.id_patient)}</td><td>{mname(o.matricule)}</td><td>{len(o.lignes)} ligne(s)</td></tr>" for o in ordonnances)
    body = f"""<div class="card"><div class="card-hdr"><div class="title"><i class="fas fa-prescription"></i>Ordonnances ({len(ordonnances)})</div></div>
<div style="overflow-x:auto;"><table class="table"><thead><tr><th>Date</th><th>Patient</th><th>Medecin</th><th>Lignes</th></tr></thead><tbody>{rows}</tbody></table></div></div>"""
    return page("Ordonnances", "pharmacien", session["user"], body)

@app.route("/ph-notifs")
@login_required
@role_required("pharmacien")
def ph_notifs():
    notifs = get_notifs_user(session["user"], "pharmacien")
    rows = "".join(f"<tr><td><small>{n.date}</small></td><td>{n.objet}</td></tr>" for n in notifs)
    body = f"""<div class="card"><div class="card-hdr"><div class="title"><i class="fas fa-bell"></i>Notifications ({len(notifs)})</div></div>
<div style="overflow-x:auto;"><table class="table"><thead><tr><th>Date</th><th>Objet</th></tr></thead><tbody>{rows or "<tr><td colspan=2 class='text-center' style='color:var(--muted);padding:20px;'>Aucune</td></tr>"}</tbody></table></div></div>"""
    return page("Notifications", "pharmacien", session["user"], body)

# =================================================================
# PATIENT
# =================================================================

@app.route("/p-dossier")
@login_required
@role_required("patient")
def p_dossier():
    pat = get_pat(session["user"])
    conss = Consultation.query.filter_by(id_patient=pat.id).order_by(Consultation.date.desc()).all()
    allergies = AllergiePatient.query.filter_by(id_patient=pat.id).all()
    gs = pat.groupe_sanguin or "Non connu"; gc = "att" if gs == "Non connu" else "ok"
    infos = f"""<div style="display:flex;justify-content:space-between;padding:4px 0;border-bottom:1px solid var(--gl);"><span style="color:var(--muted);">Telephone</span><span>{pat.telephone or '-'}</span></div>
      <div style="display:flex;justify-content:space-between;padding:4px 0;"><span style="color:var(--muted);">Groupe sanguin</span><span class="bk {gc}">{gs}</span></div>"""
    if allergies:
        allergies_html = "".join(_allergie_badge(a) for a in allergies)
    else:
        allergies_html = '<span style="color:var(--muted);font-size:.8rem;">Aucune allergie connue</span>'
    body = f"""<div class="row g-3">
  <div class="col-md-4"><div class="card"><div class="card-body p-4">
    <h5><i class="fas fa-user-circle"></i> {pat.prenom} {pat.nom}</h5>
    <div style="margin-top:12px;text-align:left;">
      <span class="bk inf">{pat.assurance or 'Aucune'}</span>
    </div>
    {infos}
    <div style="margin-top:12px;text-align:left;">
      <div style="font-size:.8rem;color:var(--muted);font-weight:600;margin-bottom:4px;"><i class="fas fa-allergies"></i> Allergies</div>
      {allergies_html}
    </div>
  </div></div></div>
  <div class="col-md-8"><div class="card"><div class="card-hdr"><div class="title">Mes consultations ({len(conss)})</div></div>
  <div style="overflow-x:auto;"><table class="table"><thead><tr><th>Date</th><th>Diagnostic</th></tr></thead><tbody>{"".join(f"<tr><td>{c.date}</td><td>{c.diagnostic or '-'}</td></tr>" for c in conss) or "<tr><td colspan=2 class='text-center' style='color:var(--muted);padding:20px;'>Aucune</td></tr>"}</tbody></table></div></div></div>
</div>"""
    return page("Mon Dossier", "patient", session["user"], body)

@app.route("/p-documents")
@login_required
@role_required("patient")
def p_documents():
    pat = get_pat(session["user"])
    docs = DocumentPatient.query.filter_by(id_patient=pat.id).all()
    rows = "".join(f"<tr><td>{d.type_document}</td><td>{d.nom_fichier}</td><td>{d.date_creation}</td></tr>" for d in docs)
    body = f"""<div class="card"><div class="card-hdr"><div class="title"><i class="fas fa-file-pdf"></i>Mes Documents ({len(docs)})</div></div>
<div style="overflow-x:auto;"><table class="table"><thead><tr><th>Type</th><th>Fichier</th><th>Date</th></tr></thead><tbody>{rows or "<tr><td colspan=3 class='text-center' style='color:var(--muted);padding:20px;'>Aucun document</td></tr>"}</tbody></table></div></div>"""
    return page("Mes Documents", "patient", session["user"], body)

@app.route("/p-rdvs", methods=["GET", "POST"])
@login_required
@role_required("patient")
def p_rdvs():
    pat = get_pat(session["user"])
    if request.method == "POST":
        d = request.form
        nd = DemandeRdv(id_patient=pat.id, type=d.get("type", "Presentiel"), motif=d.get("motif", ""),
                        id_service=int(d["service"]) if d.get("service") else None)
        db.session.add(nd); db.session.commit()
        flash("Demande de RDV envoyee. Le receptionniste vous contactera.", "success")
        return redirect(url_for("p_rdvs"))
    rdvs = Rdv.query.filter_by(id_patient=pat.id).filter(Rdv.statut != "Annule").order_by(Rdv.date.desc()).all()
    rows = "".join(f"<tr><td>{r.date} {r.heure}</td><td>{mname(r.matricule)}</td><td>{r.type}</td><td><span class='bk {'ok' if r.statut=='Confirme' else 'att'}'>{r.statut}</span></td></tr>" for r in rdvs)
    opts_s = "".join(f'<option value="{s.id}">{s.libelle}</option>' for s in Service.query.all())
    body = f"""<div class="row g-3">
  <div class="col-lg-8"><div class="card"><div class="card-hdr"><div class="title"><i class="fas fa-calendar-check"></i>Mes RDV ({len(rdvs)})</div></div>
  <div style="overflow-x:auto;"><table class="table"><thead><tr><th>Date</th><th>Medecin</th><th>Type</th><th>Statut</th></tr></thead><tbody>{rows or "<tr><td colspan=4 class='text-center' style='color:var(--muted);padding:20px;'>Aucun</td></tr>"}</tbody></table></div></div></div>
  <div class="col-lg-4"><div class="card"><div class="card-hdr"><div class="title">Demander un RDV</div></div><div class="card-body">
    <form method="POST"><div class="row g-2">
      <div class="col-12"><label class="form-label">Service</label><select name="service" class="form-select">{opts_s}</select></div>
      <div class="col-12"><label class="form-label">Type</label><select name="type" class="form-select"><option>Presentiel</option><option>Teleconsultation</option></select></div>
      <div class="col-12"><label class="form-label">Motif</label><textarea name="motif" class="form-control" rows="2"></textarea></div>
      <div class="col-12"><button type="submit" class="btn btn-g w-100" style="justify-content:center;"><i class="fas fa-paper-plane"></i>Envoyer la demande</button></div>
    </div></form>
  </div></div></div>
</div>"""
    return page("Mes RDV", "patient", session["user"], body)

@app.route("/p-consultations")
@login_required
@role_required("patient")
def p_consultations():
    pat = get_pat(session["user"])
    conss = Consultation.query.filter_by(id_patient=pat.id).order_by(Consultation.date.desc()).all()
    rows = "".join(f"<tr><td>{c.date}</td><td>{mname(c.matricule)}</td><td>{c.diagnostic or '-'}</td></tr>" for c in conss)
    body = f"""<div class="card"><div class="card-hdr"><div class="title"><i class="fas fa-stethoscope"></i>Mes Consultations ({len(conss)})</div></div>
<div style="overflow-x:auto;"><table class="table"><thead><tr><th>Date</th><th>Medecin</th><th>Diagnostic</th></tr></thead><tbody>{rows or "<tr><td colspan=3 class='text-center' style='color:var(--muted);padding:20px;'>Aucune</td></tr>"}</tbody></table></div></div>"""
    return page("Mes Consultations", "patient", session["user"], body)

@app.route("/p-teleconsult")
@login_required
@role_required("patient")
def p_teleconsult():
    """Point 7 : le patient voit le bouton Rejoindre UNIQUEMENT si lien_active est True."""
    pat = get_pat(session["user"])
    teles = Teleconsultation.query.filter_by(id_patient=pat.id).all()
    statut_badges = {"Planifiee": "att", "En_cours": "ok", "Terminee": "grey"}
    rows = ""
    for t in teles:
        badge = statut_badges.get(t.statut, "grey")
        if t.lien_active and t.statut == "En_cours":
            action = f'<a href="{t.lien}" target="_blank" class="btn btn-sm btn-b"><i class="fas fa-video"></i> Rejoindre maintenant</a>'
        elif t.statut == "Planifiee":
            action = '<span class="bk att">En attente que le medecin demarre</span>'
        else:
            action = '<span class="bk grey">Session terminee</span>'
        rows += f"<tr><td>{t.date_debut}</td><td>{mname(t.matricule)}</td><td><span class='bk {badge}'>{t.statut}</span></td><td>{action}</td></tr>"
    body = f"""<div class="card"><div class="card-hdr"><div class="title"><i class="fas fa-video"></i>Mes Teleconsultations</div></div>
<div class="al al-i" style="margin:12px 18px 0;"><i class="fas fa-info-circle"></i>Vous pourrez rejoindre uniquement lorsque votre medecin aura demarre la session.</div>
<div style="overflow-x:auto;"><table class="table"><thead><tr><th>Date</th><th>Medecin</th><th>Statut</th><th>Action</th></tr></thead><tbody>{rows or "<tr><td colspan=4 class='text-center' style='color:var(--muted);padding:20px;'>Aucune teleconsultation</td></tr>"}</tbody></table></div></div>"""
    return page("Mes Teleconsultations", "patient", session["user"], body)

@app.route("/p-resultats")
@login_required
@role_required("patient")
def p_resultats():
    pat = get_pat(session["user"])
    resultats = ResultatExamen.query.filter_by(id_patient=pat.id).all()
    rows = "".join(f"<tr><td>{r.type}</td><td>{r.date}</td><td>{r.commentaire or '-'}</td><td><span class='bk ok'>{r.statut}</span></td></tr>" for r in resultats)
    body = f"""<div class="card"><div class="card-hdr"><div class="title"><i class="fas fa-microscope"></i>Mes Resultats ({len(resultats)})</div></div>
<div style="overflow-x:auto;"><table class="table"><thead><tr><th>Type</th><th>Date</th><th>Commentaire</th><th>Statut</th></tr></thead><tbody>{rows or "<tr><td colspan=4 class='text-center' style='color:var(--muted);padding:20px;'>Aucun resultat</td></tr>"}</tbody></table></div></div>"""
    return page("Mes Resultats", "patient", session["user"], body)

@app.route("/p-factures")
@login_required
@role_required("patient")
def p_factures():
    pat = get_pat(session["user"])
    factures = Facture.query.filter_by(id_patient=pat.id).order_by(Facture.id.desc()).all()
    rows = "".join(f"""<tr><td>{f.num_facture}</td><td>{f.montant:,} FCFA</td><td>{f.reste_a_payer:,} FCFA</td>
      <td><span class="bk {'ok' if f.statut=='Payee' else 'att' if f.statut=='Partielle' else 'err'}">{f.statut}</span></td>
      <td><a href="/p-facture-pdf/{f.id}" class="btn btn-sm btn-outline-g" target="_blank"><i class="fas fa-download"></i></a></td></tr>""" for f in factures)
    body = f"""<div class="card"><div class="card-hdr"><div class="title"><i class="fas fa-file-invoice-dollar"></i>Mes Factures ({len(factures)})</div></div>
<div style="overflow-x:auto;"><table class="table"><thead><tr><th>N&deg;</th><th>Montant</th><th>Reste a payer</th><th>Statut</th><th>PDF</th></tr></thead><tbody>{rows or "<tr><td colspan=5 class='text-center' style='color:var(--muted);padding:20px;'>Aucune facture</td></tr>"}</tbody></table></div></div>"""
    return page("Mes Factures", "patient", session["user"], body)

@app.route("/p-facture-pdf/<int:fid>")
@login_required
@role_required("patient")
def p_facture_pdf(fid):
    pat = get_pat(session["user"])
    f = Facture.query.filter_by(id=fid, id_patient=pat.id).first()
    if not f:
        return "Facture non trouvee", 404
    lignes = [f"Patient      : {pat.prenom} {pat.nom}", "", f"FACTURE {f.num_facture}", "=" * 55,
              f"Date            : {f.date}", f"Montant total   : {f.montant:,} FCFA",
              f"Reste a payer   : {f.reste_a_payer:,} FCFA", f"Statut          : {f.statut}"]
    pdf_bytes = gen_pdf(f"FACTURE {f.num_facture}", lignes)
    return Response(pdf_bytes, mimetype="application/pdf", headers={"Content-Disposition": f"inline; filename=facture_{f.num_facture}.pdf"})

# =================================================================
# PATIENT : Paiements (point 9 + point 10 : Especes RETIRE cote patient, FreeMoney supprime partout)
# =================================================================

MODES_PAIEMENT_PATIENT = ["CarteBancaire", "Wave", "OrangeMoney"]  # Especes EXCLU ici (point 10)

@app.route("/p-paiements", methods=["GET", "POST"])
@login_required
@role_required("patient")
def p_paiements():
    pat = get_pat(session["user"])
    if request.method == "POST":
        d = request.form
        fid = int(d["facture"])
        facture = Facture.query.filter_by(id=fid, id_patient=pat.id).first()
        if not facture:
            flash("Facture invalide.", "danger")
            return redirect(url_for("p_paiements"))
        mode = d["mode"]
        if mode not in MODES_PAIEMENT_PATIENT:
            flash("Mode de paiement non autorise pour les patients.", "danger")
            return redirect(url_for("p_paiements"))
        montant = min(int(d["montant"]), facture.reste_a_payer)

        np = Paiement(montant=montant, mode=mode, id_facture=fid, id_patient=pat.id, statut="Valide")
        if mode == "CarteBancaire":
            np.cb_nom_titulaire = d.get("cb_nom", "")
            num = d.get("cb_numero", "").replace(" ", "")
            np.cb_numero_masque = f"**** **** **** {num[-4:]}" if len(num) >= 4 else "****"
            np.cb_date_expiration = d.get("cb_expiration", "")
        elif mode == "Wave":
            np.wave_numero = d.get("wave_numero", "")
        elif mode == "OrangeMoney":
            np.om_numero = d.get("om_numero", "")
        db.session.add(np)

        facture.montant_paye += montant
        facture.reste_a_payer = max(0, facture.montant - facture.montant_paye)
        facture.statut = "Payee" if facture.reste_a_payer == 0 else "Partielle"
        facture.mode_paiement = mode
        add_hist(f"Paiement en ligne de {montant:,} FCFA ({mode}) sur {facture.num_facture}", "Paiement", session["user"], id_patient=pat.id)
        db.session.commit()
        flash(f"Paiement de {montant:,} FCFA effectue via {mode}.", "success")
        return redirect(url_for("p_paiements"))

    factures_impayees = Facture.query.filter_by(id_patient=pat.id).filter(Facture.statut != "Payee").all()
    mes_paiements = Paiement.query.filter_by(id_patient=pat.id).order_by(Paiement.id.desc()).all()
    mode_icons = {"CarteBancaire": "credit-card", "Wave": "mobile-alt", "OrangeMoney": "mobile-alt"}
    rows = "".join(f"<tr><td>{p.date}</td><td>{p.montant:,} FCFA</td><td><i class='fas fa-{mode_icons.get(p.mode,'wallet')}'></i> {p.mode}</td></tr>" for p in mes_paiements)
    opts_f = "".join(f'<option value="{f.id}">{f.num_facture} — {f.reste_a_payer:,} FCFA restant</option>' for f in factures_impayees)
    if factures_impayees:
        form_paiement = f"""<form method="POST"><div class="row g-2">
          <div class="col-12"><label class="form-label">Facture *</label><select name="facture" class="form-select" required>{opts_f}</select></div>
          <div class="col-12"><label class="form-label">Montant *</label><input type="number" name="montant" class="form-control" required></div>
          <div class="col-12"><label class="form-label">Mode de paiement *</label>
            <select name="mode" class="form-select" required onchange="patientModeChange(this)">
              <option value="">-- Choisir --</option>
              <option value="CarteBancaire">Carte bancaire</option>
              <option value="Wave">Wave</option>
              <option value="OrangeMoney">Orange Money</option>
            </select>
          </div>
          <div class="col-12 mode-fields" id="fields-CarteBancaire" style="display:none;">
            <label class="form-label">Nom du titulaire</label><input type="text" name="cb_nom" class="form-control mb-2">
            <label class="form-label">Numero de carte</label><input type="text" name="cb_numero" class="form-control mb-2" maxlength="19" placeholder="1234 5678 9012 3456">
            <div class="row g-2"><div class="col-6"><label class="form-label">Expiration</label><input type="text" name="cb_expiration" class="form-control" placeholder="MM/AAAA"></div>
            <div class="col-6"><label class="form-label">CVV</label><input type="text" name="cb_cvv" class="form-control" maxlength="3"></div></div>
          </div>
          <div class="col-12 mode-fields" id="fields-Wave" style="display:none;">
            <label class="form-label">Numero Wave</label><input type="text" name="wave_numero" class="form-control">
          </div>
          <div class="col-12 mode-fields" id="fields-OrangeMoney" style="display:none;">
            <label class="form-label">Numero Orange Money</label><input type="text" name="om_numero" class="form-control">
          </div>
          <div class="col-12"><button type="submit" class="btn btn-g w-100" style="justify-content:center;"><i class="fas fa-lock"></i>Payer</button></div>
        </div></form>"""
    else:
        form_paiement = '<p style="color:var(--muted);text-align:center;padding:20px;">Aucune facture en attente de paiement</p>'

    extra_js = """<script>
function patientModeChange(sel){
  document.querySelectorAll('.mode-fields').forEach(function(e){ e.style.display = 'none'; });
  var f = document.getElementById('fields-' + sel.value);
  if (f) f.style.display = 'block';
}
</script>"""

    body = f"""<div class="row g-3">
  <div class="col-lg-7"><div class="card"><div class="card-hdr"><div class="title"><i class="fas fa-credit-card"></i>Mes Paiements</div></div>
  <div style="overflow-x:auto;"><table class="table"><thead><tr><th>Date</th><th>Montant</th><th>Mode</th></tr></thead><tbody>{rows or "<tr><td colspan=3 class='text-center' style='color:var(--muted);padding:20px;'>Aucun paiement</td></tr>"}</tbody></table></div></div></div>
  <div class="col-lg-5"><div class="card"><div class="card-hdr"><div class="title">Payer une facture</div></div><div class="card-body">
    {form_paiement}
    <div class="al al-i mt-2" style="font-size:.76rem;"><i class="fas fa-info-circle"></i>Le paiement en especes n'est pas disponible en ligne (point 10) — uniquement sur place auprès du receptionniste.</div>
  </div></div></div>
</div>"""
    return page("Mes Paiements", "patient", session["user"], body, extra_js=extra_js)

@app.route("/p-tickets", methods=["GET", "POST"])
@login_required
@role_required("patient")
def p_tickets():
    """Point 1 : meme cote patient, le prix du ticket est recupere automatiquement depuis le service."""
    pat = get_pat(session["user"])
    if request.method == "POST":
        d = request.form
        id_service = int(d["service"])
        service = Service.query.get(id_service)
        nt = Ticket(num_ticket=generer_num_ticket(), type_ticket=service.libelle, prix=service.tarif,
                    id_patient=pat.id, id_service=id_service, statut="Emis")
        db.session.add(nt); db.session.commit()
        flash(f"Ticket {nt.num_ticket} pour {service.libelle} : {service.tarif:,} FCFA.", "success")
        return redirect(url_for("p_tickets"))
    mes_tickets = Ticket.query.filter_by(id_patient=pat.id).order_by(Ticket.id.desc()).all()
    rows = "".join(f"<tr><td>{t.num_ticket}</td><td>{t.type_ticket}</td><td>{t.prix:,} FCFA</td><td><span class='bk inf'>{t.statut}</span></td></tr>" for t in mes_tickets)
    opts_s = "".join(f'<option value="{s.id}">{s.libelle} — {s.tarif:,} FCFA</option>' for s in Service.query.all())
    body = f"""<div class="row g-3">
  <div class="col-lg-7"><div class="card"><div class="card-hdr"><div class="title"><i class="fas fa-ticket-alt"></i>Mes Tickets ({len(mes_tickets)})</div></div>
  <div style="overflow-x:auto;"><table class="table"><thead><tr><th>N&deg;</th><th>Service</th><th>Prix</th><th>Statut</th></tr></thead><tbody>{rows or "<tr><td colspan=4 class='text-center' style='color:var(--muted);padding:20px;'>Aucun ticket</td></tr>"}</tbody></table></div></div></div>
  <div class="col-lg-5"><div class="card"><div class="card-hdr"><div class="title">Acheter un ticket</div></div><div class="card-body">
    <form method="POST"><div class="row g-2">
      <div class="col-12"><label class="form-label">Service (prix automatique) *</label><select name="service" class="form-select" required>{opts_s}</select></div>
      <div class="col-12"><button type="submit" class="btn btn-g w-100" style="justify-content:center;"><i class="fas fa-shopping-cart"></i>Acheter</button></div>
    </div></form>
  </div></div></div>
</div>"""
    return page("Acheter un ticket", "patient", session["user"], body)

@app.route("/p-notifs")
@login_required
@role_required("patient")
def p_notifs():
    pat = get_pat(session["user"])
    notifs = get_notifs_user(session["user"], "patient", pat.id)
    for n in notifs:
        n.lu = True
    db.session.commit()
    rows = "".join(f"<tr><td><small>{n.date}</small></td><td>{n.type}</td><td>{n.contenu[:80]}</td></tr>" for n in notifs)
    body = f"""<div class="card"><div class="card-hdr"><div class="title"><i class="fas fa-bell"></i>Notifications ({len(notifs)})</div></div>
<div style="overflow-x:auto;"><table class="table"><thead><tr><th>Date</th><th>Type</th><th>Message</th></tr></thead><tbody>{rows or "<tr><td colspan=3 class='text-center' style='color:var(--muted);padding:20px;'>Aucune notification</td></tr>"}</tbody></table></div></div>"""
    return page("Notifications", "patient", session["user"], body)

# =================================================================
# Initialisation automatique de la base au demarrage
# (necessaire car gunicorn importe ce module sans executer le bloc __main__,
# et le plan Free de Render n'offre pas d'acces Shell pour lancer seed.py manuellement)
# =================================================================
with app.app_context():
    db.create_all()
    if Centre.query.count() == 0:
        try:
            from seed import run_seed
            run_seed()
        except ImportError:
            pass  # seed.py n'a pas ete adapte pour l'import, ignore silencieusement

# =================================================================
# Point d'entree
# =================================================================
if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 5000)), debug=True)
