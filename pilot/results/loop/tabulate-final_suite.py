"""Test suite for tabulate/__init__.py."""

from collections import namedtuple
import dataclasses
import datetime
import io
from decimal import Decimal
import warnings

import pytest

import tabulate as tm
from tabulate import (
    SEPARATING_LINE,
    simple_separated_format,
    tabulate,
    tabulate_formats,
)


def L(*lines):
    return "\n".join(lines)


DATA = [["spam", 41.9999], ["eggs", "451.0"]]
HDR = ["strings", "numbers"]


# ---------------------------------------------------------------------------
# Module level
# ---------------------------------------------------------------------------


def test_module_exports():
    assert set(tm.__all__) == {"tabulate", "tabulate_formats", "simple_separated_format"}
    assert isinstance(tm.__version__, str)
    assert tabulate_formats == sorted(tabulate_formats)
    for name in ("simple", "plain", "grid", "pipe", "github", "latex", "html", "asciidoc"):
        assert name in tabulate_formats


def test_github_is_alias_of_pipe():
    assert tabulate(DATA, HDR, tablefmt="github") == tabulate(DATA, HDR, tablefmt="pipe")
    assert tm._table_formats["github"] is tm._table_formats["pipe"]


def test_is_file():
    assert tm._is_file(io.StringIO())
    assert not tm._is_file("x")


# ---------------------------------------------------------------------------
# Basic formatting, doc examples
# ---------------------------------------------------------------------------


def test_basic_simple_mixed_types():
    out = tabulate([[1, 2.34], [-56, "8.999"], ["2", "10001"]])
    assert out == L(
        "---  ---------",
        "  1      2.34",
        "-56      8.999",
        "  2  10001",
        "---  ---------",
    )


def test_firstrow_headers_with_padding():
    out = tabulate([["sex", "age"], ["Alice", "F", 24], ["Bob", "M", 19]], headers="firstrow")
    assert out == L(
        "       sex      age",
        "-----  -----  -----",
        "Alice  F         24",
        "Bob    M         19",
    )


def test_showindex_always():
    out = tabulate([["F", 24], ["M", 19]], showindex="always")
    assert out == L("-  -  --", "0  F  24", "1  M  19", "-  -  --")


def test_missingval():
    out = tabulate(
        [["spam", 1, None], ["eggs", 42, 3.14], ["other", None, 2.7]],
        missingval="?",
    )
    assert out == L(
        "-----  --  ----",
        "spam    1  ?",
        "eggs   42  3.14",
        "other   ?  2.7",
        "-----  --  ----",
    )


def test_missingval_per_column():
    assert tabulate([[None, None]], missingval=["x", "y"]) == L("-  -", "x  y", "-  -")


def test_none_in_int_column():
    assert tabulate([[1], [None], [3]]) == "-\n1\n\n3\n-"


def test_tabulate_none_and_empty():
    assert tabulate(None) == ""
    assert tabulate([]) == ""
    assert tabulate([], headers="keys") == ""
    assert tabulate([], headers="firstrow") == ""


def test_empty_with_headers():
    assert tabulate([], headers=["a", "b"]) == L("a    b", "---  ---")


@pytest.mark.parametrize("fmt", sorted(set(tabulate_formats)))
def test_empty_table_all_formats(fmt):
    assert tabulate([], tablefmt=fmt) == ""


def test_unknown_format_falls_back_to_simple():
    assert tabulate([["a"]], tablefmt="nonexistent") == tabulate([["a"]], tablefmt="simple")
    assert tabulate([["a"]]) == "-\na\n-"


def test_short_rows_padded():
    assert tabulate([[1, 2], [3]]) == L("-  -", "1  2", "3", "-  -")


def test_generator_input():
    assert tabulate(iter([[1], [2]])) == "-\n1\n2\n-"


def test_string_rows_are_iterated():
    assert tabulate(["ab", "cd"]) == L("-  -", "a  b", "c  d", "-  -")


def test_non_iterable_raises_type_error():
    with pytest.raises(TypeError):
        tabulate(5)
    with pytest.raises(TypeError):
        tabulate([1, 2])
    with pytest.raises(TypeError):
        tabulate({"a": 1})


def test_headers_keys_on_lists():
    assert tabulate([[1, 2]], headers="keys") == L("  0    1", "---  ---", "  1    2")


def test_bytes_value():
    assert tabulate([[b"abc"]]) == "---\nabc\n---"


def test_bool_column():
    assert tabulate([[True], [False]]) == L("-----", "True", "False", "-----")


def test_date_value():
    assert tabulate([[datetime.date(2020, 1, 2)]]) == L(
        "----------", "2020-01-02", "----------"
    )


def test_decimal_values():
    out = tabulate([[Decimal("1.5")], [Decimal("22.25")]], floatfmt=".2f")
    assert out == L("-----", " 1.50", "22.25", "-----")


def test_float_default_format():
    assert tabulate([[0.1 + 0.2]]) == "---\n0.3\n---"
    assert tabulate([[1e20]]) == "-----\n1e+20\n-----"
    assert tabulate([[float("nan")]]) == "---\nnan\n---"


def test_numeric_strings_right_aligned():
    assert tabulate([["a", "1"], ["b", "22"]]) == L("-  --", "a   1", "b  22", "-  --")


def test_thousands_separator_strings():
    out = tabulate([["1,234.5"], ["10"]])
    assert out == L("------", "1234.5", "  10", "------")


# ---------------------------------------------------------------------------
# Number formats and parsing
# ---------------------------------------------------------------------------


def test_intfmt():
    assert tabulate([[1234567]], intfmt=",") == L("---------", "1,234,567", "---------")


def test_intfmt_list():
    out = tabulate([[1234, 5678]], intfmt=(",", ""))
    assert out == L("-----  ----", "1,234  5678", "-----  ----")


def test_floatfmt():
    assert tabulate([[3.14159]], floatfmt=".2f") == L("----", "3.14", "----")
    assert tabulate([["1.23456"]], floatfmt=".2f") == L("----", "1.23", "----")


def test_floatfmt_per_column_and_short_list():
    out = tabulate([[1.23456, 2.34567]], floatfmt=(".1f", ".3f"))
    assert out == L("---  -----", "1.2  2.346", "---  -----")
    out = tabulate([[1.23456, 2.34567]], floatfmt=(".1f",))
    assert out == L("---  -------", "1.2  2.34567", "---  -------")


def test_disable_numparse_all():
    assert tabulate([["1"], ["22"]]) == L("--", " 1", "22", "--")
    assert tabulate([["1"], ["22"]], disable_numparse=True) == L("--", "1", "22", "--")
    assert "0.30000000000000004" in tabulate([[0.1 + 0.2]], disable_numparse=True)


