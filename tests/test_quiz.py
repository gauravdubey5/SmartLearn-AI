from models import db
from models.course import Course, Enrollment
from models.quiz import Quiz
from models.quiz_attempt import QuizAttempt
from tests.test_auth import login


def test_admin_course_chapter_lesson_quiz_crud(client, admin_user, app):
    login(client, admin_user.email, "adminpass123")

    # Dashboard & all tests page
    assert client.get("/admin/dashboard").status_code == 200
    assert client.get("/admin/tests").status_code == 200

    # Create course
    resp = client.post(
        "/admin/courses/add",
        data={
            "title": "Python Mastery",
            "category": "Programming",
            "description": "Complete Python course.",
            "level": "Beginner",
            "duration": "3 Weeks",
            "is_published": "on",
        },
        follow_redirects=True,
    )
    assert b"Course created successfully" in resp.data

    with app.app_context():
        course = Course.query.filter_by(title="Python Mastery").first()
        assert course is not None
        course_id = course.id

    # Add chapter
    resp = client.post(
        f"/admin/courses/{course_id}/chapters",
        data={"title": "Functions", "description": "Learn Python functions.", "position": "1"},
        follow_redirects=True,
    )
    assert b"Chapter added successfully" in resp.data

    with app.app_context():
        course = db.session.get(Course, course_id)
        chapter_id = course.chapters[0].id

    # Add lesson
    resp = client.post(
        f"/admin/chapters/{chapter_id}/lessons/add",
        data={
            "title": "Defining Functions",
            "content": "Functions in Python are defined using the def keyword.",
            "duration": "12 minutes",
            "position": "1",
            "is_published": "on",
        },
        follow_redirects=True,
    )
    assert b"Lesson created successfully" in resp.data

    # Add quiz
    resp = client.post(
        f"/admin/chapters/{chapter_id}/quizzes/add",
        data={
            "title": "Functions Quiz",
            "description": "Quick check",
            "time_limit": "10",
            "passing_percentage": "50",
            "max_attempts": "2",
            "is_published": "on",
            "show_result_immediately": "on",
            "show_correct_answers": "on",
        },
        follow_redirects=True,
    )
    assert b"Quiz created successfully" in resp.data

    with app.app_context():
        quiz = Quiz.query.filter_by(title="Functions Quiz").first()
        quiz_id = quiz.id

    # Add question
    resp = client.post(
        f"/admin/quizzes/{quiz_id}/questions/add",
        data={
            "title": "Keyword",
            "question_text": "Which keyword defines a function in Python?",
            "difficulty": "Easy",
            "marks": "2",
            "position": "1",
            "question_type": "mcq",
        },
        follow_redirects=True,
    )
    assert b"Question added successfully" in resp.data

    with app.app_context():
        quiz = db.session.get(Quiz, quiz_id)
        question_id = quiz.questions[0].id

    # Manage options page renders HTML, not Python code
    resp = client.get(f"/admin/questions/{question_id}/options")
    assert resp.status_code == 200
    assert b"@admin_bp.route" not in resp.data
    assert b"Add Option" in resp.data

    # Add option
    resp = client.post(
        f"/admin/questions/{question_id}/options/add",
        data={
            "option_key": "A",
            "option_text": "def",
            "position": "1",
            "is_correct": "on",
        },
        follow_redirects=True,
    )
    assert b"Option added successfully" in resp.data


