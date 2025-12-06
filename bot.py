import sqlite3
from datetime import datetime, timedelta
from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.ext import (
    ApplicationBuilder, CommandHandler, CallbackQueryHandler,
    ContextTypes, ConversationHandler, MessageHandler, filters
)
from apscheduler.schedulers.asyncio import AsyncIOScheduler

# ======================= Настройки =======================
TOKEN = "8344443984:AAEYDvaB23DBwCVWdHhRppQrYoH1JoUwe6g"
BARBER_CHANNEL_ID = -1003332299408

PRICES = {
    "Стрижка": 500,
    "Борода": 400,
    "Детская стрижка": 400
}

# Состояния ConversationHandler
START, GET_PHONE, GET_NAME, SELECT_SERVICE, SELECT_DATE, SELECT_TIME, CONFIRM = range(7)

# ======================= База данных =======================
conn = sqlite3.connect("appointments.db", check_same_thread=False)
cursor = conn.cursor()
cursor.execute("""
CREATE TABLE IF NOT EXISTS appointments (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER,
    full_name TEXT,
    phone TEXT,
    service TEXT,
    date TEXT,
    time TEXT,
    status TEXT
)
""")
conn.commit()

# ======================= Функции =======================
async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data.clear()
    keyboard = [
        [InlineKeyboardButton("💈 Записаться", callback_data="book")],
        [InlineKeyboardButton("📅 Мои записи", callback_data="my_appointments")],
        [InlineKeyboardButton("💰 Прайс", callback_data="price")]
    ]
    text = "Добро пожаловать в Econom Barbershop! Выберите действие:"
    if update.message:
        await update.message.reply_text(text, reply_markup=InlineKeyboardMarkup(keyboard))
    else:
        await update.callback_query.edit_message_text(text, reply_markup=InlineKeyboardMarkup(keyboard))
    return START

