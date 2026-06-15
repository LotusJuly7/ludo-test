from __future__ import annotations

import json
import mimetypes
import secrets
import time
from dataclasses import dataclass, field
from http import HTTPStatus
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

PLAYER_COLORS = ("red", "blue")
PIECES_PER_PLAYER = 4
FINISH_STEPS = 57
ROOM_TTL_SECONDS = 6 * 60 * 60
STATIC_DIR = Path(__file__).parent / "static"


@dataclass
class Player:
    key: str
    color: str
    pieces: list[int] = field(default_factory=lambda: [-1] * PIECES_PER_PLAYER)


@dataclass
class Room:
    id: str
    players: list[Player] = field(default_factory=list)
    turn: int = 0
    die: int | None = None
    winner: str | None = None
    created_at: float = field(default_factory=time.time)
    updated_at: float = field(default_factory=time.time)

    def public_state(self, player_key: str | None = None) -> dict:
        current = self.players[self.turn].color if self.players else None
        viewer = next((p.color for p in self.players if p.key == player_key), None)
        return {
            "room_id": self.id,
            "players": [
                {"color": p.color, "pieces": p.pieces, "you": p.key == player_key}
                for p in self.players
            ],
            "max_players": len(PLAYER_COLORS),
            "current_turn": current,
            "die": self.die,
            "winner": self.winner,
            "viewer": viewer,
            "started": len(self.players) == len(PLAYER_COLORS),
        }


rooms: dict[str, Room] = {}


def cleanup_rooms() -> None:
    now = time.time()
    for room_id in [rid for rid, room in rooms.items() if now - room.updated_at > ROOM_TTL_SECONDS]:
        del rooms[room_id]


def new_room_id() -> str:
    while True:
        room_id = secrets.token_hex(3).upper()
        if room_id not in rooms:
            return room_id


def get_room(room_id: str) -> Room:
    cleanup_rooms()
    room = rooms.get(room_id.upper())
    if room is None:
        raise LookupError("房间不存在")
    room.updated_at = time.time()
    return room


def find_player(room: Room, player_key: str | None) -> tuple[int, Player]:
    for index, player in enumerate(room.players):
        if player.key == player_key:
            return index, player
    raise PermissionError("玩家密钥无效，请重新加入房间")


def next_turn(room: Room) -> None:
    if len(room.players) == len(PLAYER_COLORS):
        room.turn = (room.turn + 1) % len(room.players)
    room.die = None


def can_move(piece: int, die: int) -> bool:
    if piece == FINISH_STEPS:
        return False
    if piece == -1:
        return die == 6
    return piece + die <= FINISH_STEPS


def move_piece(piece: int, die: int) -> int:
    return 0 if piece == -1 else piece + die


