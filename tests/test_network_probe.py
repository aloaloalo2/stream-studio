import sys
from pathlib import Path
import tempfile
import threading
import time
import unittest
from unittest.mock import Mock,patch
from urllib.parse import parse_qs,urlsplit

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from panel import Panel,Problem
from network_probe import measure_network,ProbeCancelled,PROBE_MAX_BYTES


class FakeClock:
    now=0
    def __call__(self):return self.now
    def pause(self,seconds):self.now+=seconds


class FakeResponse:
    status=200
    def __init__(self,size,clock,rate):self.left=size;self.clock=clock;self.rate=rate
    def read(self,size):
        size=min(size,self.left);self.left-=size;self.clock.now+=size/self.rate
        return b'0'*size


class FakeConnection:
    def __init__(self,clock,rate=1024**2):
        self.clock=clock;self.rate=rate;self.size=0;self.upload=False;self.closed=False;self.calls=[]
    def request(self,method,path,headers):
        self.calls.append(self.clock.now);self.upload=False;self.size=int(parse_qs(urlsplit(path).query)['bytes'][0])
    def getresponse(self):return FakeResponse(0 if self.upload else self.size,self.clock,self.rate)
    def putrequest(self,method,path,**kwargs):self.calls.append(self.clock.now);self.upload=True
    def putheader(self,name,value):pass
    def endheaders(self):pass
    def send(self,chunk):self.clock.now+=len(chunk)/self.rate
    def close(self):self.closed=True


class ProbeTransfers(unittest.TestCase):
    def test_separate_directions_and_connection_closed(self):
        clock=FakeClock();connection=FakeConnection(clock)
        def factory(host,timeout):
            self.assertEqual(host,'speed.cloudflare.com');self.assertEqual(timeout,4)
            return connection
        result=measure_network(lambda:False,factory,clock,clock.pause)
        self.assertAlmostEqual(result['tx_mbps'],8.388608)
        self.assertAlmostEqual(result['rx_mbps'],8.388608)
        self.assertLessEqual(result['payload_bytes'],PROBE_MAX_BYTES)
        self.assertTrue(connection.closed)

    def test_fast_connection_payload_budget(self):
        clock=FakeClock();connection=FakeConnection(clock,100*1024**2)
        result=measure_network(lambda:False,lambda *a,**k:connection,clock,clock.pause)
        self.assertEqual(result['payload_bytes'],PROBE_MAX_BYTES)
        self.assertAlmostEqual(result['tx_mbps'],838.8608)
        self.assertTrue(connection.closed)
        self.assertTrue(all(b-a>=0.249999 for a,b in zip(connection.calls,connection.calls[1:])))

    def test_cancel_stops_transfers_and_closes_connection(self):
        clock=FakeClock();connection=FakeConnection(clock)
        with self.assertRaises(ProbeCancelled):
            measure_network(lambda:clock.now>0.05,lambda *a,**k:connection,clock,clock.pause)
        self.assertTrue(connection.closed)

    def test_http_failure_closes_connection(self):
        clock=FakeClock();connection=FakeConnection(clock)
        response=FakeResponse(0,clock,1);response.status=503
        connection.getresponse=lambda:response
        with self.assertRaisesRegex(ValueError,'HTTP 503'):measure_network(lambda:False,lambda *a,**k:connection,clock,clock.pause)
        self.assertTrue(connection.closed)

    def test_deadline_stops_slow_connection(self):
        clock=FakeClock();connection=FakeConnection(clock,4096)
        with self.assertRaises(TimeoutError):measure_network(lambda:False,lambda *a,**k:connection,clock,clock.pause)
        self.assertTrue(connection.closed)

    def test_larger_size_rejected_preserves_valid_smaller_sample(self):
        clock=FakeClock();first=FakeConnection(clock,100*1024**2);second=FakeConnection(clock,100*1024**2)
        original=first.getresponse
        def response():
            result=original()
            if first.size==25_000_000:result.status=403
            return result
        first.getresponse=response
        connections=iter([first,second])
        result=measure_network(lambda:False,lambda *a,**k:next(connections),clock,clock.pause)
        self.assertAlmostEqual(result['rx_mbps'],838.8608)
        self.assertAlmostEqual(result['tx_mbps'],838.8608)
        self.assertTrue(first.closed);self.assertTrue(second.closed)

    def test_first_sample_rejection_never_invents_capacity(self):
        clock=FakeClock();connection=FakeConnection(clock)
        result=FakeResponse(0,clock,1);result.status=403
        connection.getresponse=lambda:result
        with self.assertRaisesRegex(ValueError,'HTTP 403'):
            measure_network(lambda:False,lambda *a,**k:connection,clock,clock.pause)


