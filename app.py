import os, sqlite3
from datetime import date, datetime
from flask import Flask, render_template, request, redirect, url_for, session, flash, g
from werkzeug.security import generate_password_hash, check_password_hash

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY", "rent-a-ride-demo")  # set a real SECRET_KEY on Render
DB = os.path.join(os.path.dirname(os.path.abspath(__file__)), "rentaride.db")
ICONS = {"Car": "🚗", "Bike": "🏍️", "Scooter": "🛵", "SUV": "🚙", "Van": "🚐"}

def db():
    if "db" not in g:
        g.db = sqlite3.connect(DB)
        g.db.row_factory = sqlite3.Row
    return g.db

@app.teardown_appcontext
def close_db(e=None):
    d = g.pop("db", None)
    if d: d.close()

SCHEMA = """
CREATE TABLE users(id INTEGER PRIMARY KEY, name TEXT, email TEXT UNIQUE, password_hash TEXT, role TEXT, phone TEXT);
CREATE TABLE vehicles(id INTEGER PRIMARY KEY, owner_id INTEGER, name TEXT, category TEXT, city TEXT,
  daily_rate INTEGER, deposit INTEGER, seats INTEGER, fuel TEXT, active INTEGER DEFAULT 1);
CREATE TABLE bookings(id INTEGER PRIMARY KEY, vehicle_id INTEGER, customer_id INTEGER, start_date TEXT, end_date TEXT,
  days INTEGER, total INTEGER, status TEXT DEFAULT 'pending', note TEXT, created TEXT);
"""

def init_db():
    c = sqlite3.connect(DB)
    if c.execute("SELECT 1 FROM sqlite_master WHERE name='users'").fetchone():
        c.close(); return  # already set up
    c.executescript(SCHEMA)
    pw = generate_password_hash("demo123")
    users = [("Aarav Sharma","aarav@demo.com","customer"),("Priya Verma","priya@demo.com","customer"),
             ("Rohan Patel","rohan@demo.com","customer"),("Sneha Jain","sneha@demo.com","customer"),
             ("Vikram Singh","vikram@demo.com","owner"),("Meera Nair","meera@demo.com","owner"),
             ("Karan Mehta","karan@demo.com","owner"),("Bhopal Wheels","bhopalwheels@demo.com","agency"),
             ("City Rentals","cityrentals@demo.com","agency"),("Admin","admin@demo.com","admin")]
    for i,(n,e,r) in enumerate(users):
        c.execute("INSERT INTO users(name,email,password_hash,role,phone) VALUES(?,?,?,?,?)",(n,e,pw,r,"98260000%02d"%i))
    cars = [(5,"Maruti Swift","Car","Bhopal",1200,3000,5,"Petrol"),(5,"Hyundai Creta","SUV","Bhopal",2200,5000,5,"Diesel"),
            (6,"Honda Activa","Scooter","Indore",400,1000,2,"Petrol"),(6,"Royal Enfield Classic 350","Bike","Bhopal",900,2000,2,"Petrol"),
            (7,"Tata Nexon EV","SUV","Indore",2000,5000,5,"Electric"),(8,"Toyota Innova","Van","Bhopal",2800,6000,7,"Diesel"),
            (8,"TVS Jupiter","Scooter","Bhopal",350,800,2,"Petrol"),(9,"Mahindra Thar","SUV","Indore",2500,6000,4,"Diesel"),
            (9,"Hyundai i20","Car","Indore",1300,3000,5,"Petrol"),(7,"Bajaj Pulsar 150","Bike","Bhopal",600,1500,2,"Petrol")]
    c.executemany("INSERT INTO vehicles(owner_id,name,category,city,daily_rate,deposit,seats,fuel) VALUES(?,?,?,?,?,?,?,?)", cars)
    c.execute("INSERT INTO bookings(vehicle_id,customer_id,start_date,end_date,days,total,status,created) VALUES(1,1,'2026-12-20','2026-12-23',3,6600,'confirmed','2026-12-10')")
    c.execute("INSERT INTO bookings(vehicle_id,customer_id,start_date,end_date,days,total,status,created) VALUES(4,2,'2026-12-25','2026-12-27',2,3800,'pending','2026-12-12')")
    c.commit(); c.close()

def me():
    return db().execute("SELECT * FROM users WHERE id=?", (session.get("uid"),)).fetchone() if session.get("uid") else None

@app.context_processor
def inject():
    return dict(user=me(), icons=ICONS)

def overlap(vid, s, e, exclude=None):
    q = "SELECT 1 FROM bookings WHERE vehicle_id=? AND status='confirmed' AND start_date<? AND end_date>? AND id IS NOT ?"
    return db().execute(q, (vid, e, s, exclude)).fetchone() is not None

def search(args):
    sql, p = "SELECT * FROM vehicles WHERE active=1", []
    for f, col in (("city","city"),("category","category")):
        if args.get(f): sql += f" AND {col}=?"; p.append(args[f])
    if args.get("max_price"): sql += " AND daily_rate<=?"; p.append(int(args["max_price"]))
    rows = db().execute(sql + " ORDER BY daily_rate", p).fetchall()
    s, e = args.get("start"), args.get("end")
    if s and e: rows = [r for r in rows if not overlap(r["id"], s, e)]
    return rows

@app.route("/")
def home():
    return render_template("home.html", vehicles=db().execute("SELECT * FROM vehicles WHERE active=1 LIMIT 6").fetchall(),
                           cities=[r[0] for r in db().execute("SELECT DISTINCT city FROM vehicles")], today=date.today().isoformat())

@app.route("/vehicles")
def vehicles():
    cities = [r[0] for r in db().execute("SELECT DISTINCT city FROM vehicles")]
    return render_template("vehicles.html", vehicles=search(request.args), cities=cities, f=request.args, today=date.today().isoformat())

