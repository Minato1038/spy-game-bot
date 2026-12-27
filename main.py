import os
import random
import logging
import sqlite3
import secrets
import asyncio
import json
from collections import Counter

from telegram import (
    Update,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    BotCommand,
    BotCommandScopeDefault,
    BotCommandScopeChat
)

from telegram.error import BadRequest, Forbidden

from telegram.ext import (
    Application,
    CommandHandler,
    CallbackQueryHandler,
    ContextTypes,
    MessageHandler,
    filters
)

logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    level=logging.INFO
)

TOKEN = os.getenv("BOT_TOKEN")

BOT_ADMINS = {
    int(x.strip())
    for x in os.getenv("BOT_ADMINS", "").split(",")
    if x.strip().isdigit()
}

DB = "stats.db"
TURN_SECONDS = 30

GAMES = {
    "roulette": ("🎴 Mystery Cards", 2, 2),
    "spy": ("🕵️ Spy Game", 3, 9),
    "poison": ("☠️ Poison Threat", 2, 12),
    "ttt": ("❌ Tic-Tac-Toe", 2, 2),
    "rps": ("✊ Rock Paper Scissors", 2, 2),
    "treasure": ("🏴‍☠️ Hidden Treasure", 2, 12),
    "space": ("🚀 Space Impostor", 4, 12),
}

WORDS = [
    ("Naruto", "Sasuke"), ("Luffy", "Zoro"),
    ("Gojo", "Geto"), ("Goku", "Vegeta"),
    ("Ichigo", "Rukia"), ("Eren", "Armin"),
    ("Minato", "Kakashi"), ("Madara", "Hashirama"),
    ("Itachi", "Shisui"), ("Tanjiro", "Zenitsu"),
    ("Batman", "Superman"), ("Iron Man", "Thor"),
    ("Pizza", "Burger"), ("Coffee", "Tea"),
    ("Lion", "Tiger"), ("Cat", "Dog"),
    ("Japan", "China"), ("India", "Nepal"),
    ("Football", "Basketball"), ("Chess", "Ludo"),
    ("Doctor", "Nurse"), ("Teacher", "Professor"),
    ("Ocean", "River"), ("Sun", "Moon"),
    ("Laptop", "Computer"), ("Telegram", "WhatsApp"),
    ("Train", "Metro"), ("Car", "Bus"),
    ("Dragon", "Phoenix"), ("Vampire", "Werewolf"),
    ("King", "Queen"), ("Pirate", "Ninja"),
    ("Apple", "Pear"), ("Mango", "Papaya"),
    ("Shark", "Dolphin"), ("Eagle", "Hawk"),
    ("School", "College"), ("Hotel", "Restaurant"),
    ("Pencil", "Pen"), ("Book", "Notebook"),
    ("Winter", "Summer"), ("Rain", "Snow"),
    ("Rose", "Tulip"), ("Wolf", "Fox"),
    ("YouTube", "Netflix"), ("Android", "iOS"),
    ("Samosa", "Kachori"), ("Dosa", "Idli"),
    ("Biryani", "Pulao"), ("Airport", "Station"),
    ("Camera", "Binoculars"), ("Clock", "Watch"),
    ("Ghost", "Zombie"), ("Wizard", "Witch"),
    ("Castle", "Palace"), ("River", "Lake"),
    ("Mountain", "Hill"), ("Guitar", "Piano"),
    ("Singer", "Dancer"), ("Rocket", "Satellite"),
    ("Robot", "Android"), ("Crocodile", "Alligator"),
    ("Rabbit", "Hare"), ("Butterfly", "Moth"),
    ("Penguin", "Panda"), ("Milk", "Juice"),
    ("Cake", "Cupcake"), ("Chocolate", "Candy"),
    ("Pasta", "Noodles"), ("New York", "London"),
    ("Paris", "Rome"), ("Google", "Bing"),
    ("Instagram", "Snapchat"), ("Keyboard", "Mouse"),
    ("Fire", "Smoke"), ("Gold", "Silver"),
    ("Dream", "Nightmare"), ("Friend", "Enemy"),
    ("Day", "Night")
]

EMOJIS = [
    "😀", "😂", "🥶", "😎", "🤖", "👻",
    "🐱", "🐶", "🦊", "🐼", "🐸", "🦁",
    "🐵", "🐧", "🦄", "🐙", "🦋", "🐢",
    "🍎", "🍕", "🍔", "🍟", "🍩", "🍉",
    "⚽", "🏀", "🎮", "🎲", "🎯", "🎸",
    "🚀", "🚗", "✈️", "⚓", "🔥", "⭐"
]

games = {}
poll_wizards = {}


# =========================
# DATABASE
# =========================

def db():
    return sqlite3.connect(DB)


def init_db():
    with db() as con:
        con.execute("""
            CREATE TABLE IF NOT EXISTS users(
                user_id INTEGER PRIMARY KEY,
                name TEXT,
                played INTEGER DEFAULT 0,
                wins INTEGER DEFAULT 0
            )
        """)

        con.execute("""
            CREATE TABLE IF NOT EXISTS groups_seen(
                chat_id INTEGER PRIMARY KEY,
                title TEXT,
                type TEXT
            )
        """)

        con.execute("""
            CREATE TABLE IF NOT EXISTS polls(
                poll_id TEXT PRIMARY KEY,
                creator INTEGER,
                question TEXT,
                options TEXT,
                targets TEXT,
                closed INTEGER DEFAULT 0
            )
        """)

        con.execute("""
            CREATE TABLE IF NOT EXISTS poll_votes(
                poll_id TEXT,
                user_id INTEGER,
                option_no INTEGER,
                PRIMARY KEY(poll_id, user_id)
            )
        """)


def remember_group(chat):
    if chat and chat.type in ("group", "supergroup"):
        with db() as con:
            con.execute(
                """
                INSERT OR REPLACE INTO groups_seen
                (chat_id, title, type)
                VALUES (?, ?, ?)
                """,
                (chat.id, chat.title or str(chat.id), chat.type)
            )


# =========================
# BASIC UTILITIES
# =========================

def player_name(user):
    return user.first_name or user.username or str(user.id)


def player_ids(game):
    return list(game["players"])


def is_admin(user_id):
    return user_id in BOT_ADMINS


