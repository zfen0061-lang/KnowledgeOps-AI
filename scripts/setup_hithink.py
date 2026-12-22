"""Local masked credential setup. Run via setup-hithink.cmd on Windows."""

import os
import re
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def save_key(path, key):
    if not re.fullmatch(r"[!-~]{8,512}", key) or any(c in key for c in "'\""):
        raise ValueError("invalid key")
    if path.is_symlink():
        raise OSError("not a regular file")
    original = path.read_bytes() if path.exists() else None
    text = (original or b"").decode("utf8")
    lines = [
        s
        for s in text.splitlines()
        if not re.match(
            r"^\s*(?:export\s+)?(?:HITHINK_FINANCE_API_KEY|KO_HITHINK_ENABLED)\s*=", s
        )
    ]
    lines.extend(["KO_HITHINK_ENABLED=true", "HITHINK_FINANCE_API_KEY=" + key])
    with tempfile.NamedTemporaryFile(
        dir=path.parent, delete=False, prefix=".env.", mode="w", encoding="utf8"
    ) as f:
        tmp = Path(f.name)
    try:
        tmp.write_text("\n".join(lines) + "\n", encoding="utf8")
        if (path.read_bytes() if path.exists() else None) != original:
            raise OSError("configuration changed")
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def main():
    import tkinter as tk
    from tkinter import ttk
    from threading import Thread
    from queue import Queue

    sys.path[:0] = [str(ROOT / "libs/ktem"), str(ROOT / "libs/kotaemon"), str(ROOT)]
    from ktem.research import hithink

    app = tk.Tk()
    app.title("KnowledgeOps AI · 同花顺行情")
    app.attributes("-topmost", True)
    frame = ttk.Frame(app, padding=24)
    frame.pack()
    ttk.Label(
        frame, text="连接同花顺 Financial-API", font=("Microsoft YaHei UI", 15, "bold")
    ).pack(anchor="w")
    ttk.Label(
        frame,
        text="请粘贴 API Key。仅发送至 fuyao.aicubes.cn 验证。\n股票报价通过后保存到本机项目 .env，并检查 ETF 和日线。",
    ).pack(anchor="w", pady=12)
    secret = tk.StringVar()
    entry = ttk.Entry(frame, show="●", width=54, textvariable=secret)
    entry.pack(fill="x")
    actions = ttk.Frame(frame)
    actions.pack(fill="x", pady=8)
    count = tk.StringVar(value="尚未输入")

    def changed(*args):
        n = len(secret.get().strip())
        count.set(f"已输入 {n} 个字符" if n else "尚未输入")

    secret.trace_add("write", changed)
    status = tk.StringVar(value="将使用最多 3 次接口调用。")

    def paste(*args):
        if entry.instate(["disabled"]):
            return "break"
        try:
            text = app.clipboard_get().strip()
        except tk.TclError:
            text = ""
        if not text:
            status.set(
                "读取不到剪贴板文字。请重新复制，或从项目目录双击 setup-hithink.cmd 再试。"
            )
        else:
            secret.set(text)
            status.set("已粘贴，请确认复制的是完整密钥，再点验证并保存。")
            entry.focus_set()
        return "break"

    paste_button = ttk.Button(actions, text="从剪贴板粘贴", command=paste)
    paste_button.pack(side="left")
    ttk.Label(actions, textvariable=count).pack(side="right")
    menu = tk.Menu(app, tearoff=False)
    menu.add_command(label="粘贴", command=paste)
    entry.bind("<Button-3>", lambda e: menu.tk_popup(e.x_root, e.y_root))
    for event in ("<Control-v>", "<Control-V>", "<Shift-Insert>", "<<Paste>>"):
        entry.bind(event, paste)
    ttk.Label(frame, textvariable=status, wraplength=400).pack(anchor="w", pady=12)
    results = Queue()

    def verify(key):
        try:
            hithink.snapshot(key, "600519.SH", "贵州茅台")
        except Exception:
            results.put(
                (False, "股票报价验证失败，未保存。请检查网络、密钥及权限，稍后重试。")
            )
            return
        try:
            save_key(ROOT / ".env", key)
        except Exception:
            results.put((False, "配置未保存，请检查文件权限和密钥格式。"))
            return
        msg = ["股票报价通过，已保存。"]
        for name, fn in [
            ("ETF", lambda: hithink.snapshot(key, "510300.SH", "ETF", True)),
            ("日线", lambda: hithink.daily(key, "600519.SH", "0")),
        ]:
            try:
                fn()
                msg.append(name + "通过。")
            except Exception:
                msg.append(name + "未通过。")
        results.put((True, "".join(msg) + "请重启应用。"))

    def poll():
        if results.empty():
            app.after(150, poll)
            return
        ok, message = results.get()
        status.set(message)
        button.config(state="normal")
        if ok:
            secret.set("")
            button.config(text="完成", command=app.destroy)
            app.unbind("<Return>")
        else:
            entry.config(state="normal")
            paste_button.config(state="normal")

    def submit(*args):
        if button.instate(["disabled"]):
            return
        key = entry.get().strip()
        if not re.fullmatch(r"[!-~]{8,512}", key) or any(c in key for c in "'\""):
            status.set("请仅粘贴完整的 API Key。")
            return
        button.config(state="disabled")
        entry.config(state="disabled")
        paste_button.config(state="disabled")
        status.set("正在连接同花顺，请稍候…")
        Thread(target=verify, args=(key,), daemon=True).start()
        poll()

    button = ttk.Button(frame, text="验证并保存", command=submit)
    button.pack(anchor="e")
    app.bind("<Return>", submit)
    entry.focus_set()
    app.mainloop()


if __name__ == "__main__":
    main()