class LudoHandler(BaseHTTPRequestHandler):
    def log_message(self, format: str, *args) -> None:
        return

    def do_GET(self) -> None:
        try:
            parsed = urlparse(self.path)
            if parsed.path == "/":
                return self.send_file(STATIC_DIR / "index.html")
            if parsed.path.startswith("/static/"):
                static_path = parsed.path[len("/static/"):]
                return self.send_file(STATIC_DIR / static_path)
            parts = parsed.path.strip("/").split("/")
            if len(parts) == 3 and parts[:2] == ["api", "rooms"]:
                room = get_room(parts[2])
                params = parse_qs(parsed.query)
                player_key = params.get("player_key", [self.cookie(f"ludo_player_key_{room.id}")])[0]
                return self.send_json({"room": room.public_state(player_key)})
            self.send_json({"error": "未找到资源"}, HTTPStatus.NOT_FOUND)
        except LookupError as error:
            self.send_json({"error": str(error)}, HTTPStatus.NOT_FOUND)
        except Exception as error:
            self.send_json({"error": str(error)}, HTTPStatus.INTERNAL_SERVER_ERROR)

    def do_POST(self) -> None:
        try:
            parsed = urlparse(self.path)
            parts = parsed.path.strip("/").split("/")
            body = self.read_json()
            if parts == ["api", "rooms"]:
                return self.create_room()
            if len(parts) == 4 and parts[:2] == ["api", "rooms"]:
                if parts[3] == "join":
                    return self.join_room(parts[2], body)
                if parts[3] == "roll":
                    return self.roll(parts[2], body)
                if parts[3] == "move":
                    return self.move(parts[2], body)
            self.send_json({"error": "未找到资源"}, HTTPStatus.NOT_FOUND)
        except LookupError as error:
            self.send_json({"error": str(error)}, HTTPStatus.NOT_FOUND)
        except PermissionError as error:
            self.send_json({"error": str(error)}, HTTPStatus.FORBIDDEN)
        except ValueError as error:
            self.send_json({"error": str(error)}, HTTPStatus.BAD_REQUEST)
        except Exception as error:
            self.send_json({"error": str(error)}, HTTPStatus.INTERNAL_SERVER_ERROR)

    def create_room(self) -> None:
        cleanup_rooms()
        room = Room(id=new_room_id())
        player = Player(key=secrets.token_urlsafe(24), color=PLAYER_COLORS[0])
        room.players.append(player)
        rooms[room.id] = room
        self.send_json(
            {"room": room.public_state(player.key), "player_key": player.key},
            HTTPStatus.CREATED,
            cookie=(f"ludo_player_key_{room.id}", player.key),
        )

    def join_room(self, room_id: str, body: dict) -> None:
        room = get_room(room_id)
        existing_key = body.get("player_key") or self.cookie(f"ludo_player_key_{room.id}")
        if existing_key:
            try:
                _, player = find_player(room, existing_key)
                return self.send_json({"room": room.public_state(player.key), "player_key": player.key})
            except PermissionError:
                pass
        if len(room.players) >= len(PLAYER_COLORS):
            return self.send_json({"error": "房间已满：每个房间只允许两个玩家"}, HTTPStatus.CONFLICT)
        player = Player(key=secrets.token_urlsafe(24), color=PLAYER_COLORS[len(room.players)])
        room.players.append(player)
        self.send_json(
            {"room": room.public_state(player.key), "player_key": player.key},
            cookie=(f"ludo_player_key_{room.id}", player.key),
        )

    def roll(self, room_id: str, body: dict) -> None:
        room = get_room(room_id)
        player_index, _ = find_player(room, body.get("player_key"))
        if room.winner:
            return self.send_json({"error": "游戏已结束"}, HTTPStatus.CONFLICT)
        if len(room.players) < len(PLAYER_COLORS):
            return self.send_json({"error": "等待第二位玩家加入"}, HTTPStatus.CONFLICT)
        if player_index != room.turn:
            return self.send_json({"error": "还没轮到你"}, HTTPStatus.CONFLICT)
        if room.die is not None:
            return self.send_json({"error": "本回合已经掷骰，请移动棋子"}, HTTPStatus.CONFLICT)
        room.die = secrets.randbelow(6) + 1
        if not any(can_move(piece, room.die) for piece in room.players[player_index].pieces):
            next_turn(room)
        self.send_json({"room": room.public_state(body.get("player_key"))})

    def move(self, room_id: str, body: dict) -> None:
        room = get_room(room_id)
        player_index, player = find_player(room, body.get("player_key"))
        piece_index = int(body.get("piece", -1))
        if room.winner:
            return self.send_json({"error": "游戏已结束"}, HTTPStatus.CONFLICT)
        if player_index != room.turn:
            return self.send_json({"error": "还没轮到你"}, HTTPStatus.CONFLICT)
        if room.die is None:
            return self.send_json({"error": "请先掷骰"}, HTTPStatus.CONFLICT)
        if piece_index < 0 or piece_index >= PIECES_PER_PLAYER:
            return self.send_json({"error": "棋子编号无效"}, HTTPStatus.BAD_REQUEST)
        if not can_move(player.pieces[piece_index], room.die):
            return self.send_json({"error": "该棋子无法按当前点数移动"}, HTTPStatus.CONFLICT)
        player.pieces[piece_index] = move_piece(player.pieces[piece_index], room.die)
        if all(piece == FINISH_STEPS for piece in player.pieces):
            room.winner = player.color
            room.die = None
        elif room.die == 6:
            room.die = None
        else:
            next_turn(room)
        self.send_json({"room": room.public_state(body.get("player_key"))})

    def read_json(self) -> dict:
        length = int(self.headers.get("Content-Length", 0))
        if length == 0:
            return {}
        return json.loads(self.rfile.read(length).decode("utf-8"))

    def cookie(self, name: str) -> str | None:
        cookie = SimpleCookie(self.headers.get("Cookie"))
        return cookie[name].value if name in cookie else None

    def send_json(self, payload: dict, status: HTTPStatus = HTTPStatus.OK, cookie: tuple[str, str] | None = None) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        if cookie:
            self.send_header("Set-Cookie", f"{cookie[0]}={cookie[1]}; Max-Age={ROOM_TTL_SECONDS}; Path=/; SameSite=Lax")
        self.end_headers()
        self.wfile.write(body)

    def send_file(self, path: Path) -> None:
        resolved = path.resolve()
        if not resolved.is_file() or STATIC_DIR.resolve() not in resolved.parents:
            return self.send_json({"error": "未找到资源"}, HTTPStatus.NOT_FOUND)
        body = resolved.read_bytes()
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", mimetypes.guess_type(resolved.name)[0] or "application/octet-stream")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


def run(host: str = "0.0.0.0", port: int = 5000) -> None:
    server = ThreadingHTTPServer((host, port), LudoHandler)
    print(f"双人联机飞行棋已启动：http://{host}:{port}")
    server.serve_forever()


if __name__ == "__main__":
    run()
