(() => {
    const themeNames = {
        gold: { id: "Emas Surgawi", en: "Celestial Gold" },
        silver: { id: "Perak Rembulan", en: "Moonlight Silver" },
        crimson: { id: "Takdir Merah", en: "Crimson Fate" }
    };
    const themeColors = {
        gold: "#2e1028",
        silver: "#101827",
        crimson: "#240815"
    };
    const themeOrder = Object.keys(themeNames);
    const themeButtons = document.querySelectorAll("[data-theme-choice]");
    const themeToggle = document.querySelector("[data-theme-toggle]");
    const storageKey = "amourFatalColorTheme";

    if (!document.body || (themeButtons.length === 0 && !themeToggle)) return;

    function isSupportedTheme(theme) {
        return Object.prototype.hasOwnProperty.call(themeNames, theme);
    }

    function updateThemeTitle() {
        if (!themeToggle) return;
        const theme = themeToggle.dataset.currentTheme;
        if (!isSupportedTheme(theme)) return;
        const language = document.documentElement.lang === "en" ? "en" : "id";
        themeToggle.title = themeNames[theme][language];
    }

    function applyTheme(theme, persist = false) {
        if (!isSupportedTheme(theme)) return;

        document.body.dataset.colorTheme = theme;
        const themeColorMeta = document.querySelector('meta[name="theme-color"]');
        if (themeColorMeta) themeColorMeta.content = themeColors[theme];
        themeButtons.forEach(button => {
            button.setAttribute("aria-pressed", String(button.dataset.themeChoice === theme));
        });
        if (themeToggle) {
            themeToggle.dataset.currentTheme = theme;
            updateThemeTitle();
        }

        if (persist) {
            try {
                localStorage.setItem(storageKey, theme);
            } catch (error) {
                console.warn("Pilihan tema tidak dapat disimpan di browser ini.", error);
            }
        }
    }

    let initialTheme = "gold";
    try {
        const savedTheme = localStorage.getItem(storageKey);
        if (isSupportedTheme(savedTheme)) initialTheme = savedTheme;
    } catch (error) {
        console.warn("Pilihan tema tersimpan tidak dapat dibaca di browser ini.", error);
    }
    applyTheme(initialTheme);
    window.addEventListener("app-language-change", updateThemeTitle);

    themeButtons.forEach(button => {
        button.addEventListener("click", () => {
            const theme = button.dataset.themeChoice;
            applyTheme(theme, true);
        });
    });

    if (themeToggle) {
        themeToggle.addEventListener("click", () => {
            const currentIndex = themeOrder.indexOf(document.body.dataset.colorTheme);
            const nextTheme = themeOrder[(currentIndex + 1) % themeOrder.length];
            applyTheme(nextTheme, true);
        });
    }
})();
