#!/usr/bin/env python3
import argparse
import asyncio
import json
import sys
from urllib.request import ProxyHandler, Request, build_opener

import cv2
from cryptography.x509.base import InvalidVersion
from aiortc import RTCPeerConnection, RTCSessionDescription
from aiortc.rtcdtlstransport import RTCDtlsTransport, State, X509_DIGEST_ALGORITHMS


def patch_dtls():
    orig = RTCDtlsTransport._validate_peer_identity
    if getattr(RTCDtlsTransport, "_tiny_patch", False):
        return

    def _validate(self, remote):
        try:
            orig(self, remote)
        except InvalidVersion:
            cert = self._ssl.get_peer_certificate(as_cryptography=False)
            ok = 0
            total = 0
            for fp in remote.fingerprints:
                algo = fp.algorithm.lower()
                if algo in X509_DIGEST_ALGORITHMS:
                    total += 1
                    if fp.value.upper() == cert.digest(algo.replace("-", "")).decode().upper():
                        ok += 1
            if not total or ok != total:
                self._set_state(State.FAILED)

    RTCDtlsTransport._validate_peer_identity = _validate
    RTCDtlsTransport._tiny_patch = True


async def main():
    ap = argparse.ArgumentParser(description="Tiny WebRTC snapshot demo for gimbal_driver")
    ap.add_argument("--offer-url", default="http://127.0.0.1:9003/offer")
    ap.add_argument("--output", default="/tmp/gimbal_webrtc_first_frame.jpg")
    args = ap.parse_args()

    patch_dtls()
    pc = RTCPeerConnection()
    got_frame = asyncio.Event()

    @pc.on("track")
    def on_track(track):
        if track.kind != "video":
            return

        async def recv_one():
            frame = await track.recv()
            image = frame.to_ndarray(format="bgr24")
            if not cv2.imwrite(args.output, image):
                raise RuntimeError(f"failed to write {args.output}")
            print(f"saved {image.shape[1]}x{image.shape[0]} -> {args.output}")
            got_frame.set()

        asyncio.create_task(recv_one())

    pc.addTransceiver("video", direction="recvonly")
    await pc.setLocalDescription(await pc.createOffer())

    req = Request(
        args.offer_url,
        data=json.dumps(
            {"sdp": pc.localDescription.sdp, "type": pc.localDescription.type}
        ).encode(),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with build_opener(ProxyHandler({})).open(req, timeout=5) as resp:
        answer = json.loads(resp.read().decode())

    await pc.setRemoteDescription(
        RTCSessionDescription(sdp=answer["sdp"], type=answer["type"])
    )
    await asyncio.wait_for(got_frame.wait(), timeout=10)
    await pc.close()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
    except Exception as e:
        print(f"error: {e}", file=sys.stderr)
        raise SystemExit(1)
