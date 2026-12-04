"""
Kassets PirateShip Bot — Desktop GUI
=====================================
A graphical control panel for the PirateShip label bot.
Double-click gui.pyw (or run this) to launch.
"""

import tkinter as tk
from tkinter import ttk, scrolledtext, messagebox
import threading
import subprocess
import sys
import os
import json
import time
import webbrowser

BOT_VERSION = '2.10.0'

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
CONFIG_FILE = os.path.join(SCRIPT_DIR, 'config.json')
LOG_FILE = os.path.join(SCRIPT_DIR, 'bot.log')

# Fix Windows taskbar icon — without this, it shows the Python icon
try:
    import ctypes
    ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID('kassets.pirateship.bot')
except:
    pass

class BotGUI:
    def __init__(self, root):
        self.root = root
        self.root.title(f"Kassets PirateShip Bot v{BOT_VERSION}")
        self.root.geometry("620x520")
        self.root.configure(bg='#0f172a')
        self.root.resizable(True, True)

        # Set Kassets coin icon
        try:
            icon_path = os.path.join(SCRIPT_DIR, 'kassets.ico')
            if os.path.exists(icon_path):
                self.root.iconbitmap(icon_path)
        except:
            pass

        self.bot_process = None
        self.running = False
        self.config = self.load_config()

        self.build_ui()
        self.refresh_log()

        # Auto-start bot if launched with --autostart flag
        if '--autostart' in sys.argv:
            self.root.after(1000, self.start_bot)

    def load_config(self):
        try:
            with open(CONFIG_FILE, 'r') as f:
                return json.load(f)
        except:
            return {"kassets_url": "https://kassets.app", "bot_port": 5555, "bot_secret": "", "chrome_profile_dir": "./chrome-profile", "headless": False}

    def save_config(self):
        try:
            with open(CONFIG_FILE, 'w') as f:
                json.dump(self.config, f, indent=2)
            self.log_message("Settings saved.")
        except Exception as e:
            messagebox.showerror("Error", f"Could not save config: {e}")

    def build_ui(self):
        style = ttk.Style()
        style.theme_use('clam')
        style.configure('Title.TLabel', background='#0f172a', foreground='#ffd700', font=('Segoe UI', 16, 'bold'))
        style.configure('Sub.TLabel', background='#0f172a', foreground='#94a3b8', font=('Segoe UI', 10))
        style.configure('Status.TLabel', background='#0f172a', foreground='#4ade80', font=('Segoe UI', 11, 'bold'))
        style.configure('Offline.TLabel', background='#0f172a', foreground='#f87171', font=('Segoe UI', 11, 'bold'))
        style.configure('Field.TLabel', background='#1e293b', foreground='#94a3b8', font=('Segoe UI', 9))
        style.configure('Dark.TFrame', background='#0f172a')
        style.configure('Card.TFrame', background='#1e293b')
        style.configure('Start.TButton', font=('Segoe UI', 11, 'bold'))
        style.configure('TNotebook', background='#0f172a')
        style.configure('TNotebook.Tab', background='#1e293b', foreground='#e2e8f0', padding=[12, 6])

        # Header
        header = ttk.Frame(self.root, style='Dark.TFrame')
        header.pack(fill='x', padx=16, pady=(16, 8))
        ttk.Label(header, text="\U0001F3F4‍☠️  Kassets PirateShip Bot", style='Title.TLabel').pack(side='left')
        self.status_label = ttk.Label(header, text="● Stopped", style='Offline.TLabel')
        self.status_label.pack(side='right')

        # Notebook tabs
        notebook = ttk.Notebook(self.root)
        notebook.pack(fill='both', expand=True, padx=16, pady=8)

        # === Control Tab ===
        control_frame = ttk.Frame(notebook, style='Dark.TFrame')
        notebook.add(control_frame, text='  Control  ')

        # Buttons
        btn_frame = ttk.Frame(control_frame, style='Dark.TFrame')
        btn_frame.pack(fill='x', padx=12, pady=12)

        self.start_btn = tk.Button(btn_frame, text="▶  Start Bot", command=self.start_bot,
            bg='#22c55e', fg='white', font=('Segoe UI', 12, 'bold'),
            relief='flat', padx=20, pady=10, cursor='hand2')
        self.start_btn.pack(side='left', padx=(0, 8))

        self.stop_btn = tk.Button(btn_frame, text="■  Stop Bot", command=self.stop_bot,
            bg='#ef4444', fg='white', font=('Segoe UI', 12, 'bold'),
            relief='flat', padx=20, pady=10, cursor='hand2', state='disabled')
        self.stop_btn.pack(side='left', padx=(0, 8))

        tk.Button(btn_frame, text="\U0001F310 Open PirateShip", command=lambda: webbrowser.open('https://ship.pirateship.com/ship'),
            bg='#3b82f6', fg='white', font=('Segoe UI', 10),
            relief='flat', padx=14, pady=10, cursor='hand2').pack(side='left')

        # Info
        info_frame = tk.Frame(control_frame, bg='#1e293b', highlightbackground='#334155', highlightthickness=1)
        info_frame.pack(fill='x', padx=12, pady=(0, 8))

        self.info_text = tk.Text(info_frame, height=4, bg='#1e293b', fg='#e2e8f0',
            font=('Consolas', 10), relief='flat', padx=10, pady=10, wrap='word')
        self.info_text.pack(fill='x')
        self.info_text.insert('1.0', f"Port: {self.config.get('bot_port', 5555)}\n"
            f"Secret: {'*' * len(self.config.get('bot_secret', ''))}\n"
            f"Kassets: {self.config.get('kassets_url', 'https://kassets.app')}\n"
            f"Status: Ready to start")
        self.info_text.config(state='disabled')

        # Log
        tk.Label(control_frame, text="Log Output", bg='#0f172a', fg='#64748b',
            font=('Segoe UI', 9)).pack(anchor='w', padx=12)

        self.log_text = scrolledtext.ScrolledText(control_frame, height=8, bg='#0f172a', fg='#94a3b8',
            font=('Consolas', 9), relief='flat', padx=8, pady=8,
            insertbackground='#ffd700')
        self.log_text.pack(fill='both', expand=True, padx=12, pady=(2, 12))

        # === Settings Tab ===
        settings_frame = ttk.Frame(notebook, style='Dark.TFrame')
        notebook.add(settings_frame, text='  Settings  ')

        settings_inner = tk.Frame(settings_frame, bg='#1e293b', highlightbackground='#334155', highlightthickness=1)
        settings_inner.pack(fill='both', expand=True, padx=12, pady=12)

        # Port
        tk.Label(settings_inner, text="Bot Port", bg='#1e293b', fg='#94a3b8',
            font=('Segoe UI', 10)).grid(row=0, column=0, sticky='w', padx=12, pady=(12, 2))
        self.port_var = tk.StringVar(value=str(self.config.get('bot_port', 5555)))
        tk.Entry(settings_inner, textvariable=self.port_var, bg='#0f172a', fg='#e2e8f0',
            font=('Consolas', 11), relief='flat', insertbackground='#ffd700').grid(
            row=1, column=0, sticky='ew', padx=12, pady=(0, 4))

        # Paste URL helper
        import socket
        local_ip = "YOUR-IP"
        try:
            s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            s.connect(("8.8.8.8", 80))
            local_ip = s.getsockname()[0]
            s.close()
        except:
            pass
        paste_url = "http://{}:{}".format(local_ip, self.config.get('bot_port', 5555))
        url_frame = tk.Frame(settings_inner, bg='#0f172a', highlightbackground='#ffd700', highlightthickness=1)
        url_frame.grid(row=2, column=0, sticky='ew', padx=12, pady=(0, 8))
        tk.Label(url_frame, text="Paste into Kassets Settings > Bot URL:", bg='#0f172a', fg='#64748b',
            font=('Segoe UI', 9)).pack(anchor='w', padx=8, pady=(6, 0))
        self.paste_url_var = tk.StringVar(value=paste_url)
        tk.Entry(url_frame, textvariable=self.paste_url_var, bg='#0f172a', fg='#ffd700',
            font=('Consolas', 12, 'bold'), relief='flat', readonlybackground='#0f172a', state='readonly').pack(fill='x', padx=8, pady=(2, 4))
        tk.Button(url_frame, text="Copy URL", command=lambda: (self.root.clipboard_clear(), self.root.clipboard_append(self.paste_url_var.get()), self.log_message("URL copied!")),
            bg='#3b82f6', fg='white', font=('Segoe UI', 9), relief='flat', padx=10, cursor='hand2').pack(anchor='e', padx=8, pady=(0, 6))

        # Secret
        tk.Label(settings_inner, text="Bot Secret", bg='#1e293b', fg='#94a3b8',
            font=('Segoe UI', 10)).grid(row=3, column=0, sticky='w', padx=12, pady=(4, 2))
        secret_frame = tk.Frame(settings_inner, bg='#1e293b')
        secret_frame.grid(row=4, column=0, sticky='ew', padx=12, pady=(0, 4))
        self.secret_var = tk.StringVar(value=self.config.get('bot_secret', ''))
        self.secret_entry = tk.Entry(secret_frame, textvariable=self.secret_var, bg='#0f172a', fg='#e2e8f0',
            font=('Consolas', 11), relief='flat', show='*', insertbackground='#ffd700')
        self.secret_entry.pack(side='left', fill='x', expand=True)
        self.secret_visible = False
        def toggle_secret():
            self.secret_visible = not self.secret_visible
            self.secret_entry.config(show='' if self.secret_visible else '*')
            show_btn.config(text='Hide' if self.secret_visible else 'Show')
        show_btn = tk.Button(secret_frame, text="Show", command=toggle_secret,
            bg='#1e293b', fg='#94a3b8', font=('Segoe UI', 9), relief='flat', padx=8, cursor='hand2')
        show_btn.pack(side='right', padx=(4, 0))
        # Copy secret button
        tk.Button(settings_inner, text="Copy Secret", command=lambda: (self.root.clipboard_clear(), self.root.clipboard_append(self.secret_var.get()), self.log_message("Secret copied!")),
            bg='#1e293b', fg='#94a3b8', font=('Segoe UI', 9), relief='flat', padx=8, cursor='hand2').grid(
            row=5, column=0, sticky='w', padx=12, pady=(0, 8))

        # Kassets URL
        tk.Label(settings_inner, text="Kassets URL", bg='#1e293b', fg='#94a3b8',
            font=('Segoe UI', 10)).grid(row=6, column=0, sticky='w', padx=12, pady=(4, 2))
        self.url_var = tk.StringVar(value=self.config.get('kassets_url', 'https://kassets.app'))
        tk.Entry(settings_inner, textvariable=self.url_var, bg='#0f172a', fg='#e2e8f0',
            font=('Consolas', 11), relief='flat', insertbackground='#ffd700').grid(
            row=7, column=0, sticky='ew', padx=12, pady=(0, 8))

        # PirateShip Login
        tk.Label(settings_inner, text="PirateShip Email", bg='#1e293b', fg='#94a3b8',
            font=('Segoe UI', 10)).grid(row=8, column=0, sticky='w', padx=12, pady=(4, 2))
        self.ps_email_var = tk.StringVar(value=self.config.get('pirateship_email', ''))
        tk.Entry(settings_inner, textvariable=self.ps_email_var, bg='#0f172a', fg='#e2e8f0',
            font=('Consolas', 11), relief='flat', insertbackground='#ffd700').grid(
            row=9, column=0, sticky='ew', padx=12, pady=(0, 8))

        tk.Label(settings_inner, text="PirateShip Password", bg='#1e293b', fg='#94a3b8',
            font=('Segoe UI', 10)).grid(row=10, column=0, sticky='w', padx=12, pady=(4, 2))
        self.ps_pass_var = tk.StringVar(value=self.config.get('pirateship_password', ''))
        tk.Entry(settings_inner, textvariable=self.ps_pass_var, bg='#0f172a', fg='#e2e8f0',
            font=('Consolas', 11), relief='flat', show='*', insertbackground='#ffd700').grid(
            row=11, column=0, sticky='ew', padx=12, pady=(0, 8))

        # Headless
        self.headless_var = tk.BooleanVar(value=self.config.get('headless', False))
        tk.Checkbutton(settings_inner, text="Run Chrome headless (hidden)", variable=self.headless_var,
            bg='#1e293b', fg='#94a3b8', selectcolor='#0f172a', activebackground='#1e293b',
            activeforeground='#e2e8f0', font=('Segoe UI', 10)).grid(
            row=12, column=0, sticky='w', padx=12, pady=(4, 8))

        settings_inner.columnconfigure(0, weight=1)

        # Save button
        tk.Button(settings_inner, text="Save Settings", command=self.save_settings,
            bg='#3b82f6', fg='white', font=('Segoe UI', 11, 'bold'),
            relief='flat', padx=16, pady=8, cursor='hand2').grid(
            row=13, column=0, padx=12, pady=(4, 16), sticky='e')

        # === About Tab ===
        about_frame = ttk.Frame(notebook, style='Dark.TFrame')
        notebook.add(about_frame, text='  About  ')

        tk.Label(about_frame, text=f"\U0001FA99 Kassets PirateShip Bot v{BOT_VERSION}", bg='#0f172a', fg='#ffd700',
            font=('Segoe UI', 14, 'bold')).pack(pady=(30, 8))
        tk.Label(about_frame, text="Automated shipping label creation for PirateShip", bg='#0f172a', fg='#94a3b8',
            font=('Segoe UI', 10)).pack()
        tk.Label(about_frame, text="Part of the Kassets Asset Management Platform", bg='#0f172a', fg='#64748b',
            font=('Segoe UI', 9)).pack(pady=(4, 20))
        tk.Button(about_frame, text="Open kassets.app", command=lambda: webbrowser.open('https://kassets.app'),
            bg='#1e293b', fg='#60a5fa', font=('Segoe UI', 10), relief='flat', padx=16, pady=6, cursor='hand2').pack()

    def save_settings(self):
        self.config['bot_port'] = int(self.port_var.get() or 5555)
        self.config['bot_secret'] = self.secret_var.get()
        self.config['kassets_url'] = self.url_var.get()
        self.config['headless'] = self.headless_var.get()
        self.config['pirateship_email'] = self.ps_email_var.get()
        self.config['pirateship_password'] = self.ps_pass_var.get()
        self.save_config()
        self.update_info()
        messagebox.showinfo("Saved", "Settings saved! Restart the bot for changes to take effect.")

    def update_info(self):
        self.info_text.config(state='normal')
        self.info_text.delete('1.0', 'end')
        status = "Running" if self.running else "Stopped"
        self.info_text.insert('1.0', f"Port: {self.config.get('bot_port', 5555)}\n"
            f"Secret: {'*' * len(self.config.get('bot_secret', '')) or '(not set)'}\n"
            f"Kassets: {self.config.get('kassets_url', 'https://kassets.app')}\n"
            f"Status: {status}")
        self.info_text.config(state='disabled')

    def log_message(self, msg):
        self.log_text.insert('end', f"{time.strftime('%H:%M:%S')} {msg}\n")
        self.log_text.see('end')

    def start_bot(self):
        if self.running:
            return
        self.log_message("Starting bot...")
        bot_script = os.path.join(SCRIPT_DIR, 'bot.py')
        try:
            self.bot_process = subprocess.Popen(
                [sys.executable, bot_script],
                stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                cwd=SCRIPT_DIR, bufsize=1, universal_newlines=True
            )
            self.running = True
            self.start_btn.config(state='disabled')
            self.stop_btn.config(state='normal')
            self.status_label.config(text="● Online", style='Status.TLabel')
            self.update_info()
            # Read output in background
            threading.Thread(target=self.read_output, daemon=True).start()
        except Exception as e:
            self.log_message(f"ERROR: {e}")
            messagebox.showerror("Error", f"Could not start bot: {e}")

    def kill_chrome(self):
        """Kill Chrome and chromedriver processes left by the bot."""
        try:
            subprocess.run(['taskkill', '/f', '/im', 'chromedriver.exe'], capture_output=True)
        except:
            pass
        try:
            subprocess.run(['taskkill', '/f', '/im', 'chrome.exe'], capture_output=True)
        except:
            pass

    def stop_bot(self):
        if not self.running or not self.bot_process:
            return
        self.log_message("Stopping bot...")
        try:
            self.bot_process.terminate()
            self.bot_process.wait(timeout=5)
        except:
            try:
                self.bot_process.kill()
            except:
                pass
        self.kill_chrome()
        self.running = False
        self.bot_process = None
        self.start_btn.config(state='normal')
        self.stop_btn.config(state='disabled')
        self.status_label.config(text="● Stopped", style='Offline.TLabel')
        self.update_info()
        self.log_message("Bot stopped. Chrome closed.")

    def read_output(self):
        try:
            for line in self.bot_process.stdout:
                line = line.strip()
                if line:
                    self.root.after(0, self.log_message, line)
        except:
            pass
        self.root.after(0, self.on_bot_exit)

    def on_bot_exit(self):
        if self.running:
            self.running = False
            self.bot_process = None
            self.start_btn.config(state='normal')
            self.stop_btn.config(state='disabled')
            self.status_label.config(text="● Stopped", style='Offline.TLabel')
            self.update_info()
            self.log_message("Bot process exited.")

    def refresh_log(self):
        """Check if bot process is still alive."""
        if self.running and self.bot_process and self.bot_process.poll() is not None:
            self.on_bot_exit()
        self.root.after(2000, self.refresh_log)

    def on_close(self):
        if self.running:
            if messagebox.askyesno("Quit", "The bot is still running. Stop it and quit?"):
                self.stop_bot()
            else:
                return
        else:
            # Even if bot isn't running, clean up any leftover Chrome
            self.kill_chrome()
        self.root.destroy()


if __name__ == '__main__':
    root = tk.Tk()
    app = BotGUI(root)
    root.protocol("WM_DELETE_CLOSE", app.on_close)
    root.mainloop()
