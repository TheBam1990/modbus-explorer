import os,unittest,struct,threading,socketserver
from modbus_explorer.client import Client,Config
from modbus_explorer.protocol import crc16,rtu_frame,ProtocolError
from fake_device import Device

@unittest.skipUnless(os.name=='posix','Pseudo-Terminal-Test nur auf POSIX')
class SerialRTUTests(unittest.TestCase):
    def setUp(self):
        import pty,tty,select
        self.master,self.slave=pty.openpty();tty.setraw(self.slave);self.name=os.ttyname(self.slave);self.device=Device();self.stop=threading.Event();self.bad_crc=False
        def run():
            b=b''
            while not self.stop.is_set():
                ready,_,_=select.select([self.master],[],[],.05)
                if not ready:continue
                try:b+=os.read(self.master,4096)
                except OSError:break
                while len(b)>=8:
                    n=9+b[6] if b[1] in (15,16) else 8
                    if len(b)<n:break
                    raw,b=b[:n],b[n:]
                    if crc16(raw[:-2])!=struct.unpack('<H',raw[-2:])[0]:continue
                    reply=self.device.reply(raw[0],raw[1:-2])
                    if reply:
                        frame=rtu_frame(raw[0],reply)
                        if self.bad_crc:frame=frame[:-1]+bytes([frame[-1]^255])
                        os.write(self.master,frame[:3]);os.write(self.master,frame[3:])
        self.thread=threading.Thread(target=run,daemon=True);self.thread.start();self.client=Client(Config(mode='RTU',serial_port=self.name,baud=19200,parity='N',timeout=.25,gap=.01))
    def tearDown(self):
        self.client.close();self.stop.set();self.thread.join(.3);os.close(self.master);os.close(self.slave)
    def test_real_serial_transport_read_and_write(self):
        self.assertEqual(self.client.read(1,3,0,2).values,(0,7))
        self.assertIsNone(self.client.write(1,16,20,[0x4148,0]).exception)
        self.assertEqual(self.client.read(1,3,20,2).values,(0x4148,0))
        self.assertTrue(self.client.read(1,3,500,1).exception==2)
    def test_crc_failure_is_not_accepted(self):
        self.bad_crc=True
        with self.assertRaises(ProtocolError):self.client.read(1,3,0,1)
    def test_rtu_broadcast_is_never_sent(self):
        with self.assertRaises(ValueError):self.client.write(0,6,0,[55])
        self.assertEqual(self.device.requests,[])

class RTUTunnelTests(unittest.TestCase):
    def test_raw_rtu_over_tcp(self):
        device=Device()
        class Handler(socketserver.BaseRequestHandler):
            def handle(self):
                b=b''
                while len(b)<8:
                    c=self.request.recv(8-len(b))
                    if not c:return
                    b+=c
                if crc16(b[:-2])!=struct.unpack('<H',b[-2:])[0]:return
                result=device.reply(b[0],b[1:-2]);self.request.sendall(rtu_frame(b[0],result))
        class Server(socketserver.ThreadingTCPServer):allow_reuse_address=True;daemon_threads=True
        server=Server(('127.0.0.1',0),Handler);threading.Thread(target=server.serve_forever,daemon=True).start();client=Client(Config(mode='RTU über TCP',host='127.0.0.1',port=server.server_address[1],timeout=.2,gap=0))
        try:self.assertEqual(client.read(1,3,0,2).values,(0,7))
        finally:client.close();server.shutdown();server.server_close()
