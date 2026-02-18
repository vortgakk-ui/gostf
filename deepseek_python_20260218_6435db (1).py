import telebot
from telebot import types
import random
import re
import json
import os
import time
import threading
from datetime import datetime, timedelta

TOKEN = '8392613047:AAHVPY7Zem225w7PIN----l2NLzHaftnTQc'
OWNER_USERNAME = '@kyniks'
ADMIN_PASSWORD = '19472648248243'
bot = telebot.TeleBot(TOKEN)

# Файлы для хранения данных
DATA_FILE = 'users.json'
PROMO_FILE = 'promocodes.json'

# Шансы выпадения множителей
MULTIPLIERS = {
    2: 45,
    3: 25,
    5: 20,
    100: 10
}

# Глобальное состояние игры для разных чатов
# Ключ - chat_id, значение - состояние игры
games = {}

game_lock = threading.Lock()

# Загрузка данных
def load_data():
    global users, promocodes
    if os.path.exists(DATA_FILE):
        with open(DATA_FILE, 'r', encoding='utf-8') as f:
            users = json.load(f)
            users = {str(k): v for k, v in users.items()}
            for uid in users:
                if 'balance' not in users[uid]:
                    users[uid]['balance'] = 10000
                if 'bank' not in users[uid]:
                    users[uid]['bank'] = 0
                if 'total_earned' not in users[uid]:
                    users[uid]['total_earned'] = 0
                if 'username' not in users[uid]:
                    users[uid]['username'] = ''
                if 'used_promos' not in users[uid]:
                    users[uid]['used_promos'] = []
    else:
        users = {}
    
    if os.path.exists(PROMO_FILE):
        with open(PROMO_FILE, 'r', encoding='utf-8') as f:
            promocodes = json.load(f)
    else:
        promocodes = {}

def save_data():
    with open(DATA_FILE, 'w', encoding='utf-8') as f:
        json.dump(users, f, ensure_ascii=False, indent=2)
    with open(PROMO_FILE, 'w', encoding='utf-8') as f:
        json.dump(promocodes, f, ensure_ascii=False, indent=2)

users = {}
promocodes = {}
admin_users = set()

# ====================== ФУНКЦИЯ ДЛЯ ПОЛУЧЕНИЯ ИЗОБРАЖЕНИЙ ======================

def get_multiplier_image(mult):
    """Возвращает file_id изображения для данного множителя"""
    images = {
        2: "AgACAgIAAxkBAAIBx2e9XZQkAn26j_zMk4EFvInoqwWnAAK47TEbZq4pS99fVhGxOv3PAQADAgADeQADNgQ",  # x2
        3: "AgACAgIAAxkBAAIBxme9XZQgGkEQnUyN-zsS91Th4D9fAAK37TEbZq4pS0eodTVryt_6AQADAgADeQADNgQ",  # x3
        5: "AgACAgIAAxkBAAIBxWe9XZwec1oFEdvE3eEoM_91HyIrAAK27TEbZq4pS13MFnPQuZABAgADAgADeQADNgQ",  # x5
        100: "AgACAgIAAxkBAAIBxGe9XZg0obOO40_R9TnBNv2TZ0d6AAK17TEbZq4pS51N66aYPFsZAQADAgADeQADNgQ"  # x100
    }
    return images.get(mult)

# ====================== ПАРСИНГ И ФОРМАТИРОВАНИЕ ======================

def parse_bet(text):
    text = text.lower().replace(' ', '')
    match = re.match(r'^(\d+(?:\.\d+)?)(кк|к)?$', text)
    if not match:
        return None
    number, suffix = match.groups()
    number = float(number)
    if suffix == 'кк':
        return int(number * 1_000_000)
    elif suffix == 'к':
        return int(number * 1_000)
    else:
        return int(number)

def format_balance(amount):
    if amount >= 1_000_000:
        return f"{amount/1_000_000:.1f}кк".replace('.0кк', 'кк')
    elif amount >= 1_000:
        return f"{amount/1_000:.1f}к".replace('.0к', 'к')
    else:
        return str(amount)

