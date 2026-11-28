from datetime import datetime
import random

from flask import (
    Blueprint,
    flash,
    redirect,
    render_template,
    request,
    url_for,
)
from flask_login import current_user, login_required

from models import db
from models.course import Enrollment
from models.option import Option
from models.question import Question
from models.quiz import Quiz
from models.quiz_attempt import QuizAttempt
from models.student_answer import StudentAnswer

tests_bp = Blueprint(
    "tests",
    __name__,
    url_prefix="/tests",
)


def _get_ordered_questions(quiz, attempt_id=None):
    """Return published questions for a quiz, deterministically shuffled if configured."""
    questions = (
        Question.query.filter_by(quiz_id=quiz.id, is_published=True)
        .order_by(Question.position, Question.id)
        .all()
    )
    if quiz.shuffle_questions and attempt_id is not None and len(questions) > 1:
        rng = random.Random(f"{quiz.id}-{attempt_id}")
        questions = list(questions)
        rng.shuffle(questions)
    return questions


def _finalize_attempt(attempt, auto_submit=False):
    """Score and finalize a QuizAttempt."""
    questions = _get_ordered_questions(attempt.quiz, attempt_id=attempt.id)
    answers = StudentAnswer.query.filter_by(attempt_id=attempt.id).all()

    total_marks = sum((q.marks or 0) for q in questions)
    attempt.total_marks = total_marks

    obtained_marks = 0.0
    negative_marks = 0.0

    for answer in answers:
        answer.evaluate()
        if answer.is_correct:
            obtained_marks += answer.marks_awarded or 0.0
        elif answer.answered:
            negative_marks += answer.negative_marks or 0.0

        if answer.question:
            answer.question.total_attempts = (
                answer.question.total_attempts or 0
            ) + 1
            if answer.is_correct:
                answer.question.correct_attempts = (
                    answer.question.correct_attempts or 0
                ) + 1

        if answer.selected_option:
            answer.selected_option.increment_selected_count()

    final_score = max(0.0, round(obtained_marks - negative_marks, 2))
    percentage = 0.0
    if total_marks > 0:
        percentage = round((final_score / total_marks) * 100, 2)

    passed = percentage >= (attempt.quiz.passing_percentage or 0)

    attempt.obtained_marks = final_score
    attempt.percentage = percentage
    attempt.is_passed = passed
    attempt.is_completed = True
    attempt.is_auto_submitted = auto_submit
    attempt.submitted_at = datetime.utcnow()
    if attempt.started_at:
        attempt.duration_seconds = max(
            0, int((attempt.submitted_at - attempt.started_at).total_seconds())
        )

    db.session.commit()


# ============================================================
# STUDENT ASSESSMENTS HUB
# ============================================================


@tests_bp.route("/")
@login_required
def assessments():
    """List available quizzes from enrolled courses and student attempt history."""
    enrollments = Enrollment.query.filter_by(user_id=current_user.id).all()
    enrolled_course_ids = {e.course_id for e in enrollments}

    published_quizzes = (
        Quiz.query.filter_by(is_published=True)
        .order_by(Quiz.created_at.desc())
        .all()
    )

    available_quizzes = []
    for quiz in published_quizzes:
        chapter = quiz.chapter
        course = chapter.course if chapter else None
        if (
            chapter
            and course
            and chapter.is_published
            and course.is_published
            and course.id in enrolled_course_ids
            and quiz.published_question_count > 0
        ):
            user_attempts = QuizAttempt.query.filter_by(
                user_id=current_user.id, quiz_id=quiz.id
            ).all()
            completed_user_attempts = [a for a in user_attempts if a.is_completed]
            best_score = (
                max((a.percentage for a in completed_user_attempts), default=None)
            )
            active_attempt = next(
                (a for a in user_attempts if not a.is_completed), None
            )
            available_quizzes.append(
                {
                    "quiz": quiz,
                    "course": course,
                    "chapter": chapter,
                    "attempts_used": len(user_attempts),
                    "best_score": best_score,
                    "active_attempt": active_attempt,
                }
            )

    recent_attempts = (
        QuizAttempt.query.filter_by(user_id=current_user.id, is_completed=True)
        .order_by(QuizAttempt.submitted_at.desc())
        .limit(15)
        .all()
    )

    return render_template(
        "student/test.html",
        available_quizzes=available_quizzes,
        recent_attempts=recent_attempts,
    )


# ============================================================
# QUIZ OVERVIEW / INSTRUCTIONS
# ============================================================


