"""Recommendation and student analytics service for SmartLearn AI."""

from datetime import datetime, timedelta

from models.course import Course, Enrollment
from models.lesson import LessonProgress
from models.quiz import Quiz
from models.quiz_attempt import QuizAttempt


def get_recommended_courses(user_id, limit=3):
    """Recommend published courses the student is not yet enrolled in.

    Prioritizes courses matching categories the student is already studying,
    ordered by enrollment popularity and recency.
    """
    enrollments = Enrollment.query.filter_by(user_id=user_id).all()
    enrolled_ids = {e.course_id for e in enrollments}
    preferred_categories = {
        e.course.category.lower()
        for e in enrollments
        if e.course and e.course.category
    }

    candidates = (
        Course.query.filter_by(is_published=True)
        .order_by(Course.created_at.desc())
        .all()
    )

    scored = []
    for course in candidates:
        if course.id in enrolled_ids:
            continue

        score = 0
        if course.category and course.category.lower() in preferred_categories:
            score += 10
        if course.level == "Beginner" and not enrollments:
            score += 3
        score += min(len(course.enrollments), 5)
        scored.append((score, course.created_at, course))

    scored.sort(key=lambda item: (item[0], item[1]), reverse=True)
    return [item[2] for item in scored[:limit]]


def get_next_learning_actions(user_id):
    """Suggest the best next lessons and pending quizzes for a student."""
    enrollments = (
        Enrollment.query.filter_by(user_id=user_id)
        .order_by(
            Enrollment.last_accessed_at.desc(),
            Enrollment.enrolled_at.desc(),
        )
        .all()
    )

    completed_ids = {
        row.lesson_id
        for row in LessonProgress.query.filter_by(
            user_id=user_id, is_completed=True
        ).all()
    }

    passed_quiz_ids = {
        attempt.quiz_id
        for attempt in QuizAttempt.query.filter_by(
            user_id=user_id, is_completed=True, is_passed=True
        ).all()
    }

    next_lesson = None
    next_lesson_course = None
    pending_quizzes = []

    for enrollment in enrollments:
        course = enrollment.course
        if not course or not course.is_published:
            continue

        for chapter in course.chapters:
            if not chapter.is_published:
                continue

            for lesson in chapter.lessons:
                if lesson.is_published and lesson.id not in completed_ids:
                    if next_lesson is None:
                        next_lesson = lesson
                        next_lesson_course = course
                    break

            for quiz in chapter.quizzes:
                if (
                    quiz.is_published
                    and quiz.published_question_count > 0
                    and quiz.id not in passed_quiz_ids
                ):
                    pending_quizzes.append(quiz)

    return {
        "next_lesson": next_lesson,
        "next_lesson_course": next_lesson_course,
        "pending_quizzes": pending_quizzes[:4],
    }


def _compute_streaks(activity_dates, today=None):
    """Return current consecutive-day streak and 7-day Mon-Sun status."""
    if today is None:
        today = datetime.utcnow().date()

    streak = 0
    cursor = today
    if cursor not in activity_dates and (cursor - timedelta(days=1)) in activity_dates:
        cursor = cursor - timedelta(days=1)

    while cursor in activity_dates:
        streak += 1
        cursor = cursor - timedelta(days=1)

    monday = today - timedelta(days=today.weekday())
    week_days = []
    labels = ["M", "T", "W", "T", "F", "S", "S"]
    for idx in range(7):
        day = monday + timedelta(days=idx)
        week_days.append(
            {
                "label": labels[idx],
                "completed": day in activity_dates,
                "is_today": day == today,
            }
        )

    return streak, week_days


