"""Narrow UTF-8 JUnit reader for user-selected attachments. Never runs test code."""
from hashlib import sha256
from xml.etree import ElementTree as ET
import re
LIMIT=2*1024*1024

def inspect_report(data):
    def require(ok):
        if not ok:raise ValueError("Нужен корректный отчёт JUnit XML в UTF-8 до 2 МБ с выполненными тестами.")
    require(type(data) is bytes and 0<len(data)<=LIMIT)
    try:
        text=data.decode("utf-8-sig")
        require("\0" not in text and "<!" not in text.replace("<![CDATA[","") and text.count("<")<50000)
        root=ET.fromstring(text)
    except (UnicodeError,ET.ParseError,LookupError):
        require(False)
    def suite(e,depth):
        require(depth<=16 and e.tag in ("testsuite","testsuites"))
        counts=[0,0,0,0]
        for el in e:
            if el.tag in ("testsuites","testsuite"):
                counts=[a+b for a,b in zip(counts,suite(el,depth+1))]
            elif el.tag=="testcase":
                require(e.tag=="testsuite" and el.get("name","").strip())
                status=el.get("status","").casefold()
                require(status in ("","run","passed","failed","error","skipped","notrun"))
                require(all(x.tag in ("failure","error","skipped","system-out","system-err","properties") for x in el))
                flags=[x.tag for x in el if x.tag in ("failure","error","skipped")]
                require(len(flags)<=1)
                outcome=flags[0] if flags else "passed"
                if status not in ("","run"):
                    require(outcome=={"failed":"failure","notrun":"skipped"}.get(status,status))
                counts[0]+=1
                if flags:counts[("passed","failure","error","skipped").index(outcome)]+=1
            else:
                require(el.tag in ("properties","system-out","system-err"))
        for key,value in zip(("tests","failures","errors","skipped"),counts):
            if key in e.attrib:
                require(re.fullmatch("[0-9]{1,9}",e.get(key)) and int(e.get(key))==value)
        return counts
    n,fail,errors,skip=suite(root,0)
    require(n>skip)
    return sha256(data).hexdigest(),n,fail+errors,skip
