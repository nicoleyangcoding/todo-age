import json
import time

import pytest

from todo_age import report
from todo_age.cli import main
from todo_age.scan import GitError, scan, tag_pattern


def _setup(repo):
    repo.write("old.py", "x = 1\n# TODO: handle refunds\n")
    repo.commit(days_ago=900, author="Dana", email="dana@example.com")
    repo.write("api/routes.js", "// FIXME race condition\nconst a = 1;\n/* HACK: temporary */\n")
    repo.commit(days_ago=100, author="Lee", email="lee@example.com")
    repo.write("old.py", "x = 1\n# TODO: handle refunds\n# TODO add tests\n")
    repo.commit(days_ago=5, author="Sam", email="sam@example.com")


def test_tag_pattern_needs_word_boundaries():
    pattern = tag_pattern(("TODO", "FIXME"))
    assert pattern.search("# TODO: x")
    assert pattern.search("//TODO(dana)")
    assert not pattern.search("todo_list = []")
    assert not pattern.search("TODOS = 3")
    assert not pattern.search("MYTODO")


def test_scan_dates_each_line(repo):
    _setup(repo)
    items = {(i.path, i.line): i for i in scan(repo.path)}
    assert set(items) == {("old.py", 2), ("old.py", 3), ("api/routes.js", 1), ("api/routes.js", 3)}
    assert items[("old.py", 2)].author == "Dana"  # untouched line keeps its original author
    assert items[("old.py", 3)].author == "Sam"
    assert items[("api/routes.js", 3)].text == "HACK: temporary"
    now = time.time()
    assert 899 <= report.age_days(items[("old.py", 2)], now) <= 901


def test_uncommitted_and_untracked_lines(repo):
    _setup(repo)
    repo.write("new.py", "# TODO brand new\n")
    repo.write("old.py", "x = 1\n# TODO: handle refunds\n# TODO add tests\n# FIXME not committed\n")
    items = {(i.path, i.line): i for i in scan(repo.path)}
    assert items[("new.py", 1)].author == "(uncommitted)"
    assert items[("old.py", 4)].author == "(uncommitted)"
    assert not items[("old.py", 4)].committed


def test_ignores_binary_and_gitignored(repo):
    repo.write(".gitignore", "build/\n")
    repo.write("build/out.py", "# TODO ignored\n")
    (repo.path / "blob.bin").write_bytes(b"\x00\x01TODO\x00")
    repo.write("a.py", "# TODO keep\n")
    repo.commit(days_ago=1)
    assert [i.path for i in scan(repo.path)] == ["a.py"]


def test_exclude(repo, capsys):
    repo.write("app.py", "# TODO keep\n")
    repo.write("vendor/lib.py", "# TODO not ours\n")
    repo.write("static/app.min.js", "/* FIXME minified */\n")
    repo.write("src/vendor/inner.py", "# TODO nested folder, same name\n")
    repo.commit(days_ago=10)

    def paths(*args):
        assert main(["-C", str(repo.path), "--format", "json", *args]) == 0
        return sorted(i["file"] for i in json.loads(capsys.readouterr().out)["items"])

    assert paths("--exclude", "vendor/", "--exclude", "*.min.js") == ["app.py", "src/vendor/inner.py"]
    assert paths("--exclude", "vendor") == ["app.py", "src/vendor/inner.py", "static/app.min.js"]
    assert paths("src", "static", "--exclude", "src/vendor") == ["static/app.min.js"]


