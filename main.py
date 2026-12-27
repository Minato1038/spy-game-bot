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
