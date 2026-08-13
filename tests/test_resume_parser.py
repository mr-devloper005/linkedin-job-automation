from linkedin_job_automation.resume_parser import parse_resume_text


def test_extracts_candidate_details_skills_and_roles():
    profile = parse_resume_text(
        """Yash Nihalani
Full Stack Developer
Alwar, Rajasthan, India | +91 7737738330 | developer.yash005@gmail.com

PROFESSIONAL SUMMARY
Full Stack Developer with 1.5+ years of production experience building React and Node.js products.
TECHNICAL SKILLS
TypeScript, Next.js, React, Node.js, PostgreSQL, MongoDB, Docker, AWS
PROFESSIONAL EXPERIENCE
Full Stack Developer
Satnam Webtech, Alwar
"""
    )
    assert profile.name == "Yash Nihalani"
    assert profile.email == "developer.yash005@gmail.com"
    assert profile.phone == "+91 7737738330"
    assert profile.years_of_experience == "1.5+"
    assert "React" in profile.skills
    assert "Full Stack Developer" in profile.recommended_roles