def get_student_analytics(user_id):
    """Aggregate real learning metrics, charts, assessments, and badges."""
    now = datetime.utcnow()
    today = now.date()
    week_ago = now - timedelta(days=7)

    enrollments = (
        Enrollment.query.filter_by(user_id=user_id)
        .order_by(
            Enrollment.last_accessed_at.desc(),
            Enrollment.enrolled_at.desc(),
        )
        .all()
    )

    completed_progress = LessonProgress.query.filter_by(
        user_id=user_id, is_completed=True
    ).all()

    completed_attempts = (
        QuizAttempt.query.filter_by(user_id=user_id, is_completed=True)
        .order_by(QuizAttempt.submitted_at.desc())
        .all()
    )

    completed_this_week = sum(
        1
        for p in completed_progress
        if p.completed_at and p.completed_at >= week_ago
    )

    avg_score = 0.0
    if completed_attempts:
        avg_score = round(
            sum(a.percentage for a in completed_attempts) / len(completed_attempts),
            1,
        )

    activity_dates = set()
    daily_minutes = {today - timedelta(days=offset): 0 for offset in range(6, -1, -1)}

    for prog in completed_progress:
        ts = prog.completed_at or prog.last_accessed_at
        if ts:
            d = ts.date()
            activity_dates.add(d)
            if d in daily_minutes:
                daily_minutes[d] += 25

    for attempt in completed_attempts:
        ts = attempt.submitted_at or attempt.started_at
        if ts:
            d = ts.date()
            activity_dates.add(d)
            if d in daily_minutes:
                mins = max(5, round((attempt.duration_seconds or 300) / 60))
                daily_minutes[d] += mins

    streak_days, week_days_status = _compute_streaks(activity_dates, today=today)

    max_mins = max(daily_minutes.values()) if daily_minutes else 0
    chart_bars = []
    for day, mins in daily_minutes.items():
        height_pct = int(round((mins / max_mins) * 90)) if max_mins > 0 and mins > 0 else 8
        chart_bars.append(
            {
                "day": day.strftime("%a"),
                "minutes": mins,
                "height": max(8, min(100, height_pct)),
                "active": day == today,
            }
        )

    total_week_minutes = sum(daily_minutes.values())
    total_study_hours = total_week_minutes // 60
    total_study_rem_mins = total_week_minutes % 60
    daily_avg_mins = round(total_week_minutes / 7)
    most_active_bar = max(chart_bars, key=lambda b: b["minutes"]) if chart_bars else None
    most_active_day = (
        most_active_bar["day"]
        if most_active_bar and most_active_bar["minutes"] > 0
        else "—"
    )

    # Active enrollment info
    active_enrollment = enrollments[0] if enrollments else None
    active_course_meta = None
    if active_enrollment and active_enrollment.course:
        course = active_enrollment.course
        published_lessons = [
            lesson
            for ch in course.chapters
            if ch.is_published
            for lesson in ch.lessons
            if lesson.is_published
        ]
        completed_ids = {p.lesson_id for p in completed_progress}
        completed_in_course = sum(
            1 for l in published_lessons if l.id in completed_ids
        )
        next_uncompleted = next(
            (l for l in published_lessons if l.id not in completed_ids),
            published_lessons[0] if published_lessons else None,
        )
        active_course_meta = {
            "total_lessons": len(published_lessons),
            "completed_lessons": completed_in_course,
            "next_lesson": next_uncompleted,
        }

    # Available assessments from enrolled courses
    enrolled_course_ids = [e.course_id for e in enrollments]
    available_quizzes = []
    if enrolled_course_ids:
        all_quizzes = (
            Quiz.query.filter_by(is_published=True)
            .order_by(Quiz.created_at.desc())
            .all()
        )
        for quiz in all_quizzes:
            if (
                quiz.chapter
                and quiz.chapter.is_published
                and quiz.chapter.course_id in enrolled_course_ids
                and quiz.published_question_count > 0
            ):
                available_quizzes.append(quiz)

    # Recent activity feed
    activities = []
    for prog in completed_progress:
        if prog.completed_at and prog.lesson:
            activities.append(
                {
                    "type": "completed",
                    "icon": "fa-solid fa-check",
                    "title": "Completed a lesson",
                    "subtitle": prog.lesson.title,
                    "timestamp": prog.completed_at,
                }
            )
    for attempt in completed_attempts:
        if attempt.submitted_at and attempt.quiz:
            activities.append(
                {
                    "type": "test",
                    "icon": "fa-solid fa-file-circle-check",
                    "title": f"Scored {attempt.percentage:.0f}% in a quiz",
                    "subtitle": attempt.quiz.title,
                    "timestamp": attempt.submitted_at,
                }
            )
    for enr in enrollments:
        if enr.enrolled_at and enr.course:
            activities.append(
                {
                    "type": "course",
                    "icon": "fa-solid fa-book-open",
                    "title": "Enrolled in a course",
                    "subtitle": enr.course.title,
                    "timestamp": enr.enrolled_at,
                }
            )
    activities.sort(key=lambda item: item["timestamp"], reverse=True)

    # Achievements / badges
    passed_count = sum(1 for a in completed_attempts if a.is_passed)
    perfect_count = sum(1 for a in completed_attempts if a.percentage >= 100)
    finished_courses = sum(1 for e in enrollments if (e.progress or 0) >= 100)

    achievements = [
        {
            "title": "Course Explorer",
            "description": "Enroll in your first course",
            "icon": "fa-solid fa-compass",
            "unlocked": len(enrollments) >= 1,
        },
        {
            "title": "First Lesson",
            "description": "Complete your first lesson",
            "icon": "fa-solid fa-book-open-reader",
            "unlocked": len(completed_progress) >= 1,
        },
        {
            "title": "Quiz Achiever",
            "description": "Pass your first chapter quiz",
            "icon": "fa-solid fa-medal",
            "unlocked": passed_count >= 1,
        },
        {
            "title": "Course Finisher",
            "description": "Reach 100% progress in a course",
            "icon": "fa-solid fa-graduation-cap",
            "unlocked": finished_courses >= 1,
        },
        {
            "title": "Consistent Learner",
            "description": "Maintain a 3-day study streak",
            "icon": "fa-solid fa-fire",
            "unlocked": streak_days >= 3,
        },
        {
            "title": "Perfect Score",
            "description": "Score 100% on any assessment",
            "icon": "fa-solid fa-star",
            "unlocked": perfect_count >= 1,
        },
    ]

    return {
        "enrollments": enrollments,
        "enrolled_courses": len(enrollments),
        "active_enrollment": active_enrollment,
        "active_course_meta": active_course_meta,
        "completed_lessons_count": len(completed_progress),
        "completed_this_week": completed_this_week,
        "average_score": avg_score,
        "quiz_attempts_count": len(completed_attempts),
        "streak_days": streak_days,
        "week_days_status": week_days_status,
        "chart_bars": chart_bars,
        "total_study_time": f"{total_study_hours}h {total_study_rem_mins:02d}m",
        "daily_average_time": f"{daily_avg_mins // 60}h {daily_avg_mins % 60:02d}m",
        "most_active_day": most_active_day,
        "available_quizzes": available_quizzes[:4],
        "recent_activities": activities[:5],
        "achievements": achievements,
        "recommended_courses": get_recommended_courses(user_id, limit=3),
        "next_actions": get_next_learning_actions(user_id),
    }
