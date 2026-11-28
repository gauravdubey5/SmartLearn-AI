const learningSidebar = document.getElementById("learningSidebar");
const learningMenuButton = document.getElementById("learningMenuButton");
const learningOverlay = document.getElementById("learningOverlay");

function openLearningMenu() {
    if (learningSidebar) learningSidebar.classList.add("open");
    if (learningOverlay) learningOverlay.classList.add("show");
    document.body.style.overflow = "hidden";
}

function closeLearningMenu() {
    if (learningSidebar) learningSidebar.classList.remove("open");
    if (learningOverlay) learningOverlay.classList.remove("show");
    document.body.style.overflow = "";
}

if (learningMenuButton) {
    learningMenuButton.addEventListener("click", openLearningMenu);
}

if (learningOverlay) {
    learningOverlay.addEventListener("click", closeLearningMenu);
}

document.querySelectorAll(".learning-lesson-link").forEach(function (link) {
    link.addEventListener("click", closeLearningMenu);
});

document.addEventListener("DOMContentLoaded", function () {
    const aiPanel = document.getElementById("lessonAiPanel");
    const summarizeBtn = document.getElementById("summarizeLessonBtn");
    const summaryBox = document.getElementById("aiSummaryBox");
    const aiForm = document.getElementById("lessonAiForm");
    const aiInput = document.getElementById("lessonAiInput");
    const aiAnswerBox = document.getElementById("aiAnswerBox");

    if (!aiPanel) return;
    const lessonId = aiPanel.dataset.lessonId;

    if (summarizeBtn && summaryBox) {
        summarizeBtn.addEventListener("click", function () {
            summaryBox.style.display = "block";
            summaryBox.textContent = "Generating lesson summary...";

            fetch("/student/ai/summarize/" + lessonId, { method: "POST" })
                .then(function (res) { return res.json(); })
                .then(function (data) {
                    if (data.error) {
                        summaryBox.textContent = data.error;
                        return;
                    }
                    summaryBox.innerHTML = "";
                    const title = document.createElement("strong");
                    title.textContent = "Summary (" + (data.estimated_read_minutes || 1) + " min read): ";
                    summaryBox.appendChild(title);

                    const p = document.createElement("p");
                    p.style.marginTop = "6px";
                    p.textContent = data.summary || "";
                    summaryBox.appendChild(p);

                    if (Array.isArray(data.key_points) && data.key_points.length > 0) {
                        const ul = document.createElement("ul");
                        ul.style.margin = "10px 0 0 18px";
                        data.key_points.forEach(function (pt) {
                            const li = document.createElement("li");
                            li.textContent = pt;
                            ul.appendChild(li);
                        });
                        summaryBox.appendChild(ul);
                    }
                })
                .catch(function () {
                    summaryBox.textContent = "Could not generate summary right now.";
                });
        });
    }

    if (aiForm && aiInput && aiAnswerBox) {
        aiForm.addEventListener("submit", function (e) {
            e.preventDefault();
            const q = aiInput.value.trim();
            if (!q) return;

            aiAnswerBox.style.display = "block";
            aiAnswerBox.textContent = "Thinking...";

            fetch("/student/ai/ask", {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({ question: q, lesson_id: lessonId }),
            })
                .then(function (res) { return res.json(); })
                .then(function (data) {
                    aiAnswerBox.textContent = data.answer || "No response.";
                })
                .catch(function () {
                    aiAnswerBox.textContent = "Could not reach AI Tutor right now.";
                });
        });
    }
});
