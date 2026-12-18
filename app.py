import csv
import io
import json
import os
import re
import secrets
import sqlite3
import time
import uuid
import zipfile
from datetime import date, datetime, timedelta, timezone
from functools import wraps
from pathlib import Path
from urllib.parse import urlencode

import qrcode
from flask import (
    Flask,
    Response,
    abort,
    flash,
    g,
    jsonify,
    redirect,
    render_template,
    request,
    send_file,
    session,
    url_for,
)
from werkzeug.security import check_password_hash, generate_password_hash

DATA = Path(os.environ.get('DATA_DIR', 'data'))
DATA.mkdir(parents=True, exist_ok=True)
DOMAIN = os.environ.get('DOMAIN', 'localhost')
if not re.fullmatch(r'[a-zA-Z0-9.-]+(?::[0-9]+)?', DOMAIN):
    raise ValueError('DOMAIN 必須是網域名稱，不含協定或路徑')
LOCAL = DOMAIN.split(':')[0] in ('localhost', '127.0.0.1')
BASE = ('http://' if LOCAL else 'https://') + DOMAIN
HKT = timezone(timedelta(hours=8))

WISH_STAMPS = ('百年好合', '永結同心', '白頭到老', '新婚快樂', '甜甜蜜蜜', '早生貴子')
RSVP_STATUSES = ('pending', 'attending', 'declined')
RSVP_LABELS = {'pending': '未回覆', 'attending': '出席', 'declined': '未能出席'}
DIETARY_OPTIONS = ('無特別', '全素', '蛋奶素', '不吃牛', '不吃海鮮', '不吃豬', '無麩質', '清真')
LOTTERY_STATUSES = ('waiting', 'open', 'closed')
LOTTERY_STATUS_LABELS = {'waiting': '未開始', 'open': '登記中', 'closed': '已截止'}
LOTTERY_POOLS = ('entries', 'checked_in', 'all')


def now_hkt():
    return datetime.now(HKT).strftime('%Y-%m-%d %H:%M:%S')


def persisted_secret(name):
    path = DATA / name
    try:
        with path.open('x') as file:
            file.write(secrets.token_urlsafe(32))
        path.chmod(0o600)
    except FileExistsError:
        pass
    return path.read_text().strip()


app = Flask(__name__)
app.config.update(
    SECRET_KEY=persisted_secret('session.key'),
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SECURE=not LOCAL,
    SESSION_COOKIE_SAMESITE='Lax',
    PERMANENT_SESSION_LIFETIME=timedelta(hours=8),
    MAX_CONTENT_LENGTH=2 * 1024 * 1024,
)

BRANDING_DEFAULTS = {
    'brand_name': 'Gather',
    'brand_tagline': '婚宴電子請帖',
    'site_title': 'Gather · 婚禮請帖',
    'admin_label': '婚禮後台',
}

DEFAULTS = {
    **BRANDING_DEFAULTS,
    'couple': 'Jamie & Alex',
    'couple_zh': '',
    'date': '2027-05-22',
    'time_start': '17:00',
    'time_end': '22:30',
    'lunar_date': '',
    'venue': '婚宴場地',
    'banquet_hall': '',
    'address': '請於後台填寫地址',
    'dress_code': 'Semi-Formal / 簡約禮服（歡迎加少少紅、金色點綴）',
    'transport': '',
    'contact': '',
    'message': '我們結婚了！多謝你一直以來的陪伴和照顧，誠意邀請你當日來飲杯喜酒，見證我們這個大日子。',
    'vow_lines': '謹訂於此吉日\n結為夫婦\n敬備喜酌\n恭候光臨',
    'schedule': [
        {'time': '17:00', 'title': '恭候 · 迎賓酒會及簽到'},
        {'time': '17:45', 'title': '證婚儀式'},
        {'time': '18:15', 'title': '親友大合照'},
        {'time': '19:30', 'title': '入席 · 晚宴開始'},
    ],
    'story': [
        {'year': '2021', 'title': '初次見面', 'text': '由一餐普通晚飯開始，慢慢傾到無所不談，成為彼此最熟悉的人。'},
        {'year': '2024', 'title': '一起生活', 'text': '一齊放假行街、去旅行，平平淡淡過好每一日。'},
        {'year': '2027', 'title': '我們結婚了', 'text': '好開心可以同屋企人和一班好朋友，一齊慶祝這個新開始。'},
    ],
    'mode': 'wedding',
    'custom_path': '/games/lottery',
    'lottery_message': '大抽獎就快開始，記得登記攞號碼，留意司儀在台上的公佈！',
    'lottery_status': 'waiting',
    'lottery_allow_repeat': False,
    'rsvp_enabled': True,
    'wishes_auto_approve': True,
}


def init_db():
    with sqlite3.connect(DATA / 'wedding.db', timeout=15) as conn:
        conn.executescript('''
        PRAGMA journal_mode=WAL;
        PRAGMA foreign_keys=ON;
        CREATE TABLE IF NOT EXISTS settings (
            id INTEGER PRIMARY KEY CHECK(id=1),
            value TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS admins (
            id INTEGER PRIMARY KEY CHECK(id=1),
            username TEXT NOT NULL,
            password TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS guests (
            id TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            table_name TEXT NOT NULL DEFAULT '',
            note TEXT NOT NULL DEFAULT ''
        );
        CREATE TABLE IF NOT EXISTS groups (
            id INTEGER PRIMARY KEY,
            name TEXT NOT NULL,
            time TEXT NOT NULL DEFAULT '',
            location TEXT NOT NULL DEFAULT '',
            position INTEGER NOT NULL DEFAULT 0
        );
        CREATE TABLE IF NOT EXISTS memberships (
            guest_id TEXT REFERENCES guests(id) ON DELETE CASCADE,
            group_id INTEGER REFERENCES groups(id) ON DELETE CASCADE,
            PRIMARY KEY(guest_id, group_id)
        );
        CREATE TABLE IF NOT EXISTS attempts (
            ip TEXT PRIMARY KEY,
            count INTEGER NOT NULL,
            started REAL NOT NULL
        );
        CREATE TABLE IF NOT EXISTS wishes (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            guest_id TEXT REFERENCES guests(id) ON DELETE SET NULL,
            author_name TEXT NOT NULL,
            stamp TEXT NOT NULL DEFAULT '百年好合',
            message TEXT NOT NULL,
            approved INTEGER NOT NULL DEFAULT 1,
            created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS lottery_prizes (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT NOT NULL,
            description TEXT NOT NULL DEFAULT '',
            quantity INTEGER NOT NULL DEFAULT 1,
            position INTEGER NOT NULL DEFAULT 0
        );
        CREATE TABLE IF NOT EXISTS lottery_entries (
            guest_id TEXT PRIMARY KEY REFERENCES guests(id) ON DELETE CASCADE,
            lucky_number INTEGER NOT NULL UNIQUE,
            entered_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS lottery_winners (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            prize_id INTEGER NOT NULL REFERENCES lottery_prizes(id) ON DELETE CASCADE,
            guest_id TEXT NOT NULL REFERENCES guests(id) ON DELETE CASCADE,
            lucky_number INTEGER NOT NULL DEFAULT 0,
            drawn_at TEXT NOT NULL,
            claimed INTEGER NOT NULL DEFAULT 0,
            UNIQUE(prize_id, guest_id)
        );
        ''')
        existing_cols = {row[1] for row in conn.execute('PRAGMA table_info(guests)')}
        migrations = [
            ('rsvp_status', "TEXT NOT NULL DEFAULT 'pending'"),
            ('party_size', 'INTEGER NOT NULL DEFAULT 1'),
            ('dietary', "TEXT NOT NULL DEFAULT ''"),
            ('rsvp_note', "TEXT NOT NULL DEFAULT ''"),
            ('rsvp_updated_at', "TEXT NOT NULL DEFAULT ''"),
            ('checked_in', 'INTEGER NOT NULL DEFAULT 0'),
            ('checked_in_at', "TEXT NOT NULL DEFAULT ''"),
        ]
        for col, definition in migrations:
            if col not in existing_cols:
                conn.execute(f'ALTER TABLE guests ADD COLUMN {col} {definition}')
        conn.execute('INSERT OR IGNORE INTO settings VALUES (1,?)', (json.dumps(DEFAULTS, ensure_ascii=False),))
        if not conn.execute('SELECT 1 FROM admins').fetchone():
            persisted_secret('setup.token')


