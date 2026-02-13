import asyncio
import logging
import warnings
import aiosqlite
import time
from datetime import datetime, timedelta
from aiogram import Bot, Dispatcher, Router
from aiogram.types import Message, BotCommand, BotCommandScopeDefault
from aiogram.filters import Command
from config import TOKEN

# Убираем предупреждение pydantic
warnings.filterwarnings("ignore", message=".*protected_namespaces.*")

logging.basicConfig(level=logging.INFO)

# Импортируем ВСЕ функции из db.py
from db import *

FOUNDER_ID = 1462278867
ADMIN_CHAT_ID = -1003819825312
TASKS_CHAT_ID = "-1003137266553_1"

bot = Bot(token=TOKEN)
dp = Dispatcher()
router = Router()
dp.include_router(router)

ROLES = {
    0: "👤 Пользователь",
    1: "🌟 ZAM 1",
    2: "🌟🌟🌟 ZAM 2",  
    3: "🌟🌟🌟🌟 ZAM 3",
    4: "🌟🌟🌟🌟🌟🌟🌟🌟 ZAM 4",
    5: "💫 ZAM 5",
    6: "👑 Основатель"
}

TASK_STATUS = {
    'pending': '⏳ В работе',
    'completed': '✅ Выполнена',
    'overdue': '⚠️ Просрочена'
}

# ========== ИНИЦИАЛИЗАЦИЯ БД ДЛЯ ЗАДАЧ ==========

async def init_tasks_db():
    """Создает таблицы для системы задач"""
    async with aiosqlite.connect("database.db") as db:
        # Таблица задач
        await db.execute("""
            CREATE TABLE IF NOT EXISTS tasks (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                task_number INTEGER NOT NULL,
                description TEXT NOT NULL,
                created_by INTEGER NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                deadline TIMESTAMP NOT NULL,
                status TEXT DEFAULT 'pending',
                completed_by INTEGER,
                completed_at TIMESTAMP,
                FOREIGN KEY (created_by) REFERENCES users(id),
                FOREIGN KEY (completed_by) REFERENCES users(id)
            )
        """)
        
        # Таблица истории задач
        await db.execute("""
            CREATE TABLE IF NOT EXISTS tasks_history (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                task_id INTEGER,
                action TEXT NOT NULL,
                user_id INTEGER NOT NULL,
                timestamp TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                details TEXT,
                FOREIGN KEY (task_id) REFERENCES tasks(id),
                FOREIGN KEY (user_id) REFERENCES users(id)
            )
        """)
        
        await db.commit()

# ========== ФУНКЦИИ ДЛЯ РАБОТЫ С ЗАДАЧАМИ ==========

async def add_task(task_number: int, description: str, created_by: int, hours: int):
    """Добавляет новую задачу"""
    deadline = datetime.now() + timedelta(hours=hours)
    
    async with aiosqlite.connect("database.db") as db:
        cursor = await db.execute("""
            INSERT INTO tasks (task_number, description, created_by, deadline)
            VALUES (?, ?, ?, ?)
        """, (task_number, description, created_by, deadline.strftime("%Y-%m-%d %H:%M:%S")))
        task_id = cursor.lastrowid
        
        # Логируем добавление
        await db.execute("""
            INSERT INTO tasks_history (task_id, action, user_id, details)
            VALUES (?, 'add', ?, ?)
        """, (task_id, created_by, f"Создана задача #{task_number}: {description[:50]}..."))
        
        await db.commit()
        return task_id, deadline

async def get_all_tasks():
    """Получает все активные задачи"""
    async with aiosqlite.connect("database.db") as db:
        cursor = await db.execute("""
            SELECT t.*, 
                   creator.username as creator_name,
                   completer.username as completer_name,
                   cr.nickname as creator_nick,
                   cp.nickname as completer_nick
            FROM tasks t
            LEFT JOIN users creator ON t.created_by = creator.id
            LEFT JOIN users completer ON t.completed_by = completer.id
            LEFT JOIN nicknames cr ON t.created_by = cr.user_id
            LEFT JOIN nicknames cp ON t.completed_by = cp.user_id
            WHERE t.status != 'completed'
            ORDER BY t.deadline ASC
        """)
        return await cursor.fetchall()

async def get_task_by_number(task_number: int):
    """Получает задачу по её номеру"""
    async with aiosqlite.connect("database.db") as db:
        cursor = await db.execute("""
            SELECT * FROM tasks WHERE task_number = ? AND status != 'completed'
        """, (task_number,))
        return await cursor.fetchone()

async def complete_task(task_number: int, user_id: int):
    """Отмечает задачу как выполненную"""
    async with aiosqlite.connect("database.db") as db:
        await db.execute("""
            UPDATE tasks 
            SET status = 'completed', 
                completed_by = ?, 
                completed_at = CURRENT_TIMESTAMP
            WHERE task_number = ? AND status = 'pending'
        """, (user_id, task_number))
        
        # Логируем выполнение
        await db.execute("""
            INSERT INTO tasks_history (task_id, action, user_id, details)
            SELECT id, 'complete', ?, 'Задача выполнена'
            FROM tasks WHERE task_number = ?
        """, (user_id, task_number))
        
        await db.commit()

async def delete_task(task_number: int, user_id: int):
    """Удаляет задачу"""
    async with aiosqlite.connect("database.db") as db:
        # Логируем удаление
        await db.execute("""
            INSERT INTO tasks_history (task_id, action, user_id, details)
            SELECT id, 'delete', ?, 'Задача удалена'
            FROM tasks WHERE task_number = ?
        """, (user_id, task_number))
        
        # Удаляем задачу
        await db.execute("DELETE FROM tasks WHERE task_number = ?", (task_number,))
        await db.commit()

async def check_overdue_tasks():
    """Проверяет просроченные задачи"""
    async with aiosqlite.connect("database.db") as db:
        now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        cursor = await db.execute("""
            SELECT t.*, u.username, n.nickname
            FROM tasks t
            LEFT JOIN users u ON t.created_by = u.id
            LEFT JOIN nicknames n ON t.created_by = n.user_id
            WHERE t.status = 'pending' AND t.deadline < ?
        """, (now,))
        return await cursor.fetchall()

async def update_overdue_status():
    """Обновляет статус просроченных задач"""
    async with aiosqlite.connect("database.db") as db:
        now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        await db.execute("""
            UPDATE tasks 
            SET status = 'overdue' 
            WHERE status = 'pending' AND deadline < ?
        """, (now,))
        await db.commit()

# ========== ФУНКЦИИ ДЛЯ ФОРМАТИРОВАНИЯ ВРЕМЕНИ ==========

def format_time_remaining(deadline_str: str) -> str:
    """Форматирует оставшееся время"""
    try:
        deadline = datetime.strptime(deadline_str, "%Y-%m-%d %H:%M:%S")
        now = datetime.now()
        
        if deadline < now:
            return "⚠️ Просрочено"
        
        diff = deadline - now
        hours = diff.seconds // 3600
        minutes = (diff.seconds % 3600) // 60
        
        if diff.days > 0:
            return f"{diff.days}д {hours}ч"
        elif hours > 0:
            return f"{hours}ч {minutes}мин"
        else:
            return f"{minutes}мин"
    except:
        return "Неизвестно"

def get_user_display(user_id: int, username: str, nickname: str = None) -> str:
    """Возвращает отображаемое имя пользователя"""
    if nickname:
        return f"{nickname} (@{username})"
    return f"@{username}"

# ========== КОМАНДЫ ДЛЯ ЗАДАЧ ==========

@router.message(Command("addtask"))
async def addtask_cmd(msg: Message):
    """Добавляет новую задачу (уровень 4+)
    Формат: /addtask [номер] [период] [задача]
    Пример: /addtask 1 2 Выдать ранг 1 Кисляк Тиффани
    """
    issuer = await ensure_user(msg)
    
    if not check_permission(issuer[3], 4):  # ИЗМЕНЕНО: теперь уровень 4+
        await msg.reply("❌ <b>Недостаточно прав. Требуется уровень 4+</b>", parse_mode="HTML")
        return
    
    parts = msg.text.split(maxsplit=3)
    if len(parts) < 4:
        await msg.reply(
            "📝 <b>Использование команды /addtask</b>\n\n"
            "<b>Формат:</b> /addtask [номер задачи] [период] [задача]\n\n"
            "<b>Пример:</b> /addtask 1 2 Выдать ранг 1 Кисляк Тиффани\n\n"
            "<b>Период:</b> от 1 до 24 часов\n"
            "<b>Номер задачи:</b> любое число (должен быть уникальным)",
            parse_mode="HTML"
        )
        return
    
    try:
        task_number = int(parts[1])
        hours = int(parts[2])
        description = parts[3].strip()
        
        # Проверка периода
        if hours < 1 or hours > 24:
            await msg.reply("❌ <b>Период должен быть от 1 до 24 часов</b>", parse_mode="HTML")
            return
        
        # Проверка описания
        if len(description) < 3:
            await msg.reply("❌ <b>Слишком короткое описание задачи</b>", parse_mode="HTML")
            return
        
        # Проверяем, не существует ли уже задача с таким номером
        existing = await get_task_by_number(task_number)
        if existing:
            await msg.reply(f"❌ <b>Задача с номером {task_number} уже существует</b>", parse_mode="HTML")
            return
        
        # Добавляем задачу
        task_id, deadline = await add_task(task_number, description, issuer[0], hours)
        
        # Получаем информацию о создателе
        creator_name = await get_user_display_name(issuer[0], issuer[1])
        
        # Отправляем уведомление в чат для задач
        notification = (
            f"<b>НОВАЯ ЗАДАЧА!</b>\n\n"
            f"📋 <b>Задача #{task_number}:</b> {description}\n\n"
            f"<b>Отправил:</b> {creator_name}\n"
            f"<b>Дата:</b> {datetime.now().strftime('%d.%m.%Y %H:%M')}\n"
            f"<b>Срок:</b> {hours}ч (до {deadline.strftime('%d.%m.%Y %H:%M')})\n"
            f"<b>Статус:</b> {TASK_STATUS['pending']}"
        )
        await bot.send_message(TASKS_CHAT_ID, notification, parse_mode="HTML")
        
        # Логируем в админ-чат
        await log_to_admin_chat({
            'issuer_id': issuer[0],
            'action': f'Добавление задачи #{task_number}',
            'task_description': description[:50],
            'task_deadline': f"{hours}ч"
        })
        
        await msg.reply(
            f"✅ <b>Задача #{task_number} добавлена!</b>\n\n"
            f"📋 {description}\n"
            f"⏰ Срок: {hours}ч",
            parse_mode="HTML"
        )
        
    except ValueError:
        await msg.reply(
            "❌ <b>Ошибка в формате команды</b>\n\n"
            "Номер задачи и период должны быть числами\n\n"
            "Пример: /addtask 1 2 Выдать ранг 1 Кисляк Тиффани",
            parse_mode="HTML"
        )

@router.message(Command("tasklist"))
async def tasklist_cmd(msg: Message):
    """Показывает список всех задач (уровень 1+)"""
    issuer = await ensure_user(msg)
    
    if not check_permission(issuer[3], 1):
        await msg.reply("❌ <b>Недостаточно прав</b>", parse_mode="HTML")
        return
    
    await update_overdue_status()
    tasks = await get_all_tasks()
    
    if not tasks:
        await msg.reply("📭 <b>Нет активных задач</b>", parse_mode="HTML")
        return
    
    text = "<b>=== ЗАДАЧИ ===</b>\n\n"
    
    for task in tasks:
        status = task[6]
        status_text = TASK_STATUS.get(status, "⏳ В работе")
        
        # Получаем имя создателя
        creator_name = task[11] if task[11] else (task[10] if task[10] else f"id{task[3]}")
        
        text += f"<b>{task[1]}. Задача:</b> {task[2]}\n"
        text += f"   👤 Создал: {creator_name}\n"
        text += f"   ⏰ Срок: {format_time_remaining(task[5])}\n"
        text += f"   📊 Статус: {status_text}\n\n"
    
    await msg.reply(text, parse_mode="HTML")