def game_text(game):
    names = "\n".join(
        f"{i}. {name}"
        for i, name in enumerate(game["players"].values(), 1)
    )

    maximum = GAMES[game["type"]][2]

    return (
        f"🎮 {game['title']}\n"
        f"🆔 Game ID: `{game['id']}`\n\n"
        f"👥 Players: {len(game['players'])}/{maximum}\n"
        f"{names}"
    )


async def edit_game(context, game, text, keyboard=None):
    try:
        await context.bot.edit_message_text(
            chat_id=game["chat_id"],
            message_id=game["message_id"],
            text=text,
            reply_markup=(
                InlineKeyboardMarkup(keyboard)
                if keyboard else None
            ),
            parse_mode="Markdown"
        )
    except BadRequest as exc:
        if "Message is not modified" not in str(exc):
            logging.warning("Edit failed: %s", exc)


def cancel_timer(game, key="timer"):
    task = game.get(key)

    if task and not task.done():
        task.cancel()

    game[key] = None


def lobby_keyboard(game):
    return [
        [
            InlineKeyboardButton(
                "➕ Join",
                callback_data=f"g:{game['id']}:join"
            )
        ],
        [
            InlineKeyboardButton(
                "▶️ Start Game",
                callback_data=f"g:{game['id']}:start"
            )
        ]
    ]


# =========================
# GAME FINISHING
# =========================

async def finish(context, game, text, winners=None):

    if game["phase"] == "finished":
        return

    cancel_timer(game)

    for key in (
        "setup_timers",
        "rps_timers",
        "vote_timers",
        "task_timers"
    ):
        for task in game.get(key, {}).values():
            if task and not task.done():
                task.cancel()

    game["phase"] = "finished"

    with db() as con:
        for uid, name in game["players"].items():
            con.execute(
                """
                INSERT OR IGNORE INTO users(user_id, name)
                VALUES (?, ?)
                """,
                (uid, name)
            )

            con.execute(
                """
                UPDATE users
                SET name = ?, played = played + 1
                WHERE user_id = ?
                """,
                (name, uid)
            )

            if uid in (winners or []):
                con.execute(
                    """
                    UPDATE users
                    SET wins = wins + 1
                    WHERE user_id = ?
                    """,
                    (uid,)
                )

    await edit_game(context, game, text)


# =========================
# GAME MENU
# =========================

def menu_keyboard():
    return [
        [
            InlineKeyboardButton(
                f"{title} ({minimum}-{maximum})",
                callback_data=f"choose:{key}"
            )
        ]
        for key, (title, minimum, maximum) in GAMES.items()
    ]


# =========================
# COMMANDS
# =========================

async def start(update, context):

    if update.effective_chat.type == "private":
        await update.message.reply_text(
            "🤖 VEGAPUNK CHALLENGE ARENA\n\n"
            "Use /challenge in a group to create a game.\n\n"
            "Open this private chat and press Start "
            "so I can send you secret roles and words."
        )
    else:
        remember_group(update.effective_chat)

        await update.message.reply_text(
            "🎮 Welcome to VEGAPUNK CHALLENGE ARENA!\n\n"
            "Use /challenge to choose a game."
        )


async def challenge(update, context):

    remember_group(update.effective_chat)

    if update.effective_chat.type not in ("group", "supergroup"):
        await update.message.reply_text(
            "Use /challenge inside a group."
        )
        return

    await update.message.reply_text(
        "🎮 VEGAPUNK CHALLENGE ARENA\n"
        "Choose your game:",
        reply_markup=InlineKeyboardMarkup(menu_keyboard())
    )


async def help_command(update, context):
    await update.message.reply_text(
        "🎮 CHALLENGE ARENA\n\n"
        "/challenge - Game menu\n"
        "/games - List games\n"
        "/rules - Game rules\n"
        "/players - Active games\n"
        "/profile - Your statistics\n"
        "/leaderboard - Top players\n"
        "/vote - Start voting\n\n"
        "⏰ Active selections have a 30-second deadline."
    )


async def games_command(update, context):

    text = "🎮 AVAILABLE GAMES\n\n"

    for title, minimum, maximum in GAMES.values():
        text += f"{title}\nPlayers: {minimum}-{maximum}\n\n"

    await update.message.reply_text(text)


async def rules_command(update, context):
    await update.message.reply_text(
        "📜 GAME RULES\n\n"
        "🎴 Mystery Cards: Avoid the losing card.\n\n"
        "🕵️ Spy Game: Find the player with the different word.\n\n"
        "☠️ Poison Threat: Avoid your selected poison emoji.\n\n"
        "❌ Tic-Tac-Toe: Make three symbols in a row.\n\n"
        "✊ RPS: Rock beats scissors, paper beats rock, "
        "scissors beats paper.\n\n"
        "🏴‍☠️ Hidden Treasure: Find the treasure box.\n\n"
        "🚀 Space Impostor: Crewmates identify the impostor.\n\n"
        "⏰ Missing an active 30-second turn means elimination."
    )


async def profile_command(update, context):

    uid = update.effective_user.id

    with db() as con:
        row = con.execute(
            """
            SELECT played, wins
            FROM users
            WHERE user_id = ?
            """,
            (uid,)
        ).fetchone()

    played, wins = row or (0, 0)
    rate = round(wins / played * 100) if played else 0

    await update.message.reply_text(
        f"👤 {player_name(update.effective_user)}\n\n"
        f"🎮 Games played: {played}\n"
        f"🏆 Wins: {wins}\n"
        f"📊 Win rate: {rate}%"
    )


async def leaderboard(update, context):

    with db() as con:
        rows = con.execute(
            """
            SELECT name, wins, played
            FROM users
            ORDER BY wins DESC, played DESC
            LIMIT 10
            """
        ).fetchall()

    if not rows:
        await update.message.reply_text(
            "No leaderboard records yet."
        )
        return

    text = "🏆 LEADERBOARD\n\n"

    for i, (name, wins, played) in enumerate(rows, 1):
        text += (
            f"{i}. {name}\n"
            f"   Wins: {wins} | Games: {played}\n\n"
        )

    await update.message.reply_text(text)


async def players_command(update, context):

    chat_id = update.effective_chat.id

    active = [
        game for game in games.values()
        if game["chat_id"] == chat_id
        and game["phase"] != "finished"
    ]

    if not active:
        await update.message.reply_text(
            "No active games in this group."
        )
        return

    text = "👥 ACTIVE GAMES\n\n"

    for game in active:
        text += (
            f"{game['title']}\n"
            f"Game ID: {game['id']}\n"
            f"Players: {len(game['players'])}\n\n"
        )

    await update.message.reply_text(text)


