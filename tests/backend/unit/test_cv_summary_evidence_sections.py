"""The CV summary evidence of a CV in the usual form: headings and lists, not one labelled line.

All CVs here are invented. The selector gives only names of the catalogue (NFR-07).
"""

import pytest

from app.profiles.cv_summary_evidence import MAX_QUALIFICATION_LINE_CHARS, select_summary_evidence

ENGLISH_CV = """\
Deniz Ornek
deniz.ornek@example.invalid | +90 555 000 00 00 | Istanbul

EDUCATION
Istanbul Technical University, BSc Computer Engineering, 2023-2027

TECHNICAL SKILLS
Languages: Python, Java, C++, SQL
Backend & AI: FastAPI, Flask, REST, PyTorch
Frontend: React, Next.js, TypeScript
Data & tools: PostgreSQL, Git, Docker, Pandas

EXPERIENCE
Software intern, Northwind Lab (2026)
- Wrote the requirements of a web project with one team member.
- The service did not need a new database, so no migration was necessary.

SELECTED PROJECTS
Campus map: a route planner for students.

ADDITIONAL
Interests: Robotics, Computer vision
"""

TURKISH_CV = """\
Elif Deneme
İstanbul

EĞİTİM
İstanbul Teknik Üniversitesi, Bilgisayar Mühendisliği

TEKNİK BECERİLER
Programlama dilleri: Python, C#, JavaScript
Araçlar: Git, Docker, Linux
Makine öğrenmesi, Veri analizi

İLGİ ALANLARI
Yapay zekâ, Robotik, Siber güvenlik

DENEYİM
Stajyer, bir yazılım şirketi. Ekipte eksik kalan işleri tamamladım.
"""


def test_an_english_cv_with_a_skills_heading_and_sub_labels():
    evidence = select_summary_evidence(ENGLISH_CV)
    assert evidence == (
        "Skills: Python, Java, C++, SQL, FastAPI, Flask, REST, PyTorch, React, Next.js, "
        "TypeScript, PostgreSQL, Git, Docker, Pandas\n"
        "Interests: Robotics, Computer vision"
    )
    assert select_summary_evidence(evidence) == evidence  # the worker checks this


def test_a_turkish_cv_gives_the_english_names_of_the_entries():
    evidence = select_summary_evidence(TURKISH_CV)
    assert evidence == (
        "Skills: Python, C#, JavaScript, Git, Docker, Linux, Machine learning, Data analysis\n"
        "Interests: Artificial intelligence, Robotics, Cybersecurity"
    )
    assert select_summary_evidence(evidence) == evidence


