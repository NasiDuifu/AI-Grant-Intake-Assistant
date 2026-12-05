"""Backs up and restores the Grant Portal database (SRS NFR-REL-3).

    python deploy/db_backup.py backup [--directory DIR] [--keep-days N]
    python deploy/db_backup.py restore BACKUP_FILE --database NAME
        [--replace]

A backup is one file made by pg_dump in its custom format. It holds
every table, every row and every stored readiness package. Backups are
meant to run at least once a day (schedule it, see "Backup and
restore" in README.md), so no more than 24 hours of requests can be
lost.

backup reads the same settings as the program (backend/.env: DB_HOST,
DB_PORT, DB_NAME, DB_USER, DB_PASSWORD), so it runs with the program's
limited account, which can read every table.

restore must be run by a database administrator. The administrator's
login is NOT stored in any file: give it with PostgreSQL's usual
environment variables (PGUSER and PGPASSWORD, and PGHOST and PGPORT
when the server is not this computer). After a restore, run
database/create_app_account.sql in the restored database to give the
program's account its rights again (a backup holds the data, not the
accounts).

This file needs only Python and the PostgreSQL command-line tools
(pg_dump, pg_restore, psql).
"""

import argparse
import glob
import os
import shutil
import subprocess
import sys
from datetime import datetime, timedelta
from pathlib import Path

PROJECT_FOLDER = Path(__file__).resolve().parent.parent

# Backups are written here unless another folder is given. The folder is
# not part of the
# repository (see .gitignore).
DEFAULT_BACKUP_DIRECTORY = PROJECT_FOLDER / "backups"

# How many days of backups are kept unless another number is given
DEFAULT_KEEP_DAYS = 14

# A backup file is named grant_db_<date>_<time>.dump, so the names sort
# by age
BACKUP_PREFIX = "grant_db_"
BACKUP_SUFFIX = ".dump"
TIMESTAMP_FORMAT = "%Y%m%d_%H%M%S"


# Raised when a backup or a restore did not work. The message says what
# failed and never holds
# a password.
class BackupError(Exception):
    pass


# Finds a PostgreSQL command-line tool: on the PATH first, then in the
# usual install folder on
# Windows (newest version first).
# Input: the tool's name, such as "pg_dump". Output: the path to the
# tool.
# Raises BackupError when it cannot be found.
def find_pg_tool(name):
    found = shutil.which(name)
    if found:
        return found

    pattern = str(
        Path(os.environ.get("ProgramFiles", "C:/Program Files"))
        / "PostgreSQL"
        / "*"
        / "bin"
        / f"{name}.exe"
    )
    candidates = sorted(glob.glob(pattern), reverse=True)
    if candidates:
        return candidates[0]
    raise BackupError(
        f"{name} was not found. Install the PostgreSQL command-line tools or"
        " add them to the PATH."
    )


# Reads the database settings the program uses from the environment,
# loading backend/.env first
# when python-dotenv is installed (the same file app.py reads).
# Output: {"host", "port", "database", "user", "password"}. Raises
# BackupError without a password.
def load_settings():
    try:
        from dotenv import load_dotenv

        load_dotenv(PROJECT_FOLDER / "backend" / ".env")
    except ImportError:
        pass

    if "DB_PASSWORD" not in os.environ:
        raise BackupError("DB_PASSWORD is not set (see backend/.env.example).")
    return {
        "host": os.getenv("DB_HOST", "localhost"),
        "port": os.getenv("DB_PORT", "5432"),
        "database": os.getenv("DB_NAME", "grant_db"),
        "user": os.getenv("DB_USER", "grant_app"),
        "password": os.environ["DB_PASSWORD"],
    }


# The name of a backup file made at a given time. Input: the time.
# Output: the file name.
def backup_filename(moment):
    return f"{BACKUP_PREFIX}{moment.strftime(TIMESTAMP_FORMAT)}{BACKUP_SUFFIX}"


# The time a backup file was made, read from its name.
# Input: a file name. Output: the time, or None when the name is not a
# backup's name.
def backup_time(filename):
    name = Path(filename).name
    if not (name.startswith(BACKUP_PREFIX) and name.endswith(BACKUP_SUFFIX)):
        return None
    try:
        return datetime.strptime(
            name[len(BACKUP_PREFIX):-len(BACKUP_SUFFIX)], TIMESTAMP_FORMAT
        )
    except ValueError:
        return None


# Runs a command and raises BackupError when it fails.
# Inputs: the command (a list), the environment to run it with, the
# step's name for the message,
# and the function that runs commands (a test can give its own).
# Output: the finished process.
def run_command(command, environment, step, run=subprocess.run):
    result = run(command, env=environment, capture_output=True, text=True)
    if result.returncode != 0:
        detail = " ".join((result.stderr or "").split())[:300]
        raise BackupError(
            f"{step} failed (exit code {result.returncode}): {detail}"
        )
    return result


# Deletes the backups that are older than a number of days.
# Inputs: the backup folder, the number of days to keep (0 or None keeps
# everything), the
# current time, and the file that must not be deleted (the backup that
# was just made).
# Output: the list of files that were deleted.
def prune_old_backups(directory, keep_days, now, keep_file=None):
    if not keep_days:
        return []

    cutoff = now - timedelta(days=keep_days)
    deleted = []
    for path in sorted(
        Path(directory).glob(f"{BACKUP_PREFIX}*{BACKUP_SUFFIX}")
    ):
        made = backup_time(path)
        if made is not None and made < cutoff and path != keep_file:
            path.unlink()
            deleted.append(path)
    return deleted


