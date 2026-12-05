import secrets
import threading
import time
import webbrowser

import pyodbc
from flask import (
    Flask, abort, flash, redirect, render_template_string,
    request, session, url_for,
)
from werkzeug.security import check_password_hash, generate_password_hash

# =====================================================
#  SETTINGS
# =====================================================
SERVER = r"(localdb)\MSSQLLocalDB"
DATABASE = "AWS"
DRIVER = "ODBC Driver 17 for SQL Server"

CONN_STR = (
    f"DRIVER={{{DRIVER}}};SERVER={SERVER};DATABASE={DATABASE};"
    "Trusted_Connection=yes;TrustServerCertificate=yes;"
)

# Login accounts (username: password). CHANGE THESE before sharing.
USERS = {
    "adminaws": "adminaws",
}

# Use "127.0.0.1" for only your own computer,
# or "0.0.0.0" so other devices on your network / a tunnel can reach it.
HOST = "127.0.0.1"
PORT = 5000

# =====================================================
#  DROPDOWN VALUES AND TABLE LAYOUT
# =====================================================
ISLANDS = ["Mauritius", "Rodrigues", "Agalega"]
TYPES = ["Pulsonic", "Sutron", "Degreane"]

# Which models each type has (types not listed here have no model)
MODELS_BY_TYPE = {
    "Pulsonic": ["Full Synoptic", "Automatic Rain Gauge"],
    "Degreane": ["Xaria", "Auria"],
}

ID_COL = "stid"
TYPE_COL = "sttype"
MODEL_COL = "stmodel"

FIELDS = [
    {"col": "stname", "label": "Station name", "kind": "text", "required": True},
    {"col": "island", "label": "Island", "kind": "select", "options": ISLANDS},
    {"col": "stlocation", "label": "Location", "kind": "text"},
    {"col": TYPE_COL, "label": "Type", "kind": "select", "options": TYPES},
    # Model options are filled in by JavaScript, based on the selected type
    {"col": MODEL_COL, "label": "Model", "kind": "select", "options": []},
]
REQUIRED_COL = "stname"

COLS = [f["col"] for f in FIELDS]
SELECT_SQL = f"SELECT {ID_COL}, {', '.join(COLS)} FROM stations ORDER BY {ID_COL}"
INSERT_SQL = (
    f"INSERT INTO stations ({', '.join(COLS)}) "
    f"VALUES ({', '.join('?' for _ in COLS)})"
)
UPDATE_SQL = (
    f"UPDATE stations SET {', '.join(c + ' = ?' for c in COLS)} WHERE {ID_COL} = ?"
)
DELETE_SQL = f"DELETE FROM stations WHERE {ID_COL} = ?"
RESEED_SQL = (
    f"DECLARE @m INT = ISNULL((SELECT MAX({ID_COL}) FROM stations), 0); "
    f"DBCC CHECKIDENT ('stations', RESEED, @m);"
)

# =====================================================
#  APP SETUP
# =====================================================
app = Flask(__name__)
# Random key created at startup (everyone is logged out when the app restarts)
app.secret_key = secrets.token_hex(32)
app.config.update(SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE="Lax")

USER_HASHES = {u: generate_password_hash(p) for u, p in USERS.items()}
DUMMY_HASH = generate_password_hash(secrets.token_hex(8))


def get_connection():
    return pyodbc.connect(CONN_STR)


def get_csrf_token():
    if "csrf" not in session:
        session["csrf"] = secrets.token_hex(16)
    return session["csrf"]


@app.context_processor
def inject_helpers():
    return {"csrf_token": get_csrf_token, "css": COMMON_CSS}


@app.before_request
def protect():
    # 1) CSRF check for every form submission
    if request.method == "POST":
        expected = session.get("csrf")
        sent = request.form.get("csrf_token", "")
        if not expected or not secrets.compare_digest(sent, expected):
            abort(400, "Invalid or expired form. Go back, refresh the page and try again.")
    # 2) Everything except the login page needs a logged-in user
    if request.endpoint != "login" and not session.get("user"):
        return redirect(url_for("login", next=request.path))


@app.after_request
def no_cache(resp):
    resp.headers["Cache-Control"] = "no-store"
    return resp


def safe_next(target):
    """Only allow redirects to pages inside this app."""
    if target and target.startswith("/") and not target.startswith("//"):
        return target
    return url_for("stations")


