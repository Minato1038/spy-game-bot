
import os
import random
import logging
import sqlite3
import secrets
from collections import Counter

from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.error import BadRequest
from telegram.ext import (
    Application, CommandHandler, CallbackQueryHandler, ContextTypes
)

logging.basicConfig(level=logging.INFO)
TOKEN = os.getenv("BOT_TOKEN")
BOT_ADMINS = {
    int(x.strip()) for x in os.getenv("BOT_ADMINS", "").split(",")
    if x.strip().isdigit()
}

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
    ("Naruto", "Sasuke"), ("Luffy", "Zoro"), ("Gojo", "Geto"),
    ("Goku", "Vegeta"), ("Ichigo", "Rukia"), ("Eren", "Armin"),
    ("Minato", "Kakashi"), ("Madara", "Hashirama"),
    ("Itachi", "Shisui"), ("Tanjiro", "Zenitsu"),
    ("Batman", "Superman"), ("Iron Man", "Thor"),
    ("Pizza", "Burger"), ("Coffee", "Tea"), ("Lion", "Tiger"),
    ("Cat", "Dog"), ("Japan", "China"), ("India", "Nepal"),
    ("Football", "Basketball"), ("Chess", "Ludo"),
    ("Doctor", "Nurse"), ("Teacher", "Professor"),
    ("Ocean", "River"), ("Sun", "Moon"), ("Laptop", "Computer"),
    ("Telegram", "WhatsApp"), ("Train", "Metro"), ("Car", "Bus"),
    ("Dragon", "Phoenix"), ("Vampire", "Werewolf"),
    ("King", "Queen"), ("Pirate", "Ninja"), ("Apple", "Pear"),
    ("Mango", "Papaya"), ("Shark", "Dolphin"),
    ("Eagle", "Hawk"), ("School", "College"), ("Hotel", "Restaurant"),
    ("Pencil", "Pen"), ("Book", "Notebook"), ("Winter", "Summer"),
    ("Rain", "Snow"), ("Rose", "Tulip"), ("Wolf", "Fox"),
    ("YouTube", "Netflix"), ("Android", "iOS"),
    ("Samosa", "Kachori"), ("Dosa", "Idli"),
    ("Biryani", "Pulao"), ("Airport", "Station"),
    ("Camera", "Binoculars"), ("Clock", "Watch"),
    ("Ghost", "Zombie"), ("Wizard", "Witch"),
    ("Sword", "Dagger"), ("Castle", "Palace"),
    ("River", "Lake"), ("Mountain", "Hill"),
    ("Guitar", "Piano"), ("Singer", "Dancer"),
    ("Rocket", "Satellite"), ("Robot", "Android"),
    ("Crocodile", "Alligator"), ("Rabbit", "Hare"),
    ("Butterfly", "Moth"), ("Penguin", "Panda"),
    ("Milk", "Juice"), ("Cake", "Cupcake"),
    ("Chocolate", "Candy"), ("Pasta", "Noodles"),
    ("New York", "London"), ("Paris", "Rome"),
    ("Google", "Bing"), ("Instagram", "Snapchat"),
    ("Keyboard", "Mouse"), ("Headphones", "Speakers"),
    ("Fire", "Smoke"), ("Gold", "Silver"),
    ("Dream", "Nightmare"), ("Truth", "Lie"),
    ("Friend", "Enemy"), ("Day", "Night"),
]

EMOJIS = [
    "😀", "😂", "🥶", "😎", "🤖", "👻",
    "🐱", "🐶", "🦊", "🐼", "🐸", "🦁",
    "🐵", "🐧", "🦄", "🐙", "🦋", "🐢",
    "🍎", "🍕", "🍔", "🍟", "🍩", "🍉",
    "⚽", "🏀", "🎮", "🎲", "🎯", "🎸",
    "🚀", "🚗", "✈️", "⚓", "🔥", "⭐",
]

# Each session has its own ID. Multiple games can run in one group.
games = {}
started_users = set()

DB = "stats.db"


def init_db():
    with sqlite3.connect(DB) as con:
        con.execute("""
            CREATE TABLE IF NOT EXISTS users (
                user_id INTEGER PRIMARY KEY,
                name TEXT,
                played INTEGER DEFAULT 0,
                wins INTEGER DEFAULT 0
            )
        """)


