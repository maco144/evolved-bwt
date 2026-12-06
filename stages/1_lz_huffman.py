#!/usr/bin/env python3
"""Lossless LZ/Huffman compressor for arbitrary byte/text files (pure Python)."""
import sys, struct, heapq

class BW:
    def __init__(self): self.b=bytearray(); self.x=0; self.n=0
    def put(self,v,n):
        while n:
            k=min(8-self.n,n); self.x=(self.x<<k)|((v>>(n-k))&((1<<k)-1)); self.n+=k; n-=k
            if self.n==8: self.b.append(self.x); self.x=self.n=0
    def finish(self):
        if self.n: self.b.append(self.x<<(8-self.n))
        return self.b
class BR:
    def __init__(self,b): self.b=b; self.i=0; self.x=0; self.n=0
    def get(self,n):
        v=0
        while n:
            if not self.n:
                self.x=self.b[self.i] if self.i<len(self.b) else 0; self.i+=1; self.n=8
            k=min(self.n,n); v=(v<<k)|((self.x>>(self.n-k))&((1<<k)-1)); self.n-=k; n-=k
        return v

def lengths(freq):
    h=[]; serial=0
    for i,f in enumerate(freq):
        if f: heapq.heappush(h,(f,serial,i)); serial+=1
    if not h: return [0]*len(freq)
    if len(h)==1:
        z=[0]*len(freq); z[h[0][2]]=1; return z
    nodes=[]
    while len(h)>1:
        a=heapq.heappop(h); b=heapq.heappop(h); idx=len(nodes); nodes.append((a[2],b[2])); heapq.heappush(h,(a[0]+b[0],serial, len(freq)+idx)); serial+=1
    out=[0]*len(freq); stack=[(h[0][2],0)]
    while stack:
        i,d=stack.pop()
        if i<len(freq): out[i]=d
        else:
            a,b=nodes[i-len(freq)]; stack.append((a,d+1)); stack.append((b,d+1))
    return out

def codes_from_lengths(ls):
    pairs=sorted((n,s) for s,n in enumerate(ls) if n); codes={}; code=0; prev=0
    for n,s in pairs:
        code <<= n-prev; codes[s]=(code,n); code+=1; prev=n
    return codes

def tokenize(data):
    buckets={}; out=[]; i=0; N=len(data)
    while i<N:
        best=0; bd=0
        if i+3<=N:
            h=(data[i]*251+data[i+1])*251+data[i+2]
            chain=buckets.get(h,())
            for q in range(len(chain)-1,max(-1,len(chain)-128),-1):
                p=chain[q]
                dist=i-p
                if dist>65535: break
                if data[p]!=data[i] or data[p+1]!=data[i+1] or data[p+2]!=data[i+2]: continue
                lim=min(258,N-i); l=3
                while l<lim and data[p+l]==data[i+l]: l+=1
                if l>best: best=l; bd=dist
                if l==lim: break
        if best>=4:
            # Check a bounded set of candidates at the next byte. Deferring
            # one byte can expose a substantially longer, cheaper-to-code match.
            if i+4<N and best<64:
                h=(data[i+1]*251+data[i+2])*251+data[i+3]
                chain=buckets.get(h,()); nxt=0
                for p in reversed(chain[-96:]):
                    dist=i+1-p
                    if dist>65535: break
                    if p+3>=N or data[p+3]!=data[i+4]: continue
                    l=4; lim=min(258,N-i-1)
                    while l<lim and data[p+l]==data[i+1+l]: l+=1
                    if l>nxt: nxt=l
                    if l==lim: break
                if nxt>best+1: best=0
        if best>=4:
            out.append((256+best-3,bd))
            end=i+best
        else:
            out.append((data[i],0)); end=i+1
        while i<end:
            if i+3<=N:
                h=(data[i]*251+data[i+1])*251+data[i+2]
                a=buckets.get(h)
                if a is None: buckets[h]=[i]
                else: a.append(i)
            i+=1
    return out

def compress(data):
    toks=tokenize(data); lf=[0]*512; df=[0]*16
    for s,d in toks:
        lf[s]+=1
        if s>=256: df[d.bit_length()-1]+=1
    ll=lengths(lf); dl=lengths(df)
    lc=codes_from_lengths(ll); dc=codes_from_lengths(dl); w=BW()
    for s,d in toks:
        c,n=lc[s]; w.put(c,n)
        if s>=256:
            k=d.bit_length()-1; c,n=dc[k]; w.put(c,n); w.put(d-(1<<k),k)
    return b'PYH2'+struct.pack('>Q',len(data))+bytes(ll+dl)+w.finish()

def decompress(blob):
    if len(blob)<540 or blob[:4]!=b'PYH2': raise ValueError('invalid compressed file')
    size=struct.unpack('>Q',blob[4:12])[0]; ll=list(blob[12:524]); dl=list(blob[524:540])
    lc=codes_from_lengths(ll); dc=codes_from_lengths(dl)
    def tree(codes):
        t={}
        for s,(c,n) in codes.items():
            node=t
            for j in range(n-1,-1,-1): node=node.setdefault((c>>j)&1,{})
            node['s']=s
        return t
    lt,dt=tree(lc),tree(dc); r=BR(blob[540:])
    def getsym(t):
        node=t
        while 's' not in node: node=node.get(r.get(1),{})
        return node['s']
    out=bytearray()
    while len(out)<size:
        s=getsym(lt)
        if s<256: out.append(s)
        else:
            length=s-256+3; cat=getsym(dt)
            if not 0<=cat<=15: raise ValueError('corrupt stream')
            dist=(1<<cat)+r.get(cat)
            if dist>len(out) or length>size-len(out): raise ValueError('corrupt stream')
            for _ in range(length): out.append(out[-dist])
    return bytes(out)

def main():
    if len(sys.argv)!=4 or sys.argv[1] not in ('c','d'): raise SystemExit('usage: compress.py c|d IN OUT')
    with open(sys.argv[2],'rb') as f: data=f.read()
    result=compress(data) if sys.argv[1]=='c' else decompress(data)
    with open(sys.argv[3],'wb') as f: f.write(result)
if __name__=='__main__': main()
