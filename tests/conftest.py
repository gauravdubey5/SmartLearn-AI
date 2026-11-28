import pytest

from app import create_app
from models import db
from models.chapter import Chapter
from models.course import Course
from models.lesson import Lesson
from models.option import Option
from models.question import Question
from models.quiz import Quiz
from models.user import User


@pytest.fixture
def app(tmp_path):
    db_file = tmp_path / "test_smartlearn.db"
    application = create_app(
        {
            "TESTING": True,
            "SQLALCHEMY_DATABASE_URI": f"sqlite:///{db_file}",
            "SECRET_KEY": "test-secret-key",
        }
    )

    with application.app_context():
        db.create_all()
        yield application
        db.session.remove()
        db.drop_all()


@pytest.fixture
def client(app):
    return app.test_client()


@pytest.fixture
def student_user(app):
    user = User(name="Test Student", email="student@example.com", role="student")
    user.set_password("password123")
    db.session.add(user)
    db.session.commit()
    return user


@pytest.fixture
def admin_user(app):
    user = User(name="Test Admin", email="admin@example.com", role="admin")
    user.set_password("adminpass123")
    db.session.add(user)
    db.session.commit()
    return user


@pytest.fixture
def sample_course_bundle(app):
    course = Course(
        title="Azure Cloud Fundamentals",
        slug="azure-cloud-fundamentals",
        category="Cloud Computing",
        description="Learn cloud architecture, virtual networks, storage, and security on Azure.",
        level="Beginner",
        duration="4 Weeks",
        is_published=True,
    )
    db.session.add(course)
    db.session.flush()

    chapter = Chapter(
        course_id=course.id,
        title="Cloud Networking Basics",
        description="Subnets, VNets, and routing.",
        position=1,
        is_published=True,
    )
    db.session.add(chapter)
    db.session.flush()

    lesson = Lesson(
        chapter_id=chapter.id,
        title="Introduction to Virtual Networks",
        content=(
            "Azure Virtual Network enables Azure resources to securely communicate "
            "with each other, the internet, and on-premises networks. Subnets divide "
            "a virtual network into smaller address spaces for better isolation and security."
        ),
        duration="15 minutes",
        position=1,
        is_published=True,
    )
    db.session.add(lesson)

    quiz = Quiz(
        chapter_id=chapter.id,
        title="Networking Basics Quiz",
        description="Verify your understanding of virtual networks.",
        instructions="Select the best answer for each question.",
        time_limit=15,
        passing_percentage=50,
        max_attempts=2,
        negative_marking=True,
        negative_marks=0.5,
        show_result_immediately=True,
        show_correct_answers=True,
        is_published=True,
    )
    db.session.add(quiz)
    db.session.flush()

    q1 = Question(
        quiz_id=quiz.id,
        title="VNet Purpose",
        question_text="What does an Azure Virtual Network enable?",
        explanation="VNets provide isolated networking for Azure resources.",
        difficulty="Easy",
        marks=2,
        position=1,
        question_type="mcq",
        is_published=True,
    )
    q2 = Question(
        quiz_id=quiz.id,
        title="Subnetting",
        question_text="Why are subnets used inside a Virtual Network?",
        explanation="Subnets segment address space and improve security.",
        difficulty="Medium",
        marks=2,
        position=2,
        question_type="mcq",
        is_published=True,
    )
    db.session.add_all([q1, q2])
    db.session.flush()

    opt1_a = Option(
        question_id=q1.id, option_key="A", option_text="Secure resource communication", position=1, is_correct=True
    )
    opt1_b = Option(
        question_id=q1.id, option_key="B", option_text="Photo editing", position=2, is_correct=False
    )
    opt2_a = Option(
        question_id=q2.id, option_key="A", option_text="To segment address spaces", position=1, is_correct=True
    )
    opt2_b = Option(
        question_id=q2.id, option_key="B", option_text="To delete databases", position=2, is_correct=False
    )
    db.session.add_all([opt1_a, opt1_b, opt2_a, opt2_b])

    quiz.update_total_questions()
    quiz.update_total_marks()
    db.session.commit()

    return {
        "course": course,
        "chapter": chapter,
        "lesson": lesson,
        "quiz": quiz,
        "questions": [q1, q2],
        "options": {
            "q1_correct": opt1_a,
            "q1_wrong": opt1_b,
            "q2_correct": opt2_a,
            "q2_wrong": opt2_b,
        },
    }
