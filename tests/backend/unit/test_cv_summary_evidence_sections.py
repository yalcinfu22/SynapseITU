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
        # other names of the headings
        (
            "EXPERIENCE\nIntern\nComputer Skills\nPython, SQL\nEDUCATION\nDocker",
            "Skills: Python, SQL",
        ),
        (
            "EXPERIENCE\nIntern\nSoftware Skills\nPython, SQL\nEDUCATION\nDocker",
            "Skills: Python, SQL",
        ),
        (
            "EXPERIENCE\nIntern\nProgramming Skills\nPython, SQL\nEDUCATION\nDocker",
            "Skills: Python, SQL",
        ),
        ("EXPERIENCE\nIntern\nIT Skills\nPython, SQL\nEDUCATION\nDocker", "Skills: Python, SQL"),
        (
            "EXPERIENCE\nIntern\nDigital Skills\nPython, SQL\nEDUCATION\nDocker",
            "Skills: Python, SQL",
        ),
        (
            "EXPERIENCE\nIntern\nProfessional Skills\nPython, SQL\nEDUCATION\nDocker",
            "Skills: Python, SQL",
        ),
        ("EXPERIENCE\nIntern\nKey Skills\nPython, SQL\nEDUCATION\nDocker", "Skills: Python, SQL"),
        ("EXPERIENCE\nIntern\nHard Skills\nPython, SQL\nEDUCATION\nDocker", "Skills: Python, SQL"),
        (
            "EXPERIENCE\nIntern\nLaboratory Skills\nPython, SQL\nEDUCATION\nDocker",
            "Skills: Python, SQL",
        ),
        (
            "EXPERIENCE\nIntern\nEngineering Skills\nPython, SQL\nEDUCATION\nDocker",
            "Skills: Python, SQL",
        ),
        (
            "EXPERIENCE\nIntern\nSkills Summary\nPython, SQL\nEDUCATION\nDocker",
            "Skills: Python, SQL",
        ),
        ("EXPERIENCE\nIntern\nSoftware\nPython, SQL\nEDUCATION\nDocker", "Skills: Python, SQL"),
        (
            "EXPERIENCE\nIntern\nSoftware Knowledge\nPython, SQL\nEDUCATION\nDocker",
            "Skills: Python, SQL",
        ),
        (
            "EXPERIENCE\nIntern\nComputer Proficiency\nPython, SQL\nEDUCATION\nDocker",
            "Skills: Python, SQL",
        ),
        (
            "EXPERIENCE\nIntern\nCore Competencies\nPython, SQL\nEDUCATION\nDocker",
            "Skills: Python, SQL",
        ),
        ("EXPERIENCE\nIntern\nCompetencies\nPython, SQL\nEDUCATION\nDocker", "Skills: Python, SQL"),
        (
            "EXPERIENCE\nIntern\nAreas of Expertise\nPython, SQL\nEDUCATION\nDocker",
            "Skills: Python, SQL",
        ),
        (
            "EXPERIENCE\nIntern\nBİLGİSAYAR BECERİLERİ\nPython, SQL\nEDUCATION\nDocker",
            "Skills: Python, SQL",
        ),
        (
            "EXPERIENCE\nIntern\nBilgisayar Bilgisi\nPython, SQL\nEDUCATION\nDocker",
            "Skills: Python, SQL",
        ),
        (
            "EXPERIENCE\nIntern\nBilgisayar Programları\nPython, SQL\nEDUCATION\nDocker",
            "Skills: Python, SQL",
        ),
        (
            "EXPERIENCE\nIntern\nYazılım Becerileri\nPython, SQL\nEDUCATION\nDocker",
            "Skills: Python, SQL",
        ),
        (
            "EXPERIENCE\nIntern\nYazılım Bilgisi\nPython, SQL\nEDUCATION\nDocker",
            "Skills: Python, SQL",
        ),
        (
            "EXPERIENCE\nIntern\nMesleki Beceriler\nPython, SQL\nEDUCATION\nDocker",
            "Skills: Python, SQL",
        ),
        (
            "EXPERIENCE\nIntern\nLaboratuvar Becerileri\nPython, SQL\nEDUCATION\nDocker",
            "Skills: Python, SQL",
        ),
        (
            "EXPERIENCE\nIntern\nKullandığım Programlar\nPython, SQL\nEDUCATION\nDocker",
            "Skills: Python, SQL",
        ),
        ("EXPERIENCE\nIntern\nProgramlar\nPython, SQL\nEDUCATION\nDocker", "Skills: Python, SQL"),
        (
            "EXPERIENCE\nIntern\nBilgi ve Beceriler\nPython, SQL\nEDUCATION\nDocker",
            "Skills: Python, SQL",
        ),
        (
            "EXPERIENCE\nIntern\nBeceri ve Yetenekler\nPython, SQL\nEDUCATION\nDocker",
            "Skills: Python, SQL",
        ),
        (
            "EXPERIENCE\nIntern\nBilgisayar Yetkinlikleri\nPython, SQL\nEDUCATION\nDocker",
            "Skills: Python, SQL",
        ),
        (
            "EXPERIENCE\nIntern\nAcademic Interests\nRobotics\nEDUCATION\nDocker",
            "Interests: Robotics",
        ),
        (
            "EXPERIENCE\nIntern\nAraştırma İlgileri\nRobotics\nEDUCATION\nDocker",
            "Interests: Robotics",
        ),
        (
            "EXPERIENCE\nIntern\nAkademik İlgi Alanları\nRobotics\nEDUCATION\nDocker",
            "Interests: Robotics",
        ),
        (
            "EXPERIENCE\nIntern\nHobbies and Interests\nRobotics\nEDUCATION\nDocker",
            "Interests: Robotics",
        ),
        (
            "EXPERIENCE\nIntern\nInterests and Hobbies\nRobotics\nEDUCATION\nDocker",
            "Interests: Robotics",
        ),
        ("SKILLS\nPython\nLanguage Skills\nDocker", "Skills: Python"),
        ("SKILLS\nPython\nYabancı Dil Becerileri\nDocker", "Skills: Python"),
        ("SKILLS\nPython\nDil Becerileri\nDocker", "Skills: Python"),
        ("SKILLS\nPython\nYabancı Dil\nDocker", "Skills: Python"),
        ("SKILLS\nPython\nSoft Skills\nDocker", "Skills: Python"),
        ("SKILLS\nPython\nKişisel Özellikler\nDocker", "Skills: Python"),
        # in a skills section they are sub-labels, and the list after them stays
        (
            "COMPUTER SKILLS\nSoftware: Docker, Git\nSoft skills: teamwork\nDatabases: SQL",
            "Skills: Docker, Git, SQL",
        ),
        # a job title or a sentence with the word opens nothing
        ("EXPERIENCE\nSoftware Engineer\nPython, SQL", ""),
        ("EXPERIENCE\nSoftware for a robot\nPython, SQL", ""),
        # a doubt and another person still block
        ("COMPUTER SKILLS\nPython\nColleague:\nJava", "Skills: Python"),
        ("My colleague has these skills.\nCOMPUTER SKILLS\nPython", ""),
        ("Computer skills I do not have\nPython", ""),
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


