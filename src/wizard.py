"""Public edition: event context instead of edits to the user's instruction files."""
import json
from pathlib import Path
import queue
import threading
import tkinter as tk
from tkinter import messagebox
import profiles as pf
import portable
from desktop import box,button,label,PAPER,BG,TEAL,SUB,INK,GOLD,FONT,MINT

OTHER="Другой MCP"
ASK="Вызови lab_status через prompt_lab. Скажи, сколько уроков в базе и доступна ли запись. Ничего не добавляй."

def draw(w):
    exe=w.lab.BASE_DIR/"Prompt-Labs.exe"
    agent=w.agent.get()
    top=box(w.content,BG)
    top.pack(fill="x",pady=(0,12))
    def choose(key):
        w.agent.set(key)
        w.show(4)
    for k in (pf.CODEX,pf.CLAUDE,OTHER):
        button(top,k,lambda k=k:choose(k),k==agent).pack(side="left",padx=(0,7))
    controls=box(w.content,BG)
    controls.pack(side="bottom",fill="x",pady=(11,0))
    def copy(value):
        w.root.clipboard_clear()
        w.root.clipboard_append(value)
        w.note.configure(text="Скопировано. Вставьте в нужное окно с помощью Ctrl + V.",fg=TEAL)
    if agent==OTHER:
        snippet=json.dumps({"mcpServers":{pf.NAME:pf.new_mcp(exe,pf.CLAUDE,True)}},indent=2,ensure_ascii=False)
        t=w.text_area()
        t.insert("end","Другой клиент с поддержкой MCP\n","title")
        t.insert("end","Этот вариант даёт доступ только к чтению. Добавьте сервер в существующий раздел mcpServers вашего клиента. Сохраните остальные записи.\n\n")
        t.insert("end",snippet+"\n","meta")
        t.configure(state="disabled")
        button(controls,"Скопировать настройку",lambda:copy(snippet),True).pack(side="left")
        return
    try:
        plan=pf.plan(agent,exe)
        connected=not plan.changes
        if connected:plan=pf.plan(agent,exe,True)
    except Exception as err:
        block=w.text_area()
        block.insert("end","Настройки не изменены\n","title")
        block.insert("end",str(err) if type(err) is ValueError else "Не удалось безопасно прочитать настройки. Проверьте формат и права доступа.")
        block.insert("end","\n\nЕсли уже есть другая версия Prompt Labs, сначала отключите её в том приложении. После проверки нажмите «Обновить».\n")
        for path in pf.locations()[agent]:
            block.insert("end","\n"+str(path),"meta")
        block.configure(state="disabled")
        return
    panel=box(w.content)
    panel.pack(fill="x",pady=(0,12))
    def line(title,body):
        row=box(panel)
        row.pack(fill="x",padx=20,pady=(0,11))
        label(row,title,10,TEAL,True,width=17).pack(side="left",anchor="n")
        label(row,body,10,INK,wraplength=max(420,min(680,w.root.winfo_width()-475))).pack(side="left")
    if connected:
        label(panel,"Настройки сохранены",15,TEAL,True).pack(anchor="w",padx=20,pady=(15,12))
        line("1   Перезапуск","Полностью закройте "+agent+" и откройте снова.")
        line("2   Разрешение","В настройках Codex откройте Hooks. Проверьте пять команд Prompt Labs и подтвердите их." if agent==pf.CODEX else "Проверьте разрешения Claude Code на MCP и хуки. Без prompt_id доступно только чтение.")
        line("3   Новый чат","Скопируйте вопрос кнопкой внизу и отправьте его помощнику. В новой базе ноль уроков — это нормально.")
    else:
        label(panel,"Подключить "+agent+" для всех проектов?",15,INK,True).pack(anchor="w",padx=20,pady=(15,12))
        line("Что изменится","Помощник сможет сохранять уроки и находить их в других чатах. Для этого подключим поиск и пять хуков.")
        line("Ваши правила","Файлы AGENTS.md и CLAUDE.md останутся без изменений.")
        line("Где хранятся","База находится на этом ПК. Подключённый помощник получает найденные уроки и может передавать их своей модели.")
    t=w.text_area()
    if connected:
        t.insert("end","Вопрос для проверки\n","key")
        t.insert("end",ASK+"\n\n")
        t.insert("end","Проверка здесь запускает только локальные компоненты. Ответ в новом чате подтвердит связь с клиентом. Окно Prompt Labs можно закрыть.\n","meta")
    else:
        t.insert("end","Перед подключением\n","key")
        t.insert("end","Сохраните работу и закройте "+agent+". После подключения откройте его заново. Приложение не сохраняет текст чатов. Не добавляйте секреты в уроки.\n\n")
        t.insert("end","Изменятся только эти файлы профиля\n","key")
        for path in pf.locations()[agent]:
            shown=("%USERPROFILE%\\"+str(path.relative_to(Path.home()))) if path.is_relative_to(Path.home()) else str(path)
            t.insert("end",shown+"\n","meta")
        t.insert("end","\nТехнические детали\n","key")
        t.insert("end","MCP  ·  "+str(exe)+" mcp --events\nСобытия  ·  "+", ".join(pf.EVENTS)+"\n"+pf.hook_command(exe,agent),"meta")
    t.configure(state="disabled")
    def work(apply):
        if apply:
            msg=("Удалить только подключение Prompt Labs? Уроки и все остальные настройки сохранятся." if connected else
                 "Добавить Prompt Labs в "+agent+"? Разрешения на хуки нужно будет подтвердить в самом клиенте. Инструкции не изменятся.")
            if not messagebox.askokcancel("Отключение" if connected else "Подключение",msg,parent=w.root,default="cancel"):return
        for widget in (*controls.winfo_children(),*top.winfo_children(),*w.nav,w.lock,w.refresh_btn):
            widget.configure(state="disabled")
        w.working=True
        w.root.protocol("WM_DELETE_WINDOW",lambda:None)
        w.note.configure(text="Проверяем файлы и связь. Дождитесь завершения…",fg=TEAL)
        result=queue.SimpleQueue()
        def run():
            try:
                if apply:
                    w.lab.writable()
                    plan.prepare()
                if not (apply and connected):
                    portable.probe(exe)
                    if agent==pf.CODEX:portable.probe_hook(exe)
                if apply:
                    w.lab.writable()
                    plan.apply()
                result.put(True)
            except Exception as exc:
                result.put(str(exc) if type(exc) in (ValueError,RuntimeError) else "Проверьте доступ к файлам, закройте клиент и повторите попытку.")
        def finish():
            if result.empty():
                w.root.after(100,finish)
                return
            w.working=False
            w.root.protocol("WM_DELETE_WINDOW",w.root.destroy)
            for widget in (*w.nav,w.lock,w.refresh_btn):widget.configure(state="normal")
            done=result.get()
            w.refresh()
            if done is not True:
                messagebox.showerror("Не удалось завершить",done,parent=w.root)
            elif not apply:
                w.note.configure(text="Локальная проверка прошла. Проверьте подключение в новом чате.",fg=TEAL)
            else:
                w.note.configure(text=("Подключение удалено. После перезапуска клиента изменения вступят в силу." if connected else "Перезапустите "+agent+" и выполните три шага выше."),fg=TEAL)
        threading.Thread(target=run,daemon=True).start()
        finish()
    action=button(controls,"Отключить" if connected else "Подключить "+agent,lambda:work(True),not connected)
    action.pack(side="right" if connected else "left")
    if connected:
        button(controls,"Скопировать вопрос",lambda:copy(ASK),True).pack(side="left")
        button(controls,"Проверить связь",lambda:work(False)).pack(side="left",padx=9)
    else:
        button(controls,"Позже",lambda:w.show(0)).pack(side="left",padx=10)
    if w.lab.readonly():
        action.configure(state="disabled")
        w.note.configure(text="Для изменения настроек сначала разрешите запись.",fg=GOLD)
    elif not connected:
        w.note.configure(text="Шаг 2 из 2     ·     Выберите своего помощника. Отключить его можно здесь же.",fg=SUB)