def test_disable_numparse_columns():
    out = tabulate([["1", "2"], ["22", "33"]], disable_numparse=[0])
    assert out == L("--  --", "1    2", "22  33", "--  --")


# ---------------------------------------------------------------------------
# Alignment
# ---------------------------------------------------------------------------


def test_numalign_variants():
    data = [[1.5], [22.25]]
    assert tabulate(data) == L("-----", " 1.5", "22.25", "-----")
    assert tabulate(data, numalign="right") == L("-----", "  1.5", "22.25", "-----")
    assert tabulate(data, numalign="left") == L("-----", "1.5", "22.25", "-----")
    assert tabulate([[1], [22]], numalign=None) == L("--", "1", "22", "--")


def test_stralign_variants():
    data = [["a"], ["bbb"]]
    assert tabulate(data) == L("---", "a", "bbb", "---")
    assert tabulate(data, stralign="right") == L("---", "  a", "bbb", "---")
    assert tabulate(data, stralign="center") == L("---", " a", "bbb", "---")


def test_colalign():
    data = [["a", 1], ["bb", 22]]
    assert tabulate(data, colalign=("right", "left")) == L(
        "--  --", " a  1", "bb  22", "--  --"
    )
    assert tabulate(data, colalign=("global", "left")) == L(
        "--  --", "a   1", "bb  22", "--  --"
    )
    # more entries than columns are ignored
    tabulate(data, colalign=("left", "left", "center"))


def test_colglobalalign():
    out = tabulate([["a", 1], ["bb", 22]], colglobalalign="right")
    assert out == L("--  --", " a   1", "bb  22", "--  --")


def test_colalign_string_warns():
    with pytest.warns(UserWarning, match="colalign"):
        tabulate([["a", 1]], colalign="right")


def test_headersalign_string_warns():
    with pytest.warns(UserWarning, match="headersalign"):
        tabulate([["a", 1]], headers=["x", "y"], headersalign="right")


def test_headers_alignment():
    data = [["a", 1]]
    hdr = ["x", "y"]
    assert tabulate(data, hdr, headersalign=("right", "left")) == L(
        "  x  y", "---  ---", "a      1"
    )
    assert tabulate(data, hdr, headersglobalalign="center") == L(
        " x    y", "---  ---", "a      1"
    )
    assert tabulate(data, hdr, headersglobalalign="right", headersalign=("same",)) == L(
        "x      y", "---  ---", "a      1"
    )
    # default follows the column alignment
    assert tabulate(data, hdr) == L("x      y", "---  ---", "a      1")


def test_preserve_whitespace():
    data = [["  a"], ["b"]]
    assert tabulate(data, tablefmt="plain") == "a\nb"
    assert tabulate(data, tablefmt="plain", preserve_whitespace=True) == "  a\nb"


# ---------------------------------------------------------------------------
# Table formats
# ---------------------------------------------------------------------------

_H = (" strings   ", "   numbers ")
_R1 = (" spam      ", "   41.9999 ")
_R2 = (" eggs      ", "  451      ")


def _box_expected(v, top, hsep, rsep, bot, between):
    def ln(c):
        left, h, j, right = c
        return left + h * 11 + j + h * 11 + right

    def row(cells):
        return v + cells[0] + v + cells[1] + v

    lines = [ln(top), row(_H), ln(hsep), row(_R1)]
    if between:
        lines.append(ln(rsep))
    lines += [row(_R2), ln(bot)]
    return "\n".join(lines)


_BOX_SPECS = [
    ("grid", "|", "+-++", "+=++", "+-++", "+-++", True),
    ("simple_grid", "│", "┌─┬┐", "├─┼┤", "├─┼┤", "└─┴┘", True),
    ("rounded_grid", "│", "╭─┬╮", "├─┼┤", "├─┼┤", "╰─┴╯", True),
    ("heavy_grid", "┃", "┏━┳┓", "┣━╋┫", "┣━╋┫", "┗━┻┛", True),
    ("mixed_grid", "│", "┍━┯┑", "┝━┿┥", "├─┼┤", "┕━┷┙", True),
    ("double_grid", "║", "╔═╦╗", "╠═╬╣", "╠═╬╣", "╚═╩╝", True),
    ("fancy_grid", "│", "╒═╤╕", "╞═╪╡", "├─┼┤", "╘═╧╛", True),
    ("outline", "|", "+-++", "+=++", "+-++", "+-++", False),
    ("simple_outline", "│", "┌─┬┐", "├─┼┤", "├─┼┤", "└─┴┘", False),
    ("rounded_outline", "│", "╭─┬╮", "├─┼┤", "├─┼┤", "╰─┴╯", False),
    ("heavy_outline", "┃", "┏━┳┓", "┣━╋┫", "┣━╋┫", "┗━┻┛", False),
    ("mixed_outline", "│", "┍━┯┑", "┝━┿┥", "├─┼┤", "┕━┷┙", False),
    ("double_outline", "║", "╔═╦╗", "╠═╬╣", "╠═╬╣", "╚═╩╝", False),
    ("fancy_outline", "│", "╒═╤╕", "╞═╪╡", "├─┼┤", "╘═╧╛", False),
]


@pytest.mark.parametrize("name,v,top,hsep,rsep,bot,between", _BOX_SPECS)
def test_box_formats_with_headers(name, v, top, hsep, rsep, bot, between):
    expected = _box_expected(v, top, hsep, rsep, bot, between)
    assert tabulate(DATA, HDR, tablefmt=name) == expected


_HEADER_EXPECTED = {
    "pipe": L(
        "| strings   |   numbers |",
        "|:----------|----------:|",
        "| spam      |   41.9999 |",
        "| eggs      |  451      |",
    ),
    "github": L(
        "| strings   |   numbers |",
        "|:----------|----------:|",
        "| spam      |   41.9999 |",
        "| eggs      |  451      |",
    ),
    "orgtbl": L(
        "| strings   |   numbers |",
        "|-----------+-----------|",
        "| spam      |   41.9999 |",
        "| eggs      |  451      |",
    ),
    "psql": L(
        "+-----------+-----------+",
        "| strings   |   numbers |",
        "|-----------+-----------|",
        "| spam      |   41.9999 |",
        "| eggs      |  451      |",
        "+-----------+-----------+",
    ),
    "presto": L(
        " strings   |   numbers",
        "-----------+-----------",
        " spam      |   41.9999",
        " eggs      |  451",
    ),
    "rst": L(
        "=========  =========",
        "strings      numbers",
        "=========  =========",
        "spam         41.9999",
        "eggs        451",
        "=========  =========",
    ),
    "simple": L(
        "strings      numbers",
        "---------  ---------",
        "spam         41.9999",
        "eggs        451",
    ),
    "plain": L(
        "strings      numbers",
        "spam         41.9999",
        "eggs        451",
    ),
    "colon_grid": L(
        "+-----------+-----------+",
        "| strings   | numbers   |",
        "+:==========+:==========+",
        "| spam      | 41.9999   |",
        "+-----------+-----------+",
        "| eggs      | 451       |",
        "+-----------+-----------+",
    ),
}