init_db()


def db():
    if 'db' not in g:
        g.db = sqlite3.connect(DATA / 'wedding.db', timeout=15)
        g.db.row_factory = sqlite3.Row
        g.db.execute('PRAGMA foreign_keys=ON')
    return g.db


@app.teardown_appcontext
def close_db(error):
    if 'db' in g:
        g.db.close()


def settings():
    return {**DEFAULTS, **json.loads(db().execute('SELECT value FROM settings WHERE id=1').fetchone()[0])}


def save_settings_dict(data):
    db().execute('UPDATE settings SET value=? WHERE id=1', (json.dumps(data, ensure_ascii=False),))
    db().commit()


def format_date_zh(iso_str):
    try:
        d = date.fromisoformat(iso_str)
    except (ValueError, TypeError):
        return iso_str or ''
    weekdays = ('星期一', '星期二', '星期三', '星期四', '星期五', '星期六', '星期日')
    return f'{d.year} 年 {d.month} 月 {d.day} 日 · {weekdays[d.weekday()]}'


@app.context_processor
def site_context():
    return {
        'site': settings(),
        'wish_stamps': WISH_STAMPS,
        'rsvp_labels': RSVP_LABELS,
        'dietary_options': DIETARY_OPTIONS,
        'lottery_status_labels': LOTTERY_STATUS_LABELS,
        'format_date_zh': format_date_zh,
    }


def branding_fields():
    return {key: field(key, 120, True) for key in BRANDING_DEFAULTS}


def csrf():
    if 'csrf' not in session:
        session['csrf'] = secrets.token_urlsafe(32)
    return session['csrf']


app.jinja_env.globals.update(csrf=csrf)


def wants_json():
    return (
        request.is_json
        or request.headers.get('X-Requested-With') == 'XMLHttpRequest'
        or request.accept_mimetypes.best == 'application/json'
    )


def json_or_redirect(payload, endpoint, status=200, **values):
    if wants_json():
        return jsonify(payload), status
    return redirect(url_for(endpoint, **values))


@app.before_request
def protect():
    if request.method == 'POST':
        expected = session.get('csrf', '')
        provided = request.form.get('csrf') or request.headers.get('X-CSRF-Token', '')
        if not expected or not secrets.compare_digest(expected.encode(), provided.encode()):
            if wants_json():
                return jsonify({'ok': False, 'error': '頁面已過期，請重新載入後再試。'}), 400
            abort(400, '頁面已過期，請重新載入後再試。')


@app.after_request
def headers(response):
    response.headers['Cache-Control'] = 'no-store'
    response.headers['X-Content-Type-Options'] = 'nosniff'
    response.headers['Referrer-Policy'] = 'no-referrer'
    response.headers['Content-Security-Policy'] = (
        "default-src 'self'; style-src 'self'; script-src 'self'; "
        "img-src 'self' data:; base-uri 'self'; frame-ancestors 'none'; form-action 'self'"
    )
    return response


def admin_required(fn):
    @wraps(fn)
    def wrapped(*args, **kwargs):
        if not session.get('admin'):
            if wants_json():
                return jsonify({'ok': False, 'error': '請先登入管理員帳號。'}), 401
            return redirect(url_for('login'))
        return fn(*args, **kwargs)
    return wrapped


def field(name, limit=200, required=False, source=None):
    data = source if source is not None else request.form
    value = str(data.get(name, '')).strip()
    if len(value) > limit or (required and not value):
        abort(400, '欄位過長或缺少必填資料：' + name)
    return value


def payload_source():
    if request.is_json:
        body = request.get_json(silent=True)
        if not isinstance(body, dict):
            abort(400, '請求格式不正確。')
        return body
    return request.form


def client_ip():
    # The origin is loopback-only. Cloudflare Tunnel supplies CF-Connecting-IP;
    # direct local requests fall back to the peer, never arbitrary X-Forwarded-For.
    return request.headers.get('CF-Connecting-IP') or request.remote_addr or 'unknown'


def throttle(bucket='', limit=15, window=900):
    ip = client_ip()
    key = f'{bucket}:{ip}' if bucket else ip
    now = time.time()
    db().execute('DELETE FROM attempts WHERE started < ?', (now - window,))
    db().execute(
        'INSERT INTO attempts VALUES (?,1,?) ON CONFLICT(ip) DO UPDATE SET count=count+1',
        (key, now),
    )
    db().commit()
    if db().execute('SELECT count FROM attempts WHERE ip=?', (key,)).fetchone()[0] > limit:
        if wants_json():
            abort(429, '操作次數過多，請稍後再試。')
        abort(429, '嘗試次數過多，請於 15 分鐘後重試。')


def csv_safe(value):
    text = '' if value is None else str(value)
    return "'" + text if text.startswith(('=', '+', '-', '@', '\t', '\r')) else text


def ics_escape(value):
    return (
        str(value or '')
        .replace('\\', '\\\\')
        .replace(';', '\\;')
        .replace(',', '\\,')
        .replace('\r\n', '\\n')
        .replace('\n', '\\n')
    )


def generate_lucky_number():
    used = {row[0] for row in db().execute('SELECT lucky_number FROM lottery_entries')}
    # Auspicious digits (avoiding 4) for Hong Kong wedding luck; fallback to full range if crowded.
    auspicious = '012356789'
    for _ in range(300):
        first = secrets.choice('12356789')
        num = int(first + ''.join(secrets.choice(auspicious) for _ in range(3)))
        if num not in used:
            return num
    for candidate in range(1000, 100000):
        if candidate not in used:
            return candidate
    abort(409, '抽獎號碼已滿。')


