#!/usr/bin/env python3
"""Interactive WebSocket test client for LAZUR."""

import asyncio
import json
import sys

import websockets


async def main():
    uri = "ws://127.0.0.1:8765/ws"
    print(f"Connecting to {uri}...")

    async with websockets.connect(uri) as ws:
        async def reader():
            async for raw in ws:
                msg = json.loads(raw)
                event = msg.get("event", "")
                data = msg.get("data", {})

                if event == "transcript":
                    print(f"\n[{data.get('label')}] {data['text']}  ({data.get('stt_ms')}ms)")
                elif event == "response_token":
                    print(data["token"], end="", flush=True)
                elif event == "response_start":
                    print("\n--- AI Response ---")
                elif event == "response_end":
                    print(f"\n--- done ({data.get('elapsed_ms')}ms) ---\n")
                elif event == "status":
                    print(f"[status] {data}")
                elif event == "pong":
                    pass
                else:
                    print(f"[{event}] {data}")

        read_task = asyncio.create_task(reader())

        if len(sys.argv) > 1 and sys.argv[1] == "start":
            await ws.send(json.dumps({"event": "start_session"}))
            print("Session started. Listening... (Ctrl+C to stop)")
            try:
                await read_task
            except KeyboardInterrupt:
                await ws.send(json.dumps({"event": "stop_session"}))
        else:
            print("Commands: start | gen | stop | mode <name> | quit")
            while True:
                try:
                    cmd = input("> ").strip()
                except (EOFError, KeyboardInterrupt):
                    break
                if cmd == "quit":
                    break
                elif cmd == "start":
                    await ws.send(json.dumps({"event": "start_session"}))
                elif cmd == "stop":
                    await ws.send(json.dumps({"event": "stop_session"}))
                elif cmd == "gen":
                    await ws.send(json.dumps({"event": "generate"}))
                elif cmd.startswith("mode "):
                    mode = cmd.split(" ", 1)[1]
                    await ws.send(json.dumps({"event": "set_mode", "data": {"mode": mode}}))
                elif cmd == "ping":
                    await ws.send(json.dumps({"event": "ping"}))
                else:
                    print("Unknown command")

        read_task.cancel()


if __name__ == "__main__":
    asyncio.run(main())
