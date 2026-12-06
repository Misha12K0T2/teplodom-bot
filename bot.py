import asyncio
import html
import logging
import math
import os
import re
from datetime import datetime
from aiohttp import web
from aiogram import Bot, Dispatcher, F, types
from aiogram.filters import Command, CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import (
    BufferedInputFile,
    KeyboardButton,
    ReplyKeyboardMarkup,
    ReplyKeyboardRemove,
)

BOT_TOKEN = "9006872862:AAFWMGDxsnSmHNZrdIcZgZNL1Wz4WKVD96A"
MANAGER_CHAT_ID = 6312176372

logging.basicConfig(level=logging.INFO)
bot = Bot(token=BOT_TOKEN)
dp = Dispatcher(storage=MemoryStorage())

# Базовые цены и тарифы (можно менять через команду /admin прямо в Telegram)
PRICES = {
    "minvata_wall": 4500.0,   # руб/м3
    "pps_wall": 3800.0,       # руб/м3
    "minvata_roof": 3600.0,   # руб/м3
    "epps_base": 6800.0,      # руб/м3
    "floor_ins": 4200.0,      # руб/м3
    "work_wall": 850.0,       # руб/м2
    "work_other": 700.0,      # руб/м2
    "tariff_gas": 1.1,        # руб/кВт*ч (магистральный газ)
    "tariff_elec": 5.5,       # руб/кВт*ч (электроотопление)
}

# Статистика работы бота
STATS = {
    "users": set(),
    "calculations": 0,
    "leads": 0,
}


class CalcStates(StatesGroup):
    choosing_region = State()
    choosing_zone = State()
    choosing_wall_material = State()
    choosing_wall_thickness = State()
    entering_area = State()
    entering_phone = State()


class AdminStates(StatesGroup):
    choosing_price_key = State()
    entering_new_price = State()


# Клавиатуры
def main_menu_kb():
    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text="🧮 Рассчитать утепление")],
            [KeyboardButton(text="📚 База знаний по утеплителям")],
            [KeyboardButton(text="📞 Связаться с инженером")],
        ],
        resize_keyboard=True,
    )


def regions_kb():
    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text="Москва и Центральный регион")],
            [KeyboardButton(text="Север / Урал / Сибирь")],
            [KeyboardButton(text="Южные регионы")],
            [KeyboardButton(text="🔙 В главное меню")],
        ],
        resize_keyboard=True,
    )


def zones_kb():
    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text="Фасад / Стены"), KeyboardButton(text="Кровля / Мансарда")],
            [KeyboardButton(text="Фундамент / Цоколь"), KeyboardButton(text="Пол / Перекрытия")],
            [KeyboardButton(text="🔙 В главное меню")],
        ],
        resize_keyboard=True,
    )


def wall_materials_kb():
    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text="Газобетон / Пеноблок"), KeyboardButton(text="Кирпич")],
            [KeyboardButton(text="Дерево / Брус"), KeyboardButton(text="Бетон / Монолит")],
            [KeyboardButton(text="🔙 В главное меню")],
        ],
        resize_keyboard=True,
    )


def wall_thickness_kb():
    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text="Тонкая (до 200 мм)")],
            [KeyboardButton(text="Средняя (250–350 мм)")],
            [KeyboardButton(text="Толстая (400 мм и более)")],
            [KeyboardButton(text="🔙 В главное меню")],
        ],
        resize_keyboard=True,
    )


def after_calc_kb():
    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text="📄 Скачать смету файлом")],
            [KeyboardButton(text="📱 Отправить мой номер телефона", request_contact=True)],
            [KeyboardButton(text="🔄 Рассчитать заново"), KeyboardButton(text="🔙 В главное меню")],
        ],
        resize_keyboard=True,
    )


def admin_kb():
    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text="📊 Обновить статистику")],
            [KeyboardButton(text="💰 Изменить цены и тарифы")],
            [KeyboardButton(text="🔙 В главное меню")],
        ],
        resize_keyboard=True,
    )