def get_guest(guest_id):
    guest = db().execute('SELECT * FROM guests WHERE id=?', (guest_id,)).fetchone()
    if not guest:
        abort(404, '找不到這張請帖，請向新人再確認連結。')
    return guest


def qr_bytes(guest_id):
    output = io.BytesIO()
    qrcode.make(BASE + '/' + guest_id).save(output, format='PNG')
    output.seek(0)
    return output


def lottery_prizes_with_counts():
    return db().execute('''
        SELECT p.*,
               COALESCE(w.won_count, 0) AS won_count
        FROM lottery_prizes p
        LEFT JOIN (
            SELECT prize_id, COUNT(*) AS won_count
            FROM lottery_winners
            GROUP BY prize_id
        ) w ON w.prize_id = p.id
        ORDER BY p.position, p.id
    ''').fetchall()


def lottery_winners_rows():
    return db().execute('''
        SELECT w.*, p.title AS prize_title, p.position AS prize_position,
               g.name AS guest_name, g.table_name AS table_name
        FROM lottery_winners w
        JOIN lottery_prizes p ON p.id = w.prize_id
        JOIN guests g ON g.id = w.guest_id
        ORDER BY w.id DESC
    ''').fetchall()


def lottery_candidates(prize_id, pool, allow_repeat):
    if pool == 'entries':
        base_sql = '''
            SELECT g.id, g.name, g.table_name, e.lucky_number
            FROM lottery_entries e
            JOIN guests g ON g.id = e.guest_id
        '''
    elif pool == 'checked_in':
        base_sql = '''
            SELECT g.id, g.name, g.table_name, COALESCE(e.lucky_number, 0) AS lucky_number
            FROM guests g
            LEFT JOIN lottery_entries e ON e.guest_id = g.id
            WHERE g.checked_in = 1
        '''
    else:
        base_sql = '''
            SELECT g.id, g.name, g.table_name, COALESCE(e.lucky_number, 0) AS lucky_number
            FROM guests g
            LEFT JOIN lottery_entries e ON e.guest_id = g.id
        '''
    rows = db().execute(base_sql).fetchall()
    same_prize = {r[0] for r in db().execute('SELECT guest_id FROM lottery_winners WHERE prize_id=?', (prize_id,))}
    if allow_repeat:
        excluded = same_prize
    else:
        excluded = {r[0] for r in db().execute('SELECT guest_id FROM lottery_winners')} | same_prize
    return [r for r in rows if r['id'] not in excluded]


# ---------------------------------------------------------------------------
# Admin authentication
# ---------------------------------------------------------------------------

@app.route('/admin/setup', methods=['GET', 'POST'])
def setup():
    if db().execute('SELECT 1 FROM admins').fetchone():
        return redirect(url_for('login'))
    if request.method == 'POST':
        throttle()
        token = field('token', 100, True)
        password = field('password', 200, True)
        if not secrets.compare_digest(token.encode(), persisted_secret('setup.token').encode()):
            flash('設定碼不正確。', 'error')
        elif len(password) < 12:
            flash('密碼至少需要 12 個字元。', 'error')
        else:
            updated_settings = {**settings(), **branding_fields()}
            try:
                db().execute(
                    'INSERT INTO admins VALUES (1,?,?)',
                    (field('username', 80, True), generate_password_hash(password)),
                )
                db().execute('UPDATE settings SET value=? WHERE id=1', (json.dumps(updated_settings, ensure_ascii=False),))
                db().commit()
            except sqlite3.IntegrityError:
                abort(409)
            (DATA / 'setup.token').unlink(missing_ok=True)
            flash('管理員已建立，請登入。')
            return redirect(url_for('login'))
    return render_template('auth.html', setup=True)


@app.route('/admin/login', methods=['GET', 'POST'])
def login():
    if not db().execute('SELECT 1 FROM admins').fetchone():
        return redirect(url_for('setup'))
    if request.method == 'POST':
        throttle()
        admin_row = db().execute('SELECT * FROM admins WHERE id=1').fetchone()
        if field('username', 80) == admin_row['username'] and check_password_hash(admin_row['password'], field('password', 200)):
            session.clear()
            session['admin'] = True
            session.permanent = True
            return redirect(url_for('admin'))
        flash('帳號或密碼不正確。', 'error')
    return render_template('auth.html', setup=False)


@app.post('/admin/logout')
@admin_required
def logout():
    session.clear()
    return redirect(url_for('login'))


@app.post('/admin/password')
@admin_required
def change_password():
    current = field('current_password', 200, True)
    new_pw = field('new_password', 200, True)
    confirm = field('confirm_password', 200, True)
    admin_row = db().execute('SELECT * FROM admins WHERE id=1').fetchone()
    if not check_password_hash(admin_row['password'], current):
        flash('現時密碼不正確。', 'error')
    elif len(new_pw) < 12:
        flash('新密碼至少需要 12 個字元。', 'error')
    elif new_pw != confirm:
        flash('兩次輸入的新密碼不一致。', 'error')
    else:
        db().execute('UPDATE admins SET password=? WHERE id=1', (generate_password_hash(new_pw),))
        db().commit()
        flash('管理員密碼已更新。')
    return redirect(url_for('admin', _anchor='security'))


# ---------------------------------------------------------------------------
# Admin dashboard & management
# ---------------------------------------------------------------------------

@app.get('/admin')
@admin_required
def admin():
    s = settings()
    guests = db().execute('SELECT * FROM guests ORDER BY name').fetchall()
    groups = db().execute('SELECT * FROM groups ORDER BY position,id').fetchall()
    membership_rows = db().execute('SELECT * FROM memberships').fetchall()
    memberships = {(r['guest_id'], r['group_id']) for r in membership_rows}
    wishes = db().execute('SELECT * FROM wishes ORDER BY id DESC').fetchall()
    prizes = lottery_prizes_with_counts()
    entries = db().execute('''
        SELECT e.*, g.name AS guest_name, g.table_name
        FROM lottery_entries e
        JOIN guests g ON g.id = e.guest_id
        ORDER BY e.entered_at DESC
    ''').fetchall()
    winners = lottery_winners_rows()

    guest_by_id = {row['id']: row for row in guests}
    group_members = {group['id']: [] for group in groups}
    for row in membership_rows:
        if row['group_id'] in group_members and row['guest_id'] in guest_by_id:
            group_members[row['group_id']].append(guest_by_id[row['guest_id']])
    for gid in group_members:
        group_members[gid].sort(key=lambda r: r['name'])

    guest_groups = {row['id']: [] for row in guests}
    group_by_id = {group['id']: group for group in groups}
    for row in membership_rows:
        if row['guest_id'] in guest_groups and row['group_id'] in group_by_id:
            guest_groups[row['guest_id']].append(group_by_id[row['group_id']]['name'])

    tables = {}
    for row in guests:
        label = row['table_name'].strip() or '未安排枱號'
        bucket = tables.setdefault(label, {'name': label, 'guests': [], 'attending_guests': 0, 'headcount': 0, 'checked_in': 0})
        bucket['guests'].append(row)
        if row['rsvp_status'] == 'attending':
            bucket['attending_guests'] += 1
            bucket['headcount'] += max(1, int(row['party_size'] or 1))
        if row['checked_in']:
            bucket['checked_in'] += 1
    table_list = sorted(tables.values(), key=lambda t: (t['name'] == '未安排枱號', t['name']))

    attending_count = sum(1 for r in guests if r['rsvp_status'] == 'attending')
    attending_heads = sum(max(1, int(r['party_size'] or 1)) for r in guests if r['rsvp_status'] == 'attending')
    declined_count = sum(1 for r in guests if r['rsvp_status'] == 'declined')
    pending_count = sum(1 for r in guests if r['rsvp_status'] == 'pending')
    checked_in_count = sum(1 for r in guests if r['checked_in'])
    pending_wishes = sum(1 for w in wishes if not w['approved'])

    stats = {
        'guests': len(guests),
        'attending': attending_count,
        'attending_heads': attending_heads,
        'declined': declined_count,
        'pending': pending_count,
        'checked_in': checked_in_count,
        'groups': len(groups),
        'wishes': len(wishes),
        'pending_wishes': pending_wishes,
        'entries': len(entries),
        'winners': len(winners),
    }

    return render_template(
        'admin.html',
        s=s,
        guests=guests,
        groups=groups,
        memberships=memberships,
        group_members=group_members,
        guest_groups=guest_groups,
        table_list=table_list,
        wishes=wishes,
        prizes=prizes,
        entries=entries,
        winners=winners,
        stats=stats,
        base=BASE,
    )


