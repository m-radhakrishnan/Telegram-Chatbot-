import os
from pathlib import Path
from telegram import (
    Update, InlineKeyboardButton, InlineKeyboardMarkup, InputFile,
    ReplyKeyboardMarkup, ReplyKeyboardRemove,
)
from telegram.ext import (
    ApplicationBuilder, CommandHandler, MessageHandler, CallbackQueryHandler,
    ConversationHandler, ContextTypes, filters
)

# Load bot token from local file named 'bot_token.txt' in the script directory
BOT_TOKEN_FILE = "bot_token.txt"
with open(BOT_TOKEN_FILE, "r") as f:
    BOT_TOKEN = f.read().strip()

BASE_DIR = Path("user_data")

# Conversation states for ConversationHandler
(
    CHOOSING,
    SIGNUP_USER,
    SIGNUP_PASS,
    LOGIN_USER,
    LOGIN_PASS,
    FILES_MENU,
    UPLOADING,
) = range(7)

# In-memory user sessions: user_id -> {username, page}
user_sessions = {}

# Persistent reply keyboard with Upload and Logout buttons below the typing box
main_reply_keyboard = ReplyKeyboardMarkup(
    [["⬆️ Upload", "🚪 Logout"]],
    resize_keyboard=True,
    one_time_keyboard=False,
)

def get_user_dir(username: str) -> Path:
    return BASE_DIR / username

def list_files(username: str):
    dir_path = get_user_dir(username)
    if not dir_path.exists():
        return []
    files = [f for f in os.listdir(dir_path) if f != "password.txt"]
    files.sort()
    return files

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    keyboard = [
        [
            InlineKeyboardButton("🔑 Login", callback_data='login'),
            InlineKeyboardButton("📝 Signup", callback_data='signup'),
        ]
    ]
    if update.message:
        await update.message.reply_text(
            "Hi! Please choose an option:",
            reply_markup=InlineKeyboardMarkup(keyboard)
        )
        return CHOOSING

