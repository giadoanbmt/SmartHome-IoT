from datetime import UTC, datetime, timedelta
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Body, Depends, HTTPException, Query, status
from fastapi.exceptions import RequestValidationError
from pydantic import ValidationError
from sqlalchemy import select

from app.api.deps import AdminUser, CurrentUser, SessionDep, SettingsDep, get_commands
from app.models import Command, Device, DeviceEvent, Reading, User
from app.mqtt.client import MqttUnavailable
from app.mqtt.contract import COMMAND_MODELS, Actuator, EventType
from app.schemas import CommandOut, CommandResultOut, DeviceOut, EventOut, ReadingPoint, ReadingsOut
from app.services.commands import CommandService, DeviceNotFound, DeviceOffline, UnsupportedActuator
from app.services.history import BUCKETS, bucketed_points

router = APIRouter(prefix="/devices", tags=["devices"])

Bucket = Literal["raw", "1m", "5m", "15m", "1h", "1d"]
MAX_POINTS = 2000
MAX_RAW_RANGE = timedelta(hours=6)


async def _get_device(session: SessionDep, device_id: str) -> Device:
    device = await session.get(Device, device_id)
    if device is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="device_not_found")
    return device


def _utc(dt: datetime) -> datetime:
    return dt.replace(tzinfo=UTC) if dt.tzinfo is None else dt.astimezone(UTC)


@router.get("", response_model=list[DeviceOut])
async def list_devices(session: SessionDep, _: CurrentUser) -> list[Device]:
    return list(await session.scalars(select(Device).order_by(Device.id)))


@router.get("/{device_id}", response_model=DeviceOut)
async def get_device(device_id: str, session: SessionDep, _: CurrentUser) -> Device:
    return await _get_device(session, device_id)


@router.get("/{device_id}/readings", response_model=ReadingsOut)
async def get_readings(
    device_id: str,
    session: SessionDep,
    settings: SettingsDep,
    _: CurrentUser,
    from_: Annotated[datetime | None, Query(alias="from")] = None,
    to: datetime | None = None,
    bucket: Bucket = "1m",
) -> ReadingsOut:
    await _get_device(session, device_id)
    end = _utc(to) if to else datetime.now(UTC)
    start = _utc(from_) if from_ else end - timedelta(hours=1)
    if start >= end:
        raise HTTPException(422, detail="from_must_be_before_to")
    in_range = (Reading.device_id == device_id, Reading.ts >= start, Reading.ts < end)

    if bucket == "raw":
        if end - start > MAX_RAW_RANGE:
            raise HTTPException(422, detail="range_too_large_for_raw")
        rows = await session.scalars(select(Reading).where(*in_range).order_by(Reading.ts))
        points = [
            ReadingPoint(
                ts=r.ts,
                temp_c=r.temp_c,
                humidity=r.humidity,
                gas_raw=r.gas_raw,
                light_pct=r.light_pct,
                distance_cm=r.distance_cm,
            )
            for r in rows
        ]
        return ReadingsOut(device_id=device_id, bucket=bucket, points=points)

    step = BUCKETS[bucket]
    if (end - start) / step > MAX_POINTS:
        raise HTTPException(422, detail="range_too_large_for_bucket")
    points = await bucketed_points(
        session, device_id, bucket, start, end, timedelta(days=settings.retention_readings_days)
    )
    return ReadingsOut(device_id=device_id, bucket=bucket, points=points)


@router.get("/{device_id}/events", response_model=list[EventOut])
async def list_events(
    device_id: str,
    session: SessionDep,
    _: CurrentUser,
    type: EventType | None = None,
    before: datetime | None = None,
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
) -> list[DeviceEvent]:
    await _get_device(session, device_id)
    stmt = select(DeviceEvent).where(DeviceEvent.device_id == device_id)
    if type:
        stmt = stmt.where(DeviceEvent.type == type)
    if before:
        stmt = stmt.where(DeviceEvent.ts < _utc(before))
    return list(
        await session.scalars(stmt.order_by(DeviceEvent.ts.desc(), DeviceEvent.id.desc()).limit(limit))
    )


@router.get("/{device_id}/commands", response_model=list[CommandOut])
async def list_commands(
    device_id: str,
    session: SessionDep,
    _: CurrentUser,
    limit: Annotated[int, Query(ge=1, le=500)] = 50,
) -> list[CommandOut]:
    await _get_device(session, device_id)
    rows = await session.execute(
        select(Command, User.username)
        .outerjoin(User, User.id == Command.user_id)
        .where(Command.device_id == device_id)
        .order_by(Command.created_at.desc())
        .limit(limit)
    )
    return [
        CommandOut(
            id=c.id,
            actuator=c.actuator,
            payload=c.payload,
            status=c.status,
            error=c.error,
            username=username,
            created_at=c.created_at,
            acked_at=c.acked_at,
        )
        for c, username in rows
    ]


@router.post(
    "/{device_id}/commands/{actuator}",
    response_model=CommandResultOut,
    responses={
        409: {"description": "device offline, actuator unsupported or device rejected the command"},
        504: {"description": "no ack"},
    },
)
async def send_command(
    device_id: str,
    actuator: Actuator,
    user: AdminUser,
    commands: Annotated[CommandService, Depends(get_commands)],
    body: Annotated[dict[str, Any], Body()],
) -> CommandResultOut:
    try:
        payload = COMMAND_MODELS[actuator].model_validate(body).model_dump(exclude_none=True)
    except ValidationError as e:
        raise RequestValidationError(e.errors(include_url=False)) from None
    try:
        result = await commands.send(device_id, actuator, payload, user.id)
    except DeviceNotFound:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="device_not_found") from None
    except UnsupportedActuator:
        raise HTTPException(status.HTTP_409_CONFLICT, detail="unsupported_actuator") from None
    except DeviceOffline:
        raise HTTPException(status.HTTP_409_CONFLICT, detail="device_offline") from None
    except MqttUnavailable:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, detail="mqtt_unavailable") from None
    out = CommandResultOut(id=result.id, status=result.status, error=result.error)  # type: ignore[arg-type]
    if result.status == "failed":
        raise HTTPException(status.HTTP_409_CONFLICT, detail=out.model_dump(mode="json"))
    if result.status == "timeout":
        raise HTTPException(status.HTTP_504_GATEWAY_TIMEOUT, detail=out.model_dump(mode="json"))
    return out
