# BUCKL on ESP-Mosaico: run it

Physical AI Hackathon Malaysia 2026. Plan: `docs/BUCKL_MOSAICO_PLAN.md`. Architecture: `docs/BUCKL_MOSAICO_ARCHITECTURE.md`.

> `buckl_probe.lua` is syntax-checked but was written before it ran on a board. Test it first (step 2).

## 1. Board

1. Power **off**. Camera module into the **left slot**. Keep USB-C power connected (the battery is small).
2. Hold **Power** → Vibe Mode → Settings → Wi-Fi → join the network on the whiteboard.
3. Home → **Download** → code **100000** → Mosaico Claw → run it.
4. Open Claw's web page from the laptop. Files → upload `buckl_probe.lua`.
5. Claw console: `lua --run-async --path <uploaded path>`.

Routes the script serves:

| Route | Returns |
|---|---|
| `/api/lua/buckl/shot` | one JPEG (320×240) |
| `/api/lua/buckl/imu` | raw accel/gyro (chip units, not g) |
| `/api/lua/buckl/button` | AI Button single-click count (GPIO 7, active low) |

## 2. Decision gate (by 11:30)

```bash
python device/buckl_fps.py http://BOARD_IP
```

- ≥ 5 frames/s and a sharp `shot.jpg` of a face at ~50 cm → use the board camera.
- Slower → set `BUCKL_FRAME_SOURCE=webcam` and say so in the video. The laptop camera then watches the eyes and is also used for Car Check; the board still gives motion and the AI Button.
- Steady but slightly slow frames → raise `BUCKL_MAX_FRAME_GAP_MS` (e.g. 900) and note it in the README.

## 3. Laptop

```bash
pip install -r backend/requirements-device.txt
cp device/buckl.env.example .env      # fill in; .env is gitignored
uvicorn backend.app.buckl_server:app --port 8000
```

Open <http://localhost:8000/buckl/> → **Enable alarm sound** → look at the camera.

- **Vehicle moving** toggle = simulated movement (office). The alarm only latches while moving, like the phone app.
- **Re-zero mount** after placing the board on its mount (motion baseline: 20 samples, ~1–2 s still).
- Emergency texts are **simulated** (printed in the terminal).

## 4. Agora voice

1. Start a tunnel: `cloudflared tunnel --url http://localhost:8000` → copy the `https://…trycloudflare.com` URL into `BUCKL_PUBLIC_URL`.
2. Get tool declarations: <http://localhost:8000/buckl/agent/tools> (or `?public_url=<tunnel>`).
3. In the Agora starter app's agent join request: set `properties.advanced_features.enable_tools = true`, paste `tools` into `properties.llm.tools`, and use `system_message` as the system prompt.
4. After the agent starts, send its id so BUCKL can make it speak first:
   `curl -X POST localhost:8000/buckl/agent -H 'Content-Type: application/json' -d '{"agent_id":"<id>"}'`
5. The `/speak` call needs `AGORA_APP_ID`, `AGORA_CUSTOMER_ID`, `AGORA_CUSTOMER_SECRET` (Console → RESTful API).

The tunnel exposes the whole standalone demo API. `/buckl/` dashboard routes refuse tunnelled requests; `/buckl/tools/*` need `X-BUCKL-Token`. Stop the tunnel after the demo.

## 5. Car Check

Set `BEDROCK_VISION_MODEL_ID` (a Claude model or inference profile with image input enabled in your Region) and AWS credentials with `bedrock:InvokeModel` only. Trigger with the AI Button, the dashboard button, tilting the device (Car Check mode) and pressing the AI Button, or by voice ("check this light").

Measure accuracy: print the 6 icons + one blank, run each 5 times, record hits in the README.

## 6. Tune motion

`backend/app/buckl/motion.py` → `MotionConfig`. Defaults: lift > 45° for 1 s; harsh brake when a sample jumps more than 0.5 × gravity. Watch `Tilt` on the dashboard and jerk the board to set them from real readings.

## Tests

```bash
python -m pytest backend/tests/test_buckl_device.py -q
```
