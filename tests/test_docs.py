# -*- coding: utf-8 -*-
"""Doc-contract tests for the skill instructions.

These do not judge prose. They catch the class of defect found in the v7 run:
a procedure naming a script, flag or path that no longer exists, an outbox
name drifting between files, a template missing a field the linter reads, or
a procedure that no longer reaches the send gate.

What they cannot check: whether the text is understandable and whether a DM
follows it in a live scene. That is the blind run in `TEST_MODULES/PROCEDURE.md`.
"""
import os
import pathlib
import re
import subprocess
import sys
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]

# The display companion is not part of this checkout (paths.md).
EXTERNAL_SCRIPTS = {"send.py", "push_stats.py", "www.py"}

# Links with placeholders point at a built module, not at this repo.
PLACEHOLDER_LINKS = ("<", "N-slug/", "SYSTEM-PORTING.md")

FENCE_RE = re.compile(r"^```.*?^```[^\n]*$", re.M | re.S)
INLINE_CODE_RE = re.compile(r"`[^`\n]+`")
LINK_RE = re.compile(r"\]\(([^)\s]+)\)")

FLAG_RE = re.compile(r"(?<![\w-])--[a-z][\w-]*")
CMD_RE = re.compile(
    r"^(?:python\s+|(?:\$|PS>)\s+)?(?P<path>(?:[\w.-]+/)*[\w-]+\.py)\b(?P<rest>.*)$")
IDENT_RE = re.compile(r"^[a-z][\w-]*$")


def md_files():
    return sorted(p for p in ROOT.rglob("*.md")
                  if not {".git", "archive"} & set(p.parts))


def read(rel):
    return (ROOT / rel).read_text(encoding="utf-8")


def script_path(path):
    """Resolve a script mentioned in a doc; prefer scripts/ for bare names."""
    candidate = ROOT / path.replace("\\", "/")
    if candidate.exists():
        return candidate
    if "/" not in path:
        candidate = ROOT / "scripts" / path
        if candidate.exists():
            return candidate
    found = sorted(p for p in ROOT.rglob(pathlib.Path(path).name)
                   if ".git" not in p.parts)
    return found[0] if found else None


def fenced_commands():
    """Yield (file, line number, command) for command lines inside code fences.

    Continues a line ending in `\\`; skips prose, comments and blank lines.
    """
    for path in md_files():
        rel = path.relative_to(ROOT).as_posix()
        inside = False
        pending = ""
        for number, raw in enumerate(
                path.read_text(encoding="utf-8").splitlines(), 1):
            line = raw.strip()
            if line.startswith("```"):
                inside = not inside
                pending = ""
                continue
            if not inside or line.startswith("#"):
                continue
            if pending:
                line = pending + " " + line
                pending = ""
            if line.endswith("\\"):
                pending = line[:-1].rstrip()
                continue
            match = CMD_RE.match(line)
            if match:
                yield rel, number, match.group("path"), match.group("rest")


def link_targets(text):
    """Link targets in prose, ignoring code fences and inline code spans.

    A doc may quote the syntax itself, e.g. `` `](...)` `` in TESTING.md.
    That sample is not a link: on Windows a path of only dots is the directory
    itself, so it resolved and the test passed, while on Linux it broke CI.
    """
    text = FENCE_RE.sub("", text)
    text = INLINE_CODE_RE.sub("", text)
    return LINK_RE.findall(text)


def section(text, heading):
    """Return a markdown section, ignoring headings inside code fences."""
    lines = text.splitlines()
    fence = False
    start = level = None
    for i, line in enumerate(lines):
        if line.strip().startswith("```"):
            fence = not fence
            continue
        if not fence and line.strip() == heading:
            start, level = i, len(heading) - len(heading.lstrip("#"))
            break
    if start is None:
        return ""
    body = [lines[start]]
    fence = False
    for line in lines[start + 1:]:
        if line.strip().startswith("```"):
            fence = not fence
        elif not fence and line.startswith("#"):
            depth = len(line) - len(line.lstrip("#"))
            if depth <= level:
                break
        body.append(line)
    return "\n".join(body)


