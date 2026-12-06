import importlib.util, time, threading
from pathlib import Path
import gi
gi.require_version('Gtk','3.0')
from gi.repository import Gtk, GLib
spec=importlib.util.spec_from_file_location('vt',str(Path(__file__).resolve().parents[1] / 'voicetyper.py'))
vt=importlib.util.module_from_spec(spec);spec.loader.exec_module(vt)
for kind in ('unavailable','secure','readonly','rejected'):
 calls=[]
 result=vt.perform_delivery('test',lambda:kind,lambda t:True,lambda:calls.append('paste'),lambda *a:calls.append('window'),lambda *a,**k:None,lambda t:None)
 assert result=='fallback' and calls==['window'],(kind,calls)
w=Gtk.Window(title='VoiceTyper 焦點判斷測試')
box=Gtk.Box(orientation=Gtk.Orientation.VERTICAL);w.add(box)
entry=Gtk.Entry();button=Gtk.Button(label='非輸入欄位測試')
box.pack_start(entry,True,True,0);box.pack_start(button,True,True,0)
w.show_all();w.present();entry.grab_focus()
errors=[]
def check(stage):
 try:
  assert w.is_active(),'Test window not active'
  c=vt.collect_atspi_focus();k=vt.focus_kind_from_candidates(c)
  print(stage,k,c,flush=True)
  if stage=='editable':
   assert k=='editable'
   d=vt.Daemon.__new__(vt.Daemon)
   def deliver():
    vt.perform_delivery('自動輸入驗證成功',d.editable_focus,d.copy_clipboard,d.paste_keys,lambda *a:errors.append(a),lambda *a,**k:None,time.sleep)
    GLib.timeout_add(1000,check,'pasted')
   threading.Thread(target=deliver,daemon=True).start()
  elif stage=='pasted':
   assert entry.get_text()=='自動輸入驗證成功',entry.get_text()
   entry.set_visibility(False);GLib.timeout_add(500,check,'password')
  elif stage=='password':
   assert k=='secure'
   entry.set_visibility(True);entry.set_editable(False);GLib.timeout_add(500,check,'readonly')
  elif stage=='readonly':
   assert k!='editable'
   button.grab_focus();GLib.timeout_add(500,check,'button')
  else:
   assert k=='rejected'
   Gtk.main_quit()
 except Exception as e:
  errors.append(repr(e));Gtk.main_quit()
 return False
GLib.timeout_add(1000,check,'editable');Gtk.main();w.destroy()
assert not errors,errors
print('PASS: actual focus detection, auto-paste, password, readonly, button and unknown-focus policy')
