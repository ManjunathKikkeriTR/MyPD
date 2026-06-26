"""
Program Delivery Dashboard — Flask Server
Runs locally or in GitHub Codespaces.

Local:      python server.py  →  http://localhost:5000
Codespaces: starts automatically, browser opens via forwarded port.
"""

import sqlite3
import os
from datetime import datetime
from flask import Flask, jsonify, request, send_from_directory, g

app = Flask(__name__, static_folder='static')

# Trust Codespaces / reverse-proxy forwarded headers
app.config['TRUSTED_HOSTS'] = None          # disable strict host checking
app.url_map.strict_slashes = False

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_CANDIDATES = [
    os.path.join(BASE_DIR, 'program_delivery_dashboard_2.db'),
    os.path.join(BASE_DIR, '..', 'program_delivery_dashboard_2.db'),
]
DB_PATH = next((p for p in DB_CANDIDATES if os.path.exists(p)), DB_CANDIDATES[0])


def get_db():
    if 'db' not in g:
        g.db = sqlite3.connect(DB_PATH)
        g.db.row_factory = sqlite3.Row
        g.db.execute("PRAGMA foreign_keys = ON")
    return g.db


@app.teardown_appcontext
def close_db(e=None):
    db = g.pop('db', None)
    if db:
        db.close()


def rows_to_list(rows):
    return [dict(r) for r in rows]


# ── CORS — needed for Codespaces forwarded-port requests ────────────────────
@app.after_request
def add_cors(response):
    response.headers['Access-Control-Allow-Origin'] = '*'
    response.headers['Access-Control-Allow-Headers'] = 'Content-Type'
    response.headers['Access-Control-Allow-Methods'] = 'GET,POST,PUT,DELETE,OPTIONS'
    return response

@app.route('/api/<path:p>', methods=['OPTIONS'])
def options_handler(p):
    return '', 204


# ── Static files ─────────────────────────────────────────────────────────────
@app.route('/')
def index():
    return send_from_directory('static', 'dashboard.html')

@app.route('/form')
def form():
    return send_from_directory('static', 'form.html')

@app.route('/static/<path:filename>')
def static_files(filename):
    return send_from_directory('static', filename)


# ── LOOKUPS ──────────────────────────────────────────────────────────────────
@app.route('/api/lookups')
def get_lookups():
    db = get_db()
    return jsonify({
        'environments':    rows_to_list(db.execute('SELECT * FROM environments').fetchall()),
        'statuses':        rows_to_list(db.execute('SELECT * FROM statuses').fetchall()),
        'owners':          rows_to_list(db.execute('SELECT * FROM owners ORDER BY name').fetchall()),
        'teams':           rows_to_list(db.execute('SELECT * FROM teams ORDER BY name').fetchall()),
        'action_types':    rows_to_list(db.execute('SELECT * FROM action_types').fetchall()),
        'risk_categories': rows_to_list(db.execute('SELECT * FROM risk_categories').fetchall()),
        'iterations':      rows_to_list(db.execute('SELECT * FROM iterations ORDER BY id').fetchall()),
    })


# ── DELIVERABLES ─────────────────────────────────────────────────────────────
@app.route('/api/deliverables', methods=['GET'])
def get_deliverables():
    db = get_db()
    rows = db.execute('''
        SELECT d.id, d.title, e.code AS env, s.code AS status,
               d.target_date, o.name AS owner, d.ado_reference,
               d.notes, d.is_key_dependency, d.color_code,
               d.environment_id, d.status_id, d.owner_id
        FROM deliverables d
        JOIN environments e ON d.environment_id = e.id
        JOIN statuses     s ON d.status_id = s.id
        LEFT JOIN owners  o ON d.owner_id = o.id
        ORDER BY d.id
    ''').fetchall()
    return jsonify(rows_to_list(rows))