def price_keys_kb():
    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text="Минвата (стены)"), KeyboardButton(text="ППС (стены)")],
            [KeyboardButton(text="Минвата (кровля)"), KeyboardButton(text="ЭППС (фундамент)")],
            [KeyboardButton(text="Монтаж стен (м²)"), KeyboardButton(text="Тариф: Газ")],
            [KeyboardButton(text="Тариф: Электричество"), KeyboardButton(text="🔙 В главное меню")],
        ],
        resize_keyboard=True,
    )


def build_scheme(zone: str, wall_mat: str, thickness: int, plain: bool = False) -> str:
    if zone == "Фасад / Стены":
        if wall_mat in ["Газобетон / Пеноблок", "Дерево / Брус"]:
            title = "Схема утепления (вентилируемый фасад):"
            body = (
                "[Помещение] -> [Стена]\n"
                f"  -> [Утеплитель {thickness} мм]\n"
                "  -> [Ветрозащитная мембрана]\n"
                "  -> [Вентзазор 30-40 мм]\n"
                "  -> [Облицовка / Сайдинг]"
            )
        else:
            title = "Схема утепления («мокрый» фасад):"
            body = (
                "[Помещение] -> [Стена]\n"
                "  -> [Клеевой состав]\n"
                f"  -> [Утеплитель {thickness} мм + дюбели]\n"
                "  -> [Армирующая сетка + базовый слой]\n"
                "  -> [Декоративная штукатурка]"
            )
    elif zone == "Кровля / Мансарда":
        title = "Схема утепления скатной кровли:"
        body = (
            "[Мансарда] -> [Отделка]\n"
            "  -> [Пароизоляционная плёнка]\n"
            f"  -> [Утеплитель {thickness} мм между стропил]\n"
            "  -> [Гидро-ветрозащитная мембрана]\n"
            "  -> [Контрбрус (вентзазор) -> Кровля]"
        )
    elif zone == "Фундамент / Цоколь":
        title = "Схема утепления фундамента / цоколя:"
        body = (
            "[Подвал] -> [Бетон / Фундамент]\n"
            "  -> [Обмазочная гидроизоляция]\n"
            f"  -> [Плиты ЭППС {thickness} мм]\n"
            "  -> [Профилированная мембрана]\n"
            "  -> [Грунт / Отделка цоколя]"
        )
    else:
        title = "Схема утепления перекрытия / пола:"
        body = (
            "[Помещение] -> [Чистовой пол]\n"
            "  -> [Пароизоляция]\n"
            f"  -> [Утеплитель {thickness} мм]\n"
            "  -> [Гидроизоляция / Черновой пол]\n"
            "  -> [Плита перекрытия / Грунт]"
        )

    if plain:
        return f"{title}\n{body}"
    return f"📐 <b>{title}</b>\n<pre>{body}</pre>"


# Команда /start и возврат в меню
@dp.message(CommandStart())
@dp.message(F.text == "🔙 В главное меню")
async def cmd_start(message: types.Message, state: FSMContext):
    STATS["users"].add(message.from_user.id)
    await state.clear()
    await message.answer(
        "👋 Здравствуйте! Я виртуальный инженер-консультант по теплоизоляции.\n\n"
        "Я подберу утеплитель по нормам СП 50.13330.2012 с учётом толщины стен, "
        "рассчитаю количество упаковок, экономию на отоплении и сформирую смету файлом.\n\n"
        "Выберите нужный раздел в меню ниже:",
        reply_markup=main_menu_kb(),
    )


