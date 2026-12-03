"""Exercise the real bootstrap/stdio protocol with no FreeHand login or display."""
import base64, hashlib, hmac, json, os, struct, subprocess, sys, unittest
from importlib.util import find_spec
import select, shutil, time
from pathlib import Path
SRC=Path(__file__).resolve().parents[1]/'src'
KEY=b'k'*32
PNG=base64.b64decode('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAusB9WHNfaEAAAAASUVORK5CYII=')
TARGET='''import sys,os,json,types
sys.path.insert(0,sys.argv[1]);import review_client
class Client:
 def flash(self,*a): self.note=a[0]
 def add_image(self,data,label):self.image=[data.hex(),label];return '[Image #1]'
client=Client();review_client.install(types.SimpleNamespace(Interactive=Client),object)
token=client.paste_image()
print(json.dumps([token,getattr(client,'note',None),getattr(client,'image',None)]), flush=True)'''
class ImageInput(unittest.TestCase):
 def run_image(self, header, data=b'', target=TARGET):
    with subprocess.Popen([sys.executable,'-I','-B','-c',target,str(SRC)],env={'FH_IMAGE_INPUT':'1'},stdin=-1,stdout=-1,stderr=-1) as p:
        # No disclosure until the TUI reads the key and writes its private request.
        p.stdin.write(KEY);p.stdin.flush()
        import select
        self.assertTrue(select.select([p.stderr],[],[],3)[0]);self.assertEqual(p.stderr.readline(),('FH-IMAGE 1 '+hmac.new(KEY,b'image:1',hashlib.sha256).hexdigest()+'\n').encode())
        out,err=p.communicate(header+data,timeout=6);self.assertEqual(p.returncode,0,err);self.assertEqual(err,b'');return json.loads(out)
 def test_image(self):
    self.assertEqual(self.run_image(struct.pack('>IBI',1,0,len(PNG)),PNG),['[Image #1] ',None,[PNG.hex(),'clipboard']])
 @unittest.skipUnless(find_spec('freehand'), 'requires the installed FreeHand interpreter')
 def test_installed_freehand_ctrl_v_and_compose(self):
    target="""import sys,types,json
sys.path.insert(0,sys.argv[1]);import review_client
from freehand import tui,ui
from prompt_toolkit.buffer import Buffer
from prompt_toolkit.keys import Keys
from pathlib import Path
review_client.install(ui, object)
client=object.__new__(ui.Interactive);client.agent=types.SimpleNamespace(cfg={});client.images={};client.pastes={};client.cwd=Path.cwd()
area=object.__new__(tui.InputArea);area.host=client;area.buffer=Buffer();area.finding=None
binding,=[b for b in area._bindings().bindings if b.keys==(Keys.ControlV,)]
assert binding.filter();binding.handler(None)
assert area.buffer.text=='[Image #1] '
text,images,labels,problems=client.compose(area.buffer.text+'describe');assert not problems
print(json.dumps([text,images[0][1].hex(),labels]))"""
    text,image,labels=self.run_image(struct.pack('>IBI',1,0,len(PNG)),PNG,target)
    self.assertEqual(text,'[Image #1] describe');self.assertEqual(image,PNG.hex());self.assertIn('clipboard',labels[0])
 @unittest.skipUnless(find_spec('freehand') and shutil.which('node'), 'requires installed FreeHand and Node')
 def test_host_pty_key_round_trip(self):
    master,slave=os.openpty()
    parent=Path(__file__).resolve().parent
    try:
        p=subprocess.Popen([shutil.which('node'),str(parent/'clipboard_loopback.mjs'),sys.executable,str(Path(__file__).resolve())],stdin=slave,stdout=slave,stderr=slave)
        os.close(slave)
        def expect(mark):
            buf=b'';deadline=time.monotonic()+5
            while mark not in buf:
                self.assertTrue(select.select([master],[],[],max(0,deadline-time.monotonic()))[0],buf)
                buf+=os.read(master,8192)
        try:
            expect(b'INPUT_READY');os.write(master,b'\x16');expect(b'NO_IMAGE');os.write(master,b'\x16');expect(b'DRAFT_ONLY')
            self.assertIsNone(p.poll());os.write(master,b'\r');expect(b'COMPOSE_OK');self.assertEqual(p.wait(timeout=5),0)
        finally:
            if p.poll() is None:p.kill();p.wait()
    finally:os.close(master)
 def test_errors(self):
    for status in range(1,6):
        token,note,image=self.run_image(struct.pack('>IBI',1,status,0));self.assertTrue(note);self.assertIsNone(token);self.assertIsNone(image)
 def test_short_oversize_or_mismatched_reply(self):
    for data in [b'',struct.pack('>IBI',1,0,4000001),struct.pack('>IBI',2,3,0),struct.pack('>IBI',1,0,99)+b'wrong']:
        self.assertIn('unavailable',self.run_image(data)[1])
def inner_ui():
    import types,tty
    sys.path.insert(0,str(SRC));import review_client
    from freehand import tui,ui
    from prompt_toolkit.buffer import Buffer
    from prompt_toolkit.keys import Keys
    review_client.install(ui,object);tty.setraw(0)
    client=object.__new__(ui.Interactive);client.agent=types.SimpleNamespace(cfg={});client.images={};client.pastes={};client.cwd=Path.cwd();client.flash=lambda msg:None
    area=object.__new__(tui.InputArea);area.host=client;area.buffer=Buffer();area.finding=None
    binding,=[b for b in area._bindings().bindings if b.keys==(Keys.ControlV,)]
    os.write(1,b'INPUT_READY');assert os.read(0,1)==b'\x16';binding.handler(None);assert area.buffer.text==''
    os.write(1,b'NO_IMAGE');assert os.read(0,1)==b'\x16';binding.handler(None);assert area.buffer.text=='[Image #1] '
    os.write(1,b'DRAFT_ONLY');assert os.read(0,1)==b'\r';_,imgs,_,problems=client.compose(area.buffer.text);assert not problems and imgs==[('clipboard',PNG)]
    os.write(1,b'COMPOSE_OK')

if __name__=='__main__':
    if sys.argv[1:]==['inner-ui']:inner_ui()
    else:unittest.main()
