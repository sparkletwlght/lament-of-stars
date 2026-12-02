function confirmFixedMatch(partner) {
    return window.showConfirmationDialog({
        title: { id: "Jadikan koneksi ini Fixed?", en: "Make this connection Fixed?" },
        message: {
            id: `Yakin ingin menjadikan koneksi dengan ${partner} sebagai Fixed Match? Masa Trial akan berakhir dan riwayat chat tetap tersimpan selama koneksi aktif.`,
            en: `Make your connection with ${partner} a Fixed Match? The Trial will end, and chat history will remain available while the connection is active.`
        },
        confirmLabel: { id: "Jadikan Fixed", en: "Make Fixed" },
        cancelLabel: { id: "Lanjut Trial", en: "Keep Trial" }
    });
}

function confirmContactSharing() {
    return window.showConfirmationDialog({
        title: { id: "Setujui berbagi kontak?", en: "Agree to share contact details?" },
        message: {
            id: "Email kontak hanya akan dibuka setelah kamu dan pasangan sama-sama menyetujui.",
            en: "Contact emails will only be revealed after both you and your match agree."
        },
        confirmLabel: { id: "Setujui berbagi", en: "Agree to share" },
        cancelLabel: { id: "Nanti saja", en: "Not now" }
    });
}

function amourApp(initialSlots, initialProfile = {}) {
    return {
        preview: {
            nama: initialProfile.nama || '',
            tgl: initialProfile.tanggal_lahir || '',
            mbti: initialProfile.mbti || 'INFJ',
            goldar: initialProfile.golongan_darah || 'A',
            hobi: initialProfile.hobi || '',
            ekspektasi: initialProfile.ekspektasi || '',
            photoUrl: initialProfile.foto_filename ? `/static/uploads/${initialProfile.foto_filename}` : ''
        },
        slotsCount: initialSlots,
        isSubmitting: false,
        activeTab: 'trial',

        chatOpen: false,
        activeMatch: { id: null, user: '', partner: '', mbti: '', goldar: '', score: 0, connectionType: 'trial', hasAccount: false },
        messages: [],
        newMessage: '',
        chatError: '',
        actionError: '',
        contactMessage: '',
        contactEmail: '',

        lifePathNumber(dateValue) {
            const digits = String(dateValue || '').replace(/\D/g, '');
            if (digits.length !== 8) return '—';

            let total = digits.split('').reduce((sum, digit) => sum + Number(digit), 0);
            while (total > 9 && ![11, 22, 33].includes(total)) {
                total = String(total).split('').reduce((sum, digit) => sum + Number(digit), 0);
            }
            return total;
        },

        zodiacSign(dateValue) {
            const parts = String(dateValue || '').match(/\d+/g) || [];
            if (parts.length < 3) return 'Zodiak';

            const [day, month] = parts[0].length === 4
                ? [Number(parts[2]), Number(parts[1])]
                : [Number(parts[0]), Number(parts[1])];
            if (!day || month < 1 || month > 12) return 'Zodiak';

            if ((month === 3 && day >= 21) || (month === 4 && day <= 19)) return 'Aries';
            if ((month === 4 && day >= 20) || (month === 5 && day <= 20)) return 'Taurus';
            if ((month === 5 && day >= 21) || (month === 6 && day <= 20)) return 'Gemini';
            if ((month === 6 && day >= 21) || (month === 7 && day <= 22)) return 'Cancer';
            if ((month === 7 && day >= 23) || (month === 8 && day <= 22)) return 'Leo';
            if ((month === 8 && day >= 23) || (month === 9 && day <= 22)) return 'Virgo';
            if ((month === 9 && day >= 23) || (month === 10 && day <= 22)) return 'Libra';
            if ((month === 10 && day >= 23) || (month === 11 && day <= 21)) return 'Scorpio';
            if ((month === 11 && day >= 22) || (month === 12 && day <= 21)) return 'Sagittarius';
            if ((month === 12 && day >= 22) || (month === 1 && day <= 19)) return 'Capricorn';
            if ((month === 1 && day >= 20) || (month === 2 && day <= 18)) return 'Aquarius';
            return 'Pisces';
        },

        formatBirthDate(event) {
            const input = event.target;
            const value = input.value;
            const caret = input.selectionStart ?? value.length;
            const digitsBeforeCaret = value.slice(0, caret).replace(/\D/g, '').length;
            const digits = value.replace(/\D/g, '').slice(0, 8);

            if (digits.length > 4) {
                input.value = `${digits.slice(0, 2)}-${digits.slice(2, 4)}-${digits.slice(4)}`;
            } else if (digits.length > 2) {
                input.value = `${digits.slice(0, 2)}-${digits.slice(2)}`;
            } else {
                input.value = digits;
            }

            let nextCaret = 0;
            let countedDigits = 0;
            while (nextCaret < input.value.length && countedDigits < digitsBeforeCaret) {
                if (/\d/.test(input.value[nextCaret])) countedDigits++;
                nextCaret++;
            }
            input.setSelectionRange(nextCaret, nextCaret);
            this.preview.tgl = input.value;
        },

        handlePhotoUpload(event) {
            const file = event.target.files[0];
            if (file) this.preview.photoUrl = URL.createObjectURL(file);
        },

        async openChat(id, user, partner, mbti, goldar, score, connectionType = 'trial', hasAccount = false) {
            this.activeMatch = { id, user, partner, mbti, goldar, score, connectionType, hasAccount };
            this.messages = [];
            this.chatError = '';
            this.contactMessage = '';
            this.contactEmail = '';
            this.chatOpen = true;

            try {
                const res = await fetch(`/api/chat/${id}`);
                const data = await res.json();
                if (!res.ok) throw new Error(data.error || 'Riwayat chat gagal dimuat.');
                this.messages = data.messages;
            } catch (error) {
                this.chatError = error.message;
            }
        },

        async sendMessage() {
            if (!this.newMessage.trim()) return;
            const text = this.newMessage;
            this.chatError = '';
            try {
                const res = await fetch(`/api/chat/${this.activeMatch.id}`, {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({ message: text })
                });
                const data = await res.json();
                if (!res.ok) throw new Error(data.error || 'Pesan gagal dikirim.');
                this.messages.push({ sender_role: 'me', message: text, time: data.time });
                if (data.reply) {
                    this.messages.push({ sender_role: 'partner', message: data.reply, time: data.time });
                }
                this.newMessage = '';
            } catch (error) {
                this.chatError = error.message;
            }
        },

        async deleteMatch(id) {
            const res = await fetch(`/api/match/${id}`, { method: 'DELETE' });
            const data = await res.json().catch(() => ({}));
            if (!res.ok) throw new Error(data.error || 'Koneksi gagal dihapus.');
            this.slotsCount = Math.max(0, this.slotsCount - 1);
        },

        async promoteMatch(id) {
            if (!await confirmFixedMatch(this.activeMatch.partner)) return;
            this.actionError = '';
            try {
                const res = await fetch(`/api/match/${id}/promote`, { method: 'POST' });
                const data = await res.json().catch(() => ({}));
                if (!res.ok) throw new Error(data.error || 'Trial Match gagal dipromosikan.');
                window.location.reload();
            } catch (error) {
                this.actionError = error.message;
                this.chatError = error.message;
            }
        },

        async shareContact(id) {
            if (!await confirmContactSharing()) return;
            this.contactMessage = '';
            this.contactEmail = '';
            try {
                const res = await fetch(`/api/match/${id}/contact`, { method: 'POST' });
                const data = await res.json().catch(() => ({}));
                if (!res.ok) throw new Error(data.error || 'Kontak belum dapat dibagikan.');
                this.contactMessage = data.message;
                this.contactEmail = data.contact_email || '';
            } catch (error) {
                this.contactMessage = error.message;
            }
        },

        async removeConnection(id, partner, chatContext = true) {
            const confirmed = await window.showConfirmationDialog({
                title: { id: "Hapus koneksi ini?", en: "Remove this connection?" },
                message: chatContext
                    ? {
                        id: `Yakin ingin menghapus koneksi dengan ${partner}? Riwayat chat pada koneksi ini juga akan dihapus.`,
                        en: `Are you sure you want to remove the connection with ${partner}? Its chat history will also be deleted.`
                    }
                    : {
                        id: `Yakin ingin menghapus koneksi dengan ${partner}?`,
                        en: `Are you sure you want to remove the connection with ${partner}?`
                    },
                confirmLabel: { id: "Hapus koneksi", en: "Remove connection" },
                cancelLabel: { id: "Pertahankan", en: "Keep it" }
            });
            if (!confirmed) return;
            this.actionError = '';
            try {
                await this.deleteMatch(id);
                window.location.reload();
            } catch (error) {
                this.actionError = error.message;
                this.chatError = error.message;
            }
        },

        async rejectFromModal() {
            await this.removeConnection(this.activeMatch.id, this.activeMatch.partner);
        }
    };
}

