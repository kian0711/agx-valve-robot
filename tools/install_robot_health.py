#!/usr/bin/env python3
"""Install passive evidence collectors; no robot control service restart."""
import getpass
import hashlib
import json
import os
from pathlib import Path
import secrets
import shutil
import stat
import subprocess
import sys
import time

ROOT=Path("/home/dog/agx_arm")
sys.path.insert(0,str(ROOT/"tools"))
from project_entry import assert_lease

def patch_nginx(original, templates):
    marker="# AGX ROBOT HEALTH"
    if marker in original:
        return original
    assert original.count("    access_log off;")==1, "Unknown access-log configuration"
    assert original.count("    location / {")==1, "Unknown root location"
    anchor="sub_filter '</head>' '"
    assert original.count(anchor)==1, "Unknown shared script injection"
    text=original.replace("    access_log off;", "    access_log /home/dog/agx_arm/runtime-private/robot-health/web-posture.log robot_health if=$robot_health_log_request;",1)
    text=text.replace("    location / {", templates.joinpath("nginx-location.conf").read_text()+"    location / {",1)
    text=text.replace(anchor,anchor+'<script defer src="/robot-health/banner.js"></script>',1)
    return marker+"\n"+templates.joinpath("nginx-audit.conf").read_text()+"\n"+text

def prepare_web_log(private):
    """Keep the recorder group readable when nginx reopens the log as www-data."""
    path = private / "web-posture.log"
    try:
        fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o640)
    except FileExistsError:
        info = path.lstat()
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_gid != os.getegid():
            raise RuntimeError("Unexpected web audit file or group")
        if stat.S_IMODE(info.st_mode) != 0o640:
            if info.st_uid == os.geteuid():
                path.chmod(0o640)
            else:
                import pwd
                if info.st_uid != pwd.getpwnam("www-data").pw_uid:
                    raise RuntimeError("Unexpected web audit log owner")
                subprocess.run(["sudo", "chmod", "0640", str(path)], check=True)
    else:
        try:
            os.fchmod(fd, 0o640)  # A restrictive installer umask must not mask group read.
        finally:
            os.close(fd)
    with path.open("rb"):
        pass


