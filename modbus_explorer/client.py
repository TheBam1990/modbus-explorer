"""Single-owner synchronous client; writes are NEVER retried automatically."""
from __future__ import annotations
from dataclasses import dataclass,asdict
import socket,struct,time
from .protocol import ProtocolError,crc16,rtu_frame,parse_response,read_pdu,write_pdu

class ModbusIOError(Exception):
    def __init__(self,message,sent=False):super().__init__(message);self.sent=sent
@dataclass
class Config:
    mode:str='TCP';host:str='192.168.2.1';port:int=502
    serial_port:str='COM3';baud:int=19200;parity:str='E';stopbits:int=1;bytesize:int=8
    timeout:float=.35;gap:float=.06
    def validate(self):
        if self.mode not in ('TCP','RTU','RTU über TCP'):raise ValueError('Unbekannter Verbindungsmodus')
        if not .05<=float(self.timeout)<=10 or not 0<=float(self.gap)<=5:raise ValueError('Timeout 50–10000 ms, Pause 0–5000 ms')
        if self.mode!='RTU' and (not self.host.strip() or not 1<=int(self.port)<=65535):raise ValueError('IP / Host und TCP-Port prüfen')
        if self.mode=='RTU' and (not self.serial_port.strip() or self.baud<300 or self.parity not in ('N','E','O') or self.stopbits not in (1,2) or self.bytesize!=8):raise ValueError('RTU benötigt einen COM-Port und gültige 8-Bit-Seriellparameter')
        return self
    def description(self):return f'{self.serial_port}, {self.baud} 8{self.parity}{self.stopbits}' if self.mode=='RTU' else f'{self.host}:{self.port} ({self.mode})'

class Client:
    def __init__(self,config,trace=None):self.config=config.validate();self.sock=None;self.serial=None;self.transaction=0;self.trace=trace;self.last_end=0
    def log(self,direction,data):
        if self.trace:
            try:self.trace(direction,data.hex(' ').upper())
            except Exception:pass
    def connect(self):
        if self.sock or self.serial:return
        c=self.config
        try:
            if c.mode=='RTU':
                import serial
                self.serial=serial.Serial(c.serial_port,baudrate=c.baud,parity=c.parity,stopbits=c.stopbits,bytesize=8,timeout=c.timeout,write_timeout=c.timeout)
            else:self.sock=socket.create_connection((c.host,c.port),c.timeout);self.sock.settimeout(c.timeout)
        except Exception as e:self.close();raise ModbusIOError(f'Verbindung fehlgeschlagen: {e}') from e
    def close(self):
        for conn in (self.sock,self.serial):
            if conn:
                try:conn.close()
                except Exception:pass
        self.sock=self.serial=None
    def exact(self,n,deadline):
        result=b''
        while len(result)<n:
            remaining=deadline-time.monotonic()
            if remaining<=0:raise TimeoutError('Antwort-Timeout')
            if self.sock:self.sock.settimeout(remaining);chunk=self.sock.recv(n-len(result))
            else:self.serial.timeout=remaining;chunk=self.serial.read(n-len(result))
            if not chunk:raise TimeoutError('Keine vollständige Antwort / Verbindung beendet')
            result+=chunk
        return result
    def request(self,unit,pdu):
        if self.config.mode=='TCP':
            if not 0<=unit<=255:raise ValueError('TCP: Unit-ID 0 bis 255')
        elif not 1<=unit<=247:raise ValueError('RTU: Slave-ID 1 bis 247; kein Broadcast')
        delay=max(self.config.gap,3.5*11/self.config.baud if self.config.mode=='RTU' else 0)
        wait=self.last_end+delay-time.monotonic()
        if wait>0:time.sleep(wait)
        self.connect();sent=False
        if self.sock:self.sock.settimeout(self.config.timeout)
        try:
            deadline=time.monotonic()+self.config.timeout
            if self.config.mode=='TCP':
                self.transaction=(self.transaction+1)&65535
                tx=struct.pack('>HHHB',self.transaction,0,len(pdu)+1,unit)+pdu
                self.log('TX',tx);sent=True;self.sock.sendall(tx)
                header=self.exact(7,deadline);tid,proto,length,answer_unit=struct.unpack('>HHHB',header)
                if proto or not 2<=length<=254 or tid!=self.transaction or answer_unit!=unit:raise ProtocolError('Falsche Transaktions-ID, Unit-ID oder MBAP-Länge')
                answer=self.exact(length-1,deadline);self.log('RX',header+answer)
            else:
                if self.serial:self.serial.reset_input_buffer()
                tx=rtu_frame(unit,pdu);self.log('TX',tx);sent=True
                if self.sock:self.sock.sendall(tx)
                else:
                    if self.serial.write(tx)!=len(tx):raise OSError('Unvollständig gesendet')
                    self.serial.flush()
                head=self.exact(2,deadline)
                if head[1]&128:rx=head+self.exact(3,deadline)
                elif head[1] in (1,2,3,4):
                    count=self.exact(1,deadline)[0]
                    if count>250:raise ProtocolError('Ungültige RTU-Datenlänge')
                    rx=head+bytes([count])+self.exact(count+2,deadline)
                elif head[1] in (5,6,15,16):rx=head+self.exact(6,deadline)
                else:raise ProtocolError('Unbekannte RTU-Antwortfunktion')
                self.log('RX',rx)
                if rx[0]!=unit or crc16(rx[:-2])!=struct.unpack('<H',rx[-2:])[0]:raise ProtocolError('RTU: Slave-ID oder CRC stimmt nicht')
                answer=rx[1:-2]
            return parse_response(unit,pdu,answer)
        except Exception as e:
            self.close()
            if isinstance(e,ProtocolError):raise
            raise ModbusIOError(str(e) or 'Antwort-Timeout',sent=sent) from e
        finally:self.last_end=time.monotonic()
    def read(self,unit,function,start,count):return self.request(unit,read_pdu(function,start,count))
    def write(self,unit,function,start,values):return self.request(unit,write_pdu(function,start,values))
