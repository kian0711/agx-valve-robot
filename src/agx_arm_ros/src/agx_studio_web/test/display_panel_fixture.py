"""Emit actual in-process Web v1 packets from isolated Arm and Task fixtures."""
import asyncio
import json
from pathlib import Path
import sys

from test_display_transport_v1 import CONFIG, STATE, ORIGIN, DisplayTransport, Grant, Peer, StateAdapter, http

SRC = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(SRC / name) for name in ("agx_arm_bridge", "agx_task_workflow")]
from agx_arm_bridge.offline_fixtures import Replay, display_records
from agx_task_workflow.task_state_v1 import TaskState


async def exchange():
    replay = Replay()
    tasks = TaskState("task-boot", {"standing"}, clock=lambda: replay.now)
    state = StateAdapter(clock=lambda: replay.now, task_status=tasks.status)
    names = ["arm", "gripper", "task"]
    app = DisplayTransport(state, authenticate=lambda _: Grant("test", frozenset(names), 999),
                           origin_for=lambda _: ORIGIN, clock=lambda: replay.now / 1e9,
                           interval=.001)

    def sample(width):
        replay.sample(width_mm=width)
        for record in display_records(replay.arm.snapshot()):
            assert state.publish(*record)

    def transition(seq, key, step):
        record = tasks.observe("task-boot", seq, replay.now, {"id": key, "phase": step})
        assert state.publish(*record)

    async def get(target):
        status, body = await http(app, target)
        assert status == 200
        return body

    query = STATE + "?modules=task&task_id="
    sample(40)
    transition(1, "A", "ready")
    transition(2, "B", "ready")
    peer = Peer(app)
    try:
        await peer.subscribe(names)
        result = dict(config=await get(CONFIG), snapshot=await peer.packet(),
                      first=await get(query + "A"))
        for seq, key, step, name in [(3, "A", "standing", "a"), (4, "B", "standing", "b"),
                                     (5, "A", "done", "lost"), (6, "B", "failed", "gap")]:
            replay.advance(5)
            transition(seq, key, step)
            result[name] = await peer.packet()
        result["finalA"] = await get(query + "A")
        result["finalB"] = await get(query + "B")
        result["frames"] = []
        for index in range(100):
            replay.advance(50)
            sample(20 + index / 10)
            result["frames"].append(await peer.packet())
        return result
    finally:
        await peer.close()


if __name__ == "__main__":
    print(json.dumps(asyncio.run(exchange()), allow_nan=False, separators=(",", ":")))