# Админ-панель (/admin)
@dp.message(Command("admin"))
@dp.message(F.text == "📊 Обновить статистику")
async def cmd_admin(message: types.Message, state: FSMContext):
    if message.from_user.id != MANAGER_CHAT_ID:
        return
    await state.clear()
    text = (
        "🔐 <b>Панель администратора ТеплоДом</b>\n\n"
        f"👥 Уникальных пользователей: <b>{len(STATS['users'])}</b>\n"
        f"🧮 Выполнено расчётов: <b>{STATS['calculations']}</b>\n"
        f"🔥 Оставлено заявок: <b>{STATS['leads']}</b>\n\n"
        "💵 <b>Текущие расценки и тарифы в базе:</b>\n"
        f"• Минвата (стены): {PRICES['minvata_wall']:g} руб/м³\n"
        f"• ППС (стены): {PRICES['pps_wall']:g} руб/м³\n"
        f"• Минвата (кровля): {PRICES['minvata_roof']:g} руб/м³\n"
        f"• ЭППС (фундамент): {PRICES['epps_base']:g} руб/м³\n"
        f"• Монтаж стен: {PRICES['work_wall']:g} руб/м²\n"
        f"• Тариф (Газ): {PRICES['tariff_gas']:g} руб/кВт·ч\n"
        f"• Тариф (Электричество): {PRICES['tariff_elec']:g} руб/кВт·ч"
    )
    await message.answer(text, parse_mode="HTML", reply_markup=admin_kb())


@dp.message(F.text == "💰 Изменить цены и тарифы")
async def admin_choose_price(message: types.Message, state: FSMContext):
    if message.from_user.id != MANAGER_CHAT_ID:
        return
    await state.set_state(AdminStates.choosing_price_key)
    await message.answer("Выберите позицию или тариф, который хотите изменить:", reply_markup=price_keys_kb())


@dp.message(AdminStates.choosing_price_key)
async def admin_enter_price(message: types.Message, state: FSMContext):
    if message.from_user.id != MANAGER_CHAT_ID:
        return
    mapping = {
        "Минвата (стены)": "minvata_wall",
        "ППС (стены)": "pps_wall",
        "Минвата (кровля)": "minvata_roof",
        "ЭППС (фундамент)": "epps_base",
        "Монтаж стен (м²)": "work_wall",
        "Тариф: Газ": "tariff_gas",
        "Тариф: Электричество": "tariff_elec",
    }
    if message.text not in mapping:
        await message.answer("Пожалуйста, выберите позицию кнопкой ниже.")
        return

    key = mapping[message.text]
    await state.update_data(price_key=key, price_title=message.text)
    await state.set_state(AdminStates.entering_new_price)
    await message.answer(
        f"Текущее значение «{message.text}»: <b>{PRICES[key]:g} руб.</b>\n"
        "Введите новое значение (можно дробное, например: 6.2 или 4800):",
        parse_mode="HTML",
        reply_markup=ReplyKeyboardRemove(),
    )


@dp.message(AdminStates.entering_new_price)
async def admin_save_price(message: types.Message, state: FSMContext):
    if message.from_user.id != MANAGER_CHAT_ID:
        return
    try:
        new_val = float(message.text.strip().replace(",", "."))
        if new_val <= 0 or new_val > 100000:
            raise ValueError
    except ValueError:
        await message.answer("⚠️ Введите корректное положительное число (например: 6.2 или 4800).")
        return

    data = await state.get_data()
    PRICES[data["price_key"]] = new_val
    await state.clear()
    await message.answer(
        f"✅ Значение для «{data['price_title']}» обновлено: <b>{new_val:g} руб.</b>",
        parse_mode="HTML",
        reply_markup=admin_kb(),
    )


# База знаний
@dp.message(F.text == "📚 База знаний по утеплителям")
async def knowledge_base(message: types.Message):
    STATS["users"].add(message.from_user.id)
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


# Прямая связь с инженером
@dp.message(F.text == "📞 Связаться с инженером")
async def contact_engineer(message: types.Message, state: FSMContext):
    STATS["users"].add(message.from_user.id)
    await state.update_data(summary="Запрос на обратный звонок инженера (без расчёта)")
    await state.set_state(CalcStates.entering_phone)
    await message.answer(
        "Оставьте ваш номер телефона (нажмите кнопку ниже или введите вручную), "
        "и наш инженер свяжется с вами в течение 15 минут:",
        reply_markup=after_calc_kb(),
    )


