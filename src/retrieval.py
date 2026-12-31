"""Local retrieval. Application data stays in RAM, the model has no executable deserialization."""
import zipfile
import ranking
from pathlib import Path
import re
import sys
import threading
import hashlib

NAME="rubert-tiny-turbo"
LOCK=threading.Lock()
PACK=Path(__file__).parent/"encoder.npz"
BUILTIN=bool(getattr(sys,"frozen",False))
_model=None
_cache={}
_failure=None
_reference=None
def state():
    if _failure:
        return "lexical"
    return "hybrid" if _model is not None or BUILTIN or PACK.is_file() else "lexical"

def normalize(y,np):
    return y/np.maximum(np.linalg.norm(y,axis=-1,keepdims=True),1e-8)

def views(entry):
    title=entry["title"].split(" · ")[-1]
    fields=entry["fields"]
    condition=fields.get("Когда",entry["body"])
    return [title,condition,entry["group"]+". "+title+". "+condition,entry["group"],fields.get("Проверка",entry["body"])]

def similarities(items,query):
    global _cache,_model,_failure,_reference
    if not items:
        return {},None
    with LOCK:
        try:
            if _model is None:
                if not BUILTIN and not PACK.is_file():
                    return {},"model_missing"
                import embed
                _model=embed.Encoder(PACK)
            import numpy as np
            names=list(items)
            fresh={}
            prior=_cache
            for key,entry in items.items():
                fields=views(entry)
                uid=(key,hashlib.sha256("\0".join(fields).encode()).digest())
                if uid in prior:
                    fresh[uid]=prior[uid]
                else:
                    fresh[uid]=np.stack([_model.encode(text) for text in fields])
            _cache=fresh
            matrix=np.stack(list(fresh.values()))
            mu=matrix.mean(axis=(0,1))
            # A single generic reference shifts unrelated short phrases in the same direction.
            # Blend in a small content-neutral prior until there is enough local text.
            if len(names)<10:
                if _reference is None:
                    fixed=("Проверка работы и решение задачи","Варианты ответа","Прочитать текст сообщения",
                           "План на день","Внешний вид предмета","Объект движется в пространстве",
                           "Группа и название","Время начала встречи","Город и дорога","Изменения в проекте",
                           "Инструменты и оборудование","Числа и данные","Подробное объяснение причины",
                           "Контроль качества","Этапы процесса","Файл документа")
                    _reference=np.mean([_model.encode(s) for s in fixed],axis=0)
                proportion=(len(names)-1)/9
                mu=proportion*mu+(1-proportion)*_reference
            phrase=_model.encode(query)
            # Restore the missing subject of a short verb phrase; do not rewrite identifiers.
            if len(query.split())<=5 and re.match(r"(?i)^[а-яё]{2,}(ит|ет|ют|ят|ут|ат|ется|ится|алась|ился|ает)\s",query):
                phrase=phrase*.4+_model.encode("Объект "+query)*.6
            cosine=normalize(matrix-mu,np)@normalize(phrase-mu,np)
            scores=cosine@np.array([.20,.43,.24,.05,.08],dtype=np.float32)
            if not np.all(np.isfinite(scores)):
                raise ArithmeticError()
            _failure=None
            return dict(zip(names,map(float,scores))),None
        except (ImportError,OSError,ValueError,RuntimeError,KeyError,IndexError,ArithmeticError,MemoryError,EOFError,zipfile.BadZipFile,TypeError):
            _failure="model_error"
            _cache={}
            return {},_failure

def card(k,item,why):
    f=item["fields"]
    return dict(id=k,title=item["title"].split(" · ")[-1],topic=item["topic"],group=item["group"],
                status=item["status"],condition=f.get("Когда",""),action=f.get("Проверка",""),
                limit=f.get("Граница",""),via=why)

def identifiers(text):
    pattern=r"(?:[#№]\s*)?[lл]\s*[-№]?\s*([0-9]{1,10})"
    if re.fullmatch(pattern+r"(?:[\s,;/]+"+pattern+r")*",text,re.I):
        return list(dict.fromkeys("L%03d"%int(n) for n in re.findall(pattern,text,re.I)))
    return []

def evidence(index,q):
    # Correct layout when a whole word maps to a known term, leave all other text for the encoder.
    cleaned=ranking.clean(q)
    phrase=" "+cleaned+" "
    tokens=ranking.tokens(q)
    if not tokens:return {},0,0,set(),set()
    features,n,m=index.analyze(q)
    exact={k for k,h in index.head.items() if cleaned==h}
    literal={k for k,fields in index.full.items() if any(phrase in " "+f+" " for f in fields)}
    return features,n,m,exact,literal

