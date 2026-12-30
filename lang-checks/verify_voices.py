import subprocess,wave,pathlib,sys
from concurrent.futures import ThreadPoolExecutor
from array import array

base=pathlib.Path(__file__).resolve().parent
if len(sys.argv) != 2:
    raise SystemExit("Usage: python verify_voices.py path/to/VoiceBridge.exe")
exe=pathlib.Path(sys.argv[1]).resolve(strict=True)
samples = {
    "zh":"晚上好，欢迎收看国际新闻。", "zh-TW":"晚上好，歡迎收看國際新聞。", "en":"Good evening. Welcome to the world news.",
    "ja":"こんばんは。世界のニュースです。","ko":"안녕하세요, 세계 뉴스입니다.","fr":"Bonsoir et bienvenue au journal.",
    "es":"Buenas noches, bienvenidos a las noticias.", "de":"Guten Abend und willkommen zu den Nachrichten.",
    "it":"Buonasera, benvenuti al telegiornale.","pt":"Boa noite. Bem-vindos às notícias.","ru":"Добрый вечер, вы смотрите новости.",
    "ar":"مساء الخير، أهلا بكم في الأخبار", "hi":"नमस्कार, समाचार में आपका स्वागत है।", "th":"สวัสดี ยินดีต้อนรับสู่ข่าว",
    "vi":"Xin chào, chào mừng đến với bản tin.","id":"Selamat malam, selamat datang di berita dunia.","ms":"Selamat petang, selamat datang ke berita dunia.",
    "nl":"Goedenavond en welkom bij het nieuws.","pl":"Dobry wieczór, witamy w wiadomościach.","tr":"İyi akşamlar, haberlere hoş geldiniz.",
    "uk":"Добрий вечір, вітаємо у випуску новин.","el":"Καλησπέρα, καλώς ήρθατε στις ειδήσεις.","he":"ערב טוב, ברוכים הבאים לחדשות",
    "fa":"عصر بخیر، به اخبار خوش آمدید","bn":"শুভ সন্ধ্যা, সংবাদে স্বাগতম।","sv":"God kväll och välkommen till nyheterna.",
    "da":"Godaften og velkommen til nyhederne.","cs":"Dobrý večer, vítejte u zpráv.","ro":"Bună seara, bine ați venit la știri.",
    "fi":"Hyvää iltaa, tervetuloa uutisiin."
}
def run(pair):
    code,sentence=pair
    path=base/(code+".wav")
    p=subprocess.run([exe,code,"--sample",str(path),sentence],capture_output=True,timeout=25)
    if p.returncode:
        print(code,p.returncode,p.stderr[:200])
        return False
    with wave.open(str(path)) as w:
        samples=array("h",w.readframes(w.getnframes()))
        seconds=round(w.getnframes()/w.getframerate(),2)
        peak=max(map(abs,samples),default=0)
        print(code,p.stderr.decode(errors="replace").strip(),seconds,peak,flush=True)
        return peak>500 and seconds>.4
with ThreadPoolExecutor(4) as pool:
    results=list(pool.map(run,samples.items()))
    print(sum(results),"ok of",len(results))
    assert all(results)