def get_user(user_id):
    user_id = str(user_id)
    if user_id not in users:
        users[user_id] = {
            'balance': 10000,
            'bank': 0,
            'total_earned': 0,
            'username': '',
            'used_promos': []
        }
        save_data()
    return users[user_id]

def is_admin(user_id):
    return str(user_id) in admin_users

def get_user_mention(user_id, username=None):
    """Возвращает упоминание пользователя"""
    if username:
        return f"@{username}"
    try:
        user = bot.get_chat(int(user_id))
        if user.username:
            return f"@{user.username}"
        return f"<a href='tg://user?id={user_id}'>{user.first_name}</a>"
    except:
        return f"ID {user_id[:5]}..."

def get_game(chat_id):
    """Получает или создает состояние игры для чата"""
    with game_lock:
        if chat_id not in games:
            games[chat_id] = {
                'active': False,
                'start_time': 0,
                'end_time': 0,
                'bets': {},
                'total_bets': {2: 0, 3: 0, 5: 0, 100: 0},
                'total_bank': 0,
                'timer_running': False,
                'timer_thread': None
            }
        return games[chat_id]

# ====================== ИГРОВОЙ ТАЙМЕР ======================

def start_game_timer(chat_id):
    """Запускает таймер обратного отсчета до игры в конкретном чате"""
    game = get_game(chat_id)
    
    with game_lock:
        if game['timer_running']:
            return
        game['timer_running'] = True
        game['start_time'] = time.time()
        game['end_time'] = time.time() + 60
        game['active'] = False
        game['bets'] = {}
        game['total_bets'] = {2: 0, 3: 0, 5: 0, 100: 0}
        game['total_bank'] = 0
    
    # Уведомление о начале приема ставок
    notify_text = (
        "🎲 **Новый раунд!**\n"
        f"⏳ До начала игры: 60 секунд\n"
        "💰 Делайте ставки!\n\n"
        "📝 **Как сделать ставку:**\n"
        "Отправьте сообщение в формате:\n"
        "`ставка x2 100` или `ставка x3 5к`"
    )
    
    try:
        bot.send_message(chat_id, notify_text, parse_mode='Markdown')
    except:
        pass
    
    # Запускаем поток ожидания для этого чата
    timer_thread = threading.Thread(target=game_countdown, args=(chat_id,))
    timer_thread.daemon = True
    timer_thread.start()
    
    with game_lock:
        game['timer_thread'] = timer_thread

def game_countdown(chat_id):
    """Обратный отсчет до игры для конкретного чата"""
    game = get_game(chat_id)
    
    time.sleep(60)
    
    with game_lock:
        if not game['timer_running']:
            return
        
        # Проверяем, есть ли ставки
        if game['total_bank'] == 0:
            # Нет ставок - перезапускаем таймер
            game['timer_running'] = False
            start_game_timer(chat_id)
            return
        
        # Запускаем игру
        game['active'] = True
        run_game(chat_id)

def run_game(chat_id):
    """Запускает игру и определяет победителей для конкретного чата"""
    game = get_game(chat_id)
    
    with game_lock:
        bets = game['bets'].copy()
        total_bets = game['total_bets'].copy()
        total_bank = game['total_bank']
        
        # Генерируем выпавший множитель
        roll = random.randint(1, 100)
        cumulative = 0
        dropped_mult = None
        for mult, chance in MULTIPLIERS.items():
            cumulative += chance
            if roll <= cumulative:
                dropped_mult = mult
                break
        
        if dropped_mult is None:
            dropped_mult = 2
        
        game['last_result'] = {
            'mult': dropped_mult,
            'total_bank': total_bank,
            'winners': []
        }
        
        # Рассчитываем выигрыши
        winners_text = ""
        total_winners = 0
        
        for user_id, user_bets in bets.items():
            if dropped_mult in user_bets:
                bet_amount = user_bets[dropped_mult]
                win_amount = bet_amount * dropped_mult
                
                user = get_user(user_id)
                user['balance'] += win_amount
                user['total_earned'] += win_amount - bet_amount
                
                game['last_result']['winners'].append({
                    'user_id': user_id,
                    'bet': bet_amount,
                    'win': win_amount
                })
                
                total_winners += 1
                mention = get_user_mention(user_id, user.get('username'))
                winners_text += f"👤 {mention} — {format_balance(bet_amount)} → {format_balance(win_amount)} (x{dropped_mult})\n"
        
        save_data()
        
        # Формируем результат
        if total_winners > 0:
            result_text = (
                f"🎲 **Игра завершена!**\n\n"
                f"📊 Выпал множитель: **x{dropped_mult}**\n"
                f"💰 Общий банк: {format_balance(total_bank)}\n"
                f"👥 Победителей: {total_winners}\n\n"
                f"{winners_text}"
            )
        else:
            result_text = (
                f"😞 **Игра завершена!**\n\n"
                f"📊 Выпал множитель: **x{dropped_mult}**\n"
                f"💰 Общий банк: {format_balance(total_bank)}\n"
                f"❌ Нет победителей. Все ставки сгорели."
            )
        
        # Получаем изображение для выпавшего множителя
        image_file_id = get_multiplier_image(dropped_mult)
        
        # Отправляем результат
        try:
            bot.send_photo(
                chat_id,
                image_file_id,
                caption=result_text,
                parse_mode='HTML'
            )
        except:
            try:
                bot.send_message(chat_id, result_text, parse_mode='HTML')
            except:
                pass
        
        # Сбрасываем состояние и запускаем новый таймер
        game['active'] = False
        game['timer_running'] = False
        
    # Запускаем новый цикл в этом чате
    start_game_timer(chat_id)

