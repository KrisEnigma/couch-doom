/* ==========================================================================
   CouchDoom Landing Page | Interactive Logic, EN/ES i18n & Release Hydration
   ========================================================================== */

/**
 * TRAILER CONFIGURATION
 * Paste the YouTube video IDs below once the trailers are live
 * (e.g., "dQw4w9WgXcQ"). While both are empty, the hero loops a silent clip
 * with a "coming soon" badge and no play button.
 */
const TRAILER_CONFIG = {
  en: "VKtDGIHg5BQ",
  es: "T4sgS81Zzd8",
};

const REPO = "KrisEnigma/CouchDoom";
const RELEASES_LATEST_URL = `https://github.com/${REPO}/releases/latest`;
const RELEASES_API_URL = `https://api.github.com/repos/${REPO}/releases/latest`;
const RELEASE_CACHE_KEY = "couchdoom_release_cache_v1";
const RELEASE_CACHE_TTL_MS = 15 * 60 * 1000; // 15 minutes

const TRANSLATIONS = {
  en: {
    pageTitle: "CouchDoom | Frontend for Doom, Heretic, Hexen & more",
    pageDescription:
      "Open-source frontend for Doom, Heretic, Hexen & more. Full-bleed WAD art, title music, instant controller and keyboard/mouse switching, and read-only support for your existing launchers.",
    navShowcase: "Screenshots",
    navSetups: "Setups",
    navHowItWorks: "How it works",
    navDownload: "Download",
    navDownloadBtn: "Download",

    heroEyebrowDefault: "Open Source · MIT License",
    heroTagline: "Your Doom library. Built for the couch.",
    heroSub:
      "A frontend for Doom, Heretic, Hexen, and more. Full-bleed WAD art, instant controller and keyboard/mouse switching, and read-only support for your existing launchers.",
    heroDownloadPrimary: "Download Latest",
    heroDownloadWindows: "Download for Windows",
    heroDownloadMac: "Download for macOS",
    heroDownloadLinux: "Download for Linux",
    heroDownloadDeck: "Download for Steam Deck",
    heroAllPlatforms: "All platforms: Windows · macOS · Linux · Steam Deck",
    heroGithub: "View on GitHub",

    trailerPosterAlt: "CouchDoom trailer preview",
    trailerReadyBadge: "Click to play on YouTube",
    trailerReadyCaption: "Plays in privacy-enhanced mode (youtube-nocookie.com).",
    trailerPendingBadge: "Trailer coming soon",
    trailerPlayLabel: "Play trailer",

    showcaseTitle: "Screenshots",
    showcaseDesc: "Reads title art, music, READMEs, and ENDOOM straight from each WAD. Nothing to scrape or download.",
    galleryTabsAria: "Screenshot categories",
    tabAll: "All",
    tabThemes: "Themes & Art",
    tabClassic: "ENDOOM & Docs",
    tabInterface: "Interface",

    shotEviternityTitle: "Full-Bleed Title Art & Logos",
    shotEviternityDesc: "Shows each preset's title art, logo, description, Favorites, Recently Played, and playtime.",
    shotEviternityAlt: "Full-bleed title art and logos in CouchDoom",
    shotElementalismTitle: "Adaptive Color Themes",
    shotElementalismDesc: "UI accents match each WAD's artwork, or you can lock one color theme across the app.",
    shotElementalismAlt: "Adaptive green color theme in CouchDoom",
    shotCastlevaniaTitle: "Total Conversions & PK3s",
    shotCastlevaniaDesc: "Supports standalone PK3s, IPK3s, and multi-file mod load orders.",
    shotCastlevaniaAlt: "Total conversions and PK3s in CouchDoom",
    shotHereticTitle: "Beyond Doom",
    shotHereticDesc: "Works with Heretic, Hexen, Strife, Chex Quest, and other Doom-engine games.",
    shotHereticAlt: "Heretic, Hexen, and other Doom-engine games in CouchDoom",
    shotHexenTitle: "Title Music & Track Names",
    shotHexenDesc: "Plays each game's title track as you browse, at an even volume from one to the next, and shows its name and artist when known.",
    shotHexenAlt: "Hexen in CouchDoom, with the name of its title track",
    shotAttractTitle: "Attract Mode",
    shotAttractDesc: "Step away for two minutes and your library takes over: title art, logos, and music, with a wall of your own covers passing by.",
    shotAttractAlt: "Attract Mode in CouchDoom, showing a wall of title art",
    shotMeltTitle: "Doom Screen Melt",
    shotMeltDesc: "Starting a game melts the screen into its loading art, in 160 columns modeled after id Software's original f_wipe.c.",
    shotMeltAlt: "Classic Doom screen-melt transition in CouchDoom",
    shotEndoomTitle: "ANSI ENDOOM Viewer",
    shotEndoomDesc: "View each WAD's custom 80×25 DOS exit screen on a 1993-style PC monitor, right inside the app.",
    shotEndoomAlt: "ANSI ENDOOM viewer in CouchDoom",
    shotReadmeTitle: "Built-in README Viewer",
    shotReadmeDesc: "Read bundled WAD text files and credits without leaving CouchDoom.",
    shotReadmeAlt: "Built-in README viewer in CouchDoom",
    shotCategoryTitle: "Categories with Covers",
    shotCategoryDesc: "Each category shows its games' covers behind the name. Fold the ones you don't need; search still finds everything inside.",
    shotCategoryAlt: "A category in CouchDoom with its games' covers behind the name",
    shotSearchTitle: "Search by WAD or PK3",
    shotSearchDesc: "Filter large libraries by name or file using a keyboard or the built-in controller keyboard.",
    shotSearchAlt: "Search by WAD or PK3 in CouchDoom",
    shotPickerTitle: "Choose Launcher",
    shotPickerDesc: "Detects installed launchers automatically, or lets you pick a config file with a controller or drag-and-drop.",
    shotPickerAlt: "Launcher picker in CouchDoom",
    shotMenuTitle: "Fast Settings & Themes",
    shotMenuDesc: "Change colors and language (32 supported) without restarting, set the Attract Mode timer, and toggle menu sounds and title music.",
    shotMenuAlt: "Settings menu in CouchDoom",

    screensTitle: "TV, desktop, or Steam Deck",
    screensDesc:
      "Switch between controller, mouse, and keyboard on the fly. Button prompts update as soon as you press a button.",
    screenDesktopTitle: "Desktop PC",
    screenDesktopDesc:
      "Keyboard, mouse, and gamepad support on Windows, macOS, and Linux, with motion at your display's refresh rate and Alt+Enter full-screen toggle.",
    screenTvTitle: "Big Screen TV",
    screenTvDesc:
      "Full-screen layout with Xbox, DualSense, and Switch prompts. Hides while your game runs and comes back when you quit.",
    screenDeckTitle: "Steam Deck & Handhelds",
    screenDeckDesc:
      "Native Linux x64 build with a Steam Gaming Mode setup script, custom library art, and 30 FPS idle mode to save battery on handhelds and laptops.",

    setupsKicker: "Compatibility",
    setupsTitle: "Works with your existing setup",
    setupsDesc:
      "Keep managing load orders in the launcher you already use. CouchDoom reads its config file in read-only mode, or runs on its own.",
    setupLaunchersTitle: "Reads your existing launcher",
    setupLaunchersDesc:
      "CouchDoom reads presets from your existing launcher without editing or overwriting its config files.",
    setupLaunchersNote:
      "Your presets and load orders stay untouched. For portable installs, drag a config file onto the window or browse for it with a controller.",
    setupStandaloneTitle: "Or run standalone",
    setupStandaloneDesc:
      "No external launcher needed. CouchDoom lists one preset for each IWAD your source port can find, ready to play.",
    setupStandaloneNote:
      "Reads DOOMWADDIR and DOOMWADPATH, and auto-detects common installs including UZDoom, GZDoom and DoomRunner from Discover on Steam Deck.",

    howTitle: "How it works",
    howDesc:
      "Up and running in under a minute. Your existing configs stay untouched.",
    step1Title: "Download and open",
    step1Desc:
      "Download the build for your platform and open it. Ready to run right away.",
    step2Title: "Auto-detects your setup",
    step2Desc:
      "Finds your launchers, source ports, and shortcuts on first launch, or drag a config file onto the window.",
    step3Title: "Launch and return",
    step3Desc:
      "Runs the same engine and mods as your launcher, hides while you play, and comes back when you exit.",

    downloadKicker: "Download",
    downloadTitle: "Get CouchDoom",
    downloadDesc:
      "Standalone builds for every platform, with built-in updates from GitHub.",
    dlWinDesc: "Portable ZIP archive. Extract anywhere and run CouchDoom.exe.",
    dlWinBtn: "Windows x64 (.zip)",
    dlMacDesc: "Drag-to-Applications DMG for Apple Silicon and Intel Macs (macOS 10.15+).",
    dlMacArmBtn: "Apple Silicon (.dmg)",
    dlMacIntelBtn: "Intel Mac (.dmg)",
    dlLinuxDesc: "Portable tar.gz archives built for glibc 2.28+ distros.",
    dlLinuxX64Btn: "Linux x64 (.tar.gz)",
    dlLinuxArmBtn: "Linux ARM64 (.tar.gz)",
    dlDeckDesc: "Extract the Linux x64 archive in Desktop Mode, then run steam-deck/add-to-steam.sh.",
    dlDeckBtn: "Steam Deck (Linux x64)",
    dlRecommended: "Detected",
    dlFootnoteText:
      "First-launch note: CouchDoom isn't code-signed yet, so Windows SmartScreen (More info → Run anyway) or macOS Privacy & Security (Open Anyway) may prompt on first run.",
    dlAllReleases: "All releases & SHA-256 checksums",

    supportText: "CouchDoom is free. If you enjoy it, you can support it on Ko-fi.",
    supportBtn: "Donate",

    footerMadeBy: "made by",
    footerLicense: "MIT License",
    footerRepo: "GitHub",
    footerReleases: "Releases",
    footerChangelog: "Changelog",
    footerDonate: "Donate",
    footerIssues: "Issues",
    lightboxClose: "Close",
    lightboxPrev: "Previous screenshot",
    lightboxNext: "Next screenshot",
  },

  es: {
    pageTitle: "CouchDoom | Frontend para Doom, Heretic, Hexen y más",
    pageDescription:
      "Frontend de código abierto para Doom, Heretic, Hexen y más. Muestra el arte de cada WAD a pantalla completa con su música, se maneja con control, teclado o mouse y lee tus launchers sin modificarlos.",
    navShowcase: "Capturas",
    navSetups: "Compatibilidad",
    navHowItWorks: "Cómo funciona",
    navDownload: "Descargar",
    navDownloadBtn: "Descargar",

    heroEyebrowDefault: "Código abierto · Licencia MIT",
    heroTagline: "Tu biblioteca de Doom. Hecha para el sofá.",
    heroSub:
      "Un frontend para Doom, Heretic, Hexen y más. Muestra el arte de cada WAD a pantalla completa, se maneja con control, teclado o mouse y lee tus launchers sin modificarlos.",
    heroDownloadPrimary: "Descargar la última versión",
    heroDownloadWindows: "Descargar para Windows",
    heroDownloadMac: "Descargar para macOS",
    heroDownloadLinux: "Descargar para Linux",
    heroDownloadDeck: "Descargar para Steam Deck",
    heroAllPlatforms: "Todas las plataformas: Windows · macOS · Linux · Steam Deck",
    heroGithub: "Ver en GitHub",

    trailerPosterAlt: "Vista previa del tráiler de CouchDoom",
    trailerReadyBadge: "Haz clic para ver en YouTube",
    trailerReadyCaption: "Se reproduce en modo sin cookies (youtube-nocookie.com).",
    trailerPendingBadge: "Tráiler próximamente",
    trailerPlayLabel: "Reproducir tráiler",

    showcaseTitle: "Capturas",
    showcaseDesc: "Lee el arte de título, la música, el Readme y la pantalla ENDOOM directo desde cada WAD. No hay que descargar nada aparte.",
    galleryTabsAria: "Categorías de capturas",
    tabAll: "Todo",
    tabThemes: "Temas y arte",
    tabClassic: "ENDOOM y Readme",
    tabInterface: "Interfaz",

    shotEviternityTitle: "Arte a pantalla completa y logos",
    shotEviternityDesc: "Muestra la portada, el logo, la descripción, Favoritos, Jugados recientemente y el tiempo jugado de cada preset.",
    shotEviternityAlt: "Arte de título a pantalla completa y logos en CouchDoom",
    shotElementalismTitle: "Temas de color adaptativos",
    shotElementalismDesc: "Los colores de la interfaz se adaptan al arte de cada WAD, o puedes fijar un solo tema para toda la app.",
    shotElementalismAlt: "Tema de color adaptativo verde en CouchDoom",
    shotCastlevaniaTitle: "Conversiones totales y PK3",
    shotCastlevaniaDesc: "Soporta PK3, IPK3 y órdenes de carga con múltiples mods.",
    shotCastlevaniaAlt: "Conversiones totales y archivos PK3 en CouchDoom",
    shotHereticTitle: "Más allá de Doom",
    shotHereticDesc: "Funciona con Heretic, Hexen, Strife, Chex Quest y otros juegos del motor Doom.",
    shotHereticAlt: "Heretic, Hexen y otros juegos del motor Doom en CouchDoom",
    shotHexenTitle: "Música y nombre del tema",
    shotHexenDesc: "Reproduce el tema de título de cada juego al navegar, con un volumen parejo entre uno y otro, y muestra su nombre y artista cuando se conocen.",
    shotHexenAlt: "Hexen en CouchDoom, con el nombre de su tema de título",
    shotAttractTitle: "Modo demo",
    shotAttractDesc: "Déjalo dos minutos sin tocar y tu biblioteca se adueña de la pantalla con arte, logos y música. Cada cierto tiempo aparece un muro con tus portadas.",
    shotAttractAlt: "Modo demo de CouchDoom con un muro de portadas",
    shotMeltTitle: "Efecto melt clásico",
    shotMeltDesc: "Al iniciar un juego, la pantalla se derrite sobre su arte de carga, en 160 columnas basadas en el f_wipe.c original de id Software.",
    shotMeltAlt: "Transición clásica melt de Doom en CouchDoom",
    shotEndoomTitle: "Visor ANSI ENDOOM",
    shotEndoomDesc: "Ve la pantalla de salida DOS de 80×25 de cada WAD en un monitor de PC como los de 1993, sin salir de la app.",
    shotEndoomAlt: "Visor ANSI ENDOOM en CouchDoom",
    shotReadmeTitle: "Visor de Readme integrado",
    shotReadmeDesc: "Lee los archivos de texto y créditos incluidos en cada WAD sin salir de CouchDoom.",
    shotReadmeAlt: "Visor de Readme integrado en CouchDoom",
    shotCategoryTitle: "Categorías con portadas",
    shotCategoryDesc: "Cada categoría muestra las portadas de sus juegos detrás del nombre. Contrae las que no necesites: la búsqueda igual encuentra lo que hay dentro.",
    shotCategoryAlt: "Una categoría en CouchDoom con las portadas de sus juegos detrás del nombre",
    shotSearchTitle: "Búsqueda por WAD o PK3",
    shotSearchDesc: "Filtra colecciones grandes por nombre o archivo con el teclado o con el teclado en pantalla si usas control.",
    shotSearchAlt: "Búsqueda por WAD o PK3 con teclado en pantalla en CouchDoom",
    shotPickerTitle: "Elegir launcher",
    shotPickerDesc: "Detecta automáticamente los launchers instalados. También puedes buscar un archivo de configuración con el control o arrastrarlo a la ventana.",
    shotPickerAlt: "Selector de launcher en CouchDoom",
    shotMenuTitle: "Ajustes y temas rápidos",
    shotMenuDesc: "Cambia colores e idioma (32 disponibles) sin reiniciar, ajusta el tiempo del modo demo y activa o desactiva los sonidos del menú y la música.",
    shotMenuAlt: "Menú de ajustes en CouchDoom",

    screensTitle: "TV, escritorio o Steam Deck",
    screensDesc:
      "Cambia entre control, teclado y mouse cuando quieras. Los íconos se actualizan apenas presionas un botón.",
    screenDesktopTitle: "PC de escritorio",
    screenDesktopDesc:
      "Compatible con teclado, mouse y control en Windows, macOS y Linux, con animaciones a la frecuencia de tu pantalla y Alt+Enter para pantalla completa.",
    screenTvTitle: "Televisor y pantalla grande",
    screenTvDesc:
      "Interfaz a pantalla completa con íconos de Xbox, DualSense y Switch. Se oculta al abrir el juego y vuelve cuando sales.",
    screenDeckTitle: "Steam Deck y consolas portátiles",
    screenDeckDesc:
      "Compilación nativa Linux x64 con script para el Modo Juego de Steam, arte de biblioteca y modo reposo a 30 FPS para ahorrar batería en consolas portátiles y laptops.",

    setupsKicker: "Compatibilidad",
    setupsTitle: "Funciona con tu configuración actual",
    setupsDesc:
      "Sigue organizando tus presets en el launcher que ya usas. CouchDoom lee su configuración sin modificarla, o funciona por su cuenta.",
    setupLaunchersTitle: "Lee tu launcher actual",
    setupLaunchersDesc:
      "CouchDoom lee los presets de tu launcher actual sin editar ni sobrescribir sus archivos de configuración.",
    setupLaunchersNote:
      "Tus presets y órdenes de carga quedan intactos. En instalaciones portables, arrastra el archivo a la ventana o búscalo con el control.",
    setupStandaloneTitle: "O úsalo de forma independiente",
    setupStandaloneDesc:
      "No necesitas otro launcher. CouchDoom lista un preset por cada IWAD que tu source port encuentre, listo para jugar.",
    setupStandaloneNote:
      "Lee DOOMWADDIR y DOOMWADPATH, y detecta instalaciones comunes automáticamente, incluyendo UZDoom, GZDoom y DoomRunner desde Discover en Steam Deck.",

    howTitle: "Cómo funciona",
    howDesc:
      "Listo en menos de un minuto. Tus archivos de configuración quedan intactos.",
    step1Title: "Descarga y abre",
    step1Desc:
      "Descarga la versión para tu sistema y ábrela. Lista para usar al instante.",
    step2Title: "Detecta tu configuración",
    step2Desc:
      "Encuentra tus launchers, source ports y accesos directos al abrir, o arrastra un archivo a la ventana.",
    step3Title: "Lanza y vuelve",
    step3Desc:
      "Abre el mismo motor y mods de tu launcher, se oculta mientras juegas y regresa cuando sales.",

    downloadKicker: "Descarga",
    downloadTitle: "Descarga CouchDoom",
    downloadDesc:
      "Descargas independientes para cada plataforma, con actualizaciones integradas desde GitHub.",
    dlWinDesc: "Archivo ZIP portable. Descomprime donde quieras y abre CouchDoom.exe.",
    dlWinBtn: "Windows x64 (.zip)",
    dlMacDesc: "DMG listo para arrastrar a Aplicaciones en Mac Apple Silicon e Intel (macOS 10.15+).",
    dlMacArmBtn: "Apple Silicon (.dmg)",
    dlMacIntelBtn: "Mac Intel (.dmg)",
    dlLinuxDesc: "Archivos tar.gz portables compatibles con distros glibc 2.28+.",
    dlLinuxX64Btn: "Linux x64 (.tar.gz)",
    dlLinuxArmBtn: "Linux ARM64 (.tar.gz)",
    dlDeckDesc: "Descomprime el archivo Linux x64 en Modo Escritorio y ejecuta steam-deck/add-to-steam.sh.",
    dlDeckBtn: "Steam Deck (Linux x64)",
    dlRecommended: "Detectado",
    dlFootnoteText:
      "Nota de primer inicio: CouchDoom aún no está firmado digitalmente, así que Windows SmartScreen (Más información → Ejecutar de todas formas) o Privacidad y Seguridad en macOS (Abrir igualmente) pueden pedir confirmación la primera vez.",
    dlAllReleases: "Todas las versiones y checksums SHA-256",

    supportText: "CouchDoom es gratis. Si te gusta, puedes apoyarlo en Ko-fi.",
    supportBtn: "Donar",

    footerMadeBy: "creado por",
    footerLicense: "Licencia MIT",
    footerRepo: "GitHub",
    footerReleases: "Versiones",
    footerChangelog: "Novedades",
    footerDonate: "Donar",
    footerIssues: "Reportar un problema",
    lightboxClose: "Cerrar",
    lightboxPrev: "Captura anterior",
    lightboxNext: "Siguiente captura",
  },
};

