document.addEventListener("DOMContentLoaded", function () {
    const dateEl = document.getElementById("dashboardDate");
    if (dateEl) {
        const now = new Date();
        dateEl.textContent = now.toLocaleDateString("en-US", {
            weekday: "short",
            month: "short",
            day: "numeric",
            year: "numeric",
        });
    }

    const sidebar = document.getElementById("dashboardSidebar");
    const menuBtn = document.getElementById("mobileSidebarButton");
    const overlay = document.getElementById("sidebarOverlay");

    function closeSidebar() {
        if (sidebar) sidebar.classList.remove("open");
        if (overlay) overlay.classList.remove("show");
    }

    if (menuBtn && sidebar && overlay) {
        menuBtn.addEventListener("click", function () {
            sidebar.classList.toggle("open");
            overlay.classList.toggle("show");
        });
        overlay.addEventListener("click", closeSidebar);
    }

    const aiForm = document.getElementById("dashboardAiForm");
    const aiInput = document.getElementById("dashboardAiQuestion");
    const aiAnswerBox = document.getElementById("dashboardAiAnswer");

    if (aiForm && aiInput && aiAnswerBox) {
        aiForm.addEventListener("submit", function (e) {
            e.preventDefault();
            const question = aiInput.value.trim();
            if (!question) return;

            aiAnswerBox.style.display = "block";
            aiAnswerBox.textContent = "Thinking...";

            fetch("/student/ai/ask", {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({ question: question }),
            })
            .then(function (res) { return res.json(); })
            .then(function (data) {
                aiAnswerBox.textContent = data.answer || "No answer returned.";
            })
            .catch(function () {
                aiAnswerBox.textContent = "Unable to reach AI Study Assistant right now.";
            });
        });
    }
});