@pytest.mark.parametrize("name", sorted(_HEADER_EXPECTED))
def test_text_formats_with_headers(name):
    assert tabulate(DATA, HDR, tablefmt=name) == _HEADER_EXPECTED[name]


_HEADERLESS_EXPECTED = {
    "simple": L("----  --------", "spam   41.9999", "eggs  451", "----  --------"),
    "plain": L("spam   41.9999", "eggs  451"),
    "grid": L(
        "+------+----------+",
        "| spam |  41.9999 |",
        "+------+----------+",
        "| eggs | 451      |",
        "+------+----------+",
    ),
    "outline": L(
        "+------+----------+",
        "| spam |  41.9999 |",
        "| eggs | 451      |",
        "+------+----------+",
    ),
    "pipe": L("|:-----|---------:|", "| spam |  41.9999 |", "| eggs | 451      |"),
    "orgtbl": L("| spam |  41.9999 |", "| eggs | 451      |"),
    "rst": L("====  ========", "spam   41.9999", "eggs  451", "====  ========"),
    "latex": L(
        r"\begin{tabular}{lr}",
        r"\hline",
        r" spam &  41.9999 \\",
        r" eggs & 451      \\",
        r"\hline",
        r"\end{tabular}",
    ),
    "latex_booktabs": L(
        r"\begin{tabular}{lr}",
        r"\toprule",
        r" spam &  41.9999 \\",
        r" eggs & 451      \\",
        r"\bottomrule",
        r"\end{tabular}",
    ),
    "latex_longtable": L(
        r"\begin{longtable}{lr}",
        r"\hline",
        r" spam &  41.9999 \\",
        r" eggs & 451      \\",
        r"\hline",
        r"\end{longtable}",
    ),
}


@pytest.mark.parametrize("name", sorted(_HEADERLESS_EXPECTED))
def test_text_formats_without_headers(name):
    assert tabulate(DATA, tablefmt=name) == _HEADERLESS_EXPECTED[name]


def test_colon_grid_colalign():
    out = tabulate(DATA, HDR, tablefmt="colon_grid", colalign=["right", "left"])
    assert out.splitlines()[2] == "+==========:+:==========+"
    # text itself stays left aligned
    assert out.splitlines()[3] == "| spam      | 41.9999   |"


def test_mediawiki():
    out = tabulate(
        [["strings", "numbers"], ["spam", 41.9999], ["eggs", "451.0"]],
        headers="firstrow",
        tablefmt="mediawiki",
    )
    assert out == L(
        '{| class="wikitable" style="text-align: left;"',
        "|+ <!-- caption -->",
        "|-",
        '! strings   !! style="text-align: right;"|   numbers',
        "|-",
        '| spam      || style="text-align: right;"|   41.9999',
        "|-",
        '| eggs      || style="text-align: right;"|  451',
        "|}",
    )


def test_html_with_headers():
    out = tabulate(
        [["strings", "numbers"], ["spam", 41.9999], ["eggs", "451.0"]],
        headers="firstrow",
        tablefmt="html",
    )
    assert out == L(
        "<table>",
        "<thead>",
        '<tr><th style="text-align: left;">strings  </th>'
        '<th style="text-align: right;">  numbers</th></tr>',
        "</thead>",
        "<tbody>",
        '<tr><td style="text-align: left;">spam     </td>'
        '<td style="text-align: right;">  41.9999</td></tr>',
        '<tr><td style="text-align: left;">eggs     </td>'
        '<td style="text-align: right;"> 451     </td></tr>',
        "</tbody>",
        "</table>",
    )
    assert isinstance(out, tm.JupyterHTMLStr)
    assert out._repr_html_() is out
    assert out.str is out


def test_html_escaping():
    safe = tabulate([["<b>"]], tablefmt="html")
    assert safe == L(
        "<table>",
        "<tbody>",
        '<tr><td style="text-align: left;">&lt;b&gt;</td></tr>',
        "</tbody>",
        "</table>",
    )
    unsafe = tabulate([["<b>"]], tablefmt="unsafehtml")
    assert '<td style="text-align: left;"><b></td>' in unsafe
    assert isinstance(unsafe, tm.JupyterHTMLStr)


def test_non_html_returns_plain_str():
    assert type(tabulate(DATA, tablefmt="grid")) is str


def test_latex_escaping():
    out = tabulate([["a_b", "x&y"]], tablefmt="latex")
    assert out == L(
        r"\begin{tabular}{ll}",
        r"\hline",
        r" a\_b & x\&y \\",
        r"\hline",
        r"\end{tabular}",
    )
    raw = tabulate([["a_b", "x&y"]], tablefmt="latex_raw")
    assert raw.splitlines()[2] == r" a_b & x&y \\"
    out = tabulate([["50%"]], tablefmt="latex")
    assert r" 50\% \\" in out.splitlines()
    out = tabulate([["a\\b"]], tablefmt="latex")
    assert r"\textbackslash{}" in out


def test_latex_booktabs_and_longtable_with_headers():
    data = [["a", 1]]
    hdr = ["x", "y"]
    assert tabulate(data, hdr, tablefmt="latex_booktabs") == L(
        r"\begin{tabular}{lr}",
        r"\toprule",
        r" x   &   y \\",
        r"\midrule",
        r" a   &   1 \\",
        r"\bottomrule",
        r"\end{tabular}",
    )
    assert tabulate(data, hdr, tablefmt="latex_longtable") == L(
        r"\begin{longtable}{lr}",
        r"\hline",
        r" x   &   y \\",
        r"\hline",
        r"\endhead",
        r" a   &   1 \\",
        r"\hline",
        r"\end{longtable}",
    )


def test_pipe_escapes_pipe_char():
    assert tabulate([["a|b"]], tablefmt="pipe") == "|:----|\n| a\\|b |"


def test_pretty_format():
    out = tabulate([["a", 1], ["bb", 22]], headers=["x", "y"], tablefmt="pretty")
    assert out == L(
        "+----+----+",
        "| x  | y  |",
        "+----+----+",
        "| a  | 1  |",
        "| bb | 22 |",
        "+----+----+",
    )