def test_pyproject_config(repo, capsys):
    repo.write("app.py", "# TODO keep\n# BUG custom tag\n# FIXME default tag\n")
    repo.write("vendor/lib.py", "# TODO not ours\n")
    repo.write("gen/out.py", "# TODO generated\n")
    repo.write("pyproject.toml", '[tool.todo-age]\ntags = ["TODO", "BUG"]\nexclude = ["vendor/"]\n')
    repo.commit(days_ago=10)

    def found(*args):
        assert main(["-C", str(repo.path / "gen"), "--format", "json", *args]) == 0
        return sorted((i["file"], i["tag"]) for i in json.loads(capsys.readouterr().out)["items"])

    assert found() == [("app.py", "BUG"), ("app.py", "TODO"), ("gen/out.py", "TODO")]
    assert found("--tags", "FIXME") == [("app.py", "FIXME")]
    assert found("--exclude", "gen/") == [("app.py", "BUG"), ("app.py", "TODO")]


def test_pyproject_config_lines_are_not_markers(repo, capsys):
    repo.write(
        "pyproject.toml",
        '[project]\nname = "demo"  # TODO pick a name\n\n'
        '[tool.todo-age]\ntags = [\n  "TODO",\n  "FIXME",\n]\n\n'
        "[tool.ruff]\n# FIXME raise the line length\n",
    )
    repo.commit(days_ago=3)
    assert main(["-C", str(repo.path), "--format", "json"]) == 0
    items = json.loads(capsys.readouterr().out)["items"]
    assert sorted((i["line"], i["tag"]) for i in items) == [(2, "TODO"), (11, "FIXME")]


def test_pyproject_without_section_uses_defaults(repo, capsys):
    repo.write("app.py", "# HACK default tag\n")
    repo.write("pyproject.toml", '[project]\nname = "demo"\n')
    repo.commit(days_ago=1)
    assert main(["-C", str(repo.path), "--format", "json"]) == 0
    assert [i["tag"] for i in json.loads(capsys.readouterr().out)["items"]] == ["HACK"]


@pytest.mark.parametrize(
    "toml, message",
    [
        ('[tool.todo-age]\ntags = "TODO"\n', "tags must be a list of strings"),
        ("[tool.todo-age]\nexclude = [1]\n", "exclude must be a list of strings"),
        ("[tool.todo-age]\nexcludes = []\n", "unknown key in [tool.todo-age]: excludes"),
        ("[tool.todo-age\n", "can't read pyproject.toml"),
    ],
)
def test_bad_pyproject_config(repo, capsys, toml, message):
    repo.write("app.py", "# TODO\n")
    repo.write("pyproject.toml", toml)
    assert main(["-C", str(repo.path)]) == 2
    assert message in capsys.readouterr().err


def test_not_a_repo(tmp_path):
    with pytest.raises(GitError):
        scan(tmp_path)
    assert main(["-C", str(tmp_path)]) == 2


def test_cli_filters_and_sorting(repo, capsys):
    _setup(repo)
    assert main(["-C", str(repo.path), "--format", "json"]) == 0
    data = json.loads(capsys.readouterr().out)
    ages = [row["age_days"] for row in data["items"]]
    assert ages == sorted(ages, reverse=True)
    assert data["summary"].startswith("4 markers")

    main(["-C", str(repo.path), "--older-than", "1y", "--format", "json"])
    assert [r["author"] for r in json.loads(capsys.readouterr().out)["items"]] == ["Dana"]

    main(["-C", str(repo.path), "--author", "lee@", "--format", "json"])
    assert {r["author"] for r in json.loads(capsys.readouterr().out)["items"]} == {"Lee"}

    main(["-C", str(repo.path), "--tags", "HACK", "--format", "json"])
    assert [r["tag"] for r in json.loads(capsys.readouterr().out)["items"]] == ["HACK"]

    main(["-C", str(repo.path), "api", "--format", "json"])
    assert {r["file"] for r in json.loads(capsys.readouterr().out)["items"]} == {"api/routes.js"}


def test_cli_fail_gate(repo, capsys):
    _setup(repo)
    assert main(["-C", str(repo.path), "--fail-if-older-than", "2y"]) == 1
    assert main(["-C", str(repo.path), "--fail-if-older-than", "3y"]) == 0