def save_result(game, winner_ids):
    with sqlite3.connect(DB) as con:
        for uid, username in game["players"].items():
            con.execute("""
                INSERT OR IGNORE INTO users(user_id, name)
                VALUES (?, ?)
            """, (uid, username))
            con.execute("""
                UPDATE users SET name=?, played=played+1
                WHERE user_id=?
            """, (username, uid))
            if uid in winner_ids:
                con.execute(
                    "UPDATE users SET wins=wins+1 WHERE user_id=?",
                    (uid,)
                )


def player_name(user):
    return user.first_name or user.username or str(user.id)


def players(game):
    return list(game["players"])


def is_group(update):
    return update.effective_chat.type in ("group", "supergroup")


def game_text(game):
    return (
        f"🎮 {game['title']}\n"
        f"🆔 Game ID: `{game['id']}`\n\n"
        f"👥 Players: {len(game['players'])}/"
        f"{GAMES[game['type']][2]}\n"
        + "\n".join(
            f"{i}. {n}" for i, n in
            enumerate(game["players"].values(), 1)
        )
    )


async def edit_game(context, game, text, keyboard=None):
    try:
        await context.bot.edit_message_text(
            chat_id=game["chat_id"],
            message_id=game["message_id"],
            text=text,
            reply_markup=InlineKeyboardMarkup(keyboard) if keyboard else None,
            parse_mode="Markdown",
        )
    except BadRequest as e:
        if "Message is not modified" not in str(e):
            logging.warning("Message edit failed: %s", e)


async def finish(context, game, text, winners=None):
    game["phase"] = "finished"
    save_result(game, winners or [])
    await edit_game(context, game, text)


def menu_keyboard():
    return [[
        InlineKeyboardButton(
            f"{title} ({minimum}-{maximum})",
            callback_data=f"choose:{key}"
        )
    ] for key, (title, minimum, maximum) in GAMES.items()]


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_chat.type == "private":
        started_users.add(update.effective_user.id)
        await update.message.reply_text(
            "🤖 WELCOME TO VEGAPUNK CHALLENGE ARENA!\n\n"
            "You are ready to play.\n"
            "Use /challenge to browse games.\n"
            "To play, select a game from a group."
        )
    else:
        await update.message.reply_text(
            "Open my private chat and send /start first!"
        )


async def challenge(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "🎮 VEGAPUNK CHALLENGE ARENA\n\nChoose a game!",
        reply_markup=InlineKeyboardMarkup(menu_keyboard())
    )


async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "🎮 CHALLENGE ARENA\n\n"
        "/challenge - Open game menu\n"
        "/games - List games\n"
        "/rules - Game rules\n"
        "/players - Show active game players\n"
        "/profile - Your statistics\n"
        "/leaderboard - Top players\n"
        "/cancel GAME_ID - Bot admins only\n"
        "/help - Help"
    )


async def games_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    msg = "🎮 AVAILABLE GAMES\n\n"
    for title, minimum, maximum in GAMES.values():
        msg += f"{title}\nPlayers: {minimum}-{maximum}\n\n"
    await update.message.reply_text(msg)


async def rules_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "📜 GAME RULES\n\n"
        "🕵️ Spy Game: Everyone receives a secret word except the spy. "
        "Discuss and vote for the spy.\n\n"
        "☠️ Poison Threat: Each player secretly chooses one emoji "
        "from the 6×6 grid as their poison. On their turn, they pick "
        "an emoji. Picking their own poison eliminates them. "
        "The last remaining player wins.\n\n"
        "❌ Tic-Tac-Toe: Take turns placing X and O. Get three in a row.\n\n"
        "✊ Rock Paper Scissors: Both players choose secretly.\n\n"
        "🎴 Mystery Cards: Take turns picking cards. One is the losing card.\n\n"
        "🏴‍☠️ Hidden Treasure: Take turns opening boxes to find treasure.\n\n"
        "🚀 Space Impostor: Crewmates complete tasks while identifying "
        "the impostor."
    )