def test_rst_empty_first_column_escaped():
    out = tabulate([["", 1], ["a", 2]], tablefmt="rst")
    assert out == L("==  =", "..  1", "a   2", "==  =")


def test_asciidoc():
    out = tabulate([["a", 1]], headers=["x", "y"], tablefmt="asciidoc")
    assert out == L(
        '[cols="<5,>5",options="header"]',
        "|====",
        "| x   |   y",
        "| a   |   1",
        "|====",
    )
    out = tabulate([["a", 1]], tablefmt="asciidoc")
    assert out.splitlines()[0] == '[cols="<3,>3"]'
    assert out.splitlines()[1] == "|===="
    assert out.splitlines()[-1] == "|===="


def test_jira():
    out = tabulate([["a", 1]], headers=["x", "y"], tablefmt="jira")
    assert out == L("|| x   ||   y ||", "| a   |   1 |")


def test_textile():
    out = tabulate([["a", 1]], headers=["x", "y"], tablefmt="textile")
    assert out == L("|_.  x   |_.   y |", "|<. a    |>.   1 |")


def test_moinmoin():
    out = tabulate([["a", 1]], headers=["x", "y"], tablefmt="moinmoin")
    header, data = out.splitlines()
    assert header == (
        '||<style="text-align: left;"> \'\'\' x   \'\'\' '
        '||<style="text-align: right;"> \'\'\'   y \'\'\' ||'
    )
    assert "'''" not in data
    assert data.startswith("||<style=") and data.endswith("||")
    assert "a" in data and "1" in data


def test_tsv_and_plain():
    data = [["a", 1], ["b", 22]]
    assert tabulate(data, tablefmt="tsv") == "a\t 1\nb\t22"
    assert tabulate(data, tablefmt="plain") == "a   1\nb  22"


def test_simple_separated_format():
    fmt = simple_separated_format(":")
    assert isinstance(fmt, tm.TableFormat)
    assert fmt.padding == 0
    assert tabulate([["foo", 1], ["spam", 23]], tablefmt=fmt) == "foo : 1\nspam:23"
    tsv = simple_separated_format("\t")
    assert tabulate([["foo", 1], ["spam", 23]], tablefmt=tsv) == "foo \t 1\nspam\t23"


@pytest.mark.parametrize("fmt", sorted(set(tabulate_formats)))
@pytest.mark.parametrize("headers", [(), ["x", "y"]])
def test_every_format_renders(fmt, headers):
    out = tabulate([["a", 1], ["bb", 22]], headers=headers, tablefmt=fmt)
    assert isinstance(out, str)
    assert "bb" in out and "22" in out
    if headers:
        assert "x" in out and "y" in out


@pytest.mark.parametrize("fmt", sorted(tm.multiline_formats))
def test_multiline_cells_all_supported_formats(fmt):
    out = tabulate([["a\nb", 1]], headers=["x", "y"], tablefmt=fmt)
    lines = out.splitlines()
    idx_a = next(i for i, ln in enumerate(lines) if "a" in ln)
    assert "b" not in lines[idx_a]
    assert "b" in lines[idx_a + 1]


# ---------------------------------------------------------------------------
# Multiline
# ---------------------------------------------------------------------------


def test_multiline_grid():
    out = tabulate([["a\nb", 1]], tablefmt="grid")
    assert out == L("+---+---+", "| a | 1 |", "| b |   |", "+---+---+")


def test_multiline_rowalign():
    out = tabulate([["a\nb", 1]], tablefmt="grid", rowalign="bottom")
    assert out == L("+---+---+", "| a |   |", "| b | 1 |", "+---+---+")
    out = tabulate([["a\nb\nc", 1]], tablefmt="grid", rowalign="center")
    assert out == L("+---+---+", "| a |   |", "| b | 1 |", "| c |   |", "+---+---+")


def test_multiline_header():
    out = tabulate([["a", 1]], headers=["x\ny", "z"], tablefmt="grid")
    assert out == L(
        "+-----+-----+",
        "| x   |   z |",
        "| y   |     |",
        "+=====+=====+",
        "| a   |   1 |",
        "+-----+-----+",
    )


def test_multiline_ignored_for_unsupported_format():
    out = tabulate([["a\nb", 1]], tablefmt="tsv")
    assert out == "a\nb\t1"


# ---------------------------------------------------------------------------
# Separating lines
# ---------------------------------------------------------------------------


def test_separating_line_simple():
    out = tabulate([["a", 1], SEPARATING_LINE, ["b", 2]])
    assert out == L("-  -", "a  1", "-  -", "b  2", "-  -")


def test_separating_line_with_headers():
    out = tabulate([["a", 1], SEPARATING_LINE, ["b", 2]], headers=["x", "y"])
    assert out == L("x      y", "---  ---", "a      1", "---  ---", "b      2")


def test_separating_line_with_showindex():
    out = tabulate([["a"], SEPARATING_LINE, ["b"]], showindex="always")
    assert out == L("-  -", "0  a", "-  -", "1  b", "-  -")


def test_is_separating_line_helpers():
    assert tm._is_separating_line_value(SEPARATING_LINE)
    assert tm._is_separating_line_value(" " + SEPARATING_LINE + " ")
    assert not tm._is_separating_line_value("x")
    assert not tm._is_separating_line_value(None)
    assert tm._is_separating_line(SEPARATING_LINE)
    assert tm._is_separating_line([SEPARATING_LINE])
    assert tm._is_separating_line(["x", SEPARATING_LINE])
    assert not tm._is_separating_line((SEPARATING_LINE,))
    assert not tm._is_separating_line([])
    assert not tm._is_separating_line("")
    assert not tm._is_separating_line(["x", "y"])


def test_remove_and_reinsert_separating_lines():
    rows = [[1], SEPARATING_LINE, [2]]
    sans, idxs = tm._remove_separating_lines(rows)
    assert sans == [[1], [2]]
    assert idxs == [1]
    tm._reinsert_separating_lines(sans, idxs)
    assert sans == rows
    t = ([1], [2])
    assert tm._remove_separating_lines(t) == (t, None)


# ---------------------------------------------------------------------------
# Input data types
# ---------------------------------------------------------------------------


def test_dict_of_lists():
    out = tabulate({"a": [1, 2], "b": [3, 4]}, headers="keys")
    assert out == L("  a    b", "---  ---", "  1    3", "  2    4")


def test_dict_of_unequal_lists():
    out = tabulate({"a": [1, 2], "b": [3]}, headers="keys")
    assert out == L("  a    b", "---  ---", "  1    3", "  2")


def test_list_of_dicts():
    out = tabulate([{"a": 1, "b": 2}, {"a": 3}], headers="keys")
    assert out == L("  a    b", "---  ---", "  1    2", "  3")


