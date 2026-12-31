"""Portable LAB. Python 3.11+ with SQLite serialization, standard library only."""
import argparse
import collections
import contextlib
import datetime as dt
import hashlib
import io
import itertools
import json
import os
from pathlib import Path, PurePosixPath
import re
import secrets
import sqlite3
import sys
import time
import zipfile

FROZEN = bool(getattr(sys,"frozen",False))
BASE_DIR = Path(sys.executable).resolve().parent if FROZEN else Path(__file__).resolve().parent.parent
PORTABLE = True
ROOT = BASE_DIR / "Prompt-Labs.data"
HERE = ROOT / "lab"
EMPTY = "# Общий журнал опыта\n\n## Общий опыт\n\n### Практика\n"

DB = ROOT / "data/lessons.sqlite"
OUT = ROOT / "lab-backups"
LEDGER = ROOT / "data/LESSONS.md"
SCHEMA = """
CREATE TABLE IF NOT EXISTS turns(
 token TEXT PRIMARY KEY, created INTEGER NOT NULL, state TEXT NOT NULL,
 attempts INTEGER DEFAULT 0, images INTEGER DEFAULT 0, reminded INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS evidence(
 episode TEXT NOT NULL, lesson TEXT NOT NULL, revision TEXT NOT NULL,
 outcome TEXT NOT NULL CHECK(outcome IN ('unknown','positive','negative')),
 basis TEXT NOT NULL CHECK(basis IN ('report','test','user','review')),
 seen INTEGER NOT NULL, PRIMARY KEY(episode,lesson,revision,outcome,basis));
CREATE VIEW IF NOT EXISTS outcomes AS
 SELECT episode,lesson,revision,MAX(seen) AS updated,
 CASE WHEN MAX(outcome='positive') AND MAX(outcome='negative') THEN 'conflict'
 WHEN MAX(outcome='positive') THEN 'positive'
 WHEN MAX(outcome='negative') THEN 'negative' ELSE 'unknown' END AS result
 FROM evidence GROUP BY episode,lesson,revision;
CREATE TABLE IF NOT EXISTS reviews(
 name TEXT PRIMARY KEY, completed INTEGER NOT NULL, lessons_hash TEXT NOT NULL, report_hash TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS lease(id INTEGER PRIMARY KEY CHECK(id=1),owner TEXT,expires INTEGER);
PRAGMA user_version=1;
"""
def require(test, reason):
    if not test:
        raise ValueError(reason)

def sha(b):
    return hashlib.sha256(b).hexdigest()

def now():
    return int(time.time())

def stamp():
    return dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%SZ")

def safe(p):
    require(p.is_relative_to(ROOT), "Вне LAB")
    cur = ROOT
    for bit in p.relative_to(ROOT).parts:
        require(bit not in ("..", "."), "Неверный путь")
        cur /= bit
        require(not cur.is_symlink() and not (cur.exists() and
            getattr(cur.stat(follow_symlinks=False), "st_file_attributes", 0) & 1024),
            "Ссылки исключены: "+bit)
    return p

def printj(obj):
    print(json.dumps(obj, ensure_ascii=False, indent=2))

def text(path):
    return safe(path).read_text(encoding="utf-8-sig")

def has_ratings(c):
    return c.execute("SELECT COUNT(*) FROM sqlite_master WHERE type='table' AND name IN ('ratings','decisions')").fetchone()[0]==2

# The hook only uses the event tables. Keep its format at v2.
# Never infer a decision from a digest, a historical label or a client request.
PENDING_SQL="""SELECT episode,lesson,revision,MAX(seen) AS updated,'unknown' AS result
               FROM evidence GROUP BY episode,lesson,revision"""
def totals_sql(c):
    return "outcomes" if has_ratings(c) else "("+PENDING_SQL+")"

