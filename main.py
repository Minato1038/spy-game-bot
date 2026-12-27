import os
import random
import sqlite3
import asyncio
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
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

MIN_PLAYERS = 3
MAX_PLAYERS = 8
LOBBY_SECONDS = 30
ROUND_SECONDS = 30

games = {}

# --------------------------------------------------
# DATABASE
# --------------------------------------------------

db = sqlite3.connect("games.db", check_same_thread=False)
db.execute("""
CREATE TABLE IF NOT EXISTS groups (
    chat_id INTEGER PRIMARY KEY
)
""")
db.commit()

def save_group(chat_id):
    db.execute(
        "INSERT OR IGNORE INTO groups(chat_id) VALUES(?)",
        (chat_id,)
    )
    db.commit()

def load_groups():
    return {
        row[0]
        for row in db.execute("SELECT chat_id FROM groups").fetchall()
    }

# --------------------------------------------------
# PLAYER HELPERS
# --------------------------------------------------

def make_player(user):
    return {
        "id": user.id,
        "name": user.full_name or user.username or str(user.id)
    }

def player_name(player):
    return player["name"]

def find_player(players, user_id):
    return next(
        (p for p in players if p["id"] == user_id),
        None
    )

def get_game(chat_id):
    return games.get(chat_id)

async def reply(update, message):
    if update.effective_message:
        await update.effective_message.reply_text(message)

# --------------------------------------------------
# GAME CREATION
# --------------------------------------------------

GAME_LIMITS = {
    "spy": (3, 8),
    "poison": (3, 8),
    "ttt": (2, 2),
    "rps": (2, 2),
    "mystery": (2, 8),
}

def create_game(chat_id, game_type, creator):
    minimum, maximum = GAME_LIMITS[game_type]

    games[chat_id] = {
        "type": game_type,
        "creator": creator,
        "players": [creator],
        "minimum": minimum,
        "maximum": maximum,
        "phase": "lobby",
        "message_id": None,
        "round": 0,

        # Spy
        "spy": None,
        "word": None,
        "votes": {},

        # Poison
        "alive": [],
        "targets": {},

        # Tic-Tac-Toe
        "board": [""] * 9,
        "turn": 0,

        # RPS
        "moves": {},

        # Mystery
        "cards": [],
        "card_choices": {},
    }

    return games[chat_id]

# --------------------------------------------------
# LOBBY
# --------------------------------------------------