# =========================
# GAME CREATION AND JOINING
# =========================

async def choose_game(query, context, key):

    if key not in GAMES:
        await query.answer("Unknown game.", show_alert=True)
        return

    if query.message.chat.type not in ("group", "supergroup"):
        await query.answer("Use a group.", show_alert=True)
        return

    user = query.from_user
    title, minimum, maximum = GAMES[key]
    gid = secrets.token_hex(3)

    game = {
        "id": gid,
        "chat_id": query.message.chat_id,
        "message_id": query.message.message_id,
        "type": key,
        "title": title,
        "creator": user.id,
        "players": {user.id: player_name(user)},
        "phase": "lobby",
        "votes": {},
        "moves": {},
        "turn": 0,
        "used": [],
        "tasks": set(),
        "alive": [],
        "poisons": {},
        "eliminated": set(),
    }

    games[gid] = game

    await query.answer("Lobby created!")

    await edit_game(
        context,
        game,
        game_text(game) +
        f"\n\nMinimum: {minimum}\n"
        "Any joined player can start when the minimum is reached.",
        lobby_keyboard(game)
    )


async def join_game(query, context, game):

    uid = query.from_user.id

    if game["phase"] != "lobby":
        await query.answer("Lobby closed.", show_alert=True)
        return

    if uid in game["players"]:
        await query.answer("Already joined.")
        return

    minimum, maximum = GAMES[game["type"]][1:]

    if len(game["players"]) >= maximum:
        await query.answer("Game full.", show_alert=True)
        return

    game["players"][uid] = player_name(query.from_user)

    await query.answer("Joined!")

    if len(game["players"]) >= maximum:
        game["phase"] = "starting"

        await edit_game(
            context,
            game,
            game_text(game) + "\n\n🚀 Maximum reached! Starting..."
        )

        await start_game(context, game)

    else:
        await edit_game(
            context,
            game,
            game_text(game) +
            f"\n\nMinimum: {minimum}\n"
            f"Waiting for {maximum - len(game['players'])} more player(s).",
            lobby_keyboard(game)
        )


async def manual_start(query, context, game):

    uid = query.from_user.id

    if game["phase"] != "lobby":
        await query.answer(
            "This game has already started or closed.",
            show_alert=True
        )
        return

    if uid not in game["players"]:
        await query.answer(
            "Only joined players can start the game.",
            show_alert=True
        )
        return

    minimum = GAMES[game["type"]][1]

    if len(game["players"]) < minimum:
        await query.answer(
            f"At least {minimum} players are required.",
            show_alert=True
        )
        return

    game["phase"] = "starting"

    await query.answer("🚀 Starting game!")

    await edit_game(
        context,
        game,
        game_text(game) + "\n\n🚀 Game started!"
    )

    await start_game(context, game)
# =========================
# GAME START
# =========================

async def start_game(context, game):

    if game["phase"] not in ("lobby", "starting"):
        return

    game["phase"] = "starting"

    key = game["type"]
    plist = player_ids(game)

    game["alive"] = plist[:]
    game["eliminated"] = set()

    if key == "spy":

        spy = random.choice(plist)
        normal, different = random.choice(WORDS)
        failed = []

        for uid in plist:
            try:
                await context.bot.send_message(
                    uid,
                    "🕵️ SPY GAME\n\nYour secret word: " +
                    (different if uid == spy else normal)
                )
            except (Forbidden, BadRequest):
                failed.append(uid)

        if failed:
            await edit_game(
                context,
                game,
                "⚠️ Some players haven't started the bot privately.\n"
                "Every player must open the bot and press Start."
            )
            await finish(context, game, "Game cancelled: private messages unavailable.")
            return

        game["secret"] = spy
        game["phase"] = "playing"

        await edit_game(
            context,
            game,
            "🕵️ SPY GAME STARTED!\n\n"
            "Secret words sent privately.\n"
            "Discuss and use /vote when ready."
        )

    elif key == "poison":

        game["phase"] = "poison_setup"
        game["poisons"] = {}
        game["setup_out"] = set()

        for uid in plist:
            schedule_player(
                context, game, uid, "setup", "setup_timers"
            )

        await edit_game(
            context,
            game,
            "☠️ POISON THREAT\n\n"
            "Choose your poison emoji within 30 seconds.\n"
            "Missing the deadline means elimination.",
            emoji_keyboard(game, "poison")
        )

    elif key == "space":

        impostor = random.choice(plist)
        game["secret"] = impostor
        failed = []

        for uid in plist:
            role = (
                "🚨 IMPOSTOR"
                if uid == impostor
                else "🧑‍🚀 CREWMATE"
            )

            try:
                await context.bot.send_message(
                    uid,
                    f"🚀 SPACE IMPOSTOR\n\nYour role: {role}"
                )
            except (Forbidden, BadRequest):
                failed.append(uid)

        if failed:
            await edit_game(
                context,
                game,
                "⚠️ Some players haven't opened the bot privately.\n"
                "They must press Start before secret roles can be sent."
            )
            await finish(context, game, "Game cancelled: private messages unavailable.")
            return

        game["phase"] = "tasks"
        game["tasks"] = set()

        for uid in plist:
            if uid != impostor:
                schedule_player(
                    context, game, uid, "task", "task_timers"
                )

        await edit_game(
            context,
            game,
            "🚀 SPACE IMPOSTOR STARTED!\n\n"
            "Crewmates: complete your task within 30 seconds.\n"
            "Impostor: blend in or call a meeting.",
            [
                [
                    InlineKeyboardButton(
                        "🔧 Complete Task",
                        callback_data=f"g:{game['id']}:task"
                    )
                ],
                [
                    InlineKeyboardButton(
                        "🗳️ Emergency Meeting",
                        callback_data=f"g:{game['id']}:meeting"
                    )
                ]
            ]
        )

    elif key == "ttt":

        game["phase"] = "playing"
        game["board"] = [" "] * 9
        game["symbols"] = {
            plist[0]: "❌",
            plist[1]: "⭕"
        }
        game["turn"] = 0

        await show_ttt(context, game)

    elif key == "rps":

        game["phase"] = "playing"
        game["moves"] = {}

        for uid in plist:
            schedule_player(
                context, game, uid, "rps", "rps_timers"
            )

        await show_rps(context, game)

    elif key == "roulette":

        game["phase"] = "playing"
        game["danger"] = random.randint(1, 6)
        game["used"] = []
        game["turn"] = 0

        await show_cards(context, game)

    elif key == "treasure":

        game["phase"] = "playing"
        game["treasure"] = random.randint(1, 12)
        game["used"] = []
        game["turn"] = 0

        await show_treasure(context, game)


