import struct,numpy as np
from pathlib import Path
class GG:
 def __init__(self,path):
  self.path=Path(path); self.b=bytearray(self.path.read_bytes());self.p=0
  def read(fmt):
   s=struct.Struct('<'+fmt);x=s.unpack_from(self.b,self.p);self.p+=s.size;return x[0] if len(x)==1 else x
  def string():return bytes(self.b[self.p2(n:=read('Q')):self.p]).decode('utf8')
  magic=bytes(self.b[:4]);self.p=4;v=read('I');nt=read('Q');nk=read('Q');assert magic==b'GGUF' and v==3
  self.crcpos=None
  for _ in range(nk):
   name=string();typ=read('I');assert name=='crc32' and typ==4;self.crcpos=self.p;self.stored=read('I')
  self.t={}
  for _ in range(nt):
   name=string();n=read('I');dims=[read('Q') for i in range(n)];kind=read('I');off=read('Q');self.t[name]=(dims,kind,off)
  self.base=(self.p+31)//32*32
  assert set(self.t)=={'feat','embedding','tokens','text'}
  for name,(dims,kind,off) in self.t.items():
   size=int(np.prod(dims))*{0:4,26:4,24:1}[kind];self.t[name]=(dims,kind,self.base+off,size)
 def p2(self,n):o=self.p;self.p+=n;return o
 def data(self,name):
  d,k,o,n=self.t[name];return self.b[o:o+n]
 def embed(self):return np.frombuffer(self.data('embedding'),'<f4').copy()
 def calc_crc(self):
  table=[]
  for i in range(256):
   crc=i
   for _ in range(8):crc=(crc>>1)^((-(crc&1))&0xedb88320)
   table.append(crc)
  def step(buf,crc):
   for x in buf:crc=((crc>>8)&0xffffff)^table[(crc^x)&255]
   return (~crc)&0xffffffff
  c=step(self.data('text'),0);c=step(struct.pack('<I',self.t['text'][0][0]),c)
  for name in ('feat','embedding'):
   dims=self.t[name][0];shape=[dims[1] if len(dims)>1 else 1,dims[0]];c=step(self.data(name),c);c=step(struct.pack('<II',*shape),c)
  c=step(self.data('tokens'),c);c=step(struct.pack('<I',self.t['tokens'][0][0]),c);return c
 def put_embedding(self,e,path):
  dims,k,o,n=self.t['embedding']; assert n==768;self.b[o:o+n]=np.asarray(e,dtype='<f4').tobytes();struct.pack_into('<I',self.b,self.crcpos,self.calc_crc());Path(path).write_bytes(self.b)
