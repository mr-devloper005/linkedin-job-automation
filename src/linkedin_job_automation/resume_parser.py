from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Dict, Iterable, List


SKILL_ALIASES: Dict[str, tuple] = {
    "JavaScript": ("javascript", "es6"),
    "TypeScript": ("typescript",),
    "Python": ("python",),
    "Java": ("java",),
    "C#": ("c#", ".net"),
    "PHP": ("php",),
    "Go": ("golang", " go "),
    "React": ("react.js", "reactjs", "react "),
    "Next.js": ("next.js", "nextjs"),
    "Angular": ("angular",),
    "Vue.js": ("vue.js", "vuejs"),
    "Node.js": ("node.js", "nodejs"),
    "Express.js": ("express.js", "expressjs"),
    "Django": ("django",),
    "FastAPI": ("fastapi",),
    "Flask": ("flask",),
    "REST APIs": ("rest api", "restful"),
    "GraphQL": ("graphql",),
    "PostgreSQL": ("postgresql", "postgres"),
    "MongoDB": ("mongodb",),
    "MySQL": ("mysql",),
    "Redis": ("redis",),
    "Prisma": ("prisma",),
    "SQL": (" sql", "sql,"),
    "Docker": ("docker",),
    "Kubernetes": ("kubernetes",),
    "AWS": ("aws", "amazon web services"),
    "GCP": ("google cloud", "gcp"),
    "Azure": ("azure",),
    "CI/CD": ("ci/cd", "continuous integration"),
    "Git": ("github", "gitlab", " git"),
    "Linux": ("linux",),
    "Nginx": ("nginx",),
    "Tailwind CSS": ("tailwind",),
    "HTML": ("html5", "html"),
    "CSS": ("css3", "css"),
    "Playwright": ("playwright",),
    "Jest": ("jest",),
    "OpenAI API": ("openai api",),
    "LLM": ("large language model", "llm"),
    "Web Scraping": ("web scraping",),
    "Automation": ("workflow automation", "automation"),
    "WordPress": ("wordpress",),
    "SEO": ("seo",),
    "Agile": ("agile", "scrum"),
    "System Design": ("system design",),
}

ROLE_RULES = (
    (("full stack", "full-stack"), "Full Stack Developer"),
    (("frontend", "front end", "react", "next.js"), "Frontend Developer"),
    (("backend", "back end", "node.js", "express.js"), "Backend Developer"),
    (("python", "django", "fastapi"), "Python Developer"),
    (("devops", "docker", "kubernetes", "aws"), "DevOps Engineer"),
    (("data analyst", "power bi", "tableau"), "Data Analyst"),
    (("data scientist", "machine learning"), "Data Scientist"),
    (("product manager",), "Product Manager"),
    (("sales", "business development"), "Sales Executive"),
    (("digital marketing", "marketing specialist", "marketing manager"), "Digital Marketing Specialist"),
    (("accountant", "accounting", "finance"), "Accountant"),
    (("human resources", "recruiter", " hr "), "HR Specialist"),
    (("graphic design", "figma", "ui/ux"), "UI/UX Designer"),
)


@dataclass(frozen=True)
class ResumeProfile:
    name: str
    headline: str
    email: str
    phone: str
    location: str
    years_of_experience: str
    current_company: str
    skills: List[str]
    recommended_roles: List[str]
    summary: str
    raw_text: str

    def public_dict(self) -> dict:
        value = asdict(self)
        value.pop("raw_text", None)
        return value


def extract_text(path: Path) -> str:
    suffix = path.suffix.lower()
    if suffix == ".pdf":
        from pypdf import PdfReader

        return "\n".join(page.extract_text() or "" for page in PdfReader(str(path)).pages)
    if suffix == ".docx":
        from docx import Document

        document = Document(str(path))
        return "\n".join(paragraph.text for paragraph in document.paragraphs)
    raise ValueError("Resume must be a PDF or DOCX file")