@app.post('/admin/guests')
@admin_required
def save_guest():
    guest_id = field('id', 36) or str(uuid.uuid4())
    name = field('name', 80, True)
    table_name = field('table_name', 80)
    note = field('note', 500)
    existing = db().execute('SELECT * FROM guests WHERE id=?', (guest_id,)).fetchone()
    rsvp_status = field('rsvp_status', 20) if 'rsvp_status' in request.form else (existing['rsvp_status'] if existing else 'pending')
    if rsvp_status not in RSVP_STATUSES:
        abort(400, '出席狀態不正確。')
    party_raw = field('party_size', 4) if 'party_size' in request.form else str(existing['party_size'] if existing else 1)
    if not party_raw.isdigit() or not (1 <= int(party_raw) <= 20):
        abort(400, '出席人數必須介乎 1 至 20。')
    party_size = int(party_raw)
    dietary = field('dietary', 200) if 'dietary' in request.form else (existing['dietary'] if existing else '')

    db().execute(
        '''
        INSERT INTO guests (id, name, table_name, note, rsvp_status, party_size, dietary)
        VALUES (?,?,?,?,?,?,?)
        ON CONFLICT(id) DO UPDATE SET
            name=excluded.name,
            table_name=excluded.table_name,
            note=excluded.note,
            rsvp_status=excluded.rsvp_status,
            party_size=excluded.party_size,
            dietary=excluded.dietary
        ''',
        (guest_id, name, table_name, note, rsvp_status, party_size, dietary),
    )
    db().execute('DELETE FROM memberships WHERE guest_id=?', (guest_id,))
    for group_id in set(request.form.getlist('groups')):
        if not db().execute('SELECT 1 FROM groups WHERE id=?', (group_id,)).fetchone():
            abort(400, '影相組別不存在。')
        db().execute('INSERT INTO memberships VALUES (?,?)', (guest_id, group_id))
    db().commit()
    flash('已儲存賓客資料。')
    return redirect(url_for('admin', _anchor='guests'))


@app.post('/admin/guests/<guest_id>/delete')
@admin_required
def delete_guest(guest_id):
    db().execute('DELETE FROM guests WHERE id=?', (guest_id,))
    db().commit()
    flash('已刪除賓客，原有 QR code 會失效。')
    return redirect(url_for('admin', _anchor='guests'))


@app.post('/admin/guests/<guest_id>/checkin')
@admin_required
def toggle_checkin(guest_id):
    guest = get_guest(guest_id)
    new_val = 0 if guest['checked_in'] else 1
    stamp = now_hkt() if new_val else ''
    db().execute('UPDATE guests SET checked_in=?, checked_in_at=? WHERE id=?', (new_val, stamp, guest_id))
    db().commit()
    if wants_json():
        return jsonify({'ok': True, 'checked_in': bool(new_val), 'checked_in_at': stamp})
    flash(f'已更新 {guest["name"]} 的簽到狀態。')
    return redirect(url_for('admin', _anchor='guests'))


@app.get('/admin/guests/template.csv')
@admin_required
def guest_csv_template():
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(['姓名', '枱號', '備註', '影相組別'])
    writer.writerow(['陳大文', '1 號枱 · 主家席', '18:15 到主禮台前影相', '大學同學, 兄弟姊妹團'])
    writer.writerow(['李小美', '2 號枱 · 舊同學', '全素', '大學同學'])
    return Response(
        '\ufeff' + buf.getvalue(),
        mimetype='text/csv; charset=utf-8',
        headers={'Content-Disposition': 'attachment; filename=guests-template.csv'},
    )


@app.get('/admin/guests.csv')
@admin_required
def export_guests_csv():
    guests = db().execute('SELECT * FROM guests ORDER BY name').fetchall()
    groups = {r['id']: r['name'] for r in db().execute('SELECT id, name FROM groups')}
    membership_map = {}
    for r in db().execute('SELECT guest_id, group_id FROM memberships'):
        if r['group_id'] in groups:
            membership_map.setdefault(r['guest_id'], []).append(groups[r['group_id']])
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(['UUID', '姓名', '枱號', '回覆', '人數', '飲食要求', '賓客留言', '已簽到', '簽到時間', '影相組別', '備註', '請帖連結'])
    for row in guests:
        writer.writerow([
            row['id'],
            csv_safe(row['name']),
            csv_safe(row['table_name']),
            RSVP_LABELS.get(row['rsvp_status'], row['rsvp_status']),
            row['party_size'],
            csv_safe(row['dietary']),
            csv_safe(row['rsvp_note']),
            '是' if row['checked_in'] else '否',
            row['checked_in_at'],
            csv_safe(', '.join(sorted(membership_map.get(row['id'], [])))),
            csv_safe(row['note']),
            BASE + '/' + row['id'],
        ])
    return Response(
        '\ufeff' + buf.getvalue(),
        mimetype='text/csv; charset=utf-8',
        headers={'Content-Disposition': 'attachment; filename=wedding-guests.csv'},
    )


