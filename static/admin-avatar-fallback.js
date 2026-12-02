(() => {
    const showFallback = (image) => {
        const fallback = document.createElement("span");
        fallback.className = "admin-profile-avatar admin-profile-avatar-fallback";
        fallback.setAttribute("aria-hidden", "true");
        fallback.textContent = image.dataset.adminAvatarFallback || "?";
        image.replaceWith(fallback);
    };

    document.querySelectorAll("img[data-admin-avatar-fallback]").forEach((image) => {
        image.addEventListener("error", () => showFallback(image), { once: true });
        if (image.complete && image.naturalWidth === 0) showFallback(image);
    });
})();
