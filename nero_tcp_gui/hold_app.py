"""Local Windows hold-to-jog panel for a Nero arm over SSH and ROS 2."""

import argparse
import queue
import time
import tkinter as tk
from tkinter import messagebox, ttk

from app import SSHBridge
from math3d import rpy_degrees


AXES = ("X", "Y", "Z", "Roll", "Pitch", "Yaw")


class HoldWindow:
    def __init__(self, root, host, user, workspace):
        self.root = root
        self.root.title("Nero 末端连续点动 · 本机 SSH")
        self.root.geometry("820x1030")
        self.root.minsize(740, 990)
        self.events = queue.Queue()
        self.bridge = SSHBridge(self.events)
        self.host = tk.StringVar(value=host)
        self.user = tk.StringVar(value=user)
        self.workspace = tk.StringVar(value=workspace)
        self.speed_mm_s = tk.DoubleVar(value=5.0)
        self.speed_deg_s = tk.DoubleVar(value=3.0)
        self.connection = tk.StringVar(value="未连接")
        self.feedback = tk.StringVar(value="无反馈")
        self.moveit = tk.StringVar(value="未连接")
        self.control_state = tk.StringVar(value="按住方向按钮开始点动")
        self.readouts = [tk.StringVar(value="—") for _ in AXES]
        self.gripper_width = tk.StringVar(value="—")
        self.gripper_state = tk.StringVar(value="夹爪反馈不可用")
        self.gripper_data = None
        self.gripper_pending = False
        self.gripper_seq = 0
        self.gripper_max_query_pending = False
        self.gripper_max_query_failed = False
        self.gripper_limit = tk.StringVar(value="正在读取夹爪最大行程…")
        self.connected = False
        self.fresh = False
        self.planner_ready = False
        self.controller_active = False
        self.arm_jog_ready = False
        self.arm_jog_reason = "MoveIt 控制状态尚未对齐"
        self.last_telemetry_at = 0.0
        self.holding = False
        self.stopping = False
        self.stop_ack = False
        self.stop_at = 0.0
        self.hold_seq = 0
        self.active_button = None
        self.buttons = []
        self.gripper_buttons = []
        self._build()
        self.root.after(50, self._poll)
        self.root.bind_all("<ButtonRelease-1>", self._release)
        self.root.bind("<FocusOut>", self._release)
        self.root.bind("<Unmap>", self._release)
        self.root.bind("<Escape>", self._stop)
        self.root.protocol("WM_DELETE_WINDOW", self._close)

    def _build(self):
        style = ttk.Style()
        if "clam" in style.theme_names():
            style.theme_use("clam")
        style.configure("Title.TLabel", font=("Microsoft YaHei UI", 17, "bold"))
        style.configure("Value.TLabel", font=("Consolas", 15, "bold"))
        main = ttk.Frame(self.root, padding=16)
        main.pack(fill="both", expand=True)
        ttk.Label(main, text="Nero 末端连续点动", style="Title.TLabel").pack(anchor="w")
        ttk.Label(main, text="按住方向按钮移动；松开、移出按钮或窗口失焦即请求停止。坐标系：base_link",
                  wraplength=760).pack(anchor="w", pady=(3, 12))

        connection = ttk.LabelFrame(main, text="SSH / ROS 连接", padding=10)
        connection.pack(fill="x")
        ttk.Label(connection, text="IP").grid(row=0, column=0)
        ttk.Entry(connection, textvariable=self.host, width=16).grid(row=0, column=1, padx=(4, 10))
        ttk.Label(connection, text="用户").grid(row=0, column=2)
        ttk.Entry(connection, textvariable=self.user, width=9).grid(row=0, column=3, padx=(4, 10))
        ttk.Label(connection, text="工作区").grid(row=0, column=4)
        ttk.Entry(connection, textvariable=self.workspace, width=26).grid(row=0, column=5, padx=(4, 10))
        self.connect_button = ttk.Button(connection, text="连接", command=self._connect)
        self.connect_button.grid(row=0, column=6)
        ttk.Label(connection, textvariable=self.connection).grid(row=1, column=0, columnspan=2, sticky="w", pady=(8, 0))
        ttk.Label(connection, textvariable=self.feedback).grid(row=1, column=2, columnspan=2, sticky="w", pady=(8, 0))
        ttk.Label(connection, textvariable=self.moveit).grid(row=1, column=4, columnspan=3, sticky="w", pady=(8, 0))

        readout = ttk.LabelFrame(main, text="实时末端 TCP（mm / °）", padding=10)
        readout.pack(fill="x", pady=(12, 0))
        for index, (axis, value) in enumerate(zip(AXES, self.readouts)):
            row, column = divmod(index, 3)
            ttk.Label(readout, text=axis, width=7).grid(row=row, column=column * 2, sticky="w", padx=(0, 5), pady=5)
            ttk.Label(readout, textvariable=value, width=13, style="Value.TLabel").grid(
                row=row, column=column * 2 + 1, sticky="w", padx=(0, 20), pady=5)

        control = ttk.LabelFrame(main, text="按住移动 · 放开停止", padding=10)
        control.pack(fill="x", pady=(12, 0))
        ttk.Label(control, text="平移速度 mm/s").grid(row=0, column=0, columnspan=2, sticky="w")
        tk.Spinbox(control, from_=2.0, to=10.0, increment=1.0, textvariable=self.speed_mm_s,
                   width=6).grid(row=0, column=2, sticky="w", padx=(3, 20))
        ttk.Label(control, text="旋转速度 °/s").grid(row=0, column=3, columnspan=2, sticky="w")
        tk.Spinbox(control, from_=1.0, to=5.0, increment=1.0, textvariable=self.speed_deg_s,
                   width=6).grid(row=0, column=5, sticky="w", padx=3)
        for index, axis in enumerate(AXES):
            row = index + 1
            ttk.Label(control, text=axis, width=8).grid(row=row, column=0, sticky="w", pady=3)
            for offset, direction in enumerate((-1, 1)):
                button = tk.Button(control, text="−" if direction < 0 else "+",
                                   width=8, height=1, font=("Microsoft YaHei UI", 11, "bold"),
                                   bg="#e9eef6", activebackground="#b9d7ff")
                button.grid(row=row, column=1 + offset, padx=(0, 12), pady=3, sticky="w")
                button.bind("<ButtonPress-1>", lambda event, i=index, d=direction: self._press(i, d, event.widget))
                button.bind("<Leave>", self._release)
                self.buttons.append(button)
        self.stop_button = tk.Button(control, text="停止 / 保持当前位置", command=self._stop,
                                     bg="#bd2b30", fg="white", activebackground="#e54b4f",
                                     font=("Microsoft YaHei UI", 11, "bold"), height=2)
        self.stop_button.grid(row=2, column=3, rowspan=3, columnspan=3, sticky="ew", padx=(20, 0))
        ttk.Label(control, textvariable=self.control_state, foreground="#104f8a").grid(
            row=6, column=3, columnspan=3, sticky="w", padx=(20, 0))

        gripper = ttk.LabelFrame(main, text="夹爪开合（每次 5 mm，力度 0.5 N）", padding=10)
        gripper.pack(fill="x", pady=(12, 0))
        ttk.Label(gripper, text="当前开口").grid(row=0, column=0, sticky="w")
        ttk.Label(gripper, textvariable=self.gripper_width, style="Value.TLabel", width=13).grid(
            row=0, column=1, sticky="w", padx=(6, 18))
        ttk.Label(gripper, textvariable=self.gripper_state).grid(row=0, column=2, columnspan=2, sticky="w")
        close_button = ttk.Button(gripper, text="闭合 −5 mm", command=lambda: self._gripper_step(-1))
        open_button = ttk.Button(gripper, text="张开 +5 mm", command=lambda: self._gripper_step(1))
        close_button.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(10, 0), padx=(0, 12))
        open_button.grid(row=1, column=2, columnspan=2, sticky="ew", pady=(10, 0))
        self.gripper_buttons = [close_button, open_button]
        self.max_button = ttk.Button(gripper, text="张开到设备最大", command=self._gripper_max)
        self.max_button.grid(row=2, column=0, columnspan=4, sticky="ew", pady=(8, 0))
        ttk.Label(gripper, textvariable=self.gripper_limit, foreground="#9a5200").grid(
            row=3, column=0, columnspan=4, sticky="w", pady=(8, 0))

        ttk.Label(main, text="单次长按是一条连续轨迹，最多 30 mm / 10° 或 25 秒；SSH 心跳中断会自动请求停止。"
                  "MoveIt 的相机点云障碍地图仍未接入，请确保现场路径空旷并保持实体急停可用。",
                  wraplength=760, foreground="#9a5200").pack(anchor="w", pady=(12, 6))
        self.log_widget = tk.Text(main, height=5, wrap="word", state="disabled", font=("Microsoft YaHei UI", 10))
        self.log_widget.pack(fill="both", expand=True)
        self._log("界面已就绪；连接后只读取反馈，按住方向按钮才会请求运动。")
        self._buttons()

    def _log(self, message):
        self.log_widget.configure(state="normal")
        self.log_widget.insert("end", time.strftime("%H:%M:%S ") + message + "\n")
        self.log_widget.see("end")
        self.log_widget.configure(state="disabled")

    def _connect(self):
        try:
            self.bridge.start(self.host.get().strip(), self.user.get().strip(), self.workspace.get().strip())
        except (OSError, ValueError, RuntimeError) as exc:
            self._log(f"连接失败：{exc}")
            return
        self.connection.set("SSH 连接中…")
        self.connect_button.configure(state="disabled")

    def _ready(self):
        return (self.connected and self.fresh and self.planner_ready and self.arm_jog_ready
                and not self.controller_active and not self.stopping
                and not self.gripper_pending
                and not (self.gripper_data or {}).get("busy")
                and time.monotonic() - self.last_telemetry_at < 1.0)

    def _gripper_ready(self):
        status = self.gripper_data
        return (self.connected and self.fresh and status is not None
                and status.get("fresh") and status.get("enabled")
                and not status.get("fault")
                and 0.0 <= status.get("width_mm", -1.0) <= 100.1
                and not status.get("busy") and not self.gripper_pending
                and not self.holding and not self.stopping and not self.controller_active
                and time.monotonic() - self.last_telemetry_at < 1.0)

    def _gripper_step(self, direction):
        if not self._gripper_ready():
            self._log("夹爪反馈或控制状态未就绪。")
            return
        current = float(self.gripper_data["width_mm"])
        maximum = self.gripper_data.get("max_mm")
        allowed_max = float(maximum) if maximum in (70.0, 100.0) else 30.0
        if direction > 0 and current >= allowed_max - 0.25:
            self._log("最大行程尚未确认或已到达上限，不能继续张开。")
            return
        target = (min(allowed_max, current + 5.0) if direction > 0
                  else max(0.0, current - 5.0))
        if abs(target - current) < 0.25:
            self._log("已达到当前界面允许的夹爪开口边界。")
            return
        self.gripper_seq += 1
        try:
            self.bridge.send({"cmd": "gripper_command", "seq": self.gripper_seq,
                              "target_mm": round(target, 3), "force_n": 0.5})
        except (OSError, RuntimeError) as exc:
            self._log(f"夹爪指令未发送：{exc}")
            return
        self.gripper_pending = True
        self._log(f"已请求夹爪开口 {target:.1f} mm；等待真实反馈。")
        self._buttons()

    def _gripper_max(self):
        if not self._gripper_ready() or self.gripper_data.get("max_mm") not in (70.0, 100.0):
            self._log("夹爪反馈或最大行程尚未就绪。")
            return
        maximum = float(self.gripper_data["max_mm"])
        if self.gripper_data["width_mm"] >= maximum - 0.8:
            self._log("夹爪已接近最大开口。")
            return
        if not messagebox.askyesno(
            "确认张开到最大",
            f"将夹爪从 {self.gripper_data['width_mm']:.1f} mm 逐步张开到 {maximum:.0f} mm。\n"
            "请确认夹爪空载、两侧空间足够且可随时使用实体急停。\n现在执行吗？",
            parent=self.root,
        ):
            return
        self.gripper_seq += 1
        try:
            self.bridge.send({"cmd": "gripper_max", "seq": self.gripper_seq,
                              "clearance_confirmed": True})
        except (OSError, RuntimeError) as exc:
            self._log(f"最大张开指令未发送：{exc}")
            return
        self.gripper_pending = True
        self._log(f"已请求逐步张开到 {maximum:.0f} mm。")
        self._buttons()

    def _press(self, axis, direction, button):
        if self.holding or not self._ready():
            self._log("反馈或 MoveIt 未就绪，无法点动。")
            return
        try:
            speed_mm_s, speed_deg_s = self.speed_mm_s.get(), self.speed_deg_s.get()
            if not 2.0 <= speed_mm_s <= 10.0 or not 1.0 <= speed_deg_s <= 5.0:
                raise ValueError("速度超出允许范围")
            self.hold_seq += 1
            self.bridge.send({"cmd": "jog_start", "seq": self.hold_seq,
                              "axis": axis, "direction": direction,
                              "speed_mm_s": speed_mm_s, "speed_deg_s": speed_deg_s})
        except (OSError, RuntimeError, ValueError, tk.TclError) as exc:
            self._log(f"点动未开始：{exc}")
            return
        self.holding = True
        self.active_button = button
        button.configure(bg="#8fc5ff")
        self.control_state.set(f"按住 {AXES[axis]}{'+' if direction > 0 else '−'}：持续点动中")
        self._buttons()
        self._heartbeat(self.hold_seq)

    def _heartbeat(self, seq):
        if not self.holding or self.hold_seq != seq:
            return
        try:
            self.bridge.send({"cmd": "jog_heartbeat", "seq": seq})
        except (OSError, RuntimeError) as exc:
            self.stopping = True
            self.stop_ack = False
            self.stop_at = time.monotonic()
            self._clear_hold()
            self._log(f"连接中断：{exc}。远端心跳超时将请求停止。")
            return
        self.root.after(100, lambda: self._heartbeat(seq))

    def _clear_hold(self):
        self.holding = False
        if self.active_button is not None:
            try:
                self.active_button.configure(bg="#e9eef6")
            except tk.TclError:
                pass
        self.active_button = None
        self.control_state.set("已松开；等待远端确认停止")
        self._buttons()

    def _release(self, _event=None):
        if not self.holding:
            return
        seq = self.hold_seq
        self.stopping = True
        self.stop_ack = False
        self.stop_at = time.monotonic()
        self._clear_hold()
        try:
            self.bridge.send({"cmd": "jog_stop", "seq": seq})
            self._log("已松开按键，立即发送停止请求。")
        except (OSError, RuntimeError) as exc:
            self._log(f"停止请求未送达：{exc}；请使用实体急停。")

    def _stop(self, _event=None):
        was_holding = self.holding
        self.stopping = True
        self.stop_ack = False
        self.stop_at = time.monotonic()
        self._clear_hold()
        try:
            self.bridge.send({"cmd": "jog_stop" if was_holding else "stop", "seq": self.hold_seq})
            self._log("已发送停止并保持当前关节位置的请求。")
        except (OSError, RuntimeError) as exc:
            self._log(f"停止请求未送达：{exc}；请使用实体急停。")

    def _buttons(self):
        ready = self._ready()
        for button in self.buttons:
            button.configure(state="normal" if ready and (not self.holding or button is self.active_button)
                             else "disabled")
        self.stop_button.configure(state="normal" if self.connected else "disabled")
        gripper_ready = self._gripper_ready()
        status = self.gripper_data or {}
        current = status.get("width_mm", 0.0)
        configured_max = status.get("max_mm")
        open_limit = configured_max if configured_max in (70.0, 100.0) else 30.0
        self.gripper_buttons[0].configure(
            state="normal" if gripper_ready and current > 0.25 else "disabled")
        self.gripper_buttons[1].configure(
            state="normal" if gripper_ready and current < open_limit - 0.25 else "disabled")
        maximum_ready = (gripper_ready and configured_max in (70.0, 100.0)
                         and current < configured_max - 0.8)
        self.max_button.configure(state="normal" if maximum_ready else "disabled")

    def _event(self, event):
        kind = event.get("type")
        if kind == "hello":
            self.connected = True
            self.connection.set("SSH 已连接")
            self._log(event.get("message", "ROS 桥已连接"))
        elif kind == "telemetry":
            self.last_telemetry_at = time.monotonic()
            self.fresh = bool(event.get("fresh")) and event.get("error") == 0
            self.planner_ready = bool(event.get("moveit"))
            self.controller_active = bool(event.get("controller_active"))
            self.arm_jog_ready = bool(event.get("arm_jog_ready"))
            self.arm_jog_reason = event.get("arm_jog_reason", "")
            self.feedback.set("反馈在线" if self.fresh else f"反馈/故障：{event.get('error')}")
            self.moveit.set("MoveIt 就绪" if self.planner_ready else "MoveIt 未就绪")
            if not self.holding and not self.stopping:
                self.control_state.set("按住方向按钮开始点动" if self.arm_jog_ready
                                       else f"机械臂点动暂停：{self.arm_jog_reason}")
            self.gripper_data = event.get("gripper")
            if self.gripper_data is not None:
                self.gripper_width.set(f"{self.gripper_data['width_mm']:.2f} mm")
                label = "已使能" if self.gripper_data.get("enabled") else "未使能"
                label += " / 已回零" if self.gripper_data.get("homed") else " / 未回零"
                label += f" / 力 {self.gripper_data.get('force_n', 0.0):.2f} N"
                if self.gripper_data.get("busy"):
                    label += " / 动作中"
                if self.gripper_data.get("fault"):
                    label += " / 故障"
                self.gripper_state.set(label)
                maximum = self.gripper_data.get("max_mm")
                if maximum is not None:
                    self.gripper_limit.set(f"设备最大 {maximum:.0f} mm；未回零，张开到最大前确认空载和空间。")
                elif (self.gripper_data.get("fresh") and not self.gripper_max_query_pending
                      and not self.gripper_max_query_failed and not self.controller_active
                      and not self.holding and not self.gripper_pending):
                    self.gripper_max_query_pending = True
                    try:
                        self.bridge.send({"cmd": "gripper_max_preview", "seq": "range"})
                    except (OSError, RuntimeError) as exc:
                        self.gripper_max_query_pending = False
                        self.gripper_max_query_failed = True
                        self._log(f"最大行程查询失败：{exc}")
            else:
                self.gripper_width.set("—")
                self.gripper_state.set("夹爪反馈不可用")
            if event.get("p") and event.get("q"):
                values = [1000.0 * value for value in event["p"]] + list(rpy_degrees(event["q"]))
                for label, value in zip(self.readouts, values):
                    label.set(f"{value:+.2f}")
            if self.holding and not self.fresh:
                self._release()
            if (self.stopping and self.stop_ack and not event.get("stop_pending")
                    and not (self.gripper_data or {}).get("busy")
                    and time.monotonic() - self.stop_at > 0.25
                    and event.get("velocity")
                    and all(abs(value) < 0.02 for value in event["velocity"])):
                self.stopping = False
                self.stop_ack = False
                self.control_state.set("已停稳；可重新按住方向按钮")
        elif kind == "jog":
            state = event.get("state")
            if state in ("rejected", "stopped"):
                if state == "rejected":
                    self.stopping = False
                else:
                    if not self.stopping:
                        self.stopping = True
                        self.stop_at = time.monotonic()
                    self.stop_ack = True
                self._clear_hold()
                self._log(event.get("message", "点动已停止"))
            elif state == "started":
                self._log("远端已接收长按请求。")
        elif kind == "gripper":
            state = event.get("state")
            if state == "max_preview":
                self.gripper_max_query_pending = False
                self._log(f"设备夹爪最大行程 {event.get('max_mm')} mm。")
                return
            if event.get("seq") == "range" and state == "rejected":
                self.gripper_max_query_pending = False
                self.gripper_max_query_failed = True
                self.gripper_limit.set("最大行程查询失败：仅允许闭合或张开到已验证的 30 mm。")
            if state in ("reached", "rejected", "failed"):
                self.gripper_pending = False
            if state != "preview":
                self._log(event.get("message", f"夹爪状态：{state}"))
        elif kind == "disconnected":
            self._clear_hold()
            self.stopping = False
            self.stop_ack = False
            self.connected = False
            self.fresh = False
            self.planner_ready = False
            self.controller_active = False
            self.arm_jog_ready = False
            self.gripper_data = None
            self.gripper_pending = False
            self.gripper_max_query_pending = False
            self.gripper_max_query_failed = False
            self.connection.set("SSH 已断开")
            self.feedback.set("无反馈")
            self.moveit.set("未连接")
            self.connect_button.configure(state="normal")
            self._log(f"连接中断（代码 {event.get('code')}）；若机械臂未停，请使用实体急停。")
        elif kind == "error":
            self._log(event.get("message", "ROS 错误"))
        elif kind == "stopped":
            self.stop_ack = True
            self.gripper_pending = False
            self._log(event.get("message", "已发送停止请求"))
        elif kind == "log":
            self._log(event.get("message", "远端错误"))
        self._buttons()

    def _poll(self):
        try:
            while True:
                self._event(self.events.get_nowait())
        except queue.Empty:
            pass
        if self.connected and time.monotonic() - self.last_telemetry_at > 1.0:
            self.fresh = False
            self.feedback.set("反馈超时")
            if self.holding:
                self._release()
        self._buttons()
        self.root.after(50, self._poll)

    def _close(self):
        if self.holding:
            self._release()
            self.root.after(350, self._finish_close)
        else:
            self._finish_close()

    def _finish_close(self):
        self.bridge.close()
        self.root.destroy()


def main():
    parser = argparse.ArgumentParser(description="Local Nero hold-to-jog TCP panel")
    parser.add_argument("--host", default="192.168.10.45")
    parser.add_argument("--user", default="dog")
    parser.add_argument("--workspace", default="/home/dog/agx_arm_ws")
    args = parser.parse_args()
    root = tk.Tk()
    HoldWindow(root, args.host, args.user, args.workspace)
    root.mainloop()


if __name__ == "__main__":
    main()