# Шаг 1 — Выбор региона
@dp.message(F.text == "🧮 Рассчитать утепление")
@dp.message(F.text == "🔄 Рассчитать заново")
async def start_calc(message: types.Message, state: FSMContext):
    STATS["users"].add(message.from_user.id)
    await state.clear()
    await state.set_state(CalcStates.choosing_region)
    await message.answer(
        "Шаг 1. В каком регионе находится ваш объект?\n"
        "(От климата зависит нормативное сопротивление теплопередаче)",
        reply_markup=regions_kb(),
    )


# Шаг 2 — Выбор конструкции
@dp.message(CalcStates.choosing_region)
async def process_region(message: types.Message, state: FSMContext):
    valid_regions = ["Москва и Центральный регион", "Север / Урал / Сибирь", "Южные регионы"]
    if message.text not in valid_regions:
        await message.answer("Пожалуйста, выберите регион с помощью кнопок ниже.")
        return

    await state.update_data(region=message.text)
    await state.set_state(CalcStates.choosing_zone)
    await message.answer(
        "Шаг 2. Какую конструкцию дома вы планируете утеплять?",
        reply_markup=zones_kb(),
    )


# Шаг 3 — Выбор материала стен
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
            "Шаг 3. Из какого материала построены стены?\n"
            "(Это нужно для расчёта паропроницаемости и собственного теплосопротивления стены)",
            reply_markup=wall_materials_kb(),
        )
    else:
        await state.update_data(wall_material="Не применимо", wall_thick_label="Не применимо")
        await state.set_state(CalcStates.entering_area)
        await message.answer(
            "Шаг 3. Введите площадь утепляемой поверхности в м² (только число, например: 85):",
            reply_markup=ReplyKeyboardRemove(),
        )


# Шаг 4 — Выбор толщины существующей стены
@dp.message(CalcStates.choosing_wall_material)
async def process_wall_mat(message: types.Message, state: FSMContext):
    valid_mats = ["Газобетон / Пеноблок", "Кирпич", "Дерево / Брус", "Бетон / Монолит"]
    if message.text not in valid_mats:
        await message.answer("Пожалуйста, выберите материал стен кнопкой ниже.")
        return

    await state.update_data(wall_material=message.text)
    await state.set_state(CalcStates.choosing_wall_thickness)
    await message.answer(
        "Шаг 4. Какая примерная толщина существующей стены?\n"
        "(Чем толще стена, тем меньше слой утеплителя потребуется по СП 50.13330.2012)",
        reply_markup=wall_thickness_kb(),
    )


@dp.message(CalcStates.choosing_wall_thickness)
async def process_wall_thickness(message: types.Message, state: FSMContext):
    valid_thick = ["Тонкая (до 200 мм)", "Средняя (250–350 мм)", "Толстая (400 мм и более)"]
    if message.text not in valid_thick:
        await message.answer("Пожалуйста, выберите толщину стены кнопкой ниже.")
        return

    await state.update_data(wall_thick_label=message.text)
    await state.set_state(CalcStates.entering_area)
    await message.answer(
        "Шаг 5. Введите площадь фасада в м² (только число, например: 120):",
        reply_markup=ReplyKeyboardRemove(),
    )