@app.post('/admin/guests/import')
@admin_required
def import_guests_csv():
    uploaded = request.files.get('file')
    if not uploaded or not uploaded.filename:
        flash('請選擇要匯入的 CSV 檔案。', 'error')
        return redirect(url_for('admin', _anchor='guests'))
    raw = uploaded.read()
    try:
        text = raw.decode('utf-8-sig')
    except UnicodeDecodeError:
        flash('CSV 檔案必須使用 UTF-8 編碼。', 'error')
        return redirect(url_for('admin', _anchor='guests'))
    reader = csv.DictReader(io.StringIO(text))
    if not reader.fieldnames or ('姓名' not in reader.fieldnames and 'name' not in reader.fieldnames):
        flash('CSV 必須包含「姓名」欄位，建議先下載範本。', 'error')
        return redirect(url_for('admin', _anchor='guests'))

    group_by_name = {r['name'].strip(): r['id'] for r in db().execute('SELECT id, name FROM groups')}
    created = 0
    skipped = 0
    for idx, row in enumerate(reader):
        if idx >= 1000:
            break
        name = (row.get('姓名') or row.get('name') or '').strip()
        if not name or len(name) > 80:
            skipped += 1
            continue
        table_name = (row.get('枱號') or row.get('桌號') or row.get('table') or row.get('table_name') or '').strip()[:80]
        note = (row.get('備註') or row.get('提醒') or row.get('note') or '').strip()[:500]
        guest_id = str(uuid.uuid4())
        db().execute(
            'INSERT INTO guests (id, name, table_name, note) VALUES (?,?,?,?)',
            (guest_id, name, table_name, note),
        )
        raw_groups = (row.get('影相組別') or row.get('拍照組別') or row.get('groups') or '').strip()
        if raw_groups:
            for gname in re.split(r'[,，、;；]+', raw_groups):
                gname = gname.strip()
                if not gname:
                    continue
                if gname not in group_by_name and len(gname) <= 80:
                    cur = db().execute(
                        'INSERT INTO groups (name, time, location, position) VALUES (?,?,?,?)',
                        (gname, '', '', len(group_by_name)),
                    )
                    group_by_name[gname] = cur.lastrowid
                if gname in group_by_name:
                    db().execute(
                        'INSERT OR IGNORE INTO memberships VALUES (?,?)',
                        (guest_id, group_by_name[gname]),
                    )
        created += 1
    db().commit()
    msg = f'成功匯入 {created} 位賓客。'
    if skipped:
        msg += f' 已略過 {skipped} 筆無效資料。'
    flash(msg)
    return redirect(url_for('admin', _anchor='guests'))


@app.post('/admin/groups')
@admin_required
def save_group():
    group_id = field('id', 20) or None
    position = field('position', 8) or '0'
    if not position.isdigit():
        abort(400, '排序必須是非負整數。')
    db().execute(
        '''
        INSERT INTO groups VALUES (?,?,?,?,?)
        ON CONFLICT(id) DO UPDATE SET
            name=excluded.name,
            time=excluded.time,
            location=excluded.location,
            position=excluded.position
        ''',
        (group_id, field('name', 80, True), field('time', 20), field('location', 200), int(position)),
    )
    db().commit()
    flash('已儲存影相組別。')
    return redirect(url_for('admin', _anchor='groups'))


@app.post('/admin/groups/<int:group_id>/delete')
@admin_required
def delete_group(group_id):
    db().execute('DELETE FROM groups WHERE id=?', (group_id,))
    db().commit()
    flash('已刪除影相組別。')
    return redirect(url_for('admin', _anchor='groups'))


@app.post('/admin/branding')
@admin_required
def save_branding():
    updated_settings = {**settings(), **branding_fields()}
    save_settings_dict(updated_settings)
    flash('已更新網站設定。')
    return redirect(url_for('admin', _anchor='branding'))


@app.post('/admin/settings')
@admin_required
def save_settings():
    s = settings()
    for key in ('couple', 'date', 'venue', 'address', 'message', 'lottery_message'):
        s[key] = field(key, 1000, True)
    try:
        date.fromisoformat(s['date'])
    except ValueError:
        abort(400, '日期格式不正確。')

    for key in ('time_start', 'time_end'):
        if key in request.form:
            val = field(key, 10)
            if val and not re.fullmatch(r'(?:[01]\d|2[0-3]):[0-5]\d', val):
                abort(400, '時間格式必須為 HH:MM。')
            s[key] = val

    for key, limit in (
        ('couple_zh', 200),
        ('lunar_date', 100),
        ('banquet_hall', 200),
        ('dress_code', 300),
        ('transport', 800),
        ('contact', 300),
        ('vow_lines', 600),
    ):
        if key in request.form:
            s[key] = field(key, limit)

    schedule = []
    for line in field('schedule', 5000, True).splitlines():
        if not line.strip():
            continue
        parts = line.strip().split('|', 1)
        if len(parts) != 2 or not re.fullmatch(r'(?:[01]\d|2[0-3]):[0-5]\d', parts[0].strip()) or not parts[1].strip():
            abort(400, '每行格式為：HH:MM | 項目名稱。')
        schedule.append({'time': parts[0].strip(), 'title': parts[1].strip()})
    if not schedule:
        abort(400, '請至少填寫一項當日流程。')
    s['schedule'] = sorted(schedule, key=lambda row: row['time'])

    if 'story' in request.form:
        story_raw = field('story', 5000)
        story = []
        for line in story_raw.splitlines():
            if not line.strip():
                continue
            parts = [p.strip() for p in line.split('|', 2)]
            if len(parts) < 2 or not parts[0] or not parts[1]:
                abort(400, '每行格式為：年份 | 標題 | 內容。')
            story.append({'year': parts[0], 'title': parts[1], 'text': parts[2] if len(parts) == 3 else ''})
        s['story'] = story

    if 'rsvp_enabled_present' in request.form:
        s['rsvp_enabled'] = request.form.get('rsvp_enabled') == 'on'

    save_settings_dict(s)
    flash('已更新婚禮資料。')
    return redirect(url_for('admin', _anchor='settings'))


@app.post('/admin/mode')
@admin_required
def save_mode():
    s = settings()
    mode = field('mode', 20, True)
    path = field('custom_path', 200) or '/games/lottery'
    if mode not in ('wedding', 'lottery', 'custom') or not re.fullmatch(r'/games/[a-zA-Z0-9/_-]+', path):
        abort(400, '擴充遊戲路徑必須以 /games/ 開頭，且不含查詢參數。')
    s.update(mode=mode, custom_path=path)
    save_settings_dict(s)
    flash('已更新掃碼模式，賓客重新掃描 QR code 就會生效。')
    return redirect(url_for('admin', _anchor='routing'))


# ---------------------------------------------------------------------------
# Admin: Wishes moderation & projection screen
# ---------------------------------------------------------------------------

@app.post('/admin/wishes/settings')
@admin_required
def save_wishes_settings():
    s = settings()
    s['wishes_auto_approve'] = request.form.get('wishes_auto_approve') == 'on'
    save_settings_dict(s)
    flash('祝福牆審核設定已更新。')
    return redirect(url_for('admin', _anchor='wishes'))


@app.post('/admin/wishes/<int:wish_id>/toggle')
@admin_required
def toggle_wish(wish_id):
    row = db().execute('SELECT approved FROM wishes WHERE id=?', (wish_id,)).fetchone()
    if not row:
        abort(404)
    new_val = 0 if row['approved'] else 1
    db().execute('UPDATE wishes SET approved=? WHERE id=?', (new_val, wish_id))
    db().commit()
    flash('祝福顯示狀態已更新。')
    return redirect(url_for('admin', _anchor='wishes'))


