"""Κρατήσεις αιθουσών μελέτης – server.py

Πώς δουλεύει:
1. Ο Flask σερβίρει τις σελίδες του PUBLIC_FILES και ΜΟΝΟ αυτές.
2. Οι χρήστες και οι κρατήσεις αποθηκεύονται στη βάση SQLite bookings.db.
3. Διαχείριση λογαριασμών: /api/register, /api/login, /api/logout, /api/me, /api/mybookings.
4. GET /api/rooms?date=YYYY-MM-DD&time=HH:MM -> οι αίθουσες, με πεδίο free (true/false).
5. POST / PUT / DELETE /api/bookings -> απαιτούν συνδεδεμένο χρήστη.

Εκκίνηση:  pip install -r requirements.txt   και μετά   python3 server.py
"""

import os
import random
import re
import sqlite3
from datetime import date, datetime
from pathlib import Path

from flask import Flask, abort, jsonify, request, send_from_directory, session
from werkzeug.security import check_password_hash, generate_password_hash

BASE_DIR = Path(__file__).resolve().parent
DB_PATH = BASE_DIR / "bookings.db"

# Τα μόνα αρχεία που επιτρέπεται να δει ο browser. Όχι server.py, όχι bookings.db.
PUBLIC_FILES = {
    "index.html",
    "kratisi.html",
    "kratiseis.html",
    "login.html",
    "register.html",
    "style.css",
    "app.js",
    "account.js",
}

# ---------- Αίθουσες (ίδιες με τη λίστα AITHOUSES στο app.js) ----------

ROOMS = [
    {"id": "A1", "name": "A1", "floor": "Ισόγειο",    "seats": 4,  "features": "Πίνακας, πρίζες"},
    {"id": "A2", "name": "A2", "floor": "Ισόγειο",    "seats": 6,  "features": "Οθόνη, πρίζες"},
    {"id": "B1", "name": "B1", "floor": "1ος όροφος", "seats": 2,  "features": "Ήσυχος χώρος"},
    {"id": "B2", "name": "B2", "floor": "1ος όροφος", "seats": 8,  "features": "Οθόνη, πίνακας"},
    {"id": "B3", "name": "B3", "floor": "1ος όροφος", "seats": 4,  "features": "Πρόσβαση με αμαξίδιο"},
    {"id": "C1", "name": "Γ1", "floor": "2ος όροφος", "seats": 10, "features": "Προβολικό"},
    {"id": "C2", "name": "Γ2", "floor": "2ος όροφος", "seats": 2,  "features": "Πρίζες"},
]
ROOM_IDS = {r["id"] for r in ROOMS}

# Κάθε κράτηση διαρκεί μία ώρα. Έναρξη από τις 09:00 έως τις 16:00.
TIMES = [f"{h:02d}:00" for h in range(9, 17)]

DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
EMAIL_RE = re.compile(r"^[^\s@]+@[^\s@]+\.[^\s@]+$")

app = Flask(__name__, static_folder=None)
app.json.ensure_ascii = False                  # τα ελληνικά να φαίνονται κανονικά στο JSON
app.config["MAX_CONTENT_LENGTH"] = 16 * 1024   # όχι τεράστια αιτήματα
app.secret_key = os.environ.get("SECRET_KEY", "dev-secret-key-change-me")


# ---------- Βάση δεδομένων ----------

def get_db():
    db = sqlite3.connect(DB_PATH)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys = ON")
    return db


def create_table():
    """Δημιουργεί τους πίνακες και ενημερώνει το σχήμα αν χρειάζεται."""
    with get_db() as db:
        db.execute(
            """
            CREATE TABLE IF NOT EXISTS users (
                id            INTEGER PRIMARY KEY AUTOINCREMENT,
                name          TEXT NOT NULL,
                email         TEXT NOT NULL UNIQUE,
                password_hash TEXT NOT NULL,
                created       TEXT NOT NULL
            )
            """
        )
        db.execute(
            """
            CREATE TABLE IF NOT EXISTS bookings (
                id      INTEGER PRIMARY KEY AUTOINCREMENT,
                code    TEXT NOT NULL UNIQUE,
                room    TEXT NOT NULL,
                date    TEXT NOT NULL,
                time    TEXT NOT NULL,
                name    TEXT NOT NULL,
                email   TEXT NOT NULL,
                purpose TEXT NOT NULL DEFAULT '',
                user_id INTEGER REFERENCES users(id),
                UNIQUE(room, date, time)
            )
            """
        )
        cols = [row["name"] for row in db.execute("PRAGMA table_info(bookings)").fetchall()]
        if "user_id" not in cols:
            db.execute("ALTER TABLE bookings ADD COLUMN user_id INTEGER REFERENCES users(id)")


# ---------- Έλεγχοι ----------

