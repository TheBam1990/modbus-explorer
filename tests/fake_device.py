import socketserver,struct,threading,time
class Device:
    def __init__(self):self.holding={0:0,1:7,5:123,6:456,20:10,21:20,22:30};self.inputs={100:250,101:260};self.coils={0:False,1:True,5:False};self.requests=[];self.writes=[];self.drop_write=False;self.bad_ack=False;self.bad_transaction=False
    def reply(self,unit,pdu):
        fc=pdu[0];self.requests.append((unit,fc,bytes(pdu)))
        def exc(code):return bytes([fc|128,code])
        if unit==9:return exc(11)
        if unit not in (1,7):return None
        if unit==7 and fc==3:return exc(1)
        addr,count=struct.unpack('>HH',pdu[1:5]) if len(pdu)>=5 else (0,0)
        if fc in (1,2,3,4):
            target=self.coils if fc in (1,2) else self.holding if fc==3 else self.inputs
            if unit==7 and fc==4:target={0:42}
            if any(a not in target for a in range(addr,addr+count)):return exc(2)
            if fc in (1,2):data=bytes(sum(int(target.get(addr+i+j,False))<<j for j in range(min(8,count-i)))for i in range(0,count,8))
            else:data=struct.pack('>'+count*'H',*[target[a]for a in range(addr,addr+count)])
            return bytes([fc,len(data)])+data
        if fc==6:self.holding[addr]=count;self.writes.append((unit,fc,addr,[count]))
        elif fc==5:
            if count not in (0,0xff00):return exc(3)
            self.coils[addr]=bool(count);self.writes.append((unit,fc,addr,[bool(count)]))
        elif fc==16:
            vals=list(struct.unpack('>'+count*'H',pdu[6:]));self.holding.update({addr+i:v for i,v in enumerate(vals)});self.writes.append((unit,fc,addr,vals))
        elif fc==15:
            vals=[bool(pdu[6+i//8]&(1<<(i%8)))for i in range(count)];self.coils.update({addr+i:v for i,v in enumerate(vals)});self.writes.append((unit,fc,addr,vals))
        else:return exc(1)
        if self.drop_write:return b''
        out=pdu[:5]
        if self.bad_ack:out=out[:2]+bytes([out[2]^1])+out[3:]
        return out
class TCPDevice:
    def __init__(self,device=None):
        self.device=device or Device();device=self.device
        class Handler(socketserver.BaseRequestHandler):
            def exact(self,n):
                b=b''
                while len(b)<n:
                    c=self.request.recv(n-len(b))
                    if not c:raise EOFError
                    b+=c
                return b
            def handle(self):
                self.request.settimeout(2)
                try:
                    while True:
                        h=self.exact(7);tid,proto,length,unit=struct.unpack('>HHHB',h);pdu=self.exact(length-1);reply=device.reply(unit,pdu)
                        if reply is None:continue
                        if reply==b'':return
                        frame=struct.pack('>HHHB',tid+1 if device.bad_transaction else tid,0,len(reply)+1,unit)+reply
                        for i in range(0,len(frame),3):self.request.sendall(frame[i:i+3])
                except (EOFError,OSError):pass
        class Server(socketserver.ThreadingTCPServer):allow_reuse_address=True;daemon_threads=True
        self.server=Server(('127.0.0.1',0),Handler);self.port=self.server.server_address[1];self.thread=threading.Thread(target=self.server.serve_forever,daemon=True);self.thread.start()
    def close(self):self.server.shutdown();self.server.server_close()