@app.post('/admin/wishes/<int:wish_id>/delete')
@admin_required
def delete_wish(wish_id):
    db().execute('DELETE FROM wishes WHERE id=?', (wish_id,))
    db().commit()
    flash('祝福留言已刪除。')
    return redirect(url_for('admin', _anchor='wishes'))


@app.get('/admin/wishes/screen')
@admin_required
def wishes_screen():
    wishes = db().execute(
        'SELECT id, author_name, stamp, message, created_at FROM wishes WHERE approved=1 ORDER BY id DESC LIMIT 60'
    ).fetchall()
    return render_template('wishes_screen.html', s=settings(), wishes=wishes)


@app.get('/admin/wishes/feed')
@admin_required
def wishes_feed():
    rows = db().execute(
        'SELECT id, author_name, stamp, message, created_at FROM wishes WHERE approved=1 ORDER BY id DESC LIMIT 60'
    ).fetchall()
    return jsonify({
        'wishes': [dict(r) for r in rows],
        'total': db().execute('SELECT COUNT(*) FROM wishes WHERE approved=1').fetchone()[0],
    })


# ---------------------------------------------------------------------------
# Admin: Lottery management & big screen
# ---------------------------------------------------------------------------

@app.post('/admin/lottery/settings')
@admin_required
def save_lottery_settings():
    s = settings()
    status = field('lottery_status', 20, True)
    if status not in LOTTERY_STATUSES:
        abort(400, '抽獎狀態不正確。')
    s['lottery_status'] = status
    if 'lottery_allow_repeat_present' in request.form:
        s['lottery_allow_repeat'] = request.form.get('lottery_allow_repeat') == 'on'
    save_settings_dict(s)
    flash('抽獎狀態設定已更新。')
    return redirect(url_for('admin', _anchor='lottery'))


@app.post('/admin/lottery/prizes')
@admin_required
def save_prize():
    prize_id = field('id', 20) or None
    title = field('title', 100, True)
    description = field('description', 300)
    qty_raw = field('quantity', 5) or '1'
    pos_raw = field('position', 6) or '0'
    if not qty_raw.isdigit() or not (1 <= int(qty_raw) <= 500):
        abort(400, '獎品名額必須介乎 1 至 500。')
    if not pos_raw.isdigit():
        abort(400, '排序必須是非負整數。')
    db().execute(
        '''
        INSERT INTO lottery_prizes (id, title, description, quantity, position)
        VALUES (?,?,?,?,?)
        ON CONFLICT(id) DO UPDATE SET
            title=excluded.title,
            description=excluded.description,
            quantity=excluded.quantity,
            position=excluded.position
        ''',
        (prize_id, title, description, int(qty_raw), int(pos_raw)),
    )
    db().commit()
    flash('獎品已儲存。')
    return redirect(url_for('admin', _anchor='lottery'))


@app.post('/admin/lottery/prizes/<int:prize_id>/delete')
@admin_required
def delete_prize(prize_id):
    db().execute('DELETE FROM lottery_prizes WHERE id=?', (prize_id,))
    db().commit()
    flash('獎品已刪除。')
    return redirect(url_for('admin', _anchor='lottery'))


@app.post('/admin/lottery/draw')
@admin_required
def draw_lottery():
    src = payload_source()
    prize_id_raw = field('prize_id', 20, True, source=src)
    if not prize_id_raw.isdigit():
        abort(400, '獎品編號不正確。')
    prize_id = int(prize_id_raw)
    pool = field('pool', 20, source=src) or 'entries'
    if pool not in LOTTERY_POOLS:
        abort(400, '抽獎池不正確。')
    prize = db().execute('SELECT * FROM lottery_prizes WHERE id=?', (prize_id,)).fetchone()
    if not prize:
        abort(404, '找不到這個獎品。')
    won_count = db().execute('SELECT COUNT(*) FROM lottery_winners WHERE prize_id=?', (prize_id,)).fetchone()[0]
    if won_count >= prize['quantity']:
        msg = f'「{prize["title"]}」名額已全部抽出。'
        if wants_json():
            return jsonify({'ok': False, 'error': msg}), 409
        flash(msg, 'error')
        return redirect(url_for('admin', _anchor='lottery'))

    s = settings()
    candidates = lottery_candidates(prize_id, pool, bool(s.get('lottery_allow_repeat')))
    if not candidates:
        msg = '現時名單中沒有符合資格的賓客。'
        if wants_json():
            return jsonify({'ok': False, 'error': msg}), 409
        flash(msg, 'error')
        return redirect(url_for('admin', _anchor='lottery'))

    chosen = secrets.choice(candidates)
    drawn_at = now_hkt()
    try:
        cur = db().execute(
            '''
            INSERT INTO lottery_winners (prize_id, guest_id, lucky_number, drawn_at, claimed)
            VALUES (?,?,?,?,0)
            ''',
            (prize_id, chosen['id'], int(chosen['lucky_number'] or 0), drawn_at),
        )
        db().commit()
    except sqlite3.IntegrityError:
        msg = '抽獎發生衝突，請再試一次。'
        if wants_json():
            return jsonify({'ok': False, 'error': msg}), 409
        flash(msg, 'error')
        return redirect(url_for('admin', _anchor='lottery'))

    winner_payload = {
        'id': cur.lastrowid,
        'prize_id': prize_id,
        'prize_title': prize['title'],
        'guest_name': chosen['name'],
        'table_name': chosen['table_name'],
        'lucky_number': int(chosen['lucky_number'] or 0),
        'drawn_at': drawn_at,
        'claimed': False,
    }
    if wants_json():
        return jsonify({'ok': True, 'winner': winner_payload, 'remaining': prize['quantity'] - won_count - 1})
    flash(f'恭喜 {chosen["name"]} 獲得「{prize["title"]}」！')
    return redirect(url_for('admin', _anchor='lottery'))


@app.post('/admin/lottery/winners/<int:winner_id>/claim')
@admin_required
def toggle_winner_claimed(winner_id):
    row = db().execute('SELECT claimed FROM lottery_winners WHERE id=?', (winner_id,)).fetchone()
    if not row:
        abort(404)
    db().execute('UPDATE lottery_winners SET claimed=? WHERE id=?', (0 if row['claimed'] else 1, winner_id))
    db().commit()
    flash('領獎狀態已更新。')
    return redirect(url_for('admin', _anchor='lottery'))


@app.post('/admin/lottery/winners/<int:winner_id>/delete')
@admin_required
def delete_winner(winner_id):
    db().execute('DELETE FROM lottery_winners WHERE id=?', (winner_id,))
    db().commit()
    flash('已刪除該項得獎紀錄，名額已退回。')
    return redirect(url_for('admin', _anchor='lottery'))


