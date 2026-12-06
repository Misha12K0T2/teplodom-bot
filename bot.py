import asyncio
import html
import logging
import math
import re
from aiogram import Bot, Dispatcher, F, types
from aiogram.filters import CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import ReplyKeyboardMarkup, KeyboardButton, ReplyKeyboardRemove

BOT_TOKEN = "9006872862:AAFWMGDxsnSmHNZrdIcZgZNL1Wz4WKVD96A"
MANAGER_CHAT_ID = 6312176372

logging.basicConfig(level=logging.INFO)
bot = Bot(token=BOT_TOKEN)
dp = Dispatcher(storage=MemoryStorage())


class CalcStates(StatesGroup):
    choosing_region = State()
    choosing_zone = State()
    choosing_wall_material = State()
    entering_area = State()
    entering_phone = State()


def main_menu_kb():
    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text="🧮 Рассчитать утепление")],
            [KeyboardButton(text="📚 База знаний по утеплителям")],
            [KeyboardButton(text="📞 Связаться с инженером")]
        ],
        resize_keyboard=True
    )


def regions_kb():
    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text="Москва и Центральный регион")],
            [KeyboardButton(text="Север / Урал / Сибирь")],
            [KeyboardButton(text="Южные регионы")],
            [KeyboardButton(text="🔙 В главное меню")]
        ],
        resize_keyboard=True
    )


def zones_kb():
    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text="Фасад / Стены"), KeyboardButton(text="Кровля / Мансарда")],
            [KeyboardButton(text="Фундамент / Цоколь"), KeyboardButton(text="Пол / Перекрытия")],
            [KeyboardButton(text="🔙 В главное меню")]
        ],
        resize_keyboard=True
    )


def wall_materials_kb():
    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text="Газобетон / Пеноблок"), KeyboardButton(text="Кирпич")],
            [KeyboardButton(text="Дерево / Брус"), KeyboardButton(text="Бетон / Монолит")],
            [KeyboardButton(text="🔙 В главное меню")]
        ],
        resize_keyboard=True
    )


def contact_kb():
    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text="📱 Отправить мой номер телефона", request_contact=True)],
            [KeyboardButton(text="🔄 Рассчитать заново")],
            [KeyboardButton(text="🔙 В главное меню")]
        ],
        resize_keyboard=True
    )


def build_scheme(zone: str, wall_mat: str, insulation: str, thickness: int) -> str:
    if zone == "Фасад / Стены":
        if wall_mat in ["Газобетон / Пеноблок", "Дерево / Брус"]:
            return (
                "📐 <b>Схема утепления (вентилируемый фасад):</b>\n"
                "<pre>"
                "[Помещение] -> [Стена]\n"
                f"  -> [Утеплитель {thickness} мм]\n"
                "  -> [Ветрозащитная мембрана]\n"
                "  -> [Вентзазор 30-40 мм]\n"
                "  -> [Облицовка / Сайдинг]"
                "</pre>"
            )
        return (
            "📐 <b>Схема утепления («мокрый» фасад):</b>\n"
            "<pre>"
            "[Помещение] -> [Стена]\n"
            "  -> [Клеевой состав]\n"
            f"  -> [Утеплитель {thickness} мм + дюбели]\n"
            "  -> [Армирующая сетка + базовый слой]\n"
            "  -> [Декоративная штукатурка]"
            "</pre>"
        )
    elif zone == "Кровля / Мансарда":
        return (
            "📐 <b>Схема утепления скатной кровли:</b>\n"
            "<pre>"
            "[Мансарда] -> [Отделка]\n"
            "  -> [Пароизоляционная плёнка]\n"
            f"  -> [Утеплитель {thickness} мм между стропил]\n"
            "  -> [Гидро-ветрозащитная мембрана]\n"
            "  -> [Контрбрус (вентзазор) -> Кровля]"
            "</pre>"
        )
    elif zone == "Фундамент / Цоколь":
        return (
            "📐 <b>Схема утепления фундамента / цоколя:</b>\n"
            "<pre>"
            "[Подвал] -> [Бетон / Фундамент]\n"
            "  -> [Обмазочная гидроизоляция]\n"
            f"  -> [Плиты ЭППС {thickness} мм]\n"
            "  -> [Профилированная мембрана]\n"
            "  -> [Грунт / Отделка цоколя]"
            "</pre>"
        )
    else:
        return (
            "📐 <b>Схема утепления перекрытия / пола:</b>\n"
            "<pre>"
            "[Помещение] -> [Чистовой пол]\n"
            "  -> [Пароизоляция]\n"
            f"  -> [Утеплитель {thickness} мм]\n"
            "  -> [Гидроизоляция / Черновой пол]\n"
            "  -> [Плита перекрытия / Грунт]"
            "</pre>"
        )


