"""Local Tk desktop. Data is rendered as text, never as commands."""
import tkinter as tk
import portable
from tkinter import ttk,messagebox
from pathlib import Path
import datetime as dt
import json
import os
import sys
import time

BG="#F2F4F7"
PAPER="#FFFFFF"
INK="#14253B"
SUB="#54667B"
LINE="#DEE5EC"
TEAL="#006B60"
MINT="#B7F5DE"
DARK="#12263A"
BLUE="#2354A2"
GOLD="#935400"
FONT="Segoe UI"
def label(parent,text,size=10,color=INK,bold=False,**kw):
    return tk.Label(parent,text=text,font=(FONT,size,"bold" if bold else "normal"),
            bg=parent["bg"],fg=color,anchor="w",justify="left",bd=0,**kw)
def box(parent,bg=PAPER,**kw):
    return tk.Frame(parent,bg=bg,**kw)
def button(parent,caption,fn,primary=False):
    return tk.Button(parent,text=caption,command=fn,bg=TEAL if primary else "#E1E9F0",
           fg=PAPER if primary else INK,activebackground="#164737" if primary else "#CFDDE9",
           activeforeground=PAPER if primary else INK,bd=0,relief="flat",cursor="hand2",font=(FONT,10,"bold"),padx=15,pady=8)
def local_date(value):
    return dt.datetime.fromisoformat(value).astimezone().strftime("%d.%m.%Y   %H:%M") if value else "Ещё не было"

