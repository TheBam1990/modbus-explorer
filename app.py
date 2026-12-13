"""Portable Windows Modbus Explorer. Network I/O is owned by a background worker."""
from __future__ import annotations
import argparse,csv,json,math,os,queue,re,sys,time,traceback
from collections import deque
from dataclasses import asdict
from datetime import datetime
from pathlib import Path
import tkinter as tk
from tkinter import ttk,messagebox,filedialog
from modbus_explorer import __version__
from modbus_explorer.client import Config
from modbus_explorer.protocol import AREAS,TYPES,integer,address,reference,decode,encode,crc16,check_span
from modbus_explorer.worker import Worker

TITLE='Modbus Explorer'
class App(tk.Tk):
    def __init__(self):
        super().__init__();self.title(f'{TITLE} {__version__}');self.geometry('1400x920');self.minsize(1060,700)
        self.protocol('WM_DELETE_WINDOW',self.on_close)
        self.vars={};self.events=queue.Queue();self.worker=Worker(self.events);self.busy=False;self.writing=False
        self.records={};self.read_items={};self.scan_records={};self.scan_items={};self.units=[];self.hosts=[];self.ranges=[];self.logs=deque(maxlen=2000);self.last_range=None
        self.view={'kind':'UInt16','byte':'Big Endian','word':'Normal','factor':1.,'offset':0.};self.active_read=None
        self.setup_style();self.make_menu();self.build();self.refresh_ports();self.after(80,self.pump)
    def setup_style(self):
        self.configure(background='#eef3f8');self.option_add('*Font',('Segoe UI',10))
        s=ttk.Style(self);s.theme_use('clam');s.configure('.',font=('Segoe UI',10),background='#eef3f8',foreground='#163147')
        s.configure('TFrame',background='#eef3f8');s.configure('TLabelframe',background='#eef3f8',bordercolor='#d3dde7');s.configure('TLabelframe.Label',font=('Segoe UI',10,'bold'))
        s.configure('TButton',padding=(8,4));s.configure('Accent.TButton',background='#176cc0',foreground='white');s.map('Accent.TButton',background=[('active','#0e599e'),('disabled','#a6b8c9')])
        s.configure('TNotebook',background='#eef3f8');s.configure('TNotebook.Tab',padding=(10,5));s.map('TNotebook.Tab',background=[('selected','#fff')],foreground=[('selected','#1164ad')])
        s.configure('Treeview',background='white',fieldbackground='white',rowheight=27,font=('Consolas',10));s.configure('Treeview.Heading',font=('Segoe UI',10,'bold'),padding=7)
        s.configure('Stop.TButton',foreground='#a02222',font=('Segoe UI',10,'bold'));s.configure('Heading.TLabel',font=('Segoe UI',21,'bold'));s.configure('Sub.TLabel',foreground='#587185');s.configure('TEntry',padding=3)
    def v(self,name,default=''):
        if name not in self.vars:self.vars[name]=tk.StringVar(self,value=str(default))
        return self.vars[name]
    def b(self,name,default=False):
        if name not in self.vars:self.vars[name]=tk.BooleanVar(self,value=default)
        return self.vars[name]
    def val(self,name):return self.vars[name].get()
    def entry(self,parent,label,name,default='',width=12):
        f=ttk.Frame(parent);ttk.Label(f,text=label).pack(anchor='w');e=ttk.Entry(f,textvariable=self.v(name,default),width=width);e.pack(fill='x',pady=(4,0));return f,e
    def combo(self,parent,label,name,values,default=None,width=18):
        f=ttk.Frame(parent);ttk.Label(f,text=label).pack(anchor='w');e=ttk.Combobox(f,textvariable=self.v(name,default if default is not None else values[0]),values=values,state='readonly',width=width);e.pack(fill='x',pady=(4,0));return f,e
    def row(self,parent,specs):
        f=ttk.Frame(parent);f.pack(fill='x',pady=3)
        widgets=[]
        for col,spec in enumerate(specs):
            kind,args=spec;box,e=(self.combo(f,*args) if kind=='c' else self.entry(f,*args));box.grid(row=0,column=col,sticky='ew',padx=(0,12));widgets.append(e)
        return f,widgets
    def table(self,parent,columns,widths=None):
        f=ttk.Frame(parent);f.pack(fill='both',expand=True,pady=4)
        t=ttk.Treeview(f,columns=list(columns),show='headings',selectmode='browse');v=ttk.Scrollbar(f,orient='vertical',command=t.yview);h=ttk.Scrollbar(f,orient='horizontal',command=t.xview);t.configure(yscrollcommand=v.set,xscrollcommand=h.set)
        for k,title in columns.items():t.heading(k,text=title);t.column(k,width=(widths or {}).get(k,125),minwidth=55,stretch=False)
        t.grid(row=0,column=0,sticky='nsew');v.grid(row=0,column=1,sticky='ns');h.grid(row=1,column=0,sticky='ew');f.rowconfigure(0,weight=1);f.columnconfigure(0,weight=1);return t
    def make_menu(self):
        m=tk.Menu(self);file=tk.Menu(m,tearoff=False);file.add_command(label='Verbindungsprofil laden …',command=self.load_profile);file.add_command(label='Verbindungsprofil speichern …',command=self.save_profile);file.add_separator();file.add_command(label='Beenden',command=self.on_close);m.add_cascade(label='Datei',menu=file)
        helpmenu=tk.Menu(m,tearoff=False);helpmenu.add_command(label='Demo-Daten anzeigen (ohne Gerät)',command=self.demo);helpmenu.add_command(label='Hinweise zur Adressierung',command=lambda:messagebox.showinfo('Adressierung','0-basiert: Adresse wird unverändert übertragen.\n1-basiert: Eingabe minus 1.\nReferenz: z. B. 40001 = Holding Register, Protokolladresse 0.\n\nCoils FC01, Discrete Inputs FC02, Holding FC03, Input FC04.\nReferenznummer und Protokolladresse nicht vermischen.\n\nDie Suche sendet ausschließlich Leseabfragen. Modbus besitzt keine allgemeine Registerliste; Bedeutung und Schreibbarkeit erfordern Gerätedokumentation.'))
        helpmenu.add_command(label='Über',command=lambda:messagebox.showinfo(TITLE,f'{TITLE} {__version__}\nTCP · RTU · RTU über TCP\nPortable Windows-Version · Offgrid Revolution\nKeine automatischen Schreibwiederholungen.'));m.add_cascade(label='Hilfe',menu=helpmenu);self.config(menu=m)
    def build(self):
        root=ttk.Frame(self,padding=7);root.pack(fill='both',expand=True)
        cf=ttk.LabelFrame(root,text=' Verbindung ',padding=5);cf.pack(fill='x',pady=(0,4))
        line=ttk.Frame(cf);line.pack(fill='x')
        box,e=self.combo(line,'Transport','mode',['TCP','RTU','RTU über TCP'],'TCP',15);box.grid(row=0,column=0,sticky='nw',padx=(0,12));e.bind('<<ComboboxSelected>>',lambda _:self.mode_changed())
        self.tcp_fields=ttk.Frame(line);self.tcp_fields.grid(row=0,column=1,sticky='nw')
        for col,(label,name,default,width) in enumerate([('IP / Host','host','192.168.2.1',19),('TCP-Port','port','502',7)]):
            box,e=self.entry(self.tcp_fields,label,name,default,width);box.grid(row=0,column=col,padx=(0,12))
        common=ttk.Frame(line);common.grid(row=0,column=2,sticky='nw')
        for col,(label,name,default,width) in enumerate([('Timeout (ms)','timeout','350',9),('Pause (ms)','gap','60',8)]):
            box,e=self.entry(common,label,name,default,width);box.grid(row=0,column=col,padx=(0,12))
        self.connect_button=ttk.Button(common,text='Verbinden',command=lambda:self.submit({'kind':'connect'}));self.connect_button.grid(row=0,column=2,padx=5,pady=(20,0))
        self.disconnect_button=ttk.Button(common,text='Trennen',command=lambda:self.submit({'kind':'disconnect'}));self.disconnect_button.grid(row=0,column=3,pady=(20,0))
        self.serial_fields=ttk.Frame(line);self.serial_fields.grid(row=1,column=0,columnspan=3,sticky='w',pady=(8,0))
        box,self.portbox=self.combo(self.serial_fields,'COM-Port','serial_port',['COM3'],'COM3',16);self.portbox.configure(state='normal');box.pack(side='left',padx=(0,10));ttk.Button(self.serial_fields,text='Ports aktualisieren',command=self.refresh_ports).pack(side='left',padx=5,pady=(20,0))
        for name,label,values,default in [('baud','Baudrate',['1200','2400','4800','9600','19200','38400','57600','115200'],'19200'),('parity','Parität',['N','E','O'],'E'),('stopbits','Stoppbits',['1','2'],'1')]:
            box,e=self.combo(self.serial_fields,label,name,values,default,12);box.pack(side='left',padx=(6,10));e.configure(state='normal' if name=='baud' else 'readonly')
        controls=ttk.Frame(root);controls.pack(fill='x',pady=(0,3))
        self.progress_text=tk.StringVar(value='Bereit · 0 %');ttk.Label(controls,textvariable=self.progress_text,width=20).pack(side='left')
        self.progress=ttk.Progressbar(controls,mode='determinate',maximum=100);self.progress.pack(side='left',fill='x',expand=True,padx=10)
        self.stop_button=ttk.Button(controls,text='■ Abbrechen / Zyklus stoppen',style='Stop.TButton',command=self.stop,state='disabled');self.stop_button.pack(side='right')
        self.status=tk.StringVar(value='Bereit. Verbindung konfigurieren oder ein gespeichertes Profil laden.')
        ttk.Label(root,textvariable=self.status,wraplength=1000).pack(fill='x',pady=(0,3))
        self.notebook=ttk.Notebook(root);self.notebook.pack(fill='both',expand=True)
        self.read_tab=ttk.Frame(self.notebook,padding=6);self.id_tab=ttk.Frame(self.notebook,padding=12);self.scan_tab=ttk.Frame(self.notebook,padding=12);self.write_tab=ttk.Frame(self.notebook,padding=12);self.net_tab=ttk.Frame(self.notebook,padding=12);self.log_tab=ttk.Frame(self.notebook,padding=12)
        for tab,title in [(self.read_tab,'Lesen & Beobachten'),(self.id_tab,'Slave-IDs suchen'),(self.scan_tab,'Register suchen'),(self.write_tab,'Schreiben'),(self.net_tab,'TCP-Netzwerksuche'),(self.log_tab,'Telegramme & Diagnose')]:self.notebook.add(tab,text=title)
        self.build_read();self.build_units();self.build_scan();self.build_write();self.build_network();self.build_log()
        self.mode_changed()
    def build_read(self):
        p=self.read_tab
        self.row(p,[('e',('Slave / Unit-ID','unit','1',8)),('c',('Bereich','function',[f'{k:02} · {v}' for k,v in AREAS.items()],'03 · Holding Registers',25)),('e',('Startadresse','read_start','0',12)),('c',('Adressierung','notation',['0-basiert','1-basiert','Referenz'],'0-basiert',14)),('e',('Anzahl','read_count','20',8))])
        self.read_options=ttk.Frame(p)
        self.row(self.read_options,[('c',('Datentyp (Skalierung)','dtype',list(TYPES),'UInt16',13)),('c',('Bytes je Wort','byte_order',['Big Endian','Little Endian'],'Big Endian',14)),('c',('Wortreihenfolge','word_order',['Normal','Umgekehrt'],'Normal',13)),('e',('Anzeigefaktor','factor','1',10)),('e',('Anzeigeoffset','offset','0',10)),('e',('Zyklus (ms)','interval','1000',10))])
        self.read_actions=ttk.Frame(p);f=self.read_actions;f.pack(fill='x',pady=3)
        self.read_button=ttk.Button(f,text='Lesen starten',style='Accent.TButton',command=self.start_read);self.read_button.pack(side='left');ttk.Checkbutton(f,text='Zyklisch lesen',variable=self.b('cyclic')).pack(side='left',padx=8)
        self.options_button=ttk.Button(f,text='Anzeigeoptionen ▾',command=self.toggle_read_options);self.options_button.pack(side='left',padx=4)
        ttk.Button(f,text='Neu berechnen',command=self.recalculate).pack(side='left',padx=4);ttk.Button(f,text='CSV',command=lambda:self.export_values(self.records)).pack(side='right');ttk.Button(f,text='Leeren',command=self.clear_read).pack(side='right',padx=4)
        self.read_table=self.table(p,self.value_columns(),self.value_widths())
    def toggle_read_options(self):
        if self.read_options.winfo_manager():self.read_options.pack_forget();self.options_button.configure(text='Anzeigeoptionen ▾')
        else:self.read_options.pack(fill='x',before=self.read_actions);self.options_button.configure(text='Anzeigeoptionen ▴')
    @staticmethod
    def value_columns():
        return {'unit':'ID','fc':'FC','address':'Adresse (0)','ref':'Referenz','raw':'UInt16 (roh)','hex':'Hex','signed':'Int16','uint32':'UInt32','int32':'Int32','float32':'Float32','float64':'Float64','uint64':'UInt64','int64':'Int64','ascii':'ASCII (2 Byte)','decoded':'Skaliert (Auswahl)'}
    @staticmethod
    def value_widths():
        return {'unit':45,'fc':40,'address':110,'ref':95,'raw':110,'hex':90,'signed':80,'uint32':115,'int32':115,'float32':165,'float64':225,'uint64':205,'int64':215,'ascii':115,'decoded':180}
    def build_units(self):
        p=self.id_tab;ttk.Label(p,text='Antwortende Slave-IDs finden – auch eine gültige Modbus-Exception zeigt ein antwortendes Gerät.',style='Sub.TLabel').pack(anchor='w')
        self.row(p,[('e',('ID von','id_start','1',8)),('e',('ID bis','id_end','247',8)),('e',('Lese-FCs (1,2,3,4)','id_functions','3,4',16)),('e',('Prüfadressen (0-basiert)','id_addresses','0',25))])
        f=ttk.Frame(p);f.pack(fill='x',pady=7);self.id_button=ttk.Button(f,text='Slave-IDs suchen',style='Accent.TButton',command=self.start_units);self.id_button.pack(side='left');ttk.Button(f,text='Treffer übernehmen',command=self.take_unit).pack(side='left',padx=10);ttk.Button(f,text='CSV exportieren',command=lambda:self.export_rows(self.units,'Slave-IDs')).pack(side='right')
        auto=ttk.LabelFrame(p,text=' Optionale RTU-Parametersuche ',padding=8);self.auto_fields=auto;auto.pack(fill='x',pady=7)
        self.row(auto,[('e',('Baudraten, Komma getrennt','auto_bauds','9600,19200,38400',24)),('e',('Paritäten','auto_parities','N,E',12)),('e',('Stoppbits','auto_stops','1',10))]);self.auto_button=ttk.Button(auto,text='RTU-Parameter + IDs durchsuchen',command=lambda:self.start_units(True));self.auto_button.pack(anchor='w')
        ttk.Label(p,text='Doppelklick übernimmt ID und ggf. RTU-Parameter. TCP-Geräte können Unit-IDs ignorieren; mehrere Treffer beweisen nicht mehrere physische Geräte.',style='Sub.TLabel',wraplength=1150).pack(anchor='w',pady=5)
        self.unit_table=self.table(p,{'unit':'Slave-ID','function':'Antwort-FC','address':'Prüfadresse','value':'Wert','status':'Antwort','endpoint':'Verbindung','baud':'Baudrate','parity':'Parität','stopbits':'Stoppbits'},{'status':300,'endpoint':290});self.unit_table.bind('<Double-1>',lambda _:self.take_unit())
    def build_scan(self):
        p=self.scan_tab;ttk.Label(p,text='Lesbare Adressen suchen. Lücken werden durch kleinere Abfragen eingegrenzt. Es werden keine Testwerte geschrieben.',style='Sub.TLabel').pack(anchor='w')
        self.row(p,[('e',('Slave / Unit-ID','scan_unit','1',8)),('c',('Bereich','scan_function',[f'{k:02} · {v}' for k,v in AREAS.items()],'03 · Holding Registers',24)),('e',('Startadresse','scan_start','0',12)),('e',('Endadresse (inkl.)','scan_end','999',15)),('c',('Adressierung','scan_notation',['0-basiert','1-basiert','Referenz'],'0-basiert',13)),('e',('Blockgröße','scan_block','32',8))])
        f=ttk.Frame(p);f.pack(fill='x',pady=4);self.scan_button=ttk.Button(f,text='Register durchsuchen',style='Accent.TButton',command=self.start_scan);self.scan_button.pack(side='left');ttk.Checkbutton(f,text='Bei Timeout gründlich bis Einzeladresse aufteilen',variable=self.b('deep',True)).pack(side='left',padx=14);ttk.Button(f,text='Treffer als CSV',command=lambda:self.export_values(self.scan_records)).pack(side='right')
        self.scan_note=ttk.Label(p,text='Große Bereiche und stumme Geräte benötigen Zeit. Abbrechen erhält bereits gefundene Werte.',style='Sub.TLabel');self.scan_note.pack(anchor='w')
        pane=ttk.Panedwindow(p,orient='vertical');pane.pack(fill='both',expand=True);a=ttk.Frame(pane);b=ttk.Frame(pane);pane.add(a,weight=4);pane.add(b,weight=1)
        self.scan_table=self.table(a,self.value_columns(),self.value_widths())
        ttk.Label(b,text='Nicht lesbar / ungeklärt (nicht mit unbenutzt gleichsetzen)',style='Sub.TLabel').pack(anchor='w');self.range_table=self.table(b,{'unit':'Slave-ID','function':'FC','start':'Von (0)','end':'Bis (0)','status':'Rückmeldung'},{'status':760})
        self.scan_table.bind('<Double-1>',lambda _:self.take_register())
    def build_write(self):
        p=self.write_tab;ttk.Label(p,text='Gezielt schreiben. Vor jedem Senden werden Verbindung, Slave-ID, Protokolladresse und Rohwerte angezeigt.',style='Sub.TLabel').pack(anchor='w')
        self.row(p,[('e',('Slave / Unit-ID','write_unit','1',9)),('c',('Zielbereich','write_area',['Holding Registers','Coils'],'Holding Registers',23)),('e',('Startadresse','write_start','0',14)),('c',('Adressierung','write_notation',['0-basiert','1-basiert','Referenz'],'0-basiert',15)),('c',('Datentyp','write_type',list(TYPES),'UInt16',13))])
        self.row(p,[('c',('Bytes je Wort','write_byte',['Big Endian','Little Endian'],'Big Endian',17)),('c',('Wortreihenfolge','write_word',['Normal','Umgekehrt'],'Normal',17))])
        ttk.Label(p,text='Werte: mehrere Werte mit Semikolon oder Leerzeichen trennen. Dezimalkomma ist erlaubt. Hex: 0x1234. Coils: 0/1 oder aus/ein.',style='Sub.TLabel').pack(anchor='w',pady=(12,5))
        self.write_values=ttk.Entry(p,textvariable=self.v('write_values',''));self.write_values.pack(fill='x',pady=4)
        ttk.Checkbutton(p,text='Wert nach Quittierung zurücklesen und vergleichen',variable=self.b('verify',True)).pack(anchor='w',pady=12)
        ttk.Checkbutton(p,text='Schreibzugriffe für die nächste Aktion freigeben',variable=self.b('write_enabled'),command=self.update_buttons).pack(anchor='w',pady=10)
        self.write_button=ttk.Button(p,text='Schreiben …',style='Accent.TButton',command=self.start_write,state='disabled');self.write_button.pack(anchor='w',pady=15)
        ttk.Label(p,text='Einzelwert: FC05 / FC06. Mehrere Werte bzw. Float32/64: FC15 / FC16. Anzeigefaktor/Offset werden beim Schreiben nicht angewendet.',style='Sub.TLabel',wraplength=1150).pack(anchor='w',pady=10)
        self.write_result=tk.StringVar(value='Noch kein Schreibvorgang.');ttk.Label(p,textvariable=self.write_result,wraplength=1100,font=('Segoe UI',12)).pack(anchor='w',pady=20)
    def build_network(self):
        p=self.net_tab;ttk.Label(p,text='Sucht offene TCP-Ports im angegebenen IPv4-Netz und prüft Modbus mit einer Leseabfrage auf Adresse 0.',style='Sub.TLabel').pack(anchor='w')
        self.row(p,[('e',('IPv4-Netz / CIDR','cidr','192.168.2.0/24',25)),('e',('Probe-Unit-ID','net_unit','1',12)),('e',('Parallelverbindungen (1–16)','net_workers','8',25))])
        f=ttk.Frame(p);f.pack(fill='x',pady=10);self.net_button=ttk.Button(f,text='TCP-Geräte suchen',style='Accent.TButton',command=self.start_network);self.net_button.pack(side='left');ttk.Button(f,text='IP übernehmen',command=self.take_host).pack(side='left',padx=12);ttk.Button(f,text='CSV exportieren',command=lambda:self.export_rows(self.hosts,'TCP-Geräte')).pack(side='right')
        ttk.Label(p,text='TCP-Port und Timeout stehen oben. Maximal 1024 Adressen. Anschließend auf der gewählten IP die Slave-ID-Suche starten.',style='Sub.TLabel').pack(anchor='w')
        self.host_table=self.table(p,{'host':'IP-Adresse','port':'TCP-Port','unit':'Geprüfte Unit-ID','status':'Ergebnis'},{'host':220,'status':650});self.host_table.bind('<Double-1>',lambda _:self.take_host())
    def build_log(self):
        p=self.log_tab;f=ttk.Frame(p);f.pack(fill='x');ttk.Label(f,text='Letzte 2000 Telegramme und Meldungen. Zeiten sind lokale PC-Zeiten.',style='Sub.TLabel').pack(side='left');ttk.Button(f,text='CSV exportieren',command=lambda:self.export_rows(list(self.logs),'Telegramme')).pack(side='right');ttk.Button(f,text='Leeren',command=self.clear_log).pack(side='right',padx=10)
        self.log_table=self.table(p,{'time':'Zeit','direction':'Art','hex':'Telegramm / Meldung'},{'time':205,'direction':80,'hex':1500})
    def mode_changed(self):
        if self.val('mode')=='RTU':self.tcp_fields.grid_remove();self.serial_fields.grid()
        else:self.tcp_fields.grid();self.serial_fields.grid_remove()
        if hasattr(self,'auto_fields'):
            if self.val('mode')=='RTU':self.auto_fields.pack(fill='x',pady=7,before=self.unit_table.master)
            else:self.auto_fields.pack_forget()
        if hasattr(self,'auto_button'):self.auto_button.configure(state='normal' if self.val('mode')=='RTU' and not self.busy else 'disabled')
    def refresh_ports(self):
        try:
            from serial.tools import list_ports
            ports=[p.device for p in list_ports.comports()];self.portbox.configure(values=ports or ['COM3'])
        except Exception:pass
    def configuration(self):
        return Config(mode=self.val('mode'),host=self.val('host').strip(),port=integer(self.val('port')),serial_port=self.val('serial_port').strip(),baud=integer(self.val('baud')),parity=self.val('parity'),stopbits=integer(self.val('stopbits')),timeout=float(self.val('timeout').replace(',','.'))/1000,gap=float(self.val('gap').replace(',','.'))/1000).validate()
    def unit_id(self,name='unit'):
        value=integer(self.val(name));mode=self.val('mode');lo,hi=(0,255) if mode=='TCP' else (1,247)
        if not lo<=value<=hi:raise ValueError(f'Slave-ID für {mode}: {lo} bis {hi}')
        return value
    def function(self,name='function'):return int(self.val(name).split(' · ')[0])
    def apply_view(self):
        factor=float(self.val('factor').replace(',','.'));offset=float(self.val('offset').replace(',','.'))
        if not math.isfinite(factor) or not math.isfinite(offset):raise ValueError('Faktor und Offset müssen endliche Zahlen sein')
        self.view={'kind':self.val('dtype'),'byte':self.val('byte_order'),'word':self.val('word_order'),'factor':factor,'offset':offset}
    def submit(self,job):
        if self.busy:return
        try:
            job['config']=self.configuration();self.busy=True;self.writing=job['kind']=='write';self.current_endpoint=job['config'].description();self.status.set('Läuft: '+self.current_endpoint);self.progress.stop();self.progress.configure(mode='determinate',maximum=100,value=0);self.progress_text.set('0 %');self.current_kind=job['kind'];self.failed=False;self.cancel_requested=False
            if job['kind'] not in ('units','registers','network','rtu_auto'):self.progress.configure(mode='indeterminate');self.progress.start(15);self.progress_text.set('Läuft …')
            self.update_buttons();self.worker.submit(job)
        except Exception as e:self.busy=False;self.writing=False;self.update_buttons();messagebox.showerror('Eingaben prüfen',str(e))
    def update_buttons(self):
        if not hasattr(self,'stop_button'):return
        for widget in (self.connect_button,self.disconnect_button,self.read_button,self.id_button,self.scan_button,self.net_button):widget.configure(state='disabled' if self.busy else 'normal')
        self.auto_button.configure(state='normal' if not self.busy and self.val('mode')=='RTU' else 'disabled')
        self.write_button.configure(state='normal' if not self.busy and self.val('write_enabled') else 'disabled')
        self.stop_button.configure(state='normal' if self.busy else 'disabled')
    def stop(self):
        self.cancel_requested=True;self.progress_text.set('Wird abgebrochen …');self.stop_button.configure(state='disabled');self.worker.stop();self.status.set('Abbruch angefordert – die laufende Abfrage endet spätestens nach dem eingestellten Timeout.')
    def start_read(self):
        if self.busy:return
        try:
            self.apply_view();fc=self.function();unit=self.unit_id();start=address(self.val('read_start'),self.val('notation'),fc);count=integer(self.val('read_count'));check_span(start,count,2000 if fc in (1,2) else 125)
            interval=float(self.val('interval').replace(',','.'))/1000
            if not .1<=interval<=3600:raise ValueError('Zyklus muss 100 bis 3600000 ms betragen')
            self.clear_read();self.active_read={'start':start};self.submit({'kind':'read','unit':unit,'function':fc,'start':start,'count':count,'cyclic':self.val('cyclic'),'interval':interval})
        except Exception as e:messagebox.showerror('Lesen',str(e))
    def id_parameters(self):
        lo=integer(self.val('id_start'));hi=integer(self.val('id_end'));minimum,maximum=(0,255) if self.val('mode')=='TCP' else (1,247)
        if not minimum<=lo<=hi<=maximum:raise ValueError(f'ID-Bereich muss zwischen {minimum} und {maximum} liegen')
        functions=[integer(v) for v in re.split(r'[,;\s]+',self.val('id_functions').strip()) if v]
        if not functions or any(f not in (1,2,3,4) for f in functions):raise ValueError('Such-FCs: 1, 2, 3 und/oder 4')
        addresses=[address(v) for v in re.split(r'[,;\s]+',self.val('id_addresses').strip()) if v]
        if not addresses or len(addresses)>32:raise ValueError('1 bis 32 Prüf-Adressen angeben')
        return {'ids':list(range(lo,hi+1)),'functions':list(dict.fromkeys(functions)),'addresses':list(dict.fromkeys(addresses))}
    def start_units(self,auto=False):
        if self.busy:return
        try:
            j=self.id_parameters();j['kind']='rtu_auto' if auto else 'units'
            if auto:
                if self.val('mode')!='RTU':raise ValueError('Zuerst Transport RTU und COM-Port wählen')
                j['bauds']=list(dict.fromkeys(integer(v) for v in re.split(r'[,;\s]+',self.val('auto_bauds').strip()) if v));j['parities']=list(dict.fromkeys(v.upper() for v in re.split(r'[,;\s]+',self.val('auto_parities').strip()) if v));j['stops']=list(dict.fromkeys(integer(v) for v in re.split(r'[,;\s]+',self.val('auto_stops').strip()) if v))
                if not j['bauds'] or not j['parities'] or not j['stops'] or len(j['bauds'])>10 or any(not 300<=v<=3000000 for v in j['bauds']) or any(v not in ('N','E','O') for v in j['parities']) or any(v not in (1,2) for v in j['stops']):raise ValueError('Baudraten, Paritäten und Stoppbits prüfen')
            self.units=[];self.unit_table.delete(*self.unit_table.get_children());self.submit(j)
        except Exception as e:messagebox.showerror('Slave-Suche',str(e))
    def start_scan(self):
        if self.busy:return
        try:
            self.apply_view();fc=self.function('scan_function');start=address(self.val('scan_start'),self.val('scan_notation'),fc);end=address(self.val('scan_end'),self.val('scan_notation'),fc);block=integer(self.val('scan_block'))
            if end<start or not 1<=block<=(2000 if fc in (1,2) else 125):raise ValueError('Suchbereich oder Blockgröße prüfen')
            self.scan_records={};self.scan_items={};self.ranges=[];self.last_range=None;self.scan_anchor=start;self.scan_table.delete(*self.scan_table.get_children());self.range_table.delete(*self.range_table.get_children())
            self.submit({'kind':'registers','unit':self.unit_id('scan_unit'),'function':fc,'start':start,'end':end,'block':block,'deep':self.val('deep')})
        except Exception as e:messagebox.showerror('Registersuche',str(e))
    def start_network(self):
        if self.busy:return
        try:
            import ipaddress
            n=ipaddress.ip_network(self.val('cidr').strip(),strict=False)
            if n.version!=4 or n.num_addresses>1024:raise ValueError('IPv4-Netz mit maximal 1024 Adressen angeben')
            unit=integer(self.val('net_unit'));workers=integer(self.val('net_workers'))
            if not 0<=unit<=255 or not 1<=workers<=16:raise ValueError('Unit-ID 0 bis 255; Parallelverbindungen 1 bis 16')
            self.hosts=[];self.host_table.delete(*self.host_table.get_children());self.submit({'kind':'network','cidr':str(n),'unit':unit,'workers':workers})
        except Exception as e:messagebox.showerror('TCP-Suche',str(e))
    def start_write(self):
        if self.busy or not self.val('write_enabled'):return
        try:
            cfg=self.configuration();unit=self.unit_id('write_unit');coils=self.val('write_area')=='Coils';base_fc=1 if coils else 3;start=address(self.val('write_start'),self.val('write_notation'),base_fc)
            tokens=[v for v in re.split(r'[;\s]+',self.val('write_values').strip()) if v]
            if not tokens:raise ValueError('Mindestens einen Schreibwert angeben')
            if coils:
                aliases={'0':0,'1':1,'aus':0,'ein':1,'off':0,'on':1,'false':0,'true':1}
                if any(v.lower() not in aliases for v in tokens):raise ValueError('Coils: 0/1, aus/ein oder false/true')
                values=[aliases[v.lower()] for v in tokens];fc=5 if len(values)==1 else 15;check_span(start,len(values),1968)
            else:
                values=[]
                for token in tokens:values.extend(encode(token,self.val('write_type'),self.val('write_byte'),self.val('write_word')))
                fc=6 if len(values)==1 else 16;check_span(start,len(values),123)
            preview='; '.join(map(str,values[:24]))+(' …' if len(values)>24 else '')
            text=f'Verbindung: {cfg.description()}\nSlave / Unit-ID: {unit}\nFunktion: FC{fc:02}\nProtokolladresse (0-basiert): {start}\nAnzahl: {len(values)}\nRohwerte: {preview}\n\nDatentyp: {"Coils" if coils else self.val("write_type")}\nBytes: {self.val("write_byte")}, Wörter: {self.val("write_word")}\n\nDiese Werte jetzt einmalig senden?'
            if not messagebox.askyesno('Schreibauftrag bestätigen',text):return
            self.write_result.set('Schreibauftrag wird gesendet …');self.vars['write_enabled'].set(False)
            self.submit({'kind':'write','unit':unit,'function':fc,'start':start,'values':values,'verify':self.val('verify')})
        except Exception as e:messagebox.showerror('Schreiben',str(e))
    def render_value(self,r,records,anchor):
        raw=r['raw'];fc=r['function'];addr=r['address'];size=TYPES[self.view['kind']][1]
        if fc in (1,2):converted='Ein' if raw else 'Aus'
        elif (addr-anchor)%size:converted='(Folgewort)'
        else:
            words=[records.get((r['unit'],fc,addr+i),{}).get('raw') for i in range(size)]
            if None in words:converted='(weitere Register fehlen)'
            else:
                try:
                    value=decode(words,self.view['kind'],self.view['byte'],self.view['word']);value=value*self.view['factor']+self.view['offset'] if self.view['factor']!=1 or self.view['offset'] else value
                    converted=format(value,'.10g') if isinstance(value,float) else str(value)
                except Exception as e:converted=str(e)
        def typed(kind):
            if fc in (1,2):return '—'
            words=[records.get((r['unit'],fc,addr+i),{}).get('raw') for i in range(TYPES[kind][1])]
            if None in words:return '—'
            value=decode(words,kind,self.view['byte'],self.view['word'])
            return format(value,'.10g' if kind=='Float32' else '.16g') if isinstance(value,float) else str(value)
        ascii_text='—' if fc in (1,2) else ''.join(chr(c) if 32<=c<127 else '·' for c in decode([raw],'UInt16',self.view['byte']).to_bytes(2,'big'))
        return (r['unit'],f'{fc:02}',addr,reference(addr,fc),raw,f'0x{raw:04X}',typed('Int16'),typed('UInt32'),typed('Int32'),typed('Float32'),typed('Float64'),typed('UInt64'),typed('Int64'),ascii_text,converted)
    def fill_value(self,r,scan=False):
        records=self.scan_records if scan else self.records;items=self.scan_items if scan else self.read_items;table=self.scan_table if scan else self.read_table;anchor=self.scan_anchor if scan else (self.active_read or {}).get('start',r['address'])
        key=(r['unit'],r['function'],r['address']);records[key]=r
        for addr in range(max(anchor,r['address']-3),r['address']+1):
            k=(r['unit'],r['function'],addr)
            if k not in records:continue
            row=self.render_value(records[k],records,anchor)
            if k in items:table.item(items[k],values=row)
            elif len(items)<20000:items[k]=table.insert('',tk.END,values=row)
    def clear_read(self):
        self.records={};self.read_items={};self.read_table.delete(*self.read_table.get_children())
    def recalculate(self):
        try:
            self.apply_view()
            for scan in (False,True):
                records=self.scan_records if scan else self.records;items=self.scan_items if scan else self.read_items;table=self.scan_table if scan else self.read_table;anchor=self.scan_anchor if scan and records else (self.active_read or {}).get('start',0)
                for k,item in items.items():table.item(item,values=self.render_value(records[k],records,anchor))
        except Exception as e:messagebox.showerror('Anzeige',str(e))
    def take_unit(self):
        selected=self.unit_table.selection()
        if not selected:return
        item=self.units[int(selected[0])]
        for name in ('unit','scan_unit','write_unit'):self.vars[name].set(str(item['unit']))
        if item.get('baud'):
            for key in ('baud','parity','stopbits'):
                if item.get(key)!='':self.vars[key].set(str(item[key]))
        self.status.set(f'ID {item["unit"]} übernommen. Verbindung wird erst mit der nächsten Aktion verwendet.')
    def take_register(self):
        selected=self.scan_table.selection()
        if not selected:return
        vals=self.scan_table.item(selected[0],'values');unit=int(vals[0]);addr=int(vals[2]);fc=int(vals[1])
        self.vars['unit'].set(str(unit));self.vars['read_start'].set(str(addr));self.vars['notation'].set('0-basiert');self.vars['function'].set(f'{fc:02} · {AREAS[fc]}');self.vars['write_unit'].set(str(unit));self.vars['write_start'].set(str(addr));self.vars['write_notation'].set('0-basiert')
        self.vars['write_area'].set('Coils' if fc in (1,2) else 'Holding Registers');self.notebook.select(self.read_tab)
        self.status.set('Adresse für Lesen übernommen; Schreibbereich separat prüfen. Input Registers / Discrete Inputs sind nur lesbar.')
    def take_host(self):
        selected=self.host_table.selection()
        if not selected:return
        item=self.hosts[int(selected[0])];self.vars['host'].set(item['host']);self.vars['port'].set(str(item['port']));self.vars['mode'].set('TCP');self.mode_changed();self.notebook.select(self.id_tab);self.status.set('IP übernommen. Auf diesem Gerät kann jetzt nach Slave-IDs gesucht werden.')
    def add_log(self,direction,text,timestamp=None):
        r={'time':timestamp or datetime.now().isoformat(timespec='milliseconds'),'direction':direction,'hex':text};self.logs.append(r);self.log_table.insert('',tk.END,values=[r[k] for k in ('time','direction','hex')]);children=self.log_table.get_children()
        if len(children)>2000:self.log_table.delete(children[0])
        self.log_table.yview_moveto(1)
    def clear_log(self):self.logs.clear();self.log_table.delete(*self.log_table.get_children())
    def pump(self):
        for _ in range(250):
            try:kind,data=self.events.get_nowait()
            except queue.Empty:break
            if kind=='traffic':self.add_log(data['direction'],data['hex'],data['time'])
            elif kind in ('message','error'):
                self.status.set(data);self.add_log('FEHLER' if kind=='error' else 'INFO',data)
                if kind=='error':self.failed=True
            elif kind=='done':
                self.progress.stop();self.progress.configure(mode='determinate',maximum=100)
                if self.cancel_requested:self.progress_text.set('Abgebrochen')
                elif self.failed:self.progress_text.set('Fehler')
                else:self.progress['value']=100;self.progress_text.set('100 % · Fertig')
                self.busy=False;self.writing=False;self.update_buttons()
            elif kind=='progress':
                percent=100*data['done']/max(1,data['total']);self.progress['value']=percent
                if not self.cancel_requested:self.progress_text.set(f'{percent:.0f} % · {data["done"]}/{data["total"]}')
                self.status.set(f'{data["done"]}/{data["total"]}: {data["text"]}')
            elif kind=='read':
                for i,v in enumerate(data['values']):
                    r={'unit':data['unit'],'function':data['function'],'address':data['start']+i,'raw':int(v),'time':data['time'],'endpoint':self.current_endpoint};self.records[(r['unit'],r['function'],r['address'])]=r
                for i in range(len(data['values'])):self.fill_value(self.records[(data['unit'],data['function'],data['start']+i)])
                self.status.set(f'{len(data["values"])} Werte gelesen · {data["time"]} · {self.current_endpoint}')
            elif kind=='value':
                data['time']=datetime.now().isoformat(timespec='seconds');data['endpoint']=self.current_endpoint;self.fill_value(data,True)
                if len(self.scan_records)>20000:self.scan_note.configure(text=f'{len(self.scan_records)} Treffer gespeichert; Anzeige auf 20.000 Zeilen begrenzt. CSV enthält alle Treffer.')
            elif kind=='range':
                if self.last_range and all(self.last_range[k]==data[k] for k in ('unit','function','status')) and self.last_range['end']+1==data['start']:
                    self.last_range['end']=data['end'];self.range_table.item(self.last_range['_item'],values=[self.last_range[k] for k in ('unit','function','start','end','status')])
                else:
                    self.ranges.append(data);data['_item']=self.range_table.insert('',tk.END,values=[data[k] for k in ('unit','function','start','end','status')]);self.last_range=data
            elif kind=='unit':
                index=len(self.units);self.units.append(data);self.unit_table.insert('',tk.END,iid=str(index),values=[data.get(k,'') for k in ('unit','function','address','value','status','endpoint','baud','parity','stopbits')])
            elif kind=='host':
                index=len(self.hosts);self.hosts.append(data);self.host_table.insert('',tk.END,iid=str(index),values=[data.get(k,'') for k in ('host','port','unit','status')])
            elif kind=='write_result':
                text=('QUITTIERUNG BESTÄTIGT' if data['ack'] else 'NICHT BESTÄTIGT')+'\n'+data['detail']+'\n'+data['verification'];self.write_result.set(text);self.add_log('SCHREIBEN',text.replace('\n',' | '));self.status.set(data['verification'])
        self.after(80,self.pump)
    def export_values(self,records):
        if not records:messagebox.showinfo('CSV','Noch keine Werte vorhanden.');return
        rows=[];anchor=self.scan_anchor if records is self.scan_records else (self.active_read or {}).get('start',0)
        for key in sorted(records):
            r=records[key];row=self.render_value(r,records,anchor);rows.append(dict(zip(['slave_id','function','address_zero_based','reference','uint16_raw','hex','int16','uint32','int32','float32','float64','uint64','int64','ascii','scaled'],row),endpoint=r['endpoint'],datatype=self.view['kind'],byte_order=self.view['byte'],word_order=self.view['word'],display_factor=self.view['factor'],display_offset=self.view['offset']))
        self.export_rows(rows,'Registerwerte')
    def export_rows(self,rows,name):
        if not rows:messagebox.showinfo('CSV','Keine Ergebnisse vorhanden.');return
        target=filedialog.asksaveasfilename(title='CSV speichern',defaultextension='.csv',initialfile=f'Modbus-{name}-{datetime.now():%Y%m%d-%H%M%S}.csv',filetypes=[('CSV','*.csv')])
        if not target:return
        try:
            keys=list(dict.fromkeys(k for row in rows for k in row if not k.startswith('_')))
            with open(target,'w',encoding='utf-8-sig',newline='') as f:
                writer=csv.DictWriter(f,fieldnames=keys,delimiter=';',extrasaction='ignore');writer.writeheader()
                for row in rows:writer.writerow({k:("'"+str(v) if isinstance(v,str) and v.startswith(('=','+','-','@')) else v) for k,v in row.items()})
            self.status.set(f'CSV gespeichert: {target}')
        except Exception as e:messagebox.showerror('CSV',str(e))
    def save_profile(self):
        target=filedialog.asksaveasfilename(title='Verbindungsprofil speichern',defaultextension='.json',initialfile='Modbus-Verbindung.json',filetypes=[('JSON','*.json')])
        if not target:return
        try:
            self.configuration();excluded={'write_values','write_enabled','cyclic'};data={name:v.get() for name,v in self.vars.items() if name not in excluded};Path(target).write_text(json.dumps({'format':'modbus-explorer-profile','version':1,'settings':data},ensure_ascii=False,indent=2),encoding='utf-8');self.status.set('Profil gespeichert. Schreibwerte und Schreibfreigabe werden nicht gespeichert.')
        except Exception as e:messagebox.showerror('Profil',str(e))
    def load_profile(self):
        if self.busy:messagebox.showinfo('Profil','Bitte die laufende Aktion zuerst beenden.');return
        target=filedialog.askopenfilename(title='Verbindungsprofil laden',filetypes=[('JSON','*.json')])
        if not target:return
        try:
            if Path(target).stat().st_size>100000:raise ValueError('Profildatei ist zu groß')
            d=json.loads(Path(target).read_text(encoding='utf-8-sig'))
            if d.get('format')!='modbus-explorer-profile' or d.get('version')!=1 or not isinstance(d.get('settings'),dict):raise ValueError('Kein unterstütztes Modbus-Explorer-Profil')
            allowed=set(self.vars)-{'write_values','write_enabled','cyclic'};old={n:v.get() for n,v in self.vars.items()}
            try:
                for n,value in d['settings'].items():
                    if n in allowed:
                        if not isinstance(value,(str,int,float,bool)) or len(str(value))>2000:raise ValueError('Ungültiger Profilwert')
                        self.vars[n].set(value)
                self.configuration();self.apply_view()
            except Exception:
                for n,v in old.items():self.vars[n].set(v)
                raise
            self.vars['write_enabled'].set(False);self.vars['cyclic'].set(False);self.update_buttons();self.mode_changed();self.status.set('Profil geladen. Es wurde keine Verbindung aufgebaut und nichts gesendet.')
        except Exception as e:messagebox.showerror('Profil',str(e))
    def demo(self):
        if self.busy:return
        self.clear_read();self.active_read={'start':0};self.current_endpoint='DEMO – keine Geräteverbindung';sample=[230,0xFFFE,16298,0,100,200,300,400,0,1]
        for i,v in enumerate(sample):self.records[(1,3,i)]={'unit':1,'function':3,'address':i,'raw':v,'time':datetime.now().isoformat(timespec='seconds'),'endpoint':self.current_endpoint}
        for row in list(self.records.values()):self.fill_value(row)
        self.status.set('DEMO-DATEN: keine Verbindung, keine Abfrage. Für echte Werte „Lesen starten“ verwenden.');self.add_log('DEMO','Beispielwerte wurden lokal erzeugt.');self.notebook.select(self.read_tab)
    def on_close(self):
        if self.writing and not messagebox.askyesno('Schreibauftrag läuft','Ein Schreibauftrag läuft noch. Beim Schließen kann sein Ergebnis unklar bleiben. Trotzdem schließen?'):return
        self.worker.close();self.destroy()
    def report_callback_exception(self,exc,val,tb):
        text=''.join(traceback.format_exception(exc,val,tb))
        try:
            path=Path(os.environ.get('TEMP') or os.environ.get('TMPDIR') or str(Path.home()))/'Modbus-Explorer-Fehler.log';path.write_text(text,encoding='utf-8');messagebox.showerror('Programmfehler',f'{val}\n\nDetails: {path}')
        except Exception:messagebox.showerror('Programmfehler',str(val))

