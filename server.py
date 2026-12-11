#!/usr/bin/env python3
"""Kobro: servidor web + API. Solo usa la biblioteca estándar de Python.

Datos en SQLite (DATA_DIR/klyp.db); PDF de las facturas de suministros en DATA_DIR/uploads.
"""
import base64
import calendar
import hashlib
import hmac
import html
import json
import os
import re
import secrets
import smtplib
import sqlite3
import ssl
import sys
import threading
import time
import traceback
import unicodedata
import zipfile
import io
import urllib.error
import urllib.request
from datetime import date, datetime, timedelta
from email.message import EmailMessage
from email.utils import formataddr, make_msgid
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

BASE = os.path.dirname(os.path.abspath(__file__))


def load_env_file():
    """Lee un .env opcional junto al servidor (útil en local; en Coolify se usan variables de entorno)."""
    path = os.path.join(BASE, ".env")
    if not os.path.isfile(path):
        return
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip())


load_env_file()

PUBLIC = os.path.join(BASE, "public")
DATA_DIR = os.environ.get("DATA_DIR", os.path.join(BASE, "data"))
UPLOADS = os.path.join(DATA_DIR, "uploads")
DB_PATH = os.path.join(DATA_DIR, "klyp.db")
PORT = int(os.environ.get("PORT", "3000"))
COOKIE = "klyp_s"
SESSION_SECONDS = 365 * 24 * 3600
MAX_BODY = 8 * 1024 * 1024
MAX_PDF = 5 * 1024 * 1024
FONT_SCALES = (0.875, 1.0, 1.15, 1.3)
METHODS = ("efectivo", "banco")
MODULES = ("pagos", "suministros", "inmuebles")
KINDS = ("luz", "agua", "otro")
MONTHS_BACK = 23  # se muestran como mucho 24 meses por inmueble
CODE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
TYPES = {
    ".html": "text/html; charset=utf-8", ".css": "text/css; charset=utf-8",
    ".js": "text/javascript; charset=utf-8", ".mjs": "text/javascript; charset=utf-8", ".json": "application/json",
    ".webmanifest": "application/manifest+json", ".png": "image/png",
    ".svg": "image/svg+xml", ".ico": "image/x-icon", ".jpg": "image/jpeg",
}


def ym_of(iso):
    return int(iso[:4]) * 12 + int(iso[5:7]) - 1


def ym_first(ym):
    return f"{ym // 12:04d}-{ym % 12 + 1:02d}-01"


def rent_at(rows, ym):
    """Renta vigente en un mes: la última fila de `rents` que empieza en ese mes o antes."""
    cur = rows[0]["rent"]
    for r in rows:
        if r["from_ym"] <= ym:
            cur = r["rent"]
    return cur


def raised(rent, pct):
    return round(rent * (1 + pct / 100))


def month_info(c, rr, ym, due_day, override=None):
    """Lo que toca pagar a un inquilino en un mes. Si entra o sale ese mes, se reparte por días.

    Devuelve (importe en céntimos, días que ha vivido allí si no es el mes entero, día de cobro de ese mes)."""
    y, m = ym // 12, ym % 12 + 1
    dim = calendar.monthrange(y, m)[1]
    first, last = date(y, m, 1), date(y, m, dim)
    a = max(first, date.fromisoformat(c["start_date"]))
    b = min(last, date.fromisoformat(c["end_date"])) if c["end_date"] else last
    days = (b - a).days + 1
    base = rent_at(rr, ym)
    amount = base if days >= dim else round(base * days / dim)
    # Si entra a mitad de mes, ese mes paga el día que entra; si sale antes del día de cobro, el día que sale.
    due = min(max(due_day, a.day), b.day)
    # Lo que se cobra es la base más el IVA menos la retención de IRPF (si el contrato los tiene).
    total = tax_split(amount if override is None else override, c)[3]
    return total, (None if days >= dim else days), due


def tax_split(base, c):
    """(base, IVA, retención, total) en céntimos para un contrato con IVA y/o retención de IRPF."""
    keys = c.keys() if hasattr(c, "keys") else c
    iva_pct = (c["iva_pct"] or 0) if "iva_pct" in keys else 0
    irpf_pct = (c["irpf_pct"] or 0) if "irpf_pct" in keys else 0
    iva, irpf = round(base * iva_pct / 100), round(base * irpf_pct / 100)
    return base, iva, irpf, base + iva - irpf


def base_of(c, rr, ym, override=None):
    """Base (renta del mes, repartida por días si hace falta) sin impuestos."""
    y, m = ym // 12, ym % 12 + 1
    dim = calendar.monthrange(y, m)[1]
    a = max(date(y, m, 1), date.fromisoformat(c["start_date"]))
    b = min(date(y, m, dim), date.fromisoformat(c["end_date"])) if c["end_date"] else date(y, m, dim)
    days = (b - a).days + 1
    if override is not None:
        return override
    base = rent_at(rr, ym)
    return base if days >= dim else round(base * days / dim)


class ApiError(Exception):
    def __init__(self, status, msg, code=None):
        super().__init__(msg)
        self.status = status
        self.msg = msg
        self.code = code


def norm_phone(raw):
    d = re.sub(r"\D", "", str(raw or ""))
    if len(d) == 11 and d.startswith("34"):
        d = d[2:]
    return d if 9 <= len(d) <= 15 else ""


ADMIN_PHONES = {norm_phone(p) for p in os.environ.get("ADMIN_PHONE", "").split(",")} - {""}
SUPPORT_CONTACT = os.environ.get("SUPPORT_CONTACT", "").strip()[:120]
# Dirección pública de la app (por ejemplo https://alquileres.klyp.es). Se usa en los enlaces que se envían
# por WhatsApp o correo; si está vacía, la app usa la dirección desde la que se abre.
PUBLIC_URL = os.environ.get("PUBLIC_URL", "").strip().rstrip("/")
# App de Android (Google Play). Nombre del paquete y huellas SHA-256 de la firma (separadas por comas).
ANDROID_PACKAGE = os.environ.get("ANDROID_PACKAGE", "").strip()
ANDROID_SHA256 = [x.strip().upper() for x in os.environ.get("ANDROID_SHA256", "").split(",") if x.strip()]
# Responsable de los datos, para la página /privacidad.
PRIVACY = {k: os.environ.get("PRIVACY_" + k.upper(), "").strip()[:200] for k in ("owner", "nif", "address", "email")}
# Enlace a la ficha de Google Play. Póngalo solo cuando la app ya esté publicada: la app lo ofrece en Android.
PLAY_URL = os.environ.get("PLAY_URL", "").strip()
if not PLAY_URL.startswith("https://play.google.com/"):
    PLAY_URL = ""
RESET_SECONDS = 24 * 3600
ACTIVATION_SECONDS = 48 * 3600
INVITE_SECONDS = 7 * 24 * 3600
EMAIL_RE = r"[^@\s]+@[^@\s]+\.[^@\s]+"


def valid_pin(pin):
    if not 6 <= len(pin) <= 100:
        raise ApiError(400, "La clave debe tener al menos 6 números o letras.")


def hash_pin(pin, salt=None):
    salt = salt or secrets.token_bytes(16)
    h = hashlib.scrypt(pin.encode("utf-8"), salt=salt, n=2 ** 14, r=8, p=1, dklen=32)
    return salt.hex() + ":" + h.hex()


def check_pin(pin, stored):
    try:
        salt = bytes.fromhex(stored.split(":")[0])
    except ValueError:
        return False
    return hmac.compare_digest(hash_pin(pin, salt), stored)


def db():
    con = sqlite3.connect(DB_PATH, timeout=10)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys=ON")
    return con


def init_db():
    os.makedirs(UPLOADS, exist_ok=True)
    con = db()
    con.execute("PRAGMA journal_mode=WAL")
    con.executescript("""
    CREATE TABLE IF NOT EXISTS plans(
      id INTEGER PRIMARY KEY, name TEXT NOT NULL, price TEXT NOT NULL DEFAULT '',
      max_properties INTEGER, max_helpers INTEGER, sort INTEGER NOT NULL DEFAULT 0);
    CREATE TABLE IF NOT EXISTS users(
      id INTEGER PRIMARY KEY, name TEXT NOT NULL, phone TEXT NOT NULL UNIQUE, pass_hash TEXT NOT NULL,
      plan_id INTEGER NOT NULL REFERENCES plans(id), blocked INTEGER NOT NULL DEFAULT 0,
      created_at TEXT NOT NULL, last_seen TEXT);
    CREATE TABLE IF NOT EXISTS sessions(
      token_hash TEXT PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id), expires_at INTEGER NOT NULL);
    CREATE TABLE IF NOT EXISTS resets(
      user_id INTEGER PRIMARY KEY REFERENCES users(id), code_hash TEXT NOT NULL, expires_at INTEGER NOT NULL);
    CREATE TABLE IF NOT EXISTS members(
      owner_id INTEGER NOT NULL REFERENCES users(id), user_id INTEGER NOT NULL REFERENCES users(id),
      role TEXT NOT NULL, PRIMARY KEY(owner_id, user_id));
    CREATE TABLE IF NOT EXISTS invites(
      code TEXT PRIMARY KEY, owner_id INTEGER NOT NULL REFERENCES users(id),
      name TEXT NOT NULL, role TEXT NOT NULL, created_at TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS properties(
      id INTEGER PRIMARY KEY, owner_id INTEGER NOT NULL REFERENCES users(id),
      alias TEXT NOT NULL DEFAULT '', address TEXT NOT NULL, tenant TEXT NOT NULL, phone TEXT NOT NULL DEFAULT '',
      rent INTEGER NOT NULL, due_day INTEGER NOT NULL, start_ym INTEGER NOT NULL,
      archived INTEGER NOT NULL DEFAULT 0, created_at TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS payments(
      property_id INTEGER NOT NULL REFERENCES properties(id), ym INTEGER NOT NULL,
      paid_on TEXT NOT NULL, amount INTEGER NOT NULL, PRIMARY KEY(property_id, ym));
    """)
    con.executescript("""
    CREATE TABLE IF NOT EXISTS contracts(
      id INTEGER PRIMARY KEY, property_id INTEGER NOT NULL REFERENCES properties(id),
      tenant TEXT NOT NULL, phone TEXT NOT NULL DEFAULT '', start_date TEXT NOT NULL, end_date TEXT,
      created_at TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS rents(
      contract_id INTEGER NOT NULL REFERENCES contracts(id), from_ym INTEGER NOT NULL,
      rent INTEGER NOT NULL, pct REAL, PRIMARY KEY(contract_id, from_ym));
    CREATE TABLE IF NOT EXISTS rent_payments(
      contract_id INTEGER NOT NULL REFERENCES contracts(id), ym INTEGER NOT NULL,
      paid_on TEXT NOT NULL, amount INTEGER NOT NULL, PRIMARY KEY(contract_id, ym));
    CREATE TABLE IF NOT EXISTS utilities(
      id INTEGER PRIMARY KEY, property_id INTEGER NOT NULL REFERENCES properties(id),
      contract_id INTEGER NOT NULL REFERENCES contracts(id), kind TEXT NOT NULL, label TEXT NOT NULL DEFAULT '',
      amount INTEGER NOT NULL, bill_date TEXT NOT NULL, file TEXT NOT NULL, created_at TEXT NOT NULL,
      sent_at TEXT, paid_on TEXT);
    CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY, value TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS rent_invoices(
      id INTEGER PRIMARY KEY, owner_id INTEGER NOT NULL REFERENCES users(id), contract_id INTEGER NOT NULL REFERENCES contracts(id),
      ym INTEGER NOT NULL, series TEXT NOT NULL, year INTEGER NOT NULL, number INTEGER NOT NULL, issue_date TEXT NOT NULL,
      base INTEGER NOT NULL, iva_pct REAL NOT NULL, iva INTEGER NOT NULL, irpf_pct REAL NOT NULL, irpf INTEGER NOT NULL,
      total INTEGER NOT NULL, file TEXT NOT NULL, created_at TEXT NOT NULL, emailed_at TEXT, email_error TEXT,
      UNIQUE(contract_id, ym), UNIQUE(owner_id, series, year, number));
    CREATE TABLE IF NOT EXISTS rent_receipts(
      id INTEGER PRIMARY KEY, contract_id INTEGER NOT NULL REFERENCES contracts(id), ym INTEGER NOT NULL,
      paid_on TEXT NOT NULL, amount INTEGER NOT NULL, method TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL);
    CREATE INDEX IF NOT EXISTS rent_receipts_month ON rent_receipts(contract_id, ym);
    CREATE TABLE IF NOT EXISTS activations(
      user_id INTEGER PRIMARY KEY REFERENCES users(id), token_hash TEXT NOT NULL, expires_at INTEGER NOT NULL,
      invite TEXT NOT NULL DEFAULT '');
    CREATE TABLE IF NOT EXISTS month_amounts(
      contract_id INTEGER NOT NULL REFERENCES contracts(id), ym INTEGER NOT NULL,
      amount INTEGER NOT NULL, PRIMARY KEY(contract_id, ym));
    CREATE TABLE IF NOT EXISTS agreements(
      id INTEGER PRIMARY KEY, contract_id INTEGER NOT NULL REFERENCES contracts(id),
      total INTEGER NOT NULL, extra INTEGER NOT NULL, start_ym INTEGER NOT NULL,
      note TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL, broken_at TEXT);
    CREATE TABLE IF NOT EXISTS agreement_months(
      agreement_id INTEGER NOT NULL REFERENCES agreements(id), contract_id INTEGER NOT NULL REFERENCES contracts(id),
      ym INTEGER NOT NULL, amount INTEGER NOT NULL, PRIMARY KEY(contract_id, ym));
    CREATE TABLE IF NOT EXISTS agreement_payments(
      id INTEGER PRIMARY KEY, agreement_id INTEGER NOT NULL REFERENCES agreements(id),
      paid_on TEXT NOT NULL, amount INTEGER NOT NULL);
    """)
    for table, col, ddl in (("properties", "utilities", "INTEGER NOT NULL DEFAULT 0"), ("members", "perms", "TEXT"),
                            ("invites", "perms", "TEXT"), ("users", "disabled", "TEXT NOT NULL DEFAULT ''"),
                            ("users", "is_admin", "INTEGER NOT NULL DEFAULT 0"),
                            ("utilities", "agreement_id", "INTEGER"), ("contracts", "email", "TEXT NOT NULL DEFAULT ''"),
                            ("utilities", "email_sent_at", "TEXT"), ("utilities", "email_error", "TEXT"),
                            ("utilities", "paid_method", "TEXT NOT NULL DEFAULT ''"),
                            ("users", "max_props", "INTEGER"), ("users", "email", "TEXT NOT NULL DEFAULT ''"),
                            ("users", "activated_at", "TEXT"), ("users", "font_scale", "REAL"),
                            ("users", "must_set_pin", "INTEGER NOT NULL DEFAULT 0"), ("users", "count_from", "TEXT"),
                            ("invites", "email", "TEXT NOT NULL DEFAULT ''"), ("invites", "token_hash", "TEXT"),
                            ("invites", "expires_at", "INTEGER"),
                            ("contracts", "iva_pct", "REAL NOT NULL DEFAULT 0"), ("contracts", "irpf_pct", "REAL NOT NULL DEFAULT 0"),
                            ("contracts", "tenant_nif", "TEXT NOT NULL DEFAULT ''"), ("contracts", "tenant_address", "TEXT NOT NULL DEFAULT ''"),
                            ("contracts", "auto_invoice", "INTEGER NOT NULL DEFAULT 0"), ("contracts", "invoice_day", "INTEGER NOT NULL DEFAULT 1"),
                            ("users", "fiscal_name", "TEXT NOT NULL DEFAULT ''"), ("users", "fiscal_nif", "TEXT NOT NULL DEFAULT ''"),
                            ("users", "fiscal_address", "TEXT NOT NULL DEFAULT ''"), ("users", "invoice_series", "TEXT NOT NULL DEFAULT 'A'"),
                            ("contracts", "count_from", "TEXT"),
                            ("members", "perms2", "TEXT"), ("invites", "perms2", "TEXT"), ("users", "account_type", "TEXT NOT NULL DEFAULT ''"), ("users", "taxes_enabled", "INTEGER NOT NULL DEFAULT 0"),
                            ("users", "taxes_off", "INTEGER NOT NULL DEFAULT 0"),
                            ("users", "fiscal_street", "TEXT NOT NULL DEFAULT ''"),
                            ("users", "fiscal_number", "TEXT NOT NULL DEFAULT ''"),
                            ("users", "fiscal_zip", "TEXT NOT NULL DEFAULT ''"),
                            ("users", "fiscal_town", "TEXT NOT NULL DEFAULT ''"),
                            ("users", "fiscal_city", "TEXT NOT NULL DEFAULT ''"),
                            ("users", "fiscal_province", "TEXT NOT NULL DEFAULT ''"),
                            ("users", "fiscal_phone", "TEXT NOT NULL DEFAULT ''"),
                            ("users", "fiscal_email", "TEXT NOT NULL DEFAULT ''"),
                            ("users", "fiscal_iban", "TEXT NOT NULL DEFAULT ''"),
                            ("plans", "price_year", "TEXT NOT NULL DEFAULT ''"),
                            ("plans", "f_suministros", "INTEGER NOT NULL DEFAULT 1"),
                            ("plans", "f_impuestos", "INTEGER NOT NULL DEFAULT 1"),
                            ("plans", "f_facturas", "INTEGER NOT NULL DEFAULT 1"),
                            ("users", "trial_plan_id", "INTEGER"), ("users", "trial_until", "TEXT"),
                            ("users", "org_name", "TEXT NOT NULL DEFAULT ''"), ("users", "pro_paid", "INTEGER NOT NULL DEFAULT 0"),
                            ("users", "org_logo", "TEXT NOT NULL DEFAULT ''"), ("users", "ref_code", "TEXT"), ("users", "referred_by", "INTEGER"),
                            ("plans", "kind", "TEXT NOT NULL DEFAULT 'owner'")):
        if col not in [c["name"] for c in con.execute(f"PRAGMA table_info({table})")]:
            con.execute(f"ALTER TABLE {table} ADD COLUMN {col} {ddl}")
            if (table, col) == ("users", "activated_at"):
                # Las cuentas que ya existían antes de pedir activación por correo quedan activadas.
                con.execute("UPDATE users SET activated_at=created_at")
            if (table, col) == ("users", "fiscal_street"):
                con.execute("UPDATE users SET fiscal_street=fiscal_address")
            if (table, col) == ("users", "email"):
                con.execute("UPDATE users SET email=phone WHERE phone LIKE '%@%'")
    con.execute("CREATE UNIQUE INDEX IF NOT EXISTS users_email ON users(email) WHERE email<>''")
    # Datos de la primera versión (un inquilino fijo por inmueble) -> contratos.
    for p in con.execute("SELECT * FROM properties WHERE tenant<>'' AND id NOT IN (SELECT property_id FROM contracts)").fetchall():
        cur = con.execute("INSERT INTO contracts(property_id, tenant, phone, start_date, created_at) VALUES(?,?,?,?,?)",
                          (p["id"], p["tenant"], p["phone"], ym_first(p["start_ym"]), p["created_at"]))
        con.execute("INSERT INTO rents(contract_id, from_ym, rent) VALUES(?,?,?)", (cur.lastrowid, p["start_ym"], p["rent"]))
        con.execute("INSERT INTO rent_receipts(contract_id, ym, paid_on, amount, method, created_at) "
                    "SELECT ?, ym, paid_on, amount, '', paid_on FROM payments WHERE property_id=?", (cur.lastrowid, p["id"]))
    # Cobros de un toque (versión anterior) -> cobros con fecha, importe y forma de pago.
    con.execute("INSERT INTO rent_receipts(contract_id, ym, paid_on, amount, method, created_at) "
                "SELECT contract_id, ym, paid_on, amount, '', paid_on FROM rent_payments")
    con.execute("DELETE FROM rent_payments")
    con.execute("CREATE TABLE IF NOT EXISTS leads(id INTEGER PRIMARY KEY, email TEXT NOT NULL UNIQUE, source TEXT NOT NULL DEFAULT '', "
                "consent_at TEXT NOT NULL, consent_text TEXT NOT NULL, ip TEXT NOT NULL DEFAULT '', token TEXT NOT NULL, "
                "unsubscribed_at TEXT, sent_count INTEGER NOT NULL DEFAULT 0, last_sent_at TEXT, created_at TEXT NOT NULL)")
    con.execute("CREATE TABLE IF NOT EXISTS pro_clients(id INTEGER PRIMARY KEY, pro_id INTEGER NOT NULL REFERENCES users(id), "
                "owner_id INTEGER NOT NULL REFERENCES users(id), access TEXT NOT NULL DEFAULT 'none', created_at TEXT NOT NULL, ended_at TEXT)")
    con.execute("CREATE TABLE IF NOT EXISTS pro_staff(id INTEGER PRIMARY KEY, pro_id INTEGER NOT NULL REFERENCES users(id), "
                "user_id INTEGER NOT NULL UNIQUE REFERENCES users(id), perms TEXT NOT NULL DEFAULT '{}', created_at TEXT NOT NULL)")
    con.execute("CREATE TABLE IF NOT EXISTS push_subs(id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id), "
                "endpoint TEXT NOT NULL UNIQUE, created_at TEXT NOT NULL)")
    con.execute("CREATE TABLE IF NOT EXISTS push_sent(user_id INTEGER NOT NULL, item TEXT NOT NULL, sent_at TEXT NOT NULL, PRIMARY KEY(user_id, item))")
    con.execute("CREATE TABLE IF NOT EXISTS notices(id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id), "
                "title TEXT NOT NULL, body TEXT NOT NULL, url TEXT NOT NULL DEFAULT '/app', created_at TEXT NOT NULL)")
    con.execute("CREATE TABLE IF NOT EXISTS plan_requests(user_id INTEGER PRIMARY KEY REFERENCES users(id), "
                "plan_id INTEGER NOT NULL REFERENCES plans(id), created_at TEXT NOT NULL)")
    if not con.execute("SELECT 1 FROM plans").fetchone():
        con.executemany(
            "INSERT INTO plans(name, price, max_properties, max_helpers, sort) VALUES(?,?,?,?,?)",
            [("Gratis", "0 €", 1, 0, 1), ("Básico", "4,99 € al mes", 5, 1, 2), ("Pro", "9,99 € al mes", None, 5, 3)])
    # Planes de la propuesta A (una sola vez: después el administrador los cambia en /admin).
    if not con.execute("SELECT 1 FROM settings WHERE key='plans_v2'").fetchone():
        for name, price, year, props, helpers, f_sum, f_imp, f_fac in (
                ("Gratis", "0 €", "", 1, 1, 0, 0, 0),
                ("Básico", "3,99 € al mes", "39 € al año", 5, 3, 1, 1, 0),
                ("Pro", "7,99 € al mes", "79 € al año", None, 10, 1, 1, 1)):
            con.execute("UPDATE plans SET price=?, price_year=?, max_properties=?, max_helpers=?, f_suministros=?, f_impuestos=?, "
                        "f_facturas=? WHERE name=?", (price, year, props, helpers, f_sum, f_imp, f_fac, name))
        con.execute("INSERT INTO settings(key, value) VALUES('plans_v2', ?)", (date.today().isoformat(),))
    # Planes para gestorías y administradores (una sola vez).
    if not con.execute("SELECT 1 FROM settings WHERE key='plans_pro_v1'").fetchone():
        con.executemany("INSERT INTO plans(name, price, price_year, max_properties, max_helpers, sort, f_suministros, f_impuestos, "
                        "f_facturas, kind) VALUES(?,?,?,?,?,?,1,1,1,'pro')",
                        [("Profesional", "29 € al mes", "290 € al año", 50, 10, 10),
                         ("Profesional+", "59 € al mes", "590 € al año", 150, 10, 11)])
        con.execute("INSERT INTO settings(key, value) VALUES('plans_pro_v1', ?)", (date.today().isoformat(),))
    con.commit()
    con.close()


FAILS = {}
FAILS_LOCK = threading.Lock()


def too_many_fails(phone):
    with FAILS_LOCK:
        rec = FAILS.get(phone)
        if rec and time.time() - rec[1] > 900:
            FAILS.pop(phone, None)
            rec = None
        return bool(rec and rec[0] >= 5)


def note_fail(phone):
    with FAILS_LOCK:
        rec = FAILS.get(phone)
        if rec:
            rec[0] += 1
        else:
            FAILS[phone] = [1, time.time()]


def cur_ym():
    t = date.today()
    return t.year * 12 + t.month - 1


def text(data, key, maxlen, required=None):
    v = str(data.get(key) or "").strip()[:maxlen]
    if required and not v:
        raise ApiError(400, required)
    return v


def day(data, key, required=None):
    v = str(data.get(key) or "").strip()
    if not v:
        if required:
            raise ApiError(400, required)
        return None
    try:
        return date.fromisoformat(v).isoformat()
    except ValueError:
        raise ApiError(400, "Revise la fecha.")


def money(data, key, msg):
    try:
        t = str(data.get(key)).strip().replace(" ", "").replace("€", "")
        if "," in t:  # formato español: 1.234,56
            t = t.replace(".", "").replace(",", ".")
        v = round(float(t) * 100)
    except (TypeError, ValueError):
        raise ApiError(400, msg)
    if not 0 < v <= 100_000_000:
        raise ApiError(400, msg)
    return v


# Permisos de un usuario autorizado: ve todo lo del propietario; cada permiso habilita unas acciones.
PERMS = ("inmuebles", "suministros", "cobros", "acuerdos", "contactar")


def clean_perms(raw):
    if not isinstance(raw, dict):
        raise ApiError(400, "Elija qué puede hacer.")
    return {k: bool(raw.get(k)) for k in PERMS}


def member_perms(row):
    """Permisos nuevos de un autorizado. Si aún no se han guardado con el sistema nuevo, se traducen
    de los antiguos (por apartado: 0 no lo ve, 1 solo ve, 2 ve y anota) sin tocar lo guardado."""
    keys = row.keys()
    if "perms2" in keys and row["perms2"]:
        try:
            saved = json.loads(row["perms2"])
            return {k: bool(saved.get(k)) for k in PERMS}
        except ValueError:
            pass
    old = None
    if row["perms"]:
        try:
            old = json.loads(row["perms"])
        except ValueError:
            old = None
    if old is None:  # versión más antigua: «puede anotar» o «solo ver»
        anota = row["role"] != "viewer"
        return {k: anota for k in PERMS}
    pagos = old.get("pagos", 0) >= 2
    return {"inmuebles": old.get("inmuebles", 0) >= 2, "suministros": old.get("suministros", 0) >= 2,
            "cobros": pagos, "acuerdos": pagos, "contactar": pagos}


def levels(perms):
    """Niveles internos que usa el resto del código (0 no lo ve, 1 solo ve, 2 ve y actúa) a partir de los permisos.
    Un autorizado solo ve los apartados de sus permisos: lo que deben los inquilinos lo ve quien cobra, hace
    acuerdos o reclama; los suministros, quien sube facturas o gestiona cobros (que también cobra los suministros)."""
    deudas = perms["cobros"] or perms["acuerdos"] or perms["contactar"]
    return {"pagos": 2 if perms["cobros"] else (1 if deudas else 0),
            "acuerdos": 2 if perms["acuerdos"] else 0, "contactar": 2 if perms["contactar"] else 0,
            "suministros": 2 if perms["suministros"] else (1 if deudas else 0),
            "inmuebles": 2 if perms["inmuebles"] else 0}


def is_authorized(con, u):
    """Usuario autorizado: ayuda a uno o más propietarios y no tiene alquileres propios.
    Las cuentas que ya tienen inmuebles propios siguen siendo de propietario."""
    if u["account_type"] in ("owner", "gestoria", "empleado", "asesor") or is_admin(u):
        return False
    if u["account_type"] == "authorized":
        return True
    return bool(con.execute("SELECT 1 FROM members WHERE user_id=?", (u["id"],)).fetchone()) and \
        not con.execute("SELECT 1 FROM properties WHERE owner_id=? AND archived=0", (u["id"],)).fetchone()


def disabled_set(user):
    return {m for m in (user["disabled"] or "").split(",") if m in MODULES}


SMTP_KEYS = ("host", "port", "security", "user", "password", "from_addr", "from_name", "reply_to")


# ---------- textos de los mensajes (editables por el superadmin) ----------
# Cada plantilla: canal, si tiene asunto, texto por defecto y variables que admite ({variable} en el texto).
V_INQ = {"nombre": "nombre de pila del inquilino", "inquilino": "nombre completo del inquilino",
         "direccion": "dirección del inmueble", "inmueble": "nombre del inmueble", "propietario": "nombre del propietario"}