@app.post('/admin/lottery/reset')
@admin_required
def reset_lottery():
    scope = field('scope', 20) or 'winners'
    db().execute('DELETE FROM lottery_winners')
    if scope == 'all':
        db().execute('DELETE FROM lottery_entries')
        flash('已重設所有抽獎登記及得獎紀錄。')
    else:
        flash('已重設所有得獎紀錄，賓客登記保留。')
    db().commit()
    return redirect(url_for('admin', _anchor='lottery'))


@app.get('/admin/lottery/screen')
@admin_required
def lottery_screen():
    return render_template(
        'lottery_screen.html',
        s=settings(),
        prizes=lottery_prizes_with_counts(),
        winners=lottery_winners_rows(),
    )


@app.get('/admin/lottery/state')
@admin_required
def lottery_screen_state():
    s = settings()
    pool = request.args.get('pool', 'entries')
    if pool not in LOTTERY_POOLS:
        pool = 'entries'
    prize_id_raw = request.args.get('prize_id', '')
    prizes = [dict(r) for r in lottery_prizes_with_counts()]
    prize_id = int(prize_id_raw) if prize_id_raw.isdigit() else (prizes[0]['id'] if prizes else 0)
    candidates = lottery_candidates(prize_id, pool, bool(s.get('lottery_allow_repeat'))) if prize_id else []
    winners = [
        {
            'id': r['id'],
            'prize_id': r['prize_id'],
            'prize_title': r['prize_title'],
            'guest_name': r['guest_name'],
            'table_name': r['table_name'],
            'lucky_number': r['lucky_number'],
            'claimed': bool(r['claimed']),
        }
        for r in lottery_winners_rows()
    ]
    return jsonify({
        'status': s.get('lottery_status', 'waiting'),
        'entry_count': db().execute('SELECT COUNT(*) FROM lottery_entries').fetchone()[0],
        'checked_in_count': db().execute('SELECT COUNT(*) FROM guests WHERE checked_in=1').fetchone()[0],
        'guest_count': db().execute('SELECT COUNT(*) FROM guests').fetchone()[0],
        'prizes': prizes,
        'winners': winners,
        'candidates': [
            {'name': c['name'], 'table_name': c['table_name'], 'lucky_number': int(c['lucky_number'] or 0)}
            for c in candidates
        ],
    })


# ---------------------------------------------------------------------------
# Admin: QR exports
# ---------------------------------------------------------------------------

@app.get('/admin/qr/<guest_id>.png')
@admin_required
def qr(guest_id):
    get_guest(guest_id)
    return send_file(qr_bytes(guest_id), mimetype='image/png', as_attachment=True, download_name=guest_id + '.png')


@app.get('/admin/qrcodes.zip')
@admin_required
def qr_zip():
    output = io.BytesIO()
    with zipfile.ZipFile(output, 'w', zipfile.ZIP_DEFLATED) as archive:
        guests = db().execute('SELECT * FROM guests ORDER BY name').fetchall()
        for guest in guests:
            archive.writestr(guest['id'] + '.png', qr_bytes(guest['id']).getvalue())
        manifest = io.StringIO()
        writer = csv.writer(manifest)
        writer.writerow(['UUID', '賓客', '枱號', '連結'])
        for guest in guests:
            writer.writerow([guest['id'], csv_safe(guest['name']), csv_safe(guest['table_name']), BASE + '/' + guest['id']])
        archive.writestr('guests.csv', '\ufeff' + manifest.getvalue())
    output.seek(0)
    return send_file(output, mimetype='application/zip', as_attachment=True, download_name='wedding-qrcodes.zip')


# ---------------------------------------------------------------------------
# Public & guest routes
# ---------------------------------------------------------------------------

@app.get('/health')
def health():
    db().execute('SELECT 1')
    return {'status': 'ok'}


@app.get('/')
def index():
    return render_template('guest.html', s=settings(), guest=None, groups=[], wishes=[], map_url=None, apple_map_url=None)


@app.get('/<uuid:guest_id>')
def resolve_guest(guest_id):
    guest_id = str(guest_id)
    get_guest(guest_id)
    s = settings()
    if s['mode'] == 'wedding':
        return redirect(url_for('invitation', guest_id=guest_id), 302)
    path = '/games/lottery' if s['mode'] == 'lottery' else s['custom_path']
    return redirect(path + '?' + urlencode({'guest': guest_id}), 302)


@app.get('/invitation/<uuid:guest_id>')
def invitation(guest_id):
    gid = str(guest_id)
    guest = get_guest(gid)
    groups = db().execute(
        '''
        SELECT groups.* FROM groups
        JOIN memberships ON groups.id=memberships.group_id
        WHERE guest_id=? ORDER BY position, groups.id
        ''',
        (gid,),
    ).fetchall()
    wishes = db().execute(
        'SELECT id, author_name, stamp, message, created_at FROM wishes WHERE approved=1 ORDER BY id DESC LIMIT 40'
    ).fetchall()
    s = settings()
    query_str = ' '.join(part for part in (s.get('venue', ''), s.get('address', '')) if part).strip() or s['address']
    map_url = 'https://www.google.com/maps/search/?' + urlencode({'api': 1, 'query': s['address']})
    apple_map_url = 'https://maps.apple.com/?' + urlencode({'q': query_str})
    return render_template(
        'guest.html',
        s=s,
        guest=guest,
        groups=groups,
        wishes=wishes,
        map_url=map_url,
        apple_map_url=apple_map_url,
    )


@app.post('/invitation/<uuid:guest_id>/rsvp')
def submit_rsvp(guest_id):
    gid = str(guest_id)
    guest = get_guest(gid)
    s = settings()
    if not s.get('rsvp_enabled', True):
        abort(400, '出席回覆已截止，如需更改請直接聯絡新人。')
    src = payload_source()
    status = field('rsvp_status', 20, True, source=src)
    if status not in ('attending', 'declined'):
        abort(400, '請選擇是否出席。')
    party_raw = field('party_size', 4, source=src) or '1'
    if not party_raw.isdigit() or not (1 <= int(party_raw) <= 10):
        abort(400, '出席人數必須介乎 1 至 10。')
    party_size = int(party_raw) if status == 'attending' else 0
    dietary = field('dietary', 200, source=src) if status == 'attending' else ''
    rsvp_note = field('rsvp_note', 400, source=src)
    updated_at = now_hkt()
    db().execute(
        '''
        UPDATE guests
        SET rsvp_status=?, party_size=?, dietary=?, rsvp_note=?, rsvp_updated_at=?
        WHERE id=?
        ''',
        (status, max(1, party_size) if status == 'attending' else 0, dietary, rsvp_note, updated_at, gid),
    )
    db().commit()
    msg = f'多謝 {guest["name"]}！收到你的回覆了，到時見。' if status == 'attending' else f'多謝 {guest["name"]} 通知，好可惜今次見不到面，下次再約食飯！'
    if wants_json():
        return jsonify({
            'ok': True,
            'message': msg,
            'rsvp_status': status,
            'rsvp_label': RSVP_LABELS[status],
            'party_size': max(1, party_size) if status == 'attending' else 0,
            'dietary': dietary,
        })
    flash(msg, 'success')
    return redirect(url_for('invitation', guest_id=gid, _anchor='rsvp'))