def main():
    parser=argparse.ArgumentParser(description=TITLE);parser.add_argument('--self-test',metavar='JSON');parser.add_argument('--smoke-test',metavar='JSON');parser.add_argument('--demo',action='store_true');args=parser.parse_args()
    if args.self_test:
        import serial,platform
        assert crc16(bytes.fromhex('01030000000A'))==0xCDC5
        assert decode(encode('12,5','Float32'),'Float32')==12.5
        Path(args.self_test).write_text(json.dumps({'ok':True,'version':__version__,'platform':platform.platform(),'python':sys.version,'serial':serial.VERSION,'frozen':bool(getattr(sys,'frozen',False))},indent=2),encoding='utf-8');return
    if sys.platform=='win32':
        try:
            import ctypes
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except Exception:pass
    app=App()
    if args.demo or args.smoke_test:app.after(200,app.demo)
    if args.smoke_test:
        def finish():
            app.update_idletasks();Path(args.smoke_test).write_text(json.dumps({'ok':True,'version':__version__,'rows':len(app.records),'tabs':len(app.notebook.tabs()),'tk':app.tk.call('info','patchlevel'),'width':app.winfo_width(),'height':app.winfo_height()},indent=2),encoding='utf-8');app.on_close()
        app.after(5000,finish)
    app.mainloop()
if __name__=='__main__':main()