TEMPLATES = {
    "recordatorio": {
        "name": "Recordatorio de lo que debe un inquilino", "channel": "WhatsApp o correo desde el móvil (botón Contactar)",
        "subject": "Pagos pendientes · {direccion}",
        "body": "Hola {nombre}, le recuerdo que tiene pendiente de pago {deuda} de {direccion}. Gracias.",
        "vars": dict(V_INQ, deuda="lo que debe, en texto (por ejemplo «el alquiler de octubre (400 €) y una factura de suministros (35 €)»)",
                     total="total que debe")},
    "suministro_movil": {
        "name": "Factura de suministro enviada desde el móvil", "channel": "WhatsApp, correo del móvil o «Enviar el PDF como archivo»",
        "subject": "Factura de {tipo} · {direccion} · {fecha}",
        "body": "Hola {nombre}, le envío la factura de {tipo} de {direccion} con fecha {fecha}: {importe}. Puede verla aquí: {enlace} Queda pendiente de pago. Gracias.",
        "vars": dict(V_INQ, tipo="tipo de factura (luz, agua, gas…)", fecha="fecha de la factura", importe="importe",
                     enlace="enlace para ver el PDF")},
    "acuerdo": {
        "name": "Condiciones de un acuerdo de pago", "channel": "WhatsApp (botón «Enviar el acuerdo por WhatsApp»)",
        "subject": None,
        "body": "Hola {nombre}, como hemos acordado, la deuda de {deuda_total} de {direccion} se pagará con {cuota} al mes{con_renta}, "
                "desde {desde} hasta {hasta}.{situacion} Gracias.",
        "vars": dict(V_INQ, deuda_total="deuda del acuerdo", cuota="cuota mensual para la deuda",
                     con_renta="«además de la renta (X € en total cada mes)» si sigue viviendo allí; vacío si no",
                     desde="primer mes", hasta="último mes", pagado="lo que lleva pagado", queda="lo que queda",
                     situacion="«Lleva pagados X y quedan Y.» si ya ha pagado algo; vacío si no")},
    "suministro_correo": {
        "name": "Factura de suministro enviada por correo", "channel": "Correo de la app (con el PDF adjunto)",
        "subject": "Factura de {tipo} · {direccion} · {fecha}",
        "body": "Hola {nombre},\n\nLe envío la factura de {tipo} de {direccion} con fecha {fecha}, por importe de {importe}. "
                "La tiene adjunta en PDF.\n\nQueda pendiente de pago.\n\nUn saludo,\n{propietario}",
        "vars": dict(V_INQ, tipo="tipo de factura (luz, agua, gas…)", fecha="fecha de la factura", importe="importe")},
    "alquiler_correo": {
        "name": "Factura de alquiler enviada por correo", "channel": "Correo de la app (con el PDF adjunto; también la automática)",
        "subject": "Factura {numero} · alquiler de {mes} · {direccion}",
        "body": "Hola {nombre},\n\nLe envío la factura {numero} del alquiler de {direccion} correspondiente a {mes}, "
                "por un total de {total}. La tiene adjunta en PDF.\n\nUn saludo,\n{propietario}",
        "vars": dict(V_INQ, numero="número de factura", mes="mes facturado", total="total de la factura")},
    "activacion": {
        "name": "Activación de la cuenta al registrarse", "channel": "Correo de la app",
        "subject": "Active su cuenta de Kobro",
        "body": "Hola {nombre},\n\nGracias por crear su cuenta en Kobro. Para activarla, pulse este enlace:\n\n{enlace}\n\n"
                "El enlace vale 48 horas. Si no ha sido usted quien ha creado la cuenta, no haga nada: sin activarla no se puede usar.\n\n"
                "Un saludo,\nKobro",
        "vars": {"nombre": "nombre de pila", "enlace": "enlace para activar la cuenta"}},
    "recuperar_clave": {
        "name": "Recuperar la clave (He olvidado mi clave)", "channel": "Correo de la app",
        "subject": "Elija una clave nueva para Kobro",
        "body": "Hola {nombre},\n\nHemos recibido una petición para cambiar la clave de su cuenta de Kobro. "
                "Pulse este enlace para elegir una clave nueva:\n\n{enlace}\n\nEl enlace vale 1 hora y solo se puede usar una vez.\n\n"
                "Si no lo ha pedido usted, no haga nada: su clave sigue siendo la misma.\n\nUn saludo,\nKobro",
        "vars": {"nombre": "nombre de pila", "enlace": "enlace para elegir la clave nueva"}},
    "alta_admin": {
        "name": "Cuenta creada por el superadmin", "channel": "Correo de la app",
        "subject": "Su cuenta de Kobro",
        "body": "Hola {nombre},\n\nLe hemos creado una cuenta en Kobro para llevar sus alquileres. "
                "Pulse este enlace para crear su contraseña y entrar:\n\n{enlace}\n\nEl enlace vale 7 días.\n\nUn saludo,\nKobro",
        "vars": {"nombre": "nombre de pila", "enlace": "enlace para crear la contraseña"}},
    "alta_gestoria": {
        "name": "Cliente dado de alta por una gestoría", "channel": "Correo de la app",
        "subject": "{gestoria} le ha dado de alta en Kobro",
        "body": "Hola {nombre},\n\n{gestoria} lleva sus alquileres con Kobro y le ha dado acceso para que pueda verlos desde el móvil.\n\n"
                "Pulse este enlace para crear su contraseña y entrar:\n\n{enlace}\n\nEl enlace vale 7 días.\n\nUn saludo,\nKobro",
        "vars": {"nombre": "nombre de pila del propietario", "gestoria": "nombre de la gestoría", "enlace": "enlace para crear la contraseña"}},
    "alta_empleado": {
        "name": "Empleado dado de alta por una gestoría", "channel": "Correo de la app",
        "subject": "{gestoria} le ha dado acceso a Kobro",
        "body": "Hola {nombre},\n\n{gestoria} le ha dado acceso a Kobro para llevar los alquileres de sus clientes.\n\n"
                "Pulse este enlace para crear su contraseña y entrar:\n\n{enlace}\n\nEl enlace vale 7 días.\n\nUn saludo,\nKobro",
        "vars": {"nombre": "nombre de pila del empleado", "gestoria": "nombre de la gestoría", "enlace": "enlace para crear la contraseña"}},
    "invitacion_asesor": {
        "name": "Invitación a un asesor fiscal", "channel": "Correo de la app",
        "subject": "{propietario} le da acceso a sus alquileres para la Renta",
        "body": "Hola {nombre},\n\n{propietario} lleva sus alquileres con Kobro y le da acceso, gratis y solo para consultar, a su informe anual "
                "y a sus facturas de cada trimestre, para preparar sus impuestos.\n\nPulse este enlace para entrar:\n\n{enlace}\n\n"
                "El enlace vale 7 días. Si ya tiene cuenta en Kobro, entre con su clave de siempre.\n\nUn saludo,\nKobro",
        "vars": {"nombre": "nombre de pila del asesor", "propietario": "quien le invita", "enlace": "enlace para entrar"}},
    "fin_gestoria": {
        "name": "La gestoría deja de llevar a un cliente", "channel": "Correo de la app",
        "subject": "Sus alquileres en Kobro",
        "body": "Hola {nombre},\n\n{gestoria} ya no lleva sus alquileres en Kobro, pero sus datos siguen siendo suyos y los conserva.\n\n"
                "Pulse este enlace para crear su contraseña y seguir usándolos (tiene 30 días del plan Básico gratis):\n\n{enlace}\n\n"
                "El enlace vale 7 días.\n\nUn saludo,\nKobro",
        "vars": {"nombre": "nombre de pila del propietario", "gestoria": "nombre de la gestoría", "enlace": "enlace para crear la contraseña"}},
    "invitacion_nueva": {
        "name": "Invitación a una persona sin cuenta", "channel": "Correo de la app",
        "subject": "{propietario} le invita a Kobro",
        "body": "Hola {nombre},\n\n{propietario} le ha dado acceso a sus alquileres en Kobro.\n\n"
                "Pulse este enlace para crear su contraseña y entrar:\n\n{enlace}\n\nEl enlace vale 7 días.\n\nUn saludo,\nKobro",
        "vars": {"nombre": "nombre de pila de la persona invitada", "propietario": "quien invita", "enlace": "enlace de la invitación"}},
    "invitacion_existente": {
        "name": "Invitación a una persona que ya tiene cuenta", "channel": "Correo de la app",
        "subject": "{propietario} le invita a Kobro",
        "body": "Hola {nombre},\n\n{propietario} le ha dado acceso a sus alquileres en Kobro.\n\n"
                "Pulse este enlace y entre con su clave de siempre para aceptarlo:\n\n{enlace}\n\nEl enlace vale 7 días.\n\nUn saludo,\nKobro",
        "vars": {"nombre": "nombre de pila de la persona invitada", "propietario": "quien invita", "enlace": "enlace de la invitación"}},
    "plantilla_excel": {
        "name": "Plantilla de Excel para quien deja su correo en la web", "channel": "Correo de la app (con el Excel adjunto)",
        "subject": "Su plantilla para controlar los alquileres",
        "body": "Hola,\n\nGracias por descargar la plantilla de Kobro. La tiene adjunta en este correo.\n\n"
                "Dentro encontrará cómo usarla: apunte cada mes lo que cobra de cada inquilino y sus gastos, "
                "y la hoja «Resumen para la Renta» le hace las cuentas.\n\n"
                "Si prefiere que todo esto se haga solo desde el móvil (avisos de quién no ha pagado, subida del IPC, "
                "facturas de luz y agua e informe para la Renta), pruebe gratis la app:\n{enlace_app}\n\n"
                "Un saludo,\nKobro\n\n--\nRecibe este correo porque lo pidió en nuestra web. "
                "Para no recibir más correos nuestros: {baja}",
        "vars": {"enlace_app": "enlace para crear una cuenta en la app", "baja": "enlace para darse de baja (obligatorio por ley)"}},
    "prueba": {
        "name": "Correo de prueba del SMTP", "channel": "Correo de la app (botón «Enviar prueba» de /admin)",
        "subject": "Prueba de correo de Kobro",
        "body": "Si lee esto, el envío de correos de Kobro funciona.\n\nLas facturas y los avisos se enviarán desde esta dirección.",
        "vars": {}},
}
# Las que se rellenan en el móvil (WhatsApp y correo del propio móvil) se mandan a la app.
CLIENT_TEMPLATES = ("recordatorio", "suministro_movil", "acuerdo")


def template(con, tid):
    """(asunto, texto) de una plantilla: el personalizado por el superadmin o, si no hay, el original."""
    t = TEMPLATES[tid]
    custom = {r["key"].rsplit("_", 1)[1]: r["value"] for r in
              con.execute("SELECT key, value FROM settings WHERE key IN (?, ?)", (f"tpl_{tid}_subject", f"tpl_{tid}_body"))}
    return custom.get("subject") or t["subject"], custom.get("body") or t["body"]


def fill(text_, values):
    """Sustituye {variable} por su valor. Lo que no sea una variable conocida se deja tal cual."""
    return re.sub(r"\{(\w+)\}", lambda m: str(values[m.group(1)]) if m.group(1) in values else m.group(0), text_ or "")


def render(con, tid, values):
    subject, body = template(con, tid)
    return fill(subject, values), fill(body, values)


def smtp_config(con):
    cfg = {k: "" for k in SMTP_KEYS}
    for r in con.execute("SELECT key, value FROM settings WHERE key LIKE 'smtp_%'"):
        cfg[r["key"][5:]] = r["value"]
    return cfg


def smtp_ready(cfg):
    return bool(cfg["host"] and cfg["port"] and cfg["from_addr"])


def send_mail(cfg, to, subject, body, attachment=None, filename="factura.pdf", mime=("application", "pdf"), headers=None):
    """Envía un correo con el SMTP configurado en /admin. Lanza ApiError con un mensaje claro si falla."""
    msg = EmailMessage()
    msg["From"] = formataddr((cfg["from_name"] or "Kobro", cfg["from_addr"]))
    msg["To"] = to
    msg["Subject"] = subject
    msg["Message-ID"] = make_msgid(domain=cfg["from_addr"].split("@")[-1])
    if cfg["reply_to"]:
        msg["Reply-To"] = cfg["reply_to"]
    for k, v in (headers or {}).items():
        msg[k] = v
    msg.set_content(body)
    if attachment:
        msg.add_attachment(attachment, maintype=mime[0], subtype=mime[1], filename=filename)
    try:
        port = int(cfg["port"])
        ctx = ssl.create_default_context()
        if cfg["security"] == "ssl":
            server = smtplib.SMTP_SSL(cfg["host"], port, timeout=20, context=ctx)
        else:
            server = smtplib.SMTP(cfg["host"], port, timeout=20)
            if cfg["security"] == "starttls":
                server.starttls(context=ctx)
        with server:
            if cfg["user"]:
                server.login(cfg["user"], cfg["password"])
            server.send_message(msg)
    except smtplib.SMTPAuthenticationError:
        raise ApiError(502, "El servidor de correo no acepta el usuario o la contraseña.")
    except smtplib.SMTPRecipientsRefused:
        raise ApiError(502, f"El servidor de correo no acepta la dirección {to}.")
    except (smtplib.SMTPException, OSError, ValueError) as e:
        raise ApiError(502, "No se ha podido enviar el correo: " + (str(e) or e.__class__.__name__)[:200])


CONSENT_TEXT = ("Acepto recibir por correo electrónico la plantilla y comunicaciones comerciales de Kobro by KLYP "
                "(novedades, consejos y ofertas). Puedo darme de baja cuando quiera.")

# ---------- avisos en el móvil (Web Push sin contenido cifrado: el móvil pide el texto a /api/avisos/ultimo) ----------
_P = 0xffffffff00000001000000000000000000000000ffffffffffffffffffffffff
_N = 0xffffffff00000000ffffffffffffffffbce6faada7179e84f3b9cac2fc632551
_G = (0x6b17d1f2e12c4247f8bce6e563a440f277037d812deb33a0f4a13945d898c296,
      0x4fe342e2fe1a7f9b8ee7eb4a7c0f9e162bce33576b315ececbb6406837bf51f5)


def _ec_add(a, b):
    if a is None:
        return b
    if b is None:
        return a
    if a[0] == b[0] and (a[1] + b[1]) % _P == 0:
        return None
    if a == b:
        m = (3 * a[0] * a[0] - 3) * pow(2 * a[1], -1, _P) % _P
    else:
        m = (b[1] - a[1]) * pow(b[0] - a[0], -1, _P) % _P
    x = (m * m - a[0] - b[0]) % _P
    return x, (m * (a[0] - x) - a[1]) % _P


def _ec_mul(k, pt=_G):
    out = None
    while k:
        if k & 1:
            out = _ec_add(out, pt)
        pt = _ec_add(pt, pt)
        k >>= 1
    return out


def _b64u(b):
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode()


def vapid_keys(con):
    """Par de claves del servidor para firmar los avisos. Se crea una sola vez y se guarda."""
    row = con.execute("SELECT value FROM settings WHERE key='vapid'").fetchone()
    if row:
        d = json.loads(row["value"])
        return int(d["priv"], 16), d["pub"]
    priv = secrets.randbelow(_N - 1) + 1
    x, y = _ec_mul(priv)
    pub = _b64u(b"\x04" + x.to_bytes(32, "big") + y.to_bytes(32, "big"))
    con.execute("INSERT INTO settings(key, value) VALUES('vapid', ?)", (json.dumps({"priv": format(priv, "x"), "pub": pub}),))
    con.commit()
    return priv, pub


def _es256(priv, msg):
    z = int.from_bytes(hashlib.sha256(msg).digest(), "big")
    while True:
        k = secrets.randbelow(_N - 1) + 1
        r = _ec_mul(k)[0] % _N
        s = pow(k, -1, _N) * (z + r * priv) % _N
        if r and s:
            return r.to_bytes(32, "big") + s.to_bytes(32, "big")


def vapid_header(con, endpoint):
    priv, pub = vapid_keys(con)
    aud = "{0.scheme}://{0.netloc}".format(urlsplit(endpoint))
    contact = contact_email(con) or "avisos@kobro.app"
    head = _b64u(json.dumps({"typ": "JWT", "alg": "ES256"}, separators=(",", ":")).encode())
    body = _b64u(json.dumps({"aud": aud, "exp": int(time.time()) + 12 * 3600,
                             "sub": "mailto:" + contact if "@" in contact else "mailto:avisos@kobro.app"}, separators=(",", ":")).encode())
    sig = _b64u(_es256(priv, f"{head}.{body}".encode()))
    return f"vapid t={head}.{body}.{sig}, k={pub}"


def push_send(con, user_id, title, body, url="/app"):
    """Guarda el aviso y despierta los móviles del usuario. Devuelve cuántos lo han recibido."""
    con.execute("INSERT INTO notices(user_id, title, body, url, created_at) VALUES(?,?,?,?,?)",
                (user_id, title[:120], body[:400], url, datetime.now().isoformat(timespec="seconds")))
    con.commit()
    ok = 0
    for sub in con.execute("SELECT * FROM push_subs WHERE user_id=?", (user_id,)).fetchall():
        req = urllib.request.Request(sub["endpoint"], data=b"", method="POST", headers={
            "TTL": "86400", "Urgency": "normal", "Content-Length": "0", "Authorization": vapid_header(con, sub["endpoint"])})
        try:
            with urllib.request.urlopen(req, timeout=15):
                ok += 1
        except urllib.error.HTTPError as e:
            if e.code in (404, 410):  # el móvil ya no acepta avisos: se olvida
                con.execute("DELETE FROM push_subs WHERE id=?", (sub["id"],))
                con.commit()
            else:
                print("Aviso no enviado:", e.code, sub["endpoint"][:60], flush=True)
        except (urllib.error.URLError, OSError) as e:
            print("Aviso no enviado:", e, flush=True)
    return ok


PUSH_HOUR = 10  # hora (de España) a la que se revisan los retrasos cada día


def push_retrasos(force=False):
    """Una vez al día: avisa a cada propietario con avisos activados de los alquileres que han pasado su día sin pagar.
    Cada mes impagado se avisa una sola vez."""
    now = datetime.now()
    con = db()
    try:
        if not force:
            if now.hour < PUSH_HOUR:
                return 0
            hecho = con.execute("SELECT value FROM settings WHERE key='push_dia'").fetchone()
            if hecho and hecho["value"] == now.date().isoformat():
                return 0
            con.execute("INSERT OR REPLACE INTO settings(key, value) VALUES('push_dia', ?)", (now.date().isoformat(),))
            con.commit()
        total = 0
        h = Handler.__new__(Handler)
        full = {k: True for k in PERMS}
        lv = dict(levels(full), perms=full)
        today = date.today()
        ym_now = today.year * 12 + today.month - 1
        meses = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre", "octubre", "noviembre", "diciembre"]
        euros = lambda c: (f"{c / 100:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".").replace(",00", "")) + " €"
        for uid in [r["user_id"] for r in con.execute("SELECT DISTINCT user_id FROM push_subs")]:
            u = con.execute("SELECT * FROM users WHERE id=?", (uid,)).fetchone()
            if not u or u["blocked"] or is_asesor(u):
                continue
            # De quién son los alquileres que revisa esta persona: los suyos, los de quien le invitó a ayudarle
            # (si cobra, hace acuerdos o reclama) y los clientes de su gestoría.
            carteras = {}
            if not is_authorized(con, u) and not is_gestoria(u):
                carteras[uid] = None
            for mrow in con.execute("SELECT m.*, o.name AS owner_name FROM members m JOIN users o ON o.id=m.owner_id "
                                    "WHERE m.user_id=? AND m.role NOT IN ('asesor', 'gestoria')", (uid,)).fetchall():
                pm = member_perms(mrow)
                if pm["cobros"] or pm["acuerdos"] or pm["contactar"]:
                    carteras[mrow["owner_id"]] = mrow["owner_name"]
            if is_gestoria(u):
                g, sp = pro_ctx(con, u)
                if g and pro_active(g) and (sp.get("cobros") or sp.get("contactar") or sp.get("acuerdos")):
                    for c in con.execute("SELECT u.id, u.name FROM pro_clients c JOIN users u ON u.id=c.owner_id "
                                         "WHERE c.pro_id=? AND c.ended_at IS NULL", (g["id"],)):
                        carteras[c["id"]] = c["name"]
            nuevos = []
            for oid, etiqueta in carteras.items():
                o = con.execute("SELECT * FROM users WHERE id=?", (oid,)).fetchone()
                if not o or o["blocked"]:
                    continue
                st = h.state(con, o, oid, "owner", lv)
                for p in st["properties"]:
                    for ct in p["contracts"]:
                        for mo in ct["months"]:
                            falta = round(mo["rent"] * 100) - round(mo["paid"] * 100)
                            vencido = mo["ym"] < ym_now or mo["due"] < today.day
                            if falta > 0 and not mo["agreementId"] and vencido:
                                item = f"r:{ct['id']}:{mo['ym']}"
                                if not con.execute("SELECT 1 FROM push_sent WHERE user_id=? AND item=?", (uid, item)).fetchone():
                                    nuevos.append((item, ct["tenant"], mo["ym"], falta, etiqueta))
            if not nuevos:
                continue
            if len(nuevos) == 1:
                _, quien, ym, falta, de = nuevos[0]
                title = "Alquiler sin pagar"
                body = f"{quien}{f' (de {de})' if de else ''} no ha pagado el alquiler de {meses[ym % 12]} ({euros(falta)})."
            else:
                nombres = sorted({n[1].split()[0] + (f" ({n[4]})" if n[4] else "") for n in nuevos})
                lista = ", ".join(nombres[:-1]) + " y " + nombres[-1] if len(nombres) > 1 else nombres[0]
                title = f"{len(nuevos)} alquileres sin pagar"
                body = f"Tienen pagos atrasados: {lista}. En total {euros(sum(n[3] for n in nuevos))}."
            url = "/app?tab=pendiente" if len(carteras) == 1 and uid in carteras else "/app"
            if push_send(con, uid, title, body, url):
                for item, *_ in nuevos:
                    con.execute("INSERT OR IGNORE INTO push_sent(user_id, item, sent_at) VALUES(?,?,?)", (uid, item, now.isoformat(timespec="seconds")))
                con.commit()
                total += 1
        return total
    finally:
        con.close()


# ---------- IPC del INE (para la calculadora pública) ----------
INE_IPC_SERIE = os.environ.get("INE_IPC_SERIE", "IPC251856").strip() or "IPC251856"  # Total nacional, índice general, variación anual
IPC_LOCK = threading.Lock()
IPC_TRY = {"at": 0}


def fetch_ipc():
    """Descarga del INE la variación anual del IPC de los últimos 36 meses y la guarda. Devuelve {"AAAA-MM": %}."""
    url = f"https://servicios.ine.es/wstempus/js/ES/DATOS_SERIE/{INE_IPC_SERIE}?nult=36"
    with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "Kobro"}), timeout=15) as r:
        data = json.loads(r.read().decode("utf-8"))
    out = {}
    for d in data.get("Data") or []:
        if d.get("Valor") is None or d.get("Secreto"):
            continue
        y, mth = d.get("Anyo"), d.get("FK_Periodo")
        if not (isinstance(mth, int) and 1 <= mth <= 12):
            t = datetime.fromtimestamp(d["Fecha"] / 1000) + timedelta(hours=12)
            y, mth = t.year, t.month
        out[f"{int(y):04d}-{int(mth):02d}"] = round(float(d["Valor"]), 1)
    if not out:
        raise ValueError("El INE no ha devuelto datos")
    return out


def ipc_data(con, refresh=True):
    """IPC para la calculadora: lo del INE (se renueva cada 12 horas) con las correcciones del superadmin encima."""
    row = con.execute("SELECT value FROM settings WHERE key='ipc_cache'").fetchone()
    cache = json.loads(row["value"]) if row else {"at": 0, "data": {}}
    if refresh and time.time() - cache["at"] > 12 * 3600 and time.time() - IPC_TRY["at"] > 3600:
        with IPC_LOCK:
            IPC_TRY["at"] = time.time()
            try:
                cache = {"at": int(time.time()), "data": fetch_ipc()}
                con.execute("INSERT OR REPLACE INTO settings(key, value) VALUES('ipc_cache', ?)", (json.dumps(cache),))
                con.commit()
            except Exception as e:  # sin conexión con el INE: se sigue con lo guardado
                print("IPC del INE no disponible:", e, flush=True)
    row = con.execute("SELECT value FROM settings WHERE key='ipc_manual'").fetchone()
    manual = json.loads(row["value"]) if row else {}
    data = dict(cache["data"], **manual)
    return {"months": [{"ym": k, "pct": data[k], "manual": k in manual} for k in sorted(data, reverse=True)[:24]],
            "updatedAt": cache["at"] or None, "fromIne": bool(cache["data"])}


# ---------- plantilla de Excel (se genera sin librerías) ----------
def _col(n):
    s = ""
    while n:
        n, r = divmod(n - 1, 26)
        s = chr(65 + r) + s
    return s


def _xml_text(v):
    return html.escape(str(v), quote=False)


def _sheet(rows, widths, freeze=True, validations="", merge=""):
    """rows: lista de filas; cada celda es None, número, texto, ("=fórmula", estilo) o (valor, estilo)."""
    out = []
    for r, row in enumerate(rows, 1):
        cells = []
        for c, cell in enumerate(row, 1):
            if cell is None:
                continue
            style = 0
            if isinstance(cell, tuple):
                cell, style = cell
            ref = f"{_col(c)}{r}"
            st = f' s="{style}"' if style else ""
            if cell is None:
                cells.append(f'<c r="{ref}"{st}/>')
            elif isinstance(cell, str) and cell.startswith("="):
                cells.append(f'<c r="{ref}"{st}><f>{_xml_text(cell[1:])}</f></c>')
            elif isinstance(cell, (int, float)):
                cells.append(f'<c r="{ref}"{st}><v>{cell}</v></c>')
            else:
                cells.append(f'<c r="{ref}"{st} t="inlineStr"><is><t xml:space="preserve">{_xml_text(cell)}</t></is></c>')
        out.append(f'<row r="{r}">{"".join(cells)}</row>')
    cols = "".join(f'<col min="{i}" max="{i}" width="{w}" customWidth="1"/>' for i, w in enumerate(widths, 1))
    view = ('<sheetViews><sheetView workbookViewId="0"><pane ySplit="1" topLeftCell="A2" activePane="bottomLeft" state="frozen"/>'
            '</sheetView></sheetViews>') if freeze else '<sheetViews><sheetView workbookViewId="0"/></sheetViews>'
    return ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
            '<sheetPr><pageSetUpPr fitToPage="1"/></sheetPr>'
            f'{view}<cols>{cols}</cols><sheetData>{"".join(out)}</sheetData>{merge}{validations}'
            '<pageMargins left="0.5" right="0.5" top="0.6" bottom="0.6" header="0.3" footer="0.3"/>'
            f'<pageSetup paperSize="9" orientation="{"landscape" if len(widths) > 5 else "portrait"}" fitToWidth="1" fitToHeight="0"/></worksheet>')


def rent_template_xlsx():
    """Plantilla para llevar los alquileres en Excel: cobros, gastos y resumen para la Renta."""
    H, EUR, TOT, B, TIT, DATE, WRAP, IN = 1, 2, 3, 4, 5, 6, 7, 8
    meses = ["Ene", "Feb", "Mar", "Abr", "May", "Jun", "Jul", "Ago", "Sep", "Oct", "Nov", "Dic"]
    N = 20  # filas de inmuebles
    first, last = 2, N + 1
    cobros = [[(t, H) for t in ["Inmueble", "Inquilino", "Renta al mes", "Día de cobro"] + meses +
               ["Total cobrado", "Previsto en el año", "Pendiente"]]]
    ejemplo = ["Piso Calle Mayor 3, 2º B", "Juan Pérez", 650, 5] + [650, 650, 650, 400] + [None] * 8
    for r in range(first, last + 1):
        base = ejemplo if r == first else [None] * 16
        row = [(base[0], IN), (base[1], IN), (base[2], EUR), (base[3], IN)] + [(v, EUR) for v in base[4:16]]
        row += [(f'=IF(A{r}="","",SUM(E{r}:P{r}))', EUR), (f'=IF(A{r}="","",C{r}*12)', EUR), (f'=IF(A{r}="","",R{r}-Q{r})', EUR)]
        cobros.append(row)
    tr = last + 1
    cobros.append([("Total", TOT), ("", TOT), (f"=SUM(C{first}:C{last})", TOT), ("", TOT)] +
                  [(f"=SUM({_col(c)}{first}:{_col(c)}{last})", TOT) for c in range(5, 20)])
    gastos = [[(t, H) for t in ["Fecha", "Inmueble", "Concepto", "Importe", "Notas"]]]
    g_ej = [(46032, "Piso Calle Mayor 3, 2º B", "IBI", 320.5, "Recibo anual"),
            (46050, "Piso Calle Mayor 3, 2º B", "Comunidad", 180, "Primer trimestre")]
    G = 100
    for r in range(2, G + 2):
        e = g_ej[r - 2] if r - 2 < len(g_ej) else (None,) * 5
        gastos.append([(e[0], DATE), (e[1], IN), (e[2], IN), (e[3], EUR), (e[4], IN)])
    gastos.append([("Total", TOT), ("", TOT), ("", TOT), (f"=SUM(D2:D{G + 1})", TOT), ("", TOT)])
    conceptos = "IBI,Comunidad,Seguro,Reparaciones,Suministros,Gestoría,Intereses de la hipoteca,Basuras,Otros"
    val = (f'<dataValidations count="1"><dataValidation type="list" allowBlank="1" showErrorMessage="0" sqref="C2:C{G + 1}">'
           f'<formula1>"{conceptos}"</formula1></dataValidation></dataValidations>')
    resumen = [[(t, H) for t in ["Inmueble", "Cobrado en el año", "Gastos del año", "Rendimiento (cobrado menos gastos)"]]]
    for i, r in enumerate(range(first, last + 1), 2):
        resumen.append([(f'=IF(Cobros!A{r}="","",Cobros!A{r})', B),
                        (f'=IF(A{i}="","",Cobros!Q{r})', EUR),
                        (f'=IF(A{i}="","",SUMIF(Gastos!$B$2:$B${G + 1},A{i},Gastos!$D$2:$D${G + 1}))', EUR),
                        (f'=IF(A{i}="","",B{i}-C{i})', EUR)])
    rr = N + 2
    resumen.append([("Total", TOT), (f"=SUM(B2:B{rr - 1})", TOT), (f"=SUM(C2:C{rr - 1})", TOT), (f"=SUM(D2:D{rr - 1})", TOT)])
    resumen.append([])
    resumen.append([("Es una orientación: para la declaración de la Renta hay más gastos y reducciones. Consulte con su asesor.", WRAP)])
    ayuda = [[("Plantilla para controlar sus alquileres", TIT)], [],
             [("1. Hoja «Cobros»: escriba en cada fila un inmueble, su inquilino, la renta y el día de cobro. "
               "Cada mes, apunte lo que ha cobrado en la columna del mes. La plantilla suma lo cobrado y lo que falta.", WRAP)],
             [("2. Hoja «Gastos»: apunte cada gasto con su fecha, el inmueble (escrito igual que en «Cobros») y el concepto "
               "(IBI, comunidad, seguro, reparaciones…).", WRAP)],
             [("3. Hoja «Resumen para la Renta»: se rellena sola con lo cobrado y los gastos de cada inmueble. "
               "Pásesela a su asesor cuando haga la declaración.", WRAP)],
             [("La primera fila de «Cobros» y las dos de «Gastos» son un ejemplo: bórrelas o escriba encima.", WRAP)], [],
             [("¿Prefiere que se haga solo? La app Kobro le avisa de quién no ha pagado, calcula la subida del IPC, "
               "envía las facturas de luz y agua al inquilino y le prepara el informe para la Renta. Pruébela gratis en "
               + (PUBLIC_URL or "https://alquileres.klyp.es") + "/app?registro", WRAP)]]
    sheets = [("Cómo usarla", _sheet(ayuda, [110], freeze=False)),
              ("Cobros", _sheet(cobros, [28, 20, 13, 9] + [11] * 12 + [14, 15, 13])),
              ("Gastos", _sheet(gastos, [12, 28, 22, 13, 30], validations=val)),
              ("Resumen para la Renta", _sheet(resumen, [32, 18, 16, 30]))]
    styles = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
              '<styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
              '<numFmts count="2"><numFmt numFmtId="164" formatCode="#,##0.00 &quot;€&quot;"/><numFmt numFmtId="165" formatCode="dd/mm/yyyy"/></numFmts>'
              '<fonts count="4"><font><sz val="11"/><name val="Calibri"/></font><font><b/><sz val="11"/><name val="Calibri"/></font>'
              '<font><b/><sz val="11"/><color rgb="FFFFFFFF"/><name val="Calibri"/></font><font><b/><sz val="16"/><color rgb="FF2A3F9D"/><name val="Calibri"/></font></fonts>'
              '<fills count="4"><fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/></fill>'
              '<fill><patternFill patternType="solid"><fgColor rgb="FF2A3F9D"/><bgColor indexed="64"/></patternFill></fill>'
              '<fill><patternFill patternType="solid"><fgColor rgb="FFEAEEFB"/><bgColor indexed="64"/></patternFill></fill></fills>'
              '<borders count="2"><border><left/><right/><top/><bottom/><diagonal/></border>'
              '<border><left/><right/><top/><bottom style="thin"><color rgb="FFD5DAE5"/></bottom><diagonal/></border></borders>'
              '<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>'
              '<cellXfs count="9">'
              '<xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/>'
              '<xf numFmtId="0" fontId="2" fillId="2" borderId="0" xfId="0" applyFont="1" applyFill="1" applyAlignment="1"><alignment wrapText="1" vertical="center"/></xf>'
              '<xf numFmtId="164" fontId="0" fillId="0" borderId="1" xfId="0" applyNumberFormat="1" applyBorder="1"/>'
              '<xf numFmtId="164" fontId="1" fillId="3" borderId="0" xfId="0" applyNumberFormat="1" applyFont="1" applyFill="1"/>'
              '<xf numFmtId="0" fontId="1" fillId="0" borderId="1" xfId="0" applyFont="1" applyBorder="1"/>'
              '<xf numFmtId="0" fontId="3" fillId="0" borderId="0" xfId="0" applyFont="1"/>'
              '<xf numFmtId="165" fontId="0" fillId="0" borderId="1" xfId="0" applyNumberFormat="1" applyBorder="1"/>'
              '<xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0" applyAlignment="1"><alignment wrapText="1" vertical="top"/></xf>'
              '<xf numFmtId="0" fontId="0" fillId="0" borderId="1" xfId="0" applyBorder="1"/>'
              '</cellXfs><cellStyles count="1"><cellStyle name="Normal" xfId="0" builtinId="0"/></cellStyles></styleSheet>')
    wb_sheets = "".join(f'<sheet name="{_xml_text(n)}" sheetId="{i}" r:id="rId{i}"/>' for i, (n, _) in enumerate(sheets, 1))
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml",
                   '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                   '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
                   '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
                   '<Default Extension="xml" ContentType="application/xml"/>'
                   '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
                   '<Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>'
                   + "".join(f'<Override PartName="/xl/worksheets/sheet{i}.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
                             for i in range(1, len(sheets) + 1)) + '</Types>')
        z.writestr("_rels/.rels",
                   '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                   '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                   '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/>'
                   '</Relationships>')
        z.writestr("xl/workbook.xml",
                   '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                   '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
                   'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
                   f'<bookViews><workbookView activeTab="0"/></bookViews><sheets>{wb_sheets}</sheets><calcPr calcId="191029" fullCalcOnLoad="1"/></workbook>')
        z.writestr("xl/_rels/workbook.xml.rels",
                   '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                   '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                   + "".join(f'<Relationship Id="rId{i}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet{i}.xml"/>'
                             for i in range(1, len(sheets) + 1))
                   + f'<Relationship Id="rId{len(sheets) + 1}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/>'
                   '</Relationships>')
        z.writestr("xl/styles.xml", styles)
        for i, (_, xml) in enumerate(sheets, 1):
            z.writestr(f"xl/worksheets/sheet{i}.xml", xml)
    return buf.getvalue()