# =========================
# EMOJI GRID
# =========================

def emoji_keyboard(game, action):

    return [
        [
            InlineKeyboardButton(
                EMOJIS[r * 6 + c],
                callback_data=(
                    f"g:{game['id']}:{action}:{r * 6 + c}"
                )
            )
            for c in range(6)
        ]
        for r in range(6)
    ]


# =========================
# POISON GAME
# =========================

async def start_poison_round(context, game):

    for task in game.get("setup_timers", {}).values():
        if task and not task.done():
            task.cancel()

    alive = [
        uid for uid in player_ids(game)
        if uid in game["poisons"]
        and uid not in game["eliminated"]
    ]

    game["alive"] = alive

    if len(alive) <= 1:
        await finish(
            context,
            game,
            "☠️ Poison setup ended. Not enough players remain."
        )
        return

    game["phase"] = "playing"
    game["turn"] = 0

    await show_poison_turn(context, game)


async def show_poison_turn(context, game, prefix=""):

    alive = game["alive"]

    if len(alive) <= 1:
        await finish(
            context,
            game,
            (
                f"🏆 Winner: {game['players'][alive[0]]}"
                if alive else "No winner."
            ),
            alive
        )
        return

    game["turn"] %= len(alive)
    uid = alive[game["turn"]]

    schedule_turn(context, game, uid)

    await edit_game(
        context,
        game,
        "☠️ POISON THREAT\n"
        f"{prefix}\n\n"
        f"Current player: {game['players'][uid]}\n"
        "Choose an emoji. Avoid your poison!\n"
        "⏰ 30 seconds.",
        emoji_keyboard(game, "pick")
    )


# =========================
# MYSTERY CARDS
# =========================

async def show_cards(context, game, prefix=""):

    alive = game["alive"]

    if len(alive) <= 1:
        await finish(
            context,
            game,
            (
                f"🏆 Winner: {game['players'][alive[0]]}"
                if alive else "No winner."
            ),
            alive
        )
        return

    game["turn"] %= len(alive)
    uid = alive[game["turn"]]

    schedule_turn(context, game, uid)

    buttons = [
        InlineKeyboardButton(
            f"🎴 {i}",
            callback_data=f"g:{game['id']}:card:{i}"
        )
        for i in range(1, 7)
        if i not in game["used"]
    ]

    await edit_game(
        context,
        game,
        "🎴 MYSTERY CARDS\n"
        f"{prefix}\n\n"
        f"Turn: {game['players'][uid]}\n"
        "⏰ 30 seconds to choose.",
        [buttons[i:i + 3] for i in range(0, len(buttons), 3)]
    )


# =========================
# HIDDEN TREASURE
# =========================

async def show_treasure(context, game, prefix=""):

    alive = game["alive"]

    if len(alive) <= 1:
        await finish(
            context,
            game,
            (
                f"🏆 Winner: {game['players'][alive[0]]}"
                if alive else "No winner."
            ),
            alive
        )
        return

    game["turn"] %= len(alive)
    uid = alive[game["turn"]]

    schedule_turn(context, game, uid)

    buttons = [
        InlineKeyboardButton(
            f"📦 {i}",
            callback_data=f"g:{game['id']}:box:{i}"
        )
        for i in range(1, 13)
        if i not in game["used"]
    ]

    await edit_game(
        context,
        game,
        "🏴‍☠️ HIDDEN TREASURE\n"
        f"{prefix}\n\n"
        f"Turn: {game['players'][uid]}\n"
        "⏰ 30 seconds to choose.",
        [buttons[i:i + 4] for i in range(0, len(buttons), 4)]
    )


# =========================
# TIC TAC TOE
# =========================

async def show_ttt(context, game):

    if len(game["alive"]) < 2:
        await finish(context, game, "Tic-Tac-Toe ended.")
        return

    uid = player_ids(game)[game["turn"] % 2]

    schedule_turn(context, game, uid)

    keyboard = []

    for r in range(3):
        row = []

        for c in range(3):
            pos = r * 3 + c
            value = game["board"][pos]

            row.append(
                InlineKeyboardButton(
                    value if value.strip() else "▫️",
                    callback_data=f"g:{game['id']}:ttt:{pos}"
                )
            )

        keyboard.append(row)

    await edit_game(
        context,
        game,
        "❌ TIC-TAC-TOE\n\n"
        f"Turn: {game['players'][uid]} "
        f"({game['symbols'][uid]})\n"
        "⏰ 30 seconds.",
        keyboard
    )


def check_ttt(board, symbol):

    lines = [
        (0, 1, 2), (3, 4, 5), (6, 7, 8),
        (0, 3, 6), (1, 4, 7), (2, 5, 8),
        (0, 4, 8), (2, 4, 6)
    ]

    return any(
        all(board[i] == symbol for i in line)
        for line in lines
    )


# =========================
# ROCK PAPER SCISSORS
# =========================

async def show_rps(context, game):

    keyboard = [[
        InlineKeyboardButton(
            "✊ Rock",
            callback_data=f"g:{game['id']}:rps:rock"
        ),
        InlineKeyboardButton(
            "✋ Paper",
            callback_data=f"g:{game['id']}:rps:paper"
        ),
        InlineKeyboardButton(
            "✌️ Scissors",
            callback_data=f"g:{game['id']}:rps:scissors"
        )
    ]]

    await edit_game(
        context,
        game,
        "✊ ROCK PAPER SCISSORS\n\n"
        "Both players have 30 seconds to submit a choice.\n"
        "Choices are revealed after both submit.",
        keyboard
    )