def test_list_of_dicts_header_mapping():
    assert tabulate([{"a": 1}], headers={"a": "A"}) == L("  A", "---", "  1")


def test_list_of_dicts_firstrow():
    out = tabulate([{"a": "h"}, {"a": "v"}], headers="firstrow")
    # header column width is len("h") + MIN_PADDING
    assert out == L("h", "---", "v")


def test_list_of_dicts_bad_headers():
    with pytest.raises(ValueError):
        tabulate([{"a": 1}], headers=["x"])


def test_namedtuples():
    Point = namedtuple("Point", "x y")
    out = tabulate([Point(1, 2), Point(3, 4)], headers="keys")
    assert out == L("  x    y", "---  ---", "  1    2", "  3    4")


def test_dataclasses():
    @dataclasses.dataclass
    class P:
        x: int
        y: str

    out = tabulate([P(1, "a"), P(22, "b")], headers="keys")
    assert out == L("  x  y", "---  ---", "  1  a", " 22  b")


def test_cursor_like():
    class Cursor:
        description = [("a",), ("b",)]
        rowcount = 2

        def fetchone(self):
            return None

        def __iter__(self):
            return iter([(1, 2), (3, 4)])

    out = tabulate(Cursor(), headers="keys")
    assert out == L("  a    b", "---  ---", "  1    2", "  3    4")


class _Index(list):
    name = None


class _FakeDF:
    def __init__(self, columns, rows, index):
        self._columns = columns
        self.values = rows
        self.index = index

    def keys(self):
        return self._columns

    def __iter__(self):
        return iter(self._columns)


def test_dataframe_like_index():
    df = _FakeDF(["a", "b"], [[1, 2], [3, 4]], _Index([0, 1]))
    assert tabulate(df, headers="keys") == L(
        "      a    b",
        "--  ---  ---",
        " 0    1    2",
        " 1    3    4",
    )
    assert tabulate(df, headers="keys", showindex="never") == L(
        "  a    b", "---  ---", "  1    2", "  3    4"
    )
    assert tabulate(df, headers="keys", showindex=False) == L(
        "  a    b", "---  ---", "  1    2", "  3    4"
    )


def test_dataframe_like_named_index():
    idx = _Index([0, 1])
    idx.name = "idx"
    df = _FakeDF(["a", "b"], [[1, 2], [3, 4]], idx)
    assert tabulate(df, headers="keys") == L(
        "  idx    a    b",
        "-----  ---  ---",
        "    0    1    2",
        "    1    3    4",
    )


# ---------------------------------------------------------------------------
# showindex
# ---------------------------------------------------------------------------


def test_showindex_custom_list():
    out = tabulate([["F", 24], ["M", 19]], showindex=["a", "b"])
    assert out == L("-  -  --", "a  F  24", "b  M  19", "-  -  --")


def test_showindex_iterator_and_true():
    assert tabulate([["a"], ["b"]], showindex=iter([7, 8])) == L("-  -", "7  a", "8  b", "-  -")
    assert tabulate([["a"], ["b"]], showindex=True) == L("-  -", "0  a", "1  b", "-  -")


def test_showindex_never():
    assert tabulate([["a"]], showindex="never") == "-\na\n-"
    assert tabulate([["a"]], showindex=False) == "-\na\n-"


def test_showindex_length_mismatch():
    with pytest.raises(ValueError, match="index must be as long"):
        tabulate([[1], [2]], showindex=[1])


def test_header_shorter_than_columns():
    out = tabulate([["F", 24], ["M", 19]], headers=["n"])
    assert out == L("      n", "--  ---", "F    24", "M    19")


def test_normalize_tabular_data():
    rows, headers, pad = tm._normalize_tabular_data([[1, 2]], ["a"])
    assert rows == [[1, 2]]
    assert headers == ["", "a"]
    assert pad == 1
    rows, headers, pad = tm._normalize_tabular_data([["h1", "h2"], [1, 2]], "firstrow")
    assert rows == [[1, 2]]
    assert headers == ["h1", "h2"]
    assert pad == 0
    rows, headers, pad = tm._normalize_tabular_data([[1, 2]], (), showindex="always")
    assert rows == [[0, 1, 2]]
    assert headers == []
    rows, headers, pad = tm._normalize_tabular_data([[1]], [1])
    assert headers == ["1"]


def test_prepend_row_index_noop():
    rows = [[1]]
    assert tm._prepend_row_index(rows, None) is rows
    assert tm._prepend_row_index(rows, False) is rows


# ---------------------------------------------------------------------------
# Wrapping
# ---------------------------------------------------------------------------


def test_maxcolwidths_doc_example():
    out = tabulate(
        [
            (
                "1",
                "John Smith",
                "This is a rather long description that might look better if it is wrapped a bit",
            )
        ],
        headers=("Issue Id", "Author", "Description"),
        maxcolwidths=[None, None, 30],
        tablefmt="grid",
    )
    assert out == L(
        "+------------+------------+-------------------------------+",
        "|   Issue Id | Author     | Description                   |",
        "+============+============+===============================+",
        "|          1 | John Smith | This is a rather long         |",
        "|            |            | description that might look   |",
        "|            |            | better if it is wrapped a bit |",
        "+------------+------------+-------------------------------+",
    )


def test_maxcolwidths_int_and_tuple():
    assert tabulate([["abcdefgh"]], maxcolwidths=4, tablefmt="plain") == "abcd\nefgh"
    assert tabulate([["abcdefgh"]], maxcolwidths=(4,), tablefmt="plain") == "abcd\nefgh"


def test_maxcolwidths_words():
    out = tabulate([["hello world foo"]], maxcolwidths=[8], tablefmt="plain")
    assert out == "hello\nworld\nfoo"


def test_maxcolwidths_numbers_not_wrapped():
    out = tabulate([[12345678, "abcdefgh"]], maxcolwidths=[3, 4], tablefmt="plain")
    assert out == L("12345678  abcd", "          efgh")


def test_maxheadercolwidths():
    out = tabulate([["a"]], headers=["abcdefgh"], maxheadercolwidths=4, tablefmt="plain")
    assert out == "abcd\nefgh\na"


def test_break_long_words_false():
    out = tabulate([["abcdefgh"]], maxcolwidths=4, break_long_words=False, tablefmt="plain")
    assert out == "abcdefgh"


def test_break_on_hyphens():
    assert tabulate([["aaa-bbb"]], maxcolwidths=5, tablefmt="plain") == "aaa-\nbbb"
    out = tabulate([["aaa-bbb"]], maxcolwidths=5, break_on_hyphens=False, tablefmt="plain")
    assert out == "aaa-b\nbb"