@router.message(Command("taskcomplete"))
async def taskcomplete_cmd(msg: Message):
    """Отмечает задачу как выполненную (уровень 1+)"""
    issuer = await ensure_user(msg)
    
    if not check_permission(issuer[3], 1):
        await msg.reply("❌ <b>Недостаточно прав</b>", parse_mode="HTML")
        return
    
    parts = msg.text.split()
    if len(parts) != 2:
        await msg.reply("📝 <b>Использование:</b> /taskcomplete [номер задачи]\n\nПример: /taskcomplete 1", parse_mode="HTML")
        return
    
    try:
        task_number = int(parts[1])
        
        # Получаем информацию о задаче перед выполнением
        task = await get_task_by_number(task_number)
        if not task:
            await msg.reply(f"❌ <b>Задача с номером {task_number} не найдена</b>", parse_mode="HTML")
            return
        
        # Отмечаем как выполненную
        await complete_task(task_number, issuer[0])
        
        # Получаем информацию об исполнителе
        executor_name = await get_user_display_name(issuer[0], issuer[1])
        
        # Отправляем уведомление в ЛС
        try:
            await bot.send_message(
                issuer[0],
                f"🎉 <b>Ты выполнил задачу #{task_number}!</b>\n\n"
                f"📋 {task[2]}\n\n"
                f"❗️ Не забудь сделать отчет о выполненной задаче!",
                parse_mode="HTML"
            )
        except:
            pass
        
        # Отправляем уведомление в чат для задач
        await bot.send_message(
            TASKS_CHAT_ID,
            f"✅ <b>Задача выполнена!</b>\n\n"
            f"📋 Задача #{task_number}: {task[2]}\n"
            f"👤 Выполнил: {executor_name}",
            parse_mode="HTML"
        )
        
        # Логируем в админ-чат
        await log_to_admin_chat({
            'issuer_id': issuer[0],
            'action': f'Выполнение задачи #{task_number}',
            'task_description': task[2][:50]
        })
        
        await msg.reply(
            f"✅ <b>Задача #{task_number} отмечена как выполненная!</b>\n\n"
            f"❗️Не забудь сделать отчет.",
            parse_mode="HTML"
        )
        
    except ValueError:
        await msg.reply("❌ <b>Номер задачи должен быть числом</b>", parse_mode="HTML")

@router.message(Command("removetask"))
async def removetask_cmd(msg: Message):
    """Удаляет задачу (уровень 5+)"""
    issuer = await ensure_user(msg)
    
    if not check_permission(issuer[3], 5):
        await msg.reply("❌ <b>Недостаточно прав. Требуется уровень 5+</b>", parse_mode="HTML")
        return
    
    parts = msg.text.split()
    if len(parts) != 2:
        await msg.reply("📝 <b>Использование:</b> /removetask [номер задачи]\n\nПример: /removetask 1", parse_mode="HTML")
        return
    
    try:
        task_number = int(parts[1])
        
        # Получаем информацию о задаче перед удалением
        task = await get_task_by_number(task_number)
        if not task:
            await msg.reply(f"❌ <b>Задача с номером {task_number} не найдена</b>", parse_mode="HTML")
            return
        
        # Удаляем задачу
        await delete_task(task_number, issuer[0])
        
        # Получаем информацию об инициаторе
        remover_name = await get_user_display_name(issuer[0], issuer[1])
        
        # Отправляем уведомление в чат для задач
        await bot.send_message(
            TASKS_CHAT_ID,
            f"🗑 <b>Задача удалена</b>\n\n"
            f"📋 Задача #{task_number}: {task[2]}\n"
            f"👤 Удалил: {remover_name}",
            parse_mode="HTML"
        )
        
        # Логируем в админ-чат
        await log_to_admin_chat({
            'issuer_id': issuer[0],
            'action': f'Удаление задачи #{task_number}',
            'task_description': task[2][:50]
        })
        
        await msg.reply(
            f"✅ <b>Задача #{task_number} удалена</b>",
            parse_mode="HTML"
        )
        
    except ValueError:
        await msg.reply("❌ <b>Номер задачи должен быть числом</b>", parse_mode="HTML")

# ========== ПРОВЕРКА ПРОСРОЧЕННЫХ ЗАДАЧ ==========

async def check_overdue_notifications():
    """Проверяет просроченные задачи и отправляет уведомления"""
    while True:
        try:
            overdue_tasks = await check_overdue_tasks()
            
            for task in overdue_tasks:
                task_number = task[1]
                description = task[2]
                creator_id = task[3]
                
                # Получаем информацию о создателе
                users = await get_cached_users()
                creator = next((u for u in users if u[0] == creator_id), None)
                
                if creator:
                    creator_name = await get_user_display_name(creator_id, creator[1])
                    
                    # Отправляем уведомление о просрочке в чат для задач
                    await bot.send_message(
                        TASKS_CHAT_ID,
                        f"⚠️ <b>ЗАДАЧА ПРОСРОЧЕНА!</b>\n\n"
                        f"📋 Задача #{task_number}: {description}\n"
                        f"👤 Создал: {creator_name}\n"
                        f"⏰ Дедлайн был: {format_time_remaining(task[5])}",
                        parse_mode="HTML"
                    )
            
            # Обновляем статусы просроченных задач
            await update_overdue_status()
            
        except Exception as e:
            logging.error(f"Ошибка в check_overdue_notifications: {e}")
        
        # Проверяем каждые 5 минут
        await asyncio.sleep(300)

# ========== ГЛОБАЛЬНЫЙ КЭШ ==========
_cache = {
    'users': None,
    'users_time': 0,
    'reports': {},
    'reports_time': {},
    'settings': None,
    'settings_time': 0,
    'salaries': None,
    'salaries_time': 0,
    'calc': {},
    'calc_time': {}
}

CACHE_TTL = {
    'users': 60,
    'reports': 30,
    'settings': 300,
    'salaries': 300,
    'calc': 3600
}

async def get_cached_users(force_refresh=False):
    """Кэшированный список пользователей"""
    now = time.time()
    if force_refresh or not _cache['users'] or now - _cache['users_time'] > CACHE_TTL['users']:
        _cache['users'] = await get_all_users()
        _cache['users_time'] = now
    return _cache['users']

async def get_cached_reports(date_from=None, force_refresh=False):
    """Кэшированные отчеты"""
    now = time.time()
    cache_key = date_from or 'all'
    
    if force_refresh or cache_key not in _cache['reports'] or now - _cache['reports_time'].get(cache_key, 0) > CACHE_TTL['reports']:
        async with aiosqlite.connect("database.db") as db:
            if date_from:
                async with db.execute("""
                    SELECT r.report_date, r.zam_id, r.invites_count, 
                           u.username, n.nickname, u.role
                    FROM reports r
                    LEFT JOIN users u ON r.zam_id = u.id
                    LEFT JOIN nicknames n ON r.zam_id = n.user_id
                    WHERE r.report_date >= ?
                    ORDER BY r.report_date DESC
                """, (date_from,)) as cursor:
                    _cache['reports'][cache_key] = await cursor.fetchall()
            else:
                async with db.execute("""
                    SELECT r.report_date, r.zam_id, r.invites_count, 
                           u.username, n.nickname, u.role
                    FROM reports r
                    LEFT JOIN users u ON r.zam_id = u.id
                    LEFT JOIN nicknames n ON r.zam_id = n.user_id
                    ORDER BY r.report_date DESC
                    LIMIT 500
                """) as cursor:
                    _cache['reports'][cache_key] = await cursor.fetchall()
        _cache['reports_time'][cache_key] = now
    
    return _cache['reports'][cache_key]

async def get_cached_settings():
    """Кэшированные настройки отчетов"""
    now = time.time()
    if not _cache['settings'] or now - _cache['settings_time'] > CACHE_TTL['settings']:
        _cache['settings'] = await get_report_settings() or (None, 5, 50, None, None)
        _cache['settings_time'] = now
    return _cache['settings']

async def get_cached_salaries():
    """Кэшированные зарплаты"""
    now = time.time()
    if not _cache['salaries'] or now - _cache['salaries_time'] > CACHE_TTL['salaries']:
        salaries_data = await get_all_zam_salaries()
        _cache['salaries'] = {level: salary for level, salary in salaries_data}
        _cache['salaries_time'] = now
    return _cache['salaries']

async def cached_calculate(zam_level: int, invites_count: int):
    """Кэшированный расчет данных отчета"""
    cache_key = f"{zam_level}_{invites_count}"
    now = time.time()
    
    if cache_key in _cache['calc'] and now - _cache['calc_time'].get(cache_key, 0) < CACHE_TTL['calc']:
        return _cache['calc'][cache_key]
    
    result = await calculate_report_data(zam_level, invites_count)
    _cache['calc'][cache_key] = result
    _cache['calc_time'][cache_key] = now
    return result

# ========== ФУНКЦИЯ ДЛЯ РЕГИСТРАЦИИ КОМАНД ==========

async def set_bot_commands():
    """Устанавливает подсказки (автодополнение) для команд бота"""
    commands = [
        BotCommand(command="start", description="Запустить бота"),
        BotCommand(command="help", description="Помощь по командам"),
        BotCommand(command="stats", description="Статистика (ваша или @user)"),
        BotCommand(command="addnick", description="Установить себе ник"),
        BotCommand(command="removenick", description="Удалить ник (свой/чужой)"),
        BotCommand(command="setnick", description="Установить чужой ник"),
        BotCommand(command="nicklist", description="Список всех ников"),
        BotCommand(command="top", description="Топ (общий/день/неделя/месяц)"),
        BotCommand(command="addstar", description="Добавить звезды @user N"),
        BotCommand(command="removestar", description="Убрать звезды @user N"),
        BotCommand(command="setstars", description="Установить звезды @user N"),
        BotCommand(command="makezam", description="Назначить зама @user уровень"),
        BotCommand(command="removezam", description="Снять зама @user"),
        BotCommand(command="history", description="История изменений @user"),
        BotCommand(command="historyall", description="Вся история изменений"),
        BotCommand(command="addot", description="Добавить отчет @user N [дата]"),
        BotCommand(command="ot", description="Просмотр отчета [дата]"),
        BotCommand(command="removeot", description="Удалить отчет дата"),
        BotCommand(command="otlist", description="Отчеты: 7дней / @user / день/неделя/месяц / чек"),
        BotCommand(command="otinfo", description="Текущие настройки отчетов"),
        BotCommand(command="setot", description="Меню настройки отчетов"),
        BotCommand(command="setnorm", description="Установить норму инвайтов"),
        BotCommand(command="setbonus", description="Установить процент надбавки"),
        BotCommand(command="setsalary", description="Установить зарплату уровень N"),
        BotCommand(command="users", description="Все пользователи"),
        BotCommand(command="removeuser", description="Удалить пользователя @user"),
        BotCommand(command="adduser", description="Добавить пользователя @user ID"),
        BotCommand(command="topclear", description="Очистить данные топа"),
        # Новые команды для задач
        BotCommand(command="addtask", description="Добавить задачу (4+)"),  # ИЗМЕНЕНО: теперь 4+
        BotCommand(command="tasklist", description="Список задач (1+)"),
        BotCommand(command="taskcomplete", description="Отметить выполнение (1+)"),
        BotCommand(command="removetask", description="Удалить задачу (5+)"),
    ]
    
    await bot.set_my_commands(commands, scope=BotCommandScopeDefault())
    logging.info("Команды бота успешно зарегистрированы")

