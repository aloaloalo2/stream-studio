#!/usr/bin/env python3
"""Single-owner, loopback-only stream library. Secrets stay on the VPS."""
import base64
import collections
import hashlib
import hmac
import json
import math
import mimetypes
import os
from pathlib import Path
import re
import secrets
import shutil
import signal
import sqlite3
import subprocess
import threading
import time
import wave
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit, unquote

import psutil
from cryptography.fernet import Fernet, InvalidToken
from network_probe import measure_network,ProbeCancelled,PROBE_INTERVAL,PROBE_MAX_AGE,PROBE_MAX_BYTES

ROOT = Path(__file__).resolve().parent
PROFILE_VERSION = 1
CHUNK = 8 * 1024 * 1024
RESERVE = 2 * 1024 ** 3
MAX_UPLOAD = 30 * 1024 ** 3
PERIOD = 30 * 86400
STATIC_TYPES = {
    'app.js':'text/javascript; charset=utf-8',
    'preview-audio.js':'text/javascript; charset=utf-8',
    'style.css':'text/css; charset=utf-8',
    'logo.svg':'image/svg+xml',
    'favicon-32.png':'image/png',
    'apple-touch-icon.png':'image/png',
    'favicon.ico':'image/x-icon',
}


class Problem(Exception):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = status


def clean_name(value, limit=180):
    value = str(value).replace('\\', '/').split('/')[-1]
    value = ''.join(c for c in value if c.isprintable()).strip()[:limit]
    if not value or value in ('.', '..'):
        raise Problem('Вкажи назву.')
    return value


def redact(value):
    value = re.sub(r'rtmps?://\S+', '[адресу трансляції приховано]', str(value))
    return value[-1200:]


def tail(path, limit=4000):
    with Path(path).open('rb') as file:
        file.seek(0,2)
        file.seek(max(0,file.tell()-limit))
        return file.read(limit).decode('utf-8',errors='replace')


def inspect_video(path, ffprobe='ffprobe'):
    try:
        result = subprocess.run([ffprobe, '-v', 'error', '-protocol_whitelist', 'file,pipe',
                                 '-show_format', '-show_streams', '-of', 'json', str(path)],
                                capture_output=True, timeout=45, check=True)
        data = json.loads(result.stdout)
        v = next(s for s in data['streams'] if s['codec_type'] == 'video'
                 and not s.get('disposition', {}).get('attached_pic'))
        a = next((s for s in data['streams'] if s['codec_type'] == 'audio'), {})
        numerator, denominator = v.get('avg_frame_rate', '0/1').split('/')
        fps = float(numerator) / max(float(denominator), 1)
        duration = float(data['format'].get('duration', 0))
        width, height = int(v['width']), int(v['height'])
        if not all(math.isfinite(x) for x in (fps, duration)) or not 0 < duration <= 86400:
            raise ValueError('duration')
        if not 1 <= fps <= 60.1 or min(width, height) < 16 or max(width, height) > 4096 or width*height > 4096*2160:
            raise Problem('Підтримуються SDR-відео до 4K і 60 кадрів/с.')
        if width % 2 or height % 2:
            raise Problem('Ширина та висота мають бути парними. Роздільність автоматично не змінюється.')
        if v.get('color_transfer') in ('smpte2084', 'arib-std-b67'):
            raise Problem('HDR потребує окремого профілю. Зараз підтримується SDR без зміни роздільності.')
        rotation = int(v.get('tags',{}).get('rotate',0))
        rotation = next((int(s['rotation']) for s in v.get('side_data_list',[]) if 'rotation' in s),rotation)
        if rotation % 360:
            raise Problem('Відео має метадані повороту. Спочатку збережи його з правильною орієнтацією.')
        return dict(width=width, height=height, fps=fps, duration=duration,
                    video_codec=v['codec_name'], audio_codec=a.get('codec_name'),
                    pix_fmt=v.get('pix_fmt'), bitrate=int(data['format'].get('bit_rate', 0)),
                    audio_channels=int(a.get('channels', 0)),
                    rotation=rotation,
                    color_transfer=v.get('color_transfer', 'unknown'))
    except Problem:
        raise
    except (subprocess.SubprocessError, ValueError, KeyError, StopIteration, ZeroDivisionError) as exc:
        raise Problem('Не вдалося прочитати відео. Перевір, чи файл повний і справний.') from exc


def video_cap(meta):
    pixels = meta['width'] * meta['height']
    fast = meta['fps'] > 30.1
    if pixels > 2560 * 1440:
        return 23_500_000
    if pixels > 1920 * 1080:
        return 16_000_000 if fast else 12_000_000
    if pixels > 1280 * 720:
        return 10_000_000 if fast else 8_000_000
    return 6_000_000 if fast else 4_000_000


def optimize_command(source, dest, meta, profile, ffmpeg='ffmpeg'):
    fps = meta['fps']
    gop = max(1, round(fps * 2))
    cap = video_cap(meta)
    cmd = [ffmpeg, '-nostdin', '-hide_banner', '-v', 'error', '-n',
           '-threads', '1', '-filter_threads', '1', '-noautorotate',
           '-protocol_whitelist', 'file,pipe', '-i', str(source)]
    if not meta['audio_codec']:
        cmd += ['-f', 'lavfi', '-i', 'anullsrc=r=44100:cl=stereo']
    cmd += ['-map', '0:v:0', '-map', '0:a:0' if meta['audio_codec'] else '1:a:0',
            '-map_metadata', '-1', '-c:v', 'libx265', '-preset', 'medium',
            '-crf', '26' if profile == 'compact' else '23', '-pix_fmt', 'yuv420p',
            '-tag:v', 'hvc1', '-maxrate', str(cap), '-bufsize', str(cap * 2),
            '-g', str(gop), '-force_key_frames', 'expr:gte(t,n_forced*2)',
            '-x265-params', f'pools=1:frame-threads=1:keyint={gop}:min-keyint={gop}:scenecut=0:open-gop=0:log-level=error',
            '-c:a', 'aac', '-b:a', '128k', '-ac', '2', '-ar', '44100',
            '-t', str(meta['duration']), '-movflags', '+faststart', '-progress', 'pipe:1', str(dest)]
    return cmd


def keyframe_gap(path, ffprobe='ffprobe'):
    result = subprocess.run([ffprobe, '-v', 'error', '-protocol_whitelist', 'file,pipe',
                             '-select_streams', 'v:0', '-show_packets',
                             '-show_format', '-show_entries', 'packet=pts_time,flags:format=duration', '-of', 'json', str(path)],
                            capture_output=True, timeout=90, check=True)
    data = json.loads(result.stdout)
    stamps = sorted(float(packet['pts_time']) for packet in data.get('packets', [])
                    if 'K' in packet.get('flags', '') and 'pts_time' in packet)
    if not stamps or abs(stamps[0]) > .2:
        return float('inf')
    return max([b-a for a, b in zip(stamps, stamps[1:])] + [float(data['format']['duration'])-stamps[-1]])


MIN_STREAM_BITRATE = 23_500_000
MAX_COMPATIBLE_BITRATE = 28_000_000


def compatible(meta, gap):
    return (meta['video_codec'] == 'hevc' and meta['audio_codec'] == 'aac'
            and meta['pix_fmt'] == 'yuv420p' and meta['audio_channels'] == 2
            and meta['bitrate'] <= MAX_COMPATIBLE_BITRATE and gap <= 2.15)