# Makes one backup of the database and checks that the file can be read
# back.
# Inputs: the database settings (see load_settings), the folder to write
# to, the number of days
# of backups to keep, the time to use for the name (default: now), and
# the function that runs
# commands (a test can give its own).
# Output: the path of the backup file. Raises BackupError when anything
# fails; a file that was
# only partly written is removed, so a broken file is never mistaken for
# a backup.
def backup(
    settings,
    directory=DEFAULT_BACKUP_DIRECTORY,
    keep_days=DEFAULT_KEEP_DAYS,
    now=None,
    run=subprocess.run,
):
    now = now or datetime.now()
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)

    final = directory / backup_filename(now)
    partial = final.with_name(final.name + ".partial")
    environment = dict(os.environ, PGPASSWORD=settings["password"])

    try:
        run_command(
            [
                find_pg_tool("pg_dump"),
                "--format=custom",
                "--no-owner",
                "--no-acl",
                "--host",
                settings["host"],
                "--port",
                str(settings["port"]),
                "--username",
                settings["user"],
                "--dbname",
                settings["database"],
                "--file",
                str(partial),
            ],
            environment,
            "The backup",
            run,
        )

        # A backup that cannot be read is no backup: list what is in it
        # before keeping it
        run_command(
            [find_pg_tool("pg_restore"), "--list", str(partial)],
            environment,
            "Checking the backup",
            run,
        )
        partial.replace(final)
    except BaseException:
        partial.unlink(missing_ok=True)
        raise

    prune_old_backups(directory, keep_days, now, keep_file=final)
    return final


# Restores a backup into a database on the server named by the PG*
# environment variables.
# The database must not exist yet; replace=True deletes an existing one
# with that name first,
# which destroys what is in it.
# Inputs: the backup file, the name of the database to restore into,
# whether to replace an
# existing database, the environment (default: this process's, which
# holds the administrator's
# PGUSER and PGPASSWORD), and the function that runs commands (a test
# can give its own).
# Output: none. Raises BackupError when anything fails; a restore that
# fails part way is not
# left behind: the database it was creating is removed.
def restore(
    backup_file, database, replace=False, environment=None, run=subprocess.run
):
    backup_file = Path(backup_file)
    if not backup_file.is_file():
        raise BackupError(f"The backup file {backup_file} does not exist.")
    environment = dict(os.environ if environment is None else environment)
    psql, pg_restore = find_pg_tool("psql"), find_pg_tool("pg_restore")

    # The file must be readable before anything in the server is touched
    run_command(
        [pg_restore, "--list", str(backup_file)],
        environment,
        "Checking the backup",
        run,
    )

    quoted = '"' + database.replace('"', '""') + '"'

    def admin_sql(statement, step):
        run_command(
            [
                psql,
                "--dbname",
                "postgres",
                "--no-psqlrc",
                "-v",
                "ON_ERROR_STOP=1",
                "-c",
                statement,
            ],
            environment,
            step,
            run,
        )

    if replace:
        admin_sql(
            f"DROP DATABASE IF EXISTS {quoted} WITH (FORCE)",
            "Removing the old database",
        )
    admin_sql(
        f"CREATE DATABASE {quoted}",
        "Creating the database (it may already exist; use --replace to"
        " replace it)",
    )

    try:
        run_command(
            [
                pg_restore,
                "--no-owner",
                "--no-acl",
                "--exit-on-error",
                "--dbname",
                database,
                str(backup_file),
            ],
            environment,
            "The restore",
            run,
        )
    except BackupError:
        admin_sql(
            f"DROP DATABASE IF EXISTS {quoted} WITH (FORCE)",
            "Removing the unfinished database",
        )
        raise


# Reads the command line and does what it says. Input: the arguments
# (default: the real ones).
# Output: the exit code, 0 when it worked.
def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Back up and restore the Grant Portal database."
    )
    commands = parser.add_subparsers(dest="command", required=True)

    backup_parser = commands.add_parser("backup", help="make one backup now")
    backup_parser.add_argument(
        "--directory",
        default=str(DEFAULT_BACKUP_DIRECTORY),
        help="where to write it",
    )
    backup_parser.add_argument(
        "--keep-days",
        type=int,
        default=DEFAULT_KEEP_DAYS,
        help="delete backups older than this many days (0 keeps all)",
    )

    restore_parser = commands.add_parser(
        "restore", help="restore a backup (run as a database administrator)"
    )
    restore_parser.add_argument("backup_file")
    restore_parser.add_argument(
        "--database",
        required=True,
        help="the database to create and restore into",
    )
    restore_parser.add_argument(
        "--replace",
        action="store_true",
        help="delete the database first if it exists (destroys its data)",
    )

    arguments = parser.parse_args(argv)
    try:
        if arguments.command == "backup":
            path = backup(
                load_settings(), arguments.directory, arguments.keep_days
            )
            print(f"Backup written: {path} ({path.stat().st_size} bytes)")
        else:
            restore(
                arguments.backup_file, arguments.database, arguments.replace
            )
            print(
                f"Restored {arguments.backup_file} into {arguments.database}."
            )
            print(
                "Next: run database/create_app_account.sql in that database to"
                " give the program's account its rights."
            )
    except BackupError as error:
        print(f"ERROR: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