async def profile_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    uid = update.effective_user.id
    with sqlite3.connect(DB) as con:
        row = con.execute(
            "SELECT played, wins FROM users WHERE user_id=?", (uid,)
        ).fetchone()
    played, wins = row if row else (0, 0)
    await update.message.reply_text(
        f"👤 PROFILE: {player_name(update.effective_user)}\n\n"
        f"🎮 Games played: {played}\n"
        f"🏆 Wins: {wins}\n"
        f"📊 Win rate: {round(wins / played * 100) if played else 0}%"
    )


async def leaderboard(update: Update, context: ContextTypes.DEFAULT_TYPE):
    with sqlite3.connect(DB) as con:
        rows = con.execute("""
            SELECT name, wins, played FROM users
            ORDER BY wins DESC, played DESC LIMIT 10
        """).fetchall()

    if not rows:
        await update.message.reply_text("No leaderboard records yet!")
        return

    msg = "🏆 LEADERBOARD\n\n"
    for i, (name, wins, played) in enumerate(rows, 1):
        msg += f"{i}. {name} — {wins} wins / {played} games\n"
    await update.message.reply_text(msg)


async def players_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat_id = update.effective_chat.id
    active = [g for g in games.values()
              if g["chat_id"] == chat_id and g["phase"] != "finished"]

    if not active:
        await update.message.reply_text("No active games in this group!")
        return

    msg = "👥 ACTIVE GAMES\n\n"
    for g in active:
        msg += f"{g['title']} — ID: {g['id']}\n"
        msg += "\n".join(g["players"].values()) + "\n\n"
    await update.message.reply_text(msg)


async def choose_game(query, context, key):
    if key not in GAMES:
        await query.answer("Unknown game!", show_alert=True)
        return

    if query.message.chat.type == "private":
        await query.answer(
            "Open a group with the bot and use /challenge there!",
            show_alert=True
        )
        return

    user = query.from_user
    if user.id not in started_users:
        await query.answer(
            "Send /start to me privately first!",
            show_alert=True
        )
        return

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
    }
    games[gid] = game

    keyboard = [
        [InlineKeyboardButton("➕ Join", callback_data=f"g:{gid}:join")],
        [InlineKeyboardButton("▶️ Start", callback_data=f"g:{gid}:begin")],
    ]

    await query.answer("Lobby created!")
    await edit_game(
        context, game,
        game_text(game) + f"\n\nMinimum required: {minimum}\n"
        "Players can join below.",
        keyboard
    )


async def join_game(query, context, game):
    user = query.from_user

    if game["phase"] != "lobby":
        await query.answer("Lobby is closed!", show_alert=True)
        return

    if user.id not in started_users:
        await query.answer("Send /start privately first!", show_alert=True)
        return

    if user.id in game["players"]:
        await query.answer("Already joined!")
        return

    if len(game["players"]) >= GAMES[game["type"]][2]:
        await query.answer("Game is full!", show_alert=True)
        return

    game["players"][user.id] = player_name(user)
    await query.answer("Joined!")
    keyboard = [
        [InlineKeyboardButton("➕ Join", callback_data=f"g:{game['id']}:join")],
        [InlineKeyboardButton("▶️ Start", callback_data=f"g:{game['id']}:begin")],
    ]
    await edit_game(
        context, game,
        game_text(game) + f"\n\nMinimum required: {GAMES[game['type']][1]}",
        keyboard
    )


