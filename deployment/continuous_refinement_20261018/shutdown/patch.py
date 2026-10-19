from pathlib import Path
import hashlib
p=Path('/home/dog/agx_arm_ws/src/agx_arm_ros/src/valve_detector/valve_detector/web_camera_valve.py');s=p.read_text();h=hashlib.sha256(p.read_bytes()).hexdigest()
a='        class Handler(BaseHTTPRequestHandler):\n            protocol_version'
b='''        class Handler(BaseHTTPRequestHandler):
            def handle_one_request(self):
                if getattr(node,'_closing',False):
                    self.close_connection=True
                    return
                try:
                    return super().handle_one_request()
                except (BrokenPipeError,ConnectionResetError):
                    self.close_connection=True
                except Exception:
                    if not getattr(node,'_closing',False) and rclpy.ok():
                        raise
                    self.close_connection=True

            protocol_version'''
assert a in s;s=s.replace(a,b,1)
a='            executor.spin_once(timeout_sec=0.02)\n            node.process_arm_launches()'
b='            executor.spin_once(timeout_sec=0.02)\n            if not rclpy.ok():\n                break\n            node.process_arm_launches()'
assert a in s;s=s.replace(a,b,1)
a='    except (KeyboardInterrupt, ExternalShutdownException):\n        pass\n    finally:\n        node.workflow.cancel.set()'
b='''    except (KeyboardInterrupt, ExternalShutdownException):
        pass
    except Exception:
        if rclpy.ok():
            raise
    finally:
        node._closing=True
        node.workflow.cancel.set()'''
assert a in s;s=s.replace(a,b,1)
a="        if node.arm.hold_active or node.arm.gripper_busy or node.arm.busy in ('executing', 'verifying'):"
b="        if rclpy.ok() and (node.arm.hold_active or node.arm.gripper_busy or node.arm.busy in ('executing', 'verifying')):"
assert a in s;s=s.replace(a,b,1)
compile(s,str(p),'exec');Path('/tmp/web_shutdown_candidate.py').write_text(s);Path('/tmp/web_shutdown_candidate.sha').write_text(h)
print('Shutdown candidate compiled; not deployed')
