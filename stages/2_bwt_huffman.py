#!/usr/bin/env python3
import sys,struct,heapq
BS=524288
class W:
 def __init__(self): self.o=bytearray();self.x=0;self.n=0
 def put(self,v,n):
  while n:
   k=min(8-self.n,n);self.x=(self.x<<k)|((v>>(n-k))&((1<<k)-1));self.n+=k;n-=k
   if self.n==8:self.o.append(self.x);self.x=self.n=0
 def finish(self):
  if self.n:self.o.append(self.x<<(8-self.n))
  return self.o
class R:
 def __init__(self,b):self.b=b;self.i=0;self.x=0;self.n=0
 def get(self,n):
  v=0
  while n:
   if not self.n:self.x=self.b[self.i] if self.i<len(self.b) else 0;self.i+=1;self.n=8
   k=min(n,self.n);v=(v<<k)|((self.x>>(self.n-k))&((1<<k)-1));self.n-=k;n-=k
  return v

def bwt(data):
 n=len(data)
 # Seed ranks with cyclic two-byte prefixes.
 order=sorted(range(n),key=lambda i: (data[i]<<8)|data[(i+1)%n])
 rank=[0]*n; r=-1; prev=-1
 for i in order:
  c=(data[i]<<8)|data[(i+1)%n]
  if c!=prev:r+=1;prev=c
  rank[i]=r
 k=2
 while k<n and r<n-1:
  base=r+1
  keys=[rank[i]*base+rank[(i+k)%n] for i in range(n)]
  order.sort(key=keys.__getitem__)
  nr=[0]*n; r=0; p=order[0]; a=keys[p]
  for i in order[1:]:
   x=keys[i]
   if x!=a:r+=1;a=x
   nr[i]=r
  rank=nr;k<<=1
 out=bytearray(n); primary=0
 for j,i in enumerate(order):
  if i==0:primary=j
  out[j]=data[(i-1)%n]
 return out,primary

def invbwt(last,primary):
 n=len(last); counts=[0]*256
 for c in last:counts[c]+=1
 starts=[0]*256;s=0
 for c in range(256):starts[c]=s;s+=counts[c]
 seen=[0]*256; nxt=[0]*n
 for i,c in enumerate(last):nxt[i]=starts[c]+seen[c];seen[c]+=1
 out=bytearray(n);p=primary
 for i in range(n-1,-1,-1):out[i]=last[p];p=nxt[p]
 return out

def mtf_encode(b):
 mtf=list(range(256)); out=[]; run=0
 def flush(run,out):
  while run:
   run-=1;out.append(run&1);run>>=1
 for c in b:
  j=mtf.index(c)
  if j==0:run+=1;continue
  if run:flush(run,out);run=0
  out.append(j+2);mtf.pop(j);mtf.insert(0,c)
 if run:flush(run,out)
 return out

def mtf_decode(t,n):
 mtf=list(range(256));out=bytearray();run=0;shift=0
 for s in t:
  if s<2:
   run+=(s+1)<<shift;shift+=1
  else:
   if run:
    out.extend(bytes((mtf[0],))*run);run=shift=0
   j=s-2;c=mtf.pop(j);mtf.insert(0,c);out.append(c)
 if shift:out.extend(bytes((mtf[0],))*run)
 if len(out)!=n:raise ValueError('bad MTF')
 return out

def hufflen(freq):
 h=[];serial=0
 for s,f in enumerate(freq):
  if f:heapq.heappush(h,(f,serial,s));serial+=1
 if not h:return [0]*len(freq)
 if len(h)==1:
  z=[0]*len(freq);z[h[0][2]]=1;return z
 nodes=[]
 while len(h)>1:
  a=heapq.heappop(h);b=heapq.heappop(h);q=len(nodes);nodes.append((a[2],b[2]));heapq.heappush(h,(a[0]+b[0],serial,len(freq)+q));serial+=1
 out=[0]*len(freq);stack=[(h[0][2],0)]
 while stack:
  x,d=stack.pop()
  if x<len(freq):out[x]=d
  else:
   a,b=nodes[x-len(freq)];stack.extend(((a,d+1),(b,d+1)))
 return out