# Шаг 5 — Инженерный расчёт сметы, упаковок и экономии на отоплении
@dp.message(CalcStates.entering_area)
async def process_area(message: types.Message, state: FSMContext):
    try:
        area = float(message.text.replace(",", "."))
        if area <= 0 or area > 10000:
            raise ValueError
    except ValueError:
        await message.answer("⚠️ Пожалуйста, введите корректное положительное число от 1 до 10000 (например: 110).")
        return

    STATS["calculations"] += 1
    data = await state.get_data()
    region = data["region"]
    zone = data["zone"]
    wall_mat = data.get("wall_material", "")
    wall_thick_label = data.get("wall_thick_label", "Не применимо")

    # Поправка толщины (в мм) от климата и длительности отопительного сезона
    region_delta = 0
    heating_hours_factor = 1.0
    if region == "Север / Урал / Сибирь":
        region_delta = 50
        heating_hours_factor = 1.35
    elif region == "Южные регионы":
        region_delta = -20
        heating_hours_factor = 0.70

    # Поправка толщины от существующей стены (учёт теплосопротивления R0)
    wall_delta = 0
    if zone == "Фасад / Стены":
        if wall_thick_label == "Тонкая (до 200 мм)":
            wall_delta = 30
        elif wall_thick_label == "Толстая (400 мм и более)":
            wall_delta = -20
            if wall_mat == "Газобетон / Пеноблок":
                wall_delta = -30

    if zone == "Фасад / Стены":
        if wall_mat in ["Газобетон / Пеноблок", "Дерево / Брус"]:
            insulation = "Базальтовая минеральная вата (плотность 80–100 кг/м³)"
            base_thickness = 100
            price_mat_m3 = PRICES["minvata_wall"]
            price_work_m2 = PRICES["work_wall"]
            pack_vol = 0.288
            dowels_per_m2 = 6
            note = "Выбран паропроницаемый материал, чтобы в стенах не скапливался конденсат."
        else:
            insulation = "Фасадный пенополистирол (ППС-16Ф) или минвата"
            base_thickness = 100
            price_mat_m3 = PRICES["pps_wall"]
            price_work_m2 = PRICES["work_wall"]
            pack_vol = 0.300
            dowels_per_m2 = 6
            note = "Оптимальное решение под штукатурный или вентилируемый фасад."
    elif zone == "Кровля / Мансарда":
        insulation = "Базальтовая минеральная вата (плиты 35–50 кг/м³)"
        base_thickness = 200
        price_mat_m3 = PRICES["minvata_roof"]
        price_work_m2 = PRICES["work_other"]
        pack_vol = 0.360
        dowels_per_m2 = 0
        note = "Для скатной кровли рекомендуется перекрёстное утепление для перекрытия мостиков холода."
    elif zone == "Фундамент / Цоколь":
        insulation = "Экструдированный пенополистирол (ЭППС)"
        base_thickness = 100
        price_mat_m3 = PRICES["epps_base"]
        price_work_m2 = PRICES["work_other"]
        pack_vol = 0.276
        dowels_per_m2 = 4
        note = "ЭППС не впитывает грунтовую влагу и не разрушается при промерзании."
    else:
        insulation = "Минеральная вата (по лагам) или ЭППС (под стяжку)"
        base_thickness = 150
        price_mat_m3 = PRICES["floor_ins"]
        price_work_m2 = PRICES["work_other"]
        pack_vol = 0.300
        dowels_per_m2 = 0
        note = "Снизит теплопотери через нижнее перекрытие и уберёт эффект «холодного пола»."

    thickness_mm = max(50, base_thickness + region_delta + wall_delta)
    thickness_m = thickness_mm / 1000
    volume_m3 = round(area * thickness_m * 1.07, 2)
    packs_count = math.ceil(volume_m3 / pack_vol)
    dowels_count = math.ceil(area * dowels_per_m2)

    cost_materials = int(round(volume_m3 * price_mat_m3, -2))
    cost_works = int(round(area * price_work_m2, -2))
    total_cost = cost_materials + cost_works

    # Расчёт экономии на отоплении с учётом тарифов из админ-панели
    saved_kwh_year = int(round(area * 75 * heating_hours_factor * (thickness_mm / 100), -1))
    saved_rub_gas = int(round(saved_kwh_year * PRICES["tariff_gas"], -2))
    saved_rub_elec = int(round(saved_kwh_year * PRICES["tariff_elec"], -2))
    payback_elec = round(total_cost / max(1, saved_rub_elec), 1)
    payback_gas = round(total_cost / max(1, saved_rub_gas), 1)

    fasteners_line = f"🔩 <b>Дюбели-«грибки»:</b> ~{dowels_count} шт.\n" if dowels_count > 0 else ""
    wall_info = f"🧱 <b>Стена:</b> {wall_mat} ({wall_thick_label})\n" if zone == "Фасад / Стены" else ""

    summary_text = (
        f"✅ <b>Предварительный расчёт готов!</b>\n\n"
        f"🌍 <b>Регион:</b> {region}\n"
        f"🏗 <b>Конструкция:</b> {zone}\n"
        f"{wall_info}"
        f"📐 <b>Площадь:</b> {area} м²\n"
        f"🛡 <b>Утеплитель:</b> {insulation}\n"
        f"📏 <b>Толщина слоя (СП 50.13330):</b> {thickness_mm} мм\n"
        f"📦 <b>Объём (с запасом 7%):</b> {volume_m3} м³ (<b>{packs_count} уп.</b>)\n"
        f"{fasteners_line}\n"
        f"💰 <b>Ориентировочная смета:</b>\n"
        f"• Материалы: ~{cost_materials:,} руб.\n"
        f"• Монтажные работы: ~{cost_works:,} руб.\n"
        f"• <b>ИТОГО: ~{total_cost:,} руб.</b>\n\n"
        f"🔥 <b>Экономия на отоплении в год:</b>\n"
        f"• Снижение теплопотерь: ~{saved_kwh_year:,} кВт·ч/год\n"
        f"• Газ ({PRICES['tariff_gas']:g} ₽/кВт·ч): ~{saved_rub_gas:,} руб/год (окупаемость ~{payback_gas} лет)\n"
        f"• Электричество ({PRICES['tariff_elec']:g} ₽/кВт·ч): ~{saved_rub_elec:,} руб/год (окупаемость ~{payback_elec} лет)\n\n"
        f"💡 <i>Примечание: {note}</i>"
    ).replace(",", " ")

    scheme_html = build_scheme(zone, wall_mat, thickness_mm, plain=False)
    scheme_plain = build_scheme(zone, wall_mat, thickness_mm, plain=True)

    # Текст для скачиваемого файла сметы
    plain_summary = re.sub(r"<[^>]+>", "", summary_text)
    now_str = datetime.now().strftime("%d.%m.%Y %H:%M")
    file_report = (
        "====================================================\n"
        "        ТЕПЛОДОМ — ИНЖЕНЕРНЫЙ РАСЧЁТ УТЕПЛЕНИЯ      \n"
        f"        Дата формирования: {now_str}         \n"
        "====================================================\n\n"
        f"{plain_summary}\n\n"
        "----------------------------------------------------\n"
        f"{scheme_plain}\n"
        "----------------------------------------------------\n"
        "Расчёт выполнен виртуальным инженером @utepleniedoma_bot\n"
        "в соответствии с нормами СП 50.13330.2012.\n"
    )

    await state.update_data(summary=summary_text, file_report=file_report)
    await state.set_state(CalcStates.entering_phone)

    await message.answer(summary_text, parse_mode="HTML")
    await message.answer(scheme_html, parse_mode="HTML")
    await message.answer(
        "Вы можете скачать этот расчёт готовым документом или оставить телефон для вызова инженера:",
        reply_markup=after_calc_kb(),
    )


