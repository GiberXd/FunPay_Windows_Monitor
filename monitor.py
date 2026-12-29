import json, os, re, threading, time, hashlib, urllib.parse, urllib.request, tkinter as tk
from pathlib import Path
from tkinter import ttk, messagebox

APP_DIR = Path(os.getenv("LOCALAPPDATA", str(Path.home()))) / "FunPayWindowsMonitor"
PROFILE = APP_DIR / "browser_profile"
CONFIG = APP_DIR / "config.json"
URL = "https://funpay.com/chat/"
DEFAULT_CHAT_ID = ""
DEFAULT_QUALITY_THRESHOLD = 4
CONFIG_VERSION = 3
DEFAULT_BLACKLIST = [
    "аккаунт", "акк",
    "с по", "по чит", "с чит", "читами", "читам", "читы", "читов", "читер", "софт",
    "нспо", "нс/по", "нс по",
    "купить у меня", "продаю", "продам", "продаётся", "продается"
]
DEFAULT_WHITELIST = []
DEFAULT_KEYWORDS = """кто
сделает
выполнил
зачистит
пройдёт
пройдет
фармит
зафармит
куплю
зачистку
крутки
нужно
ищу
помогите
помощь
сделать
пройти
пройтись
фарм
фарма
зафармить
купить
покупка
квест
квесты
задание
задания
прохождение
помочь
ищется
требуется
нужен
нужна
нужны
кто-нибудь
возьмётся
возьмется
выполнить
зачист
цена
сколько
сколько стоит
стоимость""".splitlines()
LEGACY_DEFAULT_KEYWORDS = DEFAULT_KEYWORDS[:-5]
PREVIOUS_DEFAULT_KEYWORDS = LEGACY_DEFAULT_KEYWORDS + DEFAULT_KEYWORDS[-4:]

APP_DIR.mkdir(parents=True, exist_ok=True)
def load_cfg():
    defaults = {"token":"", "chat_id":DEFAULT_CHAT_ID, "keywords":DEFAULT_KEYWORDS,
                "blacklist":DEFAULT_BLACKLIST, "whitelist":DEFAULT_WHITELIST,
                "quality_threshold":DEFAULT_QUALITY_THRESHOLD, "config_version":CONFIG_VERSION}
    try:
        cfg = json.loads(CONFIG.read_text(encoding="utf-8"))
        if isinstance(cfg, dict):
            if cfg.get("keywords") in (LEGACY_DEFAULT_KEYWORDS, PREVIOUS_DEFAULT_KEYWORDS):
                cfg["keywords"] = DEFAULT_KEYWORDS
            try: config_version=int(cfg.get("config_version", 0))
            except (TypeError, ValueError): config_version=0
            if config_version < CONFIG_VERSION:
                old_blacklist=cfg.get("blacklist", [])
                if not isinstance(old_blacklist, list): old_blacklist=[]
                cfg["blacklist"]=list(dict.fromkeys([*old_blacklist, *DEFAULT_BLACKLIST]))
                cfg["config_version"]=CONFIG_VERSION
            return {**defaults, **cfg}
    except (OSError, json.JSONDecodeError):
        pass
    return defaults
def save_cfg(c): CONFIG.write_text(json.dumps(c, ensure_ascii=False, indent=2), encoding="utf-8")
def esc(s): return str(s).replace("&","&amp;").replace("<","&lt;").replace(">","&gt;")

def assess_quality(text, hits):
    normalized = " ".join(text.lower().split())
    score = 0
    reasons = []

    if hits:
        score += 2
        reasons.append("есть ключевое слово")
    if re.search(r"\b(?:ищу|ищется|нужен|нужна|нужны|нужно|требуется|куплю|купить|закажу|заказать|помогите|помочь|сделать|сделает|сделаете|выполнить|выполнит|выполните|пройти|пройд[её]т|сможете|можете)\b|\bкто\s+(?:может|сможет|поможет|сделает|выполнит|пройд[её]т)\b", normalized):
        score += 2
        reasons.append("понятно, что ищут исполнителя или услугу")
    if re.search(r"\?|\b(?:сколько|цена|стоимость)\b", normalized):
        score += 1
        reasons.append("есть вопрос или запрос цены")
    if re.search(r"\d|\b(?:сегодня|завтра|срочно|до вечера|на неделе)\b", normalized):
        score += 1
        reasons.append("есть конкретная деталь")
    if 20 <= len(normalized) <= 800:
        score += 1
        reasons.append("достаточно контекста")
    elif len(normalized) < 12:
        score -= 2
        reasons.append("слишком короткое сообщение")

    score = max(0, min(7, score))
    return score, reasons