def collect(items,eligible,index,q,mode):
    if mode!="semantic":q=index.correct_layout(q)
    evidence_by_id,n,m,exact,literal=evidence(index,q)
    plain={ranking.stem(t) for t in ranking.tokens(q)} if mode=="lexical" else None
    if not ranking.tokens(q):
        return [],None
    vec,error=({},None)
    if mode!="lexical":
        vec,error=similarities(items,q)
    results=[]
    # Apply the confidence gate to the query, not separately to every candidate.
    # Otherwise a lower ranked but more literal hit can displace the strongest result.
    supported=set()
    for k in eligible:
        lexical,count,best=evidence_by_id.get(k,(0.,0,0.))
        sem=vec.get(k,0.)
        direct=k in exact or k in literal
        word_support=count>=2 or (count==1 and (n<=1 or (m>=2 and 2*m>=n and (lexical>=1.0 or sem>=.25))))
        if n>0 and not m and not direct:
            word_support=False
        if n>=3 and m<n and (lexical<.78 and sem<.115 or sem<=.025 and lexical<1.10) and not error:
            word_support=False
        if mode=="semantic" and not error:
            if sem<.145:
                continue
            score=sem
            why="semantic"
        else:
            if mode=="lexical":
                raw=sum(index.weights.get("~"+w,0)*max(index.by_term.get("~"+w,{}).get(k,{0:0}).values())
                        for w in plain)
                if not (raw or direct):continue
                score=raw
            elif error:
                if not (word_support or direct or (mode=="broad" and lexical)):continue
                score=lexical
            else:
                meaning=sem>=(.295 if len(items)>=10 else .40) and (n<=2 or m>=2)
                if mode=="broad":
                    if not (sem>=.11 or lexical>=.105 or direct):
                        continue
                else:
                    if direct or word_support or meaning:
                        supported.add(k)
                    elif not (sem>=.11 or lexical>=.105):
                        continue
                # One-word terms give noisy sentence embeddings. Reduce their influence.
                score=lexical+(.75 if n<=1 else 2.05)*sem
                if score<.32 and not direct and mode!="broad":
                    continue
            score+=3.0*(k in exact)+.35*(k in literal)
            why="hybrid" if lexical and sem>=.12 else "semantic" if not lexical and not direct else "lexical"
        results.append((score,k,why))
    results.sort(key=lambda t:(-t[0],t[1]))
    if mode=="hybrid" and results:
        # Apply the relative cut only after topic/status filtering.
        peak=results[0][0]
        if not error and not any(k in supported and s>=peak*.55 for s,k,_ in results):
            return [],None
        low=peak*(.75 if peak>=1.65 else .62 if len(ranking.tokens(q))>=2 else .65)
        # On long descriptions two lessons can have complementary high scores.
        # Keep a close alternative backed by two terms and the encoder.
        def corroborated(value,key,via):
            text_score,count,_=evidence_by_id.get(key,(0.,0,0.))
            return (n>=4 and value>=.57*peak and text_score>=.9 and count>=2 and vec.get(key,0.)>=.15)
        results=[v for v in results if v[0]>=low or v[1] in exact or corroborated(*v)]
    return results,error

def search(items,query="",limit=5,topic=None,include_obsolete=False,mode="hybrid"):
    if mode not in ("hybrid","broad","semantic","lexical"):
        raise ValueError("Режим поиска")
    q=query.strip()[:256]
    active={k:v for k,v in items.items() if include_obsolete or v["status"]!="Устарело"}
    eligible={k:v for k,v in active.items() if not topic or v["topic"]==topic}
    def finish(pairs,how,error=None):
        rows=[card(k,eligible[k],via) for k,via in pairs[:limit]]
        result=dict(total=len(pairs),matches=rows,mode=how)
        if error:result["fallback"]=error
        return result
    if not q:
        return finish([(k,"catalog") for k in eligible],"catalog")
    def by_number(ids):
        lookup={name.upper():k for k,v in eligible.items() for name in (k,*v["aliases"])}
        return [(k,"id") for k in dict.fromkeys(lookup[i] for i in ids if i in lookup)]
    ids=identifiers(q)
    if ids:return finish(by_number(ids),"id")
    if not eligible:return finish([],mode)
    index=ranking.index(active)
    parts=[q]
    if mode in ("hybrid","broad"):
        parts=[s.strip() for s in re.split(r"[\n;]+|(?:\s+|,\s*)(?:а также|а ещ[её]|и отдельно|плюс|и (?=провер|сдела|посмотр|помог|добав|убер|исправ|найд|разбер|протест|как |почем|объясн|подскаж))\s+",q,flags=re.I) if s.strip()][:4] or [q]
    ranked=[]
    fallback=None
    for part in parts:
        ids=identifiers(part)
        if ids:
            ranked.append([(1.,k,via) for k,via in by_number(ids)])
            continue
        rows,error=collect(active,eligible,index,part,mode)
        ranked.append(rows)
        if error:fallback=error
    # Reserve one slot per explicit intent before considering lower-ranked alternatives.
    distinct={}
    for pos in range(max(map(len,ranked))):
        for rows in ranked:
            if pos<len(rows):
                _,key,via=rows[pos]
                distinct.setdefault(key,via)
    return finish(list(distinct.items()),"lexical" if fallback else mode,fallback)