def test_wrap_text_to_colwidths_direct():
    assert tm._wrap_text_to_colwidths([["abc", None]], [2, 3], missingval="?") == [
        ["ab\nc", "?"]
    ]
    # numbers are not wrapped when number parsing is enabled
    assert tm._wrap_text_to_colwidths([["12345"]], [2]) == [["12345"]]
    # per-column numparse disabled -> wrapped like text
    assert tm._wrap_text_to_colwidths([["12345"]], [2], numparses=[False]) == [
        ["12\n34\n5"]
    ]
    assert tm._wrap_text_to_colwidths([[""]], [2]) == [[""]]
    assert tm._wrap_text_to_colwidths([["abc"]], [None]) == [["abc"]]


def test_maxcolwidths_with_disable_numparse_wraps_numbers():
    out = tabulate([["12345"]], maxcolwidths=2, disable_numparse=True, tablefmt="plain")
    assert out == "12\n34\n5"


def test_custom_text_wrap_width_invalid():
    with pytest.raises(ValueError, match="invalid width"):
        tm._CustomTextWrap(width=0).wrap("abc")


def test_custom_text_wrap_preserves_ansi_colors():
    wrapper = tm._CustomTextWrap(width=5)
    lines = wrapper.wrap("\x1b[31mhello world\x1b[0m")
    assert lines == ["\x1b[31mhello\x1b[0m", "\x1b[31mworld\x1b[0m"]


def test_custom_text_wrap_wide_char_makes_progress():
    assert tm._CustomTextWrap(width=1).wrap("日本") == ["日", "本"]


# ---------------------------------------------------------------------------
# ANSI codes and wide chars
# ---------------------------------------------------------------------------


def test_ansi_strings_aligned_by_visible_width():
    red = "\x1b[31mred\x1b[0m"
    assert tabulate([[red], ["x"]]) == "---\n" + red + "\nx\n---"


def test_ansi_with_header():
    red = "\x1b[31mred\x1b[0m"
    out = tabulate([[red, 1]], headers=["name", "n"])
    assert out == L("name      n", "------  ---", red + " " * 7 + "1")


def test_ansi_numbers():
    red = "\x1b[31m12\x1b[0m"
    out = tabulate([[red], ["3"]])
    assert out == "--\n" + red + "\n 3\n--"


def test_strip_ansi():
    assert tm._strip_ansi("\x1b[31mred\x1b[0m text") == "red text"
    assert tm._strip_ansi("\x1b]8;;https://example.com\x1b\\This is a link\x1b]8;;\x1b\\") == (
        "This is a link"
    )
    assert tm._strip_ansi("plain") == "plain"


@pytest.mark.xfail(
    raises=TypeError,
    reason="_strip_ansi uses a str replacement template for bytes input",
)
def test_strip_ansi_bytes():
    assert tm._strip_ansi(b"\x1b[31mred\x1b[0m") == b"red"


def test_visible_width():
    assert tm._visible_width("\x1b[31mhello\x1b[0m") == 5
    assert tm._visible_width("world") == 5
    assert tm._visible_width(123) == 3


def test_wide_chars_disabled(monkeypatch):
    monkeypatch.setattr(tm, "WIDE_CHARS_MODE", False)
    out = tabulate([["日本", "x"], ["ab", "y"]], tablefmt="plain")
    assert out == "日本  x\nab  y"


@pytest.mark.skipif(tm.wcwidth is None, reason="wcwidth not installed")
def test_wide_chars_enabled(monkeypatch):
    monkeypatch.setattr(tm, "WIDE_CHARS_MODE", True)
    out = tabulate([["日本", "x"], ["ab", "y"]], tablefmt="plain")
    assert out == "日本  x\nab    y"


# ---------------------------------------------------------------------------
# Helper function unit tests
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "value",
    [123, 123.45, "123.45", "123", "1e5", "123e45", "inf", "-inf", "nan", "NaN",
     Decimal("1.5"), b"12"],
)
def test_isnumber_true(value):
    assert tm._isnumber(value)


@pytest.mark.parametrize("value", ["spam", "", "1e23456", None, "1,2", "abc1"])
def test_isnumber_false(value):
    assert not tm._isnumber(value)


def test_isnumber_with_thousands_separator():
    f = tm._isnumber_with_thousands_separator
    assert not f(".")
    assert f("1")
    assert f("1.")
    assert f(".1")
    assert not f("1000")
    assert f("1,000")
    assert not f("1,0000")
    assert f("1,000.1234")
    assert f(b"1,000.1234")
    assert f("+1,000.1234")
    assert f("-1,000.1234")


def test_isint():
    assert tm._isint("123")
    assert tm._isint(5)
    assert tm._isint(b"12")
    assert not tm._isint("123.45")
    assert not tm._isint(1.5)
    assert not tm._isint("abc")


def test_isbool():
    assert tm._isbool(True)
    assert tm._isbool("False")
    assert tm._isbool("True")
    assert not tm._isbool(1)
    assert not tm._isbool("true")


def test_type_detection():
    assert tm._type(None) is type(None)
    assert tm._type("") is type(None)
    assert tm._type(True) is bool
    assert tm._type("1") is int
    assert tm._type("1.5") is float
    assert tm._type("foo") is str
    assert tm._type(b"foo") is bytes
    assert tm._type(datetime.date(2020, 1, 1)) is str
    assert tm._type("\x1b[31m42\x1b[0m") is int
    assert tm._type("1", numparse=False) is str


def test_column_type_and_more_generic():
    assert tm._column_type([True, False]) is bool
    assert tm._column_type(["1", "2"]) is int
    assert tm._column_type(["1", "2.3"]) is float
    assert tm._column_type(["1", "2.3", "four"]) is str
    assert tm._column_type([1, 2, None]) is int
    assert tm._more_generic(int, float) is float
    assert tm._more_generic(float, str) is str
    assert tm._more_generic(bool, type(None)) is bool


def test_afterpoint():
    assert tm._afterpoint("123.45") == 2
    assert tm._afterpoint("1001") == -1
    assert tm._afterpoint("eggs") == -1
    assert tm._afterpoint("123e45") == 2
    assert tm._afterpoint("123,456.78") == 2


def test_pad_functions():
    assert tm._padleft(5, "ab") == "   ab"
    assert tm._padright(5, "ab") == "ab   "
    assert tm._padboth(6, "ab") == "  ab  "
    assert tm._padnone(5, "ab") == "ab"


