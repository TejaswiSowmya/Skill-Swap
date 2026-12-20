
from flask import (
    Flask, render_template, request,
    redirect, url_for, session, flash
)
from werkzeug.security import generate_password_hash, check_password_hash
import sqlite3
import os

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY", "change-this-secret-key")

DB = "skillswap.db"


# DATABASE CONNECTION
def get_db():
    conn = sqlite3.connect(DB)
    conn.row_factory = sqlite3.Row
    return conn


# CREATE DATABASE TABLES
def init_db():
    conn = get_db()

    conn.executescript("""
    CREATE TABLE IF NOT EXISTS users (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT NOT NULL,
        email TEXT UNIQUE NOT NULL,
        password TEXT NOT NULL,
        bio TEXT DEFAULT '',
        skills TEXT DEFAULT '',
        learn TEXT DEFAULT ''
    );

    CREATE TABLE IF NOT EXISTS swaps (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        sender_id INTEGER NOT NULL,
        receiver_id INTEGER NOT NULL,
        offered_skill TEXT NOT NULL,
        wanted_skill TEXT NOT NULL,
        status TEXT DEFAULT 'Pending',
        FOREIGN KEY(sender_id) REFERENCES users(id),
        FOREIGN KEY(receiver_id) REFERENCES users(id)
    );

    CREATE TABLE IF NOT EXISTS reviews (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        reviewer_id INTEGER NOT NULL,
        reviewed_id INTEGER NOT NULL,
        rating INTEGER NOT NULL,
        comment TEXT,
        FOREIGN KEY(reviewer_id) REFERENCES users(id),
        FOREIGN KEY(reviewed_id) REFERENCES users(id)
    );
    """)

    conn.commit()
    conn.close()


# HOME PAGE
@app.route("/")
def home():
    conn = get_db()
    users = conn.execute(
        "SELECT * FROM users ORDER BY id DESC LIMIT 4"
    ).fetchall()
    conn.close()

    return render_template("index.html", users=users)


# SIGNUP
@app.route("/signup", methods=["GET", "POST"])
def signup():

    if request.method == "POST":

        name = request.form["name"].strip()
        email = request.form["email"].strip().lower()
        password = request.form["password"]

        if not name or not email or len(password) < 8:
            flash("Enter valid details. Password must be 8+ characters.")
            return redirect(url_for("signup"))

        conn = get_db()

        try:
            conn.execute(
                """INSERT INTO users(name,email,password)
                   VALUES(?,?,?)""",
                (
                    name,
                    email,
                    generate_password_hash(password)
                )
            )
            conn.commit()

            flash("Account created successfully! Please login.")

        except sqlite3.IntegrityError:
            flash("Email already registered.")

        finally:
            conn.close()

        return redirect(url_for("login"))

    return render_template("signup.html")


# LOGIN
@app.route("/login", methods=["GET", "POST"])
def login():

    if request.method == "POST":

        email = request.form["email"].strip().lower()
        password = request.form["password"]

        conn = get_db()
        user = conn.execute(
            "SELECT * FROM users WHERE email=?",
            (email,)
        ).fetchone()
        conn.close()

        if user and check_password_hash(user["password"], password):

            session.clear()
            session["user_id"] = user["id"]
            session["user_name"] = user["name"]

            return redirect(url_for("dashboard"))

        flash("Invalid email or password.")

    return render_template("login.html")


# LOGOUT
@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("home"))


# LOGIN PROTECTION
def logged_in():
    return session.get("user_id")


# DASHBOARD
@app.route("/dashboard")
def dashboard():

    if not logged_in():
        return redirect(url_for("login"))

    conn = get_db()

    user = conn.execute(
        "SELECT * FROM users WHERE id=?",
        (session["user_id"],)
    ).fetchone()

    total = conn.execute(
        "SELECT COUNT(*) FROM swaps WHERE sender_id=? OR receiver_id=?",
        (session["user_id"], session["user_id"])
    ).fetchone()[0]

    pending = conn.execute(
        """SELECT COUNT(*) FROM swaps
           WHERE receiver_id=? AND status='Pending'""",
        (session["user_id"],)
    ).fetchone()[0]

    conn.close()

    return render_template(
        "dashboard.html",
        user=user,
        total=total,
        pending=pending
    )


# EXPLORE USERS
@app.route("/explore")
def explore():

    if not logged_in():
        return redirect(url_for("login"))

    search = request.args.get("search", "").strip()

    conn = get_db()

    users = conn.execute(
        """SELECT id,name,bio,skills,learn FROM users
           WHERE id != ?
           AND (name LIKE ? OR skills LIKE ? OR learn LIKE ?)
           ORDER BY name""",
        (
            session["user_id"],
            f"%{search}%",
            f"%{search}%",
            f"%{search}%"
        )
    ).fetchall()

    conn.close()

    return render_template("explore.html", users=users)