let currentLang = "en";
let latestReleaseTag = "";
let resolvedAssets = {};
let detectedPlatform = "windows";
let activeLightboxIndex = -1;

function detectInitialLang() {
  const params = new URLSearchParams(window.location.search);
  const urlLang = (params.get("lang") || "").toLowerCase();
  if (urlLang === "en" || urlLang === "es") return urlLang;

  try {
    const saved = localStorage.getItem("couchdoom_lang");
    if (saved === "en" || saved === "es") return saved;
  } catch {
    // Ignore storage errors in restricted contexts
  }

  const navLang = (navigator.language || "en").toLowerCase();
  return navLang.startsWith("es") ? "es" : "en";
}

function applyLanguage(lang) {
  currentLang = lang === "es" ? "es" : "en";
  const dict = TRANSLATIONS[currentLang];

  document.documentElement.lang = currentLang;
  document.title = dict.pageTitle;
  const metaDesc = document.querySelector('meta[name="description"]');
  if (metaDesc) metaDesc.setAttribute("content", dict.pageDescription);

  document.querySelectorAll("[data-i18n]").forEach((el) => {
    const key = el.getAttribute("data-i18n");
    if (key && dict[key]) {
      el.textContent = dict[key];
    }
  });

  document.querySelectorAll("[data-i18n-aria]").forEach((el) => {
    const key = el.getAttribute("data-i18n-aria");
    if (key && dict[key]) {
      el.setAttribute("aria-label", dict[key]);
    }
  });

  document.querySelectorAll("[data-i18n-alt]").forEach((el) => {
    const key = el.getAttribute("data-i18n-alt");
    if (key && dict[key]) {
      el.setAttribute("alt", dict[key]);
    }
  });


  document.querySelectorAll("[data-lang-btn]").forEach((btn) => {
    const isSelected = btn.getAttribute("data-lang-btn") === currentLang;
    btn.setAttribute("aria-pressed", String(isSelected));
  });

  updateVersionEyebrow();
  updateHeroDownloadButton();
  renderTrailerSlot();
  refreshLightboxCaption();

  try {
    localStorage.setItem("couchdoom_lang", currentLang);
  } catch {
    // Ignore storage errors
  }
}