@tests_bp.route("/<int:quiz_id>/overview")
@login_required
def quiz_overview(quiz_id):
    """Display quiz instructions, settings, and student attempt history."""
    quiz = db.get_or_404(Quiz, quiz_id)
    chapter = quiz.chapter
    course = chapter.course if chapter else None

    if not quiz.is_published or not chapter or not chapter.is_published or not course or not course.is_published:
        flash("Quiz is not available.", "warning")
        return redirect(url_for("tests.assessments"))

    enrollment = Enrollment.query.filter_by(
        user_id=current_user.id, course_id=course.id
    ).first()
    if not enrollment:
        flash("Please enroll in the course to take this quiz.", "warning")
        return redirect(url_for("courses.course_details", slug=course.slug))

    attempts = (
        QuizAttempt.query.filter_by(user_id=current_user.id, quiz_id=quiz.id)
        .order_by(QuizAttempt.attempt_number.desc())
        .all()
    )
    active_attempt = next((a for a in attempts if not a.is_completed), None)

    return render_template(
        "student/start_quiz.html",
        quiz=quiz,
        chapter=chapter,
        course=course,
        attempts=attempts,
        active_attempt=active_attempt,
        attempts_used=len(attempts),
    )


# ============================================================
# START QUIZ
# ============================================================


@tests_bp.route("/<int:quiz_id>/start")
@login_required
def start_quiz(quiz_id):
    quiz = db.get_or_404(Quiz, quiz_id)
    chapter = quiz.chapter
    course = chapter.course if chapter else None

    if (
        not quiz.is_published
        or not chapter
        or not chapter.is_published
        or not course
        or not course.is_published
    ):
        flash("Quiz is not available.", "warning")
        return redirect(url_for("courses.my_courses"))

    enrollment = Enrollment.query.filter_by(
        user_id=current_user.id, course_id=course.id
    ).first()
    if not enrollment:
        flash("Please enroll in this course before attempting the quiz.", "warning")
        return redirect(url_for("courses.course_details", slug=course.slug))

    published_questions = _get_ordered_questions(quiz)
    if not published_questions:
        flash("This quiz does not have any published questions yet.", "warning")
        return redirect(url_for("courses.course_details", slug=course.slug))

    # Resume active attempt if one exists
    active_attempt = QuizAttempt.query.filter_by(
        user_id=current_user.id,
        quiz_id=quiz.id,
        is_completed=False,
    ).first()

    if active_attempt:
        flash("Previous attempt resumed.", "info")
        return redirect(url_for("tests.take_quiz", attempt_id=active_attempt.id))

    # Enforce attempt limit
    total_attempts = QuizAttempt.query.filter_by(
        user_id=current_user.id,
        quiz_id=quiz.id,
    ).count()

    if total_attempts >= (quiz.max_attempts or 1):
        flash("Maximum attempts reached for this quiz.", "danger")
        return redirect(url_for("tests.quiz_overview", quiz_id=quiz.id))

    total_marks = sum((q.marks or 0) for q in published_questions)
    quiz.total_questions = len(published_questions)
    quiz.total_marks = total_marks

    attempt = QuizAttempt(
        user_id=current_user.id,
        quiz_id=quiz.id,
        attempt_number=total_attempts + 1,
        started_at=datetime.utcnow(),
        total_marks=total_marks,
        current_question=1,
    )

    db.session.add(attempt)
    quiz.total_attempts = (quiz.total_attempts or 0) + 1
    db.session.commit()

    return redirect(url_for("tests.take_quiz", attempt_id=attempt.id))


# ============================================================
# TAKE QUIZ
# ============================================================


@tests_bp.route("/attempt/<int:attempt_id>")
@login_required
def take_quiz(attempt_id):
    attempt = db.get_or_404(QuizAttempt, attempt_id)

    if attempt.user_id != current_user.id:
        flash("Unauthorized access.", "danger")
        return redirect(url_for("student.dashboard"))

    if attempt.is_completed:
        return redirect(url_for("tests.quiz_result", attempt_id=attempt.id))

    if attempt.remaining_seconds <= 0:
        _finalize_attempt(attempt, auto_submit=True)
        flash("Time expired! Your quiz was automatically submitted.", "info")
        return redirect(url_for("tests.quiz_result", attempt_id=attempt.id))

    questions = _get_ordered_questions(attempt.quiz, attempt_id=attempt.id)
    if not questions:
        flash("This quiz has no published questions.", "warning")
        return redirect(url_for("tests.assessments"))

    current_index = max(0, min((attempt.current_question or 1) - 1, len(questions) - 1))
    current_question = questions[current_index]

    existing_answer = StudentAnswer.query.filter_by(
        attempt_id=attempt.id, question_id=current_question.id
    ).first()

    palette = build_question_palette(attempt, questions=questions)

    return render_template(
        "student/take_quiz.html",
        quiz=attempt.quiz,
        attempt=attempt,
        questions=questions,
        current_question=current_question,
        existing_answer=existing_answer,
        total_questions=len(questions),
        palette=palette,
        remaining_seconds=attempt.remaining_seconds,
    )