class DocLinkTest(unittest.TestCase):
    def test_local_links_resolve(self):
        broken = []
        for path in md_files():
            rel = path.relative_to(ROOT).as_posix()
            text = path.read_text(encoding="utf-8")
            for target in link_targets(text):
                if target.startswith(("http://", "https://", "mailto:", "#")):
                    continue
                if any(mark in target for mark in PLACEHOLDER_LINKS):
                    continue
                local = (path.parent / target.split("#")[0]).resolve()
                if not local.exists():
                    broken.append(f"{rel} -> {target}")
        self.assertEqual(broken, [], "broken local links:\n" + "\n".join(broken))

    def test_link_syntax_quoted_in_code_is_not_a_link(self):
        # `](...)` inside a code span is a sample, not a link (it resolved on
        # Windows and broke the Linux CI run).
        self.assertEqual(
            link_targets("Локальные `](...)` и [канон](ref/post.md)."),
            ["ref/post.md"])
        self.assertEqual(link_targets("```\n[пример](missing.md)\n```\n"), [])

    def test_referenced_repo_files_exist(self):
        pattern = re.compile(
            r"(?<![\w/])(?:templates|run|build|ref|scripts|systems)/[\w./-]+\.(?:md|py)")
        broken = []
        for path in md_files():
            rel = path.relative_to(ROOT).as_posix()
            for ref in set(pattern.findall(path.read_text(encoding="utf-8"))):
                if "<" in ref or ">" in ref:
                    continue
                if not (ROOT / ref).exists():
                    broken.append(f"{rel} -> {ref}")
        self.assertEqual(broken, [], "missing referenced files:\n" + "\n".join(broken))


class DocCommandTest(unittest.TestCase):
    def test_fenced_scripts_exist(self):
        missing = set()
        for rel, number, name, _rest in fenced_commands():
            if name in EXTERNAL_SCRIPTS:
                continue
            if script_path(name) is None:
                missing.add(f"{rel}:{number}: {name}")
        self.assertEqual(sorted(missing), [],
                         "scripts in fenced commands do not exist:\n"
                         + "\n".join(sorted(missing)))

    def test_fenced_flags_are_implemented(self):
        # Broken flags mean the DM will type a command that dies.
        bad = []
        cache = {}
        for rel, number, name, rest in fenced_commands():
            path = script_path(name)
            if path is None or name in EXTERNAL_SCRIPTS:
                continue
            if path not in cache:
                cache[path] = path.read_text(encoding="utf-8")
            source = cache[path]
            for flag in sorted(set(FLAG_RE.findall(rest))):
                if flag in ("--help", "--version"):
                    continue
                if flag not in source:
                    bad.append(f"{rel}:{number}: {name} {flag}")
        self.assertEqual(bad, [], "flags no script implements:\n" + "\n".join(bad))

    def test_documented_subcommands_exist(self):
        # Only scripts with argparse subparsers can be checked this way.
        wanted = {}
        for rel, number, name, rest in fenced_commands():
            path = script_path(name)
            if path is None or name in EXTERNAL_SCRIPTS:
                continue
            source = path.read_text(encoding="utf-8")
            if "add_parser(" not in source:
                continue
            token = rest.split()[0] if rest.split() else ""
            if not IDENT_RE.match(token):
                continue
            wanted.setdefault(path, (name, set()))[1].add(token)
        bad = []
        for path, (name, tokens) in sorted(wanted.items()):
            env = dict(os.environ, PYTHONIOENCODING="utf-8")
            proc = subprocess.run(
                [sys.executable, str(path), "--help"],
                cwd=str(ROOT), capture_output=True, text=True,
                encoding="utf-8", errors="replace", env=env)
            help_text = proc.stdout + proc.stderr
            if proc.returncode != 0:
                bad.append(f"{name}: --help exits {proc.returncode}")
                continue
            for token in sorted(tokens):
                if token not in help_text:
                    bad.append(f"{name}: documented subcommand '{token}' is gone")
        self.assertEqual(bad, [], "\n".join(bad))


