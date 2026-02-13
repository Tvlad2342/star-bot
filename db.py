import aiosqlite
from datetime import datetime, timedelta

DATABASE = "database.db"

async def init_db():
    async with aiosqlite.connect(DATABASE) as db:
        # Существующие таблицы
        await db.execute("""
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY,
                username TEXT NOT NULL,
                stars INTEGER DEFAULT 0,
                role INTEGER DEFAULT 0
            )
        """)
        await db.execute("""
            CREATE TABLE IF NOT EXISTS history (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                issuer_id INTEGER,
                target_id INTEGER,
                amount INTEGER,
                action TEXT,
                timestamp DATETIME DEFAULT CURRENT_TIMESTAMP
            )
        """)
        
        # Таблица для снимков звезд (для топа по периодам)
        await db.execute("""
            CREATE TABLE IF NOT EXISTS star_snapshots (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER,
                stars INTEGER,
                snapshot_date DATETIME DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (user_id) REFERENCES users (id)
            )
        """)
        
        # Таблица для ников
        await db.execute("""
            CREATE TABLE IF NOT EXISTS nicknames (
                user_id INTEGER PRIMARY KEY,
                nickname TEXT NOT NULL,
                FOREIGN KEY (user_id) REFERENCES users (id)
            )
        """)
        
        # ========== НОВЫЕ ТАБЛИЦЫ ДЛЯ ОТЧЕТОВ ==========
        
        # Таблица для настроек системы отчетов
        await db.execute('''
            CREATE TABLE IF NOT EXISTS report_settings (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                norm INTEGER DEFAULT 5,
                bonus_percentage INTEGER DEFAULT 50,
                stars_per_extra INTEGER DEFAULT 1,
                last_updated TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        ''')
        
        # Таблица для уровней замов с зарплатами за норму
        await db.execute('''
            CREATE TABLE IF NOT EXISTS zam_levels (
                level INTEGER PRIMARY KEY,
                salary INTEGER,
                last_updated TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        ''')
        
        # Таблица для отчетов
        await db.execute('''
            CREATE TABLE IF NOT EXISTS reports (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                report_date DATE NOT NULL,
                zam_id INTEGER NOT NULL,
                invites_count INTEGER NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (zam_id) REFERENCES users (id)
            )
        ''')
        
        await db.commit()

async def get_user(user_id: int, username: str):
    async with aiosqlite.connect(DATABASE) as db:
        async with db.execute("SELECT * FROM users WHERE id = ?", (user_id,)) as cursor:
            user = await cursor.fetchone()
        
        if not user:
            await db.execute(
                "INSERT INTO users (id, username, stars, role) VALUES (?, ?, 0, 0)",
                (user_id, username)
            )
            await db.commit()
            return (user_id, username, 0, 0)
        
        return user

async def get_user_by_id(user_id: int):
    """Получает пользователя по ID"""
    async with aiosqlite.connect(DATABASE) as db:
        async with db.execute("SELECT * FROM users WHERE id = ?", (user_id,)) as cursor:
            user = await cursor.fetchone()
        
        if user:
            return user
        return None

async def get_all_users():
    async with aiosqlite.connect(DATABASE) as db:
        async with db.execute("SELECT * FROM users") as cursor:
            return await cursor.fetchall()

async def update_stars(user_id: int, stars: int):
    async with aiosqlite.connect(DATABASE) as db:
        await db.execute(
            "UPDATE users SET stars = ? WHERE id = ?",
            (stars, user_id)
        )
        await db.commit()

async def update_role(user_id: int, role: int):
    async with aiosqlite.connect(DATABASE) as db:
        await db.execute(
            "UPDATE users SET role = ? WHERE id = ?",
            (role, user_id)
        )
        await db.commit()

async def add_history(issuer_id: int, target_id: int, amount: int, action: str):
    async with aiosqlite.connect(DATABASE) as db:
        await db.execute(
            "INSERT INTO history (issuer_id, target_id, amount, action) VALUES (?, ?, ?, ?)",
            (issuer_id, target_id, amount, action)
        )
        await db.commit()

async def get_history(user_id: int):
    async with aiosqlite.connect(DATABASE) as db:
        async with db.execute("""
            SELECT h.issuer_id, u.username, h.amount, h.action, h.timestamp
            FROM history h
            LEFT JOIN users u ON h.issuer_id = u.id
            WHERE h.target_id = ?
            ORDER BY h.timestamp DESC
        """, (user_id,)) as cursor:
            return await cursor.fetchall()