FEATURES = ("suministros", "impuestos", "facturas")
TRIAL_DAYS = 30
REF_DAYS = 60  # regalo por cada recomendación (para quien recomienda y para quien llega)
# Qué plan incluye cada cosa, para decirlo en el aviso de «Mejore su plan».
FEATURE_TEXT = {"suministros": "Las facturas de luz, agua y otros suministros",
                "impuestos": "El apartado Impuestos y el informe anual",
                "facturas": "Las facturas de alquiler"}


def trial_plan(con):
    """Plan que se prueba gratis al registrarse: el Básico o, si no existe, el segundo plan."""
    row = con.execute("SELECT id FROM plans WHERE name='Básico'").fetchone() or \
        con.execute("SELECT id FROM plans ORDER BY sort, id LIMIT 1 OFFSET 1").fetchone()
    return row["id"] if row else None


def start_trial(con, uid):
    pid = trial_plan(con)
    if pid:
        con.execute("UPDATE users SET trial_plan_id=?, trial_until=? WHERE id=?",
                    (pid, (date.today() + timedelta(days=TRIAL_DAYS)).isoformat(), uid))


def owner_plan(con, owner_id):
    """Plan efectivo de un propietario: el suyo o el de prueba si está en los días de prueba y es mejor,
    con su límite de inmuebles propio si el administrador le ha puesto uno. Los administradores no tienen límites."""
    u = con.execute("SELECT * FROM users WHERE id=?", (owner_id,)).fetchone()
    row = con.execute("SELECT * FROM plans WHERE id=?", (u["plan_id"],)).fetchone()
    out = plan_json(row)
    out["trialUntil"] = None
    if u["trial_until"] and u["trial_until"] >= date.today().isoformat() and u["trial_plan_id"]:
        tp = con.execute("SELECT * FROM plans WHERE id=?", (u["trial_plan_id"],)).fetchone()
        if tp and (tp["sort"], tp["id"]) > (row["sort"], row["id"]):
            out = dict(plan_json(tp), trialUntil=u["trial_until"], ownPlan=row["name"])
    out["ownPlanId"] = row["id"]
    if u["max_props"] is not None:
        out["maxProperties"] = u["max_props"]
    out["customLimit"] = u["max_props"] is not None
    g = pro_of(con, owner_id)
    if g:  # cliente de una gestoría: le cubre el plan de la gestoría
        gp = con.execute("SELECT * FROM plans WHERE id=?", (g["plan_id"],)).fetchone()
        out = dict(plan_json(gp), name="Incluido con " + (g["org_name"] or g["name"]), maxProperties=None, maxHelpers=None,
                   trialUntil=None, ownPlanId=row["id"], customLimit=False, gestoria=g["org_name"] or g["name"])
    if is_admin(u):
        out.update(name="Administrador (sin límites)", maxProperties=None, maxHelpers=None,
                   features={f: True for f in FEATURES}, customLimit=False, trialUntil=None)
    return out


def is_gestoria(u):
    """Cuenta de gestoría o de uno de sus empleados (trabajan con los clientes de la gestoría)."""
    return u["account_type"] in ("gestoria", "empleado")


def is_asesor(u):
    return u["account_type"] == "asesor"


STAFF_PERMS = PERMS + ("clientes",)


def pro_ctx(con, u):
    """(gestoría, permisos) de una cuenta de gestoría o de empleado. La gestoría tiene todos los permisos."""
    if u["account_type"] == "gestoria":
        return u, {k: True for k in STAFF_PERMS}
    if u["account_type"] == "empleado":
        r = con.execute("SELECT g.*, s.perms AS staff_perms FROM pro_staff s JOIN users g ON g.id=s.pro_id WHERE s.user_id=?", (u["id"],)).fetchone()
        if r:
            try:
                saved = json.loads(r["staff_perms"] or "{}")
            except ValueError:
                saved = {}
            return r, {k: bool(saved.get(k)) for k in STAFF_PERMS}
    return None, {}


def ref_code(con, u):
    """Código para recomendar Kobro (se crea la primera vez que se pide)."""
    if u["ref_code"]:
        return u["ref_code"]
    while True:
        code = "".join(secrets.choice(CODE_ALPHABET) for _ in range(6))
        if not con.execute("SELECT 1 FROM users WHERE ref_code=?", (code,)).fetchone():
            break
    con.execute("UPDATE users SET ref_code=? WHERE id=?", (code, u["id"]))
    return code


def give_months(con, uid, days):
    """Regalo de una recomendación: días del plan Básico (o se suman a la prueba que ya tenga)."""
    pid = trial_plan(con)
    u = con.execute("SELECT * FROM users WHERE id=?", (uid,)).fetchone()
    if not pid or not u or u["account_type"] in ("gestoria", "empleado", "asesor", "authorized"):
        return
    start = max(date.today(), date.fromisoformat(u["trial_until"])) if u["trial_until"] else date.today()
    con.execute("UPDATE users SET trial_plan_id=?, trial_until=? WHERE id=?", (pid, (start + timedelta(days=days)).isoformat(), uid))


def pro_active(u):
    """Una gestoría puede trabajar durante la prueba o si el superadmin ha marcado que paga."""
    return bool(u["pro_paid"]) or (u["trial_until"] or "") >= date.today().isoformat()


def pro_user_active(con, u):
    """Para la pausa: una cuenta de gestoría o de empleado trabaja si su gestoría está activa."""
    g, _ = pro_ctx(con, u)
    return bool(g) and pro_active(g)


def contact_email(con):
    row = con.execute("SELECT value FROM settings WHERE key='contact_email'").fetchone()
    return (row["value"] if row else "") or PRIVACY["email"] or SUPPORT_CONTACT


def paused_msg(con):
    c = contact_email(con)
    return ("Su periodo de prueba de 30 días ha terminado y la cuenta está en pausa. No se ha borrado nada. "
            "Para seguir usando Kobro, hable con el administrador de la app" + (f": {c}" if c else "") + ".")


def pro_of(con, owner_id):
    """Gestoría activa que lleva a este propietario (su plan le cubre), o None."""
    g = con.execute("SELECT u.* FROM pro_clients c JOIN users u ON u.id=c.pro_id WHERE c.owner_id=? AND c.ended_at IS NULL "
                    "ORDER BY c.id DESC LIMIT 1", (owner_id,)).fetchone()
    return g if g and pro_active(g) else None


def pro_link(con, owner_id):
    return con.execute("SELECT * FROM pro_clients WHERE owner_id=? AND ended_at IS NULL ORDER BY id DESC LIMIT 1", (owner_id,)).fetchone()


def pro_usage(con, pro_id):
    return con.execute("SELECT COUNT(*) FROM properties p JOIN pro_clients c ON c.owner_id=p.owner_id "
                       "WHERE c.pro_id=? AND c.ended_at IS NULL AND p.archived=0", (pro_id,)).fetchone()[0]


def need_feature(con, owner_id, feat):
    plan = owner_plan(con, owner_id)
    if not plan["features"][feat]:
        raise ApiError(403, f"{FEATURE_TEXT[feat]} no están en el plan {plan['name']}. Para usarlas, mejore su plan.", "plan:" + feat)
    return plan


class PdfDoc:
    """PDF A4 con texto, líneas y rectángulos de color, de una o varias páginas, sin librerías. Texto en WinAnsi (acentos y €)."""

    def __init__(self):
        self.pages = [[]]
        self.images = []

    def image(self, jpg, x, y, max_w, max_h):
        """Pone una imagen JPEG (por ejemplo, el logo de la gestoría) ajustada a la caja indicada, abajo a la izquierda en (x, y)."""
        size = jpeg_size(jpg)
        if not size:
            return 0
        pw, ph, comps = size
        k = min(max_w / pw, max_h / ph)
        w, h = pw * k, ph * k
        self.images.append((jpg, pw, ph, comps))
        self.ops.append(b"q %.1f 0 0 %.1f %.1f %.1f cm /Im%d Do Q" % (w, h, x, y + (max_h - h) / 2, len(self.images) - 1))
        return w

    @property
    def ops(self):
        return self.pages[-1]

    def new_page(self):
        self.pages.append([])

    @staticmethod
    def _s(t):
        b = str(t).encode("cp1252", "replace")
        return b.replace(b"\\", b"\\\\").replace(b"(", b"\\(").replace(b")", b"\\)")

    def text(self, x, y, t, size=10, bold=False, right=False, color=None, center=False):
        w = len(str(t)) * size * 0.5  # ancho aproximado de Helvetica
        if right:
            x -= w
        elif center:
            x -= w / 2
        col = b"%.3f %.3f %.3f rg " % color if color else b""
        self.ops.append(b"BT " + col + b"/F%d %d Tf %.1f %.1f Td (" % (2 if bold else 1, size, x, y) + self._s(t) + b") Tj ET" +
                        (b" 0 g" if color else b""))

    def line(self, x1, y1, x2, y2, w=0.5, color=None):
        col = b"%.3f %.3f %.3f RG " % color if color else b""
        self.ops.append(col + b"%.1f w %.1f %.1f m %.1f %.1f l S" % (w, x1, y1, x2, y2) + (b" 0 G" if color else b""))

    def rect(self, x, y, w, h, color):
        self.ops.append(b"%.3f %.3f %.3f rg %.1f %.1f %.1f %.1f re f 0 g" % (color + (x, y, w, h)))

    def bytes(self):
        n = len(self.pages)
        objs = [b"<< /Type /Catalog /Pages 2 0 R >>",
                b"<< /Type /Pages /Kids [" + b" ".join(b"%d 0 R" % (5 + 2 * i) for i in range(n)) + b"] /Count %d >>" % n,
                b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>",
                b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold /Encoding /WinAnsiEncoding >>"]
        first_img = 5 + 2 * n
        xobj = b" /XObject << " + b" ".join(b"/Im%d %d 0 R" % (k, first_img + k) for k in range(len(self.images))) + b" >>" if self.images else b""
        for i, ops in enumerate(self.pages):
            content = b"\n".join(ops)
            objs.append(b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Resources << /Font << /F1 3 0 R /F2 4 0 R >>" + xobj +
                        b" >> /Contents %d 0 R >>" % (6 + 2 * i))
            objs.append(b"<< /Length %d >>\nstream\n" % len(content) + content + b"\nendstream")
        for jpg, pw, ph, comps in self.images:
            cs = {1: b"/DeviceGray", 4: b"/DeviceCMYK"}.get(comps, b"/DeviceRGB")
            objs.append(b"<< /Type /XObject /Subtype /Image /Width %d /Height %d /ColorSpace " % (pw, ph) + cs +
                        b" /BitsPerComponent 8 /Filter /DCTDecode /Length %d >>\nstream\n" % len(jpg) + jpg + b"\nendstream")
        out, offs = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n"), []
        for i, o in enumerate(objs, 1):
            offs.append(len(out))
            out += b"%d 0 obj\n" % i + o + b"\nendobj\n"
        xref = len(out)
        out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objs) + 1)
        out += b"".join(b"%010d 00000 n \n" % o for o in offs)
        out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objs) + 1, xref)
        return bytes(out)


def jpeg_size(jpg):
    """(ancho, alto, componentes) de un JPEG, o None si no lo es."""
    if not jpg.startswith(b"\xff\xd8"):
        return None
    i = 2
    while i + 9 < len(jpg):
        if jpg[i] != 0xFF:
            return None
        marker = jpg[i + 1]
        seg = int.from_bytes(jpg[i + 2:i + 4], "big")
        if marker in (0xC0, 0xC1, 0xC2):
            return int.from_bytes(jpg[i + 7:i + 9], "big"), int.from_bytes(jpg[i + 5:i + 7], "big"), jpg[i + 9]
        i += 2 + seg
    return None


def brand_of(con, owner_id):
    """(nombre, logo JPEG o None) de la gestoría que lleva a este propietario, para los PDF."""
    g = pro_of(con, owner_id)
    if not g:
        return None
    jpg = None
    if g["org_logo"]:
        try:
            with open(os.path.join(UPLOADS, g["org_logo"]), "rb") as f:
                jpg = f.read()
        except OSError:
            jpg = None
    return (g["org_name"] or g["name"], jpg)


# ---------- facturas de alquiler ----------
def eur_txt(cents):
    return f"{cents / 100:,.2f}".replace(",", " ").replace(".", ",").replace(" ", ".") + " €"


MESES = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre", "octubre", "noviembre", "diciembre"]


def invoice_ref(inv):
    return f"{inv['year']}-{inv['series']}-{inv['number']:04d}"


FISCAL = ("street", "number", "zip", "town", "city", "province", "phone", "email", "iban")


def owner_address(o):
    """Líneas de la dirección fiscal del propietario a partir de los campos separados."""
    l1 = ", ".join(x for x in [o["fiscal_street"], o["fiscal_number"]] if x)
    lugar = o["fiscal_town"] + (f" ({o['fiscal_city']})" if o["fiscal_city"] and o["fiscal_city"] != o["fiscal_town"] else "")
    l2 = " ".join(x for x in [o["fiscal_zip"], lugar] if x)
    l3 = o["fiscal_province"] if o["fiscal_province"] and o["fiscal_province"] not in (o["fiscal_town"], o["fiscal_city"]) else ""
    l4 = " · ".join(x for x in [o["fiscal_phone"], o["fiscal_email"]] if x)
    return [x for x in (l1, l2, l3, l4) if x]


def iban_ok(iban):
    """Comprueba el dígito de control de un IBAN (norma ISO 13616)."""
    if not re.fullmatch(r"[A-Z]{2}\d{2}[A-Z0-9]{10,30}", iban):
        return False
    n = "".join(str(int(ch, 36)) for ch in iban[4:] + iban[:4])
    return int(n) % 97 == 1


def iban_fmt(iban):
    return " ".join(iban[i:i + 4] for i in range(0, len(iban), 4))


def invoice_pdf(inv, owner, c, prop, days, brand=None):
    """PDF de la factura de alquiler."""
    d = PdfDoc()
    if brand:
        x = 60 + d.image(brand[1], 60, 40, 90, 30) + (10 if brand[1] else 0)
        d.text(x, 51, "Gestionado por " + brand[0], 8, color=(0.35, 0.39, 0.46))
    d.text(60, 780, "FACTURA", 22, True)
    d.text(535, 786, "Nº " + invoice_ref(inv), 11, True, right=True)
    fecha = date.fromisoformat(inv["issue_date"])
    d.text(535, 770, f"Fecha: {fecha.day:02d}/{fecha.month:02d}/{fecha.year}", 10, False, right=True)
    d.line(60, 755, 535, 755, 1)
    d.text(60, 735, "EMISOR (ARRENDADOR)", 9, True)
    d.text(300, 735, "DESTINATARIO (ARRENDATARIO)", 9, True)
    izq = [owner["fiscal_name"], "NIF: " + owner["fiscal_nif"]] + owner_address(owner)
    der = [c["tenant"], "NIF: " + (c["tenant_nif"] or "—"), c["tenant_address"] or prop["address"]]
    for i, t in enumerate(izq):
        d.text(60, 718 - i * 15, t[:48], 10)
    for i, t in enumerate(der):
        d.text(300, 718 - i * 15, t[:48], 10)
    y = 640
    d.text(60, y, "CONCEPTO", 9, True)
    d.text(535, y, "IMPORTE", 9, True, right=True)
    d.line(60, y - 6, 535, y - 6)
    periodo = f"{MESES[inv['ym'] % 12]} de {inv['ym'] // 12}" + (f" ({days} días)" if days else "")
    d.text(60, y - 24, f"Alquiler de {prop['address']}"[:70], 10)
    d.text(60, y - 38, f"Mensualidad de {periodo}", 10)
    d.text(535, y - 24, eur_txt(inv["base"]), 10, False, right=True)
    y -= 80
    filas = [("Base imponible", eur_txt(inv["base"]), False)]
    if inv["iva"]:
        filas.append((f"IVA {inv['iva_pct']:g} %", eur_txt(inv["iva"]), False))
    if inv["irpf"]:
        filas.append((f"Retención IRPF {inv['irpf_pct']:g} %", "-" + eur_txt(inv["irpf"]), False))
    filas.append(("TOTAL A PAGAR", eur_txt(inv["total"]), True))
    d.line(320, y + 14, 535, y + 14)
    for i, (k, v, bold) in enumerate(filas):
        d.text(330, y - i * 18, k, 11 if bold else 10, bold)
        d.text(535, y - i * 18, v, 11 if bold else 10, bold, right=True)
    if owner["fiscal_iban"]:
        d.text(60, 150, "Forma de pago: transferencia bancaria a la cuenta " + iban_fmt(owner["fiscal_iban"]), 9)
    if not inv["iva"]:
        d.text(60, 120, "Operación exenta de IVA: arrendamiento de vivienda (art. 20.Uno.23º de la Ley 37/1992 del IVA).", 8)
    return d.bytes()


def issue_invoice(con, c, ym, today=None):
    """Emite (o devuelve, si ya existe) la factura de un mes de un contrato. Numeración correlativa por propietario, serie y año."""
    old = con.execute("SELECT * FROM rent_invoices WHERE contract_id=? AND ym=?", (c["id"], ym)).fetchone()
    if old:
        return old
    prop = con.execute("SELECT * FROM properties WHERE id=?", (c["property_id"],)).fetchone()
    owner = con.execute("SELECT * FROM users WHERE id=?", (prop["owner_id"],)).fetchone()
    if not owner["fiscal_name"] or not owner["fiscal_nif"]:
        raise ApiError(400, "Para emitir facturas, rellene antes sus datos fiscales en Cuenta → «Datos para las facturas».")
    if not c["tenant_nif"]:
        raise ApiError(400, f"Falta el NIF de {c['tenant']}: añádalo en los datos del inquilino.")
    today = today or date.today()
    rr = con.execute("SELECT * FROM rents WHERE contract_id=? ORDER BY from_ym", (c["id"],)).fetchall()
    o = con.execute("SELECT amount FROM month_amounts WHERE contract_id=? AND ym=?", (c["id"], ym)).fetchone()
    base, iva, irpf, total = tax_split(base_of(c, rr, ym, o["amount"] if o else None), c)
    days = month_info(c, rr, ym, prop["due_day"])[1]
    series = owner["invoice_series"] or "A"
    number = con.execute("SELECT COALESCE(MAX(number), 0) + 1 FROM rent_invoices WHERE owner_id=? AND series=? AND year=?",
                         (owner["id"], series, today.year)).fetchone()[0]
    inv = {"ym": ym, "series": series, "year": today.year, "number": number, "issue_date": today.isoformat(),
           "base": base, "iva_pct": c["iva_pct"] or 0, "iva": iva, "irpf_pct": c["irpf_pct"] or 0, "irpf": irpf, "total": total}
    name = secrets.token_hex(16) + ".pdf"
    with open(os.path.join(UPLOADS, name), "wb") as f:
        f.write(invoice_pdf(inv, owner, c, prop, days, brand_of(con, owner["id"])))
    iid = con.execute(
        "INSERT INTO rent_invoices(owner_id, contract_id, ym, series, year, number, issue_date, base, iva_pct, iva, irpf_pct, irpf, total, file, created_at) "
        "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (owner["id"], c["id"], ym, series, today.year, number, inv["issue_date"], base, inv["iva_pct"], iva, inv["irpf_pct"], irpf, total,
         name, today.isoformat())).lastrowid
    return con.execute("SELECT * FROM rent_invoices WHERE id=?", (iid,)).fetchone()


def email_invoice(con, inv):
    """Envía la factura de alquiler al correo del inquilino. Anota el resultado en la factura."""
    c = con.execute("SELECT * FROM contracts WHERE id=?", (inv["contract_id"],)).fetchone()
    prop = con.execute("SELECT * FROM properties WHERE id=?", (c["property_id"],)).fetchone()
    owner = con.execute("SELECT * FROM users WHERE id=?", (inv["owner_id"],)).fetchone()
    try:
        cfg = smtp_config(con)
        if not smtp_ready(cfg):
            raise ApiError(400, "El envío de correos no está configurado.")
        if not c["email"]:
            raise ApiError(400, f"No tiene apuntado el correo de {c['tenant']}.")
        with open(os.path.join(UPLOADS, inv["file"]), "rb") as f:
            pdf = f.read()
        mes = f"{MESES[inv['ym'] % 12]} de {inv['ym'] // 12}"
        subject, body = render(con, "alquiler_correo", {
            "nombre": c["tenant"].split()[0], "inquilino": c["tenant"], "direccion": prop["address"], "inmueble": prop["alias"] or prop["address"],
            "propietario": owner["fiscal_name"] or owner["name"], "numero": invoice_ref(inv), "mes": mes, "total": eur_txt(inv["total"])})
        send_mail(cfg, c["email"], subject, body, pdf, f"factura-{invoice_ref(inv)}.pdf")
    except ApiError as e:
        con.execute("UPDATE rent_invoices SET email_error=? WHERE id=?", (e.msg, inv["id"]))
        raise
    con.execute("UPDATE rent_invoices SET emailed_at=?, email_error=NULL WHERE id=?", (date.today().isoformat(), inv["id"]))
    return c["email"]


def auto_invoices(today=None):
    """Tarea automática: emite y envía las facturas de los contratos con facturación automática cuyo día ya ha llegado este mes."""
    today = today or date.today()
    ym = today.year * 12 + today.month - 1
    con = db()
    done = 0
    try:
        rows = con.execute(
            "SELECT c.* FROM contracts c JOIN properties p ON p.id=c.property_id JOIN users u ON u.id=p.owner_id "
            "WHERE c.auto_invoice=1 AND p.archived=0 AND u.blocked=0 AND c.invoice_day<=? AND c.start_date<=? "
            "AND (c.end_date IS NULL OR c.end_date>=?) AND u.fiscal_name<>'' AND u.fiscal_nif<>'' AND c.tenant_nif<>'' "
            "AND NOT EXISTS (SELECT 1 FROM rent_invoices i WHERE i.contract_id=c.id AND i.ym=?)",
            (today.day, today.isoformat(), f"{today.year:04d}-{today.month:02d}-01", ym)).fetchall()
        allowed = {}
        for c in rows:
            owner = con.execute("SELECT owner_id FROM properties WHERE id=?", (c["property_id"],)).fetchone()["owner_id"]
            if owner not in allowed:
                allowed[owner] = owner_plan(con, owner)["features"]["facturas"]
            if not allowed[owner]:
                continue
            try:
                inv = issue_invoice(con, c, ym, today)
                con.commit()
                try:
                    email_invoice(con, inv)
                except ApiError:
                    pass  # el error queda anotado en la factura
                con.commit()
                done += 1
            except Exception:
                con.rollback()
                traceback.print_exc()
    finally:
        con.close()
    return done


def scheduler():
    ultimo_push = 0
    while True:
        if time.time() - ultimo_push > 600:
            ultimo_push = time.time()
            try:
                push_retrasos()
            except Exception:
                traceback.print_exc()
        try:
            auto_invoices()
        except Exception:
            traceback.print_exc()
        try:
            con = db()
            try:
                ipc_data(con)
            finally:
                con.close()
        except Exception:
            traceback.print_exc()
        time.sleep(600)


# ---------- informe anual ----------
AZUL, VERDE, ROJO, GRIS, CLARO, TINTA = (0.165, 0.247, 0.616), (0.114, 0.42, 0.243), (0.68, 0.16, 0.13), (0.35, 0.39, 0.46), (0.91, 0.93, 0.96), (0.09, 0.12, 0.18)