@dp.message(CommandStart())
@dp.message(F.text == "🔙 В главное меню")
async def cmd_start(message: types.Message, state: FSMContext):
    await state.clear()
    await message.answer(
        "👋 Здравствуйте! Я виртуальный инженер-консультант по теплоизоляции.\n\n"
        "Я помогу подобрать правильный утеплитель с учётом строительных норм (СП 50.13330.2012), "
        "рассчитаю количество упаковок и покажу схему монтажа.\n\n"
        "Выберите нужный раздел в меню ниже:",
        reply_markup=main_menu_kb()
    )


@dp.message(F.text == "📚 База знаний по утеплителям")
async def knowledge_base(message: types.Message):
    text = (
        "📖 <b>Краткий справочник по утеплителям:</b>\n\n"
        "1️⃣ <b>Базальтовая минеральная вата (λ ≈ 0,037)</b>\n"
        "• Плюсы: не горит (класс НГ), отлично пропускает пар («дышит»), хорошая звукоизоляция.\n"
        "• Где применять: стены из газобетона и дерева, вентилируемые фасады, скатные кровли.\n\n"
        "2️⃣ <b>Экструдированный пенополистирол — ЭППС (λ ≈ 0,030)</b>\n"
        "• Плюсы: не впитывает воду, выдерживает огромные нагрузки на сжатие.\n"
        "• Где применять: фундаменты, цоколи, отмостки, полы по грунту.\n"
        "• Важно: нельзя утеплять им стены из газобетона и дерева (запирает влагу!).\n\n"
        "3️⃣ <b>Пенополистирол — ППС / пенопласт (λ ≈ 0,039)</b>\n"
        "• Плюсы: низкая цена, малый вес.\n"
        "• Где применять: системы «мокрого» штукатурного фасада по кирпичу или бетону."
    )
    await message.answer(text, parse_mode="HTML")


@dp.message(F.text == "📞 Связаться с инженером")
async def contact_engineer(message: types.Message, state: FSMContext):
    await state.update_data(summary="Запрос на обратный звонок инженера (без расчёта)")
    await state.set_state(CalcStates.entering_phone)
    await message.answer(
        "Оставьте ваш номер телефона (нажмите кнопку ниже или введите вручную), "
        "и наш инженер свяжется с вами в течение 15 минут:",
        reply_markup=contact_kb()
    )


@dp.message(F.text == "🧮 Рассчитать утепление")
@dp.message(F.text == "🔄 Рассчитать заново")
async def start_calc(message: types.Message, state: FSMContext):
    await state.clear()
    await state.set_state(CalcStates.choosing_region)
    await message.answer(
        "Шаг 1 из 4. В каком регионе находится ваш объект?\n"
        "(От климата зависит рекомендуемая толщина слоя)",
        reply_markup=regions_kb()
    )


@dp.message(CalcStates.choosing_region)
async def process_region(message: types.Message, state: FSMContext):
    valid_regions = ["Москва и Центральный регион", "Север / Урал / Сибирь", "Южные регионы"]
    if message.text not in valid_regions:
        await message.answer("Пожалуйста, выберите регион с помощью кнопок ниже.")
        return

    await state.update_data(region=message.text)
    await state.set_state(CalcStates.choosing_zone)
    await message.answer(
        "Шаг 2 из 4. Какую конструкцию дома вы планируете утеплять?",
        reply_markup=zones_kb()
    )


