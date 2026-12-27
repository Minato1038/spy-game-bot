import os
import random
import logging
from collections import Counter

from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import (
    Application,
    CommandHandler,
    CallbackQueryHandler,
    ContextTypes,
)

logging.basicConfig(level=logging.INFO)

TOKEN = os.getenv("BOT_TOKEN")

# Players who have started the bot privately
started_users = set()

# One game per Telegram group
games = {}

# Large secret word bank
WORDS = [
    # Anime
    ("Naruto", "Sasuke"),
    ("Gojo", "Geto"),
    ("Luffy", "Zoro"),
    ("Ichigo", "Rukia"),
    ("Goku", "Vegeta"),
    ("Light", "L"),
    ("Tanjiro", "Zenitsu"),
    ("Eren", "Armin"),
    ("Kakashi", "Obito"),
    ("Madara", "Hashirama"),
    ("Itachi", "Shisui"),
    ("Minato", "Tobirama"),
    ("Jiraiya", "Orochimaru"),
    ("Sakura", "Hinata"),
    ("Nezuko", "Kanao"),
    ("Sukuna", "Mahito"),
    ("Megumi", "Yuta"),
    ("Denji", "Aki"),
    ("Power", "Makima"),
    ("Killua", "Gon"),
    ("Hisoka", "Chrollo"),
    ("Natsu", "Gray"),
    ("Asta", "Yuno"),
    ("Rimuru", "Milim"),
    ("Anya", "Yor"),
    ("Levi", "Mikasa"),
    ("Shanks", "Mihawk"),
    ("Ace", "Sabo"),
    ("Law", "Kid"),
    ("Deku", "Bakugo"),

    # Superheroes and fictional characters
    ("Batman", "Superman"),
    ("Iron Man", "Captain America"),
    ("Spider-Man", "Deadpool"),
    ("Joker", "Riddler"),
    ("Thor", "Loki"),
    ("Hulk", "Abomination"),
    ("Wonder Woman", "Supergirl"),
    ("Flash", "Quicksilver"),
    ("Black Panther", "Aquaman"),
    ("Shrek", "Donkey"),
    ("Harry Potter", "Ron Weasley"),
    ("Hermione", "Luna"),
    ("Darth Vader", "Kylo Ren"),
    ("Yoda", "Grogu"),
    ("Elsa", "Anna"),

    # Food and drinks
    ("Pizza", "Burger"),
    ("Pasta", "Noodles"),
    ("Coffee", "Tea"),
    ("Milk", "Juice"),
    ("Cake", "Cupcake"),
    ("Ice Cream", "Milkshake"),
    ("Chocolate", "Candy"),
    ("Sandwich", "Burger"),
    ("Dosa", "Idli"),
    ("Samosa", "Kachori"),
    ("Biryani", "Pulao"),
    ("Mango", "Papaya"),
    ("Apple", "Pear"),
    ("Banana", "Plantain"),
    ("Orange", "Lemon"),
    ("Watermelon", "Muskmelon"),
    ("Popcorn", "Nachos"),
    ("French Fries", "Potato Wedges"),
    ("Pancake", "Waffle"),
    ("Donut", "Bagel"),
    ("Honey", "Maple Syrup"),
    ("Soup", "Stew"),
    ("Cheese", "Butter"),
    ("Yogurt", "Ice Cream"),
    ("Coconut", "Pineapple"),

    # Animals
    ("Lion", "Tiger"),
    ("Cat", "Dog"),
    ("Wolf", "Fox"),
    ("Eagle", "Hawk"),
    ("Shark", "Dolphin"),
    ("Whale", "Octopus"),
    ("Snake", "Lizard"),
    ("Crocodile", "Alligator"),
    ("Butterfly", "Moth"),
    ("Penguin", "Panda"),
    ("Horse", "Donkey"),
    ("Rabbit", "Hare"),
    ("Deer", "Antelope"),
    ("Camel", "Llama"),
    ("Frog", "Toad"),
    ("Bee", "Wasp"),
    ("Owl", "Bat"),
    ("Peacock", "Parrot"),
    ("Elephant", "Rhino"),
    ("Giraffe", "Zebra"),
    ("Chicken", "Duck"),
    ("Goat", "Sheep"),
    ("Mouse", "Rat"),
    ("Seal", "Sea Lion"),
    ("Turtle", "Tortoise"),

    # Countries and places
    ("India", "Pakistan"),
    ("Japan", "China"),
    ("France", "Italy"),
    ("Germany", "Austria"),
    ("Brazil", "Argentina"),
    ("Canada", "USA"),
    ("England", "Scotland"),
    ("Nepal", "Bhutan"),
    ("Egypt", "Greece"),
    ("Australia", "New Zealand"),
    ("Delhi", "Mumbai"),
    ("Ahmedabad", "Surat"),
    ("Tokyo", "Seoul"),
    ("London", "Paris"),
    ("Dubai", "Abu Dhabi"),
    ("New York", "Los Angeles"),
    ("Goa", "Kerala"),
    ("Rajasthan", "Gujarat"),
    ("Mount Everest", "K2"),
    ("Sahara", "Gobi"),

    # Sports
    ("Football", "Basketball"),
    ("Cricket", "Baseball"),
    ("Tennis", "Badminton"),
    ("Hockey", "Rugby"),
    ("Swimming", "Diving"),
    ("Boxing", "Wrestling"),
    ("Chess", "Ludo"),
    ("Volleyball", "Handball"),
    ("Formula 1", "MotoGP"),
    ("Golf", "Mini Golf"),
    ("Olympics", "Asian Games"),
    ("Goalkeeper", "Defender"),
    ("Referee", "Umpire"),
    ("Stadium", "Arena"),
    ("Bat", "Racket"),

    # Technology
    ("Mobile", "Tablet"),
    ("Laptop", "Computer"),
    ("Instagram", "Snapchat"),
    ("YouTube", "Netflix"),
    ("Telegram", "WhatsApp"),
    ("Keyboard", "Mouse"),
    ("Camera", "Binoculars"),
    ("Headphones", "Speakers"),
    ("Clock", "Watch"),
    ("Printer", "Scanner"),
    ("Google", "Bing"),
    ("Chrome", "Firefox"),
    ("Android", "iOS"),
    ("WiFi", "Bluetooth"),
    ("USB", "Memory Card"),
    ("Robot", "Android"),
    ("Drone", "Helicopter"),
    ("Microphone", "Megaphone"),
    ("Projector", "Television"),
    ("Charger", "Power Bank"),

    # Professions
    ("Doctor", "Nurse"),
    ("Teacher", "Professor"),
    ("Police", "Detective"),
    ("Pilot", "Captain"),
    ("Chef", "Waiter"),
    ("Artist", "Painter"),
    ("Singer", "Musician"),
    ("Actor", "Director"),
    ("Scientist", "Researcher"),
    ("Lawyer", "Judge"),
    ("Farmer", "Gardener"),
    ("Engineer", "Architect"),
    ("Photographer", "Cameraman"),
    ("Journalist", "Reporter"),
    ("Firefighter", "Paramedic"),
    ("Astronaut", "Pilot"),
    ("Tailor", "Fashion Designer"),
    ("Mechanic", "Electrician"),
    ("Librarian", "Author"),
    ("Security Guard", "Bodyguard"),

    # Nature and weather
    ("Sun", "Moon"),
    ("Earth", "Mars"),
    ("Star", "Planet"),
    ("Ocean", "River"),
    ("Mountain", "Hill"),
    ("Forest", "Jungle"),
    ("Desert", "Beach"),
    ("Rain", "Snow"),
    ("Thunder", "Lightning"),
    ("Summer", "Winter"),
    ("Spring", "Autumn"),
    ("Cloud", "Fog"),
    ("Volcano", "Earthquake"),
    ("Lake", "Pond"),
    ("Waterfall", "Fountain"),
    ("Flower", "Leaf"),
    ("Rose", "Tulip"),
    ("Cactus", "Bamboo"),
    ("Storm", "Hurricane"),
    ("Ice", "Steam"),

    # Everyday objects
    ("Pencil", "Pen"),
    ("Book", "Notebook"),
    ("Chair", "Sofa"),
    ("Bed", "Sofa"),
    ("Mirror", "Window"),
    ("Door", "Gate"),
    ("Bottle", "Jar"),
    ("Cup", "Mug"),
    ("Plate", "Bowl"),
    ("Spoon", "Fork"),
    ("Knife", "Scissors"),
    ("Umbrella", "Raincoat"),
    ("Wallet", "Purse"),
    ("Shoes", "Slippers"),
    ("Shirt", "Jacket"),
    ("Glasses", "Sunglasses"),
    ("Comb", "Brush"),
    ("Towel", "Blanket"),
    ("Fan", "Air Conditioner"),
    ("Key", "Lock"),

    # Buildings and transport
    ("Car", "Bus"),
    ("Train", "Metro"),
    ("Airplane", "Helicopter"),
    ("Ship", "Submarine"),
    ("Bicycle", "Motorcycle"),
    ("Hospital", "Clinic"),
    ("Airport", "Railway Station"),
    ("Hotel", "Restaurant"),
    ("Library", "Bookstore"),
    ("Museum", "Art Gallery"),
    ("Castle", "Palace"),
    ("School", "College"),
    ("Temple", "Church"),
    ("Bridge", "Tunnel"),
    ("Taxi", "Auto Rickshaw"),
    ("Truck", "Van"),
    ("Boat", "Ferry"),
    ("Elevator", "Escalator"),
    ("Stadium", "Gym"),
    ("Cinema", "Theatre"),

    # Fantasy and adventure
    ("King", "Queen"),
    ("Prince", "Princess"),
    ("Sword", "Dagger"),
    ("Shield", "Armor"),
    ("Crown", "Throne"),
    ("Pirate", "Ninja"),
    ("Spy", "Detective"),
    ("Vampire", "Werewolf"),
    ("Ghost", "Zombie"),
    ("Magic", "Science"),
    ("Dragon", "Phoenix"),
    ("Wizard", "Witch"),
    ("Fairy", "Elf"),
    ("Giant", "Troll"),
    ("Mermaid", "Siren"),
    ("Treasure", "Gold"),
    ("Map", "Compass"),
    ("Rocket", "Satellite"),
    ("Kingdom", "Empire"),
    ("Castle", "Fortress"),

    # General concepts
    ("Dream", "Nightmare"),
    ("Secret", "Mystery"),
    ("Friend", "Enemy"),
    ("Truth", "Lie"),
    ("Silence", "Noise"),
    ("Freedom", "Justice"),
    ("Luck", "Destiny"),
    ("War", "Battle"),
    ("Love", "Friendship"),
    ("Fear", "Surprise"),
    ("Day", "Night"),
    ("Morning", "Evening"),
    ("Question", "Answer"),
    ("Past", "Future"),
    ("Success", "Victory"),
    ("Rich", "Famous"),
    ("Fire", "Smoke"),
    ("Gold", "Silver"),
    ("Diamond", "Ruby"),
    ("Password", "Username"),
]


