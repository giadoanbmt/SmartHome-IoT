from fastapi import APIRouter, Request, Response
from sqlalchemy import text

from app.schemas import HealthOut

router = APIRouter(tags=["system"])


@router.get("/health", response_model=HealthOut)
async def health(request: Request, response: Response) -> HealthOut:
    try:
        async with request.app.state.db.sessionmaker() as s:
            await s.execute(text("SELECT 1"))
        db_ok = True
    except Exception:
        db_ok = False
    mqtt_ok = request.app.state.publisher.connected
    if not (db_ok and mqtt_ok):
        response.status_code = 503
    return HealthOut(status="ok" if db_ok and mqtt_ok else "degraded", db=db_ok, mqtt=mqtt_ok)
