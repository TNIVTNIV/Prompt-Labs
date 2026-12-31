"""Fielded lexical index. Only the current corpus is cached, never queries."""
import math
import collections
import re
import threading
import unicodedata
from vocabulary import CONCEPTS
SKIP=frozenset("""above after and at auto be being but by can cant do does for from how in is me my not nothing now of on only
or the there this to under was what when which with а без близ будет будто будут бывает был была быть весь
вместо во вот все всегда всю где граница да дадим даже дай дали двух делать для до должен должна другие
другое другой его если есть еще же за забыл задача здесь из или их кажется как какие каким какой какому
кандидат когда который кстати кто куда ли либо лишь между меня мне могу можно мой на над надо нас начала наш
не него нельзя несколько нет ни никакой них ничего но новая новое новый нужен нужно об обе один одних одного
одной он она они оно опять основание остался от очень первый перед по под подскажи пока показывает после
почему правильно практик при про проверил проверить проверка проверять произойдет происходит раз результат
сам сами самое самой свою сделать себя сейчас скольких слишком снова со стал сторону сюда так там тебе тем
теперь тех того тоже той только тот точно трех ту у уже урок хотел хоть хочу часть чего через что чтобы эта
локальное локальный локальной локальном локальных локальная локальную это этого этому этот эту являлся""".split())
ENDING=re.compile(r"(яетс[ья]|аетс[ья]|ениями|иями|ения|ение|ений|ется|ятся|ого|ями|ыми|ами|ием|ему|ому|его|иях|ить|ать|яет|ешь|ее|ие|ой|ая|ою|ую|ам|ом|ям|ах|ых|ий|ый|ое|ов|ся|ях|ем|ые|ы|а|е|у|о|и|я|ю|ь)$")


GENERAL=frozenset("""бывает быть вариант варианты вдруг взял вижу включает вместе вместо возник впервые времени время все всегда
всех вторую вчера выбери выбирать выбранные выбрать выяснить год данном данны данные данных двух дела делал
деле добавь добавьте другими другой другом другую ее ему есть загрузке заново запуск затем значение значит
изменения изображения имена именно имя иногда использую итогами каждый как какая какой каком какую качестве
ли любое меня меняется месте место моего можно например нас нескольких несколько нет ничего новую новый
нужен нужно нужного нужные нужный нём образом общем общий объясни одинаков одним одного одной одном означает
оказывается определенном оставить остается осталась остался остаться ошибка ошибку ошибок первом первую
первый под подскажи показать показывает получается получил пользователь попали порекомендуй после последняя
поставь правильно при проблема проверка проверь проверяю программ программы происходит процесс процессе
прямо работа работает работать работе работы равно размер разница разных разобраться расскажи режим
результат результате результатов сама своей сделай сделали сделать сегодня скажи сказать словами случае
содержимое состав составь способы стал стало стоит суть существует такой текст текста того только том
убедиться удалить урок файл файла файлы хотя хочу целиком целом часть чего через что чтобы шаг экран
утилита
элемент""".split())
KEYMAP=str.maketrans("qwertyuiop[]asdfghjkl;'zxcvbnm,.","йцукенгшщзхъфывапролджэячсмитьбю")
EXACT=collections.defaultdict(list)
PREFIX=collections.defaultdict(list)
TERMS=set()
for n,entry in enumerate(CONCEPTS.strip().splitlines()):
    for side,words in enumerate(entry.split("|")):
        for form in words.lower().replace("ё","е").split():
            word=form.strip("*")
            if form.endswith("*"):
                PREFIX[word[:3]].append((word,n,side))
            else:
                EXACT[word].append((n,side))
                TERMS.add(word)

def clean(text):
    return " ".join(re.findall(r"[^\W_]+",unicodedata.normalize("NFKC",text).casefold().replace("ё","е").replace("utf-8","utf8")))
def tokens(text):
    return list(dict.fromkeys(w for w in clean(text).split() if len(w)>=2 and w not in SKIP and not w.isdecimal()))
def concepts(w):
    result={n:(.90 if side else 1.) for n,side in EXACT.get(w,())}
    for base,n,side in PREFIX.get(w[:3],()):
        if w.startswith(base):
            result[n]=max(.90 if side else 1.,result.get(n,0))
    return result
def stem(w):
    s=ENDING.sub("",w)
    return s if len(s)>=4 else w
def features(w):
    yield "="+w,1.
    yield "~"+stem(w),.94
    for n,weight in concepts(w).items():
        yield n,weight*.89
def fields(item):
    f=item["fields"]
    return (item["title"].split(" · ")[-1],f.get("Когда",item["body"]),item["group"],f.get("Проверка",""),f.get("Основание",""),f.get("Граница",""),item["topic"])
def deletions(w):
    yield w
    for i in range(len(w)):
        yield w[:i]+w[i+1:]
def nearby(x,y):
    if abs(len(x)-len(y))==1:
        return x in deletions(y) if len(x)<len(y) else y in deletions(x)
    if len(x)!=len(y):return False
    diff=[i for i in range(len(x)) if x[i]!=y[i]]
    if len(diff)==1:return True
    return len(diff)==2 and diff[1]==diff[0]+1 and x[diff[0]:diff[1]+1]==y[diff[0]:diff[1]+1][::-1]

