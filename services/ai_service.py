"""AI Study Assistant service for SmartLearn AI.

Provides lesson summarization, grounded Q&A, and practice question
generation. Uses an external LLM API when configured via environment
variables, and falls back to a fast, deterministic local NLP engine so
all AI study features work out of the box without external keys.
"""

from collections import Counter
import json
import math
import os
import re

import requests


_STOPWORDS = {
    "a", "an", "and", "are", "as", "at", "be", "been", "being", "but", "by",
    "can", "could", "did", "do", "does", "for", "from", "had", "has", "have",
    "he", "her", "here", "him", "his", "how", "i", "if", "in", "into", "is",
    "it", "its", "just", "may", "might", "more", "most", "must", "no", "not",
    "of", "on", "or", "other", "our", "out", "over", "she", "should", "so",
    "some", "such", "than", "that", "the", "their", "them", "then", "there",
    "these", "they", "this", "those", "through", "to", "too", "under", "up",
    "use", "used", "using", "very", "was", "we", "were", "what", "when",
    "where", "which", "while", "who", "will", "with", "would", "you", "your",
}


def _tokenize(text):
    """Return normalized lowercase word tokens excluding common stopwords."""
    words = re.findall(r"[a-zA-Z0-9]+", (text or "").lower())
    return [w for w in words if len(w) > 2 and w not in _STOPWORDS]


def _split_sentences(text):
    """Split text into clean, non-empty sentences or meaningful lines."""
    if not text:
        return []
    normalized = re.sub(r"\r\n?", "\n", text.strip())
    chunks = re.split(r"(?<=[.!?])\s+|\n+", normalized)
    sentences = []
    for chunk in chunks:
        cleaned = re.sub(r"\s+", " ", chunk).strip(" -*•\t")
        if len(cleaned) >= 12:
            sentences.append(cleaned)
    return sentences


def _score_sentences(sentences, title=""):
    """Score sentences by TF-IDF-like frequency, title overlap, and position."""
    if not sentences:
        return []

    doc_tokens = []
    df = Counter()
    for sent in sentences:
        tokens = _tokenize(sent)
        doc_tokens.append(tokens)
        for tok in set(tokens):
            df[tok] += 1

    total_docs = len(sentences)
    title_tokens = set(_tokenize(title))

    scored = []
    for idx, sent in enumerate(sentences):
        tokens = doc_tokens[idx]
        if not tokens:
            scored.append((0.0, idx, sent))
            continue

        tf = Counter(tokens)
        score = 0.0
        for tok, count in tf.items():
            idf = math.log((total_docs + 1) / (df[tok] + 0.5)) + 1.0
            score += (count / len(tokens)) * idf

        overlap = len(set(tokens) & title_tokens)
        score += overlap * 0.45

        if idx == 0:
            score += 0.35
        elif idx == len(sentences) - 1:
            score += 0.15

        scored.append((score, idx, sent))

    return scored


def _extract_top_keywords(text, limit=6):
    """Extract top representative keywords from text."""
    tokens = _tokenize(text)
    if not tokens:
        return []
    counts = Counter(tokens)
    return [word for word, _ in counts.most_common(limit)]


def _call_gemini_if_configured(prompt):
    """Attempt a Gemini API call if GEMINI_API_KEY is configured."""
    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    if not api_key:
        return None

    model = os.getenv("GEMINI_MODEL", "gemini-2.0-flash").strip()
    url = (
        f"https://generativelanguage.googleapis.com/v1beta/models/"
        f"{model}:generateContent?key={api_key}"
    )
    payload = {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {"temperature": 0.3, "maxOutputTokens": 600},
    }

    try:
        response = requests.post(url, json=payload, timeout=12)
        response.raise_for_status()
        data = response.json()
        candidates = data.get("candidates") or []
        if candidates:
            parts = candidates[0].get("content", {}).get("parts", [])
            if parts:
                return parts[0].get("text", "").strip() or None
    except Exception:
        return None
    return None


