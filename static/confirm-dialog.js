(() => {
    if (typeof HTMLDialogElement === "undefined" || !HTMLDialogElement.prototype.showModal) return;

    const dialog = document.createElement("dialog");
    dialog.className = "action-confirm-dialog";
    dialog.setAttribute("aria-labelledby", "action-confirm-title");
    dialog.setAttribute("aria-describedby", "action-confirm-message");
    dialog.innerHTML = `
        <section class="action-confirm-content">
            <span class="action-confirm-symbol" aria-hidden="true">✦</span>
            <p class="action-confirm-eyebrow" data-confirm-eyebrow></p>
            <h2 id="action-confirm-title" data-confirm-title></h2>
            <p id="action-confirm-message" data-confirm-message></p>
            <div class="action-confirm-actions">
                <button class="btn btn-quiet" type="button" data-confirm-cancel></button>
                <button class="btn btn-danger" type="button" data-confirm-accept></button>
            </div>
        </section>`;
    document.body.append(dialog);

    const eyebrow = dialog.querySelector("[data-confirm-eyebrow]");
    const title = dialog.querySelector("[data-confirm-title]");
    const message = dialog.querySelector("[data-confirm-message]");
    const cancelButton = dialog.querySelector("[data-confirm-cancel]");
    const acceptButton = dialog.querySelector("[data-confirm-accept]");
    let resolveDialog;

    function close(confirmed) {
        if (dialog.open) dialog.close(confirmed ? "confirm" : "cancel");
    }

    dialog.addEventListener("close", () => {
        const resolve = resolveDialog;
        resolveDialog = undefined;
        resolve?.(dialog.returnValue === "confirm");
    });

    dialog.addEventListener("click", (event) => {
        if (event.target !== dialog) return;
        const bounds = dialog.getBoundingClientRect();
        if (
            event.clientX < bounds.left || event.clientX > bounds.right
            || event.clientY < bounds.top || event.clientY > bounds.bottom
        ) close(false);
    });

    cancelButton.addEventListener("click", () => close(false));
    acceptButton.addEventListener("click", () => close(true));

    window.showConfirmationDialog = ({ title: heading, message: details, confirmLabel, cancelLabel }) => {
        if (dialog.open || resolveDialog) return Promise.resolve(false);

        const language = document.documentElement.lang === "en" ? "en" : "id";
        const localized = (value) => typeof value === "string" ? value : value[language];
        eyebrow.textContent = language === "en" ? "A MOMENT TO BE SURE" : "PASTIKAN SEKALI LAGI";
        title.textContent = localized(heading);
        message.textContent = localized(details);
        cancelButton.textContent = localized(cancelLabel);
        acceptButton.textContent = localized(confirmLabel);
        dialog.returnValue = "";

        return new Promise((resolve) => {
            resolveDialog = resolve;
            dialog.showModal();
            cancelButton.focus();
        });
    };
})();
