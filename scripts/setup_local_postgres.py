"""Start a project-local PostgreSQL cluster using the installed binaries.

This is a development convenience, not a production deployment. It creates a
trust-authenticated cluster on 127.0.0.1:55432 inside ``.pgdata/`` (git-ignored)
and creates the ``execution_lab`` database.

Usage::

    python scripts/setup_local_postgres.py

For the existing PostgreSQL server, skip this script and set::

    EXECUTION_LAB_DATABASE_URL=postgresql+psycopg://user:password@127.0.0.1:5433/execution_lab
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_DATA = ROOT / ".pgdata"
DEFAULT_PORT = 55432


def find_bin() -> Path:
    candidates = []
    if os.environ.get("POSTGRES_BIN"):
        candidates.append(Path(os.environ["POSTGRES_BIN"]))
    which = shutil.which("pg_ctl")
    if which:
        candidates.append(Path(which).parent)
    candidates.extend(
        [
            Path(r"D:\PostgreSQL\18\data\bin"),
            Path(r"C:\Program Files\PostgreSQL\18\bin"),
            Path(r"C:\Program Files\PostgreSQL\17\bin"),
            Path(r"C:\Program Files\PostgreSQL\16\bin"),
        ]
    )
    candidates.extend(sorted(Path(r"D:\PostgreSQL").glob(r"*\data\bin"), reverse=True))
    candidates.extend(sorted(Path(r"C:\Program Files\PostgreSQL").glob(r"*\bin"), reverse=True))
    for candidate in candidates:
        if (candidate / "pg_ctl.exe").exists() or (candidate / "pg_ctl").exists():
            return candidate
    raise FileNotFoundError(
        "could not find pg_ctl; set POSTGRES_BIN to the PostgreSQL bin directory"
    )


def run(command: list[str]) -> None:
    print("+", " ".join(str(part) for part in command))
    subprocess.run(command, check=True)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", default=str(DEFAULT_DATA))
    parser.add_argument("--port", type=int, default=DEFAULT_PORT)
    parser.add_argument("--database", default="execution_lab")
    args = parser.parse_args()

    bin_dir = find_bin()
    data = Path(args.data)
    exe = ".exe" if os.name == "nt" else ""
    pg_ctl = str(bin_dir / f"pg_ctl{exe}")
    initdb = str(bin_dir / f"initdb{exe}")
    createdb = str(bin_dir / f"createdb{exe}")
    psql = str(bin_dir / f"psql{exe}")

    if not (data / "PG_VERSION").exists():
        data.parent.mkdir(parents=True, exist_ok=True)
        run(
            [
                initdb,
                "-D",
                str(data),
                "-U",
                "postgres",
                "-A",
                "trust",
                "--encoding=UTF8",
                "--locale=C",
            ]
        )
    else:
        print(f"cluster already initialized: {data}")

    status = subprocess.run(
        [pg_ctl, "-D", str(data), "status"],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    if status.returncode != 0:
        log = data / "server.log"
        run(
            [
                pg_ctl,
                "-D",
                str(data),
                "-o",
                f"-p {args.port} -h 127.0.0.1",
                "-l",
                str(log),
                "start",
            ]
        )
    else:
        print("cluster is already running")

    exists = subprocess.run(
        [
            psql,
            "-h",
            "127.0.0.1",
            "-p",
            str(args.port),
            "-U",
            "postgres",
            "-d",
            "postgres",
            "-tAc",
            f"SELECT 1 FROM pg_database WHERE datname = '{args.database}'",
        ],
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()
    if exists != "1":
        run(
            [
                createdb,
                "-h",
                "127.0.0.1",
                "-p",
                str(args.port),
                "-U",
                "postgres",
                args.database,
            ]
        )
    else:
        print(f"database already exists: {args.database}")

    print("\nReady.")
    print(
        "Set EXECUTION_LAB_DATABASE_URL="
        f"postgresql+psycopg://postgres@127.0.0.1:{args.port}/{args.database}"
    )


if __name__ == "__main__":
    main()
