"""
This module defines the main application window, managing the UI and
coordinating inspection tasks.
"""

import json
import logging
from typing import List

from gi.repository import Gtk, Adw, Gio, GLib, GObject

from ..nodegraph.node_graph import NodeGraph  # pylint: disable=unused-import
from .header_dialog import HeaderDialog
from .cookie_dialog import CookieDialog
from ..node_data import NodeData
from ..analysis.analyzer import HeaderAnalyzer
from ..analysis.analysis_dialog import HeaderAnalysisDialog
from ..engine.inspection_controller import InspectionController
from ..config.config_manager import ConfigManager
from .error_handler import get_user_friendly_error

log = logging.getLogger(__name__)


@Gtk.Template(resource_path="/com/github/mclellac/CacheFlow/ui/main.ui")
class Window(Adw.ApplicationWindow):
    """The main application window."""

    __gtype_name__ = "Window"

    window_title = Gtk.Template.Child()
    path_entry = Gtk.Template.Child()
    env_label = Gtk.Template.Child()
    inspect_button = Gtk.Template.Child()
    cancel_button = Gtk.Template.Child()
    node_graph = Gtk.Template.Child()
    spinner = Gtk.Template.Child()
    config_switcher = Gtk.Template.Child()
    content_stack = Gtk.Template.Child()
    toast_overlay = Gtk.Template.Child()
    animation_switch = Gtk.Template.Child()
    labels_switch = Gtk.Template.Child()
    all_nodes_switch = Gtk.Template.Child()
    status_page = Gtk.Template.Child()
    status_action_btn = Gtk.Template.Child()
    search_button = Gtk.Template.Child()
    search_bar = Gtk.Template.Child()
    search_entry = Gtk.Template.Child()

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        log.debug("Main window initialized.")
        self.settings = Gio.Settings.new("com.github.mclellac.CacheFlow")
        self.config_manager = ConfigManager(self.settings)
        self.win_action_group = None
        self.config_model = None
        self.config_ids = []
        self._config_switcher_handler_id = None
        self._inspection_in_progress = False
        self.analyzer = HeaderAnalyzer()
        self.controller = InspectionController(
            on_success=self.on_inspection_succeeded,
            on_error=self.on_inspection_failed,
        )

        self.setup_actions()
        self._config_switcher_handler_id = self.config_switcher.connect(
            "notify::selected", self.on_config_selected
        )
        self.setup_config_switcher()
        self.setup_window_size()

        self.inspect_button.connect("clicked", self.on_inspect_clicked)
        self.cancel_button.connect("clicked", self.on_cancel_clicked)
        self.path_entry.connect("activate", self.on_inspect_clicked)
        self.path_entry.set_text(self.settings.get_string("test-path"))

        self.connect("close-request", self.on_close_request)
        self.node_graph.connect(
            "node-double-clicked", self._on_node_double_clicked
        )
        self.node_graph.connect(
            "compare-requested", self._on_compare_requested
        )
        self.all_nodes_switch.connect(
            "notify::active", self.on_show_all_nodes_toggled
        )
        self.labels_switch.connect(
            "notify::active", self.on_show_labels_toggled
        )
        self.animation_switch.connect(
            "notify::active", self.on_show_animation_toggled
        )
        self.status_action_btn.connect("clicked", self.on_status_action_clicked)

        self.search_button.bind_property(
            "active",
            self.search_bar,
            "search-mode-enabled",
            GObject.BindingFlags.BIDIRECTIONAL,
        )
        self.search_entry.connect("search-changed", self.on_search_changed)

        # Listen for setting changes (e.g. from Preferences) to refresh switcher
        self.settings.connect(
            "changed::configurations", self.on_configurations_changed
        )

    def setup_window_size(self):
        """Restores the window size and maximized state from settings."""
        width = self.settings.get_int("window-width")
        height = self.settings.get_int("window-height")

        if width > 0 and height > 0:
            self.set_default_size(width, height)

        if self.settings.get_boolean("window-maximized"):
            self.maximize()

    def on_close_request(self, _window):
        """Saves window size and maximized state before closing.

        Args:
            _window: The window that emitted the signal.
        """
        is_maximized = self.is_maximized()
        self.settings.set_boolean("window-maximized", is_maximized)
        if not is_maximized:
            self.settings.set_int("window-width", self.get_width())
            self.settings.set_int("window-height", self.get_height())
        return False

    def _on_header_window_close(self, win):
        """Saves the header dialog size before it closes.

        Args:
            win: The HeaderDialog that emitted the signal.
        """
        width = win.get_width()
        height = win.get_height()
        if width > 0 and height > 0:
            self.settings.set_int("header-dialog-width", width)
            self.settings.set_int("header-dialog-height", height)

    def _on_node_double_clicked(self, _, node):
        """Handles the node-double-clicked signal from the NodeGraph.

        Args:
            _: The NodeGraph that emitted the signal.
            node: The node that was double-clicked.
        """
        win = HeaderDialog(
            headers=node.get_property("headers"),
            heading=node.get_property("name"),
            node_data=node,
            application=self.get_application(),
        )
        width = self.settings.get_int("header-dialog-width")
        height = self.settings.get_int("header-dialog-height")
        if width > 0 and height > 0:
            win.set_default_size(width, height)

        win.connect("close-request", self._on_header_window_close)
        win.connect("analyze-clicked", self._on_analyze_clicked, node)
        win.present()

    def _on_analyze_clicked(self, header_dialog, node_data):
        """Handles the analyze-clicked signal from the HeaderDialog.

        Args:
            header_dialog: The HeaderDialog that emitted the signal.
            node_data: The data for the node being analyzed.
        """
        self._on_analyze_requested(node_data, header_dialog)

    def _on_compare_requested(self, _, node_a, node_b):
        """Handles the compare-requested signal.

        Args:
            _: The NodeGraph that emitted the signal.
            node_a: The first node (Source).
            node_b: The second node (Target).
        """
        # We treat node_b as 'current' (Target) and node_a as 'upstream' (Source/Baseline)
        self._on_analyze_requested(node_b, self, upstream_node=node_a)

    def _on_analyze_requested(self, node_data, parent_win, upstream_node=None):
        """Creates and presents the HeaderAnalysisDialog.

        Args:
            node_data: The data for the node being analyzed.
            parent_win: The parent window for the dialog.
            upstream_node: Optional specific upstream node to compare against.
        """
        current_layer = {
            "name": node_data.name,
            "headers": {k: v for k, v, _, _ in node_data.headers},
        }

        if upstream_node:
            upstream_layer = {
                "name": upstream_node.name,
                "headers": {k: v for k, v, _, _ in upstream_node.headers},
            }
        else:
            # Upstream layer is now attached to node_data
            upstream_layer = node_data.upstream_layer

        dialog = HeaderAnalysisDialog(current_layer, upstream_layer)
        dialog.present(parent_win)

    def setup_actions(self):
        """Sets up window-scope actions."""
        self.win_action_group = Gio.SimpleActionGroup()
        self.insert_action_group("win", self.win_action_group)

        self.add_action("inspect", self.on_inspect_clicked)
        self.add_action("cookies", self.on_cookies_clicked)
        self.add_action("export-graph", self.on_export_graph_action)
        self.add_action("import-har", self.on_import_har_action)
        self.add_action("reset-layout", self.on_reset_layout_action)
        self.add_action("zoom-in", self.on_zoom_in_action)
        self.add_action("zoom-out", self.on_zoom_out_action)
        self.add_action("zoom-fit", self.on_zoom_fit_action)

    def on_export_graph_action(self, _action, _param):
        """Triggers the export graph dialog.

        Args:
            _action: The action that emitted the signal.
            _param: The parameter for the action.
        """
        self.node_graph.show_export_dialog()

    def on_import_har_action(self, _action, _param):
        """Triggers the import HAR dialog.

        Args:
            _action: The action that emitted the signal.
            _param: The parameter for the action.
        """
        from ..export.exporters import GraphExporter

        exporter = GraphExporter(self, lambda x: None)
        exporter.import_har(self.import_har_file)

    def import_har_file(self, filepath: str):
        """Imports a HAR file and updates the graph.

        Args:
            filepath: The path to the HAR file.
        """
        try:
            with open(filepath, "r", encoding="utf-8") as f:
                har_data = json.load(f)

            log_data = har_data.get("log", {})
            entries = log_data.get("entries", [])

            if not entries:
                self.show_error_dialog(
                    "Import Error", "HAR file contains no entries."
                )
                return

            results = []
            for entry in entries:
                req = entry.get("request", {})
                res = entry.get("response", {})
                timings = entry.get("timings", {})

                # Try to extract layer info if present (from CacheFlow export)
                layer_name = entry.get("_layerName", req.get("url"))
                layer_type = entry.get("_layerType", "Unknown")
                provider = entry.get("_provider", "")

                # Headers to dict
                headers_dict = {
                    h["name"]: h["value"] for h in res.get("headers", [])
                }
                request_headers_dict = {
                    h["name"]: h["value"] for h in req.get("headers", [])
                }

                result = {
                    "name": layer_name,
                    "layer_type": layer_type,
                    "provider": provider,
                    "url": req.get("url"),
                    "method": req.get("method"),
                    "status_code": res.get("status"),
                    "latency": entry.get("time", 0) or timings.get("wait", 0),
                    "headers": headers_dict,
                    "request_headers": request_headers_dict,
                    "siblings": [],  # HAR entries are linear usually
                    "sent_host_header": request_headers_dict.get("Host")
                    or request_headers_dict.get("host"),
                    "cookies": [],  # Could extract
                }
                results.append(result)

            # Process using controller
            processed_nodes = self.controller.process_results(results)
            self.on_inspection_succeeded(processed_nodes)
            self.show_toast(f"Imported {len(entries)} hops from HAR.")

        except Exception as e:  # pylint: disable=broad-exception-caught
            log.exception("Failed to import HAR.")
            self.show_error_dialog("Import Error", str(e))

    def on_reset_layout_action(self, _action, _param):
        """Resets the node graph layout.

        Args:
            _action: The action that emitted the signal.
            _param: The parameter for the action.
        """
        self.node_graph.reset_layout()

    def on_zoom_in_action(self, _action, _param):
        """Zooms in on the node graph.

        Args:
            _action: The action that emitted the signal.
            _param: The parameter for the action.
        """
        self.node_graph.zoom_in()

    def on_zoom_out_action(self, _action, _param):
        """Zooms out on the node graph.

        Args:
            _action: The action that emitted the signal.
            _param: The parameter for the action.
        """
        self.node_graph.zoom_out()

    def on_zoom_fit_action(self, _action, _param):
        """Fits the node graph to the visible viewport.

        Args:
            _action: The action that emitted the signal.
            _param: The parameter for the action.
        """
        self.node_graph.zoom_fit()

    def add_action(self, name, callback):
        """Adds an action to the window's action group.

        Args:
            name: The name of the action.
            callback: The callback function for the action.
        """
        action = Gio.SimpleAction.new(name, None)
        action.connect("activate", callback)
        self.win_action_group.add_action(action)

    def setup_config_switcher(self):
        """Sets up the configuration switcher dropdown."""
        if self._config_switcher_handler_id is not None:
            self.config_switcher.handler_block(self._config_switcher_handler_id)
        try:
            configs = self.config_manager.get_configurations()
            self.config_ids = [c["id"] for c in configs]
            names = [c["name"] for c in configs]

            self.config_model = Gtk.StringList.new(names)
            self.config_switcher.set_model(self.config_model)

            active_id = self.settings.get_string("active-config-id")
            if active_id in self.config_ids:
                idx = self.config_ids.index(active_id)
                self.config_switcher.set_selected(idx)
            elif configs:
                self.config_switcher.set_selected(0)
                self.settings.set_string("active-config-id", configs[0]["id"])
                active_id = configs[0]["id"]

            self.update_env_label(active_id)
            self._update_status_page()
        finally:
            if self._config_switcher_handler_id is not None:
                self.config_switcher.handler_unblock(
                    self._config_switcher_handler_id
                )

    def on_configurations_changed(self, _settings, _key):
        """Callback for when configurations change in GSettings.

        Args:
            _settings: The GSettings object.
            _key: The key that changed.
        """
        self.setup_config_switcher()

    def on_config_selected(self, dropdown, _):
        """Callback for when the configuration selection changes.

        Args:
            dropdown: The dropdown that emitted the signal.
            _: The parameter for the signal.
        """
        idx = dropdown.get_selected()
        if idx < 0 or idx >= len(self.config_ids):
            return

        new_id = self.config_ids[idx]
        self.settings.set_string("active-config-id", new_id)
        self.node_graph.set_data([])
        self.window_title.set_subtitle("")
        self.content_stack.set_visible_child_name("empty")
        self.update_env_label(new_id)

    def update_env_label(self, config_id):
        """Updates the environment label with the entry point.

        Args:
            config_id: The ID of the current configuration.
        """
        config = self.config_manager.get_configuration(config_id)
        if config:
            self.env_label.set_text(
                config.get("entry_point", "No Host Configured")
            )
        else:
            self.env_label.set_text("No Host Configured")

    def _update_status_page(self):
        """Updates the status page based on configuration state."""
        has_config = len(self.config_ids) > 0
        if not has_config:
            self.status_page.set_title("No Configuration")
            self.status_page.set_description(
                "Create a domain configuration to get started."
            )
            self.status_action_btn.set_visible(True)
        else:
            self.status_page.set_title("Ready to Inspect")
            self.status_page.set_description(
                "Enter a URL path and click Inspect to visualize the cache flow."
            )
            self.status_action_btn.set_visible(False)

    def on_status_action_clicked(self, _btn):
        """Callback for the status action button."""
        self.activate_action("app.preferences", None)

    def on_cancel_clicked(self, *_):
        """Cancels the currently running inspection.

        Args:
            *_: The arguments for the signal.
        """
        if not self._inspection_in_progress:
            return
        log.info("Cancelling active inspection.")
        self.controller.cancel()
        self.set_inspection_in_progress(False)
        self.show_toast("Inspection cancelled.")

    def on_inspect_clicked(self, *_):
        """Callback for the inspect button.

        Args:
            *_: The arguments for the signal.
        """
        if self._inspection_in_progress:
            return
        log.info("Inspect button clicked.")
        path = self.path_entry.get_text().strip()
        if not path:
            path = "/"
        elif not path.startswith("/"):
            path = f"/{path}"
        self.path_entry.set_text(path)
        self.set_inspection_in_progress(True)

        self.settings.set_string("test-path", path)

        active_id = self.settings.get_string("active-config-id")
        config_data = self.config_manager.get_configuration(active_id)

        if not config_data or not config_data.get("layers"):
            self.show_error_dialog(
                "Configuration Error",
                "No layers configured for current domain.",
            )
            self.set_inspection_in_progress(False)
            return

        layers_config = config_data.get("layers", [])

        config = {
            "layers": layers_config,
            "entry_point": config_data.get("entry_point", ""),
            "user_agent": self.settings.get_string("user-agent"),
            "dns_servers": self.settings.get_string("dns-servers"),
            "verify_ssl": self.settings.get_boolean("verify-ssl"),
        }

        self.controller.start_inspection(config, path)

    def on_inspection_succeeded(self, processed_nodes: List[NodeData]) -> bool:
        """Callback for when an inspection succeeds.

        Args:
            processed_nodes: A list of NodeData objects from the inspection.

        Returns:
            GLib.SOURCE_REMOVE to remove the idle source.
        """
        log.debug("Inspection succeeded, displaying results.")

        if not processed_nodes:
            self.node_graph.set_data([])
            self.window_title.set_subtitle("")
            self.content_stack.set_visible_child_name("empty")
        else:
            self.node_graph.set_data(processed_nodes)
            self._update_inspection_summary(processed_nodes)
            self.content_stack.set_visible_child_name("graph")

        self.set_inspection_in_progress(False)
        return GLib.SOURCE_REMOVE

    def _update_inspection_summary(self, processed_nodes: List[Any]) -> None:
        """Updates the header bar subtitle with a concise inspection summary.

        Args:
            processed_nodes: The list of layer node lists from the inspection.
        """
        active_nodes = []
        for layer in processed_nodes:
            if isinstance(layer, list):
                for node in layer:
                    if getattr(node, "is_active", True):
                        active_nodes.append(node)
            else:
                active_nodes.append(layer)

        if not active_nodes:
            self.window_title.set_subtitle("")
            return

        total_latency = sum(getattr(n, "latency", 0.0) or 0.0 for n in active_nodes)
        edge_status = getattr(active_nodes[0], "status_code", 0) or 0
        parts = [f"{len(active_nodes)} layer{'s' if len(active_nodes) != 1 else ''}"]
        if edge_status:
            parts.append(f"HTTP {edge_status}")
        if total_latency > 0:
            parts.append(f"{total_latency:.0f} ms")
        self.window_title.set_subtitle(" · ".join(parts))

    def on_cookies_clicked(self, _action, _param):
        """Callback for the cookies action."""
        layers = self.node_graph.get_data()
        dialog = CookieDialog(layers=layers)
        dialog.present(self)

    def on_show_all_nodes_toggled(self, switch, _pspec):
        """Callback for when the show all nodes switch is toggled.

        Args:
            switch: The switch that emitted the signal.
            _pspec: The param spec.
        """
        is_active = switch.get_active()
        self.node_graph.set_show_all_nodes(is_active)

    def on_show_labels_toggled(self, switch, _pspec):
        """Callback for when the show labels switch is toggled.

        Args:
            switch: The switch that emitted the signal.
            _pspec: The param spec.
        """
        is_active = switch.get_active()
        self.node_graph.set_show_connection_labels(is_active)

    def on_show_animation_toggled(self, switch, _pspec):
        """Callback for when the show animation switch is toggled.

        Args:
            switch: The switch that emitted the signal.
            _pspec: The param spec.
        """
        is_active = switch.get_active()
        self.node_graph.set_animation_enabled(is_active)

    def on_search_changed(self, entry):
        """Callback for when the search entry text changes.

        Args:
            entry: The search entry widget.
        """
        query = entry.get_text()
        self.node_graph.set_search_query(query)

    def on_inspection_failed(self, exception: Exception) -> bool:
        """Callback for when an inspection fails.

        Args:
            exception: The exception that occurred.

        Returns:
            GLib.SOURCE_REMOVE to remove the idle source.
        """
        log.error("Inspection task failed: %s", exception)
        title, message = get_user_friendly_error(exception)
        self.show_error_dialog(title, message)
        self.set_inspection_in_progress(False)
        return GLib.SOURCE_REMOVE

    def set_inspection_in_progress(self, in_progress):
        """Toggles the UI state during an inspection.

        Args:
            in_progress: Whether an inspection is in progress.
        """
        self._inspection_in_progress = in_progress
        self.inspect_button.set_sensitive(not in_progress)
        self.spinner.set_visible(in_progress)
        self.cancel_button.set_visible(in_progress)

    def show_error_dialog(self, primary_text, secondary_text):
        """Displays an error dialog.

        Args:
            primary_text: The primary text for the dialog.
            secondary_text: The secondary text for the dialog.
        """
        dialog = Adw.AlertDialog.new(primary_text, secondary_text)
        dialog.add_response("ok", "OK")
        dialog.set_default_response("ok")
        dialog.set_close_response("ok")
        dialog.present(self)

    def show_toast(self, message: str) -> None:
        """Displays a toast notification.

        Args:
            message: The message to display in the toast.
        """
        toast = Adw.Toast.new(message)
        self.toast_overlay.add_toast(toast)