@app.post('/invitation/<uuid:guest_id>/wishes')
def submit_wish(guest_id):
    gid = str(guest_id)
    guest = get_guest(gid)
    throttle(bucket='wish:' + gid, limit=8, window=900)
    src = payload_source()
    author_name = field('author_name', 60, source=src) or guest['name']
    stamp = field('stamp', 20, source=src) or WISH_STAMPS[0]
    if stamp not in WISH_STAMPS:
        stamp = WISH_STAMPS[0]
    message = field('message', 300, True, source=src)
    s = settings()
    approved = 1 if s.get('wishes_auto_approve', True) else 0
    created_at = now_hkt()
    cur = db().execute(
        '''
        INSERT INTO wishes (guest_id, author_name, stamp, message, approved, created_at)
        VALUES (?,?,?,?,?,?)
        ''',
        (gid, author_name, stamp, message, approved, created_at),
    )
    db().commit()
    msg = '多謝你的祝福，已經放上祝福牆。' if approved else '多謝你的祝福，經新人確認後就會顯示。'
    if wants_json():
        return jsonify({
            'ok': True,
            'approved': bool(approved),
            'message': msg,
            'wish': {
                'id': cur.lastrowid,
                'author_name': author_name,
                'stamp': stamp,
                'message': message,
                'created_at': created_at,
            },
        })
    flash(msg, 'success')
    return redirect(url_for('invitation', guest_id=gid, _anchor='wishes'))


@app.get('/invitation/<uuid:guest_id>/calendar.ics')
def invitation_ics(guest_id):
    gid = str(guest_id)
    get_guest(gid)
    s = settings()
    day = s['date'].replace('-', '')
    start_t = (s.get('time_start') or '17:00').replace(':', '') + '00'
    end_t = (s.get('time_end') or '22:30').replace(':', '') + '00'
    stamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')
    location = ' '.join(p for p in (s['venue'], s.get('banquet_hall', ''), s['address']) if p)
    title = f'{s["couple"]} 婚禮喜宴'
    if s.get('couple_zh'):
        title = f'{s["couple_zh"]} ({s["couple"]}) 婚禮喜宴'
    desc_lines = [s['message'], '', f'請帖連結：{BASE}/invitation/{gid}']
    if s.get('dress_code'):
        desc_lines.append(f'衣著建議：{s["dress_code"]}')
    ics = '\r\n'.join([
        'BEGIN:VCALENDAR',
        'VERSION:2.0',
        f'PRODID:-//{DOMAIN}//Wedding//ZH',
        'CALSCALE:GREGORIAN',
        'METHOD:PUBLISH',
        'BEGIN:VEVENT',
        f'UID:wedding-{gid}@{DOMAIN}',
        f'DTSTAMP:{stamp}',
        f'DTSTART;TZID=Asia/Hong_Kong:{day}T{start_t}',
        f'DTEND;TZID=Asia/Hong_Kong:{day}T{end_t}',
        f'SUMMARY:{ics_escape(title)}',
        f'LOCATION:{ics_escape(location)}',
        f'DESCRIPTION:{ics_escape(chr(10).join(desc_lines))}',
        'END:VEVENT',
        'END:VCALENDAR',
        '',
    ])
    return Response(
        ics,
        mimetype='text/calendar; charset=utf-8',
        headers={'Content-Disposition': 'attachment; filename=wedding-invitation.ics'},
    )


# ---------------------------------------------------------------------------
# Guest lottery
# ---------------------------------------------------------------------------

def build_guest_lottery_payload(guest):
    s = settings()
    entry = db().execute('SELECT * FROM lottery_entries WHERE guest_id=?', (guest['id'],)).fetchone()
    entry_count = db().execute('SELECT COUNT(*) FROM lottery_entries').fetchone()[0]
    winners = lottery_winners_rows()
    my_wins = [
        {'prize_title': w['prize_title'], 'lucky_number': w['lucky_number'], 'claimed': bool(w['claimed'])}
        for w in winners
        if w['guest_id'] == guest['id']
    ]
    public_winners = [
        {
            'prize_title': w['prize_title'],
            'guest_name': w['guest_name'],
            'table_name': w['table_name'],
            'lucky_number': w['lucky_number'],
            'is_me': w['guest_id'] == guest['id'],
        }
        for w in winners[:30]
    ]
    return {
        'status': s.get('lottery_status', 'waiting'),
        'status_label': LOTTERY_STATUS_LABELS.get(s.get('lottery_status', 'waiting'), '準備中'),
        'lottery_message': s.get('lottery_message', ''),
        'entered': bool(entry),
        'lucky_number': entry['lucky_number'] if entry else None,
        'entry_count': entry_count,
        'my_wins': my_wins,
        'winners': public_winners,
    }


@app.get('/games/lottery')
def lottery():
    guest = get_guest(request.args.get('guest', ''))
    return render_template(
        'lottery.html',
        s=settings(),
        guest=guest,
        state=build_guest_lottery_payload(guest),
        prizes=lottery_prizes_with_counts(),
    )


@app.get('/games/lottery/status')
def lottery_status():
    guest = get_guest(request.args.get('guest', ''))
    return jsonify(build_guest_lottery_payload(guest))


@app.post('/games/lottery/enter')
def lottery_enter():
    src = payload_source()
    gid = field('guest', 36, True, source=src)
    guest = get_guest(gid)
    s = settings()
    if s.get('lottery_status', 'waiting') != 'open':
        msg = '抽獎未開放登記或已經截止，請留意司儀公佈。'
        if wants_json():
            return jsonify({'ok': False, 'error': msg}), 409
        flash(msg, 'error')
        return redirect(url_for('lottery', guest=gid))
    existing = db().execute('SELECT * FROM lottery_entries WHERE guest_id=?', (gid,)).fetchone()
    if existing:
        lucky_number = existing['lucky_number']
    else:
        lucky_number = generate_lucky_number()
        entered_at = now_hkt()
        db().execute(
            'INSERT INTO lottery_entries (guest_id, lucky_number, entered_at) VALUES (?,?,?)',
            (gid, lucky_number, entered_at),
        )
        if not guest['checked_in']:
            db().execute('UPDATE guests SET checked_in=1, checked_in_at=? WHERE id=?', (entered_at, gid))
        db().commit()
    msg = f'登記成功！你的抽獎號碼是 {lucky_number}。'
    if wants_json():
        return jsonify({'ok': True, 'message': msg, **build_guest_lottery_payload(guest)})
    flash(msg, 'success')
    return redirect(url_for('lottery', guest=gid))


# ---------------------------------------------------------------------------
# Error handlers
# ---------------------------------------------------------------------------

@app.errorhandler(400)
@app.errorhandler(404)
@app.errorhandler(409)
@app.errorhandler(413)
@app.errorhandler(429)
def error_page(error):
    if wants_json():
        return jsonify({'ok': False, 'error': error.description}), error.code
    return render_template('error.html', error=error), error.code