def role_by_stars(stars: int):
    """Определяет роль по новой системе"""
    if stars >= 200: return 5
    if stars >= 80: return 4
    if stars >= 40: return 3
    if stars >= 20: return 2
    if stars >= 10: return 1
    return 0

async def ensure_user(msg: Message):
    """Проверяет и создает пользователя"""
    if not msg.from_user:
        return None
    
    users = await get_cached_users()
    user = next((u for u in users if str(u[0]) == str(msg.from_user.id)), None)
    
    if not user:
        user = await get_user(
            msg.from_user.id,
            msg.from_user.username or f"id{msg.from_user.id}"
        )
        await get_cached_users(force_refresh=True)
    
    if msg.from_user.id == FOUNDER_ID and user[3] != 6:
        await update_role(msg.from_user.id, 6)
        await get_cached_users(force_refresh=True)
        users = await get_cached_users()
        user = next((u for u in users if str(u[0]) == str(msg.from_user.id)), None)
    
    return user

async def format_user(u, include_at=False):
    """Форматирует информацию о пользователе"""
    role_info = ROLES.get(u[3], "Неизвестно")
    username_display = f"@{u[1]}" if include_at and u[1] and not u[1].startswith("id") else u[1]
    
    nickname = None
    try:
        nickname = await get_nickname(u[0])
    except:
        pass
    
    if nickname:
        return f"<b>{nickname}</b> ({username_display})\n\n⭐️ Звезды: {u[2]}\n🎖 Роль: {role_info}"
    else:
        return f"<b>{username_display}</b>\n\n⭐️ Звезды: {u[2]}\n🎖 Роль: {role_info}"

def parse_args(msg_text: str, expected: int):
    parts = msg_text.split()
    if len(parts) != expected + 1:
        return None
    return parts[1:]

def format_date(timestamp: str) -> str:
    """Форматирует дату в читаемый вид"""
    try:
        dt = datetime.strptime(timestamp, "%Y-%m-%d %H:%M:%S")
        return dt.strftime("%d.%m.%Y %H:%M")
    except:
        return timestamp

def escape_username(username: str) -> str:
    """Экранирует юзернейм для отображения без пинга"""
    if not username:
        return "Неизвестно"
    if username.startswith("id"):
        return username
    return f"@{username}"

async def get_user_display_name(user_id: int, username: str) -> str:
    """Возвращает отображаемое имя (ник или юзернейм)"""
    try:
        nickname = await get_nickname(user_id)
        if nickname:
            return nickname
    except:
        pass
    return escape_username(username)

async def get_user_full_info(user_id: int) -> tuple:
    """Возвращает полную информацию о пользователе"""
    user = await get_user_by_id(user_id)
    if not user:
        return None
    nickname = await get_nickname(user_id)
    return user, nickname

# ========== ФУНКЦИИ ДЛЯ ПРОВЕРКИ ПРАВ ==========

def check_permission(user_role: int, required_role: int) -> bool:
    """Проверяет, достаточно ли прав у пользователя"""
    return user_role >= required_role

def get_required_role(command: str) -> int:
    """Возвращает минимальный уровень для команды"""
    permissions = {
        'help': 1, 'stats': 1, 'addnick': 1, 'removenick_self': 1,
        'top': 4,
        'stats_with_user': 5, 'addstar': 5, 'removestar': 5, 'makezam': 5,
        'removezam': 5, 'nicklist': 4, 'addot': 5, 'ot': 5, 'removeot': 5, 'otlist': 5,  # ИЗМЕНЕНО: nicklist теперь 4
        'setstars': 6, 'removeuser': 6, 'users': 6, 'history': 6, 'topclear': 6,
        'setnick': 6, 'removenick_other': 6, 'historyall': 6, 'adduser': 6,
        'otinfo': 6, 'setot': 6, 'setnorm': 6, 'setbonus': 6, 'setsalary': 6,
        'addtask': 4, 'tasklist': 1, 'taskcomplete': 1, 'removetask': 5,  # ИЗМЕНЕНО: addtask теперь 4
    }
    return permissions.get(command, 6)

# ========== ФУНКЦИЯ ДЛЯ ОТПРАВКИ УВЕДОМЛЕНИЙ ==========

async def send_role_upgrade_notification(user_id: int, username: str, old_role: int, new_role: int):
    """Отправляет уведомление о повышении уровня"""
    try:
        old_role_name = ROLES.get(old_role, f"Уровень {old_role}")
        new_role_name = ROLES.get(new_role, f"Уровень {new_role}")
        message = f"@{username}, Ты повысил свой уровень заместителя до {new_role_name}"
        await bot.send_message(user_id, message)
        logging.info(f"Пользователь @{username} повышен: {old_role_name} → {new_role_name}")
    except Exception as e:
        logging.error(f"Не удалось отправить уведомление о повышении пользователю {user_id}: {e}")

# ========== ФУНКЦИИ ДЛЯ РАСЧЕТА ОТЧЕТОВ ==========

def calculate_stars_by_formula(invites_count: int) -> int:
    """Рассчитывает количество звезд по формуле из Excel"""
    if invites_count >= 100: return 39
    elif invites_count >= 95: return 37
    elif invites_count >= 90: return 35
    elif invites_count >= 85: return 33
    elif invites_count >= 80: return 31
    elif invites_count >= 75: return 29
    elif invites_count >= 70: return 27
    elif invites_count >= 65: return 25
    elif invites_count >= 60: return 23
    elif invites_count >= 55: return 21
    elif invites_count >= 50: return 19
    elif invites_count >= 45: return 17
    elif invites_count >= 40: return 15
    elif invites_count >= 35: return 13
    elif invites_count >= 30: return 11
    elif invites_count >= 25: return 9
    elif invites_count >= 20: return 7
    elif invites_count >= 15: return 5
    elif invites_count >= 10: return 3
    elif invites_count >= 5: return 1
    else: return -1