SOFTWARE_CHEAT_RE = re.compile(
    r"\bнс\s*[/\\-]?\s*по\b|"
    r"\b(?:с|без)\s*[/\\-]?\s*(?:п\.?\s*о\.?|по)\b|"
    r"\bчит(?:ы|а|у|ов|ам|ами|ер(?:ы|а|ов|ский|ские|ство)?|ство)?\b",
    re.IGNORECASE
)

def find_blacklist_hits(text, blacklist):
    lowered = " ".join(text.casefold().split())
    hits = [word for word in blacklist if word in lowered]
    software = SOFTWARE_CHEAT_RE.search(lowered)
    if software:
        hits.append("ПО/НСПО/читы ("+software.group(0)+")")
    return list(dict.fromkeys(hits))

def telegram(token, chat_id, msg):
    data = urllib.parse.urlencode({
        "chat_id":chat_id, "text":msg, "parse_mode":"HTML",
        "reply_markup":json.dumps({"inline_keyboard":[[{"text":"↗ Открыть FunPay","url":URL}]]})
    }).encode()
    req=urllib.request.Request("https://api.telegram.org/bot"+token+"/sendMessage", data=data)
    result=json.loads(urllib.request.urlopen(req,timeout=20).read().decode())
    if not result.get("ok"): raise RuntimeError(result.get("description","Telegram error"))

def make_message(text, hits, quality, whitelist_hits):
    safe=esc(text[:3500])
    for word in sorted(hits,key=len,reverse=True):
        safe=re.sub(re.escape(esc(word)),lambda m:"<b>"+m.group(0)+"</b>",safe,flags=re.I)
    keyword_line = ", ".join(esc(x) for x in hits) if hits else "нет"
    allow_line = "\n🟢 <b>Whitelist:</b> "+", ".join(esc(x) for x in whitelist_hits) if whitelist_hits else ""
    quality_note = " (отправлено по whitelist)" if whitelist_hits else ""
    return ("🔔 <b>FUNPAY — НОВОЕ СОВПАДЕНИЕ</b>\n"
            +"🎯 <b>Ключевые слова:</b> "+keyword_line+allow_line+"\n"
            +"📊 <b>Оценка запроса:</b> "+str(quality)+"/7"+quality_note+"\n"
            +"🕒 <b>Время:</b> "+time.strftime("%d.%m.%Y %H:%M:%S")+"\n\n"
            +"💬 "+safe+"\n\n🟢 <i>FunPay Windows Monitor</i>")