# ====== Ввод телефона ======
async def get_phone(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    await query.edit_message_text("Введите ваш номер телефона:")
    return GET_PHONE

async def save_phone(update: Update, context: ContextTypes.DEFAULT_TYPE):
    phone = update.message.text.strip()
    context.user_data['phone'] = phone
    await update.message.reply_text("Введите ваше имя и фамилию:")
    return GET_NAME

# ====== Ввод имени ======
async def save_name(update: Update, context: ContextTypes.DEFAULT_TYPE):
    name = update.message.text.strip()
    context.user_data['full_name'] = name
    return await select_service(update, context)

# ====== Выбор услуги ======
async def select_service(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.callback_query:
        query = update.callback_query
        await query.answer()
    keyboard = [[InlineKeyboardButton(s, callback_data=s)] for s in PRICES.keys()]
    keyboard.append([InlineKeyboardButton("🔙 Назад", callback_data="back_to_start")])
    text = "Выберите услугу:"
    if update.message:
        await update.message.reply_text(text, reply_markup=InlineKeyboardMarkup(keyboard))
    else:
        await query.edit_message_text(text, reply_markup=InlineKeyboardMarkup(keyboard))
    return SELECT_SERVICE

# ====== Выбор даты ======
async def select_date(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    data = query.data

    if data == "back_to_start":
        return await start(update, context)

    context.user_data['service'] = data if data in PRICES else context.user_data.get('service')

    keyboard = []
    for i in range(7):
        day = (datetime.now() + timedelta(days=i)).strftime("%d.%m.%Y")
        keyboard.append([InlineKeyboardButton(day, callback_data=day)])
    keyboard.append([InlineKeyboardButton("🔙 Назад", callback_data="back_to_service")])
    await query.edit_message_text("Выберите дату:", reply_markup=InlineKeyboardMarkup(keyboard))
    return SELECT_DATE

# ====== Выбор времени ======
async def select_time(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    data = query.data

    if data == "back_to_service":
        return await select_service(update, context)

    if data.startswith("back_to_"):
        return await select_date(update, context)

    context.user_data['date'] = data

    times = ["10:00","11:00","12:00","13:00","14:00","15:00","16:00","17:00","18:00","19:00"]

    # Проверяем занятое время
    keyboard = []
    for t in times:
        cursor.execute("SELECT * FROM appointments WHERE date=? AND time=? AND status='active'", (data, t))
        if cursor.fetchone():
            continue  # Время занято
        keyboard.append([InlineKeyboardButton(t, callback_data=t)])
    if not keyboard:
        keyboard.append([InlineKeyboardButton("Нет свободного времени", callback_data="back_to_date")])
    keyboard.append([InlineKeyboardButton("🔙 Назад", callback_data="back_to_service")])
    await query.edit_message_text("Выберите время:", reply_markup=InlineKeyboardMarkup(keyboard))
    return SELECT_TIME

# ====== Подтверждение записи ======
async def confirm_booking(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    data = query.data

    if data == "back_to_date":
        return await select_date(update, context)
    if data == "back_to_service":
        return await select_service(update, context)

    context.user_data['time'] = data

    keyboard = [
        [InlineKeyboardButton("✅ Подтвердить", callback_data="confirm")],
        [InlineKeyboardButton("❌ Отменить", callback_data="cancel")],
        [InlineKeyboardButton("🔙 Назад", callback_data="back_to_date")]
    ]
    text = f"Подтвердите запись:\nУслуга: {context.user_data['service']}\nДата: {context.user_data['date']}\nВремя: {context.user_data['time']}"
    await query.edit_message_text(text, reply_markup=InlineKeyboardMarkup(keyboard))
    return CONFIRM

# ====== Обработка подтверждения ======
async def process_confirm(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    data = query.data

    if data == "back_to_start":
        context.user_data.clear()
        return await start(update, context)
    if data == "back_to_date":
        return await select_date(update, context)
    if data == "back_to_service":
        return await select_service(update, context)

    # Отмена
    if data == "cancel":
        appt_id = context.user_data.get('appt_id')
        if appt_id:
            cursor.execute("UPDATE appointments SET status='canceled' WHERE id=?", (appt_id,))
            conn.commit()
            await context.bot.send_message(BARBER_CHANNEL_ID,
                                           f"Запись отменена клиентом {context.user_data.get('full_name')} / {context.user_data.get('phone')}")
        await query.edit_message_text("Вы отменили запись.")
        return await start(update, context)

    # Подтверждение
    if data == "confirm":
        # Проверка занятости
        cursor.execute("SELECT * FROM appointments WHERE date=? AND time=? AND status='active'",
                       (context.user_data['date'], context.user_data['time']))
        if cursor.fetchone():
            await query.edit_message_text("Извините, это время уже занято. Пожалуйста, выберите другое.")
            return await select_time(update, context)

        user_data = context.user_data
        cursor.execute("""
            INSERT INTO appointments(user_id, full_name, phone, service, date, time, status)
            VALUES (?, ?, ?, ?, ?, ?, ?)
        """, (
            query.from_user.id,
            user_data['full_name'],
            user_data['phone'],
            user_data['service'],
            user_data['date'],
            user_data['time'],
            "active"
        ))
        conn.commit()
        user_data['appt_id'] = cursor.lastrowid

        # Уведомление барберу
        await context.bot.send_message(BARBER_CHANNEL_ID,
                                       f"Новая запись!\nКлиент: {user_data['full_name']}\nТелефон: {user_data['phone']}\n"
                                       f"Услуга: {user_data['service']}\nДата: {user_data['date']}\nВремя: {user_data['time']}")

        # Показываем клиенту
        keyboard = [
            [InlineKeyboardButton("✅ Всё хорошо", callback_data="back_to_start")],
            [InlineKeyboardButton("❌ Отменить", callback_data="cancel")]
        ]
        await query.edit_message_text(
            f"Ваша запись подтверждена:\n"
            f"Услуга: {user_data['service']}\nДата: {user_data['date']}\nВремя: {user_data['time']}",
            reply_markup=InlineKeyboardMarkup(keyboard)
        )
        return CONFIRM

# ====== Мои записи ======
async def my_appointments(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    cursor.execute("SELECT id, service, date, time FROM appointments WHERE user_id=? AND status='active'",
                   (query.from_user.id,))
    rows = cursor.fetchall()
    if not rows:
        await query.edit_message_text("У вас нет активных записей.")
        return await start(update, context)
    keyboard = [[InlineKeyboardButton(f"{r[1]} {r[2]} {r[3]}", callback_data=f"view_{r[0]}")] for r in rows]
    keyboard.append([InlineKeyboardButton("🔙 Назад", callback_data="back_to_start")])
    await query.edit_message_text("Ваши записи:", reply_markup=InlineKeyboardMarkup(keyboard))
    return CONFIRM

# ====== Просмотр записи ======
async def view_appointment(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    data = query.data

    if data.startswith("view_"):
        appt_id = int(data.split("_")[1])
        cursor.execute("SELECT service, date, time FROM appointments WHERE id=? AND status='active'", (appt_id,))
        row = cursor.fetchone()
        if not row:
            await query.edit_message_text("Эта запись отменена или не существует.")
            return await my_appointments(update, context)
        context.user_data['view_id'] = appt_id
        keyboard = [
            [InlineKeyboardButton("✅ Всё хорошо", callback_data="back_to_start")],
            [InlineKeyboardButton("❌ Отменить", callback_data="cancel")],
            [InlineKeyboardButton("🔙 Назад", callback_data="back_to_my_appointments")]
        ]
        await query.edit_message_text(f"Запись:\n{row[0]} {row[1]} {row[2]}", reply_markup=InlineKeyboardMarkup(keyboard))
    elif data == "back_to_my_appointments":
        return await my_appointments(update, context)
    elif data == "cancel":
        appt_id = context.user_data.get('view_id')
        cursor.execute("UPDATE appointments SET status='canceled' WHERE id=?", (appt_id,))
        conn.commit()
        await context.bot.send_message(BARBER_CHANNEL_ID,
                                       f"Запись отменена клиентом {context.user_data.get('full_name')} / {context.user_data.get('phone')}")
        await query.edit_message_text("Вы отменили запись.")
        return await start(update, context)
    return CONFIRM

# ====== Прайс ======
async def price(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    text = "Цены:\n" + "\n".join([f"{k} — {v}₽" for k,v in PRICES.items()])
    keyboard = [[InlineKeyboardButton("🔙 Назад", callback_data="back_to_start")]]
    await query.edit_message_text(text, reply_markup=InlineKeyboardMarkup(keyboard))
    return START

# ====== Уведомления клиенту ======
async def send_reminders(app):
    now = datetime.now()
    cursor.execute("SELECT user_id, service, date, time FROM appointments WHERE status='active'")
    rows = cursor.fetchall()
    for user_id, service, date_str, time_str in rows:
        dt = datetime.strptime(f"{date_str} {time_str}", "%d.%m.%Y %H:%M")
        if 0 <= (dt - now).total_seconds() <= 3600:  # за час до записи
            try:
                await app.bot.send_message(user_id,
                                           f"Напоминание: через час у вас запись на {service} в {time_str} {date_str}.")
            except Exception:
                pass

# ======================= Основной =======================
async def post_init(app):
    scheduler = AsyncIOScheduler()
    scheduler.add_job(send_reminders, "interval", minutes=5, args=[app])
    scheduler.start()

def build_app():
    app = ApplicationBuilder().token(TOKEN).post_init(post_init).build()

    conv_handler = ConversationHandler(
        entry_points=[CommandHandler("start", start)],
        states={
            START: [
                CallbackQueryHandler(get_phone, pattern="^book$"),
                CallbackQueryHandler(my_appointments, pattern="^my_appointments$"),
                CallbackQueryHandler(price, pattern="^price$"),
                CallbackQueryHandler(start, pattern="^back_to_start$")
            ],
            GET_PHONE: [MessageHandler(filters.TEXT & ~filters.COMMAND, save_phone)],
            GET_NAME: [MessageHandler(filters.TEXT & ~filters.COMMAND, save_name)],
            SELECT_SERVICE: [CallbackQueryHandler(select_date)],
            SELECT_DATE: [CallbackQueryHandler(select_time)],
            SELECT_TIME: [CallbackQueryHandler(confirm_booking)],
            CONFIRM: [CallbackQueryHandler(process_confirm),
                      CallbackQueryHandler(view_appointment)]
        },
        fallbacks=[CommandHandler("start", start)],
        per_message=False
    )

    app.add_handler(conv_handler)
    return app

if __name__ == "__main__":
    import asyncio
    app = build_app()
    print("Бот запущен...")
    app.run_polling()
