
import os
import random
import logging
from collections import Counter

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

logging.basicConfig(level=logging.INFO)
TOKEN = os.getenv("BOT_TOKEN")

GAMES = {
    "roulette": ("🔫 Russian Roulette", 2, 2),
    "spy": ("🕵️ Spy Game", 3, 9),
    "poison": ("☠️ Poison Threat", 2, 12),
    "ttt": ("❌ Tic-Tac-Toe", 2, 2),
    "rps": ("✊ Rock Paper Scissors", 2, 2),
    "treasure": ("🏴‍☠️ Hidden Treasure", 2, 12),
    "space": ("🚀 Space Impostor", 4, 12),
}

games = {}
started_users = set()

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


def name(user):
    return user.first_name or user.username or str(user.id)


def get_game(chat_id):
    return games.get(chat_id)


def player_list(game):
    return list(game["players"].keys())


def is_group(update):
    return update.effective_chat.type in ("group", "supergroup")


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_chat.type == "private":
        started_users.add(update.effective_user.id)
        await update.message.reply_text(
            "🤖 WELCOME TO VEGAPUNK CHALLENGE ARENA!\n\n"
            "You are ready to play.\n"
            "Return to your group and use /challenge.\n\n"
            "Use /help for commands."
        )
    else:
        await update.message.reply_text(
            "Open my private chat and send /start first!"
        )


async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "🎮 CHALLENGE ARENA COMMANDS\n\n"
        "/challenge - Open game menu\n"
        "/games - Show all games\n"
        "/players - Show players\n"
        "/cancel - Cancel current game\n"
        "/help - Show instructions\n\n"
        "Select games using the buttons!"
    )


async def games_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    message = "🎮 AVAILABLE GAMES\n\n"
    for title, minimum, maximum in GAMES.values():
        message += f"{title}\nPlayers: {minimum}-{maximum}\n\n"
    await update.message.reply_text(message)