function initVanillaChatFallback() {
    const room = document.querySelector("[data-chat-room]");
    const form = document.querySelector("#chat-room-form");
    const messagesElement = document.querySelector("#chat-messages");
    const errorElement = document.querySelector("#chat-room-error");
    const input = document.querySelector("#chat-room-input");
    if (!room || !form || !messagesElement || !errorElement || !input) return;

    let activeChat = null;
    let countdownTimer = null;

    function showError(message = "") {
        errorElement.textContent = message;
        errorElement.style.display = message ? "block" : "none";
    }

    function setDisplay(selector, visible) {
        const element = document.querySelector(selector);
        if (element) element.style.display = visible ? "" : "none";
    }

    function renderMessages(messages) {
        messagesElement.replaceChildren();
        if (!messages.length) {
            const hint = document.createElement("p");
            hint.className = "chat-empty-hint";
            hint.textContent = "Percakapan kalian dimulai di sini. Kirim sapaan pertama—tak perlu sempurna, cukup tulus.";
            messagesElement.appendChild(hint);
            return;
        }

        messages.forEach((message) => {
            const bubble = document.createElement("div");
            bubble.className = `chat-bubble ${message.sender_role === "me" ? "me" : "partner"}`;
            const text = document.createElement("p");
            text.textContent = message.message;
            const time = document.createElement("small");
            time.textContent = message.time || "";
            bubble.append(text, time);
            messagesElement.appendChild(bubble);
        });
        messagesElement.scrollTop = messagesElement.scrollHeight;
    }

    function updateStatus() {
        const status = document.querySelector("#chat-room-status");
        if (!status || !activeChat) return;
        if (activeChat.type !== "trial") {
            status.textContent = "✦ Fixed Match · Koneksi tetap";
            return;
        }

        const expiresAt = Date.parse(activeChat.expiresAt);
        if (!Number.isFinite(expiresAt)) {
            status.textContent = "Trial Match · 24 jam";
            return;
        }
        const remaining = Math.max(0, expiresAt - Date.now());
        const hours = String(Math.floor(remaining / 3600000)).padStart(2, "0");
        const minutes = String(Math.floor((remaining % 3600000) / 60000)).padStart(2, "0");
        const seconds = String(Math.floor((remaining % 60000) / 1000)).padStart(2, "0");
        status.textContent = remaining
            ? `Trial Match · ${hours}:${minutes}:${seconds} tersisa`
            : "Trial Match · Waktu koneksi telah berakhir";
    }

    function closeRoom() {
        room.style.display = "none";
        room.setAttribute("aria-hidden", "true");
        document.body.style.overflow = "";
        activeChat = null;
        window.clearInterval(countdownTimer);
        countdownTimer = null;
    }

    async function openRoom(button) {
        activeChat = {
            id: button.dataset.chatId,
            partner: button.dataset.chatPartner || "Koneksi",
            type: button.dataset.chatType || "trial",
            expiresAt: button.dataset.chatExpires || "",
            hasAccount: button.dataset.chatHasAccount === "true",
            messages: []
        };
        document.querySelector("#chat-room-partner").textContent = activeChat.partner;
        document.querySelector("#chat-room-mbti").textContent = button.dataset.chatMbti || "—";
        document.querySelector("#chat-room-goldar").textContent = button.dataset.chatGoldar || "—";
        document.querySelector("#chat-room-score").textContent = button.dataset.chatScore || "—";
        setDisplay("#chat-room-promote", activeChat.type === "trial");
        setDisplay("#chat-room-contact", activeChat.type === "fixed" && activeChat.hasAccount);
        setDisplay("#chat-room-contact-unavailable", activeChat.type === "fixed" && !activeChat.hasAccount);
        setDisplay("#chat-room-trial-note", activeChat.type === "trial");
        setDisplay("#chat-room-fixed-note", activeChat.type === "fixed" && activeChat.hasAccount);
        setDisplay("#chat-room-contact-unavailable-note", activeChat.type === "fixed" && !activeChat.hasAccount);
        setDisplay("#chat-room-contact-status", false);
        setDisplay("#chat-room-contact-email", false);
        showError();
        room.style.display = "flex";
        room.setAttribute("aria-hidden", "false");
        document.body.style.overflow = "hidden";
        messagesElement.replaceChildren();
        updateStatus();
        window.clearInterval(countdownTimer);
        countdownTimer = window.setInterval(updateStatus, 1000);
        input.focus();

        try {
            const openedChat = activeChat;
            const response = await fetch(`/api/chat/${encodeURIComponent(openedChat.id)}`);
            const data = await response.json();
            if (!response.ok) throw new Error(data.error || "Riwayat chat gagal dimuat.");
            if (activeChat !== openedChat) return;
            openedChat.messages = data.messages || [];
            renderMessages(openedChat.messages);
        } catch (error) {
            showError(error.message);
        }
    }

    document.addEventListener("click", async (event) => {
        const closeButton = event.target.closest("[data-close-chat]");
        if (closeButton) {
            event.preventDefault();
            event.stopImmediatePropagation();
            closeRoom();
            return;
        }
        if (event.target === room) {
            event.preventDefault();
            event.stopImmediatePropagation();
            closeRoom();
            return;
        }
        const trigger = event.target.closest("[data-chat-trigger]");
        if (trigger) {
            event.preventDefault();
            event.stopImmediatePropagation();
            openRoom(trigger);
            return;
        }

        const action = event.target.closest("[data-chat-action]");
        if (!action || !activeChat) return;
        event.preventDefault();
        event.stopImmediatePropagation();

        if (action.dataset.chatAction === "promote") {
            if (!await confirmFixedMatch(activeChat.partner)) return;
            fetch(`/api/match/${encodeURIComponent(activeChat.id)}/promote`, { method: "POST" })
                .then(async (response) => {
                    const data = await response.json();
                    if (!response.ok) throw new Error(data.error || "Trial Match gagal dipromosikan.");
                    window.location.reload();
                })
                .catch((error) => showError(error.message));
        } else if (action.dataset.chatAction === "contact") {
            if (!await confirmContactSharing()) return;
            fetch(`/api/match/${encodeURIComponent(activeChat.id)}/contact`, { method: "POST" })
                .then(async (response) => {
                    const data = await response.json();
                    if (!response.ok) throw new Error(data.error || "Kontak belum dapat dibagikan.");
                    const status = document.querySelector("#chat-room-contact-status");
                    const email = document.querySelector("#chat-room-contact-email");
                    status.textContent = data.message;
                    email.textContent = data.contact_email || "";
                    status.style.display = data.message ? "" : "none";
                    email.style.display = data.contact_email ? "" : "none";
                })
                .catch((error) => showError(error.message));
        } else if (action.dataset.chatAction === "remove") {
            const confirmed = await window.showConfirmationDialog({
                title: { id: "Hapus koneksi ini?", en: "Remove this connection?" },
                message: {
                    id: `Yakin ingin menghapus koneksi dengan ${activeChat.partner}? Riwayat chat pada koneksi ini juga akan dihapus.`,
                    en: `Are you sure you want to remove the connection with ${activeChat.partner}? Its chat history will also be deleted.`
                },
                confirmLabel: { id: "Hapus koneksi", en: "Remove connection" },
                cancelLabel: { id: "Pertahankan", en: "Keep it" }
            });
            if (!confirmed) return;
            fetch(`/api/match/${encodeURIComponent(activeChat.id)}`, { method: "DELETE" })
                .then(async (response) => {
                    const data = await response.json();
                    if (!response.ok) throw new Error(data.error || "Koneksi gagal dihapus.");
                    window.location.reload();
                })
                .catch((error) => showError(error.message));
        }
    }, true);

    document.addEventListener("keydown", (event) => {
        if (event.key !== "Escape" || !activeChat) return;
        event.stopImmediatePropagation();
        closeRoom();
    }, true);

    form.addEventListener("submit", async (event) => {
        event.preventDefault();
        event.stopImmediatePropagation();
        if (!activeChat || !input.value.trim()) return;

        const text = input.value.trim();
        const submitButton = form.querySelector('button[type="submit"]');
        submitButton.disabled = true;
        showError();
        try {
            const response = await fetch(`/api/chat/${encodeURIComponent(activeChat.id)}`, {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({ message: text })
            });
            const data = await response.json();
            if (!response.ok) throw new Error(data.error || "Pesan gagal dikirim.");
            activeChat.messages = activeChat.messages || [];
            activeChat.messages.push({ sender_role: "me", message: text, time: data.time });
            if (data.reply) {
                activeChat.messages.push({ sender_role: "partner", message: data.reply, time: data.time });
            }
            input.value = "";
            renderMessages(activeChat.messages);
        } catch (error) {
            showError(error.message);
        } finally {
            submitButton.disabled = false;
            input.focus();
        }
    }, true);
}

