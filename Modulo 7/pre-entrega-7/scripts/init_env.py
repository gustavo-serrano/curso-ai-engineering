"""Crea credenciales locales sin imprimirlas ni sobrescribir un .env existente."""

import secrets
from pathlib import Path

root = Path(__file__).resolve().parents[1]
destination = root / ".env"
if destination.exists():
    print(".env existente conservado.")
else:
    text = (root / ".env.example").read_text(encoding="utf-8")
    text = text.replace("API_KEY=\n", "API_KEY=" + secrets.token_urlsafe(32) + "\n", 1)
    text = text.replace("APPROVAL_KEY=\n", "APPROVAL_KEY=" + secrets.token_urlsafe(32) + "\n", 1)
    destination.write_text(text, encoding="utf-8")
    print(".env creado con dos credenciales locales; sus valores no se muestran.")
