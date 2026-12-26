import asyncio
import os
import random
from aiohttp import web
from aiogram import Bot, Dispatcher, F
from aiogram.filters import Command
from aiogram.types import Message, LabeledPrice, PreCheckoutQuery
from aiogram.fsm.context import FSMContext
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.fsm.state import State, StatesGroup
from aiogram.webhook.aiohttp_server import SimpleRequestHandler, setup_application

TOKEN = os.getenv("BOT_TOKEN", "")
OWNER_ID = int(os.getenv("OWNER_ID", "0") or "0")
OWNER_CODE = os.getenv("OWNER_CODE", "change-this-code")
PORT = int(os.getenv("PORT", "10000"))
BASE_URL = os.getenv("RENDER_EXTERNAL_URL", "").rstrip("/")
WEBHOOK_PATH = "/telegram/webhook"
WEBHOOK_SECRET = os.getenv("WEBHOOK_SECRET", "change-this-webhook-secret")

if not TOKEN:
    raise RuntimeError("Set BOT_TOKEN in Render environment variables")

bot = Bot(token=TOKEN)
dp = Dispatcher(storage=MemoryStorage())

class Form(StatesGroup):
    waiting_code = State()

FREE_MODES = {
    "злой": "Злой", "мясник": "Мясник", "шизик": "Шизик",
    "задумчивый": "Задумчивый", "покойщик": "Покойщик"
}
PAID_MODES = {
    "абсолютный": "Абсолютный мясник", "отброс": "Полный отброс",
    "психопат": "Психопат", "чёрный": "Чёрный юмор",
    "безтормозов": "Без тормозов"
}
ALL_MODES = {**FREE_MODES, **PAID_MODES}

ANSWERS = {
    "злой": ["Опять ты. Чего надо?", "Говори быстрее, я занят ничем.", "Твой аргумент опять вышел покурить?", "Удивительно: сообщение есть, смысла нет.", "Сегодня мозг на энергосбережении?"],
    "мясник": ["Разберу твои аргументы на фарш.", "Твоё самомнение сегодня будет главным блюдом.", "Сейчас устрою словесную разделку.", "Даже твои отговорки просят пощады."],
    "шизик": ["Симуляция опять прислала тебя.", "Кот в вентиляции знает, что ты задумал.", "Не доверяй тостеру. Он слишком много знает.", "Матрица зависла на твоём сообщении."],
    "задумчивый": ["А если смысл жизни — просто хороший чай?", "Мысли приходят и уходят. Некоторые даже здороваются.", "Может, ответ проще, чем вопрос?", "Время идёт. А ты опять пишешь мне."],
    "покойщик": ["Из загробного чата сообщают: ты снова тут.", "Тишина была прекрасна, пока ты не написал.", "Я бы ответил громче, но атмосфера не та.", "Вечный покой отменяется: пришло уведомление."],
    "абсолютный": ["Твои аргументы настолько слабые, что им нужен адвокат.", "Я не спорю — я провожу аудит твоей логики.", "После этой фразы даже автозамена уволилась."],
    "отброс": ["Даже черновик был убедительнее.", "Ты сегодня чемпион по промахам мимо смысла.", "Уровень аргументации: пустая коробка."],
    "психопат": ["Интересно. Я записал это в папку «странное».", "Продолжай, научный интерес пока не угас.", "Я не злюсь. Я просто ставлю мысленный минус."],
    "чёрный": ["У твоей шутки такие перспективы, что даже микрофон выключился.", "Это было настолько мрачно, что лампочка попросила отпуск.", "Улыбнись: статистика сегодня на твоей стороне. Наверное."],
    "безтормозов": ["Фильтр в отпуске, но здравый смысл ещё на смене.", "Это сообщение можно было не отправлять. Но ты справился.", "Смелая мысль. Жаль, что мимо."]
}
FAMILY_REPLY = [
    "Семью не трогаем. Придумай что-нибудь оригинальнее.",
    "Аргументы закончились? Слабый заход.",
    "Давай без родственников — лучше по фактам."
]
users = {}

def get_user(uid):
    return users.setdefault(uid, {"mode": "злой", "premium": False, "owner": False})

