import asyncio,time
import aiohttp
from aiortc import RTCPeerConnection,RTCConfiguration,RTCSessionDescription
async def main():
 pc=RTCPeerConnection(RTCConfiguration(iceServers=[]));pc.addTransceiver('video',direction='recvonly');received=asyncio.Future();sid=None
 @pc.on('track')
 def track(track):received.set_result(track)
 async with aiohttp.ClientSession() as client:
  try:
   async with client.post('http://127.0.0.1:8097/api/arm-video/offer',json={},headers={'Origin':'http://invalid.example'}) as r:assert r.status==403
   await pc.setLocalDescription(await pc.createOffer())
   async with client.post('http://127.0.0.1:8097/api/arm-video/offer',json={'sdp':pc.localDescription.sdp,'type':'offer'}) as r:
    assert r.status==200,await r.text();d=await r.json();sid=d['id']
   await pc.setRemoteDescription(RTCSessionDescription(sdp=d['sdp'],type=d['type']))
   track=await asyncio.wait_for(received,8);start=time.monotonic();points=[]
   for i in range(30):
    f=await asyncio.wait_for(track.recv(),5);points.append(f.pts)
   print('PASS video',f.width,f.height,'frames',len(points),'seconds',round(time.monotonic()-start,2),'monotonic timestamps',all(a<b for a,b in zip(points,points[1:])))
   assert f.width==480 and all(a<b for a,b in zip(points,points[1:]))
  finally:
   await pc.close()
   if sid:
    async with client.delete('http://127.0.0.1:8097/api/arm-video/session/'+sid) as r:assert r.status==200
  await asyncio.sleep(.4)
  async with client.get('http://127.0.0.1:8097/api/arm-video/health') as r:a=await r.json()
  await asyncio.sleep(.5)
  async with client.get('http://127.0.0.1:8097/api/arm-video/health') as r:b=await r.json()
  assert b['peers']==0 and a['source_fetches']==b['source_fetches'],b
  print('PASS cleanup and idle source pause',b)
asyncio.run(main())
