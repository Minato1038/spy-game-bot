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
    ("Naruto", "Sasuke"),
    ("Luffy", "Zoro"),
    ("Gojo", "Geto"),
    ("Goku", "Vegeta"),
    ("Ichigo", "Rukia"),
    ("Eren", "Armin"),
    ("Minato", "Kakashi"),
    ("Madara", "Hashirama"),
    ("Itachi", "Shisui"),
    ("Tanjiro", "Zenitsu"),
    ("Batman", "Superman"),
    ("Iron Man", "Thor"),
    ("Pizza", "Burger"),
    ("Coffee", "Tea"),
    ("Lion", "Tiger"),
    ("Cat", "Dog"),
    ("Japan", "China"),
    ("India", "Nepal"),
    ("Football", "Basketball"),
    ("Chess", "Ludo"),
    ("Doctor", "Nurse"),
    ("Teacher", "Professor"),
    ("Ocean", "River"),
    ("Sun", "Moon"),
    ("Laptop", "Computer"),
    ("Telegram", "WhatsApp"),
    ("Train", "Metro"),
    ("Car", "Bus"),
    ("Dragon", "Phoenix"),
    ("Vampire", "Werewolf"),
    ("King", "Queen"),
    ("Pirate", "Ninja"),
    ("Apple", "Pear"),
    ("Mango", "Papaya"),
    ("Shark", "Dolphin"),
    ("Eagle", "Hawk"),
    ("School", "College"),
    ("Hotel", "Restaurant"),
    ("Pencil", "Pen"),
    ("Book", "Notebook"),
    ("Winter", "Summer"),
    ("Rain", "Snow"),
    ("Rose", "Tulip"),
    ("Wolf", "Fox"),
    ("YouTube", "Netflix"),
    ("Android", "iOS"),
    ("Samosa", "Kachori"),
    ("Dosa", "Idli"),
    ("Biryani", "Pulao"),
    ("Airport", "Station"),
    ("Camera", "Binoculars"),
    ("Clock", "Watch"),
    ("Ghost", "Zombie"),
    ("Wizard", "Witch"),
    ("Castle", "Palace"),
    ("River", "Lake"),
    ("Mountain", "Hill"),
    ("Guitar", "Piano"),
    ("Singer", "Dancer"),
    ("Rocket", "Satellite"),
    ("Robot", "Android"),
    ("Crocodile", "Alligator"),
    ("Rabbit", "Hare"),
    ("Butterfly", "Moth"),
    ("Penguin", "Panda"),
    ("Milk", "Juice"),
    ("Cake", "Cupcake"),
    ("Chocolate", "Candy"),
    ("Pasta", "Noodles"),
    ("New York", "London"),
    ("Paris", "Rome"),
    ("Google", "Bing"),
    ("Instagram", "Snapchat"),
    ("Keyboard", "Mouse"),
    ("Fire", "Smoke"),
    ("Gold", "Silver"),
    ("Dream", "Nightmare"),
    ("Friend", "Enemy"),
    ("Day", "Night"),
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
        text += (
            f"{title}\n"
            f"Players: {minimum}-{maximum}\n\n"
        )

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
        f"Waiting for MAXIMUM {maximum} players.",
        [[
            InlineKeyboardButton(
                "➕ Join",
                callback_data=f"g:{gid}:join"
            )
        ]]
    )


async def join_game(query, context, game):

    uid = query.from_user.id

    if game["phase"] != "lobby":
        await query.answer("Lobby closed.", show_alert=True)
        return

    if uid in game["players"]:
        await query.answer("Already joined.")
        return

    maximum = GAMES[game["type"]][2]

    if len(game["players"]) >= maximum:
        await query.answer("Game full.", show_alert=True)
        return

    game["players"][uid] = player_name(query.from_user)

    await query.answer("Joined!")

    if len(game["players"]) == maximum:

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
            f"\n\nWaiting for {maximum - len(game['players'])} more player(s).",
            [[
                InlineKeyboardButton(
                    "➕ Join",
                    callback_data=f"g:{game['id']}:join"
                )
            ]]
        )