# Whose skills are they? A clear denial of ownership denies the whole document, before or after
# the lists. A heading in a list ("Skills I do not have:", "Colleague:") takes away what follows.


@pytest.mark.parametrize(
    "source",
    [
        # after the skills
        "Skills: Python\nThese skills are not mine.",
        "TECHNICAL SKILLS\nPython\nThe skills listed above\nare not mine.",
        "Skills: Python\n\nThese skills don't belong to me.",
        "Beceriler: Python\nBu beceriler bana ait değildir.",
        "Beceriler: Python\nBu becerilerin hiçbiri benim değildir.",
        "Skills: Python\nNone of these skills are mine.",
        # before the skills
        "The following skills are not mine.\nTECHNICAL SKILLS\nPython, SQL",
        "Here are the skills of my colleague.\nTECHNICAL SKILLS\nPython, SQL",
        "My friend's technical skills\nTECHNICAL SKILLS\nPython, SQL",
        "Aşağıdaki beceriler bana ait değildir.\nTEKNİK BECERİLER\nPython, SQL",
        "İş arkadaşımın becerileri aşağıdadır.\nTEKNİK BECERİLER\nPython, SQL",
        "Bu beceriler arkadaşıma aittir.\nBECERİLER\nPython",
        "I do not have the following skills.\nSKILLS\nPython",
        "Aşağıdaki becerilere sahip değilim.\nBECERİLER\nPython",
        "Bunlar benim becerilerim değil.\nBECERİLER\nPython",
        # another person has the skills, or the person only wants to learn them
        "My colleague has these skills.\nTECHNICAL SKILLS\nPython, SQL",
        "I want to learn the following skills.\nTECHNICAL SKILLS\nPython, SQL",
        "I am currently learning the skills below.\nTECHNICAL SKILLS\nPython, SQL",
        "These are the skills that I want to learn.\nTECHNICAL SKILLS\nPython, SQL",
        "İş arkadaşım bu becerilere sahip.\nTECHNICAL SKILLS\nPython, SQL",
        "Aşağıdaki becerileri öğrenmek istiyorum.\nTECHNICAL SKILLS\nPython, SQL",
        "Bu becerileri öğreniyorum.\nTECHNICAL SKILLS\nPython, SQL",
        "Öğrenmek istediğim beceriler aşağıdadır.\nTECHNICAL SKILLS\nPython, SQL",
        "I will learn these skills.\nTECHNICAL SKILLS\nPython, SQL",
        "I have no experience with the following skills.\nTECHNICAL SKILLS\nPython, SQL",
        "I have never used the technologies below.\nTECHNICAL SKILLS\nPython, SQL",
        "I do not yet have the following skills.\nTECHNICAL SKILLS\nPython, SQL",
        "The following skills are missing.\nTECHNICAL SKILLS\nPython, SQL",
        "The employer expects the following skills.\nTECHNICAL SKILLS\nPython, SQL",
        "These are skills required for the job.\nTECHNICAL SKILLS\nPython, SQL",
        "The skills below belong to my teammate.\nTECHNICAL SKILLS\nPython, SQL",
        "My supervisor has all of these skills.\nTECHNICAL SKILLS\nPython, SQL",
        "Bu beceriler bende yok.\nTECHNICAL SKILLS\nPython, SQL",
        "Aşağıdaki teknolojileri bilmiyorum.\nTECHNICAL SKILLS\nPython, SQL",
        "Bu teknolojileri hiç kullanmadım.\nTECHNICAL SKILLS\nPython, SQL",
        "Aşağıdaki teknolojileri öğrenmeyi planlıyorum.\nTECHNICAL SKILLS\nPython, SQL",
        "Aşağıdaki yetkinlikler ilanda isteniyor.\nTECHNICAL SKILLS\nPython, SQL",
        "İş arkadaşımın bildiği teknolojiler aşağıdadır.\nTECHNICAL SKILLS\nPython, SQL",
        # a heading outside a list, with a colon or not
        "Arkadaşımın becerileri:\nBeceriler: Python",
        "Skills I do not have\nTECHNICAL SKILLS\nPython",
    ],
)
def test_a_denial_of_ownership_denies_the_document(source):
    assert select_summary_evidence(source) == ""


