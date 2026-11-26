from fastapi import APIRouter

from app.api.v1 import (
    auth,
    beacons,
    delegations,
    devices,
    events,
    friends,
    health,
    logs,
    me,
    music,
    playlists,
    sync,
    users,
    ws,
)

api_router = APIRouter()
api_router.include_router(health.router)
api_router.include_router(auth.router)
api_router.include_router(me.router)
api_router.include_router(users.router)
api_router.include_router(friends.router)
api_router.include_router(devices.router)
api_router.include_router(delegations.router)
api_router.include_router(logs.router)
api_router.include_router(music.router)
api_router.include_router(sync.router)
api_router.include_router(events.router)
api_router.include_router(beacons.router)
api_router.include_router(playlists.router)
api_router.include_router(ws.router)
