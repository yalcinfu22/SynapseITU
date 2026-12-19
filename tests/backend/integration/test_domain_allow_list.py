"""The operator command that adds a domain to the allow-list (WBS-1.2; FR-02, US-04).

US-04 assumes that "a domain allow-list exists (for example itu.edu.tr)". The command is the
way to make it exist in a new database: no page and no SQL by hand.
"""

import pytest
from postgres import drop_database, new_database, query, requires_postgres, url

from app.db import Database, create_engine
from app.verification.allow_list import add_domain
from app.verification.db_store import SqlInstitutionDomains

pytestmark = requires_postgres

ITU = "Istanbul Technical University"


@pytest.fixture(scope="module")
def database_name():
    name = new_database()
    yield name
    drop_database(name)


@pytest.fixture
async def database(database_name):
    query(database_name, "DELETE FROM institution_domains")
    query(database_name, "DELETE FROM institutions")
    engine = create_engine(url(database_name))
    yield Database(engine)
    await engine.dispose()


def rows(database_name, table):
    return query(database_name, f"SELECT * FROM {table}")


async def test_a_new_domain_gets_its_institution_and_the_verification_reads_it(
    database, database_name
):
    result = await add_domain(
        database, institution=ITU, domain="itu.edu.tr", website="https://www.itu.edu.tr"
    )

    assert "added" in result
    [institution] = rows(database_name, "institutions")
    assert (institution["name"], institution["website"]) == (ITU, "https://www.itu.edu.tr")
    assert await SqlInstitutionDomains(database).allowed() == frozenset({"itu.edu.tr"})


async def test_the_same_command_again_changes_nothing(database, database_name):
    await add_domain(database, institution=ITU, domain="itu.edu.tr")
    result = await add_domain(database, institution=ITU, domain="itu.edu.tr")

    assert "already" in result
    assert len(rows(database_name, "institutions")) == 1
    assert len(rows(database_name, "institution_domains")) == 1


async def test_a_second_domain_of_the_same_institution_uses_the_same_row(database, database_name):
    await add_domain(database, institution=ITU, domain="itu.edu.tr")
    await add_domain(database, institution=f"  {ITU} ", domain=" Std.ITU.edu.tr ")

    [institution] = rows(database_name, "institutions")
    domains = rows(database_name, "institution_domains")
    assert {row["domain"] for row in domains} == {"itu.edu.tr", "std.itu.edu.tr"}
    assert {row["institution_id"] for row in domains} == {institution["id"]}


async def test_a_domain_of_another_institution_is_refused_and_nothing_is_written(
    database, database_name
):
    await add_domain(database, institution=ITU, domain="itu.edu.tr")

    with pytest.raises(ValueError, match="another institution"):
        await add_domain(database, institution="Another University", domain="itu.edu.tr")
    assert len(rows(database_name, "institutions")) == 1


@pytest.mark.parametrize("domain", ["", "   ", "itu edu.tr", "user@itu.edu.tr", "itu", ".edu.tr"])
async def test_a_text_that_is_not_a_domain_is_refused(database, database_name, domain):
    with pytest.raises(ValueError, match="domain"):
        await add_domain(database, institution=ITU, domain=domain)
    assert rows(database_name, "institutions") == []