@pytest.mark.parametrize(
    "source, expected",
    [
        # a heading with no colon, one item for each line, bullets
        ("Skills\n• Python\n• SQL\n- React (Next.js)", "Skills: Python, SQL, React, Next.js"),
        ("SKILLS & TOOLS\nPython | SQL | Docker", "Skills: Python, SQL, Docker"),
        # a version, a level, and two things in one item
        (
            "Skills: Python 3.11 (advanced), HTML/CSS, CI/CD, UI/UX design",
            "Skills: Python, HTML, CSS, CI/CD, UI/UX design",
        ),
        # a sub-label on its own line, and the name of a skills heading as a sub-label
        ("TECHNICAL SKILLS\nLanguages:\nPython, Java", "Skills: Python, Java"),
        (
            "TECHNICAL SKILLS\nTools: Git, Docker\n\nLanguages: Python",
            "Skills: Git, Docker, Python",
        ),
        # a heading that the selector does not know ends the section; an item in capital
        # letters alone on its line does not
        ("SKILLS\nPython\nMISCELLANEOUS\nDocker", "Skills: Python"),
        ("SKILLS\nPython\nSQL\nDocker", "Skills: Python, SQL, Docker"),
        # other spellings, with and without Turkish letters, give the entry once
        (
            "Beceriler: ReactJS, node js, makine ogrenmesi, Machine learning",
            "Skills: React, Node.js, Machine learning",
        ),
        # a labelled list of technologies in a project counts; the text of the project does not
        (
            "PROJECTS\nRoute planner with Kubernetes\nTechnologies: React, Node.js",
            "Skills: React, Node.js",
        ),
        # a list on its heading line ends at the first empty line
        (
            "Skills: Python, SQL\n\nYeni teknolojileri öğrenmek için istekliyim.",
            "Skills: Python, SQL",
        ),
        ("Skills: Python\n\nDocker", "Skills: Python"),
        # the next known heading ends the section, also with no empty line
        ("SKILLS\nPython\nEXPERIENCE\nDocker", "Skills: Python"),
        # a word like "not" in another section does not deny the CV
        ("Skills: Python\n\nEXPERIENCE\nI did not use a framework.", "Skills: Python"),
        # only names of the catalogue leave the section
        (
            "SKILLS\nPython, Deniz Ornek, 0555 000 00 00, deniz@example.invalid",
            "Skills: Python",
        ),
        # Three layouts of a PDF. 1: tags in one line, with only spaces between them. The line
        # counts only when every word of it is a part of an entry, the longest spelling first.
        (
            "SKILLS\nPython Java React Docker SQL Git",
            "Skills: Python, Java, React, Docker, SQL, Git",
        ),
        (
            "SKILLS\nPython SQL Server Machine learning",
            "Skills: Python, Microsoft SQL Server, Machine learning",
        ),
        ("SKILLS\nPYTHON SQL CSS\nGit", "Skills: Python, SQL, CSS, Git"),
        ("INTERESTS\nRobotics Computer vision", "Interests: Robotics, Computer vision"),
        ("SKILLS\nPython used with Docker", ""),
        # 2: a row of a table, the heading in capital letters and its list on one line
        ("SKILLS Python, Java, SQL, React", "Skills: Python, Java, SQL, React"),
        ("SKILLS & TOOLS Git | Docker\nPython", "Skills: Git, Docker, Python"),
        ("TECHNICAL SKILLS\nTOOLS Git, Docker\nPython", "Skills: Git, Docker, Python"),
        # the next row ends the section: a tool in the text of the experience is not read
        ("SKILLS Python, Java\nEXPERIENCE Intern in a team, Docker", "Skills: Python, Java"),
        # not a row: small letters, no list, or no entry in the list
        ("Skills Python, Java", ""),
        ("SKILLS Python\nDocker", ""),
        ("SKILLS we need, among others\nDocker", ""),
        # a row with a doubt opens nothing, and the other sections stay
        ("SKILLS Python, no Java\nINTERESTS\nRobotics", "Interests: Robotics"),
        # 3: a heading with a space between its letters, known or not, is a heading
        ("S K I L L S\nPython, SQL\nE X P E R I E N C E\nDocker", "Skills: Python, SQL"),
        ("T E K N İ K B E C E R İ L E R\nPython", "Skills: Python"),
        ("SKILLS\nPython\nA C H I E V E M E N T S\nDocker", "Skills: Python"),
    ],
)
def test_sections_and_lists(source, expected):
    assert select_summary_evidence(source) == expected


@pytest.mark.parametrize(
    "source, expected",
    [
        (
            "TECHNICAL SKILLS\nPython, SQL\nNo experience with Java\n\nINTERESTS\nRobotics",
            "Skills: Python, SQL\nInterests: Robotics",
        ),
        ("BECERİLER\nPython\nJava bilmiyorum", "Skills: Python"),
        # One sentence of doubt in a section: the other lines of the section stay.
        (
            "SKILLS\nR, Python, SQL\nI have not worked with deep learning.\nPower BI, Excel",
            "Skills: R, Python, SQL, Power BI, Excel",
        ),
        (
            "INTERESTS\nComputer vision, robotics\n"
            "I have no experience with Kubernetes and I want to learn Rust.",
            "Interests: Computer vision, Robotics",
        ),
        # The sentence goes on in the next line: the doubt has both lines.
        (
            "SKILLS\nPython, SQL\nI have no experience\nwith Kubernetes or Rust.\nDocker",
            "Skills: Python, SQL, Docker",
        ),
        # A doubt with no end of sentence has the lines after it, to the empty line.
        ("SKILLS\nPython\nI want to learn:\nRust, Go\n\nDocker", "Skills: Python, Docker"),
        ("SKILLS\nPython\nNo experience with\nKubernetes\nDocker\n\nSQL", "Skills: Python, SQL"),
        # Each bullet is one item.
        ("SKILLS\n- Python\n- No experience with Kubernetes\n- Docker", "Skills: Python, Docker"),
        # The next heading ends the doubt, also with no empty line (the text of a PDF).
        (
            "SKILLS\nPython\nNo experience with Kubernetes\nINTERESTS\nRobotics",
            "Skills: Python\nInterests: Robotics",
        ),
    ],
)
def test_a_doubt_takes_away_its_sentence_and_not_its_section(source, expected):
    assert select_summary_evidence(source) == expected


@pytest.mark.parametrize(
    "source",
    [
        "I used Python and Docker in a project.",  # prose is never read
        "Example CV\nTECHNICAL SKILLS\nPython",
        "Skills I do not have:\nPython",  # a heading with a doubt denies the document
        "SKILLS\nPython, " + "x" * MAX_QUALIFICATION_LINE_CHARS,
        "SKILLS\nPython\nNo experience with " + "x" * MAX_QUALIFICATION_LINE_CHARS,
    ],
)
def test_the_document_is_still_denied(source):
    assert select_summary_evidence(source) == ""
