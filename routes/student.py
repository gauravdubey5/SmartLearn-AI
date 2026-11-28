from datetime import datetime
import os

from flask import (
    Blueprint,
    current_app,
    flash,
    jsonify,
    redirect,
    render_template,
    request,
    send_from_directory,
    url_for,
)
from flask_login import current_user, login_required

from models import db
from models.course import Enrollment
from models.lesson import Lesson, LessonProgress
from services.ai_service import (
    answer_study_question,
    generate_practice_questions,
    summarize_lesson,
)
from services.recommendation_service import get_student_analytics

student_bp = Blueprint(
    "student",
    __name__,
    url_prefix="/student",
)


def calculate_course_progress(user_id, course):
    all_lessons = [
        lesson
        for chapter in course.chapters
        if chapter.is_published
        for lesson in chapter.lessons
        if lesson.is_published
    ]

    total_lessons = len(all_lessons)
    if total_lessons == 0:
        return 0

    lesson_ids = [lesson.id for lesson in all_lessons]
    completed_lessons = LessonProgress.query.filter(
        LessonProgress.user_id == user_id,
        LessonProgress.lesson_id.in_(lesson_ids),
        LessonProgress.is_completed.is_(True),
    ).count()

    progress = (completed_lessons / total_lessons) * 100
    return round(progress, 2)


def update_enrollment_progress(user_id, course):
    enrollment = Enrollment.query.filter_by(
        user_id=user_id,
        course_id=course.id,
    ).first()

    if enrollment:
        enrollment.progress = calculate_course_progress(user_id, course)
        db.session.commit()


@student_bp.route("/dashboard")
@login_required
def dashboard():
    analytics = get_student_analytics(current_user.id)

    return render_template(
        "student/dashboard.html",
        enrollments=analytics["enrollments"],
        enrolled_courses=analytics["enrolled_courses"],
        active_enrollment=analytics["active_enrollment"],
        analytics=analytics,
    )


@student_bp.route("/profile", methods=["GET", "POST"])
@login_required
def profile():
    if request.method == "POST":
        action = request.form.get("action", "update_profile")

        if action == "update_profile":
            name = request.form.get("name", "").strip()
            if not name:
                flash("Name cannot be empty.", "danger")
                return redirect(url_for("student.profile"))

            current_user.name = name
            db.session.commit()
            flash("Profile updated successfully.", "success")
            return redirect(url_for("student.profile"))

        if action == "change_password":
            current_password = request.form.get("current_password", "")
            new_password = request.form.get("new_password", "")
            confirm_password = request.form.get("confirm_password", "")

            if not current_user.check_password(current_password):
                flash("Current password is incorrect.", "danger")
                return redirect(url_for("student.profile"))

            if len(new_password) < 8:
                flash("New password must be at least 8 characters.", "danger")
                return redirect(url_for("student.profile"))

            if new_password != confirm_password:
                flash("New passwords do not match.", "danger")
                return redirect(url_for("student.profile"))

            current_user.set_password(new_password)
            db.session.commit()
            flash("Password updated successfully.", "success")
            return redirect(url_for("student.profile"))

    analytics = get_student_analytics(current_user.id)
    return render_template("student/profile.html", analytics=analytics)


