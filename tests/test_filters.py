import pytest

from jobpilot.models import Job

KEEP = [
    "Software Engineer II",
    "Senior Software Engineer - Java",
    "Associate, Software Engineering",
    "AVP, Java Developer",
    "Member of Technical Staff 3",
    "SDE-2, Payments",
    "Software Development Engineer II, Amazon Business",
    "Sr. Software Dev Engineer, Amazon Freight",
    "Backend Engineer (Java/Spring Boot)",
    "Full-Stack Developer",
    "Platform Engineer",
    "Lead Software Engineer- Java Full stack",
    "Senior Member of Technical Staff",
    "Assistant Vice President, Avaloq Developer",
]
DROP = [
    "Principal Software Engineer",
    "Staff Engineer",
    "Staff Software Engineer",
    "Software Engineer Intern",
    "Software Engineering Internship",
    "Engineering Manager",
    "VP, Engineering",
    "SDET II",
    "Lead Software Engineer in Test (8+ years)",
    "Software Engineer - iOS",
    "Android Developer",
    "Frontend Developer",
    "Senior Front-End Engineer, React",
    "QA Engineer",
    "Data Scientist II",
    "Solutions Architect",
    "Director of Engineering",
    "Product Manager",
    "Graduate Software Engineer",
    "Head of Platform",
    "Distinguished Engineer",
    "Lead Java Developer - Vice President - Software Engineering",
]


@pytest.mark.parametrize("title", KEEP)
def test_keep_titles(filters, title):
    assert filters.title_ok(title), title


@pytest.mark.parametrize("title", DROP)
def test_drop_titles(filters, title):
    assert not filters.title_ok(title), title


def test_frontend_with_backend_is_kept(filters):
    assert filters.title_ok("Full Stack Engineer (React + Java)")
    assert filters.title_ok("Frontend / Backend Developer")


@pytest.mark.parametrize("loc", [
    "Pune, India", "Hyderabad, Telangana, IND", "Bengaluru, Karnataka", "Bangalore",
    "Gurgaon, Haryana", "Gurugram", "Mumbai, Maharashtra, India", "Remote - India",
    "India (Remote)", "India", "Navi Mumbai", "India GCC-Puppalaguda Village",
])
def test_locations_kept(filters, loc):
    assert filters.location_ok(loc), loc


@pytest.mark.parametrize("loc", [
    "Chennai, India", "Noida, India", "Remote", "Remote - Remote", "Seattle, WA",
    "Tokyo, Japan", "", "Indianapolis, IN",
])
def test_locations_dropped(filters, loc):
    assert not filters.location_ok(loc), loc


def test_multi_location_india_kept(filters):
    assert filters.location_ok("Chennai India (+1 more)", multi_location=True)
    assert not filters.location_ok("Chennai India (+1 more)", multi_location=False)
    assert filters.location_ok("Chennai Tamil Nadu (+1 more)", multi_location=True)
    assert not filters.location_ok("Austin Texas (+2 more)", multi_location=True)


def test_matches_needs_both(filters):
    job = Job(company="X", job_id="1", title="Software Engineer II", location="Pune", url="u")
    assert filters.matches(job)
    assert not filters.matches(job.model_copy(update={"location": "London"}))
    assert not filters.matches(job.model_copy(update={"title": "Staff Engineer"}))