# ============================================================
# SAVE ANSWER
# ============================================================


@tests_bp.route("/attempt/<int:attempt_id>/save", methods=["POST"])
@login_required
def save_answer(attempt_id):
    attempt = db.get_or_404(QuizAttempt, attempt_id)

    if attempt.user_id != current_user.id:
        flash("Unauthorized access.", "danger")
        return redirect(url_for("student.dashboard"))

    if attempt.is_completed:
        flash("Quiz already submitted.", "warning")
        return redirect(url_for("tests.quiz_result", attempt_id=attempt.id))

    questions = _get_ordered_questions(attempt.quiz, attempt_id=attempt.id)
    total_questions = len(questions)

    question_id = request.form.get("question_id", type=int)
    option_id = request.form.get("option_id", type=int)
    answer_text = request.form.get("answer_text", "").strip()
    review = request.form.get("review") == "1"

    question = db.get_or_404(Question, question_id)
    if question.quiz_id != attempt.quiz_id:
        flash("Invalid question for this quiz.", "danger")
        return redirect(url_for("tests.take_quiz", attempt_id=attempt.id))

    selected_option = None
    if option_id:
        selected_option = db.get_or_404(Option, option_id)
        if selected_option.question_id != question.id:
            flash("Invalid option for this question.", "danger")
            return redirect(url_for("tests.take_quiz", attempt_id=attempt.id))

    answer = StudentAnswer.query.filter_by(
        attempt_id=attempt.id,
        question_id=question.id,
    ).first()

    if not answer:
        answer = StudentAnswer(
            attempt_id=attempt.id,
            question_id=question.id,
        )
        answer.question = question
        db.session.add(answer)

    answer.question = question
    answer.selected_option = selected_option
    answer.answer_text = answer_text or None
    if "review" in request.form:
        answer.is_reviewed = review
    answer.is_skipped = selected_option is None and not answer_text
    answer.answered_at = datetime.utcnow()
    answer.evaluate()

    attempt.last_saved_at = datetime.utcnow()

    next_question = request.form.get("next_question", type=int)
    if next_question and total_questions > 0:
        attempt.current_question = max(1, min(next_question, total_questions))

    db.session.commit()

    flash("Answer saved.", "success")
    return redirect(url_for("tests.take_quiz", attempt_id=attempt.id))


# ============================================================
# NEXT / PREVIOUS QUESTION
# ============================================================


@tests_bp.route("/attempt/<int:attempt_id>/navigate", methods=["POST"])
@login_required
def navigate_question(attempt_id):
    attempt = db.get_or_404(QuizAttempt, attempt_id)

    if attempt.user_id != current_user.id:
        flash("Unauthorized access.", "danger")
        return redirect(url_for("student.dashboard"))

    if attempt.is_completed:
        return redirect(url_for("tests.quiz_result", attempt_id=attempt.id))

    action = request.form.get("action")
    total_questions = Question.query.filter_by(
        quiz_id=attempt.quiz_id,
        is_published=True,
    ).count()

    current = attempt.current_question or 1

    if action == "next" and current < total_questions:
        current += 1
    elif action == "previous" and current > 1:
        current -= 1
    elif action == "jump":
        page = request.form.get("page", type=int)
        if page and total_questions > 0:
            current = max(1, min(page, total_questions))

    attempt.current_question = current
    attempt.last_saved_at = datetime.utcnow()
    db.session.commit()

    return redirect(url_for("tests.take_quiz", attempt_id=attempt.id))


# ============================================================
# GET CURRENT QUESTION & PALETTE
# ============================================================


def get_current_question(attempt):
    questions = _get_ordered_questions(attempt.quiz, attempt_id=attempt.id)
    if not questions:
        return None
    index = max(0, min((attempt.current_question or 1) - 1, len(questions) - 1))
    return questions[index]


