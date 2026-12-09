"""Verify the opt-in public review never submits before authorization."""
import asyncio
import json
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "sidecar"))
import publish_events as events

class Button:
    def __init__(self):
        self.page = SimpleNamespace(is_closed=lambda: False)
        self.clicks = 0
    async def click(self, **kwargs):
        self.clicks += 1

async def verify():
    with tempfile.TemporaryDirectory() as root:
        policy = Path(root) / "review.json"
        policy.write_text(json.dumps({"decision": "pending"}), encoding="utf-8")
        events.public_review_file = policy
        events.attempted = events.submitted = False
        button = Button()
        work = asyncio.create_task(events.submit_once(button))
        await asyncio.sleep(.1)
        assert button.clicks == 0 and not events.attempted
        policy.write_text(json.dumps({"decision": "verified_public_and_authorized"}), encoding="utf-8")
        await asyncio.wait_for(work, 2)
        assert button.clicks == 1 and events.submitted and not policy.exists()
        await events.submit_once(button)
        assert button.clicks == 1
        policy.write_text(json.dumps({"decision": "denied"}), encoding="utf-8")
        events.public_review_file = policy
        events.attempted = events.submitted = False
        button = Button()
        try:
            await events.submit_once(button)
        except events.ManualVerificationTimeout:
            pass
        else:
            raise AssertionError("denied review must not submit")
        assert button.clicks == 0 and not events.attempted
        events.public_review_file = None
        events.attempted = events.submitted = False
        await events.submit_once(button)
        assert button.clicks == 1

if __name__ == "__main__":
    asyncio.run(verify())
    print("public review guard passed")