function updateVersionEyebrow() {
  const eyebrow = document.getElementById("hero-eyebrow-text");
  if (!eyebrow) return;
  const dict = TRANSLATIONS[currentLang];
  if (latestReleaseTag) {
    eyebrow.textContent =
      currentLang === "es"
        ? `Última versión ${latestReleaseTag} · Código abierto (MIT)`
        : `Latest Release ${latestReleaseTag} · Open Source (MIT)`;
  } else {
    eyebrow.textContent = dict.heroEyebrowDefault;
  }
}


/* ==========================================================================
   Trailer Embed Slot (a silent clip until YouTube IDs are configured)
   ========================================================================== */
function getActiveTrailerId() {
  return (TRAILER_CONFIG[currentLang] || TRAILER_CONFIG.en || "").trim();
}

function renderTrailerSlot() {
  const videoId = getActiveTrailerId();
  const dict = TRANSLATIONS[currentLang];

  const viewport = document.getElementById("trailer-viewport");
  if (!viewport) return;

  const existingIframe = viewport.querySelector("iframe");
  if (existingIframe && videoId) {
    if (existingIframe.dataset.videoId === videoId) return;
    existingIframe.dataset.videoId = videoId;
    existingIframe.src = `https://www.youtube-nocookie.com/embed/${encodeURIComponent(videoId)}?autoplay=0&rel=0`;
    return;
  }

  // A silent loop of the app in the page's language; the poster stays if motion is unwelcome or it can't load.
  const clip = document.getElementById("trailer-clip");
  if (clip && !window.matchMedia("(prefers-reduced-motion: reduce)").matches) {
    const src = `assets/clip-${currentLang}.mp4`;
    if (clip.getAttribute("src") !== src) {
      clip.src = src;
      clip.play().catch(() => {});
    }
  }

  const overlay = viewport.querySelector(".trailer-overlay");
  if (overlay) overlay.classList.toggle("is-pending", !videoId);

  const badge = document.getElementById("trailer-status-badge");
  const caption = document.getElementById("trailer-caption");
  const playBtn = document.getElementById("trailer-play-btn");
  if (!badge || !caption || !playBtn) return;

  if (!videoId) {
    badge.textContent = dict.trailerPendingBadge;
    caption.textContent = "";
    playBtn.hidden = true;
    return;
  }

  badge.textContent = dict.trailerReadyBadge;
  caption.textContent = dict.trailerReadyCaption;
  playBtn.hidden = false;
  playBtn.setAttribute("aria-label", dict.trailerPlayLabel);
}