async def resolve_rps(context, game):

    if game["phase"] == "finished":
        return

    if len(game["moves"]) < 2:
        return

    p1, p2 = player_ids(game)

    m1 = game["moves"][p1]
    m2 = game["moves"][p2]

    if m1 == "timeout" or m2 == "timeout":
        winner = p2 if m1 == "timeout" else p1

        await finish(
            context,
            game,
            f"⏰ Time expired!\n"
            f"🏆 Winner: {game['players'][winner]}",
            [winner]
        )
        return

    if m1 == m2:
        await finish(
            context,
            game,
            f"🤝 DRAW!\n"
            f"{game['players'][p1]}: {m1}\n"
            f"{game['players'][p2]}: {m2}"
        )
        return

    beats = {
        "rock": "scissors",
        "paper": "rock",
        "scissors": "paper"
    }

    winner = p1 if beats[m1] == m2 else p2

    await finish(
        context,
        game,
        "✊ RPS RESULTS\n\n"
        f"{game['players'][p1]}: {m1}\n"
        f"{game['players'][p2]}: {m2}\n\n"
        f"🏆 Winner: {game['players'][winner]}",
        [winner]
    )


# =========================
# TIMEOUT AND ELIMINATION
# =========================

async def timeout_task(
    context,
    gid,
    phase,
    marker,
    uid,
    mode
):

    try:
        await asyncio.sleep(TURN_SECONDS)

        game = games.get(gid)

        if not game or game["phase"] != phase:
            return

        if mode == "turn":

            if game.get("turn_marker") != marker:
                return

            await eliminate_player(
                context, game, uid, "⏰ Time expired"
            )

        elif mode == "setup":

            if uid in game["poisons"] or uid in game["setup_out"]:
                return

            game["setup_out"].add(uid)
            game["eliminated"].add(uid)

            if (
                len(game["poisons"]) + len(game["setup_out"])
                >= len(game["players"])
            ):
                await start_poison_round(context, game)

        elif mode == "rps":

            if uid in game["moves"]:
                return

            game["moves"][uid] = "timeout"

            if len(game["moves"]) >= 2:
                await resolve_rps(context, game)

        elif mode == "vote":

            if uid in game["votes"]:
                return

            game["votes"][uid] = None
            await maybe_resolve_vote(context, game)

        elif mode == "task":

            if uid in game["tasks"] or uid == game["secret"]:
                return

            await eliminate_player(
                context, game, uid, "⏰ Task timed out"
            )

    except asyncio.CancelledError:
        return


def schedule_turn(context, game, uid):

    cancel_timer(game)

    game["turn_marker"] = secrets.token_hex(4)

    game["timer"] = asyncio.create_task(
        timeout_task(
            context,
            game["id"],
            game["phase"],
            game["turn_marker"],
            uid,
            "turn"
        )
    )


def schedule_player(context, game, uid, mode, key):

    game.setdefault(key, {})

    old = game[key].get(uid)

    if old and not old.done():
        old.cancel()

    game[key][uid] = asyncio.create_task(
        timeout_task(
            context,
            game["id"],
            game["phase"],
            None,
            uid,
            mode
        )
    )


async def eliminate_player(context, game, uid, reason):

    if game["phase"] == "finished":
        return

    if uid not in game["players"]:
        return

    if uid in game["eliminated"]:
        return

    game["eliminated"].add(uid)

    game["alive"] = [
        p for p in game["alive"]
        if p != uid
    ]

    if len(game["alive"]) == 1:

        winner = game["alive"][0]

        await finish(
            context,
            game,
            f"🏁 GAME OVER\n\n"
            f"{reason}: {game['players'][uid]}\n"
            f"🏆 Winner: {game['players'][winner]}",
            [winner]
        )

    elif not game["alive"]:

        await finish(
            context,
            game,
            "No players remain. Game ended."
        )

    else:

        game["turn"] %= len(game["alive"])

        if game["type"] == "poison":
            await show_poison_turn(context, game, reason)

        elif game["type"] == "treasure":
            await show_treasure(context, game, reason)

        elif game["type"] == "roulette":
            await show_cards(context, game, reason)

        elif game["phase"] == "voting":
            await maybe_resolve_vote(context, game)

        else:
            await edit_game(
                context,
                game,
                f"⏰ {reason}\n"
                f"{game['players'][uid]} was eliminated."
            )
            # =========================
# VOTING SYSTEM
# =========================

async def begin_vote(context, game):

    if game["phase"] in ("finished", "voting"):
        return

    game["phase"] = "voting"
    game["votes"] = {}

    for uid in game["alive"]:
        schedule_player(
            context, game, uid, "vote", "vote_timers"
        )

    keyboard = [
        [
            InlineKeyboardButton(
                game["players"][uid],
                callback_data=f"g:{game['id']}:vote:{uid}"
            )
        ]
        for uid in game["alive"]
    ]

    await edit_game(
        context,
        game,
        "🗳️ VOTING TIME!\n\n"
        "Choose the player you suspect.\n"
        "You have 30 seconds.",
        keyboard
    )


async def maybe_resolve_vote(context, game):

    if game["phase"] != "voting":
        return

    if len(game["votes"]) < len(game["alive"]):
        return

    for task in game.get("vote_timers", {}).values():
        if task and not task.done():
            task.cancel()

    counts = Counter(
        v for v in game["votes"].values()
        if v is not None
    )

    if not counts:
        await finish(context, game, "🗳️ No votes were submitted.")
        return

    highest = max(counts.values())
    suspects = [
        uid for uid, count in counts.items()
        if count == highest
    ]

    if len(suspects) != 1:
        await finish(context, game, "🤝 Voting ended in a tie.")
        return

    eliminated = suspects[0]
    game["eliminated"].add(eliminated)
    game["alive"].remove(eliminated)

    if eliminated == game.get("secret"):
        await finish(
            context,
            game,
            f"🎉 The spy was caught!\n"
            f"🕵️ {game['players'][eliminated]} was the spy!",
            game["alive"]
        )
    else:
        await finish(
            context,
            game,
            f"❌ Wrong player!\n"
            f"{game['players'][eliminated]} was not the spy."
        )


async def vote_command(update, context):

    chat_id = update.effective_chat.id
    uid = update.effective_user.id

    game = next(
        (
            g for g in games.values()
            if g["chat_id"] == chat_id
            and g["phase"] == "playing"
            and g["type"] == "spy"
            and uid in g["players"]
        ),
        None
    )

    if not game:
        await update.message.reply_text(
            "No active Spy game found."
        )
        return

    await begin_vote(context, game)


# =========================
# GAME CALLBACK ROUTER
# =========================

