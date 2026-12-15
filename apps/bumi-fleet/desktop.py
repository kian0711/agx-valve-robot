"""Customer launcher; no command line, default passwords or bundled customer data."""
import argparse
import ctypes
import json
import os
from pathlib import Path
import secrets
import tempfile
import threading
import tkinter as tk
from tkinter import messagebox
import urllib.request
import urllib.error
import webbrowser
from server import create_server
from product import PRODUCT_VERSION

PRODUCT = '涵锐杉集群控制系统'


def self_test(report):
    with tempfile.TemporaryDirectory() as temp:
        server = create_server(0, Path(temp) / 'test.sqlite3')
        password = secrets.token_urlsafe(24)
        server.accounts.create('testadmin', password, 'admin', initial=True)
        worker = threading.Thread(target=server.serve_forever, daemon=True)
        worker.start()
        base = f'http://127.0.0.1:{server.server_port}'
        results = {}
        try:
            try:
                urllib.request.urlopen(base + '/api/state')
                raise AssertionError('Unauthenticated access allowed')
            except urllib.error.HTTPError as e:
                assert e.code == 401
                results['unauthenticated_blocked'] = True
            import http.cookiejar
            opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
            req = urllib.request.Request(base + '/api/login', json.dumps({'name': 'testadmin', 'password': password}).encode(), {'Content-Type': 'application/json'})
            opener.open(req).read()
            identity = json.load(opener.open(base + '/api/session'))
            snapshot = json.load(opener.open(base + '/api/state'))
            assert len(snapshot['robots']) == 5
            for asset in ('/', '/app.js', '/workspace.js', '/api/catalog', '/api/system', '/style.css', '/accounts', '/accounts.js', '/login', '/login.js', '/auth.css'):
                assert len(opener.open(base + asset).read()) > 50
            req = urllib.request.Request(base + '/api/command', json.dumps({'action': 'CHEER', 'targets': ['bumi-01'], 'duration': 0.1}).encode(), {'Content-Type': 'application/json', 'X-Fleet-Token': identity['token'], 'X-Request-ID': secrets.token_hex(16)})
            assert json.load(opener.open(req))['results'][0]['ok']
            assert snapshot['product_version']==PRODUCT_VERSION
            assert not snapshot['live_enabled']
            results.update(version=PRODUCT_VERSION,login=True, packaged_assets=True, five_simulated_robots=True, authenticated_command=True)
        finally:
            server.shutdown()
            worker.join()
            server.server_close()
            server.fleet.close()
            server.accounts.close()
        Path(report).write_text(json.dumps(results, indent=2), encoding='utf-8')


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--self-test-report')
    args = parser.parse_args()
    if args.self_test_report:
        return self_test(args.self_test_report)
    root = tk.Tk()
    root.title(PRODUCT + ' · 演示版')
    root.geometry('570x510')
    root.configure(bg='#f0f2f5')
    root.resizable(False, False)
    mutex = None
    if os.name == 'nt':
        kernel = ctypes.WinDLL('kernel32', use_last_error=True)
        kernel.CreateMutexW.restype = ctypes.c_void_p
        mutex = kernel.CreateMutexW(None, False, 'Local\\HanRuiShanFleetDesktop')
        if not mutex or ctypes.get_last_error() == 183:
            messagebox.showinfo(PRODUCT, '程序已经启动，请使用现有启动窗口。')
            root.destroy()
            return
    data = Path(os.environ.get('LOCALAPPDATA', str(Path.home()))) / 'HanRuiShan' / 'FleetControl'
    data.mkdir(parents=True, exist_ok=True)
    try:
        server = create_server(0, data / 'fleet.sqlite3')
    except Exception as exc:
        messagebox.showerror('无法启动服务', str(exc))
        root.destroy()
        return
    thread = None
    frame = tk.Frame(root, bg='#f0f2f5', padx=35, pady=25)
    frame.pack(fill='both', expand=True)

    def label(text, size=12, color='#59697d'):
        tk.Label(frame, text=text, bg='#f0f2f5', fg=color, font=('Microsoft YaHei UI', size), justify='left', wraplength=490).pack(anchor='w', pady=7)

    def stop():
        if server.fleet.active_run() or server.fleet.queue:
            if not messagebox.askyesno(PRODUCT, '模拟任务正在运行，退出将中止任务。是否退出？'):
                return
        server.fleet.cancel(True)
        if thread:
            server.shutdown()
            thread.join(timeout=3)
        server.server_close()
        server.fleet.close()
        server.accounts.close()
        root.destroy()

    root.protocol('WM_DELETE_WINDOW', stop)

    def ready():
        nonlocal thread
        for child in frame.winfo_children():
            child.destroy()
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        url = f'http://127.0.0.1:{server.server_port}'
        label('涵锐杉', 28, '#263347')
        label('集群控制系统', 19, '#263347')
        label(PRODUCT_VERSION + '  /  Windows 本地预览版')
        label('本地服务已启动。每位使用者均须登录独立账号。\n动作仅模拟，通信诊断可单独开启只读采集。')
        tk.Button(frame, text='打开登录与控制台', command=lambda: webbrowser.open(url), bg='#245caa', fg='white', font=('Microsoft YaHei UI', 12), padx=20, pady=12).pack(fill='x', pady=15)
        tk.Button(frame, text='打开本地数据目录', command=lambda: os.startfile(str(data)), font=('Microsoft YaHei UI', 11)).pack(fill='x', pady=6)
        label('关闭浏览器不会关闭服务。结束使用时，请关闭此窗口。', 10)
        tk.Button(frame, text='停止服务并退出', command=stop).pack(fill='x', pady=12)
        webbrowser.open(url)

    if server.accounts.has_users():
        ready()
    else:
        label('欢迎使用涵锐杉', 24, '#263347')
        label('首次启动 · 设置管理员', 16)
        label('账号使用3～40位英文字母或数字。密码至少12位。\n没有默认账号或默认密码，请自行妥善保管。', 10)
        fields = []
        for title, secret in [('管理员账号', False), ('管理员密码', True), ('确认密码', True)]:
            label(title, 10)
            entry = tk.Entry(frame, show='*' if secret else '', font=('Microsoft YaHei UI', 12))
            entry.pack(fill='x')
            fields.append(entry)
        def initialize():
            try:
                if fields[1].get() != fields[2].get():
                    raise ValueError('两次密码不一致')
                server.accounts.create(fields[0].get(), fields[1].get(), 'admin', initial=True)
                ready()
            except Exception as e:
                messagebox.showerror('无法创建管理员', str(e))
        tk.Button(frame, text='创建管理员并启动', command=initialize, bg='#245caa', fg='white', pady=10).pack(fill='x', pady=18)
    root.mainloop()


if __name__ == '__main__':
    main()