# =========================
# GAME START
# =========================

async def start_game(context, game):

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
            game["phase"] = "dm_error"

            await edit_game(
                context,
                game,
                "⚠️ Some players haven't started the bot privately.\n\n"
                "Every player must open the bot and press Start "
                "before secret words can be sent."
            )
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
                context,
                game,
                uid,
                "setup",
                "setup_timers"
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
            game["phase"] = "dm_error"

            await edit_game(
                context,
                game,
                "⚠️ Some players haven't opened the bot privately.\n"
                "They must press Start before secret roles can be sent."
            )
            return

        game["phase"] = "tasks"
        game["tasks"] = set()

        for uid in plist:
            if uid != impostor:
                schedule_player(
                    context,
                    game,
                    uid,
                    "task",
                    "task_timers"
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
                context,
                game,
                uid,
                "rps",
                "rps_timers"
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
        (0, 1, 2),
        (3, 4, 5),
        (6, 7, 8),
        (0, 3, 6),
        (1, 4, 7),
        (2, 5, 8),
        (0, 4, 8),
        (2, 4, 6)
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
                context,
                game,
                uid,
                "⏰ Time expired"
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
                context,
                game,
                uid,
                "⏰ Task timed out"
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
# SPY AND SPACE VOTING
# =========================

async def begin_vote(context, game):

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
        "🗳️ VOTING PHASE\n\n"
        "Vote for the suspected impostor.\n"
        "You have 30 seconds.",
        keyboard
    )


async def vote_command(update, context):

    chat_id = update.effective_chat.id

    candidates = [
        g for g in games.values()
        if g["chat_id"] == chat_id
        and g["phase"] == "playing"
        and g["type"] in ("spy", "space")
    ]

    if not candidates:
        await update.message.reply_text(
            "No Spy or Space game is ready for voting."
        )
        return

    await begin_vote(context, candidates[-1])


async def maybe_resolve_vote(context, game):

    if game["phase"] != "voting":
        return

    if len(game["votes"]) < len(game["alive"]):
        return

    for task in game.get("vote_timers", {}).values():
        if task and not task.done():
            task.cancel()

    valid_votes = [
        target for target in game["votes"].values()
        if target is not None
    ]

    if not valid_votes:
        await finish(context, game, "No valid votes. Game ended.")
        return

    counts = Counter(valid_votes)
    highest = max(counts.values())

    leaders = [
        uid for uid, count in counts.items()
        if count == highest
    ]

    if len(leaders) != 1:
        await finish(context, game, "🤝 Voting tied!")
        return

    accused = leaders[0]
    correct = accused == game.get("secret")

    if game["type"] == "spy":

        if correct:
            winners = [
                uid for uid in game["players"]
                if uid != game["secret"]
            ]

            await finish(
                context,
                game,
                "🕵️ SPY CAUGHT!\n\n"
                f"Spy: {game['players'][accused]}\n"
                "🏆 The crew wins!",
                winners
            )

        else:
            spy = game["secret"]

            await finish(
                context,
                game,
                "❌ WRONG VOTE!\n\n"
                f"{game['players'][accused]} was innocent.\n"
                f"🕵️ Spy wins: {game['players'][spy]}",
                [spy]
            )

    elif game["type"] == "space":

        if correct:
            winners = [
                uid for uid in game["players"]
                if uid != game["secret"]
            ]

            await finish(
                context,
                game,
                "🚀 IMPOSTOR EXPOSED!\n\n"
                f"{game['players'][accused]} was the impostor.\n"
                "🏆 Crewmates win!",
                winners
            )

        else:
            impostor = game["secret"]

            await finish(
                context,
                game,
                "❌ WRONG PERSON EJECTED!\n\n"
                f"{game['players'][accused]} was innocent.\n"
                f"🚨 Impostor wins: {game['players'][impostor]}",
                [impostor]
            )


