"""Page Reçus : plus de limite de 500, pagination, filtres et totaux calculés par le serveur sur TOUS les reçus."""
import unittest

from test_2fa import load_app

PRES, PW = "pres", "MotDePasse2026ok"


class Recus(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.m = load_app()
        cls.year = int(cls.m.current_exercice())
        cls.pres = cls.m.app.test_client()
        assert cls.pres.post("/api/login", json={"username": PRES, "password": PW}).status_code == 200
        for name, pw, role in (("caisse", "Fonds2026Secure", "tresorier"), ("simple", "Passif2026Secure", "lecteur")):
            assert cls.pres.post("/api/users", json={"username": name, "password": pw, "role": role}).status_code == 201
        cls.tre, cls.lec = cls.m.app.test_client(), cls.m.app.test_client()
        cls.tre.post("/api/login", json={"username": "caisse", "password": "Fonds2026Secure"})
        cls.lec.post("/api/login", json={"username": "simple", "password": "Passif2026Secure"})
        # 530 reçus : de quoi dépasser l'ancienne limite de 500
        cls.data = []
        for i in range(530):
            kind = ("cotisation", "adhesion", "autre")[i % 3]
            r = {"id": f"r{i}", "request_id": None, "kind": kind, "member_id": None, "payer": f"Payeur {i:03d}", "phone": "", "amount": 100 + (i % 5) * 50,
                 "mode": "Espèces", "period": str(cls.year), "label": f"Objet {i}", "pay_date": f"{cls.year}-03-{1 + i % 28:02d}",
                 "finance_id": f"f{i}", "due_after": 0, "notes": "", "ops": lambda n: []}
            if i == 3:
                r["payer"], r["label"] = "Taux 100% net", "Bonus_special"       # caractères spéciaux de la recherche
            if i == 4:
                r["pay_date"] = f"{cls.year - 1}-12-31"                         # année précédente : hors totaux de l'année
            cls.m.store.receipt_issue([r], "caisse", 1_700_000_000 + i)
            cls.data.append(r)
        # 5 reçus annulés dans l'année (les indices 10 à 14)
        with cls.m.store._tx() as c:
            c.execute(cls.m.store.Q("UPDATE receipts SET status='annule' WHERE id IN ('r10','r11','r12','r13','r14')"))

    def get(self, qs="", client=None):
        r = (client or self.tre).get("/api/receipts" + ("?" + qs if qs else ""))
        self.assertEqual(r.status_code, 200, r.get_json())
        return r.get_json()

    # -------------------------------------------------------------- le bogue d'origine
    def test_plus_de_500_recus_et_totaux_exacts(self):
        d = self.get()
        self.assertEqual(d["total"], 530)                      # avant : 500 au maximum
        self.assertEqual(d["counts"]["total"], 530)
        annules = {f"r{i}" for i in range(10, 15)}
        valid = [r for r in self.data if r["pay_date"].startswith(str(self.year)) and r["id"] not in annules]
        self.assertEqual(d["stats"]["emis"], len(valid))
        self.assertEqual(d["stats"]["encaisse"], sum(r["amount"] for r in valid))
        for k in ("adhesion", "cotisation", "autre"):
            self.assertEqual(d["stats"][k], sum(r["amount"] for r in valid if r["kind"] == k), k)
        self.assertEqual(d["counts"]["annule"], 5)
        self.assertEqual(d["stats"]["year"], str(self.year))
        self.assertGreater(len(valid), 500)                    # le scénario dépasse bien la limite d'origine

    def test_pagination_complete_sans_doublon_ni_oubli(self):
        seen, offset = [], 0
        while True:
            d = self.get(f"limit=200&offset={offset}")
            seen += [r["id"] for r in d["items"]]
            offset += 200
            if not d["items"] or len(seen) >= d["total"]:
                break
        self.assertEqual(len(seen), 530)
        self.assertEqual(len(set(seen)), 530)
        self.assertEqual(seen[0], "r529")                       # plus récent d'abord
        self.assertEqual(seen[-1], "r0")

    def test_taille_de_page_par_defaut_et_bornes(self):
        self.assertEqual(len(self.get()["items"]), 50)
        self.assertEqual(len(self.get("limit=1000")["items"]), 200)   # plafonné
        self.assertEqual(len(self.get("limit=0")["items"]), 1)        # au moins 1
        self.assertEqual(self.get("offset=-5")["offset"], 0)
        self.assertEqual(self.get("offset=100000")["items"], [])
        self.assertEqual(self.tre.get("/api/receipts?limit=abc").status_code, 400)

    # -------------------------------------------------------------- filtres côté serveur
    def test_filtres_nature_statut_dates(self):
        d = self.get("kind=autre&limit=200")
        self.assertTrue(d["items"] and all(r["kind"] == "autre" for r in d["items"]))
        self.assertEqual(d["total"], sum(r["kind"] == "autre" for r in self.data))
        self.assertEqual(d["counts"]["total"], 530)             # les pastilles restent globales, pas filtrées
        d = self.get("status=annule&limit=200")
        self.assertEqual({r["id"] for r in d["items"]}, {f"r{i}" for i in range(10, 15)})
        d = self.get(f"from={self.year}-03-05&to={self.year}-03-05&limit=200")
        self.assertTrue(d["items"] and all(r["pay_date"] == f"{self.year}-03-05" for r in d["items"]))  # bornes incluses
        self.assertEqual(self.get(f"to={self.year - 1}-12-31&limit=200")["total"], 1)

    def test_recherche_texte_insensible_a_la_casse(self):
        self.assertEqual({r["id"] for r in self.get("q=payeur%20007")["items"]}, {"r7"})
        self.assertEqual({r["id"] for r in self.get("q=PAYEUR%20008")["items"]}, {"r8"})      # majuscules dans la recherche
        self.assertEqual({r["id"] for r in self.get("q=OBJET%20529")["items"]}, {"r529"})    # dans l'objet du reçu
        number = self.get("q=payeur%20009")["items"][0]["number"]
        self.assertEqual([r["id"] for r in self.get("q=" + number.lower())["items"]], ["r9"])  # par numéro de reçu

    def test_recherche_avec_caracteres_speciaux(self):
        self.assertEqual([r["id"] for r in self.get("q=100%25")["items"]], ["r3"])    # « % » est un texte, pas un joker
        self.assertEqual([r["id"] for r in self.get("q=%25")["items"]], ["r3"])
        self.assertEqual([r["id"] for r in self.get("q=_special")["items"]], ["r3"])  # « _ » n'est pas « n'importe quel caractère »
        self.assertEqual(self.get("q=_")["total"], 1)
        self.assertEqual(self.get("q=%27%20OR%201%3D1%20--")["total"], 0)             # tentative d'injection : aucun résultat, pas d'erreur
        self.assertEqual(self.get("q=zzzzz")["items"], [])

    def test_filtres_combines(self):
        d = self.get("kind=cotisation&status=valide&q=payeur%200&limit=200")
        self.assertTrue(d["items"])
        self.assertTrue(all(r["kind"] == "cotisation" and r["status"] == "valide" and "payeur 0" in r["payer"].lower() for r in d["items"]))

    # -------------------------------------------------------------- validation et droits
    def test_parametres_invalides(self):
        for qs in ("kind=truc", "status=autre", "from=hier", "to=2026-13", "from=2026-1-1", "q=" + "a" * 101):
            self.assertEqual(self.tre.get("/api/receipts?" + qs).status_code, 400, qs)

    def test_droits(self):
        self.assertEqual(self.lec.get("/api/receipts").status_code, 403)
        self.assertEqual(self.get(client=self.pres)["total"], 530)   # le président supervise
        self.assertFalse(self.get(client=self.pres)["can_issue"])
        self.assertTrue(self.get()["can_issue"])

    def test_champs_conserves_pour_la_page(self):
        d = self.get()
        for k in ("fees", "org", "exercice", "can_issue", "items"):
            self.assertIn(k, d)
        for k in ("number", "payer", "label", "amount", "status", "kind", "pay_date", "id"):
            self.assertIn(k, d["items"][0])


if __name__ == "__main__":
    unittest.main()
