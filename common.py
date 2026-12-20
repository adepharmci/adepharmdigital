"""Préparation commune des tests : une application locale, un président connecté, des comptes de chaque rôle."""
import io
from datetime import date

from test_2fa import load_app

PRES, PW = "pres", "MotDePasse2026ok"
USER_PW = "Valeur2026Test"
TODAY = date.today().isoformat()
PDF = b"%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF"


class Env:
    def __init__(self, **env):
        self.m = load_app(**env)
        self.pres = self.login(PRES, PW)
        self.users = {}

    def login(self, name, pw):
        c = self.m.app.test_client()
        r = c.post("/api/login", json={"username": name, "password": pw})
        assert r.status_code == 200, (name, r.get_json())
        return c

    def user(self, name, role, pw=USER_PW):
        r = self.pres.post("/api/users", json={"username": name, "password": pw, "role": role})
        assert r.status_code == 201, (name, role, r.get_json())
        self.users[name] = self.login(name, pw)
        return self.users[name]

    def gov(self, **kw):
        r = self.pres.put("/api/gov/settings", json=kw)
        assert r.status_code == 200, r.get_json()
        return r.get_json()

    def finances(self, client=None):
        return {x["id"]: x for x in (client or self.pres).get("/api/data").get_json()["finances"]}

    def projet(self, nom="Projet test", budget=100000):
        r = self.pres.post("/api/c/projets", json={"nom": nom, "budget": budget, "statut": "En cours", "avancement": 0})
        assert r.status_code == 201, r.get_json()
        return r.get_json()["id"]

    def partner(self, nom="Société Alpha"):
        r = self.pres.post("/api/c/partenaires", json={"nom": nom, "type": "Entreprise", "statut": "Actif"})
        assert r.status_code == 201, r.get_json()
        return r.get_json()["id"]


def fin(montant, type_="Dépense", **kw):
    return {"date": TODAY, "type": type_, "categorie": "Divers", "montant": montant, "libelle": "Test", "mode": "Wave", "reference": "", "projet": "", **kw}


def upload(client, name, data, module, **extra):
    return client.post("/api/files", data={"module": module, "file": (io.BytesIO(data), name), **extra}, content_type="multipart/form-data")