# PROFILE
@app.route("/profile", methods=["GET", "POST"])
def profile():

    if not logged_in():
        return redirect(url_for("login"))

    conn = get_db()

    if request.method == "POST":

        conn.execute(
            """UPDATE users
               SET bio=?, skills=?, learn=?
               WHERE id=?""",
            (
                request.form["bio"],
                request.form["skills"],
                request.form["learn"],
                session["user_id"]
            )
        )

        conn.commit()
        flash("Profile updated successfully!")

    user = conn.execute(
        "SELECT * FROM users WHERE id=?",
        (session["user_id"],)
    ).fetchone()

    conn.close()

    return render_template("profile.html", user=user)


# SEND SWAP REQUEST
@app.route("/swap/<int:user_id>", methods=["POST"])
def swap(user_id):

    if not logged_in():
        return redirect(url_for("login"))

    offered = request.form["offered_skill"].strip()
    wanted = request.form["wanted_skill"].strip()

    if not offered or not wanted:
        flash("Please enter both skills.")
        return redirect(url_for("explore"))

    if user_id == session["user_id"]:
        flash("You cannot send a request to yourself.")
        return redirect(url_for("explore"))

    conn = get_db()

    receiver = conn.execute(
        "SELECT id FROM users WHERE id=?",
        (user_id,)
    ).fetchone()

    if not receiver:
        conn.close()
        flash("User not found.")
        return redirect(url_for("explore"))

    conn.execute(
        """INSERT INTO swaps
           (sender_id,receiver_id,offered_skill,wanted_skill)
           VALUES(?,?,?,?)""",
        (session["user_id"], user_id, offered, wanted)
    )

    conn.commit()
    conn.close()

    flash("Swap request sent successfully!")
    return redirect(url_for("explore"))


# VIEW REQUESTS
@app.route("/requests")
def requests_page():

    if not logged_in():
        return redirect(url_for("login"))

    conn = get_db()

    received = conn.execute(
        """SELECT swaps.*, users.name AS sender_name
           FROM swaps
           JOIN users ON swaps.sender_id=users.id
           WHERE swaps.receiver_id=?
           ORDER BY swaps.id DESC""",
        (session["user_id"],)
    ).fetchall()

    sent = conn.execute(
        """SELECT swaps.*, users.name AS receiver_name
           FROM swaps
           JOIN users ON swaps.receiver_id=users.id
           WHERE swaps.sender_id=?
           ORDER BY swaps.id DESC""",
        (session["user_id"],)
    ).fetchall()

    conn.close()

    return render_template(
        "requests.html",
        received=received,
        sent=sent
    )


# ACCEPT / REJECT REQUEST
@app.route("/request/<int:swap_id>/<action>", methods=["POST"])
def update_request(swap_id, action):

    if not logged_in():
        return redirect(url_for("login"))

    if action not in ["accept", "reject"]:
        return redirect(url_for("requests_page"))

    status = "Accepted" if action == "accept" else "Rejected"

    conn = get_db()

    conn.execute(
        """UPDATE swaps SET status=?
           WHERE id=? AND receiver_id=? AND status='Pending'""",
        (status, swap_id, session["user_id"])
    )

    conn.commit()
    conn.close()

    flash(f"Request {status.lower()}!")
    return redirect(url_for("requests_page"))


# REVIEWS
@app.route("/review/<int:user_id>", methods=["POST"])
def review(user_id):

    if not logged_in():
        return redirect(url_for("login"))

    try:
        rating = int(request.form["rating"])
        comment = request.form["comment"].strip()

        if rating < 1 or rating > 5:
            raise ValueError()

    except (ValueError, KeyError):
        flash("Please select a valid rating.")
        return redirect(url_for("dashboard"))

    conn = get_db()

    completed = conn.execute(
        """SELECT id FROM swaps
           WHERE status='Accepted'
           AND ((sender_id=? AND receiver_id=?)
           OR (sender_id=? AND receiver_id=?))""",
        (session["user_id"], user_id, user_id, session["user_id"])
    ).fetchone()

    if completed:
        conn.execute(
            """INSERT INTO reviews
               (reviewer_id,reviewed_id,rating,comment)
               VALUES(?,?,?,?)""",
            (session["user_id"], user_id, rating, comment)
        )
        conn.commit()
        flash("Review submitted!")
    else:
        flash("An accepted swap is required before reviewing.")

    conn.close()

    return redirect(url_for("dashboard"))


if __name__ == "__main__":
    init_db()
    app.run(debug=True)