class OutboxFlowTest(unittest.TestCase):
    def test_voice_does_not_name_the_log_file(self):
        # `ref/voice.md` is about prose; naming the log file there primes a
        # manual edit instead of the scripted flow.
        self.assertNotIn("TRANSCRIPT", read("ref/voice.md"))

    def test_exchange_order_is_complete_and_gated(self):
        body = section(read("run/scene.md"), "### Порядок обмена")
        self.assertTrue(body, "run/scene.md: '### Порядок обмена' is missing")
        for step in ("_out/dN-HHMM.md", "deliver.py", "lint_send.py",
                     "note.py transcript", "note.py hidden", "hidden.md"):
            self.assertIn(step, body, f"'Порядок обмена' lost step: {step}")
        self.assertNotIn("TRANSCRIPT", body)
        self.assertLess(body.index("lint_send.py"), body.index("note.py transcript"),
                        "the gate must run before the exchange is logged")

    def test_outbox_name_is_uniform(self):
        documents = ("SKILL.md", "table-contract.md", "paths.md",
                     "run/scene.md", "run/combat.md", "ref/data-model.md",
                     "ref/scripts.md")
        for rel in documents:
            text = read(rel)
            self.assertNotIn("_out/<", text, f"{rel}: old placeholder `_out/<...>`")
            self.assertRegex(text, r"dN-HHMM|d3-1810",
                             f"{rel}: outbox name is not `dN-HHMM.md`")

    def test_hidden_is_kept_out_of_the_outbox(self):
        # The linter rejects it; the procedure says where it goes instead.
        self.assertIn("[hidden]", read("scripts/lint_send.py"))
        body = section(read("run/scene.md"), "### Порядок обмена")
        self.assertIn("[hidden]", body)
        self.assertIn("hidden.md", body)

    def test_no_old_sidecar_names(self):
        # Split output is a directory: _out/d3-1810/{open,hidden,rolls.json}.
        # The old flat sidecars send the DM looking for files nobody writes.
        pattern = re.compile(r"_out/[\w-]+\.(?:rolls\.json|hidden\.txt)")
        bad = []
        for path in md_files():
            for line_no, line in enumerate(
                    path.read_text(encoding="utf-8").splitlines(), 1):
                if pattern.search(line):
                    rel = path.relative_to(ROOT).as_posix()
                    bad.append(f"{rel}:{line_no}: {line.strip()[:80]}")
        self.assertEqual(bad, [], "stale _out sidecar names:\n" + "\n".join(bad))


class RoutingTest(unittest.TestCase):
    def test_every_run_procedure_is_reachable(self):
        # A new run/*.md that SKILL.md never routes to is dead weight.
        routed = set(re.findall(r"run/[\w-]+\.md", read("SKILL.md")))
        existing = {f"run/{p.name}" for p in (ROOT / "run").glob("*.md")}
        self.assertEqual(sorted(existing - routed), [],
                         "run procedures not referenced from SKILL.md")

    def test_deviation_kinds_are_documented(self):
        source = read("scripts/deviation.py")
        kinds = re.search(r"KINDS\s*=\s*\(([^)]+)\)", source)
        self.assertIsNotNone(kinds, "deviation.py: KINDS not found")
        values = re.findall(r"[\"']([\w -]+)[\"']", kinds.group(1))
        docs = "\n".join(read(rel) for rel in (
            "ref/scripts.md", "templates/deviations.md",
            "table-contract.md", "SKILL.md"))
        for value in values:
            self.assertIn(value, docs, f"deviation kind '{value}' is undocumented")


class SagaContractTest(unittest.TestCase):
    def test_npc_lines_are_self_contained(self):
        # Old modules keep NPCs in one NPC-CAST.md, not in registry cards;
        # a link-only SAGA cannot be read without the old module.
        text = read("templates/saga.md")
        header = next(line for line in text.splitlines()
                      if line.startswith("| НПЦ"))
        for column in ("НПЦ", "Кто", "Статус", "Что хочет"):
            self.assertIn(column, header)
        self.assertNotIn("Где детали", header)
        self.assertIn("самодостаточны", text)

    def test_saga_rules_cover_both_module_layouts(self):
        text = read("templates/saga.md")
        self.assertIn("NPC-CAST.md", text)
        self.assertIn("registry/npcs/", text)
        for rel in ("build/module.md", "run/module-end.md", "ref/state-files.md"):
            self.assertIn("NPC-CAST.md", read(rel), f"{rel}: legacy layout is lost")


class MapContractTest(unittest.TestCase):
    def test_transition_prose_has_its_own_section(self):
        # The edge table stays machine-readable; observation goes to prose.
        model = read("ref/data-model.md")
        self.assertIn("## Переходы: описание", model)
        self.assertIn("От → До", model)
        self.assertIn("## Переходы: описание", read("build/location.md"))
        self.assertIn("## Переходы: описание", read("run/exploration.md"))

    def test_edge_table_is_not_asked_to_hold_prose(self):
        # Time/danger/condition stay short; long text would break `route`.
        text = read("ref/data-model.md")
        body = section(text, "## Переходы (карта)")
        self.assertIn("| От | До | Время | Тип | Опасность | Условие | Обратно |", body)