def form_values(suffix=""):
    """Read the submitted fields. Empty -> None. Model must belong to the chosen type.
    suffix is used by the bulk save, where fields are named like stname_12."""
    vals = {c: request.form.get(c + suffix, "").strip() or None for c in COLS}
    if vals[MODEL_COL] not in MODELS_BY_TYPE.get(vals[TYPE_COL], []):
        vals[MODEL_COL] = None
    return [vals[c] for c in COLS]


def run_write(sql, params, success_message):
    try:
        with get_connection() as conn:
            conn.cursor().execute(sql, params)
            conn.commit()
        flash(success_message, "success")
        return True
    except Exception as e:
        flash(f"Database error: {e}", "error")
        return False


# =====================================================
#  PAGE DESIGN
# =====================================================
COMMON_CSS = """
:root {
  --bg: #f4f6fb; --card: #ffffff; --text: #1f2937; --muted: #6b7280;
  --border: #d9dee8; --primary: #2563eb; --primary-dark: #1d4ed8;
  --danger: #dc2626; --danger-dark: #b91c1c;
  --success-bg: #e8f7ee; --success-text: #166534;
  --error-bg: #fde8e8; --error-text: #9b1c1c;
}
* { box-sizing: border-box; }
body {
  margin: 0; font-family: "Segoe UI", system-ui, -apple-system, Arial, sans-serif;
  background: var(--bg); color: var(--text);
}
input[type=text], input[type=password], select {
  width: 100%; padding: 9px 10px; font-size: .95rem; font-family: inherit;
  color: var(--text); background: #fff; border: 1px solid var(--border);
  border-radius: 8px; transition: border-color .15s, box-shadow .15s;
}
input:focus, select:focus {
  outline: none; border-color: var(--primary); box-shadow: 0 0 0 3px rgba(37,99,235,.18);
}
select:disabled { background: #eef0f4; color: #9aa1ad; cursor: not-allowed; }
button {
  font-family: inherit; font-size: .9rem; font-weight: 600; padding: 9px 16px;
  border: none; border-radius: 8px; cursor: pointer; color: #fff; transition: background .15s;
}
.btn-primary { background: var(--primary); }
.btn-primary:hover { background: var(--primary-dark); }
.btn-danger { background: var(--danger); }
.btn-danger:hover { background: var(--danger-dark); }
.btn-save { background: #059669; }
.btn-save:hover { background: #047857; }
.btn-ghost { background: rgba(255,255,255,.18); }
.btn-ghost:hover { background: rgba(255,255,255,.3); }
.msg { padding: 12px 14px; border-radius: 8px; margin-bottom: 16px; font-size: .95rem; }
.msg.success { background: var(--success-bg); color: var(--success-text); }
.msg.error { background: var(--error-bg); color: var(--error-text); }
"""

LOGIN_PAGE = """
<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Login - Stations Manager</title>
  <style>
    {{ css|safe }}
    body { min-height: 100vh; display: flex; align-items: center; justify-content: center;
           background: linear-gradient(135deg, #1e3a8a, #2563eb); padding: 16px; }
    .login-card { background: #fff; width: 100%; max-width: 400px; border-radius: 14px;
                  padding: 32px 28px; box-shadow: 0 10px 30px rgba(0,0,0,.25); }
    .login-card h1 { margin: 0 0 4px; font-size: 1.5rem; }
    .login-card p.sub { margin: 0 0 22px; color: var(--muted); font-size: .95rem; }
    .field { margin-bottom: 16px; }
    .field label { display: block; font-size: .85rem; font-weight: 600; margin-bottom: 5px; }
    .show { display: flex; align-items: center; gap: 6px; font-size: .85rem;
            color: var(--muted); margin: -4px 0 18px; }
    .show input { width: auto; }
    .login-card button { width: 100%; padding: 11px; font-size: 1rem; }
  </style>
</head>
<body>
  <div class="login-card">
    <h1>Stations Manager</h1>
    <p class="sub">Please sign in to continue</p>

    {% for category, message in get_flashed_messages(with_categories=true) %}
      <div class="msg {{ category }}">{{ message }}</div>
    {% endfor %}

    <form method="post" action="{{ url_for('login', next=next_url) }}">
      <input type="hidden" name="csrf_token" value="{{ csrf_token() }}">
      <div class="field">
        <label for="username">Username</label>
        <input type="text" id="username" name="username" autocomplete="username" autofocus required>
      </div>
      <div class="field">
        <label for="password">Password</label>
        <input type="password" id="password" name="password" autocomplete="current-password" required>
      </div>
      <label class="show">
        <input type="checkbox" onclick="document.getElementById('password').type = this.checked ? 'text' : 'password'">
        Show password
      </label>
      <button type="submit" class="btn-primary">Sign in</button>
    </form>
  </div>
</body>
</html>
"""

