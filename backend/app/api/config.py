import json
import logging
from datetime import UTC, datetime
from typing import Annotated, Any

from fastapi import APIRouter, Body, HTTPException, Request, status
from fastapi.exceptions import RequestValidationError
from pydantic import ValidationError
from sqlalchemy import select

from app.api.deps import AdminUser, CurrentUser, SessionDep
from app.models import Device, DeviceEvent
from app.mqtt.client import MqttUnavailable, Publisher
from app.mqtt.contract import DEFAULT_DEVICE_CONFIG, DeviceConfigIn
from app.schemas import ConfigRejection, DeviceConfigOut

log = logging.getLogger(__name__)
router = APIRouter(prefix="/devices", tags=["config"])


def _applied_version(device: Device) -> int | None:
    v = (device.last_state or {}).get("config_version")
    return v if isinstance(v, int) else None


async def _status(session: SessionDep, device: Device) -> DeviceConfigOut:
    applied = _applied_version(device)
    if device.config is None:
        cfg = {"version": applied or 0, **DEFAULT_DEVICE_CONFIG.model_dump()}
        return DeviceConfigOut(
            device_id=device.id,
            config=cfg,
            is_default=True,
            applied_version=applied,
            synced=False,
            updated_at=None,
            updated_by=None,
            rejected=None,
        )
    synced = applied == device.config.get("version")
    rejected = None
    if not synced and device.config_updated_at is not None:
        ev = await session.scalar(
            select(DeviceEvent)
            .where(
                DeviceEvent.device_id == device.id,
                DeviceEvent.type == "config_rejected",
                DeviceEvent.received_at >= device.config_updated_at,
            )
            .order_by(DeviceEvent.received_at.desc())
            .limit(1)
        )
        if ev is not None:
            rejected = ConfigRejection(detail=ev.detail, at=ev.received_at)
    return DeviceConfigOut(
        device_id=device.id,
        config=device.config,
        is_default=False,
        applied_version=applied,
        synced=synced,
        updated_at=device.config_updated_at,
        updated_by=device.config_updated_by,
        rejected=rejected,
    )


@router.get("/{device_id}/config", response_model=DeviceConfigOut)
async def get_config(device_id: str, session: SessionDep, _: CurrentUser) -> DeviceConfigOut:
    device = await session.get(Device, device_id)
    if device is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="device_not_found")
    return await _status(session, device)


@router.put(
    "/{device_id}/config",
    response_model=DeviceConfigOut,
    responses={503: {"description": "broker unavailable; nothing was saved"}},
)
async def put_config(
    device_id: str,
    request: Request,
    session: SessionDep,
    user: AdminUser,
    body: Annotated[dict[str, Any], Body()],
) -> DeviceConfigOut:
    """Validates the full config, publishes it retained (the device gets it even if it is offline now),
    then stores it. The device confirms by reporting the new `config_version` in `state`."""
    try:
        cfg = DeviceConfigIn.model_validate(body)
    except ValidationError as e:
        # Field paths and error types only (no submitted values).
        fields = [(err["loc"], err["type"]) for err in e.errors()]
        log.warning("config rejected for %s: %s", device_id, fields)
        raise RequestValidationError(e.errors(include_url=False)) from None
    # Row lock: concurrent saves get distinct, increasing versions.
    device = await session.get(Device, device_id, with_for_update=True)
    if device is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="device_not_found")
    # The device may hold a newer version than our DB (e.g. DB was rebuilt): always go above both.
    version = max((device.config or {}).get("version", 0), _applied_version(device) or 0) + 1
    payload = {"version": version, **cfg.model_dump()}
    publisher: Publisher = request.app.state.publisher
    try:
        await publisher.publish(f"home/{device_id}/config", json.dumps(payload), qos=1, retain=True)
    except MqttUnavailable:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, detail="mqtt_unavailable") from None
    device.config = payload
    device.config_updated_at = datetime.now(UTC)
    device.config_updated_by = user.username
    await session.commit()
    return await _status(session, device)
