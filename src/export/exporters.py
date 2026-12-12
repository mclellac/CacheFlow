"""
This module handles data export and import functionality.
"""

import logging
from typing import Callable, List, Any, Optional, Union, Dict

import yaml
from gi.repository import Gio, GLib, Gtk, GObject

log = logging.getLogger(__name__)


# pylint: disable=too-few-public-methods
class BaseExporter(GObject.Object):
    """Base class for handling file chooser dialogs."""

    def __init__(self, parent_window: Gtk.Widget):
        """Initialize the BaseExporter.

        Args:
            parent_window: Parent window or dialog widget.
        """
        super().__init__()
        self.parent = parent_window

    def _resolve_parent_window(self) -> Optional[Gtk.Window]:
        """Resolve the top-level Gtk.Window for presenting a Gtk.FileDialog."""
        if isinstance(self.parent, Gtk.Window):
            return self.parent
        root = self.parent.get_root() if hasattr(self.parent, "get_root") else None
        return root if isinstance(root, Gtk.Window) else None

    def show_dialog(
        self,
        title: str,
        action: Gtk.FileChooserAction,
        filters: List[Gtk.FileFilter],
        callback: Callable[[str], None],
        default_filename: Optional[str] = None,
    ) -> None:
        """Shows a modern Gtk.FileDialog for opening or saving a file.

        Args:
            title: Dialog title.
            action: Gtk.FileChooserAction.OPEN or SAVE.
            filters: List of Gtk.FileFilter instances.
            callback: Callback invoked with the selected file path.
            default_filename: Optional suggested filename for save dialogs.
        """
        dialog = Gtk.FileDialog(title=title, modal=True)

        if filters:
            filter_store = Gio.ListStore.new(Gtk.FileFilter)
            for file_filter in filters:
                filter_store.append(file_filter)
            dialog.set_filters(filter_store)
            dialog.set_default_filter(filters[0])

        parent_win = self._resolve_parent_window()

        if action == Gtk.FileChooserAction.SAVE:
            if default_filename:
                dialog.set_initial_name(default_filename)

            def on_save_finish(
                dlg: Gtk.FileDialog, result: Gio.AsyncResult
            ) -> None:
                try:
                    file_obj = dlg.save_finish(result)
                    if file_obj and (filepath := file_obj.get_path()):
                        callback(filepath)
                except GLib.Error as err:
                    if not err.matches(
                        Gtk.dialog_error_quark(), Gtk.DialogError.DISMISSED
                    ):
                        log.error("File save dialog error: %s", err)

            dialog.save(parent_win, None, on_save_finish)
        else:
            def on_open_finish(
                dlg: Gtk.FileDialog, result: Gio.AsyncResult
            ) -> None:
                try:
                    file_obj = dlg.open_finish(result)
                    if file_obj and (filepath := file_obj.get_path()):
                        callback(filepath)
                except GLib.Error as err:
                    if not err.matches(
                        Gtk.dialog_error_quark(), Gtk.DialogError.DISMISSED
                    ):
                        log.error("File open dialog error: %s", err)

            dialog.open(parent_win, None, on_open_finish)


class ConfigExporter(BaseExporter):
    """Handles configuration export and import."""

    def export_config(
        self,
        data: Any,
        default_filename: str = "config.yaml",
        on_success: Optional[Callable[[str], None]] = None,
    ) -> None:
        """Exports configuration data to a YAML file."""
        filter_yaml = Gtk.FileFilter()
        filter_yaml.set_name("YAML files")
        filter_yaml.add_pattern("*.yaml")
        filter_yaml.add_pattern("*.yml")

        def on_file_selected(filepath: str) -> None:
            try:
                with open(filepath, "w", encoding="utf-8") as f:
                    yaml.dump(data, f, sort_keys=False)
                log.info("Configuration exported to %s", filepath)
                if on_success:
                    on_success(filepath)
            except Exception as e:  # pylint: disable=broad-exception-caught
                log.error("Failed to export configuration: %s", e)

        self.show_dialog(
            "Export Configuration",
            Gtk.FileChooserAction.SAVE,
            [filter_yaml],
            on_file_selected,
            default_filename,
        )

    def import_config(
        self, on_success: Callable[[Union[List[Any], Dict[str, Any]]], None]
    ) -> None:
        """Imports configuration data from a YAML file."""
        filter_yaml = Gtk.FileFilter()
        filter_yaml.set_name("YAML files")
        filter_yaml.add_pattern("*.yaml")
        filter_yaml.add_pattern("*.yml")

        def on_file_selected(filepath: str) -> None:
            try:
                with open(filepath, "r", encoding="utf-8") as f:
                    data = yaml.safe_load(f)

                if not isinstance(data, (list, dict)):
                    raise ValueError(
                        "Imported data must be a list or a dictionary."
                    )

                if isinstance(data, list):
                    # Validate that items are dictionaries (basic check)
                    for item in data:
                        if not isinstance(item, dict):
                            raise ValueError(
                                "Imported list contains non-dictionary items."
                            )

                log.info("Configuration imported from %s", filepath)
                on_success(data)
            except Exception as e:  # pylint: disable=broad-exception-caught
                log.error("Failed to import configuration: %s", e)

        self.show_dialog(
            "Import Configuration",
            Gtk.FileChooserAction.OPEN,
            [filter_yaml],
            on_file_selected,
        )


class GraphExporter(BaseExporter):
    """Handles graph export."""

    def __init__(
        self, parent_window: Gtk.Window, export_callback: Callable[[str], None]
    ):
        super().__init__(parent_window)
        self.export_callback = export_callback

    def import_har(self, on_success: Callable[[str], None]) -> None:
        """Shows dialog to import HAR file."""
        filter_har = Gtk.FileFilter()
        filter_har.set_name("HTTP Archive (HAR)")
        filter_har.add_pattern("*.har")

        def on_file_selected(filepath: str) -> None:
            if on_success:
                on_success(filepath)

        self.show_dialog(
            "Import HAR",
            Gtk.FileChooserAction.OPEN,
            [filter_har],
            on_file_selected,
        )

    def export_graph(self) -> None:
        """Shows dialog to export graph."""
        filter_png = Gtk.FileFilter()
        filter_png.set_name("PNG Image")
        filter_png.add_pattern("*.png")

        filter_svg = Gtk.FileFilter()
        filter_svg.set_name("SVG Image")
        filter_svg.add_pattern("*.svg")

        filter_txt = Gtk.FileFilter()
        filter_txt.set_name("Text File")
        filter_txt.add_pattern("*.txt")

        filter_har = Gtk.FileFilter()
        filter_har.set_name("HTTP Archive (HAR)")
        filter_har.add_pattern("*.har")

        self.show_dialog(
            "Export Graph",
            Gtk.FileChooserAction.SAVE,
            [filter_png, filter_svg, filter_txt, filter_har],
            self.export_callback,
            "graph.png",
        )
