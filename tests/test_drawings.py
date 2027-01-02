from __future__ import annotations

import time
import unittest

from hub_support import REPO_ROOT
from kvb_orchestrator import drawings

SPACES = 'xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink"'


def drawn(inner: str, before: str = "") -> dict:
    return drawings.judged(f"{before}<svg {SPACES}>{inner}</svg>".encode())


def doubled(levels: int, define: str, name: str) -> str:
    """Args:
        levels: how many parts name ten times the one before.
        define: a part with {at} for its number and {inner} for what it holds.
        name: an element that draws the part {at}.
    """
    parts = [define.format(at=at, inner=name.format(at=at - 1) * 10 if at else "<rect/>") for at in range(levels)]
    return "".join(parts) + name.format(at=levels - 1)


class TestShown(unittest.TestCase):
    def test_drawings_as_the_usual_programs_write_them_show(self):
        paths = '<path d="M0 0h9" fill="#fff"/>' * 300
        cases = {
            "illustrator": f'<defs><rect id="S_1_" width="9"/></defs><clipPath id="S_2_"><use xlink:href="#S_1_" style="overflow:visible;"/></clipPath><g style="clip-path:url(#S_2_);">{paths}</g>',
            "figma": f'<g clip-path="url(#clip0)">{paths}</g><defs><clipPath id="clip0"><rect/></clipPath></defs>',
            "gradients": f'<linearGradient id="a"><stop/></linearGradient><linearGradient id="b" xlink:href="#a"/><g fill="url(#b)">{paths}</g>',
            "mermaid": '<style>.edge{stroke:#333}</style><marker id="end"><path/></marker>' + '<path marker-end="url(#end)"/>' * 40,
            "icons": '<symbol id="i"><path/><path/></symbol>' + '<use href="#i"/>' * 50,
            "script": "<script>window.ran = 1</script><rect/>",
            "shadow": '<filter id="f"><feOffset/><feGaussianBlur/></filter>' + '<rect filter="url(#f)"/>' * 180,
            "arrows": '<marker id="end"><path/></marker><path style="fill:none;marker-end:url(#end);stroke-dasharray:none"/>',
            "dashes": f'<path stroke-dasharray="4 2"/>{paths}',
            "chart": f'<text style="font-size:9px" transform="rotate(-90)">{"value " * 900}</text>',
            "old rule": '<g id="a b"/><use href="https://example.org/#a"/><a href="#a%20b"/>',
        }
        for name, inner in cases.items():
            with self.subTest(name=name):
                self.assertEqual(drawn(inner), {"type": "image/svg+xml", "moving": False})
        self.assertEqual(set(drawn("<rect/>", '<?xml version="1.0"?><!DOCTYPE svg PUBLIC "-//W3C//DTD SVG 1.1//EN" "http://www.w3.org/Graphics/SVG/1.1/DTD/svg11.dtd">')), {"type", "moving"})

    def test_the_drawing_of_this_repository_shows(self):
        self.assertEqual(drawings.judged((REPO_ROOT / "orchestrator/vendor/bootstrap-icons/bootstrap-icons.svg").read_bytes()), {"type": "image/svg+xml", "moving": False})

    def test_one_that_moves_by_itself_is_named_as_moving(self):
        for inner in ('<rect><animate attributeName="x" to="9"/></rect>', '<rect><set attributeName="x" to="9"/></rect>', "<style>@keyframes a{to{x:9px}}</style>", '<rect style="animation:a 1s"/>'):
            with self.subTest(inner=inner):
                self.assertTrue(drawn(inner)["moving"])


