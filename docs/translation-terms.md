# Translation terms

The words CouchDoom already uses in each language, taken from `src/couch_doom/locales/*.json` and the release notes. Use them in every new interface text and release note, and check them when reviewing a translation. When a term changes, change it here and in the catalogs together.

`tests/test_translation_terms.py` compares the tables with the catalogs.

## Rules for every language

- Leave names as they are: CouchDoom, DoomRunner, ZDL, Doom Launcher, RetroDECK, UZDoom and the other ports, game titles such as DOOM II and Plutonia, ENDOOM, IWAD, WAD, and file names, extensions and arguments.
- A **preset** is a game plus its mods and options, saved in a launcher. It is not a "setting": if the word for both is the same, reword so it can't be misread.
- A **port** is the program that runs the game (UZDoom, Woof!). In details and problems the interface calls it the **engine**. Neither is a network port or a harbor.
- A **launcher** is DoomRunner, ZDL, Doom Launcher or CouchDoom, never the port.
- **Title art** is the picture on a game's title screen. In the notes, **covers** are those pictures on the Attract mode wall.
- "A folder of its own" for each preset must not read as DoomRunner's own folder. Say "a separate folder" where the possessive is unclear.
- The interface writes "Mod" with a capital. The notes use the plural in lower case, or the usual form in the language.
- Address the player the same way everywhere. The tables say how.

## Terms

| Code | Preset | Launcher | Engine | Attract mode | Title music | Title art | Address |
|---|---|---|---|---|---|---|---|
| es | preset | launcher | motor | Modo demo | Música del título | arte de título | tú, neutral Latin American |
| ca | predefinit | llançador | motor | Mode presentació | Música de títol | imatge de títol | tu |
| fr | preset | lanceur | moteur | Mode démo | Musique du titre | art de titre | vous |
| it | preset | launcher | motore | Modalità demo | Musica del titolo | immagine del titolo | tu |
| pt_BR | preset | launcher | motor | Modo demo | Música do título | arte de título | você |
| ro | preset | launcher | motor | Mod prezentare | Muzică de titlu | imagine de titlu | tu |
| de | Preset | Launcher | Engine | Attract-Modus | Titelmusik | Titelbild | du |
| nl | preset | launcher | engine | Presentatiemodus | Titelmuziek | titelafbeelding | je |
| da | preset | startprogram | motor | Demotilstand | Titelmusik | titelgrafik | du |
| nb | forhåndsinnstilling | startprogram | motor | Visningsmodus | Tittelmusikk | tittelbilde | du |
| sv | förval | startprogram | motor | Visningsläge | Titelmusik | titelbild | du |
| fi | esiasetus | käynnistin | moottori | Esittelytila | Alkumusiikki | otsikkokuva | sinä |
| hu | profil | indító | motor | Bemutató mód | Címzene | címkép | te |
| tr | önayar | başlatıcı | motor | Demo modu | Başlık müziği | başlık görseli | sen |
| el | προεπιλογή | εκκινητής | μηχανή | Λειτουργία επίδειξης | Μουσική τίτλου | εικόνα τίτλου | εσείς |
| ru | пресет | лаунчер | движок | Режим заставки | Заглавная музыка | заглавная графика | вы |
| uk | пресет | лаунчер | рушій | Режим заставки | Титульна музика | титульна графіка | ви |
| bg | пресет | лаунчер | енджин | Демо режим | Заглавна музика | заглавно изображение | вие |
| pl | preset | launcher | silnik | Tryb pokazu | Muzyka tytułowa | grafika tytułowa | ty (Twój, capitalized) |
| cs | předvolba | spouštěč | engine | Režim ukázky | Titulní hudba | titulní obrazovka | vy |
| sk | predvoľba | spúšťač | engine | Režim ukážky | Titulná hudba | titulný obrázok | vy |
| sl | prednastavitev | zaganjalnik | pogon | Predstavitveni način | Naslovna glasba | naslovna slika | ti |
| hr | profil | pokretač | pogon | Demo način | Glazba naslova | naslovna slika | ti |
| ja | プリセット | ランチャー | エンジン | デモモード | タイトル音楽 | タイトルアート | です・ます |
| ko | 프리셋 | 런처 | 엔진 | 데모 모드 | 타이틀 음악 | 타이틀 아트 | -요 / -니다 |
| zh_CN | 预设 | 启动器 | 引擎 | 展示模式 | 标题音乐 | 标题画面 | 你 |
| zh_TW | 預設 | 啟動器 | 引擎 | 展示模式 | 標題音樂 | 標題畫面 | 你 |
| th | พรีเซ็ต | ลันเชอร์ | เอนจิน | โหมดแสดงตัวอย่าง | เพลงหน้าไตเติล | ภาพไตเติล | คุณ |
| vi | preset | trình khởi chạy | engine | Chế độ trình diễn | Nhạc tiêu đề | ảnh tiêu đề | bạn |
| id | preset | launcher | engine | Mode demo | Musik layar judul | gambar judul | Anda |
| ar | إعداد مسبق | مشغّل | محرّك | وضع الاستعراض | موسيقى شاشة العنوان | صورة العنوان | masculine singular |

"Port" stays "port" in the Latin alphabet, except for Finnish "portti", and is written порт in ru, uk and bg, 移植版 in zh_CN and zh_TW, ポート in ja, 포트 in ko, พอร์ต in th and منفذ in ar.

## Easy to get wrong

These have tripped up earlier translations:

- **Who does what.** In "presets from the Windows version of DoomRunner, run with Proton", it's DoomRunner that runs with Proton, not the presets. If your language leaves that unclear, split the sentence.
- **Leaving out the object.** "CouchDoom now starts them" is about the presets. In Japanese, Korean or Thai it's natural to drop "them", but then it sounds like CouchDoom itself is starting. Say "the presets" again.
- **"This port".** "Install this port for your system" means the same port, in the version for your system. It doesn't mean any port that works there.
- **"Missing" files.** CouchDoom couldn't find them. They weren't lost or deleted.
- **System messages.** Keep messages like "Permission denied" in English, because that's what the player sees on screen.
- **The Mac app switcher (Cmd+Tab).** Use the name your Mac shows. So far we use アプリスイッチャー in Japanese, App 切换器 and App 切換器 in Chinese, seletor de apps in Brazilian Portuguese and appkiezer in Dutch. If your Mac says something else, go with that.

## Known exceptions

- **hu:** parts of the interface and older notes still call a preset "beállítás", which also means "setting". Use "profil" in new texts and move the old ones over when they are next edited.

## Reviewing

Before a release, someone other than the translator reads every new text in each language against the English source, this page and the language's own catalog. They look for lost or changed meaning, these terms, the form of address, and phrases that can be misread.
