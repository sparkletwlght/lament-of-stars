const MAX_TILT = 4;
const cards = document.querySelectorAll(".tilt-card");
const prefersReducedMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;

if (!prefersReducedMotion) {
    cards.forEach((card) => {
        let targetX = 0;
        let targetY = 0;
        let currentX = 0;
        let currentY = 0;
        let targetScale = 1;
        let currentScale = 1;
        let targetGlareX = 50;
        let targetGlareY = 50;
        let currentGlareX = 50;
        let currentGlareY = 50;
        let animationFrame = null;

        function animate() {
            const easing = 0.1;

            currentX += (targetX - currentX) * easing;
            currentY += (targetY - currentY) * easing;
            currentScale += (targetScale - currentScale) * easing;
            currentGlareX += (targetGlareX - currentGlareX) * easing;
            currentGlareY += (targetGlareY - currentGlareY) * easing;

            card.style.setProperty("--tilt-x", `${currentX}deg`);
            card.style.setProperty("--tilt-y", `${currentY}deg`);
            card.style.setProperty("--card-scale", currentScale.toFixed(3));
            card.style.setProperty("--glare-x", `${currentGlareX}%`);
            card.style.setProperty("--glare-y", `${currentGlareY}%`);
            card.style.setProperty("--shadow-x", `${-currentY * 0.6}px`);
            card.style.setProperty("--shadow-y", `${22 + Math.abs(currentX) * 0.7}px`);
            card.style.setProperty("--shadow-blur", `${36 + (Math.abs(currentX) + Math.abs(currentY)) * 0.4}px`);

            const isMoving =
                Math.abs(targetX - currentX) > 0.01 ||
                Math.abs(targetY - currentY) > 0.01 ||
                Math.abs(targetScale - currentScale) > 0.001 ||
                Math.abs(targetGlareX - currentGlareX) > 0.1 ||
                Math.abs(targetGlareY - currentGlareY) > 0.1;

            if (isMoving) {
                animationFrame = requestAnimationFrame(animate);
            } else {
                animationFrame = null;
            }
        }

        function requestAnimation() {
            if (animationFrame === null) {
                animationFrame = requestAnimationFrame(animate);
            }
        }

        card.addEventListener("pointermove", (event) => {
            if (event.pointerType === "touch") return;

            const bounds = card.getBoundingClientRect();
            const x = Math.max(-1, Math.min(1, ((event.clientX - bounds.left) / bounds.width) * 2 - 1));
            const y = Math.max(-1, Math.min(1, ((event.clientY - bounds.top) / bounds.height) * 2 - 1));

            targetY = x * MAX_TILT;
            targetX = y * MAX_TILT;
            targetScale = 1;
            targetGlareX = (1 - (x + 1) / 2) * 100;
            targetGlareY = (1 - (y + 1) / 2) * 100;

            requestAnimation();
        });

        function resetCard() {
            targetX = 0;
            targetY = 0;
            targetScale = 1;
            targetGlareX = 50;
            targetGlareY = 50;
            requestAnimation();
        }

        card.addEventListener("pointerleave", resetCard);
        card.addEventListener("pointercancel", resetCard);
    });
}
