"""Modbus application data units; all wire addresses are zero based."""
from __future__ import annotations
from dataclasses import dataclass
import math
import struct

EXCEPTIONS={1:'Funktion nicht unterstützt',2:'Ungültige Registeradresse',3:'Ungültiger Wert / Umfang',4:'Gerätefehler',5:'Verarbeitung bestätigt',6:'Gerät beschäftigt',8:'Speicherfehler',10:'Gateway-Pfad nicht verfügbar',11:'Gateway: Zielgerät antwortet nicht'}
AREAS={1:'Coils',2:'Discrete Inputs',3:'Holding Registers',4:'Input Registers'}
TYPES={'UInt16':('H',1),'Int16':('h',1),'UInt32':('I',2),'Int32':('i',2),'Float32':('f',2),'UInt64':('Q',4),'Int64':('q',4),'Float64':('d',4)}
class ProtocolError(Exception):pass
@dataclass(frozen=True)
class Response:
    unit:int
    function:int
    values:tuple[int|bool,...]=()
    exception:int|None=None
    @property
    def readable(self):return self.exception is None
    @property
    def presence(self):return self.exception not in (10,11)
    @property
    def description(self):return EXCEPTIONS.get(self.exception,f'Modbus-Ausnahme {self.exception}') if self.exception else 'Gültige Antwort'

def integer(value):
    if isinstance(value,bool):raise ValueError('Ganzzahl erwartet')
    text=str(value).strip();return int(text,16) if text.lower().startswith('0x') else int(text,10)
def address(value,notation='0-basiert',function=3):
    n=integer(value)
    if notation=='1-basiert':n-=1
    elif notation=='Referenz':
        base={1:1,2:10001,3:40001,4:30001}[function]
        if function in (2,3,4) and n>=100000:base={2:100001,3:400001,4:300001}[function]
        n-=base
    if not 0<=n<=65535:raise ValueError('Protokolladresse muss zwischen 0 und 65535 liegen')
    return n

def reference(addr,function):
    base=({1:1,2:100001,3:400001,4:300001} if addr>=9999 else {1:1,2:10001,3:40001,4:30001})[function]
    return str(base+addr)
def check_span(start,count,maximum):
    if not isinstance(start,int) or not isinstance(count,int) or not 0<=start<=65535 or not 1<=count<=maximum or start+count>65536:raise ValueError(f'Adressbereich / Anzahl ungültig (maximal {maximum})')

def crc16(data:bytes):
    crc=0xffff
    for b in data:
        crc^=b
        for _ in range(8):crc=(crc>>1)^0xa001 if crc&1 else crc>>1
    return crc

def rtu_frame(unit,pdu):
    if not 1<=unit<=247:raise ValueError('RTU: Slave-ID 1 bis 247; Broadcast 0 wird nicht gesendet')
    b=bytes([unit])+pdu;return b+struct.pack('<H',crc16(b))

def read_pdu(function,start,count):
    if function not in AREAS:raise ValueError('Lesefunktion muss FC01, FC02, FC03 oder FC04 sein')
    check_span(start,count,2000 if function in (1,2) else 125)
    return struct.pack('>BHH',function,start,count)

def write_pdu(function,start,values):
    if function not in (5,6,15,16):raise ValueError('Ungültige Schreibfunktion')
    values=list(values);check_span(start,len(values),1968 if function==15 else 123 if function==16 else 1)
    if function in (5,15):
        if any(v not in (0,1,False,True) for v in values):raise ValueError('Coils müssen 0 oder 1 sein')
        if function==5:return struct.pack('>BHH',5,start,0xff00 if values[0] else 0)
        packed=bytes(sum((int(bool(values[i+j]))<<j) for j in range(min(8,len(values)-i))) for i in range(0,len(values),8))
        return struct.pack('>BHHB',15,start,len(values),len(packed))+packed
    if any(type(v) is not int or not 0<=v<=65535 for v in values):raise ValueError('Rohregister müssen 0 bis 65535 enthalten')
    if function==6:return struct.pack('>BHH',6,start,values[0])
    data=struct.pack('>'+len(values)*'H',*values)
    return struct.pack('>BHHB',16,start,len(values),len(data))+data

def parse_response(unit,request,pdu):
    function=request[0]
    if not pdu:raise ProtocolError('Leere Antwort')
    if pdu[0]==function|0x80:
        if len(pdu)!=2 or pdu[1]==0:raise ProtocolError('Ungültige Exception-Antwort')
        return Response(unit,function,exception=pdu[1])
    if pdu[0]!=function:raise ProtocolError('Antwort hat falschen Funktionscode')
    if function in AREAS:
        count=struct.unpack('>H',request[3:5])[0];expected=(count+7)//8 if function in (1,2) else count*2
        if len(pdu)!=expected+2 or pdu[1]!=expected:raise ProtocolError('Datenlänge / Registeranzahl der Antwort stimmt nicht')
        values=tuple(bool(pdu[2+i//8]&(1<<(i%8))) for i in range(count)) if function in (1,2) else struct.unpack('>'+count*'H',pdu[2:])
        return Response(unit,function,values)
    expected=request[:5] if function in (5,6) else request[:5]
    if pdu!=expected:raise ProtocolError('Schreibquittierung stimmt nicht mit Adresse / Wert / Anzahl überein')
    return Response(unit,function)

def swap_bytes(data,byte_order='Big Endian',word_order='Normal'):
    chunks=[data[i:i+2] for i in range(0,len(data),2)]
    if byte_order=='Little Endian':chunks=[c[::-1] for c in chunks]
    if word_order=='Umgekehrt':chunks.reverse()
    return b''.join(chunks)

def decode(registers,kind='UInt16',byte_order='Big Endian',word_order='Normal'):
    fmt,n=TYPES[kind]
    if len(registers)<n:raise ValueError(f'{kind} benötigt {n} Register')
    raw=struct.pack('>'+n*'H',*registers[:n]);return struct.unpack('>'+fmt,swap_bytes(raw,byte_order,word_order))[0]

def encode(value,kind='UInt16',byte_order='Big Endian',word_order='Normal'):
    fmt,n=TYPES[kind]
    if fmt in ('f','d'):
        value=float(str(value).replace(',','.'))
        if not math.isfinite(value):raise ValueError('NaN und unendliche Schreibwerte sind nicht zulässig')
    else:value=integer(value)
    try:raw=struct.pack('>'+fmt,value)
    except (struct.error,OverflowError) as e:raise ValueError(f'Wert außerhalb des Bereichs für {kind}') from e
    data=swap_bytes(raw,byte_order,word_order);return list(struct.unpack('>'+n*'H',data))
