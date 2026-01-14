from db import database
import random, threading, asyncio, time, json, re, math
from pyrogram import Client, errors
from pyrogram.raw import functions
from telebot.types import InlineKeyboardMarkup, InlineKeyboardButton
from collections import deque, defaultdict
import concurrent.futures
from datetime import datetime

DB = database()
api_id = '26977319'
api_hash = '0adc4f462c2fb2709e5b976884595903'

DEVICE_INFOS = [
    {"device_model": "Samsung Galaxy S23", "app_version": "10.5.0", "system_version": "Android 13.0"},
    {"device_model": "iPhone 15 Pro", "app_version": "10.4.2", "system_version": "iOS 17.2"},
    {"device_model": "Google Pixel 8", "app_version": "10.3.1", "system_version": "Android 14.0"},
    {"device_model": "Xiaomi 13", "app_version": "10.2.5", "system_version": "Android 13.5"},
]

class app:
    def __init__(self):
        self.active_sessions = {}
        self.session_lock = threading.Lock()
        self.transfer_active = {}
        self.stop_transfer = {}
        self.scraping_active = {}
        self.member_cache = defaultdict(list)
        
        # إعدادات السحب المتقدمة
        self.scraping_batch_size = 100
        self.max_scraping_depth = 10000  # عدد الرسائل الأقصى للسحب
        self.concurrent_scraping = 3  # عدد الجلسات المتزامنة للسحب
        self.member_cache_limit = 5000  # حد التخزين في الكاش
        
        # نمط للكشف عن البوتات
        self.bot_patterns = [r'.*bot$', r'^bot.*', r'.*_bot$', r'^_bot.*', r'.*robot.*', r'.*بوت.*', r'.*روبوت.*']
        
        # إحصائيات الأداء
        self.scraping_stats = defaultdict(lambda: {'total_messages': 0, 'unique_members': 0, 'bots_filtered': 0})
    
    def get_random_device_info(self):
        """الحصول على معلومات جهاز عشوائية"""
        return random.choice(DEVICE_INFOS)
    
    async def create_client(self, session_string, device_info=None):
        """إنشاء عميل مع معلومات جهاز عشوائية"""
        if not device_info:
            device_info = self.get_random_device_info()
        
        return Client(
            "::memory::",
            api_id=api_id,
            api_hash=api_hash,
            no_updates=True,
            in_memory=True,
            lang_code="ar",
            session_string=session_string,
            device_model=device_info["device_model"],
            app_version=device_info["app_version"],
            system_version=device_info["system_version"],
        )
    
    def is_bot_username(self, username):
        """الكشف المتقدم إذا كان اسم المستخدم لبوت"""
        if not username:
            return False
        
        username_lower = username.lower()
        
        # فحص الأنماط المعروفة
        for pattern in self.bot_patterns:
            if re.match(pattern, username_lower):
                return True
        
        # فحص الكلمات الشائعة للبوتات
        bot_keywords = ['bot', 'robot', 'بوت', 'روبوت', '_bot', 'bot_', 'assistant', 'helper', 'service']
        for keyword in bot_keywords:
            if keyword in username_lower:
                return True
        
        # فحص الأسماء القصيرة جداً (عادةً تكون بوتات)
        if len(username) <= 4 and username.isalnum():
            return True
        
        return False
    
    async def scrape_members_advanced(self, group_link, owner_id, depth_limit=1000, use_cache=True):
        """سحب أعضاء متقدم من المجموعة - جميع الرسائل والأعضاء الظاهرين"""
        try:
            # التحقق من الكاش أولاً
            cache_key = f"{group_link}_{owner_id}_advanced"
            if use_cache and cache_key in self.member_cache:
                cached_members = self.member_cache[cache_key]
                if cached_members:
                    print(f"✅ Using advanced cached members: {len(cached_members)}")
                    return cached_members
            
            accounts = DB.get_user_accounts(owner_id)
            if not accounts:
                print(f"❌ No accounts found for owner {owner_id}")
                return []
            
            # الحصول على إعدادات المستخدم
            user_settings = DB.get_user_settings(owner_id)
            scraping_depth = user_settings.get("scraping_depth", depth_limit)
            
            # بدء جلسة سحب جديدة
            session_id = DB.start_scraping_session(owner_id, group_link)
            
            # استخدام جميع الحسابات المتاحة للسحب المتوازي
            all_members = set()
            total_messages_processed = 0
            unique_members_found = 0
            bots_filtered = 0
            
            print(f"🚀 Starting advanced scraping for {group_link}")
            print(f"📊 Using {len(accounts)} accounts, Depth: {scraping_depth} messages")
            
            # وظيفة سحب من حساب معين
            async def scrape_from_account(account, offset=0):
                local_members = set()
                local_bots = 0
                local_messages = 0
                
                try:
                    async with await self.create_client(account['ses']) as app_client:
                        # التحقق من الحساب
                        me = await app_client.get_me()
                        if not me or me.is_bot:
                            return local_members, local_bots, local_messages
                        
                        # استخراج معرف المجموعة
                        if "/" in group_link:
                            group_id = group_link.split("/")[3] if len(group_link.split("/")) > 3 else group_link
                        else:
                            group_id = group_link
                        
                        # الانضمام للمجموعة
                        try:
                            await app_client.join_chat(group_id)
                            await asyncio.sleep(1)
                        except errors.UserAlreadyParticipant:
                            pass
                        except Exception as e:
                            print(f"❌ Cannot join group with account {account['number']}: {e}")
                            return local_members, local_bots, local_messages
                        
                        # 1. سحب من الرسائل
                        try:
                            print(f"📨 Account {account['number']}: Scraping messages...")
                            message_count = 0
                            
                            # تحديد الحد الأقصى للرسائل
                            limit = scraping_depth if scraping_depth > 0 else self.max_scraping_depth
                            
                            async for message in app_client.get_chat_history(group_id, limit=limit, offset=offset):
                                message_count += 1
                                local_messages += 1
                                
                                if message.from_user:
                                    user = message.from_user
                                    if user.username:
                                        username = user.username
                                        user_id = user.id
                                        
                                        # التحقق إذا كان بوت
                                        is_bot = user.is_bot or self.is_bot_username(username)
                                        
                                        if not is_bot:
                                            member_key = f"{username}_{user_id}"
                                            if member_key not in all_members and member_key not in local_members:
                                                local_members.add(member_key)
                                                
                                                # تخزين مع معلومات الرسائل
                                                DB.add_scraped_member(
                                                    username, user_id, group_link, owner_id, 
                                                    is_bot, 1, message.date
                                                )
                                        else:
                                            local_bots += 1
                                        
                                        # تحديث نشاط العضو حتى لو كان بوت
                                        DB.update_member_activity(username, group_link, owner_id, 1)
                                
                                # تحديث التقدم كل 50 رسالة
                                if message_count % 50 == 0:
                                    print(f"📊 Account {account['number']}: Processed {message_count} messages, found {len(local_members)} members")
                                    await asyncio.sleep(0.1)
                                
                                # تحديث جلسة السحب
                                if message_count % 100 == 0:
                                    DB.update_scraping_session(session_id, offset + message_count, len(local_members))
                            
                            print(f"✅ Account {account['number']}: Finished messages - {len(local_members)} members from {message_count} messages")
                            
                        except Exception as e:
                            print(f"⚠️ Error scraping messages with account {account['number']}: {e}")
                        
                        # 2. سحب من الأعضاء الظاهرين (إذا لم نحصل على أعضاء كافية)
                        if len(local_members) < 100:
                            try:
                                print(f"👥 Account {account['number']}: Scraping visible members...")
                                member_count = 0
                                
                                async for member in app_client.get_chat_members(group_id, limit=200):
                                    if member.user and member.user.username:
                                        username = member.user.username
                                        user_id = member.user.id
                                        is_bot = member.user.is_bot or self.is_bot_username(username)
                                        
                                        if not is_bot:
                                            member_key = f"{username}_{user_id}"
                                            if member_key not in all_members and member_key not in local_members:
                                                local_members.add(member_key)
                                                
                                                # تخزين مع معلومات أساسية
                                                DB.add_scraped_member(
                                                    username, user_id, group_link, owner_id, 
                                                    is_bot, 0, None
                                                )
                                        else:
                                            local_bots += 1
                                        
                                        member_count += 1
                                        if member_count % 20 == 0:
                                            await asyncio.sleep(0.1)
                                        
                                        if member_count >= 200:
                                            break
                                
                                print(f"✅ Account {account['number']}: Found {member_count} visible members")
                                
                            except Exception as e:
                                print(f"⚠️ Error scraping visible members: {e}")
                        
                        # 3. سحب من المشاركين النشطين (إذا كانت المجموعة قناة)
                        try:
                            # هذه الطريقة قد لا تعمل في جميع المجموعات
                            print(f"🔥 Account {account['number']}: Trying to get active participants...")
                            await asyncio.sleep(0.5)
                        except:
                            pass
                
                except Exception as e:
                    print(f"❌ Error with account {account['number']}: {e}")
                
                return local_members, local_bots, local_messages
            
            # تقسيم العمل بين الحسابات
            accounts_to_use = accounts[:min(len(accounts), self.concurrent_scraping)]
            scraping_tasks = []
            
            # توزيع عمق السحب بين الحسابات
            depth_per_account = math.ceil(scraping_depth / len(accounts_to_use)) if scraping_depth > 0 else self.max_scraping_depth
            
            for i, account in enumerate(accounts_to_use):
                offset = i * depth_per_account
                task = scrape_from_account(account, offset)
                scraping_tasks.append(task)
            
            # تنفيذ جميع مهام السحب في نفس الوقت
            if scraping_tasks:
                results = await asyncio.gather(*scraping_tasks, return_exceptions=True)
                
                for i, result in enumerate(results):
                    if isinstance(result, tuple) and len(result) == 3:
                        account_members, account_bots, account_messages = result
                        
                        # إضافة الأعضاء الجدد
                        for member in account_members:
                            if member not in all_members:
                                all_members.add(member)
                                unique_members_found += 1
                        
                        bots_filtered += account_bots
                        total_messages_processed += account_messages
                        
                        print(f"📈 Account {accounts_to_use[i]['number']}: Added {len(account_members)} unique members")
            
            # استخراج أسماء المستخدمين فقط من المفاتيح
            usernames_list = []
            for member_key in all_members:
                username = member_key.split('_')[0]
                usernames_list.append(username)
            
            # تحديث إحصائيات المجموعة
            DB.update_group_stats(group_link, owner_id, total_messages_processed, len(usernames_list))
            
            # تحديث جلسة السحب
            DB.finish_scraping_session(session_id, 'completed')
            
            # تحديث الكاش
            self.member_cache[cache_key] = usernames_list[:self.member_cache_limit]
            
            print(f"🎉 Advanced scraping completed!")
            print(f"📊 Statistics:")
            print(f"  📨 Messages processed: {total_messages_processed}")
            print(f"  👥 Unique members found: {len(usernames_list)}")
            print(f"  🤖 Bots filtered: {bots_filtered}")
            print(f"  ⚡ Speed: {len(usernames_list)/max(total_messages_processed, 1):.2f} members per 100 messages")
            
            return usernames_list[:self.member_cache_limit]
            
        except Exception as e:
            print(f"❌ Error in scrape_members_advanced: {e}")
            if 'session_id' in locals():
                DB.finish_scraping_session(session_id, 'failed')
            return []
    
    async def GETuser_advanced(self, Fromgrob, Ingrob, owner_id, use_cache=True):
        """جمع أعضاء متقدم مع دعم الكاش والتحكم في العمق"""
        try:
            # التحقق من الكاش أولاً
            cache_key = f"{Fromgrob}_{owner_id}_advanced"
            if use_cache and cache_key in self.member_cache:
                cached_members = self.member_cache[cache_key]
                if cached_members:
                    print(f"✅ Using advanced cached members: {len(cached_members)}")
                    return cached_members
            
            # محاولة جمع الأعضاء المخزنة في قاعدة البيانات
            db_members = DB.get_scraped_members(Fromgrob, owner_id, include_bots=False)
            if db_members and use_cache and len(db_members) > 50:
                self.member_cache[cache_key] = [m['username'] for m in db_members[:500]]
                print(f"✅ Using DB members: {len(db_members)}")
                return [m['username'] for m in db_members[:500]]
            
            # إذا لم توجد أعضاء كافية، نستخدم السحب المتقدم
            print(f"🔍 Starting advanced member collection for {Fromgrob}")
            
            # الحصول على إعدادات المستخدم للعمق
            user_settings = DB.get_user_settings(owner_id)
            scraping_depth = user_settings.get("scraping_depth", 1000)
            
            # بدء السحب المتقدم
            members = await self.scrape_members_advanced(Fromgrob, owner_id, scraping_depth, use_cache)
            
            if members:
                print(f"✅ Advanced collection complete: {len(members)} members")
                return members[:500]  # إرجاع أول 500 عضو فقط
            
            # السقوط للطريقة التقليدية إذا فشل السحب المتقدم
            print("⚠️ Falling back to traditional collection method")
            return await self.GETuser_traditional(Fromgrob, owner_id)
            
        except Exception as e:
            print(f"❌ Error in GETuser_advanced: {e}")
            return []
    
    async def GETuser_traditional(self, Fromgrob, owner_id):
        """الطريقة التقليدية لجمع الأعضاء (نسخة احتياطية)"""
        try:
            accounts = DB.get_user_accounts(owner_id)
            if not accounts:
                return []
            
            members_list = []
            
            for account in accounts[:2]:  # استخدام أول حسابين فقط
                try:
                    async with await self.create_client(account['ses']) as app_client:
                        me = await app_client.get_me()
                        if not me or me.is_bot:
                            continue
                        
                        if "/" in Fromgrob:
                            group_id = Fromgrob.split("/")[3] if len(Fromgrob.split("/")) > 3 else Fromgrob
                        else:
                            group_id = Fromgrob
                        
                        try:
                            await app_client.join_chat(group_id)
                            await asyncio.sleep(1)
                        except errors.UserAlreadyParticipant:
                            pass
                        
                        # جمع الأعضاء التقليدي
                        try:
                            async for member in app_client.get_chat_members(group_id, limit=200):
                                if member.user and member.user.username:
                                    username = member.user.username
                                    if username not in members_list:
                                        members_list.append(username)
                                        
                                        if len(members_list) >= 200:
                                            break
                            
                            await asyncio.sleep(1)
                        except:
                            pass
                        
                        if len(members_list) >= 200:
                            break
                            
                except Exception as e:
                    print(f"⚠️ Error with account {account['number']}: {e}")
                    continue
            
            return members_list[:200]
            
        except Exception as e:
            print(f"❌ Error in GETuser_traditional: {e}")
            return []
    
    async def ADDuser_unlimited(self, GrobUser, inGRob, id, bot, owner_id, progress_msg_id=None):
        """إضافة أعضاء غير محدودة مع تحكم متقدم في الفواصل الزمنية"""
        # إضافة علم الإيقاف لهذه الدردشة
        self.stop_transfer[id] = False
        
        # الحصول على حسابات المستخدم
        accounts = DB.get_user_accounts(owner_id)
        if not accounts:
            try:
                bot.send_message(
                    id,
                    "❌ لا توجد حسابات متاحة في قاعدة البيانات\n"
                    "🔑 يجب أن تضيف حساباتك أولاً"
                )
            except:
                pass
            return
        
        # الحصول على إعدادات المستخدم المتقدمة
        user_settings = DB.get_user_settings(owner_id)
        total_delay = DB.get_total_delay_seconds(owner_id)
        transfer_speed = user_settings.get("transfer_speed", 1.0)
        filter_bots = user_settings.get("filter_bots", 1)
        auto_continue = user_settings.get("auto_continue", 1)
        
        # تحسين عامل السرعة للحسابات
        for account in accounts:
            if 'speed_factor' not in account:
                account['speed_factor'] = 1.0
        
        # فرز الحسابات حسب عامل السرعة (الأسرع أولاً)
        accounts.sort(key=lambda x: x.get('speed_factor', 1.0), reverse=True)
        
        if "/" in inGRob:
            inGRob = inGRob.split("/")[3] if len(inGRob.split("/")) > 3 else inGRob
        
        successful_adds = 0
        failed_adds = 0
        inactive_sessions = 0
        bots_filtered = 0
        flood_waits = 0
        
        total_accounts = len(accounts)
        active_accounts = 0
        
        # فحص الحسابات أولاً
        valid_accounts = []
        for account in accounts:
            try:
                async with await self.create_client(account['ses']) as app_client:
                    me = await app_client.get_me()
                    if me and me.is_bot is False:
                        valid_accounts.append(account)
                        active_accounts += 1
                    else:
                        inactive_sessions += 1
            except:
                inactive_sessions += 1
                DB.deactivate_account(account['ses'], owner_id)
        
        if not valid_accounts:
            try:
                bot.send_message(
                    id,
                    f"❌ جميع حساباتك غير نشطة أو محظورة\n"
                    f"الحسابات الكلية: {total_accounts}\n"
                    f"الحسابات النشطة: 0"
                )
            except:
                pass
            return
        
        try:
            # إنشاء أزرار التحكم المتقدمة
            keyboard = InlineKeyboardMarkup(row_width=2)
            keyboard.add(
                InlineKeyboardButton("🛑 إيقاف النقل", callback_data=f"stop_transfer_{id}"),
                InlineKeyboardButton("⚡ زيادة السرعة", callback_data=f"increase_speed_{id}"),
                InlineKeyboardButton("🐌 تقليل السرعة", callback_data=f"decrease_speed_{id}")
            )
            
            # تحويل التأخير إلى تنسيق قابل للقراءة
            delay_text = self.format_delay(total_delay)
            
            bot.send_message(
                id,
                f"🚀 **بدء النقل غير المحدود**\n\n"
                f"✅ الحسابات النشطة: {active_accounts}\n"
                f"👥 الأعضاء المستهدفين: {len(GrobUser)} عضو\n"
                f"⏱️ الفاصل الزمني: {delay_text}\n"
                f"⚡ سرعة النقل: {transfer_speed}x\n"
                f"🤖 فلترة البوتات: {'✅ مفعل' if filter_bots == 1 else '❌ معطل'}\n"
                f"🔄 الاستمرار التلقائي: {'✅ مفعل' if auto_continue == 1 else '❌ معطل'}",
                reply_markup=keyboard
            )
        except:
            pass
        
        # مؤشرات الأداء
        start_time = time.time()
        accounts_used = set()
        performance_stats = defaultdict(lambda: {'success': 0, 'fail': 0, 'speed': []})
        
        # معالجة جميع الأعضاء
        user_index = 0
        account_index = 0
        batch_size = max(1, int(5 * transfer_speed))  # حجم الدفعة بناءً على السرعة
        
        while user_index < len(GrobUser) and not self.stop_transfer.get(id, False):
            # استخدام الحساب الحالي
            current_account = valid_accounts[account_index]
            accounts_used.add(current_account['number'])
            
            # حساب التأخير الفعلي مع عامل السرعة
            effective_delay = max(60.0, total_delay / current_account.get('speed_factor', 60.0))
            
            print(f"🔄 Using account {account_index + 1}/{len(valid_accounts)}: {current_account['number']} (delay: {effective_delay:.2f}s)")
            
            try:
                async with await self.create_client(current_account['ses']) as app_client:
                    # التحقق من أن الحساب في المجموعة الهدف
                    try:
                        await app_client.join_chat(inGRob)
                        await asyncio.sleep(0.5)
                    except errors.UserAlreadyParticipant:
                        pass
                    except Exception as e:
                        print(f"⚠️ Cannot join target group: {e}")
                        account_index = (account_index + 1) % len(valid_accounts)
                        continue
                    
                    # معالجة دفعة من الأعضاء
                    batch_users = GrobUser[user_index:user_index + batch_size]
                    batch_start = time.time()
                    
                    for batch_user_index, user in enumerate(batch_users):
                        if self.stop_transfer.get(id, False):
                            break
                        
                        # تخطي البوتات إذا كان الإعداد مفعلاً
                        if filter_bots == 1 and self.is_bot_username(user):
                            print(f"🤖 Skipping bot: @{user}")
                            bots_filtered += 1
                            user_index += 1
                            continue
                        
                        try:
                            # تطبيق الفاصل الزمني المخصص
                            if batch_user_index > 0:
                                adjusted_delay = random.uniform(effective_delay * 0.8, effective_delay * 1.2)
                                await asyncio.sleep(adjusted_delay)
                            
                            print(f"➕ Adding user @{user} (Account: {current_account['number']})")
                            
                            # إضافة المستخدم للمجموعة
                            await app_client.add_chat_members(inGRob, user)
                            successful_adds += 1
                            performance_stats[current_account['number']]['success'] += 1
                            
                            # تحديث استخدام الحساب مع عامل السرعة
                            DB.update_account_usage(current_account['ses'], current_account.get('speed_factor', 1.0))
                            
                            user_index += 1
                            
                        except errors.UserAlreadyParticipant:
                            print(f"✅ User @{user} already in group")
                            successful_adds += 1
                            performance_stats[current_account['number']]['success'] += 1
                            DB.update_account_usage(current_account['ses'], current_account.get('speed_factor', 1.0))
                            user_index += 1
                            
                        except errors.FloodWait as e:
                            wait_time = e.value
                            print(f"⏳ Flood wait detected: {wait_time} seconds")
                            flood_waits += 1
                            
                            try:
                                bot.send_message(
                                    id,
                                    f"⏳ **حظر مؤقت**\n\n"
                                    f"الحساب: {current_account['number']}\n"
                                    f"⏰ وقت الانتظار: {wait_time} ثانية\n"
                                    f"🔄 الانتقال للحساب التالي"
                                )
                            except:
                                pass
                            
                            # تقليل عامل سرعة هذا الحساب
                            current_account['speed_factor'] = max(0.5, current_account.get('speed_factor', 1.0) * 0.8)
                            break  # نوقف هذا الحساب وننتقل للتالي
                            
                        except Exception as e:
                            error_msg = str(e)
                            print(f"⚠️ Error adding @{user}: {error_msg[:100]}")
                            failed_adds += 1
                            performance_stats[current_account['number']]['fail'] += 1
                            await asyncio.sleep(1)
                    
                    # حساب سرعة هذه الدفعة
                    batch_duration = time.time() - batch_start
                    if len(batch_users) > 0:
                        batch_speed = len(batch_users) / max(batch_duration, 0.1)
                        performance_stats[current_account['number']]['speed'].append(batch_speed)
                
            except Exception as e:
                print(f"❌ Account error: {e}")
                failed_adds += 1
                await asyncio.sleep(random.uniform(1, 2))
            
            # الانتقال للحساب التالي (Round Robin)
            account_index = (account_index + 1) % len(valid_accounts)
            
            # تحديث المستخدم بالتقدم كل 20 عضو
            if successful_adds % 20 == 0:
                try:
                    progress_percent = (user_index / len(GrobUser)) * 100 if GrobUser else 0
                    elapsed_time = time.time() - start_time
                    estimated_total = (elapsed_time / max(user_index, 1)) * len(GrobUser) if user_index > 0 else 0
                    remaining_time = max(0, estimated_total - elapsed_time)
                    
                    speed_stats = f"⚡ {successful_adds / max(elapsed_time, 1):.2f} عضو/ثانية"
                    
                    keyboard = InlineKeyboardMarkup(row_width=2)
                    keyboard.add(
                        InlineKeyboardButton("🛑 إيقاف النقل", callback_data=f"stop_transfer_{id}"),
                        InlineKeyboardButton("⚡ زيادة السرعة", callback_data=f"increase_speed_{id}")
                    )
                    
                    progress_text = (
                        f"📊 **تقرير التقدم المتقدم**\n\n"
                        f"✅ تمت إضافة: {successful_adds} عضو\n"
                        f"🤖 تم تخطي: {bots_filtered} بوت\n"
                        f"❌ فشل: {failed_adds}\n"
                        f"⏳ الحظر المؤقت: {flood_waits}\n\n"
                        f"🔄 الحساب الحالي: {account_index + 1}/{len(valid_accounts)}\n"
                        f"📈 التقدم: {progress_percent:.1f}%\n"
                        f"{speed_stats}\n"
                        f"⏱️ الوقت المنقضي: {self.format_seconds(elapsed_time)}\n"
                        f"⏳ الوقت المتبقي: {self.format_seconds(remaining_time)}\n"
                        f"👥 باقي: {len(GrobUser) - user_index} عضو"
                    )
                    
                    if progress_msg_id:
                        bot.edit_message_text(
                            chat_id=id,
                            message_id=progress_msg_id,
                            text=progress_text,
                            reply_markup=keyboard,
                            parse_mode=None
                        )
                    else:
                        progress_msg = bot.send_message(
                            id,
                            progress_text,
                            reply_markup=keyboard,
                            parse_mode=None
                        )
                        progress_msg_id = progress_msg.message_id
                        
                except:
                    pass
            
            # تأخير بين الحسابات
            await asyncio.sleep(random.uniform(0.5, 1))
        
        # إزالة علم الإيقاف بعد الانتهاء
        if id in self.stop_transfer:
            del self.stop_transfer[id]
        
        end_time = time.time()
        duration = end_time - start_time
        
        # حساب إحصائيات الأداء النهائية
        avg_speed = successful_adds / max(duration, 1)
        
        # حفظ سجل النقل المتقدم
        DB.add_transfer_log(
            owner_id=owner_id,
            from_group="Advanced Scraping",
            to_group=inGRob,
            accounts_used=list(accounts_used),
            members_transferred=successful_adds,
            failed_transfers=failed_adds,
            status="completed" if not self.stop_transfer.get(id, False) else "stopped",
            duration_seconds=int(duration),
            transfer_speed=avg_speed
        )
        
        # إرسال التقرير النهائي المتقدم
        try:
            # حساب إحصائيات الحسابات
            account_stats = []
            for acc_num, stats in performance_stats.items():
                if stats['success'] > 0:
                    success_rate = (stats['success'] / (stats['success'] + stats['fail'])) * 100
                    avg_speed = sum(stats['speed']) / len(stats['speed']) if stats['speed'] else 0
                    account_stats.append((acc_num, stats['success'], success_rate, avg_speed))
            
            account_stats.sort(key=lambda x: x[1], reverse=True)  # ترتيب حسب عدد النجاحات
            
            report = (
                f"🎉 **اكتملت عملية النقل بنجاح!**\n\n"
                f"📊 **الإحصائيات النهائية:**\n"
                f"✅ تمت إضافة: {successful_adds} عضو\n"
                f"🤖 تم تخطي: {bots_filtered} بوت\n"
                f"❌ فشل: {failed_adds}\n"
                f"⏳ حالات الحظر: {flood_waits}\n\n"
                f"⏱️ **الأداء:**\n"
                f"⏰ المدة الإجمالية: {self.format_seconds(duration)}\n"
                f"⚡ السرعة المتوسطة: {avg_speed:.2f} عضو/ثانية\n"
                f"🔄 الحسابات المستخدمة: {len(accounts_used)}\n\n"
            )
            
            if account_stats:
                report += "🏆 **أفضل الحسابات أداءً:**\n"
                for i, (acc_num, success, rate, speed) in enumerate(account_stats[:3]):
                    report += f"{i+1}. {acc_num}: {success} عضو ({rate:.1f}%) - {speed:.2f} عضو/ثانية\n"
            
            bot.send_message(id, report, parse_mode=None)
        except:
            pass
    
    def format_delay(self, seconds):
        """تنسيق التأخير ليكون مقروءاً"""
        if seconds < 60:
            return f"{seconds:.1f} ثانية"
        elif seconds < 3600:
            minutes = seconds / 60
            return f"{minutes:.1f} دقيقة"
        else:
            hours = seconds / 3600
            return f"{hours:.1f} ساعة"
    
    def format_seconds(self, seconds):
        """تنسيق الثواني لوقت مقروء"""
        if seconds < 60:
            return f"{int(seconds)} ثانية"
        elif seconds < 3600:
            minutes = int(seconds // 60)
            secs = int(seconds % 60)
            return f"{minutes} دقيقة {secs} ثانية"
        else:
            hours = int(seconds // 3600)
            minutes = int((seconds % 3600) // 60)
            return f"{hours} ساعة {minutes} دقيقة"
    
    async def ADDuser(self, GrobUser, inGRob, id, bot, owner_id, progress_msg_id=None):
        """واجهة مشتركة للإضافة (تستخدم النقل غير المحدود)"""
        await self.ADDuser_unlimited(GrobUser, inGRob, id, bot, owner_id, progress_msg_id)