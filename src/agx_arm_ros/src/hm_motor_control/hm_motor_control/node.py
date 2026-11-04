"""ROS status/stop services and a localhost-only API for the existing Web proxy."""
import json
import threading
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer

import rclpy
from rclpy.node import Node
from rclpy.logging import LoggingSeverity
try:
    from agx_studio_common.mode import load_mode
except ImportError:
    # Optional until Phase 7 moves the reader to a common package.
    load_mode = None
from std_msgs.msg import String
from std_srvs.srv import Trigger
from .controller import MotorController
from .site_config import load_hm_site, render_site_ui
from dataclasses import replace
from .ui import HTML


def configure_mode_logging(logger):
    """Read mode once for logging only, before creating any motor resources."""
    try:
        if load_mode is None:
            raise ImportError('shared mode reader unavailable')
        mode = load_mode(logger=logger)
        severity = 'WARN' if mode.log_level == 'warning' else mode.log_level.upper()
        logger.set_level(getattr(LoggingSeverity, severity))
    except Exception:
        # Mode policy controls logging here, never HM availability or safety.
        logger.set_level(LoggingSeverity.INFO)
        logger.error('mode logging failed; using mode=production log_level=info')


class MotorNode(Node):
    def __init__(self):
        super().__init__('hm_motor_control')
        configure_mode_logging(self.get_logger())
        self.declare_parameter('http_port',8094)
        site = load_hm_site()
        changes = {}
        for key, default in [('channel', site.channel), ('usb_vid', site.usb_vid),
                             ('usb_pid', site.usb_pid), ('dev_id', site.dev_id)]:
            changes[key] = self.declare_parameter('hm_' + key, default).value
        site = replace(site, **changes).validate()
        self.motor=MotorController(site=site)
        self.publisher=self.create_publisher(String,'/hm_motor/status',10)
        self.create_timer(.2,lambda:self.publisher.publish(String(data=json.dumps(self.motor.snapshot()))))
        self.create_service(Trigger,'/hm_motor/stop',self.stop)
        motor=self.motor
        class Handler(BaseHTTPRequestHandler):
            def log_message(self,*args):pass
            def reply(self,data,status=200):
                raw=json.dumps(data,ensure_ascii=False).encode()
                self.send_response(status);self.send_header('Content-Type','application/json; charset=utf-8')
                self.send_header('Cache-Control','no-store');self.send_header('Content-Length',str(len(raw)))
                self.end_headers()
                try:self.wfile.write(raw)
                except (BrokenPipeError,ConnectionResetError):pass
            def do_GET(self):
                if self.path=='/':
                    raw=render_site_ui(HTML, motor.site).encode();self.send_response(200);self.send_header('Content-Type','text/html; charset=utf-8')
                    self.send_header('Content-Length',str(len(raw)));self.end_headers();self.wfile.write(raw)
                elif self.path=='/status':self.reply({'ok':True,'data':motor.snapshot()})
                elif self.path=='/link':self.reply({'ok':True,'data':motor.link_state()})
                else:self.reply({'ok':False,'message':'接口不存在'},404)
            def do_POST(self):
                try:
                    if self.path!='/command':raise ValueError('接口不存在')
                    length=int(self.headers.get('Content-Length','0'))
                    if not 0<length<=4096:raise ValueError('请求大小无效')
                    body=json.loads(self.rfile.read(length))
                    if not isinstance(body,dict):raise ValueError('请求必须是对象')
                    motor.action(body)
                    # Heartbeats only acknowledge receipt; avoid copying the full
                    # event log and telemetry on the 300 ms keepalive path.
                    if body.get('cmd') == 'heartbeat':
                        self.reply({'ok':True})
                    else:
                        self.reply({'ok':True,'data':motor.snapshot()})
                except Exception as exc:self.reply({'ok':False,'message':str(exc)},400)
        self.server=ThreadingHTTPServer(('127.0.0.1',int(self.get_parameter('http_port').value)),Handler)
        threading.Thread(target=self.server.serve_forever,daemon=True).start()
        self.get_logger().info(f'HM {self.motor.channel} debugger ready; motor commands disabled until explicit user actions')
    def stop(self,request,response):
        try:self.motor.action({'cmd':'stop'});response.success=True;response.message='已发送待机请求（释放力矩），请核对现场'
        except Exception as exc:response.success=False;response.message=str(exc)
        return response


def main(args=None):
    rclpy.init(args=args);node=MotorNode()
    try:rclpy.spin(node)
    except KeyboardInterrupt:pass
    finally:
        try:node.motor.close()
        finally:
            node.server.shutdown();node.server.server_close();node.destroy_node()
            if rclpy.ok():rclpy.shutdown()