class PostFormatContractTest(unittest.TestCase):
    """The player-facing post has one contract file; procedures only point to it.

    The OOC rule was added once and had to be repeated in six documents; the
    copies drift. Keep the text in `ref/post.md`, the gate in `lint_send.py`.
    """

    def test_canonical_contract_covers_the_post(self):
        text = read("ref/post.md")
        for token in ("_out/dN-HHMM.md", "[OOC]", "[hidden]", "lint_send.py",
                      "note.py transcript", "Порядок ходов", "ошибк"):
            self.assertIn(token, text, f"ref/post.md lost: {token}")

    def test_procedures_point_at_the_contract(self):
        for rel in ("SKILL.md", "table-contract.md", "ref/voice.md",
                    "run/scene.md", "run/combat.md"):
            self.assertIn("ref/post.md", read(rel),
                          f"{rel}: no pointer to the post contract")

    def test_layout_rule_is_not_restated(self):
        # One source for "several [OOC] blocks need a blank line between them".
        phrase = re.compile(r"пуст\w*\s+строк")
        bad = []
        for path in md_files():
            rel = path.relative_to(ROOT).as_posix()
            if rel == "ref/post.md":
                continue
            if phrase.search(path.read_text(encoding="utf-8")):
                bad.append(rel)
        self.assertEqual(bad, [], "post layout rule is restated in:\n" + "\n".join(bad))


class TemplateContractTest(unittest.TestCase):
    def test_sheet_template_has_one_resources_block(self):
        text = read("templates/character-sheet.md")
        self.assertEqual(text.count("## Resources"), 1,
                         "sheet template has two Resources sections again")
        self.assertIn("<!-- SLOTS:START -->", text)
        self.assertIn("slots.py", text)

    def test_slot_writer_is_reachable(self):
        for rel in ("run/character.md", "run/combat.md", "ref/scripts.md",
                    "paths.md", "SKILL.md"):
            self.assertIn("slots.py", read(rel), f"{rel}: no slots.py")

    def test_sidekick_sheet_has_a_machine_readable_header(self):
        text = read("templates/sidekick-sheet.md")
        for token in ("**Уровень:**", "**HP:**", "**AC:**", "SLOTS:START",
                      "sidekick.py"):
            self.assertIn(token, text, f"sidekick template lost: {token}")

    def test_sidekick_contract_is_reachable(self):
        body = section(read("run/companion.md"), "## Сайдкик с полным листом")
        self.assertTrue(body, "run/companion.md: sidekick section is missing")
        for step in ("sidekick.py status", "sidekick.py sync",
                     "sidekick.py check", "sheet: Tobr.md",
                     "templates/sidekick-sheet.md"):
            self.assertIn(step, body, f"sidekick section lost: {step}")
        self.assertIn("sidekick.py", read("ref/scripts.md"))
        self.assertIn("sidekick", read("ref/state-files.md"))

    def test_state_template_has_fields_the_linter_reads(self):
        text = read("templates/state.md")
        for field in ("**Time:**", "**Date:**", "**Сцена/обмен:**",
                      "## Недавние события", "## Часы"):
            self.assertIn(field, text, f"STATE template lost: {field}")

    def test_plan_template_has_the_faction_move_table(self):
        text = read("templates/plan.md")
        self.assertIn("## Ходы фракций", text)
        header = next(line for line in text.splitlines()
                      if line.startswith("| Фракция"))
        for column in ("Фракция", "Ход", "Статус"):
            self.assertIn(column, header)

    def test_knowledge_template_has_lint_columns(self):
        text = read("templates/knowledge.md")
        for column in ("Факт", "Кто из НПЦ знает", "Триггер"):
            self.assertIn(column, text)

    def test_rolls_template_has_visibility_column(self):
        text = read("templates/rolls.md")
        header = next(line for line in text.splitlines()
                      if line.startswith("| #"))
        for column in ("Проверка", "Бросок", "Скрытый"):
            self.assertIn(column, header)


if __name__ == "__main__":
    unittest.main()