class Window:
    def __init__(self,root,app):
        self.app,self.lab,self.root=app,app.lab,root
        root.title("Prompt Labs   ·   Лаборатория опыта")
        root.configure(bg=BG)
        root.geometry(f"{min(1120,root.winfo_screenwidth()-24)}x{min(740,root.winfo_screenheight()-90)}")
        root.minsize(940,610)
        self.working=False
        self.mode=tk.StringVar()
        self.query=tk.StringVar()
        self.wide=tk.BooleanVar(value=False)
        self.filter=tk.StringVar(value="Все темы")
        self.page=0
        self.agent=tk.StringVar(value="Codex")
        self.nav=[]
        self.panes=["Обзор","Журнал уроков","Статистика","Резервные копии","Подключение","Справка"]
        side=box(root,DARK,width=212)
        side.pack(side="left",fill="y")
        side.pack_propagate(False)
        mark=tk.Canvas(side,width=166,height=48,bg=DARK,highlightthickness=0)
        mark.pack(anchor="w",padx=24,pady=(28,0))
        for i,col in enumerate((TEAL,"#55C8A8",MINT)):
            y=32-8*i
            mark.create_polygon(0,y,18,y-10,36,y,18,y+10,fill=col,outline=DARK)
        mark.create_text(47,24,anchor="w",fill="white",font=(FONT,14,"bold"),text="Prompt Labs")
        label(side,"PUBLIC     /     15.0.0.1",8,"#9DB4C9",True).pack(anchor="w",padx=23,pady=(5,18))
        for i,name in enumerate(self.panes):
            b=tk.Button(side,text=name,anchor="w",font=(FONT,11),bd=0,relief="flat",activebackground="#26455C",
                activeforeground="white",cursor="hand2",padx=15,pady=9,command=lambda i=i:self.show(i))
            b.pack(fill="x",padx=10,pady=2)
            self.nav.append(b)
        link=tk.Button(side,text="Открыть папку    ↗",command=self.folder,bg=DARK,fg=MINT,activebackground=DARK,
            activeforeground="white",font=(FONT,10,"bold"),anchor="w",bd=0,cursor="hand2")
        link.pack(side="bottom",fill="x",padx=22,pady=24)
        self.lock=button(side,"",self.toggle)
        self.lock.pack(side="bottom",fill="x",padx=16,pady=8)
        label(side,"РЕЖИМ ЗАПИСИ",8,"#AAC3D7",True).pack(side="bottom",anchor="w",padx=20)
        main=box(root,BG)
        main.pack(fill="both",expand=True,padx=30,pady=26)
        head=box(main,BG)
        head.pack(fill="x",pady=(0,22))
        self.title=label(head,"",21,INK,True)
        self.title.pack(side="left")
        self.refresh_btn=button(head,"Обновить",self.refresh)
        self.refresh_btn.pack(side="right")
        self.badge=label(head,"",10,TEAL,True)
        self.badge.pack(side="right",padx=16)
        self.note=label(main,"",9,SUB,wraplength=730)
        self.note.pack(side="bottom",fill="x",pady=(12,0))
        self.content=box(main,BG)
        self.content.pack(fill="both",expand=True)
        self.query.trace_add("write",self.reload_list)
        root.bind("<Control-f>",self.focus_query)
        root.bind("<F5>",lambda _:self.refresh())
        root.report_callback_exception=lambda t,v,tb:messagebox.showerror("Prompt Labs",str(v),parent=root)
        linked=any((self.lab.ROOT/f).is_file() for f in ("claude-owned.json","codex-owned.json"))
        if (self.lab.ROOT/"claude-owned.json").is_file() and not (self.lab.ROOT/"codex-owned.json").is_file():self.agent.set("Claude Code")
        self.show(0 if linked else 4)
        root.after(10000,self.timer)

    def timer(self):
        try:
            data=self.app.tick()
            if not self.working and data!=self.state and self.page!=1:
                self.refresh()
        except Exception as exc:
            self.note.configure(text="Обслуживание приостановлено. "+str(exc),fg=GOLD)
        finally:
            self.root.after(300000,self.timer)

    def folder(self):
        if os.name=="nt":
            os.startfile(str(self.lab.ROOT))
        else:
            messagebox.showinfo("Каталог LAB",str(self.lab.ROOT))

    def toggle(self):
        marker=self.lab.ROOT/"READ_ONLY"
        if os.environ.get("PROMPT_LAB_READ_ONLY")=="1" or (self.lab.ROOT/"MAINTENANCE").exists():
            return
        if self.lab.readonly():
            if not messagebox.askyesno("Режим LAB","Возобновить запись LAB и учёт событий во всех подключённых проектах?"):
                return
            self.lab.safe(marker)
            if marker.read_bytes()!=b"Prompt Labs read only\n":
                raise ValueError("Внешняя блокировка. Сними её в исходном профиле.")
            marker.unlink()
        else:
            self.lab.atomic(marker,b"Prompt Labs read only\n")
        self.refresh()

    def focus_query(self,event):
        if self.working:return
        self.show(1)
        self.entry.focus_set()
        self.entry.select_range(0,"end")

    def refresh(self):
        self.show(self.page)

    def show(self,n):
        if self.working:return
        st=self.app.status()
        self.state=st
        self.page=n
        for child in self.content.winfo_children():
            child.destroy()
        self.title.configure(text=self.panes[n])
        for i,b in enumerate(self.nav):
            b.configure(bg="#25475A" if i==n else DARK,fg=MINT if i==n else "#E3EDF4")
        self.lock.configure(disabledforeground=SUB,text="Разрешить запись" if st["read_only"] else "Только чтение",
                            state="disabled" if os.environ.get("PROMPT_LAB_READ_ONLY")=="1" else "normal")
        self.badge.configure(text="Только чтение" if st["read_only"] else "Запись разрешена",fg=GOLD if st["read_only"] else TEAL)
        self.note.configure(text="Обновлено в "+time.strftime("%H:%M:%S")+"     ·     Локальные данные     ·     Без фонового чтения чатов",fg=SUB)
        [self.home,self.lessons,self.checks,self.backups,self.settings,self.help][n]()

    def tiles(self,items):
        grid=box(self.content,BG)
        grid.pack(fill="x",pady=(0,18))
        for i,(name,count,color) in enumerate(items):
            grid.columnconfigure(i,weight=1,uniform="counts")
            card=box(grid)
            card.grid(row=0,column=i,sticky="nsew",padx=(0 if i==0 else 6,0 if i==len(items)-1 else 6))
            label(card,name,10,SUB).pack(anchor="w",padx=18,pady=(12,1))
            label(card,str(count),23,color,True).pack(anchor="w",padx=18,pady=(0,12))

    def panel(self,title):
        card=box(self.content)
        card.pack(fill="x",pady=(0,14))
        label(card,title,13,INK,True).pack(anchor="w",padx=20,pady=(13,9))
        return card

    def row(self,parent,key,value,color=INK):
        line=box(parent)
        line.pack(fill="x",padx=20,pady=(0,10))
        label(line,key,10,SUB).pack(side="left")
        label(line,str(value),10,color,True).pack(side="right")

    def home(self):
        st=self.state
        self.tiles([("Уроков",st["lessons"],TEAL),("Тем",st["topics"],INK),("Подтем",st["groups"],INK),("Конфликтов",st["conflicts"],GOLD if st["conflicts"] else INK)])
        panel=self.panel("С чего начать")
        label(panel,"Откройте «Подключение», выберите помощника и следуйте подсказкам. Если уже подключили его, откройте новый чат и проверьте связь.",11,INK,wraplength=620).pack(anchor="w",padx=20,pady=(0,12))
        label(panel,"Сначала журнал пуст. После исправления ошибки помощник может сохранить короткий урок. В следующем чате он сможет найти эту подсказку. Сохраняются только записи, которые он действительно добавил.",10,SUB,wraplength=620).pack(anchor="w",padx=20,pady=(0,16))
        bar=box(self.content,BG)
        bar.pack(fill="x")
        button(bar,"Подключение",lambda:self.show(4),True).pack(side="left")
        button(bar,"Посмотреть уроки",lambda:self.show(1)).pack(side="left",padx=9)
        button(bar,"Как это работает",lambda:self.show(5)).pack(side="left")

    def help(self):
        def uninstall_app():
            import uninstall
            uninstall.launch(Path(sys.executable))
            self.root.destroy()
        bar=box(self.content,BG)
        bar.pack(fill="x",pady=(0,12))
        button(bar,"Удалить Prompt Labs",uninstall_app).pack(side="right")
        label(bar,"Управление программой",11,INK,True).pack(side="left")
        t=self.text_area()
        for title,body in [
            ("Первые шаги","Откройте «Подключение», выберите Codex или Claude Code и нажмите «Подключить». Проверьте изменения. Перезапустите помощника и одобрите проверенные команды Prompt Labs в настройках хуков. Откройте новый чат. Кнопка «Скопировать вопрос» поможет проверить связь. Для работы окно приложения можно закрыть."),
            ("Как появляются уроки","Подключённый агент может записать обезличенный вывод после исправления ошибки. Пример просьбы в чате — «Проверь, что исправление работает. Если урок пригодится снова, сохрани его в Prompt Labs». Первый урок появляется только после удачной записи. Кнопка «Только чтение» приостанавливает запись для подключённых агентов."),
            ("Кто может подтвердить результат","Урок учитывается автоматически, даже если его никто не оценил. Мнение агента остаётся самоотчётом. Вы можете оценить применение в разделе «Статистика». Старые результаты агента тоже считаются самоотчётами. Один эпизод учитывается один раз."),
            ("Отчёты тестов","По желанию приложите JUnit XML до 2 МБ в UTF-8. Программа проверит структуру и подсчитает результаты. Сохраняются только числа и SHA-256. Программа не запускает код из отчёта. Вы сами решаете, относится ли файл к выбранной задаче и доверяете ли его источнику."),
            ("Что видит помощник","Уроки общие для подключённых агентов и проектов на этом компьютере. Хуки обрабатывают событие локально и передают короткую инструкцию. Программа не ведёт архив чатов. Агент получает найденные уроки и может отправлять их своему провайдеру. Не включайте в уроки секреты, личные данные или материалы закрытых проектов."),
            ("Что делать, если нет связи","Убедитесь, что выбрали правильного помощника и он полностью перезапущен. В «Подключении» проверьте связь и разрешения самого клиента. Поддержка событий зависит от версии клиента. Для Claude Code требуется prompt_id. Если клиент не передаёт событие, запись по этому запросу недоступна."),
            ("Как отключить и удалить","Для одного помощника выберите «Подключение» → «Отключить». Чтобы удалить программу, закройте помощников и нажмите «Удалить Prompt Labs» вверху или найдите Prompt Labs Public в установленных приложениях Windows. Перед удалением можно выбрать, оставить ли уроки и резервные копии. Вручную добавленные подключения MCP уберите в своём клиенте."),
            ("Где установлено",str(self.lab.BASE_DIR))]:
            t.insert("end",title+"\n","key")
            t.insert("end",body+"\n\n")
        t.insert("end","Компоненты и лицензии\n","title")
        notices=Path(__file__).with_name("NOTICES.txt")
        if notices.exists():t.insert("end",notices.read_text(encoding="utf-8"),"meta")
        t.configure(state="disabled")

    def lessons(self):
        self.ledger_stamp=None
        bar=box(self.content)
        bar.pack(fill="x",pady=(0,12))
        cb=self.topic_box=ttk.Combobox(bar,state="readonly",textvariable=self.filter,width=25,font=(FONT,10))
        cb.pack(side="right",padx=15,pady=12)
        cb.bind("<<ComboboxSelected>>",self.reload_list)
        tk.Checkbutton(bar,text="Шире",variable=self.wide,command=self.reload_list,
                       font=(FONT,10),bg=PAPER,fg=INK,activebackground=PAPER,selectcolor=PAPER,
                       cursor="hand2").pack(side="right",padx=(10,0))
        label(bar,"Поиск",10,SUB).pack(side="left",padx=14)
        self.entry=tk.Entry(bar,textvariable=self.query,font=(FONT,12),bg="#F4F7FA",fg=INK,relief="flat",highlightthickness=1,highlightbackground=LINE)
        self.entry.pack(side="left",fill="x",expand=True,ipady=4)
        self.entry.bind("<Escape>",lambda event:self.query.set(""))
        self.entry.bind("<Up>",lambda event:self.move(-1))
        self.entry.bind("<Down>",lambda event:self.move(1))
        left=box(self.content)
        left.pack(side="left",fill="y",padx=(0,12))
        self.total=label(left,"",9,SUB,True)
        self.total.pack(fill="x",padx=12,pady=12)
        scroll=ttk.Scrollbar(left)
        scroll.pack(side="right",fill="y")
        self.list=tk.Text(left,font=(FONT,10),width=36,height=6,wrap="word",relief="flat",borderwidth=0,
                 highlightthickness=0,padx=6,pady=4,fg=INK,bg=PAPER,cursor="hand2",yscrollcommand=scroll.set)
        self.list.pack(fill="both",expand=True,padx=(8,0),pady=(0,10))
        scroll.config(command=self.list.yview)
        self.list.tag_configure("pick",background="#D2F2EA",foreground=TEAL)
        self.list.tag_configure("row",spacing1=6,spacing2=2,spacing3=6,lmargin2=40,rmargin=4)
        self.list.bind("<Button-1>",self.select_row)
        self.list.bind("<Up>",lambda _:self.move(-1))
        self.list.bind("<Down>",lambda _:self.move(1))
        self.reader=self.text_area()
        self.reload_list()

    def text_area(self):
        parent=box(self.content)
        parent.pack(fill="both",expand=True)
        scroll=ttk.Scrollbar(parent)
        scroll.pack(side="right",fill="y")
        t=tk.Text(parent,wrap="word",font=(FONT,11),fg=INK,bg=PAPER,padx=20,pady=16,borderwidth=0,
                  highlightthickness=0,spacing2=3,spacing3=5,yscrollcommand=scroll.set,width=24,height=6)
        t.pack(fill="both",expand=True)
        scroll.configure(command=t.yview)
        t.tag_configure("title",font=(FONT,14,"bold"),spacing1=7,spacing3=10)
        t.tag_configure("key",foreground=TEAL,font=(FONT,10,"bold"),spacing1=10)
        t.tag_configure("meta",foreground=SUB,font=(FONT,10))
        return t

    def reload_list(self,*_):
        if self.page!=1:
            return
        st=self.lab.safe(self.lab.LEDGER).stat()
        stamp=(st.st_ino,st.st_size,st.st_mtime_ns)
        if stamp!=self.ledger_stamp:
            self.items=self.lab.index()
            topics=["Все темы"]+sorted({v["topic"] for v in self.items.values()})
            self.topic_box.configure(values=topics)
            if self.filter.get() not in topics:
                self.filter.set("Все темы")
            self.ledger_stamp=stamp
        query=self.query.get().strip()
        topic=self.filter.get()
        result=self.app.search(self.items,query,len(self.items),None if topic=="Все темы" else topic,True,"broad" if self.wide.get() else "hybrid")
        self.results=result["matches"]
        self.list.configure(state="normal")
        self.list.delete("1.0","end")
        for r in self.results:
            self.list.insert("end",r["id"]+"   "+r["title"]+"\n","row")
        self.list.configure(state="disabled")
        label_mode={"broad":"Расширенный поиск","hybrid":"Смысл + слова","lexical":"По словам","id":"По номеру"}.get(result["mode"],"Все уроки")
        if result.get("fallback"):
            label_mode="Только слова · модель недоступна"
        self.total.configure(text=label_mode+"   ·   "+str(len(self.results)))
        self.selected=0
        self.list.yview_moveto(0)
        self.detail()

    def select_row(self,event):
        self.list.focus_set()
        self.selected=max(0,min(len(self.results)-1,int(self.list.index("@%d,%d"%(event.x,event.y)).split(".")[0])-1))
        self.detail()
        return "break"

    def move(self,delta):
        self.selected=max(0,min(len(self.results)-1,self.selected+delta))
        self.list.see(f"{self.selected+1}.0")
        self.detail()
        return "break"

    def detail(self,*_):
        t=self.reader
        t.configure(state="normal")
        t.delete("1.0","end")
        t.yview_moveto(0)
        self.list.tag_remove("pick","1.0","end")
        if self.results:
            self.list.tag_add("pick",f"{self.selected+1}.0",f"{self.selected+2}.0")
            row=self.results[self.selected]
            item=self.items[row["id"]]
            t.insert("end",row["id"]+"    /    "+row["status"]+"\n","key")
            t.insert("end",row["title"]+"\n","title")
            t.insert("end",row["topic"]+"   /   "+row["group"]+"\n","meta")
            for key,body in item["fields"].items():
                t.insert("end",key+"\n","key")
                t.insert("end",body+"\n")
            if item["manual"]:
                t.insert("end",item["body"])
            if item["aliases"]:
                t.insert("end","Ранее   "+", ".join(item["aliases"])+"\n","meta")
        elif not self.items:
            t.insert("end","Журнал пока пуст","title")
            t.insert("end","\nПодключите помощника. Здесь появятся уроки, которые он сохранит после исправлений.","meta")
        else:
            t.insert("end","Совпадений нет","title")
            tip="Попробуйте другую формулировку или выберите все темы."
            if not self.wide.get():
                tip="Включите «Шире» для поиска по менее точным совпадениям. "+tip
            t.insert("end","\n"+tip,"meta")
        t.configure(state="disabled")

    def checks(self):
        with self.lab.connection() as c:
            audit=self.lab.audit(c)
            selected=c.execute("SELECT COUNT(*) FROM picked").fetchone()[0]
        results=audit["results"]
        self.tiles([("Помогло",results.get("positive",0),TEAL),("Не помогло",results.get("negative",0),GOLD),
                    ("Без оценки",results.get("unknown",0),INK),("Отчётов JUnit",audit["linked"],INK)])
        bar=box(self.content,BG)
        bar.pack(fill="x",pady=(0,12))
        btn=button(bar,"Оценить применение",self.review,True)
        btn.pack(side="right")
        if not results.get("unknown") or self.lab.readonly():btn.configure(state="disabled")
        label(bar,"Сверху — ваши оценки. Участие необязательно.",10,INK,wraplength=430).pack(side="left")
        panel=self.panel("Отдельно  ·  мнение агента")
        self.row(panel,"Агент считает, что урок помог",audit["estimates"].get("positive",0))
        self.row(panel,"Агент считает, что урок не помог",audit["estimates"].get("negative",0))
        self.row(panel,"Противоречивых оценок агента",self.state["conflicts"])
        self.row(panel,"Выборов до действия",selected)
        t=self.text_area()
        for name,value in (("Ходов с пропуском",audit["turns"].get("missing",0)),("Без оценки просмотра",audit["turns"].get("unassessed",0)),("Открыто более суток",audit["stale_open"])):
            t.insert("end",name+"     "+str(value)+"\n")
        t.insert("end","Визуальная проверка\n","title")
        for k,name in [("attempted","Попытка"),("observed","Вызов без оценки"),("checked","Осмотр отмечен"),("failed","Ошибка"),("exempt","Неприменимо"),("unavailable","Недоступно")]:
            t.insert("end",name+"     "+str(audit["visuals"].get(k,0))+"\n")
        t.configure(state="disabled")

    def review(self):
        from tkinter import filedialog
        import profiles
        import junit
        self.lab.writable()
        with self.lab.connection() as c:
            cases=self.lab.pending(c)
            history={(k,r):json.loads(data) for k,r,data in c.execute("SELECT lesson,revision,entry FROM history")}
        if not cases:return self.refresh()
        dlg=tk.Toplevel(self.root,bg=BG)
        dlg.title("Prompt Labs   ·   Ваша оценка")
        dlg.geometry("760x555")
        dlg.transient(self.root)
        dlg.grab_set()
        label(dlg,"Помог ли урок в этой задаче?",16,INK,True).pack(anchor="w",padx=22,pady=(18,8))
        label(dlg,"Выберите применение по времени и названию. Если не уверены, оставьте без оценки.",10,SUB,wraplength=690).pack(anchor="w",padx=22)
        options=[]
        for i,(episode,k,revision,seen) in enumerate(cases,1):
            title=history.get((k,revision),{}).get("title",k).split(" · ")[-1]
            options.append(f"{i}.  {dt.datetime.fromtimestamp(seen):%d.%m.%Y %H:%M:%S}  /  {k}   {title}")
        picker=ttk.Combobox(dlg,state="readonly",values=options,width=70)
        picker.pack(fill="x",padx=22,pady=12)
        picker.current(0)
        bar=box(dlg,BG)
        bar.pack(side="bottom",fill="x",padx=22,pady=18)
        attach=box(dlg)
        attach.pack(fill="x",padx=22,side="bottom")
        desc=label(attach,"",10,SUB,wraplength=660)
        desc.pack(anchor="w",padx=15,pady=(12,6))
        attachbar=box(attach)
        attachbar.pack(fill="x",padx=15,pady=(4,13))
        content=tk.Text(dlg,wrap="word",bg=PAPER,fg=INK,relief="flat",font=(FONT,10),padx=15,pady=9,height=7)
        content.pack(fill="both",expand=True,padx=22,pady=(0,10))
        data=None
        def reset(*_):
            nonlocal data
            data=None
            desc.configure(text="Можно добавить отчёт тестов JUnit XML. Проверяйте, кто его создал и к какой задаче он относится. Сохраним только числа и хеш.",fg=SUB)
            pos=picker.current()
            if pos<0:return
            _,k,rev,_=cases[pos]
            item=history.get((k,rev),{})
            content.configure(state="normal")
            content.delete("1.0","end")
            content.insert("end",item.get("title",k)+"\n\n"+item.get("fields",{}).get("Когда","")+"\n"+item.get("fields",{}).get("Проверка",""))
            content.configure(state="disabled")
        def load():
            nonlocal data
            path=filedialog.askopenfilename(parent=dlg,title="Выберите отчёт тестов",filetypes=[("JUnit XML","*.xml")])
            if not path:return
            reset()
            try:
                file=Path(path)
                profiles.validate(file)
                if file.suffix.lower()!=".xml":raise ValueError("Нужен файл .xml")
                with file.open("rb") as stream:body=stream.read(junit.LIMIT+1)
                _,n,failed,skip=junit.inspect_report(body)
                data=body
                desc.configure(text=f"Выполнено {n-skip}. Ошибок {failed}. Пропущено {skip}. Файл не доказывает запуск тестов. Подтвердите результат, если проверили источник и задачу.",fg=GOLD if failed else TEAL)
            except (ValueError,OSError) as exc:
                messagebox.showerror("Отчёт не принят",str(exc) if type(exc)==ValueError else "Не удалось прочитать файл.",parent=dlg)
        def save(value):
            pos=picker.current()
            if pos<0:
                return messagebox.showwarning("Выберите применение","Укажите нужную строку в списке.",parent=dlg)
            key=cases[pos][:3]
            summary="Урок помог" if value=="positive" else "Урок не помог"
            question=summary+". Сохранить вашу оценку для "+key[1]+"?"
            if data is not None:question+="\n\nПодтвердите, что вы проверили источник отчёта и его связь с этим применением."
            if not messagebox.askokcancel("Сохранить оценку",question,parent=dlg,default="cancel"):return
            try:
                with self.lab.connection(write=True) as c:
                    self.lab.confirm_local(c,key,value,attachment=data)
            except Exception as e:
                return messagebox.showerror("Не удалось сохранить",str(e) if type(e)==ValueError else "Проверьте доступ к базе.",parent=dlg)
            dlg.destroy()
            self.refresh()
        picker.bind("<<ComboboxSelected>>",reset)
        reset()
        button(attachbar,"Добавить отчёт",load).pack(side="left")
        button(attachbar,"Убрать отчёт",reset).pack(side="left",padx=8)
        button(bar,"Помогло",lambda:save("positive"),True).pack(side="left")
        button(bar,"Не помогло",lambda:save("negative")).pack(side="left",padx=8)
        button(bar,"Оставить без оценки",dlg.destroy).pack(side="right")

    def backups(self):
        bar=box(self.content,BG)
        bar.pack(fill="x",pady=(0,16))
        for title,fn in [("Создать ZIP",self.backup)]:
            b=button(bar,title,fn,True)
            b.pack(side="left",padx=(0,10))
            if self.state["read_only"]:
                b.configure(state="disabled",bg="#E0E7ED",disabledforeground="#536475")
        button(bar,"Проверить последний ZIP",self.verify).pack(side="left")
        t=self.text_area()
        t.insert("end","Локальные снимки\n","title")
        t.insert("end","Копии лежат в папке lab-backups внутри папки данных. В них есть ваши уроки. Другим людям отправляйте только исходный EXE. Для ручного восстановления остановите клиентов, сохраните старую папку данных и восстановите из своего проверенного ZIP файл PROMPT-LAB.md и папку data. Не заменяйте файлы подключения.\n\n","meta")
        self.archives=sorted(self.lab.safe(self.lab.OUT).glob("Local-*.zip"),reverse=True)
        for f in self.archives:t.insert("end",f.name+"\n","key")
        if not self.archives:
            t.insert("end","Копий в этой папке пока нет.")
        t.configure(state="disabled")

    def backup(self):
        r=portable.packet()
        self.refresh()
        messagebox.showinfo("ZIP сохранён и проверен",Path(r["file"]).name+"\n\nSHA-256\n"+r["sha256"])

    def verify(self):
        if not self.archives:
            return messagebox.showinfo("Проверка","Нет локальных копий")
        r=portable.verify(self.archives[0])
        return messagebox.showinfo("Проверка выполнена",r["sha256"])

    def settings(self):
        import wizard
        wizard.draw(self)

def start(app):
    root=tk.Tk()
    window=Window(root,app)
    root.mainloop()
