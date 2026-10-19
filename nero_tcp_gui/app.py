"""Windows Tk interface for the Nero arm over an existing SSH key connection."""

import argparse
import base64
import ipaddress
import json
import math
import os
from pathlib import Path
import queue
import re
import shlex
import subprocess
import threading
import time
import tkinter as tk
from tkinter import messagebox, ttk
import zlib

from math3d import angle_between_degrees, position_distance, rotate_about_base_axis, rpy_degrees


MAX_TRANSLATION_M = 0.050
MAX_ROTATION_DEG = 15.0


class SSHBridge:
    def __init__(self, events, source_path=None):
        self.events = events
        self.source_path = Path(source_path) if source_path else Path(__file__).with_name("remote_bridge.py")
        self.process = None
        self.write_lock = threading.Lock()

    def start(self, host, user, workspace):
        if self.process is not None and self.process.poll() is None:
            raise RuntimeError("连接已经运行")
        ipaddress.ip_address(host)
        if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_-]*", user):
            raise ValueError("SSH 用户名格式无效")
        if not re.fullmatch(r"/[A-Za-z0-9_./-]+", workspace) or ".." in workspace.split("/"):
            raise ValueError("远端工作区必须是简单绝对路径")

        source = self.source_path.read_bytes()
        payload = base64.b64encode(zlib.compress(source, 9)).decode("ascii")
        python_code = (
            "import base64,zlib;"
            "exec(compile(zlib.decompress(base64.b64decode('"
            + payload + "')),'<nero_tcp_bridge>','exec'))"
        )
        inner = (
            "source /opt/ros/humble/setup.bash && "
            f"source {shlex.quote(workspace + '/install/setup.bash')} && "
            f"exec python3 -u -c {shlex.quote(python_code)}"
        )
        remote_command = "bash -lc " + shlex.quote(inner)
        args = [
            "ssh", "-T", "-o", "BatchMode=yes", "-o", "ConnectTimeout=6",
            "-o", "ServerAliveInterval=5", "-o", "ServerAliveCountMax=2",
            "-o", "StrictHostKeyChecking=yes", f"{user}@{host}", remote_command,
        ]
        creationflags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
        self.process = subprocess.Popen(
            args, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            stderr=subprocess.PIPE, text=True, encoding="utf-8", errors="replace",
            bufsize=1, creationflags=creationflags,
        )
        threading.Thread(target=self._read_stdout, daemon=True).start()
        threading.Thread(target=self._read_stderr, daemon=True).start()

    def _read_stdout(self):
        process = self.process
        for line in process.stdout:
            try:
                message = json.loads(line)
            except json.JSONDecodeError:
                continue  # ROS startup logs are not protocol messages.
            self.events.put(message)
        self.events.put({"type": "disconnected", "code": process.wait()})

    def _read_stderr(self):
        process = self.process
        for line in process.stderr:
            if any(marker in line.lower() for marker in ("error", "denied", "traceback", "not found")):
                self.events.put({"type": "log", "message": line.strip()[:300]})

    def send(self, message):
        process = self.process
        if process is None or process.poll() is not None or process.stdin is None:
            raise RuntimeError("SSH/ROS 连接未建立")
        with self.write_lock:
            process.stdin.write(json.dumps(message, ensure_ascii=False) + "\n")
            process.stdin.flush()

    def close(self):
        process = self.process
        if process is None or process.poll() is not None:
            return
        try:
            self.send({"cmd": "shutdown"})
        except (RuntimeError, OSError, BrokenPipeError):
            pass
        try:
            process.stdin.close()
        except OSError:
            pass
        try:
            process.wait(timeout=2.5)
        except subprocess.TimeoutExpired:
            process.terminate()


