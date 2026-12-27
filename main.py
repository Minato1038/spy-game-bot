
import os
import random
import sqlite3
import asyncio
from datetime import datetime

from telegram import (
    Update,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
)
from telegram.ext import (
    Application,
    CommandHandler,
    CallbackQueryHandler,
    ContextTypes,
)

TOKEN = os.getenv("BOT_TOKEN", "")
BOT_ADMINS = {
    int(x.strip())
    for x in os.getenv("BOT_ADMINS", "").split(",")
    if x.strip().isdigit()
}

MAX_PLAYERS = 8
MIN_PLAYERS = 3
LOBBY_SECONDS = 30

games = {}
group_ids = set()
game_locks = {}

# --------------------------------------------------
# DATABASE
# --------------------------------------------------

db = sqlite3.connect("games.db", check_same_thread=False)
cursor = db.cursor()

cursor.execute("""
CREATE TABLE IF NOT EXISTS groups (
    chat_id INTEGER PRIMARY KEY
)
""")
db.commit()

def save_group(chat_id):
    cursor.execute(
        "INSERT OR IGNORE INTO groups (chat_id) VALUES (?)",
        (chat_id,)
    )
    db.commit()
    group_ids.add(chat_id)

def load_groups():
    cursor.execute("SELECT chat_id FROM groups")
    return {row[0] for row in cursor.fetchall()}

group_ids = load_groups()

# --------------------------------------------------
# HELPERS
# --------------------------------------------------

def get_name(user):
    return user.full_name or user.username or str(user.id)

def is_admin(user_id):
    return user_id in BOT_ADMINS

def get_game(chat_id):
    return games.get(chat_id)

def player_list(game):
    return "\n".join(
        f"{i}. {get_name(p)}"
        for i, p in enumerate(game["players"], 1)
    )

async def send_group(context, chat_id, message, **kwargs):
    return await context.bot.send_message(
        chat_id=chat_id,
        text=message,
        **kwargs
    )

async def safe_dm(context, user_id, message, **kwargs):
    try:
        await context.bot.send_message(
            chat_id=user_id,
            text=message,
            **kwargs
        )
        return True
    except Exception:
        return False

def create_game(chat_id, game_type, creator):
    games[chat_id] = {
        "type": game_type,
        "creator": creator,
        "players": [],
        "phase": "lobby",
        "message_id": None,
        "votes": {},
        "round": 0,
        "alive": [],
        "targets": {},
        "choices": {},
        "board": [""] * 9,
        "turn": 0,
        "moves": {},
    }

    return games[chat_id]

def lobby_keyboard(chat_id):
    return InlineKeyboardMarkup([
        [
            InlineKeyboardButton(
                "➕ Join Game",
                callback_data=f"join:{chat_id}"
            )
        ],
        [
            InlineKeyboardButton(
                "❌ Cancel",
                callback_data=f"cancel:{chat_id}"
            )
        ]
    ])

async def update_lobby(context, chat_id):
    game = get_game(chat_id)
    if not game:
        return

    text = (
        f"🎮 {game['type'].upper()}\n\n"
        f"Players: {len(game['players'])}/{MAX_PLAYERS}\n\n"
        f"{player_list(game) or 'No players yet.'}\n\n"
        f"Game starts automatically when full.\n"
        f"Lobby timeout: {LOBBY_SECONDS} seconds."
    )

    try:
        await context.bot.edit_message_text(
            chat_id=chat_id,
            message_id=game["message_id"],
            text=text,
            reply_markup=lobby_keyboard(chat_id)
        )
    except Exception:
        pass

# --------------------------------------------------
# GAME START CONTROL
# --------------------------------------------------

async def start_lobby(context, chat_id, game_type, creator):
    if get_game(chat_id):
        await send_group(
            context,
            chat_id,
            "⚠️ Another game is already active."
        )
        return

    save_group(chat_id)
    game = create_game(chat_id, game_type, creator)

    game["players"].append(creator)

    msg = await send_group(
        context,
        chat_id,
        f"🎮 {game_type.upper()} LOBBY\n\n"
        f"Players: 1/{MAX_PLAYERS}\n"
        f"Lobby closes in {LOBBY_SECONDS} seconds.",
        reply_markup=lobby_keyboard(chat_id)
    )

    game["message_id"] = msg.message_id

    asyncio.create_task(
        lobby_timer(context, chat_id)
    )

async def lobby_timer(context, chat_id):
    await asyncio.sleep(LOBBY_SECONDS)

    game = get_game(chat_id)
    if not game or game["phase"] != "lobby":
        return

    if len(game["players"]) < MIN_PLAYERS:
        await send_group(
            context,
            chat_id,
            "❌ Not enough players. Game cancelled."
        )
        games.pop(chat_id, None)
        return

    await begin_game(context, chat_id)

async def begin_game(context, chat_id):
    game = get_game(chat_id)
    if not game or game["phase"] != "lobby":
        return

    if len(game["players"]) < MIN_PLAYERS:
        return

    game["phase"] = "playing"

    if game["type"] == "spy":
        await start_spy(context, chat_id)

    elif game["type"] == "poison":
        game["alive"] = list(game["players"])
        await start_poison_round(context, chat_id)

    elif game["type"] == "ttt":
        await start_ttt(context, chat_id)

    elif game["type"] == "rps":
        await start_rps(context, chat_id)

    elif game["type"] == "mystery":
        await start_mystery(context, chat_id)
