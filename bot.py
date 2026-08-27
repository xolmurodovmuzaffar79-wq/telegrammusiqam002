import os
import re
import asyncio
import requests
from aiogram import Bot, Dispatcher, F, types
from aiogram.filters import CommandStart
from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton, FSInputFile
from shazamio import Shazam
import yt_dlp
from aiohttp import web

BOT_TOKEN = "8359567973:AAE0TiQ-LxpL8tpCuqPDWhUtsMhZdh4SOBs"

bot = Bot(token=BOT_TOKEN)
dp = Dispatcher()
shazam = Shazam()

user_data = {}
search_results = {}

def get_lang_keyboard():
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="🇺🇿 O'zbekcha", callback_data="lang_uz"),
                InlineKeyboardButton(text="🇷🇺 Русский", callback_data="lang_ru"),
                InlineKeyboardButton(text="🇬🇧 English", callback_data="lang_en")
            ]
        ]
    )

@dp.message(CommandStart())
async def start_cmd(message: types.Message):
    await message.answer(
        "Xush kelibsiz! Iltimos, tilni tanlang:\n"
        "Welcome! Please select a language:\n"
        "Добро пожаловать! Выберите язык:",
        reply_markup=get_lang_keyboard()
    )

@dp.callback_query(F.data.startswith("lang_"))
async def set_language(call: types.CallbackQuery):
    lang = call.data.split("_")[1]
    welcomes = {
        "uz": "Xush kelibsiz! Botdan foydalanishingiz mumkin.\nInstagram/YouTube havolasini yuboring yoki qo'shiq nomini yozing.",
        "ru": "Добро пожаловать! Вы можете использовать бота.\nОтправьте ссылку на Instagram/YouTube или введите название песни.",
        "en": "Welcome! You can use the bot.\nSend an Instagram/YouTube link or enter a song name."
    }
    await call.message.edit_text(welcomes.get(lang, welcomes["uz"]))

@dp.message(F.text)
async def handle_messages(message: types.Message):
    text = message.text
    url_pattern = re.compile(r'https?://[^\s]+')
    
    if url_pattern.search(text):
        url = url_pattern.search(text).group(0)
        user_data[message.from_user.id] = url
        
        keyboard = InlineKeyboardMarkup(
            inline_keyboard=[
                [
                    InlineKeyboardButton(text="🎬 Video (MP4)", callback_data="choice_video"),
                    InlineKeyboardButton(text="🎵 Musiqa (MP3)", callback_data="choice_audio")
                ],
                [
                    InlineKeyboardButton(text="🔍 Videodan musiqani topish (Shazam)", callback_data="choice_shazam")
                ]
            ]
        )
        await message.answer("Tanlang: Nimani yuklab olmoqchisiz?", reply_markup=keyboard)
    else:
        await search_music_list(message, text)

@dp.callback_query(F.data.startswith("choice_"))
async def handle_choice(call: types.CallbackQuery):
    choice = call.data.split("_")[1]
    user_id = call.from_user.id
    url = user_data.get(user_id)
    
    if not url:
        await call.message.edit_text("❌ Havola topilmadi. Qayta havola yuboring.")
        return

    os.makedirs('downloads', exist_ok=True)
    loop = asyncio.get_event_loop()

    if choice == "video":
        await call.message.edit_text("⏳ Video yuklanmoqda...")
        output_template = f'downloads/{user_id}_%(id)s.%(ext)s'
        
        ydl_opts = {
            'format': 'bestvideo[ext=mp4]+bestaudio[ext=m4a]/best[ext=mp4]/best',
            'outtmpl': output_template,
            'quiet': True,
        }
        
        try:
            with yt_dlp.YoutubeDL(ydl_opts) as ydl:
                info = await loop.run_in_executor(None, lambda: ydl.extract_info(url, download=True))
                file_path = ydl.prepare_filename(info)
                
            video_file = FSInputFile(file_path)
            await call.message.answer_video(video=video_file, caption="🎬 Video yuklab olindi!")
            await call.message.delete()
            if os.path.exists(file_path):
                os.remove(file_path)
        except Exception as e:
            await call.message.answer("❌ Videoni yuklab bo'mladi. Havolani tekshiring.")

    elif choice == "audio":
        await call.message.edit_text("⏳ Audio MP3 formatga o'tkazilmoqda...")
        output_template = f'downloads/{user_id}_%(id)s.%(ext)s'
        
        ydl_opts = {
            'format': 'bestaudio/best',
            'outtmpl': output_template,
            'postprocessors': [{
                'key': 'FFmpegExtractAudio',
                'preferredcodec': 'mp3',
                'preferredquality': '192',
            }],
            'quiet': True,
        }
        
        try:
            with yt_dlp.YoutubeDL(ydl_opts) as ydl:
                info = await loop.run_in_executor(None, lambda: ydl.extract_info(url, download=True))
                base_path = ydl.prepare_filename(info)
                file_path = os.path.splitext(base_path)[0] + ".mp3"
                
            audio_file = FSInputFile(file_path)
            await call.message.answer_audio(audio=audio_file, caption="🎵 Qo'shiq yuklab olindi (MP3)!")
            await call.message.delete()
            if os.path.exists(file_path):
                os.remove(file_path)
        except Exception as e:
            await call.message.answer("❌ Audioni yuklab bo'mladi.")

    elif choice == "shazam":
        await call.message.edit_text("⏳ Videodagi musiqa aniqlanmoqda...")
        await process_video_music(call.message, url)