async def button_choice(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    uid = query.from_user.id

    if query.data == 'signup':
        await query.message.reply_text("Enter your desired username for signup:")
        return SIGNUP_USER

    if query.data == 'login':
        await query.message.reply_text("Enter your username for login:")
        return LOGIN_USER

    if query.data == 'logout':
        user_sessions.pop(uid, None)
        await query.message.reply_text(
            "✅ Successfully logged out.",
            reply_markup=ReplyKeyboardRemove()
        )
        return ConversationHandler.END

    if query.data == 'upload':
        await query.message.reply_text("Send the file you want to upload:")
        return UPLOADING

    if query.data.startswith('file_'):
        idx = int(query.data.split("_")[1])
        if uid not in user_sessions:
            await query.message.reply_text("Please login first using /start.")
            return ConversationHandler.END
        username = user_sessions[uid]['username']
        files = list_files(username)
        if idx < 0 or idx >= len(files):
            await query.message.reply_text("Invalid file selected.")
            return FILES_MENU
        file_name = files[idx]
        user_dir = get_user_dir(username)
        file_path = user_dir / file_name
        if not file_path.exists():
            await query.message.reply_text("File not found.")
            return FILES_MENU
        await query.message.reply_document(
            document=InputFile(str(file_path)),
            caption=f"📄 {file_name}"
        )
        return FILES_MENU

    if query.data.startswith('nav_'):
        direction = query.data.split("_")[1]
        if uid not in user_sessions:
            await query.message.reply_text("Please login first using /start.")
            return ConversationHandler.END
        username = user_sessions[uid]['username']
        page = user_sessions[uid].get('page', 0)
        files = list_files(username)
        max_page = max((len(files) - 1) // 5, 0)
        if direction == 'next':
            page = min(page + 1, max_page)
        elif direction == 'prev':
            page = max(page - 1, 0)
        user_sessions[uid]['page'] = page
        await show_files_menu(update, context, username, page, query.message)
        return FILES_MENU

    return CHOOSING

async def signup_user(update: Update, context: ContextTypes.DEFAULT_TYPE):
    username = update.message.text.strip()
    if not username.isalnum():
        await update.message.reply_text("Username should contain only letters and numbers. Please try again:")
        return SIGNUP_USER
    if get_user_dir(username).exists():
        await update.message.reply_text("Username already exists. Please choose a different username:")
        return SIGNUP_USER
    context.user_data['signup_username'] = username
    await update.message.reply_text("Enter your password:")
    return SIGNUP_PASS

async def signup_pass(update: Update, context: ContextTypes.DEFAULT_TYPE):
    username = context.user_data['signup_username']
    password = update.message.text.strip()
    user_dir = get_user_dir(username)
    user_dir.mkdir(parents=True, exist_ok=True)
    with open(user_dir / 'password.txt', 'w') as f:
        f.write(password)
    await update.message.reply_text("Signup successful! Please login now.")
    keyboard = [[InlineKeyboardButton("🔑 Login", callback_data='login')]]
    await update.message.reply_text(
        "Click below to login:", reply_markup=InlineKeyboardMarkup(keyboard)
    )
    return CHOOSING

async def login_user(update: Update, context: ContextTypes.DEFAULT_TYPE):
    username = update.message.text.strip()
    context.user_data['login_username'] = username
    await update.message.reply_text("Enter your password:")
    return LOGIN_PASS

async def login_pass(update: Update, context: ContextTypes.DEFAULT_TYPE):
    username = context.user_data['login_username']
    user_dir = get_user_dir(username)
    if not user_dir.exists():
        await update.message.reply_text("Username not found. Try /start and signup if new.")
        return CHOOSING
    try:
        with open(user_dir / 'password.txt', 'r') as f:
            stored_password = f.read().strip()
    except FileNotFoundError:
        await update.message.reply_text("User data corrupted. Please contact admin.")
        return CHOOSING

    if update.message.text.strip() == stored_password:
        user_sessions[update.effective_user.id] = {'username': username, 'page': 0}
        await update.message.reply_text(f"Welcome, {username}!", reply_markup=main_reply_keyboard)
        await show_files_menu(update, context, username, 0, update.message)
        return FILES_MENU

    await update.message.reply_text("Incorrect password! Please try /start again.")
    return CHOOSING

async def show_files_menu(update, context, username, page, message_handle):
    files = list_files(username)
    reply_text = "Your files:" if files else "No files uploaded."

    inline_keyboard = []
    start_idx = page * 5
    end_idx = min(start_idx + 5, len(files))
    for i in range(start_idx, end_idx):
        inline_keyboard.append([InlineKeyboardButton(f"📂 {files[i]}", callback_data=f"file_{i}")])

    nav_buttons = []
    max_page = max((len(files) - 1) // 5, 0)
    if page > 0:
        nav_buttons.append(InlineKeyboardButton("⬅️ Prev", callback_data='nav_prev'))
    if page < max_page:
        nav_buttons.append(InlineKeyboardButton("Next ➡️", callback_data='nav_next'))
    if nav_buttons:
        inline_keyboard.append(nav_buttons)

    if inline_keyboard:
        reply_markup = InlineKeyboardMarkup(inline_keyboard)
    else:
        reply_markup = main_reply_keyboard

    if update.callback_query:
        # Edit existing message for inline button responses
        await update.callback_query.message.edit_text(
            reply_text,
            reply_markup=reply_markup
        )
    else:
        # Send new message on other occasions
        await message_handle.reply_text(
            reply_text,
            reply_markup=reply_markup
        )

async def uploading(update: Update, context: ContextTypes.DEFAULT_TYPE):
    uid = update.effective_user.id
    if uid not in user_sessions or 'username' not in user_sessions[uid]:
        await update.message.reply_text("You must login first using /start.")
        return ConversationHandler.END

    if not update.message.document:
        await update.message.reply_text("Please send a valid document/file from your device.")
        return UPLOADING

    username = user_sessions[uid]['username']
    user_dir = get_user_dir(username)
    file = update.message.document
    file_path = user_dir / file.file_name

    tg_file = await file.get_file()
    await tg_file.download_to_drive(custom_path=str(file_path))

    await update.message.reply_text(
        f"File '{file.file_name}' uploaded successfully.",
        reply_markup=main_reply_keyboard
    )

    page = user_sessions[uid].get('page', 0)
    await show_files_menu(update, context, username, page, update.message)
    return FILES_MENU

async def main_keyboard_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    text = update.message.text
    uid = update.effective_user.id

    if uid not in user_sessions:
        await update.message.reply_text("Please login first using /start.")
        return ConversationHandler.END

    if text == "⬆️ Upload":
        await update.message.reply_text("Send the file you want to upload:")
        return UPLOADING

    if text == "🚪 Logout":
        user_sessions.pop(uid, None)
        await update.message.reply_text(
            "✅ Successfully logged out.",
            reply_markup=ReplyKeyboardRemove()
        )
        return ConversationHandler.END

    await update.message.reply_text("Please use the buttons below the typing box.")
    return FILES_MENU

if __name__ == "__main__":
    BASE_DIR.mkdir(exist_ok=True)
    app = ApplicationBuilder().token(BOT_TOKEN).concurrent_updates(True).build()

    conv_handler = ConversationHandler(
        entry_points=[CommandHandler("start", start)],
        states={
            CHOOSING: [CallbackQueryHandler(button_choice)],
            SIGNUP_USER: [MessageHandler(filters.TEXT & ~filters.COMMAND, signup_user)],
            SIGNUP_PASS: [MessageHandler(filters.TEXT & ~filters.COMMAND, signup_pass)],
            LOGIN_USER: [MessageHandler(filters.TEXT & ~filters.COMMAND, login_user)],
            LOGIN_PASS: [MessageHandler(filters.TEXT & ~filters.COMMAND, login_pass)],
            FILES_MENU: [
                CallbackQueryHandler(button_choice),
                MessageHandler(filters.TEXT & ~filters.COMMAND, main_keyboard_handler),
            ],
            UPLOADING: [MessageHandler(filters.Document.ALL, uploading)],
        },
        fallbacks=[CommandHandler("start", start)],
        allow_reentry=True,
    )

    app.add_handler(conv_handler)

    print("Bot running...")
    app.run_polling()