async def begin_game(query, context, game):
    if game["phase"] != "lobby":
        await query.answer("Game already started!", show_alert=True)
        return
    if query.from_user.id != game["creator"]:
        await query.answer("Only the host can start!", show_alert=True)
        return

    key = game["type"]
    plist = players(game)
    if len(plist) < GAMES[key][1]:
        await query.answer(
            f"Need at least {GAMES[key][1]} players!",
            show_alert=True
        )
        return

    game["phase"] = "playing"
    await query.answer("Game started!")

    if key == "spy":
        spy = random.choice(plist)
        normal, different = random.choice(WORDS)
        for uid in plist:
            try:
                await context.bot.send_message(
                    uid,
                    "🕵️ SPY GAME\nYour secret word: "
                    + (different if uid == spy else normal)
                )
            except Exception:
                game["phase"] = "lobby"
                await query.answer(
                    "A player has not started the bot privately.",
                    show_alert=True
                )
                return
        game["secret"] = spy
        game["words"] = (normal, different)
        game["phase"] = "playing"
        await edit_game(
            context, game,
            "🕵️ SPY GAME STARTED!\n\nSecret words sent privately.\n"
            "Discuss and use /vote when ready."
        )

    elif key == "poison":
        game["phase"] = "poison_setup"
        game["alive"] = plist[:]
        keyboard = emoji_keyboard(game, "poison")
        await edit_game(
            context, game,
            "☠️ POISON THREAT\n\n"
            "Every player must secretly choose ONE emoji as their poison.\n"
            "Your choice is private. Choose carefully!",
            keyboard
        )

    elif key == "space":
        impostor = random.choice(plist)
        game["secret"] = impostor
        failed = []
        for uid in plist:
            role = "🚨 IMPOSTOR" if uid == impostor else "🧑‍🚀 CREWMATE"
            try:
                await context.bot.send_message(
                    uid, f"🚀 SPACE IMPOSTOR\nYour secret role: {role}"
                )
            except Exception:
                failed.append(uid)
        if failed:
            game["phase"] = "lobby"
            await query.answer("A player must send /start privately.", show_alert=True)
            return
        game["phase"] = "tasks"
        game["tasks"] = set()
        keyboard = [
            [InlineKeyboardButton("🔧 Complete Task", callback_data=f"g:{game['id']}:task")],
            [InlineKeyboardButton("🗳️ Emergency Meeting", callback_data=f"g:{game['id']}:meeting")],
        ]
        await edit_game(
            context, game,
            "🚀 SPACE IMPOSTOR STARTED!\n\n"
            "Crewmates: complete your tasks.\n"
            "Impostor: blend in.\n\n"
            "Crewmates need one task each.",
            keyboard
        )

    elif key == "ttt":
        game["board"] = [" "] * 9
        game["symbols"] = {plist[0]: "❌", plist[1]: "⭕"}
        game["turn"] = 0
        await show_ttt(context, game)

    elif key == "rps":
        game["moves"] = {}
        await show_rps(context, game)

    elif key == "roulette":
        game["danger"] = random.randint(1, 6)
        game["used"] = []
        game["turn"] = 0
        await show_cards(context, game)

    elif key == "treasure":
        game["treasure"] = random.randint(1, 12)
        game["used"] = []
        game["turn"] = 0
        await show_treasure(context, game)


def emoji_keyboard(game, action):
    return [
        [
            InlineKeyboardButton(
                EMOJIS[row * 6 + col],
                callback_data=f"g:{game['id']}:{action}:{row * 6 + col}"
            )
            for col in range(6)
        ]
        for row in range(6)
    ]


async def poison_pick(query, context, game, index):
    uid = query.from_user.id
    if uid not in game["players"]:
        await query.answer("You are not playing!", show_alert=True)
        return

    if game["phase"] == "poison_setup":
        if uid in game["poisons"]:
            await query.answer("You already chose your poison!", show_alert=True)
            return

        game["poisons"][uid] = EMOJIS[index]
        await query.answer("Your poison is secretly locked!")

        if len(game["poisons"]) == len(game["players"]):
            game["phase"] = "playing"
            game["turn"] = 0
            await show_poison_turn(context, game)
        else:
            await edit_game(
                context, game,
                "☠️ POISON THREAT\n\n"
                f"Secret choices: {len(game['poisons'])}/{len(game['players'])}\n"
                "Waiting for the other players to choose.",
                emoji_keyboard(game, "poison")
            )
        return

    if game["phase"] != "playing":
        await query.answer("Game is not active!")
        return

    alive = game["alive"]
    current = alive[game["turn"] % len(alive)]
    if uid != current:
        await query.answer("Wait for your turn!", show_alert=True)
        return

    chosen = EMOJIS[index]
    await query.answer("Emoji selected!")

    if chosen == game["poisons"][uid]:
        game["alive"].remove(uid)
        if len(game["alive"]) == 1:
            winner = game["alive"][0]
            await finish(
                context, game,
                f"☠️ POISON THREAT FINISHED!\n\n"
                f"💀 {game['players'][uid]} was eliminated!\n"
                f"🏆 Winner: {game['players'][winner]}",
                [winner]
            )
            return
        game["turn"] %= len(game["alive"])
        note = f"💀 {game['players'][uid]} picked their poison and is eliminated!"
    else:
        note = f"✅ {game['players'][uid]} survived!"

    await show_poison_turn(context, game, note)


