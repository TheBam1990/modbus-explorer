"""Read-only discovery. Never tests writability by writing values."""
from __future__ import annotations
from dataclasses import replace
from concurrent.futures import ThreadPoolExecutor,wait,FIRST_COMPLETED
import ipaddress,socket,time
from .client import Client,ModbusIOError
from .protocol import ProtocolError

class Cancelled(Exception):pass
def check(cancel):
    if cancel.is_set():raise Cancelled('Suche abgebrochen')

def find_units(client,ids,functions,addresses,cancel,emit):
    ids=list(ids);found=[]
    if not ids or not functions or not addresses:raise ValueError('IDs, Funktionen und Prüf-Adressen dürfen nicht leer sein')
    for i,unit in enumerate(ids):
        check(cancel);last='Keine Antwort';hit=None
        for fc in functions:
            if hit:break
            for addr in addresses:
                check(cancel)
                try:
                    r=client.read(unit,fc,addr,1)
                    if r.presence:
                        hit={'unit':unit,'function':fc,'address':addr,'value':str(r.values[0]) if r.values else '', 'status':r.description,'endpoint':client.config.description(),'baud':client.config.baud if client.config.mode=='RTU' else '', 'parity':client.config.parity if client.config.mode=='RTU' else '', 'stopbits':client.config.stopbits if client.config.mode=='RTU' else ''};found.append(hit);emit('unit',hit);break
                    last=r.description
                    # A gateway path/target error is not evidence that the remote slave exists.
                    if r.exception in (10,11):break
                except (ModbusIOError,ProtocolError) as e:last=str(e)
        emit('progress',{'done':i+1,'total':len(ids),'text':f'ID {unit}: '+(hit['status'] if hit else last)})
    return found

def find_registers(client,unit,function,start,end,block,cancel,emit,deep=True):
    if function not in (1,2,3,4) or not 0<=start<=end<=65535:raise ValueError('Ungültiger Suchbereich')
    block=min(block,2000 if function in (1,2) else 125)
    if block<1:raise ValueError('Blockgröße muss positiv sein')
    total=end-start+1;done=0;found=0;unknown=0;unsupported=False
    def terminal(addr,n,status):
        nonlocal done,unknown
        done+=n
        if status:unknown+=n;emit('range',{'unit':unit,'function':function,'start':addr,'end':addr+n-1,'status':status})
        emit('progress',{'done':done,'total':total,'text':f'{found} lesbar, {unknown} ungeklärt / Fehler'})
    def probe(addr,n):
        nonlocal found,unsupported
        check(cancel)
        try:r=client.read(unit,function,addr,n)
        except (ModbusIOError,ProtocolError) as e:
            if deep and n>1:
                left=n//2;probe(addr,left);probe(addr+left,n-left)
            else:terminal(addr,n,'Ungeklärt: '+str(e))
            return
        if r.exception is None:
            for i,v in enumerate(r.values):emit('value',{'unit':unit,'function':function,'address':addr+i,'raw':int(v),'status':'Lesbar'})
            found+=n;terminal(addr,n,'');return
        if r.exception in (2,3) and n>1:
            left=n//2;probe(addr,left);probe(addr+left,n-left);return
        if r.exception==1:
            unsupported=True;terminal(addr,n,'Funktion nicht unterstützt');return
        terminal(addr,n,r.description)
    for addr in range(start,end+1,block):
        check(cancel)
        if unsupported:break
        probe(addr,min(block,end-addr+1))
    return {'found':found,'unknown':unknown,'examined':done,'requested':total,'unsupported':unsupported}

def find_network(config,cidr,unit,cancel,emit,workers=8):
    network=ipaddress.ip_network(cidr,strict=False)
    if network.version!=4 or network.num_addresses>1024:raise ValueError('IPv4-Netz mit maximal 1024 Adressen angeben (z. B. 192.168.2.0/24)')
    hosts=list(network.hosts());found=[];done=0
    def one(host):
        if cancel.is_set():return None
        cfg=replace(config,mode='TCP',host=str(host),gap=0)
        client=Client(cfg)
        try:
            client.connect()
            try:
                r=client.read(unit,3,0,1)
                status='Modbus bestätigt' if r.presence else 'Gateway antwortet; Slave nicht bestätigt'
            except (ModbusIOError,ProtocolError):status='Port offen; Modbus nicht bestätigt'
            return {'host':str(host),'port':cfg.port,'unit':unit,'status':status}
        except ModbusIOError:return None
        finally:client.close()
    pool=ThreadPoolExecutor(max_workers=min(16,max(1,workers)))
    pending=set();iterator=iter(hosts)
    try:
        for _ in range(min(workers,len(hosts))):
            pending.add(pool.submit(one,next(iterator)))
        while pending:
            check(cancel);ready,pending=wait(pending,timeout=.1,return_when=FIRST_COMPLETED)
            for job in ready:
                done+=1;hit=job.result()
                if hit:found.append(hit);emit('host',hit)
                emit('progress',{'done':done,'total':len(hosts),'text':f'{len(found)} offene Ports'})
                try:host=next(iterator)
                except StopIteration:continue
                check(cancel);pending.add(pool.submit(one,host))
    finally:pool.shutdown(wait=True,cancel_futures=True)
    return found