def check_date_time(d, t):
    """Επιστρέφει μήνυμα λάθους, ή None αν η ημερομηνία και η ώρα είναι έγκυρες."""
    if not isinstance(d, str) or not DATE_RE.match(d):
        return "Η ημερομηνία πρέπει να έχει τη μορφή ΕΕΕΕ-ΜΜ-ΗΗ."
    try:
        dt = datetime.strptime(d, "%Y-%m-%d").date()
    except ValueError:
        return "Η ημερομηνία δεν υπάρχει."
    if dt < date.today():
        return "Η ημερομηνία έχει περάσει. Διαλέξτε σημερινή ή μελλοντική ημέρα."
    if dt.weekday() == 6:
        return "Η βιβλιοθήκη είναι κλειστή την Κυριακή."
    if t not in TIMES:
        return "Η ώρα πρέπει να είναι από 09:00 έως 16:00, ακριβώς στην ώρα."
    return None


def new_code(db):
    """Νέος κωδικός κράτησης, π.χ. ΚΡ-4821, που δεν υπάρχει ήδη."""
    while True:
        code = f"ΚΡ-{random.randint(1000, 9999)}"
        if db.execute("SELECT 1 FROM bookings WHERE code = ?", (code,)).fetchone() is None:
            return code


def current_user():
    """Επιστρέφει τα στοιχεία του συνδεδεμένου χρήστη ή None."""
    user_id = session.get("user_id")
    if not user_id:
        return None
    with get_db() as db:
        row = db.execute("SELECT id, name, email FROM users WHERE id = ?", (user_id,)).fetchone()
    return dict(row) if row else None


# ---------- Σελίδες ----------

@app.get("/")
def home():
    return send_from_directory(BASE_DIR, "index.html")


@app.get("/<path:filename>")
def public_file(filename):
    if filename not in PUBLIC_FILES:
        abort(404)
    return send_from_directory(BASE_DIR, filename)


# ---------- Αίθουσες ----------

@app.get("/api/rooms")
def list_rooms():
    d = request.args.get("date", "")
    t = request.args.get("time", "")
    error = check_date_time(d, t)
    if error:
        return jsonify({"error": error}), 400

    with get_db() as db:
        rows = db.execute("SELECT room FROM bookings WHERE date = ? AND time = ?", (d, t)).fetchall()
    taken = {row["room"] for row in rows}
    return jsonify([{**r, "free": r["id"] not in taken} for r in ROOMS])


# ---------- Λογαριασμοί ----------

@app.post("/api/register")
def register():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({"error": "Τα στοιχεία πρέπει να σταλούν ως JSON."}), 400

    name = str(data.get("name", "")).strip()
    email = str(data.get("email", "")).strip().lower()
    password = str(data.get("password", ""))

    if not name or len(name) > 100:
        return jsonify({"error": "Συμπληρώστε ονοματεπώνυμο (έως 100 χαρακτήρες)."}), 400
    if not EMAIL_RE.match(email) or len(email) > 254:
        return jsonify({"error": "Γράψτε ένα έγκυρο email."}), 400
    if len(password) < 8:
        return jsonify({"error": "Ο κωδικός πρέπει να έχει τουλάχιστον 8 χαρακτήρες."}), 400

    pw_hash = generate_password_hash(password)
    created = datetime.now().isoformat(timespec="seconds")

    with get_db() as db:
        try:
            cur = db.execute(
                "INSERT INTO users (name, email, password_hash, created) VALUES (?, ?, ?, ?)",
                (name, email, pw_hash, created),
            )
            user_id = cur.lastrowid
        except sqlite3.IntegrityError:
            return jsonify({"error": "Υπάρχει ήδη λογαριασμός με αυτό το email."}), 409

    session["user_id"] = user_id
    return jsonify({"id": user_id, "name": name, "email": email}), 201


@app.post("/api/login")
def login():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({"error": "Τα στοιχεία πρέπει να σταλούν ως JSON."}), 400

    email = str(data.get("email", "")).strip().lower()
    password = str(data.get("password", ""))

    with get_db() as db:
        row = db.execute(
            "SELECT id, name, email, password_hash FROM users WHERE email = ?",
            (email,),
        ).fetchone()

    if row is None or not check_password_hash(row["password_hash"], password):
        return jsonify({"error": "Λάθος email ή κωδικός."}), 401

    session["user_id"] = row["id"]
    return jsonify({"id": row["id"], "name": row["name"], "email": row["email"]}), 200


@app.post("/api/logout")
def logout():
    session.clear()
    return "", 200


@app.get("/api/me")
def me():
    user = current_user()
    if user is None:
        return jsonify({"error": "Δεν είστε συνδεδεμένος."}), 401
    return jsonify(user), 200


@app.get("/api/mybookings")
def my_bookings():
    user = current_user()
    if user is None:
        return jsonify({"error": "Δεν είστε συνδεδεμένος."}), 401

    with get_db() as db:
        rows = db.execute(
            "SELECT code, room, date, time FROM bookings WHERE user_id = ? ORDER BY date, time, room",
            (user["id"],),
        ).fetchall()
    return jsonify([dict(row) for row in rows]), 200


