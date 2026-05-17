import re
import sys
import threading
import queue
import os
import json
import atexit
import winpty
import tkinter as tk
from tkinter import scrolledtext
from deep_translator import GoogleTranslator

# exe化時は sys.executable のディレクトリ、スクリプト実行時は __file__ のディレクトリ
APP_DIR      = os.path.dirname(sys.executable if getattr(sys, 'frozen', False) else os.path.abspath(__file__))
BASE_DIR     = APP_DIR
CONFIG_PATH  = os.path.join(BASE_DIR, 'config.json')
CACHE_PATH   = os.path.join(BASE_DIR, 'translation_cache.json')
CACHE_SAVE_INTERVAL = 5

WARSIM_EXE     = "Warsim.exe"
WARSIM_DEFAULT = r"C:\Program Files (x86)\Steam\steamapps\common\Warsim The Realm of Aslona\Warsim.exe"

DEFAULT_CONFIG = {
    "warsim_path": "",  # 空 = 自動検出
    "target_language": "ja",
    "font_family": "BIZ UDGothic",
    "font_size": 10,
    "debug_log": False,
    "passthrough": False,
    "alpha_ratio_threshold": 0.4,
    "alpha_run_threshold": 4,
}

def resolve_warsim_path(configured: str) -> str:
    """warsim_pathを解決する。優先順位: 設定値 > 同ディレクトリ > 埋め込みデフォルト"""
    if configured:
        return configured
    local = os.path.join(APP_DIR, WARSIM_EXE)
    if os.path.exists(local):
        return local
    return WARSIM_DEFAULT

LOG_PATH = os.path.join(BASE_DIR, 'debug.log')

def load_config() -> dict:
    if os.path.exists(CONFIG_PATH):
        with open(CONFIG_PATH, 'r', encoding='utf-8') as f:
            return {**DEFAULT_CONFIG, **json.load(f)}
    with open(CONFIG_PATH, 'w', encoding='utf-8') as f:
        json.dump(DEFAULT_CONFIG, f, ensure_ascii=False, indent=2)
    return dict(DEFAULT_CONFIG)

def load_cache() -> dict:
    if os.path.exists(CACHE_PATH):
        with open(CACHE_PATH, 'r', encoding='utf-8') as f:
            return json.load(f)
    return {}

def save_cache(cache: dict):
    with open(CACHE_PATH, 'w', encoding='utf-8') as f:
        json.dump(cache, f, ensure_ascii=False, indent=2)

ANSI_ESCAPE   = re.compile(r'\x1B(?:[@-Z\\-_]|\[[0-?]*[ -/]*[@-~])')
LEADING_ANSI    = re.compile(r'^((?:\x1B(?:[@-Z\\-_]|\[[0-?]*[ -/]*[@-~]))+)')
SCREEN_CLEAR_RE = re.compile(r'\x1B\[2J')
ANSI_RESET_RE   = re.compile(r'\x1B\[0?m')
ANSI_REMNANT_RE  = re.compile(r'\[[\x3C-\x3F][\x20-\x3F]*[\x40-\x7E]')
PRESS_ANY_KEY_RE = re.compile(r'press\s+any\s+key', re.IGNORECASE)
TERMINAL_QUERY_RE = re.compile(r'\x1B\[[0-?]*[ -/]*[cn]')
INCOMPLETE_CSI_RE = re.compile(r'\x1B(?:\[[0-?]*[ -/]*)?$')

ANSI_FG = {
    30: '#808080', 31: '#cc0000', 32: '#4e9a06', 33: '#c4a000',
    34: '#3465a4', 35: '#75507b', 36: '#06989a', 37: '#d3d7cf',
    90: '#555753', 91: '#ef2929', 92: '#8ae234', 93: '#fce94f',
    94: '#729fcf', 95: '#ad7fa8', 96: '#34e2e2', 97: '#ffffff',
}

def ansi_to_hex(seq: str):
    m = re.search(r'\x1B\[([0-9;]*)m', seq)
    if not m:
        return None
    codes = [int(x) for x in m.group(1).split(';') if x]
    i = 0
    while i < len(codes):
        c = codes[i]
        if c == 38 and i + 1 < len(codes):
            if codes[i+1] == 2 and i + 4 < len(codes):
                r, g, b = codes[i+2], codes[i+3], codes[i+4]
                return f'#{r:02x}{g:02x}{b:02x}'
            if codes[i+1] == 5 and i + 2 < len(codes):
                n = codes[i+2]
                base = 30 if n < 8 else (82 if n < 16 else None)
                return ANSI_FG.get(n + base) if base else None
        elif c in ANSI_FG:
            return ANSI_FG[c]
        i += 1
    return None