# ====================== ОБРАБОТКА СТАВОК В ЧАТАХ ======================

@bot.message_handler(func=lambda message: message.text and message.text.lower().startswith(('ставка', 'bet')))
def handle_bet(message):
    """Обрабатывает ставки в чатах"""
    user_id = str(message.from_user.id)
    chat_id = message.chat.id
    
    game = get_game(chat_id)
    
    with game_lock:
        if game['active']:
            bot.reply_to(message, "❌ Игра уже запущена! Ожидайте следующего раунда.")
            return
        
        if not game['timer_running']:
            bot.reply_to(message, "⏳ В этом чате нет активной игры. Напишите /start_game чтобы начать.")
            return
    
    # Парсим сообщение
    text = message.text.lower()
    match = re.search(r'x(\d+)\s+([\d\.]+(?:кк|к)?)', text)
    
    if not match:
        bot.reply_to(message, 
                    "❌ Неправильный формат. Используйте:\n"
                    "`ставка x2 100`\n"
                    "`ставка x3 5к`\n"
                    "`ставка x5 1кк`",
                    parse_mode='Markdown')
        return
    
    mult = int(match.group(1))
    amount_str = match.group(2)
    
    # Проверяем допустимость множителя
    if mult not in MULTIPLIERS:
        bot.reply_to(message, f"❌ Множитель x{mult} не поддерживается. Доступны: x2, x3, x5, x100")
        return
    
    # Парсим сумму
    amount = parse_bet(amount_str)
    if amount is None or amount <= 0:
        bot.reply_to(message, "❌ Некорректная сумма. Примеры: 100, 2к, 5кк")
        return
    
    # Проверяем баланс
    user = get_user(user_id)
    
    with game_lock:
        if game['active']:
            bot.reply_to(message, "❌ Игра уже запущена!")
            return
        
        # Проверяем общую сумму ставок пользователя
        user_bets = game['bets'].get(user_id, {})
        total_bet = sum(user_bets.values()) + amount
        
        if total_bet > user['balance']:
            bot.reply_to(
                message, 
                f"❌ Недостаточно средств. Ваш баланс: {format_balance(user['balance'])}"
            )
            return
        
        # Обновляем ставки
        if user_id not in game['bets']:
            game['bets'][user_id] = {}
        
        old_amount = game['bets'][user_id].get(mult, 0)
        game['bets'][user_id][mult] = old_amount + amount
        game['total_bets'][mult] += amount
        game['total_bank'] += amount
    
    # Сохраняем username
    if message.from_user.username:
        user['username'] = message.from_user.username
        save_data()
    
    # Формируем ответ
    mention = get_user_mention(user_id, message.from_user.username)
    response = (
        f"✅ {mention}, ставка x{mult} на {format_balance(amount)} принята!\n"
        f"💰 Ваш баланс: {format_balance(user['balance'] - total_bet)}"
    )
    
    bot.reply_to(message, response, parse_mode='HTML')

