"""The database file of an import is somebody else's SQL (frameworks/frappe/dump.py): what is not a table or a row of a
site is refused, and what is passed on can only be read one way."""

from __future__ import annotations

import gzip
import re
from pathlib import Path
from typing import Any

import pytest
from tests.frappe.site_files import END, dump, packed, table

from sudoo.frameworks.frappe.dump import SANDBOX, Site, clean
from sudoo.frameworks.importing import ImportProblem


@pytest.fixture
def cleaned(tmp_path: Path) -> Any:
    def run(text: str | bytes, most_bytes: int = 2**24, most_line: int = 2**20) -> tuple[Site, str]:
        source, target = tmp_path / "given", tmp_path / "written"
        source.write_bytes(packed(text) if isinstance(text, str) else text)
        site = clean(source, target, most_bytes=most_bytes, most_line=most_line)
        return site, gzip.decompress(target.read_bytes()).decode()

    return run


def test_a_site_is_read_and_written_anew(cleaned: Any) -> None:
    site, sql = cleaned(dump())
    assert site.versions == {"frappe": "16.60.0", "erpnext": "16.60.0"} and site.tables == 5 and site.encrypted
    lines = sql.splitlines()
    assert lines[0] == SANDBOX.decode() and lines[-1] == "COMMIT;"
    # nothing but the panel's own settings, tables, sequences and rows
    starts = {re.split(r"[ (`]", line)[0] for line in lines if not line.startswith((" ", ")", "("))}
    assert starts == {SANDBOX.decode().split()[0], "SET", "CREATE", "DO", "INSERT", "COMMIT;"}
    assert [line for line in lines if line.startswith("SET")][0] == "SET NAMES utf8mb4;"
    assert "('b','[\\\"frappe\\\", \\\"erpnext\\\"]','installed_apps','__global');" in lines


def test_the_line_that_locks_the_client_survives_the_restore() -> None:
    """`bench restore` deletes MariaDB's own such line; this is its pattern."""
    assert not re.search(rb"/\*M{0,1}!999999\\- enable the sandbox mode \*/", SANDBOX)
    assert SANDBOX.startswith(b"/*M!999999\\- ")


ROWS = "`name` varchar(9) NOT NULL"


@pytest.mark.parametrize(
    ("bad", "says"),
    [
        ("DROP DATABASE mysql;\n", "nothing that bench backup writes"),
        ("USE `mysql`;\n", "nothing that bench backup writes"),
        ("CREATE DATABASE `other`;\n", "nothing that"),
        ("GRANT ALL ON *.* TO 'x'@'%';\n", "nothing that"),
        ("CREATE USER 'x'@'%';\n", "nothing that"),
        ("SET GLOBAL general_log_file='/tmp/x';\n", "nothing that"),
        ("SET PASSWORD = 'x';\n", "nothing that"),
        ("SELECT 'x' INTO OUTFILE '/tmp/x';\n", "nothing that"),
        ("LOAD DATA LOCAL INFILE '/etc/passwd' INTO TABLE `tabDocType`;\n", "nothing that"),
        ("\\! id\n", "nothing that"),
        ("system id\n", "nothing that"),
        ("source /etc/passwd\n", "nothing that"),
        ("DELIMITER ;;\n", "nothing that"),
        ("UPDATE `tabDocType` SET name = 'x';\n", "nothing that"),
        ("/*! DROP DATABASE mysql */;\n", "nothing that"),
        ("/*!40101 SET NAMES utf8mb4 */; DROP DATABASE mysql;\n", "nothing that"),
        ("COMMIT; DROP DATABASE mysql;\n", "nothing that"),
        ("LOCK TABLES `a` WRITE; DROP TABLE `a`;\n", "nothing that"),
        ("/*!50003 CREATE*/ /*!50017 DEFINER=`root`@`%`*/ /*!50003 TRIGGER `t` BEFORE INSERT ON `a` */;;\n", "a trigger"),
        ("/*!50001 CREATE VIEW `v` AS SELECT 1 AS `a` */;\n", "a view"),
        ("/*!50001 CREATE ALGORITHM=UNDEFINED */ /*!50013 DEFINER=`root`@`%` SQL SECURITY DEFINER */ /*!50001 VIEW `v`\n",
         "a view"),
        ("CREATE DEFINER=`root`@`%` PROCEDURE `p`()\n", "a stored function or procedure"),
        ("/*!50106 CREATE*/ /*!50117 DEFINER=`root`@`%`*/ /*!50106 EVENT `e` */ ;;\n", "a timed event"),
        ("INSERT INTO `mysql`.`user` VALUES\n('x');\n", "nothing that"),
        ("INSERT INTO `unknown` VALUES\n('x');\n", "nothing that"),
        ("CREATE TABLE `mysql`.`x` (\n  `a` int\n);\n", "nothing that"),
        ("CREATE TABLE `tabDocType` (\n  `a` int\n);\n", "nothing that"),
        ("/*!40101 SET NAMES sjis */;\n", "UTF-8"),
        ("DO SETVAL(`mysql`.`x`, 1, 0);\n", "nothing that"),
        ("DO SETVAL(`other`, 1, 0);\n", "nothing that"),
    ],
)  # fmt: skip
def test_what_is_no_table_of_the_site_is_refused(cleaned: Any, bad: str, says: str) -> None:
    with pytest.raises(ImportProblem, match=says):
        cleaned(dump(None, bad))


