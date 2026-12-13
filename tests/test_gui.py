import os,time,unittest,tempfile,json
from pathlib import Path
from unittest.mock import patch
from fake_device import TCPDevice
@unittest.skipUnless(os.environ.get('DISPLAY'),'GUI-Test benötigt einen X-Bildschirm')
class GuiTests(unittest.TestCase):
    def setUp(self):
        from app import App
        self.server=TCPDevice();self.app=App();self.errors=[];self.app.report_callback_exception=lambda exc,val,tb:self.errors.append(str(val));self.app.vars['host'].set('127.0.0.1');self.app.vars['port'].set(str(self.server.port));self.app.vars['timeout'].set('150');self.app.vars['gap'].set('0');self.app.update()
    def tearDown(self):
        for callback in self.app.tk.splitlist(self.app.tk.call('after','info')):
            self.app.after_cancel(callback)
        self.app.on_close();self.app.worker.thread.join(1);self.server.close()
    def done(self):
        end=time.monotonic()+5
        while self.app.busy and time.monotonic()<end:self.app.update();time.sleep(.02)
        self.app.update();self.assertFalse(self.app.busy);self.assertEqual(self.errors,[])
    def test_ui_read_scan_and_targeted_write(self):
        a=self.app;a.vars['read_count'].set('2');a.start_read();self.done();self.assertEqual(a.records[(1,3,1)]['raw'],7)
        a.vars['scan_end'].set('9');a.start_scan();self.done();self.assertEqual(set(k[2]for k in a.scan_records),{0,1,5,6})
        a.vars['write_start'].set('20');a.vars['write_type'].set('Float32');a.vars['write_values'].set('12,5');a.vars['write_enabled'].set(True)
        with patch('tkinter.messagebox.askyesno',return_value=True):a.start_write();self.done()
        self.assertIn('stimmen überein',a.write_result.get());self.assertEqual(self.server.device.holding[20],0x4148);self.assertEqual(len(self.server.device.writes),1);self.assertFalse(a.val('write_enabled'))
    def test_profile_does_not_send_or_persist_write_permission(self):
        a=self.app
        with tempfile.TemporaryDirectory() as d:
            path=str(Path(d)/'profile.json');a.vars['write_values'].set('55');a.vars['write_enabled'].set(True);a.vars['cyclic'].set(True)
            with patch('tkinter.filedialog.asksaveasfilename',return_value=path):a.save_profile()
            settings=json.loads(Path(path).read_text())['settings'];self.assertNotIn('write_values',settings);self.assertNotIn('write_enabled',settings);self.assertNotIn('cyclic',settings)
            with patch('tkinter.filedialog.askopenfilename',return_value=path):a.load_profile()
            self.assertFalse(a.val('write_enabled'));self.assertFalse(a.val('cyclic'));self.assertEqual(self.server.device.requests,[])
    def test_transport_fields_and_controls_remain_visible_at_minimum_size(self):
        a=self.app;a.geometry('1060x700');a.update()
        for mode,network,serial in [('TCP',True,False),('RTU',False,True),('RTU über TCP',True,False)]:
            a.vars['mode'].set(mode);a.mode_changed();a.update()
            self.assertEqual(bool(a.tcp_fields.winfo_ismapped()),network)
            self.assertEqual(bool(a.serial_fields.winfo_ismapped()),serial)
            self.assertEqual(a.auto_fields.winfo_manager()=='pack',serial)
            self.assertTrue(a.stop_button.winfo_ismapped());self.assertLess(a.stop_button.winfo_rooty()+a.stop_button.winfo_height(),a.winfo_rooty()+a.winfo_height())
    def test_scan_progress_and_cancel_keep_partial_results(self):
        a=self.app;a.vars['scan_end'].set('1000');a.vars['gap'].set('60');a.start_scan()
        end=time.monotonic()+3
        while time.monotonic()<end:
            a.update()
            if float(a.progress['value'])>0:break
            time.sleep(.02)
        self.assertTrue(a.busy);self.assertGreater(float(a.progress['value']),0);self.assertLess(float(a.progress['value']),100)
        self.assertIn('%',a.progress_text.get());self.assertFalse(a.stop_button.instate(['disabled']))
        a.stop_button.invoke();self.done()
        self.assertEqual(a.progress_text.get(),'Abgebrochen');self.assertTrue(a.scan_records);self.assertLess(float(a.progress['value']),100)
    def test_compact_layout_and_parallel_register_types(self):
        from modbus_explorer.protocol import encode
        a=self.app;a.geometry('1060x700');a.update()
        self.assertFalse(a.read_options.winfo_manager());self.assertLess(a.read_table.winfo_rooty()-a.winfo_rooty(),350)
        self.assertGreater(a.read_table.winfo_height(),300)
        a.options_button.invoke();a.update();self.assertEqual(a.read_options.winfo_manager(),'pack')
        a.options_button.invoke();a.update();self.assertFalse(a.read_options.winfo_manager())
        records={}
        for i,v in enumerate([0x3f80,0,0x4142,0xffff]):
            records[(1,3,i)]={'unit':1,'function':3,'address':i,'raw':v,'time':'test','endpoint':'test'}
        row=dict(zip(a.value_columns(),a.render_value(records[(1,3,0)],records,0)))
        self.assertEqual(row['float32'],'1');self.assertEqual(row['uint32'],'1065353216');self.assertNotIn('bits',row);self.assertNotIn('time',row)
        row=dict(zip(a.value_columns(),a.render_value(records[(1,3,2)],records,0)))
        self.assertEqual(row['ascii'],'AB');self.assertEqual(row['float64'],'—')
        row=dict(zip(a.value_columns(),a.render_value(records[(1,3,3)],records,0)))
        self.assertEqual(row['signed'],'-1');self.assertEqual(row['uint32'],'—')
        for i,v in enumerate(encode(12.5,'Float64')):records[(1,3,i)]['raw']=v
        row=dict(zip(a.value_columns(),a.render_value(records[(1,3,0)],records,0)));self.assertEqual(row['float64'],'12.5')
        a.view['byte']='Little Endian';a.view['word']='Umgekehrt'
        for i,v in enumerate(encode(-12.5,'Float32','Little Endian','Umgekehrt')):records[(1,3,i)]['raw']=v
        row=dict(zip(a.value_columns(),a.render_value(records[(1,3,0)],records,0)));self.assertEqual(row['float32'],'-12.5')
