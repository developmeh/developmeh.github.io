#!/usr/bin/env python3
"""Make the fork of the Recipe language edition that this repository commits.

Usage (from the repository root, on the computer that holds the notebook):

    nix develop ./deploy --command python3 .scripts/recipe_fork.py \\
        NOTEBOOK NOTE burl/recipe-language.burl

NOTE is the number of the edition's root note in NOTEBOOK. The installed
burl-backend is used (--burl-backend names another).

NOTEBOOK is read only by `burl-backend fork`. Like any fork, that writes a
record of the copy into NOTEBOOK.

A fork carries more than its notes: who wrote each line, computer names and
public keys. Those rows are deleted here, and the file is then searched for
the names they held. The script stops, and leaves DESTINATION as it was, when
a note has a remark, when the fork holds anything outside the lists below, or
when a name is still in the file.

Commit DESTINATION only when no burl has it open.
"""

import argparse
import getpass
import json
import os
import shutil
import socket
import sqlite3
import subprocess
import sys
import tempfile
from pathlib import Path

# Rows burl carries into a fork that say who and where.
DELETE = [
    "attribution_writes", "line_attributions", "identity_keys", "alias_certificates",
    "cross_signatures", "key_revocations", "trust_records", "guidance_writes", "shader_writes",
]
# The only tables that may hold rows afterwards: the notes, their text and
# links, burl's hashes of them, and the record that lets a fork merge back.
ALLOWED = {
    "notes", "blocks", "links", "merkle_roots", "note_hashes", "notebook_identity",
    "objects", "object_edges", "file_settings", "published_copies",
    "notes_fts", "notes_fts_config", "notes_fts_data", "notes_fts_docsize", "notes_fts_idx",
}
ALLOWED_SETTINGS = {"fork_of", "home_ids"}
ALLOWED_OBJECTS = {"block", "note", "root", "settings"}


class Stop(Exception):
    pass


def backend(program, *args):
    done = subprocess.run([program, *map(str, args)], capture_output=True, text=True)
    if done.returncode != 0:
        raise Stop("burl-backend %s: %s" % (args[0], done.stderr.strip()))
    return done.stdout


def names_in(db):
    """Every name, key and host the fork holds about people and computers."""
    found = set()
    for query in (
        "SELECT author FROM attribution_writes", "SELECT host FROM attribution_writes",
        "SELECT author FROM guidance_writes", "SELECT host FROM guidance_writes",
        "SELECT key_fingerprint FROM attribution_writes",
        "SELECT name FROM identity_keys", "SELECT fingerprint FROM identity_keys",
        "SELECT public_key FROM identity_keys", "SELECT alias_name FROM alias_certificates",
    ):
        for (value,) in db.execute(query):
            if value:
                found.add(value if isinstance(value, bytes) else value.encode())
    return found


def names_here():
    """This computer's and this person's names, whether or not the fork held them."""
    found = {socket.gethostname(), getpass.getuser(), str(Path.home())}
    for key in ("user.name", "user.email"):
        said = subprocess.run(["git", "config", "--get", key], capture_output=True, text=True)
        found.add(said.stdout.strip())
    return {n.encode() for n in found if n}


def clean(fork, root):
    """Take the names out of `fork`, and stop if it holds anything unexpected."""
    db = sqlite3.connect(fork, isolation_level=None)
    try:
        if db.execute("SELECT count(*) FROM annotations").fetchone()[0]:
            titles = db.execute(
                "SELECT DISTINCT n.title FROM annotations a JOIN notes n ON n.stable_id = a.note_stable_id")
            raise Stop("remarks on: %s. Remove them in burl, then run this again."
                       % ", ".join('"%s"' % t for (t,) in titles))
        names = names_in(db) | names_here()
        db.execute("PRAGMA secure_delete = ON")
        db.execute("BEGIN")
        for table in DELETE:
            db.execute('DELETE FROM "%s"' % table)
        db.execute("COMMIT")
        db.execute("VACUUM")

        for (table,) in db.execute("SELECT name FROM sqlite_master WHERE type = 'table'").fetchall():
            if table not in ALLOWED and db.execute('SELECT 1 FROM "%s" LIMIT 1' % table).fetchone():
                raise Stop('the fork has rows in "%s"' % table)
        for (key,) in db.execute("SELECT key FROM file_settings"):
            if key not in ALLOWED_SETTINGS:
                raise Stop('the fork has the setting "%s"' % key)
        for (kind,) in db.execute("SELECT DISTINCT kind FROM objects"):
            if kind not in ALLOWED_OBJECTS:
                raise Stop('the fork holds "%s" data' % kind)
        under = db.execute(
            "WITH RECURSIVE t(id) AS (SELECT id FROM notes WHERE stable_id = ? AND parent_id IS NULL"
            " UNION SELECT n.id FROM notes n JOIN t ON n.parent_id = t.id) SELECT count(*) FROM t",
            (root,)).fetchone()[0]
        total = db.execute("SELECT count(*) FROM notes").fetchone()[0]
        if not under or under != total:
            raise Stop("the fork holds %d notes, %d of them under the edition's root" % (total, under))
    finally:
        db.close()

    data = fork.read_bytes().lower()
    for name in sorted(names):
        if len(name) >= 3 and name.lower() in data:
            raise Stop("the file still holds %r; it may be in a note's text" % name)
    return total


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("notebook", type=Path)
    parser.add_argument("note", type=int)
    parser.add_argument("destination", type=Path)
    parser.add_argument("--burl-backend", default="burl-backend")
    args = parser.parse_args()
    try:
        for side in ("-wal", "-journal"):
            path = Path(str(args.destination) + side)
            if path.exists() and path.stat().st_size:
                raise Stop("%s is in use: %s holds data" % (args.destination, path.name))
        with tempfile.TemporaryDirectory() as work:
            fork = Path(work) / "fork.burl"
            made = json.loads(backend(
                args.burl_backend, "fork", args.notebook, args.note, fork,
                "--guidance=false", "--links-out=false", "--backlinks=false"))
            total = clean(fork, made["note"])
            # burl itself still reads it. A copy, as opening may write.
            check = Path(work) / "check.burl"
            shutil.copy(fork, check)
            read = backend(args.burl_backend, "export", check, 1, "--depth=all")
            if len(read.splitlines()) != total:
                raise Stop("burl reads %d of the fork's %d notes" % (len(read.splitlines()), total))
            args.destination.parent.mkdir(parents=True, exist_ok=True)
            staged = Path(str(args.destination) + ".new")
            shutil.copy(fork, staged)
            os.replace(staged, args.destination)
    except Stop as e:
        sys.exit("recipe-fork: stopped\n%s" % e)
    print("recipe-fork: %d notes written to %s" % (total, args.destination))


if __name__ == "__main__":
    main()