PAGE = """
<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Stations Manager</title>
  <style>
    {{ css|safe }}
    header {
      background: var(--primary); color: #fff; padding: 18px 24px;
      box-shadow: 0 2px 6px rgba(0,0,0,.15);
      display: flex; align-items: center; justify-content: space-between;
      gap: 12px; flex-wrap: wrap;
    }
    header h1 { margin: 0; font-size: 1.5rem; }
    header p { margin: 4px 0 0; opacity: .85; font-size: .95rem; }
    .user { display: flex; align-items: center; gap: 12px; font-size: .9rem; }
    .user form { display: inline; }
    main { max-width: 1200px; margin: 24px auto; padding: 0 16px 40px; }
    .card { background: var(--card); border-radius: 12px; padding: 20px;
            margin-bottom: 24px; box-shadow: 0 1px 4px rgba(0,0,0,.08); }
    .card h2 { margin: 0 0 16px; font-size: 1.15rem; }
    .grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(190px, 1fr));
            gap: 14px; align-items: end; }
    .field label { display: block; font-size: .85rem; font-weight: 600; margin-bottom: 5px; }
    .field label .req { color: var(--danger); }
    .hint { font-size: .8rem; color: var(--muted); margin-top: 12px; }
    .wrap { overflow-x: auto; }
    table { width: 100%; min-width: 960px; border-collapse: collapse; }
    thead th { background: #eef2ff; color: #374151; font-size: .8rem;
               text-transform: uppercase; letter-spacing: .04em; text-align: left;
               padding: 10px 8px; border-bottom: 2px solid var(--border); }
    tbody td { padding: 8px; border-bottom: 1px solid #edf0f5; vertical-align: middle; }
    tbody tr:hover { background: #f8faff; }
    tbody tr.dirty, tbody tr.dirty:hover { background: #fff8e1; }
    td.id { color: var(--muted); font-weight: 600; width: 50px; }
    td.actions { white-space: nowrap; width: 160px; }
    td.actions form { display: inline; }
    td.actions button { padding: 7px 12px; }
    .empty { text-align: center; color: var(--muted); padding: 30px 0; }
    .count { color: var(--muted); font-weight: 400; font-size: .9rem; }
  </style>
</head>
<body>

{% macro control(f, value, form_id=None) %}
  {% if f.kind == 'select' %}
    <select name="{{ f.col }}"
            {% if form_id %}form="{{ form_id }}"{% endif %}
            {% if f.col == type_col %}data-role="type"{% endif %}
            {% if f.col == model_col %}data-value="{{ value or '' }}"{% endif %}
            aria-label="{{ f.label }}">
      <option value="">Select {{ f.label|lower }}</option>
      {% for o in f.options %}
        <option value="{{ o }}" {% if o == value %}selected{% endif %}>{{ o }}</option>
      {% endfor %}
      {% if value and value not in f.options and f.col != model_col %}
        <option value="{{ value }}" selected>{{ value }}</option>
      {% endif %}
    </select>
  {% else %}
    <input type="text" name="{{ f.col }}" value="{{ value or '' }}"
           placeholder="{{ f.label }}" aria-label="{{ f.label }}"
           {% if form_id %}form="{{ form_id }}"{% endif %}
           {% if f.required %}required{% endif %}>
  {% endif %}
{% endmacro %}

<header>
  <div>
    <h1>Stations Manager</h1>
    <p>Add, edit and remove weather stations</p>
  </div>
  <div class="user">
    <span>Signed in as <strong>{{ username }}</strong></span>
    <form method="post" action="{{ url_for('logout') }}">
      <input type="hidden" name="csrf_token" value="{{ csrf_token() }}">
      <button type="submit" class="btn-ghost">Log out</button>
    </form>
  </div>
</header>

<main>
  {% for category, message in get_flashed_messages(with_categories=true) %}
    <div class="msg {{ category }}">{{ message }}</div>
  {% endfor %}

  {% if error %}<div class="msg error">{{ error }}</div>{% endif %}

  <section class="card">
    <h2>Add a new station</h2>
    <form id="addForm" method="post" action="{{ url_for('add') }}">
      <input type="hidden" name="csrf_token" value="{{ csrf_token() }}">
      <div class="grid">
        {% for f in fields %}
          <div class="field">
            <label>{{ f.label }}{% if f.required %} <span class="req">*</span>{% endif %}</label>
            {{ control(f, None) }}
          </div>
        {% endfor %}
        <div class="field">
          <button type="submit" class="btn-primary">Add station</button>
        </div>
      </div>
      <p class="hint">A model can be chosen for these types: {{ models_by_type.keys()|join(', ') }}. Tip: press Ctrl+S to save. Edited rows are highlighted, and Ctrl+S saves all of them at once.</p>
    </form>
  </section>

  <section class="card">
    <h2>All stations <span class="count">({{ stations|length }})</span></h2>
    <div class="wrap">
      <table>
        <thead>
          <tr>
            <th>ID</th>
            {% for f in fields %}<th>{{ f.label }}</th>{% endfor %}
            <th>Actions</th>
          </tr>
        </thead>
        <tbody>
          {% for s in stations %}
          <tr>
            <td class="id">{{ s[id_col] }}</td>
            {% for f in fields %}
              <td>{{ control(f, s[f.col], 'u' ~ s[id_col]) }}</td>
            {% endfor %}
            <td class="actions">
              <form id="u{{ s[id_col] }}" method="post"
                    action="{{ url_for('update', station_id=s[id_col]) }}">
                <input type="hidden" name="csrf_token" value="{{ csrf_token() }}">
                <button type="submit" class="btn-save">Save</button>
              </form>
              <form method="post" action="{{ url_for('delete', station_id=s[id_col]) }}"
                    onsubmit="return confirm('Delete this station?');">
                <input type="hidden" name="csrf_token" value="{{ csrf_token() }}">
                <button type="submit" class="btn-danger">Delete</button>
              </form>
            </td>
          </tr>
          {% else %}
          <tr><td colspan="{{ fields|length + 2 }}" class="empty">No stations yet. Add your first one above.</td></tr>
          {% endfor %}
        </tbody>
      </table>
    </div>
  </section>
</main>

<script>
  const MODEL_COL = {{ model_col|tojson }};
  const MODELS_BY_TYPE = {{ models_by_type|tojson }};

  // Fill the model dropdown with the models of the selected type.
  // No models for that type -> dropdown disabled and shows "N/A".
  function syncModel(typeSelect, keepSaved) {
    const form = typeSelect.form;
    if (!form) return;
    const model = form.elements[MODEL_COL];
    if (!model) return;

    const models = MODELS_BY_TYPE[typeSelect.value] || [];
    const current = keepSaved ? model.dataset.value : model.value;

    model.innerHTML = "";
    model.add(new Option(models.length ? "Select model" : "N/A", ""));
    models.forEach(function (m) { model.add(new Option(m, m)); });

    model.value = models.indexOf(current) !== -1 ? current : "";
    model.disabled = models.length === 0;
  }

  document.querySelectorAll('select[data-role="type"]').forEach(function (sel) {
    sel.addEventListener("change", function () { syncModel(sel, false); });
    syncModel(sel, true);
  });

  const COLS = {{ fields|map(attribute='col')|list|tojson }};

  // ---- Remember which table rows have been edited (ids of rows) ----
  const dirtyRows = new Set();

  function markDirty(e) {
    const form = e.target.form;
    if (!form || form.id.charAt(0) !== "u") return;   // only table-row forms
    dirtyRows.add(form.id.slice(1));
    const tr = e.target.closest("tr");
    if (tr) tr.classList.add("dirty");
  }
  document.addEventListener("input", markDirty);
  document.addEventListener("change", markDirty);

  // ---- Save every edited row in one request ----
  function saveAllDirty() {
    const ids = Array.from(dirtyRows);
    const forms = ids.map(function (id) { return document.getElementById("u" + id); });

    // Run the browser's "required" validation on every edited row first
    for (const f of forms) {
      if (!f.checkValidity()) { f.reportValidity(); return; }
    }

    const bulk = document.createElement("form");
    bulk.method = "post";
    bulk.action = {{ url_for('update_all')|tojson }};
    function addInput(name, value) {
      const i = document.createElement("input");
      i.type = "hidden"; i.name = name; i.value = value;
      bulk.appendChild(i);
    }
    addInput("csrf_token", document.querySelector('input[name="csrf_token"]').value);
    ids.forEach(function (id, n) {
      addInput("ids", id);
      COLS.forEach(function (c) { addInput(c + "_" + id, forms[n].elements[c].value); });
    });
    document.body.appendChild(bulk);
    bulk.submit();
  }

  // Ctrl+S (or Cmd+S on Mac):
  //  - focus is in the Add form        -> add the new station
  //  - one or more rows were edited    -> save ALL edited rows
  //  - otherwise                       -> add the new station
  document.addEventListener("keydown", function (e) {
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "s") {
      e.preventDefault();  // stop the browser's "Save page" dialog
      const addForm = document.getElementById("addForm");
      const el = document.activeElement;
      const inAddForm = el && el.form === addForm;

      if (!inAddForm && dirtyRows.size > 0) {
        saveAllDirty();
      } else {
        addForm.requestSubmit();  // keeps the "required" validation
      }
    }
  });
</script>

</body>
</html>
"""


