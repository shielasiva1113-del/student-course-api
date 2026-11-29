import os, sqlite3
from flask import Flask, jsonify, request, render_template, g, abort

app = Flask(__name__)
DB = os.path.join(os.path.dirname(os.path.abspath(__file__)), "campus.db")

# resource -> (fields, required fields, int fields)
RES = {
    "students": (["name", "email", "major"], ["name", "email"], []),
    "courses": (["code", "title", "credits", "capacity", "instructor"],
                ["code", "title", "credits", "capacity"], ["credits", "capacity"]),
    "announcements": (["title", "message"], ["title", "message"], []),
}
LIST_SQL = {
    "students": "SELECT * FROM students ORDER BY id DESC",
    "courses": "SELECT c.*, (SELECT COUNT(*) FROM enrollments e WHERE e.course_id=c.id) AS enrolled "
               "FROM courses c ORDER BY c.id DESC",
    "announcements": "SELECT * FROM announcements ORDER BY id DESC",
}
SCHEMA = """
CREATE TABLE IF NOT EXISTS students(id INTEGER PRIMARY KEY, name TEXT NOT NULL, email TEXT UNIQUE NOT NULL, major TEXT);
CREATE TABLE IF NOT EXISTS courses(id INTEGER PRIMARY KEY, code TEXT UNIQUE NOT NULL, title TEXT NOT NULL,
  credits INTEGER NOT NULL, capacity INTEGER NOT NULL, instructor TEXT);
CREATE TABLE IF NOT EXISTS enrollments(id INTEGER PRIMARY KEY,
  student_id INTEGER NOT NULL REFERENCES students(id) ON DELETE CASCADE,
  course_id INTEGER NOT NULL REFERENCES courses(id) ON DELETE CASCADE,
  enrolled_at TEXT DEFAULT CURRENT_TIMESTAMP, UNIQUE(student_id, course_id));
CREATE TABLE IF NOT EXISTS announcements(id INTEGER PRIMARY KEY, title TEXT NOT NULL, message TEXT NOT NULL,
  created_at TEXT DEFAULT CURRENT_TIMESTAMP);
"""


def db():
    if "db" not in g:
        g.db = sqlite3.connect(DB)
        g.db.row_factory = sqlite3.Row
        g.db.execute("PRAGMA foreign_keys=ON")
    return g.db


@app.teardown_appcontext
def close_db(_):
    d = g.pop("db", None)
    if d:
        d.close()


def rows(sql, args=()):
    return [dict(r) for r in db().execute(sql, args).fetchall()]


def init_db():
    c = sqlite3.connect(DB)
    c.executescript(SCHEMA)
    if not c.execute("SELECT COUNT(*) FROM courses").fetchone()[0]:
        c.executemany("INSERT INTO students(name,email,major) VALUES(?,?,?)", [
            ("Amina Yusuf", "amina@campus.edu", "Computer Science"),
            ("Daniel Okoro", "daniel@campus.edu", "Engineering"),
            ("Grace Mensah", "grace@campus.edu", "Business")])
        c.executemany("INSERT INTO courses(code,title,credits,capacity,instructor) VALUES(?,?,?,?,?)", [
            ("CS101", "Intro to Programming", 3, 30, "Dr. Smith"),
            ("MA201", "Linear Algebra", 4, 25, "Dr. Lee"),
            ("BU110", "Principles of Management", 3, 40, "Prof. Adams")])
        c.execute("INSERT INTO announcements(title,message) VALUES(?,?)",
                  ("Welcome to Campus Connect", "Registration for the new semester is now open."))
        c.execute("INSERT INTO enrollments(student_id,course_id) VALUES(1,1)")
    c.commit()
    c.close()


def clean(name, data, partial=False):
    fields, required, ints = RES[name]
    out = {}
    for f in fields:
        v = data.get(f)
        v = v.strip() if isinstance(v, str) else v
        if f in required and (v is None or v == ""):
            return None, f"'{f}' is required"
        if f in ints:
            try:
                v = int(v)
                if v < 1:
                    raise ValueError
            except (TypeError, ValueError):
                return None, f"'{f}' must be a positive number"
        out[f] = v if v != "" else None
    return out, None


# ---------- CORS + health (needed so the Base44 frontend can call this API) ----------
@app.after_request
def cors(resp):
    resp.headers["Access-Control-Allow-Origin"] = "*"
    resp.headers["Access-Control-Allow-Headers"] = "Content-Type, Authorization"
    resp.headers["Access-Control-Allow-Methods"] = "GET, POST, PUT, PATCH, DELETE, OPTIONS"
    return resp


@app.get("/api")
@app.get("/api/")
@app.get("/api/health")
def health():
    return jsonify(status="ok", message="Campus Connect API running")