# =========================
# GAME CALLBACK HANDLER
# =========================

async def game_callback(query, context, parts):

    gid = parts[1]
    action = parts[2]

    game = games.get(gid)

    if not game:
        await query.answer("Game not found.", show_alert=True)
        return

    uid = query.from_user.id

    if action == "join":
        await join_game(query, context, game)
        return

    if uid not in game["players"]:
        await query.answer("You are not in this game.", show_alert=True)
        return

    if game["phase"] == "finished":
        await query.answer("Game ended.", show_alert=True)
        return

    if action == "poison":

        if game["phase"] != "poison_setup":
            await query.answer("Setup ended.", show_alert=True)
            return

        if uid in game["poisons"]:
            await query.answer("Already selected.", show_alert=True)
            return

        index = int(parts[3])
        game["poisons"][uid] = index

        task = game.get("setup_timers", {}).get(uid)
        if task and not task.done():
            task.cancel()

        await query.answer("Poison selected.")

        done = (
            len(game["poisons"]) + len(game["setup_out"])
        )

        if done >= len(game["players"]):
            await start_poison_round(context, game)
        else:
            await edit_game(
                context,
                game,
                "☠️ POISON SETUP\n\n"
                f"Choices received: {done}/{len(game['players'])}\n"
                "Waiting for the remaining players."
            )

        return

    if action == "pick":

        if game["phase"] != "playing":
            await query.answer("Not active.", show_alert=True)
            return

        alive = game["alive"]
        current = alive[game["turn"] % len(alive)]

        if uid != current:
            await query.answer("Not your turn.", show_alert=True)
            return

        index = int(parts[3])

        cancel_timer(game)

        if game["poisons"].get(uid) == index:

            await query.answer("☠️ Poison selected!")

            await eliminate_player(
                context,
                game,
                uid,
                "☠️ Chose their poison"
            )

        else:

            await query.answer("Safe choice!")

            game["turn"] = (
                game["turn"] + 1
            ) % len(game["alive"])

            await show_poison_turn(
                context,
                game,
                f"✅ {game['players'][uid]} survived."
            )

        return

    if action == "card":

        if game["phase"] != "playing":
            await query.answer("Not active.")
            return

        current = game["alive"][game["turn"] % len(game["alive"])]

        if uid != current:
            await query.answer("Not your turn.", show_alert=True)
            return

        number = int(parts[3])

        if number in game["used"]:
            await query.answer("Already selected.")
            return

        game["used"].append(number)
        cancel_timer(game)

        if number == game["danger"]:

            await query.answer("💥 Losing card!")

            await eliminate_player(
                context,
                game,
                uid,
                "💥 Found the losing card"
            )

        else:

            await query.answer("Safe card!")

            game["turn"] = (
                game["turn"] + 1
            ) % len(game["alive"])

            await show_cards(
                context,
                game,
                f"✅ {game['players'][uid]} survived."
            )

        return

    if action == "box":

        if game["phase"] != "playing":
            await query.answer("Not active.")
            return

        current = game["alive"][game["turn"] % len(game["alive"])]

        if uid != current:
            await query.answer("Not your turn.", show_alert=True)
            return

        number = int(parts[3])

        if number in game["used"]:
            await query.answer("Already opened.")
            return

        game["used"].append(number)
        cancel_timer(game)

        if number == game["treasure"]:

            await query.answer("🏆 Treasure found!")

            await finish(
                context,
                game,
                f"🏴‍☠️ TREASURE FOUND!\n\n"
                f"🏆 Winner: {game['players'][uid]}",
                [uid]
            )

        else:

            await query.answer("Empty box!")

            game["turn"] = (
                game["turn"] + 1
            ) % len(game["alive"])

            await show_treasure(
                context,
                game,
                f"📦 {game['players'][uid]} found an empty box."
            )

        return

    if action == "ttt":

        if game["phase"] != "playing":
            await query.answer("Not active.")
            return

        current = player_ids(game)[game["turn"] % 2]

        if uid != current:
            await query.answer("Not your turn.", show_alert=True)
            return

        pos = int(parts[3])

        if game["board"][pos].strip():
            await query.answer("Cell already occupied.")
            return

        cancel_timer(game)

        symbol = game["symbols"][uid]
        game["board"][pos] = symbol

        if check_ttt(game["board"], symbol):

            await finish(
                context,
                game,
                f"🏆 {game['players'][uid]} wins!",
                [uid]
            )

        elif all(x.strip() for x in game["board"]):

            await finish(context, game, "🤝 Tic-Tac-Toe draw!")

        else:

            game["turn"] = 1 - game["turn"]
            await query.answer("Move saved.")
            await show_ttt(context, game)

        return

    if action == "rps":

        if game["phase"] != "playing":
            await query.answer("Not active.")
            return

        if uid in game["moves"]:
            await query.answer("Already selected.")
            return

        move = parts[3]

        if move not in ("rock", "paper", "scissors"):
            await query.answer("Invalid move.")
            return

        game["moves"][uid] = move

        task = game.get("rps_timers", {}).get(uid)
        if task and not task.done():
            task.cancel()

        await query.answer("Choice saved.")

        if len(game["moves"]) == 2:
            await resolve_rps(context, game)
        else:
            await edit_game(
                context,
                game,
                "✊ ROCK PAPER SCISSORS\n\n"
                "One player has submitted their choice.\n"
                "Waiting for the other player."
            )

        return

    if action == "task":

        if game["phase"] != "tasks":
            await query.answer("Tasks are closed.")
            return

        if uid == game["secret"]:
            await query.answer("Impostor cannot complete crew tasks.")
            return

        if uid in game["tasks"]:
            await query.answer("Already completed.")
            return

        game["tasks"].add(uid)

        task = game.get("task_timers", {}).get(uid)
        if task and not task.done():
            task.cancel()

        await query.answer("Task completed!")

        crew = [
            p for p in game["players"]
            if p != game["secret"]
        ]

        if all(p in game["tasks"] for p in crew):

            await finish(
                context,
                game,
                "🎉 ALL TASKS COMPLETED!\n"
                f"🏆 Crewmates win!",
                crew
            )

        else:

            await edit_game(
                context,
                game,
                "🚀 SPACE IMPOSTOR\n\n"
                f"Tasks completed: {len(game['tasks'])}/{len(crew)}",
                [[
                    InlineKeyboardButton(
                        "🗳️ Emergency Meeting",
                        callback_data=f"g:{gid}:meeting"
                    )
                ]]
            )

        return

    if action == "meeting":

        if game["phase"] != "tasks":
            await query.answer("Meeting unavailable.")
            return

        await query.answer("Meeting called!")
        await begin_vote(context, game)
        return

    if action == "vote":

        if game["phase"] != "voting":
            await query.answer("Voting closed.")
            return

        if uid in game["votes"]:
            await query.answer("Already voted.")
            return

        target = int(parts[3])

        if target not in game["alive"]:
            await query.answer("Invalid target.")
            return

        game["votes"][uid] = target

        task = game.get("vote_timers", {}).get(uid)
        if task and not task.done():
            task.cancel()

        await query.answer("Vote recorded.")

        await maybe_resolve_vote(context, game)
        return