async def game_callback(query, context, parts):

    gid = parts[1]
    action = parts[2]
    uid = query.from_user.id

    game = games.get(gid)

    if not game:
        await query.answer(
            "This game no longer exists.",
            show_alert=True
        )
        return

    if action == "join":
        await join_game(query, context, game)
        return

    if action == "start":
        await manual_start(query, context, game)
        return

    if uid not in game["players"]:
        await query.answer(
            "You are not a player in this game.",
            show_alert=True
        )
        return

    if game["phase"] == "finished":
        await query.answer("This game has ended.")
        return

    if action == "vote":

        if game["phase"] != "voting":
            await query.answer("Voting is not active.")
            return

        if uid in game["votes"]:
            await query.answer("You already voted.")
            return

        target = int(parts[3])

        if target not in game["alive"]:
            await query.answer("That player is unavailable.")
            return

        if target == uid:
            await query.answer(
                "You cannot vote for yourself.",
                show_alert=True
            )
            return

        game["votes"][uid] = target

        await query.answer("Vote submitted!")
        await maybe_resolve_vote(context, game)
        return

    if action == "setup":

        if game["phase"] != "poison_setup":
            await query.answer("Setup has ended.")
            return

        if uid in game["poisons"] or uid in game["setup_out"]:
            await query.answer("You already submitted.")
            return

        index = int(parts[3])
        game["poisons"][uid] = EMOJIS[index]

        task = game.get("setup_timers", {}).get(uid)

        if task and not task.done():
            task.cancel()

        await query.answer("Your poison is locked!")

        if (
            len(game["poisons"]) + len(game["setup_out"])
            >= len(game["players"])
        ):
            await start_poison_round(context, game)

        return

    if action == "pick":

        if game["phase"] != "playing":
            await query.answer("Not your turn.")
            return

        if game["alive"][game["turn"]] != uid:
            await query.answer("Wait for your turn.")
            return

        index = int(parts[3])
        chosen = EMOJIS[index]
        poison = game["poisons"].get(uid)

        if chosen == poison:
            await query.answer("☠️ You found your poison!")
            await eliminate_player(
                context, game, uid, "☠️ Poison discovered"
            )
            return

        cancel_timer(game)
        game["turn"] += 1

        await query.answer("You survived this round!")

        await show_poison_turn(
            context,
            game,
            f"✅ {game['players'][uid]} survived."
        )
        return

    if action == "card":

        if game["phase"] != "playing":
            await query.answer("Game is not active.")
            return

        if game["alive"][game["turn"]] != uid:
            await query.answer("Wait for your turn.")
            return

        choice = int(parts[3])

        if choice in game["used"]:
            await query.answer("That card is already used.")
            return

        cancel_timer(game)
        game["used"].append(choice)

        if choice == game["danger"]:
            await query.answer("💀 You picked the losing card!")
            await eliminate_player(
                context, game, uid, "💀 Mystery card"
            )
            return

        game["turn"] += 1

        await query.answer("You survived!")

        await show_cards(
            context,
            game,
            f"✅ {game['players'][uid]} survived."
        )
        return

    if action == "box":

        if game["phase"] != "playing":
            await query.answer("Game is not active.")
            return

        if game["alive"][game["turn"]] != uid:
            await query.answer("Wait for your turn.")
            return

        choice = int(parts[3])

        if choice in game["used"]:
            await query.answer("This box was already opened.")
            return

        cancel_timer(game)
        game["used"].append(choice)

        if choice == game["treasure"]:
            await query.answer("🏆 You found the treasure!")
            await finish(
                context,
                game,
                f"🏆 TREASURE FOUND!\n\n"
                f"{game['players'][uid]} wins!",
                [uid]
            )
            return

        game["turn"] += 1

        await query.answer("📦 Empty box!")

        await show_treasure(
            context,
            game,
            f"📦 {game['players'][uid]} found an empty box."
        )
        return

    if action == "ttt":

        if game["phase"] != "playing":
            await query.answer("Game is not active.")
            return

        current = player_ids(game)[game["turn"] % 2]

        if current != uid:
            await query.answer("Wait for your turn.")
            return

        pos = int(parts[3])

        if game["board"][pos].strip():
            await query.answer("That square is occupied.")
            return

        cancel_timer(game)

        symbol = game["symbols"][uid]
        game["board"][pos] = symbol

        if check_ttt(game["board"], symbol):

            await finish(
                context,
                game,
                f"🏆 {game['players'][uid]} wins Tic-Tac-Toe!",
                [uid]
            )
            return

        if all(x.strip() for x in game["board"]):
            await finish(context, game, "🤝 Tic-Tac-Toe draw!")
            return

        game["turn"] += 1
        await query.answer("Move accepted.")
        await show_ttt(context, game)
        return

    if action == "rps":

        if game["phase"] != "playing":
            await query.answer("Game is not active.")
            return

        if uid in game["moves"]:
            await query.answer("You already submitted.")
            return

        move = parts[3]

        if move not in ("rock", "paper", "scissors"):
            await query.answer("Invalid move.")
            return

        game["moves"][uid] = move

        task = game.get("rps_timers", {}).get(uid)

        if task and not task.done():
            task.cancel()

        await query.answer("Move submitted!")

        if len(game["moves"]) == 2:
            await resolve_rps(context, game)

        return

    if action == "task":

        if game["phase"] != "tasks":
            await query.answer("Tasks are not active.")
            return

        if uid == game["secret"]:
            await query.answer(
                "Impostors cannot complete crew tasks."
            )
            return

        if uid in game["tasks"]:
            await query.answer("Task already completed.")
            return

        game["tasks"].add(uid)

        task = game.get("task_timers", {}).get(uid)

        if task and not task.done():
            task.cancel()

        await query.answer("Task completed!")

        if len(game["tasks"]) == len(game["alive"]) - 1:
            await finish(
                context,
                game,
                "🎉 All crew tasks completed!\n"
                "The crew wins!",
                [
                    p for p in game["alive"]
                    if p != game["secret"]
                ]
            )
        else:
            await edit_game(
                context,
                game,
                f"🔧 Task completed by {game['players'][uid]}.\n"
                f"Completed: {len(game['tasks'])}"
            )

        return

    if action == "meeting":

        if game["phase"] != "tasks":
            await query.answer("Meeting unavailable.")
            return

        await query.answer("Emergency meeting called!")
        await begin_vote(context, game)
        return

    await query.answer("Unknown game action.")


# =========================
# ADMIN POLL SYSTEM
# =========================