@pytest.mark.parametrize(
    "source, expected",
    [
        ("TECHNICAL SKILLS\nPython\nSkills I do not have:\n- Java\n- SQL", "Skills: Python"),
        ("TECHNICAL SKILLS\nPython\nColleague:\n- Java", "Skills: Python"),
        ("TEKNİK BECERİLER\nPython\nSahip olmadığım beceriler:\n- Java\n- SQL", "Skills: Python"),
        ("BECERİLER\nPython\nArkadaşımın becerileri:\n- Java", "Skills: Python"),
        ("SKILLS\nPython\nSkills I do not have\n- Java", "Skills: Python"),
        ("SKILLS\nPython\nFriend: Java, SQL\nDocker.\nGit", "Skills: Python, Git"),
        # a bullet, an empty line, a sub-label or an unknown heading does not end it
        ("SKILLS\nPython\nI want to learn:\nRust, Go\n\nDocker", "Skills: Python"),
        ("Skills: Python\nSkills I do not have:\n\n- Java\nTools: Git", "Skills: Python"),
        (
            "SKILLS\nPython\nSkills I do not have:\nTools:\nGit\nBACKEND\nTools: Docker",
            "Skills: Python",
        ),
        ("SKILLS\nPython\nColleague:\nLanguages: Java\nTools: Git", "Skills: Python"),
        # the next known heading ends it
        (
            "SKILLS\nPython\nColleague:\nJava\nINTERESTS\nRobotics",
            "Skills: Python\nInterests: Robotics",
        ),
        (
            "SKILLS\nPython\nColleague:\nJava\nPROJECTS\nTechnologies: React",
            "Skills: Python, React",
        ),
        # a sub-label with no doubt stays
        ("SKILLS\nPython\nFrameworks:\n- React", "Skills: Python, React"),
    ],
)
def test_a_heading_with_a_doubt_or_another_person_blocks_what_follows(source, expected):
    assert select_summary_evidence(source) == expected


