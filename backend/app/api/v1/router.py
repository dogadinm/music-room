from fastapi import APIRouter

from app.api.v1 import auth, devices, friends, health, logs, me, users

api_router = APIRouter()
api_router.include_router(health.router)
api_router.include_router(auth.router)
api_router.include_router(me.router)
api_router.include_router(users.router)
api_router.include_router(friends.router)
api_router.include_router(devices.router)
api_router.include_router(logs.router)