def test_table_and_limit(repo, capsys):
    _setup(repo)
    assert main(["-C", str(repo.path), "--limit", "1"]) == 0
    out = capsys.readouterr().out
    assert out.splitlines()[0].startswith("AGE")
    assert "old.py:2" in out and "Showing the 1 oldest" in out


def test_markdown_links(repo, capsys):
    _setup(repo)
    main(["-C", str(repo.path), "--format", "markdown", "--repo-url", "https://github.com/x/y"])
    out = capsys.readouterr().out
    assert "| Age | Author | Location | Text |" in out
    assert "](https://github.com/x/y/blob/" in out


def test_markdown_limit_keeps_full_summary(repo, capsys):
    _setup(repo)
    main(["-C", str(repo.path), "--format", "markdown", "--limit", "2"])
    out = capsys.readouterr().out
    assert out.startswith("**4 markers, ")
    rows = [line for line in out.splitlines() if line.startswith("| ")][2:]
    assert len(rows) == 2
    assert out.rstrip().endswith("Showing the 2 oldest of 4.")
    main(["-C", str(repo.path), "--format", "markdown"])
    assert "Showing the" not in capsys.readouterr().out


def test_json_limit_keeps_full_summary(repo, capsys):
    _setup(repo)
    main(["-C", str(repo.path), "--format", "json", "--limit", "1"])
    data = json.loads(capsys.readouterr().out)
    assert data["summary"].startswith("4 markers, ")
    assert [i["file"] for i in data["items"]] == ["old.py"]


def test_csv(repo, capsys):
    _setup(repo)
    main(["-C", str(repo.path), "--format", "csv"])
    lines = capsys.readouterr().out.splitlines()
    assert lines[0] == "age_days,author,email,file,line,tag,text,commit,issue"
    assert len(lines) == 5


def test_empty_repo(repo, capsys):
    repo.write("a.py", "x = 1\n")
    repo.commit(days_ago=1)
    assert main(["-C", str(repo.path)]) == 0
    assert "No TODOs found." in capsys.readouterr().out


@pytest.mark.parametrize(("text", "days"), [("90d", 90), ("2w", 14), ("6m", 180), ("1y", 365), ("3mo", 90)])
def test_parse_age(text, days):
    assert report.parse_age(text) == days


def test_parse_age_rejects_garbage():
    with pytest.raises(ValueError):
        report.parse_age("old")


def test_human_age():
    assert report.human_age(0) == "new"
    assert report.human_age(45) == "45d"
    assert report.human_age(400) == "13mo"
    assert report.human_age(1000) == "2.7y"


def test_file_names_with_spaces(repo):
    repo.write("my notes/plan v2.md", "- TODO: write intro\n")
    repo.commit(days_ago=3)
    (item,) = scan(repo.path)
    assert item.path == "my notes/plan v2.md" and item.author == "Test"


def test_issue_references(repo, capsys):
    repo.write(
        "a.py",
        "# TODO(#123): drop the shim\n"
        "# FIXME(dana, #45) flaky\n"
        "# TODO #7: rename\n"
        "# TODO: see #99 later\n"
        "# HACK(dana) no issue\n",
    )
    repo.commit(days_ago=3)
    issues = {i.line: i.issue for i in scan(repo.path)}
    assert issues == {1: 123, 2: 45, 3: 7, 4: None, 5: None}

    url = "https://github.com/you/repo"
    assert main(["-C", str(repo.path), "--format", "markdown", "--repo-url", url]) == 0
    out = capsys.readouterr().out
    assert f"TODO([#123]({url}/issues/123)): drop the shim" in out
    assert "see #99 later" in out

    assert main(["-C", str(repo.path), "--format", "json"]) == 0
    rows = {r["line"]: r["issue"] for r in json.loads(capsys.readouterr().out)["items"]}
    assert rows[1] == 123 and rows[4] is None


