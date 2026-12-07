from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from queue import Empty, Queue
import tkinter as tk
from tkinter import filedialog, ttk

from decryptor import NCMDecryptor


PAPER = "#F5F4EF"
INK = "#1F312C"
MUTED = "#51665E"
GREEN = "#C6F574"
WHITE = "#FFFFFF"
FONT = "Microsoft YaHei UI"


def label(parent, text, size=10, color=INK, bold=False, **options):
    return tk.Label(parent, text=text, font=(FONT, size, "bold" if bold else "normal"),
                    fg=color, bg=parent["bg"], anchor="w", **options)


def button(parent, text, command, bg=WHITE, fg=INK):
    return tk.Button(parent, text=text, command=command, bg=bg, fg=fg,
                     activebackground="#DCE8CE", activeforeground=INK, relief="flat",
                     bd=0, cursor="hand2", padx=14, pady=7, font=(FONT, 10, "bold"))


class DecryptorUI:
    def __init__(self):
        self.root = tk.Tk()
        self.root.title("声匣 · NCM 音乐解码")
        self.root.geometry("920x620")
        self.root.minsize(760, 540)
        self.root.configure(bg=PAPER)
        self.files = {}
        self.results = {}
        self.events = Queue()
        self.pool = None
        self.output = None
        self.total = self.done = self.failed = self.warned = 0
        self.decoder = NCMDecryptor()
        self.setup_ui()
        self.sync_controls()
        self.root.protocol("WM_DELETE_WINDOW", self.close)

    def setup_ui(self):
        side = tk.Frame(self.root, bg=INK, width=202)
        side.pack(side="left", fill="y")
        side.pack_propagate(False)
        label(side, "声匣", 26, GREEN, True).pack(anchor="w", padx=24, pady=(30, 0))
        label(side, "网易云 NCM 音乐解码", 11, WHITE, wraplength=164,
              justify="left").pack(anchor="w", padx=(26, 6))
        record = tk.Canvas(side, width=200, height=170, bg=INK, highlightthickness=0)
        for radius in range(77, 26, -5):
            record.create_oval(102-radius, 85-radius, 102+radius, 85+radius, outline="#527267")
        record.create_oval(76, 59, 128, 111, fill=GREEN, outline="")
        record.create_oval(98, 81, 106, 89, fill=INK, outline="")

        settings = tk.Frame(side, bg=INK)
        settings.pack(side="bottom", fill="x", padx=22, pady=26)
        record.pack(pady=22)
        label(settings, "输出位置", 11, GREEN, True).pack(fill="x")
        self.destination = label(settings, "原文件旁的 decrypted 文件夹", 10, WHITE,
                                 wraplength=156, justify="left", height=3)
        self.destination.pack(fill="x", pady=10)
        self.choose = button(settings, "更改目录", self.choose_output, "#375249", WHITE)
        self.choose.pack(anchor="w")
        self.online_lyrics = tk.BooleanVar(master=self.root, value=True)
        self.lyric_option = tk.Checkbutton(settings, text="联网写入歌词和翻译",
                                          variable=self.online_lyrics, bg=INK, fg=WHITE,
                                          selectcolor=INK, activebackground=INK,
                                          activeforeground=GREEN, anchor="w", font=(FONT, 9))
        self.lyric_option.pack(anchor="w", pady=(10, 0))

        main = tk.Frame(self.root, bg=PAPER)
        main.pack(fill="both", expand=True, padx=26, pady=26)
        main.columnconfigure(0, weight=1)
        main.rowconfigure(2, weight=1)
        header = tk.Frame(main, bg=PAPER)
        header.grid(row=0, column=0, sticky="ew")
        label(header, "解码队列", 24, bold=True).pack(side="left")
        self.add = button(header, "＋ 添加文件", self.select_files, INK, WHITE)
        self.add.pack(side="right")
        self.count = label(main, "", color=MUTED)
        self.count.grid(row=1, column=0, sticky="ew", pady=(4, 16))

        style = ttk.Style(self.root)
        style.theme_use("clam")
        style.configure("Queue.Treeview", background=WHITE, fieldbackground=WHITE,
                        foreground=INK, rowheight=38, borderwidth=0, font=(FONT, 10))
        style.configure("Queue.Treeview.Heading", background="#E2E8DD", foreground=MUTED,
                        relief="flat", padding=7, font=(FONT, 9, "bold"))
        style.map("Queue.Treeview", background=[("selected", "#D8EAD3")],
                  foreground=[("selected", INK)])
        style.configure("Export.Horizontal.TProgressbar", background="#659C42",
                        troughcolor="#DDE3D9", borderwidth=0, thickness=5)
        card = tk.Frame(main, bg=WHITE)
        card.grid(row=2, column=0, sticky="nsew")
        self.tree = ttk.Treeview(card, columns=("name", "state"), show="headings",
                                 selectmode="browse", style="Queue.Treeview")
        for key, title, width in (("name", "源文件", 260), ("state", "状态", 98)):
            self.tree.heading(key, text=title, anchor="w")
            self.tree.column(key, width=width, minwidth=70, stretch=key == "name")
        scrollbar = ttk.Scrollbar(card, command=self.tree.yview)
        self.tree.configure(yscrollcommand=scrollbar.set)
        scrollbar.pack(side="right", fill="y")
        self.tree.pack(fill="both", expand=True)
        self.tree.tag_configure("failed", foreground="#A13725")
        self.tree.tag_configure("warning", foreground="#875810")
        self.tree.bind("<<TreeviewSelect>>", self.show_detail)
        self.empty = label(card, "队列为空\n点击「添加文件」选择 NCM 歌曲", 12, MUTED,
                           justify="center")
        self.detail_text = tk.StringVar(master=self.root)
        self.detail = tk.Entry(main, textvariable=self.detail_text, state="readonly",
                               readonlybackground=PAPER, fg=MUTED, font=(FONT, 9),
                               relief="flat", bd=0, highlightthickness=0)
        self.detail.grid(row=3, column=0, sticky="ew", pady=(8, 0))
        self.progress = ttk.Progressbar(main, style="Export.Horizontal.TProgressbar")
        self.progress.grid(row=4, column=0, sticky="ew", pady=(12, 8))
        actions = tk.Frame(main, bg=PAPER)
        actions.grid(row=5, column=0, sticky="ew")
        self.status = label(actions, "准备就绪", 10, MUTED)
        self.start = button(actions, "开始解码", self.start_decryption, GREEN)
        self.start.pack(side="right")
        self.clear = button(actions, "清空", self.clear_list, PAPER)
        self.clear.pack(side="right", padx=4)
        self.status.pack(side="left")

    def sync_controls(self):
        idle = self.pool is None
        self.count.configure(text=f"{len(self.files)} 首歌曲")
        for item in (self.add, self.choose, self.lyric_option):
            item.configure(state="normal" if idle else "disabled")
        self.clear.configure(state="normal" if idle and self.files else "disabled")
        pending = self.files.keys() - self.results.keys()
        self.start.configure(state="normal" if idle and pending else "disabled")
        if self.files:
            self.empty.place_forget()
        else:
            self.empty.place(relx=0.5, rely=0.5, anchor="center")

    def choose_output(self):
        folder = filedialog.askdirectory(parent=self.root, title="选择输出文件夹")
        if folder:
            self.output = Path(folder)
            self.destination.configure(text=str(self.output))

    def select_files(self):
        paths = filedialog.askopenfilenames(parent=self.root, title="添加 NCM 歌曲",
                                            filetypes=[("网易云音乐", "*.ncm")])
        self.add_paths(paths)

    def add_paths(self, paths):
        known = set(self.files.values())
        for value in paths:
            path = Path(value).resolve()
            if path.suffix.lower() == ".ncm" and path not in known:
                row = self.tree.insert("", "end", values=(path.name, "待解码"))
                self.files[row] = path
                known.add(path)
        self.sync_controls()

    def clear_list(self):
        self.tree.delete(*self.files)
        self.files.clear()
        self.results.clear()
        self.detail_text.set("")
        self.status.configure(text="准备就绪")
        self.progress.configure(value=0)
        self.sync_controls()

    def start_decryption(self):
        pending = [row for row in self.files if row not in self.results]
        if self.pool or not pending:
            return
        self.total = len(pending)
        self.done = self.failed = self.warned = 0
        self.pool = ThreadPoolExecutor(max_workers=2)
        self.sync_controls()
        self.progress.configure(value=0, maximum=self.total)
        self.status.configure(text=f"解码中  0 / {self.total}")
        for row in pending:
            path = self.files[row]
            self.pool.submit(self.convert, row, path, self.output or path.parent / "decrypted",
                             self.online_lyrics.get())
        self.root.after(40, self.poll)

    def convert(self, row, path, folder, online_lyrics):
        self.events.put((row, "正在解码", ""))
        ok, result = self.decoder.decrypt_ncm_file(path, folder, online_lyrics=online_lyrics)
        if ok:
            warnings = result["warnings"]
            self.events.put((row, "有提示" if warnings else "已完成",
                             " · ".join(filter(None, [result["output_dir"], result["lyric_status"], *warnings]))))
        else:
            self.events.put((row, "失败", result))

    def poll(self):
        while True:
            try:
                row, state, detail = self.events.get_nowait()
            except Empty:
                break
            tag = {"失败": "failed", "有提示": "warning"}.get(state, "")
            self.tree.item(row, values=(self.files[row].name, state), tags=(tag,))
            if detail:
                self.done += 1
                self.failed += state == "失败"
                self.warned += state == "有提示"
                self.results[row] = detail
                self.show_detail()
        self.progress.configure(value=self.done)
        self.status.configure(text=f"解码中  {self.done} / {self.total}")
        if self.done < self.total:
            self.root.after(40, self.poll)
            return
        self.pool.shutdown(wait=False)
        self.pool = None
        self.status.configure(text=f"完成 {self.done-self.failed} 首 · 失败 {self.failed} 首"
                                   + (f" · 提示 {self.warned} 首" if self.warned else ""))
        self.sync_controls()

    def show_detail(self, event=None):
        selected = self.tree.selection()
        self.detail_text.set(self.results.get(selected[0], str(self.files.get(selected[0], "")))
                             if selected else "")
        self.detail.xview_moveto(0)

    def close(self):
        if self.pool:
            self.pool.shutdown(wait=False, cancel_futures=True)
        self.root.destroy()

    def run(self):
        self.root.mainloop()