def test_student_course_enrollment_lesson_progress_and_ai(
    client, student_user, sample_course_bundle, app
):
    login(client, student_user.email, "password123")
    course = sample_course_bundle["course"]
    lesson = sample_course_bundle["lesson"]

    # Explore & search filter
    resp = client.get("/courses/?q=Azure&level=Beginner")
    assert resp.status_code == 200
    assert b"Azure Cloud Fundamentals" in resp.data

    # Enroll
    resp = client.post(f"/courses/{course.id}/enroll", follow_redirects=True)
    assert b"successfully enrolled" in resp.data

    # Duplicate enroll prevented
    resp = client.post(f"/courses/{course.id}/enroll", follow_redirects=True)
    assert b"already enrolled" in resp.data

    # Learn lesson
    resp = client.get(f"/student/learn/{lesson.id}")
    assert resp.status_code == 200
    assert b"Introduction to Virtual Networks" in resp.data
    assert b"Networking Basics Quiz" in resp.data

    # Mark lesson complete
    resp = client.post(f"/student/lessons/{lesson.id}/complete", follow_redirects=True)
    assert b"Lesson completed successfully" in resp.data

    with app.app_context():
        enr = Enrollment.query.filter_by(user_id=student_user.id, course_id=course.id).first()
        assert enr.progress == 100.0

    # AI Summarize endpoint
    resp = client.post(f"/student/ai/summarize/{lesson.id}")
    assert resp.status_code == 200
    data = resp.get_json()
    assert "summary" in data and len(data["summary"]) > 0
    assert "key_points" in data

    # AI Ask Tutor endpoint
    resp = client.post(
        "/student/ai/ask",
        json={"question": "What do subnets do?", "lesson_id": lesson.id},
    )
    assert resp.status_code == 200
    qa = resp.get_json()
    assert "subnets" in qa["answer"].lower() or "virtual network" in qa["answer"].lower()


def test_student_full_quiz_flow_and_negative_marking(
    client, student_user, sample_course_bundle, app
):
    login(client, student_user.email, "password123")
    course = sample_course_bundle["course"]
    quiz = sample_course_bundle["quiz"]
    q1, q2 = sample_course_bundle["questions"]
    opts = sample_course_bundle["options"]

    # Cannot start quiz before enrolling
    resp = client.get(f"/tests/{quiz.id}/start", follow_redirects=True)
    assert b"enroll in this course" in resp.data

    # Enroll
    client.post(f"/courses/{course.id}/enroll")

    # Assessments hub & overview
    resp = client.get("/tests/")
    assert resp.status_code == 200
    assert b"Networking Basics Quiz" in resp.data

    resp = client.get(f"/tests/{quiz.id}/overview")
    assert resp.status_code == 200
    assert b"Start Quiz" in resp.data

    # Start quiz
    resp = client.get(f"/tests/{quiz.id}/start", follow_redirects=False)
    assert resp.status_code == 302
    assert "/tests/attempt/" in resp.location

    with app.app_context():
        attempt = QuizAttempt.query.filter_by(user_id=student_user.id, quiz_id=quiz.id).first()
        attempt_id = attempt.id

    # Take quiz renders question 1
    resp = client.get(f"/tests/attempt/{attempt_id}")
    assert resp.status_code == 200
    assert b"What does an Azure Virtual Network enable?" in resp.data

    # Answer Q1 correctly & advance to Q2
    resp = client.post(
        f"/tests/attempt/{attempt_id}/save",
        data={
            "question_id": q1.id,
            "option_id": opts["q1_correct"].id,
            "next_question": "2",
        },
        follow_redirects=True,
    )
    assert b"Why are subnets used inside a Virtual Network?" in resp.data

    # Toggle review on Q2
    resp = client.post(
        f"/tests/attempt/{attempt_id}/review/{q2.id}",
        follow_redirects=True,
    )
    assert b"Unmark Review" in resp.data

    # Answer Q2 wrongly (triggers negative marking: +2 - 0.5 = 1.5 / 4 = 37.5% -> FAIL)
    client.post(
        f"/tests/attempt/{attempt_id}/save",
        data={
            "question_id": q2.id,
            "option_id": opts["q2_wrong"].id,
            "next_question": "2",
        },
        follow_redirects=True,
    )

    # Autosave endpoint
    auto_resp = client.post(f"/tests/attempt/{attempt_id}/autosave")
    assert auto_resp.status_code == 200
    assert auto_resp.get_json()["success"] is True

    # Submit quiz
    resp = client.post(f"/tests/attempt/{attempt_id}/submit", follow_redirects=True)
    assert resp.status_code == 200
    assert b"Quiz submitted successfully" in resp.data
    assert b"1.5" in resp.data
    assert b"FAIL" in resp.data

    # Dashboard reflects real score & completed lesson/quiz stats
    dash = client.get("/student/dashboard")
    assert dash.status_code == 200
    assert b"Azure Cloud Fundamentals" in dash.data