async def calculate_report_data(zam_level: int, invites_count: int):
    """Рассчитывает данные для отчета зама"""
    settings = await get_cached_settings()
    norm = settings[1]
    bonus_percentage = settings[2]
    
    salaries = await get_cached_salaries()
    salary_per_person = salaries.get(zam_level)
    
    if not salary_per_person:
        if zam_level == 1: salary_per_person = 300000
        elif zam_level == 2: salary_per_person = 400000
        elif zam_level == 3: salary_per_person = 500000
        elif zam_level == 4: salary_per_person = 600000
        elif zam_level == 5: salary_per_person = 700000
        else: salary_per_person = 300000
    
    bonus_salary_per_person = salary_per_person + (salary_per_person * bonus_percentage // 100)
    norm_done = "Выполнена" if invites_count >= norm else "Не выполнена"
    
    salary_for_norm = 0
    bonus_salary = 0
    extra_invites = 0
    
    if invites_count >= norm:
        salary_for_norm = salary_per_person * norm
        extra_invites = invites_count - norm
        if extra_invites > 0:
            bonus_salary = extra_invites * bonus_salary_per_person
    
    total_salary = salary_for_norm + bonus_salary
    total_stars = calculate_stars_by_formula(invites_count)
    
    return {
        'norm': norm,
        'norm_done': norm_done,
        'salary_per_person': salary_per_person,
        'bonus_salary_per_person': bonus_salary_per_person,
        'salary_for_norm': salary_for_norm,
        'extra_invites': extra_invites,
        'bonus_salary': bonus_salary,
        'total_salary': total_salary,
        'total_stars': total_stars
    }

# ========== ФУНКЦИИ ДЛЯ ЛОГИРОВАНИЯ ==========

async def log_to_admin_chat(log_data: dict):
    """Отправляет логи действий в админ-чат"""
    try:
        current_time = datetime.now().strftime("%d.%m.%Y | %H:%M (мск)")
        log_message = f"📝 <b>ЛОГ</b>\n\n"
        
        issuer_info = await get_user_full_info(log_data['issuer_id'])
        if issuer_info:
            user, nickname = issuer_info
            if nickname:
                log_message += f"👤 <b>Инициатор:</b> {nickname} ({escape_username(user[1])})\n"
            else:
                log_message += f"👤 <b>Инициатор:</b> {escape_username(user[1])}\n"
            log_message += f"🆔 <b>ID:</b> {log_data['issuer_id']}\n\n"
        
        log_message += f"⚡ <b>Действие:</b> {log_data['action']}\n\n"
        
        if 'target_display' in log_data:
            log_message += f"🎯 <b>Цель:</b> {log_data['target_display']}\n"
        if 'target_id' in log_data and log_data['target_id']:
            log_message += f"🆔 <b>ID:</b> {log_data['target_id']}\n"
        if 'old_stars' in log_data and 'new_stars' in log_data:
            log_message += f"\n⭐ <b>Было звезд:</b> {log_data['old_stars']}\n"
            log_message += f"⭐ <b>Стало звезд:</b> {log_data['new_stars']}\n"
        if 'new_nickname' in log_data:
            log_message += f"\n📝 <b>Новый ник:</b> {log_data['new_nickname']}\n"
        if 'given_level' in log_data:
            role_name = ROLES.get(log_data['given_level'], f"Уровень {log_data['given_level']}")
            log_message += f"\n📊 <b>Выдано:</b> {role_name}\n"
        if 'old_level' in log_data:
            old_role_name = ROLES.get(log_data['old_level'], f"Уровень {log_data['old_level']}")
            log_message += f"📊 <b>Был уровень:</b> {old_role_name}\n"
        if 'invites_count' in log_data:
            log_message += f"\n📊 <b>Инвайтов:</b> {log_data['invites_count']}\n"
        if 'report_date' in log_data:
            log_message += f"📅 <b>Дата отчета:</b> {log_data['report_date']}\n"
        if 'norm' in log_data:
            log_message += f"\n📊 <b>Норма:</b> {log_data['norm']}\n"
        if 'bonus_percentage' in log_data:
            log_message += f"📊 <b>Бонус:</b> {log_data['bonus_percentage']}%\n"
        if 'level' in log_data and 'salary' in log_data:
            role_name = ROLES.get(log_data['level'], f"Уровень {log_data['level']}")
            log_message += f"\n💰 <b>Зарплата {role_name}:</b> {log_data['salary']:,}\n"
        if 'task_description' in log_data:
            log_message += f"\n📋 <b>Задача:</b> {log_data['task_description']}\n"
        if 'task_deadline' in log_data:
            log_message += f"⏰ <b>Срок:</b> {log_data['task_deadline']}\n"
        
        log_message += f"\n⏰ <b>Дата | Время:</b> {current_time}"
        await bot.send_message(ADMIN_CHAT_ID, log_message, parse_mode="HTML")
    except Exception as e:
        logging.error(f"Ошибка отправки лога: {e}")

# ========== ФУНКЦИИ ДЛЯ ФОРМАТИРОВАНИЯ ==========

def format_number(num: int) -> str:
    """Форматирует число с разделителями"""
    return f"{num:,}".replace(",", ".")

def get_medal_icon(position: int) -> str:
    """Возвращает эмодзи для позиции в топе"""
    medals = {1: "🥇", 2: "🥈", 3: "🥉", 4: "4️⃣", 5: "5️⃣", 6: "6️⃣", 7: "7️⃣", 8: "8️⃣", 9: "9️⃣", 10: "🔟"}
    return medals.get(position, f"{position}.")

# ========== КОМАНДА /OTLIST ==========

@router.message(Command("otlist"))
async def otlist_cmd(msg: Message):
    """Универсальная команда для просмотра отчетов"""
    issuer = await ensure_user(msg)
    
    if not check_permission(issuer[3], get_required_role('otlist')):
        await msg.reply("❌ <b>Недостаточно прав</b>", parse_mode="HTML")
        return
    
    parts = msg.text.split()
    
    await bot.send_chat_action(msg.chat.id, "typing")
    
    if len(parts) == 1:
        await otlist_recent(msg, issuer)
    elif len(parts) == 2 and parts[1].startswith("@"):
        await otlist_user(msg, issuer, parts[1].replace("@", ""))
    elif len(parts) == 2 and parts[1].lower() in ["день", "неделя", "месяц", "day", "week", "month"]:
        await otlist_top(msg, issuer, parts[1].lower())
    elif len(parts) == 2 and parts[1].lower() in ["чек", "check", "me", "я"]:
        await otlist_mycheck(msg, issuer)
    else:
        await show_otlist_help(msg)

async def otlist_recent(msg: Message, issuer):
    """Вариант 1: /otlist - отчеты за последние 7 дней"""
    try:
        today = datetime.now()
        week_ago = (today - timedelta(days=7)).strftime("%Y-%m-%d")
        
        all_reports = await get_cached_reports(week_ago)
        
        reports_by_date = {}
        for report in all_reports:
            date = report[0]
            if date not in reports_by_date:
                reports_by_date[date] = []
            reports_by_date[date].append(report)
        
        dates = []
        for i in range(7):
            date = today - timedelta(days=i)
            dates.append({
                'date': date.strftime("%Y-%m-%d"),
                'display': date.strftime("%d.%m.%Y"),
                'short': date.strftime("%d.%m.%y")
            })
        
        text_parts = ["📊 <b>ОТЧЕТЫ ЗА ПОСЛЕДНИЕ 7 ДНЕЙ</b>\n\n"]
        total_invites = 0
        total_salary = 0
        has_reports = False
        
        for d in dates:
            reports = reports_by_date.get(d['date'], [])
            if reports:
                has_reports = True
                day_invites = 0
                day_salary = 0
                
                for r in reports:
                    day_invites += r[2]
                    calc = await cached_calculate(r[5] or 1, r[2])
                    day_salary += calc['total_salary']
                
                emoji = "🔥" if len(reports) >= 5 else "📈" if len(reports) >= 3 else "📋"
                
                text_parts.append(f"{emoji} <b>{d['display']}</b>\n")
                text_parts.append(f"   👥 Отчетов: {len(reports)}\n")
                text_parts.append(f"   📥 Инвайтов: {day_invites}\n")
                text_parts.append(f"   💰 Зарплата: {format_number(day_salary)}\n")
                text_parts.append(f"   🔍 /ot {d['short']}\n\n")
                
                total_invites += day_invites
                total_salary += day_salary
        
        if not has_reports:
            await msg.reply("📭 <b>Нет отчетов за последние 7 дней</b>", parse_mode="HTML")
            return
        
        text_parts.append(f"<blockquote><b>ИТОГО ЗА 7 ДНЕЙ:</b>\n")
        text_parts.append(f"📥 Инвайтов: {total_invites}\n")
        text_parts.append(f"💰 Зарплата: {format_number(total_salary)}</blockquote>")
        
        await msg.reply("".join(text_parts), parse_mode="HTML")
        
    except Exception as e:
        logging.error(f"Ошибка в otlist_recent: {e}")
        await msg.reply("❌ <b>Ошибка при получении отчетов</b>", parse_mode="HTML")

async def otlist_user(msg: Message, issuer, username: str):
    """Вариант 2: /otlist @username - отчеты конкретного зама"""
    try:
        users = await get_cached_users()
        target = next((u for u in users if u[1] == username), None)
        
        if not target:
            await msg.reply("❌ <b>Пользователь не найден</b>", parse_mode="HTML")
            return
        
        if target[3] == 0 or target[3] == 6:
            await msg.reply("❌ <b>Этот пользователь не является замом</b>", parse_mode="HTML")
            return
        
        nickname = await get_nickname(target[0])
        display_name = nickname if nickname else f"@{target[1]}"
        role_name = ROLES.get(target[3], f"Уровень {target[3]}")
        
        month_ago = (datetime.now() - timedelta(days=30)).strftime("%Y-%m-%d")
        
        async with aiosqlite.connect("database.db") as db:
            async with db.execute("""
                SELECT report_date, invites_count
                FROM reports 
                WHERE zam_id = ? AND report_date >= ?
                ORDER BY report_date DESC
                LIMIT 15
            """, (target[0], month_ago)) as cursor:
                reports = await cursor.fetchall()
        
        if not reports:
            await msg.reply(f"📭 <b>У {display_name} нет отчетов за последние 30 дней</b>", parse_mode="HTML")
            return
        
        text_parts = [f"📋 <b>ОТЧЕТЫ {display_name} [{role_name}]</b>\n"]
        text_parts.append("<i>за последние 30 дней</i>\n\n")
        
        total_invites = 0
        total_salary = 0
        total_stars = 0
        zam_level = target[3]
        
        for r in reports:
            report_date = datetime.strptime(r[0], "%Y-%m-%d").strftime("%d.%m.%Y")
            invites = r[1]
            
            calc = await cached_calculate(zam_level, invites)
            stars = calc['total_stars'] if calc['total_stars'] > 0 else 0
            
            text_parts.append(f"📅 <b>{report_date}</b>\n")
            text_parts.append(f"   📥 Инвайтов: {invites}\n")
            text_parts.append(f"   💰 Зарплата: {format_number(calc['total_salary'])}\n")
            text_parts.append(f"   ⭐️ Звезд: +{stars}\n\n")
            
            total_invites += invites
            total_salary += calc['total_salary']
            total_stars += stars
        
        text_parts.append(f"<blockquote><b>ВСЕГО ЗА 30 ДНЕЙ:</b>\n")
        text_parts.append(f"📥 Инвайтов: {total_invites}\n")
        text_parts.append(f"💰 Зарплата: {format_number(total_salary)}\n")
        text_parts.append(f"⭐️ Звезд: +{total_stars}</blockquote>")
        
        await msg.reply("".join(text_parts), parse_mode="HTML")
        
    except Exception as e:
        logging.error(f"Ошибка в otlist_user: {e}")
        await msg.reply("❌ <b>Ошибка при получении отчетов</b>", parse_mode="HTML")

async def otlist_top(msg: Message, issuer, period: str):
    """Вариант 3: /otlist день/неделя/месяц - топ замов за период"""
    try:
        today = datetime.now()
        
        if period in ["день", "day"]:
            start_date = today.strftime("%Y-%m-%d")
            period_name = "ДЕНЬ"
        elif period in ["неделя", "week"]:
            start_date = (today - timedelta(days=7)).strftime("%Y-%m-%d")
            period_name = "НЕДЕЛЮ"
        else:
            start_date = (today - timedelta(days=30)).strftime("%Y-%m-%d")
            period_name = "МЕСЯЦ"
        
        all_reports = await get_cached_reports(start_date)
        
        if not all_reports:
            await msg.reply(f"📭 <b>Нет отчетов за {period_name}</b>", parse_mode="HTML")
            return
        
        zams_stats = {}
        
        for report in all_reports:
            zam_id = report[1]
            invites = report[2]
            username = report[3]
            nickname = report[4]
            zam_level = report[5] or 1
            
            if zam_id not in zams_stats:
                zams_stats[zam_id] = {
                    'username': username,
                    'nickname': nickname,
                    'level': zam_level,
                    'total_invites': 0,
                    'total_salary': 0,
                    'total_stars': 0,
                    'reports_count': 0
                }
            
            calc = await cached_calculate(zam_level, invites)
            stats = zams_stats[zam_id]
            stats['total_invites'] += invites
            stats['total_salary'] += calc['total_salary']
            stats['total_stars'] += calc['total_stars'] if calc['total_stars'] > 0 else 0
            stats['reports_count'] += 1
        
        zams_list = list(zams_stats.values())
        top_by_invites = sorted(zams_list, key=lambda x: x['total_invites'], reverse=True)[:10]
        top_by_stars = sorted(zams_list, key=lambda x: x['total_stars'], reverse=True)[:5]
        
        text_parts = [f"📊 <b>ОТЧЕТЫ ЗА {period_name}</b>\n"]
        text_parts.append(f"<i>с {start_date} по {today.strftime('%Y-%m-%d')}</i>\n\n")
        
        text_parts.append("🔥 <b>ТОП ЗАМОВ ПО ИНВАЙТАМ:</b>\n")
        for i, zam in enumerate(top_by_invites, 1):
            medal = get_medal_icon(i)
            zam_name = zam['nickname'] if zam['nickname'] else f"@{zam['username']}"
            
            text_parts.append(f"{medal} <b>{zam_name}</b> [{zam['level']}]\n")
            text_parts.append(f"   📥 Инвайтов: {zam['total_invites']}\n")
            text_parts.append(f"   💰 Зарплата: {format_number(zam['total_salary'])}\n")
            if i <= 3:
                text_parts.append(f"   ⭐️ Звезд: +{zam['total_stars']}\n")
            text_parts.append("\n")
        
        text_parts.append("✨ <b>ТОП ПО ЗВЕЗДАМ:</b>\n")
        for i, zam in enumerate(top_by_stars, 1):
            zam_name = zam['nickname'] if zam['nickname'] else f"@{zam['username']}"
            text_parts.append(f"{i}. <b>{zam_name}</b> [{zam['level']}] - +{zam['total_stars']}⭐️\n")
        text_parts.append("\n")
        
        total_invites = sum(z['total_invites'] for z in zams_list)
        total_salary = sum(z['total_salary'] for z in zams_list)
        total_stars = sum(z['total_stars'] for z in zams_list)
        
        text_parts.append(f"<blockquote><b>ОБЩАЯ СТАТИСТИКА:</b>\n")
        text_parts.append(f"👥 Замов: {len(zams_list)}\n")
        text_parts.append(f"📋 Отчетов: {sum(z['reports_count'] for z in zams_list)}\n")
        text_parts.append(f"📥 Инвайтов: {total_invites}\n")
        text_parts.append(f"💰 Зарплата: {format_number(total_salary)}\n")
        text_parts.append(f"⭐️ Звезд: +{total_stars}</blockquote>")
        
        await msg.reply("".join(text_parts), parse_mode="HTML")
        
    except Exception as e:
        logging.error(f"Ошибка в otlist_top: {e}")
        await msg.reply("❌ <b>Ошибка при получении топа</b>", parse_mode="HTML")

async def otlist_mycheck(msg: Message, issuer):
    """Вариант 4: /otlist чек - проверка себя"""
    try:
        user_id = issuer[0]
        username = issuer[1]
        nickname = await get_nickname(user_id)
        display_name = nickname if nickname else f"@{username}"
        zam_level = issuer[3]
        role_name = ROLES.get(zam_level, f"Уровень {zam_level}")
        
        today = datetime.now().strftime("%Y-%m-%d")
        week_ago = (datetime.now() - timedelta(days=7)).strftime("%Y-%m-%d")
        month_ago = (datetime.now() - timedelta(days=30)).strftime("%Y-%m-%d")
        
        async with aiosqlite.connect("database.db") as db:
            async with db.execute("""
                SELECT report_date, invites_count
                FROM reports
                WHERE zam_id = ? AND report_date >= ?
                ORDER BY report_date DESC
            """, (user_id, month_ago)) as cursor:
                all_reports = await cursor.fetchall()
        
        today_report = None
        week_invites = 0
        week_salary = 0
        week_stars = 0
        month_invites = 0
        month_salary = 0
        month_stars = 0
        
        for r in all_reports:
            report_date = r[0]
            invites = r[1]
            
            if report_date == today:
                today_report = r
            
            calc = await cached_calculate(zam_level, invites)
            
            if report_date >= week_ago:
                week_invites += invites
                week_salary += calc['total_salary']
                week_stars += calc['total_stars'] if calc['total_stars'] > 0 else 0
            
            month_invites += invites
            month_salary += calc['total_salary']
            month_stars += calc['total_stars'] if calc['total_stars'] > 0 else 0
        
        text_parts = [f"🧾 <b>ВАШ ЧЕК, {display_name} [{role_name}]</b>\n\n"]
        
        text_parts.append(f"📅 <b>СЕГОДНЯ ({datetime.now().strftime('%d.%m.%Y')}):</b>\n")
        if today_report:
            calc = await cached_calculate(zam_level, today_report[1])
            norm = calc['norm']
            extra = today_report[1] - norm if today_report[1] > norm else 0
            
            norm_status = "✅" if today_report[1] >= norm else "❌"
            text_parts.append(f"{norm_status} Инвайты: {today_report[1]}\n")
            if today_report[1] >= norm:
                text_parts.append(f"✅ Норма: +{extra} (выполнена)\n")
            else:
                text_parts.append(f"❌ Норма: не выполнена (-{norm - today_report[1]})\n")
            text_parts.append(f"💰 Зарплата: {format_number(calc['salary_for_norm'])}\n")
            if calc['bonus_salary'] > 0:
                text_parts.append(f"💰 Бонус: +{format_number(calc['bonus_salary'])}\n")
            stars = calc['total_stars'] if calc['total_stars'] > 0 else 0
            text_parts.append(f"⭐️ Звезды: +{stars}\n")
        else:
            text_parts.append(f"📭 Нет отчета за сегодня\n")
        text_parts.append("\n")
        
        text_parts.append(f"📊 <b>ЭТА НЕДЕЛЯ:</b>\n")
        text_parts.append(f"📥 Инвайты: {week_invites}\n")
        text_parts.append(f"💰 Заработано: {format_number(week_salary)}\n")
        text_parts.append(f"⭐️ Получено: +{week_stars}\n\n")
        
        text_parts.append(f"📆 <b>ЭТОТ МЕСЯЦ:</b>\n")
        text_parts.append(f"📥 Инвайты: {month_invites}\n")
        text_parts.append(f"💰 Заработано: {format_number(month_salary)}\n")
        text_parts.append(f"⭐️ Получено: +{month_stars}\n")
        
        await msg.reply("".join(text_parts), parse_mode="HTML")
        
    except Exception as e:
        logging.error(f"Ошибка в otlist_mycheck: {e}")
        await msg.reply("❌ <b>Ошибка при получении вашей статистики</b>", parse_mode="HTML")

async def show_otlist_help(msg: Message):
    """Показывает помощь по команде otlist"""
    help_text = (
        "📋 <b>Команда /otlist</b>\n\n"
        "<b>Доступные варианты:</b>\n\n"
        "🔹 <code>/otlist</code> - отчеты за последние 7 дней\n\n"
        "🔹 <code>/otlist @username</code> - отчеты конкретного зама\n\n"
        "🔹 <code>/otlist день</code> - топ замов за сегодня\n\n"
        "🔹 <code>/otlist неделя</code> - топ замов за неделю\n\n"
        "🔹 <code>/otlist месяц</code> - топ замов за месяц\n\n"
        "🔹 <code>/otlist чек</code> - ваша персональная статистика\n"
    )
    await msg.reply(help_text, parse_mode="HTML")

# ========== ОСТАЛЬНЫЕ КОМАНДЫ БОТА ==========

@router.message(Command("start"))
async def start_cmd(msg: Message):
    await ensure_user(msg)
    await msg.reply("🤖 <b>Бот запущен.</b>\n\nПодробнее - /help", parse_mode="HTML")

@router.message(Command("help"))
async def help_cmd(msg: Message):
    user = await ensure_user(msg)
    if not check_permission(user[3], get_required_role('help')):
        await msg.reply("❌ <b>Недостаточно прав</b>", parse_mode="HTML")
        return
    
    help_text = (
        "📋 <b>Помощь по боту</b>\n\n"
        "🎯 <b>Уровень 1 (ZAM 1-3):</b>\n"
        "• /stats - Ваша статистика\n"
        "• /help - помощь по боту\n"
        "• /addnick [ник] - установить себе ник\n"
        "• /removenick - удалить свой ник\n"
        "• /tasklist - список задач\n"
        "• /taskcomplete [номер] - отметить выполнение задачи\n\n"
        "🎯 <b>Уровень 4 (ZAM 4):</b>\n"
        "• /top - общий топ\n"
        "• /top день - топ за день\n"
        "• /top неделя - топ за неделю\n"
        "• /top месяц - топ за месяц\n"
        "• /nicklist - список всех ников\n"  # ИЗМЕНЕНО: перенесено с 5 на 4 уровень
        "• /addtask [номер] [период] [задача] - добавить задачу\n\n"  # ИЗМЕНЕНО: перенесено с 5 на 4 уровень
        "🎯 <b>Уровень 5 (ZAM 5):</b>\n"
        "• /stats @user - звезды пользователя\n"
        "• /addstar N @user - добавить звезды\n"
        "• /removestar N @user - убрать звезды\n"
        "• /makezam @user lvl - назначить зама\n"
        "• /removezam @user - снять зама\n"
        "• /addot @user N [дата] - добавить отчет\n"
        "• /ot [дата] - просмотр отчета\n"
        "• /removeot [дата] - удаление отчета\n"
        "• /otlist - список отчетов (7дней/@user/топ/чек)\n"
        "• /removetask [номер] - удалить задачу\n\n"
        "👑 <b>Уровень 6 (Основатель):</b>\n"
        "• /setstars N @user - установить кол-во звезд\n"
        "• /history @user - история изменений\n"
        "• /historyall - история всех изменений\n"
        "• /removeuser @user - удалить пользователя\n"
        "• /users - все пользователи\n"
        "• /topclear - очистить данные для топа\n"
        "• /setnick @user [ник] - установить ник\n"
        "• /removenick @user - удалить чужой ник\n"
        "• /adduser @user ID - добавить пользователя в БД\n"
        "• /setot - настройка отчетов\n"
        "• /otinfo - текущие настройки"
    )
    await msg.reply(help_text, parse_mode="HTML")

# ========== КОМАНДЫ ДЛЯ ОТЧЕТОВ ==========

@router.message(Command("addot"))
async def addot_cmd(msg: Message):
    issuer = await ensure_user(msg)
    if not check_permission(issuer[3], get_required_role('addot')):
        await msg.reply("❌ <b>Недостаточно прав</b>", parse_mode="HTML")
        return
    
    parts = msg.text.split()
    if len(parts) < 3:
        await msg.reply("📝 <b>Использование:</b> /addot @username кол-во_инвайтов [дата]\n"
                       "Дата в формате ДД.ММ.ГГ (по умолчанию сегодня)", parse_mode="HTML")
        return
    
    try:
        uname = parts[1].replace("@", "")
        invites = int(parts[2])
        
        if len(parts) > 3:
            report_date = parts[3]
            try:
                day, month, year = report_date.split(".")
                if len(year) == 2:
                    year = "20" + year
                report_date = f"{year}-{month.zfill(2)}-{day.zfill(2)}"
                display_date = f"{day}.{month}.{year}"
            except:
                await msg.reply("❌ <b>Неверный формат даты. Используйте: ДД.ММ.ГГ</b>", parse_mode="HTML")
                return
        else:
            today = datetime.now()
            report_date = today.strftime("%Y-%m-%d")
            display_date = today.strftime("%d.%m.%Y")
        
        users = await get_cached_users()
        target = next((u for u in users if u[1] == uname), None)
        if not target:
            await msg.reply("❌ <b>Пользователь не найден</b>", parse_mode="HTML")
            return
        
        if target[3] == 0 or target[3] == 6:
            await msg.reply("❌ <b>Этот пользователь не является замов</b>", parse_mode="HTML")
            return
        
        await add_report(report_date, target[0], invites)
        
        await get_cached_reports(force_refresh=True)
        
        await log_to_admin_chat({
            'issuer_id': issuer[0],
            'action': 'Добавление отчета по инвайтам',
            'target_display': escape_username(target[1]),
            'target_id': target[0],
            'invites_count': invites,
            'report_date': display_date
        })
        
        issuer_display = escape_username(issuer[1])
        target_display = escape_username(target[1])
        
        await msg.reply(f"✅<b>Отчет добавлен:</b>\n\n"
                       f"Добавлено: {target_display}\n"
                       f"Добавил: {issuer_display}\n\n"
                       f"Инвайтов: {invites}\n"
                       f"Дата: {display_date}", parse_mode="HTML")
        
    except ValueError:
        await msg.reply("❌ <b>Количество инвайтов должно быть числом</b>", parse_mode="HTML")

@router.message(Command("ot"))
async def ot_cmd(msg: Message):
    issuer = await ensure_user(msg)
    
    if not check_permission(issuer[3], get_required_role('ot')):
        await msg.reply("❌ <b>Недостаточно прав</b>", parse_mode="HTML")
        return
    
    parts = msg.text.split()
    
    if len(parts) > 1:
        try:
            date_str = parts[1]
            day, month, year = date_str.split(".")
            if len(year) == 2:
                year = "20" + year
            report_date = f"{year}-{month.zfill(2)}-{day.zfill(2)}"
            display_date = f"{day}.{month}.{year}"
        except:
            await msg.reply("❌ <b>Неверный формат даты. Используйте: ДД.ММ.ГГ</b>", parse_mode="HTML")
            return
    else:
        today = datetime.now()
        report_date = today.strftime("%Y-%m-%d")
        display_date = today.strftime("%d.%m.%Y")
    
    reports = await get_report_by_date(report_date)
    if not reports:
        await msg.reply(f"📭 <b>Нет отчетов за {display_date}</b>", parse_mode="HTML")
        return
    
    report_text = f"<b>Суточный отчет по инвайтам</b>\n"
    report_text += f"<i>за {display_date}</i>\n\n"
    
    total_invites = 0
    total_earned = 0
    
    for i, r in enumerate(reports, 1):
        zam_id = r[2]
        invites = r[3]
        username = r[5]
        nickname = r[6]
        zam_level = r[7]
        
        calc = await calculate_report_data(zam_level, invites)
        
        zam_name = nickname if nickname else f"@{username}"
        
        report_text += f"<b>{i}. {zam_name}[{zam_level}] (@{username})</b>\n"
        norm_text = f"Норма ({calc['norm']}): {calc['norm_done']} - (+{format_number(calc['salary_for_norm'])})\n"
        report_text += norm_text
        
        if calc['extra_invites'] > 0:
            report_text += f"Сверх норма: {calc['extra_invites']} (+{format_number(calc['bonus_salary'])})\n"
        
        stars_display = f"+{calc['total_stars']}⭐️" if calc['total_stars'] > 0 else f"{calc['total_stars']}⭐️"
        report_text += f"Итог зп: +{format_number(calc['total_salary'])} | {stars_display}\n\n"
        
        total_invites += invites
        total_earned += calc['total_salary']
    
    report_text += f"<blockquote>Итоговый инвайт за сутки:\n"
    report_text += f"Кол-во человек: {total_invites}\n"
    report_text += f"Заработано замами: {format_number(total_earned)}</blockquote>"
    
    await msg.reply(report_text, parse_mode="HTML")

@router.message(Command("removeot"))
async def removeot_cmd(msg: Message):
    issuer = await ensure_user(msg)
    
    if not check_permission(issuer[3], get_required_role('removeot')):
        await msg.reply("❌ <b>Недостаточно прав</b>", parse_mode="HTML")
        return
    
    parts = msg.text.split()
    if len(parts) < 2:
        await msg.reply("📝 <b>Использование:</b> /removeot дата\n"
                       "Дата в формате ДД.ММ.ГГ", parse_mode="HTML")
        return
    
    try:
        date_str = parts[1]
        day, month, year = date_str.split(".")
        if len(year) == 2:
            year = "20" + year
        report_date = f"{year}-{month.zfill(2)}-{day.zfill(2)}"
        display_date = f"{day}.{month}.{year}"
        
        reports = await get_report_by_date(report_date)
        if not reports:
            await msg.reply(f"📭 <b>Нет отчетов за {display_date} для удаления</b>", parse_mode="HTML")
            return
        
        await delete_report_by_date(report_date)
        
        await get_cached_reports(force_refresh=True)
        
        await log_to_admin_chat({
            'issuer_id': issuer[0],
            'action': 'Удаление отчета за дату',
            'report_date': display_date
        })
        
        await msg.reply(f"✅ <b>Отчет за {display_date} успешно удален</b>", parse_mode="HTML")
        
    except:
        await msg.reply("❌ <b>Неверный формат даты. Используйте: ДД.ММ.ГГ</b>", parse_mode="HTML")

@router.message(Command("setot"))
async def setot_cmd(msg: Message):
    issuer = await ensure_user(msg)
    
    if not check_permission(issuer[3], get_required_role('setot')):
        await msg.reply("❌ <b>Недостаточно прав</b>", parse_mode="HTML")
        return
    
    help_text = (
        "⚙️ <b>Настройка отчетов:</b>\n\n"
        "<b>Основные настройки:</b>\n"
        "/setnorm кол-во - установить норму инвайтов\n"
        "/setbonus кол-во - процент надбавки за превышение\n\n"
        "<b>Зарплаты по уровням:</b>\n"
        "/setsalary 1 кол-во - зарплата для уровня 1 (за 1 человека)\n"
        "/setsalary 2 кол-во - зарплата для уровня 2 (за 1 человека)\n"
        "/setsalary 3 кол-во - зарплата для уровня 3 (за 1 человека)\n"
        "/setsalary 4 кол-во - зарплата для уровня 4 (за 1 человека)\n"
        "/setsalary 5 кол-во - зарплата для уровня 5 (за 1 человека)\n\n"
        "<b>Просмотр текущих настроек:</b>\n"
        "/otinfo"
    )
    await msg.reply(help_text, parse_mode="HTML")

@router.message(Command("setnorm"))
async def setnorm_cmd(msg: Message):
    issuer = await ensure_user(msg)
    
    if not check_permission(issuer[3], get_required_role('setnorm')):
        await msg.reply("❌ <b>Недостаточно прав</b>", parse_mode="HTML")
        return
    
    parts = msg.text.split()
    if len(parts) < 2:
        await msg.reply("📝 <b>Использование:</b> /setnorm кол-во", parse_mode="HTML")
        return
    
    try:
        norm = int(parts[1])
        if norm < 1:
            await msg.reply("❌ <b>Норма должна быть больше 0</b>", parse_mode="HTML")
            return
        
        await update_report_norm(norm)
        
        _cache['settings'] = None
        
        await log_to_admin_chat({
            'issuer_id': issuer[0],
            'action': 'Изменение нормы инвайтов',
            'norm': norm
        })
        
        await msg.reply(f"✅ <b>Норма установлена:</b> {norm} инвайтов", parse_mode="HTML")
        
    except ValueError:
        await msg.reply("❌ <b>Неверный формат числа</b>", parse_mode="HTML")

@router.message(Command("setbonus"))
async def setbonus_cmd(msg: Message):
    issuer = await ensure_user(msg)
    
    if not check_permission(issuer[3], get_required_role('setbonus')):
        await msg.reply("❌ <b>Недостаточно прав</b>", parse_mode="HTML")
        return
    
    parts = msg.text.split()
    if len(parts) < 2:
        await msg.reply("📝 <b>Использование:</b> /setbonus кол-во", parse_mode="HTML")
        return
    
    try:
        bonus = int(parts[1])
        if bonus < 0 or bonus > 1000:
            await msg.reply("❌ <b>Бонус должен быть от 0 до 1000%</b>", parse_mode="HTML")
            return
        
        await update_report_bonus(bonus)
        
        _cache['settings'] = None
        
        await log_to_admin_chat({
            'issuer_id': issuer[0],
            'action': 'Изменение процента надбавки',
            'bonus_percentage': bonus
        })
        
        await msg.reply(f"✅ <b>Надбавка установлена:</b> {bonus}%", parse_mode="HTML")
        
    except ValueError:
        await msg.reply("❌ <b>Неверный формат числа</b>", parse_mode="HTML")

@router.message(Command("setsalary"))
async def setsalary_cmd(msg: Message):
    issuer = await ensure_user(msg)
    
    if not check_permission(issuer[3], get_required_role('setsalary')):
        await msg.reply("❌ <b>Недостаточно прав</b>", parse_mode="HTML")
        return
    
    parts = msg.text.split()
    if len(parts) < 3:
        await msg.reply("📝 <b>Использование:</b> /setsalary уровень кол-во", parse_mode="HTML")
        return
    
    try:
        level = int(parts[1])
        salary = int(parts[2])
        
        if level < 1 or level > 5:
            await msg.reply("❌ <b>Уровень должен быть от 1 до 5</b>", parse_mode="HTML")
            return
        
        if salary < 0:
            await msg.reply("❌ <b>Зарплата должна быть положительной</b>", parse_mode="HTML")
            return
        
        await set_zam_level_salary(level, salary)
        
        _cache['salaries'] = None
        
        await log_to_admin_chat({
            'issuer_id': issuer[0],
            'action': 'Изменение зарплаты зама',
            'level': level,
            'salary': salary
        })
        
        role_name = ROLES.get(level, f"Уровень {level}")
        await msg.reply(f"✅ <b>Зарплата для {role_name} установлена:</b> {salary:,} (за 1 человека)", parse_mode="HTML")
        
    except ValueError:
        await msg.reply("❌ <b>Неверный формат числа</b>", parse_mode="HTML")

@router.message(Command("otinfo"))
async def otinfo_cmd(msg: Message):
    issuer = await ensure_user(msg)
    
    if not check_permission(issuer[3], get_required_role('otinfo')):
        await msg.reply("❌ <b>Недостаточно прав</b>", parse_mode="HTML")
        return
    
    settings = await get_cached_settings()
    salaries = await get_cached_salaries()
    
    info_text = "📋 <b>Текущие настройки отчетов</b>\n\n"
    info_text += f"<b>Норма инвайтов:</b> {settings[1]}\n"
    info_text += f"<b>Бонус за превышение:</b> {settings[2]}%\n\n"
    info_text += "<b>Зарплаты за 1 человека:</b>\n"
    
    for level in range(1, 6):
        salary = salaries.get(level)
        if salary:
            salary_for_norm = salary * settings[1]
            bonus_salary = salary + (salary * settings[2] // 100)
            info_text += f"<b>Зам {level}:</b> {format_number(salary)}\n"
            info_text += f"  • За норму ({settings[1]} чел): {format_number(salary_for_norm)}\n"
            info_text += f"  • С бонусом (+{settings[2]}%): {format_number(bonus_salary)}\n"
        else:
            info_text += f"Зам {level}. Не установлено\n"
    
    last_updated = settings[4] if len(settings) > 4 else None
    if last_updated:
        try:
            dt = datetime.strptime(last_updated, "%Y-%m-%d %H:%M:%S")
            formatted_date = dt.strftime("%d.%m.%Y %H:%M")
        except:
            formatted_date = last_updated
    else:
        formatted_date = "Неизвестно"
    
    info_text += f"\n<b>Последнее обновление:</b>\n"
    info_text += f"- {formatted_date}"
    
    await msg.reply(info_text, parse_mode="HTML")

# ========== КОМАНДЫ НИКОВ ==========

@router.message(Command("addnick"))
async def addnick_cmd(msg: Message):
    user = await ensure_user(msg)
    
    if not check_permission(user[3], get_required_role('addnick')):
        await msg.reply("❌ <b>Недостаточно прав</b>", parse_mode="HTML")
        return
    
    parts = msg.text.split(maxsplit=1)
    if len(parts) < 2:
        await msg.reply("📝 <b>Использование:</b> /addnick [Ваш ник]", parse_mode="HTML")
        return
    
    nickname = parts[1].strip()
    
    if len(nickname) > 32:
        await msg.reply("❌ <b>Слишком длинный ник (максимум 32 символа)</b>", parse_mode="HTML")
        return
    
    if len(nickname) < 2:
        await msg.reply("❌ <b>Слишком короткий ник (минимум 2 символа)</b>", parse_mode="HTML")
        return
    
    await set_nickname(user[0], nickname)
    
    await log_to_admin_chat({
        'issuer_id': user[0],
        'action': 'Установлен новый ник',
        'new_nickname': nickname
    })
    
    username_display = escape_username(user[1])
    await msg.reply(f"✅ <b>Вы успешно установили новый никнейм</b>\n\n👤 Новый ник: <b>{nickname}</b>\n📝 Старый: {username_display}", parse_mode="HTML")

@router.message(Command("removenick"))
async def removenick_cmd(msg: Message):
    issuer = await ensure_user(msg)
    parts = msg.text.split()
    
    if len(parts) == 1:
        if not check_permission(issuer[3], get_required_role('removenick_self')):
            await msg.reply("❌ <b>Недостаточно прав</b>", parse_mode="HTML")
            return
        
        current_nickname = await get_nickname(issuer[0])
        if not current_nickname:
            await msg.reply("❌ <b>У вас нет ника для удаления</b>", parse_mode="HTML")
            return
        
        await delete_nickname(issuer[0])
        
        await log_to_admin_chat({
            'issuer_id': issuer[0],
            'action': 'Удаление своего ника'
        })
        
        await msg.reply("✅ <b>Вы успешно удалили свой никнейм</b>", parse_mode="HTML")
        
    elif len(parts) == 2:
        if not check_permission(issuer[3], get_required_role('removenick_other')):
            await msg.reply("❌ <b>Недостаточно прав</b>", parse_mode="HTML")
            return
        
        uname = parts[1].replace("@", "")
        users = await get_cached_users()
        target = next((u for u in users if u[1] == uname), None)
        if not target:
            await msg.reply("❌ <b>Пользователь не найден</b>", parse_mode="HTML")
            return
        
        current_nickname = await get_nickname(target[0])
        if not current_nickname:
            username_display = escape_username(target[1])
            await msg.reply(f"❌ <b>У пользователя {username_display} нет ника</b>", parse_mode="HTML")
            return
        
        await delete_nickname(target[0])
        
        await log_to_admin_chat({
            'issuer_id': issuer[0],
            'action': 'Удаление чужого ника',
            'target_display': escape_username(target[1]),
            'target_id': target[0]
        })
        
        username_display = escape_username(target[1])
        await msg.reply(f"✅ <b>Вы успешно удалили ник - {username_display}</b>", parse_mode="HTML")
        
    else:
        await msg.reply("📝 <b>Использование:</b>\n/removenick - удалить свой ник\n/removenick @username - удалить чужой ник", parse_mode="HTML")

@router.message(Command("setnick"))
async def setnick_cmd(msg: Message):
    issuer = await ensure_user(msg)
    
    if not check_permission(issuer[3], get_required_role('setnick')):
        await msg.reply("❌ <b>Недостаточно прав</b>", parse_mode="HTML")
        return
    
    parts = msg.text.split()
    if len(parts) < 3:
        await msg.reply("📝 <b>Использование:</b> /setnick @username [ник]", parse_mode="HTML")
        return
    
    uname = parts[1].replace("@", "")
    nickname = " ".join(parts[2:]).strip()
    
    if len(nickname) > 32:
        await msg.reply("❌ <b>Слишком длинный ник (максимум 32 символа)</b>", parse_mode="HTML")
        return
    
    if len(nickname) < 2:
        await msg.reply("❌ <b>Слишком короткий ник (минимум 2 символа)</b>", parse_mode="HTML")
        return
    
    users = await get_cached_users()
    target = next((u for u in users if u[1] == uname), None)
    if not target:
        await msg.reply("❌ <b>Пользователь не найден</b>", parse_mode="HTML")
        return
    
    await set_nickname(target[0], nickname)
    
    await log_to_admin_chat({
        'issuer_id': issuer[0],
        'action': 'Установка ника пользователю',
        'target_display': escape_username(target[1]),
        'target_id': target[0],
        'new_nickname': nickname
    })
    
    target_display = escape_username(target[1])
    await msg.reply(f"✅ <b>Вы успешно установили никнейм пользователю {target_display}</b>\n\n👤 Новый ник: <b>{nickname}</b>", parse_mode="HTML")

@router.message(Command("nicklist"))
async def nicklist_cmd(msg: Message):
    """Список всех ников (уровень 4+)"""
    issuer = await ensure_user(msg)
    
    if not check_permission(issuer[3], 4):  # ИЗМЕНЕНО: теперь уровень 4
        await msg.reply("❌ <b>Недостаточно прав. Требуется уровень 4+</b>", parse_mode="HTML")
        return
    
    nicknames = await get_all_nicknames()
    
    if not nicknames:
        await msg.reply("📭 <b>Еще никто не установил себе ник</b>", parse_mode="HTML")
        return
    
    text = "📋 <b>Список всех ников:</b>\n\n"
    
    for i, (user_id, username, nickname) in enumerate(nicknames, 1):
        username_display = escape_username(username)
        text += f"{i}. <b>{nickname}</b> ({username_display})\n"
    
    await msg.reply(text, parse_mode="HTML")

@router.message(Command("stats"))
async def stats_cmd(msg: Message):
    user = await ensure_user(msg)
    parts = msg.text.split()

    if len(parts) == 1:
        if not check_permission(user[3], get_required_role('stats')):
            await msg.reply("❌ <b>Недостаточно прав</b>", parse_mode="HTML")
            return
        await msg.reply(await format_user(user, include_at=True), parse_mode="HTML")
        
    else:
        if not check_permission(user[3], get_required_role('stats_with_user')):
            await msg.reply("❌ <b>Недостаточно прав</b>", parse_mode="HTML")
            return

        uname = parts[1].replace("@", "")
        users = await get_cached_users()
        target = next((u for u in users if u[1] == uname), None)
        if not target:
            await msg.reply("❌ <b>Пользователь не найден</b>", parse_mode="HTML")
            return

        await msg.reply(await format_user(target, include_at=True), parse_mode="HTML")

@router.message(Command("history"))
async def history(msg: Message):
    issuer = await ensure_user(msg)
    
    if not check_permission(issuer[3], get_required_role('history')):
        await msg.reply("❌ <b>Недостаточно прав</b>", parse_mode="HTML")
        return

    args = parse_args(msg.text, 1)
    if not args:
        await msg.reply("📝 <b>Использование:</b> /history @username", parse_mode="HTML")
        return

    uname = args[0].replace("@", "")
    users = await get_cached_users()
    target = next((u for u in users if u[1] == uname), None)
    if not target:
        await msg.reply("❌ <b>Пользователь не найден</b>", parse_mode="HTML")
        return

    rows = await get_history(target[0])
    if not rows:
        await msg.reply("📭 <b>Нет истории изменений</b>", parse_mode="HTML")
        return

    text = f"📜 <b>История изменений @{uname}:</b>\n\n"
    
    for i, r in enumerate(rows[:15], 1):
        action_text = ""
        if r[3] == "add":
            action_text = f"🟢 Добавлено"
        elif r[3] == "remove":
            action_text = f"🔴 Убрано"
        elif r[3] == "set":
            action_text = f"🟡 Установлено"
        else:
            action_text = r[3]
        
        amount = r[2]
        
        issuer_display = "Неизвестно"
        if r[1]:
            issuer_user = next((u for u in users if u[1] == r[1]), None)
            if issuer_user:
                issuer_display = await get_user_display_name(issuer_user[0], issuer_user[1])
            else:
                issuer_display = escape_username(r[1])
        
        date_str = format_date(r[4]) if len(r) > 4 else "Дата неизвестна"
        
        text += f"{i}. {action_text} {amount} звезд пользователем {issuer_display}\n"
        text += f"   📅 Дата: {date_str}\n\n"

    if len(rows) > 15:
        text += f"\n📄 ... и еще {len(rows) - 15} записей"

    await msg.reply(text, parse_mode="HTML")

@router.message(Command("historyall"))
async def historyall_cmd(msg: Message):
    issuer = await ensure_user(msg)
    
    if not check_permission(issuer[3], get_required_role('historyall')):
        await msg.reply("❌ <b>Недостаточно прав</b>", parse_mode="HTML")
        return
    
    try:
        async with aiosqlite.connect("database.db") as db:
            async with db.execute("""
                SELECT h.issuer_id, issuer_u.username as issuer_name, 
                       h.target_id, target_u.username as target_name,
                       h.amount, h.action, h.timestamp
                FROM history h
                LEFT JOIN users issuer_u ON h.issuer_id = issuer_u.id
                LEFT JOIN users target_u ON h.target_id = target_u.id
                ORDER BY h.timestamp DESC
                LIMIT 40
            """) as cursor:
                rows = await cursor.fetchall()
        
        if not rows:
            await msg.reply("📭 <b>Нет истории изменений</b>", parse_mode="HTML")
            return
        
        text = "📜 <b>История всех изменений:</b>\n\n"
        
        for i, r in enumerate(rows, 1):
            action_text = ""
            if r[5] == "add":
                action_text = f"🟢 Добавлено"
            elif r[5] == "remove":
                action_text = f"🔴 Убрано"
            elif r[5] == "set":
                action_text = f"🟡 Установлено"
            else:
                action_text = r[5]
            
            amount = r[4]
            
            issuer_name = r[1] if r[1] else f"id{r[0]}"
            target_name = r[3] if r[3] else f"id{r[2]}"
            
            issuer_display = await get_user_display_name(r[0], issuer_name)
            target_display = await get_user_display_name(r[2], target_name)
            
            date_str = format_date(r[6]) if r[6] else "Дата неизвестна"
            
            text += f"{i}. {action_text} {amount} звезд пользователю {target_display}\n"
            text += f"   👤 От: {issuer_display} | 📅 {date_str}\n\n"
        
        text += f"<i>Показано последних {len(rows)} действий</i>"
        
        await msg.reply(text, parse_mode="HTML")
        
    except Exception as e:
        logging.error(f"Ошибка получения полной истории: {e}")
        await msg.reply("❌ <b>Ошибка при получении истории</b>", parse_mode="HTML")

@router.message(Command("top"))
async def top_cmd(msg: Message):
    user = await ensure_user(msg)
    
    if not check_permission(user[3], get_required_role('top')):
        await msg.reply("❌ <b>Недостаточно прав</b>", parse_mode="HTML")
        return
    
    parts = msg.text.split()
    
    if len(parts) == 1:
        await send_overall_top(msg)
    elif len(parts) >= 2:
        period_type = " ".join(parts[1:]).lower()
        await send_period_top(msg, period_type)
    else:
        await msg.reply("📝 <b>Использование:</b>\n"
                       "/top - общий топ\n"
                       "/top день - топ за день\n"
                       "/top неделя - топ за неделю\n"
                       "/top месяц - топ за месяц", parse_mode="HTML")

async def send_overall_top(msg: Message):
    users = await get_top_overall(limit=10)
    
    if not users:
        await msg.reply("😔 <b>Пользователей еще нет</b>", parse_mode="HTML")
        return
    
    text = "🏆 <b>ОБЩИЙ ТОП ПО ЗВЕЗДАМ</b>\n\n"
    
    for i, user in enumerate(users, 1):
        medal = get_medal_icon(i)
        username_display = escape_username(user[1])
        
        nickname = None
        try:
            nickname = await get_nickname(user[0])
        except:
            pass
        
        if nickname:
            text += f"{medal} <b>{nickname}</b> ({username_display}) - {user[2]} звезд\n"
        else:
            text += f"{medal} <b>{username_display}</b> - {user[2]} звезд\n"
    
    text += "\n📊 <b>Используйте:</b>\n"
    text += "/top - общий топ\n"
    text += "/top день - топ за день\n"
    text += "/top неделя - топ за неделю\n"
    text += "/top месяц - топ за месяц"
    
    await msg.reply(text, parse_mode="HTML")

async def send_period_top(msg: Message, period_type: str):
    period_map = {
        "день": 1, "1 день": 1, "за день": 1, "дня": 1, "сутки": 1,
        "неделя": 7, "1 неделя": 7, "за неделю": 7, "недели": 7, "недель": 7,
        "месяц": 30, "1 месяц": 30, "за месяц": 30, "месяца": 30
    }
    
    period_days = period_map.get(period_type)
    
    if not period_days:
        await msg.reply("❌ <b>Неверный период. Используйте:</b> день, неделя или месяц", parse_mode="HTML")
        return
    
    top_users = await get_top_by_period(period_days, limit=10)
    
    if not top_users:
        period_name = get_period_name(period_days)
        await msg.reply(f"😔 <b>За {period_name} нет данных о приросте</b>", parse_mode="HTML")
        return
    
    period_name = get_period_name(period_days)
    text = f"📈 <b>ТОП ЗА {period_name.upper()}</b>\n\n"
    
    for i, user in enumerate(top_users, 1):
        medal = get_medal_icon(i)
        growth = user[4]
        current = user[2]
        username_display = escape_username(user[1])
        
        nickname = None
        try:
            nickname = await get_nickname(user[0])
        except:
            pass
        
        trend = "📈" if growth > 0 else "📉"
        
        if nickname:
            text += f"{medal} <b>{nickname}</b> ({username_display})\n"
        else:
            text += f"{medal} <b>{username_display}</b>\n"
        
        text += f"   +{growth} звезд {trend} (всего: {current})\n\n"
    
    await msg.reply(text, parse_mode="HTML")

def get_period_name(days: int) -> str:
    if days == 1: return "день"
    elif days == 7: return "неделю"
    elif days == 30: return "месяц"
    else: return f"{days} дней"

@router.message(Command("topclear"))
async def topclear_cmd(msg: Message):
    issuer = await ensure_user(msg)
    
    if not check_permission(issuer[3], get_required_role('topclear')):
        await msg.reply("❌ <b>Недостаточно прав</b>", parse_mode="HTML")
        return
    
    try:
        await log_to_admin_chat({
            'issuer_id': issuer[0],
            'action': 'Очищен топ (общий)'
        })
        
        cleared_count = await clear_top_data()
        
        await msg.reply(f"✅ <b>Данные для топа очищены.</b>\n"
                       f"Обработано пользователей: {cleared_count}\n"
                       "Теперь весь прирост будет отсчитываться от текущих значений.", 
                       parse_mode="HTML")
        
    except Exception as e:
        logging.error(f"Ошибка очистки топа: {e}")
        await msg.reply("❌ <b>Ошибка при очистке данных топа</b>", parse_mode="HTML")

async def handle_star_command(msg: Message, action: str):
    issuer = await ensure_user(msg)
    
    if action in ["add", "remove"]:
        if not check_permission(issuer[3], get_required_role('addstar')):
            await msg.reply("❌ <b>Недостаточно прав</b>", parse_mode="HTML")
            return
    elif action == "set":
        if not check_permission(issuer[3], get_required_role('setstars')):
            await msg.reply("❌ <b>Недостаточно прав</b>", parse_mode="HTML")
            return

    args = parse_args(msg.text, 2)
    if not args:
        await msg.reply(f"📝 <b>Использование:</b> /{action}star N @username", parse_mode="HTML")
        return

    try:
        n = int(args[0])
        if n < 0:
            await msg.reply("❌ <b>Количество звезд не может быть отрицательным</b>", parse_mode="HTML")
            return
    except ValueError:
        await msg.reply("❌ <b>Неверное число</b>", parse_mode="HTML")
        return

    uname = args[1].replace("@", "")
    users = await get_cached_users()
    target = next((u for u in users if u[1] == uname), None)
    if not target:
        await msg.reply("❌ <b>Пользователь не найден</b>", parse_mode="HTML")
        return

    old_stars = target[2]
    old_role = target[3]
    
    if action == "add":
        new_stars = target[2] + n
        await update_stars(target[0], new_stars)
        
        if target[3] != 6:
            new_role = role_by_stars(new_stars)
            if new_role != old_role:
                await update_role(target[0], new_role)
                await send_role_upgrade_notification(target[0], target[1], old_role, new_role)
        
        await add_history(issuer[0], target[0], n, "add")
        await create_star_snapshot(target[0], new_stars)
        
        await get_cached_users(force_refresh=True)
        
        await log_to_admin_chat({
            'issuer_id': issuer[0],
            'action': f'Добавление звезд: +{n}',
            'target_display': escape_username(target[1]),
            'target_id': target[0],
            'old_stars': old_stars,
            'new_stars': new_stars
        })
        
        display_name = await get_user_display_name(target[0], target[1])
        await msg.reply(f"✅ <b>Добавлено {n} звезд пользователю {display_name}</b>\n\n⭐️ Всего звезд: {new_stars}", parse_mode="HTML")
        
    elif action == "remove":
        new_stars = max(0, target[2] - n)
        await update_stars(target[0], new_stars)
        
        if target[3] != 6:
            new_role = role_by_stars(new_stars)
            if new_role != old_role:
                await update_role(target[0], new_role)
        
        await add_history(issuer[0], target[0], -n, "remove")
        await create_star_snapshot(target[0], new_stars)
        
        await get_cached_users(force_refresh=True)
        
        await log_to_admin_chat({
            'issuer_id': issuer[0],
            'action': f'Удаление звезд: -{n}',
            'target_display': escape_username(target[1]),
            'target_id': target[0],
            'old_stars': old_stars,
            'new_stars': new_stars
        })
        
        display_name = await get_user_display_name(target[0], target[1])
        await msg.reply(f"✅ <b>Убрано {n} звезд у пользователя {display_name}</b>\n\n⭐️ Всего звезд: {new_stars}", parse_mode="HTML")
        
    elif action == "set":
        await update_stars(target[0], n)
        
        if target[3] != 6:
            new_role = role_by_stars(n)
            if new_role != old_role:
                await update_role(target[0], new_role)
                if new_role > old_role:
                    await send_role_upgrade_notification(target[0], target[1], old_role, new_role)
        
        await add_history(issuer[0], target[0], n, "set")
        await create_star_snapshot(target[0], n)
        
        await get_cached_users(force_refresh=True)
        
        await log_to_admin_chat({
            'issuer_id': issuer[0],
            'action': f'Установка звезд: ={n}',
            'target_display': escape_username(target[1]),
            'target_id': target[0],
            'old_stars': old_stars,
            'new_stars': n
        })
        
        display_name = await get_user_display_name(target[0], target[1])
        await msg.reply(f"✅ <b>Установлено {n} звезд пользователю {display_name}</b>\n\n⭐️ Всего звезд: {n}", parse_mode="HTML")

@router.message(Command("addstar"))
async def addstar(msg: Message):
    await handle_star_command(msg, "add")

@router.message(Command("removestar"))
async def removestar(msg: Message):
    await handle_star_command(msg, "remove")

@router.message(Command("setstars"))
async def setstars(msg: Message):
    await handle_star_command(msg, "set")

@router.message(Command("makezam"))
async def makezam_cmd(msg: Message):
    issuer = await ensure_user(msg)
    
    if not check_permission(issuer[3], get_required_role('makezam')):
        await msg.reply("❌ <b>Недостаточно прав</b>", parse_mode="HTML")
        return

    parts = msg.text.split()
    if len(parts) != 3:
        await msg.reply("📝 <b>Использование:</b> /makezam @username уровень", parse_mode="HTML")
        return

    uname = parts[1].replace("@", "")
    try:
        level = int(parts[2])
        if level < 1 or level > 6:
            await msg.reply("❌ <b>Уровень должен быть от 1 до 6</b>", parse_mode="HTML")
            return
        
        if issuer[3] == 5 and level == 6:
            await msg.reply("❌ <b>Только основатель может назначать основателя</b>", parse_mode="HTML")
            return
            
    except ValueError:
        await msg.reply("❌ <b>Неверный номер уровня</b>", parse_mode="HTML")
        return

    users = await get_cached_users()
    target = next((u for u in users if u[1] == uname), None)
    if not target:
        await msg.reply("❌ <b>Пользователь не найден</b>", parse_mode="HTML")
        return

    old_role = target[3]
    await update_role(target[0], level)
    
    await get_cached_users(force_refresh=True)
    
    await log_to_admin_chat({
        'issuer_id': issuer[0],
        'action': 'Назначение зама',
        'target_display': escape_username(target[1]),
        'target_id': target[0],
        'given_level': level,
        'old_level': old_role
    })
    
    if level > old_role and level != 6:
        await send_role_upgrade_notification(target[0], target[1], old_role, level)
    
    role_name = ROLES.get(level, f"Уровень {level}")
    display_name = await get_user_display_name(target[0], target[1])
    await msg.reply(f"✅ <b>Пользователю {display_name} выдан ранг - {role_name}</b>", parse_mode="HTML")

@router.message(Command("removezam"))
async def removezam(msg: Message):
    issuer = await ensure_user(msg)
    
    if not check_permission(issuer[3], get_required_role('removezam')):
        await msg.reply("❌ <b>Недостаточно прав</b>", parse_mode="HTML")
        return

    parts = msg.text.split()
    if len(parts) != 2:
        await msg.reply("📝 <b>Использование:</b> /removezam @username", parse_mode="HTML")
        return

    uname = parts[1].replace("@", "")
    users = await get_cached_users()
    target = next((u for u in users if u[1] == uname), None)
    if not target:
        await msg.reply("❌ <b>Пользователь не найден</b>", parse_mode="HTML")
        return

    old_role = target[3]
    await update_role(target[0], 0)
    
    await get_cached_users(force_refresh=True)
    
    await log_to_admin_chat({
        'issuer_id': issuer[0],
        'action': 'Снятие заместителя',
        'target_display': escape_username(target[1]),
        'target_id': target[0],
        'old_level': old_role
    })
    
    display_name = await get_user_display_name(target[0], target[1])
    await msg.reply(f"✅ <b>Снята роль с пользователя {display_name}</b>", parse_mode="HTML")

@router.message(Command("users"))
async def users(msg: Message):
    issuer = await ensure_user(msg)
    
    if not check_permission(issuer[3], get_required_role('users')):
        await msg.reply("❌ <b>Недостаточно прав</b>", parse_mode="HTML")
        return

    users_list = await get_cached_users()
    text = "👥 <b>Все пользователи:</b>\n\n"
    
    for i, u in enumerate(users_list, 1):
        role_name = ROLES.get(u[3], "Неизвестно")
        username_display = escape_username(u[1])
        
        nickname = None
        try:
            nickname = await get_nickname(u[0])
        except:
            pass
        
        if nickname:
            text += f"{i}. <b>{nickname}</b> ({username_display}) | ⭐️ {u[2]} звезд | {role_name}\n"
        else:
            text += f"{i}. <b>{username_display}</b> | ⭐️ {u[2]} звезд | {role_name}\n"
        
        text += f"   🆔 ID: {u[0]}\n\n"
    
    await msg.reply(text, parse_mode="HTML")

@router.message(Command("removeuser"))
async def removeuser(msg: Message):
    issuer = await ensure_user(msg)
    
    if not check_permission(issuer[3], get_required_role('removeuser')):
        await msg.reply("❌ <b>Недостаточно прав</b>", parse_mode="HTML")
        return

    parts = msg.text.split()
    if len(parts) != 2:
        await msg.reply("📝 <b>Использование:</b> /removeuser @username", parse_mode="HTML")
        return

    uname = parts[1].replace("@", "")
    
    users = await get_cached_users()
    target = next((u for u in users if u[1] == uname), None)
    if not target:
        await msg.reply("❌ <b>Пользователь не найден</b>", parse_mode="HTML")
        return
    
    await log_to_admin_chat({
        'issuer_id': issuer[0],
        'action': 'Удаление пользователя из БД',
        'target_display': escape_username(target[1]),
        'target_id': target[0]
    })
    
    await delete_user_by_username(uname)
    await get_cached_users(force_refresh=True)
    username_display = escape_username(uname)
    await msg.reply(f"✅ <b>Пользователь {username_display} удален из БД.</b>", parse_mode="HTML")

@router.message(Command("adduser"))
async def adduser_cmd(msg: Message):
    issuer = await ensure_user(msg)
    
    if issuer[3] != 6:
        await msg.reply("❌ <b>Только основатель может добавлять пользователей</b>", parse_mode="HTML")
        return
    
    parts = msg.text.split()
    if len(parts) < 3:
        await msg.reply("📝 <b>Использование:</b> /adduser @username ID\n"
                       "ID - числовой идентификатор пользователя в Telegram", parse_mode="HTML")
        return
    
    try:
        username = parts[1].replace("@", "")
        user_id = int(parts[2])
        
        users = await get_cached_users()
        
        if any(str(u[0]) == str(user_id) for u in users):
            await msg.reply("❌ <b>Пользователь с таким ID уже существует в базе</b>", parse_mode="HTML")
            return
        
        if any(u[1] == username for u in users):
            await msg.reply("❌ <b>Пользователь с таким юзернеймом уже существует в базе</b>", parse_mode="HTML")
            return
        
        await get_user(user_id, username)
        await get_cached_users(force_refresh=True)
        
        await log_to_admin_chat({
            'issuer_id': issuer[0],
            'action': 'Ручное добавление пользователя в БД',
            'target_display': f"@{username}",
            'target_id': user_id
        })
        
        await msg.reply(f"✅ <b>Пользователь добавлен:</b>\n"
                       f"👤 @{username}\n"
                       f"🆔 ID: {user_id}", parse_mode="HTML")
        
    except ValueError:
        await msg.reply("❌ <b>ID должен быть числом</b>", parse_mode="HTML")

# ========== ОБРАБОТКА ВСЕХ СООБЩЕНИЙ ==========

@router.message()
async def catch_all(msg: Message):
    """Создаем пользователя при любом сообщении"""
    await ensure_user(msg)

async def create_initial_snapshots():
    users = await get_all_users()
    for user in users:
        await create_star_snapshot(user[0], user[2])
    logging.info(f"Created initial snapshots for {len(users)} users")

async def initialize_report_settings():
    level_salaries = {
        1: 300000,
        2: 400000,
        3: 500000,
        4: 600000,
        5: 700000
    }
    
    for level, salary in level_salaries.items():
        await set_zam_level_salary(level, salary)
    
    logging.info("Initialized report settings")

async def main():
    # Инициализируем БД
    await init_db()
    
    # Инициализируем таблицы для задач
    await init_tasks_db()
    
    # Регистрируем команды бота
    await set_bot_commands()
    
    # Создаем начальные снимки
    await create_initial_snapshots()
    
    # Инициализируем настройки отчетов
    await initialize_report_settings()
    
    # Запускаем фоновую задачу для проверки просроченных задач
    asyncio.create_task(check_overdue_notifications())
    
    # Запускаем бота
    await bot.delete_webhook(drop_pending_updates=True)
    await dp.start_polling(bot)

if __name__ == "__main__":
    asyncio.run(main())