/* ==========================================================
   Quiz Countdown Timer, Auto-Save & Option Selection
   ========================================================== */

document.addEventListener("DOMContentLoaded", function () {
    const timer = document.getElementById("timer");
    const progress = document.getElementById("timer-progress");
    const bar = document.getElementById("time-bar");
    const warning = document.getElementById("timer-warning");
    const danger = document.getElementById("timer-danger");
    const card = document.querySelector(".timer-card");
    const submitForm = document.getElementById("submitQuizForm");
    const autoSubmitInput = document.getElementById("autoSubmitInput");
    const autosaveStatus = document.getElementById("autosave-status");

    if (timer && progress && bar) {
        const totalMinutes = Math.max(1, Number(timer.dataset.minutes) || 20);
        const maxSeconds = totalMinutes * 60;
        const initialRemaining = timer.dataset.remaining !== undefined
            ? Number(timer.dataset.remaining)
            : maxSeconds;
        let totalSeconds = Math.max(0, initialRemaining);
        const attemptId = timer.dataset.attempt;

        const radius = 70;
        const circumference = 2 * Math.PI * radius;
        progress.style.strokeDasharray = circumference;
        progress.style.strokeDashoffset = 0;

        function formatTime(seconds) {
            const safe = Math.max(0, seconds);
            const m = Math.floor(safe / 60);
            const s = safe % 60;
            return String(m).padStart(2, "0") + ":" + String(s).padStart(2, "0");
        }

        function updateTimer() {
            timer.innerText = formatTime(totalSeconds);
            const percent = Math.max(0, Math.min(1, totalSeconds / maxSeconds));
            progress.style.strokeDashoffset = circumference * (1 - percent);
            bar.style.width = (percent * 100) + "%";

            if (totalSeconds <= 300 && warning && card) {
                warning.style.display = "block";
                card.classList.add("warning");
            }

            if (totalSeconds <= 60 && danger && card) {
                danger.style.display = "block";
                card.classList.remove("warning");
                card.classList.add("danger");
            }

            if (totalSeconds <= 0) {
                clearInterval(interval);
                timer.innerText = "00:00";
                if (autoSubmitInput) {
                    autoSubmitInput.value = "1";
                }
                if (submitForm) {
                    submitForm.submit();
                }
                return;
            }

            totalSeconds--;
        }

        updateTimer();
        const interval = setInterval(updateTimer, 1000);

        if (attemptId) {
            setInterval(function () {
                fetch("/tests/attempt/" + attemptId + "/autosave", {
                    method: "POST",
                    headers: { "X-Requested-With": "XMLHttpRequest" }
                })
                .then(function (res) { return res.json(); })
                .then(function (data) {
                    if (data && data.success && autosaveStatus) {
                        autosaveStatus.textContent = "Last saved at " + data.saved_at;
                    }
                })
                .catch(function () {});
            }, 30000);
        }
    }

    document.querySelectorAll(".option-card").forEach(function (optionCard) {
        const radio = optionCard.querySelector("input");
        if (!radio) return;
        radio.addEventListener("change", function () {
            document.querySelectorAll(".option-card").forEach(function (c) {
                c.classList.remove("selected");
            });
            optionCard.classList.add("selected");
        });
    });
});

function confirmSubmitQuiz() {
    const ok = confirm(
        "Are you sure you want to submit your quiz?\n\nYou won't be able to change your answers afterwards."
    );
    if (ok) {
        const form = document.getElementById("submitQuizForm");
        if (form) form.submit();
    }
}