class ProbeScheduling(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        auth={'salt':'11'*16,'secret':'22'*32,'password_hash':'00'*32}
        self.panel=Panel(self.temp.name,auth,network_probe_enabled=True)
        self.panel.metrics.update(cpu=5,rx_per_second=0,tx_per_second=0,network_sampled_at=time.time())

    def tearDown(self):
        self.panel.shutdown();self.panel.store.db.close();self.temp.cleanup()

    def test_idle_required(self):
        self.panel.metrics['cpu']=95
        with patch('panel.measure_network') as measure:
            self.assertFalse(self.panel.run_network_probe());measure.assert_not_called()
        self.assertIsNone(self.panel.store.setting('network_probe_attempted'))

    def test_stale_network_sensor_prevents_probe(self):
        self.panel.metrics['network_sampled_at']=time.time()-40
        self.assertFalse(self.panel.network_probe_idle())

    def test_active_stream_prevents_probe(self):
        self.panel.store.one=Mock(return_value={'id':'active'})
        with patch('panel.measure_network') as measure:
            self.assertFalse(self.panel.run_network_probe());measure.assert_not_called()
        with self.assertRaises(Problem):self.panel.request_network_probe()

    def test_success_persists_across_restart(self):
        result={'tx_mbps':150,'rx_mbps':200,'source':'Cloudflare','payload_bytes':1024,'approximate':True}
        with patch('panel.measure_network',return_value=result):self.assertTrue(self.panel.run_network_probe())
        other=Panel(self.temp.name,self.panel.auth)
        try:
            saved=other.state()['network_probe']['result']
            self.assertEqual(saved['tx_mbps'],150);self.assertGreater(saved['measured_at'],0)
        finally:other.store.db.close()

    def test_enabled_restart_keeps_ready_status(self):
        self.panel.store.set('network_probe',{'tx_mbps':100,'rx_mbps':200,'measured_at':time.time()})
        other=Panel(self.temp.name,self.panel.auth,network_probe_enabled=True)
        try:self.assertEqual(other.state()['network_probe']['status'],'ready')
        finally:other.store.db.close()

    def test_failure_keeps_previous_result(self):
        self.panel.store.set('network_probe',{'tx_mbps':100,'rx_mbps':200,'measured_at':1})
        with patch('panel.measure_network',side_effect=OSError('unavailable')):
            self.assertFalse(self.panel.run_network_probe())
        self.assertEqual(self.panel.store.setting('network_probe')['tx_mbps'],100)
        self.assertEqual(self.panel.network_probe_status,'error')
        self.assertGreater(self.panel.store.setting('network_probe_attempted'),0)

    def test_cancelled_probe_never_saves_result(self):
        def measure(cancelled):
            self.panel.network_probe_cancel.set()
            self.assertTrue(cancelled())
            return {'tx_mbps':100,'rx_mbps':100}
        with patch('panel.measure_network',side_effect=measure):self.assertFalse(self.panel.run_network_probe())
        self.assertIsNone(self.panel.store.setting('network_probe'))

    def test_request_idempotent_and_cooldown(self):
        self.assertEqual(self.panel.request_network_probe()['status'],'queued')
        self.assertEqual(self.panel.request_network_probe()['status'],'queued')
        self.panel.network_probe_status='ready'
        self.panel.store.set('network_probe_attempted',time.time())
        with self.assertRaises(Problem) as ctx:self.panel.request_network_probe()
        self.assertEqual(ctx.exception.status,429)

    def test_daily_schedule_does_not_repeat_recent_attempt(self):
        self.panel.store.set('network_probe_attempted',1000000)
        original_stop=self.panel.stop
        try:
            self.panel.stop=Mock();self.panel.stop.wait.side_effect=[False,True]
            with patch('panel.time.time',side_effect=[1000000,1000061]),patch.object(self.panel,'run_network_probe') as run:
                self.panel.network_worker();run.assert_not_called()
        finally:self.panel.stop=original_stop

    def test_daily_schedule_runs_when_due(self):
        original_stop=self.panel.stop
        try:
            self.panel.stop=Mock();self.panel.stop.wait.side_effect=[False,True]
            with patch('panel.time.time',side_effect=[1000000,1000061]),patch.object(self.panel,'run_network_probe') as run:
                self.panel.network_worker();run.assert_called_once()
        finally:self.panel.stop=original_stop