def test_expand_helpers():
    assert tm._expand_numparse(False, 3) == [True, True, True]
    assert tm._expand_numparse(True, 2) == [False, False]
    assert tm._expand_numparse([1], 3) == [True, False, True]
    assert tm._expand_iterable([1], 3, None) == [1, None, None]
    assert tm._expand_iterable(5, 2, 0) == [0, 0]
    assert tm._expand_iterable("x", 2, 0) == [0, 0]


# --- mutation loop round 1, batch 1 ---
import types as _types_mod


def test_r1b1_kill_pipe_segment_center():
    assert tm._pipe_segment_with_colons("center", 6) == ":----:"
    assert tm._pipe_segment_with_colons("center", 4) == ":--:"


def test_r1b1_kill_pipe_segment_default():
    assert tm._pipe_segment_with_colons("default", 5) == "-----"
    assert tm._pipe_segment_with_colons("", 3) == "---"


def test_r1b1_kill_grid_segment_center():
    assert tm._grid_segment_with_colons(6, "center") == ":====:"


def test_r1b1_kill_grid_segment_default():
    assert tm._grid_segment_with_colons(6, "default") == "======"


def test_r1b1_kill_isint_numpy_like_with_only_array_attr():
    fake_cls = type("int64", (), {"__module__": "numpy", "__array__": lambda self: None})
    assert str(fake_cls) == "<class 'numpy.int64'>"
    assert tm._isint(fake_cls()) is True


def test_r1b1_kill_afterpoint_leading_dot():
    assert tm._afterpoint(".5") == 1
    assert tm._afterpoint(".25") == 2
    assert tm._afterpoint("1e5") == 1


def test_r1b1_kill_visible_width_old_wcwidth(monkeypatch):
    fake = _types_mod.SimpleNamespace(wcswidth=lambda s: len(s))
    monkeypatch.setattr(tm, "wcwidth", fake, raising=False)
    monkeypatch.setattr(tm, "WIDE_CHARS_MODE", True)
    assert tm._visible_width("\x1b[31mhello\x1b[0m") == 5
    assert tm._visible_width(12345) == 5


def test_r1b1_kill_is_multiline_bytes():
    assert tm._is_multiline(b"a\nb") is True
    assert tm._is_multiline(b"ab") is False


def test_r1b1_kill_choose_padfn_right_strips():
    strings, padfn = tm._align_column_choose_padfn([" a ", "b"], "right", False, False)
    assert strings == ["a", "b"]
    assert padfn is tm._padleft
    strings, padfn = tm._align_column_choose_padfn([" a ", "b"], "right", False, True)
    assert strings == [" a ", "b"]


def test_r1b1_kill_choose_padfn_decimal_invisible():
    s = "\x1b[31m1.5\x1b[0m"
    strings, padfn = tm._align_column_choose_padfn([s, "2"], "decimal", True, False)
    assert strings == [s, "2  "]
    assert padfn is tm._padleft


def test_r1b1_kill_more_generic_none_none():
    assert tm._more_generic(type(None), type(None)) is type(None)


def test_r1b1_kill_more_generic_unknown_type():
    assert tm._more_generic(complex, int) is str


# --- mutation loop round 1, batch 2 ---
from types import SimpleNamespace


class _FakeIndex(list):
    name = None


class _FakeFrame:
    """Minimal pandas.DataFrame look-alike: keys attr, non-callable values, index."""

    def __init__(self, columns, rows, index, index_name=None):
        self._columns = list(columns)
        self.values = rows
        self.index = _FakeIndex(index)
        self.index.name = index_name

    def keys(self):
        return self._columns

    def __iter__(self):
        return iter(self._columns)


def test_r1b2_kill_format_bytes_non_ascii_fallback():
    assert tm._format(b"\xc3\xa9", bytes, "g", "") == "b'\\xc3\\xa9'"
    assert tabulate([[b"\xc3\xa9"]], tablefmt="plain") == "b'\\xc3\\xa9'"


def test_r1b2_kill_format_colored_float_replaced_in_place():
    val = "\x1b[31m1.5\x1b[0m"
    out = tm._format(val, float, ".2f", "", "", True)
    assert out == "\x1b[31m1.50\x1b[0m"


def test_r1b2_kill_format_colored_int_uses_digits_group():
    val = "\x1b[31m42\x1b[0m"
    out = tm._format(val, int, "g", "05d", "", True)
    assert out == "\x1b[31m00042\x1b[0m"


def test_r1b2_kill_align_header_no_alignment_returns_header():
    assert tm._align_header("abc", None, 10, 3) == "abc"


def test_r1b2_kill_normalize_keys_without_values_is_not_dict():
    class OnlyKeys(list):
        def keys(self):
            return []

    assert tabulate(OnlyKeys([[1, 2], [3, 4]]), tablefmt="plain") == L("1  2", "3  4")


def test_r1b2_kill_normalize_dtype_names_headers():
    class Rec(list):
        dtype = SimpleNamespace(names=("a", "b"))

    rows, headers, pad = tm._normalize_tabular_data(Rec([[1, 2]]), "keys")
    assert rows == [[1, 2]]
    assert headers == ["a", "b"]
    assert pad == 0


def test_r1b2_kill_normalize_namedtuple_single_row_headers():
    P = namedtuple("P", ["x", "y"])
    rows, headers, pad = tm._normalize_tabular_data([P(1, 2)], "keys")
    assert headers == ["x", "y"]
    assert rows == [[1, 2]]
    assert pad == 0


def test_r1b2_kill_normalize_namedtuple_first_row_decides_fields():
    P = namedtuple("P", ["x", "y"])
    rows, headers, pad = tm._normalize_tabular_data([P(1, 2), (3, 4)], "keys")
    assert headers == ["x", "y"]
    assert rows == [[1, 2], [3, 4]]


def test_r1b2_kill_normalize_namedtuple_fields_from_first_row():
    P = namedtuple("P", ["x", "y"])
    Q = namedtuple("Q", ["u", "v"])
    rows, headers, pad = tm._normalize_tabular_data([P(1, 2), Q(3, 4)], "keys")
    assert headers == ["x", "y"]


def test_r1b2_kill_normalize_firstrow_with_index_uses_first_index():
    df = _FakeFrame(
        ["a", "b"],
        [["h1", "h2"], [1, 2], [3, 4]],
        ["r0", "r1", "r2"],
    )
    rows, headers, pad = tm._normalize_tabular_data(df, "firstrow")
    assert headers == ["r0", "h1", "h2"]
    assert rows == [["r1", 1, 2], ["r2", 3, 4]]
    assert pad == 0