@app.route('/api/deliverables', methods=['POST'])
def create_deliverable():
    db  = get_db()
    p   = request.get_json()
    env_id    = _lookup_id(db, 'environments', 'code', p.get('env', 'QA'))
    status_id = _lookup_id(db, 'statuses',     'code', p.get('status', 'plan'))
    owner_id  = _owner_id(db, p.get('owner'))
    cur = db.execute(
        '''INSERT INTO deliverables
           (title, environment_id, status_id, target_date, owner_id,
            ado_reference, notes, is_key_dependency, color_code)
           VALUES (?,?,?,?,?,?,?,?,?)''',
        (p['title'], env_id, status_id, p.get('target_date',''),
         owner_id, p.get('ado_reference',''), p.get('notes',''),
         1 if p.get('is_key_dependency') else 0, p.get('color_code',''))
    )
    db.commit()
    return jsonify({'id': cur.lastrowid}), 201

@app.route('/api/deliverables/<int:did>', methods=['PUT'])
def update_deliverable(did):
    db = get_db()
    p  = request.get_json()
    env_id    = _lookup_id(db, 'environments', 'code', p.get('env', 'QA'))
    status_id = _lookup_id(db, 'statuses',     'code', p.get('status', 'plan'))
    owner_id  = _owner_id(db, p.get('owner'))
    db.execute(
        '''UPDATE deliverables SET
           title=?, environment_id=?, status_id=?, target_date=?,
           owner_id=?, ado_reference=?, notes=?, is_key_dependency=?, color_code=?
           WHERE id=?''',
        (p['title'], env_id, status_id, p.get('target_date',''),
         owner_id, p.get('ado_reference',''), p.get('notes',''),
         1 if p.get('is_key_dependency') else 0, p.get('color_code',''), did)
    )
    db.commit()
    return jsonify({'ok': True})

@app.route('/api/deliverables/<int:did>', methods=['DELETE'])
def delete_deliverable(did):
    db = get_db()
    db.execute('DELETE FROM gantt_bars WHERE deliverable_id=?', (did,))
    db.execute('DELETE FROM deliverables WHERE id=?', (did,))
    db.commit()
    return jsonify({'ok': True})


# ── PROJECT MILESTONES ───────────────────────────────────────────────────────
@app.route('/api/milestones', methods=['GET'])
def get_milestones():
    db   = get_db()
    rows = db.execute('''
        SELECT pm.id, pm.section, pm.name, pm.health, pm.status,
               pm.sharepoint_link, pm.iteration_id,
               t.name AS team, o.name AS owner,
               pm.team_id, pm.owner_id
        FROM project_milestones pm
        LEFT JOIN teams  t ON pm.team_id  = t.id
        LEFT JOIN owners o ON pm.owner_id = o.id
        ORDER BY pm.id
    ''').fetchall()
    result = []
    for r in rows:
        m = dict(r)
        m['current_state']    = rows_to_list(db.execute('SELECT * FROM milestone_current_state    WHERE milestone_id=? ORDER BY item_order', (m['id'],)).fetchall())
        m['risks']            = rows_to_list(db.execute('SELECT * FROM milestone_risks            WHERE milestone_id=? ORDER BY item_order', (m['id'],)).fetchall())
        m['next_steps']       = rows_to_list(db.execute('SELECT * FROM milestone_next_steps       WHERE milestone_id=? ORDER BY item_order', (m['id'],)).fetchall())
        m['business_impact']  = rows_to_list(db.execute('SELECT * FROM milestone_business_impact  WHERE milestone_id=? ORDER BY item_order', (m['id'],)).fetchall())
        result.append(m)
    return jsonify(result)

@app.route('/api/milestones', methods=['POST'])
def create_milestone():
    db = get_db()
    p  = request.get_json()
    team_id  = _lookup_id(db, 'teams', 'name', p.get('team')) if p.get('team') else None
    owner_id = _owner_id(db, p.get('owner'))
    cur = db.execute(
        '''INSERT INTO project_milestones
           (iteration_id, section, name, team_id, owner_id, health, status, sharepoint_link)
           VALUES (?,?,?,?,?,?,?,?)''',
        (p.get('iteration_id', 1), p.get('section',''), p['name'],
         team_id, owner_id, p.get('health','Green'),
         p.get('status','In Progress'), p.get('sharepoint_link',''))
    )
    mid = cur.lastrowid
    _save_milestone_children(db, mid, p)
    db.commit()
    return jsonify({'id': mid}), 201