def _first_match(pattern: str, text: str) -> str:
    match = re.search(pattern, text, re.I | re.M)
    return match.group(1).strip() if match else ""


def _clean_lines(text: str) -> List[str]:
    return [re.sub(r"\s+", " ", line).strip(" |\t") for line in text.splitlines() if line.strip()]


def _skills(text: str) -> List[str]:
    lowered = text.casefold()
    found = []
    for canonical, aliases in SKILL_ALIASES.items():
        if any(
            re.search(r"(?<![a-z0-9]){}(?![a-z0-9])".format(re.escape(alias.strip().casefold())), lowered)
            for alias in aliases
        ):
            found.append(canonical)
    return found


def _recommended_roles(text: str, headline: str, skills: Iterable[str]) -> List[str]:
    haystack = " {} {} ".format(headline, text[:5000]).casefold()
    roles = []
    if headline and 2 <= len(headline.split()) <= 8 and not re.search(r"@|\d", headline):
        roles.append(headline.title().replace("Next.Js", "Next.js").replace("Node.Js", "Node.js"))
    for terms, role in ROLE_RULES:
        if any(term in haystack for term in terms) and role not in roles:
            roles.append(role)
    skill_set = set(skills)
    if "Next.js" in skill_set and "Next.js Developer" not in roles:
        roles.append("Next.js Developer")
    if "React" in skill_set and "React Developer" not in roles:
        roles.append("React Developer")
    if "Node.js" in skill_set and "Node.js Developer" not in roles:
        roles.append("Node.js Developer")
    if not roles:
        roles.append("Software Engineer")
    return roles[:6]


def parse_resume_text(text: str) -> ResumeProfile:
    lines = _clean_lines(text)
    email = _first_match(r"([A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,})", text)
    phone = _first_match(r"((?:\+?\d[\d\s()-]{8,}\d))", text)
    name = next((line.title() for line in lines[:5] if 1 < len(line.split()) <= 5 and not re.search(r"@|\d|resume", line, re.I)), "")
    headline = ""
    if name:
        name_index = next((index for index, line in enumerate(lines) if line.casefold() == name.casefold()), 0)
        if name_index + 1 < len(lines):
            headline = lines[name_index + 1]
    contact_line = next((line for line in lines[:10] if email and email in line), "")
    location = contact_line.split("|")[0].strip() if "|" in contact_line else ""
    years = _first_match(r"(\d+(?:\.\d+)?\+?)\s+years?\s+(?:of\s+)?(?:production\s+)?experience", text)
    company = ""
    experience_match = re.search(r"PROFESSIONAL EXPERIENCE\s+[^\n]+\s+([^\n]+)", text, re.I)
    if experience_match:
        company = experience_match.group(1).split(",")[0].strip()
    summary_match = re.search(r"PROFESSIONAL SUMMARY\s+(.+?)(?:KEY ACHIEVEMENTS|TECHNICAL SKILLS|PROFESSIONAL EXPERIENCE)", text, re.I | re.S)
    summary = re.sub(r"\s+", " ", summary_match.group(1)).strip() if summary_match else ""
    skills = _skills(text)
    return ResumeProfile(
        name=name,
        headline=headline,
        email=email,
        phone=re.sub(r"\s+", " ", phone),
        location=location,
        years_of_experience=years,
        current_company=company,
        skills=skills,
        recommended_roles=_recommended_roles(text, headline, skills),
        summary=summary[:1200],
        raw_text=text,
    )


def parse_resume(path: Path) -> ResumeProfile:
    if not path.is_file():
        raise FileNotFoundError("Resume not found at {}".format(path))
    return parse_resume_text(extract_text(path))


def save_resume_profile(profile: ResumeProfile, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(profile.public_dict(), ensure_ascii=False, indent=2), encoding="utf-8")


def load_resume_profile(path: Path) -> dict:
    if not path.is_file():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))