async def adminpoll_command(update, context):

    uid = update.effective_user.id

    if not is_admin(uid):
        await update.message.reply_text("Admins only.")
        return

    poll_wizards[uid] = {
        "step": "question",
        "question": "",
        "options": [],
        "targets": []
    }

    await update.message.reply_text(
        "📊 ADMIN POLL CREATOR\n\n"
        "Send the poll question."
    )


async def adminpoll_text(update, context):

    uid = update.effective_user.id

    if uid not in poll_wizards:
        return

    wizard = poll_wizards[uid]
    message = update.message.text.strip()

    if not message:
        return

    if wizard["step"] == "question":

        wizard["question"] = message
        wizard["step"] = "options"

        await update.message.reply_text(
            "Send your first poll option.\n"
            "Send each option in a separate message.\n"
            "Use /doneoptions when finished."
        )
        return

    if wizard["step"] == "options":

        if len(wizard["options"]) >= 10:
            await update.message.reply_text(
                "Maximum 10 options allowed. Use /doneoptions."
            )
            return

        wizard["options"].append(message)

        await update.message.reply_text(
            f"Option added: {message}\n"
            f"Total options: {len(wizard['options'])}"
        )


async def doneoptions_command(update, context):

    uid = update.effective_user.id

    if not is_admin(uid) or uid not in poll_wizards:
        await update.message.reply_text("No active poll creation.")
        return

    wizard = poll_wizards[uid]

    if wizard["step"] != "options":
        await update.message.reply_text("Invalid poll step.")
        return

    if len(wizard["options"]) < 2:
        await update.message.reply_text(
            "Add at least two options first."
        )
        return

    conn = sqlite3.connect(DB)
    cur = conn.cursor()

    cur.execute(
        "SELECT chat_id, title FROM groups_seen"
    )
    groups = cur.fetchall()
    conn.close()

    if not groups:
        await update.message.reply_text(
            "No groups have been recorded yet."
        )
        return

    wizard["step"] = "targets"

    keyboard = [
        [
            InlineKeyboardButton(
                f"☑️ {title}",
                callback_data=f"polladmin:toggle:{chat_id}"
            )
        ]
        for chat_id, title in groups
    ]

    keyboard.append([
        InlineKeyboardButton(
            "🚀 Send Poll",
            callback_data="polladmin:send"
        )
    ])

    await update.message.reply_text(
        "Choose the groups where this poll should be sent.\n"
        "Tap a group to select or deselect it.",
        reply_markup=InlineKeyboardMarkup(keyboard)
    )


async def send_admin_poll(query, context):

    uid = query.from_user.id

    if not is_admin(uid) or uid not in poll_wizards:
        await query.answer("Admins only.", show_alert=True)
        return

    wizard = poll_wizards[uid]

    if wizard["step"] != "targets":
        await query.answer("Poll setup expired.")
        return

    if not wizard["targets"]:
        await query.answer(
            "Select at least one group.",
            show_alert=True
        )
        return

    conn = sqlite3.connect(DB)
    cur = conn.cursor()

    cur.execute(
        """
        INSERT INTO polls
        (creator, question, options, targets, closed)
        VALUES (?, ?, ?, ?, 0)
        """,
        (
            uid,
            wizard["question"],
            json.dumps(wizard["options"]),
            json.dumps(wizard["targets"])
        )
    )

    poll_id = cur.lastrowid
    conn.commit()
    conn.close()

    keyboard = [
        [
            InlineKeyboardButton(
                option,
                callback_data=f"pollvote:{poll_id}:{i}"
            )
        ]
        for i, option in enumerate(wizard["options"])
    ]

    sent = 0

    for chat_id in wizard["targets"]:

        try:
            await context.bot.send_message(
                chat_id,
                f"📊 POLL #{poll_id}\n\n"
                f"{wizard['question']}",
                reply_markup=InlineKeyboardMarkup(keyboard)
            )
            sent += 1

        except (Forbidden, BadRequest):
            continue

    del poll_wizards[uid]

    await query.edit_message_text(
        f"✅ Poll #{poll_id} created.\n"
        f"Sent successfully to {sent} groups."
    )


async def poll_vote_callback(query, context, parts):

    poll_id = int(parts[1])
    option_no = int(parts[2])
    uid = query.from_user.id

    conn = sqlite3.connect(DB)
    cur = conn.cursor()

    cur.execute(
        "SELECT options, closed FROM polls WHERE poll_id=?",
        (poll_id,)
    )
    result = cur.fetchone()

    if not result:
        conn.close()
        await query.answer("Poll not found.")
        return

    options = json.loads(result[0])
    closed = result[1]

    if closed:
        conn.close()
        await query.answer("This poll is closed.")
        return

    if option_no < 0 or option_no >= len(options):
        conn.close()
        await query.answer("Invalid option.")
        return

    cur.execute(
        """
        INSERT INTO poll_votes
        (poll_id, user_id, option_no)
        VALUES (?, ?, ?)
        ON CONFLICT(poll_id, user_id)
        DO UPDATE SET option_no=excluded.option_no
        """,
        (poll_id, uid, option_no)
    )

    conn.commit()
    conn.close()

    await query.answer("Your vote has been recorded!")


async def pollresults_command(update, context):

    if not is_admin(update.effective_user.id):
        await update.message.reply_text("Admins only.")
        return

    if not context.args:
        await update.message.reply_text(
            "Usage: /pollresults POLL_ID"
        )
        return

    try:
        poll_id = int(context.args[0])
    except ValueError:
        await update.message.reply_text("Invalid poll ID.")
        return

    conn = sqlite3.connect(DB)
    cur = conn.cursor()

    cur.execute(
        "SELECT question, options, closed FROM polls WHERE poll_id=?",
        (poll_id,)
    )
    poll = cur.fetchone()

    if not poll:
        conn.close()
        await update.message.reply_text("Poll not found.")
        return

    question, raw_options, closed = poll
    options = json.loads(raw_options)

    cur.execute(
        """
        SELECT option_no, COUNT(*)
        FROM poll_votes
        WHERE poll_id=?
        GROUP BY option_no
        """,
        (poll_id,)
    )

    counts = dict(cur.fetchall())
    conn.close()

    total = sum(counts.values())

    lines = [
        f"📊 POLL #{poll_id}",
        question,
        "",
        f"Total votes: {total}",
        f"Status: {'Closed' if closed else 'Open'}",
        ""
    ]

    for i, option in enumerate(options):
        lines.append(
            f"{i + 1}. {option}: {counts.get(i, 0)} votes"
        )

    await update.message.reply_text("\n".join(lines))