async def show_poison_turn(context, game, note=""):
    alive = game["alive"]
    current = alive[game["turn"] % len(alive)]
    await edit_game(
        context, game,
        "☠️ POISON THREAT\n\n"
        f"{note}\n\n"
        f"👤 Turn: {game['players'][current]}\n"
        f"Remaining players: {len(alive)}\n"
        "Choose one emoji. Avoid your own poison!",
        emoji_keyboard(game, "pick")
    )


async def show_ttt(context, game):
    board = game["board"]
    keyboard = []
    for r in range(3):
        keyboard.append([
            InlineKeyboardButton(
                board[r * 3 + c] if board[r * 3 + c] != " " else "▫️",
                callback_data=f"g:{game['id']}:ttt:{r * 3 + c}"
            )
            for c in range(3)
        ])
    current = players(game)[game["turn"] % 2]
    await edit_game(
        context, game,
        f"❌ TIC-TAC-TOE ⭕\n\n"
        f"Turn: {game['players'][current]} ({game['symbols'][current]})",
        keyboard
    )


async def show_rps(context, game):
    keyboard = [[
        InlineKeyboardButton("🪨 Rock", callback_data=f"g:{game['id']}:rps:rock"),
        InlineKeyboardButton("📄 Paper", callback_data=f"g:{game['id']}:rps:paper"),
        InlineKeyboardButton("✂️ Scissors", callback_data=f"g:{game['id']}:rps:scissors"),
    ]]
    await edit_game(
        context, game,
        "✊ ROCK PAPER SCISSORS\n\nBoth players choose secretly!",
        keyboard
    )


async def show_cards(context, game):
    current = players(game)[game["turn"] % len(players(game))]
    available = [i for i in range(1, 7) if i not in game["used"]]
    keyboard = [[
        InlineKeyboardButton(
            f"🎴 {i}", callback_data=f"g:{game['id']}:card:{i}"
        ) for i in available
    ]]
    await edit_game(
        context, game,
        f"🎴 MYSTERY CARDS\n\nTurn: {game['players'][current]}\n"
        "Choose one card. One card ends the round!",
        keyboard
    )


async def show_treasure(context, game):
    current = players(game)[game["turn"] % len(players(game))]
    available = [i for i in range(1, 13) if i not in game["used"]]
    keyboard = []
    for i in range(0, len(available), 4):
        keyboard.append([
            InlineKeyboardButton(
                f"📦 {n}", callback_data=f"g:{game['id']}:box:{n}"
            ) for n in available[i:i + 4]
        ])
    await edit_game(
        context, game,
        f"🏴‍☠️ HIDDEN TREASURE\n\nTurn: {game['players'][current]}\n"
        "Choose a hidden box!",
        keyboard
    )


async def vote_command(update, context):
    chat_id = update.effective_chat.id
    active = [
        g for g in games.values()
        if g["chat_id"] == chat_id
        and g["phase"] in ("playing", "tasks")
        and g["type"] in ("spy", "space")
    ]
    if not active:
        await update.message.reply_text("No game ready for voting!")
        return
    game = active[-1]
    await create_vote(context, game)


async def create_vote(context, game):
    game["phase"] = "voting"
    game["votes"] = {}
    keyboard = [[
        InlineKeyboardButton(
            f"🗳 {n}",
            callback_data=f"g:{game['id']}:vote:{uid}"
        )
    ] for uid, n in game["players"].items()]
    await edit_game(
        context, game,
        "🗳️ VOTING TIME!\n\nChoose the person you suspect!",
        keyboard
    )