# =========================
# ADMIN POLLS
# =========================

async def adminhelp(update, context):

    if not is_admin(update.effective_user.id):
        return

    await update.message.reply_text(
        "🛠️ ADMIN COMMANDS\n\n"
        "/adminpoll - Create a poll\n"
        "/doneoptions - Finish options\n"
        "/pollresults POLL_ID - View results\n"
        "/closepoll POLL_ID - Close poll\n"
        "/adminhelp - Admin help\n"
        "/cancel GAME_ID - Cancel game"
    )


async def adminpoll(update, context):

    uid = update.effective_user.id

    if not is_admin(uid):
        return

    poll_wizards[uid] = {
        "step": "question",
        "question": "",
        "options": [],
        "selected": set()
    }

    await update.message.reply_text(
        "📊 Send your poll question."
    )


async def adminpoll_text(update, context):

    uid = update.effective_user.id

    if not is_admin(uid) or uid not in poll_wizards:
        return

    wizard = poll_wizards[uid]
    value = update.message.text.strip()

    if wizard["step"] == "question":

        wizard["question"] = value
        wizard["step"] = "options"

        await update.message.reply_text(
            "Send options one by one.\n"
            "Minimum 2, maximum 10.\n"
            "Use /doneoptions when finished."
        )

    elif wizard["step"] == "options":

        if len(wizard["options"]) >= 10:
            await update.message.reply_text(
                "Maximum 10 options."
            )
            return

        wizard["options"].append(value)

        await update.message.reply_text(
            f"Option saved: {len(wizard['options'])}/10"
        )


