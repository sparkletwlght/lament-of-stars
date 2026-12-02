(() => {
    const page = document.querySelector("[data-admin-pending-page]");
    if (!page) return;

    page.querySelector("[data-refresh-pending]")?.addEventListener("click", () => {
        window.location.reload();
    });

    const search = page.querySelector("[data-search-pending]");
    const emptyState = page.querySelector("[data-no-pending-results]");
    if (!search || !emptyState) return;

    const cards = Array.from(page.querySelectorAll("[data-pending-card]"));
    search.addEventListener("input", () => {
        const query = search.value.trim().toLocaleLowerCase();
        let visibleCount = 0;
        for (const card of cards) {
            const matches = card.dataset.search.toLocaleLowerCase().includes(query);
            card.hidden = !matches;
            if (matches) visibleCount += 1;
        }
        emptyState.hidden = visibleCount > 0;
    });
})();
