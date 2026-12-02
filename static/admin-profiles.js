(() => {
    const page = document.querySelector("[data-admin-profile-page]");
    if (!page) return;

    const cards = Array.from(page.querySelectorAll("[data-profile-card]"));
    const search = page.querySelector("[data-admin-profile-search]");
    const emptySearch = page.querySelector("[data-admin-profile-empty]");

    page.querySelector("[data-admin-profile-refresh]")?.addEventListener("click", () => {
        window.location.reload();
    });

    if (search && emptySearch) {
        search.addEventListener("input", () => {
            const query = search.value.trim().toLocaleLowerCase();
            let visible = 0;
            for (const card of cards) {
                const matches = card.dataset.search.toLocaleLowerCase().includes(query);
                card.hidden = !matches;
                if (matches) visible += 1;
            }
            emptySearch.hidden = visible !== 0;
        });
    }

    const readResponse = async (response) => {
        const result = await response.json();
        if (!response.ok) throw new Error(result.error || "Permintaan admin gagal diproses.");
        return result;
    };

    const createForm = page.querySelector("[data-admin-profile-create]");
    if (createForm) {
        createForm.addEventListener("submit", async (event) => {
            event.preventDefault();
            const status = page.querySelector("[data-admin-profile-create-status]");
            status.textContent = "Menyimpan kartu profil...";
            try {
                await readResponse(await fetch(createForm.action, {
                    method: "POST",
                    body: new FormData(createForm)
                }));
                window.location.reload();
            } catch (error) {
                status.textContent = error.message;
            }
        });
    }

    for (const form of page.querySelectorAll("[data-profile-id]")) {
        form.addEventListener("submit", async (event) => {
            event.preventDefault();
            const status = form.querySelector("[data-admin-profile-status]");
            const formData = new FormData(form);
            const values = Object.fromEntries(formData.entries());
            values.is_searching = formData.has("is_searching");
            status.textContent = "Menyimpan perubahan...";
            try {
                await readResponse(await fetch(`/api/admin/profiles/${form.dataset.profileId}`, {
                    method: "PATCH",
                    headers: { "Content-Type": "application/json" },
                    body: JSON.stringify(values)
                }));
                window.location.reload();
            } catch (error) {
                status.textContent = error.message;
            }
        });
    }

    for (const button of page.querySelectorAll("[data-delete-profile]")) {
        button.addEventListener("click", async () => {
            const card = button.closest("[data-profile-card]");
            const name = button.dataset.profileName;
            const confirmed = await window.showConfirmationDialog({
                title: { id: "Hapus kartu profil?", en: "Delete this profile card?" },
                message: {
                    id: `Hapus kartu profil milik ${name}? Akun dan riwayat kecocokan tetap disimpan.`,
                    en: `Delete ${name}'s profile card? Their account and existing matches will remain.`
                },
                confirmLabel: { id: "Hapus profil", en: "Delete profile" },
                cancelLabel: { id: "Batal", en: "Cancel" }
            });
            if (!confirmed) return;

            const status = card.querySelector("[data-admin-profile-status]");
            button.disabled = true;
            if (status) status.textContent = "Menghapus kartu profil...";
            try {
                await readResponse(await fetch(`/api/admin/profiles/${button.dataset.deleteProfile}`, {
                    method: "DELETE"
                }));
                card.classList.add("is-removing");
                window.setTimeout(() => window.location.reload(), 240);
            } catch (error) {
                button.disabled = false;
                if (status) status.textContent = error.message;
            }
        });
    }
})();