async def doneoptions(update, context):

    uid = update.effective_user.id

    if not is_admin(uid):
        return

    wizard = poll_wizards.get(uid)

    if not wizard or wizard["step"] != "options":
        await update.message.reply_text(
            "Start with /adminpoll."
        )
        return

    if len(wizard["options"]) < 2:
        await update.message.reply_text(
            "Add at least 2 options."
        )
        return

    with db() as con:
        groups = con.execute(
            "SELECT chat_id,title FROM groups_seen ORDER BY title"
        ).fetchall()

    if not groups:
        await update.message.reply_text(
            "No groups recorded. Use /start or /challenge "
            "in a group first."
        )
        return

    wizard["step"] = "groups"

    keyboard = [
        [
            InlineKeyboardButton(
                f"☐ {title}",
                callback_data=f"polladmin:toggle:{chat_id}"
            )
        ]
        for chat_id, title in groups
    ]

    keyboard.append([
        InlineKeyboardButton(
            "📨 Send Poll",
            callback_data="polladmin:send"
        )
    ])

    await update.message.reply_text(
        "Choose the groups for this poll:",
        reply_markup=InlineKeyboardMarkup(keyboard)
    )


async def poll_admin_callback(query, context, parts):

    uid = query.from_user.id

    if not is_admin(uid):
        await query.answer("Admin only.", show_alert=True)
        return

    wizard = poll_wizards.get(uid)

    if not wizard or wizard["step"] != "groups":
        await query.answer("Poll setup expired.", show_alert=True)
        return

    action = parts[1]

    if action == "toggle":

        chat_id = int(parts[2])

        if chat_id in wizard["selected"]:
            wizard["selected"].remove(chat_id)
        else:
            wizard["selected"].add(chat_id)

        with db() as con:
            groups = con.execute(
                "SELECT chat_id,title FROM groups_seen ORDER BY title"
            ).fetchall()

        keyboard = []

        for group_id, title in groups:

            mark = (
                "☑️" if group_id in wizard["selected"] else "☐"
            )

            keyboard.append([
                InlineKeyboardButton(
                    f"{mark} {title}",
                    callback_data=f"polladmin:toggle:{group_id}"
                )
            ])

        keyboard.append([
            InlineKeyboardButton(
                "📨 Send Poll",
                callback_data="polladmin:send"
            )
        ])

        await query.edit_message_reply_markup(
            reply_markup=InlineKeyboardMarkup(keyboard)
        )

        await query.answer("Updated.")
        return

    if action == "send":

        if not wizard["selected"]:
            await query.answer(
                "Select at least one group.",
                show_alert=True
            )
            return

        poll_id = secrets.token_hex(3)

        options = wizard["options"]
        targets = list(wizard["selected"])

        with db() as con:
            con.execute(
                """
                INSERT INTO polls(
                    poll_id, creator, question, options, targets, closed
                )
                VALUES (?, ?, ?, ?, ?, 0)
                """,
                (
                    poll_id,
                    uid,
                    wizard["question"],
                    json.dumps(options),
                    json.dumps(targets)
                )
            )

        sent = 0

        for chat_id in targets:

            keyboard = [
                [
                    InlineKeyboardButton(
                        option,
                        callback_data=f"pollvote:{poll_id}:{i}"
                    )
                ]
                for i, option in enumerate(options)
            ]

            try:
                await context.bot.send_message(
                    chat_id=chat_id,
                    text=(
                        f"📊 POLL\n\n"
                        f"{wizard['question']}\n\n"
                        f"Poll ID: {poll_id}"
                    ),
                    reply_markup=InlineKeyboardMarkup(keyboard)
                )

                sent += 1

            except Exception as exc:
                logging.warning(
                    "Poll delivery failed to %s: %s",
                    chat_id,
                    exc
                )

        del poll_wizards[uid]

        await query.edit_message_text(
            f"✅ Poll created!\n"
            f"Poll ID: {poll_id}\n"
            f"Sent to {sent}/{len(targets)} groups."
        )

        await query.answer()
        return


