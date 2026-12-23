import json

import pytest

from multiverse import js
from multiverse.tools import Toolbox
from multiverse.tools.find_element import score
from multiverse.tools.registry import TOOLS
from multiverse.tools.type_text import same_text

NAMES = [
    "open_url", "read_page", "find_element", "click", "click_by_description", "type_text",
    "press_key", "scroll",
    "select_option", "wait_for", "screenshot", "list_tabs", "switch_tab", "go_back",
]


def test_schemas():
    schemas = Toolbox.schemas()
    assert [schema["function"]["name"] for schema in schemas] == NAMES == list(TOOLS)
    for schema in schemas:
        function = schema["function"]
        assert schema["type"] == "function" and function["description"]
        assert function["parameters"]["type"] == "object"
        for details in function["parameters"]["properties"].values():
            assert details["description"] and details["type"]
    text = json.dumps(schemas)
    assert '"pattern"' not in text and '"title"' not in text


@pytest.mark.parametrize(
    ("name", "arguments", "code"),
    [
        ("fly", {}, "unknown_tool"),
        ("click", {}, "invalid_arguments"),
        ("click", {"element_id": 0}, "invalid_arguments"),
        ("click", {"element_id": 1, "x": 2}, "invalid_arguments"),
        ("scroll", {"direction": "sideways"}, "invalid_arguments"),
    ],
)
async def test_bad_calls_never_reach_the_browser(name, arguments, code):
    result = await Toolbox(session=None).run(name, arguments)
    assert (result.success, result.method_used, result.error.code) == (False, "none", code)
    json.dumps(result.to_dict())


async def test_rejected_values_are_not_repeated():
    result = await Toolbox(session=None).run("type_text", {"element_id": "hunter2", "text": "x"})
    assert "hunter2" not in result.error.message


def test_name_matching():
    names = ["Save as copy", "Save", "Autosave", "copy or save", "Load"]
    assert [score(name, "save") for name in names] == [3, 4, 2, 2, 0]
    assert score("Copy the save", "save copy") == 1


def test_text_comparison():
    assert same_text("a\r\nb", "a\nb") and same_text("a\u00a0b", "a b")
    assert not same_text("abc", "abcd")


def test_every_snippet_starts_with_its_function():
    for name in ("library", "read_page", "locate", "frame_point", "scroll"):
        assert js.load(name).startswith("function (")
