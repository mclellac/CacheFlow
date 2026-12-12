"""
Shared UI helpers and widgets to reduce duplication.
"""

from gi.repository import Gtk, Gdk, Pango, GLib
from ..analysis import knowledge


def show_header_popover(parent_widget, header_key):
    """Shows a popover with header information (ELI5).

    Args:
        parent_widget: The widget to attach the popover to.
        header_key: The HTTP header name to explain.
    """
    info = knowledge.get_header_info(header_key)

    builder = Gtk.Builder.new_from_resource(
        "/com/github/mclellac/CacheFlow/ui/header_popover.ui"
    )
    popover = builder.get_object("popover")
    popover.set_parent(parent_widget)

    escaped_key = GLib.markup_escape_text(str(header_key))
    title = builder.get_object("title_label")
    title.set_markup(f"<b>{escaped_key}</b>")

    desc = builder.get_object("desc_label")
    desc.set_text(info.description)

    has_details = bool(info.meaning or info.impact or info.recommendation)
    builder.get_object("details_separator").set_visible(has_details)

    if info.meaning:
        meaning_label = builder.get_object("meaning_label")
        meaning_label.set_markup(
            f"<b>Meaning:</b> {GLib.markup_escape_text(str(info.meaning))}"
        )
        meaning_label.set_visible(True)

    if info.impact:
        impact_label = builder.get_object("impact_label")
        impact_label.set_markup(
            f"<b>Impact:</b> {GLib.markup_escape_text(str(info.impact))}"
        )
        impact_label.set_visible(True)

    if info.recommendation:
        rec_label = builder.get_object("recommendation_label")
        rec_label.set_markup(
            f"<b>Recommendation:</b> "
            f"{GLib.markup_escape_text(str(info.recommendation))}"
        )
        rec_label.set_visible(True)

    popover.popup()


def create_header_list_factory(is_analysis: bool = False):
    """
    Creates a Gtk.SignalListItemFactory for displaying headers or analysis results.

    Args:
        is_analysis: If True, expects AnalysisWrapper items and displays icons/badges.
                     If False, expects HeaderItem and displays standard Key/Value.
    """
    factory = Gtk.SignalListItemFactory()

    def _on_header_clicked(gesture, _n_press, _x, _y):
        widget = gesture.get_widget()
        header_key = getattr(widget, "_header_key", None)
        if header_key:
            show_header_popover(widget, header_key)

    def _setup_structured(_factory, item):
        _setup_header_list_item(item)

        # Add click gesture to the title label
        box = item.get_child()
        icon = box.get_first_child()
        vbox = icon.get_next_sibling()
        title = vbox.get_first_child()

        gesture = Gtk.GestureClick()
        gesture.connect("released", _on_header_clicked)
        title.add_controller(gesture)

    def _bind_structured(
        _factory, item
    ):  # pylint: disable=too-many-statements
        box = item.get_child()
        icon = box.get_first_child()
        vbox = icon.get_next_sibling()
        title = vbox.get_first_child()
        subtitle = title.get_next_sibling()
        badge = vbox.get_next_sibling()

        obj = item.get_item()

        # Reset styles
        box.remove_css_class("header-diff")
        box.remove_css_class("error")
        title.remove_css_class("warning")
        title.remove_css_class("error")
        title.remove_css_class("success")
        icon.set_visible(False)
        badge.set_text("")

        # Store key for click handler
        if hasattr(obj, 'key'):
            title._header_key = obj.key
        elif hasattr(obj, 'item') and hasattr(obj.item, 'key'):
             title._header_key = obj.item.key
        else:
             title._header_key = None

        if is_analysis:
            _bind_analysis_item(obj.item, title, subtitle, box, icon, badge)
        else:
            # HeaderItem
            title.set_text(obj.key)
            subtitle.set_text(obj.value)
            if obj.note:
                box.set_tooltip_text(obj.note)
            else:
                box.set_tooltip_text("")

            if obj.is_diff:
                box.add_css_class("header-diff")
                badge.set_text("DIFF")
            else:
                badge.set_text("")

    factory.connect("setup", _setup_structured)
    factory.connect("bind", _bind_structured)

    return factory


def _bind_analysis_item(analysis_item, title, subtitle, box, icon, badge):
    """Helper to bind analysis item data."""
    title.set_text(analysis_item.key)
    subtitle.set_text(
        analysis_item.value if analysis_item.value else "(No Value)"
    )
    box.set_tooltip_text(
        f"{analysis_item.description}\nCategory: {analysis_item.category}"
    )

    icon_name = None
    style = None

    if analysis_item.warning:
        icon_name = "dialog-warning-symbolic"
        style = "warning"
    elif analysis_item.change_type == "ADDED":
        icon_name = "list-add-symbolic"
        style = "success"
    elif analysis_item.change_type == "REMOVED":
        icon_name = "list-remove-symbolic"
        style = "error"
    elif analysis_item.change_type == "MODIFIED":
        icon_name = "document-edit-symbolic"
        style = "warning"
    elif analysis_item.change_type == "MISSING":
        icon_name = "security-high-symbolic"
        style = "error"

    if icon_name:
        icon.set_from_icon_name(icon_name)
        icon.set_visible(True)
        if style:
            title.add_css_class(style)

    if analysis_item.change_type != "UNCHANGED":
        badge.set_text(analysis_item.change_type)
    else:
        badge.set_text("")

    if analysis_item.change_type == "MISSING":
        box.add_css_class("error")


def _setup_header_list_item(item):
    """Helper to setup the widget structure for header list items."""
    builder = Gtk.Builder()
    builder.add_from_resource(
        "/com/github/mclellac/CacheFlow/ui/list_item_header.ui"
    )
    box = builder.get_object("box")
    item.set_child(box)