# ====================== КОМАНДЫ ДЛЯ ЧАТОВ ======================

@bot.message_handler(commands=['start_game'])
def start_game_in_chat(message):
    """Запускает игру в конкретном чате"""
    chat_id = message.chat.id
    game = get_game(chat_id)
    
    # Проверяем, не запущена ли уже игра
    with game_lock:
        if game['timer_running']:
            bot.reply_to(message, "⏳ Игра уже запущена в этом чате!")
            return
    
    # Запускаем игру в этом чате
    start_game_timer(chat_id)
    bot.reply_to(message, "🎲 Игра запущена в этом чате!")

@bot.message_handler(commands=['time'])
def time_command(message):
    """Показывает время до игры"""
    chat_id = message.chat.id
    game = get_game(chat_id)
    
    with game_lock:
        if game['active']:
            bot.reply_to(message, "🎲 Игра уже запущена! Ожидайте результатов...")
            return
        
        if not game['timer_running']:
            bot.reply_to(message, "⏳ В этом чате нет активной игры. Напишите /start_game чтобы начать.")
            return
        
        seconds_left = int(game['end_time'] - time.time())
        if seconds_left < 0:
            seconds_left = 0
        
        total_bank = game['total_bank']
        total_bets = game['total_bets']
        players = len(game['bets'])
    
    bot.reply_to(
        message,
        f"⏳ **До начала игры:** {seconds_left} секунд\n"
        f"💰 **Текущий банк:** {format_balance(total_bank)}\n"
        f"👥 **Игроков:** {players}\n"
        f"📊 **Ставки по множителям:**\n"
        f"• x2: {format_balance(total_bets[2])}\n"
        f"• x3: {format_balance(total_bets[3])}\n"
        f"• x5: {format_balance(total_bets[5])}\n"
        f"• x100: {format_balance(total_bets[100])}",
        parse_mode='Markdown'
    )

@bot.message_handler(commands=['balance'])
def balance_command(message):
    """Показывает баланс пользователя"""
    user = get_user(str(message.from_user.id))
    mention = get_user_mention(message.from_user.id, message.from_user.username)
    
    bot.reply_to(
        message,
        f"{mention}\n"
        f"💰 Баланс: {format_balance(user['balance'])}\n"
        f"🏦 В банке: {format_balance(user['bank'])}",
        parse_mode='HTML'
    )

@bot.message_handler(commands=['top'])
def top_command(message):
    """Показывает топ игроков"""
    sorted_users = sorted(
        [(uid, data) for uid, data in users.items()],
        key=lambda x: x[1].get('total_earned', 0),
        reverse=True
    )[:10]
    
    if not sorted_users:
        bot.reply_to(message, "🏆 Топ пока пуст.")
        return
    
    text = "🏆 **ТОП ПО ЗАРАБОТКУ**\n\n"
    
    for i, (uid, data) in enumerate(sorted_users, 1):
        mention = get_user_mention(uid, data.get('username'))
        earned = data.get('total_earned', 0)
        balance = data.get('balance', 0) + data.get('bank', 0)
        
        medal = "🥇" if i == 1 else "🥈" if i == 2 else "🥉" if i == 3 else "🔹"
        text += f"{medal} {i}. {mention} — заработал: {format_balance(earned)} (всего: {format_balance(balance)})\n"
    
    bot.reply_to(message, text, parse_mode='HTML')

@bot.message_handler(commands=['help'])
def help_command(message):
    """Показывает справку"""
    help_text = (
        "🎲 **Игра на множители**\n\n"
        "**Как играть:**\n"
        "1. Админ запускает игру командой /start_game\n"
        "2. Игроки делают ставки в формате:\n"
        "   `ставка x2 100`\n"
        "   `ставка x3 5к`\n"
        "   `ставка x5 1кк`\n"
        "3. Можно ставить на несколько множителей сразу\n"
        "4. Игра запускается автоматически через 60 секунд\n\n"
        "**Команды:**\n"
        "/start_game - запустить игру в чате (только админ)\n"
        "/stop_game - остановить игру (только админ)\n"
        "/time - время до игры и статистика\n"
        "/balance - ваш баланс\n"
        "/top - топ игроков\n"
        "/help - это сообщение\n\n"
        "📊 **Шансы выпадения:**\n"
        "• x2 — 45%\n"
        "• x3 — 25%\n"
        "• x5 — 20%\n"
        "• x100 — 10%"
    )
    
    bot.reply_to(message, help_text, parse_mode='Markdown')