@student_bp.route("/learn/<int:lesson_id>")
@login_required
def learn_lesson(lesson_id):
    lesson = db.get_or_404(Lesson, lesson_id)
    chapter = lesson.chapter
    course = chapter.course

    if (
        not lesson.is_published
        or not chapter.is_published
        or not course.is_published
    ):
        flash("This lesson is not available.", "danger")
        return redirect(url_for("courses.explore"))

    enrollment = Enrollment.query.filter_by(
        user_id=current_user.id,
        course_id=course.id,
    ).first()

    if not enrollment:
        flash("Please enroll in this course first.", "warning")
        return redirect(
            url_for("courses.course_details", slug=course.slug)
        )

    progress_record = LessonProgress.query.filter_by(
        user_id=current_user.id,
        lesson_id=lesson.id,
    ).first()

    if not progress_record:
        progress_record = LessonProgress(
            user_id=current_user.id,
            lesson_id=lesson.id,
            is_completed=False,
            last_accessed_at=datetime.utcnow(),
        )
        db.session.add(progress_record)
    else:
        progress_record.last_accessed_at = datetime.utcnow()

    enrollment.last_accessed_at = datetime.utcnow()
    db.session.commit()

    course_lessons = [
        current_lesson
        for current_chapter in course.chapters
        if current_chapter.is_published
        for current_lesson in current_chapter.lessons
        if current_lesson.is_published
    ]

    current_index = course_lessons.index(lesson)
    previous_lesson = (
        course_lessons[current_index - 1] if current_index > 0 else None
    )
    next_lesson = (
        course_lessons[current_index + 1]
        if current_index < len(course_lessons) - 1
        else None
    )

    completed_lesson_ids = {
        item.lesson_id
        for item in LessonProgress.query.filter_by(
            user_id=current_user.id,
            is_completed=True,
        ).all()
    }

    youtube_embed_url = None
    if lesson.video_url:
        video_url = lesson.video_url
        if "watch?v=" in video_url:
            video_id = video_url.split("watch?v=")[1].split("&")[0]
            youtube_embed_url = f"https://www.youtube.com/embed/{video_id}"
        elif "youtu.be/" in video_url:
            video_id = video_url.split("youtu.be/")[1].split("?")[0]
            youtube_embed_url = f"https://www.youtube.com/embed/{video_id}"
        elif "/embed/" in video_url:
            youtube_embed_url = video_url

    course_progress = calculate_course_progress(current_user.id, course)
    chapter_quizzes = [
        q
        for q in chapter.quizzes
        if q.is_published and q.published_question_count > 0
    ]

    return render_template(
        "student/learn.html",
        lesson=lesson,
        chapter=chapter,
        course=course,
        progress_record=progress_record,
        previous_lesson=previous_lesson,
        next_lesson=next_lesson,
        completed_lesson_ids=completed_lesson_ids,
        youtube_embed_url=youtube_embed_url,
        course_progress=course_progress,
        chapter_quizzes=chapter_quizzes,
    )


@student_bp.post("/lessons/<int:lesson_id>/complete")
@login_required
def complete_lesson(lesson_id):
    lesson = db.get_or_404(Lesson, lesson_id)
    course = lesson.chapter.course

    enrollment = Enrollment.query.filter_by(
        user_id=current_user.id,
        course_id=course.id,
    ).first()

    if not enrollment:
        flash("You are not enrolled in this course.", "danger")
        return redirect(url_for("courses.explore"))

    progress_record = LessonProgress.query.filter_by(
        user_id=current_user.id,
        lesson_id=lesson.id,
    ).first()

    if not progress_record:
        progress_record = LessonProgress(
            user_id=current_user.id,
            lesson_id=lesson.id,
        )
        db.session.add(progress_record)

    progress_record.is_completed = True
    progress_record.completed_at = datetime.utcnow()
    progress_record.last_accessed_at = datetime.utcnow()
    db.session.commit()

    update_enrollment_progress(current_user.id, course)

    flash("Lesson completed successfully! 🎉", "success")
    return redirect(url_for("student.learn_lesson", lesson_id=lesson.id))


@student_bp.route("/lesson-pdf/<path:filename>")
@login_required
def lesson_pdf(filename):
    pdf_directory = os.path.join(current_app.root_path, "uploads", "notes")
    return send_from_directory(pdf_directory, filename)


@student_bp.post("/ai/summarize/<int:lesson_id>")
@login_required
def ai_summarize_lesson(lesson_id):
    lesson = db.get_or_404(Lesson, lesson_id)
    course = lesson.chapter.course

    enrollment = Enrollment.query.filter_by(
        user_id=current_user.id,
        course_id=course.id,
    ).first()

    if not enrollment and current_user.role != "admin":
        return jsonify({"error": "Enrollment required."}), 403

    result = summarize_lesson(lesson.title, lesson.content or "")
    practice = generate_practice_questions(
        lesson.title, lesson.content or "", num_questions=2
    )
    result["practice_questions"] = practice
    return jsonify(result)


@student_bp.post("/ai/ask")
@login_required
def ai_ask_question():
    payload = request.get_json(silent=True) or request.form
    question = (payload.get("question") or "").strip()
    lesson_id = payload.get("lesson_id")

    lesson_title = ""
    lesson_content = ""
    course_title = ""

    if lesson_id:
        try:
            lesson = db.session.get(Lesson, int(lesson_id))
            if lesson:
                enrollment = Enrollment.query.filter_by(
                    user_id=current_user.id,
                    course_id=lesson.chapter.course_id,
                ).first()
                if enrollment or current_user.role == "admin":
                    lesson_title = lesson.title
                    lesson_content = lesson.content or ""
                    course_title = lesson.chapter.course.title
        except (TypeError, ValueError):
            pass

    response = answer_study_question(
        question=question,
        lesson_title=lesson_title,
        lesson_content=lesson_content,
        course_title=course_title,
    )
    return jsonify(response)
