"""Requirement 516: which pages a change touches, what their pictures show and what stops it."""

from __future__ import annotations

import json
import os
import stat
import sys
import time
import unittest

from _design_support import (
    CAMERA,
    FINE,
    PAGE,
    SITE,
    STYLE,
    DesignCase,
    answer,
    module,
)

marks, pages, rules, scope = module("look.marks"), module("look.pages"), module("review_rules"), module("review_scope")
GOOD = answer(80)


def weighed(mark: int, **odd: int) -> dict:
    return marks.weighed([answer(mark, **odd)])


class TestWhichPages(DesignCase):
    def touched(self, files: dict[str, str | None]) -> dict[str, list[str]]:
        head = self.commit(files)
        paths = scope.git(self.repo, "diff", "--name-only", self.base, head).split()
        return pages.touched(pages.Site(self.repo, self.base), pages.Site(self.repo, head), paths)

    def test_a_change_without_a_page_file_touches_no_page_and_needs_no_reader(self):
        for name in ("README.md", "tests/shop/look.css", "node_modules/x/index.html", "tool.py"):
            with self.subTest(name=name):
                self.assertEqual(self.touched({name: "x\n"}), {})
        self.assertEqual(self.ok("brief"), "no reader needed\n")
        self.assertEqual(self.report(), FINE)

    def named_unknown(self, *paths: str) -> None:
        found = self.report()
        self.assertIsNone(found["problem"])
        self.assertEqual([(one["path"], one["severity"], one["rule"]) for one in found["findings"]], [(path, "low", "design.unknown") for path in paths])

    def test_a_template_may_extend_one_of_its_own_name_above_it(self):
        self.base = self.commit({
            "templates/base.html": '<!doctype html><link href="/static/skin.css">\n', "templates/shop/base.html": '{% extends "base.html" %}\n', "templates/shop/index.html": '{% extends "shop/base.html" %}\n',
            "templates/blog/base.html": '{% extends "base.html" %}\n', "templates/blog/index.html": '{% extends "blog/base.html" %}\n', "static/skin.css": "a { top: 0; }\n",
        })
        self.assertEqual(self.touched({"static/skin.css": "a { top: 1em; }\n"}), {f"templates/{name}/index.html": ["static/skin.css"] for name in ("blog", "shop")})
        self.assertEqual(self.touched({"static/skin.css": "a { top: 0; }\n", "templates/shop/base.html": '{% extends "base.html" %}x\n'}), {"templates/shop/index.html": ["templates/shop/base.html"]})

    def test_a_template_may_take_in_a_part_from_the_root_although_one_of_that_name_lies_beside_it(self):
        self.base = self.commit({
            "templates/header.html": "<p>all</p>\n", "templates/shop/header.html": "<p>shop</p>\n",
            "templates/shop/index.html": '<!doctype html>{% include "header.html" %}\n', "templates/blog/index.html": "<!doctype html>\n",
        })
        for part in ("templates/header.html", "templates/shop/header.html"):
            with self.subTest(part=part):
                self.assertEqual(list(self.touched({part: "<p>new</p>\n"})), ["templates/shop/index.html"])

    def test_a_whole_page_above_a_part_of_its_name_stays_a_page(self):
        self.base = self.commit({"contact.php": "<!doctype html><p>all</p>\n", "en/contact.php": "<p>part</p>\n", "en/index.php": "<!doctype html><?php include 'contact.php'; ?>\n"})
        self.assertEqual(set(self.touched({"contact.php": "<!doctype html><p>new</p>\n"})), {"contact.php", "en/index.php"})

    def test_a_name_that_moves_the_terminal_or_ends_a_line_is_looked_at_and_printed_as_one_line(self):
        odd = {"site/\x1b[2Jodd.html": "site/ [2Jodd.html", "site/two\nlines.html": "site/two lines.html"}
        self.commit(dict.fromkeys(odd, "<h1>Odd</h1>\n"))
        self.assertEqual({line.partition(" (")[0] for line in self.ok("pages").split("\n") if line}, set(odd.values()))
        self.stopped("take", "--state", "after", "--", sys.executable, "-I", str(CAMERA), words=("one page per line", "site/ [2Jodd.html"))

    def test_two_pages_that_take_each_other_in_stay_pages(self):
        self.base = self.commit({"ring/a.php": "<!doctype html><?php include 'b.php'; ?><script src='ring.js'></script>\n", "ring/b.php": "<!doctype html><?php include 'a.php'; ?>\n", "ring/ring.js": "go();\n"})
        self.assertEqual(self.touched({"ring/ring.js": "stop();\n"}), {"ring/a.php": ["ring/ring.js"], "ring/b.php": ["ring/ring.js"]})

    def test_a_picture_or_a_font_a_page_loads_belongs_to_its_state(self):
        files = {"art/index.html": '<!doctype html><link rel="icon" href="icon.svg"><link rel="stylesheet" href="art.css"><img src="build/hero.png">\n', "art/art.css": "@font-face { src: url(fonts/one.woff2); }\n"}
        media = ("art/icon.svg", "art/build/hero.png", "art/fonts/one.woff2")
        states = [pages.Site(self.repo, self.commit({**files, **dict.fromkeys((*media, "art/other.png"), "x")})).state("art/index.html")]
        for name in (*media, "art/other.png"):
            states.append(pages.Site(self.repo, self.commit({name: "y"})).state("art/index.html"))
        self.assertEqual(len(set(states)), 4)
        self.assertEqual(states[-1], states[-2])

    def test_a_program_or_a_setting_is_no_page_until_it_brings_markup(self):
        programs = {"conf/config.php.j2": "<?php $CONFIG = ['html' => '<b>x</b>'];\n", "conf/job.rb.erb": "<% puts '<p>x</p>' %>go\n", "conf/site.conf.twig": "server {{ name }};\n", "tool/reset.php": "<?php\necho '<p>x</p>';\n"}
        self.assertEqual(self.touched(programs), {"": sorted(programs)})
        self.named_unknown(*sorted(programs))
        for name, text in {"conf/look.css.erb": "a { top: 0; }\n", "conf/site.conf.twig": "<td>{{ name }}</td>\n", "tool/reset.php": "<?php go(); ?>\n<h1>Done</h1>\n", "tool/show.php": "<?php require 'reset.php';\n"}.items():
            with self.subTest(name=name):
                self.assertIn(name, self.touched({name: text})[name])
                self.assertIn(f"not looked at {name}", self.report()["problem"])

    def test_a_program_a_page_takes_in_touches_that_page(self):
        self.base = self.commit({"php/index.php": "<!doctype html><?php require 'data.php'; ?><h1>x</h1>\n", "php/data.php": "<?php return 1;\n"})
        self.assertEqual(self.touched({"php/data.php": "<?php return 2;\n"}), {"php/index.php": ["php/data.php"]})

    def test_a_link_to_a_page_is_no_use_of_it_and_a_frame_is(self):
        menu = '<nav><a class="on" href="index.html">Start</a><a href=about.html>About</a><form action="pay.html"></form></nav>'
        pages = {f"m/{name}.html": f"<!doctype html>{menu}<h1>{name}</h1>\n" for name in ("index", "about", "pay")}
        self.base = self.commit({**pages, "m/all.html": '<!doctype html><iframe src="about.html"></iframe>\n'})
        self.assertEqual(self.touched({"m/index.html": pages["m/index.html"] + "<p>More</p>\n", "m/pay.html": pages["m/pay.html"] + "<p>More</p>\n"}), {"m/index.html": ["m/index.html"], "m/pay.html": ["m/pay.html"]})
        self.assertIn("m/about.html", self.touched({"m/about.html": pages["m/about.html"] + "<p>More</p>\n"})["m/all.html"])

    def test_a_picture_inside_a_page_is_cut_out_and_a_page_too_large_is_named(self):
        words = "AAA " * (scope.MAX_BYTES // 4 + 1)
        self.base = self.commit({"app/photo.html": f'<!doctype html><img src="data:image/png;base64,{words.replace(" ", "A")}"><link href="look.css">\n', "app/huge.html": f"<!doctype html><p>{words}</p>\n", "app/look.css": "a { top: 0; }\n"})
        self.assertEqual(self.touched({"app/look.css": "a { top: 1em; }\n"}), {"app/photo.html": ["app/look.css"]})
        self.assertEqual([(one["path"], one["severity"], one["rule"]) for one in self.report()["findings"]], [("app/huge.html", "low", "design.unread")])
        self.assertIn("app/huge.html is too large to read", self.ok("pages"))

    def test_a_long_run_of_letters_is_searched_in_one_go(self):
        started = time.process_time()
        self.assertEqual(module("look.reading").addressed(f"{'A' * 60_000} css/look.css?v=1"), ["css/look.css"])
        self.assertLess(time.process_time() - started, 2)

    def test_a_style_or_a_script_touches_each_page_that_uses_it_and_no_other(self):
        self.assertEqual(self.touched({STYLE: "h1 { color: navy; }\n"}), {PAGE: [STYLE]})
        self.assertEqual(self.touched({"site/act.js": "document.title = 'New';\n"}), {PAGE: ["site/act.js", STYLE]})

    def test_a_style_or_script_is_found_however_the_page_names_it(self):
        style, script = "app/css/look.css", "app/parts/pay.ts"
        for page, used in (
            ('<link rel=stylesheet href=../css/look.css>', style), ('<link rel="stylesheet" href="{{ base_url }}/css/look.css?v=1">', style), ('<link href="<?= $base ?>/css/look.css">', style),
            ('<style>@use "css/look";</style>', style), ("<script>import {pay} from '@/parts/pay'</script>", script), ("<script>new Worker(`../parts/pay`)</script>", script),
        ):
            with self.subTest(page=page):
                self.base = self.commit({"app/web/page.html": f"<!doctype html>{page}\n", style: "a { top: 0; }\n", script: "export const pay = 1;\n"})
                self.assertIn("app/web/page.html", self.touched({used: f"/* {page} */\n"}))

    def test_the_part_of_a_style_is_found_by_its_short_name(self):
        self.base = self.commit({"app/page.html": '<!doctype html><link href="css/all.scss">\n', "app/css/all.scss": '@use "parts/colors";\n@import "one", "two";\n', "app/css/parts/_colors.scss": "$a: 0;\n", "app/css/_two.scss": "$b: 0;\n"})
        for name in ("app/css/parts/_colors.scss", "app/css/_two.scss"):
            self.assertIn("app/page.html", self.touched({name: "$c: 1;\n"}))

    def test_a_page_that_takes_its_head_from_another_file_is_looked_at(self):
        self.base = self.commit({"php/index.php": "<?php include 'head.php'; ?><h1>x</h1>\n", "php/head.php": "<!doctype html><title>x</title>\n"})
        self.assertEqual(list(self.touched({"php/index.php": "<?php include 'head.php'; ?><h1>y</h1>\n"})), ["php/index.php"])
        self.assertIn("php/index.php", self.touched({"php/head.php": "<!doctype html><title>y</title>\n"}))

    def test_a_page_or_style_nobody_names_is_looked_at_by_itself(self):
        for name in ("views/shop/index.html.erb", "web/routes/+page.svelte", "web/app/page.tsx", "old/PAGE.HTML", "old/PAGE.HTML.J2", "lonely/lost.css"):
            with self.subTest(name=name):
                self.assertEqual(self.touched({name: "<p>x</p>\n"})[name], [name])
                self.assertIn(f"not looked at {name}: no picture", self.report()["problem"])

    def test_a_settings_file_of_a_style_is_looked_at_and_a_test_of_a_script_is_not(self):
        self.assertEqual(self.touched({"site/tailwind.config.js": "go();\n", "site/act.test.js": "go();\n"}), {PAGE: ["site/tailwind.config.js"], "site/about.html": ["site/tailwind.config.js"]})
        self.assertIn("app/Pages/Vendor/Index.vue", self.touched({"app/Pages/Vendor/Index.vue": "<p>x</p>\n"}))

    def test_a_page_a_program_names_stays_a_page(self):
        self.base = self.commit({"srv/app.js": "res.render('shop/pay.html');\n", "views/shop/pay.html": "<!doctype html><script src='/js/pay.js'></script>\n", "public/js/pay.js": "go();\n"})
        self.assertEqual(self.touched({"public/js/pay.js": "stop();\n"}), {"views/shop/pay.html": ["public/js/pay.js"]})

    def test_what_named_a_deleted_file_is_looked_at(self):
        self.base = self.commit({
            "t/base.html": "<!doctype html>{% block main %}{% endblock %}\n", "t/index.html": "{% extends 'base.html' %}\n", "php/index.php": "<?php include 'head.php'; ?>\n", "php/head.php": "<!doctype html>\n",
            "app/page.tsx": 'import "./card.css";\nimport {Card} from "./card";\n', "app/card.tsx": "x\n", "app/card.css": "a { top: 0; }\n", "lonely/lost.css": "b { top: 0; }\n",
        })
        for name, page in (("t/base.html", "t/index.html"), ("php/head.php", "php/index.php"), ("app/card.tsx", "app/page.tsx"), ("app/card.css", "app/page.tsx")):
            with self.subTest(name=name):
                scope.git(self.repo, "checkout", "-q", self.base)
                self.assertEqual(self.touched({name: None}), {page: [name]})
                self.assertIn(f"not looked at {page}", self.report()["problem"])
        scope.git(self.repo, "checkout", "-q", self.base)
        self.assertEqual(self.touched({"lonely/lost.css": None}), {"": ["lonely/lost.css"]})
        self.assertIn("lonely/lost.css: no page is known to show this file", self.ok("pages"))

    def test_every_kind_of_script_the_review_takes_for_one_is_found(self):
        for kind in ("js", "mjs", "cjs", "ts", "mts", "cts", "jsx", "tsx"):
            with self.subTest(kind=kind):
                script = f"web/assets/view.{kind}"
                self.assertEqual(rules.pages([script]), [script])
                self.base = self.commit({"web/index.html": f'<!doctype html><script src="/assets/view.{kind}"></script>\n', script: "go();\n"})
                self.assertEqual(self.touched({script: "stop();\n"}), {"web/index.html": [script]})

    def test_a_file_is_found_by_its_whole_name_however_its_address_writes_it(self):
        page, style = "web/index.html", "assets/theme dark.css"
        for spelled in ('href="%PUBLIC_URL%/assets/theme%20dark.css"', 'href="%PUBLIC_URL%/assets/theme dark.css"', 'href="../assets/theme dark.css"', 'href="../assets/theme%20dark.css?v=1"', "href=../assets/theme%20dark.css#top", 'href="{{ base }}/assets/theme dark.css?v={{ v }}"', 'href="../assets/theme&#32;dark.css"', 'href="<?= $base ?>/assets/theme dark.css"'):
            with self.subTest(spelled=spelled):
                base = self.commit({page: f"<!doctype html><link rel=stylesheet {spelled}>\n", style: "a { top: 0; }\n"})
                before, after = (pages.Site(self.repo, tree) for tree in (base, self.commit({style: "a { top: 1em; }\n"})))
                self.assertEqual(pages.touched(before, after, [style]), {page: [style]})
                self.assertNotEqual(before.state(page), after.state(page))

    def test_a_file_is_found_behind_a_name_between_percent_signs(self):
        for name in ("%PUBLIC_URL%", "%sveltekit.assets%", "%base%"):
            with self.subTest(name=name):
                self.base = self.commit({"web/index.html": f'<!doctype html><link rel="stylesheet" href="{name}/css/app.css">\n', "public/css/app.css": "a { top: 0; }\n"})
                self.assertEqual(self.touched({"public/css/app.css": "a { top: 1em; }\n"}), {"web/index.html": ["public/css/app.css"]})

    def test_a_number_too_long_for_any_sign_is_text_like_any_other(self):
        self.base = self.commit({"web/index.html": f'<!doctype html><link rel="stylesheet" href="app.css"><p>&#{"1" * 5000};</p>\n', "web/app.css": "a { top: 0; }\n"})
        self.assertEqual(self.touched({"web/app.css": "a { top: 1em; }\n"}), {"web/index.html": ["web/app.css"]})

    def test_a_part_is_found_by_a_name_with_a_blank_or_behind_it_a_query(self):
        for name, text, part in (("php/index.php", "<!doctype html><?php include 'my head.php'; ?>\n", "php/my head.php"), ("app/page.html", "<!doctype html><script>import View from './my view'</script>\n", "app/my view.ts"),
                                 ("app/work.html", "<!doctype html><script>import Work from './work?worker'</script>\n", "app/work.ts"), ("app/all.html", "<!doctype html><style>@use 'my parts';</style>\n", "app/_my parts.scss")):
            with self.subTest(part=part):
                base = self.commit({name: text, part: "a { top: 0; }\n"})
                before, after = (pages.Site(self.repo, tree) for tree in (base, self.commit({part: "a { top: 1em; }\n"})))
                self.assertIn(name, pages.touched(before, after, [part]))

    def test_a_script_no_page_runs_is_named_and_asks_for_nothing(self):
        self.commit({"tools/build.mjs": "go();\n"})
        self.named_unknown("tools/build.mjs")
        self.assertIn("tools/build.mjs: no page is known to show this file", self.ok("pages"))

    def test_a_changed_page_is_touched_alone(self):
        self.assertEqual(self.touched({"site/about.html": SITE["site/about.html"] + "<p>More</p>\n"})["site/about.html"], ["site/about.html"])

    def test_a_page_is_reached_through_a_layout_an_import_and_a_root_path(self):
        self.base = self.commit({
            "app/templates/base.html.j2": '<!doctype html><link href="/static/all.css" rel="stylesheet">{% block main %}{% endblock %}<script type="module" src="/static/main.js"></script>\n',
            "app/templates/shop.html.j2": '{% extends "base.html.j2" %}{% block main %}Shop{% endblock %}\n',
            "app/static/all.css": '@import url("parts/table.css");\n',
            "app/static/parts/table.css": "td { border: 0; }\n",
            "app/static/main.js": 'import {go} from "./parts/go";\n',
            "app/static/parts/go.ts": "export const go = 1;\n",
        })
        page = "app/templates/shop.html.j2"
        self.assertEqual(self.touched({"app/static/parts/table.css": "td { border: none; }\n"}), {page: ["app/static/parts/table.css"]})
        self.assertEqual(self.touched({"app/static/parts/go.ts": "export const go = 2;\n"})[page], ["app/static/parts/go.ts", "app/static/parts/table.css"])

    def test_a_style_no_page_names_touches_the_pages_beside_the_file_that_reaches_it(self):
        self.base = self.commit({"hub/page.html": "<!doctype html>{{ style }}\n", "hub/all.css": '@import "parts/one.css";\n', "hub/parts/one.css": "a { top: 0; }\n"})
        self.assertEqual(self.touched({"hub/parts/one.css": "a { top: 1em; }\n"}), {"hub/page.html": ["hub/parts/one.css"]})

    def test_a_deleted_style_touches_the_page_that_used_it(self):
        self.assertEqual(self.touched({STYLE: None}), {PAGE: [STYLE]})


class TestPictures(DesignCase):
    def setUp(self):
        super().setUp()
        self.head = self.commit({STYLE: "h1 { color: navy; }\n"})

    def test_without_pictures_the_check_names_page_and_picture_and_finds_nothing(self):
        report = self.report()
        self.assertEqual(report["findings"], [])
        self.assertIn(f"not looked at {PAGE}: no picture wide-light.png, wide-dark.png, narrow-light.png, narrow-dark.png in", report["problem"])

    def test_both_states_are_taken_from_their_own_files_and_leave_the_tree_as_it_was(self):
        self.take("before", "after")
        folder = self.repo / "build" / "design"
        for state, colour in (("before", b"teal"), ("after", b"navy")):
            self.assertIn(colour, (folder / state / PAGE / "narrow-dark.png").read_bytes())
        self.assertEqual(scope.git(self.repo, "status", "--porcelain"), "")
        self.assertEqual(len(scope.git(self.repo, "worktree", "list").splitlines()), 1)

    def test_a_picture_left_out_is_named_and_the_old_ones_are_gone(self):
        self.take("before", "after")
        self.stopped("take", "--state", "after", "--", sys.executable, "-I", str(CAMERA), "wide-dark", words=("wide-dark.png",))
        self.assertIn("wide-dark.png", self.report()["problem"])

    def test_a_camera_that_fails_and_a_tree_with_other_files_are_refused(self):
        self.stopped("take", "--state", "after", "--", "false", words=("false ended with 1",))
        (self.repo / STYLE).write_text("h1 { color: red; }\n", encoding="utf-8")
        self.stopped("take", "--state", "after", "--", sys.executable, "-I", str(CAMERA), words=("other files than the change",))

    def test_a_style_nobody_added_to_the_change_is_refused(self):
        (self.repo / "site" / "new.css").write_text("h1 { top: 0; }\n", encoding="utf-8")
        (self.repo / "scratch.txt").write_text("x\n", encoding="utf-8")
        self.stopped("take", "--state", "after", "--", sys.executable, "-I", str(CAMERA), words=("such as site/new.css",))

    def test_a_picture_of_an_earlier_state_and_a_file_that_is_no_picture_are_refused(self):
        self.take("before", "after")
        self.commit({STYLE: "h1 { color: black; }\n"})
        self.assertIn(f"are not the ones taken of this state of {PAGE}", self.report()["problem"])
        self.take("after")
        (self.repo / "build" / "design" / "after" / PAGE / "wide-dark.png").write_text("x", encoding="utf-8")
        self.assertIn("is no PNG picture", self.report()["problem"])

    def test_pictures_nobody_took_are_refused_and_so_are_exchanged_ones(self):
        folder = self.repo / "build" / "design" / "after" / PAGE
        folder.mkdir(parents=True)
        for view in module("look.pictures").VIEWS:
            (folder / f"{view}.png").write_bytes(b"\x89PNG\r\n\x1a\nnicer")
        refused = f"are not the ones taken of this state of {PAGE}"
        self.assertIn(refused, self.report()["problem"])
        self.take("before", "after")
        self.assertNotIn(refused, self.report()["problem"])
        (folder / "wide-light.png").write_bytes(b"\x89PNG\r\n\x1a\nnicer")
        self.assertIn(refused, self.report()["problem"])

    def test_a_link_to_another_place_gets_no_picture(self):
        outside = self.root / "outside"
        outside.mkdir()
        (self.repo / "build").symlink_to(outside)
        self.stopped("take", "--state", "before", "--", sys.executable, "-I", str(CAMERA), words=("leads", "to another place"))
        self.assertEqual(list(outside.iterdir()), [])
        (self.repo / "build").unlink()
        kept, folder = self.root / "kept", self.repo / "build" / "design" / "before"
        kept.write_text("mine", encoding="utf-8")
        folder.mkdir(parents=True)
        (folder / ".gitignore").symlink_to(kept)
        self.take("before", "after")
        self.assertEqual(kept.read_text(encoding="utf-8"), "mine")
        (self.repo / "build" / "design" / "sets").symlink_to(outside)
        self.stopped("brief", words=("leads", "to another place"))
        self.assertEqual(list(outside.iterdir()), [])

    def test_a_link_to_another_page_never_lends_its_pictures(self):
        after = self.repo / "build" / "design" / "after" / "site"
        after.mkdir(parents=True)
        (after / "index.html").symlink_to("about.html")
        self.stopped("take", "--state", "after", "--", sys.executable, "-I", str(CAMERA), words=("leads", "index.html to another place"))

    def test_a_staged_change_is_looked_at_before_it_is_committed(self):
        (self.repo / STYLE).write_text("h1 { color: green; }\n", encoding="utf-8")
        scope.git(self.repo, "add", STYLE)
        for state in ("before", "after"):
            self.ok("take", "--base", self.head, "--state", state, "--", sys.executable, "-I", str(CAMERA))
        self.assertIn(b"green", (self.repo / "build" / "design" / "after" / PAGE / "wide-light.png").read_bytes())
        self.assertIn(b"navy", (self.repo / "build" / "design" / "before" / PAGE / "wide-light.png").read_bytes())
        self.assertIn("need a reader", json.loads(self.ok("check", "--base", self.head))["problem"])


class TestReader(DesignCase):
    def setUp(self):
        super().setUp()
        self.commit({STYLE: "h1 { color: navy; }\n"})
        self.take("before", "after")

    def refused(self, given: object, *words: str) -> None:
        path = self.root / "marks.json"
        path.write_text(json.dumps(given), encoding="utf-8")
        self.stopped("record", "--marks", str(path), words=words)

    def test_the_brief_shows_every_picture_and_neither_code_nor_page_nor_which_is_new(self):
        brief = self.ok("brief")
        self.assertEqual(sum(line.endswith(".png") for line in brief.splitlines()), 8)
        for told in ("teal", "navy", STYLE, PAGE, self.base, "/before/", "/after/"):
            self.assertNotIn(told, brief)

    def test_an_answer_without_a_place_or_out_of_bounds_is_refused_and_not_kept(self):
        digest = next(iter(self.sets()))
        for odd, word in (({"order": {"sentence": "All fine."}}, "must name its place on"), ({"colour": {"place": " "}}, "must name its place on"), ({"use": 101}, "from 0 to 100"), ({"use": True}, "from 0 to 100"),
                          ({"fit": {"view": "print"}}, "as its view one of"), ({"fit": {"more": 1}}, "fit needs exactly")):
            with self.subTest(odd=odd):
                self.refused({digest: answer(80, **odd)}, word)
        self.refused({digest: {"order": GOOD["order"]}}, "exactly the marks")
        self.refused({"../other": GOOD}, "by its sum")
        self.assertEqual(len(self.sets()), 2)

    def test_the_same_pictures_keep_their_mark_and_need_no_second_reader(self):
        self.judge(GOOD, GOOD)
        self.assertEqual(self.ok("brief"), "no reader needed\n")
        self.assertEqual(self.report(), FINE)
        digest = self.total("after")
        self.refused({digest: answer(100)}, "judged once")
        kept = self.root / "council" / "design" / f"{marks.kept_as(digest)}.json"
        self.assertEqual(stat.S_IMODE(os.stat(kept).st_mode), 0o600)

    def test_a_page_that_looks_as_before_is_read_once_for_both(self):
        self.commit({STYLE: SITE[STYLE], "site/act.js": "document.title = 'New';\n"})
        self.take("before", "after")
        (digest,) = self.sets()
        self.assertIn("need a reader", self.report()["problem"])
        self.record({digest: GOOD})
        self.assertEqual(self.report(), FINE)

    def test_near_the_limit_a_second_reader_looks_and_the_lower_mark_counts(self):
        self.judge(GOOD, answer(72))
        (digest,) = self.sets()
        self.assertEqual(digest, self.total("after"))
        self.assertIn("need a reader", self.report()["problem"])
        self.refused({digest: answer(72)}, "let another one look")
        self.record({digest: answer(90, use=40)})
        self.assertEqual(self.ok("brief"), "no reader needed\n")
        found = self.report()
        self.assertIsNone(found["problem"])
        self.assertIn(f"design.use@{PAGE}", [one["rule"] for one in found["findings"]])
        self.assertIn("total 64", found["findings"][0]["message"])

    def test_an_old_fault_passes_and_its_text_is_ready_for_an_issue(self):
        self.judge(answer(60, colour=45), answer(58, colour=45))
        found = self.report()
        self.assertEqual({one["severity"] for one in found["findings"]}, {"low"})
        text = self.ok("issue")
        self.assertIn(f"## {PAGE}", text)
        self.assertIn("colour 45 of 100, wide-light: In the left column", text)


class TestSeveralPages(DesignCase):
    def test_two_pages_of_one_style_never_share_a_finding(self):
        page = '<!doctype html><link rel="stylesheet" href="both.css">'
        self.base = self.commit({"new/a.html": f"{page}<h1>A</h1>\n", "new/b.html": f"{page}<h1>B</h1>\n", "new/both.css": "h1 { top: 0; }\n"})
        self.commit({"new/both.css": "h1 { top: 1em; }\n"})
        self.take("before", "after")
        self.record(dict.fromkeys(self.sets(), answer(60)))
        self.assertEqual([(one["path"], one["rule"]) for one in self.report()["findings"]], [("new/both.css", "design.total@new/a.html"), ("new/both.css", "design.total@new/b.html")])


class TestMovedPage(DesignCase):
    NEW = "site/start.html"

    def sums(self) -> list[str]:
        """Returns:
            The sum of the pictures of the page at its old and at its new place.
        """
        self.take("before", "after")
        folder = self.repo / "build" / "design"
        return [module("look.pictures").total(folder / place) for place in (f"before/{PAGE}", f"after/{self.NEW}")]

    def test_a_page_that_only_moved_keeps_its_old_faults(self):
        self.commit({PAGE: None, self.NEW: SITE[PAGE]})
        before, after = self.sums()
        self.assertEqual(before, after)
        self.record({after: answer(60)})
        self.assertEqual([(one["severity"], one["rule"]) for one in self.report()["findings"]], [("low", f"design.total@{self.NEW}")])

    def test_a_page_that_moved_and_got_worse_is_stopped(self):
        self.commit({PAGE: None, self.NEW: SITE[PAGE], STYLE: "h1 { color: navy; }\n"})
        before, after = self.sums()
        self.record({before: answer(95), after: answer(76)})
        self.assertEqual([(one["severity"], one["rule"]) for one in self.report()["findings"]], [("high", f"design.loss@{self.NEW}")])


class TestLimits(unittest.TestCase):
    def rules(self, after: dict, before: dict | None) -> list[tuple[str, bool]]:
        return [(fault.rule, fault.old) for fault in marks.faults(after, before)]

    def test_each_limit_stops_just_beyond_it_and_not_on_it(self):
        for after, before, expected in (
            (weighed(70), None, []),
            (weighed(69), None, [("design.total", False)]),
            (weighed(90, colour=50), None, []),
            (weighed(90, colour=49), None, [("design.colour", False)]),
            (weighed(75), weighed(80), []),
            (weighed(74), weighed(80), [("design.loss", False)]),
        ):
            with self.subTest(after=after["total"], before=before and before["total"]):
                self.assertEqual(self.rules(after, before), expected)

    def test_a_total_just_below_the_limit_never_reads_as_the_limit(self):
        (fault,) = marks.faults(weighed(70, fit=68), None)
        self.assertIn("total 69.7, at least 70", fault.message)
        (fault,) = marks.faults(weighed(70, order=69, colour=69, fit=72), None)
        self.assertIn("total 69.95, at least 70", fault.message)

    def test_an_old_fault_stops_only_when_it_got_worse_by_more_than_the_loss(self):
        self.assertEqual(self.rules(weighed(60), weighed(65)), [("design.total", True)])
        self.assertEqual(self.rules(weighed(59), weighed(65)), [("design.total", False), ("design.loss", False)])
        self.assertEqual(self.rules(weighed(69), weighed(72)), [("design.total", False)])
        self.assertEqual(self.rules(weighed(90, fit=40), weighed(90, fit=46)), [("design.fit", False)])

    def test_the_weights_count_in_the_total(self):
        self.assertEqual(weighed(80, order=40)["total"], 70)
        self.assertEqual(weighed(80, colour=40)["total"], 76)

    def test_every_limit_that_changed_is_found(self):
        now = marks.limits()
        for odd in ({"total": 60}, {"total": 80}, {"mark": float("inf")}, {"near": 0}, {"loss": float("nan")}, {"weights": {**now["weights"], "fit": 1}}, {"new": 1}, {}):
            with self.subTest(odd=odd):
                self.assertEqual(marks.moved(now, {**now, **odd}), list(odd))


class TestLimitsInAChange(DesignCase):
    LIMITS = "skills/kvb-check-design/limits.json"

    def test_a_change_that_touches_or_deletes_the_limits_is_stopped(self):
        now = marks.limits()
        self.base = self.commit({self.LIMITS: json.dumps(now)})
        self.commit({self.LIMITS: json.dumps({**now, "total": 10, "loss": 90})})
        found = self.report()["findings"]
        self.assertEqual([(one["path"], one["severity"], one["rule"]) for one in found], [(self.LIMITS, "high", "design.limits@total"), (self.LIMITS, "high", "design.limits@loss")])
        self.commit({self.LIMITS: json.dumps(now)})
        self.assertEqual(self.report()["findings"], [])
        self.commit({self.LIMITS: None})
        self.assertEqual([one["rule"] for one in self.report()["findings"]], ["design.limits@file"])


if __name__ == "__main__":
    unittest.main()
