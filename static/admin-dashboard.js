(() => {
    const dialog = document.querySelector("[data-admin-card-dialog]");
    if (!dialog) return;

    document.querySelectorAll("[data-open-card-drawer]").forEach((button) => {
        button.addEventListener("click", () => dialog.showModal());
    });

    dialog.querySelectorAll("[data-close-card-drawer]").forEach((button) => {
        button.addEventListener("click", () => dialog.close());
    });

    document.querySelectorAll("[data-delete-match]").forEach((button) => {
        button.addEventListener("click", async () => {
            const matchId = button.dataset.deleteMatch;
            const english = document.documentElement.lang === "en";
            const confirmation = english
                ? `Are you sure you want to delete match card #${matchId}?`
                : `Yakin ingin menghapus kartu match #${matchId}?`;
            const confirmed = await window.showConfirmationDialog({
                title: { id: "Hapus kartu match?", en: "Delete this match card?" },
                message: {
                    id: `${confirmation} Tindakan ini tidak dapat dibatalkan.`,
                    en: `${confirmation} This action cannot be undone.`
                },
                confirmLabel: { id: "Hapus kartu", en: "Delete card" },
                cancelLabel: { id: "Batal", en: "Cancel" }
            });
            if (!confirmed) return;

            button.disabled = true;
            try {
                const response = await fetch(`/api/match/${encodeURIComponent(matchId)}`, { method: "DELETE" });
                if (!response.ok) throw new Error(`Penghapusan kartu gagal (${response.status}).`);
                window.location.reload();
            } catch (error) {
                console.error("Penghapusan kartu match gagal.", error);
                window.alert(english
                    ? "The match card could not be deleted. Please try again."
                    : "Kartu match tidak dapat dihapus. Silakan coba lagi.");
                button.disabled = false;
            }
        });
    });

    dialog.addEventListener("click", (event) => {
        if (event.target !== dialog) return;
        const bounds = dialog.getBoundingClientRect();
        const outside = event.clientX < bounds.left || event.clientX > bounds.right
            || event.clientY < bounds.top || event.clientY > bounds.bottom;
        if (outside) dialog.close();
    });

    const search = document.querySelector("[data-admin-match-search]");
    const scoreFilter = document.querySelector("[data-admin-score-filter]");
    const emptyState = document.querySelector("[data-admin-match-empty]");
    const rows = Array.from(document.querySelectorAll("[data-admin-match-row]"));
    if (!search || !scoreFilter || !emptyState) return;

    const filterMatches = () => {
        const query = search.value.trim().toLocaleLowerCase();
        const scoreMode = scoreFilter.value;
        let visibleCount = 0;

        rows.forEach((row) => {
            const textMatches = row.dataset.search.toLocaleLowerCase().includes(query);
            const score = Number.parseFloat(row.dataset.score);
            const scoreMatches = scoreMode === "all"
                || (scoreMode === "high" && score >= 70)
                || (scoreMode === "low" && score < 20);
            row.hidden = !(textMatches && scoreMatches);
            if (!row.hidden) visibleCount += 1;
        });

        emptyState.hidden = visibleCount > 0;
    };

    search.addEventListener("input", filterMatches);
    scoreFilter.addEventListener("change", filterMatches);
})();