class Worker:
    def __init__(self, log): self.log=log; self.stop_flag=threading.Event(); self.thread=None
    def start(self,cfg):
        if self.thread and self.thread.is_alive(): return
        self.stop_flag.clear()
        self.thread=threading.Thread(target=self.run,args=(cfg,),daemon=True); self.thread.start()
    def stop(self): self.stop_flag.set(); self.log("Остановка запрошена.")
    def run(self,cfg):
        try:
            from playwright.sync_api import sync_playwright
        except Exception:
            self.log("Playwright не установлен. Сначала запустите install.bat."); return
        token=cfg["token"].strip(); chat=cfg["chat_id"].strip()
        kws=[x.strip().lower() for x in cfg.get("keywords", DEFAULT_KEYWORDS) if x.strip()]
        blacklist=[x.strip().lower() for x in cfg.get("blacklist", DEFAULT_BLACKLIST) if x.strip()]
        whitelist=[x.strip().lower() for x in cfg.get("whitelist", DEFAULT_WHITELIST) if x.strip()]
        try: quality_threshold=max(0,min(7,int(cfg.get("quality_threshold", DEFAULT_QUALITY_THRESHOLD))))
        except (TypeError, ValueError): quality_threshold=DEFAULT_QUALITY_THRESHOLD
        if not token: self.log("Добавьте токен Telegram-бота в поле настроек."); return
        if not chat: self.log("Добавьте Chat ID Telegram в настройках."); return
        pw=ctx=page=None
        seen=set(); baseline=False
        try:
            self.log("Запускаю отдельный Chromium…")
            pw=sync_playwright().start()
            ctx=pw.chromium.launch_persistent_context(
                user_data_dir=str(PROFILE), headless=False,
                viewport={"width":1280,"height":850},
                args=["--disable-background-timer-throttling","--disable-renderer-backgrounding",
                      "--disable-backgrounding-occluded-windows"])
            page=ctx.pages[0] if ctx.pages else ctx.new_page()
            page.goto(URL,wait_until="domcontentloaded",timeout=90000)
            self.log("Войдите в FunPay в открывшемся окне; Cloudflare пройдите вручную.")
            self.log("Откройте нужный чат. Старые сообщения не должны вызвать уведомления.")
            while not self.stop_flag.is_set():
                if page.is_closed(): self.log("Окно Chromium закрыто."); break
                rows=page.locator(".chat-msg-item, .chat-message").all()
                current=[]
                for idx,row in enumerate(rows):
                    try:
                        t=row.locator(".chat-msg-text").first
                        txt=t.inner_text(timeout=500).strip() if t.count() else row.inner_text(timeout=500).strip()
                        if not txt: continue
                        ident=row.get_attribute("data-id") or row.get_attribute("id")
                        if not ident: ident=hashlib.sha1((str(idx)+"|"+txt).encode()).hexdigest()
                        current.append((ident,txt))
                    except: pass
                if not baseline:
                    if current:
                        seen.update(x[0] for x in current); baseline=True
                        self.log("Первичная загрузка: "+str(len(current))+" сообщений.")
                else:
                    for ident,txt in current:
                        if ident in seen: continue
                        seen.add(ident)
                        lowered=txt.lower()
                        blocked=find_blacklist_hits(txt,blacklist)
                        if blocked:
                            self.log("Уведомление заблокировано: найдено слово из чёрного списка — "+", ".join(blocked))
                            continue
                        hits=[w for w in kws if w in lowered]
                        whitelist_hits=[w for w in whitelist if w in lowered]
                        if hits or whitelist_hits:
                            quality,reasons=assess_quality(txt,hits)
                            if quality < quality_threshold and not whitelist_hits:
                                self.log("Пропуск: качество "+str(quality)+"/7 ниже порога "+str(quality_threshold)+" ("+"; ".join(reasons)+").")
                                continue
                            try:
                                telegram(token,chat,make_message(txt,hits,quality,whitelist_hits))
                                source="whitelist: "+", ".join(whitelist_hits) if whitelist_hits else "ключевые слова: "+", ".join(hits)
                                self.log("Telegram: "+source+"; качество "+str(quality)+"/7")
                            except Exception as e: self.log("Ошибка Telegram: "+str(e))
                if len(seen)>15000: seen=set(list(seen)[-7000:])
                time.sleep(2)
        except Exception as e: self.log("Ошибка: "+str(e))
        finally:
            try:
                if ctx: ctx.close()
            except: pass
            try:
                if pw: pw.stop()
            except: pass
            self.log("Мониторинг завершён.")

