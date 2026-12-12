"""
This module defines the HeaderDialog, a dialog window for displaying and
inspecting HTTP headers in detail.
"""

import logging
from gi.repository import Gtk, Adw, Gio, GObject, GLib, Pango, Gdk

from ..models import HeaderItem
from ..analysis import knowledge
from . import ui_utils

log = logging.getLogger(__name__)


@Gtk.Template(
    resource_path="/com/github/mclellac/CacheFlow/ui/header_dialog.ui"
)
class HeaderDialog(Adw.ApplicationWindow):
    """
    A window to display key-value headers from a node.
    Allows filtering and copying of header data.
    """

    __gtype_name__ = "HeaderDialog"

    toast_overlay = Gtk.Template.Child()
    column_view = Gtk.Template.Child()
    column_key = Gtk.Template.Child()
    column_value = Gtk.Template.Child()
    column_note = Gtk.Template.Child()
    search_entry = Gtk.Template.Child()
    window_title = Gtk.Template.Child()
    stack = Gtk.Template.Child()
    analyze_button = Gtk.Template.Child()
    copy_all_button = Gtk.Template.Child()
    direction_toggle = Gtk.Template.Child()
    change_filter_toggle = Gtk.Template.Child()

    __gsignals__ = {
        "analyze-clicked": (GObject.SignalFlags.RUN_FIRST, None, ()),
    }

    def __init__(self, headers, heading=None, node_data=None, **kwargs):
        """Initializes the HeaderDialog.

        Args:
            headers: A list of tuples, where each tuple represents a header.
            heading: An optional heading for the dialog.
            node_data: An optional NodeData object.
            **kwargs: Keyword arguments for the Adw.ApplicationWindow.
        """
        super().__init__(**kwargs)
        self._clipboard_provider = None
        self.node_data = node_data
        self._raw_response_headers = list(headers)
        self._active_direction = "response"
        self._active_change_filter = "ALL"

        self.analyze_button.connect("clicked", self._on_analyze_clicked)
        self.copy_all_button.connect("clicked", self._on_copy_all_clicked)

        if heading and heading != "Headers":
            title_text = f"Headers for {heading}"
            if node_data and node_data.status_code:
                title_text += f" (Status: {node_data.status_code})"
            self.window_title.set_title(title_text)

        self.model = Gio.ListStore(item_type=HeaderItem)
        self._populate_model()

        self.filter = Gtk.CustomFilter.new(self._filter_func)
        self.filter_model = Gtk.FilterListModel(
            model=self.model, filter=self.filter
        )
        self.filter_model.connect("items-changed", self._on_items_changed)
        self.selection_model = Gtk.MultiSelection(model=self.filter_model)
        self.column_view.set_model(self.selection_model)

        self._setup_factories()
        self._setup_context_menu()

        self.direction_toggle.set_active_name("response")
        self.change_filter_toggle.set_active_name("ALL")
        self.direction_toggle.connect(
            "notify::active-name", self._on_direction_changed
        )
        self.change_filter_toggle.connect(
            "notify::active-name", self._on_change_filter_changed
        )
        self.search_entry.connect("search-changed", self._on_search_changed)
        self._on_items_changed(self.filter_model, 0, 0, 0)

    def _populate_model(self):
        """Populates the list store based on the active direction (response/request)."""
        self.model.remove_all()
        headers_to_split = ["x-akamai-session-info", "content-security-policy"]

        if self._active_direction == "request":
            req_headers = (
                getattr(self.node_data, "request_headers", None) or {}
            )
            for header, value in req_headers.items():
                self.model.append(
                    HeaderItem(str(header), str(value), "UNCHANGED", "Sent Request")
                )
            return

        if self.node_data:
            if self.node_data.tls_version:
                self.model.append(
                    HeaderItem(
                        "TLS Version",
                        self.node_data.tls_version,
                        "UNCHANGED",
                        "Connection Detail",
                    )
                )
            if self.node_data.cipher_suite:
                self.model.append(
                    HeaderItem(
                        "Cipher Suite",
                        self.node_data.cipher_suite,
                        "UNCHANGED",
                        "Connection Detail",
                    )
                )

        for header, value, change_type, note in self._raw_response_headers:
            if header.lower() in headers_to_split and ";" in value:
                parts = [p.strip() for p in value.split(";") if p.strip()]
                if not parts:
                    self.model.append(
                        HeaderItem(header, "", change_type, note)
                    )
                    continue
                self.model.append(
                    HeaderItem(header, parts[0] + ";", change_type, note)
                )
                for part in parts[1:]:
                    val_str = part + (";" if not part == parts[-1] else "")
                    self.model.append(HeaderItem("", val_str, change_type, ""))
            else:
                self.model.append(HeaderItem(header, value, change_type, note))

    def _on_direction_changed(self, toggle_group, _param):
        """Switches between Response and Request headers."""
        self._active_direction = toggle_group.get_active_name() or "response"
        is_response = self._active_direction == "response"
        self.change_filter_toggle.set_visible(is_response)
        self._populate_model()
        self.filter.changed(Gtk.FilterChange.DIFFERENT)
        self._on_items_changed(self.filter_model, 0, 0, 0)

    def _on_change_filter_changed(self, toggle_group, _param):
        """Filters headers by change type."""
        self._active_change_filter = toggle_group.get_active_name() or "ALL"
        self.filter.changed(Gtk.FilterChange.DIFFERENT)

    def _on_items_changed(self, _model, _position, _removed, _added):
        """Handles the items-changed signal from the filter model."""
        if not self.filter_model.get_n_items():
            self.stack.set_visible_child_name("empty")
        else:
            self.stack.set_visible_child_name("list")

    def _filter_func(self, item, _user_data=None):
        """Filters the headers based on the search query and change type."""
        if (
            self._active_direction == "response"
            and self._active_change_filter != "ALL"
            and item.change_type != self._active_change_filter
        ):
            return False

        query = self.search_entry.get_text().lower()
        if not query:
            return True
        return (
            query in item.key.lower()
            or query in item.value.lower()
            or query in item.note.lower()
        )

    def _on_search_changed(self, _entry):
        """Handles the search-changed signal from the search entry."""
        self.filter.changed(Gtk.FilterChange.DIFFERENT)

    def _setup_factories(self):
        """Sets up the factories for the column view."""
        factory_key = Gtk.SignalListItemFactory()
        factory_key.connect("setup", self._on_factory_setup_key)
        factory_key.connect("bind", self._on_factory_bind_key)
        self.column_key.set_factory(factory_key)

        factory_value = Gtk.SignalListItemFactory()
        factory_value.connect("setup", self._on_factory_setup_value)
        factory_value.connect("bind", self._on_factory_bind_value)
        self.column_value.set_factory(factory_value)

        factory_note = Gtk.SignalListItemFactory()
        factory_note.connect("setup", self._on_factory_setup_note)
        factory_note.connect("bind", self._on_factory_bind_note)
        self.column_note.set_factory(factory_note)

    def _on_factory_setup_key(self, _factory, item):
        """Sets up the widget for the key column."""
        builder = Gtk.Builder.new_from_resource(
            "/com/github/mclellac/CacheFlow/ui/column_item_key.ui"
        )
        box = builder.get_object("box")
        box._label = builder.get_object("label")

        gesture = Gtk.GestureClick()
        gesture.connect("released", self._on_header_clicked)
        box.add_controller(gesture)

        item.set_child(box)

    def _on_factory_bind_key(self, _factory, item):
        """Binds the data to the widget for the key column."""
        header_item = item.get_item()
        box = item.get_child()
        label = box._label
        escaped_key = GLib.markup_escape_text(header_item.key)
        label.set_markup(f"<b>{escaped_key}</b>")
        box._header_key = header_item.key

    def _on_factory_setup_value(self, _factory, item):
        """Sets up the widget for the value column."""
        builder = Gtk.Builder()
        builder.add_from_resource(
            "/com/github/mclellac/CacheFlow/ui/column_item_label.ui"
        )
        label = builder.get_object("label")
        item.set_child(label)

    def _on_factory_bind_value(self, _factory, item):
        """Binds the data to the widget for the value column."""
        header_item = item.get_item()
        label = item.get_child()
        label.set_text(header_item.value)

        attrs = Pango.AttrList()
        change_type = header_item.change_type

        color = None
        if self.node_data:
            if change_type == "ADDED":
                color = self.node_data.added_text_color
            elif change_type == "REMOVED":
                color = self.node_data.removed_text_color
            elif change_type == "MODIFIED":
                color = self.node_data.modified_text_color
            # elif change_type == "UNCHANGED":
            #    color = self.node_data.text_color
            #    User Request: Do not use custom text color for unchanged items in dialogs.
            #    Let the theme handle the default text color.
            pass

        if color:
            rgba = Gdk.RGBA()
            if rgba.parse(color):
                attrs.insert(
                    Pango.attr_foreground_new(
                        int(rgba.red * 65535),
                        int(rgba.green * 65535),
                        int(rgba.blue * 65535),
                    )
                )

        if change_type in ["ADDED", "REMOVED", "MODIFIED"]:
            attrs.insert(Pango.attr_weight_new(Pango.Weight.BOLD))
        else:
            attrs.insert(Pango.attr_weight_new(Pango.Weight.NORMAL))

        label.set_attributes(attrs)

    def _on_factory_setup_note(self, _factory, item):
        """Sets up the widget for the note column."""
        builder = Gtk.Builder()
        builder.add_from_resource(
            "/com/github/mclellac/CacheFlow/ui/column_item_label.ui"
        )
        label = builder.get_object("label")
        label.add_css_class("dim-label")
        item.set_child(label)

    def _on_factory_bind_note(self, _factory, item):
        """Binds the data to the widget for the note column."""
        header_item = item.get_item()
        label = item.get_child()
        label.set_text(header_item.note)

    def _setup_context_menu(self):
        """Sets up the context menu for the header list."""
        copy_action = Gio.SimpleAction.new("copy_selection", None)
        copy_action.connect("activate", self._on_copy_activated)

        action_group = Gio.SimpleActionGroup()
        action_group.add_action(copy_action)
        self.insert_action_group("dialog", action_group)

        menu_model = Gio.Menu()
        menu_model.append("Copy", "dialog.copy_selection")

        self.popover = Gtk.PopoverMenu.new_from_model(menu_model)
        self.popover.set_parent(self.column_view)

        click_controller = Gtk.GestureClick.new()
        click_controller.set_button(Gdk.BUTTON_SECONDARY)
        click_controller.connect("pressed", self._on_right_click)
        self.column_view.add_controller(click_controller)

        key_controller = Gtk.EventControllerKey.new()
        key_controller.connect("key-pressed", self._on_key_pressed)
        self.column_view.add_controller(key_controller)

    def _on_right_click(self, _gesture, _n_press, x, y):
        """Handles the right-click event on the header list."""
        self.popover.set_pointing_to(Gdk.Rectangle(int(x), int(y), 1, 1))
        self.popover.popup()

    def _on_key_pressed(self, _controller, keyval, _keycode, state):
        """Handles the key-pressed event on the header list."""
        if (state & Gdk.ModifierType.CONTROL_MASK) and keyval == Gdk.KEY_c:
            self.activate_action("dialog.copy_selection", None)
            return True
        return False

    def _on_header_clicked(self, gesture, _n_press, _x, _y):
        """Handles clicks on the header key."""
        box = gesture.get_widget()
        header_key = getattr(box, "_header_key", None)
        if header_key:
            ui_utils.show_header_popover(box, header_key)

    def _on_analyze_clicked(self, _button):
        """Handles the clicked signal from the analyze button."""
        self.emit("analyze-clicked")

    def _copy_lines_to_clipboard(self, lines):
        """Copies header lines to the clipboard and displays a toast.

        Args:
            lines: List of formatted header strings to copy.
        """
        if not lines:
            return
        text_to_copy = "\n".join(lines)
        self._clipboard_provider = Gdk.ContentProvider.new_for_value(
            text_to_copy
        )
        clipboard = self.get_clipboard()
        clipboard.set_content(self._clipboard_provider)
        count = len(lines)
        self.toast_overlay.add_toast(
            Adw.Toast.new(
                f"Copied {count} header{'s' if count != 1 else ''} to clipboard."
            )
        )

    def _on_copy_all_clicked(self, _button):
        """Copies all currently visible (filtered) headers to the clipboard."""
        lines = []
        n_items = self.filter_model.get_n_items()
        for i in range(n_items):
            item = self.filter_model.get_item(i)
            if item and item.key:
                lines.append(f"{item.key}: {item.value}")
            elif item and item.value:
                lines.append(item.value)
        self._copy_lines_to_clipboard(lines)

    def _on_copy_activated(self, _action, _param):
        """Handles the copy action."""
        log.debug("Copy action activated.")
        selection = self.selection_model.get_selection()
        if selection.is_empty():
            log.debug("No rows selected, nothing to copy.")
            return

        clipboard_text = []

        n_items = self.filter_model.get_n_items()
        for i in range(n_items):
            if self.selection_model.is_selected(i):
                item = self.filter_model.get_item(i)
                if item and item.key:
                    clipboard_text.append(f"{item.key}: {item.value}")
                elif item and item.value:
                    clipboard_text.append(item.value)

        self._copy_lines_to_clipboard(clipboard_text)