FIELD_WEIGHTS=(1.04,.82,.59,.65,.63,.40,.31)

class Index:
    def __init__(self,rows):
        self.by_term=collections.defaultdict(dict)
        self.words=set(TERMS)
        self.full={}
        self.head={}
        self.size=len(rows)
        for k,r in rows:
            self.head[k]=clean(r[0])
            self.full[k]=tuple(clean(x) for x in r)
            for i,(text,weight) in enumerate(zip(r,FIELD_WEIGHTS)):
                for w in tokens(text):
                    self.words.add(w)
                    for key,a in features(w):
                        table=self.by_term[key]
                        doc=table.setdefault(k,{})
                        doc[i]=max(doc.get(i,0.),weight*a)
        self.roots={w[:5] for w in self.words}
        self.deletes=collections.defaultdict(set)
        for w in self.words:
            if 5<=len(w)<=32:
                for d in deletions(w):self.deletes[d].add(w)
        self.weights={}
        for t,docs in self.by_term.items():
            rarity=math.log((self.size+1)/(len(docs)+.5))/math.log(self.size+1) if self.size else 0
            self.weights[t]=.22+.78*rarity
    def normalize(self,w):
        if w in self.words or "~"+stem(w) in self.by_term:
            return w,1.
        alt=w.translate(KEYMAP)
        if len(alt)>=4 and alt!=w and alt in self.words:
            return alt,.96
        if 5<=len(w)<=32:
            choices={y for d in deletions(w) for y in self.deletes.get(d,()) if nearby(w,y)
                     and ((len(w)>=7 and w[:3]==y[:3]) or sorted(w)==sorted(y))}
            if w[:5] in self.roots and not any(sorted(w)==sorted(t) for t in choices):
                return w,1.
            if len(choices)==1:
                return next(iter(choices)),.92
            if len(choices)>1 and len({stem(t) for t in choices})==1:
                return sorted(choices)[0],.92
        return w,1.
    def correct_layout(self,q):
        # Detect a whole phrase typed in the wrong keyboard layout, but prefer known English.
        if not re.fullmatch(r"[a-zA-Z\[\] ;',.\-]+",q):return q
        def quality(text):
            terms=clean(text).split()
            good=sum(w in self.words or w in SKIP or bool(concepts(w)) or "~"+stem(w) in self.by_term for w in terms)
            return good,good/max(1,len(terms))
        alt=q.lower().translate(KEYMAP)
        count,fraction=quality(alt)
        if count>=1 and fraction>=.70 and fraction>quality(q)[1]+.5:
            return alt
        return q
    def analyze(self,q):
        rows=collections.defaultdict(dict)
        source=tokens(q)
        # Quantifiers and negation are usually stop words. Recover the intent of
        # multiword modifiers only when there is a head noun or a search verb.
        words=clean(q).split()
        if any(w in {"все","весь","всю","всех","целиком","каждый","каждую","каждого","полностью","полный","полное","полная","каждом","all","every"} for w in words):
            if any(w.startswith(("най","нашл","нашел","поиск","обход","перечисл","список","прочит","просмотр","сканир","обош","покрыт","выгруз","собра","собер","find","scan","collect")) for w in words):
                source=list(dict.fromkeys(source+["полнота"]))
        known=0
        meaningful=0
        for w in source:
            x,typo=self.normalize(w)
            generic=x in GENERAL
            if not generic: meaningful+=1
            found=False
            for key,query_weight in features(x):
                if key not in self.by_term: continue
                found=True
                for item,doc in self.by_term[key].items():
                    ordered=sorted(doc.values(),reverse=True)
                    strength=ordered[0]+.16*sum(ordered[1:3])
                    if isinstance(key,int) and query_weight<.89 and max(doc[i]/weight for i,weight in enumerate(FIELD_WEIGHTS) if i in doc)<.86:
                        strength*=.62
                    value=self.weights[key]*strength*query_weight*typo*(.35 if generic else 1.)
                    result=rows[item]
                    if value>result.get(w,(0,))[0]:
                        result[w]=(value,key,0 in doc)
            known+=int(found and not generic)
        result={}
        for item,terms in rows.items():
            # Repeated synonyms count only once.
            weights={}
            headings=set()
            for value,term,heading in terms.values():
                weights[term]=max(weights.get(term,0),value)
                if heading and value>.12:
                    headings.add(term)
            strongest=sorted(weights.values(),reverse=True)
            count=sum(v>=.115 for v in strongest)
            score=sum(v/(1+.24*i) for i,v in enumerate(strongest[:8]))
            score+=(.32 if meaningful<=3 else .14)*min(2,max(0,len(headings)-1))
            # Additional distinct words supporting the same concept provide diminishing corroboration.
            overlap=max(0.,sum(v for v,_,_ in terms.values())-sum(weights.values()))
            score+=min(.64,overlap*.62)+min(.32,.08*max(0,count-2))
            if meaningful<4 or known*2>meaningful:
                count=max(count,sum(v>=.175 for v,_,_ in terms.values()))
            result[item]=(score,count,strongest[0])
        return result,meaningful,known

_lock=threading.Lock()
_current=None
def index(items):
    global _current
    stamp=tuple((k,fields(v)) for k,v in items.items())
    with _lock:
        if _current is None or stamp!=_current[0]:
            _current=(stamp,Index(stamp))
        return _current[1]