function initTrailerSlot() {
  const viewport = document.getElementById("trailer-viewport");
  const playBtn = document.getElementById("trailer-play-btn");
  if (!viewport || !playBtn) return;

  playBtn.addEventListener("click", () => {
    const videoId = getActiveTrailerId();
    if (!videoId) return;

    const iframe = document.createElement("iframe");
    iframe.className = "trailer-iframe";
    iframe.dataset.videoId = videoId;
    iframe.src = `https://www.youtube-nocookie.com/embed/${encodeURIComponent(videoId)}?autoplay=1&rel=0`;
    iframe.title = "CouchDoom Official Trailer";
    iframe.allow =
      "accelerometer; autoplay; clipboard-write; encrypted-media; gyroscope; picture-in-picture; web-share";
    iframe.allowFullscreen = true;

    viewport.innerHTML = "";
    viewport.appendChild(iframe);
  });
}

/* ==========================================================================
   Gallery Filter Tabs & Lightbox (with Prev/Next + Keyboard Navigation)
   ========================================================================== */
function getVisibleShotCards() {
  return Array.from(document.querySelectorAll(".shot-card:not(.is-hidden)"));
}

function showLightboxAt(index) {
  const cards = getVisibleShotCards();
  const lightbox = document.getElementById("lightbox");
  const lightboxImg = document.getElementById("lightbox-img");
  const lightboxCaption = document.getElementById("lightbox-caption");
  const lightboxCounter = document.getElementById("lightbox-counter");
  if (!cards.length || !lightbox || !lightboxImg || !lightboxCaption) return;

  const wrapped = ((index % cards.length) + cards.length) % cards.length;
  activeLightboxIndex = wrapped;

  const card = cards[wrapped];
  const img = card.querySelector(".shot-trigger img");
  const title = card.querySelector(".shot-title")?.textContent || "";
  const desc = card.querySelector(".shot-desc")?.textContent || "";

  if (img) {
    lightboxImg.src = img.src;
    lightboxImg.alt = img.alt;
  }
  lightboxCaption.textContent = title && desc ? `${title}: ${desc}` : title;
  if (lightboxCounter) {
    lightboxCounter.textContent = `${wrapped + 1} / ${cards.length}`;
  }
}