async def process_video_music(message: types.Message, url: str):
    ydl_opts = {
        'format': 'bestaudio/best',
        'outtmpl': f'downloads/temp_{message.from_user.id}.%(ext)s',
        'quiet': True,
    }
    os.makedirs('downloads', exist_ok=True)
    
    try:
        loop = asyncio.get_event_loop()
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info = await loop.run_in_executor(None, lambda: ydl.extract_info(url, download=True))
            file_path = ydl.prepare_filename(info)
            
        out = await shazam.recognize(file_path)
        
        if os.path.exists(file_path):
            os.remove(file_path)
            
        if out.get('track'):
            title = out['track'].get('title', '')
            subtitle = out['track'].get('subtitle', '')
            query = f"{subtitle} {title}"
            await search_music_list(message, query)
        else:
            await message.answer("⚠️ Videodan musiqa aniqlanmadi.")
    except Exception as e:
        await message.answer("❌ Musiqani aniqlashda xatolik yuz berdi.")

async def search_music_list(message: types.Message, query: str):
    status_msg = await message.answer("🔍 Izlanmoqda...")
    url = f"https://itunes.apple.com/search?term={query}&entity=song&limit=10"
    
    try:
        response = requests.get(url).json()
        results = response.get('results', [])
        
        if not results:
            await status_msg.edit_text("❌ Musiqa topilmadi.")
            return

        user_id = message.from_user.id
        search_results[user_id] = results

        text_out = ""
        btn_num_row1 = []
        btn_num_row2 = []

        for idx, item in enumerate(results, 1):
            artist = item.get('artistName', 'Noma\'lum')
            track = item.get('trackName', 'Noma\'lum')
            millis = item.get('trackTimeMillis', 0)
            
            seconds = int((millis / 1000) % 60)
            minutes = int((millis / (1000 * 60)) % 60)
            time_str = f"{minutes}:{seconds:02d}"

            text_out += f"{idx}. {artist} - {track} **{time_str}**\n"

            btn = InlineKeyboardButton(text=str(idx), callback_data=f"play_{idx-1}")
            if idx <= 5:
                btn_num_row1.append(btn)
            else:
                btn_num_row2.append(btn)

        keyboard_list = []
        if btn_num_row1:
            keyboard_list.append(btn_num_row1)
        if btn_num_row2:
            keyboard_list.append(btn_num_row2)

        keyboard_list.append([InlineKeyboardButton(text="❌", callback_data="close_search")])
        reply_markup = InlineKeyboardMarkup(inline_keyboard=keyboard_list)

        await status_msg.delete()
        await message.answer(text_out, reply_markup=reply_markup, parse_mode="Markdown")

    except Exception as e:
        await status_msg.edit_text("❌ Qidiruvda xatolik yuz berdi.")

@dp.callback_query(F.data == "close_search")
async def close_search(call: types.CallbackQuery):
    await call.message.delete()

@dp.callback_query(F.data.startswith("play_"))
async def play_selected_music(call: types.CallbackQuery):
    idx = int(call.data.split("_")[1])
    user_id = call.from_user.id
    results = search_results.get(user_id)

    if not results or idx >= len(results):
        await call.answer("❌ Ma'lumot topilmadi.", show_alert=True)
        return

    item = results[idx]
    artist = item.get('artistName', 'Noma\'lum')
    track = item.get('trackName', 'Noma\'lum')
    preview_url = item.get('previewUrl')

    if preview_url:
        await call.answer(f"Yuklanmoqda: {artist} - {track}")
        await call.message.answer_audio(
            audio=preview_url,
            caption=f"🎵 **{artist}** - {track}",
            parse_mode="Markdown"
        )
    else:
        await call.answer("❌ Ushbu qo'shiqning audio fayli mavjud emas.", show_alert=True)

async def handle_ping(request):
    return web.Response(text="Bot is active")

async def main():
    port = int(os.environ.get("PORT", 10000))
    app = web.Application()
    app.router.add_get("/", handle_ping)
    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, "0.0.0.0", port)
    await site.start()
    
    print("Bot muvaffaqiyatli ishga tushdi...")
    await dp.start_polling(bot)

if __name__ == "__main__":
    asyncio.run(main())