@bot.message_handler(commands=['stop_game'])
def stop_game(message):
    """Останавливает игру в чате (только для админов)"""
    user_id = str(message.from_user.id)
    chat_id = message.chat.id
    game = get_game(chat_id)
    
    # Проверяем права (админ чата или владелец бота)
    is_chat_admin = False
    try:
        chat_member = bot.get_chat_member(chat_id, int(user_id))
        is_chat_admin = chat_member.status in ['administrator', 'creator']
    except:
        pass
    
    if not (is_chat_admin or is_admin(user_id)):
        bot.reply_to(message, "❌ Только администраторы чата могут останавливать игру.")
        return
    
    with game_lock:
        if not game['timer_running']:
            bot.reply_to(message, "⏳ В этом чате нет активной игры.")
            return
        
        # Возвращаем ставки
        for uid, bets in game['bets'].items():
            total = sum(bets.values())
            users[str(uid)]['balance'] += total
        
        game['timer_running'] = False
        game['bets'] = {}
        game['total_bets'] = {2: 0, 3: 0, 5: 0, 100: 0}
        game['total_bank'] = 0
        
        save_data()
    
    bot.reply_to(message, "🛑 Игра остановлена. Все ставки возвращены.")

# ====================== АДМИН-КОМАНДЫ (ИЗ ОРИГИНАЛА) ======================

@bot.message_handler(commands=['admin'])
def admin_login(message):
    if message.chat.type != 'private':
        bot.reply_to(message, "❌ Команда /admin доступна только в личных сообщениях")
        return
    
    user_id = str(message.from_user.id)
    args = message.text.split()
    
    if len(args) != 2:
        bot.send_message(message.chat.id, "❌ Использование: /admin пароль")
        return
    
    if args[1] == ADMIN_PASSWORD:
        admin_users.add(user_id)
        bot.send_message(message.chat.id, 
                        "🔑✅ Вы вошли в режим администратора!\n\n"
                        "📋 **Админ-панель:**\n"
                        "• `/add @username сумма` - начислить валюту\n"
                        "• `/addpromo код сумма` - создать промокод\n"
                        "• `/delpromo код` - удалить промокод\n"
                        "• `/promos` - список промокодов\n"
                        "• `/stats` - статистика бота\n"
                        "• `/admin_exit` - выйти из админки",
                        parse_mode='Markdown')
    else:
        bot.send_message(message.chat.id, "🔑❌ Неверный пароль!")

@bot.message_handler(commands=['admin_exit'])
def admin_exit(message):
    user_id = str(message.from_user.id)
    if user_id in admin_users:
        admin_users.remove(user_id)
        bot.send_message(message.chat.id, "👋 Вы вышли из режима администратора.")
    else:
        bot.send_message(message.chat.id, "❌ Вы не в режиме администратора.")

@bot.message_handler(commands=['add'])
def add_balance(message):
    if message.chat.type != 'private':
        bot.reply_to(message, "❌ Команда /add доступна только в личных сообщениях")
        return
    
    user_id = str(message.from_user.id)
    if not is_admin(user_id):
        bot.send_message(message.chat.id, "❌ У вас нет прав администратора.")
        return
    
    try:
        parts = message.text.split()
        if len(parts) != 3:
            bot.send_message(message.chat.id, "❌ Использование: /add @username сумма")
            return
        
        target_username = parts[1].replace('@', '').lower()
        amount = parse_bet(parts[2])
        
        if amount is None or amount <= 0:
            bot.send_message(message.chat.id, "❌ Некорректная сумма. Примеры: 100, 2к, 5кк")
            return
        
        target_id = None
        for uid, data in users.items():
            if data.get('username', '').lower() == target_username:
                target_id = uid
                break
        
        if not target_id:
            bot.send_message(message.chat.id, "❌ Пользователь не найден.")
            return
        
        users[target_id]['balance'] += amount
        save_data()
        
        bot.send_message(message.chat.id, f"➕✅ Пользователю @{target_username} начислено {format_balance(amount)}.")
        try:
            bot.send_message(int(target_id), f"💰 Вам начислено {format_balance(amount)} администратором!")
        except:
            pass
    except Exception as e:
        bot.send_message(message.chat.id, f"❌ Ошибка: {e}")

