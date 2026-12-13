import unittest,threading,queue,struct
from dataclasses import replace
from modbus_explorer.client import Client,Config,ModbusIOError
from modbus_explorer.protocol import ProtocolError
from modbus_explorer.scanner import find_units,find_registers,find_network,Cancelled
from modbus_explorer.worker import Worker
from fake_device import TCPDevice
class ClientTests(unittest.TestCase):
    def setUp(self):self.server=TCPDevice();self.c=Client(Config(host='127.0.0.1',port=self.server.port,timeout=.08,gap=0))
    def tearDown(self):self.c.close();self.server.close()
    def test_fragmented_tcp_reads_and_all_write_functions(self):
        self.assertEqual(self.c.read(1,3,0,2).values,(0,7));self.assertEqual(self.c.read(1,4,100,2).values,(250,260))
        for fc,start,values in [(6,0,[11]),(16,20,[15,16]),(5,0,[True]),(15,0,[True,False,True])]:
            self.assertIsNone(self.c.write(1,fc,start,values).exception)
            back=self.c.read(1,1 if fc in (5,15)else 3,start,len(values));self.assertEqual(list(map(int,back.values)),list(map(int,values)))
    def test_wrong_transaction_and_wrong_ack_rejected(self):
        self.server.device.bad_transaction=True
        with self.assertRaises(ProtocolError):self.c.read(1,3,0,1)
        self.assertIsNone(self.c.sock)
        self.server.device.bad_transaction=False;self.server.device.bad_ack=True
        with self.assertRaises(ProtocolError):self.c.write(1,6,0,[12])
    def test_unit_discovery_accepts_target_exceptions_not_gateway(self):
        events=[];hits=find_units(self.c,[1,2,7,9],[3],[0],threading.Event(),lambda k,d:events.append((k,d)))
        self.assertEqual([x['unit']for x in hits],[1,7]);self.assertEqual(self.server.device.writes,[])
        self.assertTrue(all(fc in (1,2,3,4)for _,fc,_ in self.server.device.requests))
    def test_register_scan_splits_holes_and_keeps_zero_values(self):
        events=[];r=find_registers(self.c,1,3,0,9,8,threading.Event(),lambda k,d:events.append((k,d)))
        found={d['address']:d['raw']for k,d in events if k=='value'};self.assertEqual(found,{0:0,1:7,5:123,6:456});self.assertEqual(r['examined'],10);self.assertEqual(r['found'],4);self.assertEqual(self.server.device.writes,[])
    def test_cancel_stops_before_request(self):
        cancel=threading.Event();cancel.set()
        with self.assertRaises(Cancelled):find_registers(self.c,1,3,0,10,4,cancel,lambda *_:None)
        self.assertEqual(self.server.device.requests,[])
    def test_network_search_one_local_host(self):
        hits=find_network(self.c.config,'127.0.0.1/32',1,threading.Event(),lambda *_:None)
        self.assertEqual(len(hits),1);self.assertEqual(hits[0]['status'],'Modbus bestätigt');self.assertEqual(self.server.device.writes,[])
    def test_lost_write_reply_is_not_retried(self):
        self.server.device.drop_write=True;events=queue.Queue();w=Worker(events)
        try:
            w.submit({'kind':'write','config':self.c.config,'unit':1,'function':6,'start':0,'values':[42],'verify':True})
            result=None
            while True:
                k,d=events.get(timeout=3)
                if k=='write_result':result=d
                if k=='done':break
            self.assertIsNotNone(result);self.assertFalse(result['ack']);self.assertIn('Unklar',result['verification']);self.assertEqual(len(self.server.device.writes),1)
        finally:w.close();w.thread.join(1)
    def test_write_readback_is_separate_verified_result(self):
        events=queue.Queue();w=Worker(events)
        try:
            w.submit({'kind':'write','config':self.c.config,'unit':1,'function':16,'start':20,'values':[42,43],'verify':True})
            result=None
            while True:
                k,d=events.get(timeout=3)
                if k=='write_result':result=d
                if k=='done':break
            self.assertTrue(result['ack']);self.assertIn('stimmen überein',result['verification'])
        finally:w.close();w.thread.join(1)