async def challenge(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_group(update):
        await update.message.reply_text(
            "Add me to a group to start playing!"
        )
        return

    keyboard = []
    for key, (title, minimum, maximum) in GAMES.items():
        keyboard.append([
            InlineKeyboardButton(
                f"{title} ({minimum}-{maximum})",
                callback_data=f"choose:{key}"
            )
        ])

    await update.message.reply_text(
        "🎮 VEGAPUNK CHALLENGE ARENA\n\n"
        "Choose your game below!",
        reply_markup=InlineKeyboardMarkup(keyboard)
    )


async def choose_game(query, context, key):
    chat_id = query.message.chat_id
    user = query.from_user

    if key not in GAMES:
        await query.answer("Unknown game!", show_alert=True)
        return

    if chat_id in games:
        await query.answer(
            "A game is already active in this group!",
            show_alert=True
        )
        return

    if user.id not in started_users:
        await query.answer(
            "Send /start to me in private first!",
            show_alert=True
        )
        return

    title, minimum, maximum = GAMES[key]

    games[chat_id] = {
        "type": key,
        "title": title,
        "creator": user.id,
        "players": {user.id: name(user)},
        "phase": "lobby",
        "votes": {},
        "moves": {},
        "turn": 0,
        "round": 0,
        "used": [],
        "tasks": set(),
    }

    await query.answer("Game selected!")

    keyboard = [
        [InlineKeyboardButton("➕ Join Game", callback_data="join")],
        [InlineKeyboardButton("▶️ Start Game", callback_data="begin")],
        [InlineKeyboardButton("❌ Cancel", callback_data="cancel")],
    ]

    await query.edit_message_text(
        f"🎮 {title}\n\n"
        f"👤 Host: {name(user)}\n"
        f"👥 Players: 1/{maximum}\n"
        f"Minimum required: {minimum}\n\n"
        "Players can join using the button below!",
        reply_markup=InlineKeyboardMarkup(keyboard)
    )


async def join_game(query):
    chat_id = query.message.chat_id
    user = query.from_user
    game = get_game(chat_id)

    if not game or game["phase"] != "lobby":
        await query.answer("No open lobby!", show_alert=True)
        return

    if user.id not in started_users:
        await query.answer(
            "Send /start to the bot privately first!",
            show_alert=True
        )
        return

    if user.id in game["players"]:
        await query.answer("You already joined!", show_alert=True)
        return

    _, _, maximum = GAMES[game["type"]]

    if len(game["players"]) >= maximum:
        await query.answer("Game is full!", show_alert=True)
        return

    game["players"][user.id] = name(user)
    await query.answer("You joined the game!")

    await update_lobby(query)


async def update_lobby(query):
    game = get_game(query.message.chat_id)
    if not game:
        return

    minimum = GAMES[game["type"]][1]
    maximum = GAMES[game["type"]][2]

    keyboard = [
        [InlineKeyboardButton("➕ Join Game", callback_data="join")],
        [InlineKeyboardButton("▶️ Start Game", callback_data="begin")],
        [InlineKeyboardButton("❌ Cancel", callback_data="cancel")],
    ]

    message = (
        f"🎮 {game['title']}\n\n"
        f"👥 Players: {len(game['players'])}/{maximum}\n"
        f"Minimum required: {minimum}\n\n"
        "👤 Joined players:\n"
    )

    for i, player in enumerate(game["players"].values(), 1):
        message += f"{i}. {player}\n"

    await query.edit_message_text(
        message,
        reply_markup=InlineKeyboardMarkup(keyboard)
    )


async def begin_game(query, context):
    chat_id = query.message.chat_id
    game = get_game(chat_id)

    if not game or game["phase"] != "lobby":
        await query.answer("No open lobby!", show_alert=True)
        return

    if query.from_user.id != game["creator"]:
        await query.answer("Only the host can start!", show_alert=True)
        return

    players = player_list(game)
    key = game["type"]
    minimum = GAMES[key][1]

    if len(players) < minimum:
        await query.answer(
            f"Need at least {minimum} players!",
            show_alert=True
        )
        return

    game["phase"] = "playing"
    await query.answer("Game started!")

    if key == "spy":
        await start_spy(query, context)
    elif key == "poison":
        await start_poison(query, context)
    elif key == "space":
        await start_space(query, context)
    elif key == "ttt":
        await start_ttt(query)
    elif key == "rps":
        await start_rps(query)
    elif key == "roulette":
        await start_roulette(query)
    elif key == "treasure":
        await start_treasure(query)


async def start_spy(query, context):
    chat_id = query.message.chat_id
    game = games[chat_id]
    players = player_list(game)

    spy = random.choice(players)
    normal, different = random.choice(WORDS)

    failed = []

    for user_id in players:
        word = different if user_id == spy else normal
        try:
            await context.bot.send_message(
                user_id,
                f"🕵️ SPY GAME\n\n"
                f"🔐 YOUR SECRET WORD: {word}\n\n"
                "Keep it secret!"
            )
        except Exception:
            failed.append(game["players"][user_id])

    if failed:
        games.pop(chat_id, None)
        await query.message.reply_text(
            "❌ Could not DM these players:\n"
            + "\n".join(failed)
            + "\n\nAsk them to send /start and create a new game."
        )
        return

    game["spy"] = spy
    game["words"] = (normal, different)

    await query.message.reply_text(
        "🕵️ SPY GAME STARTED!\n\n"
        "Secret words have been sent privately.\n"
        "Discuss and find the spy!\n\n"
        "Use /vote when ready."
    )


async def start_poison(query, context):
    chat_id = query.message.chat_id
    game = games[chat_id]
    players = player_list(game)
    poisoner = random.choice(players)

    try:
        await context.bot.send_message(
            poisoner,
            "☠️ POISON THREAT\n\n"
            "You secretly hold the poison card!\n"
            "Keep your identity hidden."
        )
    except Exception:
        games.pop(chat_id, None)
        await query.message.reply_text(
            "A private message failed. Ask everyone to send /start."
        )
        return

    game["poisoner"] = poisoner
    await query.message.reply_text(
        "☠️ POISON THREAT STARTED!\n\n"
        "One player secretly holds the poison card.\n"
        "Discuss and find them!\n\n"
        "Use /vote to accuse someone."
    )


async def start_space(query, context):
    chat_id = query.message.chat_id
    game = games[chat_id]
    players = player_list(game)
    impostor = random.choice(players)

    failed = []

    for user_id in players:
        role = "🚨 IMPOSTOR" if user_id == impostor else "🧑‍🚀 CREWMATE"
        try:
            await context.bot.send_message(
                user_id,
                f"🚀 SPACE IMPOSTOR\n\n"
                f"Your secret role: {role}\n\n"
                "Keep your role secret!"
            )
        except Exception:
            failed.append(game["players"][user_id])

    if failed:
        games.pop(chat_id, None)
        await query.message.reply_text(
            "Could not DM: " + ", ".join(failed)
            + "\nAsk them to send /start and create a new game."
        )
        return

    game["impostor"] = impostor
    game["phase"] = "tasks"

    keyboard = [[
        InlineKeyboardButton("🔧 Complete Task", callback_data="task")
    ], [
        InlineKeyboardButton("🗳️ Emergency Meeting", callback_data="meeting")
    ]]

    await query.message.reply_text(
        "🚀 SPACE IMPOSTOR STARTED!\n\n"
        "Crewmates: complete your tasks!\n"
        "Impostor: blend in and avoid suspicion.\n\n"
        "Crewmates must complete 2 tasks each.\n"
        "Use the buttons below!",
        reply_markup=InlineKeyboardMarkup(keyboard)
    )


async def start_roulette(query):
    chat_id = query.message.chat_id
    game = games[chat_id]
    game["turn"] = 0
    game["used"] = []
    game["danger"] = random.randint(1, 6)

    await roulette_turn(query.message, chat_id)


async def roulette_turn(message, chat_id):
    game = games.get(chat_id)
    if not game:
        return

    players = player_list(game)
    current = players[game["turn"] % len(players)]

    keyboard = [[
        InlineKeyboardButton(
            f"🎴 Card {i}",
            callback_data=f"card:{i}"
        )
        for i in range(1, 7) if i not in game["used"]
    ]]

    await message.reply_text(
        f"🔫 VIRTUAL ROULETTE\n\n"
        f"Current turn: {game['players'][current]}\n"
        "Choose one mystery card.\n"
        "One card is the losing card!",
        reply_markup=InlineKeyboardMarkup(keyboard)
    )


async def pick_card(query):
    chat_id = query.message.chat_id
    game = get_game(chat_id)

    if not game or game["phase"] != "playing":
        await query.answer("Game is not active!")
        return

    players = player_list(game)
    current = players[game["turn"] % len(players)]

    if query.from_user.id != current:
        await query.answer("Wait for your turn!", show_alert=True)
        return

    card = int(query.data.split(":")[1])

    if card in game["used"]:
        await query.answer("This card was already picked!")
        return

    game["used"].append(card)
    await query.answer("Card selected!")

    if card == game["danger"]:
        loser = game["players"][current]
        winner = game["players"][
            players[(game["turn"] + 1) % len(players)]
        ]
        game["phase"] = "finished"
        await query.message.reply_text(
            f"🎴 Card {card} was the losing card!\n\n"
            f"🏆 Winner: {winner}\n"
            f"❌ Lost this round: {loser}"
        )
        return

    if len(game["used"]) == 6:
        game["phase"] = "finished"
        await query.message.reply_text(
            "🎉 All cards were safe!\n"
            "The round ended in a draw."
        )
        return

    game["turn"] += 1
    await roulette_turn(query.message, chat_id)


async def start_treasure(query):
    chat_id = query.message.chat_id
    game = games[chat_id]
    game["treasure"] = random.randint(1, 12)
    game["used"] = []
    game["turn"] = 0

    await treasure_turn(query.message, chat_id)


async def treasure_turn(message, chat_id):
    game = get_game(chat_id)
    if not game:
        return

    players = player_list(game)
    current = players[game["turn"] % len(players)]

    available = [
        i for i in range(1, 13)
        if i not in game["used"]
    ]

    keyboard = []
    for start in range(0, len(available), 4):
        keyboard.append([
            InlineKeyboardButton(
                f"📦 {i}",
                callback_data=f"treasure:{i}"
            )
            for i in available[start:start + 4]
        ])

    await message.reply_text(
        f"🏴‍☠️ HIDDEN TREASURE\n\n"
        f"Turn: {game['players'][current]}\n"
        "Choose a hidden box!",
        reply_markup=InlineKeyboardMarkup(keyboard)
    )


async def pick_treasure(query):
    chat_id = query.message.chat_id
    game = get_game(chat_id)

    if not game or game["phase"] != "playing":
        await query.answer("Game ended!")
        return

    players = player_list(game)
    current = players[game["turn"] % len(players)]
    box = int(query.data.split(":")[1])

    if query.from_user.id != current:
        await query.answer("Wait for your turn!", show_alert=True)
        return

    if box in game["used"]:
        await query.answer("Already opened!")
        return

    game["used"].append(box)
    await query.answer("Box opened!")

    if box == game["treasure"]:
        game["phase"] = "finished"
        await query.message.reply_text(
            f"💎 TREASURE FOUND!\n\n"
            f"🏆 Winner: {game['players'][current]}"
        )
        return

    await query.message.reply_text(
        f"📦 Box {box} was empty!"
    )

    if len(game["used"]) == 12:
        game["phase"] = "finished"
        await query.message.reply_text("No treasure found! Draw!")
        return

    game["turn"] += 1
    await treasure_turn(query.message, chat_id)


async def start_ttt(query):
    chat_id = query.message.chat_id
    game = games[chat_id]
    game["board"] = [" "] * 9
    game["turn"] = 0
    game["symbols"] = {
        player_list(game)[0]: "❌",
        player_list(game)[1]: "⭕",
    }
    await show_board(query.message, chat_id)


async def show_board(message, chat_id):
    game = get_game(chat_id)
    if not game:
        return

    board = game["board"]
    keyboard = []

    for row in range(3):
        buttons = []
        for col in range(3):
            index = row * 3 + col
            label = board[index] if board[index] != " " else "▫️"
            buttons.append(
                InlineKeyboardButton(
                    label,
                    callback_data=f"ttt:{index}"
                )
            )
        keyboard.append(buttons)

    players = player_list(game)
    current = players[game["turn"] % 2]

    await message.reply_text(
        f"❌ TIC-TAC-TOE ⭕\n\n"
        f"Turn: {game['players'][current]} "
        f"({game['symbols'][current]})",
        reply_markup=InlineKeyboardMarkup(keyboard)
    )


async def ttt_move(query):
    chat_id = query.message.chat_id
    game = get_game(chat_id)

    if not game or game["phase"] != "playing":
        await query.answer("Game ended!")
        return

    players = player_list(game)
    current = players[game["turn"] % 2]
    index = int(query.data.split(":")[1])

    if query.from_user.id != current:
        await query.answer("Not your turn!", show_alert=True)
        return

    if game["board"][index] != " ":
        await query.answer("That box is occupied!")
        return

    symbol = game["symbols"][current]
    game["board"][index] = symbol
    await query.answer("Move recorded!")

    board = game["board"]
    wins = [
        (0, 1, 2), (3, 4, 5), (6, 7, 8),
        (0, 3, 6), (1, 4, 7), (2, 5, 8),
        (0, 4, 8), (2, 4, 6),
    ]

    winner = any(
        board[a] == board[b] == board[c] == symbol
        for a, b, c in wins
    )

    if winner:
        game["phase"] = "finished"
        await query.message.reply_text(
            f"🏆 {game['players'][current]} wins!"
        )
        return

    if " " not in board:
        game["phase"] = "finished"
        await query.message.reply_text("🤝 It's a draw!")
        return

    game["turn"] += 1
    await show_board(query.message, chat_id)


async def start_rps(query):
    chat_id = query.message.chat_id
    game = games[chat_id]
    game["moves"] = {}

    keyboard = [[
        InlineKeyboardButton("🪨 Rock", callback_data="rps:rock"),
        InlineKeyboardButton("📄 Paper", callback_data="rps:paper"),
        InlineKeyboardButton("✂️ Scissors", callback_data="rps:scissors"),
    ]]

    await query.message.reply_text(
        "✊ ROCK PAPER SCISSORS\n\n"
        "Both players choose secretly!",
        reply_markup=InlineKeyboardMarkup(keyboard)
    )


async def rps_move(query):
    chat_id = query.message.chat_id
    game = get_game(chat_id)

    if not game or game["phase"] != "playing":
        await query.answer("Game ended!")
        return

    user_id = query.from_user.id

    if user_id not in game["players"]:
        await query.answer("You are not playing!", show_alert=True)
        return

    if user_id in game["moves"]:
        await query.answer("You already selected!", show_alert=True)
        return

    move = query.data.split(":")[1]
    game["moves"][user_id] = move
    await query.answer("Your choice is locked!")

    if len(game["moves"]) < 2:
        await query.message.reply_text(
            f"✅ {game['players'][user_id]} has chosen."
        )
        return

    players = player_list(game)
    a, b = players
    m1, m2 = game["moves"][a], game["moves"][b]

    if m1 == m2:
        result = "🤝 DRAW!"
    elif (m1, m2) in [
        ("rock", "scissors"),
        ("paper", "rock"),
        ("scissors", "paper"),
    ]:
        result = f"🏆 {game['players'][a]} wins!"
    else:
        result = f"🏆 {game['players'][b]} wins!"

    game["phase"] = "finished"

    await query.message.reply_text(
        f"✊ RESULTS\n\n"
        f"{game['players'][a]}: {m1}\n"
        f"{game['players'][b]}: {m2}\n\n"
        f"{result}"
    )


async def open_vote(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat_id = update.effective_chat.id
    game = get_game(chat_id)

    if not game or game["phase"] not in ("playing", "tasks"):
        await update.message.reply_text("No game ready for voting!")
        return

    if game["type"] not in ("spy", "poison", "space"):
        await update.message.reply_text(
            "Voting is not available in this game."
        )
        return

    await create_vote(update.message, chat_id)


async def create_vote(message, chat_id):
    game = get_game(chat_id)
    if not game:
        return

    game["phase"] = "voting"
    game["votes"] = {}

    keyboard = []
    for user_id, player_name in game["players"].items():
        keyboard.append([
            InlineKeyboardButton(
                f"🗳 {player_name}",
                callback_data=f"vote:{user_id}"
            )
        ])

    await message.reply_text(
        "🗳️ VOTING TIME!\n\n"
        "Choose the person you suspect!",
        reply_markup=InlineKeyboardMarkup(keyboard)
    )


async def vote(query):
    chat_id = query.message.chat_id
    game = get_game(chat_id)

    if not game or game["phase"] != "voting":
        await query.answer("Voting is closed!", show_alert=True)
        return

    voter = query.from_user.id
    target = int(query.data.split(":")[1])

    if voter not in game["players"]:
        await query.answer("You are not playing!", show_alert=True)
        return

    if voter in game["votes"]:
        await query.answer("You already voted!", show_alert=True)
        return

    if voter == target:
        await query.answer("You cannot vote for yourself!", show_alert=True)
        return

    game["votes"][voter] = target
    await query.answer("Vote recorded!")

    if len(game["votes"]) == len(game["players"]):
        await finish_vote(query.message, chat_id)


async def finish_vote(message, chat_id):
    game = get_game(chat_id)
    if not game:
        return

    counts = Counter(game["votes"].values())
    highest = max(counts.values())
    leaders = [
        player for player, count in counts.items()
        if count == highest
    ]

    result = "🗳️ VOTING RESULTS\n\n"

    for user_id, player_name in game["players"].items():
        result += f"{player_name}: {counts.get(user_id, 0)} vote(s)\n"

    if len(leaders) != 1:
        result += "\n⚖️ Voting ended in a tie."
        game["phase"] = "finished"
        await message.reply_text(result)
        return

    selected = leaders[0]
    key = game["type"]

    if key == "spy":
        secret = game["spy"]
    elif key == "poison":
        secret = game["poisoner"]
    else:
        secret = game["impostor"]

    result += f"\n🔎 Selected: {game['players'][selected]}\n"

    if selected == secret:
        result += "🎉 The hidden player was found!"
    else:
        result += "❌ The hidden player escaped the vote!"

    if key == "spy":
        normal, different = game["words"]
        result += (
            f"\n\n🕵️ Spy: {game['players'][secret]}"
            f"\nNormal word: {normal}"
            f"\nSpy word: {different}"
        )
    elif key == "poison":
        result += f"\n☠️ Poison holder: {game['players'][secret]}"
    else:
        result += f"\n🚨 Impostor: {game['players'][secret]}"

    game["phase"] = "finished"
    await message.reply_text(result)


async def task_button(query):
    chat_id = query.message.chat_id
    game = get_game(chat_id)

    if not game or game["phase"] != "tasks":
        await query.answer("Tasks are closed!")
        return

    user_id = query.from_user.id

    if user_id not in game["players"]:
        await query.answer("You are not playing!")
        return

    if user_id == game["impostor"]:
        await query.answer(
            "You are the impostor! You cannot complete crew tasks.",
            show_alert=True
        )
        return

    if user_id in game["tasks"]:
        await query.answer("You already completed your task!")
        return

    game["tasks"].add(user_id)
    await query.answer("Task completed!")

    crew = [
        p for p in game["players"]
        if p != game["impostor"]
    ]

    await query.message.reply_text(
        f"🔧 Task completed by {game['players'][user_id]}!\n"
        f"Progress: {len(game['tasks'])}/{len(crew)}"
    )

    if len(game["tasks"]) == len(crew):
        game["phase"] = "finished"
        await query.message.reply_text(
            "🎉 CREWMATES WIN!\n\n"
            "All tasks completed!\n"
            f"Impostor: {game['players'][game['impostor']]}"
        )


async def meeting_button(query):
    chat_id = query.message.chat_id
    game = get_game(chat_id)

    if not game or game["phase"] != "tasks":
        await query.answer("Meeting unavailable!")
        return

    if query.from_user.id not in game["players"]:
        await query.answer("You are not playing!")
        return

    await query.answer("Emergency meeting called!")
    await create_vote(query.message, chat_id)


async def players_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    game = get_game(update.effective_chat.id)

    if not game:
        await update.message.reply_text("No active game!")
        return

    message = "👥 CURRENT PLAYERS\n\n"

    for i, player_name in enumerate(game["players"].values(), 1):
        message += f"{i}. {player_name}\n"

    await update.message.reply_text(message)


async def cancel_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat_id = update.effective_chat.id

    if chat_id not in games:
        await update.message.reply_text("No active game!")
        return

    game = games[chat_id]

    if update.effective_user.id != game["creator"]:
        await update.message.reply_text("Only the host can cancel!")
        return

    del games[chat_id]
    await update.message.reply_text("❌ Game cancelled!")


async def callbacks(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    data = query.data

    if data.startswith("choose:"):
        await choose_game(query, context, data.split(":")[1])
    elif data == "join":
        await join_game(query)
    elif data == "begin":
        await begin_game(query, context)
    elif data == "cancel":
        chat_id = query.message.chat_id
        game = get_game(chat_id)

        if not game:
            await query.answer("No active game!")
        elif query.from_user.id != game["creator"]:
            await query.answer("Only host can cancel!", show_alert=True)
        else:
            del games[chat_id]
            await query.answer("Game cancelled!")
            await query.message.reply_text("❌ Game cancelled!")
    elif data.startswith("card:"):
        await pick_card(query)
    elif data.startswith("treasure:"):
        await pick_treasure(query)
    elif data.startswith("ttt:"):
        await ttt_move(query)
    elif data.startswith("rps:"):
        await rps_move(query)
    elif data.startswith("vote:"):
        await vote(query)
    elif data == "task":
        await task_button(query)
    elif data == "meeting":
        await meeting_button(query)


def main():
    if not TOKEN:
        raise RuntimeError("BOT_TOKEN is missing!")

    app = Application.builder().token(TOKEN).build()

    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("help", help_command))
    app.add_handler(CommandHandler("challenge", challenge))
    app.add_handler(CommandHandler("games", games_command))
    app.add_handler(CommandHandler("players", players_command))
    app.add_handler(CommandHandler("cancel", cancel_command))
    app.add_handler(CommandHandler("vote", open_vote))

    app.add_handler(CallbackQueryHandler(callbacks))

    print("🎮 VEGAPUNK CHALLENGE ARENA IS RUNNING!")
    app.run_polling()


if __name__ == "__main__":
    main()