@bot.message_handler(commands=['addpromo'])
def create_promo(message):
    if message.chat.type != 'private':
        bot.reply_to(message, "❌ Команда /addpromo доступна только в личных сообщениях")
        return
    
    user_id = str(message.from_user.id)
    if not is_admin(user_id):
        bot.send_message(message.chat.id, "❌ У вас нет прав администратора.")
        return
    
    try:
        parts = message.text.split()
        if len(parts) != 3:
            bot.send_message(message.chat.id, "❌ Использование: /addpromo код сумма")
            return
        
        code = parts[1].upper()
        amount = parse_bet(parts[2])
        
        if amount is None or amount <= 0:
            bot.send_message(message.chat.id, "❌ Некорректная сумма. Примеры: 100, 2к, 5кк")
            return
        
        promocodes[code] = {
            'amount': amount,
            'created_by': user_id,
            'created_at': time.time()
        }
        save_data()
        
        bot.send_message(message.chat.id, 
                        f"🎟✅ Промокод создан!\n"
                        f"🔑 Код: `{code}`\n"
                        f"💰 Сумма: {format_balance(amount)}",
                        parse_mode='Markdown')
    except Exception as e:
        bot.send_message(message.chat.id, f"❌ Ошибка: {e}")

@bot.message_handler(commands=['delpromo'])
def delete_promo(message):
    if message.chat.type != 'private':
        bot.reply_to(message, "❌ Команда /delpromo доступна только в личных сообщениях")
        return
    
    user_id = str(message.from_user.id)
    if not is_admin(user_id):
        bot.send_message(message.chat.id, "❌ У вас нет прав администратора.")
        return
    
    try:
        parts = message.text.split()
        if len(parts) != 2:
            bot.send_message(message.chat.id, "❌ Использование: /delpromo код")
            return
        
        code = parts[1].upper()
        if code in promocodes:
            del promocodes[code]
            save_data()
            bot.send_message(message.chat.id, f"✅ Промокод `{code}` удален.", parse_mode='Markdown')
        else:
            bot.send_message(message.chat.id, "❌ Промокод не найден.")
    except Exception as e:
        bot.send_message(message.chat.id, f"❌ Ошибка: {e}")

@bot.message_handler(commands=['promos'])
def list_promos(message):
    if message.chat.type != 'private':
        bot.reply_to(message, "❌ Команда /promos доступна только в личных сообщениях")
        return
    
    user_id = str(message.from_user.id)
    if not is_admin(user_id):
        bot.send_message(message.chat.id, "❌ У вас нет прав администратора.")
        return
    
    if not promocodes:
        bot.send_message(message.chat.id, "📭 Нет активных промокодов.")
        return
    
    text = "🎟 **Активные промокоды:**\n\n"
    for code, data in promocodes.items():
        text += f"• `{code}` — {format_balance(data['amount'])}\n"
    
    bot.send_message(message.chat.id, text, parse_mode='Markdown')

@bot.message_handler(commands=['stats'])
def stats(message):
    if message.chat.type != 'private':
        bot.reply_to(message, "❌ Команда /stats доступна только в личных сообщениях")
        return
    
    user_id = str(message.from_user.id)
    if not is_admin(user_id):
        bot.send_message(message.chat.id, "❌ У вас нет прав администратора.")
        return
    
    total_users = len(users)
    total_balance = sum(u['balance'] for u in users.values())
    total_bank = sum(u['bank'] for u in users.values())
    total_promos = len(promocodes)
    active_games = sum(1 for g in games.values() if g['timer_running'])
    
    stats_text = (
        f"📊 **Статистика бота**\n\n"
        f"👥 Всего пользователей: {total_users}\n"
        f"💰 Общий баланс: {format_balance(total_balance)}\n"
        f"🏦 Общий банк: {format_balance(total_bank)}\n"
        f"🎮 Активных игр: {active_games}\n"
        f"🎟 Промокодов: {total_promos}"
    )
    bot.send_message(message.chat.id, stats_text, parse_mode='Markdown')