async def delete_user_by_username(username: str):
    async with aiosqlite.connect(DATABASE) as db:
        await db.execute("DELETE FROM users WHERE username = ?", (username,))
        await db.commit()

# ========== ФУНКЦИИ ДЛЯ ТОПА ==========

async def create_star_snapshot(user_id: int, stars: int):
    """Создает снимок текущего количества звезд пользователя"""
    async with aiosqlite.connect(DATABASE) as db:
        await db.execute(
            "INSERT INTO star_snapshots (user_id, stars) VALUES (?, ?)",
            (user_id, stars)
        )
        await db.commit()

async def get_top_by_period(period_days: int = 30, limit: int = 10):
    """
    Возвращает топ пользователей по приросту звезд за указанный период
    period_days: количество дней (1 = день, 7 = неделя, 30 = месяц)
    """
    async with aiosqlite.connect(DATABASE) as db:
        # Получаем текущие звезды пользователей
        current_query = """
            SELECT u.id, u.username, u.stars as current_stars
            FROM users u
            ORDER BY u.stars DESC
        """
        
        # Получаем старые снимки (самые старые за период)
        old_query = f"""
            SELECT ss.user_id, ss.stars as old_stars
            FROM star_snapshots ss
            WHERE ss.snapshot_date >= datetime('now', '-{period_days} days')
            GROUP BY ss.user_id
            HAVING MIN(ss.snapshot_date)
        """
        
        # Объединяем для расчета прироста
        main_query = f"""
            WITH current_data AS ({current_query}),
            old_data AS ({old_query})
            
            SELECT 
                cd.id,
                cd.username,
                cd.current_stars,
                COALESCE(od.old_stars, 0) as old_stars,
                (cd.current_stars - COALESCE(od.old_stars, 0)) as growth
            FROM current_data cd
            LEFT JOIN old_data od ON cd.id = od.user_id
            WHERE (cd.current_stars - COALESCE(od.old_stars, 0)) > 0
            ORDER BY growth DESC
            LIMIT {limit}
        """
        
        async with db.execute(main_query) as cursor:
            return await cursor.fetchall()

async def get_top_overall(limit: int = 10):
    """Топ пользователей по общему количеству звезд"""
    async with aiosqlite.connect(DATABASE) as db:
        async with db.execute("""
            SELECT id, username, stars, role
            FROM users
            ORDER BY stars DESC
            LIMIT ?
        """, (limit,)) as cursor:
            return await cursor.fetchall()

async def get_user_growth(user_id: int, period_days: int):
    """Получает рост звезд пользователя за период"""
    async with aiosqlite.connect(DATABASE) as db:
        # Текущие звезды
        async with db.execute("SELECT stars FROM users WHERE id = ?", (user_id,)) as cursor:
            current = await cursor.fetchone()
            if not current:
                return 0
            current_stars = current[0]
        
        # Старые звезды (самый старый снимок за период)
        async with db.execute(f"""
            SELECT stars FROM star_snapshots 
            WHERE user_id = ? AND snapshot_date >= datetime('now', '-{period_days} days')
            ORDER BY snapshot_date ASC
            LIMIT 1
        """, (user_id,)) as cursor:
            old = await cursor.fetchone()
            old_stars = old[0] if old else 0
        
        return current_stars - old_stars

async def auto_create_snapshots():
    """Автоматически создает снимки звезд для всех пользователей (для ежедневного использования)"""
    async with aiosqlite.connect(DATABASE) as db:
        # Получаем всех пользователей
        async with db.execute("SELECT id, stars FROM users") as cursor:
            users = await cursor.fetchall()
        
        # Создаем снимки
        for user_id, stars in users:
            await db.execute(
                "INSERT INTO star_snapshots (user_id, stars) VALUES (?, ?)",
                (user_id, stars)
            )
        
        await db.commit()
        return len(users)