function refreshLightboxCaption() {
  const lightbox = document.getElementById("lightbox");
  if (!lightbox || lightbox.hidden || activeLightboxIndex < 0) return;
  showLightboxAt(activeLightboxIndex);
}

function initGallery() {
  const grid = document.querySelector(".gallery-grid");
  const tabs = document.querySelectorAll(".tab-btn");
  const cards = document.querySelectorAll(".shot-card");

  tabs.forEach((tab) => {
    tab.addEventListener("click", () => {
      const filter = tab.getAttribute("data-filter");
      tabs.forEach((t) => t.setAttribute("aria-selected", String(t === tab)));
      grid?.classList.toggle("is-filtered", filter !== "all");

      cards.forEach((card) => {
        const cat = card.getAttribute("data-category");
        const visible = filter === "all" || cat === filter;
        card.classList.toggle("is-hidden", !visible);
      });
    });
  });

  const lightbox = document.getElementById("lightbox");
  const lightboxClose = document.getElementById("lightbox-close");
  const lightboxPrev = document.getElementById("lightbox-prev");
  const lightboxNext = document.getElementById("lightbox-next");
  if (!lightbox || !lightboxClose) return;

  const closeLightbox = () => {
    lightbox.hidden = true;
    activeLightboxIndex = -1;
    document.body.style.overflow = "";
  };

  document.querySelectorAll(".shot-trigger").forEach((btn) => {
    btn.addEventListener("click", () => {
      const card = btn.closest(".shot-card");
      const visibleCards = getVisibleShotCards();
      const idx = visibleCards.indexOf(card);
      if (idx === -1) return;

      showLightboxAt(idx);
      lightbox.hidden = false;
      document.body.style.overflow = "hidden";
      lightboxClose.focus();
    });
  });

  lightboxPrev?.addEventListener("click", () => showLightboxAt(activeLightboxIndex - 1));
  lightboxNext?.addEventListener("click", () => showLightboxAt(activeLightboxIndex + 1));
  lightboxClose.addEventListener("click", closeLightbox);

  lightbox.addEventListener("click", (e) => {
    if (e.target === lightbox) closeLightbox();
  });

  document.addEventListener("keydown", (e) => {
    if (lightbox.hidden) return;
    if (e.key === "Escape") closeLightbox();
    if (e.key === "ArrowLeft") showLightboxAt(activeLightboxIndex - 1);
    if (e.key === "ArrowRight") showLightboxAt(activeLightboxIndex + 1);
  });
}