@pytest.mark.parametrize(
    "row",
    [
        "(LOAD_FILE('/etc/passwd'))", "((SELECT 1))", "(1+1)", "(@@version)", "(name)", "('a' 'b')", "('a')) x",
        "('a'); DROP TABLE `a`;", "('a\nb')", "('a\rb')", "('a\0b')", "('a\\\nb')", "('a) ", "('a'),", "(/* x */ 1)",
        "(\"a\")", "(1) ON DUPLICATE KEY UPDATE `name`='x'", "(X'00')", "()", "(1,)",
    ],
)  # fmt: skip
def test_rows_are_plain_values(cleaned: Any, row: str) -> None:
    with pytest.raises(ImportProblem):
        cleaned(dump(None, table("tabX", ROWS, row)))


def test_values_of_every_kind_are_kept_as_they_are(cleaned: Any) -> None:
    row = r"(NULL,-1,2.50,1e+25,0xAF09,_binary 'a\0b','it''s','q\'\\','; DROP TABLE `a`;','ü ﷽',''),('--','#','\\! id')"
    _, sql = cleaned(dump(None, table("tabX", ROWS, row)))
    assert row in sql


def test_text_that_the_restore_would_take_for_a_comment_stays_in_its_row(cleaned: Any) -> None:
    """`bench restore` deletes whole lines with these comments in them, from the middle of a row too."""
    given = "('/*!50013 DEFINER=x SQL SECURITY DEFINER */'),\n('/*M!999999\\\\- enable the sandbox mode */','/*/*')"
    _, sql = cleaned(dump(None, table("tabX", ROWS, given)))
    assert "/*" not in sql.partition("\n")[2]  # none but the panel's own first line
    assert r"('/\*!50013 DEFINER=x SQL SECURITY DEFINER */')" in sql and r"'/\*/\*'" in sql


@pytest.mark.parametrize(
    ("columns", "options"),
    [
        (ROWS, "ENGINE=InnoDB DATA DIRECTORY='/tmp'"),
        (ROWS, "ENGINE=FEDERATED CONNECTION='mysql://x'"),
        (ROWS, "ENGINE=CSV"),
        (ROWS, "ENGINE=CONNECT"),
        (ROWS, "ENGINE=MERGE UNION=(`a`)"),
        (ROWS, "ENGINE=InnoDB SELECT 1"),
        (ROWS, "ENGINE=InnoDB; DROP TABLE `a`"),
        ("`a` int DEFAULT LOAD_FILE('/etc/passwd')", ""),
        ("`a` int DEFAULT nextval(`mysql`.`x`)", ""),
        ("`a` int, FOREIGN KEY (`a`) REFERENCES `mysql`.`user` (`a`)", ""),
        ("`a` int /* x */", ""),
        ("`a` int -- x", ""),
        ("`a` int # x", ""),
        ("`a` int \\! id", ""),
        ("`a` int DEFAULT @@version", ""),
    ],
)
def test_tables_have_only_what_a_site_has(cleaned: Any, columns: str, options: str) -> None:
    with pytest.raises(ImportProblem):
        cleaned(dump(None, table("tabX", columns, options=options)))