async def clear_top_data():
    """Очищает данные для топа (удаляет все снимки)"""
    async with aiosqlite.connect(DATABASE) as db:
        # Очищаем таблицу star_snapshots
        await db.execute("DELETE FROM star_snapshots")
        await db.commit()
        
        # Получаем всех пользователей для создания новых снимки
        async with db.execute("SELECT id, stars FROM users") as cursor:
            users = await cursor.fetchall()
        
        # Создаем новые снимки
        for user_id, stars in users:
            await db.execute(
                "INSERT INTO star_snapshots (user_id, stars) VALUES (?, ?)",
                (user_id, stars)
            )
        
        await db.commit()
        return len(users)

# ========== ФУНКЦИИ ДЛЯ НИКОВ ==========

async def set_nickname(user_id: int, nickname: str):
    """Устанавливает или обновляет ник пользователя"""
    async with aiosqlite.connect(DATABASE) as db:
        # Проверяем, есть ли уже ник
        async with db.execute("SELECT * FROM nicknames WHERE user_id = ?", (user_id,)) as cursor:
            existing = await cursor.fetchone()
        
        if existing:
            # Обновляем существующий
            await db.execute(
                "UPDATE nicknames SET nickname = ? WHERE user_id = ?",
                (nickname, user_id)
            )
        else:
            # Создаем новый
            await db.execute(
                "INSERT INTO nicknames (user_id, nickname) VALUES (?, ?)",
                (user_id, nickname)
            )
        
        await db.commit()

async def get_nickname(user_id: int):
    """Получает ник пользователя"""
    async with aiosqlite.connect(DATABASE) as db:
        async with db.execute("SELECT nickname FROM nicknames WHERE user_id = ?", (user_id,)) as cursor:
            result = await cursor.fetchone()
        
        return result[0] if result else None

async def get_all_nicknames():
    """Получает все ники"""
    async with aiosqlite.connect(DATABASE) as db:
        async with db.execute("""
            SELECT u.id, u.username, n.nickname 
            FROM users u
            LEFT JOIN nicknames n ON u.id = n.user_id
            WHERE n.nickname IS NOT NULL
            ORDER BY n.nickname
        """) as cursor:
            return await cursor.fetchall()

async def delete_nickname(user_id: int):
    """Удаляет ник пользователя"""
    async with aiosqlite.connect(DATABASE) as db:
        await db.execute("DELETE FROM nicknames WHERE user_id = ?", (user_id,))
        await db.commit()

async def get_user_with_nickname(username: str):
    """Получает пользователя с его ником"""
    async with aiosqlite.connect(DATABASE) as db:
        async with db.execute("""
            SELECT u.*, n.nickname 
            FROM users u
            LEFT JOIN nicknames n ON u.id = n.user_id
            WHERE u.username = ?
        """, (username,)) as cursor:
            return await cursor.fetchone()
        
async def get_all_history(limit: int = 40):
    """Получает всю историю изменений"""
    async with aiosqlite.connect(DATABASE) as db:
        async with db.execute("""
            SELECT h.issuer_id, issuer_u.username as issuer_name, 
                   h.target_id, target_u.username as target_name,
                   h.amount, h.action, h.timestamp
            FROM history h
            LEFT JOIN users issuer_u ON h.issuer_id = issuer_u.id
            LEFT JOIN users target_u ON h.target_id = target_u.id
            ORDER BY h.timestamp DESC
            LIMIT ?
        """, (limit,)) as cursor:
            return await cursor.fetchall()

# ========== ФУНКЦИИ ДЛЯ ОТЧЕТОВ ==========

async def get_report_settings():
    """Получает текущие настройки отчетов"""
    async with aiosqlite.connect(DATABASE) as db:
        async with db.execute("SELECT * FROM report_settings ORDER BY id DESC LIMIT 1") as cursor:
            row = await cursor.fetchone()
            if row:
                return row
            # Если нет настроек, создаем дефолтные
            await db.execute("""
                INSERT INTO report_settings (norm, bonus_percentage, stars_per_extra)
                VALUES (?, ?, ?)
            """, (5, 50, 1))
            await db.commit()
            return (1, 5, 50, 1, None)

async def update_report_norm(norm: int):
    """Обновляет норму отчетов"""
    async with aiosqlite.connect(DATABASE) as db:
        await db.execute("""
            INSERT INTO report_settings (norm, bonus_percentage, stars_per_extra)
            SELECT ?, bonus_percentage, stars_per_extra 
            FROM report_settings 
            ORDER BY id DESC 
            LIMIT 1
        """, (norm,))
        await db.commit()