@dp.message(CalcStates.choosing_zone)
async def process_zone(message: types.Message, state: FSMContext):
    valid_zones = ["Фасад / Стены", "Кровля / Мансарда", "Фундамент / Цоколь", "Пол / Перекрытия"]
    if message.text not in valid_zones:
        await message.answer("Пожалуйста, выберите вариант с помощью кнопок ниже.")
        return

    await state.update_data(zone=message.text)

    if message.text == "Фасад / Стены":
        await state.set_state(CalcStates.choosing_wall_material)
        await message.answer(
            "Шаг 3 из 4. Из какого материала построены стены?\n"
            "(Это нужно, чтобы подобрать материал с правильной паропроницаемостью)",
            reply_markup=wall_materials_kb()
        )
    else:
        await state.update_data(wall_material="Не применимо")
        await state.set_state(CalcStates.entering_area)
        await message.answer(
            "Шаг 3 из 3. Введите площадь утепляемой поверхности в м² (только число, например: 85):",
            reply_markup=ReplyKeyboardRemove()
        )


@dp.message(CalcStates.choosing_wall_material)
async def process_wall_mat(message: types.Message, state: FSMContext):
    valid_mats = ["Газобетон / Пеноблок", "Кирпич", "Дерево / Брус", "Бетон / Монолит"]
    if message.text not in valid_mats:
        await message.answer("Пожалуйста, выберите материал стен кнопкой ниже.")
        return

    await state.update_data(wall_material=message.text)
    await state.set_state(CalcStates.entering_area)
    await message.answer(
        "Шаг 4 из 4. Введите площадь фасада в м² (только число, например: 120):",
        reply_markup=ReplyKeyboardRemove()
    )


@dp.message(CalcStates.entering_area)
async def process_area(message: types.Message, state: FSMContext):
    try:
        area = float(message.text.replace(",", "."))
        if area <= 0 or area > 10000:
            raise ValueError
    except ValueError:
        await message.answer("⚠️ Пожалуйста, введите корректное положительное число от 1 до 10000 (например: 110).")
        return

    data = await state.get_data()
    region = data["region"]
    zone = data["zone"]
    wall_mat = data.get("wall_material", "")

    region_delta = 0
    if region == "Север / Урал / Сибирь":
        region_delta = 50
    elif region == "Южные регионы":
        region_delta = -20
        if zone == "Фасад / Стены":
            if wall_mat in ["Газобетон / Пеноблок", "Дерево / Брус"]:
                insulation = "Базальтовая минеральная вата (плотность 80–100 кг/м³)"
                base_thickness = 100
                price_mat_m3 = 4500
                price_work_m2 = 850
                pack_vol = 0.288
                dowels_per_m2 = 6
                note = "Выбран паропроницаемый материал, чтобы в стенах не скапливался конденсат."
            else:
                insulation = "Фасадный пенополистирол (ППС-16Ф) или минвата"
                base_thickness = 100
                price_mat_m3 = 3800
                price_work_m2 = 800
                pack_vol = 0.300
                dowels_per_m2 = 6
                note = "Оптимальное решение под штукатурный или вентилируемый фасад."
    elif zone == "Кровля / Мансарда":
        insulation = "Базальтовая минеральная вата (плиты 35–50 кг/м³)"
        base_thickness = 200
        price_mat_m3 = 3600
        price_work_m2 = 750
        pack_vol = 0.360
        dowels_per_m2 = 0
        note = "Для скатной кровли рекомендуется перекрёстное утепление для перекрытия мостиков холода."
    elif zone == "Фундамент / Цоколь":
        insulation = "Экструдированный пенополистирол (ЭППС)"
        base_thickness = 100
        price_mat_m3 = 6800
        price_work_m2 = 650
        pack_vol = 0.276
        dowels_per_m2 = 4
        note = "ЭППС не впитывает грунтовую влагу и не разрушается при промерзании."
    else:
        insulation = "Минеральная вата (по лагам) или ЭППС (под стяжку)"
        base_thickness = 150
        price_mat_m3 = 4200
        price_work_m2 = 600
        pack_vol = 0.300
        dowels_per_m2 = 0
        note = "Снизит теплопотери через нижнее перекрытие и уберёт эффект «холодного пола»."

    thickness_mm = max(50, base_thickness + region_delta)
    thickness_m = thickness_mm / 1000
    volume_m3 = round(area * thickness_m * 1.07, 2)
    packs_count = math.ceil(volume_m3 / pack_vol)
    dowels_count = math.ceil(area * dowels_per_m2)

    cost_materials = int(round(volume_m3 * price_mat_m3, -2))
    cost_works = int(round(area * price_work_m2, -2))
    total_cost = cost_materials + cost_works

    fasteners_line = f"🔩 <b>Дюбели-«грибки»:</b> ~{dowels_count} шт.\n" if dowels_count > 0 else ""

    summary_text = (
        f"✅ <b>Предварительный расчёт готов!</b>\n\n"
        f"🌍 <b>Регион:</b> {region}\n"
        f"🏗 <b>Конструкция:</b> {zone}\n"
        f"🧱 <b>Основание:</b> {wall_mat}\n"
        f"📐 <b>Площадь:</b> {area} м²\n"
        f"🛡 <b>Утеплитель:</b> {insulation}\n"
        f"📏 <b>Толщина слоя:</b> {thickness_mm} мм\n"
        f"📦 <b>Объём (с запасом 7%):</b> {volume_m3} м³ (<b>{packs_count} уп.</b>)\n"
        f"{fasteners_line}\n"
        f"💰 <b>Ориентировочная стоимость:</b>\n"
        f"• Материалы: ~{cost_materials:,} руб.\n"
        f"• Монтажные работы: ~{cost_works:,} руб.\n"
        f"• <b>ИТОГО: ~{total_cost:,} руб.</b>\n\n"
        f"💡 <i>Примечание: {note}</i>"
    ).replace(",", " ")

    scheme_text = build_scheme(zone, wall_mat, insulation, thickness_mm)

    await state.update_data(summary=summary_text)
    await state.set_state(CalcStates.entering_phone)

    await message.answer(summary_text, parse_mode="HTML")
    await message.answer(scheme_text, parse_mode="HTML")
    await message.answer(
        "Хотите закрепить этот расчёт и вызвать инженера на бесплатный замер? "
        "Оставьте ваш контактный телефон или сделайте новый расчёт:",
        reply_markup=contact_kb()
    )


