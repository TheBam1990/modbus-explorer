"""One background owner serializes all I/O; the UI receives queue events only."""
from __future__ import annotations
import itertools,queue,threading,time
from dataclasses import replace
from datetime import datetime
from .client import Client,ModbusIOError
from .scanner import Cancelled,check,find_units,find_registers,find_network

class Worker:
    def __init__(self,events):
        self.events=events;self.jobs=queue.Queue();self.cancel=threading.Event();self.shutdown=threading.Event();self.client=None
        self.thread=threading.Thread(target=self.run,daemon=True);self.thread.start()
    def emit(self,kind,data):self.events.put((kind,data))
    def submit(self,job):self.cancel.clear();self.jobs.put(job)
    def stop(self):self.cancel.set()
    def close(self):self.cancel.set();self.shutdown.set();self.jobs.put(None)
    def config_client(self,config):
        if self.client and self.client.config!=config:self.client.close();self.client=None
        if self.client is None:self.client=Client(config,lambda d,h:self.emit('traffic',{'time':datetime.now().isoformat(timespec='milliseconds'),'direction':d,'hex':h}))
        return self.client
    def run(self):
        while not self.shutdown.is_set():
            job=self.jobs.get()
            if job is None:break
            try:
                check(self.cancel);kind=job['kind'];client=self.config_client(job['config'])
                if kind=='connect':client.connect();self.emit('message','Verbunden: '+client.config.description())
                elif kind=='disconnect':client.close();self.client=None;self.emit('message','Verbindung getrennt')
                elif kind=='read':
                    while not self.cancel.is_set():
                        r=client.read(job['unit'],job['function'],job['start'],job['count'])
                        if r.exception:self.emit('message',r.description)
                        else:self.emit('read',{'unit':job['unit'],'function':job['function'],'start':job['start'],'values':list(r.values),'time':datetime.now().isoformat(timespec='seconds')})
                        if not job.get('cyclic'):break
                        self.cancel.wait(job['interval'])
                elif kind=='units':
                    found=find_units(client,job['ids'],job['functions'],job['addresses'],self.cancel,self.emit);self.emit('message',f'Slave-Suche beendet: {len(found)} antwortende IDs. Identische Antworten können bei Geräten auftreten, die Unit-IDs ignorieren.')
                elif kind=='registers':
                    result=find_registers(client,job['unit'],job['function'],job['start'],job['end'],job['block'],self.cancel,self.emit,job['deep']);self.emit('message',f'Registersuche beendet: {result["found"]} lesbar, {result["unknown"]} ungeklärt/Fehler; {result["examined"]}/{result["requested"]} geprüft.')
                elif kind=='rtu_auto':
                    if client.config.mode!='RTU':raise ValueError('Parametersuche nur für RTU an einem COM-Port')
                    client.close();found=0
                    combos=list(itertools.product(job['bauds'],job['parities'],job['stops']))
                    for i,(baud,parity,stops) in enumerate(combos):
                        check(self.cancel);cfg=replace(job['config'],baud=baud,parity=parity,stopbits=stops);probe=Client(cfg,client.trace)
                        self.emit('message',f'RTU-Parametersuche {i+1}/{len(combos)}: {baud} 8{parity}{stops}')
                        def auto_emit(kind,data):
                            if kind=='progress':data={**data,'done':i*len(job['ids'])+data['done'],'total':len(combos)*len(job['ids'])}
                            self.emit(kind,data)
                        try:found+=len(find_units(probe,job['ids'],job['functions'],job['addresses'],self.cancel,auto_emit))
                        except ModbusIOError as e:self.emit('message',str(e))
                        finally:
                            probe.close()
                        self.emit('progress',{'done':(i+1)*len(job['ids']),'total':len(combos)*len(job['ids']),'text':f'Parameterkombination {i+1}/{len(combos)} geprüft'})
                    self.emit('message',f'RTU-Parametersuche beendet: {found} Antworten. Übernehmen per Doppelklick auf den Treffer.')
                elif kind=='network':
                    found=find_network(job['config'],job['cidr'],job['unit'],self.cancel,self.emit);self.emit('message',f'TCP-Suche beendet: {len(found)} offene Ports. Port offen bedeutet nicht automatisch Modbus.')
                elif kind=='write':self.perform_write(client,job)
            except Cancelled:self.emit('message','Abgebrochen. Bereits gelesene Ergebnisse bleiben erhalten.')
            except Exception as e:self.emit('error',str(e))
            finally:self.emit('done',None)
        if self.client:self.client.close()
    def perform_write(self,client,j):
        check(self.cancel)
        try:r=client.write(j['unit'],j['function'],j['start'],j['values'])
        except Exception as e:
            self.emit('write_result',{'ack':False,'verification':'Unklar – Schreibvorgang wird nicht automatisch wiederholt. Zustand gezielt auslesen.','detail':str(e)});return
        if r.exception:self.emit('write_result',{'ack':False,'verification':'Vom Gerät abgelehnt','detail':r.description});return
        result={'ack':True,'verification':'Nicht angefordert','detail':'Passende Schreibquittierung empfangen.'}
        if j.get('verify') and not self.cancel.is_set():
            try:
                fc=1 if j['function'] in (5,15) else 3
                back=client.read(j['unit'],fc,j['start'],len(j['values']))
                if back.exception:result['verification']='Rücklesen nicht möglich: '+back.description
                elif list(map(int,back.values))==list(map(int,j['values'])):result['verification']='Rücklesen bestätigt: Werte stimmen überein'
                else:result['verification']='Abweichung beim Rücklesen: '+str(list(back.values))
            except Exception as e:result['verification']='Quittiert, aber Rücklesen nicht möglich: '+str(e)
        elif self.cancel.is_set():result['verification']='Rücklesen nach Abbruch nicht ausgeführt'
        self.emit('write_result',result)