def main():
    assert_lease()
    subprocess.run(["python3",str(ROOT/"tools/check_workspace.py")],check=True)
    import paramiko
    private=ROOT/"runtime-private/robot-health";private.mkdir(mode=0o700,exist_ok=True)
    prepare_web_log(private)
    review=ROOT/"runtime-private/chassis-fault-review"
    config_path=private/"config.json"
    key=json.loads(config_path.read_text())["read_key"] if config_path.exists() else secrets.token_urlsafe(40)
    config=dict(role="jetson",directory=str(private),port=18086,
                peer="http://192.168.123.100:19015",read_key=key,
                cloud_store=json.loads((ROOT/"runtime-private/cloud-control/config.json").read_text())["action_store"],
                tails={"g11":"/home/dog/g11-hm-control/posture-switch.log",
                       "web":str(private/"web-posture.log"),
                       "backend":str(ROOT/"runtime-private/logs/audit.log")})
    config_path.write_text(json.dumps(config));config_path.chmod(0o600)
    c=paramiko.SSHClient();c.load_system_host_keys();c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    password=getpass.getpass("Chassis container SSH password: ")
    c.connect("192.168.123.100",port=24,username="root",password=password,timeout=8)
    del password
    def remote(command):
        i,o,e=c.exec_command(command,timeout=20)
        result=o.read().decode();error=e.read().decode();code=o.channel.recv_exit_status()
        i.close();o.close();e.close()
        if code:raise RuntimeError("Container install command failed: "+error[:300])
        return result
    before=remote("/root/agx-video-upload/.venv/bin/supervisorctl -c /root/agx-video-upload/supervisor.conf status")
    remote("mkdir -p /root/agx-video-upload/private/robot-health")
    sf=c.open_sftp()
    try:
        with sf.open("/root/agx-video-upload/tools/robot_fault_monitor.py") as f: old_code=f.read().decode()
    except OSError: old_code=None
    def put_text(path,text,mode=0o600):
        with sf.open(path+".new","w") as f:f.write(text)
        sf.chmod(path+".new",mode);sf.posix_rename(path+".new",path)
    put_text("/root/agx-video-upload/tools/robot_fault_monitor.py",(ROOT/"tools/robot_fault_monitor.py").read_text(),0o644)
    peer=dict(role="chassis",directory="/root/agx-video-upload/private/robot-health",
              port=19015,listen="0.0.0.0",server_key=key,source="http://127.0.0.1:8888",
              credentials="/root/agx-video-upload/private/nav-login.json")
    put_text("/root/agx-video-upload/private/robot-health/config.json",json.dumps(peer))
    sup="/root/agx-video-upload/supervisor.conf"
    with sf.open(sup) as f:original=f.read().decode()
    fragment=(ROOT/"deploy/robot-health/supervisor.conf").read_text()
    if "[program:robot-health]" not in original:
        put_text("/root/agx-video-upload/private/robot-health/supervisor-before.conf",original)
        put_text(sup,original+"\n"+fragment)
    else:
        assert fragment.strip() in original, "Existing monitor definition differs"
    remote("/root/agx-video-upload/.venv/bin/python -B -c \"import ast; ast.parse(open('/root/agx-video-upload/tools/robot_fault_monitor.py').read())\"")
    remote("/root/agx-video-upload/.venv/bin/supervisorctl -c /root/agx-video-upload/supervisor.conf reread")
    remote("/root/agx-video-upload/.venv/bin/supervisorctl -c /root/agx-video-upload/supervisor.conf update robot-health")
    if "robot-health" in before and old_code!=(ROOT/"tools/robot_fault_monitor.py").read_text():
        remote("/root/agx-video-upload/.venv/bin/supervisorctl -c /root/agx-video-upload/supervisor.conf restart robot-health")
    after=remote("/root/agx-video-upload/.venv/bin/supervisorctl -c /root/agx-video-upload/supervisor.conf status")
    def pids(status):
        return {line.split()[0]:line.split("pid ")[1].split(",")[0] for line in status.splitlines() if "pid " in line and not line.startswith("robot-health")}
    assert pids(before)==pids(after),"Existing supervisor process changed; inspect before proceeding"
    sf.close();c.close()
    (review/"container-install.json").write_text(json.dumps(dict(before=before,after=after),indent=2))
    user=Path.home()/".config/systemd/user";user.mkdir(parents=True,exist_ok=True)
    shutil.copy2(ROOT/"deploy/systemd/user/agx-robot-health.service",user/"agx-robot-health.service")
    subprocess.run(["systemctl","--user","daemon-reload"],check=True)
    subprocess.run(["systemctl","--user","enable","--now","agx-robot-health.service"],check=True)
    subprocess.run(["systemctl","--user","restart","agx-robot-health.service"],check=True)
    nginx=Path("/etc/nginx/sites-available/agx-studio")
    original=nginx.read_text();updated=patch_nginx(original,ROOT/"deploy/robot-health")
    if updated!=original:
        backup=review/"nginx-before.conf"
        if not backup.exists():backup.write_text(original)
        candidate=review/"nginx-candidate.conf";candidate.write_text(updated)
        # Caller provides sudo via stdin; no password ever stored or logged.
        password=getpass.getpass("Jetson sudo password: ")
        def sudo(args,check=True):
            return subprocess.run(["sudo","-S","-p",""]+args,input=password+"\n",text=True,capture_output=True,check=check)
        assert nginx.read_text()==original,"Nginx configuration changed during install"
        sudo(["install","-m","644",str(candidate),str(nginx)])
        test=sudo(["nginx","-t"],check=False)
        (review/"nginx-check.log").write_text(test.stdout+test.stderr)
        if test.returncode:
            sudo(["install","-m","644",str(backup),str(nginx)])
            raise RuntimeError("Nginx validation failed; previous file restored, no reload")
        sudo(["install","-m","644",str(ROOT/"deploy/robot-health/logrotate.conf"),"/etc/logrotate.d/agx-robot-health"])
        sudo(["systemctl","reload","nginx"])
        del password
    print("Passive monitors installed; control/video processes left running. Verify /robot-health/.")

if __name__=="__main__":main()
