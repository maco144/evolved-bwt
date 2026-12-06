#!/usr/bin/env python3
import sys,struct
BS=524288
MASK=0xffffffff
class BW:
 def __init__(self): self.o=bytearray();self.x=0;self.n=0
 def put(self,b):
  self.x=(self.x<<1)|b;self.n+=1
  if self.n==8:self.o.append(self.x);self.x=self.n=0
 def finish(self):
  if self.n:self.o.append(self.x<<(8-self.n))
  return self.o
class BR:
 def __init__(self,b):self.b=b;self.i=0;self.x=0;self.n=0
 def get(self):
  if not self.n:
   self.x=self.b[self.i] if self.i<len(self.b) else 0;self.i+=1;self.n=8
  self.n-=1;return (self.x>>self.n)&1
class Model:
 def __init__(self):
  self.f=[1]*258;self.tree=[0]*259;self.total=258
  for i in range(1,259):self.tree[i]=i&-i
 def pref(self,k):
  z=0
  while k:z+=self.tree[k];k-=k&-k
  return z
 def cum(self,s):return self.pref(s),self.pref(s+1),self.total
 def sym(self,v):
  idx=0;bit=256;acc=0
  while bit:
   q=idx+bit
   if q<259 and acc+self.tree[q]<=v:idx=q;acc+=self.tree[q]
   bit>>=1
  return idx,acc,acc+self.f[idx],self.total
 def up(self,s):
  self.f[s]+=32;self.total+=32;i=s+1
  while i<259:self.tree[i]+=32;i+=i&-i
  if self.total>=65536:
   self.f=[(x+1)//2 for x in self.f];self.total=sum(self.f);self.tree=[0]*259
   for j,x in enumerate(self.f,1):
    i=j
    while i<259:self.tree[i]+=x;i+=i&-i

def models():return [Model() for _ in range(16)]
def cat(x):return 0 if x==0 else 1 if x==1 else 2 if x<=4 else 3
class Enc:
 def __init__(self):self.low=0;self.high=MASK;self.pending=0;self.w=BW()
 def bitplus(self,b):
  self.w.put(b)
  for _ in range(self.pending):self.w.put(1-b)
  self.pending=0
 def code(self,lo,hi,total):
  r=self.high-self.low+1;self.high=self.low+r*hi//total-1;self.low=self.low+r*lo//total
  while 1:
   if self.high<0x80000000:self.bitplus(0)
   elif self.low>=0x80000000:self.bitplus(1);self.low-=0x80000000;self.high-=0x80000000
   elif self.low>=0x40000000 and self.high<0xc0000000:self.pending+=1;self.low-=0x40000000;self.high-=0x40000000
   else:break
   self.low=(self.low<<1)&MASK;self.high=((self.high<<1)|1)&MASK
 def finish(self):
  self.pending+=1;self.bitplus(0 if self.low<0x40000000 else 1);return self.w.finish()
class Dec:
 def __init__(self,b):self.r=BR(b);self.low=0;self.high=MASK;self.v=0
 def start(self):
  for _ in range(32):self.v=((self.v<<1)|self.r.get())&MASK
 def sym(self,m):
  r=self.high-self.low+1;z=((self.v-self.low+1)*m.total-1)//r
  s,a,b,t=m.sym(z);self.high=self.low+r*b//t-1;self.low=self.low+r*a//t
  while 1:
   if self.high<0x80000000:pass
   elif self.low>=0x80000000:self.v-=0x80000000;self.low-=0x80000000;self.high-=0x80000000
   elif self.low>=0x40000000 and self.high<0xc0000000:self.v-=0x40000000;self.low-=0x40000000;self.high-=0x40000000
   else:break
   self.low=(self.low<<1)&MASK;self.high=((self.high<<1)|1)&MASK;self.v=((self.v<<1)|self.r.get())&MASK
  m.up(s);return s

def bwt(data):
 n=len(data);order=sorted(range(n),key=lambda i:(data[i]<<8)|data[(i+1)%n]);rank=[0]*n;r=-1;prev=-1
 for i in order:
  c=(data[i]<<8)|data[(i+1)%n]
  if c!=prev:r+=1;prev=c
  rank[i]=r
 k=2
 while k<n and r<n-1:
  base=r+1;keys=[rank[i]*base+rank[(i+k)%n] for i in range(n)];order.sort(key=keys.__getitem__);nr=[0]*n;r=0;p=order[0];a=keys[p]
  for i in order[1:]:
   x=keys[i]
   if x!=a:r+=1;a=x
   nr[i]=r
  rank=nr;k<<=1
 out=bytearray(n);primary=0
 for j,i in enumerate(order):
  if i==0:primary=j
  out[j]=data[(i-1)%n]
 return out,primary
def invbwt(last,primary):
 n=len(last);counts=[0]*256
 for c in last:counts[c]+=1
 starts=[0]*256;s=0
 for c in range(256):starts[c]=s;s+=counts[c]
 seen=[0]*256;nxt=[0]*n
 for i,c in enumerate(last):nxt[i]=starts[c]+seen[c];seen[c]+=1
 out=bytearray(n);p=primary
 for i in range(n-1,-1,-1):out[i]=last[p];p=nxt[p]
 return out
def mtfenc(b):
 mtf=list(range(256));out=[];run=0
 def flush(run,out):
  while run:run-=1;out.append(run&1);run>>=1
 for c in b:
  j=mtf.index(c)
  if j==0:run+=1;continue
  if run:flush(run,out);run=0
  out.append(j+2);mtf.pop(j);mtf.insert(0,c)
 if run:flush(run,out)
 return out
def mtfdec(t,n):
 mtf=list(range(256));out=bytearray();run=shift=0
 for s in t:
  if s<2:run+=(s+1)<<shift;shift+=1
  else:
   if run:out.extend(bytes((mtf[0],))*run);run=shift=0
   j=s-2;c=mtf.pop(j);mtf.insert(0,c);out.append(c)
 if shift:out.extend(bytes((mtf[0],))*run)
 if len(out)!=n:raise ValueError('bad MTF')
 return out
class BitModel:
 def __init__(self,cal):
  self.total=4096;self.fast=self.slow=2048;self.cal=cal
 @property
 def p(self):
  p=(self.fast+self.slow)>>1;v=self.cal[p>>7]
  return p if v is None else (p+v)>>1
 def sym(self,v):
  p=self.p
  return (0,0,4096-p,4096) if v<4096-p else (1,4096-p,4096,4096)
 def up(self,b):
  target=4095 if b else 1;p=(self.fast+self.slow)>>1;i=p>>7;v=self.cal[i]
  if v is None:v=p
  self.cal[i]=v+((target-v)>>6)
  self.fast+=((target-self.fast)>>4);self.slow+=((target-self.slow)>>7)

def bitmodels():
 cal=[[None]*32 for _ in range(512)]
 return [[BitModel(cal[i]) for i in range(512)] for _ in range(16)]
def compress(data):
 o=bytearray(b'BT1')
 for st in range(0,len(data),BS):
  raw=data[st:st+BS];last,primary=bwt(raw);t=mtfenc(last);enc=Enc();ms=bitmodels();ctx=prev=0
  for x in t:
   models=ms[prev*4+ctx];node=1
   bits=[0,x] if x<2 else [1]+[(x-2>>k)&1 for k in range(7,-1,-1)]
   for b in bits:
    m=models[node];p=m.p
    if b:enc.code(4096-p,4096,4096)
    else:enc.code(0,4096-p,4096)
    m.up(b);node=node*2+b
   if x>=2:prev,ctx=ctx,cat(x)
  p=enc.finish();o+=struct.pack('>IIII',len(raw),primary,len(t),len(p))+p
 if len(o)>=len(data):return b'RAW'+struct.pack('>I',len(data))+data
 return o

def decompress(b):
 if b[:3]==b'RAW':return b[7:7+struct.unpack('>I',b[3:7])[0]]
 if b[:3]!=b'BT1':raise ValueError('bad file')
 p=3;out=bytearray()
 while p<len(b):
  n,primary,nt,sz=struct.unpack('>IIII',b[p:p+16]);p+=16;d=Dec(b[p:p+sz]);p+=sz;d.start();ms=bitmodels();ctx=prev=0;t=[]
  for _ in range(nt):
   models=ms[prev*4+ctx];first=d.sym(models[1]);node=2+first
   if first:
    x=0
    for k in range(8):
     bit=d.sym(models[node]);node=node*2+bit;x=x*2+bit
    x+=2
   else:x=d.sym(models[2])
   t.append(x)
   if x>=2:prev,ctx=ctx,cat(x)
  out+=invbwt(mtfdec(t,n),primary)
 return bytes(out)
def main():
 if len(sys.argv)!=4 or sys.argv[1] not in('c','d'):raise SystemExit('usage: compress.py c|d IN OUT')
 b=open(sys.argv[2],'rb').read();x=compress(b) if sys.argv[1]=='c' else decompress(b);open(sys.argv[3],'wb').write(x)
if __name__=='__main__':main()