/* ==========================================================================
   OS Detection, Direct Hero CTA & Cached GitHub Releases Hydration
   ========================================================================== */
function detectUserPlatform() {
  const ua = (navigator.userAgent || "").toLowerCase();
  const uadPlatform = (navigator.userAgentData?.platform || "").toLowerCase();

  if (/android|iphone|ipad|mobile/.test(ua)) return "";  // no build for phones: show every platform
  if (ua.includes("steamos") || ua.includes("steamdeck")) return "steamdeck";
  if (uadPlatform.includes("win") || ua.includes("windows")) return "windows";
  if (uadPlatform.includes("mac") || ua.includes("macintosh") || ua.includes("mac os")) return "macos";
  if (uadPlatform.includes("linux") || ua.includes("linux")) return "linux";
  return "windows";
}

function updateHeroDownloadButton() {
  const btn = document.getElementById("hero-download-btn");
  const label = document.getElementById("hero-download-label");
  if (!btn || !label) return;

  const dict = TRANSLATIONS[currentLang];
  const map = {
    windows: { key: "heroDownloadWindows", assetKey: "windows-x64" },
    macos: { key: "heroDownloadMac", assetKey: null }, // macOS has Apple Silicon & Intel DMGs
    linux: { key: "heroDownloadLinux", assetKey: "linux-x64" },
    steamdeck: { key: "heroDownloadDeck", assetKey: "linux-x64" },
  };

  const info = map[detectedPlatform] || { key: "heroDownloadPrimary", assetKey: null };
  label.textContent = dict[info.key];

  if (info.assetKey && resolvedAssets[info.assetKey]?.browser_download_url) {
    btn.href = resolvedAssets[info.assetKey].browser_download_url;
  } else {
    btn.href = "#download";
  }
}