@tests_bp.post("/attempt/<int:attempt_id>/review/<int:question_id>")
@login_required
def toggle_review(attempt_id, question_id):
    attempt = db.get_or_404(QuizAttempt, attempt_id)

    if attempt.user_id != current_user.id:
        flash("Unauthorized access.", "danger")
        return redirect(url_for("student.dashboard"))

    if attempt.is_completed:
        return redirect(url_for("tests.quiz_result", attempt_id=attempt.id))

    question = db.get_or_404(Question, question_id)
    if question.quiz_id != attempt.quiz_id:
        flash("Invalid question.", "danger")
        return redirect(url_for("tests.take_quiz", attempt_id=attempt.id))

    answer = StudentAnswer.query.filter_by(
        attempt_id=attempt.id,
        question_id=question_id,
    ).first()

    if not answer:
        answer = StudentAnswer(
            attempt_id=attempt.id,
            question_id=question_id,
        )
        db.session.add(answer)

    answer.is_reviewed = not answer.is_reviewed
    attempt.last_saved_at = datetime.utcnow()
    db.session.commit()

    return redirect(url_for("tests.take_quiz", attempt_id=attempt.id))


@tests_bp.post("/attempt/<int:attempt_id>/autosave")
@login_required
def auto_save_attempt(attempt_id):
    attempt = db.get_or_404(QuizAttempt, attempt_id)

    if attempt.user_id != current_user.id:
        return {"success": False}, 403

    attempt.last_saved_at = datetime.utcnow()
    db.session.commit()

    return {
        "success": True,
        "saved_at": attempt.last_saved_at.strftime("%H:%M:%S"),
    }


def build_question_palette(attempt, questions=None):
    palette = []
    if questions is None:
        questions = _get_ordered_questions(attempt.quiz, attempt_id=attempt.id)

    answer_map = {
        ans.question_id: ans
        for ans in StudentAnswer.query.filter_by(attempt_id=attempt.id).all()
    }

    for index, question in enumerate(questions, start=1):
        answer = answer_map.get(question.id)
        status = "not_visited"

        if index < (attempt.current_question or 1):
            status = "visited"

        if answer:
            if answer.is_reviewed:
                status = "review"
            elif answer.answered:
                status = "answered"
            elif answer.is_skipped:
                status = "skipped"

        palette.append(
            {
                "number": index,
                "question_id": question.id,
                "status": status,
            }
        )

    return palette


# ============================================================
# SUBMIT QUIZ
# ============================================================


@tests_bp.post("/attempt/<int:attempt_id>/submit")
@login_required
def submit_quiz(attempt_id):
    attempt = db.get_or_404(QuizAttempt, attempt_id)

    if attempt.user_id != current_user.id:
        flash("Unauthorized access.", "danger")
        return redirect(url_for("student.dashboard"))

    if attempt.is_completed:
        return redirect(url_for("tests.quiz_result", attempt_id=attempt.id))

    auto_submit = request.form.get("auto_submit") == "1"
    _finalize_attempt(attempt, auto_submit=auto_submit)

    flash("Quiz submitted successfully.", "success")
    return redirect(url_for("tests.quiz_result", attempt_id=attempt.id))


# ============================================================
# QUIZ RESULT
# ============================================================


@tests_bp.route("/attempt/<int:attempt_id>/result")
@login_required
def quiz_result(attempt_id):
    attempt = db.get_or_404(QuizAttempt, attempt_id)

    if attempt.user_id != current_user.id and current_user.role != "admin":
        flash("Unauthorized access.", "danger")
        return redirect(url_for("student.dashboard"))

    questions = _get_ordered_questions(attempt.quiz, attempt_id=attempt.id)
    answers = StudentAnswer.query.filter_by(attempt_id=attempt.id).all()
    answer_map = {a.question_id: a for a in answers}

    review_items = []
    for q in questions:
        review_items.append(
            {
                "question": q,
                "answer": answer_map.get(q.id),
            }
        )

    correct_answers = [a for a in answers if a.is_correct]
    wrong_answers = [a for a in answers if a.answered and not a.is_correct]
    skipped_answers = [a for a in answers if a.is_skipped]
    review_answers = [a for a in answers if a.is_reviewed]

    total_time = "0 min 0 sec"
    if attempt.started_at and attempt.submitted_at:
        seconds = max(
            0, int((attempt.submitted_at - attempt.started_at).total_seconds())
        )
        minutes = seconds // 60
        remain = seconds % 60
        total_time = f"{minutes} min {remain} sec"

    return render_template(
        "student/result.html",
        quiz=attempt.quiz,
        attempt=attempt,
        answers=answers,
        review_items=review_items,
        correct_answers=correct_answers,
        wrong_answers=wrong_answers,
        skipped_answers=skipped_answers,
        review_answers=review_answers,
        total_time=total_time,
    )
