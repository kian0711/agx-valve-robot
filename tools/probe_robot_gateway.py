#!/usr/bin/env python3
"""Read-only public integration probe. Never dispatches a task."""
import argparse
import asyncio
import hashlib
import json
from pathlib import Path
import aiohttp

async def main(path, require_live_spatial=False):
    config=json.loads(Path(path).read_text())
    base=config["base_url"]
    headers={"Authorization":"Bearer "+config["read_token"]}
    device = config["device_id"]
    if not base.endswith("/robot-api/dogs/" + device):
        raise ValueError("Access URL and device ID disagree")
    report={}
    async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=20),trust_env=False) as s:
        for name,path in [("capabilities","/capabilities"),("tasks","/tasks"),("current_run","/tasks/runs/current"),("maps","/maps"),("pointcloud","/pointcloud?max_points=100")]:
            async with s.get(base+path,headers=headers) as r:
                if r.content_type != "application/json":
                    raise RuntimeError(f"{name}: HTTP {r.status}, non-JSON response")
                data=await r.json()
                if r.status == 200 and data.get("device_id") != device:
                    raise RuntimeError(f"{name}: device mismatch")
                report[name]={"http":r.status,"device_id":data.get("device_id"),"error":data.get("error")}
                if name=="maps" and r.status==200:
                    maps=data.get("data",{}).get("data",{}).get("maps",[])
                    map_id=maps[0]["id"] if maps else None
                if name=="pointcloud" and r.status==200:
                    report[name]["points"]=data["data"]["returned_points"]
                    report[name]["stamp"]=data["data"].get("stamp")
                if name!="pointcloud":
                    assert r.status==200,(name,r.status)
                else:
                    assert r.status in ((200,) if require_live_spatial else (200,503)),(name,r.status)
        if map_id:
            async with s.get(base+f"/maps/{map_id}/pointcloud",headers=headers) as r:
                head=await r.content.read(512)
                report["saved_map_cloud"]={"http":r.status,"content_type":r.headers.get("Content-Type"),"prefix_bytes":len(head),"pcd_header":b"PCD" in head or b"FIELDS" in head}
        async with s.get(base+"/tasks") as r:
            report["unauthorized_http"]=r.status
            assert r.status==401
        # Write rejection is covered by offline gateway tests only.
        async with s.options(base+"/tasks/1/run",headers={"Origin":"https://frontend.example","Access-Control-Request-Method":"POST","Access-Control-Request-Headers":"authorization,content-type,idempotency-key"}) as r:
            report["cors"]={"http":r.status,"origin":r.headers.get("Access-Control-Allow-Origin")}
            assert r.status==204 and r.headers.get("Access-Control-Allow-Origin")=="*"
        async with s.get(base.rsplit("/",1)[0]+"/not-registered"+"/tasks",headers=headers) as r:
            report["unknown_device"]=r.status
            assert r.status==404
        async with s.ws_connect(base.replace("https:","wss:")+"/ws/telemetry") as ws:
            await ws.send_json({"type":"auth","token":config["read_token"]})
            ready=await ws.receive_json(timeout=6)
            assert ready["device_id"]==config["device_id"]
            samples=[]
            for _ in range(8):
                data=await ws.receive_json(timeout=5)
                samples.append(data)
                if data["channels"]["battery"]["available"] and (not require_live_spatial or data["channels"]["pose"]["available"]):break
            report["telemetry"]={"samples":len(samples),"available":[k for k,v in samples[-1]["channels"].items() if v["available"]]}
            assert samples[-1]["type"]=="telemetry"
            if require_live_spatial:
                assert samples[-1]["channels"]["pose"]["available"],"No live pose"
        async with s.ws_connect(base.replace("https:","wss:")+"/ws/video") as ws:
            await ws.send_json({"type":"auth","token":config["read_token"]})
            ready=await ws.receive_json(timeout=6)
            assert ready["device_id"]==config["device_id"]
            frames=[]
            for _ in range(5):
                data=await ws.receive(timeout=45)
                assert data.type==aiohttp.WSMsgType.BINARY
                assert data.data.startswith(b"\xff\xd8") and data.data.endswith(b"\xff\xd9")
                frames.append(hashlib.sha256(data.data).hexdigest())
            assert len(set(frames)) > 1, "Video did not advance"
            report["ws_video"]={"complete_frames":len(frames),"unique_frames":len(set(frames))}
        async with s.ws_connect(base.replace("https:","wss:")+"/ws/video") as ws:
            await ws.send_json({"type":"auth","token":"invalid"})
            await ws.receive(timeout=6)
            report["unauthorized_ws"]=ws.close_code
            assert ws.close_code==4401
    print(json.dumps(report,ensure_ascii=False,indent=2))

if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--access",required=True)
    p.add_argument("--require-live-spatial",action="store_true")
    args=p.parse_args()
    asyncio.run(main(args.access,args.require_live_spatial))