async def process_vote(query, context, game, target):
    voter = query.from_user.id
    if game["phase"] != "voting":
        await query.answer("Voting is closed!")
        return
    if voter not in game["players"] or target not in game["players"]:
        await query.answer("You are not playing!", show_alert=True)
        return
    if voter == target:
        await query.answer("You cannot vote for yourself!", show_alert=True)
        return
    if voter in game["votes"]:
        await query.answer("You already voted!")
        return

    game["votes"][voter] = target
    await query.answer("Vote recorded!")

    if len(game["votes"]) < len(game["players"]):
        await edit_game(
            context, game,
            f"🗳️ VOTING\n\nVotes received: "
            f"{len(game['votes'])}/{len(game['players'])}"
        )
        return

    counts = Counter(game["votes"].values())
    top = max(counts.values())
    leaders = [uid for uid, count in counts.items() if count == top]

    if len(leaders) != 1:
        await finish(context, game, "⚖️ Voting ended in a tie!")
        return

    selected = leaders[0]
    secret = game["secret"]
    result = (
        "🗳️ VOTING RESULTS\n\n"
        f"Selected: {game['players'][selected]}\n"
    )
    if selected == secret:
        result += "🎉 The hidden player was found!"
        winners = [uid for uid in game["players"] if uid != secret]
    else:
        result += "❌ The hidden player escaped!"
        winners = [secret]

    result += f"\n\nHidden player: {game['players'][secret]}"
    if game["type"] == "spy":
        result += (
            f"\nNormal word: {game['words'][0]}"
            f"\nSpy word: {game['words'][1]}"
        )
    await finish(context, game, result, winners)