initVanillaChatFallback();

// Efek Visual Atmosfer (Hujan Tipis saat Sepi vs Bintang Berkelip saat Takdir Terhubung)
document.addEventListener("DOMContentLoaded", () => {
    const atmosphere = document.body.getAttribute("data-atmosphere");

    if (atmosphere === "rain") {
        // Rintik hujan tipis untuk nuansa hopeless romantic yang sedang menunggu
        for (let i = 0; i < 45; i++) {
            const drop = document.createElement("div");
            drop.className = "raindrop";
            drop.style.left = Math.random() * 100 + "vw";
            drop.style.animationDuration = (Math.random() * 0.8 + 0.7) + "s";
            drop.style.animationDelay = (Math.random() * 2) + "s";
            document.body.appendChild(drop);
        }
    } else if (atmosphere === "starry") {
        // Taburan bintang takdir
        for (let i = 0; i < 55; i++) {
            const star = document.createElement("div");
            star.className = "star-dot";
            star.style.left = Math.random() * 100 + "vw";
            star.style.top = Math.random() * 100 + "vh";
            star.style.animationDelay = (Math.random() * 3) + "s";
            document.body.appendChild(star);
        }
    }

    // Countdown Timer 24 Jam
    const timers = document.querySelectorAll(".live-timer");
    setInterval(() => {
        const now = new Date();
        timers.forEach(timer => {
            const expiresStr = timer.getAttribute("data-expires");
            if (!expiresStr) return;
            const expiry = new Date(expiresStr);
            const diff = expiry - now;
            if (diff > 0) {
                const h = Math.floor(diff / 3600000);
                const m = Math.floor((diff % 3600000) / 60000);
                const s = Math.floor((diff % 60000) / 1000);
                timer.innerText = `${h}j ${m}m ${s}d tersisa`;
            } else {
                timer.innerText = "24 jam berakhir! Chat otomatis terhapus.";
                timer.style.color = "#f87171";
            }
        });
    }, 1000);
});