"""CPU inference for the pinned 3-layer Russian WordPiece encoder, no remote code."""
from pathlib import Path
import math
import unicodedata
import sys
import os
import hashlib
import json
import io

OLD_THREADS=os.environ.get("OPENBLAS_NUM_THREADS")
os.environ["OPENBLAS_NUM_THREADS"]="1"
try:
    import numpy as np
finally:
    if OLD_THREADS is None:
        os.environ.pop("OPENBLAS_NUM_THREADS",None)
    else:
        os.environ["OPENBLAS_NUM_THREADS"]=OLD_THREADS

MODEL="sergeyzh/rubert-tiny-turbo"
REV="93769a3baad2b037e5c2e4312fccf6bcfe082bf1"
WEIGHTS="92ef89061050e29f478b5037430789109fece437a938fe1c4ab686828441d107"
TOKENIZER="139995a730139fb2158226e69c5879159c020a71c33c87d65124914663f618ad"
LIMIT=160

def pack(folder,dest):
    tok=(folder/"tokenizer.json").read_bytes()
    blob=(folder/"model.safetensors").read_bytes()
    if hashlib.sha256(tok).hexdigest()!=TOKENIZER or hashlib.sha256(blob).hexdigest()!=WEIGHTS:
        raise ValueError("Unexpected model data")
    model=json.loads(tok)["model"]
    size=int.from_bytes(blob[:8],"little")
    hdr=json.loads(blob[8:8+size])
    w={}
    for k,data in hdr.items():
        if k=="__metadata__" or k.startswith("pooler."):
            continue
        a,b=data["data_offsets"]
        if data["dtype"]!="F32":
            raise ValueError("Unexpected tensor type")
        v=np.frombuffer(blob,'<f4',count=(b-a)//4,offset=a+8+size).reshape(data["shape"])
        if k=="embeddings.position_embeddings.weight":
            v=v[:LIMIT]
        if k=="embeddings.word_embeddings.weight":
            scale=np.maximum(abs(v).max(axis=1,keepdims=True),1e-8)/127
            w["word_scale"]=scale
            v=np.rint(v/scale).astype("i1")
        w[k]=v
    vocab=[x[0] for x in sorted(model['vocab'].items(),key=lambda x:x[1])]
    w["vocab"]=np.frombuffer("\n".join(vocab).encode(),"u1")
    np.savez(dest,**w)

def words(s):
    buf=[]
    for c in s:
        n=ord(c)
        cat=unicodedata.category(c)
        if c in "\r\t\n " or cat=="Zs":
            if buf:
                yield "".join(buf)
                buf.clear()
        elif c=="\ufffd" or cat[0]=="C":
            continue
        elif cat[0]=="P" or (n<128 and not c.isalnum()) or 0x4e00<=n<=0x9fff:
            if buf:
                yield "".join(buf)
                buf.clear()
            yield c
        else:
            buf.append(c)
    if buf:
        yield "".join(buf)

class Encoder:
    def __init__(self,path):
        if getattr(sys,"frozen",False):
            import base64,model_payload
            data=base64.b64decode(model_payload.BLOB,validate=True)
        else:
            data=path.read_bytes()
        if hashlib.sha256(data).hexdigest()!="d3eb8a6fe4e2134c4ab08cbbb50fd4ff88efc5a30344c3b4b6d5cc75b4ff496f":
            raise ValueError("Model checksum")
        with np.load(io.BytesIO(data),allow_pickle=False) as arrays:
            self.w={k:arrays[k] for k in arrays.files}
        self.vocab={s:i for i,s in enumerate(self.w.pop("vocab").tobytes().decode().split("\n"))}
        if len(self.vocab)!=83828 or self.vocab.get("[CLS]")!=2:
            raise ValueError("Vocabulary")
        for i in range(3):
            s=f"encoder.layer.{i}.attention."
            for key,dim in (("weight",0),("bias",0)):
                self.w[s+"qkv."+key]=np.concatenate([self.w.pop(s+"self."+k+"."+key) for k in ("query","key","value")],axis=dim)

    def tokens(self,text):
        result=[2]
        for word in words(text):
            sub=[]
            start=0
            if len(word)<=100:
                while start<len(word):
                    for j in range(len(word),start,-1):
                        token=self.vocab.get(("##" if start else "")+word[start:j])
                        if token is not None:
                            sub.append(token)
                            start=j
                            break
                    else:
                        sub=[]
                        break
            result.extend(sub or [1])
            if len(result)>=LIMIT-1:
                break
        return result[:LIMIT-1]+[3]

    def encode(self,text):
        w=self.w
        def dense(x,s):
            return x@w[s+".weight"].T+w[s+".bias"]
        def norm(x,s):
            x=x-x.mean(axis=1,keepdims=True)
            return x/np.sqrt((x*x).mean(axis=1,keepdims=True)+1e-12)*w[s+".weight"]+w[s+".bias"]
        ids=self.tokens(text)
        n=len(ids)
        x=w["embeddings.word_embeddings.weight"][ids]*w["word_scale"][ids]
        x=norm(x+w["embeddings.token_type_embeddings.weight"][0]+w["embeddings.position_embeddings.weight"][:n],"embeddings.LayerNorm")
        for i in range(3):
            s=f"encoder.layer.{i}."
            q,k,v=dense(x,s+"attention.qkv").reshape(n,3,12,26).transpose(1,2,0,3)
            z=(q@k.transpose(0,2,1))*np.float32(1/math.sqrt(26))
            z=np.exp(z-z.max(axis=2,keepdims=True))
            z=z/z.sum(axis=2,keepdims=True)
            a=(z@v).transpose(1,0,2).reshape(n,312)
            x=norm(x+dense(a,s+"attention.output.dense"),s+"attention.output.LayerNorm")
            h=dense(x,s+"intermediate.dense")
            h=0.5*h*(1+np.tanh(0.79788456*(h+0.044715*h*h*h)))
            x=norm(x+dense(h,s+"output.dense"),s+"output.LayerNorm")
        return x[0]/max(1e-8,float(np.linalg.norm(x[0])))

if __name__=="__main__":
    pack(Path(sys.argv[1]),Path(sys.argv[2]))