# ====================== ИСПОЛЬЗОВАНИЕ ПРОМОКОДОВ ======================

@bot.message_handler(commands=['promo'])
def use_promo(message):
    """Использование промокода пользователем"""
    user_id = str(message.from_user.id)
    user = get_user(user_id)
    
    try:
        parts = message.text.split()
        if len(parts) != 2:
            bot.send_message(message.chat.id, "❌ Использование: /promo КОД")
            return
        
        code = parts[1].upper()
        if code not in promocodes:
            bot.send_message(message.chat.id, "❌ Промокод не найден.")
            return
        
        if code in user['used_promos']:
            bot.send_message(message.chat.id, "❌ Вы уже активировали этот промокод.")
            return
        
        promo = promocodes[code]
        user['balance'] += promo['amount']
        user['used_promos'].append(code)
        user['total_earned'] += promo['amount']
        
        del promocodes[code]
        save_data()
        
        bot.send_message(
            message.chat.id,
            f"🎁✅ Промокод активирован! Вы получили {format_balance(promo['amount'])}\n"
            f"💰 Новый баланс: {format_balance(user['balance'])}"
        )
    except Exception as e:
        bot.send_message(message.chat.id, f"❌ Ошибка: {e}")

# ====================== БАНК-СИСТЕМА ======================

@bot.message_handler(commands=['bank'])
def bank_command(message):
    """Показывает меню банка"""
    user_id = str(message.from_user.id)
    user = get_user(user_id)
    
    markup = types.InlineKeyboardMarkup(row_width=2)
    markup.add(
        types.InlineKeyboardButton("📥 Положить", callback_data=f"bank_deposit_{user_id}"),
        types.InlineKeyboardButton("📤 Снять", callback_data=f"bank_withdraw_{user_id}")
    )
    
    bot.send_message(
        message.chat.id,
        f"🏦 **Банк**\n\n"
        f"💰 На руках: {format_balance(user['balance'])}\n"
        f"🏦 В банке: {format_balance(user['bank'])}\n\n"
        f"Проценты не начисляются. Банк нужен только для хранения.",
        reply_markup=markup,
        parse_mode='Markdown'
    )

@bot.callback_query_handler(func=lambda call: call.data.startswith('bank_'))
def bank_callback(call):
    data = call.data.split('_')
    action = data[1]
    user_id = data[2]
    
    if str(call.from_user.id) != user_id:
        bot.answer_callback_query(call.id, "❌ Это не ваш банк!")
        return
    
    if action == 'deposit':
        msg = bot.send_message(call.message.chat.id, "💰 Введите сумму для пополнения банка:")
        bot.register_next_step_handler(msg, process_bank_deposit, user_id)
    elif action == 'withdraw':
        msg = bot.send_message(call.message.chat.id, "💰 Введите сумму для снятия с банка:")
        bot.register_next_step_handler(msg, process_bank_withdraw, user_id)
    
    bot.answer_callback_query(call.id)

def process_bank_deposit(message, user_id):
    try:
        user = get_user(user_id)
        amount = parse_bet(message.text)
        
        if amount is None or amount <= 0:
            bot.send_message(message.chat.id, "❌ Некорректная сумма.")
            return
        
        if amount > user['balance']:
            bot.send_message(message.chat.id, f"❌ Недостаточно средств. Баланс: {format_balance(user['balance'])}")
            return
        
        user['balance'] -= amount
        user['bank'] += amount
        save_data()
        
        bot.send_message(
            message.chat.id,
            f"✅ Вы положили {format_balance(amount)} в банк\n"
            f"💰 Новый баланс: {format_balance(user['balance'])}\n"
            f"🏦 В банке: {format_balance(user['bank'])}"
        )
    except Exception as e:
        bot.send_message(message.chat.id, f"❌ Ошибка: {e}")