def test_r1b2_kill_normalize_list_index_name_prepended_to_keys():
    df = _FakeFrame(["a", "b"], [[1, 2]], [0], index_name=["i", "j"])
    rows, headers, pad = tm._normalize_tabular_data(df, "keys")
    assert headers == ["i", "j", "a", "b"]
    assert rows == [[0, 1, 2]]
    assert pad == 0


def test_r1b2_kill_tabulate_short_intfmt_list_extended():
    out = tabulate([[1, 2]], intfmt=["03d"], tablefmt="plain")
    assert out == "001  2"


# --- mutation loop round 1, batch 3 ---
import os
import types

import pytest

import tabulate as tm
from tabulate import SEPARATING_LINE, tabulate


def _hlw(chunk, width, cur_len=0, cur_line=None):
    w = tm._CustomTextWrap(width=max(width, 1))
    rc = [chunk]
    cl = [] if cur_line is None else cur_line
    w._handle_long_word(rc, cl, cur_len, width)
    return cl, rc


def test_r1b3_kill_no_headers_minwidth_zero():
    # a headerless column of empty strings must have width 0, not 1
    assert tabulate([[""]], tablefmt="grid") == "+--+\n|  |\n+--+"


def test_r1b3_kill_colalign_string_warning_stacklevel():
    with pytest.warns(UserWarning, match="As a string, `colalign`") as rec:
        tabulate([[1]], colalign="left")
    assert os.path.basename(rec[0].filename) == os.path.basename(__file__)


def test_r1b3_kill_headersalign_same_with_empty_data():
    out = tabulate([], headers=["a", "b"], headersalign=["same"])
    assert out == "  a  b\n---  ---"


def test_r1b3_kill_pad_row_separating_line():
    assert tm._pad_row(SEPARATING_LINE, 1) == SEPARATING_LINE
    assert tm._pad_row(["a", "b"], 1) == [" a ", " b "]
    out = tabulate([["a", 1], SEPARATING_LINE, ["b", 2]])
    assert out == "-  -\na  1\n-  -\nb  2\n-  -"


def test_r1b3_kill_append_line_returns_lines():
    lines = []
    r = tm._append_line(lines, [3, 2], ["left", "left"], tm.Line("", "-", "  ", ""))
    assert r is lines
    assert lines == ["---  --"]


def test_r1b3_kill_handle_long_word_width_one_with_content():
    # width 1, already 1 char on the line: no space left, nothing is broken off
    cl, rc = _hlw("abc", 1, cur_len=1, cur_line=["x"])
    assert cl == ["x"]
    assert rc == ["abc"]


def test_r1b3_kill_handle_long_word_zero_width_space_left_one():
    cl, rc = _hlw("abcdef", 0)
    assert cl == ["a"]
    assert rc == ["bcdef"]


def test_r1b3_kill_handle_long_word_start_index(monkeypatch):
    fake = types.SimpleNamespace(wcswidth=lambda s: {1: 3, 2: 1}.get(len(s), 9))
    monkeypatch.setattr(tm, "wcwidth", fake, raising=False)
    cl, rc = _hlw("abcd", 1)
    assert cl == ["a"]
    assert rc == ["bcd"]


def test_r1b3_kill_handle_long_word_ansi_at_start():
    cl, rc = _hlw("\x1b[31mabcdef\x1b[0m", 3)
    assert cl == ["\x1b[31mabc"]
    assert rc == ["def\x1b[0m"]


def test_r1b3_kill_handle_long_word_ansi_right_after_cut():
    cl, rc = _hlw("abcdefghij\x1b[0mklm", 10)
    assert cl == ["abcdefghij\x1b[0m"]
    assert rc == ["klm"]


def test_r1b3_kill_handle_long_word_ansi_one_char_after_cut():
    cl, rc = _hlw("abcd\x1b[0mef", 3)
    assert cl == ["abc"]
    assert rc == ["d\x1b[0mef"]


# --- mutation loop round 1, batch 4 ---
import pytest

import tabulate as tm


def _wrap(text, **kw):
    return tm._CustomTextWrap(**kw).wrap(text)


def test_r1b4_kill_max_lines_one_uses_initial_indent_for_placeholder_check():
    # max_lines == 1 must check the placeholder against initial_indent (empty),
    # not subsequent_indent (8 wide + 5 > 12 would raise ValueError).
    out = _wrap("hello world foo", width=12, max_lines=1, subsequent_indent=" " * 8)
    assert out == ["hello [...]"]


def test_r1b4_kill_chunk_equal_to_width_is_not_broken():
    # a word exactly as wide as the line is not "too long"; it moves whole to the next line
    assert _wrap("ab cdef", width=4) == ["ab", "cdef"]


def test_r1b4_kill_last_allowed_line_gets_placeholder_when_text_remains():
    # kills "+1 <= max_lines", "+2 < max_lines", "or cur_len <= width", "or drop_whitespace"
    out = _wrap("aaa bbb ccc ddd eee fff ggg hhh", width=12, max_lines=2)
    assert out == ["aaa bbb ccc", "ddd [...]"]


def test_r1b4_kill_last_line_with_no_chunks_left_has_no_placeholder():
    out = _wrap("aaa bbb ccc ddd", width=12, max_lines=2)
    assert out == ["aaa bbb ccc", "ddd"]


def test_r1b4_kill_last_line_exactly_full_is_accepted():
    # cur_len == width on the last allowed line, nothing left: accepted as-is
    out = _wrap("aaa bbb ccc ddd", width=7, max_lines=2)
    assert out == ["aaa bbb", "ccc ddd"]


def test_r1b4_kill_trailing_dropped_whitespace_chunk_remaining():
    # exactly one whitespace chunk remains after the last allowed line
    out = _wrap("aaa bbb ccc ddd ", width=7, max_lines=2)
    assert out == ["aaa bbb", "ccc ddd"]


def test_r1b4_kill_trailing_whitespace_length_subtracted_correctly():
    # cur_len after dropping the trailing space must be 8, so 8 + 6 > 10
    out = _wrap("aaaaaaaa bbb", width=10, max_lines=1)
    assert out == ["[...]"]


def test_r1b4_kill_placeholder_condition_not_inverted_and_not_minus():
    out = _wrap("hello world foo", width=12, max_lines=1)
    assert out == ["hello [...]"]


def test_r1b4_kill_placeholder_fits_exactly_at_width():
    # 5 + len(" [...]") == 11 == width, which must be allowed
    out = _wrap("hello world foo", width=11, max_lines=1)
    assert out == ["hello [...]"]


def test_r1b4_kill_placeholder_line_is_concatenated_with_indent():
    out = _wrap(
        "hello world foo", width=14, max_lines=1, initial_indent="> "
    )
    assert out == ["> hello [...]"]


# --- mutation loop round 2, batch 1 ---
import pytest


