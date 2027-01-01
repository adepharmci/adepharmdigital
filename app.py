"""ADEPHARM — point d'entrée du serveur.

- En ligne : gunicorn lance « app:app » (voir Dockerfile).
- Sur un ordinateur : python app.py (mode local, voir README.md).

Le code se trouve dans le paquet « adepharm » (voir docs/ARCHITECTURE.md).
"""
import os

from adepharm import routes  # noqa: F401  (enregistre toutes les routes)
from adepharm.core import app
from adepharm.services import emergency  # noqa: F401  (procédures d'urgence au démarrage)

if __name__ == "__main__":
    app.run(host="127.0.0.1", port=int(os.environ.get("PORT", "8000")))  # jamais ouvert au réseau en mode local