def summarize_lesson(lesson_title, lesson_content):
    """Summarize lesson content into a concise overview and key takeaways.

    Returns a dictionary containing summary, key_points, keywords,
    estimated_read_minutes, and source.
    """
    title = (lesson_title or "Untitled Lesson").strip()
    content = (lesson_content or "").strip()
    word_count = len(content.split()) if content else 0
    read_minutes = max(1, math.ceil(word_count / 180)) if word_count else 1

    if not content:
        return {
            "summary": (
                f"No written study notes are available yet for '{title}'. "
                "Review the video lecture or attached PDF material, and try "
                "asking specific topic questions in the AI Study Assistant."
            ),
            "key_points": [
                f"Focus topic: {title}",
                "Check attached video or PDF study resources if available.",
            ],
            "keywords": _extract_top_keywords(title, limit=4),
            "estimated_read_minutes": read_minutes,
            "source": "local-nlp",
        }

    ai_text = _call_gemini_if_configured(
        "Summarize the following lesson cleanly in JSON with keys "
        "'summary' (2-3 sentences) and 'key_points' (list of 3-5 concise bullets).\n"
        f"Title: {title}\nContent:\n{content[:4000]}"
    )
    if ai_text:
        try:
            cleaned = re.sub(r"^```json\s*|\s*```$", "", ai_text.strip())
            parsed = json.loads(cleaned)
            if isinstance(parsed, dict) and parsed.get("summary"):
                return {
                    "summary": parsed["summary"],
                    "key_points": list(parsed.get("key_points") or [])[:5],
                    "keywords": _extract_top_keywords(content, limit=6),
                    "estimated_read_minutes": read_minutes,
                    "source": "gemini",
                }
        except Exception:
            pass

    sentences = _split_sentences(content)
    scored = _score_sentences(sentences, title=title)
    top_count = min(3, len(scored))
    top_scored = sorted(scored, key=lambda item: item[0], reverse=True)[:top_count]
    ordered_summary = [item[2] for item in sorted(top_scored, key=lambda item: item[1])]

    summary = " ".join(ordered_summary) if ordered_summary else content[:300]

    key_points = [
        item[2]
        for item in sorted(scored, key=lambda item: item[0], reverse=True)[:5]
    ]
    if not key_points:
        key_points = [summary]

    return {
        "summary": summary,
        "key_points": key_points,
        "keywords": _extract_top_keywords(f"{title} {content}", limit=6),
        "estimated_read_minutes": read_minutes,
        "source": "local-nlp",
    }


def answer_study_question(
    question,
    lesson_title="",
    lesson_content="",
    course_title="",
):
    """Answer a student's study question grounded in lesson and course context."""
    clean_question = (question or "").strip()
    if not clean_question:
        return {
            "answer": "Please enter a question so I can help you study.",
            "related_points": [],
            "source": "local-nlp",
        }

    ai_text = _call_gemini_if_configured(
        "You are SmartLearn AI Study Assistant. Answer the student's question "
        "clearly and concisely using the course and lesson context below.\n"
        f"Course: {course_title}\nLesson: {lesson_title}\n"
        f"Lesson Content: {(lesson_content or '')[:3500]}\n"
        f"Student Question: {clean_question}"
    )
    if ai_text:
        return {
            "answer": ai_text,
            "related_points": _extract_top_keywords(lesson_content, limit=4),
            "source": "gemini",
        }

    q_tokens = set(_tokenize(clean_question))
    sentences = _split_sentences(lesson_content)

    if sentences and q_tokens:
        matches = []
        for idx, sent in enumerate(sentences):
            s_tokens = set(_tokenize(sent))
            overlap = len(q_tokens & s_tokens)
            if overlap > 0:
                score = overlap / max(len(q_tokens), 1)
                matches.append((score, idx, sent))

        matches.sort(key=lambda item: (-item[0], item[1]))
        if matches:
            top_sentences = [m[2] for m in matches[:3]]
            answer = (
                f"Based on '{lesson_title or course_title or 'this lesson'}': "
                + " ".join(top_sentences)
            )
            return {
                "answer": answer,
                "related_points": top_sentences,
                "source": "local-nlp",
            }

    if lesson_content:
        summary_data = summarize_lesson(lesson_title, lesson_content)
        return {
            "answer": (
                f"Here is the closest overview from '{lesson_title or 'this lesson'}': "
                f"{summary_data['summary']} "
                "Try asking using specific keywords from the lesson for a more targeted answer."
            ),
            "related_points": summary_data["key_points"][:3],
            "source": "local-nlp",
        }

    topic_label = lesson_title or course_title or "your current study topic"
    return {
        "answer": (
            f"For {topic_label}, break the concept into core definitions, "
            "real-world use cases, and practice problems. Open a lesson with "
            "written study notes or take the chapter quiz to test your understanding."
        ),
        "related_points": _extract_top_keywords(clean_question, limit=4),
        "source": "local-nlp",
    }


def generate_practice_questions(topic, content, num_questions=3):
    """Generate quick self-check practice questions from lesson content."""
    sentences = _split_sentences(content)
    keywords = _extract_top_keywords(f"{topic} {content}", limit=8)
    questions = []

    for sent in sentences:
        if len(questions) >= num_questions:
            break
        tokens = _tokenize(sent)
        candidate_words = [w for w in tokens if len(w) >= 5]
        if not candidate_words:
            continue

        target = max(candidate_words, key=len)
        blanked = re.sub(
            rf"\b{re.escape(target)}\b",
            "______",
            sent,
            count=1,
            flags=re.IGNORECASE,
        )
        if blanked == sent:
            continue

        distractors = [kw for kw in keywords if kw != target.lower()][:3]
        fallback_pool = ["architecture", "module", "process", "interface", "protocol"]
        for fb in fallback_pool:
            if len(distractors) >= 3:
                break
            if fb != target.lower() and fb not in distractors:
                distractors.append(fb)

        options = [target] + distractors[:3]
        questions.append(
            {
                "question": f"Complete the statement from '{topic}': {blanked}",
                "options": options,
                "answer_index": 0,
                "explanation": sent,
            }
        )

    return questions