@dp.message(CalcStates.entering_phone)
async def process_phone(message: types.Message, state: FSMContext):
    if message.contact:
        phone = message.contact.phone_number
    else:
        raw_phone = message.text or ""
        digits = re.sub(r"\D", "", raw_phone)
        if len(digits) < 10 or len(digits) > 15:
            await message.answer("⚠️ Пожалуйста, введите корректный номер телефона (например: +7 999 123-45-67) или нажмите кнопку ниже.")
            return
        phone = html.escape(raw_phone)

    data = await state.get_data()
    summary = data.get("summary", "")
    user_name = html.escape(message.from_user.full_name)
    username = f"@{message.from_user.username}" if message.from_user.username else "без username"

    lead_message = (
        f"🔥 <b>НОВАЯ ЗАЯВКА ИЗ ЧАТ-БОТА!</b>\n"
        f"👤 Клиент: {user_name} ({username})\n"
        f"📞 Телефон: <b>{phone}</b>\n\n"
        f"{summary}"
    )

    try:
        await bot.send_message(MANAGER_CHAT_ID, lead_message, parse_mode="HTML")
    except Exception as e:
        logging.error(f"Ошибка отправки заявки менеджеру: {e}")

    await state.clear()
    await message.answer(
        "🎉 <b>Спасибо! Ваша заявка принята.</b>\n"
        "Инженер получил параметры вашего объекта и свяжется с вами в ближайшее время.",
        parse_mode="HTML",
        reply_markup=main_menu_kb()
    )


import os
from aiohttp import web


async def health_check(request):
    return web.Response(text="Bot is running!")


async def main():
    app = web.Application()
    app.router.add_get("/", health_check)
    runner = web.AppRunner(app)
    await runner.setup()
    port = int(os.environ.get("PORT", 10000))
    site = web.TCPSite(runner, "0.0.0.0", port)
    await site.start()

    print("Бот запущен и готов к работе...")
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