def validate_destination(server, key):
    allowed = {'a.rtmps.youtube.com', 'b.rtmps.youtube.com'}
    try:
        parsed = urlsplit(server)
        if (parsed.scheme != 'rtmps' or parsed.hostname not in allowed or
                parsed.port not in (None, 443) or parsed.username or parsed.password or
                parsed.query or parsed.fragment or parsed.path.rstrip('/') != '/live2'):
            raise ValueError()
    except ValueError as exc:
        raise Problem('Використай захищену адресу YouTube: rtmps://a.rtmps.youtube.com/live2') from exc
    if not re.fullmatch(r'[A-Za-z0-9_-]{8,200}', key):
        raise Problem('Неправильний ключ трансляції YouTube.')
    return server.rstrip('/') + '/' + key


class Store:
    def __init__(self, directory):
        self.path = Path(directory)
        self.path.mkdir(parents=True, exist_ok=True, mode=0o700)
        for name in ('originals', 'optimized', 'thumbs', 'temporary', 'previews'):
            (self.path / name).mkdir(exist_ok=True, mode=0o700)
        self.lock = threading.RLock()
        self.db = sqlite3.connect(str(self.path / 'panel.sqlite'), check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.db.executescript('''
          PRAGMA journal_mode=WAL; PRAGMA foreign_keys=ON;
          CREATE TABLE IF NOT EXISTS media(id TEXT PRIMARY KEY,name TEXT,size INTEGER,received INTEGER DEFAULT 0,
            status TEXT,created REAL,meta TEXT DEFAULT '{}',optimized_meta TEXT DEFAULT '{}',profile TEXT DEFAULT 'balanced',
            progress REAL DEFAULT 0,stage TEXT DEFAULT '',error TEXT DEFAULT '',optimized_size INTEGER DEFAULT 0,
            verified INTEGER DEFAULT 0,mtime INTEGER DEFAULT 0,sha256 TEXT DEFAULT '');
          CREATE TABLE IF NOT EXISTS streams(id TEXT PRIMARY KEY,name TEXT,media_id TEXT REFERENCES media(id),
            server TEXT,key TEXT,desired INTEGER DEFAULT 0,status TEXT DEFAULT 'stopped',error TEXT DEFAULT '',
            created REAL,started REAL DEFAULT 0,attempts INTEGER DEFAULT 0,next_retry REAL DEFAULT 0);
          CREATE TABLE IF NOT EXISTS events(id INTEGER PRIMARY KEY,ts REAL,level TEXT,message TEXT);
          CREATE TABLE IF NOT EXISTS net(ts REAL PRIMARY KEY,rx INTEGER,tx INTEGER,gap INTEGER DEFAULT 0);
          CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY,value TEXT);
          CREATE TABLE IF NOT EXISTS previews(id TEXT PRIMARY KEY REFERENCES media(id) ON DELETE CASCADE,
            sourcekey TEXT,status TEXT,error TEXT DEFAULT '',progress REAL DEFAULT 0);
        ''')
        self.db.commit()

    def all(self, query, params=()):
        with self.lock:
            return [dict(row) for row in self.db.execute(query, params).fetchall()]

    def one(self, query, params=()):
        rows = self.all(query, params)
        return rows[0] if rows else None

    def execute(self, query, params=()):
        with self.lock:
            self.db.execute(query, params)
            self.db.commit()

    def setting(self, key, default=None):
        row = self.one('SELECT value FROM settings WHERE key=?', (key,))
        return json.loads(row['value']) if row else default

    def set(self, key, value):
        self.execute('INSERT OR REPLACE INTO settings VALUES(?,?)', (key, json.dumps(value)))

    def event(self, message, level='info'):
        self.execute('INSERT INTO events(ts,level,message) VALUES(?,?,?)', (time.time(), level, redact(message)))
        self.execute('DELETE FROM events WHERE id < (SELECT MAX(id)-500 FROM events)')

    def media(self, id):
        row = self.one('SELECT * FROM media WHERE id=?', (id,))
        if not row:
            raise Problem('Відео не знайдено.', 404)
        return row

    def file(self, id, kind='originals'):
        if not re.fullmatch('[a-f0-9]{32}', id) or kind not in ('originals', 'optimized', 'thumbs', 'temporary', 'previews'):
            raise Problem('Неправильний ідентифікатор.', 404)
        return self.path / kind / (id + ('.jpg' if kind == 'thumbs' else '.mp4'))


class Panel:
    def __init__(self, directory, auth, base='/streams/', origin='http://127.0.0.1:8090', interface='eth0', ffmpeg='ffmpeg', ffprobe='ffprobe', network_probe_enabled=False):
        self.store = Store(directory)
        self.auth = auth
        self.secret = bytes.fromhex(auth['secret'])
        self.base = base.rstrip('/') + '/'
        self.cookie_path = base.rsplit('/streams', 1)[0] + '/' if '/streams' in base else self.base
        self.origin, self.interface = origin, interface
        self.ffmpeg, self.ffprobe = ffmpeg, ffprobe
        self.stop = threading.Event()
        self.active_opt = None
        self.processes = {}
        self.runtime = {}
        self.failures = collections.defaultdict(list)
        self.metrics = {}
        self.lock = threading.RLock()
        self.network_probe_enabled = network_probe_enabled
        self.network_probe_requested = threading.Event()
        self.network_probe_cancel = threading.Event()
        self.network_probe_status = ('ready' if self.store.setting('network_probe') else 'waiting') if network_probe_enabled else 'disabled'
        self.network_probe_error = ''
        self.network_thread = None
        self.store.execute("UPDATE media SET status='queued',stage='Відновлення після перезапуску' WHERE status IN ('optimizing','verifying')")
        self.store.execute("UPDATE media SET status='uploaded',stage='' WHERE status='cancelling'")
        self.store.execute("UPDATE streams SET status='reconnecting' WHERE desired=1")
        self.store.execute("UPDATE previews SET status='queued' WHERE status='working'")

    def signature(self, value):
        return hmac.new(self.secret, value.encode(), hashlib.sha256).hexdigest()

    def session(self, header):
        try:
            jar = SimpleCookie(header or '')
            value, sig = jar['multibot_desktop'].value.rsplit('.', 1)
            expires, nonce = value.split('.', 1)
            if len(nonce) == 32 and time.time() < int(expires) <= time.time() + 86401 and hmac.compare_digest(self.signature(value), sig):
                return value
        except (KeyError, ValueError, TypeError):
            pass
        return None

    def csrf(self, session):
        return self.signature('csrf:' + session)

    def login(self, username, password, ip):
        now = time.time()
        with self.lock:
            self.failures = collections.defaultdict(list, {k:[t for t in v if t > now-300] for k,v in self.failures.items() if v and v[-1] > now-300})
            attempts = self.failures[ip]
            if len(attempts) >= 5 or len(self.failures) > 1000:
                raise Problem('Забагато спроб. Спробуй через 5 хвилин.', 429)
            attempts.append(now)
        actual = hashlib.pbkdf2_hmac('sha256', password.encode(), bytes.fromhex(self.auth['salt']), 200000).hex()
        if username != 'admin' or not hmac.compare_digest(actual, self.auth['password_hash']):
            raise Problem('Неправильний логін або пароль.', 403)
        with self.lock:
            self.failures.pop(ip, None)
        value = f'{int(now)+86400}.{secrets.token_hex(16)}'
        return f'multibot_desktop={value}.{self.signature(value)}; Path={self.cookie_path}; Max-Age=86400; HttpOnly; SameSite=Strict' + ('; Secure' if self.origin.startswith('https:') else '')

    def start_workers(self):
        for function in (self.monitor, self.optimize_worker):
            threading.Thread(target=function, daemon=True).start()
        if self.network_probe_enabled:
            self.network_thread=threading.Thread(target=self.network_worker,daemon=True)
            self.network_thread.start()

    def shutdown(self):
        self.stop.set()
        self.network_probe_cancel.set()
        if self.network_thread and self.network_thread is not threading.current_thread():
            self.network_thread.join(6)
        with self.lock:
            if self.active_opt:
                self.terminate(self.active_opt[1])
            for process in list(self.processes.values()):
                self.terminate(process)

    @staticmethod
    def terminate(process):
        if process.poll() is None:
            process.terminate()
            try:
                process.wait(4)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(3)

    def room(self, need):
        if shutil.disk_usage(self.store.path).free - need < RESERVE:
            raise Problem('Недостатньо місця. Потрібен запас щонайменше 2 ГБ.', 409)

    def begin_upload(self, body):
        name = clean_name(body.get('name', ''))
        size = body.get('size')
        if isinstance(size, bool) or not isinstance(size, int) or not 0 < size <= MAX_UPLOAD:
            raise Problem('Максимальний розмір одного файла: 30 ГБ.')
        with self.store.lock:
            self.network_probe_cancel.set()
            reserved = self.store.one("SELECT COALESCE(SUM(size-received),0) AS n FROM media WHERE status='uploading'")['n']
            self.room(size + reserved)
            id = secrets.token_hex(16)
            self.store.file(id).touch(mode=0o600)
            self.store.execute('INSERT INTO media(id,name,size,status,created) VALUES(?,?,?,?,?)', (id,name,size,'uploading',time.time()))
        return {'id': id, 'offset': 0, 'chunk_size': CHUNK}

    def upload_chunk(self, id, offset, data):
        with self.store.lock:
            row = self.store.media(id)
            if row['status'] != 'uploading':
                raise Problem('Завантаження вже завершене.', 409)
            if not 0 < len(data) <= CHUNK or offset != row['received'] or offset + len(data) > row['size']:
                raise Problem('Позиція завантаження змінилася. Спробуй повторити.', 409)
            self.room(len(data))
            with self.store.file(id).open('r+b') as file:
                file.seek(offset)
                file.write(data)
                file.flush()
                os.fsync(file.fileno())
            self.store.execute('UPDATE media SET received=? WHERE id=?', (offset+len(data),id))
        return {'offset': offset+len(data)}

    def complete_upload(self, id, api_upload=False):
        with self.store.lock:
            row = self.store.media(id)
            if row['status'] != 'uploading' or row['received'] != row['size']:
                raise Problem('Файл ще не завантажений повністю.', 409)
            self.store.execute("UPDATE media SET status='analyzing',stage='Перевірка файла',profile=? WHERE id=?", ('api-ready' if api_upload else row['profile'],id))
        return {'ok': True}

    def analyze(self, row):
        id = row['id']
        try:
            meta = inspect_video(self.store.file(id), self.ffprobe)
            subprocess.run([self.ffmpeg, '-nostdin', '-v', 'error', '-y', '-threads', '1',
                            '-protocol_whitelist', 'file,pipe', '-i', str(self.store.file(id)),
                            '-frames:v', '1', '-vf', 'scale=480:-2', '-q:v', '4', str(self.store.file(id,'thumbs'))],
                           capture_output=True, timeout=40)
            meta['thumbnail'] = self.store.file(id,'thumbs').exists()
            self.store.execute("UPDATE media SET status='uploaded',meta=?,stage='' WHERE id=?", (json.dumps(meta),id))
            if row['profile'] == 'api-ready' and compatible(meta, 0) and compatible(meta, keyframe_gap(self.store.file(id), self.ffprobe)):
                self.queue_optimize(id, 'balanced')
            self.store.event(f'Відео завантажено: {row["name"]}')
        except Exception as exc:
            self.store.execute("UPDATE media SET status='error',error=?,stage='' WHERE id=?", (redact(exc),id))

    def queue_optimize(self, id, profile):
        if profile not in ('balanced', 'compact'):
            raise Problem('Невідомий профіль оптимізації.')
        with self.lock, self.store.lock:
            row = self.store.media(id)
            if row['status'] not in ('uploaded', 'error') or row['meta'] == '{}':
                raise Problem('Спершу дочекайся перевірки відео.', 409)
            self.room(row['size'])
            self.store.execute("UPDATE media SET status='queued',profile=?,error='',progress=0,stage='У черзі' WHERE id=?", (profile,id))

    def cancel_optimize(self, id):
        with self.lock:
            row = self.store.media(id)
            if row['status'] == 'queued':
                self.store.execute("UPDATE media SET status='uploaded',stage='' WHERE id=?", (id,))
            elif row['status'] in ('optimizing','verifying'):
                self.store.execute("UPDATE media SET status='cancelling',stage='Скасування' WHERE id=?", (id,))
                if self.active_opt and self.active_opt[0] == id:
                    self.terminate(self.active_opt[1])
            else:
                raise Problem('Оптимізація не виконується.', 409)

    def run_media_process(self, id, command, duration, preview=False):
        # Child niceness keeps encoding behind interactive Meet/desktop work.
        prefix = ['/usr/bin/nice', '-n', '15'] if Path('/usr/bin/nice').exists() else []
        error_path = self.store.path / 'temporary' / (id + '.err')
        with error_path.open('w+') as error:
            with self.lock:
                if self.stop.is_set() or self.store.media(id)['status'] == 'cancelling':
                    raise Problem('Оптимізацію скасовано.')
                self.network_probe_cancel.set()
                process = subprocess.Popen(prefix+command, stdout=subprocess.PIPE, stderr=error, text=True)
                self.active_opt = (id, process)
            last = 0
            try:
                for line in process.stdout:
                    if line.startswith('out_time_us=') and time.monotonic()-last > 1:
                        try:
                            progress = min(99, float(line.strip().split('=')[1])/1e6/duration*100)
                            self.store.execute('UPDATE '+('previews' if preview else 'media')+' SET progress=? WHERE id=?', (progress,id))
                        except ValueError:
                            pass
                        last = time.monotonic()
                    if shutil.disk_usage(self.store.path).free < RESERVE:
                        self.terminate(process)
                        raise Problem('Оптимізацію зупинено: залишилося менше 2 ГБ на диску.')
                code = process.wait()
            finally:
                self.terminate(process)
                process.stdout.close()
            error.flush()
            message = tail(error_path,2000)
            if code:
                raise Problem('Не вдалося обробити відео: ' + redact(message))
        error_path.unlink(missing_ok=True)

    def optimize(self, row):
        id = row['id']
        temp = self.store.file(id, 'temporary')
        source = self.store.file(id)
        meta = json.loads(row['meta'])
        try:
            self.store.execute("UPDATE media SET status='optimizing',stage='Оптимізація H.265 / AAC' WHERE id=?", (id,))
            temp.unlink(missing_ok=True)
            fast = row['profile'] == 'balanced' and compatible(meta, 0) and compatible(meta, keyframe_gap(source,self.ffprobe))
            if fast:
                command = [self.ffmpeg, '-nostdin', '-v', 'error', '-n', '-protocol_whitelist', 'file,pipe',
                           '-i', str(source), '-map', '0:v:0', '-map', '0:a:0', '-c', 'copy',
                           '-map_metadata', '-1', '-movflags', '+faststart', '-progress', 'pipe:1', str(temp)]
                self.store.execute("UPDATE media SET stage='Кодеки підходять. Підготовка без перекодування' WHERE id=?", (id,))
            else:
                command = optimize_command(source,temp,meta,row['profile'],self.ffmpeg)
            self.run_media_process(id,command,meta['duration'])
            with self.lock:
                if self.store.media(id)['status'] == 'cancelling' or self.stop.is_set():
                    raise Problem('Оптимізацію скасовано.')
                self.store.execute("UPDATE media SET status='verifying',stage='Перевірка всього відео',progress=0 WHERE id=?", (id,))
            output = inspect_video(temp,self.ffprobe)
            if (output['width'],output['height']) != (meta['width'],meta['height']) or abs(output['fps']-meta['fps']) > .05 or abs(output['duration']-meta['duration']) > .15:
                raise Problem('Роздільність, частота кадрів або тривалість змінилися. Файл не допущено до запуску.')
            if not compatible(output,keyframe_gap(temp,self.ffprobe)):
                raise Problem('Файл не пройшов перевірку кодеків, бітрейту або ключових кадрів.')
            if not fast:
                self.run_media_process(id,[self.ffmpeg,'-nostdin','-v','error','-xerror','-threads','1',
                                          '-protocol_whitelist','file,pipe','-i',str(temp),'-progress','pipe:1','-f','null','-'],meta['duration'])
            digest = hashlib.sha256()
            with temp.open('rb') as file:
                for block in iter(lambda:file.read(1024*1024),b''):
                    digest.update(block)
            with self.lock:
                if self.store.media(id)['status'] == 'cancelling' or self.stop.is_set():
                    raise Problem('Оптимізацію скасовано.')
                final = self.store.file(id,'optimized')
                temp.replace(final)
                self.store.execute("UPDATE media SET status='ready',optimized_meta=?,optimized_size=?,verified=?,mtime=?,sha256=?,progress=100,stage='Оптимізовано й перевірено',error='' WHERE id=?",
                                   (json.dumps(output),final.stat().st_size,PROFILE_VERSION,final.stat().st_mtime_ns,digest.hexdigest(),id))
                self.store.execute("UPDATE previews SET status='stale' WHERE id=?",(id,))
            self.store.event(f'Оптимізовано й перевірено: {row["name"]}')
        except Exception as exc:
            cancelled = self.store.media(id)['status'] == 'cancelling'
            status = 'uploaded' if cancelled else ('queued' if self.stop.is_set() else 'error')
            self.store.execute('UPDATE media SET status=?,error=?,stage=?,progress=0 WHERE id=?', (status,'' if cancelled else redact(exc),'',id))
            if not cancelled and not self.stop.is_set():
                self.store.event(f'Помилка оптимізації {row["name"]}: {exc}','error')
        finally:
            with self.lock:
                if self.active_opt and self.active_opt[0] == id:
                    self.active_opt = None
            temp.unlink(missing_ok=True)

    def optimize_worker(self):
        while not self.stop.is_set():
            try:
                analyzing = self.store.one("SELECT * FROM media WHERE status='analyzing' ORDER BY created LIMIT 1")
                preview = self.store.one("SELECT * FROM previews WHERE status='queued' LIMIT 1")
                queued = self.store.one("SELECT * FROM media WHERE status='queued' ORDER BY created LIMIT 1")
                if analyzing:
                    self.analyze(analyzing)
                elif preview:
                    self.make_preview(preview['id'])
                elif queued:
                    self.optimize(queued)
                else:
                    self.stop.wait(1)
            except Exception:
                self.store.event('Помилка фонового обробника. Буде повторна спроба.','error')
                self.stop.wait(5)

    def preview_source(self,id):
        row=self.store.media(id)
        if row['meta']=='{}' or row['status'] in ('uploading','analyzing'):
            raise Problem('Спочатку дочекайся перевірки відео.',409)
        kind='optimized' if row['status']=='ready' else 'originals'
        file=self.store.file(id,kind)
        if not file.exists():raise Problem('Файл недоступний.',404)
        return row,file,f'preview-v2:{kind}:{file.stat().st_size}:{file.stat().st_mtime_ns}'

    def request_preview(self,id):
        with self.lock,self.store.lock:
            row,source,key=self.preview_source(id)
            previous=self.store.one('SELECT * FROM previews WHERE id=?',(id,))
            if not previous or previous['sourcekey']!=key or previous['status']=='stale':
                meta=json.loads(row['optimized_meta'] if row['status']=='ready' else row['meta'])
                self.room(min(row['size'],int(meta['duration']*400000)))
                self.store.execute("INSERT INTO previews(id,sourcekey,status) VALUES(?,?,'queued') ON CONFLICT(id) DO UPDATE SET sourcekey=excluded.sourcekey,status='queued',error='',progress=0",(id,key))
                previous=self.store.one('SELECT * FROM previews WHERE id=?',(id,))
            audio=self.store.path/'previews'/(id+'.wav')
            return dict(status=previous['status'],progress=previous['progress'],error=previous['error'],
                        audio_url=f'media/{id}/audio' if previous['status']=='ready' and audio.exists() else None)

    def make_preview(self,id):
        temporary=self.store.path/'temporary'/(id+'.preview.mp4')
        audio_temporary=self.store.path/'temporary'/(id+'.preview.wav')
        try:
            with self.lock:
                row,source,key=self.preview_source(id)
                self.store.execute("UPDATE previews SET status='working',sourcekey=?,error='',progress=0 WHERE id=?",(key,id))
            meta=json.loads(row['optimized_meta'] if row['status']=='ready' else row['meta'])
            temporary.unlink(missing_ok=True)
            audio_temporary.unlink(missing_ok=True)
            command=[self.ffmpeg,'-nostdin','-hide_banner','-v','error','-n','-threads','1',
                     '-filter_threads','1','-protocol_whitelist','file,pipe','-i',str(source),
                     '-map','0:v:0','-map','0:a:0?','-vf',
                     "scale=w='min(1280,iw)':h='min(720,ih)':force_original_aspect_ratio=decrease:force_divisible_by=2",
                     '-c:v','libx264','-preset','veryfast','-crf','22','-maxrate','3M','-bufsize','6M',
                     '-pix_fmt','yuv420p']
            command += ['-c:a','copy'] if meta.get('audio_codec')=='aac' else ['-c:a','aac','-b:a','128k','-ac','2','-ar','48000']
            command += [
                     '-t',str(meta['duration']),'-g',str(round(meta['fps']*2)),
                     '-movflags','+faststart','-progress','pipe:1',str(temporary)]
            short_audio=bool(meta.get('audio_codec')) and meta['duration']<=120
            if short_audio:
                command += ['-map','0:a:0','-vn','-c:a','pcm_s16le','-ac','2','-ar','48000',
                            '-t',str(meta['duration']),str(audio_temporary)]
            self.run_media_process(id,command,meta['duration'],preview=True)
            checked=inspect_video(temporary,self.ffprobe)
            if checked['video_codec']!='h264' or abs(checked['duration']-meta['duration'])>.15:
                raise Problem('Не вдалося перевірити сумісний перегляд.')
            if short_audio:
                with wave.open(str(audio_temporary),'rb') as audio:
                    if audio.getnchannels()!=2 or audio.getframerate()!=48000 or abs(audio.getnframes()/48000-meta['duration'])>.025:
                        raise Problem('Не вдалося перевірити звук перегляду.')
            with self.lock:
                if self.stop.is_set():raise Problem('Підготовку перегляду перервано.')
                temporary.replace(self.store.file(id,'previews'))
                audio=self.store.path/'previews'/(id+'.wav')
                if short_audio:audio_temporary.replace(audio)
                else:audio.unlink(missing_ok=True)
                self.store.execute("UPDATE previews SET status='ready',progress=100,error='' WHERE id=?",(id,))
        except Exception as exc:
            self.store.execute('UPDATE previews SET status=?,error=? WHERE id=?',('queued' if self.stop.is_set() else 'error',redact(exc),id))
        finally:
            with self.lock:
                if self.active_opt and self.active_opt[0]==id:self.active_opt=None
            temporary.unlink(missing_ok=True)
            audio_temporary.unlink(missing_ok=True)

    def assert_ready(self, id):
        row = self.store.media(id)
        file = self.store.file(id,'optimized')
        if row['status'] != 'ready' or row['verified'] != PROFILE_VERSION or not file.exists():
            raise Problem('Спочатку оптимізуй відео та дочекайся успішної перевірки.',409)
        if file.stat().st_size != row['optimized_size'] or file.stat().st_mtime_ns != row['mtime']:
            self.store.execute("UPDATE media SET status='error',verified=0,error='Оптимізований файл змінився. Потрібна нова перевірка.' WHERE id=?",(id,))
            raise Problem('Файл змінився. Потрібна повторна оптимізація.',409)
        return row

    def assert_stream_ready(self, id):
        row = self.assert_ready(id)
        bitrate = json.loads(row['optimized_meta']).get('bitrate', 0)
        if bitrate < MIN_STREAM_BITRATE:
            raise Problem(f'Бітрейт відео {bitrate / 1000:.0f} Кбіт/с. Для запуску потрібно щонайменше 23 500 Кбіт/с.', 409)
        return row

    def save_stream(self, body, id=None):
        with self.lock:
            previous = self.store.one('SELECT * FROM streams WHERE id=?',(id,)) if id else None
            if id and not previous:
                raise Problem('Трансляцію не знайдено.',404)
            if previous and previous['desired']:
                media_id = body.get('media_id', '')
                self.assert_stream_ready(media_id)
                if media_id == previous['media_id']:
                    return {'id': id, 'switching': False}
                self.store.execute("UPDATE streams SET media_id=?,status='starting',error='',attempts=0,next_retry=0 WHERE id=?", (media_id, id))
                process = self.processes.pop(id, None)
                if process:
                    self.terminate(process)
                self.runtime.pop(id, None)
                self.store.event(f'Заміна відео трансляції: {previous["name"]}')
                self.reconcile_streams()
                return {'id': id, 'switching': True}
            name = clean_name(body.get('name',''),100)
            media_id = body.get('media_id','')
            self.assert_stream_ready(media_id)
            server = body.get('server','rtmps://a.rtmps.youtube.com/live2')
            key = body.get('key','') or (previous['key'] if previous else '')
            validate_destination(server,key)
            id = id or secrets.token_hex(16)
            self.store.execute('INSERT INTO streams(id,name,media_id,server,key,created) VALUES(?,?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET name=excluded.name,media_id=excluded.media_id,server=excluded.server,key=excluded.key,error=\'\'',(id,name,media_id,server,key,time.time()))
            self.store.event(f'Збережено налаштування трансляції: {name}')
        return {'id':id}

    def stream_action(self,id,action):
        with self.lock:
            row = self.store.one('SELECT * FROM streams WHERE id=?',(id,))
            if not row:
                raise Problem('Трансляцію не знайдено.',404)
            if action == 'start':
                self.network_probe_cancel.set()
                self.assert_stream_ready(row['media_id'])
                validate_destination(row['server'],row['key'])
                duplicates = self.store.one('SELECT id FROM streams WHERE desired=1 AND key=? AND id!=?',(row['key'],id))
                if duplicates:
                    raise Problem('Інша трансляція вже використовує цей ключ YouTube.',409)
                if not row['desired']:
                    self.store.execute("UPDATE streams SET desired=1,status='starting',error='',attempts=0,next_retry=0,started=? WHERE id=?",(time.time(),id))
                    self.store.event(f'Запуск трансляції: {row["name"]}')
            elif action == 'stop':
                self.store.execute("UPDATE streams SET desired=0,status='stopped',error='',attempts=0 WHERE id=?",(id,))
                process = self.processes.pop(id,None)
                if process:
                    self.terminate(process)
                self.runtime.pop(id,None)
                self.store.event(f'Трансляцію зупинено: {row["name"]}')
            else:
                raise Problem('Невідома дія.')
        return {'ok':True}

    def stream_command(self,row):
        destination = validate_destination(row['server'],row['key'])
        return [self.ffmpeg,'-nostdin','-hide_banner','-v','warning','-re','-readrate_initial_burst','10','-readrate_catchup','2','-stream_loop','-1',
                '-protocol_whitelist','file,pipe','-i',str(self.store.file(row['media_id'],'optimized')),
                '-map','0:v:0','-map','0:a:0','-c','copy','-rw_timeout','15000000',
                '-tls_verify','1','-ca_file','/etc/ssl/certs/ca-certificates.crt',
                '-flvflags','no_duration_filesize','-progress','pipe:1','-f','flv',destination]

    def stream_reader(self,id,process):
        try:
            for line in process.stdout:
                key,_,value = line.strip().partition('=')
                if key == 'out_time_us':
                    try:
                        seconds = int(value)/1e6
                        with self.lock:
                            if self.processes.get(id) is process:
                                self.runtime[id] = {'seconds':seconds,'last_progress':time.time()}
                                if seconds > 0:
                                    self.store.execute("UPDATE streams SET status='sending',error='',attempts=0 WHERE id=? AND desired=1",(id,))
                    except ValueError:
                        pass
        finally:
            process.stdout.close()

    def reconcile_streams(self):
        with self.lock:
            now = time.time()
            for row in self.store.all('SELECT * FROM streams WHERE desired=1'):
                id = row['id']
                process = self.processes.get(id)
                if process and process.poll() is None:
                    stamp = self.runtime.get(id,{}).get('last_progress',now)
                    if now-stamp > 90:
                        self.terminate(process)
                    continue
                if process:
                    self.processes.pop(id,None)
                    logfile = self.store.path / 'temporary' / (id+'.stream.err')
                    error = redact(tail(logfile,3000)) if logfile.exists() else 'З’єднання перервано.'
                    delay = min(300,5*2**min(row['attempts'],6))
                    self.store.execute("UPDATE streams SET status='reconnecting',error=?,attempts=attempts+1,next_retry=? WHERE id=?",(error,now+delay,id))
                    self.store.event(f'Перепідключення трансляції {row["name"]} через {delay} с.','warning')
                    continue
                if row['next_retry'] > now:
                    continue
                try:
                    self.assert_stream_ready(row['media_id'])
                    with (self.store.path / 'temporary' / (id+'.stream.err')).open('w') as error:
                        process = subprocess.Popen(self.stream_command(row),stdout=subprocess.PIPE,stderr=error,text=True)
                    self.processes[id] = process
                    self.runtime[id] = {'seconds':0,'last_progress':now}
                    self.store.execute("UPDATE streams SET status='connecting' WHERE id=?",(id,))
                    threading.Thread(target=self.stream_reader,args=(id,process),daemon=True).start()
                except Exception as exc:
                    self.store.execute("UPDATE streams SET status='error',desired=0,error=? WHERE id=?",(redact(exc),id))

    def sample_network(self,now,boot,rx,tx):
        with self.store.lock:
            last = self.store.setting('network_last')
            if self.store.setting('network_since') is None:
                self.store.set('network_since',now)
            gap = bool(last and (last['boot'] != boot or rx < last['rx'] or tx < last['tx']))
            drx = max(0,rx-last['rx']) if last and not gap else (rx if gap else 0)
            dtx = max(0,tx-last['tx']) if last and not gap else (tx if gap else 0)
            elapsed = max(1,now-last['ts']) if last else 1
            with self.store.db:
                self.store.db.execute('INSERT OR REPLACE INTO net VALUES(?,?,?,?)',(now,drx,dtx,int(gap)))
                self.store.db.execute('INSERT OR REPLACE INTO settings VALUES(?,?)',('network_last',json.dumps(dict(ts=now,boot=boot,rx=rx,tx=tx))))
                self.store.db.execute('DELETE FROM net WHERE ts<?',(now-32*86400,))
        return drx/elapsed,dtx/elapsed

    def network_probe_idle(self):
        m=self.metrics
        return (not self.stop.is_set() and not self.active_opt
                and not self.store.one('SELECT id FROM streams WHERE desired=1')
                and not self.store.one("SELECT id FROM media WHERE status IN ('uploading','analyzing','queued','optimizing','verifying')")
                and not self.store.one("SELECT id FROM previews WHERE status IN ('queued','working')")
                and isinstance(m.get('cpu'),(int,float)) and m['cpu'] < 50
                and all(isinstance(m.get(key),(int,float)) and 0 <= m[key] < 125000
                        for key in ('rx_per_second','tx_per_second'))
                and 0 <= time.time()-m.get('network_sampled_at',0) <= 30)

    def request_network_probe(self):
        with self.lock:
            if not self.network_probe_enabled:
                raise Problem('Автоматичний замір недоступний у локальному перегляді.',409)
            if self.network_probe_status in ('running','queued'):
                return {'ok':True,'status':self.network_probe_status}
            if self.store.one('SELECT id FROM streams WHERE desired=1'):
                raise Problem('Зупини трансляції перед повторним заміром швидкості.',409)
            attempted=self.store.setting('network_probe_attempted',0)
            if time.time()-attempted < 300:
                raise Problem('Повторний замір доступний через п’ять хвилин після попереднього.',429)
            self.network_probe_status='queued'
            self.network_probe_requested.set()
            return {'ok':True,'status':'queued'}

    def run_network_probe(self):
        with self.lock:
            if not self.network_probe_enabled:return False
            if not self.network_probe_idle():
                self.network_probe_status='waiting'
                return False
            self.network_probe_cancel.clear()
            self.network_probe_requested.clear()
            self.network_probe_status='running'
            self.network_probe_error=''
        try:
            self.store.set('network_probe_attempted',time.time())
            result=measure_network(lambda:self.stop.is_set() or self.network_probe_cancel.is_set())
            with self.lock:
                if self.stop.is_set() or self.network_probe_cancel.is_set():raise ProbeCancelled()
                result['measured_at']=time.time()
                self.store.set('network_probe',result)
                self.network_probe_status='ready'
            return True
        except ProbeCancelled:
            self.network_probe_status='waiting'
        except Exception as error:
            # Keep the previous successful estimate. Never invent a capacity.
            self.network_probe_status='error'
            self.network_probe_error=redact(f'{type(error).__name__}: {error}')[:180]
            try:self.store.event('Замір швидкості не завершився: '+self.network_probe_error,'error')
            except Exception:pass
        return False

    def network_worker(self):
        next_check=time.time()+60
        while not self.stop.wait(2):
            now=time.time()
            if now < next_check and not self.network_probe_requested.is_set():continue
            next_check=now+60
            attempted=self.store.setting('network_probe_attempted',0)
            if self.network_probe_requested.is_set() or now-attempted >= PROBE_INTERVAL:
                self.run_network_probe()

    def monitor(self):
        psutil.cpu_percent()
        last_sample = 0
        bootfile = Path('/proc/sys/kernel/random/boot_id')
        boot = bootfile.read_text().strip() if bootfile.exists() else str(psutil.boot_time())
        while not self.stop.is_set():
            try:
                now = time.time()
                mem,swap,disk = psutil.virtual_memory(),psutil.swap_memory(),shutil.disk_usage(self.store.path)
                network = psutil.net_io_counters(pernic=True).get(self.interface)
                if now-last_sample >= 10 and network:
                    rx,tx = self.sample_network(now,boot,network.bytes_recv,network.bytes_sent)
                    self.metrics.update(rx_per_second=rx if last_sample else None,
                                        tx_per_second=tx if last_sample else None,
                                        network_sampled_at=now)
                    last_sample = now
                self.metrics.update(cpu=psutil.cpu_percent(),cores=psutil.cpu_count(),
                                    ram_total=mem.total,ram_used=mem.total-mem.available,ram_available=mem.available,
                                    swap_used=swap.used,swap_total=swap.total,disk_total=disk.total,disk_used=disk.used,
                                    disk_free=disk.free,uptime=now-psutil.boot_time(),sampled_at=now)
                self.reconcile_streams()
            except Exception:
                # One unavailable sensor must not stop stream supervision.
                self.metrics['sensor_error'] = True
            self.stop.wait(2)

    def state(self):
        media = self.store.all("SELECT media.*,COALESCE(previews.status,'') AS preview_status FROM media LEFT JOIN previews ON media.id=previews.id ORDER BY media.created DESC")
        for row in media:
            row['meta'] = json.loads(row['meta'])
            row['optimized_meta'] = json.loads(row['optimized_meta'])
            row.pop('mtime',None)
            row.pop('sha256',None)
        streams = self.store.all('SELECT id,name,media_id,server,desired,status,error,created,started,attempts,next_retry FROM streams ORDER BY created')
        for row in streams:
            row['has_key'] = True
            row.update(self.runtime.get(row['id'],{}))
        now = time.time()
        traffic = self.store.one('SELECT COALESCE(SUM(rx),0) rx,COALESCE(SUM(tx),0) tx,COALESCE(SUM(gap),0) gaps FROM net WHERE ts>=?',(now-PERIOD,))
        traffic.update(since=self.store.setting('network_since',now),interface=self.interface,period_days=30,quota_tb=self.store.setting('quota_tb',None))
        traffic['daily'] = self.store.all('SELECT CAST(ts/86400 AS INTEGER)*86400 AS day,SUM(rx) rx,SUM(tx) tx FROM net WHERE ts>=? GROUP BY day ORDER BY day',(now-PERIOD,))
        probe=self.store.setting('network_probe',None)
        return dict(media=media,streams=streams,metrics=dict(self.metrics),traffic=traffic,
                    events=self.store.all('SELECT * FROM events ORDER BY id DESC LIMIT 60'),
                    settings=dict(quota_tb=traffic['quota_tb']),
                    network_probe=dict(status=self.network_probe_status,result=probe,
                                       max_age=PROBE_MAX_AGE,max_bytes=PROBE_MAX_BYTES,
                                       error=self.network_probe_error),
                    version='1.4.0',now=now)

    def delete_media(self,id):
        with self.lock,self.store.lock:
            row = self.store.media(id)
            if row['status'] in ('analyzing','queued','optimizing','verifying','cancelling'):
                raise Problem('Спочатку дочекайся завершення або скасуй оптимізацію.',409)
            if self.store.one("SELECT id FROM previews WHERE id=? AND status='working'",(id,)):
                raise Problem('Дочекайся підготовки перегляду.',409)
            if self.store.one('SELECT id FROM streams WHERE media_id=?',(id,)):
                raise Problem('Відео використовується в налаштуваннях трансляції. Спочатку зміни або видали її.',409)
            for kind in ('originals','optimized','thumbs','temporary','previews'):
                self.store.file(id,kind).unlink(missing_ok=True)
            (self.store.path/'previews'/(id+'.wav')).unlink(missing_ok=True)
            self.store.execute('DELETE FROM media WHERE id=?',(id,))
            self.store.event('Відео видалено: '+row['name'])


class HTTPServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True


def handler(panel):
    class Handler(BaseHTTPRequestHandler):
        protocol_version = 'HTTP/1.1'

        def setup(self):
            super().setup()
            self.connection.settimeout(90)

        def log_message(self,*args):
            pass

        def reply(self,status,body=b'',content_type='application/json',extra=None):
            if isinstance(body,dict):
                body = json.dumps(body,ensure_ascii=False).encode()
            self.send_response(status)
            for key,value in {'Content-Type':content_type,'Content-Length':str(len(body)),
                              'Cache-Control':'no-store','X-Content-Type-Options':'nosniff',
                              'Referrer-Policy':'same-origin','X-Frame-Options':'DENY',
                              'Content-Security-Policy':"default-src 'self'; img-src 'self' blob:; style-src 'self' 'unsafe-inline'; script-src 'self'; connect-src 'self'; media-src 'self' blob:; frame-ancestors 'none'; base-uri 'self'; form-action 'self'",**(extra or {})}.items():
                self.send_header(key,value)
            self.end_headers()
            if self.command != 'HEAD':
                self.wfile.write(body)

        def body(self,maximum=65536):
            try:
                if self.headers.get('Transfer-Encoding'):
                    raise ValueError()
                length = int(self.headers.get('Content-Length','0'))
                if not 0 < length <= maximum:
                    raise ValueError()
            except ValueError:
                raise Problem('Неправильний розмір запиту.',413)
            data = self.rfile.read(length)
            if len(data) != length:
                raise Problem('Завантаження перерване.',400)
            return data

        def json_body(self):
            try:
                data = json.loads(self.body())
                if not isinstance(data,dict):
                    raise ValueError()
                return data
            except (ValueError,UnicodeError):
                raise Problem('Неправильний формат запиту.')

        def dispatch(self):
            parsed = urlsplit(self.path)
            if not parsed.path.startswith(panel.base):
                raise Problem('Сторінку не знайдено.',404)
            path = unquote(parsed.path[len(panel.base):])
            session = panel.session(self.headers.get('Cookie'))
            public = path in STATIC_TYPES or path=='login' or (path == '' and not session)
            upload_route = ((path == 'api/uploads' and self.command == 'POST') or
                            (self.command == 'PUT' and re.fullmatch(r'api/media/[a-f0-9]{32}/chunk', path)) or
                            (self.command == 'POST' and re.fullmatch(r'api/media/[a-f0-9]{32}/complete', path)) or
                            (self.command == 'GET' and re.fullmatch(r'api/media/[a-f0-9]{32}/upload', path)))
            upload_token = panel.store.setting('upload_token_digest') if upload_route and self.headers.get('Authorization','').startswith('Bearer ') else None
            api_upload = bool(upload_token and hmac.compare_digest(upload_token, hashlib.sha256(self.headers['Authorization'][7:].encode()).hexdigest()))
            if self.command not in ('GET','HEAD') and not api_upload:
                if self.headers.get('Origin') != panel.origin:
                    raise Problem('Запит з іншого сайту заблоковано.',403)
                if path != 'api/login' and (not session or not hmac.compare_digest(self.headers.get('X-CSRF-Token',''),panel.csrf(session))):
                    raise Problem('Онови сторінку та увійди знову.',401 if not session else 403)
            if self.command in ('GET','HEAD'):
                if path in ('','login'):
                    return self.reply(200,(ROOT/'static'/'index.html').read_bytes(),'text/html; charset=utf-8')
                if path in STATIC_TYPES:
                    return self.reply(200,(ROOT/'static'/path).read_bytes(),STATIC_TYPES[path])
                if not session and not api_upload:
                    raise Problem('Потрібно увійти.',401)
                upload_match = re.fullmatch(r'api/media/([a-f0-9]{32})/upload', path)
                if upload_match:
                    row = panel.store.media(upload_match[1])
                    return self.reply(200, {'id': row['id'], 'status': row['status'], 'offset': row['received'], 'size': row['size']})
                if path == 'api/settings/upload-key':
                    encrypted = panel.store.setting('upload_token_encrypted')
                    if not encrypted:
                        return self.reply(200, {'key': None, 'configured': bool(panel.store.setting('upload_token_digest'))})
                    try:
                        cipher = Fernet(base64.urlsafe_b64encode(hashlib.sha256(panel.secret).digest()))
                        token = cipher.decrypt(encrypted.encode()).decode()
                    except (InvalidToken, ValueError, UnicodeError):
                        raise Problem('Не вдалося прочитати ключ.', 500)
                    return self.reply(200, {'key': token, 'configured': True})
                if path == 'api/state':
                    return self.reply(200,{**panel.state(),'csrf':panel.csrf(session)})
                match = re.fullmatch(r'media/([a-f0-9]{32})/(thumb|download|preview|watch|audio)',path)
                if match:
                    id,kind = match.groups()
                    row = panel.store.media(id)
                    if kind == 'download':
                        panel.assert_ready(id)
                    if kind in ('preview','audio'):
                        preview=panel.store.one('SELECT * FROM previews WHERE id=?',(id,))
                        if not preview or preview['status']!='ready':raise Problem('Перегляд ще готується.',409)
                        _,_,key=panel.preview_source(id)
                        if key!=preview['sourcekey']:raise Problem('Перегляд потрібно оновити.',409)
                        file=panel.store.path/'previews'/(id+'.wav') if kind=='audio' else panel.store.file(id,'previews')
                    elif kind=='watch':
                        _,file,_=panel.preview_source(id)
                    else:
                        file = panel.store.file(id,'thumbs' if kind == 'thumb' else 'optimized')
                    if not file.exists():
                        raise Problem('Файл ще не готовий.',404)
                    size = file.stat().st_size
                    start,end,status = 0,size-1,200
                    headers = {'Accept-Ranges':'bytes'}
                    byte_range = self.headers.get('Range')
                    if byte_range:
                        matched = re.fullmatch(r'bytes=(\d+)-(\d*)',byte_range)
                        if not matched:
                            raise Problem('Діапазон не підтримується.',416)
                        start = int(matched[1]); end = min(int(matched[2]) if matched[2] else size-1,size-1)
                        if start > end:
                            raise Problem('Діапазон поза файлом.',416)
                        status=206; headers['Content-Range']=f'bytes {start}-{end}/{size}'
                    if kind == 'download':
                        headers['Content-Disposition'] = 'attachment; filename="optimized-'+id+'.mp4"'
                    self.send_response(status)
                    for k,v in {'Content-Type':'image/jpeg' if kind == 'thumb' else 'audio/wav' if kind=='audio' else 'video/mp4',
                                'Content-Length':str(end-start+1),'Cache-Control':'no-store','X-Content-Type-Options':'nosniff',**headers}.items():
                        self.send_header(k,v)
                    self.end_headers()
                    if self.command != 'HEAD':
                        with file.open('rb') as source:
                            source.seek(start)
                            remaining=end-start+1
                            while remaining:
                                chunk=source.read(min(1024*1024,remaining))
                                if not chunk: break
                                self.wfile.write(chunk); remaining-=len(chunk)
                    return
                raise Problem('Сторінку не знайдено.',404)
            if path == 'api/login' and self.command == 'POST':
                body = self.json_body()
                cookie = panel.login(str(body.get('username','')),str(body.get('password','')),self.headers.get('X-Real-IP',self.client_address[0]))
                return self.reply(200,{'ok':True},extra={'Set-Cookie':cookie})
            if not session and not api_upload:
                raise Problem('Потрібно увійти.',401)
            match = re.fullmatch(r'api/streams/([a-f0-9]{32})/key', path)
            if match and self.command == 'POST':
                row = panel.store.one('SELECT key FROM streams WHERE id=?', (match[1],))
                if not row:
                    raise Problem('Трансляцію не знайдено.', 404)
                return self.reply(200, {'key': row['key']})
            if path == 'api/settings/upload-key' and self.command == 'POST':
                token = secrets.token_urlsafe(32)
                cipher = Fernet(base64.urlsafe_b64encode(hashlib.sha256(panel.secret).digest()))
                with panel.store.lock, panel.store.db:
                    for name, value in (('upload_token_digest', hashlib.sha256(token.encode()).hexdigest()),
                                        ('upload_token_encrypted', cipher.encrypt(token.encode()).decode())):
                        panel.store.db.execute('INSERT OR REPLACE INTO settings VALUES(?,?)', (name, json.dumps(value)))
                return self.reply(200, {'key': token})
            if path == 'api/logout' and self.command == 'POST':
                return self.reply(200,{'ok':True},extra={'Set-Cookie':f'multibot_desktop=; Path={panel.cookie_path}; Max-Age=0; HttpOnly; SameSite=Strict'})
            if path == 'api/uploads' and self.command == 'POST':
                return self.reply(201,panel.begin_upload(self.json_body()))
            match = re.fullmatch(r'api/media/([a-f0-9]{32})/(chunk|complete|optimize|cancel|preview)',path)
            if match:
                id,action=match.groups()
                if action == 'chunk' and self.command == 'PUT':
                    try: offset=int(self.headers.get('X-Upload-Offset','-1'))
                    except ValueError: raise Problem('Неправильна позиція файла.')
                    return self.reply(200,panel.upload_chunk(id,offset,self.body(CHUNK)))
                if self.command == 'POST':
                    if action == 'complete': return self.reply(200,panel.complete_upload(id, api_upload))
                    if action == 'preview': return self.reply(200,panel.request_preview(id))
                    if action == 'optimize': panel.queue_optimize(id,self.json_body().get('profile','balanced'))
                    elif action == 'cancel': panel.cancel_optimize(id)
                    else: raise Problem('Невідома дія.',404)
                    return self.reply(200,{'ok':True})
            match = re.fullmatch(r'api/media/([a-f0-9]{32})',path)
            if match and self.command == 'DELETE':
                panel.delete_media(match[1]); return self.reply(200,{'ok':True})
            if path == 'api/streams' and self.command == 'POST':
                return self.reply(201,panel.save_stream(self.json_body()))
            match = re.fullmatch(r'api/streams/([a-f0-9]{32})(?:/(start|stop))?',path)
            if match:
                id,action=match.groups()
                if self.command == 'POST' and action:
                    return self.reply(200,panel.stream_action(id,action))
                if self.command == 'PUT' and not action:
                    return self.reply(200,panel.save_stream(self.json_body(),id))
                if self.command == 'DELETE' and not action:
                    with panel.lock:
                        row=panel.store.one('SELECT * FROM streams WHERE id=?',(id,))
                        if row and row['desired']: raise Problem('Спочатку зупини трансляцію.',409)
                        panel.store.execute('DELETE FROM streams WHERE id=?',(id,))
                    return self.reply(200,{'ok':True})
            if path == 'api/settings' and self.command == 'PUT':
                values=self.json_body()
                if not isinstance(values,dict): raise Problem('Неправильний формат налаштувань.')
                rules={'quota_tb':(1000,'Вкажи ліміт трафіку в ТБ або залиш поле порожнім.')}
                changes={key:values[key] for key in rules if key in values}
                for key,value in changes.items():
                    maximum,message=rules[key]
                    if value is not None and (isinstance(value,bool) or not isinstance(value,(int,float)) or not math.isfinite(value) or not 0 < value <= maximum):
                        raise Problem(message)
                with panel.store.lock,panel.store.db:
                    for key,value in changes.items():
                        panel.store.db.execute('INSERT OR REPLACE INTO settings VALUES(?,?)',(key,json.dumps(value)))
                return self.reply(200,{'ok':True})
            if path == 'api/network/probe' and self.command == 'POST':
                return self.reply(202,panel.request_network_probe())
            raise Problem('Сторінку не знайдено.',404)

        def handle_request(self):
            try:
                self.dispatch()
            except Problem as exc:
                self.close_connection=True
                self.reply(exc.status,{'error':str(exc)},extra={'Connection':'close'})
            except (BrokenPipeError,ConnectionResetError,TimeoutError):
                self.close_connection=True
            except Exception:
                self.close_connection=True
                self.reply(500,{'error':'Внутрішня помилка. Спробуй ще раз.'},extra={'Connection':'close'})

        do_GET=do_HEAD=do_POST=do_PUT=do_DELETE=handle_request
    return Handler


def main():
    os.umask(0o077)
    credential=Path(os.environ.get('CREDENTIALS_DIRECTORY',''))/'auth.json'
    auth=json.loads(credential.read_text())
    panel=Panel(os.environ.get('PANEL_DATA','/var/lib/multibot-stream'),auth,
                os.environ.get('PANEL_BASE','/streams/'),os.environ.get('PANEL_ORIGIN','http://127.0.0.1:8090'),
                os.environ.get('PANEL_INTERFACE','eth0'),
                network_probe_enabled=os.environ.get('PANEL_NETWORK_PROBE','1')=='1')
    server=HTTPServer(('127.0.0.1',int(os.environ.get('PANEL_PORT','8090'))),handler(panel))
    panel.start_workers()
    def stop(*args):
        panel.shutdown()
        threading.Thread(target=server.shutdown,daemon=True).start()
    signal.signal(signal.SIGTERM,stop)
    signal.signal(signal.SIGINT,stop)
    try:
        server.serve_forever()
    finally:
        panel.shutdown()
        server.server_close()


if __name__=='__main__':
    main()