class UI:
    def __init__(self,root):
        self.root=root; root.title("FunPay Windows Monitor"); root.geometry("740x760")
        self.cfg=load_cfg(); self.worker=Worker(self.log)
        f=ttk.Frame(root,padding=14); f.pack(fill="both",expand=True)
        ttk.Label(f,text="FunPay Windows Monitor",font=("Segoe UI",16,"bold")).pack(anchor="w")
        ttk.Label(f,text="Отдельный Chromium. Edge и Яндекс Браузер не используются.",wraplength=690).pack(anchor="w",pady=(3,12))
        ttk.Label(f,text="Токен Telegram-бота (вводить только здесь, локально):").pack(anchor="w")
        self.token=tk.StringVar(value=self.cfg.get("token",""))
        self.token_entry=ttk.Entry(f,textvariable=self.token,show="•")
        self.token_entry.pack(fill="x",pady=(3,8))
        self.token_entry.bind("<Control-KeyPress>",self.token_shortcut)
        self.token_entry.bind("<Shift-Insert>",self.paste_token)
        self.token_entry.bind("<Control-Insert>",self.copy_token)
        ttk.Label(f,text="Chat ID:").pack(anchor="w")
        self.chat=tk.StringVar(value=self.cfg.get("chat_id",DEFAULT_CHAT_ID))
        ttk.Entry(f,textvariable=self.chat).pack(anchor="w",pady=(3,8))
        ttk.Label(f,text="Ключевые слова (каждое с новой строки):").pack(anchor="w")
        self.words=tk.Text(f,height=6); self.words.pack(fill="x",pady=(3,8))
        self.words.insert("1.0","\n".join(self.cfg.get("keywords",DEFAULT_KEYWORDS)))
        ttk.Label(f,text="Whitelist: совпадение пропускает сообщение независимо от оценки (слова или фразы, по одному на строку):",wraplength=690).pack(anchor="w")
        self.whitelist=tk.Text(f,height=4)
        self.whitelist.pack(fill="x",pady=(3,8))
        self.whitelist.insert("1.0","\n".join(self.cfg.get("whitelist",DEFAULT_WHITELIST)))
        ttk.Label(f,text="Blacklist: блокирует всегда. Также блокируются НСПО, формулировки «с/без ПО» и упоминания читов.",wraplength=690).pack(anchor="w")
        self.blacklist=tk.Text(f,height=4)
        self.blacklist.pack(fill="x",pady=(3,8))
        self.blacklist.insert("1.0","\n".join(self.cfg.get("blacklist",DEFAULT_BLACKLIST)))
        q=ttk.Frame(f); q.pack(fill="x",pady=(0,5))
        ttk.Label(q,text="Минимальное качество запроса (0–7):").pack(side="left")
        try: threshold=max(0,min(7,int(self.cfg.get("quality_threshold",DEFAULT_QUALITY_THRESHOLD))))
        except (TypeError, ValueError): threshold=DEFAULT_QUALITY_THRESHOLD
        self.threshold=tk.IntVar(value=threshold)
        ttk.Spinbox(q,from_=0,to=7,textvariable=self.threshold,width=4,state="readonly").pack(side="left",padx=8)
        b=ttk.Frame(f); b.pack(fill="x",pady=5)
        ttk.Button(b,text="Сохранить настройки",command=self.save).pack(side="left")
        ttk.Button(b,text="Запустить мониторинг",command=self.start).pack(side="left",padx=8)
        ttk.Button(b,text="Остановить",command=self.worker.stop).pack(side="left")
        ttk.Label(f,text="Журнал:").pack(anchor="w",pady=(8,3))
        self.out=tk.Text(f,height=9,state="disabled",wrap="word"); self.out.pack(fill="both",expand=True)
        ttk.Label(f,text="Chromium должен оставаться запущенным (можно свернуть). При закрытии окна или выключении ПК мониторинг остановится. Cloudflare проходится вручную.",wraplength=690,foreground="#8a5a00").pack(anchor="w",pady=(8,0))
        root.protocol("WM_DELETE_WINDOW",self.close)
    def token_shortcut(self,event):
        if not (event.state & 0x4): return None
        key=event.keycode
        keysym=event.keysym.lower()
        if key==86 or keysym in ("v","cyrillic_em"): return self.paste_token()
        if key==67 or keysym in ("c","cyrillic_es"): return self.copy_token()
        if key==88 or keysym in ("x","cyrillic_che"): return self.cut_token()
        if key==65 or keysym in ("a","cyrillic_ef"):
            self.token_entry.selection_range(0,tk.END)
            self.token_entry.icursor(tk.END)
            return "break"
        return None
    def paste_token(self,event=None):
        try: value=self.root.clipboard_get()
        except tk.TclError: return "break"
        entry=self.token_entry
        if entry.selection_present(): start,end=entry.index("sel.first"),entry.index("sel.last")
        else: start=end=entry.index("insert")
        entry.delete(start,end); entry.insert(start,value); entry.icursor(start+len(value))
        return "break"
    def copy_token(self,event=None):
        entry=self.token_entry
        if not entry.selection_present(): return "break"
        try:
            value=self.token.get()[entry.index("sel.first"):entry.index("sel.last")]
            self.root.clipboard_clear(); self.root.clipboard_append(value); self.root.update_idletasks()
        except tk.TclError: pass
        return "break"
    def cut_token(self,event=None):
        self.copy_token()
        if self.token_entry.selection_present(): self.token_entry.delete("sel.first","sel.last")
        return "break"
    def log(self,msg):
        def add():
            self.out.configure(state="normal"); self.out.insert("end",time.strftime("[%H:%M:%S] ")+msg+"\n")
            self.out.see("end"); self.out.configure(state="disabled")
        try: self.root.after(0,add)
        except: pass
    def save(self):
        self.cfg={"token":self.token.get().strip(),"chat_id":self.chat.get().strip() or DEFAULT_CHAT_ID,
                  "keywords":[x.strip() for x in self.words.get("1.0","end").splitlines() if x.strip()],
                  "blacklist":[x.strip() for x in self.blacklist.get("1.0","end").splitlines() if x.strip()],
                  "whitelist":[x.strip() for x in self.whitelist.get("1.0","end").splitlines() if x.strip()],
                  "quality_threshold":self.threshold.get(), "config_version":CONFIG_VERSION}
        save_cfg(self.cfg); self.log("Настройки сохранены локально.")
    def start(self):
        self.save()
        if not self.cfg["token"]: messagebox.showwarning("Нужен токен","Введите токен Telegram-бота."); return
        if not self.cfg["chat_id"]: messagebox.showwarning("Нужен Chat ID","Введите Chat ID Telegram."); return
        self.worker.start(self.cfg)
    def close(self):
        self.worker.stop(); self.root.destroy()

if __name__=="__main__":
    root=tk.Tk()
    try: ttk.Style().theme_use("vista")
    except: pass
    UI(root); root.mainloop()