# =====================================================
#  ROUTES
# =====================================================
@app.route("/")
def home():
    return redirect(url_for("stations"))


@app.route("/login", methods=["GET", "POST"])
def login():
    next_url = safe_next(request.args.get("next"))

    # Already logged in -> go straight to the stations page
    if request.method == "GET" and session.get("user"):
        return redirect(next_url)

    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")

        # Same amount of work whether or not the username exists
        stored_hash = USER_HASHES.get(username, DUMMY_HASH)
        valid = check_password_hash(stored_hash, password) and username in USER_HASHES

        if valid:
            session.clear()           # start a fresh session after login
            session["user"] = username
            return redirect(next_url)  # <-- redirect to the stations page

        time.sleep(1)  # slows down password guessing
        flash("Incorrect username or password.", "error")
        return redirect(url_for("login", next=next_url))

    return render_template_string(LOGIN_PAGE, next_url=next_url)


@app.route("/logout", methods=["POST"])
def logout():
    session.clear()
    flash("You have been logged out.", "success")
    return redirect(url_for("login"))


@app.route("/stations")
def stations():
    rows, error = [], None
    try:
        with get_connection() as conn:
            cur = conn.cursor()
            cur.execute(SELECT_SQL)
            names = [d[0] for d in cur.description]
            rows = [dict(zip(names, r)) for r in cur.fetchall()]
    except Exception as e:
        error = f"Database error: {e}"
    return render_template_string(
        PAGE,
        stations=rows, error=error, fields=FIELDS, id_col=ID_COL,
        type_col=TYPE_COL, model_col=MODEL_COL, models_by_type=MODELS_BY_TYPE,
        username=session.get("user"),
    )


