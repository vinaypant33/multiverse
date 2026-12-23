"""All tools by name."""

from multiverse.tools import (
    click,
    click_by_description,
    find_element,
    go_back,
    list_tabs,
    open_url,
    press_key,
    read_page,
    screenshot,
    scroll,
    select_option,
    switch_tab,
    type_text,
    wait_for,
)

TOOLS = {
    module.TOOL.name: module.TOOL
    for module in (
        open_url,
        read_page,
        find_element,
        click,
        click_by_description,
        type_text,
        press_key,
        scroll,
        select_option,
        wait_for,
        screenshot,
        list_tabs,
        switch_tab,
        go_back,
    )
}
