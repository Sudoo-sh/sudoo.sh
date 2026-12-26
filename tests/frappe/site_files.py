"""The files `bench backup --with-files` writes, made small: for the tests of the import."""

from __future__ import annotations

import gzip
import io
import json
import tarfile
from collections.abc import Mapping

KEY = "cGFuZWwtdGVzdC1rZXktMzItYnl0ZXMtbG9uZyEhMTE="  # made up; 32 bytes, as Frappe makes them
END = "-- Dump completed on 2026-12-25  3:11:16\n"
HEAD = """\
-- begin frappe metadata
-- [frappe]
-- version = 16.60.0
-- end frappe metadata
--
/*M!999999\\- enable the sandbox mode */\x20
-- MariaDB dump 10.20-11.8.9-MariaDB, for debian-linux-gnu (x86_64)

/*!40101 SET @OLD_CHARACTER_SET_CLIENT=@@CHARACTER_SET_CLIENT */;
/*!40101 SET NAMES utf8mb4 */;
/*!40103 SET TIME_ZONE='+00:00' */;
/*!40014 SET @OLD_UNIQUE_CHECKS=@@UNIQUE_CHECKS, UNIQUE_CHECKS=0 */;
/*M!100616 SET @OLD_NOTE_VERBOSITY=@@NOTE_VERBOSITY, NOTE_VERBOSITY=0 */;

DROP SEQUENCE IF EXISTS `crm_note_id_seq`;
CREATE SEQUENCE `crm_note_id_seq` start with 1 minvalue 1 maxvalue 9223372036854775806 increment by 1 nocache nocycle ENGINE=InnoDB;
DO SETVAL(`crm_note_id_seq`, 1, 0);
"""


def table(name: str, columns: str, *rows: str, options: str = "ENGINE=InnoDB DEFAULT CHARSET=utf8mb4") -> str:
    """A table as the dump program writes it, its rows each on a line of its own."""
    made = [f"DROP TABLE IF EXISTS `{name}`;", "/*!40101 SET character_set_client = utf8mb4 */;"]
    made += [f"CREATE TABLE `{name}` (", f"  {columns}", f") {options};"]
    made += ["SET @OLD_AUTOCOMMIT=@@AUTOCOMMIT, @@AUTOCOMMIT=0;", f"LOCK TABLES `{name}` WRITE;"]
    made += [f"/*!40000 ALTER TABLE `{name}` DISABLE KEYS */;"]
    if rows:
        made += [f"INSERT INTO `{name}` VALUES", ",\n".join(rows) + ";"]
    made += [f"/*!40000 ALTER TABLE `{name}` ENABLE KEYS */;", "UNLOCK TABLES;", "COMMIT;"]
    return "\n".join(made) + "\n"


def dump(
    apps: Mapping[str, str] | None = None, *more: str, end: str = END, installed: str | None = None, rows: str = ""
) -> str:
    """The database of a site with `apps` (name: version), and the text of `more` before its end."""
    apps = {"frappe": "16.60.0", "erpnext": "16.60.0"} if apps is None else apps
    listed = json.dumps(list(apps)).replace('"', '\\"') if installed is None else installed
    return "".join(
        (
            HEAD,
            table("tabDocType", "`name` varchar(140) NOT NULL", "('User')"),
            table("tabSingles", "`doctype` varchar(255) DEFAULT NULL,\n  `value` longtext DEFAULT NULL"),
            table(
                "tabDefaultValue",
                "`name` varchar(140) NOT NULL,\n  `defvalue` text DEFAULT NULL,\n  `defkey` varchar(140) DEFAULT NULL,\n"
                "  `parent` varchar(140) DEFAULT NULL,\n  PRIMARY KEY (`name`)",
                "('a','[\\\"other\\\"]','installed_apps','someone')",
                f"('b','{listed}','installed_apps','__global')",
            ),
            table(
                "tabInstalled Application",
                "`name` varchar(140) NOT NULL,\n  `idx` int(11) NOT NULL DEFAULT 0,\n  `app_name` varchar(140) DEFAULT NULL,\n"
                "  `app_version` varchar(140) DEFAULT NULL",
                *(f"('x{number}',{number},'{app}','{version}')" for number, (app, version) in enumerate(apps.items())),
            ),
            table("__Auth", "`name` varchar(255) NOT NULL,\n  `encrypted` tinyint(4) NOT NULL DEFAULT 0", "('a',1)"),
            rows,
            *more,
            end,
        )
    )


def packed(text: str) -> bytes:
    return gzip.compress(text.encode(), 1)


def archive(kind: str = "public", files: Mapping[str, bytes] | None = None, mode: str = "w") -> bytes:
    """An archive of the site's files, as `tar -cf` writes it from the sites folder."""
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode=mode) as made:  # type: ignore[call-overload]
        folder = tarfile.TarInfo(f"./old.example/{kind}/files")
        folder.type, folder.mode = tarfile.DIRTYPE, 0o755
        made.addfile(folder)
        for name, content in ({"a.txt": b"text"} if files is None else files).items():
            info = tarfile.TarInfo(f"./old.example/{kind}/files/{name}")
            info.size = len(content)
            made.addfile(info, io.BytesIO(content))
    return buffer.getvalue()


def config(**more: object) -> bytes:
    return json.dumps(
        {
            "db_name": "_old", "db_password": "their-db-password", "db_type": "mariadb", "encryption_key": KEY,
            "mail_password": "their-mail-password", "max_file_size": 5242880, "developer_mode": 1, **more,
        }
    ).encode()  # fmt: skip
