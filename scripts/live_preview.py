"""One bounded live check. Never print provider responses, tokens or exception messages."""

import asyncio
import logging
import sys
from datetime import UTC, datetime

import preview_trials as probes

TARGET = "https://meridian-demo-k3trjsynja-uw.a.run.app"
SUITES = {"cards": 10, "planner": 5}


async def check():
    if probes.voice.PREVIEW != TARGET:
        raise ValueError("Unexpected preview")
    print("### Meridian live provider checks")
    print(f"Target {TARGET} · started {datetime.now(UTC).isoformat()}")
    passed = True
    for suite, expected in SUITES.items():
        print(f"\n**{suite}**", flush=True)
        rows = []
        async for row in probes.hosted(suite):
            rows.append(row)
            if len(rows) > expected:
                raise ValueError("Unexpected extra turn")
        grade = probes.report(suite, rows)
        success = grade["functional"] and grade["verified"] == expected
        print(f"\n{'PASS' if success else 'FAIL'} · {grade['verified']}/{expected} verified")
        if success:
            key = "first_pcm_ms" if suite == "cards" else "total_ms"
            times = [row[key] for row in rows]
            if any(type(ms) is not int or not 0 <= ms <= 300_000 for ms in times):
                raise ValueError("Invalid timing")
            print(f"\n{key} in fixed prompt order (ms) · " + ", ".join(map(str, times)))
        passed &= success
    print(f"\nFinished {datetime.now(UTC).isoformat()}")
    return passed


async def run():
    logging.disable(logging.CRITICAL)
    try:
        async with asyncio.timeout(300):
            return await check()
    except (Exception, SystemExit):
        print("\nFAIL · live checks incomplete. Verify preview availability, permissions and quota.")
        return False


if __name__ == "__main__":
    if sys.argv[1:] != ["--hosted"]:
        raise SystemExit("Use --hosted to explicitly allow billable synthetic calls.")
    sys.exit(0 if asyncio.run(run()) else 1)