class WarsimTranslator:
    def __init__(self):
        config = load_config()

        self.root = tk.Tk()
        self.root.title("Warsim Translator")
        self.root.geometry("700x500")
        self.root.configure(bg="#1e1e1e")

        self.warsim_path = resolve_warsim_path(config.get("warsim_path", ""))
        self.warsim_dir  = os.path.dirname(self.warsim_path)
        self.font_family = config["font_family"]
        self.font_size             = config["font_size"]
        self.passthrough           = config.get("passthrough", False)
        self.alpha_ratio_threshold = config.get("alpha_ratio_threshold", 0.4)
        self.alpha_run_threshold   = config.get("alpha_run_threshold", 4)
        self._log_file   = open(LOG_PATH, 'w', encoding='utf-8') if config["debug_log"] else None
        if self._log_file:
            atexit.register(self._log_file.close)

        self.translator = GoogleTranslator(source='en', target=config["target_language"])
        self.cache = load_cache()
        self._new_translations = 0
        self.raw_q     = queue.Queue()  # ゲームスレッド → 翻訳スレッド
        self.display_q = queue.Queue()  # 翻訳スレッド → UIスレッド
        self.buffer = ""
        self.passthrough_buffer = ""
        self.current_color = ""  # 行をまたいで継続中の色
        self._press_key_shown = ""  # 表示済みの press-any-key テキスト（重複防止）
        self.proc = None
        self._color_tags = {}
        atexit.register(lambda: save_cache(self.cache))

        self._build_ui()
        threading.Thread(target=self._run_game,         daemon=True).start()
        threading.Thread(target=self._translate_worker, daemon=True).start()
        self._process_queue()

    def _filter_terminal_queries_for_passthrough(self, chunk: str) -> str:
        data = self.passthrough_buffer + chunk
        self.passthrough_buffer = ""

        incomplete = INCOMPLETE_CSI_RE.search(data)
        if incomplete:
            self.passthrough_buffer = incomplete.group(0)
            data = data[:incomplete.start()]

        return TERMINAL_QUERY_RE.sub('', data)

    def _build_ui(self):
        top = tk.Frame(self.root, bg="#1e1e1e")
        top.pack(fill=tk.X, padx=8, pady=4)

        tk.Label(top, text="Warsim Translator",
                 bg="#1e1e1e", fg="#ffffff",
                 font=("Segoe UI", 12, "bold")).pack(side=tk.LEFT)

        self.status = tk.Label(top, text="● Starting",
                               bg="#1e1e1e", fg="#f0a500",
                               font=("Segoe UI", 9))
        self.status.pack(side=tk.RIGHT)

        self.text = scrolledtext.ScrolledText(
            self.root, wrap=tk.WORD,
            bg="#252526", fg="#d4d4d4",
            font=(self.font_family, self.font_size),
            relief=tk.FLAT, padx=6, pady=6
        )
        self.text.pack(fill=tk.BOTH, expand=True, padx=8, pady=(0, 4))

        btn_row = tk.Frame(self.root, bg="#1e1e1e")
        btn_row.pack(fill=tk.X, padx=8, pady=(0, 4))

        tk.Button(btn_row, text="Clear",
                  bg="#3c3c3c", fg="white",
                  relief=tk.FLAT,
                  command=lambda: self.text.delete("1.0", tk.END)
                  ).pack(side=tk.LEFT)

        input_row = tk.Frame(self.root, bg="#1e1e1e")
        input_row.pack(fill=tk.X, padx=8, pady=(0, 6))

        self.input_entry = tk.Entry(
            input_row,
            bg="#3c3c3c", fg="#ffffff",
            font=(self.font_family, self.font_size),
            relief=tk.FLAT,
            insertbackground="#ffffff",
        )
        self.input_entry.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(0, 4))
        self.input_entry.bind("<Return>", self._send_input)
        self.input_entry.focus_set()

        tk.Button(input_row, text="Send",
                  bg="#0e639c", fg="white",
                  relief=tk.FLAT,
                  command=self._send_input,
                  ).pack(side=tk.RIGHT)

    def _run_game(self):
        try:
            self.proc = winpty.PtyProcess.spawn(
                [self.warsim_path],
                cwd=self.warsim_dir
            )
            self.display_q.put(("status", "● Running", "#4ec9b0"))

            while self.proc.isalive():
                try:
                    chunk = self.proc.read(4096)
                except EOFError:
                    break

                # ─ ゲーム画面をターミナルにそのまま転送（色・制御文字含む）
                if self.passthrough:
                    sys.stdout.write(self._filter_terminal_queries_for_passthrough(chunk))
                    sys.stdout.flush()

                if self._log_file:
                    self._log_file.write(f'=== CHUNK ({len(chunk)} bytes) ===\n')
                    self._log_file.write(repr(chunk) + '\n')
                    self._log_file.flush()

                # ─ 画面クリア検出: ウィジェットとバッファをリセット
                if SCREEN_CLEAR_RE.search(chunk):
                    self.raw_q.put(("clear",))
                    self.buffer = ""
                    self.current_color = ""
                    self._press_key_shown = ""

                # ─ 翻訳用：生バッファで改行単位に分割し行頭ANSIを抽出
                self.buffer += chunk
                while '\n' in self.buffer:
                    raw_line, self.buffer = self.buffer.split('\n', 1)
                    raw_line = raw_line.rstrip('\r')
                    leading_m = LEADING_ANSI.match(raw_line)
                    if leading_m:
                        self.current_color = leading_m.group(1)
                    leading = self.current_color
                    if ANSI_RESET_RE.search(raw_line):
                        self.current_color = ""
                    clean = ANSI_ESCAPE.sub('', raw_line)
                    clean = ANSI_REMNANT_RE.sub('', clean).strip()
                    if self._log_file:
                        self._log_file.write(f'  raw : {repr(raw_line)}\n')
                        self._log_file.write(f'  clean: {repr(clean)}\n')
                        self._log_file.flush()
                    if clean:
                        self.raw_q.put(("text", clean, leading))

                # ─ バッファに "press any key" があれば表示（改行なしプロンプト対応）
                buf_clean = ANSI_ESCAPE.sub('', self.buffer)
                buf_clean = ANSI_REMNANT_RE.sub('', buf_clean).strip()
                if PRESS_ANY_KEY_RE.search(buf_clean) and buf_clean != self._press_key_shown:
                    self._press_key_shown = buf_clean
                    leading_m = LEADING_ANSI.match(self.buffer)
                    leading = leading_m.group(1) if leading_m else self.current_color
                    if self._log_file:
                        self._log_file.write(f'  press-any-key: {repr(buf_clean)}\n')
                        self._log_file.flush()
                    self.raw_q.put(("text", buf_clean, leading))

            self.display_q.put(("status", "● Exited", "#888888"))

        except Exception as e:
            self.display_q.put(("status", f"● Error: {e}", "#f44747"))

    def _send_input(self, event=None):
        text = self.input_entry.get()
        self.input_entry.delete(0, tk.END)
        if self.proc and self.proc.isalive():
            self.proc.write((text + '\r') if text else '\r')

    def _get_color_tag(self, hex_color: str) -> str:
        if hex_color not in self._color_tags:
            tag = f"fg_{hex_color[1:]}"
            self.text.tag_config(tag, foreground=hex_color)
            self._color_tags[hex_color] = tag
        return self._color_tags[hex_color]

    def _translate_worker(self):
        while True:
            item = self.raw_q.get()
            kind = item[0]
            if kind == "clear":
                self.display_q.put(("clear",))
            elif kind == "text":
                _, clean, leading = item
                if self._is_translatable(clean):
                    display = self._do_translate(clean) or clean
                else:
                    display = clean
                color = ansi_to_hex(leading) if leading else None
                self.display_q.put(("text", display, color))
            self.raw_q.task_done()

    def _is_translatable(self, text: str) -> bool:
        """英字割合 > alpha_ratio_threshold または最長連続英字 >= alpha_run_threshold なら翻訳対象"""
        letters = sum(1 for c in text if c.isalpha())
        if not letters:
            return False
        if letters / len(text) > self.alpha_ratio_threshold:
            return True
        max_run = run = 0
        for c in text:
            if c.isalpha():
                run += 1
                if run > max_run:
                    max_run = run
            else:
                run = 0
        return max_run >= self.alpha_run_threshold

    def _do_translate(self, text: str):
        if text in self.cache:
            return self.cache[text]
        try:
            result = self.translator.translate(text)
            self.cache[text] = result
            self._new_translations += 1
            if self._new_translations >= CACHE_SAVE_INTERVAL:
                save_cache(self.cache)
                self._new_translations = 0
            return result
        except Exception as e:
            self.display_q.put(("status", f"● Translation error: {e}", "#f44747"))
            return None

    def _process_queue(self):
        try:
            while True:
                item = self.display_q.get_nowait()
                kind = item[0]
                if kind == "clear":
                    self.text.delete("1.0", tk.END)
                elif kind == "text":
                    _, display, color = item
                    tag = self._get_color_tag(color) if color else None
                    self.text.insert(tk.END, f"{display}\n", tag or ())
                    self.text.see(tk.END)
                elif kind == "status":
                    self.status.config(text=item[1], fg=item[2])
        except queue.Empty:
            pass
        self.root.after(100, self._process_queue)

    def run(self):
        self.root.mainloop()

if __name__ == "__main__":
    WarsimTranslator().run()