def test_by_author(repo, capsys):
    _setup(repo)
    rows = report.by_author(scan(repo.path), time.time())
    assert [(r["author"], r["markers"]) for r in rows] == [("Lee", 2), ("Dana", 1), ("Sam", 1)]
    assert 99 <= rows[0]["median_age_days"] <= 101

    assert main(["-C", str(repo.path), "--by-author"]) == 0
    out = capsys.readouterr().out.splitlines()
    assert out[0].split() == ["AUTHOR", "MARKERS", "MEDIAN", "OLDEST"]
    assert out[1].split()[:2] == ["Lee", "2"]
    assert out[-1].startswith("4 markers")

    main(["-C", str(repo.path), "--by-author", "--format", "json", "--older-than", "1y"])
    data = json.loads(capsys.readouterr().out)
    assert [r["author"] for r in data["authors"]] == ["Dana"]

    main(["-C", str(repo.path), "--by-author", "--format", "csv"])
    lines = capsys.readouterr().out.splitlines()
    assert lines[0] == "author,markers,median_age_days,oldest_age_days" and len(lines) == 4

    main(["-C", str(repo.path), "--by-author", "--format", "markdown"])
    assert "| Author | Markers | Median age | Oldest |" in capsys.readouterr().out

    main(["-C", str(repo.path), "--by-author", "--limit", "1"])
    assert "Showing 1 of 3 authors" in capsys.readouterr().out
    assert main(["-C", str(repo.path), "--by-author", "--fail-if-older-than", "2y"]) == 1


def test_since_shows_only_new_markers(repo, capsys):
    _setup(repo)
    repo.run("tag", "base")
    repo.write(
        "api/routes.js", "// FIXME race condition\nconst a = 1;\n/* HACK: temporary */\n// TODO retry\n"
    )
    repo.commit(days_ago=1, author="Kim", email="kim@example.com")
    repo.write("new.py", "# XXX not committed yet\n")
    assert main(["-C", str(repo.path), "--since", "base", "--format", "json"]) == 0
    items = json.loads(capsys.readouterr().out)["items"]
    found = [(r["file"], r["author"]) for r in items]
    assert found == [("api/routes.js", "Kim"), ("new.py", "(uncommitted)")]


def test_since_head_leaves_only_uncommitted(repo, capsys):
    _setup(repo)
    assert main(["-C", str(repo.path), "--since", "HEAD"]) == 0
    assert "No TODOs found." in capsys.readouterr().out


@pytest.mark.parametrize("rev", ["no-such-branch", "--all"])
def test_since_bad_revision(repo, capsys, rev):
    _setup(repo)
    assert main(["-C", str(repo.path), f"--since={rev}"]) == 2
    assert f"not a commit: {rev}" in capsys.readouterr().err


def test_badge(repo, capsys):
    _setup(repo)

    def badge(*args):
        assert main(["-C", str(repo.path), "--format", "badge", *args]) == 0
        return json.loads(capsys.readouterr().out)

    expected = {"schemaVersion": 1, "label": "median TODO age", "message": "3mo", "color": "green"}
    assert badge() == expected
    assert badge("--limit", "1") == expected
    assert badge("--older-than", "1y")["color"] == "red"
    none = badge("--tags", "XXX")
    assert (none["message"], none["color"]) == ("none", "brightgreen")


@pytest.mark.parametrize(
    ("days", "color"),
    [(179, "green"), (180, "yellow"), (364, "yellow"), (365, "orange"), (729, "orange"), (730, "red")],
)
def test_badge_colors(repo, days, color):
    repo.write("a.py", "# TODO x\n")
    repo.commit(days_ago=days)
    assert json.loads(report.badge(scan(repo.path), time.time()))["color"] == color


def test_badge_rejects_by_author(repo, capsys):
    with pytest.raises(SystemExit):
        main(["-C", str(repo.path), "--by-author", "--format", "badge"])
    assert "can't be combined with --by-author" in capsys.readouterr().err