def rating_schema(c):
    if has_ratings(c):return
    c.execute("BEGIN IMMEDIATE")
    if not has_ratings(c):
        check_db(c)
        c.execute("""CREATE TABLE ratings(
            episode TEXT NOT NULL,lesson TEXT NOT NULL,revision TEXT NOT NULL,
            assessment TEXT NOT NULL CHECK(assessment IN ('positive','negative')),
            seen INTEGER NOT NULL, PRIMARY KEY(episode,lesson,revision,assessment))""")
        c.execute("""CREATE TABLE decisions(
            episode TEXT NOT NULL,lesson TEXT NOT NULL,revision TEXT NOT NULL,
            outcome TEXT NOT NULL CHECK(outcome IN ('positive','negative')),
            digest TEXT, tests INTEGER NOT NULL, failed INTEGER NOT NULL, skipped INTEGER NOT NULL,
            seen INTEGER NOT NULL, PRIMARY KEY(episode,lesson,revision),
            CHECK((digest IS NULL AND tests=0 AND failed=0 AND skipped=0)
                  OR (digest IS NOT NULL AND length(digest)=64 AND digest NOT GLOB '*[^a-f0-9]*'
                      AND tests>skipped AND failed>=0 AND skipped>=0 AND failed+skipped<=tests)))""")
        c.execute("CREATE UNIQUE INDEX one_attachment ON decisions(digest) WHERE digest IS NOT NULL")
        # Retain exact old evidence and origins for audit. They never gain trusted status.
        c.execute("""INSERT OR IGNORE INTO ratings
            SELECT episode,lesson,revision,outcome,seen FROM evidence
            WHERE outcome IN ('positive','negative')""")
        c.execute("DROP VIEW outcomes")
        c.execute("""CREATE VIEW outcomes AS
            SELECT e.episode,e.lesson,e.revision,COALESCE(d.seen,e.updated) AS updated,
                   COALESCE(d.outcome,'unknown') AS result FROM ("""+PENDING_SQL+""") AS e
            LEFT JOIN decisions AS d USING(episode,lesson,revision)""")
        check_db(c)
    c.commit()

def report_counts(c):
    source="ratings" if has_ratings(c) else "(SELECT DISTINCT episode,lesson,revision,outcome AS assessment FROM evidence WHERE outcome!='unknown')"
    return dict(c.execute("SELECT assessment,count(*) FROM "+source+" GROUP BY assessment"))

def report_conflicts(c):
    source="ratings" if has_ratings(c) else "(SELECT DISTINCT episode,lesson,revision,outcome AS assessment FROM evidence WHERE outcome!='unknown')"
    return c.execute("SELECT COUNT(*) FROM (SELECT episode,lesson,revision FROM "+source+
                     " GROUP BY episode,lesson,revision HAVING count(DISTINCT assessment)>1)").fetchone()[0]

def pending(c):
    return c.execute("SELECT episode,lesson,revision,updated FROM "+totals_sql(c)+
                     " WHERE result='unknown' ORDER BY updated DESC,lesson,episode").fetchall()

def confirm_local(c,key,outcome,*,attachment=None):
    """Desktop only. A local judgement, never a proof of execution or causality."""
    writable()
    episode,lesson,rev=key
    require(outcome in ("positive","negative"),"Укажите оценку.")
    digest,n,failed,skipped=None,0,0,0
    if attachment is not None:
        from junit import inspect_report
        digest,n,failed,skipped=inspect_report(attachment)
        require((failed==0)==(outcome=='positive'),'Оценка не совпадает с результатом приложенного отчёта. Проверьте выбор.')
    c.execute("BEGIN IMMEDIATE")
    writable()
    require(c.execute("SELECT 1 FROM outcomes WHERE episode=? AND lesson=? AND revision=? AND result='unknown'",key).fetchone(),
            "Эта запись уже оценена или изменилась.")
    require(c.execute("SELECT 1 FROM history WHERE lesson=? AND revision=?",(lesson,rev)).fetchone(),
            "Нет сохранённой редакции урока.")
    if digest:
        require(not c.execute("SELECT 1 FROM decisions WHERE digest=?",(digest,)).fetchone(),
                "Этот отчёт уже связан с другой оценкой.")
    c.execute("INSERT INTO decisions VALUES(?,?,?,?,?,?,?,?,?)",(*key,outcome,digest,n,failed,skipped,now()))