def mkcodes(ls):
 pairs=sorted((l,s) for s,l in enumerate(ls) if l);d={};c=0;prev=0
 for l,s in pairs:c<<=l-prev;d[s]=(c,l);c+=1;prev=l
 return d

def compress(data):
 o=bytearray(b'BW4'+struct.pack('>I',BS))
 for st in range(0,len(data),BS):
  raw=data[st:st+BS];last,primary=bwt(raw); toks=mtf_encode(last);freq=[[0]*258 for _ in range(3)];ctx=0
  for x in toks:freq[ctx][x]+=1;ctx=0 if x==0 else 1 if x<=3 else 2
  ls=[hufflen(f) for f in freq];codes=[mkcodes(z) for z in ls];w=W();ctx=0
  for x in toks:c,l=codes[ctx][x];w.put(c,l);ctx=0 if x==0 else 1 if x<=3 else 2
  payload=w.finish();o+=struct.pack('>III',len(raw),primary,len(toks));
  for table in ls:
   o.append(2);i=0
   while i<len(table):
    if table[i]==0:
     j=i+1
     while j<len(table) and table[j]==0 and j-i<255:j+=1
     o.extend((0,j-i));i=j
    else:o.append(table[i]);i+=1
  o+=struct.pack('>I',len(payload));o+=payload
 if len(data) and len(o) >= len(data):
  return b'RAW'+struct.pack('>I',len(data))+data
 return bytes(o)

def decompress(blob):
 if blob[:3]==b'RAW':return blob[7:7+struct.unpack('>I',blob[3:7])[0]]
 if blob[:3]!=b'BW4':raise ValueError('bad file')
 bs=struct.unpack('>I',blob[3:7])[0];p=7;out=bytearray()
 while p<len(blob):
  n,primary,nt=struct.unpack('>III',blob[p:p+12]);p+=12;ls=[]
  for _ in range(3):
   mode=blob[p];p+=1
   if mode==1:ls.append(list(blob[p:p+258]));p+=258
   elif mode==0:
    table=[];acc=bits=0
    for _j in range(258):
     while bits<5:acc=(acc<<8)|blob[p];p+=1;bits+=8
     bits-=5;table.append((acc>>bits)&31);acc&=(1<<bits)-1
    ls.append(table)
   else:
    table=[]
    while len(table)<258:
     v=blob[p];p+=1
     if v==0:r=blob[p];p+=1;table.extend([0]*r)
     else:table.append(v)
    ls.append(table)
  sz=struct.unpack('>I',blob[p:p+4])[0];p+=4;payload=blob[p:p+sz];p+=sz
  trees=[]
  for table in ls:
   codes=mkcodes(table);tree={}
   for sym,(c,l) in codes.items():
    q=tree
    for j in range(l-1,-1,-1):q=q.setdefault((c>>j)&1,{})
    q['s']=sym
   trees.append(tree if tree else {'s': 0})
  r=R(payload);t=[];ctx=0
  for _ in range(nt):
   q=trees[ctx]
   while 's' not in q:q=q[r.get(1)]
   sym=q['s'];t.append(sym);ctx=0 if sym==0 else 1 if sym<=3 else 2
  last=invbwt(mtf_decode(t,n),primary);out+=last
 return bytes(out)
def main():
 if len(sys.argv)!=4 or sys.argv[1] not in ('c','d'):raise SystemExit('usage: compress.py c|d IN OUT')
 with open(sys.argv[2],'rb') as f:b=f.read()
 x=compress(b) if sys.argv[1]=='c' else decompress(b)
 with open(sys.argv[3],'wb') as f:f.write(x)
if __name__=='__main__':main()