@app.route("/vehicle/<int:vid>", methods=["GET", "POST"])
def vehicle(vid):
    v = db().execute("SELECT v.*, u.name AS owner, u.role AS owner_role FROM vehicles v JOIN users u ON u.id=v.owner_id WHERE v.id=?", (vid,)).fetchone()
    if not v: return redirect(url_for("vehicles"))
    if request.method == "POST":
        u = me()
        if not u or u["role"] != "customer":
            flash("Please log in as a customer to book a vehicle.", "warning"); return redirect(url_for("login"))
        s, e = request.form["start"], request.form["end"]
        try:
            days = (datetime.strptime(e, "%Y-%m-%d") - datetime.strptime(s, "%Y-%m-%d")).days
        except ValueError:
            days = 0
        if days < 1 or s < date.today().isoformat():
            flash("Choose a start date from today and an end date after it.", "danger")
        elif overlap(vid, s, e):
            flash("Sorry, this vehicle is already booked for those dates.", "danger")
        else:
            db().execute("INSERT INTO bookings(vehicle_id,customer_id,start_date,end_date,days,total,note,created) VALUES(?,?,?,?,?,?,?,?)",
                         (vid, u["id"], s, e, days, days*v["daily_rate"] + v["deposit"], request.form.get("note",""), date.today().isoformat()))
            db().commit(); flash("Booking request sent! The owner will confirm it soon.", "success")
            return redirect(url_for("dashboard"))
    booked = db().execute("SELECT start_date,end_date FROM bookings WHERE vehicle_id=? AND status='confirmed'", (vid,)).fetchall()
    return render_template("vehicle.html", v=v, booked=booked, today=date.today().isoformat())

@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        u = db().execute("SELECT * FROM users WHERE email=?", (request.form["email"].strip().lower(),)).fetchone()
        if u and check_password_hash(u["password_hash"], request.form["password"]):
            session["uid"] = u["id"]; return redirect(url_for("dashboard"))
        flash("Wrong email or password.", "danger")
    return render_template("login.html", users=db().execute("SELECT * FROM users").fetchall())

@app.route("/logout")
def logout():
    session.clear(); return redirect(url_for("home"))

@app.route("/dashboard")
def dashboard():
    u = me()
    if not u: return redirect(url_for("login"))
    base = "SELECT b.*, v.name AS vname, v.category, c.name AS cname FROM bookings b JOIN vehicles v ON v.id=b.vehicle_id JOIN users c ON c.id=b.customer_id"
    if u["role"] == "customer":
        bk = db().execute(base + " WHERE b.customer_id=? ORDER BY b.id DESC", (u["id"],)).fetchall(); vs = []
    elif u["role"] == "admin":
        bk = db().execute(base + " ORDER BY b.id DESC").fetchall()
        vs = db().execute("SELECT v.*, u.name AS owner FROM vehicles v JOIN users u ON u.id=v.owner_id").fetchall()
    else:
        bk = db().execute(base + " WHERE v.owner_id=? ORDER BY b.id DESC", (u["id"],)).fetchall()
        vs = db().execute("SELECT * FROM vehicles WHERE owner_id=?", (u["id"],)).fetchall()
    return render_template("dashboard.html", bookings=bk, vs=vs)

@app.route("/booking/<int:bid>/<action>", methods=["POST"])
def booking_action(bid, action):
    u = me()
    b = db().execute("SELECT b.*, v.owner_id FROM bookings b JOIN vehicles v ON v.id=b.vehicle_id WHERE b.id=?", (bid,)).fetchone()
    if not u or not b: return redirect(url_for("login"))
    is_provider = u["role"] == "admin" or u["id"] == b["owner_id"]
    if action == "confirm" and is_provider and b["status"] == "pending":
        if overlap(b["vehicle_id"], b["start_date"], b["end_date"], bid):
            flash("Cannot confirm: dates overlap an already confirmed booking.", "danger")
        else:
            db().execute("UPDATE bookings SET status='confirmed' WHERE id=?", (bid,)); flash("Booking confirmed.", "success")
    elif action == "reject" and is_provider and b["status"] == "pending":
        db().execute("UPDATE bookings SET status='rejected' WHERE id=?", (bid,)); flash("Booking rejected.", "info")
    elif action == "cancel" and (is_provider or u["id"] == b["customer_id"]) and b["status"] in ("pending", "confirmed"):
        db().execute("UPDATE bookings SET status='cancelled' WHERE id=?", (bid,)); flash("Booking cancelled.", "info")
    db().commit(); return redirect(url_for("dashboard"))

@app.route("/add_vehicle", methods=["POST"])
def add_vehicle():
    u = me()
    if not u or u["role"] not in ("owner", "agency"): return redirect(url_for("login"))
    f = request.form
    db().execute("INSERT INTO vehicles(owner_id,name,category,city,daily_rate,deposit,seats,fuel) VALUES(?,?,?,?,?,?,?,?)",
                 (u["id"], f["name"], f["category"], f["city"], int(f["daily_rate"]), int(f["deposit"]), int(f["seats"]), f["fuel"]))
    db().commit(); flash("Vehicle listed successfully.", "success"); return redirect(url_for("dashboard"))

@app.route("/toggle/<int:vid>", methods=["POST"])
def toggle(vid):
    u = me()
    db().execute("UPDATE vehicles SET active=1-active WHERE id=? AND (owner_id=? OR ?='admin')", (vid, u["id"] if u else 0, u["role"] if u else ""))
    db().commit(); return redirect(url_for("dashboard"))

init_db()
if __name__ == "__main__":
    app.run(debug=os.environ.get("FLASK_DEBUG", "1") == "1", port=int(os.environ.get("PORT", 5000)))