@app.get("/api/students/<int:sid>")
def student_profile(sid):
    s = rows("SELECT * FROM students WHERE id=?", (sid,))
    if not s:
        return jsonify(error="Not found"), 404
    s[0]["courses"] = rows("""SELECT e.id AS enrollment_id, c.id AS course_id, c.code, c.title, c.credits, c.instructor
        FROM enrollments e JOIN courses c ON c.id=e.course_id WHERE e.student_id=?""", (sid,))
    return jsonify(s[0])


@app.get("/api/courses/<int:cid>")
def course_detail(cid):
    c = rows(LIST_SQL["courses"].replace("ORDER BY", "WHERE c.id=? ORDER BY"), (cid,))
    if not c:
        return jsonify(error="Not found"), 404
    c[0]["students"] = rows("""SELECT s.id, s.name, s.email FROM enrollments e
        JOIN students s ON s.id=e.student_id WHERE e.course_id=?""", (cid,))
    return jsonify(c[0])


# ---------- Pages ----------
@app.route("/")
def index():
    return render_template("index.html")


@app.route("/students")
def students_page():
    return render_template("students.html")


@app.route("/courses")
def courses_page():
    return render_template("courses.html")


@app.route("/enrollment")
def enrollment_page():
    return render_template("enrollment.html")


@app.route("/announcements")
def announcements_page():
    return render_template("announcement.html")


# ---------- REST API ----------
@app.get("/api/stats")
def stats():
    return jsonify({t: db().execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
                    for t in ("students", "courses", "enrollments", "announcements")})


@app.get("/api/<name>")
def list_items(name):
    if name not in RES:
        abort(404)
    data = rows(LIST_SQL[name])
    q = request.args.get("q", "").lower().strip()
    if q:
        data = [r for r in data if q in str(r).lower() or q == str(r["id"])]
    return jsonify(data)


@app.post("/api/<name>")
def create_item(name):
    if name not in RES:
        abort(404)
    data, err = clean(name, request.get_json(silent=True) or {})
    if err:
        return jsonify(error=err), 400
    cols = ",".join(data)
    try:
        cur = db().execute(f"INSERT INTO {name}({cols}) VALUES({','.join('?' * len(data))})", list(data.values()))
        db().commit()
    except sqlite3.IntegrityError:
        return jsonify(error="A record with that email/code already exists"), 409
    return jsonify(id=cur.lastrowid, **data), 201


@app.put("/api/<name>/<int:item_id>")
def update_item(name, item_id):
    if name not in RES:
        abort(404)
    data, err = clean(name, request.get_json(silent=True) or {})
    if err:
        return jsonify(error=err), 400
    sets = ",".join(f"{k}=?" for k in data)
    try:
        cur = db().execute(f"UPDATE {name} SET {sets} WHERE id=?", [*data.values(), item_id])
        db().commit()
    except sqlite3.IntegrityError:
        return jsonify(error="A record with that email/code already exists"), 409
    if not cur.rowcount:
        return jsonify(error="Not found"), 404
    return jsonify(id=item_id, **data)


@app.delete("/api/<name>/<int:item_id>")
def delete_item(name, item_id):
    if name not in RES:
        abort(404)
    cur = db().execute(f"DELETE FROM {name} WHERE id=?", (item_id,))
    db().commit()
    if not cur.rowcount:
        return jsonify(error="Not found"), 404
    return jsonify(deleted=item_id)


@app.get("/api/enrollments")
def list_enrollments():
    return jsonify(rows("""SELECT e.id, e.enrolled_at, s.name AS student, c.code, c.title
        FROM enrollments e JOIN students s ON s.id=e.student_id JOIN courses c ON c.id=e.course_id
        ORDER BY e.id DESC"""))


@app.post("/api/enrollments")
def enroll():
    d = request.get_json(silent=True) or {}
    sid, cid = d.get("student_id"), d.get("course_id")
    course = db().execute("SELECT capacity FROM courses WHERE id=?", (cid,)).fetchone()
    if not db().execute("SELECT 1 FROM students WHERE id=?", (sid,)).fetchone() or not course:
        return jsonify(error="Select a valid student and course"), 400
    taken = db().execute("SELECT COUNT(*) FROM enrollments WHERE course_id=?", (cid,)).fetchone()[0]
    if taken >= course["capacity"]:
        return jsonify(error="Course is full"), 409
    try:
        db().execute("INSERT INTO enrollments(student_id,course_id) VALUES(?,?)", (sid, cid))
        db().commit()
    except sqlite3.IntegrityError:
        return jsonify(error="Student is already enrolled in this course"), 409
    return jsonify(message="Enrolled"), 201


@app.delete("/api/enrollments/<int:eid>")
def drop(eid):
    db().execute("DELETE FROM enrollments WHERE id=?", (eid,))
    db().commit()
    return jsonify(deleted=eid)


@app.errorhandler(404)
def nf(_):
    if request.path.startswith("/api/"):
        return jsonify(error="Not found"), 404
    return render_template("index.html"), 404


init_db()
if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 5000)), debug=True)