function highlightPlatformCard() {
  const card = document.querySelector(`.dl-card[data-platform="${detectedPlatform}"]`);
  if (!card) return;
  card.classList.add("is-recommended");
  const badge = card.querySelector(".dl-badge");
  if (badge) {
    badge.setAttribute("data-i18n", "dlRecommended");
    badge.textContent = TRANSLATIONS[currentLang].dlRecommended;
    badge.style.background = "rgba(222, 56, 30, 0.22)";
    badge.style.color = "#ff9c8c";
  }
}

function formatBytes(bytes) {
  if (!bytes || Number.isNaN(bytes)) return "";
  const mb = bytes / (1024 * 1024);
  return `${mb.toFixed(1)} MB`;
}

function applyReleaseData(data) {
  if (!data || !Array.isArray(data.assets)) return;

  if (data.tag_name) {
    latestReleaseTag = data.tag_name;
    updateVersionEyebrow();
  }

  const matchers = {
    "windows-x64": (name) => name.endsWith("windows-x64.zip"),
    "macos-arm64": (name) => name.endsWith("macos-arm64.dmg"),
    "macos-x64": (name) => name.endsWith("macos-x64.dmg"),
    "linux-x64": (name) => name.endsWith("linux-x64.tar.gz"),
    "linux-arm64": (name) => name.endsWith("linux-arm64.tar.gz"),
  };

  resolvedAssets = {};
  for (const [key, predicate] of Object.entries(matchers)) {
    const asset = data.assets.find((a) => predicate(a.name));
    if (asset && asset.browser_download_url) {
      resolvedAssets[key] = asset;
    }
  }

  document.querySelectorAll("[data-asset-key]").forEach((link) => {
    const key = link.getAttribute("data-asset-key");
    const asset = resolvedAssets[key];
    if (!asset) return;
    link.href = asset.browser_download_url;
    const sizeEl = link.querySelector(".dl-size");
    if (sizeEl && asset.size) {
      sizeEl.textContent = formatBytes(asset.size);
    }
  });

  updateHeroDownloadButton();
}