def lobby_keyboard(chat_id):
    return InlineKeyboardMarkup([
        [
            InlineKeyboardButton(
                "➕ Join",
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

    names = "\n".join(
        f"{i}. {player_name(p)}"
        for i, p in enumerate(game["players"], 1)
    )

    text = (
        f"🎮 {game['type'].upper()} GAME\n\n"
        f"Players: {len(game['players'])}/{game['maximum']}\n\n"
        f"{names}\n\n"
        f"Game starts when the lobby is full.\n"
        f"Lobby closes after {LOBBY_SECONDS} seconds."
    )

    try:
        await context.bot.edit_message_text(
            chat_id=chat_id,
            message_id=game["message_id"],
            text=text,
            reply_markup=lobby_keyboard(chat_id)
        )
    except Exception as error:
        print("Lobby update:", error)

async def start_lobby(context, chat_id, game_type, creator):
    if get_game(chat_id):
        await context.bot.send_message(
            chat_id,
            "⚠️ A game is already active in this group."
        )
        return

    save_group(chat_id)
    game = create_game(chat_id, game_type, creator)

    message = await context.bot.send_message(
        chat_id,
        f"🎮 {game_type.upper()} LOBBY\n\n"
        f"Players: 1/{game['maximum']}\n"
        f"Join before the {LOBBY_SECONDS}-second timer ends!",
        reply_markup=lobby_keyboard(chat_id)
    )

    game["message_id"] = message.message_id

    asyncio.create_task(lobby_timer(context, chat_id))

async def lobby_timer(context, chat_id):
    await asyncio.sleep(LOBBY_SECONDS)

    game = get_game(chat_id)
    if not game or game["phase"] != "lobby":
        return

    if len(game["players"]) < game["minimum"]:
        await context.bot.send_message(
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

    if len(game["players"]) < game["minimum"]:
        return

    game["phase"] = "playing"

    game_type = game["type"]

    if game_type == "spy":
        await start_spy(context, chat_id)

    elif game_type == "poison":
        game["alive"] = list(game["players"])
        await start_poison_round(context, chat_id)

    elif game_type == "ttt":
        await start_ttt(context, chat_id)

    elif game_type == "rps":
        await start_rps(context, chat_id)

    elif game_type == "mystery":
        await start_mystery(context, chat_id)

# --------------------------------------------------
# ONE PIECE WORD BANK
# --------------------------------------------------

SPY_WORDS = [
    "Luffy", "Zoro", "Sanji", "Nami", "Usopp",
    "Chopper", "Robin", "Franky", "Brook", "Jinbe",
    "Shanks", "Mihawk", "Ace", "Sabo", "Law",
    "Kid", "Buggy", "Garp", "Smoker", "Crocodile",
    "Doflamingo", "Arlong", "Enel", "Koby",
    "Going Merry", "Thousand Sunny", "Grand Line",
    "East Blue", "Water 7", "Enies Lobby",
    "Alabasta", "Skypiea", "Reverse Mountain",
    "Devil Fruit", "Haki", "Log Pose",
    "Marine", "Pirate", "Yonko", "Warlord",
    "Pirate King", "Bounty", "Baratie",
    "Syrup Village", "Drum Island", "Navy",
]

# --------------------------------------------------
# SPY GAME
# --------------------------------------------------

async def start_spy(context, chat_id):
    game = get_game(chat_id)
    players = game["players"]

    spy = random.choice(players)
    word = random.choice(SPY_WORDS)

    game["spy"] = spy
    game["word"] = word
    game["votes"] = {}
    game["phase"] = "playing"

    failed = []

    for player in players:
        if player["id"] == spy["id"]:
            message = (
                "🕵️ You are the SPY!\n\n"
                "You don't know the secret word.\n"
                "Listen to the others and try to identify it."
            )
        else:
            message = (
                f"🔐 SECRET WORD: {word}\n\n"
                "Keep it secret. Find the spy!"
            )

        sent = await safe_dm(
            context,
            player["id"],
            message
        )

        if not sent:
            failed.append(player["name"])

    if failed:
        await context.bot.send_message(
            chat_id,
            "❌ Game cancelled. These players must start the bot "
            "privately first:\n" + "\n".join(failed)
        )
        games.pop(chat_id, None)
        return

    await context.bot.send_message(
        chat_id,
        "🕵️ SPY GAME STARTED!\n\n"
        "Discuss the secret word without revealing it.\n"
        "When ready, type /vote to vote privately."
    )

async def vote_command(update, context):
    chat_id = update.effective_chat.id
    user_id = update.effective_user.id

    game = get_game(chat_id)

    if not game or game["type"] != "spy":
        await reply(update, "❌ No active Spy Game.")
        return

    if game["phase"] not in ("playing", "voting"):
        await reply(update, "Voting is not available.")
        return

    if not find_player(game["players"], user_id):
        await reply(update, "You are not part of this game.")
        return

    if user_id in game["votes"]:
        await reply(update, "You have already voted.")
        return

    game["phase"] = "voting"

    buttons = [
        [
            InlineKeyboardButton(
                player["name"],
                callback_data=f"spyvote:{chat_id}:{player['id']}"
            )
        ]
        for player in game["players"]
        if player["id"] != user_id
    ]

    sent = await safe_dm(
        context,
        user_id,
        "🗳️ Who is the spy? Choose one player:",
        reply_markup=InlineKeyboardMarkup(buttons)
    )

    if not sent:
        await reply(
            update,
            "❌ Open the bot privately and press Start first."
        )
        return

    await reply(update, "🗳️ Your voting options were sent privately.")

async def handle_spy_vote(query, context, chat_id, target_id):
    game = get_game(chat_id)

    if not game or game["type"] != "spy":
        await query.answer("Game not found.", show_alert=True)
        return

    if game["phase"] != "voting":
        await query.answer("Voting is closed.", show_alert=True)
        return

    voter_id = query.from_user.id

    if not find_player(game["players"], voter_id):
        await query.answer("You are not a player.", show_alert=True)
        return

    if not find_player(game["players"], target_id):
        await query.answer("Invalid target.", show_alert=True)
        return

    if voter_id == target_id:
        await query.answer("You cannot vote for yourself.", show_alert=True)
        return

    if voter_id in game["votes"]:
        await query.answer("Already voted.", show_alert=True)
        return

    game["votes"][voter_id] = target_id

    await query.answer("Vote recorded!")

    try:
        await query.edit_message_text("✅ Your vote is locked.")
    except Exception:
        pass

    if len(game["votes"]) == len(game["players"]):
        await finish_spy(context, chat_id)

async def finish_spy(context, chat_id):
    game = get_game(chat_id)

    if not game:
        return

    counts = {}

    for target_id in game["votes"].values():
        counts[target_id] = counts.get(target_id, 0) + 1

    highest = max(counts.values())
    leaders = [
        player_id
        for player_id, count in counts.items()
        if count == highest
    ]

    spy_id = game["spy"]["id"]

    if len(leaders) > 1:
        result = "⚖️ Voting ended in a tie!"
    elif leaders[0] == spy_id:
        result = "🎉 The group successfully caught the spy!"
    else:
        result = "🕵️ The spy escaped!"

    await context.bot.send_message(
        chat_id,
        f"🕵️ SPY GAME RESULTS\n\n"
        f"{result}\n\n"
        f"Spy: {game['spy']['name']}\n"
        f"Secret word: {game['word']}"
    )

    games.pop(chat_id, None)

# --------------------------------------------------
# PRIVATE MESSAGE HELPER
# --------------------------------------------------

async def safe_dm(context, user_id, message, **kwargs):
    try:
        await context.bot.send_message(
            chat_id=user_id,
            text=message,
            **kwargs
        )
        return True
    except Exception as error:
        print(f"Private message failed for {user_id}: {error}")
        return False

# --------------------------------------------------
# POISON THREAT
# --------------------------------------------------

async def start_poison_round(context, chat_id):
    game = get_game(chat_id)

    if not game:
        return

    alive = game["alive"]

    if len(alive) == 1:
        await context.bot.send_message(
            chat_id,
            f"🏆 POISON THREAT WINNER!\n\n"
            f"👑 {alive[0]['name']} is the last survivor!"
        )
        games.pop(chat_id, None)
        return

    if len(alive) == 0:
        await context.bot.send_message(
            chat_id,
            "☠️ Everyone was eliminated. No winner!"
        )
        games.pop(chat_id, None)
        return

    game["round"] += 1
    game["targets"] = {}
    game["phase"] = "poisoning"

    failed = []

    for player in alive:
        keyboard = [
            [
                InlineKeyboardButton(
                    target["name"],
                    callback_data=f"poison:{chat_id}:{target['id']}"
                )
            ]
            for target in alive
            if target["id"] != player["id"]
        ]

        sent = await safe_dm(
            context,
            player["id"],
            f"☠️ POISON THREAT — ROUND {game['round']}\n\n"
            "Secretly choose ONE other living player to poison.\n\n"
            "If another player chooses you, you are eliminated.\n"
            "If nobody chooses you, you survive.\n\n"
            "You have 30 seconds.",
            reply_markup=InlineKeyboardMarkup(keyboard)
        )

        if not sent:
            failed.append(player["name"])

    if failed:
        await context.bot.send_message(
            chat_id,
            "❌ Poison Threat cancelled because these players "
            "have not started the bot privately:\n"
            + "\n".join(failed)
        )
        games.pop(chat_id, None)
        return

    await context.bot.send_message(
        chat_id,
        f"☠️ ROUND {game['round']} STARTED!\n\n"
        f"Living players: {len(alive)}\n"
        "Choose your target privately. Last survivor wins!"
    )

    asyncio.create_task(
        poison_timer(context, chat_id, game["round"])
    )

async def handle_poison(query, context, chat_id, target_id):
    game = get_game(chat_id)

    if not game or game["type"] != "poison":
        await query.answer("Game not found.", show_alert=True)
        return

    if game["phase"] != "poisoning":
        await query.answer("This round is closed.", show_alert=True)
        return

    user_id = query.from_user.id

    if not find_player(game["alive"], user_id):
        await query.answer("You are not alive.", show_alert=True)
        return

    if not find_player(game["alive"], target_id):
        await query.answer("Target is not alive.", show_alert=True)
        return

    if user_id == target_id:
        await query.answer("You cannot poison yourself.", show_alert=True)
        return

    if user_id in game["targets"]:
        await query.answer("Your target is already locked.", show_alert=True)
        return

    game["targets"][user_id] = target_id

    await query.answer("☠️ Target locked!")

    try:
        await query.edit_message_text(
            "☠️ Your target is locked.\n"
            "Wait for the round results."
        )
    except Exception:
        pass

async def poison_timer(context, chat_id, round_number):
    await asyncio.sleep(ROUND_SECONDS)

    game = get_game(chat_id)

    if (
        not game
        or game["type"] != "poison"
        or game["phase"] != "poisoning"
        or game["round"] != round_number
    ):
        return

    alive = game["alive"]

    targeted_ids = set(game["targets"].values())

    # A player survives only if nobody targeted them
    # and they submitted a target before the timer ended.
    submitted_ids = set(game["targets"].keys())

    eliminated = set(targeted_ids)

    for player in alive:
        if player["id"] not in submitted_ids:
            eliminated.add(player["id"])

    eliminated_names = [
        p["name"]
        for p in alive
        if p["id"] in eliminated
    ]

    game["alive"] = [
        p for p in alive
        if p["id"] not in eliminated
    ]

    game["phase"] = "between_rounds"

    await context.bot.send_message(
        chat_id,
        f"☠️ ROUND {round_number} RESULTS\n\n"
        f"Eliminated: {', '.join(eliminated_names) if eliminated_names else 'Nobody'}\n"
        f"Survivors: {len(game['alive'])}"
    )

    await asyncio.sleep(3)

    await start_poison_round(context, chat_id)

# --------------------------------------------------
# TIC TAC TOE
# --------------------------------------------------

async def start_ttt(context, chat_id):
    game = get_game(chat_id)
    game["board"] = [""] * 9
    game["turn"] = 0
    game["phase"] = "playing"
    await show_ttt(context, chat_id)

async def show_ttt(context, chat_id):
    game = get_game(chat_id)
    current = game["players"][game["turn"] % 2]
    symbol = "❌" if game["turn"] % 2 == 0 else "⭕"

    buttons = []
    for i in range(0, 9, 3):
        buttons.append([
            InlineKeyboardButton(
                game["board"][j] or str(j + 1),
                callback_data=f"ttt:{chat_id}:{j}"
            )
            for j in range(i, i + 3)
        ])

    markup = InlineKeyboardMarkup(buttons)

    if game.get("message_id"):
        try:
            await context.bot.edit_message_text(
                chat_id=chat_id,
                message_id=game["message_id"],
                text=f"⭕ TIC TAC TOE\n\n{current['name']} ({symbol}) — your turn",
                reply_markup=markup
            )
            return
        except Exception:
            pass

    msg = await context.bot.send_message(
        chat_id,
        f"⭕ TIC TAC TOE\n\n{current['name']} ({symbol}) — your turn",
        reply_markup=markup
    )
    game["message_id"] = msg.message_id

def check_ttt(board, symbol):
    lines = [
        (0, 1, 2), (3, 4, 5), (6, 7, 8),
        (0, 3, 6), (1, 4, 7), (2, 5, 8),
        (0, 4, 8), (2, 4, 6)
    ]
    return any(
        board[a] == board[b] == board[c] == symbol
        for a, b, c in lines
    )

async def handle_ttt(query, context, chat_id, position):
    game = get_game(chat_id)

    if not game or game["type"] != "ttt":
        await query.answer("Game not found.")
        return

    if game["phase"] != "playing":
        await query.answer("Game finished.")
        return

    current = game["players"][game["turn"] % 2]

    if query.from_user.id != current["id"]:
        await query.answer("Wait for your turn.")
        return

    if not 0 <= position < 9 or game["board"][position]:
        await query.answer("Invalid move.")
        return

    symbol = "❌" if game["turn"] % 2 == 0 else "⭕"
    game["board"][position] = symbol
    game["turn"] += 1

    if check_ttt(game["board"], symbol):
        game["phase"] = "finished"
        await query.answer("Winner!")
        await query.edit_message_text(
            f"🏆 {current['name']} wins!\n\n"
            + " ".join(game["board"])
        )
        games.pop(chat_id, None)
        return

    if game["turn"] == 9:
        game["phase"] = "finished"
        await query.answer("Draw!")
        await query.edit_message_text(
            "🤝 TIC TAC TOE DRAW!\n\n"
            + " ".join(game["board"])
        )
        games.pop(chat_id, None)
        return

    await query.answer()
    await show_ttt(context, chat_id)

# --------------------------------------------------
# ROCK PAPER SCISSORS
# --------------------------------------------------

RPS_CHOICES = ["Rock", "Paper", "Scissors"]

async def start_rps(context, chat_id):
    game = get_game(chat_id)
    game["moves"] = {}

    keyboard = InlineKeyboardMarkup([
        [InlineKeyboardButton(
            choice,
            callback_data=f"rps:{chat_id}:{choice}"
        )]
        for choice in RPS_CHOICES
    ])

    for player in game["players"]:
        sent = await safe_dm(
            context,
            player["id"],
            "✊ Choose your move:",
            reply_markup=keyboard
        )
        if not sent:
            await context.bot.send_message(
                chat_id,
                "❌ A player must start the bot privately first."
            )
            games.pop(chat_id, None)
            return

    await context.bot.send_message(
        chat_id,
        "✊ ROCK PAPER SCISSORS STARTED!"
    )

async def handle_rps(query, context, chat_id, choice):
    game = get_game(chat_id)

    if not game or game["type"] != "rps":
        await query.answer("Game not found.")
        return

    if choice not in RPS_CHOICES:
        await query.answer("Invalid choice.")
        return

    user_id = query.from_user.id

    if not find_player(game["players"], user_id):
        await query.answer("You aren't playing.")
        return

    if user_id in game["moves"]:
        await query.answer("Already selected.")
        return

    game["moves"][user_id] = choice
    await query.answer("Move locked!")

    try:
        await query.edit_message_text("✅ Move locked.")
    except Exception:
        pass

    if len(game["moves"]) == 2:
        p1, p2 = game["players"]
        a = game["moves"][p1["id"]]
        b = game["moves"][p2["id"]]

        if a == b:
            result = "🤝 Draw!"
        elif (a, b) in [
            ("Rock", "Scissors"),
            ("Paper", "Rock"),
            ("Scissors", "Paper")
        ]:
            result = f"🏆 {p1['name']} wins!"
        else:
            result = f"🏆 {p2['name']} wins!"

        await context.bot.send_message(
            chat_id,
            f"✊ RPS RESULTS\n\n"
            f"{p1['name']}: {a}\n"
            f"{p2['name']}: {b}\n\n{result}"
        )
        games.pop(chat_id, None)

# --------------------------------------------------
# MYSTERY CARDS
# --------------------------------------------------

async def start_mystery(context, chat_id):
    game = get_game(chat_id)

    game["cards"] = [
        "💎 Diamond",
        "💰 Treasure",
        "⭐ Star",
        "👑 Crown",
        "☠️ Trap",
        "🎁 Gift",
        "🔥 Fire",
        "🌊 Ocean",
    ]

    random.shuffle(game["cards"])
    game["card_choices"] = {}

    buttons = [
        [
            InlineKeyboardButton(
                f"Card {i + 1}",
                callback_data=f"card:{chat_id}:{i}"
            )
        ]
        for i in range(len(game["cards"]))
    ]

    keyboard = InlineKeyboardMarkup(buttons)

    for player in game["players"]:
        sent = await safe_dm(
            context,
            player["id"],
            "🃏 Choose one mystery card:",
            reply_markup=keyboard
        )
        if not sent:
            await context.bot.send_message(
                chat_id,
                "❌ A player must start the bot privately first."
            )
            games.pop(chat_id, None)
            return

    await context.bot.send_message(
        chat_id,
        "🃏 MYSTERY CARDS STARTED!\nCheck your private messages."
    )

async def handle_card(query, context, chat_id, index):
    game = get_game(chat_id)

    if not game or game["type"] != "mystery":
        await query.answer("Game not found.")
        return

    user_id = query.from_user.id

    if not find_player(game["players"], user_id):
        await query.answer("You aren't playing.")
        return

    if user_id in game["card_choices"]:
        await query.answer("Already selected.")
        return

    if not 0 <= index < len(game["cards"]):
        await query.answer("Invalid card.")
        return

    game["card_choices"][user_id] = game["cards"][index]
    await query.answer("Card selected!")

    try:
        await query.edit_message_text("✅ Your card is locked.")
    except Exception:
        pass

    if len(game["card_choices"]) == len(game["players"]):
        results = "\n".join(
            f"{p['name']}: {game['card_choices'][p['id']]}"
            for p in game["players"]
        )

        await context.bot.send_message(
            chat_id,
            "🃏 MYSTERY RESULTS\n\n" + results
        )
        games.pop(chat_id, None)

# --------------------------------------------------
# LOBBY CALLBACKS
# --------------------------------------------------

async def join_callback(query, context, chat_id):
    game = get_game(chat_id)

    if not game or game["phase"] != "lobby":
        await query.answer("Lobby closed.", show_alert=True)
        return

    if find_player(game["players"], query.from_user.id):
        await query.answer("Already joined.")
        return

    if len(game["players"]) >= game["maximum"]:
        await query.answer("Lobby full.", show_alert=True)
        return

    game["players"].append(make_player(query.from_user))

    await query.answer("Joined!")
    await update_lobby(context, chat_id)

    if len(game["players"]) >= game["maximum"]:
        await begin_game(context, chat_id)

async def cancel_callback(query, context, chat_id):
    game = get_game(chat_id)

    if not game:
        await query.answer("No active game.")
        return

    if query.from_user.id != game["creator"]["id"]:
        await query.answer(
            "Only creator can cancel.",
            show_alert=True
        )
        return

    games.pop(chat_id, None)
    await query.answer("Cancelled.")

    try:
        await query.edit_message_text("❌ Game cancelled.")
    except Exception:
        pass

# --------------------------------------------------
# CALLBACK ROUTER
# --------------------------------------------------

async def callback_handler(update, context):
    query = update.callback_query
    parts = query.data.split(":")

    try:
        action = parts[0]
        chat_id = int(parts[1])

        if action == "join":
            await join_callback(query, context, chat_id)

        elif action == "cancel":
            await cancel_callback(query, context, chat_id)

        elif action == "spyvote":
            await handle_spy_vote(
                query, context, chat_id, int(parts[2])
            )

        elif action == "poison":
            await handle_poison(
                query, context, chat_id, int(parts[2])
            )

        elif action == "ttt":
            await handle_ttt(
                query, context, chat_id, int(parts[2])
            )

        elif action == "rps":
            await handle_rps(
                query, context, chat_id, parts[2]
            )

        elif action == "card":
            await handle_card(
                query, context, chat_id, int(parts[2])
            )

    except Exception as error:
        print("Callback error:", error)
        try:
            await query.answer("An error occurred.", show_alert=True)
        except Exception:
            pass

# --------------------------------------------------
# GAME COMMANDS
# --------------------------------------------------

async def spy_command(update, context):
    await start_lobby(
        context,
        update.effective_chat.id,
        "spy",
        make_player(update.effective_user)
    )

async def poison_command(update, context):
    await start_lobby(
        context,
        update.effective_chat.id,
        "poison",
        make_player(update.effective_user)
    )

async def ttt_command(update, context):
    await start_lobby(
        context,
        update.effective_chat.id,
        "ttt",
        make_player(update.effective_user)
    )

async def rps_command(update, context):
    await start_lobby(
        context,
        update.effective_chat.id,
        "rps",
        make_player(update.effective_user)
    )

async def mystery_command(update, context):
    await start_lobby(
        context,
        update.effective_chat.id,
        "mystery",
        make_player(update.effective_user)
    )

# --------------------------------------------------
# UTILITY COMMANDS
# --------------------------------------------------

async def players_command(update, context):
    game = get_game(update.effective_chat.id)

    if not game:
        await reply(update, "No active game.")
        return

    names = "\n".join(
        f"{i}. {p['name']}"
        for i, p in enumerate(game["players"], 1)
    )

    await reply(update, "👥 PLAYERS\n\n" + names)

async def cancel_command(update, context):
    chat_id = update.effective_chat.id
    game = get_game(chat_id)

    if not game:
        await reply(update, "No active game.")
        return

    if update.effective_user.id != game["creator"]["id"]:
        await reply(update, "Only the creator can cancel.")
        return

    games.pop(chat_id, None)
    await reply(update, "❌ Game cancelled.")

async def help_command(update, context):
    await reply(
        update,
        "🎮 GAME COMMANDS\n\n"
        "/spy - Spy Game\n"
        "/poison - Poison Threat\n"
        "/ttt - Tic Tac Toe\n"
        "/rps - Rock Paper Scissors\n"
        "/mystery - Mystery Cards\n"
        "/vote - Vote in Spy Game\n"
        "/players - Show players\n"
        "/cancel - Cancel game\n"
        "/help - Help\n\n"
        "ADMIN:\n"
        "/broadcast message"
    )

# --------------------------------------------------
# ADMIN BROADCAST
# --------------------------------------------------

async def broadcast_command(update, context):
    if update.effective_user.id not in BOT_ADMINS:
        await reply(update, "⛔ Admins only.")
        return

    message = " ".join(context.args)

    if not message:
        await reply(update, "Usage: /broadcast Your message")
        return

    groups = load_groups()
    sent = 0
    failed = 0

    for chat_id in groups:
        try:
            await context.bot.send_message(
                chat_id,
                f"📢 ANNOUNCEMENT\n\n{message}"
            )
            sent += 1
        except Exception:
            failed += 1

    await reply(
        update,
        f"📢 Broadcast finished!\n"
        f"Sent: {sent}\n"
        f"Failed: {failed}"
    )

# --------------------------------------------------
# BOT STARTUP
# --------------------------------------------------

def main():
    if not TOKEN:
        raise RuntimeError("BOT_TOKEN is missing.")

    app = Application.builder().token(TOKEN).build()

    commands = [
        ("start", help_command),
        ("help", help_command),
        ("spy", spy_command),
        ("poison", poison_command),
        ("ttt", ttt_command),
        ("rps", rps_command),
        ("mystery", mystery_command),
        ("vote", vote_command),
        ("players", players_command),
        ("cancel", cancel_command),
        ("broadcast", broadcast_command),
    ]

    for command, function in commands:
        app.add_handler(CommandHandler(command, function))

    app.add_handler(CallbackQueryHandler(callback_handler))

    print("Game bot is running...")
    app.run_polling()

if __name__ == "__main__":
    main()

# ==========================================
# PART 2 - ALL FIVE GAME MECHANICS
# ==========================================


# ---------- SPY GAME ----------

ONE_PIECE_WORDS = [
    "Luffy", "Zoro", "Nami", "Sanji", "Usopp",
    "Chopper", "Robin", "Franky", "Brook", "Jinbe",
    "Shanks", "Buggy", "Mihawk", "Crocodile",
    "Ace", "Whitebeard", "Going Merry", "Thousand Sunny",
    "Grand Line", "East Blue", "Devil Fruit", "Marine",
    "Garp", "Smoker", "Arlong", "Alabasta", "Skypiea",
    "Water 7", "Enies Lobby", "Log Pose"
]


async def start_spy(context, game):
    game["word"] = random.choice(ONE_PIECE_WORDS)

    spy = random.choice(game["players"])
    game["spy"] = spy["id"]
    game["votes"] = {}
    game["phase"] = "spy_discussion"

    failed = []

    for player in game["players"]:
        if player["id"] == spy["id"]:
            message = (
                "🕵️ SPY GAME\n\n"
                "You are the SPY!\n"
                "You do not know the secret word. "
                "Try to discover it without being caught."
            )
        else:
            message = (
                "🔐 SPY GAME\n\n"
                f"Your secret word is: {game['word']}"
            )

        sent = await safe_dm(
            context, player["id"], message
        )

        if not sent:
            failed.append(player["name"])

    text = (
        "🕵️ SPY GAME STARTED!\n\n"
        "Discuss the secret word carefully.\n"
        "Do not reveal it directly.\n\n"
        "When ready, use /vote."
    )

    if failed:
        text += (
            "\n\n⚠️ These players must open the bot "
            "privately and send /start:\n"
            + ", ".join(failed)
        )

    await context.bot.send_message(
        game["chat_id"], text
    )


async def vote_command(update, context):
    user = update.effective_user
    game = get_player_game(user.id)

    if (
        not game
        or game["type"] != "spy"
        or game["phase"] not in (
            "spy_discussion", "spy_voting"
        )
    ):
        await update.message.reply_text(
            "You are not in an active Spy Game."
        )
        return

    if game["phase"] == "spy_voting":
        await update.message.reply_text(
            "Voting is already in progress. "
            "Check your private chat."
        )
        return

    game["phase"] = "spy_voting"

    for player in game["players"]:
        keyboard = [
            [
                InlineKeyboardButton(
                    target["name"],
                    callback_data=(
                        f"spyvote:{game['id']}:{target['id']}"
                    )
                )
            ]
            for target in game["players"]
            if target["id"] != player["id"]
        ]

        await safe_dm(
            context,
            player["id"],
            "🗳️ SPY VOTING\nWho do you think is the spy?",
            InlineKeyboardMarkup(keyboard)
        )

    await update.message.reply_text(
        "🗳️ Voting started! Check your private chat."
    )


async def finish_spy(context, game):
    bot = (
        context.bot
        if hasattr(context, "bot")
        else context
    )

    counts = {}

    for target in game["votes"].values():
        counts[target] = counts.get(target, 0) + 1

    spy = game["spy"]
    highest = max(counts.values(), default=0)

    leaders = [
        target
        for target, count in counts.items()
        if count == highest
    ]

    if len(leaders) == 1 and leaders[0] == spy:
        result = "🎉 The players found the spy!"
    elif len(leaders) > 1:
        result = "🤝 The vote ended in a tie!"
    else:
        result = "🕵️ The spy escaped!"

    spy_name = next(
        player["name"]
        for player in game["players"]
        if player["id"] == spy
    )

    await bot.send_message(
        game["chat_id"],
        f"{result}\n\n"
        f"🕵️ Spy: {spy_name}\n"
        f"🔐 Secret word: {game['word']}"
    )

    await end_game(game)


async def handle_spy_vote(query, game, target_id):
    user_id = query.from_user.id

    if game["phase"] != "spy_voting":
        await query.answer(
            "Voting is closed.", show_alert=True
        )
        return

    player_ids = [
        player["id"] for player in game["players"]
    ]

    if user_id not in player_ids:
        await query.answer(
            "You are not in this game.", show_alert=True
        )
        return

    if user_id in game["votes"]:
        await query.answer(
            "You already voted.", show_alert=True
        )
        return

    if target_id not in player_ids or target_id == user_id:
        await query.answer(
            "Invalid vote.", show_alert=True
        )
        return

    game["votes"][user_id] = target_id

    await query.answer("Vote recorded!")

    if len(game["votes"]) == len(game["players"]):
        await finish_spy(query.get_bot(), game)


# ---------- POISON THREAT ----------

async def start_poison_round(context, game):
    if get_game(game["id"]) is None:
        return

    alive = game["alive"]

    if len(alive) <= 1:
        winner = next(
            (
                player for player in game["players"]
                if player["id"] in alive
            ),
            None
        )

        if winner:
            result = (
                f"🏆 {winner['name']} is the "
                "last survivor of Poison Threat!"
            )
        else:
            result = "☠️ Nobody survived!"

        await context.bot.send_message(
            game["chat_id"], result
        )

        await end_game(game)
        return

    game["round"] += 1
    game["targets"] = {}
    game["phase"] = "poison_round"

    for player_id in alive:
        keyboard = [
            [
                InlineKeyboardButton(
                    player["name"],
                    callback_data=(
                        f"poison:{game['id']}:{player['id']}"
                    )
                )
            ]
            for player in game["players"]
            if (
                player["id"] in alive
                and player["id"] != player_id
            )
        ]

        await safe_dm(
            context,
            player_id,
            (
                f"☠️ POISON THREAT\n"
                f"ROUND {game['round']}\n\n"
                "Secretly select ONE other living player."
            ),
            InlineKeyboardMarkup(keyboard)
        )

    await context.bot.send_message(
        game["chat_id"],
        f"☠️ POISON THREAT — ROUND {game['round']}\n\n"
        f"Living players: {len(alive)}\n"
        "Choose your target privately.\n"
        "You have 30 seconds."
    )

    asyncio.create_task(
        poison_timer(
            context, game["id"], game["round"]
        )
    )


async def poison_timer(context, gid, round_no):
    await asyncio.sleep(ROUND_SECONDS)

    game = get_game(gid)

    if (
        not game
        or game["phase"] != "poison_round"
        or game["round"] != round_no
    ):
        return

    # Players chosen as targets are eliminated.
    targeted = set(game["targets"].values())

    # Players who did not choose within 30 seconds
    # are also eliminated.
    missing = (
        set(game["alive"])
        - set(game["targets"].keys())
    )

    eliminated = targeted | missing

    game["alive"] = [
        player_id
        for player_id in game["alive"]
        if player_id not in eliminated
    ]

    eliminated_names = [
        player["name"]
        for player in game["players"]
        if player["id"] in eliminated
    ]

    if eliminated_names:
        result = (
            "☠️ Eliminated: "
            + ", ".join(eliminated_names)
        )
    else:
        result = "Nobody was eliminated this round."

    await context.bot.send_message(
        game["chat_id"],
        f"☠️ ROUND {round_no} FINISHED\n\n"
        f"{result}\n"
        f"Survivors: {len(game['alive'])}"
    )

    await start_poison_round(context, game)


async def handle_poison(query, game, target_id):
    user_id = query.from_user.id

    if game["phase"] != "poison_round":
        await query.answer(
            "This round has ended.", show_alert=True
        )
        return

    if user_id not in game["alive"]:
        await query.answer(
            "You are not alive.", show_alert=True
        )
        return

    if user_id in game["targets"]:
        await query.answer(
            "You already selected someone.",
            show_alert=True
        )
        return

    if (
        target_id not in game["alive"]
        or target_id == user_id
    ):
        await query.answer(
            "Invalid target.", show_alert=True
        )
        return

    game["targets"][user_id] = target_id

    await query.answer(
        "Your secret choice has been recorded!"
    )


# ---------- ROCK PAPER SCISSORS ----------

RPS_CHOICES = ("Rock", "Paper", "Scissors")


async def start_rps(context, game):
    game["choices"] = {}

    keyboard = InlineKeyboardMarkup([
        [
            InlineKeyboardButton(
                "🪨 Rock",
                callback_data=f"rps:{game['id']}:Rock"
            ),
            InlineKeyboardButton(
                "📄 Paper",
                callback_data=f"rps:{game['id']}:Paper"
            ),
            InlineKeyboardButton(
                "✂️ Scissors",
                callback_data=f"rps:{game['id']}:Scissors"
            )
        ]
    ])

    failed = []

    for player in game["players"]:
        sent = await safe_dm(
            context,
            player["id"],
            "✊ ROCK PAPER SCISSORS\n\nChoose your move:",
            keyboard
        )

        if not sent:
            failed.append(player["name"])

    text = (
        "✊ ROCK PAPER SCISSORS STARTED!\n"
        "Both players: choose your move in private chat."
    )

    if failed:
        text += (
            "\n⚠️ Open the bot privately and send /start: "
            + ", ".join(failed)
        )

    await context.bot.send_message(
        game["chat_id"], text
    )


async def handle_rps(query, game, choice):
    user_id = query.from_user.id

    if game["phase"] != "playing":
        await query.answer(
            "This game has ended.", show_alert=True
        )
        return

    player_ids = [
        player["id"] for player in game["players"]
    ]

    if user_id not in player_ids:
        await query.answer(
            "You are not in this game.", show_alert=True
        )
        return

    if choice not in RPS_CHOICES:
        await query.answer(
            "Invalid choice.", show_alert=True
        )
        return

    if user_id in game["choices"]:
        await query.answer(
            "You already chose.", show_alert=True
        )
        return

    game["choices"][user_id] = choice

    await query.answer("Your move is locked!")

    if len(game["choices"]) < 2:
        return

    p1, p2 = game["players"]

    c1 = game["choices"][p1["id"]]
    c2 = game["choices"][p2["id"]]

    if c1 == c2:
        result = "🤝 It's a draw!"

    elif (
        (c1 == "Rock" and c2 == "Scissors")
        or (c1 == "Paper" and c2 == "Rock")
        or (c1 == "Scissors" and c2 == "Paper")
    ):
        result = f"🏆 {p1['name']} wins!"

    else:
        result = f"🏆 {p2['name']} wins!"

    await query.get_bot().send_message(
        game["chat_id"],
        "✊ ROCK PAPER SCISSORS RESULTS\n\n"
        f"{p1['name']}: {c1}\n"
        f"{p2['name']}: {c2}\n\n"
        f"{result}"
    )

    await end_game(game)


# ---------- TIC TAC TOE ----------

def ttt_keyboard(game):
    rows = []

    for i in range(0, 9, 3):
        row = []

        for j in range(i, i + 3):
            symbol = game["board"][j] or "⬜"

            row.append(
                InlineKeyboardButton(
                    symbol,
                    callback_data=f"ttt:{game['id']}:{j}"
                )
            )

        rows.append(row)

    return InlineKeyboardMarkup(rows)


async def start_ttt(context, game):
    game["board"] = [""] * 9
    game["turn"] = 0

    await show_ttt(context, game)


async def show_ttt(context, game):
    bot = (
        context.bot
        if hasattr(context, "bot")
        else context
    )

    current = game["players"][game["turn"]]

    text = (
        "⭕ TIC TAC TOE\n\n"
        f"❌ {game['players'][0]['name']}\n"
        f"⭕ {game['players'][1]['name']}\n\n"
        f"Turn: {current['name']}"
    )

    try:
        await bot.edit_message_text(
            chat_id=game["chat_id"],
            message_id=game["message_id"],
            text=text,
            reply_markup=ttt_keyboard(game)
        )

    except Exception:
        msg = await bot.send_message(
            game["chat_id"],
            text,
            reply_markup=ttt_keyboard(game)
        )

        game["message_id"] = msg.message_id


async def handle_ttt(query, game, position):
    if game["phase"] != "playing":
        await query.answer(
            "Game ended.", show_alert=True
        )
        return

    if not 0 <= position < 9:
        await query.answer(
            "Invalid square.", show_alert=True
        )
        return

    player = game["players"][game["turn"]]

    if query.from_user.id != player["id"]:
        await query.answer(
            "Not your turn!", show_alert=True
        )
        return

    if game["board"][position]:
        await query.answer(
            "This square is already occupied."
        )
        return

    symbol = "❌" if game["turn"] == 0 else "⭕"

    game["board"][position] = symbol

    wins = [
        (0, 1, 2), (3, 4, 5), (6, 7, 8),
        (0, 3, 6), (1, 4, 7), (2, 5, 8),
        (0, 4, 8), (2, 4, 6)
    ]

    for a, b, c in wins:
        if (
            game["board"][a] == symbol
            and game["board"][b] == symbol
            and game["board"][c] == symbol
        ):
            await query.answer("You won!")

            await query.get_bot().send_message(
                game["chat_id"],
                f"🏆 {player['name']} wins Tic Tac Toe!"
            )

            await end_game(game)
            return

    if all(game["board"]):
        await query.answer("Draw!")

        await query.get_bot().send_message(
            game["chat_id"],
            "🤝 Tic Tac Toe ended in a draw!"
        )

        await end_game(game)
        return

    game["turn"] = 1 - game["turn"]

    await query.answer("Move recorded!")

    await show_ttt(query.get_bot(), game)


# ---------- MYSTERY CARDS ----------

async def start_mystery(context, game):
    game["cards"] = {}
    game["card_pool"] = list(range(1, 9))

    random.shuffle(game["card_pool"])

    keyboard = InlineKeyboardMarkup([
        [
            InlineKeyboardButton(
                f"🃏 {i}",
                callback_data=f"card:{game['id']}:{i}"
            )
            for i in range(1, 5)
        ],
        [
            InlineKeyboardButton(
                f"🃏 {i}",
                callback_data=f"card:{game['id']}:{i}"
            )
            for i in range(5, 9)
        ]
    ])

    failed = []

    for player in game["players"]:
        sent = await safe_dm(
            context,
            player["id"],
            "🃏 MYSTERY CARDS\n\n"
            "Choose one card. Each card can only be selected once.",
            keyboard
        )

        if not sent:
            failed.append(player["name"])

    text = (
        "🃏 MYSTERY CARDS STARTED!\n"
        "Choose your card in the bot's private chat."
    )

    if failed:
        text += (
            "\n⚠️ Open the bot privately and send /start: "
            + ", ".join(failed)
        )

    await context.bot.send_message(
        game["chat_id"], text
    )


async def handle_card(query, game, card):
    user_id = query.from_user.id

    if game["phase"] != "playing":
        await query.answer(
            "Game ended.", show_alert=True
        )
        return

    player_ids = [
        player["id"] for player in game["players"]
    ]

    if user_id not in player_ids:
        await query.answer(
            "You are not playing.", show_alert=True
        )
        return

    if user_id in game["cards"]:
        await query.answer(
            "You already selected a card.",
            show_alert=True
        )
        return

    if card not in game["card_pool"]:
        await query.answer(
            "This card has already been taken.",
            show_alert=True
        )
        return

    game["card_pool"].remove(card)
    game["cards"][user_id] = card

    await query.answer("Card selected!")

    if len(game["cards"]) != len(game["players"]):
        return

    results = sorted(
        [
            (game["cards"][player["id"]], player["name"])
            for player in game["players"]
        ],
        reverse=True
    )

    text = "🃏 MYSTERY CARD RESULTS\n\n"

    for value, name in results:
        text += f"{name}: Card {value}\n"

    if (
        len(results) > 1
        and results[0][0] == results[1][0]
    ):
        text += "\n🤝 It's a tie!"

    else:
        text += f"\n🏆 {results[0][1]} wins!"

    await query.get_bot().send_message(
        game["chat_id"], text
    )

    await end_game(game)
# ==========================================================
# PART 3 — CHALLENGES, COMMANDS, CALLBACKS AND BOT STARTUP
# ==========================================================


# ---------- CHALLENGE SYSTEM ----------

async def challenge_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    message = update.effective_message
    challenger = update.effective_user

    if not message:
        return

    opponent = None

    # Reply-to-message method
    if message.reply_to_message:
        opponent = message.reply_to_message.from_user

    # Text mention method
    if not opponent and message.entities:
        for entity in message.entities:
            if entity.type == MessageEntity.TEXT_MENTION:
                opponent = entity.user
                break

    if not opponent:
        await message.reply_text(
            "Reply to a player's message with /challenge "
            "to challenge them."
        )
        return

    if opponent.is_bot:
        await message.reply_text("You cannot challenge a bot.")
        return

    if opponent.id == challenger.id:
        await message.reply_text("You cannot challenge yourself.")
        return

    if get_player_game(challenger.id):
        await message.reply_text(
            "You are already in another active game."
        )
        return

    if get_player_game(opponent.id):
        await message.reply_text(
            "That player is already in another active game."
        )
        return

    keyboard = []

    for game_type, game_name in NAMES.items():
        keyboard.append([
            InlineKeyboardButton(
                game_name,
                callback_data=(
                    f"challengegame:{challenger.id}:"
                    f"{opponent.id}:{game_type}"
                )
            )
        ])

    await message.reply_text(
        f"⚔️ {challenger.full_name} wants to challenge "
        f"{opponent.full_name}!\n\nChoose a game:",
        reply_markup=InlineKeyboardMarkup(keyboard)
    )


async def create_challenge_lobby(
    query,
    context,
    challenger_id,
    opponent_id,
    game_type
):
    challenger = query.from_user

    if challenger.id != challenger_id:
        await query.answer(
            "This challenge menu belongs to another player.",
            show_alert=True
        )
        return

    if game_type not in LIMITS:
        await query.answer("Invalid game.", show_alert=True)
        return

    if get_player_game(challenger_id):
        await query.answer(
            "You are already in another game.",
            show_alert=True
        )
        return

    if get_player_game(opponent_id):
        await query.answer(
            "The opponent is already in another game.",
            show_alert=True
        )
        return

    game = create_game(
        query.message.chat_id,
        game_type,
        challenger
    )

    if not game:
        await query.answer(
            "Could not create the challenge.",
            show_alert=True
        )
        return

    cid = next_id()

    challenges[cid] = {
        "challenger": challenger_id,
        "opponent": opponent_id,
        "game_id": game["id"],
        "status": "pending"
    }

    await query.answer("Challenge created!")

    await query.edit_message_text(
        f"⚔️ Challenge created!\n\n"
        f"Game: {NAMES[game_type]}\n"
        f"Waiting for the opponent to respond."
    )

    invitation_keyboard = InlineKeyboardMarkup([
        [
            InlineKeyboardButton(
                "✅ Accept",
                callback_data=f"accept:{cid}"
            ),
            InlineKeyboardButton(
                "❌ Decline",
                callback_data=f"decline:{cid}"
            )
        ]
    ])

    try:
        await context.bot.send_message(
            chat_id=opponent_id,
            text=(
                f"⚔️ {challenger.full_name} challenged you!\n\n"
                f"Game: {NAMES[game_type]}\n"
                f"Accept or decline the challenge."
            ),
            reply_markup=invitation_keyboard
        )
    except Exception:
        await context.bot.send_message(
            chat_id=game["chat_id"],
            text=(
                "⚠️ The opponent must open the bot and "
                "send /start before receiving private invitations."
            )
        )

    msg = await context.bot.send_message(
        chat_id=game["chat_id"],
        text=lobby_text(game),
        reply_markup=lobby_keyboard(game)
    )

    game["message_id"] = msg.message_id

    asyncio.create_task(
        lobby_timer(context, game["id"])
    )


async def accept_challenge(query, context, cid):
    data = challenges.get(cid)

    if not data or data["status"] != "pending":
        await query.answer(
            "This challenge is no longer available.",
            show_alert=True
        )
        return

    if query.from_user.id != data["opponent"]:
        await query.answer(
            "This challenge is not for you.",
            show_alert=True
        )
        return

    game = get_game(data["game_id"])

    if not game or game["phase"] != "lobby":
        data["status"] = "expired"
        await query.answer(
            "The game lobby has already closed.",
            show_alert=True
        )
        return

    if get_player_game(query.from_user.id):
        await query.answer(
            "You are already in another active game.",
            show_alert=True
        )
        return

    maximum = LIMITS[game["type"]][1]

    if len(game["players"]) >= maximum:
        await query.answer(
            "The lobby is full.",
            show_alert=True
        )
        return

    game["players"].append(
        player_data(query.from_user)
    )

    player_sessions[query.from_user.id] = game["id"]
    data["status"] = "accepted"

    await query.answer("Challenge accepted!")

    await query.edit_message_text(
        "✅ You accepted the challenge!"
    )

    await update_lobby(context, game)

    await context.bot.send_message(
        chat_id=game["chat_id"],
        text=f"✅ {query.from_user.full_name} accepted the challenge!"
    )

    if len(game["players"]) >= maximum:
        await begin_game(context, game)


async def decline_challenge(query, cid):
    data = challenges.get(cid)

    if not data or data["status"] != "pending":
        await query.answer(
            "This challenge is no longer available.",
            show_alert=True
        )
        return

    if query.from_user.id != data["opponent"]:
        await query.answer(
            "This challenge is not for you.",
            show_alert=True
        )
        return

    data["status"] = "declined"

    await query.answer("Challenge declined.")

    await query.edit_message_text(
        "❌ You declined the challenge.\n"
        "The game lobby remains open for other players."
    )

    game = get_game(data["game_id"])

    if game and game["phase"] == "lobby":
        await context_bot_send(
            query,
            game["chat_id"],
            f"❌ {query.from_user.full_name} declined the challenge. "
            "Other players can still join."
        )


async def context_bot_send(query, chat_id, message):
    await query.get_bot().send_message(
        chat_id=chat_id,
        text=message
    )


# ---------- GAME COMMANDS ----------

async def spy_command(update, context):
    await open_lobby(update, context, "spy")


async def poison_command(update, context):
    await open_lobby(update, context, "poison")


async def ttt_command(update, context):
    await open_lobby(update, context, "ttt")


async def rps_command(update, context):
    await open_lobby(update, context, "rps")


async def mystery_command(update, context):
    await open_lobby(update, context, "mystery")


# ---------- PLAYER LIST ----------

async def players_command(update, context):
    user = update.effective_user
    game = get_player_game(user.id)

    if not game:
        await update.effective_message.reply_text(
            "You are not in an active game."
        )
        return

    names = "\n".join(
        f"• {p['name']}" for p in game["players"]
    )

    await update.effective_message.reply_text(
        f"{NAMES[game['type']]}\n\n"
        f"Players:\n{names}\n\n"
        f"Status: {game['phase']}"
    )


# ---------- CANCEL LOBBY ----------

async def cancel_command(update, context):
    user = update.effective_user
    game = get_player_game(user.id)

    if not game:
        await update.effective_message.reply_text(
            "You are not in an active game."
        )
        return

    if game["phase"] != "lobby":
        await update.effective_message.reply_text(
            "You cannot cancel a game after it has started."
        )
        return

    if game["host"] != user.id:
        await update.effective_message.reply_text(
            "Only the host can cancel this lobby."
        )
        return

    await context.bot.send_message(
        chat_id=game["chat_id"],
        text=f"❌ {NAMES[game['type']]} lobby cancelled."
    )

    await end_game(game)


# ---------- ADMIN BROADCAST ----------

async def broadcast_command(update, context):
    user = update.effective_user

    if user.id not in BOT_ADMINS:
        await update.effective_message.reply_text(
            "⛔ You are not authorised to use this command."
        )
        return

    message = update.effective_message

    if message.reply_to_message:
        source = message.reply_to_message
    else:
        if not context.args:
            await message.reply_text(
                "Usage: /broadcast Your message\n"
                "You can also reply to a message with /broadcast."
            )
            return
        source = None

    groups = get_groups()
    success = 0
    failed = 0

    for chat_id in groups:
        try:
            if source:
                await context.bot.copy_message(
                    chat_id=chat_id,
                    from_chat_id=source.chat_id,
                    message_id=source.message_id
                )
            else:
                await context.bot.send_message(
                    chat_id=chat_id,
                    text=" ".join(context.args)
                )

            success += 1

        except Exception:
            failed += 1
            log.exception("Broadcast failed for %s", chat_id)

        await asyncio.sleep(0.05)

    await message.reply_text(
        f"📢 Broadcast finished.\n\n"
        f"Successful: {success}\n"
        f"Failed: {failed}"
    )


# ---------- HELP COMMAND ----------

async def help_command(update, context):
    await update.effective_message.reply_text(
        "🎮 GAME BOT COMMANDS\n\n"
        "/spy - Start Spy Game\n"
        "/poison - Start Poison Threat\n"
        "/ttt - Start Tic Tac Toe\n"
        "/rps - Start Rock Paper Scissors\n"
        "/mystery - Start Mystery Cards\n\n"
        "/challenge - Challenge a player by replying to their message\n"
        "/players - Show your current game players\n"
        "/cancel - Cancel your lobby\n"
        "/vote - Vote in Spy Game\n"
        "/help - Show commands\n\n"
        "Games support inline buttons.\n"
        "Maximum lobby size: 8 players.\n"
        "Lobby timer: 30 seconds."
    )


# ---------- CALLBACK ROUTER ----------

async def callback_router(update, context):
    query = update.callback_query
    data = query.data.split(":")
    action = data[0]

    try:

        # CHOOSE CHALLENGE GAME
        if action == "challengegame":
            if len(data) != 4:
                await query.answer(
                    "Invalid challenge.",
                    show_alert=True
                )
                return

            challenger_id = int(data[1])
            opponent_id = int(data[2])
            game_type = data[3]

            await create_challenge_lobby(
                query,
                context,
                challenger_id,
                opponent_id,
                game_type
            )
            return

        # ACCEPT CHALLENGE
        if action == "accept":
            await accept_challenge(
                query,
                context,
                data[1]
            )
            return

        # DECLINE CHALLENGE
        if action == "decline":
            await decline_challenge(
                query,
                data[1]
            )
            return

        # JOIN LOBBY
        if action == "join":
            gid = data[1]
            game = get_game(gid)

            if not game or game["phase"] != "lobby":
                await query.answer(
                    "This lobby is closed.",
                    show_alert=True
                )
                return

            user = query.from_user

            if get_player_game(user.id):
                await query.answer(
                    "You are already in another game.",
                    show_alert=True
                )
                return

            if any(p["id"] == user.id for p in game["players"]):
                await query.answer(
                    "You are already in this lobby.",
                    show_alert=True
                )
                return

            maximum = LIMITS[game["type"]][1]

            if len(game["players"]) >= maximum:
                await query.answer(
                    "This lobby is full.",
                    show_alert=True
                )
                return

            game["players"].append(player_data(user))
            player_sessions[user.id] = game["id"]

            await query.answer("You joined the game!")

            await update_lobby(context, game)

            if len(game["players"]) >= maximum:
                await begin_game(context, game)

            return

        # HOST START
        if action == "start":
            game = get_game(data[1])

            if not game or game["phase"] != "lobby":
                await query.answer(
                    "This lobby is closed.",
                    show_alert=True
                )
                return

            if query.from_user.id != game["host"]:
                await query.answer(
                    "Only the host can start the game.",
                    show_alert=True
                )
                return

            minimum = LIMITS[game["type"]][0]

            if len(game["players"]) < minimum:
                await query.answer(
                    f"Need at least {minimum} players.",
                    show_alert=True
                )
                return

            await query.answer("Starting game!")

            await begin_game(context, game)
            return

        # CANCEL LOBBY
        if action == "cancel":
            game = get_game(data[1])

            if not game or game["phase"] != "lobby":
                await query.answer(
                    "This lobby is already closed.",
                    show_alert=True
                )
                return

            if query.from_user.id != game["host"]:
                await query.answer(
                    "Only the host can cancel this lobby.",
                    show_alert=True
                )
                return

            await query.answer("Lobby cancelled.")

            await query.edit_message_text(
                "❌ This game lobby has been cancelled."
            )

            await end_game(game)
            return

        # SPY VOTING
        if action == "spyvote":
            game = get_game(data[1])

            if not game:
                await query.answer(
                    "Game not found.",
                    show_alert=True
                )
                return

            await handle_spy_vote(query, game)
            return

        # POISON SELECTION
        if action == "poison":
            game = get_game(data[1])

            if not game:
                await query.answer(
                    "Game not found.",
                    show_alert=True
                )
                return

            await handle_poison(query, game)
            return

        # ROCK PAPER SCISSORS
        if action == "rps":
            game = get_game(data[1])

            if not game:
                await query.answer(
                    "Game not found.",
                    show_alert=True
                )
                return

            await handle_rps(query, game)
            return

        # TIC TAC TOE
        if action == "ttt":
            game = get_game(data[1])

            if not game:
                await query.answer(
                    "Game not found.",
                    show_alert=True
                )
                return

            await handle_ttt(query, game)
            return

        # MYSTERY CARDS
        if action == "card":
            game = get_game(data[1])

            if not game:
                await query.answer(
                    "Game not found.",
                    show_alert=True
                )
                return

            await handle_card(query, game)
            return

        await query.answer(
            "Unknown button.",
            show_alert=True
        )

    except Exception:
        log.exception("Callback error")
        try:
            await query.answer(
                "Something went wrong. Try again.",
                show_alert=True
            )
        except Exception:
            pass


# ---------- BOT STARTUP ----------

async def post_init(application):
    db_init()
    log.info("Game bot started successfully.")


def main():
    if not TOKEN:
        raise RuntimeError(
            "BOT_TOKEN is missing. Add it to GitHub Secrets."
        )

    application = (
        Application.builder()
        .token(TOKEN)
        .post_init(post_init)
        .build()
    )

    # Game commands
    application.add_handler(
        CommandHandler("spy", spy_command)
    )
    application.add_handler(
        CommandHandler("poison", poison_command)
    )
    application.add_handler(
        CommandHandler("ttt", ttt_command)
    )
    application.add_handler(
        CommandHandler("rps", rps_command)
    )
    application.add_handler(
        CommandHandler("mystery", mystery_command)
    )

    # Other commands
    application.add_handler(
        CommandHandler("challenge", challenge_command)
    )
    application.add_handler(
        CommandHandler("players", players_command)
    )
    application.add_handler(
        CommandHandler("cancel", cancel_command)
    )
    application.add_handler(
        CommandHandler("broadcast", broadcast_command)
    )
    application.add_handler(
        CommandHandler("help", help_command)
    )

    # Spy voting command from Part 2
    application.add_handler(
        CommandHandler("vote", vote_command)
    )

    # All inline buttons
    application.add_handler(
        CallbackQueryHandler(callback_router)
    )

    log.info("Starting Telegram game bot...")

    application.run_polling(
        allowed_updates=Update.ALL_TYPES
    )


if __name__ == "__main__":
    main()
