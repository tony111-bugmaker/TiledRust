"""联机协作：房间服务 / 客户端 / 对话框。"""
from .room import RoomHost, RoomClient, RoomSignals, local_identity

__all__ = ["RoomHost", "RoomClient", "RoomSignals", "local_identity"]