# ---------- Κρατήσεις ----------

@app.post("/api/bookings")
def create_booking():
    user = current_user()
    if user is None:
        return jsonify({"error": "Απαιτείται σύνδεση για να κάνετε κράτηση."}), 401

    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({"error": "Τα στοιχεία πρέπει να σταλούν ως JSON."}), 400

    room = str(data.get("room", "")).strip()
    d = str(data.get("date", "")).strip()
    t = str(data.get("time", "")).strip()
    purpose = str(data.get("purpose", "")).strip()

    # Ο server ελέγχει ξανά ό,τι έλεγξε η φόρμα: δεν εμπιστεύεται τον browser.
    if room not in ROOM_IDS:
        return jsonify({"error": "Η αίθουσα δεν υπάρχει."}), 400
    error = check_date_time(d, t)
    if error:
        return jsonify({"error": error}), 400
    if len(purpose) > 100:
        return jsonify({"error": "Ο σκοπός είναι έως 100 χαρακτήρες."}), 400

    with get_db() as db:
        code = new_code(db)
        try:
            # Παραμετρικό ερώτημα: τα ? τα γεμίζει η βάση, όχι ένωση κειμένου.
            db.execute(
                "INSERT INTO bookings (code, room, date, time, name, email, purpose, user_id) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (code, room, d, t, user["name"], user["email"], purpose, user["id"]),
            )
        except sqlite3.IntegrityError:
            # UNIQUE(room, date, time): κάποιος άλλος την έκλεισε πρώτος
            return jsonify({"error": "Η αίθουσα μόλις κρατήθηκε από κάποιον άλλο. Διαλέξτε άλλη ώρα."}), 409

    return jsonify({"code": code}), 201


@app.delete("/api/bookings/<code>")
def cancel_booking(code):
    user = current_user()
    if user is None:
        return jsonify({"error": "Απαιτείται σύνδεση."}), 401

    code = code.strip()

    with get_db() as db:
        # Παραμετρικά ερωτήματα: ο κωδικός μπαίνει μόνο μέσω του ?.
        row = db.execute("SELECT user_id FROM bookings WHERE code = ?", (code,)).fetchone()
        if row is None:
            return jsonify({"error": "Δεν υπάρχει κράτηση με αυτόν τον κωδικό."}), 404
        if row["user_id"] != user["id"]:
            return jsonify({"error": "Δεν έχετε δικαίωμα να ακυρώσετε αυτή την κράτηση."}), 403
        db.execute("DELETE FROM bookings WHERE code = ?", (code,))

    return jsonify({"message": f"Η κράτηση {code} ακυρώθηκε."}), 200


@app.put("/api/bookings/<code>")
def change_booking(code):
    user = current_user()
    if user is None:
        return jsonify({"error": "Απαιτείται σύνδεση."}), 401

    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({"error": "Τα στοιχεία πρέπει να σταλούν ως JSON."}), 400

    code = code.strip()
    d = str(data.get("date", "")).strip()
    t = str(data.get("time", "")).strip()

    # Ίδιοι έλεγχοι με το POST
    error = check_date_time(d, t)
    if error:
        return jsonify({"error": error}), 400

    with get_db() as db:
        row = db.execute("SELECT room, user_id FROM bookings WHERE code = ?", (code,)).fetchone()
        if row is None:
            return jsonify({"error": "Δεν υπάρχει κράτηση με αυτόν τον κωδικό."}), 404
        if row["user_id"] != user["id"]:
            return jsonify({"error": "Δεν έχετε δικαίωμα να τροποποιήσετε αυτή την κράτηση."}), 403
        try:
            db.execute("UPDATE bookings SET date = ?, time = ? WHERE code = ?", (d, t, code))
        except sqlite3.IntegrityError:
            # UNIQUE(room, date, time): η αίθουσα είναι ήδη κρατημένη τη νέα ώρα
            return jsonify({"error": "Η αίθουσα είναι ήδη κρατημένη τη νέα ημέρα και ώρα. Διαλέξτε άλλη."}), 409

    return jsonify({"message": f"Η κράτηση {code} άλλαξε σε {d} στις {t}."}), 200


# ---------- Σφάλματα ----------

@app.errorhandler(404)
def not_found(e):
    if request.path.startswith("/api/"):
        return jsonify({"error": "Δεν υπάρχει αυτή η διεύθυνση του API."}), 404
    return "404 – Η σελίδα δεν βρέθηκε.", 404


@app.errorhandler(405)
def not_allowed(e):
    return jsonify({"error": "Αυτή η μέθοδος δεν επιτρέπεται εδώ."}), 405


if __name__ == "__main__":
    create_table()
    # debug=True: ο server ξαναφορτώνει μόνος του όταν αλλάζει το server.py.
    # Μόνο για το εργαστήριο, όχι για πραγματική χρήση.
    app.run(host="0.0.0.0", port=8000, debug=True)