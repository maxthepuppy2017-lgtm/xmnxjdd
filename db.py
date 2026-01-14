import os, sqlite3, hashlib, json
from datetime import datetime, timedelta

class database:
    def __init__(self):
        # إنشاء مجلد database إذا لم يكن موجوداً
        os.makedirs("database", exist_ok=True)
        
        with sqlite3.connect("database/data.db") as connection:
            cursor = connection.cursor()    
            
            # إنشاء جدول vip
            cursor.execute("CREATE TABLE IF NOT EXISTS vip (id TEXT)")
            
            # إنشاء جدول الحسابات
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS accounts (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    ses TEXT UNIQUE,
                    number TEXT,
                    owner_id TEXT,
                    added_date TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    last_used TIMESTAMP,
                    status TEXT DEFAULT 'active',
                    usage_count INTEGER DEFAULT 0,
                    speed_factor REAL DEFAULT 1.0
                )
            """)
            
            # إنشاء جدول الأعضاء المجموعين
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS scraped_members (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    username TEXT,
                    user_id INTEGER,
                    group_link TEXT,
                    scraped_by TEXT,
                    scraped_date TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    is_bot INTEGER DEFAULT 0,
                    last_seen TIMESTAMP,
                    is_active INTEGER DEFAULT 1,
                    messages_count INTEGER DEFAULT 0,
                    last_message_date TIMESTAMP,
                    UNIQUE(username, group_link)
                )
            """)
            
            # جدول إحصائيات المجموعات
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS group_stats (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    group_link TEXT,
                    owner_id TEXT,
                    total_messages INTEGER DEFAULT 0,
                    total_members INTEGER DEFAULT 0,
                    last_scraped TIMESTAMP,
                    scraping_depth INTEGER DEFAULT 1000,
                    UNIQUE(group_link, owner_id)
                )
            """)
            
            # جدول سجلات النقل
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS transfer_logs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    owner_id TEXT,
                    from_group TEXT,
                    to_group TEXT,
                    accounts_used TEXT,
                    members_transferred INTEGER,
                    failed_transfers INTEGER,
                    start_time TIMESTAMP,
                    end_time TIMESTAMP,
                    duration_seconds INTEGER,
                    transfer_speed REAL,
                    status TEXT
                )
            """)
            
            # جدول إعدادات المستخدم المتقدمة
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS user_settings (
                    user_id TEXT PRIMARY KEY,
                    delay_seconds REAL DEFAULT 1.5,
                    delay_minutes REAL DEFAULT 0,
                    delay_hours REAL DEFAULT 0,
                    max_members_per_day INTEGER DEFAULT 1000,
                    filter_bots INTEGER DEFAULT 1,
                    scraping_depth INTEGER DEFAULT 1000,
                    transfer_speed REAL DEFAULT 1.0,
                    auto_continue INTEGER DEFAULT 1,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
            """)
            
            # جدول السحوبات النشطة
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS active_scraping (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    owner_id TEXT,
                    group_link TEXT,
                    status TEXT,
                    current_offset INTEGER DEFAULT 0,
                    total_scraped INTEGER DEFAULT 0,
                    start_time TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    last_update TIMESTAMP
                )
            """)
            
            connection.commit()
    
    def AddAcount(self, ses, numbers, owner_id):
        with sqlite3.connect("database/data.db") as connection:
            cursor = connection.cursor()
            # التحقق من عدم وجود الحساب مسبقاً
            cursor.execute("SELECT * FROM accounts WHERE ses = ?", (ses,))
            if not cursor.fetchone():
                cursor.execute("""
                    INSERT INTO accounts (ses, number, owner_id, status) 
                    VALUES (?, ?, ?, ?)
                """, (ses, numbers, owner_id, 'active'))
                connection.commit()
                return True
            return False
    
    def delete_account(self, ses, owner_id):
        """حذف حساب معين مع التحقق من المالك"""
        with sqlite3.connect("database/data.db") as connection:
            cursor = connection.cursor()
            cursor.execute("""
                DELETE FROM accounts 
                WHERE ses = ? AND owner_id = ?
            """, (ses, owner_id))
            deleted = cursor.rowcount > 0
            connection.commit()
            return deleted
    
    def get_user_accounts(self, owner_id):
        """الحصول على حسابات مستخدم معين"""
        accounts = []
        with sqlite3.connect("database/data.db") as connection:
            cursor = connection.cursor()
            cursor.execute("""
                SELECT ses, number, status, usage_count, last_used, speed_factor
                FROM accounts 
                WHERE owner_id = ? AND status = 'active'
                ORDER BY usage_count ASC, last_used ASC
            """, (owner_id,))
            
            for row in cursor.fetchall():
                accounts.append({
                    'ses': row[0],
                    'number': row[1],
                    'status': row[2],
                    'usage_count': row[3],
                    'last_used': row[4],
                    'speed_factor': row[5]
                })
        return accounts
    
    def update_account_usage(self, ses, speed_factor=1.0):
        """تحديث استخدام الحساب"""
        with sqlite3.connect("database/data.db") as connection:
            cursor = connection.cursor()
            cursor.execute("""
                UPDATE accounts 
                SET usage_count = usage_count + 1, 
                    last_used = CURRENT_TIMESTAMP,
                    speed_factor = ?
                WHERE ses = ?
            """, (speed_factor, ses))
            connection.commit()
    
    def add_scraped_member(self, username, user_id, group_link, scraped_by, is_bot=False, 
                          messages_count=0, last_message_date=None):
        """إضافة عضو مجموع مع معلومات مفصلة"""
        with sqlite3.connect("database/data.db") as connection:
            cursor = connection.cursor()
            try:
                cursor.execute("""
                    INSERT OR REPLACE INTO scraped_members 
                    (username, user_id, group_link, scraped_by, is_bot, 
                     last_seen, messages_count, last_message_date) 
                    VALUES (?, ?, ?, ?, ?, CURRENT_TIMESTAMP, ?, ?)
                """, (username, user_id, group_link, scraped_by, 1 if is_bot else 0,
                     messages_count, last_message_date))
                connection.commit()
                return True
            except Exception as e:
                print(f"Error adding scraped member: {e}")
                return False
    
    def update_member_activity(self, username, group_link, scraped_by, messages_count=0):
        """تحديث نشاط العضو"""
        with sqlite3.connect("database/data.db") as connection:
            cursor = connection.cursor()
            cursor.execute("""
                UPDATE scraped_members 
                SET last_seen = CURRENT_TIMESTAMP,
                    messages_count = messages_count + ?,
                    last_message_date = CURRENT_TIMESTAMP
                WHERE username = ? AND group_link = ? AND scraped_by = ?
            """, (messages_count, username, group_link, scraped_by))
            connection.commit()
    
    def get_scraped_members(self, group_link, scraped_by, include_bots=False, limit=0):
        """الحصول على الأعضاء المجموعين لمجموعة معينة"""
        members = []
        with sqlite3.connect("database/data.db") as connection:
            cursor = connection.cursor()
            
            query = """
                SELECT username, user_id, messages_count, last_message_date 
                FROM scraped_members 
                WHERE group_link = ? AND scraped_by = ?
            """
            params = [group_link, scraped_by]
            
            if not include_bots:
                query += " AND is_bot = 0"
            
            query += " ORDER BY messages_count DESC, last_seen DESC"
            
            if limit > 0:
                query += " LIMIT ?"
                params.append(limit)
            
            cursor.execute(query, params)
            
            for row in cursor.fetchall():
                members.append({
                    'username': row[0],
                    'user_id': row[1],
                    'messages_count': row[2],
                    'last_message_date': row[3]
                })
        return members
    
    def get_scraped_members_count(self, group_link, scraped_by):
        """الحصول على عدد الأعضاء المجموعين لمجموعة"""
        with sqlite3.connect("database/data.db") as connection:
            cursor = connection.cursor()
            cursor.execute("""
                SELECT COUNT(*) 
                FROM scraped_members 
                WHERE group_link = ? AND scraped_by = ?
            """, (group_link, scraped_by))
            return cursor.fetchone()[0]
    
    def update_group_stats(self, group_link, owner_id, total_messages, total_members):
        """تحديث إحصائيات المجموعة"""
        with sqlite3.connect("database/data.db") as connection:
            cursor = connection.cursor()
            cursor.execute("""
                INSERT OR REPLACE INTO group_stats 
                (group_link, owner_id, total_messages, total_members, last_scraped) 
                VALUES (?, ?, ?, ?, CURRENT_TIMESTAMP)
            """, (group_link, owner_id, total_messages, total_members))
            connection.commit()
    
    def get_group_stats(self, group_link, owner_id):
        """الحصول على إحصائيات المجموعة"""
        with sqlite3.connect("database/data.db") as connection:
            cursor = connection.cursor()
            cursor.execute("""
                SELECT total_messages, total_members, last_scraped, scraping_depth 
                FROM group_stats 
                WHERE group_link = ? AND owner_id = ?
            """, (group_link, owner_id))
            row = cursor.fetchone()
            if row:
                return {
                    'total_messages': row[0],
                    'total_members': row[1],
                    'last_scraped': row[2],
                    'scraping_depth': row[3]
                }
            return None
    
    def update_scraping_depth(self, group_link, owner_id, depth):
        """تحديث عمق السحب للمجموعة"""
        with sqlite3.connect("database/data.db") as connection:
            cursor = connection.cursor()
            cursor.execute("""
                UPDATE group_stats 
                SET scraping_depth = ? 
                WHERE group_link = ? AND owner_id = ?
            """, (depth, group_link, owner_id))
            connection.commit()
    
    def add_transfer_log(self, owner_id, from_group, to_group, accounts_used, 
                         members_transferred, failed_transfers, status,
                         duration_seconds=0, transfer_speed=0):
        """إضافة سجل نقل متقدم"""
        with sqlite3.connect("database/data.db") as connection:
            cursor = connection.cursor()
            cursor.execute("""
                INSERT INTO transfer_logs 
                (owner_id, from_group, to_group, accounts_used, 
                 members_transferred, failed_transfers, start_time, 
                 end_time, duration_seconds, transfer_speed, status) 
                VALUES (?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP, 
                CURRENT_TIMESTAMP, ?, ?, ?)
            """, (owner_id, from_group, to_group, json.dumps(accounts_used), 
                  members_transferred, failed_transfers, duration_seconds, 
                  transfer_speed, status))
            connection.commit()
    
    def get_user_settings(self, user_id):
        """الحصول على إعدادات المستخدم المتقدمة"""
        with sqlite3.connect("database/data.db") as connection:
            cursor = connection.cursor()
            cursor.execute("""
                SELECT delay_seconds, delay_minutes, delay_hours, 
                       max_members_per_day, filter_bots, scraping_depth,
                       transfer_speed, auto_continue
                FROM user_settings 
                WHERE user_id = ?
            """, (user_id,))
            
            row = cursor.fetchone()
            if row:
                return {
                    "delay_seconds": row[0],
                    "delay_minutes": row[1],
                    "delay_hours": row[2],
                    "max_members_per_day": row[3],
                    "filter_bots": row[4],
                    "scraping_depth": row[5],
                    "transfer_speed": row[6],
                    "auto_continue": row[7]
                }
            else:
                # إعدادات افتراضية متقدمة
                default_settings = {
                    "delay_seconds": 0,
                    "delay_minutes": 1,
                    "delay_hours": 0,
                    "max_members_per_day": 1000,
                    "filter_bots": 1,
                    "scraping_depth": 1000,
                    "transfer_speed": 1.0,
                    "auto_continue": 1
                }
                self.update_user_settings(user_id, default_settings)
                return default_settings
    
    def update_user_settings(self, user_id, settings):
        """تحديث إعدادات المستخدم المتقدمة"""
        with sqlite3.connect("database/data.db") as connection:
            cursor = connection.cursor()
            cursor.execute("""
                INSERT OR REPLACE INTO user_settings 
                (user_id, delay_seconds, delay_minutes, delay_hours, 
                 max_members_per_day, filter_bots, scraping_depth,
                 transfer_speed, auto_continue, updated_at) 
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
            """, (user_id, 
                  settings.get("delay_seconds", 1.5),
                  settings.get("delay_minutes", 0),
                  settings.get("delay_hours", 0),
                  settings.get("max_members_per_day", 1000),
                  settings.get("filter_bots", 1),
                  settings.get("scraping_depth", 1000),
                  settings.get("transfer_speed", 1.0),
                  settings.get("auto_continue", 1)))
            connection.commit()
    
    def get_total_delay_seconds(self, user_id):
        """الحصول على إجمالي التأخير بالثواني"""
        settings = self.get_user_settings(user_id)
        total_seconds = (
            settings["delay_seconds"] +
            (settings["delay_minutes"] * 60) +
            (settings["delay_hours"] * 3600)
        )
        # الحد الأدنى 0.5 ثانية
        return max(total_seconds, 0.5)
    
    def get_user_stats(self, owner_id):
        """الحصول على إحصائيات المستخدم المتقدمة"""
        with sqlite3.connect("database/data.db") as connection:
            cursor = connection.cursor()
            
            # عدد الحسابات
            cursor.execute("SELECT COUNT(*) FROM accounts WHERE owner_id = ?", (owner_id,))
            total_accounts = cursor.fetchone()[0]
            
            # الحسابات النشطة
            cursor.execute("SELECT COUNT(*) FROM accounts WHERE owner_id = ? AND status = 'active'", (owner_id,))
            active_accounts = cursor.fetchone()[0]
            
            # إجمالي النقل
            cursor.execute("""
                SELECT SUM(members_transferred), SUM(duration_seconds), 
                       AVG(transfer_speed), COUNT(*) 
                FROM transfer_logs 
                WHERE owner_id = ?
            """, (owner_id,))
            row = cursor.fetchone()
            total_transferred = row[0] or 0
            total_duration = row[1] or 0
            avg_speed = row[2] or 0
            total_transfers = row[3] or 0
            
            # الأعضاء المجموعين
            cursor.execute("SELECT COUNT(DISTINCT username) FROM scraped_members WHERE scraped_by = ?", (owner_id,))
            total_scraped = cursor.fetchone()[0] or 0
            
            # المجموعات المجموعة
            cursor.execute("SELECT COUNT(DISTINCT group_link) FROM scraped_members WHERE scraped_by = ?", (owner_id,))
            total_groups = cursor.fetchone()[0] or 0
            
            # محاولات النقل
            cursor.execute("""
                SELECT SUM(members_transferred + failed_transfers), 
                       SUM(members_transferred)
                FROM transfer_logs 
                WHERE owner_id = ?
            """, (owner_id,))
            row = cursor.fetchone()
            total_attempts = row[0] or 0
            successful_transfers = row[1] or 0
            
            # تاريخ أول نشاط
            cursor.execute("""
                SELECT MIN(start_time) FROM transfer_logs WHERE owner_id = ?
                UNION
                SELECT MIN(added_date) FROM accounts WHERE owner_id = ?
                LIMIT 1
            """, (owner_id, owner_id))
            row = cursor.fetchone()
            first_activity = row[0] if row else None
            
            # أفضل جلسة
            cursor.execute("""
                SELECT MAX(members_transferred) FROM transfer_logs WHERE owner_id = ?
            """, (owner_id,))
            best_session = cursor.fetchone()[0] or 0
            
            return {
                "total_accounts": total_accounts,
                "active_accounts": active_accounts,
                "total_transferred": total_transferred,
                "total_scraped": total_scraped,
                "total_groups": total_groups,
                "total_duration": total_duration,
                "avg_speed": avg_speed,
                "total_transfers": total_transfers,
                "total_attempts": total_attempts,
                "successful_transfers": successful_transfers,
                "first_activity": first_activity,
                "best_session": best_session,
                "transfer_sessions": total_transfers
            }
    
    # إدارة السحوبات النشطة
    def start_scraping_session(self, owner_id, group_link):
        """بدء جلسة سحب جديدة"""
        with sqlite3.connect("database/data.db") as connection:
            cursor = connection.cursor()
            cursor.execute("""
                INSERT INTO active_scraping (owner_id, group_link, status) 
                VALUES (?, ?, 'active')
            """, (owner_id, group_link))
            connection.commit()
            return cursor.lastrowid
    
    def update_scraping_session(self, session_id, current_offset, total_scraped):
        """تحديث جلسة السحب"""
        with sqlite3.connect("database/data.db") as connection:
            cursor = connection.cursor()
            cursor.execute("""
                UPDATE active_scraping 
                SET current_offset = ?, total_scraped = ?, last_update = CURRENT_TIMESTAMP 
                WHERE id = ?
            """, (current_offset, total_scraped, session_id))
            connection.commit()
    
    def finish_scraping_session(self, session_id, status='completed'):
        """إنهاء جلسة السحب"""
        with sqlite3.connect("database/data.db") as connection:
            cursor = connection.cursor()
            cursor.execute("""
                UPDATE active_scraping 
                SET status = ?, last_update = CURRENT_TIMESTAMP 
                WHERE id = ?
            """, (status, session_id))
            connection.commit()
    
    def get_active_scraping_sessions(self, owner_id):
        """الحصول على جلسات السحب النشطة"""
        with sqlite3.connect("database/data.db") as connection:
            cursor = connection.cursor()
            cursor.execute("""
                SELECT id, group_link, current_offset, total_scraped, start_time 
                FROM active_scraping 
                WHERE owner_id = ? AND status = 'active'
            """, (owner_id,))
            
            sessions = []
            for row in cursor.fetchall():
                sessions.append({
                    'id': row[0],
                    'group_link': row[1],
                    'current_offset': row[2],
                    'total_scraped': row[3],
                    'start_time': row[4]
                })
            return sessions
    
    # === الدوال الجديدة لحل المشاكل ===
    
    def get_scraped_members_count_all(self, scraped_by):
        """الحصول على إحصاءات شاملة للأعضاء المخزنين"""
        with sqlite3.connect("database/data.db") as connection:
            cursor = connection.cursor()
            
            # إجمالي الأعضاء المخزنين
            cursor.execute("""
                SELECT COUNT(DISTINCT username) 
                FROM scraped_members 
                WHERE scraped_by = ?
            """, (scraped_by,))
            total_members = cursor.fetchone()[0] or 0
            
            # إجمالي المجموعات المخزنة
            cursor.execute("""
                SELECT COUNT(DISTINCT group_link) 
                FROM scraped_members 
                WHERE scraped_by = ?
            """, (scraped_by,))
            total_groups = cursor.fetchone()[0] or 0
            
            # حجم التخزين التقريبي
            cursor.execute("""
                SELECT COUNT(*) * 100 
                FROM scraped_members 
                WHERE scraped_by = ?
            """, (scraped_by,))
            storage_size = cursor.fetchone()[0] or 0
            
            return {
                'total_members': total_members,
                'total_groups': total_groups,
                'storage_size': storage_size
            }
    
    def get_user_groups(self, scraped_by, limit=20):
        """الحصول على قائمة المجموعات المخزنة للمستخدم"""
        with sqlite3.connect("database/data.db") as connection:
            cursor = connection.cursor()
            cursor.execute("""
                SELECT group_link, COUNT(*) as member_count, 
                       MAX(last_seen) as last_scraped
                FROM scraped_members 
                WHERE scraped_by = ?
                GROUP BY group_link
                ORDER BY member_count DESC
                LIMIT ?
            """, (scraped_by, limit))
            
            groups = []
            for row in cursor.fetchall():
                groups.append({
                    'group_link': row[0],
                    'member_count': row[1],
                    'last_scraped': row[2]
                })
            return groups
    
    def get_group_info(self, group_link, scraped_by):
        """الحصول على معلومات مجموعة محددة"""
        with sqlite3.connect("database/data.db") as connection:
            cursor = connection.cursor()
            cursor.execute("""
                SELECT group_link, COUNT(*) as member_count, 
                       MAX(last_seen) as last_scraped
                FROM scraped_members 
                WHERE group_link = ? AND scraped_by = ?
                GROUP BY group_link
            """, (group_link, scraped_by))
            
            row = cursor.fetchone()
            if row:
                return {
                    'group_link': row[0],
                    'member_count': row[1],
                    'last_scraped': row[2]
                }
            return None
    
    def get_join_date(self, user_id):
        """الحصول على تاريخ انضمام المستخدم"""
        with sqlite3.connect("database/data.db") as connection:
            cursor = connection.cursor()
            cursor.execute("""
                SELECT MIN(added_date) 
                FROM accounts 
                WHERE owner_id = ?
            """, (user_id,))
            result = cursor.fetchone()
            return result[0][:10] if result and result[0] else "غير معروف"
    
    def get_today_transfers(self, user_id):
        """الحصول على عدد الأعضاء المنقولين اليوم"""
        with sqlite3.connect("database/data.db") as connection:
            cursor = connection.cursor()
            cursor.execute("""
                SELECT SUM(members_transferred) 
                FROM transfer_logs 
                WHERE owner_id = ? AND date(start_time) = date('now')
            """, (user_id,))
            result = cursor.fetchone()
            return result[0] or 0 if result else 0
    
    def get_today_scraped(self, user_id):
        """الحصول على عدد الأعضاء المخزنين اليوم"""
        with sqlite3.connect("database/data.db") as connection:
            cursor = connection.cursor()
            cursor.execute("""
                SELECT COUNT(*) 
                FROM scraped_members 
                WHERE scraped_by = ? AND date(scraped_date) = date('now')
            """, (user_id,))
            result = cursor.fetchone()
            return result[0] or 0 if result else 0
    
    def get_today_duration(self, user_id):
        """الحصول على وقت التشغيل اليومي"""
        with sqlite3.connect("database/data.db") as connection:
            cursor = connection.cursor()
            cursor.execute("""
                SELECT SUM(duration_seconds) 
                FROM transfer_logs 
                WHERE owner_id = ? AND date(start_time) = date('now')
            """, (user_id,))
            result = cursor.fetchone()
            return result[0] or 0 if result else 0
    
    def get_last_7_days_stats(self, user_id):
        """الحصول على إحصائيات آخر 7 أيام"""
        with sqlite3.connect("database/data.db") as connection:
            cursor = connection.cursor()
            cursor.execute("""
                SELECT date(start_time) as day, 
                       SUM(members_transferred) as transfers,
                       SUM(duration_seconds) as duration
                FROM transfer_logs 
                WHERE owner_id = ? AND start_time >= date('now', '-7 days')
                GROUP BY date(start_time)
                ORDER BY day ASC
            """, (user_id,))
            
            stats = []
            for row in cursor.fetchall():
                stats.append({
                    'date': row[0],
                    'transfers': row[1] or 0,
                    'duration': row[2] or 0
                })
            return stats
    
    def get_detailed_stats(self, user_id, limit=50):
        """الحصول على إحصائيات مفصلة"""
        with sqlite3.connect("database/data.db") as connection:
            cursor = connection.cursor()
            cursor.execute("""
                SELECT date(start_time) as date,
                       SUM(members_transferred) as transfers,
                       SUM(duration_seconds) as duration,
                       COUNT(*) as sessions
                FROM transfer_logs 
                WHERE owner_id = ?
                GROUP BY date(start_time)
                ORDER BY date DESC
                LIMIT ?
            """, (user_id, limit))
            
            stats = []
            for row in cursor.fetchall():
                stats.append({
                    'date': row[0],
                    'transfers': row[1] or 0,
                    'duration': row[2] or 0,
                    'sessions': row[3] or 0
                })
            return stats
    
    def clear_user_stats(self, user_id):
        """مسح إحصائيات المستخدم"""
        with sqlite3.connect("database/data.db") as connection:
            cursor = connection.cursor()
            try:
                cursor.execute("DELETE FROM transfer_logs WHERE owner_id = ?", (user_id,))
                cursor.execute("DELETE FROM active_scraping WHERE owner_id = ?", (user_id,))
                connection.commit()
                return True
            except Exception as e:
                print(f"Error clearing stats: {e}")
                return False
    
    def clear_user_cache(self, user_id):
        """مسح كاش المستخدم"""
        with sqlite3.connect("database/data.db") as connection:
            cursor = connection.cursor()
            try:
                cursor.execute("DELETE FROM scraped_members WHERE scraped_by = ?", (user_id,))
                cursor.execute("DELETE FROM group_stats WHERE owner_id = ?", (user_id,))
                connection.commit()
                return True
            except Exception as e:
                print(f"Error clearing cache: {e}")
                return False
    
    def deactivate_account(self, ses, owner_id):
        """تعطيل حساب"""
        with sqlite3.connect("database/data.db") as connection:
            cursor = connection.cursor()
            cursor.execute("""
                UPDATE accounts 
                SET status = 'inactive' 
                WHERE ses = ? AND owner_id = ?
            """, (ses, owner_id))
            connection.commit()
            return cursor.rowcount > 0