class NeroWindow:
    def __init__(self, root, host, user, workspace):
        self.root = root
        self.root.title("Nero 末端位姿控制 · 本机 SSH")
        self.root.geometry("900x850")
        self.root.minsize(780, 830)
        self.events = queue.Queue()
        self.bridge = SSHBridge(self.events)
        self.host = tk.StringVar(value=host)
        self.user = tk.StringVar(value=user)
        self.workspace = tk.StringVar(value=workspace)
        self.position_step = tk.DoubleVar(value=5.0)
        self.angle_step = tk.DoubleVar(value=2.0)
        self.connection = tk.StringVar(value="未连接")
        self.feedback = tk.StringVar(value="等待连接")
        self.planner = tk.StringVar(value="未连接")
        self.actual_labels = [tk.StringVar(value="—") for _ in range(6)]
        self.target_labels = [tk.StringVar(value="—") for _ in range(6)]
        self.actual = None
        self.target = None
        self.target_revision = 0
        self.planned_revision = None
        self.bridge_busy = None
        self.pending_operation = None
        self.connected = False
        self.feedback_fresh = False
        self.last_telemetry_at = 0.0
        self._build()
        self.root.after(50, self._poll)
        self.root.protocol("WM_DELETE_WINDOW", self._close)

    def _build(self):
        style = ttk.Style()
        if "clam" in style.theme_names():
            style.theme_use("clam")
        style.configure("TButton", padding=7)
        style.configure("Title.TLabel", font=("Microsoft YaHei UI", 17, "bold"))
        style.configure("Readout.TLabel", font=("Consolas", 13, "bold"))
        style.configure("Warning.TLabel", foreground="#9a5200")

        main = ttk.Frame(self.root, padding=16)
        main.pack(fill="both", expand=True)
        ttk.Label(main, text="Nero 末端位姿控制", style="Title.TLabel").pack(anchor="w")
        ttk.Label(main, text="坐标系：base_link  |  TCP：tcp_link  |  X/Y/Z 单位 mm  |  姿态单位 °").pack(anchor="w", pady=(3, 12))

        connection_box = ttk.LabelFrame(main, text="连接 Jetson", padding=10)
        connection_box.pack(fill="x")
        ttk.Label(connection_box, text="IP").grid(row=0, column=0, sticky="w")
        ttk.Entry(connection_box, textvariable=self.host, width=17).grid(row=0, column=1, padx=(4, 12))
        ttk.Label(connection_box, text="用户").grid(row=0, column=2, sticky="w")
        ttk.Entry(connection_box, textvariable=self.user, width=10).grid(row=0, column=3, padx=(4, 12))
        ttk.Label(connection_box, text="ROS 工作区").grid(row=0, column=4, sticky="w")
        ttk.Entry(connection_box, textvariable=self.workspace, width=28).grid(row=0, column=5, padx=(4, 12))
        self.connect_button = ttk.Button(connection_box, text="连接", command=self._connect)
        self.connect_button.grid(row=0, column=6)
        ttk.Label(connection_box, textvariable=self.connection).grid(row=1, column=0, columnspan=3, sticky="w", pady=(8, 0))
        ttk.Label(connection_box, textvariable=self.feedback).grid(row=1, column=3, columnspan=2, sticky="w", pady=(8, 0))
        ttk.Label(connection_box, textvariable=self.planner).grid(row=1, column=5, columnspan=2, sticky="w", pady=(8, 0))

        readouts = ttk.Frame(main)
        readouts.pack(fill="x", pady=(14, 0))
        axes = ("X", "Y", "Z", "Roll", "Pitch", "Yaw")
        for column, (title, values) in enumerate((("实时 TCP", self.actual_labels), ("目标 TCP", self.target_labels))):
            frame = ttk.LabelFrame(readouts, text=title, padding=10)
            frame.grid(row=0, column=column, sticky="nsew", padx=(0, 6) if column == 0 else (6, 0))
            readouts.columnconfigure(column, weight=1)
            for row, (axis, value) in enumerate(zip(axes, values)):
                ttk.Label(frame, text=axis, width=7).grid(row=row, column=0, sticky="w", pady=3)
                ttk.Label(frame, textvariable=value, style="Readout.TLabel", width=16).grid(row=row, column=1, sticky="e")

        controls = ttk.LabelFrame(main, text="步进调整目标（按按钮仅改变目标，不会立即运动）", padding=10)
        controls.pack(fill="x", pady=(14, 0))
        ttk.Label(controls, text="位置步长 mm").grid(row=0, column=0, sticky="w")
        tk.Spinbox(controls, from_=0.1, to=20.0, increment=0.5, textvariable=self.position_step, width=7).grid(row=0, column=1, padx=5)
        ttk.Label(controls, text="旋转步长 °").grid(row=0, column=2, sticky="w", padx=(25, 0))
        tk.Spinbox(controls, from_=0.5, to=10.0, increment=0.5, textvariable=self.angle_step, width=7).grid(row=0, column=3, padx=5)
        for index, axis in enumerate(axes):
            row = 1 + index // 3
            column = (index % 3) * 3
            ttk.Label(controls, text=axis, width=6).grid(row=row, column=column, sticky="w", pady=10)
            ttk.Button(controls, text="−", width=4,
                       command=lambda i=index: self._jog(i, -1)).grid(row=row, column=column + 1, padx=3)
            ttk.Button(controls, text="+", width=4,
                       command=lambda i=index: self._jog(i, 1)).grid(row=row, column=column + 2, padx=3)

        action_bar = ttk.Frame(main)
        action_bar.pack(fill="x", pady=(16, 0))
        self.reset_button = ttk.Button(action_bar, text="目标设为当前", command=self._reset_target)
        self.reset_button.pack(side="left", padx=(0, 8))
        self.plan_button = ttk.Button(action_bar, text="① 规划目标", command=self._plan)
        self.plan_button.pack(side="left", padx=(0, 8))
        self.execute_button = ttk.Button(action_bar, text="② 确认执行", command=self._execute)
        self.execute_button.pack(side="left", padx=(0, 8))
        self.stop_button = ttk.Button(action_bar, text="停止运动", command=self._stop)
        self.stop_button.pack(side="right")

        ttk.Label(main, text="现场避障：当前 MoveIt 点云障碍地图未接入。执行前请确认实物路径空旷，并可随时使用实体急停。",
                  style="Warning.TLabel", wraplength=840).pack(anchor="w", pady=(15, 7))
        self.message = tk.Text(main, height=7, wrap="word", state="disabled", font=("Microsoft YaHei UI", 10))
        self.message.pack(fill="both", expand=True)
        self._log("界面已就绪；连接后只读取反馈，不会自动移动机械臂。")
        self._buttons()

    def _log(self, message):
        self.message.configure(state="normal")
        self.message.insert("end", time.strftime("%H:%M:%S ") + message + "\n")
        self.message.see("end")
        self.message.configure(state="disabled")

    def _connect(self):
        try:
            self.bridge.start(self.host.get().strip(), self.user.get().strip(), self.workspace.get().strip())
        except (OSError, ValueError, RuntimeError) as exc:
            messagebox.showerror("连接失败", str(exc), parent=self.root)
            return
        self.connection.set("SSH 连接中…")
        self.connect_button.configure(state="disabled")
        self._log("正在连接 Jetson；没有发送运动命令。")

    def _actual_fresh(self):
        return (self.connected and self.feedback_fresh and self.actual is not None
                and time.monotonic() - self.last_telemetry_at < 1.0)

    def _reset_target(self):
        if not self._actual_fresh():
            self._log("没有新鲜的 TCP 反馈，无法设置目标。")
            return
        self.target = {"p": list(self.actual["p"]), "q": list(self.actual["q"])}
        self.target_revision += 1
        self.planned_revision = None
        self._display_target()
        self._buttons()

    def _jog(self, axis, direction):
        if not self._actual_fresh() or self.target is None:
            self._log("请先连接并等待实时 TCP 反馈。")
            return
        if self.bridge_busy is not None:
            self._log("规划或执行中，请等待完成。")
            return
        candidate = {"p": list(self.target["p"]), "q": list(self.target["q"])}
        try:
            if axis < 3:
                step = self.position_step.get()
                if not 0.1 <= step <= 20.0:
                    raise ValueError("位置步长需为 0.1–20 mm")
                candidate["p"][axis] += direction * step / 1000.0
            else:
                step = self.angle_step.get()
                if not 0.5 <= step <= 10.0:
                    raise ValueError("旋转步长需为 0.5–10°")
                candidate["q"] = list(rotate_about_base_axis(candidate["q"], axis - 3, direction * step))
            if position_distance(candidate["p"], self.actual["p"]) > MAX_TRANSLATION_M + 1e-6:
                raise ValueError("单次目标距当前位置不能超过 50 mm")
            if angle_between_degrees(candidate["q"], self.actual["q"]) > MAX_ROTATION_DEG + 1e-6:
                raise ValueError("单次目标姿态偏差不能超过 15°")
        except (ValueError, tk.TclError) as exc:
            self._log(str(exc))
            return
        self.target = candidate
        self.target_revision += 1
        self.planned_revision = None
        self._display_target()
        self._buttons()

    def _plan(self):
        if not self._actual_fresh() or self.target is None:
            self._log("实时反馈不可用，不能规划。")
            return
        if self.bridge_busy is not None:
            return
        try:
            self.bridge.send({"cmd": "plan", "seq": self.target_revision, "target": self.target})
        except (RuntimeError, OSError) as exc:
            self._log(str(exc))
            return
        self.bridge_busy = "planning"
        self.pending_operation = "planning"
        self.planned_revision = None
        self._buttons()

    def _execute(self):
        if not self._actual_fresh() or self.planned_revision != self.target_revision:
            self._log("目标尚未规划或已改变，请重新规划。")
            return
        p = self.target["p"]
        angles = rpy_degrees(self.target["q"])
        question = (
            "将真实 Nero 机械臂移动到：\n"
            f"X {p[0] * 1000:.1f}  Y {p[1] * 1000:.1f}  Z {p[2] * 1000:.1f} mm\n"
            f"Roll {angles[0]:.1f}  Pitch {angles[1]:.1f}  Yaw {angles[2]:.1f} °\n\n"
            "环境点云避障尚未接入。请确认末端与现场障碍物有足够间隙。\n执行吗？"
        )
        if not messagebox.askyesno("确认真实运动", question, parent=self.root):
            return
        try:
            self.bridge.send({"cmd": "execute", "seq": self.target_revision})
        except (RuntimeError, OSError) as exc:
            self._log(str(exc))
            return
        self.bridge_busy = "executing"
        self.pending_operation = "executing"
        self._buttons()

    def _stop(self):
        try:
            self.bridge.send({"cmd": "stop"})
            self._log("已请求取消轨迹并保持当前关节位置。")
            self.planned_revision = None
        except (RuntimeError, OSError) as exc:
            self._log(str(exc))

    def _display_target(self):
        if self.target is None:
            return
        values = [value * 1000.0 for value in self.target["p"]] + list(rpy_degrees(self.target["q"]))
        for label, value in zip(self.target_labels, values):
            label.set(f"{value:+.2f}")

    def _display_actual(self):
        if self.actual is None:
            return
        values = [value * 1000.0 for value in self.actual["p"]] + list(rpy_degrees(self.actual["q"]))
        for label, value in zip(self.actual_labels, values):
            label.set(f"{value:+.2f}")

    def _buttons(self):
        ready = self._actual_fresh() and self.bridge_busy is None
        self.reset_button.configure(state="normal" if ready else "disabled")
        self.plan_button.configure(state="normal" if ready and self.target is not None else "disabled")
        executable = ready and self.planned_revision == self.target_revision
        self.execute_button.configure(state="normal" if executable else "disabled")
        self.stop_button.configure(state="normal" if self.connected else "disabled")

    def _event(self, event):
        kind = event.get("type")
        if kind == "hello":
            self.connected = True
            self.connection.set("SSH 已连接")
            self._log(event.get("message", "ROS 桥已连接"))
        elif kind == "telemetry":
            self.last_telemetry_at = time.monotonic()
            self.bridge_busy = event.get("busy") or self.pending_operation
            self.feedback_fresh = bool(event.get("fresh")) and event.get("error") == 0
            if event.get("p") and event.get("q"):
                self.actual = {"p": event["p"], "q": event["q"]}
                self._display_actual()
                if self.target is None and event.get("fresh"):
                    self._reset_target()
            fault = event.get("error")
            self.feedback.set("反馈在线" if event.get("fresh") and fault == 0 else f"反馈/故障：{fault}")
            self.planner.set("MoveIt 就绪" if event.get("moveit") else "MoveIt 未就绪")
        elif kind == "plan":
            self.bridge_busy = None
            self.pending_operation = None
            if event.get("ok") and event.get("seq") == self.target_revision:
                self.planned_revision = self.target_revision
                self._log(f"直线路径规划成功：{event.get('points')} 个轨迹点，最大关节偏转 {event.get('max_joint_deg')}°。")
            else:
                self.planned_revision = None
                self._log("规划未完成：" + event.get("message", "目标已改变"))
        elif kind == "execute":
            self.bridge_busy = None
            self.pending_operation = None
            self.planned_revision = None
            self._log(event.get("message", "执行结束"))
            if event.get("ok") and self.actual is not None:
                self._reset_target()
        elif kind == "stopped":
            self.bridge_busy = None
            self.pending_operation = None
            self.planned_revision = None
            self._log(event.get("message", "停止请求已发送"))
        elif kind in ("error", "progress", "log"):
            self._log(event.get("message", kind))
        elif kind == "disconnected":
            self.connected = False
            self.bridge_busy = None
            self.pending_operation = None
            self.feedback_fresh = False
            self.planned_revision = None
            self.connection.set("SSH 已断开")
            self.feedback.set("无反馈")
            self.planner.set("未连接")
            self.connect_button.configure(state="normal")
            self._log(f"远端连接结束（代码 {event.get('code')}）。")
        self._buttons()

    def _poll(self):
        try:
            while True:
                self._event(self.events.get_nowait())
        except queue.Empty:
            pass
        if self.connected and time.monotonic() - self.last_telemetry_at > 1.0:
            self.feedback.set("反馈超时")
        self._buttons()
        self.root.after(50, self._poll)

    def _close(self):
        if self.bridge_busy in ("executing", "verifying"):
            self._stop()
            self.root.after(600, self._finish_close)
        else:
            self._finish_close()

    def _finish_close(self):
        self.bridge.close()
        self.root.destroy()


def main():
    parser = argparse.ArgumentParser(description="Local Windows Nero TCP control panel")
    parser.add_argument("--host", default="192.168.10.45")
    parser.add_argument("--user", default="dog")
    parser.add_argument("--workspace", default="/home/dog/agx_arm_ws")
    args = parser.parse_args()
    root = tk.Tk()
    NeroWindow(root, args.host, args.user, args.workspace)
    root.mainloop()


if __name__ == "__main__":
    main()