async function hydrateLatestRelease() {
  try {
    const cachedRaw = sessionStorage.getItem(RELEASE_CACHE_KEY);
    if (cachedRaw) {
      const cached = JSON.parse(cachedRaw);
      if (cached && cached.ts && Date.now() - cached.ts < RELEASE_CACHE_TTL_MS && cached.data) {
        applyReleaseData(cached.data);
        return;
      }
    }
  } catch {
    // Ignore cache read errors
  }

  try {
    const res = await fetch(RELEASES_API_URL, {
      headers: { Accept: "application/vnd.github+json" },
    });
    if (!res.ok) return;
    const data = await res.json();
    applyReleaseData(data);

    try {
      sessionStorage.setItem(RELEASE_CACHE_KEY, JSON.stringify({ ts: Date.now(), data }));
    } catch {
      // Ignore cache write errors
    }
  } catch {
    // Fallback links already point to RELEASES_LATEST_URL
  }
}

/* ==========================================================================
   Boot
   ========================================================================== */
document.addEventListener("DOMContentLoaded", () => {
  detectedPlatform = detectUserPlatform();

  document.querySelectorAll("[data-lang-btn]").forEach((btn) => {
    btn.addEventListener("click", () => {
      applyLanguage(btn.getAttribute("data-lang-btn"));
    });
  });

  applyLanguage(detectInitialLang());
  highlightPlatformCard();
  initTrailerSlot();
  initGallery();
  hydrateLatestRelease();
});