def process_bank_withdraw(message, user_id):
    try:
        user = get_user(user_id)
        amount = parse_bet(message.text)
        
        if amount is None or amount <= 0:
            bot.send_message(message.chat.id, "❌ Некорректная сумма.")
            return
        
        if amount > user['bank']:
            bot.send_message(message.chat.id, f"❌ Недостаточно средств в банке. В банке: {format_balance(user['bank'])}")
            return
        
        user['bank'] -= amount
        user['balance'] += amount
        save_data()
        
        bot.send_message(
            message.chat.id,
            f"✅ Вы сняли {format_balance(amount)} из банка\n"
            f"💰 Новый баланс: {format_balance(user['balance'])}\n"
            f"🏦 В банке: {format_balance(user['bank'])}"
        )
    except Exception as e:
        bot.send_message(message.chat.id, f"❌ Ошибка: {e}")

# ====================== СТАРТ В ЛИЧКЕ ======================

@bot.message_handler(commands=['start'])
def start_private(message):
    """Обработка /start в личных сообщениях"""
    if message.chat.type != 'private':
        return
    
    user_id = str(message.from_user.id)
    user = get_user(user_id)
    
    if message.from_user.username:
        user['username'] = message.from_user.username
        save_data()
    
    # Создаем клавиатуру для быстрых команд
    markup = types.ReplyKeyboardMarkup(resize_keyboard=True, row_width=2)
    markup.add(
        types.KeyboardButton('💰 Баланс'),
        types.KeyboardButton('🏦 Банк'),
        types.KeyboardButton('🏆 Топ'),
        types.KeyboardButton('🎮 Игра в чате')
    )
    
    bot.send_message(
        message.chat.id,
        f"👑 Владелец: {OWNER_USERNAME}\n\n"
        f"🎲 **Игра на множители**\n\n"
        f"💰 Твой баланс: {format_balance(user['balance'])}\n"
        f"🏦 В банке: {format_balance(user['bank'])}\n\n"
        f"**Как играть в чатах:**\n"
        f"1. Добавьте бота в группу\n"
        f"2. Админ пишет /start_game\n"
        f"3. Игроки пишут: `ставка x2 100`\n\n"
        f"📊 **Шансы выпадения:**\n"
        f"• x2 — 45%\n"
        f"• x3 — 25%\n"
        f"• x5 — 20%\n"
        f"• x100 — 10%\n\n"
        f"🏦 **Банк:**\n"
        f"• /bank - управление банком",
        reply_markup=markup,
        parse_mode='Markdown'
    )

# ====================== ОБРАБОТКА ТЕКСТОВЫХ КОМАНД ======================

@bot.message_handler(func=lambda message: message.text == '💰 Баланс')
def balance_text(message):
    balance_command(message)

@bot.message_handler(func=lambda message: message.text == '🏦 Банк')
def bank_text(message):
    bank_command(message)

@bot.message_handler(func=lambda message: message.text == '🏆 Топ')
def top_text(message):
    top_command(message)

@bot.message_handler(func=lambda message: message.text == '🎮 Игра в чате')
def game_info(message):
    bot.send_message(
        message.chat.id,
        "🎮 **Как играть в чатах:**\n\n"
        "1. Добавьте бота в группу\n"
        "2. Дайте боту права администратора\n"
        "3. Админ пишет /start_game\n"
        "4. Игроки пишут: `ставка x2 100`\n"
        "5. Через 60 секунд игра автоматически запускается\n\n"
        "📊 **Доступные команды в чате:**\n"
        "/time - время до игры\n"
        "/balance - ваш баланс\n"
        "/top - топ игроков",
        parse_mode='Markdown'
    )

# ====================== ЗАПУСК ======================

if __name__ == '__main__':
    load_data()
    print("🚀 Бот запущен...")
    print(f"👑 Владелец: {OWNER_USERNAME}")
    print(f"🔑 Пароль админа: {ADMIN_PASSWORD}")
    print(f"👥 Загружено пользователей: {len(users)}")
    print(f"🎟 Загружено промокодов: {len(promocodes)}")
    print("📱 Режим: поддержка множественных чатов!")
    print("🎮 Команды:")
    print("  • /start_game - запустить игру в чате")
    print("  • /stop_game - остановить игру")
    print("  • ставка x2 100 - сделать ставку")
    
    bot.infinity_polling()