@pytest.mark.parametrize(
    "source",
    [
        "EXPERIENCE\nI did not need a new database.\nTECHNICAL SKILLS\nPython, SQL",
        "PROJECTS\nBuilt with two friends:\na route planner\nTECHNICAL SKILLS\nPython, SQL",
        "SUMMARY\nI want to learn new skills and to use these skills in a team.\nTECHNICAL SKILLS\nPython, SQL",
        "EXPERIENCE\nMy colleague has a robot; I want to improve these skills.\nTECHNICAL SKILLS\nPython, SQL",
        "HAKKIMDA\nYeni beceriler öğrenmek istiyorum, arkadaşım da bu ekipte.\nTECHNICAL SKILLS\nPython, SQL",
        "EXPERIENCE\nI used these skills with a colleague in a robot project.\nTECHNICAL SKILLS\nPython, SQL",
        "EXPERIENCE\nMy role needs these skills every day.\nTECHNICAL SKILLS\nPython, SQL",
        "EXPERIENCE\nThese technologies were not used in our school before my project.\nTECHNICAL SKILLS\nPython, SQL",
        "EXPERIENCE\nBu araçlar şirkette istenen hızı sağladı.\nTECHNICAL SKILLS\nPython, SQL",
        "EXPERIENCE\nI taught these skills to a friend.\nTECHNICAL SKILLS\nPython, SQL",
        "EXPERIENCE\nI learned these skills in three projects.\nTECHNICAL SKILLS\nPython, SQL",
        "EXPERIENCE\nI do not only know these skills, I teach them.\nTECHNICAL SKILLS\nPython, SQL",
        "EXPERIENCE\nI built a service with these technologies and had no downtime.\nTECHNICAL SKILLS\nPython, SQL",
        "EXPERIENCE\nWorked with these tools\nNo driving licence\nTECHNICAL SKILLS\nPython, SQL",
        "EXPERIENCE\nBu becerileri bir arkadaşımla birlikte geliştirdim.\nTECHNICAL SKILLS\nPython, SQL",
        "EXPERIENCE\nBu becerileri araştırmada kullanmak istiyorum.\nTECHNICAL SKILLS\nPython, SQL",
        "EXPERIENCE\nBu teknolojilerle kurduğum sistemde hiç hata çıkmadı.\nTECHNICAL SKILLS\nPython, SQL",
        "EXPERIENCE\nI worked with a colleague on the new API.\nTECHNICAL SKILLS\nPython, SQL",
        "EXPERIENCE\nI helped a friend; the design is not mine.\nTECHNICAL SKILLS\nPython, SQL",
        "DENEYİM\nBir arkadaşımın projesinde çalıştım, yeni veritabanı gerekli değildi.\nBECERİLER\nPython, SQL",
    ],
)
def test_ordinary_text_of_the_experience_takes_nothing_away(source):
    assert select_summary_evidence(source) == "Skills: Python, SQL"