class TestWithheld(unittest.TestCase):
    def reason(self, inner: str, word: str, before: str = "") -> None:
        found = drawn(inner, before)
        self.assertEqual(set(found), {"reason"}, inner[:120])
        self.assertIn(word, found["reason"])

    def test_a_few_lines_that_draw_millions_of_parts_show_their_text_alone(self):
        cases = {
            "use": doubled(6, '<g id="a{at}">{inner}</g>', '<use href="#a{at}"/>'),
            "old use": doubled(6, '<g id="a{at}">{inner}</g>', '<x:use xmlns:x="http://www.w3.org/2000/svg" xlink:href="#a{at}"/>'),
            "mask": doubled(6, '<mask id="a{at}">{inner}</mask>', "<rect style=\"mask: url('#a{at}')\"/>"),
            "clip": doubled(6, '<clipPath id="a{at}">{inner}</clipPath>', '<rect clip-path="url( #a{at} )"/>'),
            "marker": doubled(6, '<marker id="a{at}">{inner}</marker>', '<path marker-end="url(#a{at})"/>'),
        }
        for name, inner in cases.items():
            with self.subTest(name=name):
                self.assertLess(len(inner), 4000)
                self.reason(inner, "parts")

    def test_a_part_that_would_be_drawn_more_often_than_it_is_named_shows_the_text_alone(self):
        part = '<marker id="m"><path/></marker>'
        for inner in ('<g mask="url(#m)"><rect mask="inherit"/></g>', '<path marker-mid="url(#m)"/>', '<path style="marker:url(#m)"/>', '<g marker-end="url(#m)"><path/></g>', '<rect style="all:inherit"/>', "<style>*{mask:inherit}</style>",
                      '<use href="#none"><set attributeName="href" to="#m"/></use>', '<path><animate attributeName=" stroke-dasharray" to="1"/></path>'):
            with self.subTest(inner=inner):
                self.reason(part + inner, "style")
        self.reason('<pattern id="p"><rect/></pattern>', "pattern")

    def test_every_attribute_that_names_a_part_draws_it_once_more(self):
        part, names = f'<mask id="p">{"<rect/>" * 100}</mask>', ("mask", "clip-path", "marker-start", "marker-end")
        self.assertNotIn("reason", drawn(part + '<path mask="url(#p)"/>' * 50))
        self.reason(part + f"<path {' '.join(f'{name}="url(#p)"' for name in names)}/>" * 50, "parts")

    def test_a_name_the_browser_would_read_in_another_way_shows_the_text_alone(self):
        for name in ("#a&#10;b0", "#'ab0", "#ab0 x", "#\u00e4b0", "x.svg#ab0", "#", "##ab0", "#a),url(#ab0"):
            for inner in (f'<use href="{name}"/>', f'<rect mask="url({name})"/>'):
                with self.subTest(inner=inner):
                    self.reason(f'<g id="ab0"/><mask id="a"/>{inner}', "style")
        self.assertNotIn("reason", drawn("<g id=\"ab0\"/><use href=\"&#10; #ab0 \"/><rect mask=\"url( '#ab0' )\"/>"))

    def test_a_drawing_that_names_the_words_of_a_web_page_shows_its_text_alone(self):
        for public in ("-//W3C//DTD XHTML 1.0 Strict//EN", "-//W3C//DTD MathML 2.0//EN", "-//W3C//DTD XHTML 1.1 plus MathML 2.0 plus SVG 1.1//EN"):
            with self.subTest(public=public):
                found = drawn('<g id="ab0"/><use href="&num;ab0"/>', f'<!DOCTYPE svg PUBLIC "{public}" "x">')
                self.assertEqual(set(found), {"reason"})
        for inner in ('<use href="&num;ab0"/>', "<text>&nbsp;</text>"):
            self.reason(inner, "names of its own", '<!DOCTYPE svg PUBLIC "-//W3C//DTD SVG 1.1//EN" "x">')
        self.assertNotIn("reason", drawn("<text>R&amp;D &#160; A&#x26;B</text>", '<!DOCTYPE svg SYSTEM "x">'))
        self.reason('<use href="&num;ab0"/>', "well-formed")

    def test_long_values_letters_and_dashes_count_each_time_they_are_drawn(self):
        cases = [("characters", f'<path id="a" d="{"M0 0" * 25_000}"/>' + '<use href="#a"/>' * 40), ("letters", f'<text id="a">{"ab" * 2000}</text>' + '<use href="#a"/>' * 50), ("dashed", '<path id="a" stroke-dasharray="1"/>' + '<use href="#a"/>' * 100),
                 ("dashed", '<g id="a">' + "<path/>" * 60 + '</g><use href="#a" stroke-dasharray="1"/><use href="#a" style="stroke-dasharray:1"/>'), ("dashed", "<style>path{stroke-dasharray:1}</style>" + "<path/>" * 100),
                 ("dashed", '<g stroke-dasharray="1">' + "<path/>" * 100 + "</g>"), ("colours", f'<linearGradient id="a">{"<stop/>" * 33}</linearGradient>'), ("too long to read", f"<style>{'a ' * 5000}</style>{'<g/>' * 3000}")]
        for word, inner in cases:
            with self.subTest(inner=inner[:60]):
                self.reason(inner, word)

    def test_a_filter_a_browser_takes_long_for_shows_the_text_alone(self):
        for name in ("feMorphology", "feConvolveMatrix", "feTurbulence", "feImage"):
            with self.subTest(name=name):
                self.reason(f'<filter id="f"><{name}/></filter>', "filter")
        for inner in ('<g style="--f:blur(9px)"/>', '<rect filter="blur(9px)"/>', '<rect><set attributeName="filter" to="blur(9px)"/></rect>', "<style>rect{color:red;--f:blur(9px)}</style>", '<rect style="fill:image(9)"/>'):
            with self.subTest(inner=inner):
                self.reason(inner, "style")

    def test_a_style_in_many_pieces_is_read_in_moments(self):
        started = time.process_time()
        self.assertNotIn("reason", drawn(f"<style>{chr(10) * 1_000_000}</style>"))
        self.assertLess(time.process_time() - started, 5)

    def test_a_long_word_or_a_name_many_parts_share_is_read_in_moments(self):
        word = "a" * 80_000
        cases = {"sheet": f"<style>{word}</style>", "attribute": f'<g style="fill:{word}"/>', "shared": '<g id="a"/>' * 4000 + '<g id="b"><use href="#a"/></g>' * 4000}
        for name, inner in cases.items():
            with self.subTest(name=name):
                started = time.process_time()
                self.assertNotIn("reason", drawn(inner))
                self.assertLess(time.process_time() - started, 5)

    def test_the_largest_of_the_parts_that_share_a_name_counts_for_each_copy(self):
        several = '<g id="a"/><g id="a">' + "<rect/>" * 150 + '</g><g id="a"/>'
        self.assertNotIn("reason", drawn(several + '<use href="#a"/>' * 100))
        self.reason(several + '<use href="#a"/>' * 150, "parts")

    def test_parts_that_name_each_other_in_a_ring_or_lie_too_deep_show_their_text_alone(self):
        self.reason('<g id="a"><use href="#b"/></g><g id="b"><use href="#a"/></g>', "deep")
        self.reason("<g>" * drawings.DEPTH + "</g>" * drawings.DEPTH, "deep")
        self.assertNotIn("reason", drawn(doubled(4, '<g id="a{at}">{inner}</g>', '<use href="#a{at}"/>')))
        links = [f'<g id="a{at}"><use href="#a{at - 1}"/></g>' for at in range(5)] + ['<use href="#a4"/>']
        for order in (links, links[::-1]):
            self.reason("".join(order), "deep")
        nested = [f'<g id="a{at}">{'<g id="b">' * 90}<use href="#a{at - 1}"/>{"</g>" * 91}' for at in range(3, 0, -1)]
        self.assertNotIn("reason", drawn("".join(nested)))

    def test_more_parts_or_filters_than_a_browser_takes_show_their_text_alone(self):
        self.reason("<g/>" * drawings.PARTS, "parts")
        self.reason("<g/>" * drawings.PARTS + "<", "parts")
        self.reason(f'<g id="a"><g id="b">{"<rect/>" * 100}</g></g>' + '<use href="#a"/>' * 200, "parts")
        self.reason(f'<filter id="f">{"<feGaussianBlur/>" * 401}</filter>', "filters")
        self.reason('<filter id="f"><feGaussianBlur/></filter>' + '<rect filter="url(#f)"/>' * 400, "filters")

    def test_a_name_no_check_can_follow_shows_the_text_alone(self):
        for inner in ('<g id="a"/><use href="#%61"/>', "<style>*{mask:url(#a)}</style>", "<style>*{mask:u<!-- -->rl(#a)}</style>", '<g style="mask:\\75rl(#a)"/>', "<style>*{mask:\\75rl(#a)}</style>"):
            with self.subTest(inner=inner):
                self.reason(inner, "style")

    def test_another_file_or_page_inside_shows_the_text_alone(self):
        for inner, word in (('<image href="data:image/png;base64,AA"/>', "embeds"), ('<image href="da&#10;ta:image/png;base64,AA"/>', "embeds"), ("<style>@font-face{src:local(a)}</style><foreignObject/>", "foreignObject"),
                            ("<style>*{background:image-set('DATA:image/png,a')}</style>", "style")):
            with self.subTest(inner=inner):
                self.reason(inner, word)
        self.reason("<rect/>", "embeds", '<?xml-stylesheet href="other.css"?>')
        self.reason("<rect/>", "names of its own", '<!DOCTYPE svg [<!ENTITY a "b">]>')

    def test_text_that_is_no_drawing_shows_as_text(self):
        for data in (b"", b"<svg>", b"plain", b"\xff\xfe<\x00", b'<?xml version="1.0" encoding="shift_jis"?><svg/>', b'<?xml version="1.0" encoding="koi8-r"?><svg/>', "<svg/>".encode("utf-16")):
            with self.subTest(data=data):
                self.assertIn("well-formed", drawings.judged(data)["reason"])


if __name__ == "__main__":
    unittest.main()