async def callbacks(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    data = query.data

    if data.startswith("choose:"):
        await choose_game(query, context, data.split(":")[1])
        return

    parts = data.split(":")
    if len(parts) < 3 or parts[0] != "g":
        await query.answer("Invalid button.")
        return

    gid, action = parts[1], parts[2]
    game = games.get(gid)
    if not game:
        await query.answer("This game no longer exists!", show_alert=True)
        return

    if action == "join":
        await join_game(query, context, game)

    elif action == "begin":
        await begin_game(query, context, game)

    elif action == "poison":
        await poison_pick(query, context, game, int(parts[3]))

    elif action == "pick":
        await poison_pick(query, context, game, int(parts[3]))

    elif action == "ttt":
        if game["phase"] != "playing":
            await query.answer("Game ended!")
            return
        uid = query.from_user.id
        current = players(game)[game["turn"] % 2]
        index = int(parts[3])
        if uid != current:
            await query.answer("Not your turn!", show_alert=True)
            return
        if game["board"][index] != " ":
            await query.answer("Already occupied!")
            return
        symbol = game["symbols"][uid]
        game["board"][index] = symbol
        await query.answer("Move recorded!")
        wins = [
            (0, 1, 2), (3, 4, 5), (6, 7, 8),
            (0, 3, 6), (1, 4, 7), (2, 5, 8),
            (0, 4, 8), (2, 4, 6)
        ]
        if any(
            game["board"][a] == game["board"][b] == game["board"][c] == symbol
            for a, b, c in wins
        ):
            await finish(
                context, game, f"🏆 {game['players'][uid]} wins!", [uid]
            )
        elif " " not in game["board"]:
            await finish(context, game, "🤝 It's a draw!")
        else:
            game["turn"] += 1
            await show_ttt(context, game)

    elif action == "rps":
        uid = query.from_user.id
        if uid not in game["players"] or uid in game["moves"]:
            await query.answer("You cannot choose now!", show_alert=True)
            return
        game["moves"][uid] = parts[3]
        await query.answer("Choice locked!")
        if len(game["moves"]) < 2:
            await edit_game(
                context, game,
                f"✊ ROCK PAPER SCISSORS\n\n"
                f"Choices received: {len(game['moves'])}/2"
            )
            return
        a, b = players(game)
        m1, m2 = game["moves"][a], game["moves"][b]
        if m1 == m2:
            await finish(context, game, f"🤝 Draw!\n{m1} vs {m2}")
        else:
            beats = {
                "rock": "scissors",
                "paper": "rock",
                "scissors": "paper"
            }
            winner = a if beats[m1] == m2 else b
            await finish(
                context, game,
                f"✊ RESULTS\n\n{game['players'][a]}: {m1}\n"
                f"{game['players'][b]}: {m2}\n\n"
                f"🏆 Winner: {game['players'][winner]}",
                [winner]
            )

    elif action == "card":
        uid = query.from_user.id
        current = players(game)[game["turn"] % len(players(game))]
        card = int(parts[3])
        if uid != current or card in game["used"]:
            await query.answer("Not your turn or card unavailable!", show_alert=True)
            return
        game["used"].append(card)
        await query.answer("Card selected!")
        if card == game["danger"]:
            winner = players(game)[(game["turn"] + 1) % len(players(game))]
            await finish(
                context, game,
                f"🎴 Card {card} was the losing card!\n"
                f"🏆 Winner: {game['players'][winner]}",
                [winner]
            )
        elif len(game["used"]) == 6:
            await finish(context, game, "All cards were safe! Draw!")
        else:
            game["turn"] += 1
            await show_cards(context, game)

    elif action == "box":
        uid = query.from_user.id
        current = players(game)[game["turn"] % len(players(game))]
        box = int(parts[3])
        if uid != current or box in game["used"]:
            await query.answer("Not your turn or box unavailable!", show_alert=True)
            return
        game["used"].append(box)
        await query.answer("Box opened!")
        if box == game["treasure"]:
            await finish(
                context, game,
                f"💎 TREASURE FOUND!\n🏆 Winner: {game['players'][uid]}",
                [uid]
            )
        elif len(game["used"]) == 12:
            await finish(context, game, "No treasure found! Draw!")
        else:
            game["turn"] += 1
            await show_treasure(context, game)

    elif action == "vote":
        await process_vote(query, context, game, int(parts[3]))

    elif action == "task":
        uid = query.from_user.id
        if game["phase"] != "tasks" or uid not in game["players"]:
            await query.answer("Unavailable!")
            return
        if uid == game["secret"] or uid in game["tasks"]:
            await query.answer("You cannot complete this task!", show_alert=True)
            return
        game["tasks"].add(uid)
        crew = [p for p in players(game) if p != game["secret"]]
        await query.answer("Task completed!")
        if len(game["tasks"]) == len(crew):
            await finish(
                context, game,
                f"🎉 CREWMATES WIN!\nImpostor: "
                f"{game['players'][game['secret']]}",
                crew
            )
        else:
            await edit_game(
                context, game,
                f"🚀 SPACE IMPOSTOR\n\n"
                f"Tasks completed: {len(game['tasks'])}/{len(crew)}",
                [[InlineKeyboardButton(
                    "🔧 Complete Task", callback_data=f"g:{gid}:task"
                )], [InlineKeyboardButton(
                    "🗳️ Emergency Meeting", callback_data=f"g:{gid}:meeting"
                )]]
            )

    elif action == "meeting":
        if query.from_user.id not in game["players"]:
            await query.answer("You are not playing!")
            return
        await query.answer("Meeting called!")
        await create_vote(context, game)


async def cancel_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id not in BOT_ADMINS:
        await update.message.reply_text("⛔ Only bot admins can cancel games.")
        return

    chat_id = update.effective_chat.id
    if not context.args:
        active = [
            g for g in games.values()
            if g["chat_id"] == chat_id and g["phase"] != "finished"
        ]
        if not active:
            await update.message.reply_text("No active games!")
            return
        await update.message.reply_text(
            "Specify the Game ID:\n" +
            "\n".join(g["id"] for g in active)
        )
        return

    gid = context.args[0]
    game = games.get(gid)
    if not game or game["chat_id"] != chat_id:
        await update.message.reply_text("Game ID not found in this group.")
        return

    await edit_game(context, game, "❌ GAME CANCELLED BY BOT ADMIN.")
    del games[gid]
    await update.message.reply_text("Game cancelled.")


async def error_handler(update, context):
    logging.exception("Bot error:", exc_info=context.error)


def main():
    if not TOKEN:
        raise RuntimeError("BOT_TOKEN is missing!")

    init_db()
    app = Application.builder().token(TOKEN).build()

    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("challenge", challenge))
    app.add_handler(CommandHandler("help", help_command))
    app.add_handler(CommandHandler("games", games_command))
    app.add_handler(CommandHandler("rules", rules_command))
    app.add_handler(CommandHandler("profile", profile_command))
    app.add_handler(CommandHandler("leaderboard", leaderboard))
    app.add_handler(CommandHandler("players", players_command))
    app.add_handler(CommandHandler("cancel", cancel_command))
    app.add_handler(CommandHandler("vote", vote_command))
    app.add_handler(CallbackQueryHandler(callbacks))
    app.add_error_handler(error_handler)

    print("🎮 VEGAPUNK CHALLENGE ARENA IS RUNNING!")
    app.run_polling()


if __name__ == "__main__":
    main()