async def closepoll_command(update, context):

    if not is_admin(update.effective_user.id):
        await update.message.reply_text("Admins only.")
        return

    if not context.args:
        await update.message.reply_text(
            "Usage: /closepoll POLL_ID"
        )
        return

    try:
        poll_id = int(context.args[0])
    except ValueError:
        await update.message.reply_text("Invalid poll ID.")
        return

    conn = sqlite3.connect(DB)
    cur = conn.cursor()

    cur.execute(
        "UPDATE polls SET closed=1 WHERE poll_id=?",
        (poll_id,)
    )

    changed = cur.rowcount
    conn.commit()
    conn.close()

    await update.message.reply_text(
        "✅ Poll closed."
        if changed else "Poll not found."
    )


# =========================
# ADMIN COMMANDS
# =========================

async def adminhelp_command(update, context):

    if not is_admin(update.effective_user.id):
        await update.message.reply_text("Admins only.")
        return

    await update.message.reply_text(
        "🛠️ ADMIN COMMANDS\n\n"
        "/adminpoll - Create a group poll\n"
        "/doneoptions - Finish adding poll options\n"
        "/pollresults ID - View poll results\n"
        "/closepoll ID - Close a poll\n"
        "/cancel ID - Cancel a game"
    )


async def cancel_command(update, context):

    if not is_admin(update.effective_user.id):
        await update.message.reply_text("Admins only.")
        return

    if not context.args:
        await update.message.reply_text(
            "Usage: /cancel GAME_ID"
        )
        return

    gid = context.args[0]
    game = games.get(gid)

    if not game:
        await update.message.reply_text("Game not found.")
        return

    await finish(
        context,
        game,
        "🛑 Game cancelled by an administrator."
    )

    await update.message.reply_text("Game cancelled.")


# =========================
# MAIN CALLBACK ROUTER
# =========================

async def callbacks(update, context):

    query = update.callback_query
    data = query.data or ""

    try:
        if data.startswith("choose:"):
            key = data.split(":", 1)[1]
            await choose_game(query, context, key)
            return

        if data.startswith("g:"):
            parts = data.split(":")
            await game_callback(query, context, parts)
            return

        if data.startswith("pollvote:"):
            parts = data.split(":")
            await poll_vote_callback(query, context, parts)
            return

        if data.startswith("polladmin:toggle:"):

            if not is_admin(query.from_user.id):
                await query.answer("Admins only.")
                return

            chat_id = int(data.split(":")[2])
            wizard = poll_wizards.get(query.from_user.id)

            if not wizard:
                await query.answer("Poll setup expired.")
                return

            if chat_id in wizard["targets"]:
                wizard["targets"].remove(chat_id)
            else:
                wizard["targets"].append(chat_id)

            await query.answer(
                "Selection updated."
            )
            return

        if data == "polladmin:send":
            await send_admin_poll(query, context)
            return

        await query.answer("Unknown button.")

    except (ValueError, IndexError):
        await query.answer("Invalid button data.")
    except Exception:
        logging.exception("Callback error")
        await query.answer(
            "Something went wrong.",
            show_alert=True
        )


# =========================
# ERROR HANDLER
# =========================

async def error_handler(update, context):

    logging.exception(
        "Telegram bot error:",
        exc_info=context.error
    )


# =========================
# BOT COMMAND MENU
# =========================

async def post_init(application):

    public_commands = [
        BotCommand("start", "Start the bot"),
        BotCommand("challenge", "Create a game"),
        BotCommand("games", "View available games"),
        BotCommand("help", "Help"),
        BotCommand("rules", "Game rules"),
        BotCommand("profile", "View your profile"),
        BotCommand("leaderboard", "View leaderboard"),
        BotCommand("players", "View players"),
        BotCommand("vote", "Start Spy voting")
    ]

    admin_commands = public_commands + [
        BotCommand("adminpoll", "Create an admin poll"),
        BotCommand("doneoptions", "Finish poll options"),
        BotCommand("pollresults", "View poll results"),
        BotCommand("closepoll", "Close a poll"),
        BotCommand("adminhelp", "Admin commands"),
        BotCommand("cancel", "Cancel a game")
    ]

    await application.bot.set_my_commands(
        public_commands,
        scope=BotCommandScopeDefault()
    )

    for admin_id in BOT_ADMINS:
        try:
            await application.bot.set_my_commands(
                admin_commands,
                scope=BotCommandScopeChat(chat_id=admin_id)
            )
        except Exception:
            logging.exception(
                "Could not set admin commands for %s",
                admin_id
            )


# =========================
# BOT STARTUP
# =========================

def main():

    if not TOKEN:
        raise RuntimeError(
            "BOT_TOKEN environment variable is missing."
        )

    init_db()

    application = (
        Application.builder()
        .token(TOKEN)
        .post_init(post_init)
        .build()
    )

    application.add_handler(
        CommandHandler("start", start)
    )

    application.add_handler(
        CommandHandler("challenge", challenge)
    )

    application.add_handler(
        CommandHandler("help", help_command)
    )

    application.add_handler(
        CommandHandler("games", games_command)
    )

    application.add_handler(
        CommandHandler("rules", rules_command)
    )

    application.add_handler(
        CommandHandler("profile", profile_command)
    )

    application.add_handler(
        CommandHandler("leaderboard", leaderboard)
    )

    application.add_handler(
        CommandHandler("players", players_command)
    )

    application.add_handler(
        CommandHandler("vote", vote_command)
    )

    application.add_handler(
        CommandHandler("adminpoll", adminpoll_command)
    )

    application.add_handler(
        CommandHandler("doneoptions", doneoptions_command)
    )

    application.add_handler(
        CommandHandler("pollresults", pollresults_command)
    )

    application.add_handler(
        CommandHandler("closepoll", closepoll_command)
    )

    application.add_handler(
        CommandHandler("adminhelp", adminhelp_command)
    )

    application.add_handler(
        CommandHandler("cancel", cancel_command)
    )

    application.add_handler(
        CallbackQueryHandler(callbacks)
    )

    application.add_handler(
        MessageHandler(
            filters.TEXT & ~filters.COMMAND,
            adminpoll_text
        )
    )

    application.add_error_handler(error_handler)

    logging.info("Game bot is starting...")

    application.run_polling(
        allowed_updates=Update.ALL_TYPES
    )


if __name__ == "__main__":
    main()