async def update_report_bonus(bonus_percentage: int):
    """Обновляет процент надбавки"""
    async with aiosqlite.connect(DATABASE) as db:
        await db.execute("""
            INSERT INTO report_settings (norm, bonus_percentage, stars_per_extra)
            SELECT norm, ?, stars_per_extra 
            FROM report_settings 
            ORDER BY id DESC 
            LIMIT 1
        """, (bonus_percentage,))
        await db.commit()

async def update_report_stars(stars_per_extra: int):
    """Обновляет звезды за сверхнорму"""
    async with aiosqlite.connect(DATABASE) as db:
        await db.execute("""
            INSERT INTO report_settings (norm, bonus_percentage, stars_per_extra)
            SELECT norm, bonus_percentage, ?
            FROM report_settings 
            ORDER BY id DESC 
            LIMIT 1
        """, (stars_per_extra,))
        await db.commit()

async def set_zam_level_salary(level: int, salary: int):
    """Устанавливает зарплату за норму для уровня зама"""
    async with aiosqlite.connect(DATABASE) as db:
        await db.execute("""
            INSERT OR REPLACE INTO zam_levels (level, salary) 
            VALUES (?, ?)
        """, (level, salary))
        await db.commit()

async def get_zam_level_salary(level: int):
    """Получает зарплату за норму для уровня зама"""
    async with aiosqlite.connect(DATABASE) as db:
        async with db.execute("SELECT salary FROM zam_levels WHERE level = ?", (level,)) as cursor:
            result = await cursor.fetchone()
            return result[0] if result else None

async def get_all_zam_salaries():
    """Получает все зарплаты по уровням"""
    async with aiosqlite.connect(DATABASE) as db:
        async with db.execute("SELECT level, salary FROM zam_levels ORDER BY level") as cursor:
            return await cursor.fetchall()

async def add_report(report_date: str, zam_id: int, invites_count: int):
    """Добавляет отчет за день"""
    async with aiosqlite.connect(DATABASE) as db:
        # Проверяем, есть ли уже отчет за этот день для этого зама
        async with db.execute("""
            SELECT id FROM reports 
            WHERE report_date = ? AND zam_id = ?
        """, (report_date, zam_id)) as cursor:
            exists = await cursor.fetchone()
        
        if exists:
            # Обновляем существующий отчет
            await db.execute("""
                UPDATE reports SET invites_count = ? 
                WHERE report_date = ? AND zam_id = ?
            """, (invites_count, report_date, zam_id))
        else:
            # Добавляем новый отчет
            await db.execute("""
                INSERT INTO reports (report_date, zam_id, invites_count) 
                VALUES (?, ?, ?)
            """, (report_date, zam_id, invites_count))
        
        await db.commit()

async def get_report_by_date(report_date: str):
    """Получает все отчеты за указанную дату"""
    async with aiosqlite.connect(DATABASE) as db:
        async with db.execute("""
            SELECT r.*, u.username, n.nickname, u.role, u.stars 
            FROM reports r
            LEFT JOIN users u ON r.zam_id = u.id
            LEFT JOIN nicknames n ON r.zam_id = n.user_id
            WHERE r.report_date = ?
            ORDER BY u.role DESC, r.invites_count DESC
        """, (report_date,)) as cursor:
            return await cursor.fetchall()

async def get_zam_reports(zam_id: int, limit: int = 7):
    """Получает последние отчеты зама"""
    async with aiosqlite.connect(DATABASE) as db:
        async with db.execute("""
            SELECT * FROM reports 
            WHERE zam_id = ? 
            ORDER BY report_date DESC 
            LIMIT ?
        """, (zam_id, limit)) as cursor:
            return await cursor.fetchall()

async def delete_report_by_date(report_date: str):
    """Удаляет все отчеты за определенную дату"""
    async with aiosqlite.connect(DATABASE) as db:
        await db.execute("DELETE FROM reports WHERE report_date = ?", (report_date,))
        await db.commit()
        return True

async def get_total_for_date(report_date: str):
    """Получает общую статистику за день"""
    async with aiosqlite.connect(DATABASE) as db:
        async with db.execute("""
            SELECT 
                COUNT(*) as zam_count,
                SUM(invites_count) as total_invites
            FROM reports 
            WHERE report_date = ?
        """, (report_date,)) as cursor:
            result = await cursor.fetchone()
            if result:
                return result
            return (0, 0)