@app.route("/add", methods=["POST"])
def add():
    values = form_values()
    if values[COLS.index(REQUIRED_COL)]:
        run_write(INSERT_SQL, values, "Station added.")
    else:
        flash("Station name is required.", "error")
    return redirect(url_for("stations"))


@app.route("/update/<int:station_id>", methods=["POST"])
def update(station_id):
    values = form_values()
    if values[COLS.index(REQUIRED_COL)]:
        run_write(UPDATE_SQL, values + [station_id], "Station updated.")
    else:
        flash("Station name is required.", "error")
    return redirect(url_for("stations"))


@app.route("/update_all", methods=["POST"])
def update_all():
    """Save several edited stations in one go (all or nothing)."""
    ids = [int(x) for x in request.form.getlist("ids") if x.isdigit()]
    if not ids:
        flash("No changes to save.", "error")
        return redirect(url_for("stations"))

    batch = []
    for sid in ids:
        values = form_values(f"_{sid}")
        if not values[COLS.index(REQUIRED_COL)]:
            flash(f"Station {sid}: name is required. Nothing was saved.", "error")
            return redirect(url_for("stations"))
        batch.append(values + [sid])

    try:
        with get_connection() as conn:
            cur = conn.cursor()
            for params in batch:
                cur.execute(UPDATE_SQL, params)
            conn.commit()
        flash(f"{len(batch)} station(s) updated.", "success")
    except Exception as e:
        flash(f"Database error: {e}", "error")
    return redirect(url_for("stations"))


@app.route("/delete/<int:station_id>", methods=["POST"])
def delete(station_id):
    if run_write(DELETE_SQL, (station_id,), "Station deleted."):
        try:  # make the next new station continue from the highest remaining ID
            with get_connection() as conn:
                conn.cursor().execute(RESEED_SQL)
                conn.commit()
        except Exception as e:
            flash(f"Could not reset the ID counter: {e}", "error")
    return redirect(url_for("stations"))


# =====================================================
#  START
# =====================================================
if __name__ == "__main__":
    threading.Timer(
        1.0, lambda: webbrowser.open(f"http://127.0.0.1:{PORT}")
    ).start()
    try:
        from waitress import serve  # production-grade server (pip install waitress)
        print(f"Running on http://{HOST}:{PORT}")
        serve(app, host=HOST, port=PORT)
    except ImportError:
        app.run(host=HOST, port=PORT, debug=False)