import io
import os
import re
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

TEMP = tempfile.TemporaryDirectory()
os.environ['DATA_DIR'] = TEMP.name
os.environ['DOMAIN'] = 'localhost'
from app import app, db, qr_bytes, BRANDING_DEFAULTS

class WeddingTest(unittest.TestCase):
    def setUp(self):
        self.client = app.test_client()
        app.config['TESTING'] = True
        with app.app_context():
            for table in ('lottery_winners', 'lottery_entries', 'lottery_prizes', 'wishes', 'memberships', 'guests', 'groups', 'admins', 'attempts'):
                db().execute('DELETE FROM ' + table)
            from app import DEFAULTS
            import json
            db().execute('UPDATE settings SET value=?', (json.dumps(DEFAULTS),))
            db().commit()
        Path(TEMP.name, 'setup.token').write_text('test-setup-token')

    def post(self, url, data=None):
        with self.client.session_transaction() as session:
            session.setdefault('csrf', 'test-csrf')
            token = session['csrf']
        return self.client.post(url, data={**(data or {}), 'csrf': token})

    def login(self):
        response = self.post('/admin/setup', {**BRANDING_DEFAULTS, 'token': 'test-setup-token', 'username': 'admin', 'password': 'long-test-password'})
        self.assertEqual(response.status_code, 302)
        self.assertFalse(Path(TEMP.name, 'setup.token').exists())
        self.assertEqual(self.post('/admin/login', {'username': 'admin', 'password': 'long-test-password'}).status_code, 302)

    def guest(self, name='測試賓客', groups=None):
        response = self.post('/admin/guests', {'name': name, 'table_name': '第 3 桌', 'groups': groups or []})
        self.assertEqual(response.status_code, 302)
        with app.app_context():
            return db().execute('SELECT id FROM guests WHERE name=?', (name,)).fetchone()['id']

    def test_petals_work_with_strict_style_policy(self):
        response = self.client.get('/')
        self.assertIn("style-src 'self';", response.headers['Content-Security-Policy'])
        petals = re.findall(r'<svg class="falling-petal [^>]+>', response.text)
        self.assertEqual(len(petals), 32)
        with self.client.get('/static/style.css') as stylesheet:
            css = stylesheet.text
        for petal in petals:
            self.assertNotIn('style=', petal)
        self.assertNotIn('@keyframes petal-fall', css)
        self.assertRegex(css, r'\.falling-petal\{[^}]*opacity:0')

    def test_public_and_auth_guards(self):
        self.assertEqual(self.client.get('/').status_code, 200)
        self.assertEqual(self.client.get('/health').json, {'status': 'ok'})
        for url in ('/admin', '/admin/qrcodes.zip', '/admin/qr/anything.png'):
            self.assertEqual(self.client.get(url).status_code, 302)
        self.assertEqual(self.client.post('/admin/guests', data={'name': 'attack'}).status_code, 400)
        self.assertEqual(self.post('/admin/guests', {'name': 'attack'}).status_code, 302)
        self.assertEqual(self.client.get('/00000000-0000-0000-0000-000000000000').status_code, 404)

    def test_setup_login_logout(self):
        self.assertEqual(self.client.get('/admin/setup').status_code, 200)
        self.post('/admin/setup', {'token': 'wrong', 'username': 'admin', 'password': 'long-test-password'})
        with app.app_context():
            self.assertIsNone(db().execute('SELECT 1 FROM admins').fetchone())
        self.login()
        self.assertEqual(self.client.get('/admin').status_code, 200)
        self.assertEqual(self.client.get('/admin/setup').status_code, 302)
        self.post('/admin/logout')
        self.assertEqual(self.client.get('/admin').status_code, 302)

    def test_groups_memberships_and_privacy(self):
        self.login()
        self.post('/admin/groups', {'name': '大學好友', 'time': '17:15', 'location': '花園', 'position': '1'})
        with app.app_context():
            group_id = str(db().execute('SELECT id FROM groups').fetchone()[0])
        first = self.guest('小明', [group_id])
        second = self.guest('小美')
        self.assertIn('大學好友', self.client.get('/invitation/'+first).text)
        self.assertNotIn('大學好友', self.client.get('/invitation/'+second).text)
        self.assertNotIn('小美', self.client.get('/invitation/'+first).text)
        self.assertEqual(self.client.get('/admin').status_code, 200)
        self.post('/admin/guests', {'id': first, 'name': '新名字', 'groups': [group_id]})
        self.assertIn('新名字', self.client.get('/invitation/'+first).text)
        self.post('/admin/groups/'+group_id+'/delete')
        with app.app_context():
            self.assertEqual(db().execute('SELECT COUNT(*) FROM memberships').fetchone()[0], 0)

    def test_modes_keep_same_qr(self):
        self.login()
        guest = self.guest()
        canonical = '/'+guest
        self.assertEqual(self.client.get(canonical).location, '/invitation/'+guest)
        self.post('/admin/mode', {'mode': 'lottery'})
        response = self.client.get(canonical)
        self.assertEqual(response.location, '/games/lottery?guest='+guest)
        self.assertIn('測試賓客', self.client.get(response.location).text)
        self.assertEqual(response.headers['Cache-Control'], 'no-store')
        self.post('/admin/mode', {'mode': 'custom', 'custom_path': '/games/new'})
        self.assertEqual(self.client.get(canonical).location, '/games/new?guest='+guest)
        self.assertEqual(self.post('/admin/mode', {'mode': 'custom', 'custom_path': '//evil.com'}).status_code, 400)
        self.post('/admin/mode', {'mode': 'wedding'})
        self.assertEqual(self.client.get(canonical).location, '/invitation/'+guest)

    def test_qr_export(self):
        self.login()
        guest = self.guest()
        result = self.client.get('/admin/qr/'+guest+'.png')
        self.assertEqual(result.status_code, 200)
        self.assertTrue(result.data.startswith(b'\x89PNG'))
        with patch('app.qrcode.make') as make:
            qr_bytes(guest)
            make.assert_called_once_with('http://localhost/'+guest)
        archive = zipfile.ZipFile(io.BytesIO(self.client.get('/admin/qrcodes.zip').data))
        self.assertIn(guest+'.png', archive.namelist())
        self.assertIn('測試賓客', archive.read('guests.csv').decode('utf-8-sig'))

    def test_delete_invalidates_invitation(self):
        self.login()
        guest = self.guest()
        self.post('/admin/guests/'+guest+'/delete')
        self.assertEqual(self.client.get('/'+guest).status_code, 404)
        self.assertEqual(self.client.get('/invitation/'+guest).status_code, 404)
        self.assertEqual(self.client.get('/games/lottery?guest='+guest).status_code, 404)

    def test_settings_validation_and_escaping(self):
        self.login()
        payload = dict(couple='<script>alert(1)</script>', date='2027-01-01', venue='婚宴場地', address='台北', message='歡迎', lottery_message='等候', schedule='18:00 | 婚宴\n16:00 | 迎賓')
        self.assertEqual(self.post('/admin/settings', payload).status_code, 302)
        page = self.client.get('/').text
        self.assertNotIn('<script>alert(1)</script>', page)
        self.assertIn('&lt;script&gt;', page)
        self.assertEqual(self.post('/admin/settings', {**payload, 'schedule': '25:99 | wrong'}).status_code, 400)
        self.assertEqual(self.post('/admin/groups', {'name': '測試', 'position': 'bad'}).status_code, 400)

    def test_tunnel_client_ip_for_throttling(self):
        with self.client.session_transaction() as session:
            session['csrf'] = 'test-csrf'
        payload = {'csrf': 'test-csrf', 'token': 'wrong', 'username': 'admin', 'password': 'long-test-password'}
        for _ in range(15):
            self.client.post('/admin/setup', data=payload, headers={'CF-Connecting-IP': '192.0.2.1'})
        self.assertEqual(self.client.post('/admin/setup', data=payload, headers={'CF-Connecting-IP': '192.0.2.1'}).status_code, 429)
        self.assertEqual(self.client.post('/admin/setup', data=payload, headers={'CF-Connecting-IP': '192.0.2.2'}).status_code, 200)
        self.client.post('/admin/setup', data=payload, headers={'X-Forwarded-For': '192.0.2.99'})
        with app.app_context():
            self.assertIsNone(db().execute('SELECT 1 FROM attempts WHERE ip=?', ('192.0.2.99',)).fetchone())

    def test_branding_setup_and_updates(self):
        branding = {'brand_name': '我們的故事', 'brand_tagline': '今天一起相聚', 'site_title': '小明與小美的婚禮', 'admin_label': '婚禮控制室'}
        response = self.post('/admin/setup', {**branding, 'token': 'test-setup-token', 'username': 'admin', 'password': 'long-test-password'})
        self.assertEqual(response.status_code, 302)
        self.assertIn('<title>小明與小美的婚禮</title>', self.client.get('/').text)
        self.assertIn('我們的故事', self.client.get('/admin/login').text)
        self.assertEqual(self.post('/admin/branding', branding).status_code, 302)
        self.post('/admin/login', {'username': 'admin', 'password': 'long-test-password'})
        guest = self.guest()
        for path in ('/', '/invitation/'+guest, '/games/lottery?guest='+guest, '/missing', '/admin'):
            page = self.client.get(path).text
            self.assertIn('我們的故事', page)
            self.assertNotIn('Gather', page)
        updated = {**branding, 'brand_name': '<script>bad</script>', 'site_title': '新的頁籤標題'}
        self.assertEqual(self.post('/admin/branding', updated).status_code, 302)
        page = self.client.get('/').text
        self.assertIn('<title>新的頁籤標題</title>', page)
        self.assertIn('&lt;script&gt;bad&lt;/script&gt;', page)
        self.assertNotIn('<script>bad</script>', page)
        self.assertEqual(self.post('/admin/branding', {**branding, 'site_title': ''}).status_code, 400)
        self.assertIn('新的頁籤標題', self.client.get('/').text)
        self.assertEqual(self.post('/admin/branding', {**branding, 'brand_name': 'x'*121}).status_code, 400)

    def test_legacy_settings_branding_defaults(self):
        import json
        from app import DEFAULTS
        with app.app_context():
            legacy = {key: value for key, value in DEFAULTS.items() if key not in BRANDING_DEFAULTS}
            legacy['couple'] = '既有新人姓名'
            db().execute('UPDATE settings SET value=?', (json.dumps(legacy),))
            db().commit()
        page = self.client.get('/')
        self.assertEqual(page.status_code, 200)
        self.assertIn('既有新人姓名', page.text)
        self.assertIn('Gather', page.text)

    def post_json(self, url, data=None):
        with self.client.session_transaction() as session:
            session.setdefault('csrf', 'test-csrf')
            token = session['csrf']
        return self.client.post(url, json=data or {}, headers={'X-CSRF-Token': token})

    def test_rsvp_and_dietary_flow(self):
        self.login()
        gid = self.guest('陳大文')
        # Missing CSRF rejected
        self.assertEqual(self.client.post(f'/invitation/{gid}/rsvp', data={'rsvp_status': 'attending'}).status_code, 400)
        # Valid JSON submit
        res = self.post_json(f'/invitation/{gid}/rsvp', {
            'rsvp_status': 'attending', 'party_size': '3', 'dietary': '素食（全素）', 'rsvp_note': '需要嬰兒椅'
        })
        self.assertEqual(res.status_code, 200)
        self.assertTrue(res.json['ok'])
        self.assertEqual(res.json['party_size'], 3)
        page = self.client.get(f'/invitation/{gid}').text
        self.assertIn('出席', page)
        self.assertIn('3 位', page)
        # Admin sees counts and dietary
        admin_page = self.client.get('/admin').text
        self.assertIn('素食（全素）', admin_page)
        self.assertIn('需要嬰兒椅', admin_page)
        # Switch to declined via form
        res2 = self.post(f'/invitation/{gid}/rsvp', {'rsvp_status': 'declined', 'rsvp_note': '身在海外'})
        self.assertEqual(res2.status_code, 302)
        with app.app_context():
            row = db().execute('SELECT rsvp_status, party_size, dietary FROM guests WHERE id=?', (gid,)).fetchone()
            self.assertEqual(row['rsvp_status'], 'declined')
            self.assertEqual(row['party_size'], 0)
            self.assertEqual(row['dietary'], '')
        # Invalid status & party size
        self.assertEqual(self.post(f'/invitation/{gid}/rsvp', {'rsvp_status': 'maybe'}).status_code, 400)
        self.assertEqual(self.post(f'/invitation/{gid}/rsvp', {'rsvp_status': 'attending', 'party_size': '99'}).status_code, 400)
        # Disable RSVP
        self.post('/admin/settings', {
            'couple': 'A & B', 'date': '2027-05-22', 'venue': 'V', 'address': 'Addr',
            'message': 'M', 'lottery_message': 'L', 'schedule': '18:00 | 婚宴',
            'rsvp_enabled_present': '1',
        })
        self.assertEqual(self.post(f'/invitation/{gid}/rsvp', {'rsvp_status': 'attending'}).status_code, 400)

    def test_wishes_moderation_and_escaping(self):
        self.login()
        gid = self.guest('李小龍')
        res = self.post_json(f'/invitation/{gid}/wishes', {
            'author_name': '<b>龍哥</b>', 'stamp': 'invalid-stamp', 'message': '<script>xss()</script> 恭喜！'
        })
        self.assertEqual(res.status_code, 200)
        self.assertTrue(res.json['approved'])
        self.assertEqual(res.json['wish']['stamp'], '百年好合')
        page = self.client.get(f'/invitation/{gid}').text
        self.assertNotIn('<script>xss()</script>', page)
        self.assertIn('&lt;script&gt;xss()&lt;/script&gt;', page)
        # Disable auto-approve
        self.post('/admin/wishes/settings', {})
        res2 = self.post_json(f'/invitation/{gid}/wishes', {'stamp': '永結同心', 'message': '待審核祝福'})
        self.assertFalse(res2.json['approved'])
        wid = res2.json['wish']['id']
        self.assertNotIn('待審核祝福', self.client.get(f'/invitation/{gid}').text)
        # Feed only shows approved
        self.assertEqual(self.client.get('/admin/wishes/feed').json['total'], 1)
        # Approve & verify
        self.post(f'/admin/wishes/{wid}/toggle')
        self.assertIn('待審核祝福', self.client.get(f'/invitation/{gid}').text)
        self.assertEqual(self.client.get('/admin/wishes/screen').status_code, 200)
        # Delete
        self.post(f'/admin/wishes/{wid}/delete')
        self.assertEqual(self.client.get('/admin/wishes/feed').json['total'], 1)
        # Screen requires admin
        self.post('/admin/logout')
        self.assertEqual(self.client.get('/admin/wishes/screen').status_code, 302)
        self.assertEqual(self.client.get('/admin/wishes/feed').status_code, 302)

    def test_lottery_end_to_end(self):
        self.login()
        g1 = self.guest('張三')
        g2 = self.guest('李四')
        # Waiting blocks entry
        self.assertEqual(self.post_json('/games/lottery/enter', {'guest': g1}).status_code, 409)
        # Open lottery
        self.post('/admin/lottery/settings', {'lottery_status': 'open', 'lottery_allow_repeat_present': '1'})
        r1 = self.post_json('/games/lottery/enter', {'guest': g1})
        self.assertEqual(r1.status_code, 200)
        num1 = r1.json['lucky_number']
        self.assertIsNotNone(num1)
        self.assertNotIn('4', str(num1))
        # Auto checked-in
        with app.app_context():
            self.assertEqual(db().execute('SELECT checked_in FROM guests WHERE id=?', (g1,)).fetchone()[0], 1)
        # Re-entry keeps same number
        self.assertEqual(self.post_json('/games/lottery/enter', {'guest': g1}).json['lucky_number'], num1)
        # Add prizes
        self.post('/admin/lottery/prizes', {'title': '頭獎', 'quantity': '1', 'position': '0'})
        self.post('/admin/lottery/prizes', {'title': '二獎', 'quantity': '1', 'position': '1'})
        with app.app_context():
            prizes = db().execute('SELECT id FROM lottery_prizes ORDER BY position').fetchall()
            p1, p2 = str(prizes[0]['id']), str(prizes[1]['id'])
        # Draw from entries (only g1 entered)
        d1 = self.post_json('/admin/lottery/draw', {'prize_id': p1, 'pool': 'entries'})
        self.assertEqual(d1.status_code, 200)
        self.assertEqual(d1.json['winner']['guest_name'], '張三')
        wid = d1.json['winner']['id']
        # Exhausted prize -> 409
        self.assertEqual(self.post_json('/admin/lottery/draw', {'prize_id': p1, 'pool': 'entries'}).status_code, 409)
        # No repeat winners by default -> p2 from entries has 0 candidates
        self.assertEqual(self.post_json('/admin/lottery/draw', {'prize_id': p2, 'pool': 'entries'}).status_code, 409)
        # Public status does NOT leak UUID
        status = self.client.get(f'/games/lottery/status?guest={g2}')
        self.assertNotIn(g1, status.text)
        self.assertEqual(status.json['winners'][0]['guest_name'], '張三')
        # Allow repeat -> g1 can win p2
        self.post('/admin/lottery/settings', {'lottery_status': 'open', 'lottery_allow_repeat_present': '1', 'lottery_allow_repeat': 'on'})
        self.assertEqual(self.post_json('/admin/lottery/draw', {'prize_id': p2, 'pool': 'entries'}).status_code, 200)
        # Claim & delete winner & reset
        self.post(f'/admin/lottery/winners/{wid}/claim')
        self.post(f'/admin/lottery/winners/{wid}/delete')
        self.assertEqual(self.client.get('/admin/lottery/screen').status_code, 200)
        self.assertEqual(self.client.get('/admin/lottery/state').status_code, 200)
        self.post('/admin/lottery/reset', {'scope': 'winners'})
        with app.app_context():
            self.assertEqual(db().execute('SELECT COUNT(*) FROM lottery_winners').fetchone()[0], 0)
            self.assertEqual(db().execute('SELECT COUNT(*) FROM lottery_entries').fetchone()[0], 1)
        self.post('/admin/lottery/reset', {'scope': 'all'})
        with app.app_context():
            self.assertEqual(db().execute('SELECT COUNT(*) FROM lottery_entries').fetchone()[0], 0)

    def test_checkin_toggle_and_csv_import_export(self):
        self.login()
        gid = self.guest('=cmd|evil')
        r = self.post_json(f'/admin/guests/{gid}/checkin')
        self.assertTrue(r.json['checked_in'])
        r2 = self.post_json(f'/admin/guests/{gid}/checkin')
        self.assertFalse(r2.json['checked_in'])
        # CSV template
        tpl = self.client.get('/admin/guests/template.csv')
        self.assertEqual(tpl.status_code, 200)
        self.assertIn('姓名', tpl.data.decode('utf-8-sig'))
        # CSV import
        csv_data = '姓名,桌號,提醒,拍照組別\n王五,第 5 桌,早到,中學同學, 公司同事\n'.encode('utf-8-sig')
        with self.client.session_transaction() as session:
            session.setdefault('csrf', 'test-csrf')
            token = session['csrf']
        imp = self.client.post('/admin/guests/import', data={
            'csrf': token,
            'file': (io.BytesIO(csv_data), 'guests.csv'),
        }, content_type='multipart/form-data')
        self.assertEqual(imp.status_code, 302)
        with app.app_context():
            self.assertIsNotNone(db().execute('SELECT 1 FROM guests WHERE name=?', ('王五',)).fetchone())
            self.assertIsNotNone(db().execute('SELECT 1 FROM groups WHERE name=?', ('中學同學',)).fetchone())
        # CSV export escapes formula injection
        exp = self.client.get('/admin/guests.csv').data.decode('utf-8-sig')
        self.assertIn("'=cmd|evil", exp)
        self.assertIn('王五', exp)

    def test_calendar_ics_download(self):
        self.login()
        gid = self.guest('何生')
        res = self.client.get(f'/invitation/{gid}/calendar.ics')
        self.assertEqual(res.status_code, 200)
        self.assertIn('text/calendar', res.content_type)
        self.assertIn('BEGIN:VCALENDAR', res.text)
        self.assertIn('DTSTART;TZID=Asia/Hong_Kong:', res.text)
        self.assertIn('Jamie & Alex', res.text)
        self.assertEqual(self.client.get('/invitation/00000000-0000-0000-0000-000000000000/calendar.ics').status_code, 404)

    def test_admin_password_change(self):
        self.login()
        self.post('/admin/password', {'current_password': 'wrong', 'new_password': 'new-long-password-1', 'confirm_password': 'new-long-password-1'})
        self.post('/admin/password', {'current_password': 'long-test-password', 'new_password': 'short', 'confirm_password': 'short'})
        self.post('/admin/password', {'current_password': 'long-test-password', 'new_password': 'new-long-password-1', 'confirm_password': 'mismatch'})
        self.post('/admin/password', {'current_password': 'long-test-password', 'new_password': 'new-long-password-1', 'confirm_password': 'new-long-password-1'})
        self.post('/admin/logout')
        self.assertEqual(self.post('/admin/login', {'username': 'admin', 'password': 'long-test-password'}).status_code, 200)
        self.assertEqual(self.post('/admin/login', {'username': 'admin', 'password': 'new-long-password-1'}).status_code, 302)

    def test_strict_csp_no_inline_styles_or_scripts(self):
        self.login()
        gid = self.guest('安全檢查')
        self.post('/admin/lottery/prizes', {'title': '大獎', 'quantity': '1'})
        paths = ['/', f'/invitation/{gid}', f'/games/lottery?guest={gid}', '/admin', '/admin/lottery/screen', '/admin/wishes/screen', '/missing']
        for path in paths:
            res = self.client.get(path)
            self.assertIn("style-src 'self';", res.headers['Content-Security-Policy'])
            self.assertNotRegex(res.text, r'\sstyle=', msg=f'Inline style found on {path}')
            self.assertNotRegex(res.text, r'<script(?![^>]*\bsrc=)', msg=f'Inline script found on {path}')
            self.assertNotRegex(res.text, r'\son[a-z]+\s*=', msg=f'Inline event handler found on {path}')
        # Mobile admin logout form present
        self.assertIn('mobile-logout-form', self.client.get('/admin').text)

    def test_extended_settings_fields(self):
        self.login()
        gid = self.guest('周小姐')
        payload = {
            'couple': 'Jimmy & Cherie', 'couple_zh': '志明 & 春嬌', 'date': '2027-05-22',
            'lunar_date': '丁未年四月十六', 'time_start': '17:30', 'time_end': '22:30',
            'venue': '香港半島酒店', 'banquet_hall': '大堂茶座', 'address': '尖沙咀梳士巴利道',
            'dress_code': '紅金喜慶', 'transport': '港鐵尖沙咀站', 'contact': '阿明 9000-0000',
            'message': '歡迎光臨', 'vow_lines': '百年好合\n永結同心',
            'schedule': '17:30 | 迎賓\n19:00 | 開席',
            'story': '2021 | 初遇 | 在中環\n2027 | 大婚 | 一生一世',
            'lottery_message': '祝你好運', 'rsvp_enabled_present': '1', 'rsvp_enabled': 'on',
        }
        self.assertEqual(self.post('/admin/settings', payload).status_code, 302)
        page = self.client.get(f'/invitation/{gid}').text
        for expected in ('志明 &amp; 春嬌', '丁未年四月十六', '香港半島酒店', '大堂茶座', '紅金喜慶', '在中環', '百年好合'):
            self.assertIn(expected, page)
        self.assertEqual(self.post('/admin/settings', {**payload, 'time_start': '99:99'}).status_code, 400)
        self.assertEqual(self.post('/admin/settings', {**payload, 'story': 'missing-pipe'}).status_code, 400)

    def test_legacy_sqlite_schema_migration(self):
        import sqlite3
        import app as app_mod
        with tempfile.TemporaryDirectory() as tmp:
            legacy_db = Path(tmp) / 'wedding.db'
            with sqlite3.connect(legacy_db) as conn:
                conn.executescript('''
                    CREATE TABLE settings (id INTEGER PRIMARY KEY CHECK(id=1), value TEXT NOT NULL);
                    CREATE TABLE admins (id INTEGER PRIMARY KEY CHECK(id=1), username TEXT NOT NULL, password TEXT NOT NULL);
                    CREATE TABLE guests (id TEXT PRIMARY KEY, name TEXT NOT NULL, table_name TEXT NOT NULL DEFAULT '', note TEXT NOT NULL DEFAULT '');
                    CREATE TABLE groups (id INTEGER PRIMARY KEY, name TEXT NOT NULL, time TEXT NOT NULL DEFAULT '', location TEXT NOT NULL DEFAULT '', position INTEGER NOT NULL DEFAULT 0);
                    CREATE TABLE memberships (guest_id TEXT, group_id INTEGER, PRIMARY KEY(guest_id,group_id));
                    CREATE TABLE attempts (ip TEXT PRIMARY KEY, count INTEGER NOT NULL, started REAL NOT NULL);
                    INSERT INTO settings VALUES (1, '{"couple":"舊新人"}');
                    INSERT INTO guests VALUES ('11111111-1111-1111-1111-111111111111', '舊賓客', '第 1 桌', '');
                ''')
            old_data = app_mod.DATA
            try:
                app_mod.DATA = Path(tmp)
                app_mod.init_db()
            finally:
                app_mod.DATA = old_data
            with sqlite3.connect(legacy_db) as conn:
                cols = {r[1] for r in conn.execute('PRAGMA table_info(guests)')}
                self.assertIn('rsvp_status', cols)
                self.assertIn('checked_in', cols)
                tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
                self.assertTrue({'wishes', 'lottery_prizes', 'lottery_entries', 'lottery_winners'}.issubset(tables))
                row = conn.execute('SELECT name, rsvp_status FROM guests').fetchone()
                self.assertEqual(row, ('舊賓客', 'pending'))

    def test_login_throttling(self):
        for _ in range(15):
            self.post('/admin/setup', {'token': 'wrong', 'username': 'admin', 'password': 'long-test-password'})
        self.assertEqual(self.post('/admin/setup', {'token': 'wrong', 'username': 'admin', 'password': 'long-test-password'}).status_code, 429)

if __name__ == '__main__':
    unittest.main()