# Скачивание сметы файлом + обработка телефона в состоянии entering_phone
@dp.message(CalcStates.entering_phone, F.text == "📄 Скачать смету файлом")
async def send_estimate_file(message: types.Message, state: FSMContext):
    data = await state.get_data()
    report_text = data.get("file_report")
    if not report_text:
        await message.answer("Сначала выполните расчёт, чтобы сформировать файл сметы.")
        return

    doc = BufferedInputFile(report_text.encode("utf-8"), filename="Smeta_TeploDom.txt")
    await message.answer_document(
        document=doc,
        caption="📄 Ваша инженерная смета и схема утепления готовы! Вы можете сохранить файл или отправить его строителям.",
    )


@dp.message(CalcStates.entering_phone)
async def process_phone(message: types.Message, state: FSMContext):
    if message.contact:
        phone = message.contact.phone_number
    else:
        raw_phone = message.text or ""
        digits = re.sub(r"\D", "", raw_phone)
        if len(digits) < 10 or len(digits) > 15:
            await message.answer(
                "⚠️ Пожалуйста, введите корректный номер телефона (например: +7 999 123-45-67) "
                "или выберите действие кнопкой ниже."
            )
            return
        phone = html.escape(raw_phone)

    STATS["leads"] += 1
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
        reply_markup=main_menu_kb(),
    )


# Веб-сервер для бесплатного тарифа Render + UptimeRobot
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
