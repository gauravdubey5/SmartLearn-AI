from datetime import datetime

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
from models.course import Course, Enrollment
from models.lesson import LessonProgress

courses_bp = Blueprint(
    "courses",
    __name__,
    url_prefix="/courses",
)


@courses_bp.route("/")
@login_required
def explore():
    query_text = request.args.get("q", "").strip()
    selected_category = request.args.get("category", "").strip()
    selected_level = request.args.get("level", "").strip()

    query = Course.query.filter_by(is_published=True)

    if query_text:
        pattern = f"%{query_text}%"
        query = query.filter(
            db.or_(
                Course.title.ilike(pattern),
                Course.description.ilike(pattern),
                Course.category.ilike(pattern),
            )
        )

    if selected_category:
        query = query.filter(Course.category == selected_category)

    if selected_level:
        query = query.filter(Course.level == selected_level)

    courses = query.order_by(Course.created_at.desc()).all()

    all_published = Course.query.filter_by(is_published=True).all()
    categories = sorted(
        {c.category for c in all_published if c.category}
    )

    enrolled_course_ids = {
        enrollment.course_id
        for enrollment in current_user.enrollments
    }

    return render_template(
        "student/courses.html",
        courses=courses,
        enrolled_course_ids=enrolled_course_ids,
        categories=categories,
        query_text=query_text,
        selected_category=selected_category,
        selected_level=selected_level,
    )


@courses_bp.route("/<slug>")
@login_required
def course_details(slug):
    course = (
        Course.query.filter_by(
            slug=slug,
            is_published=True,
        ).first_or_404()
    )

    enrollment = Enrollment.query.filter_by(
        user_id=current_user.id,
        course_id=course.id,
    ).first()

    chapter_first_lesson = {}
    for chapter in course.chapters:
        if chapter.is_published:
            first_pub = next(
                (l for l in chapter.lessons if l.is_published),
                None,
            )
            chapter_first_lesson[chapter.id] = first_pub

    return render_template(
        "student/course_details.html",
        course=course,
        enrollment=enrollment,
        chapter_first_lesson=chapter_first_lesson,
    )


@courses_bp.post("/<int:course_id>/enroll")
@login_required
def enroll(course_id):
    course = db.get_or_404(Course, course_id)

    if not course.is_published:
        flash("This course is not available.", "danger")
        return redirect(url_for("courses.explore"))

    existing_enrollment = Enrollment.query.filter_by(
        user_id=current_user.id,
        course_id=course.id,
    ).first()

    if existing_enrollment:
        flash("You are already enrolled in this course.", "info")
        return redirect(
            url_for("courses.course_details", slug=course.slug)
        )

    enrollment = Enrollment(
        user_id=current_user.id,
        course_id=course.id,
        progress=0,
    )
    db.session.add(enrollment)
    db.session.commit()

    flash(f"You successfully enrolled in {course.title}.", "success")
    return redirect(url_for("courses.my_courses"))


@courses_bp.route("/my-courses")
@login_required
def my_courses():
    enrollments = (
        Enrollment.query.filter_by(user_id=current_user.id)
        .order_by(Enrollment.enrolled_at.desc())
        .all()
    )

    return render_template(
        "student/my_courses.html",
        enrollments=enrollments,
    )


@courses_bp.post("/<int:course_id>/continue")
@login_required
def continue_course(course_id):
    enrollment = Enrollment.query.filter_by(
        user_id=current_user.id,
        course_id=course_id,
    ).first_or_404()

    enrollment.last_accessed_at = datetime.utcnow()
    db.session.commit()

    course = enrollment.course
    completed_ids = {
        p.lesson_id
        for p in LessonProgress.query.filter_by(
            user_id=current_user.id, is_completed=True
        ).all()
    }

    published_lessons = [
        lesson
        for ch in course.chapters
        if ch.is_published
        for lesson in ch.lessons
        if lesson.is_published
    ]

    next_lesson = next(
        (l for l in published_lessons if l.id not in completed_ids),
        published_lessons[0] if published_lessons else None,
    )

    if next_lesson:
        return redirect(
            url_for("student.learn_lesson", lesson_id=next_lesson.id)
        )

    return redirect(
        url_for("courses.course_details", slug=course.slug)
    )