async def poll_vote_callback(query, context, parts):

    poll_id = parts[1]
    option_no = int(parts[2])
    uid = query.from_user.id
    chat_id = query.message.chat_id

    with db() as con:

        row = con.execute(
            """
            SELECT options, targets, closed
            FROM polls
            WHERE poll_id = ?
            """,
            (poll_id,)
        ).fetchone()

        if not row:
            await query.answer("Poll not found.", show_alert=True)
            return

        options_json, targets_json, closed = row

        options = json.loads(options_json)
        targets = json.loads(targets_json)

        if closed:
            await query.answer("Poll closed.", show_alert=True)
            return

        if chat_id not in targets:
            await query.answer("This poll is not active here.", show_alert=True)
            return

        if option_no < 0 or option_no >= len(options):
            await query.answer("Invalid option.", show_alert=True)
            return

        con.execute(
            """
            INSERT INTO poll_votes(poll_id,user_id,option_no)
            VALUES(?,?,?)
            ON CONFLICT(poll_id,user_id)
            DO UPDATE SET option_no=excluded.option_no
            """,
            (poll_id, uid, option_no)
        )

    await query.answer(
        f"Vote saved: {options[option_no]}"
    )


async def pollresults(update, context):

    if not is_admin(update.effective_user.id):
        return

    if not context.args:
        await update.message.reply_text(
            "Usage: /pollresults POLL_ID"
        )
        return

    poll_id = context.args[0]

    with db() as con:

        poll = con.execute(
            """
            SELECT question, options, closed
            FROM polls
            WHERE poll_id = ?
            """,
            (poll_id,)
        ).fetchone()

        votes = con.execute(
            """
            SELECT option_no, COUNT(*)
            FROM poll_votes
            WHERE poll_id = ?
            GROUP BY option_no
            """,
            (poll_id,)
        ).fetchall()

    if not poll:
        await update.message.reply_text("Poll not found.")
        return

    question, options_json, closed = poll
    options = json.loads(options_json)

    counts = dict(votes)
    total = sum(counts.values())

    text = (
        f"📊 POLL RESULTS\n\n"
        f"{question}\n"
        f"Poll ID: {poll_id}\n"
        f"Status: {'Closed' if closed else 'Open'}\n"
        f"Total votes: {total}\n\n"
    )

    for i, option in enumerate(options):

        count = counts.get(i, 0)
        percentage = (
            round(count / total * 100, 1)
            if total else 0
        )

        text += (
            f"{i + 1}. {option}\n"
            f"Votes: {count} ({percentage}%)\n\n"
        )

    await update.message.reply_text(text)


