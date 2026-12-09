import csv
import io
import os
import uuid
from datetime import datetime, timedelta
from functools import wraps

from flask import (Flask, g, jsonify, redirect, render_template, request,
                   send_file, send_from_directory, session, url_for)
from werkzeug.utils import secure_filename

import db

app = Flask(__name__)
app.secret_key = "sentra-skripsi-2026"
UPLOAD_DIR = os.path.join(db.BASE, "uploads")
os.makedirs(UPLOAD_DIR, exist_ok=True)

SHIFTS = {1: ("Shift 1", "06:00–14:00", "Morning"),
          2: ("Shift 2", "14:00–22:00", "Afternoon"),
          3: ("Shift 3", "22:00–06:00", "Night")}


def get_db():
    if "db" not in g:
        g.db = db.connect()
    return g.db


@app.teardown_appcontext
def close_db(exc):
    conn = g.pop("db", None)
    if conn is not None:
        conn.close()


def login_required(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        if "uid" not in session:
            return redirect(url_for("login"))
        return fn(*args, **kwargs)
    return wrapper


def admin_required(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        if g.user and g.user["is_admin"]:
            return fn(*args, **kwargs)
        return redirect(url_for("dashboard"))
    return wrapper


@app.before_request
def load_user():
    g.user = None
    g.prefs = None
    if "uid" in session:
        row = get_db().execute("SELECT * FROM users WHERE id=?", (session["uid"],)).fetchone()
        g.user = row
        g.prefs = get_db().execute("SELECT * FROM preferences WHERE user_id=?",
                                   (session["uid"],)).fetchone()


@app.after_request
def no_cache_html(resp):
    if resp.mimetype == "text/html":
        resp.headers["Cache-Control"] = "no-store, max-age=0"
    return resp


@app.template_filter("dur")
def fmt_duration(sec):
    sec = int(sec or 0)
    return f"{sec // 3600:02d}:{sec % 3600 // 60:02d}:{sec % 60:02d}"


@app.template_filter("dt")
def fmt_dt(value, fmt="%d %b %Y, %H:%M"):
    if not value:
        return "—"
    return datetime.fromisoformat(value).strftime(fmt)


@app.template_filter("donly")
def fmt_d(value, fmt="%d %b %Y"):
    if not value:
        return "—"
    return datetime.fromisoformat(value).strftime(fmt)


@app.template_filter("shiftof")
def fmt_shiftof(value):
    if not value:
        return ""
    return db.shift_of(datetime.fromisoformat(value))


@app.template_filter("ago")
def fmt_ago(value):
    if not value:
        return ""
    delta = datetime.now() - datetime.fromisoformat(value)
    mins = int(delta.total_seconds() // 60)
    if mins < 60:
        return f"{mins}m ago"
    if mins < 60 * 24:
        return f"{mins // 60}h {mins % 60}m ago"
    return f"{mins // 1440}d ago"


def activity_map():
    return {r["id"]: r["name"] for r in
            get_db().execute("SELECT id,name FROM activity_types")}


@app.context_processor
def inject_globals():
    if "uid" not in session:
        return dict(acts={}, projects_all=[])
    conn = get_db()
    return dict(acts=activity_map(),
                projects_all=conn.execute(
                    "SELECT id,no,name FROM projects WHERE archived=0 ORDER BY no").fetchall())


def user_map():
    return {r["id"]: r for r in get_db().execute("SELECT * FROM users")}


# ---------------------------------------------------------------- auth
@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        email = request.form.get("email", "").strip()
        pw = request.form.get("password", "")
        row = get_db().execute("SELECT * FROM users WHERE email=?", (email,)).fetchone()
        if row and row["password"] == pw:
            session["uid"] = row["id"]
            return redirect(url_for("dashboard"))
        return render_template("login.html", error="Email atau password salah.")
    return render_template("login.html")


@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("login"))


# ---------------------------------------------------------------- dashboard
@app.route("/")
@login_required
def dashboard():
    conn = get_db()
    sort = request.args.get("sort", "oldest")
    stream_tasks = conn.execute(
        """SELECT t.*, a.name AS act, u.name AS uname, u.initials, u.color, ta.started_at
           FROM tasks t
           JOIN activity_types a ON a.id = t.activity_type_id
           JOIN task_assignments ta ON ta.task_id = t.id AND ta.status = 'in_progress'
           JOIN users u ON u.id = ta.user_id
           WHERE t.status = 'in_progress' AND ta.user_id != ?
           ORDER BY ta.started_at """ + ("DESC" if sort == "newest" else "ASC"),
        (session["uid"],)).fetchall()
    my_active = conn.execute(
        """SELECT t.*, a.name AS act, ta.started_at, ta.notes
           FROM tasks t JOIN activity_types a ON a.id = t.activity_type_id
           JOIN task_assignments ta ON ta.task_id = t.id AND ta.status = 'in_progress'
           WHERE t.status='in_progress' AND ta.user_id=?
           ORDER BY ta.started_at""", (session["uid"],)).fetchall()
    month_start = datetime.now().replace(day=1, hour=0, minute=0, second=0)
    oldest = conn.execute(
        "SELECT t.code, ta.started_at FROM tasks t JOIN task_assignments ta "
        "ON ta.task_id=t.id AND ta.status='in_progress' WHERE t.status='in_progress' "
        "ORDER BY ta.started_at LIMIT 1").fetchone()
    stats = {
        "open": conn.execute("SELECT COUNT(*) c FROM tasks WHERE status='in_progress'")
                   .fetchone()["c"],
        "total": conn.execute("SELECT COUNT(*) c FROM tasks").fetchone()["c"],
        "closed": conn.execute("SELECT COUNT(*) c FROM tasks WHERE status='closed'")
                      .fetchone()["c"],
        "oldest_days": (datetime.now() - datetime.fromisoformat(oldest["started_at"])).days
                       if oldest else 0,
        "oldest_code": oldest["code"] if oldest else "—",
        "hours": conn.execute(
            "SELECT COALESCE(SUM(duration_sec),0)/3600.0 h FROM logbook WHERE date >= ?",
            (month_start.strftime("%Y-%m-%d"),)).fetchone()["h"],
    }
    now = datetime.now()
    return render_template("dashboard.html", stream_tasks=stream_tasks, my_active=my_active,
                           stats=stats, sort=sort, shifts=SHIFTS,
                           shift_no=db.shift_of(now), now_str=now.strftime("%d %b %Y"))


# ---------------------------------------------------------------- tasks
@app.route("/tasks")
@login_required
def tasks():
    conn = get_db()
    status = request.args.get("status", "")
    act = request.args.get("activity", "")
    frm = request.args.get("from", "")
    to = request.args.get("to", "")
    order = request.args.get("order", "newest")
    q = ("SELECT t.*, a.name AS act, ta.started_at, ta.id AS aid, "
         "GROUP_CONCAT(DISTINCT u.name) AS engineers, "
         "COUNT(DISTINCT u.id) AS eng_count "
         "FROM tasks t JOIN activity_types a ON a.id=t.activity_type_id "
         "JOIN task_assignments ta ON ta.task_id=t.id "
         "JOIN users u ON u.id=ta.user_id WHERE 1=1")
    args = []
    if status:
        q += " AND t.status=?"
        args.append(status)
    if act:
        q += " AND t.activity_type_id=?"
        args.append(act)
    if frm:
        q += " AND date(ta.started_at)>=?"
        args.append(frm)
    if to:
        q += " AND date(ta.started_at)<=?"
        args.append(to)
    q += " GROUP BY t.id ORDER BY ta.started_at " + ("DESC" if order == "newest" else "ASC")
    rows = conn.execute(q, args).fetchall()
    return render_template("tasks.html", rows=rows, acts=activity_map(),
                           f_status=status, f_act=act, f_from=frm, f_to=to,
                           order=order, shifts=SHIFTS)


@app.route("/tasks/start", methods=["POST"])
@login_required
def task_start():
    at = request.form.get("activity_type", type=int)
    proj = request.form.get("project", type=int) or None
    if not at:
        return redirect(url_for("tasks"))
    conn = get_db()
    now = datetime.now()
    code = f"TSK-{now.year}-{now.microsecond // 7:06d}"
    desc = request.form.get("description", "").strip() or \
        conn.execute("SELECT name FROM activity_types WHERE id=?", (at,)).fetchone()["name"]
    cur = conn.execute(
        "INSERT INTO tasks(code,description,activity_type_id,project_id,status,created_at) "
        "VALUES(?,?,?,?,?,?)",
        (code, desc, at, proj, "in_progress", now.isoformat(sep=" ", timespec="seconds")))
    conn.execute(
        "INSERT INTO task_assignments(task_id,user_id,status,started_at,shift) "
        "VALUES(?,?,?,?,?)",
        (cur.lastrowid, session["uid"], "in_progress",
         now.isoformat(sep=" ", timespec="seconds"), db.shift_of(now)))
    conn.commit()
    return redirect(url_for("task_detail", tid=cur.lastrowid))


@app.route("/tasks/<int:tid>")
@login_required
def task_detail(tid):
    conn = get_db()
    task = conn.execute("SELECT * FROM tasks WHERE id=?", (tid,)).fetchone()
    if not task:
        return redirect(url_for("tasks"))
    assigns = conn.execute(
        """SELECT ta.*, u.name AS uname, u.initials, u.color, a.name AS act
           FROM task_assignments ta JOIN users u ON u.id=ta.user_id
           JOIN activity_types a ON a.id=(SELECT activity_type_id FROM tasks WHERE id=ta.task_id)
           WHERE ta.task_id=? ORDER BY ta.started_at""", (tid,)).fetchall()
    hosts = conn.execute("SELECT * FROM hostnames WHERE task_id=?", (tid,)).fetchall()
    files = conn.execute("SELECT * FROM attachments WHERE task_id=?", (tid,)).fetchall()
    projects = conn.execute(
        "SELECT p.*, g.name AS gname FROM projects p JOIN groups g ON g.id=p.group_id "
        "WHERE p.archived=0 ORDER BY p.no").fetchall()
    users = conn.execute("SELECT * FROM users ORDER BY name").fetchall()
    active = next((a for a in assigns if a["status"] == "in_progress"), None)
    return render_template("task_detail.html", task=task, assigns=assigns, hosts=hosts,
                           files=files, projects=projects, users=users, active=active,
                           acts=activity_map(), shifts=SHIFTS)


@app.route("/tasks/<int:tid>/notes", methods=["POST"])
@login_required
def task_notes(tid):
    conn = get_db()
    conn.execute("UPDATE task_assignments SET notes=? WHERE task_id=? AND user_id=? "
                 "AND status='in_progress'",
                 (request.form.get("notes", ""), tid, session["uid"]))
    conn.commit()
    return jsonify(ok=True)


@app.route("/tasks/<int:tid>/stop", methods=["POST"])
@login_required
def task_stop(tid):
    conn = get_db()
    resolution = request.form.get("resolution", "").strip()
    if not resolution:
        return redirect(url_for("task_detail", tid=tid))
    now = datetime.now()
    a = conn.execute("SELECT * FROM task_assignments WHERE task_id=? AND user_id=? "
                     "AND status='in_progress'", (tid, session["uid"])).fetchone()
    if not a:
        return redirect(url_for("task_detail", tid=tid))
    conn.execute("UPDATE task_assignments SET status='closed', stopped_at=?, resolution=? "
                 "WHERE id=?", (now.isoformat(sep=" ", timespec="seconds"), resolution, a["id"]))
    task = conn.execute("SELECT * FROM tasks WHERE id=?", (tid,)).fetchone()
    started = datetime.fromisoformat(a["started_at"])
    dur = int((now - started).total_seconds())
    hn = conn.execute("SELECT name FROM hostnames WHERE task_id=? LIMIT 1", (tid,)).fetchone()
    log_no = (conn.execute("SELECT MAX(CAST(substr(code,9) AS INT)) m FROM logbook")
              .fetchone()["m"] or 412300) + 1
    conn.execute(
        "INSERT INTO logbook(code,task_id,user_id,date,hostname,activity_type_id,"
        "request_start,response,request_end,description,duration_sec,shift) "
        "VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
        (f"LOG-{now.year}-{log_no:06d}", tid, session["uid"], started.strftime("%Y-%m-%d"),
         hn["name"] if hn else "—", task["activity_type_id"],
         started.strftime("%H:%M:%S"), started.strftime("%H:%M:%S"),
         now.strftime("%H:%M:%S"), resolution, dur, a["shift"]))
    left = conn.execute("SELECT COUNT(*) c FROM task_assignments WHERE task_id=? "
                        "AND status='in_progress'", (tid,)).fetchone()["c"]
    if left == 0:
        conn.execute("UPDATE tasks SET status='closed' WHERE id=?", (tid,))
    conn.commit()
    return redirect(url_for("task_detail", tid=tid))


@app.route("/tasks/<int:tid>/delegate", methods=["POST"])
@login_required
def task_delegate(tid):
    conn = get_db()
    target = request.form.get("user_id", type=int)
    note = request.form.get("note", "").strip()
    if not target:
        return redirect(url_for("task_detail", tid=tid))
    now = datetime.now()
    a = conn.execute("SELECT * FROM task_assignments WHERE task_id=? AND user_id=? "
                     "AND status='in_progress'", (tid, session["uid"])).fetchone()
    if not a:
        return redirect(url_for("task_detail", tid=tid))
    conn.execute("UPDATE task_assignments SET status='delegated', stopped_at=? WHERE id=?",
                 (now.isoformat(sep=" ", timespec="seconds"), a["id"]))
    conn.execute(
        "INSERT INTO task_assignments(task_id,user_id,status,started_at,notes,shift) "
        "VALUES(?,?,?,?,?,?)",
        (tid, target, "in_progress", now.isoformat(sep=" ", timespec="seconds"),
         note, db.shift_of(now)))
    conn.commit()
    return redirect(url_for("task_detail", tid=tid))


@app.route("/tasks/<int:tid>/hostnames", methods=["POST"])
@login_required
def task_hostnames(tid):
    conn = get_db()
    for name in request.form.get("hostname", "").replace(",", " ").split():
        conn.execute("INSERT INTO hostnames(task_id,name) VALUES(?,?)", (tid, name))
    conn.commit()
    return redirect(url_for("task_detail", tid=tid))


@app.route("/hostnames/<int:hid>/delete", methods=["POST"])
@login_required
def hostname_delete(hid):
    conn = get_db()
    row = conn.execute("SELECT task_id FROM hostnames WHERE id=?", (hid,)).fetchone()
    conn.execute("DELETE FROM hostnames WHERE id=?", (hid,))
    conn.commit()
    return redirect(url_for("task_detail", tid=row["task_id"]))


@app.route("/tasks/<int:tid>/attachments", methods=["POST"])
@login_required
def task_attach(tid):
    for f in request.files.getlist("files"):
        if not f.filename:
            continue
        stored = f"{uuid.uuid4().hex}_{secure_filename(f.filename)}"
        f.save(os.path.join(UPLOAD_DIR, stored))
        get_db().execute(
            "INSERT INTO attachments(task_id,filename,stored,size,uploaded_at) "
            "VALUES(?,?,?,?,?)",
            (tid, f.filename, stored, os.path.getsize(os.path.join(UPLOAD_DIR, stored)),
             datetime.now().isoformat(sep=" ", timespec="seconds")))
    get_db().commit()
    return redirect(url_for("task_detail", tid=tid))


@app.route("/tasks/<int:tid>/link", methods=["POST"])
@login_required
def task_link(tid):
    conn = get_db()
    conn.execute("UPDATE tasks SET project_id=? WHERE id=?",
                 (request.form.get("project_id", type=int) or None, tid))
    conn.commit()
    return redirect(url_for("task_detail", tid=tid))


# ---------------------------------------------------------------- logbook
def logbook_query():
    conn = get_db()
    status = request.args.get("status", "")
    act = request.args.get("activity", "")
    frm = request.args.get("from", "")
    to = request.args.get("to", "")
    sort = request.args.get("sort", "desc")
    q = ("SELECT l.*, u.name AS uname, u.email, u.domain, u.role, u.level, u.stream, "
         "a.name AS act FROM logbook l JOIN users u ON u.id=l.user_id "
         "JOIN activity_types a ON a.id=l.activity_type_id WHERE 1=1")
    args = []
    if act:
        q += " AND l.activity_type_id=?"
        args.append(act)
    if frm:
        q += " AND l.date>=?"
        args.append(frm)
    if to:
        q += " AND l.date<=?"
        args.append(to)
    if status == "mine":
        q += " AND l.user_id=?"
        args.append(session["uid"])
    q += " ORDER BY l.date " + ("ASC" if sort == "asc" else "DESC") + \
         ", l.request_start DESC"
    return conn.execute(q, args).fetchall(), dict(status=status, act=act, frm=frm,
                                                   to=to, sort=sort)


LOGBOOK_COLS = [("code", "Logbook ID"), ("date", "Date"), ("hostname", "Hostname"),
                ("uname", "Name"), ("email", "Email"), ("domain", "Domain"),
                ("role", "Position"), ("stream", "Stream"), ("act", "Activity Type"),
                ("request_start", "Request Start"), ("response", "Response"),
                ("request_end", "Request End"), ("description", "Description"),
                ("duration", "Duration"), ("shift", "Shift")]


@app.route("/logbook")
@login_required
def logbook():
    rows, f = logbook_query()
    total = len(rows)
    return render_template("logbook.html", rows=rows[:50], total=total, f=f,
                           acts=activity_map())


@app.route("/logbook/export.csv")
@login_required
def logbook_csv():
    rows, _ = logbook_query()
    out = io.StringIO()
    w = csv.writer(out)
    w.writerow([h for _, h in LOGBOOK_COLS])
    for r in rows:
        w.writerow([fmt_duration(r["duration_sec"]) if k == "duration"
                    else (SHIFTS[r["shift"]][0] if k == "shift" else r[k])
                    for k, _ in LOGBOOK_COLS])
    return send_file(io.BytesIO(out.getvalue().encode("utf-8-sig")),
                     mimetype="text/csv", as_attachment=True,
                     download_name="logbook.csv")


@app.route("/logbook/export.xlsx")
@login_required
def logbook_xlsx():
    from openpyxl import Workbook
    rows, _ = logbook_query()
    wb = Workbook()
    ws = wb.active
    ws.title = "Logbook"
    ws.append([h for _, h in LOGBOOK_COLS])
    for r in rows:
        ws.append([fmt_duration(r["duration_sec"]) if k == "duration"
                   else (SHIFTS[r["shift"]][0] if k == "shift" else r[k])
                   for k, _ in LOGBOOK_COLS])
    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    return send_file(buf, mimetype="application/vnd.openxmlformats-officedocument"
                                 ".spreadsheetml.sheet",
                     as_attachment=True, download_name="logbook.xlsx")


# ---------------------------------------------------------------- projects
@app.route("/projects")
@login_required
def projects():
    conn = get_db()
    view = request.args.get("view", (g.prefs or {"projects_view": "timeline"})["projects_view"])
    domain = request.args.get("domain", "")
    arch = request.args.get("arch", "open")
    groups = conn.execute(
        "SELECT * FROM groups WHERE (?='' OR domain=?) AND archived=? ORDER BY position",
        (domain, domain, 1 if arch == "archived" else 0)).fetchall()
    data = []
    for gr in groups:
        projs = conn.execute(
            """SELECT p.*, u.name AS pic_name, u.initials AS pic_init, u.color AS pic_color
               FROM projects p JOIN users u ON u.id=p.pic_id
               WHERE p.group_id=? AND p.archived=? ORDER BY p.no""",
            (gr["id"], 1 if arch == "archived" else 0)).fetchall()
        members = {}
        if projs:
            ids = ",".join(str(p["id"]) for p in projs)
            for m in conn.execute(
                    f"""SELECT pm.role, u.id, u.name, u.initials, u.color FROM
                        project_members pm JOIN users u ON u.id=pm.user_id
                        WHERE pm.project_id IN ({ids})"""):
                u = members.setdefault(m["id"], dict(m))
                u["pic"] = u.get("pic", 0) + (1 if m["role"] == "pic" else 0)
                u["sup"] = u.get("sup", 0) + (1 if m["role"] == "support" else 0)
        data.append({"group": gr, "projects": projs, "members": list(members.values())})
    stats = conn.execute(
        """SELECT COUNT(*) total, SUM(status='done') done, SUM(status='in_progress') ip,
                  SUM(status IN ('overdue','hold')) late
           FROM projects WHERE archived=?""",
        (1 if arch == "archived" else 0,)).fetchone()
    domains = conn.execute("SELECT DISTINCT domain FROM groups ORDER BY domain").fetchall()
    return render_template("projects.html", data=data, view=view, domain=domain, arch=arch,
                           stats=stats, domains=domains, shifts=SHIFTS)


@app.route("/projects/new", methods=["POST"])
@login_required
def project_new():
    conn = get_db()
    f = request.form
    no = (conn.execute("SELECT COALESCE(MAX(no),100)+1 n FROM projects").fetchone()["n"])
    conn.execute(
        "INSERT INTO projects(no,name,group_id,pic_id,priority,risk,start_date,due_date,"
        "qty_total,qty_unit,status) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
        (no, f.get("name", "").strip() or "New project", f.get("group_id", type=int),
         session["uid"], f.get("priority", "Medium"),
         f.get("priority", "Medium") + " risk", f.get("start_date") or None,
         f.get("due_date") or None, f.get("qty_total", type=int) or 0,
         f.get("qty_unit", "Server"), "in_progress"))
    conn.commit()
    return redirect(url_for("projects"))


@app.route("/groups/new", methods=["POST"])
@login_required
def group_new():
    conn = get_db()
    pos = conn.execute("SELECT COALESCE(MAX(position),0)+1 p FROM groups").fetchone()["p"]
    conn.execute("INSERT INTO groups(name,domain,position) VALUES(?,?,?)",
                 (request.form.get("name", "").strip() or "New group",
                  request.form.get("domain", "").strip() or "OS & Hypervisor", pos))
    conn.commit()
    return redirect(url_for("projects"))


@app.route("/projects/<int:pid>/archive", methods=["POST"])
@login_required
def project_archive(pid):
    conn = get_db()
    conn.execute("UPDATE projects SET archived=1-archived WHERE id=?", (pid,))
    conn.commit()
    return redirect(url_for("projects"))


# ---------------------------------------------------------------- schedule
@app.route("/schedule")
@login_required
def schedule():
    conn = get_db()
    try:
        month = datetime.strptime(request.args.get("m", "2026-12"), "%Y-%m")
    except ValueError:
        month = datetime(2026, 12, 1)
    mode = request.args.get("mode", "mine")
    uid = session["uid"] if mode == "mine" else None
    prefix = f"{month.year}-{month.month:02d}"
    if mode == "mine":
        rows = conn.execute("SELECT date, shift FROM schedules WHERE user_id=? "
                            "AND date LIKE ?", (uid, prefix + "%")).fetchall()
        cal = {r["date"]: r["shift"] for r in rows}
    else:
        cal = None
    coming = conn.execute(
        "SELECT date, shift FROM schedules WHERE user_id=? AND date>=? ORDER BY date LIMIT 7",
        (session["uid"], datetime.now().strftime("%Y-%m-%d"))).fetchall()
    nxt = conn.execute(
        "SELECT date, shift FROM schedules WHERE user_id=? AND date>=? ORDER BY date LIMIT 1",
        (session["uid"], datetime.now().strftime("%Y-%m-%d"))).fetchone()
    team = conn.execute(
        """SELECT u.id, u.name, u.initials, u.color, s.date, s.shift FROM users u
           JOIN schedules s ON s.user_id=u.id WHERE s.date LIKE ? ORDER BY u.name, s.date""",
        (prefix + "%",)).fetchall()
    days_in_month = (month.replace(day=28) + timedelta(days=4)).day
    hours = sum(8 for d in range(1, days_in_month + 1)
                if cal and f"{prefix}-{d:02d}" in cal)
    counts = {s: sum(1 for d in range(1, days_in_month + 1)
                     if cal and cal.get(f"{prefix}-{d:02d}") == s) for s in (1, 2, 3)}
    users = user_map()
    team_map = {}
    for r in team:
        team_map.setdefault(r["id"], {})[int(r["date"][-2:])] = r["shift"]
    prev_m = (month.replace(day=1) - timedelta(days=1)).strftime("%Y-%m")
    next_m = (month.replace(day=28) + timedelta(days=4)).replace(day=1).strftime("%Y-%m")
    nxt_in = ""
    if nxt:
        delta = datetime.fromisoformat(nxt["date"]) - datetime.now().replace(
            hour=0, minute=0, second=0, microsecond=0)
        nxt_in = f"in {delta.days} d" if delta.days > 0 else "today"
    return render_template("schedule.html", month=month, cal=cal, coming=coming, nxt=nxt,
                           team=team, days=days_in_month, hours=hours, counts=counts,
                           mode=mode, shifts=SHIFTS, prefix=prefix, users=users,
                           team_map=team_map, prev_m=prev_m, next_m=next_m, nxt_in=nxt_in,
                           first_dow=month.replace(day=1).weekday(),
                           today_key=datetime.now().strftime("%Y-%m-%d"))


# ---------------------------------------------------------------- preferences
@app.route("/preferences")
@login_required
def preferences():
    tab = request.args.get("tab", "profile")
    if tab == "notifications":
        tab = "profile"
    return render_template("preferences.html", tab=tab)


@app.route("/preferences/appearance", methods=["POST"])
@login_required
def preferences_appearance():
    f = request.form
    conn = get_db()
    conn.execute("UPDATE preferences SET theme=?, sidebar=?, motion=?, density=?, "
                 "projects_view=? WHERE user_id=?",
                 (f.get("theme", "dark"), f.get("sidebar", "expanded"),
                  f.get("motion", "system"), f.get("density", "comfortable"),
                  f.get("projects_view", "timeline"), session["uid"]))
    conn.commit()
    return redirect(url_for("preferences", tab="appearance"))


@app.route("/preferences/password", methods=["POST"])
@login_required
def preferences_password():
    f = request.form
    conn = get_db()
    cur = conn.execute("SELECT password FROM users WHERE id=?", (session["uid"],)).fetchone()
    if f.get("current") != cur["password"] or len(f.get("new", "")) < 8 \
            or f.get("new") != f.get("confirm"):
        return redirect(url_for("preferences", tab="security", err="1"))
    conn.execute("UPDATE users SET password=? WHERE id=?", (f.get("new"), session["uid"]))
    conn.commit()
    return redirect(url_for("preferences", tab="security"))


# ---------------------------------------------------------------- extras
@app.route("/uploads/<path:name>")
@login_required
def uploaded_file(name):
    return send_from_directory(UPLOAD_DIR, name)


@app.route("/search")
@login_required
def search():
    q = request.args.get("q", "").strip()
    conn = get_db()
    like = f"%{q}%"
    tasks = conn.execute(
        "SELECT t.*, a.name AS act FROM tasks t JOIN activity_types a ON a.id=t.activity_type_id "
        "WHERE t.code LIKE ? OR t.description LIKE ? ORDER BY t.id DESC LIMIT 30",
        (like, like)).fetchall()
    projects = conn.execute(
        "SELECT p.*, g.name AS gname FROM projects p JOIN groups g ON g.id=p.group_id "
        "WHERE p.name LIKE ? OR CAST(p.no AS TEXT) LIKE ? LIMIT 30", (like, like)).fetchall()
    people = conn.execute("SELECT * FROM users WHERE name LIKE ? OR email LIKE ? LIMIT 10",
                          (like, like)).fetchall()
    return render_template("search.html", q=q, tasks=tasks, projects=projects, people=people)


@app.route("/preferences/theme-toggle", methods=["POST"])
@login_required
def theme_toggle():
    conn = get_db()
    cur = conn.execute("SELECT theme FROM preferences WHERE user_id=?",
                       (session["uid"],)).fetchone()
    new = "light" if (cur or {"theme": "dark"})["theme"] != "light" else "dark"
    conn.execute("UPDATE preferences SET theme=? WHERE user_id=?", (new, session["uid"]))
    conn.commit()
    return redirect(request.referrer or url_for("dashboard"))


@app.route("/preferences/photo", methods=["POST"])
@login_required
def preferences_photo():
    f = request.files.get("photo")
    if f and f.filename:
        ext = os.path.splitext(secure_filename(f.filename))[1] or ".png"
        stored = f"photo_{session['uid']}{ext}"
        f.save(os.path.join(UPLOAD_DIR, stored))
        conn = get_db()
        conn.execute("UPDATE users SET photo=? WHERE id=?", (stored, session["uid"]))
        conn.commit()
        return redirect(url_for("preferences", saved="1"))
    return redirect(url_for("preferences"))


@app.route("/schedule/export.csv")
@login_required
def schedule_export():
    m = request.args.get("m", datetime.now().strftime("%Y-%m"))
    rows = get_db().execute(
        "SELECT date, shift FROM schedules WHERE user_id=? AND date LIKE ? ORDER BY date",
        (session["uid"], m + "%")).fetchall()
    out = io.StringIO()
    w = csv.writer(out)
    w.writerow(["Date", "Shift", "Hours", "Start", "End"])
    for r in rows:
        w.writerow([r["date"], SHIFTS[r["shift"]][2], 8,
                    SHIFTS[r["shift"]][1].split("–")[0], SHIFTS[r["shift"]][1].split("–")[1]])
    return send_file(io.BytesIO(out.getvalue().encode("utf-8-sig")), mimetype="text/csv",
                     as_attachment=True, download_name=f"schedule-{m}.csv")


def parse_shift(value):
    v = str(value).strip().lower()
    if v in ("1", "morning", "pagi"):
        return 1
    if v in ("2", "afternoon", "siang", "sore"):
        return 2
    if v in ("3", "night", "malam"):
        return 3
    return None


@app.route("/admin/schedules/template.csv")
@login_required
@admin_required
def admin_schedule_template():
    out = io.StringIO()
    w = csv.writer(out)
    w.writerow(["email", "date", "shift"])
    w.writerow(["rio.septiadi@jejak.id", "2026-12-10", "2"])
    w.writerow(["tegar.pratama@jejak.id", "2026-12-10", "morning"])
    return send_file(io.BytesIO(out.getvalue().encode("utf-8-sig")), mimetype="text/csv",
                     as_attachment=True, download_name="template-jadwal.csv")


@app.route("/admin/schedules/upload", methods=["POST"])
@login_required
@admin_required
def admin_schedule_upload():
    f = request.files.get("file")
    if not f or not f.filename:
        return redirect(url_for("admin", tab="schedule"))
    rows = []
    if f.filename.lower().endswith(".xlsx"):
        from openpyxl import load_workbook
        for r in load_workbook(f, read_only=True).active.iter_rows(values_only=True):
            rows.append(list(r))
    else:
        rows = list(csv.reader(io.StringIO(f.read().decode("utf-8-sig", errors="replace"))))
    conn = get_db()
    index = {u["email"].lower(): u["id"] for u in conn.execute("SELECT id, email FROM users")}
    for u in conn.execute("SELECT id, name FROM users"):
        index.setdefault(u["name"].lower(), u["id"])
    n, first_m = 0, ""
    for r in rows:
        if not r or len(r) < 3 or not r[0] or not r[1]:
            continue
        key = str(r[0]).strip().lower()
        if key in ("email", "user", "nama", "name"):
            continue
        uid, day, shift = index.get(key), str(r[1]).strip()[:10], parse_shift(r[2])
        if not uid or not shift or len(day) != 10:
            continue
        conn.execute("DELETE FROM schedules WHERE user_id=? AND date=?", (uid, day))
        conn.execute("INSERT INTO schedules(user_id,date,shift) VALUES(?,?,?)",
                     (uid, day, shift))
        n += 1
        first_m = first_m or day[:7]
    conn.commit()
    return redirect(url_for("admin", tab="schedule", m=first_m or None, imported=n))


@app.route("/groups/<int:gid>/rename", methods=["POST"])
@login_required
def group_rename(gid):
    conn = get_db()
    conn.execute("UPDATE groups SET name=? WHERE id=?",
                 (request.form.get("name", "").strip(), gid))
    conn.commit()
    return redirect(url_for("projects"))


@app.route("/groups/<int:gid>/archive", methods=["POST"])
@login_required
def group_archive(gid):
    conn = get_db()
    conn.execute("UPDATE groups SET archived=1-archived WHERE id=?", (gid,))
    conn.commit()
    return redirect(url_for("projects"))


@app.route("/groups/<int:gid>/move", methods=["POST"])
@login_required
def group_move(gid):
    conn = get_db()
    rows = conn.execute("SELECT id, position FROM groups ORDER BY position").fetchall()
    idx = next((i for i, r in enumerate(rows) if r["id"] == gid), None)
    if idx is None:
        return redirect(url_for("projects"))
    swap = idx - 1 if request.form.get("dir") == "up" else idx + 1
    if 0 <= swap < len(rows):
        conn.execute("UPDATE groups SET position=? WHERE id=?", (rows[swap]["position"], gid))
        conn.execute("UPDATE groups SET position=? WHERE id=?", (rows[idx]["position"],
                                                                  rows[swap]["id"]))
        conn.commit()
    return redirect(url_for("projects"))


# ---------------------------------------------------------------- admin
@app.route("/admin")
@login_required
@admin_required
def admin():
    conn = get_db()
    tab = request.args.get("tab", "users")
    edit_id = request.args.get("edit", type=int)
    m = request.args.get("m", datetime.now().strftime("%Y-%m"))
    users = conn.execute("SELECT * FROM users ORDER BY is_admin DESC, name").fetchall()
    acts = conn.execute("SELECT * FROM activity_types ORDER BY id").fetchall()
    groups = conn.execute("SELECT * FROM groups ORDER BY position").fetchall()
    projects = conn.execute(
        "SELECT p.*, g.name AS gname FROM projects p JOIN groups g ON g.id=p.group_id "
        "ORDER BY p.no").fetchall()
    sched = conn.execute(
        "SELECT s.*, u.name AS uname FROM schedules s JOIN users u ON u.id=s.user_id "
        "WHERE s.date LIKE ? ORDER BY s.date, u.name", (m + "%",)).fetchall()
    logs = conn.execute(
        "SELECT l.*, u.name AS uname, a.name AS act FROM logbook l "
        "JOIN users u ON u.id=l.user_id JOIN activity_types a ON a.id=l.activity_type_id "
        "ORDER BY l.id DESC LIMIT 100").fetchall()
    edit_user = conn.execute("SELECT * FROM users WHERE id=?", (edit_id,)).fetchone() \
        if edit_id else None
    return render_template("admin.html", tab=tab, users=users, act_rows=acts, groups=groups,
                           projects=projects, sched=sched, logs=logs, m=m,
                           edit_user=edit_user, shifts=SHIFTS,
                           err=request.args.get("err"))


@app.route("/admin/users", methods=["POST"])
@login_required
@admin_required
def admin_user_new():
    f = request.form
    name = f.get("name", "").strip()
    email = f.get("email", "").strip()
    if not name or not email:
        return redirect(url_for("admin", tab="users", err="nama-email"))
    conn = get_db()
    if conn.execute("SELECT 1 FROM users WHERE email=?", (email,)).fetchone():
        return redirect(url_for("admin", tab="users", err="email-dup"))
    initials = "".join(p[0] for p in name.split()[:2]).upper()
    cur = conn.execute(
        "INSERT INTO users(name,email,role,level,domain,stream,password,initials,color,is_admin) "
        "VALUES(?,?,?,?,?,?,?,?,?,?)",
        (name, email, f.get("role", "Engineer"), f.get("level", "L1"),
         f.get("domain", "OSPLA"), f.get("stream", "OS & Hypervisor"),
         f.get("password") or "skripsi123", initials,
         f.get("color") or "#8b5cf6", 1 if f.get("is_admin") else 0))
    conn.execute("INSERT INTO preferences(user_id) VALUES(?)", (cur.lastrowid,))
    conn.commit()
    return redirect(url_for("admin", tab="users"))


@app.route("/admin/users/<int:uid>", methods=["POST"])
@login_required
@admin_required
def admin_user_edit(uid):
    f = request.form
    conn = get_db()
    pw = conn.execute("SELECT password FROM users WHERE id=?", (uid,)).fetchone()
    conn.execute(
        "UPDATE users SET name=?, email=?, role=?, level=?, domain=?, stream=?, "
        "password=?, is_admin=? WHERE id=?",
        (f.get("name", "").strip(), f.get("email", "").strip(), f.get("role", "Engineer"),
         f.get("level", "L1"), f.get("domain", "OSPLA"), f.get("stream", "OS & Hypervisor"),
         f.get("password") or pw["password"], 1 if f.get("is_admin") else 0, uid))
    conn.commit()
    return redirect(url_for("admin", tab="users"))


@app.route("/admin/users/<int:uid>/delete", methods=["POST"])
@login_required
@admin_required
def admin_user_delete(uid):
    if uid == session["uid"]:
        return redirect(url_for("admin", tab="users", err="self"))
    conn = get_db()
    used = conn.execute(
        "SELECT (SELECT COUNT(*) FROM task_assignments WHERE user_id=?) + "
        "(SELECT COUNT(*) FROM logbook WHERE user_id=?) + "
        "(SELECT COUNT(*) FROM schedules WHERE user_id=?) c", (uid, uid, uid)).fetchone()["c"]
    if used:
        return redirect(url_for("admin", tab="users", err="used"))
    conn.execute("DELETE FROM preferences WHERE user_id=?", (uid,))
    conn.execute("DELETE FROM users WHERE id=?", (uid,))
    conn.commit()
    return redirect(url_for("admin", tab="users"))


@app.route("/admin/activity", methods=["POST"])
@login_required
@admin_required
def admin_activity_new():
    name = request.form.get("name", "").strip()
    if name:
        conn = get_db()
        conn.execute("INSERT INTO activity_types(name) VALUES(?)", (name,))
        conn.commit()
    return redirect(url_for("admin", tab="activity"))


@app.route("/admin/activity/<int:aid>", methods=["POST"])
@login_required
@admin_required
def admin_activity_edit(aid):
    conn = get_db()
    conn.execute("UPDATE activity_types SET name=? WHERE id=?",
                 (request.form.get("name", "").strip(), aid))
    conn.commit()
    return redirect(url_for("admin", tab="activity"))


@app.route("/admin/activity/<int:aid>/delete", methods=["POST"])
@login_required
@admin_required
def admin_activity_delete(aid):
    conn = get_db()
    used = conn.execute(
        "SELECT (SELECT COUNT(*) FROM tasks WHERE activity_type_id=?) + "
        "(SELECT COUNT(*) FROM logbook WHERE activity_type_id=?) c", (aid, aid)).fetchone()["c"]
    if used:
        return redirect(url_for("admin", tab="activity", err="used"))
    conn.execute("DELETE FROM activity_types WHERE id=?", (aid,))
    conn.commit()
    return redirect(url_for("admin", tab="activity"))


@app.route("/admin/groups/<int:gid>", methods=["POST"])
@login_required
@admin_required
def admin_group_edit(gid):
    f = request.form
    conn = get_db()
    if f.get("action") == "archive":
        conn.execute("UPDATE groups SET archived=1-archived WHERE id=?", (gid,))
    else:
        conn.execute("UPDATE groups SET name=?, domain=? WHERE id=?",
                     (f.get("name", "").strip(), f.get("domain", "").strip(), gid))
    conn.commit()
    return redirect(url_for("admin", tab="projects"))


@app.route("/admin/projects/<int:pid>", methods=["POST"])
@login_required
@admin_required
def admin_project_edit(pid):
    f = request.form
    conn = get_db()
    if f.get("action") == "archive":
        conn.execute("UPDATE projects SET archived=1-archived WHERE id=?", (pid,))
    elif f.get("action") == "delete":
        conn.execute("DELETE FROM project_members WHERE project_id=?", (pid,))
        conn.execute("UPDATE tasks SET project_id=NULL WHERE project_id=?", (pid,))
        conn.execute("DELETE FROM projects WHERE id=?", (pid,))
    else:
        conn.execute(
            "UPDATE projects SET name=?, status=?, priority=?, risk=?, qty_done=?, "
            "qty_total=?, qty_unit=?, start_date=?, due_date=?, note=? WHERE id=?",
            (f.get("name", "").strip(), f.get("status", "in_progress"),
             f.get("priority", "Medium"), f.get("priority", "Medium") + " risk",
             f.get("qty_done", type=int) or 0, f.get("qty_total", type=int) or 0,
             f.get("qty_unit", "Server"), f.get("start_date") or None,
             f.get("due_date") or None, f.get("note", ""), pid))
    conn.commit()
    return redirect(url_for("admin", tab="projects"))


@app.route("/admin/schedules", methods=["POST"])
@login_required
@admin_required
def admin_schedule_new():
    f = request.form
    if f.get("user_id") and f.get("date") and f.get("shift"):
        conn = get_db()
        conn.execute("DELETE FROM schedules WHERE user_id=? AND date=?",
                     (f.get("user_id", type=int), f.get("date")))
        conn.execute("INSERT INTO schedules(user_id,date,shift) VALUES(?,?,?)",
                     (f.get("user_id", type=int), f.get("date"),
                      f.get("shift", type=int)))
        conn.commit()
    return redirect(url_for("admin", tab="schedule", m=f.get("date", "")[:7]))


@app.route("/admin/schedules/<int:sid>/delete", methods=["POST"])
@login_required
@admin_required
def admin_schedule_delete(sid):
    conn = get_db()
    row = conn.execute("SELECT date FROM schedules WHERE id=?", (sid,)).fetchone()
    conn.execute("DELETE FROM schedules WHERE id=?", (sid,))
    conn.commit()
    return redirect(url_for("admin", tab="schedule", m=row["date"][:7] if row else None))


@app.route("/admin/logbook/<int:lid>/delete", methods=["POST"])
@login_required
@admin_required
def admin_logbook_delete(lid):
    conn = get_db()
    conn.execute("DELETE FROM logbook WHERE id=?", (lid,))
    conn.commit()
    return redirect(url_for("admin", tab="logbook"))


if __name__ == "__main__":
    if not os.path.exists(db.DB_PATH):
        db.seed()
    db.migrate()
    app.run(host="127.0.0.1", port=5000, debug=False)
