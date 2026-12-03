import hashlib
import http.client
import json
import os
from pathlib import Path
import secrets
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import wave
from unittest.mock import patch,Mock

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from panel import Panel,Problem,HTTPServer,handler,inspect_video,optimize_command,compatible,validate_destination,PROFILE_VERSION,redact,keyframe_gap


def auth_config():
    salt=secrets.token_hex(16)
    return {'salt':salt,'secret':secrets.token_hex(32),'password_hash':hashlib.pbkdf2_hmac('sha256',b'test-password',bytes.fromhex(salt),200000).hex()}


class Base(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.auth=auth_config()
        self.panel=Panel(self.temp.name,self.auth)
        self.store=self.panel.store

    def tearDown(self):
        self.panel.shutdown()
        self.store.db.close()
        self.temp.cleanup()

    def ready(self):
        id=self.panel.begin_upload({'name':'clip.mp4','size':3})['id']
        self.panel.upload_chunk(id,0,b'abc')
        final=self.store.file(id,'optimized')
        final.write_bytes(b'optimized-test')
        meta={'width':3840,'height':2160,'fps':24,'duration':9,'bitrate':20_000_000,'video_codec':'hevc','audio_codec':'aac','pix_fmt':'yuv420p','audio_channels':2}
        self.store.execute("UPDATE media SET status='ready',meta=?,optimized_meta=?,verified=?,optimized_size=?,mtime=? WHERE id=?",(json.dumps(meta),json.dumps(meta),PROFILE_VERSION,final.stat().st_size,final.stat().st_mtime_ns,id))
        return id


class Authentication(Base):
    def test_correct_login_cookie(self):
        cookie=self.panel.login('admin','test-password','test')
        self.assertTrue(self.panel.session(cookie))
        self.assertIn('HttpOnly',cookie)
        self.assertIn('SameSite=Strict',cookie)

    def test_wrong_password(self):
        with self.assertRaises(Problem):self.panel.login('admin','bad','ip')

    def test_rate_limit(self):
        for _ in range(5):
            with self.assertRaises(Problem):self.panel.login('admin','bad','ip')
        with self.assertRaises(Problem) as ctx:self.panel.login('admin','test-password','ip')
        self.assertEqual(ctx.exception.status,429)

    def test_tampered_cookie(self):
        cookie=self.panel.login('admin','test-password','test')
        self.assertIsNone(self.panel.session(cookie.replace('multibot_desktop=','multibot_desktop=x')))

    def test_expired_cookie(self):
        value=f'{int(time.time())-1}.{secrets.token_hex(16)}'
        self.assertIsNone(self.panel.session('multibot_desktop='+value+'.'+self.panel.signature(value)))

    def test_future_cookie_rejected(self):
        value=f'{int(time.time())+90000}.{secrets.token_hex(16)}'
        self.assertIsNone(self.panel.session('multibot_desktop='+value+'.'+self.panel.signature(value)))

    def test_shared_cookie_path(self):
        panel=Panel(self.temp.name,self.auth,base='/private/streams/',origin='https://example.com')
        cookie=panel.login('admin','test-password','test')
        self.assertIn('Path=/private/',cookie)
        self.assertIn('Secure',cookie)
        panel.store.db.close()


class UploadAndGate(Base):
    def test_chunk_completion(self):
        id=self.panel.begin_upload({'name':'clip.mp4','size':6})['id']
        self.assertEqual(self.panel.upload_chunk(id,0,b'abc')['offset'],3)
        with self.assertRaises(Problem):self.panel.complete_upload(id)
        self.panel.upload_chunk(id,3,b'def')
        self.panel.complete_upload(id)
        self.assertEqual(self.store.file(id).read_bytes(),b'abcdef')
        self.assertEqual(self.store.media(id)['status'],'analyzing')

    def test_wrong_offset_cannot_duplicate(self):
        id=self.panel.begin_upload({'name':'clip','size':6})['id']
        self.panel.upload_chunk(id,0,b'abc')
        with self.assertRaises(Problem):self.panel.upload_chunk(id,0,b'abc')
        self.assertEqual(self.store.file(id).stat().st_size,3)

    def test_cannot_upload_over_size(self):
        id=self.panel.begin_upload({'name':'clip','size':2})['id']
        with self.assertRaises(Problem):self.panel.upload_chunk(id,0,b'abc')

    def test_name_path_sanitized(self):
        id=self.panel.begin_upload({'name':'../../etc/password','size':1})['id']
        self.assertEqual(self.store.media(id)['name'],'password')
        self.assertTrue(self.store.file(id).is_relative_to(Path(self.temp.name)))

    def test_huge_upload_rejected(self):
        with self.assertRaises(Problem):self.panel.begin_upload({'name':'clip','size':31*1024**3})

    def test_bool_upload_rejected(self):
        with self.assertRaises(Problem):self.panel.begin_upload({'name':'clip','size':True})

    def test_disk_reserve(self):
        with patch('panel.shutil.disk_usage',return_value=Mock(free=100)):
            with self.assertRaises(Problem):self.panel.begin_upload({'name':'clip','size':50})

    def test_traversal_id(self):
        with self.assertRaises(Problem):self.store.file('../secret')

    def test_unoptimized_gate(self):
        id=self.panel.begin_upload({'name':'clip','size':3})['id']
        with self.assertRaises(Problem):self.panel.save_stream({'name':'stream','media_id':id,'key':'test-key-123'})

    def test_modified_file_gate(self):
        id=self.ready();self.store.file(id,'optimized').write_bytes(b'changed')
        with self.assertRaises(Problem):self.panel.assert_ready(id)
        self.assertEqual(self.store.media(id)['verified'],0)

    def test_status_alone_cannot_pass(self):
        id=self.ready();self.store.execute('UPDATE media SET verified=0 WHERE id=?',(id,))
        with self.assertRaises(Problem):self.panel.assert_ready(id)

    def test_preview_requires_complete_media(self):
        id=self.panel.begin_upload({'name':'clip','size':3})['id']
        with self.assertRaises(Problem):self.panel.request_preview(id)

    def test_preview_queue_is_idempotent(self):
        id=self.ready()
        self.panel.request_preview(id);self.panel.request_preview(id)
        self.assertEqual(self.store.one('SELECT COUNT(*) n FROM previews')['n'],1)

    def test_delete_media_cascades_preview(self):
        id=self.ready();self.panel.request_preview(id)
        self.panel.delete_media(id)
        self.assertEqual(self.store.one('SELECT COUNT(*) n FROM previews')['n'],0)

    def test_delete_dependency_protected(self):
        id=self.ready();self.panel.save_stream({'name':'stream','media_id':id,'key':'test-key-123'})
        with self.assertRaises(Problem):self.panel.delete_media(id)

    def test_original_and_optimized_deleted_together(self):
        id=self.ready();self.panel.delete_media(id)
        self.assertFalse(self.store.file(id).exists());self.assertFalse(self.store.file(id,'optimized').exists())

    def test_invalid_profile(self):
        id=self.ready()
        with self.assertRaises(Problem):self.panel.queue_optimize(id,'anything')


class StreamRules(Base):
    def test_destination_allows_only_secure_youtube(self):
        self.assertEqual(validate_destination('rtmps://a.rtmps.youtube.com/live2','test-key-123'),'rtmps://a.rtmps.youtube.com/live2/test-key-123')

    def test_ssrf_and_injection_blocked(self):
        for host in ['rtmp://a.rtmps.youtube.com/live2','rtmps://127.0.0.1/live2','rtmps://a.rtmps.youtube.com.evil/live2','rtmps://a.rtmps.youtube.com:444/live2','rtmps://evil@a.rtmps.youtube.com/live2','rtmps://a.rtmps.youtube.com/live2?x=y']:
            with self.subTest(host=host),self.assertRaises(Problem):validate_destination(host,'test-key-123')
        with self.assertRaises(Problem):validate_destination('rtmps://a.rtmps.youtube.com/live2','x; rm -rf')

    def test_save_does_not_start(self):
        id=self.ready();sid=self.panel.save_stream({'name':'stream','media_id':id,'key':'test-key-123'})['id']
        self.assertEqual(self.store.one('SELECT desired FROM streams WHERE id=?',(sid,))['desired'],0)
        self.assertFalse(self.panel.processes)

    def test_double_start_idempotent(self):
        id=self.ready();sid=self.panel.save_stream({'name':'stream','media_id':id,'key':'test-key-123'})['id']
        self.panel.stream_action(sid,'start');started=self.store.one('SELECT started FROM streams WHERE id=?',(sid,))['started']
        self.panel.stream_action(sid,'start')
        self.assertEqual(self.store.one('SELECT started FROM streams WHERE id=?',(sid,))['started'],started)

    def test_duplicate_key_disallowed(self):
        id=self.ready()
        a=self.panel.save_stream({'name':'one','media_id':id,'key':'test-key-123'})['id']
        b=self.panel.save_stream({'name':'two','media_id':id,'key':'test-key-123'})['id']
        self.panel.stream_action(a,'start')
        with self.assertRaises(Problem):self.panel.stream_action(b,'start')

    def test_key_never_returned(self):
        id=self.ready();self.panel.save_stream({'name':'stream','media_id':id,'key':'unique-secret-key'})
        self.assertNotIn('unique-secret-key',json.dumps(self.panel.state()))

    def test_stream_copy_tls_and_loop(self):
        id=self.ready();sid=self.panel.save_stream({'name':'stream','media_id':id,'key':'test-key-123'})['id']
        cmd=self.panel.stream_command(self.store.one('SELECT * FROM streams WHERE id=?',(sid,)))
        self.assertEqual(cmd[cmd.index('-c')+1],'copy')
        self.assertEqual(cmd[cmd.index('-stream_loop')+1],'-1')
        self.assertEqual(cmd[cmd.index('-tls_verify')+1],'1')
        self.assertIn('-re',cmd)

    def test_edit_while_running_rejected(self):
        id=self.ready();body={'name':'stream','media_id':id,'key':'test-key-123'}
        sid=self.panel.save_stream(body)['id'];self.panel.stream_action(sid,'start')
        with self.assertRaises(Problem):self.panel.save_stream(body,sid)

    def test_stop_persists(self):
        id=self.ready();sid=self.panel.save_stream({'name':'stream','media_id':id,'key':'test-key-123'})['id']
        self.panel.stream_action(sid,'start');self.panel.stream_action(sid,'stop')
        self.assertEqual(self.store.one('SELECT desired FROM streams WHERE id=?',(sid,))['desired'],0)

    def test_log_redacts_destination(self):
        self.assertNotIn('my-key',redact('cannot open rtmps://a.rtmps.youtube.com/live2/my-key: failure'))


class Traffic(Base):
    def test_baseline_and_delta(self):
        self.panel.sample_network(100,'boot1',1000,2000)
        self.panel.sample_network(110,'boot1',1500,3000)
        state=self.panel.state()['traffic']
        self.assertEqual((state['rx'],state['tx']),(0,0)) # old timestamp outside rolling window
        row=self.store.one('SELECT SUM(rx) rx,SUM(tx) tx FROM net')
        self.assertEqual((row['rx'],row['tx']),(500,1000))

    def test_rolling_window(self):
        now=time.time()
        self.store.execute('INSERT INTO net VALUES(?,?,?,0)',(now-31*86400,100,200))
        self.store.execute('INSERT INTO net VALUES(?,?,?,0)',(now-29*86400,10,20))
        t=self.panel.state()['traffic'];self.assertEqual(t['rx'],10);self.assertEqual(t['tx'],20)

    def test_restart_preserves_counter(self):
        now=time.time();self.panel.sample_network(now-10,'boot',100,200)
        second=Panel(self.temp.name,self.auth)
        second.sample_network(now,'boot',150,260)
        t=second.state()['traffic'];self.assertEqual((t['rx'],t['tx']),(50,60))
        second.store.db.close()

    def test_reboot_counter_reset_is_visible(self):
        now=time.time();self.panel.sample_network(now-10,'boot1',1000,2000)
        self.panel.sample_network(now,'boot2',50,60)
        t=self.panel.state()['traffic'];self.assertEqual(t['gaps'],1);self.assertEqual((t['rx'],t['tx']),(50,60))

    def test_no_negative_counter(self):
        now=time.time();self.panel.sample_network(now-10,'boot',1000,2000)
        self.panel.sample_network(now,'boot',1,2)
        t=self.panel.state()['traffic'];self.assertGreaterEqual(t['rx'],0);self.assertEqual(t['gaps'],1)


class HTTP(Base):
    def setUp(self):
        super().setUp()
        self.http=HTTPServer(('127.0.0.1',0),handler(self.panel))
        self.thread=threading.Thread(target=self.http.serve_forever,daemon=True);self.thread.start()
        self.cookie=self.panel.login('admin','test-password','local').split(';')[0]
        self.csrf=self.panel.csrf(self.panel.session(self.cookie))

    def tearDown(self):
        self.http.shutdown();self.http.server_close();self.thread.join();super().tearDown()

    def request(self,method,path,body=None,auth=True,headers=None):
        connection=http.client.HTTPConnection('127.0.0.1',self.http.server_port)
        hd={'Origin':self.panel.origin,'Content-Type':'application/json','X-CSRF-Token':self.csrf}
        if auth:hd['Cookie']=self.cookie
        hd.update(headers or {})
        if isinstance(body,dict):body=json.dumps(body)
        connection.request(method,'/streams/'+path,body,hd)
        response=connection.getresponse();data=response.read();status=response.status;rh=dict(response.getheaders());connection.close()
        return status,data,rh

    def test_api_requires_auth(self):
        self.assertEqual(self.request('GET','api/state',auth=False)[0],401)

    def test_ui_and_static_accessible(self):
        for path in ('','app.js','preview-audio.js','style.css'):
            self.assertEqual(self.request('GET',path,auth=False)[0],200)

    def test_csrf_required(self):
        self.assertEqual(self.request('POST','api/uploads',{'name':'clip','size':3},headers={'X-CSRF-Token':''})[0],403)

    def test_cross_origin_rejected(self):
        self.assertEqual(self.request('POST','api/uploads',{'name':'clip','size':3},headers={'Origin':'https://evil.test'})[0],403)

    def test_state_token(self):
        status,data,_=self.request('GET','api/state');self.assertEqual(status,200)
        self.assertEqual(json.loads(data)['csrf'],self.csrf)

    def test_download_unauthenticated_blocked(self):
        id=self.ready();self.assertEqual(self.request('GET','media/'+id+'/download',auth=False)[0],401)

    def test_preview_unauthenticated_blocked(self):
        id=self.ready();self.assertEqual(self.request('GET','media/'+id+'/preview',auth=False)[0],401)

    def test_audio_preview_unauthenticated_blocked(self):
        id=self.ready();self.assertEqual(self.request('GET','media/'+id+'/audio',auth=False)[0],401)

    def test_audio_preview_requires_matching_source_and_supports_range(self):
        id=self.ready()
        _,_,key=self.panel.preview_source(id)
        self.store.execute('INSERT INTO previews(id,sourcekey,status) VALUES(?,?,?)',(id,key,'ready'))
        audio=self.store.path/'previews'/(id+'.wav');audio.write_bytes(b'RIFFtest-audio')
        status,body,headers=self.request('GET','media/'+id+'/audio',headers={'Range':'bytes=4-7'})
        self.assertEqual(status,206);self.assertEqual(body,b'test')
        self.assertEqual(headers['Content-Type'],'audio/wav')
        self.store.execute('UPDATE previews SET sourcekey=? WHERE id=?',('old',id))
        self.assertEqual(self.request('GET','media/'+id+'/audio')[0],409)

    def test_watch_original_range(self):
        id=self.ready();status,data,_=self.request('GET','media/'+id+'/watch',headers={'Range':'bytes=0-3'})
        self.assertEqual(status,206);self.assertEqual(data,b'opti')

    def test_download_range(self):
        id=self.ready();status,data,headers=self.request('GET','media/'+id+'/download',headers={'Range':'bytes=0-3'})
        self.assertEqual(status,206);self.assertEqual(data,b'opti');self.assertIn('Content-Range',headers)

    def test_bad_range(self):
        id=self.ready();self.assertEqual(self.request('GET','media/'+id+'/download',headers={'Range':'bytes=999-1000'})[0],416)

    def test_invalid_json(self):
        self.assertEqual(self.request('POST','api/uploads','not-json')[0],400)

    def test_quota_invalid(self):
        self.assertEqual(self.request('PUT','api/settings',{'quota_tb':-1})[0],400)

    def test_quota_persisted(self):
        self.assertEqual(self.request('PUT','api/settings',{'quota_tb':10})[0],200)
        self.assertEqual(self.panel.state()['settings']['quota_tb'],10)

    def test_network_probe_requires_auth(self):
        self.assertEqual(self.request('POST','api/network/probe',auth=False)[0],401)

    def test_network_probe_requires_csrf(self):
        self.assertEqual(self.request('POST','api/network/probe',headers={'X-CSRF-Token':''})[0],403)

    def test_network_probe_disabled_for_test_preview(self):
        self.assertEqual(self.request('POST','api/network/probe')[0],409)

    def test_network_probe_queue_preserves_quota(self):
        self.panel.network_probe_enabled=True
        self.store.set('quota_tb',5)
        self.assertEqual(self.request('POST','api/network/probe')[0],202)
        self.assertTrue(self.panel.network_probe_requested.is_set())
        self.assertEqual(self.panel.state()['settings']['quota_tb'],5)

    def test_network_probe_initially_unknown(self):
        self.assertIsNone(self.panel.state()['network_probe']['result'])

    def test_settings_requires_object(self):
        self.assertEqual(self.request('PUT','api/settings','[]')[0],400)

    def test_no_arbitrary_static_file(self):
        self.assertEqual(self.request('GET','../panel.py')[0],404)

    def test_security_headers(self):
        _,_,headers=self.request('GET','')
        self.assertEqual(headers['X-Content-Type-Options'],'nosniff')
        self.assertIn("script-src 'self'",headers['Content-Security-Policy'])


class EncodeRules(unittest.TestCase):
    def test_preserves_dimensions_and_fps_no_scale_filter(self):
        meta={'width':3840,'height':2160,'fps':24,'duration':9,'audio_codec':'aac'}
        cmd=optimize_command('/safe/in','/safe/out',meta,'balanced')
        self.assertNotIn('-vf',cmd);self.assertNotIn('-s',cmd);self.assertNotIn('-r',cmd)
        self.assertEqual(cmd[cmd.index('-maxrate')+1],'23500000')
        self.assertIn('pools=1:frame-threads=1',cmd[cmd.index('-x265-params')+1])

    def test_adds_silent_audio_if_missing(self):
        cmd=optimize_command('in','out',{'width':320,'height':180,'fps':24,'duration':2,'audio_codec':None},'balanced')
        self.assertIn('anullsrc=r=44100:cl=stereo',cmd)

    def test_profiles_differ(self):
        meta={'width':320,'height':180,'fps':24,'duration':2,'audio_codec':'aac'}
        a=optimize_command('in','out',meta,'balanced');b=optimize_command('in','out',meta,'compact')
        self.assertNotEqual(a[a.index('-crf')+1],b[b.index('-crf')+1])

    @unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'),'FFmpeg required')
    def test_real_video_end_to_end(self):
        with tempfile.TemporaryDirectory() as directory:
            src=Path(directory)/'input.mp4'
            subprocess.run(['ffmpeg','-v','error','-f','lavfi','-i','testsrc2=s=320x180:r=24:d=2','-f','lavfi','-i','sine=frequency=440:duration=2','-c:v','libx264','-c:a','aac','-shortest',str(src)],check=True,capture_output=True)
            panel=Panel(Path(directory)/'data',auth_config())
            id=panel.begin_upload({'name':'test.mp4','size':src.stat().st_size})['id']
            panel.upload_chunk(id,0,src.read_bytes());panel.complete_upload(id)
            panel.analyze(panel.store.media(id));panel.queue_optimize(id,'balanced');panel.optimize(panel.store.media(id))
            row=panel.store.media(id)
            self.assertEqual(row['status'],'ready',row['error'])
            output=inspect_video(panel.store.file(id,'optimized'))
            self.assertEqual((output['width'],output['height'],output['fps']),(320,180,24))
            self.assertTrue(compatible(output,keyframe_gap(panel.store.file(id,'optimized'))))
            self.assertTrue(panel.store.file(id).exists())
            preview=panel.request_preview(id)
            self.assertEqual(preview['status'],'queued')
            panel.make_preview(id)
            self.assertEqual(panel.request_preview(id)['status'],'ready')
            proxy=inspect_video(panel.store.file(id,'previews'))
            self.assertEqual(proxy['video_codec'],'h264')
            self.assertEqual((proxy['width'],proxy['height']),(320,180))
            self.assertAlmostEqual(proxy['duration'],2,delta=.15)
            self.assertEqual(panel.request_preview(id)['audio_url'],f'media/{id}/audio')
            with wave.open(str(panel.store.path/'previews'/(id+'.wav')),'rb') as audio:
                self.assertEqual(audio.getframerate(),48000)
                self.assertEqual(audio.getnframes(),96000)
                frames=audio.readframes(audio.getnframes())
            self.assertNotEqual(frames[-4800:],bytes(4800))
            # Exercise the real stream supervisor against a local null sink.
            # The production RTMPS destination is never contacted by tests.
            sid=panel.save_stream({'name':'Local transport QA','media_id':id,'key':'test-only-key'})['id']
            local_command=['ffmpeg','-nostdin','-v','error','-re','-stream_loop','-1',
                           '-i',str(panel.store.file(id,'optimized')),'-map','0:v:0','-map','0:a:0',
                           '-c','copy','-progress','pipe:1','-f','null','-']
            with patch.object(panel,'stream_command',return_value=local_command):
                panel.stream_action(sid,'start');panel.reconcile_streams()
                first=panel.processes[sid]
                deadline=time.monotonic()+8
                while time.monotonic()<deadline:
                    if panel.store.one('SELECT status FROM streams WHERE id=?',(sid,))['status']=='sending':break
                    time.sleep(.1)
                self.assertEqual(panel.store.one('SELECT status FROM streams WHERE id=?',(sid,))['status'],'sending')
                panel.reconcile_streams()
                self.assertIs(panel.processes[sid],first)
                panel.terminate(first);panel.reconcile_streams()
                self.assertEqual(panel.store.one('SELECT status FROM streams WHERE id=?',(sid,))['status'],'reconnecting')
                panel.store.execute('UPDATE streams SET next_retry=0 WHERE id=?',(sid,))
                panel.reconcile_streams()
                self.assertIsNot(panel.processes[sid],first)
                second=panel.processes[sid]
                panel.stream_action(sid,'stop')
                self.assertIsNotNone(second.poll())
                self.assertEqual(panel.store.one('SELECT desired FROM streams WHERE id=?',(sid,))['desired'],0)
                time.sleep(.1)
            panel.shutdown()
            panel.store.db.close()


if __name__=='__main__':unittest.main()