@app.route('/api/milestones/<int:mid>', methods=['PUT'])
def update_milestone(mid):
    db = get_db()
    p  = request.get_json()
    team_id  = _lookup_id(db, 'teams', 'name', p.get('team')) if p.get('team') else None
    owner_id = _owner_id(db, p.get('owner'))
    db.execute(
        '''UPDATE project_milestones SET
           section=?, name=?, team_id=?, owner_id=?, health=?, status=?, sharepoint_link=?
           WHERE id=?''',
        (p.get('section',''), p['name'], team_id, owner_id,
         p.get('health','Green'), p.get('status','In Progress'),
         p.get('sharepoint_link',''), mid)
    )
    for tbl in ['milestone_current_state','milestone_risks','milestone_next_steps','milestone_business_impact']:
        db.execute(f'DELETE FROM {tbl} WHERE milestone_id=?', (mid,))
    _save_milestone_children(db, mid, p)
    db.commit()
    return jsonify({'ok': True})

@app.route('/api/milestones/<int:mid>', methods=['DELETE'])
def delete_milestone(mid):
    db = get_db()
    for tbl in ['milestone_current_state','milestone_risks','milestone_next_steps','milestone_business_impact']:
        db.execute(f'DELETE FROM {tbl} WHERE milestone_id=?', (mid,))
    db.execute('DELETE FROM project_milestones WHERE id=?', (mid,))
    db.commit()
    return jsonify({'ok': True})

def _save_milestone_children(db, mid, p):
    for i, txt in enumerate((p.get('current_state') or '').strip().splitlines()):
        if txt.strip():
            db.execute('INSERT INTO milestone_current_state (milestone_id,item_order,description) VALUES (?,?,?)', (mid, i, txt.strip()))
    for i, txt in enumerate((p.get('risks') or '').strip().splitlines()):
        if txt.strip():
            db.execute('INSERT INTO milestone_risks (milestone_id,item_order,description) VALUES (?,?,?)', (mid, i, txt.strip()))
    for i, txt in enumerate((p.get('next_steps') or '').strip().splitlines()):
        if txt.strip():
            db.execute('INSERT INTO milestone_next_steps (milestone_id,item_order,description) VALUES (?,?,?)', (mid, i, txt.strip()))
    for i, txt in enumerate((p.get('business_impact') or '').strip().splitlines()):
        if txt.strip():
            db.execute('INSERT INTO milestone_business_impact (milestone_id,item_order,description) VALUES (?,?,?)', (mid, i, txt.strip()))


# ── RISKS ─────────────────────────────────────────────────────────────────────
@app.route('/api/risks', methods=['GET'])
def get_risks():
    db = get_db()
    rows = db.execute('''
        SELECT r.id, r.risk_ref, r.title, rc.name AS category,
               r.severity, r.status, r.ado_reference,
               r.description, r.blockers, r.comments,
               r.created_date, r.risk_category_id
        FROM risks r
        JOIN risk_categories rc ON r.risk_category_id = rc.id
        ORDER BY r.id
    ''').fetchall()
    return jsonify(rows_to_list(rows))

@app.route('/api/risks', methods=['POST'])
def create_risk():
    db = get_db()
    p  = request.get_json()
    cat_id = _lookup_id(db, 'risk_categories', 'name', p.get('category','Timeline'))
    cur = db.execute(
        '''INSERT INTO risks
           (risk_ref, title, risk_category_id, severity, status,
            ado_reference, description, blockers, comments, created_date)
           VALUES (?,?,?,?,?,?,?,?,?,?)''',
        (p['risk_ref'], p['title'], cat_id, p.get('severity','High'),
         p.get('status','Open'), p.get('ado_reference',''),
         p.get('description',''), p.get('blockers',''),
         p.get('comments',''), datetime.today().strftime('%Y-%m-%d'))
    )
    db.commit()
    return jsonify({'id': cur.lastrowid}), 201