def annual_report(st, owner, year, utils, invs, brand=None):
    """Genera el PDF del informe anual a partir del estado de la cartera (el mismo que ve la app)."""
    today = date.fromisoformat(st["today"])
    now = today.year * 12 + today.month - 1
    y0, y1 = year * 12, min(year * 12 + 11, now)
    meses = list(range(y0, y1 + 1)) if y1 >= y0 else []
    c = lambda v: int(round(v * 100))
    prev, cob = {ym: 0 for ym in range(y0, y0 + 12)}, {ym: 0 for ym in range(y0, y0 + 12)}
    metodo = {"efectivo": 0, "banco": 0, "": 0}
    filas, deuda, acu_year, vencido = [], 0, 0, 0
    ocup_total = ocup_si = 0
    for p in st["properties"]:
        fp = {"name": p["alias"] or p["address"], "prev": 0, "cob": 0, "pend": 0, "meses": 0, "sf": 0, "sc": 0}
        con_inq = set()
        for ct in p["contracts"]:
            for a in ct["agreements"]:
                pagado = sum(c(x["amount"]) for x in a["payments"])
                deuda += max(0, c(a["total"]) - pagado)
                acu_year += sum(c(x["amount"]) for x in a["payments"] if x["paidOn"][:4] == str(year))
            for mo in ct["months"]:
                falta = max(0, c(mo["rent"]) - c(mo["paid"]))
                vence = mo["ym"] < now or (mo["ym"] == now and mo["due"] <= today.day)
                if not mo["agreementId"] and falta and vence:
                    deuda += falta
                if not (y0 <= mo["ym"] <= y1):
                    continue
                con_inq.add(mo["ym"])
                if mo["agreementId"]:
                    continue
                prev[mo["ym"]] += c(mo["rent"])
                fp["prev"] += c(mo["rent"])
                for x in mo["receipts"]:
                    cob[mo["ym"]] += c(x["amount"])
                    fp["cob"] += c(x["amount"])
                    metodo[x["method"] if x["method"] in metodo else ""] += c(x["amount"])
                if vence:
                    fp["pend"] += falta
                    vencido += falta
        fp["meses"] = len(con_inq)
        ocup_si += len(con_inq)
        ocup_total += len(meses)
        for u in utils:
            if u["property_id"] == p["id"]:
                fp["sf"] += u["amount"]
                fp["sc"] += u["amount"] if u["paid_on"] else 0
                if u["paid_on"]:
                    metodo[u["paid_method"] if u["paid_method"] in metodo else ""] += u["amount"]
        filas.append(fp)
    for u in st["utilities"]:
        if not u["paidOn"] and not u["agreementId"]:
            deuda += c(u["amount"])
    t_prev, t_cob = sum(prev.values()), sum(cob.values())
    s_fact, s_cob = sum(u["amount"] for u in utils), sum(u["amount"] for u in utils if u["paid_on"])
    tasa = round(t_cob * 100 / t_prev) if t_prev else 0
    ocup = round(ocup_si * 100 / ocup_total) if ocup_total else 0

    d = PdfDoc()
    d.rect(0, 772, 595, 70, AZUL)
    d.text(40, 810, f"Informe anual {year}", 22, True, color=(1, 1, 1))
    titular = owner["fiscal_name"] or owner["name"]
    d.text(40, 788, f"{titular} · generado el {today.day:02d}/{today.month:02d}/{today.year}"
           + (f" · datos hasta {MESES[today.month - 1]}" if year == today.year else ""), 10, color=(0.85, 0.89, 1))
    if brand:  # la gestoría que lleva los alquileres: logo en un recuadro blanco y su nombre
        if brand[1]:
            d.rect(435, 780, 120, 52, (1, 1, 1))
            d.image(brand[1], 441, 784, 108, 44)
        d.text(555, 760, "Preparado por " + brand[0][:50], 8, right=True, color=GRIS)
    kpis = [("Alquiler previsto", eur_txt(t_prev), TINTA), ("Alquiler cobrado", eur_txt(t_cob), VERDE),
            ("Alquiler pendiente", eur_txt(vencido), ROJO if vencido else TINTA), ("Tasa de cobro", f"{tasa} %", TINTA),
            ("Suministros facturados", eur_txt(s_fact), TINTA), ("Suministros cobrados", eur_txt(s_cob), VERDE),
            ("Deuda total hoy", eur_txt(deuda), ROJO if deuda else TINTA), ("Ocupación", f"{ocup} %", TINTA)]
    for i, (k, v, col) in enumerate(kpis):
        x, y = 40 + (i % 4) * 130, 690 - (i // 4) * 70
        d.rect(x, y, 122, 60, CLARO)
        d.text(x + 10, y + 42, k, 8, color=GRIS)
        d.text(x + 10, y + 16, v, 13, True, color=col)
    # gráfico de barras: previsto y cobrado por mes
    d.text(40, 590, "Alquiler mes a mes: previsto y cobrado", 12, True)
    gx, gy, gw, gh = 70, 390, 485, 180
    top = max(list(prev.values()) + list(cob.values()) + [1])
    for k in range(3):
        yy = gy + gh * k / 2
        d.line(gx, yy, gx + gw, yy, 0.3, color=(0.8, 0.82, 0.86))
        d.text(gx - 6, yy - 3, eur_txt(round(top * k / 2)).replace(",00", ""), 7, right=True, color=GRIS)
    paso = gw / 12
    for i in range(12):
        ym = y0 + i
        bx = gx + i * paso + paso * 0.15
        hp, hc = gh * prev[ym] / top, gh * cob[ym] / top
        d.rect(bx, gy, paso * 0.33, hp, (0.75, 0.79, 0.9))
        d.rect(bx + paso * 0.36, gy, paso * 0.33, hc, VERDE)
        d.text(gx + i * paso + paso / 2, gy - 14, MESES[i][:3], 8, center=True, color=GRIS if ym <= now else (0.7, 0.7, 0.7))
    d.rect(gx, gy - 34, 10, 8, (0.75, 0.79, 0.9)); d.text(gx + 14, gy - 33, "Previsto", 8, color=GRIS)
    d.rect(gx + 80, gy - 34, 10, 8, VERDE); d.text(gx + 94, gy - 33, "Cobrado", 8, color=GRIS)
    # forma de cobro
    d.text(40, 318, "Cómo se ha cobrado (alquiler y suministros)", 12, True)
    tot_m = sum(metodo.values()) or 1
    x = 40
    for k, col, lbl in (("banco", AZUL, "Banco"), ("efectivo", VERDE, "Efectivo"), ("", (0.7, 0.72, 0.76), "Sin indicar")):
        w = 515 * metodo[k] / tot_m
        if w > 0:
            d.rect(x, 285, w, 18, col)
            x += w
    for i, (k, lbl) in enumerate((("banco", "Banco"), ("efectivo", "Efectivo"), ("", "Sin indicar"))):
        d.text(40 + i * 175, 268, f"{lbl}: {eur_txt(metodo[k])} ({round(metodo[k] * 100 / tot_m) if sum(metodo.values()) else 0} %)", 9, color=GRIS)
    # resumen económico
    d.text(40, 232, "Resumen económico del año", 12, True)
    lineas = [("Cobrado de alquileres", t_cob), ("Cobrado de suministros", s_cob), ("Cobrado de cuotas de acuerdos de pago", acu_year),
              ("TOTAL COBRADO EN EL AÑO", t_cob + s_cob + acu_year), ("Pendiente de cobro del año (alquileres vencidos)", vencido),
              ("Deuda total pendiente hoy (alquileres, suministros y acuerdos, todos los años)", deuda)]
    for i, (k, v) in enumerate(lineas):
        yy = 210 - i * 17
        bold = k.startswith("TOTAL")
        if bold:
            d.line(40, yy + 12, 555, yy + 12, 0.5)
        d.text(40, yy, k, 10, bold)
        d.text(555, yy, eur_txt(v), 10, bold, right=True)
    if invs[0]:
        d.text(40, 92, f"Facturas de alquiler emitidas: {invs[0]} · base {eur_txt(invs[1])} · IVA {eur_txt(invs[2])} · "
               f"retenciones {eur_txt(invs[3])} · total {eur_txt(invs[4])}", 9, color=GRIS)
    d.text(40, 60, "Este informe no incluye gastos del propietario (IBI, comunidad, seguros, reparaciones, hipoteca...), porque la app no los registra.", 8, color=GRIS)
    d.text(40, 48, "La tasa de cobro compara lo cobrado con lo previsto de los meses del año ya vencidos; los meses en acuerdo de pago van aparte.", 8, color=GRIS)

    # página 2: por inmueble
    def cabecera():
        d.text(40, 800, f"Informe anual {year} · por inmueble", 16, True, color=AZUL)
        cols = [("Inmueble", 40, False), ("Meses", 250, True), ("Previsto", 320, True), ("Cobrado", 390, True), ("Pendiente", 460, True), ("Suministros", 555, True)]
        for t, xx, r in cols:
            d.text(xx, 770, t, 9, True, right=r, color=GRIS)
        d.line(40, 764, 555, 764, 0.5)
    d.new_page()
    cabecera()
    y = 748
    for f in filas + [{"name": "TOTAL", "meses": None, "prev": sum(f["prev"] for f in filas), "cob": sum(f["cob"] for f in filas),
                       "pend": sum(f["pend"] for f in filas), "sf": sum(f["sf"] for f in filas), "sc": 0}]:
        if y < 60:
            d.new_page(); cabecera(); y = 748
        tot = f["name"] == "TOTAL"
        if tot:
            d.line(40, y + 12, 555, y + 12, 0.5)
        d.text(40, y, f["name"][:38], 9, tot)
        if f["meses"] is not None:
            d.text(250, y, f"{f['meses']} de {len(meses)}", 9, right=True)
        d.text(320, y, eur_txt(f["prev"]), 9, tot, right=True)
        d.text(390, y, eur_txt(f["cob"]), 9, tot, right=True, color=VERDE)
        d.text(460, y, eur_txt(f["pend"]), 9, tot, right=True, color=ROJO if f["pend"] else None)
        d.text(555, y, eur_txt(f["sf"]), 9, tot, right=True)
        y -= 18
    return d.bytes()


# ---------- lectura de facturas con IA ----------
AI_MODELS = {"gemini": "gemini-2.5-flash", "openai": "gpt-4.1-mini", "claude": "claude-opus-5-5"}
AI_NAMES = {"gemini": "Gemini (Google)", "openai": "ChatGPT (OpenAI)", "claude": "Claude (Anthropic)"}
AI_FIELDS = {"tipo": "luz, agua u otro", "concepto": "de qué es si no es luz ni agua (gas, comunidad, basuras...); vacío si es luz o agua",
             "importe_total": "importe TOTAL a pagar de la factura, impuestos incluidos, como número con punto decimal",
             "fecha_factura": "fecha de emisión de la factura en formato AAAA-MM-DD",
             "periodo": "periodo facturado, tal como aparece", "direccion_suministro": "dirección del punto de suministro",
             "empresa": "empresa que emite la factura"}
AI_PROMPT = ("Eres un asistente que lee facturas españolas de suministros (luz, agua, gas...). Lee el PDF adjunto y devuelve SOLO un objeto JSON "
             "con exactamente estas claves: " + "; ".join(f"«{k}»: {v}" for k, v in AI_FIELDS.items()) +
             ". Si un dato no aparece, deja el texto vacío (o 0 en el importe). No inventes datos.")
AI_SCHEMA = {"type": "object", "additionalProperties": False, "required": list(AI_FIELDS),
             "properties": {k: ({"type": "number"} if k == "importe_total" else
                                {"type": "string", "enum": ["luz", "agua", "otro"]} if k == "tipo" else {"type": "string"})
                            for k in AI_FIELDS}}
# Modelos de Claude que admiten el respaldo automático del servidor si el modelo rechaza la petición.
CLAUDE_FALLBACK_MODELS = ("claude-opus-5-5", "claude-sonnet-5-5", "claude-fable-5-2", "claude-fable-5-1", "claude-opus-5")


def ai_config(con):
    cfg = {"provider": "", "key": "", "model": ""}
    for r in con.execute("SELECT key, value FROM settings WHERE key LIKE 'ai_%'"):
        cfg[r["key"][3:]] = r["value"]
    return cfg


def ai_ready(cfg):
    return cfg["provider"] in AI_MODELS and bool(cfg["key"])


def _post_json(url, headers, body, provider):
    req = urllib.request.Request(url, data=json.dumps(body).encode("utf-8"), method="POST",
                                 headers=dict(headers, **{"Content-Type": "application/json"}))
    try:
        with urllib.request.urlopen(req, timeout=90) as r:
            return json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        try:
            msg = (json.loads(e.read().decode("utf-8")).get("error") or {}).get("message", "")
        except (ValueError, AttributeError):
            msg = ""
        if e.code in (401, 403):
            raise ApiError(502, f"{AI_NAMES[provider]} no acepta la clave API. Revísela en el panel de administración.")
        if e.code == 429:
            raise ApiError(502, f"{AI_NAMES[provider]} ha llegado a su límite de uso. Pruebe más tarde o revise su plan.")
        raise ApiError(502, f"{AI_NAMES[provider]} ha devuelto un error ({e.code}). {msg[:200]}".strip())
    except (urllib.error.URLError, OSError, ValueError) as e:
        raise ApiError(502, f"No se ha podido conectar con {AI_NAMES[provider]}: {str(e)[:150]}")


def _json_in(txt):
    """Saca el objeto JSON de la respuesta (por si viene con texto o ``` alrededor)."""
    a, b = txt.find("{"), txt.rfind("}")
    try:
        return json.loads(txt[a:b + 1]) if a >= 0 and b > a else {}
    except ValueError:
        return {}


def ai_read_pdf(cfg, pdf):
    """Envía el PDF al proveedor elegido y devuelve los datos de la factura ya limpios."""
    p, key, model = cfg["provider"], cfg["key"], cfg["model"] or AI_MODELS.get(cfg["provider"], "")
    b64 = base64.b64encode(pdf).decode("ascii")
    if p == "gemini":
        out = _post_json(f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
                         {"x-goog-api-key": key},
                         {"contents": [{"parts": [{"inline_data": {"mime_type": "application/pdf", "data": b64}}, {"text": AI_PROMPT}]}],
                          "generationConfig": {"responseMimeType": "application/json"}}, p)
        txt = "".join(part.get("text", "") for c in out.get("candidates", [])[:1] for part in c.get("content", {}).get("parts", []))
    elif p == "openai":
        out = _post_json("https://api.openai.com/v1/responses", {"Authorization": f"Bearer {key}"},
                         {"model": model, "text": {"format": {"type": "json_object"}},
                          "input": [{"role": "user", "content": [
                              {"type": "input_file", "filename": "factura.pdf", "file_data": "data:application/pdf;base64," + b64},
                              {"type": "input_text", "text": AI_PROMPT}]}]}, p)
        txt = "".join(c.get("text", "") for o in out.get("output", []) for c in (o.get("content") or []) if c.get("type") == "output_text")
    elif p == "claude":
        headers = {"x-api-key": key, "anthropic-version": "2026-10-21"}
        body = {"model": model, "max_tokens": 4000,
                "output_config": {"effort": "low", "format": {"type": "json_schema", "schema": AI_SCHEMA}},
                "messages": [{"role": "user", "content": [
                    {"type": "document", "source": {"type": "base64", "media_type": "application/pdf", "data": b64}},
                    {"type": "text", "text": AI_PROMPT}]}]}
        if model in CLAUDE_FALLBACK_MODELS:
            headers["anthropic-beta"] = "server-side-fallback-2026-07-01"
            body["fallbacks"] = "default"
        out = _post_json("https://api.anthropic.com/v1/messages", headers, body, p)
        if out.get("stop_reason") == "refusal":
            raise ApiError(502, "Claude no ha querido leer este documento. Rellene los datos a mano.")
        txt = "".join(c.get("text", "") for c in out.get("content", []) if c.get("type") == "text")
    else:
        raise ApiError(400, "La IA no está configurada.")
    d = _json_in(txt)
    if not d:
        raise ApiError(502, f"{AI_NAMES[p]} no ha devuelto datos legibles. Rellene los datos a mano.")
    kind = str(d.get("tipo") or "").lower().strip()
    kind = kind if kind in KINDS else "otro"
    try:
        amount = round(float(str(d.get("importe_total") or 0).replace(",", ".")), 2)
    except ValueError:
        amount = 0
    when = str(d.get("fecha_factura") or "").strip()[:10]
    try:
        when = date.fromisoformat(when).isoformat()
    except ValueError:
        when = ""
    return {"kind": kind, "label": str(d.get("concepto") or "").strip()[:40] if kind == "otro" else "",
            "amount": amount if amount > 0 else None, "billDate": when, "period": str(d.get("periodo") or "")[:80],
            "address": str(d.get("direccion_suministro") or "")[:160], "company": str(d.get("empresa") or "")[:80]}


def _palabras(t):
    t = unicodedata.normalize("NFKD", str(t).lower())
    t = "".join(ch for ch in t if not unicodedata.combining(ch))
    return {w for w in re.findall(r"[a-z0-9]+", t) if len(w) > 1 and w not in ("de", "la", "el", "del", "calle", "c", "av", "avda", "avenida", "plaza", "pl")}


def guess_property(props, address):
    """Inmueble cuya dirección se parece más a la de la factura (o None si ninguno se parece lo suficiente)."""
    w = _palabras(address)
    best, score = None, 0.0
    for p in props:
        pw = _palabras(p["address"])
        if not pw or not w:
            continue
        sc = len(w & pw) / len(pw)
        if sc > score:
            best, score = p["id"], sc
    return best if score >= 0.5 else None


def plan_json(p):
    return {"id": p["id"], "name": p["name"], "price": p["price"], "priceYear": p["price_year"],
            "maxProperties": p["max_properties"], "maxHelpers": p["max_helpers"],
            "features": {f: bool(p["f_" + f]) for f in FEATURES}}


def is_admin(u):
    return bool(u["is_admin"]) or u["phone"] in ADMIN_PHONES


def login_id(raw):
    """Identificador de acceso: el móvil o, en las cuentas de administrador creadas por consola, un correo."""
    raw = str(raw or "").strip().lower()
    return raw[:120] if re.fullmatch(EMAIL_RE, raw) else norm_phone(raw)


def create_admin(email, pin):
    """python server.py crear-admin correo clave  ->  crea esa cuenta de administrador (o le cambia la clave)."""
    ident = login_id(email)
    if "@" not in ident:
        raise SystemExit("Escriba un correo válido.")
    if not 6 <= len(pin) <= 100:
        raise SystemExit("La clave debe tener al menos 6 números o letras.")
    init_db()
    con = db()
    today = date.today().isoformat()
    row = con.execute("SELECT id FROM users WHERE email=? OR phone=?", (ident, ident)).fetchone()
    if row:
        con.execute("UPDATE users SET pass_hash=?, is_admin=1, blocked=0, activated_at=COALESCE(activated_at, ?) WHERE id=?",
                    (hash_pin(pin), today, row["id"]))
        con.execute("DELETE FROM sessions WHERE user_id=?", (row["id"],))
        con.execute("DELETE FROM activations WHERE user_id=?", (row["id"],))
    else:
        plan = con.execute("SELECT id FROM plans ORDER BY sort DESC, id DESC LIMIT 1").fetchone()
        con.execute("INSERT INTO users(name, phone, email, pass_hash, plan_id, is_admin, created_at, activated_at) "
                    "VALUES(?,?,?,?,?,1,?,?)", ("Administrador", ident, ident, hash_pin(pin), plan["id"], today, today))
    con.commit()
    con.close()
    print(f"Administrador listo: {ident}. Entre en /admin con ese correo y su clave.")


def user_json(u):
    return {"id": u["id"], "name": u["name"], "phone": "" if "@" in u["phone"] else u["phone"], "email": u["email"],
            "isAdmin": is_admin(u), "fontScale": u["font_scale"]}


class Handler(BaseHTTPRequestHandler):
    server_version = "Kobro"

    def log_message(self, fmt, *args):
        pass

    def do_GET(self):
        self.dispatch()

    def do_POST(self):
        self.dispatch()

    def do_PUT(self):
        self.dispatch()

    def do_DELETE(self):
        self.dispatch()

    # ---------- salida ----------
    def send_bytes(self, status, body, ctype, extra=None):
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "same-origin")
        self.send_header("X-Frame-Options", "DENY")
        if self.headers.get("X-Forwarded-Proto", "").split(",")[0].strip() == "https":
            self.send_header("Strict-Transport-Security", "max-age=31536000")
        for k, v in (extra or []):
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def send_json(self, status, obj):
        extra = [("Cache-Control", "no-store")] + [("Set-Cookie", c) for c in getattr(self, "_cookies", [])]
        self.send_bytes(status, json.dumps(obj, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8", extra)

    def dispatch(self):
        self._cookies = []
        path = urlsplit(self.path).path
        try:
            if path == "/healthz":
                return self.send_bytes(200, b"ok", "text/plain")
            if path == "/.well-known/assetlinks.json" and self.command == "GET":
                return self.assetlinks()
            if path == "/api/taxes/zip" and self.command == "GET":
                return self.taxes_zip()
            if path == "/api/report" and self.command == "GET":
                return self.report_pdf()
            if path == "/api/lote" and self.command == "GET":
                return self.lote_zip()
            if path == "/api/pro/logo" and self.command == "GET":
                return self.pro_logo()
            if path.startswith("/api/"):
                con = db()
                try:
                    out = self.api(con, self.command, path)
                    con.commit()
                finally:
                    con.close()
                return self.send_json(200, out if out is not None else {"ok": True})
            if self.command != "GET":
                raise ApiError(405, "Método no permitido.")
            if path in ("/gestorias", "/gestorias.html"):  # dirección antigua: lleva a la nueva
                return self.send_bytes(301, b"", "text/plain", [("Location", "/profesionales")])
            if path == "/baja" and self.command == "GET":
                return self.unsubscribe()
            if path in ("/privacidad", "/borrar-cuenta", "/condiciones-profesionales"):
                return self.legal_page(path)
            if path.startswith("/factura/"):
                return self.bill(path)
            return self.static(path)
        except ApiError as e:
            self.send_json(e.status, {"error": e.msg, "code": e.code} if e.code else {"error": e.msg})
        except Exception:
            traceback.print_exc()
            self.send_json(500, {"error": "Error del servidor. Inténtelo otra vez."})

    # ---------- entrada ----------
    def body(self):
        length = int(self.headers.get("Content-Length") or 0)
        if length > MAX_BODY:
            raise ApiError(413, "El envío es demasiado grande.")
        if not (self.headers.get("Content-Type") or "").startswith("application/json"):
            raise ApiError(415, "Formato no admitido.")
        if not length:
            return {}
        try:
            data = json.loads(self.rfile.read(length).decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            raise ApiError(400, "Datos no válidos.")
        if not isinstance(data, dict):
            raise ApiError(400, "Datos no válidos.")
        return data

    def cookie_token(self):
        raw = self.headers.get("Cookie")
        if not raw:
            return None
        try:
            c = SimpleCookie(raw)
        except Exception:
            return None
        return c[COOKIE].value if COOKIE in c else None

    def set_cookie(self, token, max_age):
        secure = "; Secure" if self.headers.get("X-Forwarded-Proto", "").split(",")[0].strip() == "https" else ""
        self._cookies.append(f"{COOKIE}={token}; Path=/; Max-Age={max_age}; HttpOnly; SameSite=Lax{secure}")

    def start_session(self, con, user_id):
        token = secrets.token_urlsafe(32)
        con.execute("INSERT INTO sessions(token_hash, user_id, expires_at) VALUES(?,?,?)",
                    (hashlib.sha256(token.encode()).hexdigest(), user_id, int(time.time()) + SESSION_SECONDS))
        self.set_cookie(token, SESSION_SECONDS)

    def current_user(self, con):
        token = self.cookie_token()
        if not token:
            raise ApiError(401, "Entre con su móvil y su clave.")
        row = con.execute(
            "SELECT u.* FROM sessions s JOIN users u ON u.id=s.user_id WHERE s.token_hash=? AND s.expires_at>?",
            (hashlib.sha256(token.encode()).hexdigest(), int(time.time()))).fetchone()
        if not row:
            raise ApiError(401, "Entre con su móvil y su clave.")
        if row["blocked"]:
            raise ApiError(403, "Esta cuenta está desactivada. Póngase en contacto con Kobro.")
        today = date.today().isoformat()
        if row["last_seen"] != today:
            con.execute("UPDATE users SET last_seen=? WHERE id=?", (today, row["id"]))
        return row

    def query(self):
        return {k: v[0] for k, v in parse_qs(urlsplit(self.path).query).items()}

    def cartera(self, con, user, asesor=False):
        if is_gestoria(user) and not pro_user_active(con, user):
            raise ApiError(403, paused_msg(con), "paused")
        # Las descargas (enlaces normales) no pueden mandar cabeceras: la cartera va en la dirección.
        raw = (self.headers.get("X-Cartera") or self.query().get("cartera") or "").strip()
        owner_id = int(raw) if raw.isdigit() else user["id"]
        row = None
        if owner_id != user["id"]:
            row = con.execute("SELECT role, perms, perms2 FROM members WHERE owner_id=? AND user_id=?", (owner_id, user["id"])).fetchone()
            if row and row["role"] == "asesor":
                # El asesor fiscal solo descarga el informe y las facturas (y nunca entra en los alquileres).
                if not asesor:
                    raise ApiError(403, "Como asesor fiscal solo puede descargar el informe anual y las facturas.")
                lv = {"pagos": 2, "acuerdos": 0, "contactar": 0, "suministros": 1, "inmuebles": 0, "perms": {k: False for k in PERMS}}
                return owner_id, "asesor", lv
            if not row and user["account_type"] == "empleado":
                g, sp = pro_ctx(con, user)
                if g and con.execute("SELECT 1 FROM pro_clients WHERE pro_id=? AND owner_id=? AND ended_at IS NULL", (g["id"], owner_id)).fetchone():
                    perms = {k: sp[k] for k in PERMS}
                    lv = levels(perms)
                    lv["perms"] = perms
                    return owner_id, "helper", lv
        if not row and is_authorized(con, user):
            # Un autorizado no tiene alquileres propios: entra en los de quien le invitó.
            row = con.execute("SELECT owner_id, role, perms, perms2 FROM members WHERE user_id=? ORDER BY owner_id LIMIT 1",
                              (user["id"],)).fetchone()
            if not row:
                raise ApiError(403, "Su cuenta es de usuario autorizado y ya no tiene acceso a ningún alquiler. "
                                    "Para llevar alquileres propios hace falta una suscripción: póngase en contacto con Kobro.")
            owner_id = row["owner_id"]
        if row:
            role, perms = "helper", member_perms(row)
            lv = levels(perms)
        else:
            owner_id, role, perms = user["id"], "owner", {k: True for k in PERMS}
            lv = levels(perms)
            link = pro_link(con, owner_id)
            if link and link["access"] == "ver":  # su gestoría le deja ver, pero no anotar
                perms = {k: False for k in PERMS}
                lv = {"pagos": 1, "acuerdos": 0, "contactar": 0, "suministros": 1, "inmuebles": 1}
        for m in disabled_set(user):  # apartados que el administrador le ha quitado a este usuario
            lv[m] = 0
            if m == "pagos":
                lv["acuerdos"] = lv["contactar"] = 0
        lv["perms"] = perms
        return owner_id, role, lv

    # ---------- API ----------
    def api(self, con, m, path):
        seg = path.strip("/").split("/")[1:]
        r = seg[0] if seg else ""
        data = self.body() if m != "GET" else {}

        if r == "plans" and m == "GET":
            kind = "pro" if self.query().get("kind") == "pro" else "owner"
            return {"plans": [plan_json(p) for p in con.execute("SELECT * FROM plans WHERE kind=? ORDER BY sort, id", (kind,))]}
        if r == "ipc" and m == "GET":
            return ipc_data(con)
        if r == "leads" and m == "POST":
            return self.new_lead(con, data)
        if r == "register" and m == "POST":
            return self.register(con, data)
        if r == "login" and m == "POST":
            return self.login(con, data)
        if r == "info" and m == "GET":
            return {"support": SUPPORT_CONTACT}
        if r == "reset" and m == "POST":
            return self.reset(con, data)
        if r == "reset-link" and m == "POST":
            return self.reset_link(con, data)
        if r == "activate" and m == "POST":
            return self.activate(con, data)
        if r == "activation" and seg[1:] == ["resend"] and m == "POST":
            return self.resend_activation(con, data)
        if r == "invitation" and m == "POST" and seg[1:] == ["info"]:
            return self.invitation_info(con, data)
        if r == "invitation" and m == "POST" and seg[1:] == ["accept"]:
            return self.invitation_accept(con, data)
        if r == "logout" and m == "POST":
            token = self.cookie_token()
            if token:
                con.execute("DELETE FROM sessions WHERE token_hash=?", (hashlib.sha256(token.encode()).hexdigest(),))
            self.set_cookie("", 0)
            return None

        user = self.current_user(con)
        if is_gestoria(user) and not pro_user_active(con, user) and not (r == "me" and seg[1:] == ["delete"]):
            raise ApiError(403, paused_msg(con), "paused")
        if r == "pro":
            return self.pro_api(con, user, m, seg[1:], data)
        if r == "push":
            return self.push_api(con, user, m, seg[1:], data)
        if r == "avisos" and seg[1:] == ["ultimo"] and m == "GET":
            n = con.execute("SELECT * FROM notices WHERE user_id=? ORDER BY id DESC LIMIT 1", (user["id"],)).fetchone()
            return {"title": n["title"], "body": n["body"], "url": n["url"]} if n else {"title": "Kobro", "body": "Tiene avisos nuevos.", "url": "/app"}
        if r == "me" and m == "GET":
            return {"user": user_json(user)}
        if r == "me" and seg[1:] == ["fiscal"] and m == "PUT":
            series = re.sub(r"[^A-Z0-9]", "", text(data, "series", 6).upper()) or "A"
            nif = re.sub(r"[\s.-]", "", text(data, "nif", 20)).upper()
            f = {"street": text(data, "street", 120), "number": text(data, "number", 20), "zip": text(data, "zip", 10),
                 "town": text(data, "town", 80), "city": text(data, "city", 80), "province": text(data, "province", 60),
                 "phone": text(data, "phone", 30), "email": text(data, "email", 120).lower(),
                 "iban": re.sub(r"[^A-Z0-9]", "", text(data, "iban", 50).upper())}
            if f["zip"] and not re.fullmatch(r"\d{5}", f["zip"]):
                raise ApiError(400, "El código postal debe tener 5 números.")
            if f["email"] and not re.fullmatch(EMAIL_RE, f["email"]):
                raise ApiError(400, "Revise el correo.")
            if f["iban"] and not iban_ok(f["iban"]):
                raise ApiError(400, "Ese número de cuenta (IBAN) no es correcto. Revíselo: debe empezar por ES y tener 24 caracteres.")
            con.execute("UPDATE users SET fiscal_name=?, fiscal_nif=?, invoice_series=?, " + ", ".join(f"fiscal_{k}=?" for k in f) + " WHERE id=?",
                        (text(data, "name", 100), nif, series) + tuple(f.values()) + (user["id"],))
            return None
        if r == "me" and seg[1:] == ["prefs"] and m == "PUT":
            try:
                fs = float(data.get("fontScale"))
            except (TypeError, ValueError):
                raise ApiError(400, "Tamaño de texto no válido.")
            if fs not in FONT_SCALES:
                raise ApiError(400, "Tamaño de texto no válido.")
            con.execute("UPDATE users SET font_scale=? WHERE id=?", (fs, user["id"]))
            return None
        if r == "me" and seg[1:] == ["delete"] and m == "POST":
            return self.delete_account(con, user, data)
        if r == "password" and m == "POST":
            pin = str(data.get("pin") or "")
            if not check_pin(str(data.get("current") or ""), user["pass_hash"]):
                raise ApiError(400, "La clave actual no es correcta.")
            valid_pin(pin)
            self.set_pin(con, user["id"], pin)
            return None
        if r == "admin":
            return self.admin(con, m, seg[1:], data, user)
        if r == "invites" and seg[1:] == ["accept"] and m == "POST":
            return self.accept_invite(con, data, user)

        owner_id, role, lv = self.cartera(con, user)
        if r == "state" and m == "GET":
            return self.state(con, user, owner_id, role, lv)

        if r == "properties":
            self.need_edit(lv, "inmuebles")
            if m == "POST" and len(seg) == 1:
                return self.save_property(con, owner_id, None, data)
            pid = self.int_seg(seg, 1)
            prop = con.execute("SELECT * FROM properties WHERE id=? AND owner_id=? AND archived=0", (pid, owner_id)).fetchone()
            if not prop:
                raise ApiError(404, "Ese inmueble ya no existe.")
            if m == "PUT" and len(seg) == 2:
                return self.save_property(con, owner_id, prop, data)
            if m == "DELETE" and len(seg) == 2:
                con.execute("UPDATE properties SET archived=1 WHERE id=?", (pid,))
                return None
            if m == "POST" and seg[2:] == ["contracts"]:
                return self.save_contract(con, prop, None, data)

        if r == "contracts":
            cid = self.int_seg(seg, 1)
            c = con.execute("SELECT c.* FROM contracts c JOIN properties p ON p.id=c.property_id "
                            "WHERE c.id=? AND p.owner_id=? AND p.archived=0", (cid, owner_id)).fetchone()
            if not c:
                raise ApiError(404, "Ese contrato ya no existe.")
            if m == "POST" and seg[2:] == ["receipts"]:
                self.need_edit(lv, "pagos")
                return self.add_receipt(con, c, data)
            if m == "POST" and seg[2:] == ["amount"]:
                self.need_edit(lv, "pagos")
                return self.set_amount(con, c, data)
            if m == "POST" and seg[2:] == ["agreements"]:
                self.need_edit(lv, "acuerdos")
                return self.new_agreement(con, c, data)
            if m == "POST" and seg[2:] == ["invoices"]:
                self.need_edit(lv, "pagos")
                need_feature(con, owner_id, "facturas")
                ym = self.contract_ym(c, data, con)
                inv = issue_invoice(con, c, ym)
                return {"id": inv["id"], "ref": invoice_ref(inv)}
            self.need_edit(lv, "inmuebles")
            if m == "PUT" and len(seg) == 2:
                return self.save_contract(con, None, c, data)
            if m == "DELETE" and len(seg) == 2:
                return self.delete_contract(con, c)
            if m == "POST" and seg[2:] == ["ipc"]:
                return self.set_ipc(con, c, data)
            if m == "POST" and seg[2:] == ["end"]:
                return self.end_contract(con, c, data)
            if m == "DELETE" and seg[2:] == ["ipc"]:
                con.execute("DELETE FROM rents WHERE contract_id=? AND from_ym>? AND pct IS NOT NULL", (cid, cur_ym()))
                return None

        if r == "taxes" and m == "GET":
            return self.taxes_data(con, owner_id, lv, self.query())

        if r == "rent-invoices":
            self.need_edit(lv, "pagos")
            iid = self.int_seg(seg, 1)
            inv = con.execute("SELECT * FROM rent_invoices WHERE id=? AND owner_id=?", (iid, owner_id)).fetchone()
            if not inv:
                raise ApiError(404, "Esa factura ya no existe.")
            if m == "POST" and seg[2:] == ["email"]:
                try:
                    to = email_invoice(con, inv)
                except ApiError:
                    con.commit()
                    raise
                return {"to": to}
            if m == "DELETE" and len(seg) == 2:
                last = con.execute("SELECT MAX(number) FROM rent_invoices WHERE owner_id=? AND series=? AND year=?",
                                   (owner_id, inv["series"], inv["year"])).fetchone()[0]
                if inv["number"] != last:
                    raise ApiError(400, "Solo se puede borrar la última factura emitida, para que la numeración no tenga huecos.")
                con.execute("DELETE FROM rent_invoices WHERE id=?", (iid,))
                try:
                    os.remove(os.path.join(UPLOADS, inv["file"]))
                except OSError:
                    pass
                return None

        if r == "receipts" and m == "DELETE" and len(seg) == 2:
            self.need_edit(lv, "pagos")
            rid = self.int_seg(seg, 1)
            if not con.execute("SELECT 1 FROM rent_receipts x JOIN contracts c ON c.id=x.contract_id "
                               "JOIN properties p ON p.id=c.property_id WHERE x.id=? AND p.owner_id=?", (rid, owner_id)).fetchone():
                raise ApiError(404, "Ese cobro ya no existe.")
            con.execute("DELETE FROM rent_receipts WHERE id=?", (rid,))
            return None

        if r == "agreements":
            self.need_edit(lv, "acuerdos")
            aid = self.int_seg(seg, 1)
            ag = con.execute("SELECT a.* FROM agreements a JOIN contracts c ON c.id=a.contract_id "
                             "JOIN properties p ON p.id=c.property_id WHERE a.id=? AND p.owner_id=?", (aid, owner_id)).fetchone()
            if not ag:
                raise ApiError(404, "Ese acuerdo ya no existe.")
            if m == "POST" and seg[2:] == ["payments"]:
                amount = money(data, "amount", "Escriba cuánto ha pagado.")
                left = ag["total"] - con.execute("SELECT COALESCE(SUM(amount),0) FROM agreement_payments WHERE agreement_id=?",
                                                 (aid,)).fetchone()[0]
                if left <= 0:
                    raise ApiError(400, "Este acuerdo ya está pagado del todo.")
                if amount > left:
                    raise ApiError(400, f"Solo le quedan {left / 100:.2f} € por pagar de este acuerdo.".replace(".", ",", 1))
                cur = con.execute("INSERT INTO agreement_payments(agreement_id, paid_on, amount) VALUES(?,?,?)",
                                  (aid, day(data, "date") or date.today().isoformat(), amount))
                return {"id": cur.lastrowid}
            if m == "DELETE" and len(seg) == 4 and seg[2] == "payments":
                con.execute("DELETE FROM agreement_payments WHERE id=? AND agreement_id=?", (self.int_seg(seg, 3), aid))
                return None
            if m == "POST" and seg[2:] == ["broken"]:
                con.execute("UPDATE agreements SET broken_at=? WHERE id=?",
                            (date.today().isoformat() if data.get("broken", True) else None, aid))
                return None
            if m == "DELETE" and len(seg) == 2:
                if con.execute("SELECT 1 FROM agreement_payments WHERE agreement_id=?", (aid,)).fetchone():
                    raise ApiError(400, "Este acuerdo ya tiene pagos anotados. Quítelos primero o márquelo como no cumplido.")
                con.execute("DELETE FROM agreement_months WHERE agreement_id=?", (aid,))
                con.execute("UPDATE utilities SET agreement_id=NULL WHERE agreement_id=?", (aid,))
                con.execute("DELETE FROM agreements WHERE id=?", (aid,))
                return None

        if r == "utilities":
            # Subir, leer y borrar facturas: permiso de suministros. Cobrarlas y enviarlas al inquilino:
            # también quien gestiona los cobros.
            cobra = lv["suministros"] >= 2 or (lv["pagos"] >= 2 and lv["suministros"] >= 1)
            if m == "POST" and len(seg) == 3 and seg[2] in ("paid", "email", "sent"):
                if not cobra:
                    raise ApiError(403, "No tiene permiso para cobrar facturas de suministros.")
            else:
                self.need_edit(lv, "suministros")
            if m == "POST" and len(seg) == 1:
                need_feature(con, owner_id, "suministros")
                return self.new_utility(con, owner_id, data)
            if m == "POST" and seg[1:] == ["read"]:
                need_feature(con, owner_id, "suministros")
                return self.read_utility(con, owner_id, data)
            uid = self.int_seg(seg, 1)
            u = con.execute("SELECT u.* FROM utilities u JOIN properties p ON p.id=u.property_id "
                            "WHERE u.id=? AND p.owner_id=?", (uid, owner_id)).fetchone()
            if not u:
                raise ApiError(404, "Esa factura ya no existe.")
            today = date.today().isoformat()
            if u["agreement_id"] and m in ("POST", "DELETE") and seg[2:] in (["paid"], []):
                raise ApiError(400, "Esta factura está dentro de un acuerdo de pago: anote los pagos en el acuerdo.")
            if m == "POST" and seg[2:] == ["paid"]:
                if not data.get("paid", True):
                    con.execute("UPDATE utilities SET paid_on=NULL, paid_method='' WHERE id=?", (uid,))
                    return None
                paid_on = day(data, "date") or today
                if paid_on > today:
                    raise ApiError(400, "La fecha del cobro no puede ser posterior a hoy.")
                method = data.get("method") or ""
                if method not in METHODS + ("",):
                    raise ApiError(400, "Elija si ha cobrado en efectivo o por banco.")
                con.execute("UPDATE utilities SET paid_on=?, paid_method=? WHERE id=?", (paid_on, method, uid))
                return None
            if m == "POST" and seg[2:] == ["email"]:
                return self.email_utility(con, owner_id, u)
            if m == "POST" and seg[2:] == ["sent"]:
                con.execute("UPDATE utilities SET sent_at=? WHERE id=?", (today, uid))
                return None
            if m == "DELETE" and len(seg) == 2:
                con.execute("DELETE FROM utilities WHERE id=?", (uid,))
                try:
                    os.remove(os.path.join(UPLOADS, u["file"]))
                except OSError:
                    pass
                return None

        if r == "asesor-invite":
            if role != "owner" or is_authorized(con, user) or is_gestoria(user):
                raise ApiError(403, "Solo el propietario puede invitar a su asesor.")
            if m == "POST":
                name = text(data, "name", 60, "Escriba el nombre de su asesor.")
                email = text(data, "email", 120).lower()
                if not re.fullmatch(EMAIL_RE, email):
                    raise ApiError(400, "Escriba el correo de su asesor: le enviaremos el enlace para entrar.")
                if email in (user["email"], user["phone"]):
                    raise ApiError(400, "Ese correo es el suyo: escriba el de su asesor.")
                if con.execute("SELECT 1 FROM members m JOIN users u ON u.id=m.user_id WHERE m.owner_id=? AND m.role='asesor' AND (u.email=? OR u.phone=?)",
                               (owner_id, email, email)).fetchone():
                    raise ApiError(409, "Esa persona ya es su asesor.")
                con.execute("DELETE FROM invites WHERE owner_id=? AND email=?", (owner_id, email))
                code = "".join(secrets.choice(CODE_ALPHABET) for _ in range(8))
                con.execute("INSERT INTO invites(code, owner_id, name, role, created_at, email) VALUES(?,?,?,'asesor',?,?)",
                            (code, owner_id, name, date.today().isoformat(), email))
                return self.send_invite(con, code, owner_id, name, email)
            if m == "DELETE" and len(seg) == 2:  # quitar el acceso (asesor o invitación pendiente)
                con.execute("DELETE FROM invites WHERE owner_id=? AND role='asesor' AND code=?", (owner_id, seg[1]))
                if seg[1].isdigit():
                    con.execute("DELETE FROM members WHERE owner_id=? AND user_id=? AND role='asesor'", (owner_id, int(seg[1])))
                return None

        if r == "plan-request":
            if role != "owner" or is_authorized(con, user):
                raise ApiError(403, "Solo el propietario puede cambiar de plan.")
            if m == "DELETE":
                con.execute("DELETE FROM plan_requests WHERE user_id=?", (owner_id,))
                return None
            if m == "POST":
                pl = con.execute("SELECT * FROM plans WHERE id=?", (data.get("planId"),)).fetchone()
                if not pl:
                    raise ApiError(400, "Elija un plan.")
                con.execute("INSERT OR REPLACE INTO plan_requests(user_id, plan_id, created_at) VALUES(?,?,?)",
                            (owner_id, pl["id"], date.today().isoformat()))
                return None

        if r in ("invites", "helpers"):
            if role != "owner" or is_authorized(con, user):
                raise ApiError(403, "Solo el propietario puede cambiar quién le ayuda.")
            if r == "invites" and m == "POST" and len(seg) == 1:
                return self.new_invite(con, owner_id, data)
            if r == "invites" and m == "POST" and seg[2:] == ["resend"]:
                inv = con.execute("SELECT * FROM invites WHERE code=? AND owner_id=?", (seg[1], owner_id)).fetchone()
                if not inv or not inv["email"]:
                    raise ApiError(404, "Esa invitación ya no existe.")
                return self.send_invite(con, inv["code"], owner_id, inv["name"], inv["email"])
            if r == "invites" and m == "DELETE" and len(seg) == 2:
                con.execute("DELETE FROM invites WHERE code=? AND owner_id=?", (seg[1], owner_id))
                return None
            if r == "helpers" and m == "PUT" and len(seg) == 2:
                con.execute("UPDATE members SET perms2=? WHERE owner_id=? AND user_id=?",
                            (json.dumps(clean_perms(data.get("perms"))), owner_id, self.int_seg(seg, 1)))
                return None
            if r == "helpers" and m == "DELETE" and len(seg) == 2:
                con.execute("DELETE FROM members WHERE owner_id=? AND user_id=?", (owner_id, self.int_seg(seg, 1)))
                return None

        raise ApiError(404, "No encontrado.")

    @staticmethod
    def int_seg(seg, i):
        if len(seg) <= i or not seg[i].isdigit():
            raise ApiError(404, "No encontrado.")
        return int(seg[i])

    @staticmethod
    def need_edit(lv, module):
        if lv[module] < 2:
            raise ApiError(403, {"pagos": "No tiene permiso para gestionar cobros.", "acuerdos": "No tiene permiso para gestionar acuerdos de pago.",
                                 "suministros": "No tiene permiso para añadir facturas de suministros.",
                                 "inmuebles": "No tiene permiso para añadir o cambiar inmuebles."}.get(module, "No tiene permiso para hacer esto."))

    def base_url(self):
        """Dirección pública para los enlaces de los correos."""
        if PUBLIC_URL:
            return PUBLIC_URL
        proto = self.headers.get("X-Forwarded-Proto", "").split(",")[0].strip() or "http"
        return f"{proto}://{self.headers.get('Host') or 'localhost'}"

    def send_activation(self, cfg, name, email, token, create=False, con=None):
        link = f"{self.base_url()}/app?activar={token}"
        own = con is None
        con = con or db()
        try:
            subject, body = render(con, "alta_admin" if create else "activacion", {"nombre": name.split()[0], "enlace": link})
        finally:
            if own:
                con.close()
        send_mail(cfg, email, subject, body)

    def register(self, con, data):
        """Alta de cuenta: queda pendiente hasta que se pulsa el enlace que se envía por correo."""
        name = text(data, "name", 60)
        email = text(data, "email", 120).lower()
        phone = norm_phone(data.get("phone"))
        pin = str(data.get("pin") or "")
        if len(name) < 2:
            raise ApiError(400, "Escriba su nombre.")
        if not re.fullmatch(EMAIL_RE, email):
            raise ApiError(400, "Escriba un correo electrónico válido: le enviaremos un enlace para activar la cuenta.")
        if not phone:
            raise ApiError(400, "Escriba un número de móvil válido.")
        valid_pin(pin)
        cfg = smtp_config(con)
        if not smtp_ready(cfg):
            raise ApiError(503, "Ahora mismo no se pueden crear cuentas porque falta configurar el envío de correos. "
                                "Póngase en contacto con Kobro" + (f": {SUPPORT_CONTACT}." if SUPPORT_CONTACT else "."))
        olds = con.execute("SELECT * FROM users WHERE phone=? OR email=?", (phone, email)).fetchall()
        for o in olds:
            if o["activated_at"]:
                que = "ese móvil" if o["phone"] == phone else "ese correo"
                raise ApiError(409, f"Ya hay una cuenta con {que}. Pulse «Entrar».")
        key = "mail:" + email
        if too_many_fails(key):
            raise ApiError(429, "Demasiados intentos. Espere 15 minutos y pruebe otra vez.")
        token = secrets.token_urlsafe(32)
        # Primero el correo: si no se puede enviar, no se crea la cuenta.
        self.send_activation(cfg, name, email, token, con=con)
        note_fail(key)
        for o in olds:  # cuentas que se crearon con estos datos y nunca se activaron
            con.execute("DELETE FROM activations WHERE user_id=?", (o["id"],))
            con.execute("DELETE FROM sessions WHERE user_id=?", (o["id"],))
            con.execute("DELETE FROM users WHERE id=?", (o["id"],))
        pro = data.get("kind") == "gestoria"
        asesor = data.get("kind") == "asesor"
        org = text(data, "org", 80)
        if pro and len(org) < 2:
            raise ApiError(400, "Escriba el nombre de la gestoría o del despacho.")
        if pro and data.get("terms") is not True:
            raise ApiError(400, "Para crear una cuenta de gestoría tiene que aceptar las condiciones para profesionales.")
        plan = con.execute("SELECT id FROM plans WHERE kind=? ORDER BY sort, id LIMIT 1", ("pro" if pro else "owner",)).fetchone()
        cur = con.execute("INSERT INTO users(name, phone, email, pass_hash, plan_id, created_at) VALUES(?,?,?,?,?,?)",
                          (name, phone, email, hash_pin(pin), plan["id"], date.today().isoformat()))
        if pro:  # 30 días con todo; el día 31 la cuenta se pausa hasta que el superadmin la active
            con.execute("UPDATE users SET account_type='gestoria', org_name=?, trial_plan_id=?, trial_until=? WHERE id=?",
                        (org, plan["id"], (date.today() + timedelta(days=TRIAL_DAYS)).isoformat(), cur.lastrowid))
        elif asesor:  # gratis: solo consulta los informes de los clientes que le invitan
            con.execute("UPDATE users SET account_type='asesor', org_name=? WHERE id=?", (org, cur.lastrowid))
        else:
            start_trial(con, cur.lastrowid)
        ref = re.sub(r"[^A-Z0-9]", "", str(data.get("ref") or "").upper())[:8]
        quien = con.execute("SELECT id FROM users WHERE ref_code=?", (ref,)).fetchone() if ref else None
        if quien and quien["id"] != cur.lastrowid:  # recomendación: los dos se llevan 2 meses del plan Básico
            con.execute("UPDATE users SET referred_by=? WHERE id=?", (quien["id"], cur.lastrowid))
            give_months(con, cur.lastrowid, REF_DAYS)
            give_months(con, quien["id"], REF_DAYS)
        invite = re.sub(r"[^A-Z0-9]", "", str(data.get("invite") or "").upper())[:12]
        con.execute("INSERT INTO activations(user_id, token_hash, expires_at, invite) VALUES(?,?,?,?)",
                    (cur.lastrowid, hashlib.sha256(token.encode()).hexdigest(), int(time.time()) + ACTIVATION_SECONDS, invite))
        return {"email": email}

    def activate(self, con, data):
        token = str(data.get("token") or "").strip()
        row = con.execute("SELECT a.*, u.blocked, u.must_set_pin, u.name, u.email FROM activations a JOIN users u ON u.id=a.user_id WHERE a.token_hash=?",
                          (hashlib.sha256(token.encode()).hexdigest(),)).fetchone() if token else None
        if not row:
            raise ApiError(400, "Ese enlace de activación no es válido o ya se ha usado. Pruebe a entrar con su correo y su clave.")
        if row["expires_at"] < time.time():
            raise ApiError(400, "Ese enlace de activación ha caducado. Entre con su correo y su clave y pida otro.")
        if row["blocked"]:
            raise ApiError(403, "Esta cuenta está desactivada. Póngase en contacto con Kobro.")
        if row["must_set_pin"]:
            # Cuenta creada por el administrador: aquí se elige la contraseña.
            if data.get("check"):
                return {"needPin": True, "name": row["name"], "email": row["email"]}
            pin = str(data.get("pin") or "")
            valid_pin(pin)
            con.execute("UPDATE users SET pass_hash=?, must_set_pin=0 WHERE id=?", (hash_pin(pin), row["user_id"]))
        elif data.get("check"):
            return {"needPin": False}
        con.execute("UPDATE users SET activated_at=? WHERE id=?", (date.today().isoformat(), row["user_id"]))
        con.execute("DELETE FROM activations WHERE user_id=?", (row["user_id"],))
        out = {}
        inv = con.execute("SELECT * FROM invites WHERE code=?", (row["invite"],)).fetchone() if row["invite"] else None
        if inv and inv["owner_id"] != row["user_id"]:
            con.execute("INSERT OR REPLACE INTO members(owner_id, user_id, role, perms, perms2) VALUES(?,?,?,?,?)",
                        (inv["owner_id"], row["user_id"], inv["role"], inv["perms"], inv["perms2"]))
            con.execute("DELETE FROM invites WHERE code=?", (inv["code"],))
            out["ownerId"] = inv["owner_id"]
        self.start_session(con, row["user_id"])
        return out

    def new_activation(self, con, user, cfg):
        """Envía un enlace nuevo de activación (el anterior deja de valer)."""
        token = secrets.token_urlsafe(32)
        create = bool(user["must_set_pin"])
        self.send_activation(cfg, user["name"], user["email"], token, create, con)
        old = con.execute("SELECT invite FROM activations WHERE user_id=?", (user["id"],)).fetchone()
        con.execute("INSERT OR REPLACE INTO activations(user_id, token_hash, expires_at, invite) VALUES(?,?,?,?)",
                    (user["id"], hashlib.sha256(token.encode()).hexdigest(),
                     int(time.time()) + (INVITE_SECONDS if create else ACTIVATION_SECONDS), old["invite"] if old else ""))

    def resend_activation(self, con, data):
        ident = login_id(data.get("id"))
        key = "mail:" + ident
        if not ident:
            raise ApiError(400, "Escriba su correo o su móvil.")
        if too_many_fails(key):
            raise ApiError(429, "Ya le hemos enviado varios correos. Espere 15 minutos y pruebe otra vez.")
        note_fail(key)
        cfg = smtp_config(con)
        if not smtp_ready(cfg):
            raise ApiError(503, "Ahora mismo no se pueden enviar correos. Póngase en contacto con Kobro.")
        user = self.find_user(con, ident)
        # La respuesta es la misma exista o no la cuenta, para no revelar quién está registrado.
        if user and not user["activated_at"] and user["email"]:
            self.new_activation(con, user, cfg)
        return {"ok": True}

    @staticmethod
    def find_user(con, ident):
        if not ident:
            return None
        if "@" in ident:
            return con.execute("SELECT * FROM users WHERE email=? OR phone=?", (ident, ident)).fetchone()
        return con.execute("SELECT * FROM users WHERE phone=?", (ident,)).fetchone()

    def login(self, con, data):
        ident = login_id(data.get("phone"))
        pin = str(data.get("pin") or "")
        if too_many_fails(ident):
            raise ApiError(429, "Demasiados intentos. Espere 15 minutos y pruebe otra vez.")
        user = self.find_user(con, ident)
        if not user or not check_pin(pin, user["pass_hash"]):
            note_fail(ident)
            raise ApiError(401, "El correo, el móvil o la clave no son correctos.")
        if user["blocked"]:
            raise ApiError(403, "Esta cuenta está desactivada. Póngase en contacto con Kobro.")
        link = pro_link(con, user["id"])
        if link and link["access"] == "none":
            raise ApiError(403, "Su gestoría lleva sus alquileres y ahora mismo no tiene acceso a la app. Pídaselo a su gestoría.")
        if not user["activated_at"]:
            raise ApiError(403, f"Todavía no ha activado su cuenta. Pulse el enlace del correo que le enviamos a {user['email']}.",
                           code="inactive")
        with FAILS_LOCK:
            FAILS.pop(ident, None)
        self.start_session(con, user["id"])
        return None

    def set_pin(self, con, user_id, pin):
        """Guarda la clave nueva, cierra las demás sesiones y deja abierta la de este dispositivo."""
        con.execute("UPDATE users SET pass_hash=? WHERE id=?", (hash_pin(pin), user_id))
        con.execute("DELETE FROM sessions WHERE user_id=?", (user_id,))
        con.execute("DELETE FROM resets WHERE user_id=?", (user_id,))
        self.start_session(con, user_id)

    def reset_link(self, con, data):
        """«He olvidado mi clave»: envía al correo de la cuenta un enlace para elegir una clave nueva.
        La respuesta es la misma exista o no la cuenta, para no revelar quién está registrado."""
        ident = login_id(data.get("id"))
        if not ident:
            raise ApiError(400, "Escriba su correo o su móvil.")
        ip = self.client_ip()
        if too_many_fails("olvido:" + ident) or too_many_fails("olvido-ip:" + ip):
            raise ApiError(429, "Ya le hemos enviado el correo. Revise también el correo no deseado o espere 15 minutos.")
        note_fail("olvido:" + ident)
        note_fail("olvido-ip:" + ip)
        cfg = smtp_config(con)
        if not smtp_ready(cfg):
            raise ApiError(503, "Ahora mismo no podemos enviar correos. Pida un código de recuperación a Kobro"
                                + (f": {SUPPORT_CONTACT}." if SUPPORT_CONTACT else "."))
        user = self.find_user(con, ident)
        if user and user["email"] and not user["blocked"]:
            token = secrets.token_urlsafe(32)
            subject, body = render(con, "recuperar_clave", {"nombre": user["name"].split()[0],
                                                             "enlace": f"{self.base_url()}/app?clave={token}"})
            send_mail(cfg, user["email"], subject, body)
            con.execute("INSERT OR REPLACE INTO resets(user_id, code_hash, expires_at) VALUES(?,?,?)",
                        (user["id"], hashlib.sha256(token.encode()).hexdigest(), int(time.time()) + 3600))
        return {"sent": True}

    def reset(self, con, data):
        token = str(data.get("token") or "").strip()
        if token:  # enlace del correo
            row = con.execute("SELECT u.id, u.blocked FROM resets r JOIN users u ON u.id=r.user_id WHERE r.code_hash=? AND r.expires_at>?",
                              (hashlib.sha256(token.encode()).hexdigest(), int(time.time()))).fetchone()
            if not row:
                raise ApiError(400, "Este enlace ya no vale: caduca a la hora o cuando se usa. Pida otro en «He olvidado mi clave».")
            if row["blocked"]:
                raise ApiError(403, "Esta cuenta está desactivada. Póngase en contacto con Kobro.")
            valid_pin(str(data.get("pin") or ""))
            con.execute("UPDATE users SET activated_at=COALESCE(activated_at, ?) WHERE id=?", (date.today().isoformat(), row["id"]))
            self.set_pin(con, row["id"], str(data.get("pin")))
            return None
        phone = login_id(data.get("phone"))
        code = re.sub(r"[^A-Z0-9]", "", str(data.get("code") or "").upper())
        pin = str(data.get("pin") or "")
        key = "reset:" + phone
        if too_many_fails(key):
            raise ApiError(429, "Demasiados intentos. Espere 15 minutos y pruebe otra vez.")
        row = con.execute(
            "SELECT u.id, u.blocked, r.code_hash FROM users u JOIN resets r ON r.user_id=u.id "
            "WHERE (u.phone=? OR (u.email<>'' AND u.email=?)) AND r.expires_at>?",
            (phone, phone, int(time.time()))).fetchone() if phone and code else None
        if not row or not hmac.compare_digest(row["code_hash"], hashlib.sha256(code.encode()).hexdigest()):
            note_fail(key)
            raise ApiError(400, "El correo, el móvil o el código no son correctos, o el código ha caducado.")
        if row["blocked"]:
            raise ApiError(403, "Esta cuenta está desactivada. Póngase en contacto con Kobro.")
        valid_pin(pin)
        with FAILS_LOCK:
            FAILS.pop(key, None)
            FAILS.pop(phone, None)
        con.execute("UPDATE users SET activated_at=COALESCE(activated_at, ?) WHERE id=?", (date.today().isoformat(), row["id"]))
        con.execute("DELETE FROM activations WHERE user_id=?", (row["id"],))
        self.set_pin(con, row["id"], pin)
        return None

    def state(self, con, user, owner_id, role, lv):
        now = cur_ym()
        today = date.today().isoformat()
        owner = con.execute("SELECT * FROM users WHERE id=?", (owner_id,)).fetchone()
        from_ym = ym_of(owner["count_from"]) if owner["count_from"] else 0
        show_pay = lv["pagos"] >= 1
        show_rent = show_pay or lv["inmuebles"] >= 1
        rents, pays, contracts = {}, {}, {}
        due_days = {p["id"]: p["due_day"] for p in con.execute("SELECT id, due_day FROM properties WHERE owner_id=?", (owner_id,))}
        invs = {}
        for i in con.execute("SELECT * FROM rent_invoices WHERE owner_id=? ORDER BY year, number", (owner_id,)):
            invs.setdefault(i["contract_id"], []).append({
                "id": i["id"], "ym": i["ym"], "ref": invoice_ref(i), "issueDate": i["issue_date"], "url": "/factura/" + i["file"],
                "base": i["base"] / 100, "iva": i["iva"] / 100, "irpf": i["irpf"] / 100, "total": i["total"] / 100,
                "emailedAt": i["emailed_at"], "emailError": i["email_error"]})
        overrides, covered, ags = {}, {}, {}
        for o in con.execute("SELECT ma.* FROM month_amounts ma JOIN contracts c ON c.id=ma.contract_id "
                             "JOIN properties p ON p.id=c.property_id WHERE p.owner_id=?", (owner_id,)):
            overrides[(o["contract_id"], o["ym"])] = o["amount"]
        for o in con.execute("SELECT am.* FROM agreement_months am JOIN contracts c ON c.id=am.contract_id "
                             "JOIN properties p ON p.id=c.property_id WHERE p.owner_id=?", (owner_id,)):
            covered[(o["contract_id"], o["ym"])] = o["agreement_id"]
        if show_pay:
            apays = {}
            for a in con.execute("SELECT ap.* FROM agreement_payments ap JOIN agreements a ON a.id=ap.agreement_id "
                                 "JOIN contracts c ON c.id=a.contract_id JOIN properties p ON p.id=c.property_id "
                                 "WHERE p.owner_id=? ORDER BY ap.paid_on, ap.id", (owner_id,)):
                apays.setdefault(a["agreement_id"], []).append({"id": a["id"], "paidOn": a["paid_on"], "amount": a["amount"] / 100})
            for a in con.execute("SELECT a.* FROM agreements a JOIN contracts c ON c.id=a.contract_id "
                                 "JOIN properties p ON p.id=c.property_id WHERE p.owner_id=? ORDER BY a.id", (owner_id,)):
                ags.setdefault(a["contract_id"], []).append({
                    "id": a["id"], "total": a["total"] / 100, "extra": a["extra"] / 100, "startYm": a["start_ym"],
                    "note": a["note"], "createdAt": a["created_at"], "brokenAt": a["broken_at"],
                    "payments": apays.get(a["id"], [])})
        for r in con.execute(
                "SELECT r.* FROM rents r JOIN contracts c ON c.id=r.contract_id JOIN properties p ON p.id=c.property_id "
                "WHERE p.owner_id=? ORDER BY r.from_ym", (owner_id,)):
            rents.setdefault(r["contract_id"], []).append(r)
        for x in con.execute(
                "SELECT x.* FROM rent_receipts x JOIN contracts c ON c.id=x.contract_id JOIN properties p ON p.id=c.property_id "
                "WHERE p.owner_id=? ORDER BY x.paid_on, x.id", (owner_id,)):
            pays.setdefault((x["contract_id"], x["ym"]), []).append(
                {"id": x["id"], "paidOn": x["paid_on"], "amount": x["amount"] / 100, "method": x["method"]})
        for c in con.execute(
                "SELECT c.* FROM contracts c JOIN properties p ON p.id=c.property_id "
                "WHERE p.owner_id=? AND p.archived=0 ORDER BY c.start_date", (owner_id,)):
            rr = rents[c["id"]]
            s = ym_of(c["start_date"])
            e = ym_of(c["end_date"]) if c["end_date"] else None
            last = now if e is None else min(e, now)
            nxt = next((r for r in rr if r["from_ym"] > now and r["pct"] is not None), None)
            contracts.setdefault(c["property_id"], []).append({
                "id": c["id"], "tenant": c["tenant"], "phone": c["phone"], "email": c["email"],
                "ivaPct": c["iva_pct"], "irpfPct": c["irpf_pct"], "tenantNif": c["tenant_nif"], "tenantAddress": c["tenant_address"],
                "autoInvoice": bool(c["auto_invoice"]), "invoiceDay": c["invoice_day"],
                "invoices": invs.get(c["id"], []) if show_pay else [],
                "startDate": c["start_date"], "endDate": c["end_date"],
                "active": c["start_date"] <= today and (not c["end_date"] or c["end_date"] >= today),
                "rent": rent_at(rr, max(s, last)) / 100 if show_rent else None,
                "nextRaise": {"pct": nxt["pct"], "fromYm": nxt["from_ym"], "rent": nxt["rent"] / 100} if nxt and show_rent else None,
                "agreements": ags.get(c["id"], []),
                "months": [self.month_json(c, rr, ym, due_days[c["property_id"]], overrides, pays, covered)
                           for ym in range(max(s, now - MONTHS_BACK, from_ym, ym_of(c["count_from"]) if c["count_from"] else 0), last + 1)]
                if show_pay else []})
        props = [{"id": p["id"], "alias": p["alias"], "address": p["address"], "dueDay": p["due_day"],
                  "utilities": bool(p["utilities"]), "contracts": contracts.get(p["id"], [])}
                 for p in con.execute("SELECT * FROM properties WHERE owner_id=? AND archived=0 ORDER BY id", (owner_id,))]
        utilities = [] if lv["suministros"] < 1 else [
            {"id": u["id"], "propertyId": u["property_id"], "contractId": u["contract_id"], "kind": u["kind"],
             "label": u["label"], "amount": u["amount"] / 100, "billDate": u["bill_date"], "url": "/factura/" + u["file"], "agreementId": u["agreement_id"],
             "createdAt": u["created_at"], "sentAt": u["sent_at"], "paidOn": u["paid_on"], "paidMethod": u["paid_method"],
             "emailSentAt": u["email_sent_at"], "emailError": u["email_error"]}
            for u in con.execute(
                "SELECT u.* FROM utilities u JOIN properties p ON p.id=u.property_id "
                "WHERE p.owner_id=? AND p.archived=0 ORDER BY u.id DESC LIMIT 400", (owner_id,))]
        carteras = ([] if is_authorized(con, user) or is_gestoria(user) else [{"ownerId": user["id"], "name": user["name"], "role": "owner"}]) + [
            {"ownerId": c["owner_id"], "name": c["name"], "role": "helper"} for c in con.execute(
                "SELECT m.owner_id, u.name FROM members m JOIN users u ON u.id=m.owner_id WHERE m.user_id=? AND m.role<>'asesor'",
                (user["id"],))]
        out = {"user": user_json(user), "today": today,
               "cartera": {"ownerId": owner_id, "ownerName": owner["name"], "role": role,
                           "perms": {k: v for k, v in lv.items() if k != "perms"}, "can": lv["perms"]},
               "authorized": is_authorized(con, user),
               "carteras": carteras, "plan": owner_plan(con, owner_id), "properties": props,
               "plans": [plan_json(p) for p in con.execute("SELECT * FROM plans WHERE kind='owner' ORDER BY sort, id")],
               "pro": self.pro_info(con, user) if is_gestoria(user) else None,
               "asesor": self.asesor_info(con, user) if is_asesor(user) else None,
               "brand": (lambda g: (g["org_name"] or g["name"]) if g else None)(pro_of(con, owner_id)),
               "ref": {"code": ref_code(con, user), "count": con.execute("SELECT COUNT(*) FROM users WHERE referred_by=?", (user["id"],)).fetchone()[0]},
               "readOnly": role == "owner" and bool((lambda l: l and l["access"] == "ver")(pro_link(con, owner_id))),
               "managedBy": (lambda g: (g["org_name"] or g["name"]) if g else None)(pro_of(con, owner_id)) if role == "owner" else None,
               "planRequest": (lambda r: {"planId": r["plan_id"], "date": r["created_at"]} if r else None)(
                   con.execute("SELECT * FROM plan_requests WHERE user_id=?", (owner_id,)).fetchone()),
               "utilities": utilities, "taxes": not owner["taxes_off"],
               "templates": {t: dict(zip(("subject", "body"), template(con, t))) for t in CLIENT_TEMPLATES}, "mailReady": smtp_ready(smtp_config(con)), "aiReady": ai_ready(ai_config(con)), "publicUrl": PUBLIC_URL, "playUrl": PLAY_URL, "helpers": [], "invites": []}
        if role == "owner":
            out["fiscal"] = dict({"name": owner["fiscal_name"], "nif": owner["fiscal_nif"], "series": owner["invoice_series"] or "A"},
                                 **{k: owner["fiscal_" + k] for k in FISCAL})
            out["helpers"] = [{"userId": h["user_id"], "name": h["name"], "email": h["email"], "perms": member_perms(h)}
                              for h in con.execute(
                                  "SELECT m.user_id, m.role, m.perms, m.perms2, u.name, u.email FROM members m JOIN users u ON u.id=m.user_id "
                                  "WHERE m.owner_id=? AND m.role<>'asesor'", (owner_id,))]
            out["invites"] = [{"code": i["code"], "name": i["name"], "email": i["email"], "perms": member_perms(i),
                               "expired": bool(i["expires_at"] and i["expires_at"] < time.time())}
                              for i in con.execute("SELECT * FROM invites WHERE owner_id=? AND role<>'asesor' ORDER BY created_at", (owner_id,))]
            out["asesores"] = [{"userId": a["user_id"], "name": a["name"], "email": a["email"]} for a in con.execute(
                "SELECT m.user_id, u.name, u.email FROM members m JOIN users u ON u.id=m.user_id WHERE m.owner_id=? AND m.role='asesor'", (owner_id,))]
            out["asesorInvites"] = [{"code": i["code"], "name": i["name"], "email": i["email"],
                                     "expired": bool(i["expires_at"] and i["expires_at"] < time.time())}
                                    for i in con.execute("SELECT * FROM invites WHERE owner_id=? AND role='asesor' ORDER BY created_at", (owner_id,))]
        return out

    @staticmethod
    def month_json(c, rr, ym, due_day, overrides, pays, covered):
        key = (c["id"], ym)
        amount, days, due = month_info(c, rr, ym, due_day, overrides.get(key))
        rec = pays.get(key, [])
        paid = sum(round(x["amount"] * 100) for x in rec)
        tx = tax_split(base_of(c, rr, ym, overrides.get(key)), c) if (c["iva_pct"] or c["irpf_pct"]) else None
        # paidOn: fecha en que quedó pagado del todo (último cobro); None si falta algo.
        return {"ym": ym, "rent": amount / 100, "days": days, "due": due, "custom": key in overrides,
                "paid": paid / 100, "receipts": rec, "paidOn": rec[-1]["paidOn"] if rec and paid >= amount else None,
                "agreementId": covered.get(key),
                "tax": {"base": tx[0] / 100, "iva": tx[1] / 100, "irpf": tx[2] / 100} if tx else None}

    def save_property(self, con, owner_id, prop, data):
        alias = text(data, "alias", 100)
        address = text(data, "address", 120, "Escriba la dirección.")
        utilities = 1 if data.get("utilities") else 0
        if "suministros" in disabled_set(con.execute("SELECT disabled FROM users WHERE id=?", (owner_id,)).fetchone()) \
                or not owner_plan(con, owner_id)["features"]["suministros"]:
            utilities = prop["utilities"] if prop else 0
        try:
            due = int(data.get("dueDay"))
        except (TypeError, ValueError):
            raise ApiError(400, "Revise el día de cobro.")
        if not 1 <= due <= 28:
            raise ApiError(400, "El día de cobro debe estar entre 1 y 28.")
        if prop:
            con.execute("UPDATE properties SET alias=?, address=?, due_day=?, utilities=? WHERE id=?",
                        (alias, address, due, utilities, prop["id"]))
            return {"id": prop["id"]}
        plan = owner_plan(con, owner_id)
        g = pro_of(con, owner_id)
        if g:
            gp = con.execute("SELECT * FROM plans WHERE id=?", (g["plan_id"],)).fetchone()
            if gp["max_properties"] is not None and pro_usage(con, g["id"]) >= gp["max_properties"]:
                c = contact_email(con)
                raise ApiError(403, f"El plan {gp['name']} permite {gp['max_properties']} inmuebles entre todos los clientes. "
                                    "Para ampliarlo, hable con el administrador de la app" + (f": {c}." if c else "."))
        count = con.execute("SELECT COUNT(*) FROM properties WHERE owner_id=? AND archived=0", (owner_id,)).fetchone()[0]
        if plan["maxProperties"] is not None and count >= plan["maxProperties"]:
            n = plan["maxProperties"]
            quien = "Su cuenta" if plan["customLimit"] else f"El plan {plan['name']}"
            raise ApiError(403, f"{quien} permite {n} {'inmueble' if n == 1 else 'inmuebles'}. "
                                "Para añadir más, mejore su plan.", "plan:inmuebles")
        # tenant, phone, rent y start_ym son columnas de la primera versión: ya no se usan (ver contracts).
        cur = con.execute(
            "INSERT INTO properties(owner_id, alias, address, tenant, rent, due_day, start_ym, utilities, created_at) "
            "VALUES(?,?,?,'',0,?,?,?,?)",
            (owner_id, alias, address, due, cur_ym(), utilities, date.today().isoformat()))
        new = con.execute("SELECT * FROM properties WHERE id=?", (cur.lastrowid,)).fetchone()
        self.save_contract(con, new, None, data)
        return {"id": new["id"]}

    def save_contract(self, con, prop, c, data):
        """Alta (prop) o cambio (c) de un contrato: un inquilino con sus fechas y su renta."""
        tenant = text(data, "tenant", 80, "Escriba el nombre del inquilino.")
        phone = text(data, "phone", 30)
        email = text(data, "email", 120).lower()
        if email and not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
            raise ApiError(400, "Revise el correo del inquilino.")
        rent = money(data, "rent", "Escriba la renta al mes.")
        try:
            iva_pct = float(str(data.get("ivaPct") or 0).replace(",", "."))
            irpf_pct = float(str(data.get("irpfPct") or 0).replace(",", "."))
            inv_day = int(data.get("invoiceDay") or 1)
        except (TypeError, ValueError):
            raise ApiError(400, "Revise el IVA, la retención y el día de la factura.")
        if not (0 <= iva_pct <= 30 and 0 <= irpf_pct <= 30 and 1 <= inv_day <= 28):
            raise ApiError(400, "Revise el IVA, la retención y el día de la factura (entre 1 y 28).")
        nif = re.sub(r"[\s.-]", "", text(data, "tenantNif", 20)).upper()
        taddr = text(data, "tenantAddress", 160)
        auto = 1 if data.get("autoInvoice") else 0
        owner = (prop or con.execute("SELECT owner_id FROM properties WHERE id=?", (c["property_id"],)).fetchone())["owner_id"]
        if not owner_plan(con, owner)["features"]["facturas"]:
            auto = c["auto_invoice"] if c else 0  # sin el plan no se activa (ni se quita la que ya hubiera)
        if auto and not nif:
            raise ApiError(400, "Para enviar la factura automáticamente hace falta el NIF del inquilino.")
        fiscal = (iva_pct, irpf_pct, nif, taddr, auto, inv_day)
        start = day(data, "startDate", "Escriba la fecha en que empieza el contrato.")
        end = day(data, "endDate")
        if end and end < start:
            raise ApiError(400, "La fecha de fin no puede ser anterior a la de inicio.")
        pid = prop["id"] if prop else c["property_id"]
        now = cur_ym()
        if not c:
            # El inquilino anterior, si seguía sin fecha de salida, termina la víspera.
            con.execute("UPDATE contracts SET end_date=? WHERE property_id=? AND end_date IS NULL AND start_date<?",
                        ((date.fromisoformat(start) - timedelta(days=1)).isoformat(), pid, start))
        for o in con.execute("SELECT * FROM contracts WHERE property_id=? AND id<>?", (pid, c["id"] if c else 0)):
            if start <= (o["end_date"] or "9999") and o["start_date"] <= (end or "9999"):
                raise ApiError(400, f"Esas fechas se pisan con las de {o['tenant']}. Revise cuándo sale uno y entra el otro.")
        if c:
            con.execute("UPDATE contracts SET tenant=?, phone=?, email=?, start_date=?, end_date=?, iva_pct=?, irpf_pct=?, "
                        "tenant_nif=?, tenant_address=?, auto_invoice=?, invoice_day=? WHERE id=?",
                        (tenant, phone, email, start, end) + fiscal + (c["id"],))
            rr = con.execute("SELECT * FROM rents WHERE contract_id=? ORDER BY from_ym", (c["id"],)).fetchall()
            ref = max(ym_of(start), now if not end else min(now, ym_of(end)))
            if rent_at(rr, ref) != rent:
                # La renta nueva vale desde este mes; las subidas ya programadas se recalculan sobre ella.
                frm = rr[0]["from_ym"] if ref <= rr[0]["from_ym"] else ref
                con.execute("INSERT OR REPLACE INTO rents(contract_id, from_ym, rent, pct) VALUES(?,?,?,NULL)", (c["id"], frm, rent))
                for r in rr:
                    if r["from_ym"] > frm and r["pct"] is not None:
                        con.execute("UPDATE rents SET rent=? WHERE contract_id=? AND from_ym=?",
                                    (raised(rent, r["pct"]), c["id"], r["from_ym"]))
            return {"id": c["id"]}
        cur = con.execute("INSERT INTO contracts(property_id, tenant, phone, email, start_date, end_date, created_at, "
                          "iva_pct, irpf_pct, tenant_nif, tenant_address, auto_invoice, invoice_day) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
                          (pid, tenant, phone, email, start, end, date.today().isoformat()) + fiscal)
        con.execute("INSERT INTO rents(contract_id, from_ym, rent) VALUES(?,?,?)", (cur.lastrowid, ym_of(start), rent))
        self.past_months(con, cur.lastrowid, data.get("pastMode") or "pendientes")
        if str(data.get("ipcPct") or "").strip():
            new = con.execute("SELECT * FROM contracts WHERE id=?", (cur.lastrowid,)).fetchone()
            self.set_ipc(con, new, {"pct": data.get("ipcPct"), "date": data.get("ipcDate")})
        return {"id": cur.lastrowid}

    def past_months(self, con, cid, mode):
        """Meses anteriores al actual de un inquilino que se da de alta tarde: pendientes (por defecto), ya cobrados, o no se generan."""
        if mode not in ("pendientes", "cobrados", "no"):
            raise ApiError(400, "Elija qué hacer con los meses ya vencidos.")
        now = cur_ym()
        c = con.execute("SELECT * FROM contracts WHERE id=?", (cid,)).fetchone()
        if ym_of(c["start_date"]) >= now or mode == "pendientes":
            return
        if mode == "no":
            con.execute("UPDATE contracts SET count_from=? WHERE id=?", (ym_first(now), cid))
            return
        today = date.today().isoformat()
        for ym in range(max(self.from_ym(con, c), now - MONTHS_BACK), now):
            amount, _, due = self.month_amount(con, c, ym)
            con.execute("INSERT INTO rent_receipts(contract_id, ym, paid_on, amount, method, created_at) VALUES(?,?,?,?,'',?)",
                        (cid, ym, f"{ym // 12:04d}-{ym % 12 + 1:02d}-{due:02d}", amount, today))

    def end_contract(self, con, c, data):
        """Finaliza el contrato de un inquilino en una fecha. Lo que deba hasta entonces se conserva."""
        end = day(data, "endDate", "Escriba la fecha en que termina el contrato.")
        if end < c["start_date"]:
            raise ApiError(400, "La fecha de fin no puede ser anterior al inicio del contrato.")
        nxt = con.execute("SELECT * FROM contracts WHERE property_id=? AND id<>? AND start_date>? ORDER BY start_date LIMIT 1",
                          (c["property_id"], c["id"], c["start_date"])).fetchone()
        if nxt and end >= nxt["start_date"]:
            raise ApiError(400, f"Esa fecha se pisa con la entrada de {nxt['tenant']} ({nxt['start_date']}).")
        if con.execute("SELECT 1 FROM rent_receipts WHERE contract_id=? AND ym>?", (c["id"], ym_of(end))).fetchone():
            raise ApiError(400, "Hay cobros anotados de meses posteriores a esa fecha. Quítelos antes en el historial.")
        if con.execute("SELECT 1 FROM rent_invoices WHERE contract_id=? AND ym>?", (c["id"], ym_of(end))).fetchone():
            raise ApiError(400, "Hay facturas emitidas de meses posteriores a esa fecha.")
        con.execute("UPDATE contracts SET end_date=?, auto_invoice=0 WHERE id=?", (end, c["id"]))
        return None

    def delete_contract(self, con, c):
        if (con.execute("SELECT 1 FROM rent_receipts WHERE contract_id=?", (c["id"],)).fetchone()
                or con.execute("SELECT 1 FROM utilities WHERE contract_id=?", (c["id"],)).fetchone()
                or con.execute("SELECT 1 FROM agreements WHERE contract_id=?", (c["id"],)).fetchone()
                or con.execute("SELECT 1 FROM rent_invoices WHERE contract_id=?", (c["id"],)).fetchone()):
            raise ApiError(400, "Este inquilino ya tiene pagos o facturas anotados. Póngale fecha de fin en lugar de quitarlo.")
        con.execute("DELETE FROM rents WHERE contract_id=?", (c["id"],))
        con.execute("DELETE FROM month_amounts WHERE contract_id=?", (c["id"],))
        con.execute("DELETE FROM contracts WHERE id=?", (c["id"],))
        return None

    def set_ipc(self, con, c, data):
        """Programa la subida: desde el mes de esa fecha, la renta es la vigente más el porcentaje."""
        try:
            pct = round(float(str(data.get("pct")).replace(",", ".").replace("%", "")), 2)
        except (TypeError, ValueError):
            raise ApiError(400, "Escriba el porcentaje de subida, por ejemplo 2,8.")
        if not -20 <= pct <= 50 or pct == 0:
            raise ApiError(400, "El porcentaje de subida debe estar entre -20 y 50.")
        frm = ym_of(day(data, "date", "Escriba desde qué fecha se aplica la subida."))
        if frm <= max(cur_ym(), ym_of(c["start_date"])):
            raise ApiError(400, "La subida tiene que empezar en un mes posterior al actual y al de inicio del contrato.")
        if c["end_date"] and frm > ym_of(c["end_date"]):
            raise ApiError(400, "Esa fecha es posterior al fin del contrato.")
        con.execute("DELETE FROM rents WHERE contract_id=? AND from_ym>? AND pct IS NOT NULL", (c["id"], cur_ym()))
        rr = con.execute("SELECT * FROM rents WHERE contract_id=? ORDER BY from_ym", (c["id"],)).fetchall()
        new = raised(rent_at(rr, frm - 1), pct)
        con.execute("INSERT OR REPLACE INTO rents(contract_id, from_ym, rent, pct) VALUES(?,?,?,?)", (c["id"], frm, new, pct))
        return {"rent": new / 100}

    @staticmethod
    def from_ym(con, c):
        """Primer mes que cuenta para este contrato según la fecha «contar desde» de su propietario."""
        r = con.execute("SELECT u.count_from FROM users u JOIN properties p ON p.owner_id=u.id WHERE p.id=?", (c["property_id"],)).fetchone()
        return max(ym_of(c["start_date"]), ym_of(r["count_from"]) if r and r["count_from"] else 0,
                   ym_of(c["count_from"]) if c["count_from"] else 0)

    def contract_ym(self, c, data, con=None):
        try:
            ym = int(data.get("ym"))
        except (TypeError, ValueError):
            raise ApiError(400, "Mes no válido.")
        last = min(cur_ym(), ym_of(c["end_date"])) if c["end_date"] else cur_ym()
        first = self.from_ym(con, c) if con else ym_of(c["start_date"])
        if not first <= ym <= last:
            raise ApiError(400, "Mes no válido.")
        return ym

    def month_amount(self, con, c, ym):
        rr = con.execute("SELECT * FROM rents WHERE contract_id=? ORDER BY from_ym", (c["id"],)).fetchall()
        due_day = con.execute("SELECT due_day FROM properties WHERE id=?", (c["property_id"],)).fetchone()[0]
        o = con.execute("SELECT amount FROM month_amounts WHERE contract_id=? AND ym=?", (c["id"], ym)).fetchone()
        return month_info(c, rr, ym, due_day, o["amount"] if o else None)

    def paid_in(self, con, c, ym):
        return con.execute("SELECT COALESCE(SUM(amount),0) FROM rent_receipts WHERE contract_id=? AND ym=?", (c["id"], ym)).fetchone()[0]

    def add_receipt(self, con, c, data):
        """Anota un cobro de un mes: puede ser parcial, con su fecha y su forma de pago."""
        ym = self.contract_ym(c, data, con)
        if con.execute("SELECT 1 FROM agreement_months WHERE contract_id=? AND ym=?", (c["id"], ym)).fetchone():
            raise ApiError(400, "Ese mes está dentro de un acuerdo de pago: anote los pagos en el acuerdo.")
        amount = money(data, "amount", "Escriba cuánto ha cobrado.")
        left = self.month_amount(con, c, ym)[0] - self.paid_in(con, c, ym)
        if left <= 0:
            raise ApiError(400, "Ese mes ya está cobrado del todo.")
        if amount > left:
            raise ApiError(400, f"De ese mes solo faltan {left / 100:.2f} €.".replace(".", ",", 1))
        paid_on = day(data, "date") or date.today().isoformat()
        if paid_on > date.today().isoformat():
            raise ApiError(400, "La fecha del cobro no puede ser posterior a hoy.")
        method = data.get("method") or ""
        if method not in METHODS:
            raise ApiError(400, "Elija si ha cobrado en efectivo o por banco.")
        cur = con.execute("INSERT INTO rent_receipts(contract_id, ym, paid_on, amount, method, created_at) VALUES(?,?,?,?,?,?)",
                          (c["id"], ym, paid_on, amount, method, date.today().isoformat()))
        return {"id": cur.lastrowid, "left": (left - amount) / 100}

    def set_amount(self, con, c, data):
        """Corrige a mano lo que toca pagar un mes (por ejemplo, el reparto por días). Vacío: vuelve al calculado."""
        ym = self.contract_ym(c, data, con)
        if con.execute("SELECT 1 FROM agreement_months WHERE contract_id=? AND ym=?", (c["id"], ym)).fetchone():
            raise ApiError(400, "Ese mes está dentro de un acuerdo de pago y ya no se puede cambiar.")
        if str(data.get("amount") or "").strip():
            con.execute("INSERT OR REPLACE INTO month_amounts(contract_id, ym, amount) VALUES(?,?,?)",
                        (c["id"], ym, money(data, "amount", "Escriba el importe de ese mes.")))
        else:
            con.execute("DELETE FROM month_amounts WHERE contract_id=? AND ym=?", (c["id"], ym))
        return None

    def debt(self, con, c):
        """Meses anteriores al actual sin pagar y facturas sin pagar de un inquilino que todavía no están en ningún acuerdo.
        El mes en curso no entra: su renta se cobra aparte, junto con la primera cuota."""
        now = cur_ym()
        last = min(now, ym_of(c["end_date"])) if c["end_date"] else now
        covered = {r["ym"] for r in con.execute("SELECT ym FROM agreement_months WHERE contract_id=?", (c["id"],))}
        months = []
        for ym in range(max(self.from_ym(con, c), now - MONTHS_BACK), min(last, now - 1) + 1):
            if ym in covered:
                continue
            left = self.month_amount(con, c, ym)[0] - self.paid_in(con, c, ym)
            if left > 0:
                months.append((ym, left))
        utils = con.execute("SELECT id, amount FROM utilities WHERE contract_id=? AND paid_on IS NULL AND agreement_id IS NULL",
                            (c["id"],)).fetchall()
        return months, utils

    def new_agreement(self, con, c, data):
        """Acuerdo de pago: la deuda de hoy se paga con una cuota al mes, además de la renta si sigue viviendo allí."""
        months, utils = self.debt(con, c)
        if not months and not utils:
            raise ApiError(400, "Este inquilino no tiene deudas pendientes.")
        total = money(data, "total", "Escriba la deuda que se va a pagar con el acuerdo.")
        monthly = money(data, "monthly", "Escriba cuánto pagará al mes.")
        now = cur_ym()
        try:
            start = int(data.get("startYm"))
        except (TypeError, ValueError):
            start = now
        if start not in (now, now + 1):
            raise ApiError(400, "El acuerdo empieza este mes o el que viene.")
        lives = ym_of(c["start_date"]) <= start and (not c["end_date"] or ym_of(c["end_date"]) >= start)
        rent = rent_at(con.execute("SELECT * FROM rents WHERE contract_id=? ORDER BY from_ym", (c["id"],)).fetchall(), start) if lives else 0
        extra = monthly - rent
        if extra <= 0:
            raise ApiError(400, f"Lo que pague al mes tiene que ser más que la renta ({rent / 100:.2f} €) "
                                "para que la deuda vaya bajando.".replace(".", ",", 1))
        cur = con.execute("INSERT INTO agreements(contract_id, total, extra, start_ym, note, created_at) VALUES(?,?,?,?,?,?)",
                          (c["id"], total, extra, start, text(data, "note", 300), date.today().isoformat()))
        aid = cur.lastrowid
        con.executemany("INSERT INTO agreement_months(agreement_id, contract_id, ym, amount) VALUES(?,?,?,?)",
                        [(aid, c["id"], ym, amount) for ym, amount in months])
        con.executemany("UPDATE utilities SET agreement_id=? WHERE id=?", [(aid, u["id"]) for u in utils])
        return {"id": aid}

    def new_utility(self, con, owner_id, data):
        try:
            pid = int(data.get("propertyId"))
        except (TypeError, ValueError):
            raise ApiError(400, "Elija un inmueble.")
        prop = con.execute("SELECT * FROM properties WHERE id=? AND owner_id=? AND archived=0", (pid, owner_id)).fetchone()
        if not prop:
            raise ApiError(404, "Ese inmueble ya no existe.")
        if not prop["utilities"]:
            raise ApiError(400, "Ese inmueble no tiene activadas las facturas de suministros.")
        kind = data.get("kind")
        if kind not in KINDS:
            raise ApiError(400, "Elija de qué es la factura.")
        label = text(data, "label", 40, "Escriba de qué es la factura.") if kind == "otro" else ""
        amount = money(data, "amount", "Escriba el importe de la factura.")
        bill_date = day(data, "billDate", "Escriba la fecha de la factura.")
        c = con.execute("SELECT * FROM contracts WHERE property_id=? AND start_date<=? AND (end_date IS NULL OR end_date>=?)",
                        (pid, bill_date, bill_date)).fetchone()
        if not c:
            raise ApiError(400, "En esa fecha no había ningún inquilino en ese inmueble. Revise la fecha de la factura.")
        raw = data.get("pdf")
        try:
            blob = base64.b64decode(raw, validate=True) if isinstance(raw, str) and raw else b""
        except ValueError:
            blob = b""
        if not blob.startswith(b"%PDF-"):
            raise ApiError(400, "Elija el archivo PDF de la factura.")
        if len(blob) > MAX_PDF:
            raise ApiError(400, "El PDF es demasiado grande (máximo 5 MB).")
        name = secrets.token_hex(16) + ".pdf"
        with open(os.path.join(UPLOADS, name), "wb") as f:
            f.write(blob)
        cur = con.execute(
            "INSERT INTO utilities(property_id, contract_id, kind, label, amount, bill_date, file, created_at) VALUES(?,?,?,?,?,?,?,?)",
            (pid, c["id"], kind, label, amount, bill_date, name, date.today().isoformat()))
        return {"id": cur.lastrowid}

    def taxes_data(self, con, owner_id, lv, q):
        """Facturas de alquiler (ventas) y de suministros de un periodo, para los impuestos."""
        if lv["pagos"] < 2:
            raise ApiError(403, "No tiene permiso para ver este apartado.")
        if con.execute("SELECT taxes_off FROM users WHERE id=?", (owner_id,)).fetchone()[0]:
            raise ApiError(403, "El apartado Impuestos no está activado en esta cuenta.")
        need_feature(con, owner_id, "impuestos")
        try:
            year = int(q.get("year") or date.today().year)
            tri = int(q.get("q") or 0)
        except ValueError:
            raise ApiError(400, "Periodo no válido.")
        if not (2000 <= year <= 2100 and 0 <= tri <= 4):
            raise ApiError(400, "Periodo no válido.")
        a = date(year, 1 if not tri else 3 * tri - 2, 1)
        b = date(year, 12, 31) if not tri else (date(year, 3 * tri, calendar.monthrange(year, 3 * tri)[1]))
        sales = [dict(r) for r in con.execute(
            "SELECT i.*, c.tenant, c.tenant_nif, p.alias, p.address FROM rent_invoices i JOIN contracts c ON c.id=i.contract_id "
            "JOIN properties p ON p.id=c.property_id WHERE i.owner_id=? AND i.issue_date BETWEEN ? AND ? ORDER BY i.year, i.series, i.number",
            (owner_id, a.isoformat(), b.isoformat()))]
        sup = [dict(r) for r in con.execute(
            "SELECT u.*, c.tenant, p.alias, p.address FROM utilities u JOIN contracts c ON c.id=u.contract_id "
            "JOIN properties p ON p.id=u.property_id WHERE p.owner_id=? AND u.bill_date BETWEEN ? AND ? ORDER BY u.bill_date, u.id",
            (owner_id, a.isoformat(), b.isoformat()))] if lv["suministros"] >= 1 else []
        return {"year": year, "q": tri, "from": a.isoformat(), "to": b.isoformat(), "sales": sales, "supplies": sup}

    def taxes_zip(self):
        """ZIP para el asesor: facturas de alquiler y de suministros del periodo, con un resumen en CSV de cada grupo."""
        con = db()
        try:
            user = self.current_user(con)
            owner_id, role, lv = self.cartera(con, user, asesor=True)
            t = self.taxes_data(con, owner_id, lv, self.query())
            con.commit()
        finally:
            con.close()
        nombre = f"Impuestos {t['year']}" + (f" {t['q']}T" if t["q"] else "")
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
            self.taxes_into(z, t, nombre)
        data = buf.getvalue()
        self.send_bytes(200, data, "application/zip", [("Cache-Control", "no-store"),
                        ("Content-Disposition", f'attachment; filename="{nombre.replace(" ", "_")}.zip"')])

    def taxes_into(self, z, t, nombre):
        """Mete en el ZIP las facturas del periodo (alquiler y suministros) con un resumen CSV de cada grupo, dentro de la carpeta «nombre»."""
        def limpio(x):
            return re.sub(r'[\\/:*?"<>|]+', "-", str(x)).strip()[:80] or "sin-nombre"

        def num(c):
            return f"{c / 100:.2f}".replace(".", ",")
        if True:
            filas = ["Número;Fecha;Inmueble;Inquilino;NIF inquilino;Mes facturado;Base;IVA %;IVA;Retención %;Retención;Total;Archivo"]
            for i in t["sales"]:
                ref, arch = invoice_ref(i), f"Alquiler (ventas)/{invoice_ref(i)} {limpio(i['tenant'])}.pdf"
                filas.append(";".join([ref, i["issue_date"], i["alias"] or i["address"], i["tenant"], i["tenant_nif"],
                                       f"{MESES[i['ym'] % 12]} {i['ym'] // 12}", num(i["base"]), f"{i['iva_pct']:g}", num(i["iva"]),
                                       f"{i['irpf_pct']:g}", num(i["irpf"]), num(i["total"]), arch]))
                self._zip_file(z, f"{nombre}/{arch}", i["file"])
            tot = [sum(i[k] for i in t["sales"]) for k in ("base", "iva", "irpf", "total")]
            filas.append(";".join(["TOTAL", "", "", "", "", "", num(tot[0]), "", num(tot[1]), "", num(tot[2]), num(tot[3]), ""]))
            z.writestr(f"{nombre}/Alquiler (ventas).csv", "\ufeff" + "\r\n".join(filas))
            filas = ["Fecha;Inmueble;Inquilino;Tipo;Importe;Cobrada;Forma de cobro;Archivo"]
            for u in t["supplies"]:
                tipo = {"luz": "Luz", "agua": "Agua"}.get(u["kind"], u["label"] or "Otro")
                inm = limpio(u["alias"] or u["address"])
                arch = f"Suministros/{inm}/{u['bill_date']} {limpio(tipo)} {num(u['amount'])} EUR.pdf"
                filas.append(";".join([u["bill_date"], u["alias"] or u["address"], u["tenant"], tipo, num(u["amount"]), u["paid_on"] or "",
                                        {"efectivo": "Efectivo", "banco": "Banco"}.get(u["paid_method"], ""), arch]))
                self._zip_file(z, f"{nombre}/{arch}", u["file"])
            filas.append(";".join(["TOTAL", "", "", "", num(sum(u["amount"] for u in t["supplies"])), "", "", ""]))
            z.writestr(f"{nombre}/Suministros.csv", "\ufeff" + "\r\n".join(filas))

    def lote_zip(self):
        """Gestorías y asesores: un ZIP con el informe anual y las facturas del periodo de todos sus clientes, una carpeta por cliente."""
        con = db()
        try:
            user = self.current_user(con)
            q = self.query()
            try:
                year = int(q.get("year") or date.today().year)
                tri = int(q.get("q") or 0)
            except ValueError:
                raise ApiError(400, "Periodo no válido.")
            que = q.get("que") if q.get("que") in ("informes", "impuestos") else "todo"
            if is_gestoria(user):
                if not pro_user_active(con, user):
                    raise ApiError(403, paused_msg(con), "paused")
                g, sp = pro_ctx(con, user)
                if not (sp.get("cobros") or user["account_type"] == "gestoria"):
                    raise ApiError(403, "No tiene permiso para descargar los informes de los clientes.")
                clientes = con.execute("SELECT u.id, u.name FROM pro_clients c JOIN users u ON u.id=c.owner_id "
                                       "WHERE c.pro_id=? AND c.ended_at IS NULL ORDER BY u.name", (g["id"],)).fetchall()
            elif is_asesor(user):
                clientes = con.execute("SELECT u.id, u.name FROM members m JOIN users u ON u.id=m.owner_id "
                                       "WHERE m.user_id=? AND m.role='asesor' ORDER BY u.name", (user["id"],)).fetchall()
            else:
                raise ApiError(403, "Solo para gestorías y asesores.")
            full = {k: True for k in PERMS}
            lv = dict(levels(full), perms=full)
            buf, avisos = io.BytesIO(), []
            with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
                usados = set()
                for c in clientes:
                    carpeta = re.sub(r'[\\/:*?"<>|]+', "-", c["name"]).strip()[:60] or "cliente"
                    while carpeta in usados:
                        carpeta += " (2)"
                    usados.add(carpeta)
                    try:
                        if que in ("informes", "todo"):
                            z.writestr(f"{carpeta}/Informe {year}.pdf", self.report_bytes(con, user, c["id"], "helper", lv, year))
                        if que in ("impuestos", "todo"):
                            t = self.taxes_data(con, c["id"], lv, {"year": str(year), "q": str(tri)})
                            self.taxes_into(z, t, f"{carpeta}/Impuestos {year}" + (f" {tri}T" if tri else ""))
                    except ApiError as e:
                        avisos.append(f"{c['name']}: {e.msg}")
                z.writestr("LEAME.txt", "\ufeff" + (f"Kobro · {len(clientes)} clientes · {year}" + (f" · {tri}º trimestre" if tri else "") + "\r\n\r\n" +
                                                      ("No se ha podido incluir:\r\n" + "\r\n".join(avisos) if avisos else "Están todos los clientes.")))
            con.commit()
        finally:
            con.close()
        nombre = f"Clientes_{year}" + (f"_{tri}T" if tri else "")
        self.send_bytes(200, buf.getvalue(), "application/zip", [("Cache-Control", "no-store"),
                        ("Content-Disposition", f'attachment; filename="{nombre}.zip"')])

    def pro_logo(self):
        con = db()
        try:
            user = self.current_user(con)
            g, _ = pro_ctx(con, user)
            name = g["org_logo"] if g else ""
        finally:
            con.close()
        full = os.path.join(UPLOADS, name) if name else ""
        if not full or not os.path.isfile(full):
            raise ApiError(404, "No hay logo.")
        with open(full, "rb") as f:
            self.send_bytes(200, f.read(), "image/jpeg", [("Cache-Control", "no-store")])

    def asesor_info(self, con, user):
        return {"clients": [{"ownerId": r["id"], "name": r["name"], "impuestos": owner_plan(con, r["id"])["features"]["impuestos"]}
                            for r in con.execute("SELECT u.id, u.name FROM members m JOIN users u ON u.id=m.owner_id "
                                                 "WHERE m.user_id=? AND m.role='asesor' ORDER BY u.name", (user["id"],))]}

    def report_pdf(self):
        """Informe anual en PDF: cobros de alquiler y de suministros, deuda, ocupación y facturas, con gráficos."""
        con = db()
        try:
            user = self.current_user(con)
            owner_id, role, lv = self.cartera(con, user, asesor=True)
            if lv["pagos"] < 1:
                raise ApiError(403, "No tiene permiso para ver este informe.")
            try:
                year = int(self.query().get("year") or date.today().year)
            except ValueError:
                raise ApiError(400, "Año no válido.")
            pdf = self.report_bytes(con, user, owner_id, role, lv, year)
            con.commit()
        finally:
            con.close()
        self.send_bytes(200, pdf, "application/pdf", [("Cache-Control", "no-store"),
                        ("Content-Disposition", f'attachment; filename="Informe_{year}.pdf"')])

    def report_bytes(self, con, user, owner_id, role, lv, year):
        need_feature(con, owner_id, "impuestos")
        if True:
            st = self.state(con, user, owner_id, role, lv)
            owner = con.execute("SELECT * FROM users WHERE id=?", (owner_id,)).fetchone()
            utils = [dict(r) for r in con.execute(
                "SELECT u.*, p.alias, p.address FROM utilities u JOIN properties p ON p.id=u.property_id "
                "WHERE p.owner_id=? AND p.archived=0 AND substr(u.bill_date,1,4)=?", (owner_id, str(year)))] if lv["suministros"] >= 1 else []
            invs = con.execute("SELECT COUNT(*), COALESCE(SUM(base),0), COALESCE(SUM(iva),0), COALESCE(SUM(irpf),0), COALESCE(SUM(total),0) "
                               "FROM rent_invoices WHERE owner_id=? AND year=?", (owner_id, year)).fetchone()
        return annual_report(st, owner, year, utils, tuple(invs), brand_of(con, owner_id))

    @staticmethod
    def _zip_file(z, arcname, file):
        """Añade un PDF al ZIP; si el nombre ya existe (dos facturas iguales), le pone un número."""
        full = os.path.join(UPLOADS, file)
        if not os.path.isfile(full):
            return
        base, n = arcname, 2
        while arcname in z.namelist():
            arcname = base[:-4] + f" ({n}).pdf"
            n += 1
        z.write(full, arcname)

    def read_utility(self, con, owner_id, data):
        cfg = ai_config(con)
        if not ai_ready(cfg):
            raise ApiError(400, "La lectura con IA no está configurada.")
        try:
            pdf = base64.b64decode(str(data.get("pdf") or ""), validate=True)
        except ValueError:
            pdf = b""
        if not pdf.startswith(b"%PDF-") or len(pdf) > MAX_PDF:
            raise ApiError(400, "Elija el archivo PDF de la factura (máximo 5 MB).")
        out = ai_read_pdf(cfg, pdf)
        props = con.execute("SELECT id, address FROM properties WHERE owner_id=? AND archived=0 AND utilities=1", (owner_id,)).fetchall()
        out["propertyId"] = guess_property(props, out["address"]) if out["address"] else None
        out["provider"] = AI_NAMES[cfg["provider"]]
        return out

    def email_utility(self, con, owner_id, u):
        cfg = smtp_config(con)
        if not smtp_ready(cfg):
            raise ApiError(400, "El envío de correos no está configurado. Pídaselo al administrador.")
        c = con.execute("SELECT * FROM contracts WHERE id=?", (u["contract_id"],)).fetchone()
        if not c["email"]:
            raise ApiError(400, f"No tiene apuntado el correo de {c['tenant']}. Añádalo en la ficha del inmueble, en «Inquilinos».")
        p = con.execute("SELECT * FROM properties WHERE id=?", (u["property_id"],)).fetchone()
        owner = con.execute("SELECT name, fiscal_name FROM users WHERE id=?", (owner_id,)).fetchone()
        kind = {"luz": "luz", "agua": "agua"}.get(u["kind"], u["label"].lower())
        when = "/".join(str(int(x)) for x in reversed(u["bill_date"].split("-")))
        amount = f"{u['amount'] / 100:,.2f}".replace(",", " ").replace(".", ",").replace(" ", ".")
        with open(os.path.join(UPLOADS, u["file"]), "rb") as f:
            pdf = f.read()
        subject, body = render(con, "suministro_correo", {
            "nombre": c["tenant"].split()[0], "inquilino": c["tenant"], "direccion": p["address"], "inmueble": p["alias"] or p["address"],
            "propietario": owner["fiscal_name"] or owner["name"], "tipo": kind, "fecha": when, "importe": amount + " €"})
        today = date.today().isoformat()
        try:
            send_mail(cfg, c["email"], subject, body, pdf,
                      f"factura-{re.sub(r'[^a-z0-9]+', '-', kind) or 'suministro'}-{u['bill_date']}.pdf")
        except ApiError as e:
            con.execute("UPDATE utilities SET email_error=? WHERE id=?", (e.msg, u["id"]))
            con.commit()
            raise
        con.execute("UPDATE utilities SET email_sent_at=?, email_error=NULL, sent_at=COALESCE(sent_at, ?) WHERE id=?",
                    (today, today, u["id"]))
        return {"to": c["email"]}

    def new_invite(self, con, owner_id, data):
        """Añade una persona: se le envía un correo con un enlace para crear su contraseña (o entrar, si ya tiene cuenta)."""
        name = text(data, "name", 60, "Escriba el nombre de la persona.")
        email = text(data, "email", 120).lower()
        if not re.fullmatch(EMAIL_RE, email):
            raise ApiError(400, "Escriba el correo de la persona: le enviaremos el enlace para entrar.")
        perms = clean_perms(data.get("perms"))
        owner = con.execute("SELECT * FROM users WHERE id=?", (owner_id,)).fetchone()
        if email in (owner["email"], owner["phone"]):
            raise ApiError(400, "Ese correo es el suyo: escriba el de la persona que le va a ayudar.")
        if con.execute("SELECT 1 FROM members m JOIN users u ON u.id=m.user_id WHERE m.owner_id=? AND (u.email=? OR u.phone=?)",
                       (owner_id, email, email)).fetchone():
            raise ApiError(409, "Esa persona ya le está ayudando. Puede cambiar sus permisos en la lista.")
        con.execute("DELETE FROM invites WHERE owner_id=? AND email=?", (owner_id, email))
        plan = owner_plan(con, owner_id)
        used = (con.execute("SELECT COUNT(*) FROM members WHERE owner_id=? AND role<>'asesor'", (owner_id,)).fetchone()[0]
                + con.execute("SELECT COUNT(*) FROM invites WHERE owner_id=? AND role<>'asesor'", (owner_id,)).fetchone()[0])
        if plan["maxHelpers"] is not None and used >= plan["maxHelpers"]:
            n = plan["maxHelpers"]
            msg = (f"El plan {plan['name']} no incluye personas que le ayuden." if n == 0 else
                   f"El plan {plan['name']} permite {n} {'persona' if n == 1 else 'personas'} que le ayuden.")
            raise ApiError(403, msg + " Para añadir más, mejore su plan.", "plan:ayudantes")
        if not smtp_ready(smtp_config(con)):
            raise ApiError(503, "Ahora mismo no se pueden enviar correos. Póngase en contacto con Kobro.")
        code = "".join(secrets.choice(CODE_ALPHABET) for _ in range(8))
        con.execute("INSERT INTO invites(code, owner_id, name, role, perms2, created_at, email) VALUES(?,?,?,?,?,?,?)",
                    (code, owner_id, name, "custom", json.dumps(perms), date.today().isoformat(), email))
        return self.send_invite(con, code, owner_id, name, email)

    def send_invite(self, con, code, owner_id, name, email):
        """Genera un enlace nuevo (el anterior deja de valer) y lo envía por correo."""
        cfg = smtp_config(con)
        if not smtp_ready(cfg):
            raise ApiError(503, "Ahora mismo no se pueden enviar correos. Póngase en contacto con Kobro.")
        owner = con.execute("SELECT name FROM users WHERE id=?", (owner_id,)).fetchone()
        token = secrets.token_urlsafe(32)
        exists = con.execute("SELECT 1 FROM users WHERE email=? OR phone=?", (email, email)).fetchone()
        link = f"{self.base_url()}/app?invitacion={token}"
        role = (con.execute("SELECT role FROM invites WHERE code=?", (code,)).fetchone() or {"role": ""})["role"]
        subject, body = render(con, "invitacion_asesor" if role == "asesor" else "invitacion_existente" if exists else "invitacion_nueva",
                               {"nombre": name.split()[0], "propietario": owner["name"], "enlace": link})
        send_mail(cfg, email, subject, body)
        con.execute("UPDATE invites SET token_hash=?, expires_at=? WHERE code=?",
                    (hashlib.sha256(token.encode()).hexdigest(), int(time.time()) + INVITE_SECONDS, code))
        return {"email": email}

    def invite_by_token(self, con, data):
        token = str(data.get("token") or "").strip()
        inv = con.execute("SELECT i.*, u.name AS owner_name FROM invites i JOIN users u ON u.id=i.owner_id WHERE i.token_hash=?",
                          (hashlib.sha256(token.encode()).hexdigest(),)).fetchone() if token else None
        if not inv:
            raise ApiError(400, "Esa invitación no es válida o ya se ha usado. Pida a quien le invitó que se la envíe otra vez.")
        if inv["expires_at"] < time.time():
            raise ApiError(400, "Esa invitación ha caducado. Pida a quien le invitó que se la envíe otra vez.")
        return inv

    def invitation_info(self, con, data):
        inv = self.invite_by_token(con, data)
        exists = con.execute("SELECT 1 FROM users WHERE email=? OR phone=?", (inv["email"], inv["email"])).fetchone()
        return {"name": inv["name"], "email": inv["email"], "ownerName": inv["owner_name"], "hasAccount": bool(exists)}

    def invitation_accept(self, con, data):
        """Acepta la invitación: crea la cuenta (ya activada: el enlace llegó a su correo) o, si ya existe, comprueba su clave."""
        inv = self.invite_by_token(con, data)
        pin = str(data.get("pin") or "")
        user = con.execute("SELECT * FROM users WHERE email=? OR phone=?", (inv["email"], inv["email"])).fetchone()
        today = date.today().isoformat()
        if user:
            if not check_pin(pin, user["pass_hash"]):
                raise ApiError(401, "La clave no es correcta.")
            if user["blocked"]:
                raise ApiError(403, "Esta cuenta está desactivada. Póngase en contacto con Kobro.")
            con.execute("UPDATE users SET activated_at=COALESCE(activated_at, ?), must_set_pin=0 WHERE id=?", (today, user["id"]))
            uid = user["id"]
        else:
            valid_pin(pin)
            name = text(data, "name", 60) or inv["name"]
            phone = norm_phone(data.get("phone"))
            if phone and con.execute("SELECT 1 FROM users WHERE phone=?", (phone,)).fetchone():
                raise ApiError(409, "Ya hay una cuenta con ese móvil. Déjelo vacío o escriba otro.")
            plan = con.execute("SELECT id FROM plans ORDER BY sort, id LIMIT 1").fetchone()
            uid = con.execute("INSERT INTO users(name, phone, email, pass_hash, plan_id, created_at, activated_at, account_type) "
                              "VALUES(?,?,?,?,?,?,?,?)",
                              (name, phone or inv["email"], inv["email"], hash_pin(pin), plan["id"], today, today,
                               "asesor" if inv["role"] == "asesor" else "authorized")).lastrowid
        if uid != inv["owner_id"]:
            con.execute("INSERT OR REPLACE INTO members(owner_id, user_id, role, perms, perms2) VALUES(?,?,?,?,?)",
                        (inv["owner_id"], uid, inv["role"], inv["perms"], inv["perms2"]))
        con.execute("DELETE FROM invites WHERE code=?", (inv["code"],))
        self.start_session(con, uid)
        return {"ownerId": inv["owner_id"]}

    def accept_invite(self, con, data, user):
        code = re.sub(r"[^A-Z0-9]", "", str(data.get("code") or "").upper())
        inv = con.execute("SELECT * FROM invites WHERE code=?", (code,)).fetchone() if code else None
        if not inv:
            raise ApiError(404, "Ese código no es válido o ya se ha usado.")
        if inv["owner_id"] == user["id"]:
            raise ApiError(400, "Ese código es suyo: es para la persona a la que invita.")
        con.execute("INSERT OR REPLACE INTO members(owner_id, user_id, role, perms, perms2) VALUES(?,?,?,?,?)",
                    (inv["owner_id"], user["id"], inv["role"], inv["perms"], inv["perms2"]))
        con.execute("DELETE FROM invites WHERE code=?", (code,))
        return {"ownerId": inv["owner_id"]}

    def admin(self, con, m, seg, data, user):
        if not is_admin(user):
            raise ApiError(403, "Solo para administradores.")
        if m == "GET" and seg == ["overview"]:
            users = [{
                "id": u["id"], "name": u["name"], "phone": u["phone"], "createdAt": u["created_at"],
                "lastSeen": u["last_seen"], "planId": u["plan_id"], "blocked": bool(u["blocked"]),
                "properties": u["props"], "helpers": u["helpers"], "isAdmin": is_admin(u),
                "disabled": sorted(disabled_set(u)), "maxProps": u["max_props"],
                "email": u["email"], "activated": bool(u["activated_at"]), "countFrom": u["count_from"], "taxesEnabled": not u["taxes_off"],
                "authorized": is_authorized(con, u), "accountType": u["account_type"],
                "helps": [r["name"] for r in con.execute("SELECT o.name FROM members m JOIN users o ON o.id=m.owner_id WHERE m.user_id=?", (u["id"],))],
                "mustSetPin": bool(u["must_set_pin"]),
                "trialUntil": u["trial_until"] if u["trial_until"] and u["trial_until"] >= date.today().isoformat() else None,
                "planRequest": u["req_plan"], "planRequestDate": u["req_date"],
                "orgName": u["org_name"], "proPaid": bool(u["pro_paid"]), "proActive": pro_active(u) if u["account_type"] == "gestoria" else None,
                "referredBy": u["ref_by_name"], "referrals": u["n_refs"],
                "proClients": u["pro_clients"], "managedBy": u["managed_by"],
            } for u in con.execute(
                "SELECT u.*, (SELECT COUNT(*) FROM properties p WHERE p.owner_id=u.id AND p.archived=0) AS props, "
                "(SELECT plan_id FROM plan_requests r WHERE r.user_id=u.id) AS req_plan, "
                "(SELECT name FROM users x WHERE x.id=u.referred_by) AS ref_by_name, "
                "(SELECT COUNT(*) FROM users x WHERE x.referred_by=u.id) AS n_refs, "
                "(SELECT COUNT(*) FROM pro_clients c WHERE c.pro_id=u.id AND c.ended_at IS NULL) AS pro_clients, "
                "(SELECT g.org_name FROM pro_clients c JOIN users g ON g.id=c.pro_id WHERE c.owner_id=u.id AND c.ended_at IS NULL) AS managed_by, "
                "(SELECT created_at FROM plan_requests r WHERE r.user_id=u.id) AS req_date, "
                "(SELECT COUNT(*) FROM members m WHERE m.owner_id=u.id) AS helpers FROM users u ORDER BY u.id DESC")]
            plans = [dict(plan_json(p), kind=p["kind"]) for p in con.execute("SELECT * FROM plans ORDER BY sort, id")]
            return {"users": users, "plans": plans, "contactEmail": contact_email(con)}
        if seg == ["contact"] and m == "PUT":
            c = text(data, "email", 120)
            con.execute("INSERT OR REPLACE INTO settings(key, value) VALUES('contact_email', ?)", (c,))
            return {"contactEmail": contact_email(con)}
        if seg[:1] == ["smtp"]:
            return self.admin_smtp(con, m, seg[1:], data)
        if m == "GET" and seg == ["leads"]:
            return {"leads": [{"email": l["email"], "source": l["source"], "createdAt": l["created_at"], "consentAt": l["consent_at"],
                               "unsubscribed": l["unsubscribed_at"], "sent": l["sent_count"]}
                              for l in con.execute("SELECT * FROM leads ORDER BY id DESC")]}
        if seg == ["ipc"]:
            if m == "PUT":
                ym = str(data.get("ym") or "")
                if not re.fullmatch(r"20\d\d-(0[1-9]|1[0-2])", ym):
                    raise ApiError(400, "Elija el mes.")
                row = con.execute("SELECT value FROM settings WHERE key='ipc_manual'").fetchone()
                manual = json.loads(row["value"]) if row else {}
                if data.get("pct") in (None, ""):
                    manual.pop(ym, None)
                else:
                    try:
                        manual[ym] = round(float(str(data["pct"]).replace(",", ".")), 1)
                    except ValueError:
                        raise ApiError(400, "Escriba el porcentaje, por ejemplo 2,8.")
                    if not -20 <= manual[ym] <= 30:
                        raise ApiError(400, "Ese porcentaje no parece correcto.")
                con.execute("INSERT OR REPLACE INTO settings(key, value) VALUES('ipc_manual', ?)", (json.dumps(manual),))
                con.commit()
            return ipc_data(con, refresh=m == "GET")
        if seg[:1] == ["ai"]:
            return self.admin_ai(con, m, seg[1:], data)
        if seg[:1] == ["templates"]:
            return self.admin_templates(con, m, seg[1:], data)
        if m == "GET" and len(seg) == 3 and seg[0] == "users" and seg[2] == "properties":
            uid = self.int_seg(seg, 1)
            today = date.today().isoformat()
            return {"properties": [{
                "alias": p["alias"], "address": p["address"], "utilities": bool(p["utilities"]), "createdAt": p["created_at"],
                "tenant": p["tenant_now"], "bills": p["bills"],
            } for p in con.execute(
                "SELECT p.*, (SELECT c.tenant FROM contracts c WHERE c.property_id=p.id AND c.start_date<=? "
                "AND (c.end_date IS NULL OR c.end_date>=?) LIMIT 1) AS tenant_now, "
                "(SELECT COUNT(*) FROM utilities x WHERE x.property_id=p.id) AS bills "
                "FROM properties p WHERE p.owner_id=? AND p.archived=0 ORDER BY p.id", (today, today, uid))]}
        if m == "POST" and seg == ["users"]:
            name = text(data, "name", 60, "Escriba el nombre.")
            email = text(data, "email", 120).lower()
            if not re.fullmatch(EMAIL_RE, email):
                raise ApiError(400, "Escriba un correo válido.")
            if con.execute("SELECT 1 FROM users WHERE email=? OR phone=?", (email, email)).fetchone():
                raise ApiError(409, "Ya hay una cuenta con ese correo.")
            plan = con.execute("SELECT id FROM plans WHERE id=?", (data.get("planId"),)).fetchone() \
                or con.execute("SELECT id FROM plans ORDER BY sort, id LIMIT 1").fetchone()
            cfg = smtp_config(con)
            if not smtp_ready(cfg):
                raise ApiError(400, "Configure primero el correo (SMTP).")
            uid = con.execute("INSERT INTO users(name, phone, email, pass_hash, plan_id, created_at, must_set_pin) VALUES(?,?,?,?,?,?,1)",
                              (name, email, email, hash_pin(secrets.token_urlsafe(24)), plan["id"], date.today().isoformat())).lastrowid
            start_trial(con, uid)
            self.new_activation(con, con.execute("SELECT * FROM users WHERE id=?", (uid,)).fetchone(), cfg)
            return {"id": uid, "email": email}
        if m == "POST" and len(seg) == 3 and seg[0] == "users" and seg[2] == "wipe":
            return self.wipe_user(con, self.int_seg(seg, 1), data)
        if m == "POST" and len(seg) == 3 and seg[0] == "users" and seg[2] == "activation":
            target = con.execute("SELECT * FROM users WHERE id=?", (self.int_seg(seg, 1),)).fetchone()
            if not target:
                raise ApiError(404, "Ese usuario no existe.")
            if target["activated_at"]:
                raise ApiError(400, "Esa cuenta ya está activada.")
            if not target["email"]:
                raise ApiError(400, "Ese usuario no tiene correo.")
            cfg = smtp_config(con)
            if not smtp_ready(cfg):
                raise ApiError(400, "Configure primero el correo (SMTP).")
            self.new_activation(con, target, cfg)
            return {"email": target["email"]}
        if m == "POST" and len(seg) == 3 and seg[0] == "users" and seg[2] == "reset":
            uid = self.int_seg(seg, 1)
            target = con.execute("SELECT name FROM users WHERE id=?", (uid,)).fetchone()
            if not target:
                raise ApiError(404, "Ese usuario no existe.")
            code = "".join(secrets.choice(CODE_ALPHABET) for _ in range(8))
            con.execute("INSERT OR REPLACE INTO resets(user_id, code_hash, expires_at) VALUES(?,?,?)",
                        (uid, hashlib.sha256(code.encode()).hexdigest(), int(time.time()) + RESET_SECONDS))
            return {"code": code, "name": target["name"]}
        if m == "PUT" and len(seg) == 2 and seg[0] == "users":
            uid = self.int_seg(seg, 1)
            if not con.execute("SELECT 1 FROM users WHERE id=?", (uid,)).fetchone():
                raise ApiError(404, "Ese usuario no existe.")
            if "proPaid" in data:
                con.execute("UPDATE users SET pro_paid=? WHERE id=?", (1 if data["proPaid"] else 0, uid))
            if "trialDays" in data:  # alargar la prueba de una gestoría
                try:
                    n = int(data["trialDays"])
                except (TypeError, ValueError):
                    raise ApiError(400, "Escriba los días.")
                con.execute("UPDATE users SET trial_until=? WHERE id=?", ((date.today() + timedelta(days=n)).isoformat(), uid))
            if "planId" in data:
                if not con.execute("SELECT 1 FROM plans WHERE id=?", (data["planId"],)).fetchone():
                    raise ApiError(400, "Ese plan no existe.")
                con.execute("UPDATE users SET plan_id=? WHERE id=?", (data["planId"], uid))
                con.execute("DELETE FROM plan_requests WHERE user_id=?", (uid,))
            if "accountType" in data:
                t = data["accountType"]
                if t not in ("owner", "authorized"):
                    raise ApiError(400, "Tipo de cuenta no válido.")
                if t == "authorized" and con.execute("SELECT 1 FROM properties WHERE owner_id=? AND archived=0", (uid,)).fetchone():
                    raise ApiError(400, "Esta cuenta tiene inmuebles propios: no puede pasar a usuario autorizado.")
                con.execute("UPDATE users SET account_type=? WHERE id=?", (t, uid))
            if "taxesEnabled" in data:
                con.execute("UPDATE users SET taxes_off=? WHERE id=?", (0 if data["taxesEnabled"] else 1, uid))
            if data.get("activate"):
                if con.execute("SELECT must_set_pin FROM users WHERE id=?", (uid,)).fetchone()[0]:
                    raise ApiError(400, "Este usuario todavía no ha creado su contraseña: reenvíele el correo.")
                con.execute("UPDATE users SET activated_at=COALESCE(activated_at, ?) WHERE id=?", (date.today().isoformat(), uid))
                con.execute("DELETE FROM activations WHERE user_id=?", (uid,))
            if "maxProps" in data:
                v = data["maxProps"]
                if v is None or str(v).strip() == "":
                    v = None
                else:
                    try:
                        v = int(v)
                    except (TypeError, ValueError):
                        raise ApiError(400, "El límite debe ser un número.")
                    if v < 0:
                        raise ApiError(400, "El límite no puede ser negativo.")
                con.execute("UPDATE users SET max_props=? WHERE id=?", (v, uid))
            if "disabled" in data:
                off = data["disabled"]
                if not isinstance(off, list) or any(x not in MODULES for x in off):
                    raise ApiError(400, "Apartado no válido.")
                con.execute("UPDATE users SET disabled=? WHERE id=?", (",".join(sorted(set(off))), uid))
            if "blocked" in data:
                if uid == user["id"] and data["blocked"]:
                    raise ApiError(400, "No puede desactivar su propia cuenta.")
                con.execute("UPDATE users SET blocked=? WHERE id=?", (1 if data["blocked"] else 0, uid))
                if data["blocked"]:
                    con.execute("DELETE FROM sessions WHERE user_id=?", (uid,))
            return None
        if m == "PUT" and len(seg) == 2 and seg[0] == "plans":
            pid = self.int_seg(seg, 1)
            if not con.execute("SELECT 1 FROM plans WHERE id=?", (pid,)).fetchone():
                raise ApiError(404, "Ese plan no existe.")

            def limit(key):
                v = data.get(key)
                if v is None or v == "":
                    return None
                try:
                    v = int(v)
                except (TypeError, ValueError):
                    raise ApiError(400, "Los límites deben ser números.")
                if v < 0:
                    raise ApiError(400, "Los límites no pueden ser negativos.")
                return v
            con.execute("UPDATE plans SET name=?, price=?, max_properties=?, max_helpers=? WHERE id=?",
                        (text(data, "name", 30, "El plan necesita un nombre."), text(data, "price", 30),
                         limit("maxProperties"), limit("maxHelpers"), pid))
            if "priceYear" in data:
                con.execute("UPDATE plans SET price_year=? WHERE id=?", (text(data, "priceYear", 30), pid))
            for f in FEATURES:
                if f in (data.get("features") or {}):
                    con.execute(f"UPDATE plans SET f_{f}=? WHERE id=?", (1 if data["features"][f] else 0, pid))
            return None
        raise ApiError(404, "No encontrado.")

    def wipe_user(self, con, uid, data):
        """Superadmin: borra los movimientos de un usuario (y, si se pide, también sus inmuebles e inquilinos)."""
        u = con.execute("SELECT * FROM users WHERE id=?", (uid,)).fetchone()
        if not u:
            raise ApiError(404, "Ese usuario no existe.")
        mode = data.get("mode")
        if mode not in ("datos", "todo"):
            raise ApiError(400, "Elija qué quiere borrar.")
        ident = (u["email"] or u["phone"]).lower()
        if str(data.get("confirm") or "").strip().lower() != ident:
            raise ApiError(400, f"Para confirmar, escriba exactamente {ident}.")
        count_from = day(data, "countFrom")
        props = [r["id"] for r in con.execute("SELECT id FROM properties WHERE owner_id=?", (uid,))]
        q = ",".join("?" * len(props)) or "NULL"
        cids = [r["id"] for r in con.execute(f"SELECT id FROM contracts WHERE property_id IN ({q})", props)]
        qc = ",".join("?" * len(cids)) or "NULL"
        aids = [r["id"] for r in con.execute(f"SELECT id FROM agreements WHERE contract_id IN ({qc})", cids)]
        qa = ",".join("?" * len(aids)) or "NULL"
        files = [r["file"] for r in con.execute(f"SELECT file FROM utilities WHERE property_id IN ({q})", props)]
        files += [r["file"] for r in con.execute(f"SELECT file FROM rent_invoices WHERE contract_id IN ({qc})", cids)]
        con.execute(f"DELETE FROM rent_invoices WHERE contract_id IN ({qc})", cids)
        con.execute(f"DELETE FROM agreement_payments WHERE agreement_id IN ({qa})", aids)
        con.execute(f"DELETE FROM agreement_months WHERE agreement_id IN ({qa})", aids)
        con.execute(f"DELETE FROM agreements WHERE id IN ({qa})", aids)
        for t in ("rent_receipts", "rent_payments", "month_amounts"):
            con.execute(f"DELETE FROM {t} WHERE contract_id IN ({qc})", cids)
        con.execute(f"DELETE FROM utilities WHERE property_id IN ({q})", props)
        con.execute(f"DELETE FROM payments WHERE property_id IN ({q})", props)
        if con.execute("SELECT 1 FROM sqlite_master WHERE name='issues'").fetchone():
            con.execute(f"DELETE FROM issues WHERE property_id IN ({q})", props)
        if mode == "todo":
            con.execute(f"DELETE FROM rents WHERE contract_id IN ({qc})", cids)
            con.execute(f"DELETE FROM contracts WHERE id IN ({qc})", cids)
            con.execute(f"DELETE FROM properties WHERE id IN ({q})", props)
        con.execute("UPDATE users SET count_from=? WHERE id=?", (count_from, uid))
        con.commit()
        for f in files:  # los PDF se borran cuando los datos ya no los usan
            try:
                os.remove(os.path.join(UPLOADS, f))
            except OSError:
                pass
        return {"properties": 0 if mode == "todo" else len(props), "contracts": 0 if mode == "todo" else len(cids)}

    # ---------- avisos en el móvil ----------
    def push_api(self, con, user, m, seg, data):
        if seg == ["key"] and m == "GET":
            return {"key": vapid_keys(con)[1],
                    "active": bool(con.execute("SELECT 1 FROM push_subs WHERE user_id=?", (user["id"],)).fetchone())}
        endpoint = str(data.get("endpoint") or "").strip()
        if seg == ["subscribe"] and m == "POST":
            if not endpoint.startswith("https://") or len(endpoint) > 1000:
                raise ApiError(400, "Este móvil no permite avisos.")
            con.execute("INSERT OR REPLACE INTO push_subs(user_id, endpoint, created_at) VALUES(?,?,?)",
                        (user["id"], endpoint, date.today().isoformat()))
            return None
        if seg == ["unsubscribe"] and m == "POST":
            if endpoint:
                con.execute("DELETE FROM push_subs WHERE user_id=? AND endpoint=?", (user["id"], endpoint))
            else:
                con.execute("DELETE FROM push_subs WHERE user_id=?", (user["id"],))
            return None
        if seg == ["test"] and m == "POST":
            con.commit()
            if not push_send(con, user["id"], "Avisos activados", "Así le avisaremos cuando un inquilino se retrase en el pago.", "/app?tab=pendiente"):
                raise ApiError(502, "No se ha podido enviar el aviso a este móvil. Pruebe a desactivar los avisos y activarlos otra vez.")
            return None
        raise ApiError(404, "No encontrado.")

    # ---------- gestorías ----------
    def pro_info(self, con, user):
        g, perms = pro_ctx(con, user)
        if not g:
            return None
        plan = con.execute("SELECT * FROM plans WHERE id=?", (g["plan_id"],)).fetchone()
        return {"org": g["org_name"] or g["name"], "plan": plan_json(plan), "paid": bool(g["pro_paid"]),
                "trialUntil": None if g["pro_paid"] else g["trial_until"], "contact": contact_email(con),
                "used": pro_usage(con, g["id"]), "boss": user["account_type"] == "gestoria", "perms": perms, "logo": bool(g["org_logo"]),
                "clients": con.execute("SELECT COUNT(*) FROM pro_clients WHERE pro_id=? AND ended_at IS NULL", (g["id"],)).fetchone()[0],
                "staff": [{"userId": r["user_id"], "name": r["name"], "email": r["email"], "pending": bool(r["must_set_pin"]),
                           "perms": (lambda d: {k: bool(d.get(k)) for k in STAFF_PERMS})(json.loads(r["perms"] or "{}"))}
                          for r in con.execute("SELECT s.user_id, s.perms, u.name, u.email, u.must_set_pin FROM pro_staff s JOIN users u ON u.id=s.user_id "
                                               "WHERE s.pro_id=? ORDER BY u.name", (g["id"],))] if user["account_type"] == "gestoria" else []}

    def pro_team(self, con, g, m, seg, data):
        """Equipo (empleados con permisos) y logo de la gestoría."""
        if seg == ["brand"] and m == "POST":
            raw = str(data.get("logo") or "")
            old = g["org_logo"]
            if not raw:
                con.execute("UPDATE users SET org_logo='' WHERE id=?", (g["id"],))
            else:
                if not raw.startswith("data:image/jpeg;base64,"):
                    raise ApiError(400, "Elija una imagen del logo (foto o archivo).")
                try:
                    jpg = base64.b64decode(raw.split(",", 1)[1], validate=True)
                except ValueError:
                    raise ApiError(400, "No se ha podido leer la imagen.")
                if not jpg.startswith(b"\xff\xd8") or len(jpg) > 600_000 or not jpeg_size(jpg):
                    raise ApiError(400, "La imagen no vale. Pruebe con otra más pequeña.")
                name = f"logo-{g['id']}-{secrets.token_hex(6)}.jpg"
                os.makedirs(UPLOADS, exist_ok=True)
                with open(os.path.join(UPLOADS, name), "wb") as f:
                    f.write(jpg)
                con.execute("UPDATE users SET org_logo=? WHERE id=?", (name, g["id"]))
            if old:
                try:
                    os.remove(os.path.join(UPLOADS, old))
                except OSError:
                    pass
            return None
        if seg == ["staff"] and m == "POST":
            name = text(data, "name", 60, "Escriba el nombre de la persona.")
            email = text(data, "email", 120).lower()
            if not re.fullmatch(EMAIL_RE, email):
                raise ApiError(400, "Escriba el correo de la persona: le enviaremos un enlace para crear su contraseña.")
            if con.execute("SELECT 1 FROM users WHERE email=? OR phone=?", (email, email)).fetchone():
                raise ApiError(409, "Ya hay una cuenta con ese correo. Para el equipo hace falta un correo que no se use en Kobro.")
            plan = con.execute("SELECT * FROM plans WHERE id=?", (g["plan_id"],)).fetchone()
            n = con.execute("SELECT COUNT(*) FROM pro_staff WHERE pro_id=?", (g["id"],)).fetchone()[0]
            if plan["max_helpers"] is not None and n >= plan["max_helpers"]:
                c = contact_email(con)
                raise ApiError(403, f"Su plan permite {plan['max_helpers']} personas en el equipo. Para ampliarlo, escriba a {c}." if c else
                               f"Su plan permite {plan['max_helpers']} personas en el equipo.")
            cfg = smtp_config(con)
            if not smtp_ready(cfg):
                raise ApiError(503, "Ahora mismo no se pueden enviar correos. Hable con el administrador de la app.")
            perms = {k: bool((data.get("perms") or {}).get(k)) for k in STAFF_PERMS}
            today = date.today().isoformat()
            uid = con.execute("INSERT INTO users(name, phone, email, pass_hash, plan_id, created_at, account_type, must_set_pin) "
                              "VALUES(?,?,?,?,?,?,'empleado',1)", (name, email, email, hash_pin(secrets.token_urlsafe(24)), g["plan_id"], today)).lastrowid
            con.execute("INSERT INTO pro_staff(pro_id, user_id, perms, created_at) VALUES(?,?,?,?)", (g["id"], uid, json.dumps(perms), today))
            token = secrets.token_urlsafe(32)
            subject, body = render(con, "alta_empleado", {"nombre": name.split()[0], "gestoria": g["org_name"] or g["name"],
                                                          "enlace": f"{self.base_url()}/app?activar={token}"})
            send_mail(cfg, email, subject, body)
            con.execute("INSERT OR REPLACE INTO activations(user_id, token_hash, expires_at, invite) VALUES(?,?,?,'')",
                        (uid, hashlib.sha256(token.encode()).hexdigest(), int(time.time()) + INVITE_SECONDS))
            return {"id": uid}
        if len(seg) == 2 and seg[0] == "staff":
            uid = self.int_seg(seg, 1)
            if not con.execute("SELECT 1 FROM pro_staff WHERE pro_id=? AND user_id=?", (g["id"], uid)).fetchone():
                raise ApiError(404, "Esa persona ya no está en su equipo.")
            if m == "PUT":
                perms = {k: bool((data.get("perms") or {}).get(k)) for k in STAFF_PERMS}
                con.execute("UPDATE pro_staff SET perms=? WHERE user_id=?", (json.dumps(perms), uid))
                return None
            if m == "DELETE":  # la cuenta del empleado se borra: no tiene datos propios
                self.purge_user(con, uid)
                return None
        raise ApiError(404, "No encontrado.")

    def pro_client(self, con, user, owner_id):
        link = con.execute("SELECT * FROM pro_clients WHERE pro_id=? AND owner_id=? AND ended_at IS NULL", (user["id"], owner_id)).fetchone()
        if not link:
            raise ApiError(404, "Ese cliente ya no está en su lista.")
        return link, con.execute("SELECT * FROM users WHERE id=?", (owner_id,)).fetchone()

    def pro_invite(self, con, user, client, email, tid):
        """Pone el correo al cliente y le envía el enlace para crear su contraseña."""
        cfg = smtp_config(con)
        if not smtp_ready(cfg):
            raise ApiError(503, "Ahora mismo no se pueden enviar correos. Hable con el administrador de la app.")
        email = (email or "").strip().lower()[:120]
        if not re.fullmatch(EMAIL_RE, email):
            raise ApiError(400, "Escriba el correo del cliente: le enviaremos un enlace para crear su contraseña.")
        other = con.execute("SELECT id FROM users WHERE (email=? OR phone=?) AND id<>?", (email, email, client["id"])).fetchone()
        if other:
            raise ApiError(409, "Ya hay una cuenta con ese correo. Pídale a ese propietario que le invite desde su app "
                                "(Cuenta → Añadir una persona).")
        con.execute("UPDATE users SET email=?, phone=?, must_set_pin=1 WHERE id=?", (email, email, client["id"]))
        token = secrets.token_urlsafe(32)
        subject, body = render(con, tid, {"nombre": client["name"].split()[0], "gestoria": user["org_name"] or user["name"],
                                          "enlace": f"{self.base_url()}/app?activar={token}"})
        send_mail(cfg, email, subject, body)
        con.execute("INSERT OR REPLACE INTO activations(user_id, token_hash, expires_at, invite) VALUES(?,?,?,'')",
                    (client["id"], hashlib.sha256(token.encode()).hexdigest(), int(time.time()) + INVITE_SECONDS))

    def pro_api(self, con, user, m, seg, data):
        if not is_gestoria(user):
            raise ApiError(403, "Solo para cuentas de gestoría.")
        g, sp = pro_ctx(con, user)
        if not g:
            raise ApiError(403, "Su gestoría ya no le ha dado acceso.")
        boss = user["account_type"] == "gestoria"
        if seg[:1] == ["staff"] or seg[:1] == ["brand"]:
            if not boss:
                raise ApiError(403, "Solo la gestoría puede cambiar esto.")
            return self.pro_team(con, g, m, seg, data)
        if seg[:1] == ["clients"] and not (m == "GET" and seg == ["clients"]) and not sp["clientes"]:
            raise ApiError(403, "No tiene permiso para dar de alta ni gestionar clientes. Pídaselo a su gestoría.")
        user = g  # a partir de aquí se trabaja en nombre de la gestoría
        access_ok = ("none", "ver", "anotar")
        if seg == ["clients"] and m == "GET":
            full = {k: True for k in PERMS}
            lv = dict(levels(full), perms=full)
            today = date.today()
            now = today.year * 12 + today.month - 1
            out = []
            for link in con.execute("SELECT c.*, u.name, u.email, u.activated_at, u.must_set_pin FROM pro_clients c "
                                    "JOIN users u ON u.id=c.owner_id WHERE c.pro_id=? AND c.ended_at IS NULL ORDER BY u.name", (user["id"],)):
                st = self.state(con, user, link["owner_id"], "helper", lv)
                debe = cobrado = previsto = 0
                for p in st["properties"]:
                    for ct in p["contracts"]:
                        for mo in ct["months"]:
                            falta = max(0, round(mo["rent"] * 100) - round(mo["paid"] * 100))
                            if mo["ym"] == now and not mo["agreementId"]:
                                previsto += round(mo["rent"] * 100)
                                cobrado += round(mo["paid"] * 100)
                            if not mo["agreementId"] and falta and (mo["ym"] < now or mo["due"] < today.day):
                                debe += falta
                debe += sum(round(u["amount"] * 100) for u in st["utilities"] if not u["paidOn"] and not u["agreementId"])
                out.append({"id": link["owner_id"], "name": link["name"], "email": link["email"], "access": link["access"],
                            "pending": bool(link["email"] and link["must_set_pin"]), "properties": len(st["properties"]),
                            "debt": debe / 100, "paidMonth": cobrado / 100, "expectedMonth": previsto / 100, "since": link["created_at"]})
            return {"clients": out}
        if seg == ["clients"] and m == "POST":
            name = text(data, "name", 60)
            if len(name) < 2:
                raise ApiError(400, "Escriba el nombre del cliente.")
            access = data.get("access") if data.get("access") in access_ok else "none"
            own = con.execute("SELECT id FROM plans WHERE kind='owner' ORDER BY sort, id LIMIT 1").fetchone()["id"]
            placeholder = f"cliente-{secrets.token_hex(8)}@sin-acceso"  # no se puede entrar con esta cuenta
            today = date.today().isoformat()
            cid = con.execute("INSERT INTO users(name, phone, email, pass_hash, plan_id, created_at, activated_at, account_type) "
                              "VALUES(?,?,'',?,?,?,?,'owner')", (name, placeholder, hash_pin(secrets.token_urlsafe(24)), own, today, today)).lastrowid
            con.execute("INSERT INTO members(owner_id, user_id, role, perms2) VALUES(?,?,'gestoria',?)",
                        (cid, user["id"], json.dumps({k: True for k in PERMS})))
            con.execute("INSERT INTO pro_clients(pro_id, owner_id, access, created_at) VALUES(?,?,?,?)", (user["id"], cid, access, today))
            if access != "none":
                self.pro_invite(con, user, con.execute("SELECT * FROM users WHERE id=?", (cid,)).fetchone(), data.get("email"), "alta_gestoria")
            return {"id": cid}
        if len(seg) >= 2 and seg[0] == "clients":
            owner_id = self.int_seg(seg, 1)
            link, client = self.pro_client(con, user, owner_id)
            if m == "PUT" and len(seg) == 2:
                access = data.get("access")
                if access not in access_ok:
                    raise ApiError(400, "Elija qué puede hacer el cliente.")
                if access != "none" and not client["email"]:
                    self.pro_invite(con, user, client, data.get("email"), "alta_gestoria")
                con.execute("UPDATE pro_clients SET access=? WHERE id=?", (access, link["id"]))
                if access == "none" and client["email"]:
                    con.execute("DELETE FROM sessions WHERE user_id=?", (owner_id,))  # deja de entrar al momento
                return None
            if m == "POST" and seg[2:] == ["resend"]:
                if not client["email"] or not client["must_set_pin"]:
                    raise ApiError(400, "Este cliente ya ha creado su contraseña.")
                self.pro_invite(con, user, client, client["email"], "alta_gestoria")
                return None
            if m == "POST" and seg[2:] == ["end"]:
                # Deja de llevarlo: el cliente conserva su cuenta y sus datos, con 30 días del plan Básico.
                if not client["email"]:
                    self.pro_invite(con, user, client, data.get("email"), "fin_gestoria")
                con.execute("UPDATE pro_clients SET ended_at=? WHERE id=?", (date.today().isoformat(), link["id"]))
                con.execute("DELETE FROM members WHERE owner_id=? AND user_id=?", (owner_id, user["id"]))
                start_trial(con, owner_id)
                return None
            if m == "DELETE" and len(seg) == 2:
                if str(data.get("confirm") or "").strip().lower() != client["name"].strip().lower():
                    raise ApiError(400, f"Para confirmar, escriba exactamente el nombre del cliente: {client['name']}.")
                if client["email"] and client["activated_at"] and not client["must_set_pin"]:
                    raise ApiError(400, "Este cliente entra en la app con su clave: sus datos son suyos. "
                                        "Puede dejar de llevarlo, pero solo él puede borrar su cuenta.")
                self.purge_user(con, owner_id)
                return None
        raise ApiError(404, "No encontrado.")

    def delete_account(self, con, user, data):
        """El propio usuario borra su cuenta y todo lo suyo, al momento y sin vuelta atrás."""
        if is_admin(user):
            raise ApiError(400, "Las cuentas de administrador no se pueden borrar desde aquí.")
        if not check_pin(str(data.get("pin") or ""), user["pass_hash"]):
            raise ApiError(400, "La clave no es correcta.")
        if is_gestoria(user) and con.execute("SELECT 1 FROM pro_clients c JOIN users u ON u.id=c.owner_id "
                                             "WHERE c.pro_id=? AND c.ended_at IS NULL AND u.email=''", (user["id"],)).fetchone():
            raise ApiError(400, "Antes de borrar su cuenta, dé acceso o borre a los clientes que no entran en la app: "
                                "si no, se quedarían sin forma de ver sus alquileres.")
        self.purge_user(con, user["id"])
        self.set_cookie("", 0)
        return None

    def purge_user(self, con, uid):
        """Borra una cuenta y todo lo suyo (con sus PDF)."""
        u = con.execute("SELECT * FROM users WHERE id=?", (uid,)).fetchone()
        self.wipe_user(con, uid, {"mode": "todo", "confirm": (u["email"] or u["phone"]).lower()})
        files = [r["file"] for r in con.execute("SELECT file FROM rent_invoices WHERE owner_id=?", (uid,))]
        con.execute("DELETE FROM rent_invoices WHERE owner_id=?", (uid,))
        for t in ("sessions", "resets", "activations"):
            con.execute(f"DELETE FROM {t} WHERE user_id=?", (uid,))
        con.execute("DELETE FROM members WHERE owner_id=? OR user_id=?", (uid, uid))
        con.execute("DELETE FROM invites WHERE owner_id=?", (uid,))
        con.execute("DELETE FROM plan_requests WHERE user_id=?", (uid,))
        for t in ("push_subs", "push_sent", "notices"):
            con.execute(f"DELETE FROM {t} WHERE user_id=?", (uid,))
        for r in con.execute("SELECT user_id FROM pro_staff WHERE pro_id=?", (uid,)).fetchall():  # el equipo de una gestoría que se borra
            con.execute("DELETE FROM sessions WHERE user_id=?", (r["user_id"],))
            con.execute("UPDATE users SET blocked=1 WHERE id=?", (r["user_id"],))
        con.execute("DELETE FROM pro_staff WHERE pro_id=? OR user_id=?", (uid, uid))
        con.execute("DELETE FROM pro_clients WHERE pro_id=? OR owner_id=?", (uid, uid))
        con.execute("DELETE FROM users WHERE id=?", (uid,))
        con.commit()
        for f in files:
            try:
                os.remove(os.path.join(UPLOADS, f))
            except OSError:
                pass

    def admin_templates(self, con, m, seg, data):
        if m == "GET" and not seg:
            out = []
            for tid, t in TEMPLATES.items():
                subject, body = template(con, tid)
                out.append({"id": tid, "name": t["name"], "channel": t["channel"], "hasSubject": t["subject"] is not None,
                            "subject": subject if t["subject"] is not None else None, "body": body,
                            "defaultSubject": t["subject"], "defaultBody": t["body"], "vars": t["vars"],
                            "custom": body != t["body"] or (t["subject"] is not None and subject != t["subject"])})
            return {"templates": out}
        if m == "PUT" and len(seg) == 1 and seg[0] in TEMPLATES:
            tid, t = seg[0], TEMPLATES[seg[0]]
            if data.get("reset"):
                con.execute("DELETE FROM settings WHERE key IN (?, ?)", (f"tpl_{tid}_subject", f"tpl_{tid}_body"))
                return None
            subject = str(data.get("subject") or "").strip()[:300] if t["subject"] is not None else ""
            body = str(data.get("body") or "").replace("\r\n", "\n").strip()[:5000]
            if not body:
                raise ApiError(400, "El texto no puede quedar vacío. Para volver al original, pulse «Restaurar el original».")
            if t["subject"] is not None and not subject:
                raise ApiError(400, "El asunto no puede quedar vacío.")
            malas = sorted({v for v in re.findall(r"\{(\w+)\}", subject + body) if v not in t["vars"]})
            if malas:
                raise ApiError(400, "Estas variables no existen en este mensaje: " + ", ".join("{" + v + "}" for v in malas) +
                               ". Use solo las de la lista.")
            for k, v, default in (("subject", subject, t["subject"]), ("body", body, t["body"])):
                if v and v != default:
                    con.execute("INSERT OR REPLACE INTO settings(key, value) VALUES(?,?)", (f"tpl_{tid}_{k}", v))
                else:
                    con.execute("DELETE FROM settings WHERE key=?", (f"tpl_{tid}_{k}",))
            return None
        raise ApiError(404, "No encontrado.")

    def admin_ai(self, con, m, seg, data):
        cfg = ai_config(con)
        if m == "GET" and not seg:
            return {"provider": cfg["provider"], "model": cfg["model"], "hasKey": bool(cfg["key"]), "ready": ai_ready(cfg),
                    "defaults": AI_MODELS, "names": AI_NAMES}
        if m == "PUT" and not seg:
            prov = data.get("provider") or ""
            if prov not in AI_MODELS and prov != "":
                raise ApiError(400, "Elija el proveedor de IA.")
            new = {"provider": prov, "model": text(data, "model", 80)}
            if data.get("clearKey"):
                new["key"] = ""
            elif str(data.get("key") or "").strip():
                new["key"] = str(data["key"]).strip()[:300]
            con.executemany("INSERT OR REPLACE INTO settings(key, value) VALUES(?,?)", [("ai_" + k, v) for k, v in new.items()])
            return None
        if m == "POST" and seg == ["test"]:
            if not ai_ready(cfg):
                raise ApiError(400, "Guarde primero el proveedor y la clave.")
            doc = PdfDoc()
            for i, (t, size, bold) in enumerate([("Eléctrica de Prueba S.A.", 16, True), ("FACTURA DE ELECTRICIDAD", 12, True),
                                                 ("Fecha de factura: 03/11/2026", 11, False), ("Periodo: 01/10/2026 - 31/10/2026", 11, False),
                                                 ("Dirección de suministro: Calle Sol 3, 2º B, 30001 Murcia", 11, False),
                                                 ("TOTAL A PAGAR: 45,30 €", 14, True)]):
                doc.text(60, 780 - i * 28, t, size, bold)
            out = ai_read_pdf(cfg, doc.bytes())
            out["expected"] = {"kind": "luz", "amount": 45.3, "billDate": "2026-11-03"}
            return out
        raise ApiError(404, "No encontrado.")

    def admin_smtp(self, con, m, seg, data):
        cfg = smtp_config(con)
        if m == "GET" and not seg:
            out = {k: cfg[k] for k in SMTP_KEYS if k != "password"}
            out["hasPassword"] = bool(cfg["password"])
            out["ready"] = smtp_ready(cfg)
            return out
        if m == "PUT" and not seg:
            new = {"host": text(data, "host", 120), "port": text(data, "port", 5), "security": data.get("security") or "starttls",
                   "user": text(data, "user", 200), "from_addr": text(data, "from_addr", 200).lower(),
                   "from_name": text(data, "from_name", 80), "reply_to": text(data, "reply_to", 200).lower()}
            if new["security"] not in ("ssl", "starttls", "none"):
                raise ApiError(400, "Elija el tipo de seguridad.")
            if new["host"] or new["from_addr"]:
                if not new["host"]:
                    raise ApiError(400, "Escriba el servidor SMTP.")
                if not new["port"].isdigit() or not 1 <= int(new["port"]) <= 65535:
                    raise ApiError(400, "Escriba el puerto (normalmente 587 o 465).")
                for k in ("from_addr", "reply_to"):
                    if new[k] and not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", new[k]):
                        raise ApiError(400, "Revise las direcciones de correo.")
                if not new["from_addr"]:
                    raise ApiError(400, "Escriba la dirección desde la que se envían los correos.")
            if data.get("clearPassword"):
                new["password"] = ""
            elif str(data.get("password") or ""):
                new["password"] = str(data["password"])[:300]
            con.executemany("INSERT OR REPLACE INTO settings(key, value) VALUES(?,?)", [("smtp_" + k, v) for k, v in new.items()])
            return None
        if m == "POST" and seg == ["test"]:
            to = text(data, "to", 200, "Escriba a qué correo enviar la prueba.")
            if not smtp_ready(cfg):
                raise ApiError(400, "Guarde primero los datos del servidor de correo.")
            send_mail(cfg, to, *render(con, "prueba", {}))
            return None
        raise ApiError(404, "No encontrado.")

    # ---------- ficheros ----------
    def bill(self, path):
        """PDF de una factura. No pide sesión para que el inquilino pueda abrirlo desde WhatsApp:
        la dirección lleva una clave aleatoria de 128 bits que solo conoce quien recibe el enlace."""
        name = path[len("/factura/"):]
        full = os.path.join(UPLOADS, name)
        if not re.fullmatch(r"[0-9a-f]{32}\.pdf", name) or not os.path.isfile(full):
            raise ApiError(404, "No encontrado.")
        with open(full, "rb") as f:
            self.send_bytes(200, f.read(), "application/pdf", [
                ("Cache-Control", "private, max-age=3600"), ("Content-Disposition", 'inline; filename="factura.pdf"'),
                ("X-Robots-Tag", "noindex")])

    def client_ip(self):
        return (self.headers.get("X-Forwarded-For") or "").split(",")[0].strip() or self.client_address[0]

    def new_lead(self, con, data):
        """Web pública: deja su correo con consentimiento y recibe la plantilla de Excel por correo."""
        email = str(data.get("email") or "").strip().lower()[:120]
        if not re.fullmatch(EMAIL_RE, email):
            raise ApiError(400, "Escriba un correo electrónico válido.")
        if data.get("consent") is not True:
            raise ApiError(400, "Para recibir la plantilla tiene que aceptar que le enviemos correos.")
        ip = self.client_ip()
        if too_many_fails("lead-ip:" + ip) or too_many_fails("lead:" + email):
            raise ApiError(429, "Ya le hemos enviado la plantilla. Si no la encuentra, revise el correo no deseado o pruebe dentro de 15 minutos.")
        cfg = smtp_config(con)
        if not smtp_ready(cfg):
            raise ApiError(503, "Ahora mismo no podemos enviar correos. Inténtelo más tarde.")
        now = datetime.now().isoformat(timespec="seconds")
        old = con.execute("SELECT * FROM leads WHERE email=?", (email,)).fetchone()
        token = old["token"] if old else secrets.token_urlsafe(24)
        source = text(data, "source", 40) or "plantilla"
        if old:
            con.execute("UPDATE leads SET consent_at=?, consent_text=?, ip=?, unsubscribed_at=NULL WHERE id=?",
                        (now, CONSENT_TEXT, ip, old["id"]))
        else:
            con.execute("INSERT INTO leads(email, source, consent_at, consent_text, ip, token, created_at) VALUES(?,?,?,?,?,?,?)",
                        (email, source, now, CONSENT_TEXT, ip, token, now))
        con.commit()
        base = PUBLIC_URL or "https://alquileres.klyp.es"
        baja = f"{base}/baja?t={token}"
        subject, body = render(con, "plantilla_excel", {"enlace_app": f"{base}/app?registro", "baja": baja})
        send_mail(cfg, email, subject, body, rent_template_xlsx(), "Plantilla alquileres Kobro.xlsx",
                  ("application", "vnd.openxmlformats-officedocument.spreadsheetml.sheet"),
                  {"List-Unsubscribe": f"<{baja}>"})
        con.execute("UPDATE leads SET sent_count=sent_count+1, last_sent_at=? WHERE email=?", (now, email))
        note_fail("lead-ip:" + ip)
        for _ in range(5):  # como mucho un envío por correo cada 15 minutos
            note_fail("lead:" + email)
        return None

    def unsubscribe(self):
        token = self.query().get("t", "")
        con = db()
        try:
            row = con.execute("SELECT * FROM leads WHERE token=?", (token,)).fetchone() if token else None
            if row and not row["unsubscribed_at"]:
                con.execute("UPDATE leads SET unsubscribed_at=? WHERE id=?", (datetime.now().isoformat(timespec="seconds"), row["id"]))
                con.commit()
        finally:
            con.close()
        msg = ("<h1>Le hemos dado de baja</h1><p>No le enviaremos más correos. Si cambia de opinión, puede volver a apuntarse en nuestra web.</p>"
               if row else "<h1>Enlace no válido</h1><p>Este enlace de baja no es correcto. Si quiere darse de baja, responda a cualquiera de nuestros correos.</p>")
        self.simple_page("Baja de los correos", msg)

    def simple_page(self, title, body):
        doc = f"""<!doctype html><html lang="es"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<title>{title} · Kobro</title><meta name="theme-color" content="#2a3f9d"><meta name="robots" content="noindex">
<link rel="icon" href="/icons/icon-192.png">
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Atkinson+Hyperlegible:wght@400;700&display=swap">
<link rel="stylesheet" href="/styles.css"><link rel="stylesheet" href="/landing.css"></head><body class="pub">
<header class="l-top">
  <div class="l-wrap l-top-in">
    <a class="l-brand" href="/"><img src="/icons/icon-192.png" alt="" width="36" height="36"><span class="kb"><b>Kobro</b><small>by KLYP</small></span></a>
    <nav class="l-nav"><a class="l-btn l-btn-line" href="/app">Entrar</a></nav>
  </div>
</header>
<main class="wide legal"><article class="card">{body}</article></main></body></html>"""
        self.send_bytes(200, doc.encode("utf-8"), "text/html; charset=utf-8", [("Cache-Control", "no-store")])

    def legal_page(self, path):
        """Páginas públicas que pide Google Play: política de privacidad y cómo borrar la cuenta."""
        e = lambda x: html.escape(x, quote=True)
        falta = '<i>(pendiente de completar)</i>'
        owner = e(PRIVACY["owner"]) if PRIVACY["owner"] else falta
        nif = e(PRIVACY["nif"]) if PRIVACY["nif"] else falta
        addr = e(PRIVACY["address"]) if PRIVACY["address"] else falta
        mail = (f'<a href="mailto:{e(PRIVACY["email"])}">{e(PRIVACY["email"])}</a>') if PRIVACY["email"] else falta
        borrar = ("<ol><li>Entre en la app con su correo o móvil y su clave.</li>"
                  "<li>Vaya a la pestaña <b>Cuenta</b> y, al final, pulse <b>Borrar mi cuenta</b>.</li>"
                  "<li>Escriba su clave y pulse <b>Borrar mi cuenta para siempre</b>.</li></ol>"
                  "<p>Se borran al momento y para siempre: su cuenta, sus inmuebles, inquilinos, cobros, acuerdos de pago, "
                  "facturas de suministros y facturas de alquiler (también los PDF). No se guarda ninguna copia, salvo en las "
                  "copias de seguridad del servidor, que se sustituyen por otras nuevas con el tiempo.</p>"
                  f"<p>Si no puede entrar en la app, escriba a {mail} desde el correo de su cuenta y la borraremos en un plazo máximo de 30 días.</p>")
        if path == "/condiciones-profesionales":
            title = "Condiciones para profesionales"
            body = f"""<h1>Condiciones para gestorías y administradores</h1>
<p class="muted">Kobro by KLYP · Última actualización: diciembre de 2026</p>
<p>Estas condiciones se aplican a las cuentas de gestoría o administrador («la gestoría») que usan Kobro para llevar los alquileres de sus clientes propietarios. Las presta {owner}, NIF {nif}, con domicilio en {addr} («Kobro»).</p>
<h2>1. Prueba y plan</h2>
<ul>
<li>La cuenta se puede probar gratis durante 30 días con todas las funciones.</li>
<li>Pasado ese plazo, la cuenta queda en pausa sin borrar nada hasta que la gestoría contrate un plan escribiendo a {mail}.</li>
<li>El plan contratado cubre a todos los clientes de la gestoría hasta el número de inmuebles del plan.</li>
</ul>
<h2>2. Los datos son de los propietarios</h2>
<ul>
<li>Cada propietario es el responsable de los datos de sus alquileres y de sus inquilinos. La gestoría los trata por encargo suyo y declara que tiene un contrato con cada cliente que le permite hacerlo.</li>
<li>Si la gestoría deja de llevar a un cliente, el cliente conserva su cuenta y todos sus datos.</li>
</ul>
<h2>3. Encargo del tratamiento (artículo 28 del Reglamento General de Protección de Datos)</h2>
<p>Al aceptar estas condiciones, la gestoría encarga a Kobro el tratamiento de los datos personales que introduzca en la app, en nombre de sus clientes. Kobro se compromete a:</p>
<ul>
<li>Tratar los datos solo para prestar el servicio de la app y siguiendo las instrucciones de la gestoría, que son las que se dan al usar la app.</li>
<li>Guardar secreto y exigirlo a las personas que puedan acceder a los datos.</li>
<li>Aplicar medidas de seguridad adecuadas: conexión cifrada, claves cifradas, copias de seguridad y acceso restringido al servidor.</li>
<li>Usar solo los proveedores necesarios para prestar el servicio (alojamiento del servidor en la Unión Europea, envío de correos y, si se activa, lectura de facturas con inteligencia artificial), con las mismas obligaciones.</li>
<li>Ayudar a la gestoría a atender los derechos de los interesados y avisarle sin demora si hay una brecha de seguridad.</li>
<li>Al terminar el servicio, borrar los datos o dejarlos en manos de cada propietario, según se indica en el punto 2.</li>
<li>Poner a disposición de la gestoría la información necesaria para demostrar que cumple estas obligaciones.</li>
</ul>
<h2>4. Obligaciones de la gestoría</h2>
<ul>
<li>Usar la app de acuerdo con la ley y con lo pactado con sus clientes.</li>
<li>Guardar sus claves y las de su equipo, y avisar a Kobro si cree que alguien ha entrado sin permiso.</li>
</ul>
<h2>5. Contacto</h2>
<p>Para cualquier duda sobre estas condiciones o sobre los datos: {mail}.</p>"""
        elif path == "/borrar-cuenta":
            title = "Borrar mi cuenta"
            body = (f"<h1>Borrar mi cuenta de Kobro</h1>{borrar}"
                    '<a class="btn primary" href="/app?borrar" style="max-width:340px">Entrar para borrar mi cuenta</a>')
        else:
            title = "Política de privacidad"
            body = f"""<h1>Política de privacidad</h1>
<p class="muted">Kobro · Última actualización: diciembre de 2026</p>
<h2>Quién es el responsable</h2>
<p>{owner}, NIF {nif}, con domicilio en {addr}. Contacto: {mail}.</p>
<h2>Qué datos guardamos y para qué</h2>
<ul>
<li><b>Los datos de su cuenta</b>: nombre, correo o móvil y su clave (guardada cifrada, nadie puede leerla). Sirven para que pueda entrar y para avisarle por correo. La base legal es el contrato de uso de la app que acepta al registrarse.</li>
<li><b>Los datos que usted apunta</b>: inmuebles, inquilinos (nombre, teléfono, correo, NIF, dirección), rentas, cobros, acuerdos de pago, facturas de suministros y facturas de alquiler, y sus datos fiscales si los añade. De estos datos <b>el responsable es usted</b>, como propietario. Nosotros solo los guardamos y los mostramos por encargo suyo (encargado del tratamiento) y no los usamos para nada más.</li>
<li><b>Datos técnicos</b>: la fecha de su último acceso y una cookie para mantener la sesión abierta. No usamos cookies de publicidad ni de seguimiento.</li>
</ul>
<h2>Con quién se comparten</h2>
<ul>
<li>El servidor donde se guardan los datos está en la Unión Europea.</li>
<li>Si usa la lectura automática de facturas, el documento se envía al servicio de inteligencia artificial configurado (Google, OpenAI o Anthropic) solo para leer los importes y fechas.</li>
<li>Los correos se envían a través de nuestro proveedor de correo.</li>
<li>La letra de la app se descarga de Google Fonts.</li>
<li>Las personas a las que usted invite verán los datos de los apartados que usted les permita.</li>
<li>Si una gestoría o un administrador lleva sus alquileres en Kobro, ellos ven y gestionan sus datos por encargo suyo. Si dejan de llevarlos, usted conserva su cuenta y sus datos.</li>
</ul>
<p>No vendemos ni cedemos sus datos a nadie más.</p>
<h2>Si nos deja su correo en la web</h2>
<p>Si pide la plantilla de Excel, guardamos su correo, la fecha y la dirección IP desde la que dio su consentimiento, para enviarle la plantilla y, como aceptó, novedades, consejos y ofertas de Kobro. La base legal es su consentimiento. Puede darse de baja en cualquier momento con el enlace que va al final de cada correo o escribiendo a {mail}; entonces dejamos de escribirle.</p>
<h2>Cuánto tiempo se guardan</h2>
<p>Mientras tenga la cuenta. Si la borra, se borra todo al momento. Recuerde que la ley le obliga a conservar las facturas que emita durante varios años: descárguelas antes de borrar la cuenta.</p>
<h2>Sus derechos</h2>
<p>Puede pedir ver, corregir, llevarse o borrar sus datos, u oponerse a su uso, escribiendo a {mail}. Si no queda satisfecho, puede reclamar ante la Agencia Española de Protección de Datos (www.aepd.es).</p>
<h2>Cómo borrar su cuenta</h2>
{borrar}"""
        doc = f"""<!doctype html><html lang="es"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<title>{title} · Kobro</title><meta name="theme-color" content="#2a3f9d">
<link rel="icon" href="/icons/icon-192.png">
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Atkinson+Hyperlegible:wght@400;700&display=swap">
<link rel="stylesheet" href="/styles.css"><link rel="stylesheet" href="/landing.css"></head><body class="pub">
<header class="l-top">
  <div class="l-wrap l-top-in">
    <a class="l-brand" href="/"><img src="/icons/icon-192.png" alt="" width="36" height="36"><span class="kb"><b>Kobro</b><small>by KLYP</small></span></a>
    <nav class="l-nav"><a class="l-btn l-btn-line" href="/app">Entrar</a></nav>
  </div>
</header>
<main class="wide legal"><article class="card">{body}</article>
<p class="muted"><a href="/privacidad">Política de privacidad</a> · <a href="/borrar-cuenta">Borrar mi cuenta</a></p></main></body></html>"""
        self.send_bytes(200, doc.encode("utf-8"), "text/html; charset=utf-8", [("Cache-Control", "no-cache")])

    def assetlinks(self):
        """Prueba para Google Play de que la app de Android y esta web son del mismo dueño."""
        if not (ANDROID_PACKAGE and ANDROID_SHA256):
            return self.send_bytes(404, "No encontrado".encode("utf-8"), "text/plain; charset=utf-8")
        body = [{"relation": ["delegate_permission/common.handle_all_urls"],
                 "target": {"namespace": "android_app", "package_name": ANDROID_PACKAGE,
                            "sha256_cert_fingerprints": ANDROID_SHA256}}]
        self.send_bytes(200, json.dumps(body).encode("utf-8"), "application/json", [("Cache-Control", "max-age=3600")])

    def static(self, path):
        rel = {"/": "index.html", "/app": "app.html", "/admin": "admin.html", "/calculadora-ipc-alquiler": "calculadora.html",
               "/plantilla-excel-alquileres": "plantilla.html", "/profesionales": "profesionales.html"}.get(path, path.lstrip("/"))
        root = os.path.realpath(PUBLIC)
        full = os.path.realpath(os.path.join(root, rel))
        if not full.startswith(root + os.sep) or not os.path.isfile(full):
            return self.send_bytes(404, "No encontrado".encode("utf-8"), "text/plain; charset=utf-8")
        ctype = TYPES.get(os.path.splitext(full)[1].lower(), "application/octet-stream")
        with open(full, "rb") as f:
            self.send_bytes(200, f.read(), ctype, [("Cache-Control", "no-cache")])


if __name__ == "__main__":
    if sys.argv[1:2] == ["crear-admin"]:
        if len(sys.argv) != 4:
            raise SystemExit("Uso: python server.py crear-admin correo clave")
        create_admin(sys.argv[2], sys.argv[3])
        raise SystemExit(0)
    init_db()
    threading.Thread(target=scheduler, daemon=True).start()
    server = ThreadingHTTPServer(("0.0.0.0", PORT), Handler)
    server.daemon_threads = True
    print(f"Kobro en el puerto {PORT} (datos en {DATA_DIR})", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