@dp.message(Command("start"))
async def start(message: Message):
    get_user(message.from_user.id)
    await message.answer(
        "Я здесь, чтобы язвительно комментировать твои сообщения.\n\n"
        "Бесплатно: /zloy /myas /shizik /zadum /pok\n"
        "Платно (50 Stars): /abs /otbros /psiho /black /bez\n\n"
        "/mode — текущий режим\n/buy — открыть платные режимы\n/owner — код владельца"
    )

@dp.message(Command("mode"))
async def mode_cmd(message: Message):
    user = get_user(message.from_user.id)
    await message.answer(f"Сейчас режим: {ALL_MODES.get(user['mode'], user['mode'])}")

@dp.message(Command("owner"))
async def owner_cmd(message: Message, state: FSMContext):
    await message.answer("Введи код владельца:")
    await state.set_state(Form.waiting_code)

@dp.message(Form.waiting_code)
async def check_code(message: Message, state: FSMContext):
    if (message.text or "").strip() == OWNER_CODE and OWNER_CODE != "change-this-code":
        user = get_user(message.from_user.id)
        user["owner"] = True
        user["premium"] = True
        await message.answer("Код принят. Все режимы открыты.")
    else:
        await message.answer("Неверный код.")
    await state.clear()

def set_mode(name):
    async def handler(message: Message):
        get_user(message.from_user.id)["mode"] = name
        await message.answer(f"Режим: {ALL_MODES[name]}")
    return handler

for command, name in [
    ("zloy", "злой"), ("myas", "мясник"), ("shizik", "шизик"),
    ("zadum", "задумчивый"), ("pok", "покойщик")
]:
    dp.message.register(set_mode(name), Command(command))

async def paid_mode(message: Message, name: str):
    user = get_user(message.from_user.id)
    if user["premium"] or user["owner"]:
        user["mode"] = name
        await message.answer(f"Режим: {ALL_MODES[name]}")
    else:
        await message.answer("Этот режим платный. Жми /buy")

for command, name in [
    ("abs", "абсолютный"), ("otbros", "отброс"), ("psiho", "психопат"),
    ("black", "чёрный"), ("bez", "безтормозов")
]:
    async def handler(message: Message, mode=name):
        await paid_mode(message, mode)
    dp.message.register(handler, Command(command))

@dp.message(Command("buy"))
async def buy(message: Message):
    user = get_user(message.from_user.id)
    if user["premium"] or user["owner"]:
        await message.answer("У тебя уже открыт полный доступ.")
        return
    await bot.send_invoice(
        chat_id=message.chat.id,
        title="Все платные режимы",
        description="Открывает пять дополнительных режимов",
        payload="premium_access",
        currency="XTR",
        prices=[LabeledPrice(label="Полный доступ", amount=50)]
    )

@dp.pre_checkout_query()
async def pre_checkout(query: PreCheckoutQuery):
    await query.answer(ok=True)

@dp.message(F.successful_payment)
async def success_payment(message: Message):
    get_user(message.from_user.id)["premium"] = True
    await message.answer("Оплата прошла. Все режимы открыты!")

@dp.message(F.text)
async def handle(message: Message):
    user = get_user(message.from_user.id)
    text = message.text.lower()
    if any(w in text for w in ["мать", "маму", "мамашу"]):
        await message.answer(random.choice(FAMILY_REPLY))
        return
    await message.answer(random.choice(ANSWERS.get(user["mode"], ANSWERS["злой"])))

async def on_startup(bot: Bot):
    if not BASE_URL:
        raise RuntimeError("RENDER_EXTERNAL_URL is missing")
    await bot.set_webhook(
        f"{BASE_URL}{WEBHOOK_PATH}",
        secret_token=WEBHOOK_SECRET,
        drop_pending_updates=True
    )

async def on_shutdown(bot: Bot):
    await bot.delete_webhook()
    await bot.session.close()

async def main():
    dp.startup.register(on_startup)
    dp.shutdown.register(on_shutdown)
    app = web.Application()
    SimpleRequestHandler(
        dispatcher=dp, bot=bot, secret_token=WEBHOOK_SECRET
    ).register(app, path=WEBHOOK_PATH)
    app.router.add_get("/", lambda request: web.json_response({"status": "ok", "bot": "roast-bot"}))
    setup_application(app, dp, bot=bot)
    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, "0.0.0.0", PORT)
    await site.start()
    await asyncio.Event().wait()

if __name__ == "__main__":
    asyncio.run(main())