@app.route('/api/risks/<int:rid>', methods=['PUT'])
def update_risk(rid):
    db = get_db()
    p  = request.get_json()
    cat_id = _lookup_id(db, 'risk_categories', 'name', p.get('category','Timeline'))
    db.execute(
        '''UPDATE risks SET risk_ref=?, title=?, risk_category_id=?, severity=?,
           status=?, ado_reference=?, description=?, blockers=?, comments=? WHERE id=?''',
        (p['risk_ref'], p['title'], cat_id, p.get('severity','High'),
         p.get('status','Open'), p.get('ado_reference',''),
         p.get('description',''), p.get('blockers',''), p.get('comments',''), rid)
    )
    db.commit()
    return jsonify({'ok': True})

@app.route('/api/risks/<int:rid>', methods=['DELETE'])
def delete_risk(rid):
    db = get_db()
    db.execute('DELETE FROM risks WHERE id=?', (rid,))
    db.commit()
    return jsonify({'ok': True})


# ── ACTIONS ──────────────────────────────────────────────────────────────────
@app.route('/api/actions', methods=['GET'])
def get_actions():
    db = get_db()
    rows = db.execute('''
        SELECT a.id, at.name AS action_type, a.title, a.description,
               a.due_date, a.completed, a.deliverable_id, a.action_type_id
        FROM actions a
        JOIN action_types at ON a.action_type_id = at.id
        ORDER BY a.id
    ''').fetchall()
    return jsonify(rows_to_list(rows))

@app.route('/api/actions', methods=['POST'])
def create_action():
    db = get_db()
    p  = request.get_json()
    type_id = _lookup_id(db, 'action_types', 'name', p.get('action_type','Immediate'))
    cur = db.execute(
        'INSERT INTO actions (action_type_id, title, description, due_date, completed, deliverable_id) VALUES (?,?,?,?,?,?)',
        (type_id, p['title'], p.get('description',''), p.get('due_date',''),
         1 if p.get('completed') else 0, p.get('deliverable_id'))
    )
    db.commit()
    return jsonify({'id': cur.lastrowid}), 201

@app.route('/api/actions/<int:aid>', methods=['PUT'])
def update_action(aid):
    db = get_db()
    p  = request.get_json()
    type_id = _lookup_id(db, 'action_types', 'name', p.get('action_type','Immediate'))
    db.execute(
        'UPDATE actions SET action_type_id=?, title=?, description=?, due_date=?, completed=? WHERE id=?',
        (type_id, p['title'], p.get('description',''), p.get('due_date',''),
         1 if p.get('completed') else 0, aid)
    )
    db.commit()
    return jsonify({'ok': True})

@app.route('/api/actions/<int:aid>', methods=['DELETE'])
def delete_action(aid):
    db = get_db()
    db.execute('DELETE FROM actions WHERE id=?', (aid,))
    db.commit()
    return jsonify({'ok': True})


# ── OPEN QUESTIONS ───────────────────────────────────────────────────────────
@app.route('/api/questions', methods=['GET'])
def get_questions():
    db = get_db()
    rows = db.execute('''
        SELECT q.id, q.question, q.raised_date, q.resolved, o.name AS owner, q.owner_id
        FROM open_questions q
        LEFT JOIN owners o ON q.owner_id = o.id
        ORDER BY q.id
    ''').fetchall()
    return jsonify(rows_to_list(rows))

@app.route('/api/questions', methods=['POST'])
def create_question():
    db = get_db()
    p  = request.get_json()
    owner_id = _owner_id(db, p.get('owner'))
    cur = db.execute(
        'INSERT INTO open_questions (question, raised_date, owner_id, resolved) VALUES (?,?,?,?)',
        (p['question'], p.get('raised_date',''), owner_id, 1 if p.get('resolved') else 0)
    )
    db.commit()
    return jsonify({'id': cur.lastrowid}), 201

@app.route('/api/questions/<int:qid>', methods=['PUT'])
def update_question(qid):
    db = get_db()
    p  = request.get_json()
    owner_id = _owner_id(db, p.get('owner'))
    db.execute(
        'UPDATE open_questions SET question=?, raised_date=?, owner_id=?, resolved=? WHERE id=?',
        (p['question'], p.get('raised_date',''), owner_id, 1 if p.get('resolved') else 0, qid)
    )
    db.commit()
    return jsonify({'ok': True})