def check_db(c):
    ver=c.execute("PRAGMA user_version").fetchone()[0]
    require(ver in (1,2), "Неизвестная версия SQLite LAB")
    require(c.execute("PRAGMA integrity_check").fetchall()==[("ok",)], "Ошибка SQLite")
    tables = {r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type IN ('table','view','trigger')")}
    extra={"history","origins","visuals","seals","jobs","picked"} if ver==2 else set()
    if ver==2 and has_ratings(c):
        extra.update(("ratings","decisions"))
        for table in ("ratings","decisions"):
            require(not c.execute("SELECT episode,lesson,revision FROM "+table+
                " EXCEPT SELECT episode,lesson,revision FROM evidence").fetchone(),"Оценка без применения урока")
    require(tables=={"turns","evidence","outcomes","reviews","lease"}|extra, "Посторонняя таблица или повреждение")
    if ver==2:
        require(not c.execute("SELECT 1 FROM evidence WHERE episode NOT IN (SELECT token FROM turns)").fetchone(),"Эпизод без хода")
        require(not c.execute("SELECT 1 FROM origins WHERE source NOT IN (SELECT token FROM turns)").fetchone(),"Источник без хода")
        columns="episode,lesson,revision,outcome,basis"
        for left,right in (("evidence","origins"),("origins","evidence")):
            require(not c.execute(f"SELECT {columns} FROM {left} EXCEPT SELECT {columns} FROM {right}").fetchone(),"Расхождение происхождения")
        for lesson,revision,raw,entry in c.execute("SELECT * FROM history"):
            row=json.loads(entry)
            require(row["revision"]==revision and row["raw"]==raw and row["title"].split()[0]==lesson,
                    "Расхождение истории урока")
    require(c.execute("SELECT count(*) FROM evidence WHERE length(episode)!=32 OR length(revision)!=64 OR lesson NOT GLOB 'L[0-9][0-9][0-9]*'").fetchone()[0]==0, "Ошибочный формат события")

@contextlib.contextmanager
def connection(init=False, write=False):
    if write or init:
        writable()
    safe(DB)
    if DB.exists():
        require(DB.stat().st_nlink==1, "У базы несколько имён")
    if init:
        require(not DB.exists(), "База уже существует")
    else:
        require(DB.is_file(), "Не найдена база. Проверьте папку данных Prompt Labs.")
    c=sqlite3.connect(DB.as_uri()+"?mode="+("rwc" if init else "rw" if write else "ro"),uri=True,timeout=6)
    try:
        c.execute("PRAGMA trusted_schema=OFF")
        if init:
            c.executescript(SCHEMA)
        with c:
            if init or (write and c.execute("PRAGMA user_version").fetchone()[0]==1):
                upgrade(c)
                c.commit()
            require(c.execute("PRAGMA user_version").fetchone()[0]==2, "Сначала migrate")
            if init or write:
                rating_schema(c)
            yield c
    finally:
        c.close()

import tempfile
import unicodedata

def readonly():
    return (os.environ.get("PROMPT_LAB_READ_ONLY")=="1" or os.path.lexists(ROOT/"READ_ONLY")
            or os.path.lexists(ROOT/"MAINTENANCE"))

def writable():
    require(not readonly(),"LAB только для чтения")

def atomic(path,body,replace=False):
    writable()
    safe(path)
    require(not path.exists() or (replace and path.stat().st_nlink==1),"Файл уже существует")
    with tempfile.NamedTemporaryFile(dir=path.parent,delete=False) as t:
        temp=Path(t.name)
        t.write(body)
        t.flush()
        os.fsync(t.fileno())
    try:
        writable()
        if replace:
            os.replace(temp,path)
        else:
            os.link(temp,path)
    finally:
        temp.unlink(missing_ok=True)

def canonical(o):
    return json.dumps(o,ensure_ascii=False,sort_keys=True,separators=(",",":")).encode()

def canon_string(s):
    return " ".join(unicodedata.normalize("NFC",s).strip().split())

FIELDS=("Когда","Проверка","Основание","Граница")
ID=r"L[0-9]{3,}"
def parse(doc,legacy=False):
    if PORTABLE and doc.replace("\r\n","\n")==EMPTY:
        return {}
    doc=doc.replace("\r\n","\n").lstrip("\ufeff")
    nodes=list(re.finditer(r"^(#+)[ \t]+(.+)$",doc,re.M))
    require(nodes and nodes[0][1]=="#" and nodes[0].start()==0 and nodes[0][2].strip(),"Заголовок журнала")
    topic=group=None
    seen={}
    groups=set()
    topics=set()
    lessons={}
    for i,m in enumerate(nodes[1:],1):
        level=len(m[1])
        title=m[2].strip()
        require(bool(title),"Пустой заголовок")
        if level==2:
            require(title.casefold() not in topics,"Повтор темы")
            topics.add(title.casefold())
            topic=title
            group=None
            continue
        if level==3 and topic:
            pair=(topic.casefold(),title.casefold())
            require(pair not in groups,"Повтор подтемы")
            groups.add(pair)
            group=title
            continue
        match=re.match("("+ID+r")\b",title)
        require(level==4 and topic and group and match,"Неверная иерархия журнала")
        key=match[1]
        block=doc[m.start():nodes[i+1].start() if i+1<len(nodes) else None].strip()
        body=block.partition("\n")[2]
        auto=re.fullmatch(ID+r" · \[AUTO\] · (\S.*)",title)
        aliases=[]
        fields={}
        status="Вручную"
        if auto:
            lines=[l.strip() for l in body.splitlines() if l.strip()]
            require(len(lines)==5,"Ожидались статус и четыре поля "+key)
            head,sep,tail=lines[0].partition(" · Включает ")
            st=re.fullmatch(r"(Проверено|Кандидат|Ориентир|Устарело) · ([0-9]{2}\.[0-9]{2}\.[0-9]{4}) · Источник — (\S.*)",head)
            require(st and not st[3].startswith("·"),"Статус, дата или источник "+key)
            dt.datetime.strptime(st[2],"%d.%m.%Y")
            status=st[1]
            if sep:
                aliases=tail.split(", ")
            for name,line in zip(FIELDS,lines[1:]):
                prefix="- **"+name+".** "
                require(line.startswith(prefix) and line[len(prefix):].strip(),"Проверь поле "+name+" "+key)
                fields[name]=line[len(prefix):].strip()
            semantic=[auto[1],fields["Когда"],fields["Проверка"],fields["Граница"]]
        else:
            require("[AUTO]" not in title and " · Включает " not in body,"Формат AUTO "+key)
            semantic=[title,body]
        ids=[key,*aliases]
        for ident in ids:
            require(re.fullmatch(ID,ident) and ident not in seen,"Коллизия номера "+ident)
            seen[ident]=key
        refs=set(re.findall(r"\bL[0-9]{3,}\b",body))-set(ids)
        raw=sha(block.encode())
        entry=dict(topic=topic,group=group,title=title,revision=raw,aliases=aliases,links=sorted(refs),body=body)
        if not legacy:
            entry.update(raw=raw,manual=not auto,status=status,fields=fields,
                         revision=sha(canonical([canon_string(x) for x in semantic])))
        lessons[key]=entry
    require(lessons and {v["topic"].casefold() for v in lessons.values()}==topics and
            {(v["topic"].casefold(),v["group"].casefold()) for v in lessons.values()}==groups,"Пустой раздел")
    for v in lessons.values():
        require(set(v["links"])<=set(seen),"Ссылка на отсутствующий урок")
        if not legacy:
            v["links"]=sorted({seen[n] for n in v["links"]})
    return lessons

def index():
    return parse(text(LEDGER))

def summary(items,digest):
    return dict(Topics=len({v["topic"] for v in items.values()}),
                Subtopics=len({(v["topic"],v["group"]) for v in items.values()}),
                Records=len(items),Reserved=sum(len(v["aliases"]) for v in items.values()),
                Manual=sum(v["manual"] for v in items.values()),SHA256=digest.upper())

def validate_edit(old,new):
    for k,v in old.items():
        require(k in new and v["manual"]==new[k]["manual"],"Нельзя менять владельца или удалять "+k)
        if v["manual"]:
            require(v==new[k],"Ручная запись защищена "+k)
        require(set(v["aliases"])<=set(new[k]["aliases"]),"Изменена принадлежность номера "+k)
    reserved=max((int(j[1:]) for key,v in old.items() for j in [key,*v["aliases"]]),default=0)
    for k in set(new)-set(old):
        require(not new[k]["manual"] and int(k[1:])>reserved,"Занятый или ручной номер "+k)

def save_bytes(data,base):
    writable()
    require(len(data)<16*1024*1024 and re.fullmatch("[a-f0-9A-F]{64}",base),"Неверный размер или хеш")
    parsed=parse(data.decode("utf-8-sig"))
    screen({"LESSONS.md":data})
    with connection(write=True) as db:
        db.execute("BEGIN IMMEDIATE")
        orig=safe(LEDGER).read_bytes()
        require(sha(orig)==base.lower(),"Журнал изменён. Перечитай журнал")
        old=parse(orig.decode("utf-8-sig"))
        validate_edit(old,parsed)
        if orig!=data:
            remember(db,old)
            remember(db,parsed)
            db.commit()
            db.execute("BEGIN IMMEDIATE")
            require(LEDGER.read_bytes()==orig,"Параллельное изменение")
            atomic(LEDGER,data,replace=True)
            require(LEDGER.read_bytes()==data,"Внешнее изменение при записи")
    return summary(parsed,sha(data))

MIGRATIONS=[
 "CREATE TABLE history(lesson TEXT, revision TEXT, raw TEXT, entry TEXT NOT NULL, PRIMARY KEY(lesson,raw))",
 "CREATE TABLE origins(episode TEXT,lesson TEXT,revision TEXT,source TEXT,outcome TEXT,basis TEXT,proof TEXT,seen INTEGER, PRIMARY KEY(episode,lesson,revision,source,outcome,basis,proof))",
 "CREATE TABLE visuals(token TEXT PRIMARY KEY,state TEXT NOT NULL,expected INTEGER NOT NULL DEFAULT 0,failures INTEGER NOT NULL DEFAULT 0)",
 "CREATE TABLE seals(owner TEXT PRIMARY KEY,bundle TEXT NOT NULL)",
 "CREATE TABLE jobs(owner TEXT PRIMARY KEY,name TEXT UNIQUE,bundle TEXT,report BLOB,archive TEXT,digest TEXT)",
 "CREATE TABLE picked(token TEXT,lesson TEXT,revision TEXT,PRIMARY KEY(token,lesson))"
]

def remember(c,entries):
    for k,v in entries.items():
        c.execute("INSERT OR IGNORE INTO history VALUES(?,?,?,?)",(k,v["revision"],v["raw"],canonical(v).decode()))

def upgrade(c):
    c.execute("BEGIN IMMEDIATE")
    if c.execute("PRAGMA user_version").fetchone()[0]==2:
        return
    check_db(c)
    require(not c.execute("SELECT 1 FROM lease WHERE expires>?",(now(),)).fetchone(),"Подожди завершения ревизии")
    items=index()
    before=list(c.execute("SELECT * FROM evidence"))
    require(not c.execute("SELECT 1 FROM evidence WHERE episode NOT IN (SELECT token FROM turns)").fetchone(),"Сначала проверь неизвестные эпизоды")
    for sql in MIGRATIONS:
        c.execute(sql)
    remember(c,items)
    for episode,key,raw,outcome,basis,seen in before:
        rev=items[key]["revision"] if key in items and raw==items[key]["raw"] else raw
        c.execute("UPDATE evidence SET revision=? WHERE episode=? AND lesson=? AND revision=? AND outcome=? AND basis=?",
                  (rev,episode,key,raw,outcome,basis))
        c.execute("INSERT INTO origins VALUES(?,?,?,?,?,?,?,?)",(episode,key,rev,episode,outcome,basis,"",seen))
    c.execute("PRAGMA user_version=2")
    check_db(c)

def pick(c,token,lesson):
    c.execute("BEGIN IMMEDIATE")
    k,v=resolve(lesson)
    require(c.execute("SELECT 1 FROM turns WHERE token=?",(valid_key(token),)).fetchone(),"Неизвестный ход")
    remember(c,{k:v})
    c.execute("INSERT OR IGNORE INTO picked VALUES(?,?,?)",(token,k,v["revision"]))
    return dict(lesson=k,revision=c.execute("SELECT revision FROM picked WHERE token=? AND lesson=?",(token,k)).fetchone()[0])

def resolve(lesson):
    items=index()
    k=next((key for key,v in items.items() if lesson==key or lesson in v["aliases"]),None)
    require(k,"Неизвестный урок")
    return k,items[k]

def put(c,token,lesson,outcome,basis,episode=None,proof=None,assessment=None):
    writable()
    require(outcome=="unknown" and basis=="report" and proof is None,
            "Агент может оставить только самоотчёт. Используйте outcome=unknown, basis=report, без proof.")
    require(assessment in (None,"positive","negative"),"Недопустимая оценка")
    c.execute("BEGIN IMMEDIATE")
    writable()
    lesson,entry=resolve(lesson)
    row=c.execute("SELECT created,state FROM turns WHERE token=?",(valid_key(token),)).fetchone()
    require(row and row[1]!="interrupted" and 0<=now()-row[0]<=86400,"Нет действующего ключа хода")
    episode=valid_key(episode or token)
    prev=c.execute("SELECT revision FROM evidence WHERE episode=? AND lesson=? UNION SELECT revision FROM picked WHERE token=? AND lesson=?",(episode,lesson,episode,lesson)).fetchall()
    require(len(prev)<=1 and (episode==token or prev),"Нет исходного наблюдения для этой пары")
    require(c.execute("SELECT 1 FROM turns WHERE token=?",(episode,)).fetchone(),"Эпизод не зарегистрирован")
    rev=prev[0][0] if prev else entry["revision"]
    remember(c,{lesson:entry})
    proof=""
    c.execute("INSERT OR IGNORE INTO evidence VALUES(?,?,?,?,?,?)",(episode,lesson,rev,outcome,basis,now()))
    c.execute("INSERT OR IGNORE INTO origins VALUES(?,?,?,?,?,?,?,?)",(episode,lesson,rev,token,outcome,basis,proof,now()))
    if assessment is not None:
        c.execute("INSERT OR IGNORE INTO ratings VALUES(?,?,?,?,?)",(episode,lesson,rev,assessment,now()))
    c.execute("UPDATE turns SET state='reported' WHERE token=? AND state!='interrupted'",(token,))
    return "unknown"

def visual(c,token,state):
    require(state in ("checked","failed","unavailable","exempt"),"Нет такого состояния")
    c.execute("BEGIN IMMEDIATE")
    row=c.execute("SELECT state FROM visuals WHERE token=?",(valid_key(token),)).fetchone()
    require(row and (state!="checked" or row[0] in ("observed","checked")),"Нет состоявшегося просмотра")
    c.execute("UPDATE visuals SET state=? WHERE token=?",(state,token))
    return dict(visual=state)

def archive():
    return 13,[]

def metrics(c,entries):
    refs=collections.Counter(k for x in entries.values() for k in x["links"])
    counts=collections.defaultdict(collections.Counter)
    for k,rev,result,n in c.execute("SELECT lesson,revision,result,count(*) FROM "+totals_sql(c)+" GROUP BY lesson,revision,result"):
        counts[(k,rev)][result]=n
    estimates=collections.defaultdict(dict)
    disagreements=collections.Counter()
    source="ratings" if has_ratings(c) else "(SELECT DISTINCT episode,lesson,revision,outcome AS assessment FROM evidence WHERE outcome!='unknown')"
    for k,r,a,n in c.execute("SELECT lesson,revision,assessment,count(*) FROM "+source+" GROUP BY lesson,revision,assessment"):
        estimates[k,r][a]=n
    for k,r,n in c.execute("SELECT lesson,revision,count(*) FROM (SELECT lesson,revision,episode FROM "+source+" GROUP BY lesson,revision,episode HAVING count(DISTINCT assessment)>1) GROUP BY lesson,revision"):
        disagreements[k,r]=n
    result={}
    for k,row in entries.items():
        stats=counts[k,row["revision"]]
        result[k]=dict(revision=row["revision"],applications=sum(stats.values()),references=refs[k],agent_estimates=estimates[k,row["revision"]],agent_conflicts=disagreements[k,row["revision"]],
                       **{s:stats[s] for s in ("positive","negative","unknown","conflict")})
    return result

def due(c):
    return dict(repair=0,last_utc=None,due=False,fallback=False,busy=False)

def delivery_summary():
    return dict(receipts={},live_remote="disabled",pending=0,restores=0)

def audit(c):
    check_db(c)
    entries=index()
    words={k:set(re.findall("[а-яёa-z]{5,}",v["body"].lower())) for k,v in entries.items()}
    ranked=sorted(((round(len(words[x]&words[y])/max(1,len(words[x]|words[y])),3),x,y)
        for x,y in itertools.combinations(words,2)),reverse=True)
    stats=metrics(c,entries)
    return dict(coverage="unknown",visuals=dict(c.execute("SELECT state,count(*) FROM visuals GROUP BY state")),
        outcome_source="local_user",estimates=report_counts(c),linked=c.execute("SELECT count(*) FROM decisions WHERE digest IS NOT NULL").fetchone()[0] if has_ratings(c) else 0,
        version=archive()[0],lessons=len(entries),topics=len(set(v["topic"] for v in entries.values())),
        groups=len(set((v["topic"],v["group"]) for v in entries.values())),hash=sha(LEDGER.read_bytes()),
        most_overlap_for_review=ranked[:8],turns=dict(c.execute("SELECT state,count(*) FROM turns GROUP BY state")),
        results=dict(c.execute("SELECT result,count(*) FROM "+totals_sql(c)+" GROUP BY result")),
        active_with_data={k:v for k,v in stats.items() if v["applications"] or v["references"]},
        missing_links=sorted({l for v in entries.values() for l in v["links"] if l not in entries}),
        stale_open=c.execute("SELECT count(*) FROM turns WHERE state IN ('open','retry') AND created<?",(now()-86400,)).fetchone()[0],**due(c))

def valid_key(key):
    require(re.fullmatch("[a-f0-9]{32}",key), "Нужен обезличенный ключ")
    return key



def screen(data):
    for name,b in data.items():
        if name.endswith((".md",".ps1",".py",".json",".sha256",".txt",".cmd")):
            s=b.decode("utf-8-sig")
            require(not re.search(r"-----BEGIN (?:OPENSSH |RSA |EC )?PRIVATE KEY-----|\b(?:sk-[a-zA-Z0-9_-]{30,}|ghp_[A-Za-z0-9]{32,}|AIza[A-Za-z0-9_-]{34,})\b|(?i:\b(?:access_token|refresh_token|client_secret|password)\b[\"']?\s*[:=]\s*[\"'][^\"']{8,})",s),
                    "Подозрение на секрет, выгрузка остановлена: "+name)