async def closepoll(update, context):

    if not is_admin(update.effective_user.id):
        return

    if not context.args:
        await update.message.reply_text(
            "Usage: /closepoll POLL_ID"
        )
        return

    poll_id = context.args[0]

    with db() as con:
        cursor = con.execute(
            "UPDATE polls SET closed=1 WHERE poll_id=?",
            (poll_id,)
        )

    if cursor.rowcount == 0:
        await update.message.reply_text("Poll not found.")
    else:
        await update.message.reply_text(
            f"🔒 Poll {poll_id} closed."
        )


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

        if data.startswith("polladmin:"):

            parts = data.split(":")
            await poll_admin_callback(query, context, parts)
            return

        if data.startswith("pollvote:"):

            parts = data.split(":")
            await poll_vote_callback(query, context, parts)
            return

        if data.startswith("g:"):

            parts = data.split(":")
            await game_callback(query, context, parts)
            return

        await query.answer("Unknown action.")

    except Exception:

        logging.exception("Callback error")

        try:
            await query.answer(
                "Something went wrong.",
                show_alert=True
            )
        except Exception:
            pass


# =========================
# ADMIN GAME CANCELLATION
# =========================

async def cancel_command(update, context):

    if not is_admin(update.effective_user.id):
        await update.message.reply_text("Admin only.")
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
        "🛑 Game cancelled by an admin."
    )


# =========================
# ERROR HANDLER
# =========================

async def error_handler(update, context):

    logging.exception(
        "Telegram bot error",
        exc_info=context.error
    )


# =========================
# COMMAND MENUS
# =========================

async def post_init(application):

    public_commands = [
        BotCommand("start", "Start the bot"),
        BotCommand("challenge", "Choose a game"),
        BotCommand("games", "List games"),
        BotCommand("rules", "Game rules"),
        BotCommand("players", "Active games"),
        BotCommand("profile", "Your profile"),
        BotCommand("leaderboard", "Leaderboard"),
        BotCommand("vote", "Start voting"),
        BotCommand("help", "Help")
    ]

    await application.bot.set_my_commands(
        public_commands,
        scope=BotCommandScopeDefault()
    )

    admin_commands = public_commands + [
        BotCommand("adminpoll", "Create a poll"),
        BotCommand("doneoptions", "Finish poll options"),
        BotCommand("pollresults", "Poll results"),
        BotCommand("closepoll", "Close poll"),
        BotCommand("adminhelp", "Admin commands"),
        BotCommand("cancel", "Cancel a game")
    ]

    for admin_id in BOT_ADMINS:

        try:
            await application.bot.set_my_commands(
                admin_commands,
                scope=BotCommandScopeChat(chat_id=admin_id)
            )

        except Exception as exc:
            logging.warning(
                "Could not set admin menu for %s: %s",
                admin_id,
                exc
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

    app = (
        Application.builder()
        .token(TOKEN)
        .post_init(post_init)
        .build()
    )

    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("challenge", challenge))
    app.add_handler(CommandHandler("help", help_command))
    app.add_handler(CommandHandler("games", games_command))
    app.add_handler(CommandHandler("rules", rules_command))
    app.add_handler(CommandHandler("profile", profile_command))
    app.add_handler(CommandHandler("leaderboard", leaderboard))
    app.add_handler(CommandHandler("players", players_command))
    app.add_handler(CommandHandler("vote", vote_command))

    app.add_handler(CommandHandler("adminpoll", adminpoll))
    app.add_handler(CommandHandler("doneoptions", doneoptions))
    app.add_handler(CommandHandler("pollresults", pollresults))
    app.add_handler(CommandHandler("closepoll", closepoll))
    app.add_handler(CommandHandler("adminhelp", adminhelp))
    app.add_handler(CommandHandler("cancel", cancel_command))

    app.add_handler(
        MessageHandler(
            filters.TEXT & ~filters.COMMAND & filters.ChatType.PRIVATE,
            adminpoll_text
        )
    )

    app.add_handler(
        CallbackQueryHandler(callbacks)
    )

    app.add_error_handler(error_handler)

    logging.info("VEGAPUNK CHALLENGE ARENA is running.")

    app.run_polling(
        allowed_updates=Update.ALL_TYPES
    )


if __name__ == "__main__":
    main()
