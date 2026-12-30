from datetime import UTC, datetime
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert

from app.api.deps import AdminUser, CurrentUser, SessionDep
from app.models import Alert, AlertRule, User
from app.schemas import AlertKind, AlertOut, AlertRuleOut, AlertRuleUpdate, NotificationTestOut
from app.services.alerts import THRESHOLD_KINDS, AlertEngine, alert_dict, merge_rule

router = APIRouter(tags=["alerts"])

# Allowed threshold ranges per kind (degC, %, seconds of silence).
THRESHOLD_RANGES = {"high_temp": (0.0, 80.0), "high_humidity": (1.0, 100.0), "device_offline": (10.0, 3600.0)}


def get_engine(request: Request) -> AlertEngine:
    return request.app.state.alerts


EngineDep = Annotated[AlertEngine, Depends(get_engine)]


@router.get("/alerts", response_model=list[AlertOut])
async def list_alerts(
    session: SessionDep,
    _: CurrentUser,
    status_: Annotated[Literal["open", "resolved", "all"], Query(alias="status")] = "open",
    device_id: str | None = None,
    before: datetime | None = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
) -> list[dict[str, Any]]:
    stmt = select(Alert, User.username).outerjoin(User, User.id == Alert.acknowledged_by)
    if status_ == "open":
        stmt = stmt.where(Alert.status != "resolved")
    elif status_ == "resolved":
        stmt = stmt.where(Alert.status == "resolved")
    if device_id:
        stmt = stmt.where(Alert.device_id == device_id)
    if before:
        stmt = stmt.where(Alert.started_at < (before if before.tzinfo else before.replace(tzinfo=UTC)))
    rows = await session.execute(stmt.order_by(Alert.started_at.desc(), Alert.id.desc()).limit(limit))
    return [alert_dict(a, username) for a, username in rows]


@router.post("/alerts/{alert_id}/ack", response_model=AlertOut)
async def acknowledge(
    alert_id: int, user: AdminUser, engine: EngineDep, session: SessionDep
) -> dict[str, Any]:
    alert = await engine.acknowledge(alert_id, user, datetime.now(UTC))
    if alert is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="alert_not_found")
    if alert.status == "resolved":
        raise HTTPException(status.HTTP_409_CONFLICT, detail="alert_resolved")
    by = await session.get(User, alert.acknowledged_by) if alert.acknowledged_by else None
    return alert_dict(alert, by.username if by else None)


@router.post("/alerts/test-notification", response_model=NotificationTestOut)
async def test_notification(request: Request, _: AdminUser) -> NotificationTestOut:
    notifier = request.app.state.notifier
    if not notifier.enabled:
        raise HTTPException(status.HTTP_409_CONFLICT, detail="telegram_not_configured")
    error = await notifier.send_now("✅ Smart Home: thông báo thử, Telegram đã được cấu hình đúng.")
    return NotificationTestOut(sent=error is None, error=error)


@router.get("/alert-rules", response_model=list[AlertRuleOut])
async def list_rules(engine: EngineDep, _: CurrentUser) -> list[Any]:
    return list(engine.rules.values())


@router.put("/alert-rules/{kind}", response_model=AlertRuleOut)
async def update_rule(
    kind: AlertKind, body: AlertRuleUpdate, engine: EngineDep, session: SessionDep, _: AdminUser
) -> Any:
    changes = body.model_dump(exclude_unset=True)
    if "threshold" in changes:
        if kind not in THRESHOLD_KINDS:
            raise HTTPException(422, detail="threshold_not_supported")
        lo, hi = THRESHOLD_RANGES[kind]
        if changes["threshold"] is None or not lo <= changes["threshold"] <= hi:
            raise HTTPException(422, detail="threshold_out_of_range")
    for key in ("enabled", "severity", "hysteresis", "duration_s", "notify"):
        if key in changes and changes[key] is None:
            raise HTTPException(422, detail=f"{key}_must_not_be_null")
    rule = merge_rule(engine.rules[kind], changes)
    values = {
        "enabled": rule.enabled,
        "severity": rule.severity,
        "threshold": rule.threshold,
        "hysteresis": rule.hysteresis,
        "duration_s": rule.duration_s,
        "notify": rule.notify,
    }
    await session.execute(
        insert(AlertRule)
        .values(kind=kind, **values)
        .on_conflict_do_update(index_elements=["kind"], set_=values)
    )
    await session.commit()
    engine.with_rule(rule)
    return rule