def test_the_columns_a_site_has_are_known(cleaned: Any) -> None:
    columns = (
        "`a` decimal(21,9) NOT NULL DEFAULT 0.000000000,\n  `b` longtext CHARACTER SET utf8mb4 COLLATE utf8mb4_bin DEFAULT "
        "NULL CHECK (json_valid(`b`)),\n  `c` varchar(420) GENERATED ALWAYS AS (case when `a` in ('x','y') and `b` is null "
        "then concat_ws(':',`a`,`b`) end) VIRTUAL,\n  `d` datetime(6) DEFAULT current_timestamp(6) COMMENT 'a /* b; c',\n"
        "  `e` int(11) NOT NULL DEFAULT -1,\n  `f``g` bigint(20) NOT NULL AUTO_INCREMENT,\n  PRIMARY KEY (`a`),\n"
        "  UNIQUE KEY `c` (`c`(140)),\n  FULLTEXT KEY `b` (`b`)"
    )
    options = "ENGINE=MyISAM AUTO_INCREMENT=5 DEFAULT CHARSET=latin1 COLLATE=latin1_bin ROW_FORMAT=COMPRESSED"
    _, sql = cleaned(dump(None, table("tabX", columns, options=options)))
    assert columns.replace("/*", r"/\*") in sql and options in sql


def test_older_dumps_with_all_rows_on_one_line(cleaned: Any) -> None:
    given = table("tabX", ROWS) + "INSERT INTO `tabX` VALUES ('a'),('b');\nINSERT INTO `tabX` (`name`) VALUES ('c');\n"
    _, sql = cleaned(dump(None, given))
    assert "INSERT INTO `tabX` VALUES ('a'),('b');\n" in sql and "INSERT INTO `tabX` (`name`) VALUES ('c');\n" in sql


def test_a_file_that_is_cut_off_or_damaged_is_said(cleaned: Any) -> None:
    whole = packed(dump())
    with pytest.raises(ImportProblem, match="damaged or not complete"):
        cleaned(whole[:-40])
    with pytest.raises(ImportProblem, match="damaged or not complete"):
        cleaned(whole[:60] + b"\0\0\0\0" + whole[64:])
    with pytest.raises(ImportProblem, match="damaged or not complete"):
        cleaned(b"no gzip at all")
    with pytest.raises(ImportProblem, match="ends before its end"):
        cleaned(dump(end=""))
    with pytest.raises(ImportProblem):
        cleaned(dump(None, "CREATE TABLE `tabX` (\n  `a` int,\n", end=""))


def test_the_limits(cleaned: Any) -> None:
    with pytest.raises(ImportProblem, match="FRAPPE_IMPORT_DATABASE_MAX_GB"):
        cleaned(dump(), most_bytes=2000)
    with pytest.raises(ImportProblem, match="FRAPPE_IMPORT_LINE_MAX_MB"):
        cleaned(dump(None, table("tabX", ROWS, f"('{'x' * 3000}')")), most_line=3000)
    columns = ",\n".join(f"`c{number}` varchar(140) DEFAULT NULL" for number in range(200))
    with pytest.raises(ImportProblem, match="has no end"):
        cleaned(dump(None, table("tabX", columns)), most_line=3000)


def test_other_databases_are_told_apart(cleaned: Any) -> None:
    with pytest.raises(ImportProblem, match="has no table tabDocType"):
        cleaned(table("wp_posts", ROWS) + END)
    with pytest.raises(ImportProblem, match="PostgreSQL"):
        cleaned("--\n-- PostgreSQL database dump\n--\n")
    with pytest.raises(ImportProblem, match="partial backup"):
        cleaned("-- Partial Backup\n" + dump())
    with pytest.raises(ImportProblem, match="which apps are installed"):
        cleaned(dump({}))
    with pytest.raises(ImportProblem, match="list of installed apps"):
        cleaned(dump(installed="no list"))


def test_every_installed_app_counts_whether_or_not_it_has_a_version(cleaned: Any) -> None:
    site, _ = cleaned(dump({"frappe": "16.60.0"}, installed='[\\"frappe\\", \\"shop\\"]'))
    assert site.versions == {"frappe": "16.60.0", "shop": None}


def test_a_message_shows_little_of_the_file(cleaned: Any) -> None:
    with pytest.raises(ImportProblem) as raised:
        cleaned(dump(None, "PASSWORD \x1b[31m" + "x" * 500 + "\n"))
    assert "\x1b" not in str(raised.value) and len(str(raised.value)) < 250