def player_name(user):
    return user.first_name or user.username or str(user.id)


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user

    if update.effective_chat.type == "private":
        started_users.add(user.id)
        await update.message.reply_text(
            "🕵️ WELCOME TO SPY GAME!\n\n"
            "You have activated the bot.\n"
            "Now return to your game group and use /join.\n\n"
            "Use /help for instructions."
        )
    else:
        await update.message.reply_text(
            "Open my private chat and send /start first!"
        )


async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "🕵️ SPY GAME COMMANDS\n\n"
        "/spy - Create a new game\n"
        "/join - Join the game\n"
        "/leave - Leave the lobby\n"
        "/players - Show players\n"
        "/startgame - Deal secret words\n"
        "/vote - Open voting\n"
        "/endgame - End the game\n\n"
        "Minimum players: 5\n"
        "Spies per round: 1\n"
        "Everyone must privately send /start first."
    )


async def create_game(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat_id = update.effective_chat.id

    if chat_id in games:
        await update.message.reply_text(
            "A game already exists! Use /join."
        )
        return

    games[chat_id] = {
        "players": {},
        "phase": "lobby",
        "spy": None,
        "votes": {},
        "words": None,
    }

    await update.message.reply_text(
        "🕵️ SPY GAME CREATED!\n\n"
        "Use /join to enter.\n"
        "Minimum 5 players required."
    )


async def join_game(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat_id = update.effective_chat.id
    user = update.effective_user

    if chat_id not in games:
        await update.message.reply_text("Create a game first using /spy.")
        return

    game = games[chat_id]

    if game["phase"] != "lobby":
        await update.message.reply_text("The game has already started.")
        return

    if user.id not in started_users:
        await update.message.reply_text(
            "⚠️ First open my private chat and send /start.\n"
            "Then return here and use /join."
        )
        return

    if user.id in game["players"]:
        await update.message.reply_text("You already joined!")
        return

    game["players"][user.id] = player_name(user)

    await update.message.reply_text(
        f"✅ {player_name(user)} joined!\n"
        f"Players: {len(game['players'])}"
    )


async def leave_game(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat_id = update.effective_chat.id
    user_id = update.effective_user.id

    if chat_id not in games:
        await update.message.reply_text("There is no active game.")
        return

    game = games[chat_id]

    if game["phase"] != "lobby":
        await update.message.reply_text(
            "You cannot leave after the game starts."
        )
        return

    if user_id not in game["players"]:
        await update.message.reply_text("You are not in the game.")
        return

    del game["players"][user_id]
    await update.message.reply_text("You left the game.")


async def show_players(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat_id = update.effective_chat.id

    if chat_id not in games:
        await update.message.reply_text("No game exists. Use /spy.")
        return

    players = games[chat_id]["players"]

    if not players:
        await update.message.reply_text("No players have joined yet.")
        return

    message = "👥 SPY GAME PLAYERS\n\n"

    for number, name in enumerate(players.values(), 1):
        message += f"{number}. {name}\n"

    message += f"\nTotal players: {len(players)}"
    await update.message.reply_text(message)


async def start_game(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat_id = update.effective_chat.id

    if chat_id not in games:
        await update.message.reply_text("Create a game first using /spy.")
        return

    game = games[chat_id]

    if game["phase"] != "lobby":
        await update.message.reply_text("The game has already started.")
        return

    players = list(game["players"].keys())

    if len(players) < 5:
        await update.message.reply_text(
            f"❌ Minimum 5 players required.\n"
            f"Current players: {len(players)}"
        )
        return

    spy_id = random.choice(players)
    normal_word, spy_word = random.choice(WORDS)

    failed = []

    for user_id in players:
        word = spy_word if user_id == spy_id else normal_word

        try:
            await context.bot.send_message(
                chat_id=user_id,
                text=(
                    "🕵️ SPY GAME — YOUR SECRET WORD\n\n"
                    f"🔐 YOUR WORD: {word}\n\n"
                    "Do not reveal your word!"
                ),
            )
        except Exception:
            failed.append(game["players"][user_id])

    if failed:
        await update.message.reply_text(
            "❌ Could not send private messages to:\n"
            + "\n".join(failed)
            + "\n\nAsk these players to open the bot and send /start. "
              "Then create a new game."
        )
        games.pop(chat_id, None)
        return

    game["spy"] = spy_id
    game["words"] = (normal_word, spy_word)
    game["phase"] = "playing"

    await update.message.reply_text(
        "🔥 GAME STARTED!\n\n"
        "Secret words have been sent privately.\n"
        "Discuss in the group and find the spy!\n\n"
        "Use /vote when ready."
    )


async def open_vote(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat_id = update.effective_chat.id

    if chat_id not in games:
        await update.message.reply_text("No game exists.")
        return

    game = games[chat_id]

    if game["phase"] != "playing":
        await update.message.reply_text("The game is not ready for voting.")
        return

    game["phase"] = "voting"
    game["votes"] = {}

    keyboard = []

    for user_id, name in game["players"].items():
        keyboard.append([
            InlineKeyboardButton(
                f"🗳 {name}",
                callback_data=f"vote:{chat_id}:{user_id}"
            )
        ])

    await update.message.reply_text(
        "🗳 VOTING TIME!\n\n"
        "Choose the player you suspect is the spy.\n"
        "You can vote only once.",
        reply_markup=InlineKeyboardMarkup(keyboard),
    )


async def handle_vote(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()

    try:
        _, chat_id_text, target_text = query.data.split(":")
        chat_id = int(chat_id_text)
        target_id = int(target_text)
    except (ValueError, TypeError):
        return

    game = games.get(chat_id)

    if not game or game["phase"] != "voting":
        await query.answer("Voting is closed!", show_alert=True)
        return

    voter_id = query.from_user.id

    if voter_id not in game["players"]:
        await query.answer("You are not a player!", show_alert=True)
        return

    if target_id not in game["players"]:
        await query.answer("Invalid player!", show_alert=True)
        return

    if voter_id in game["votes"]:
        await query.answer("You have already voted!", show_alert=True)
        return

    if voter_id == target_id:
        await query.answer("You cannot vote for yourself!", show_alert=True)
        return

    game["votes"][voter_id] = target_id

    await query.answer("Your vote has been recorded!")

    if len(game["votes"]) == len(game["players"]):
        await reveal_results(context, chat_id)


async def reveal_results(context, chat_id):
    game = games.get(chat_id)

    if not game:
        return

    game["phase"] = "finished"

    counts = Counter(game["votes"].values())
    highest = max(counts.values())

    suspects = [
        user_id for user_id, count in counts.items()
        if count == highest
    ]

    spy_id = game["spy"]
    spy_name = game["players"][spy_id]
    normal_word, spy_word = game["words"]

    result = (
        "🏁 SPY GAME RESULTS\n\n"
        f"🕵️ Spy: {spy_name}\n"
        f"🔐 Normal word: {normal_word}\n"
        f"🔐 Spy word: {spy_word}\n\n"
        "🗳 VOTE RESULTS\n"
    )

    for user_id, name in game["players"].items():
        result += f"\n{name}: {counts.get(user_id, 0)} vote(s)"

    if len(suspects) == 1:
        if suspects[0] == spy_id:
            result += "\n\n🎉 THE PLAYERS FOUND THE SPY!"
        else:
            result += (
                f"\n\n❌ The players voted for "
                f"{game['players'][suspects[0]]}, not the spy."
            )
    else:
        result += "\n\n⚖️ It's a tie! No single player was selected."

    result += "\n\nUse /endgame to clear the game."

    await context.bot.send_message(chat_id=chat_id, text=result)


async def end_game(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat_id = update.effective_chat.id

    if chat_id not in games:
        await update.message.reply_text("There is no game to end.")
        return

    del games[chat_id]

    await update.message.reply_text(
        "🛑 SPY GAME ENDED!\n\n"
        "Use /spy to create a new game."
    )


def main():
    if not TOKEN:
        raise RuntimeError("BOT_TOKEN environment variable is missing!")

    app = Application.builder().token(TOKEN).build()

    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("help", help_command))
    app.add_handler(CommandHandler("spy", create_game))
    app.add_handler(CommandHandler("join", join_game))
    app.add_handler(CommandHandler("leave", leave_game))
    app.add_handler(CommandHandler("players", show_players))
    app.add_handler(CommandHandler("startgame", start_game))
    app.add_handler(CommandHandler("vote", open_vote))
    app.add_handler(CommandHandler("endgame", end_game))
    app.add_handler(
        CallbackQueryHandler(handle_vote, pattern=r"^vote:")
    )

    print("🕵️ SPY GAME BOT IS RUNNING!")
    app.run_polling()


if __name__ == "__main__":
    main()
