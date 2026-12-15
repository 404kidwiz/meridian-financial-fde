from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict
from app.auth.jwt_guard import operator_session
from app import mock_enterprise as mocks
from app.platform_core import telemetry, action_guard
from app.mock_enterprise.chaos import preset
from app.voice.session_controller import push_context_delta

router = APIRouter()


class Preset(BaseModel):
    model_config = ConfigDict(extra="forbid")
    preset: str


def scoped(s):
    key = telemetry.pseudonym(s)
    return [t for t in telemetry.records if t["session"] == key]


@router.get("/api/health")
async def health():
    return {"status": "ok"}


@router.get("/api/telemetry/traces")
async def traces(s=Depends(operator_session)):
    return {"traces": scoped(s), "audit": await mocks.audit(s)}


@router.get("/api/telemetry/summary")
async def summary(s=Depends(operator_session)):
    return {"policy": mocks.policy_summary(), "preset": preset(s.session_id), "turns": len(scoped(s))}


@router.post("/api/policies/reload")
async def reload_rules(s=Depends(operator_session)):
    return mocks.reload_policies()


@router.post("/api/chaos/config")
async def configure(body: Preset, s=Depends(operator_session)):
    mocks.set_chaos(s.session_id, body.preset)
    return {"preset": preset(s.session_id)}


@router.post("/api/demo/reset")
async def reset(s=Depends(operator_session)):
    async with s.lock:
        s.generation += 1
        s.revision += 1
        await action_guard.supersede(s, "Demo reset")
        await mocks.reset(s)
        action_guard.reset_limits(s)
        s.last_scenario = s.currency = s.currency_strategy = s.last_completed_turn_id = None
        s.history.clear()
        s.text_degraded = False
        for item in scoped(s):
            telemetry.records.remove(item)
    await push_context_delta(s.session_id, {"kind": "retire"})
    return {"status": "reset"}