@app.route('/api/questions/<int:qid>', methods=['DELETE'])
def delete_question(qid):
    db = get_db()
    db.execute('DELETE FROM open_questions WHERE id=?', (qid,))
    db.commit()
    return jsonify({'ok': True})


# ── MODEL VERSIONS ───────────────────────────────────────────────────────────
@app.route('/api/models', methods=['GET'])
def get_models():
    db = get_db()
    rows = db.execute('SELECT * FROM model_versions ORDER BY id').fetchall()
    result = []
    for r in rows:
        m = dict(r)
        m['steps'] = rows_to_list(db.execute(
            'SELECT * FROM model_version_steps WHERE model_version_id=? ORDER BY step_order', (m['id'],)).fetchall())
        result.append(m)
    return jsonify(result)

@app.route('/api/models', methods=['POST'])
def create_model():
    db = get_db()
    p  = request.get_json()
    cur = db.execute(
        'INSERT INTO model_versions (version, status, planned_date, date_range, notes) VALUES (?,?,?,?,?)',
        (p['version'], p.get('status','Planned'), p.get('planned_date',''), p.get('date_range',''), p.get('notes',''))
    )
    mid = cur.lastrowid
    _save_model_steps(db, mid, p.get('steps', []))
    db.commit()
    return jsonify({'id': mid}), 201

@app.route('/api/models/<int:mid>', methods=['PUT'])
def update_model(mid):
    db = get_db()
    p  = request.get_json()
    db.execute(
        'UPDATE model_versions SET version=?, status=?, planned_date=?, date_range=?, notes=? WHERE id=?',
        (p['version'], p.get('status','Planned'), p.get('planned_date',''), p.get('date_range',''), p.get('notes',''), mid)
    )
    db.execute('DELETE FROM model_version_steps WHERE model_version_id=?', (mid,))
    _save_model_steps(db, mid, p.get('steps', []))
    db.commit()
    return jsonify({'ok': True})

@app.route('/api/models/<int:mid>', methods=['DELETE'])
def delete_model(mid):
    db = get_db()
    db.execute('DELETE FROM model_version_steps WHERE model_version_id=?', (mid,))
    db.execute('DELETE FROM model_versions WHERE id=?', (mid,))
    db.commit()
    return jsonify({'ok': True})

def _save_model_steps(db, mid, steps):
    for i, step in enumerate(steps):
        desc = step.get('step_description', step) if isinstance(step, dict) else step
        if str(desc).strip():
            db.execute('INSERT INTO model_version_steps (model_version_id, step_order, step_description) VALUES (?,?,?)',
                       (mid, i + 1, str(desc).strip()))


# ── HELPERS ──────────────────────────────────────────────────────────────────
def _lookup_id(db, table, col, value):
    if not value:
        return 1
    row = db.execute(f'SELECT id FROM {table} WHERE {col}=?', (value,)).fetchone()
    return row['id'] if row else 1

def _owner_id(db, name):
    if not name or name.strip() in ('—', '-', ''):
        return None
    row = db.execute('SELECT id FROM owners WHERE name=?', (name,)).fetchone()
    if row:
        return row['id']
    cur = db.execute('INSERT INTO owners (name) VALUES (?)', (name,))
    return cur.lastrowid


# ── ENTRYPOINT ───────────────────────────────────────────────────────────────
if __name__ == '__main__':
    if not os.path.exists(DB_PATH):
        print(f"\n⚠️  Database not found: {DB_PATH}")
        print("   Place program_delivery_dashboard_2.db next to server.py\n")
    else:
        print(f"\n✅ Database: {DB_PATH}")
    print("🚀 Dashboard : http://localhost:5000/")
    print("   Data Form : http://localhost:5000/form\n")
    # 0.0.0.0 required for Codespaces port forwarding
    app.run(host='0.0.0.0', port=5000, debug=True)
