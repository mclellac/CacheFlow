"""
This module handles the application preferences, including the PreferencesWindow
and configuration management via GSettings.
"""

import ipaddress
import logging
from typing import Optional, List, Dict, Any, Union

from gi.repository import Gtk, Adw, Gio, GObject, Gdk, GLib, Pango

from .layer_widgets import LayerRow
from ..export.exporters import ConfigExporter
from ..config.config_manager import ConfigManager

log = logging.getLogger(__name__)


def setting_to_rgba(
    variant: Optional[GLib.Variant], _user_data: Any = None
) -> GObject.Value:
    """Maps a GSettings GVariant(string) to a GObject.Value(Gdk.RGBA)."""
    rgba = Gdk.RGBA()
    if variant:
        rgba_string = variant.get_string()
        if rgba_string and rgba.parse(rgba_string):
            log.debug("Mapping GSettings string '%s' to Gdk.RGBA.", rgba_string)
            return GObject.Value(Gdk.RGBA, rgba)

    log.warning(
        "Failed to parse GSettings color string '%s'. Using default.",
        variant.get_string() if variant else "None",
    )
    rgba.parse("rgba(0,0,0,0)")
    return GObject.Value(Gdk.RGBA, rgba)


def rgba_to_setting(
    gdk_rgba: Optional[Gdk.RGBA], _user_data: Any = None
) -> Optional[GLib.Variant]:
    """
    Maps a Gdk.RGBA from the widget to a GVariant(string).
    Returning None tells the binding to NOT update the setting.
    """
    if gdk_rgba:
        log.debug("Mapping Gdk.RGBA '%s' to GSettings string.", gdk_rgba.to_string())
        return GLib.Variant("s", gdk_rgba.to_string())
    log.debug("Widget provided a None RGBA. No setting will be saved.")
    return None


@Gtk.Template(resource_path="/com/github/mclellac/CacheFlow/ui/add_config_dialog.ui")
class AddConfigDialog(Adw.Dialog):
    """Dialog to add a new domain configuration."""

    __gtype_name__ = "AddConfigDialog"

    domain_name_entry = Gtk.Template.Child()
    add_btn = Gtk.Template.Child()
    cancel_btn = Gtk.Template.Child()

    def __init__(self, on_add_callback: Any):
        """Initialize the AddConfigDialog.

        Args:
            on_add_callback: Callback invoked with the entered domain name.
        """
        super().__init__()
        self.on_add = on_add_callback
        self.add_btn.connect("clicked", self.on_add_clicked)
        self.domain_name_entry.connect("entry-activated", self.on_add_clicked)
        self.cancel_btn.connect("clicked", lambda *_: self.close())

    def on_add_clicked(self, _widget: Gtk.Widget) -> None:
        """Callback when Add is clicked or Enter is pressed."""
        domain = self.domain_name_entry.get_text().strip()
        if domain:
            self.on_add(domain)
            self.close()


@Gtk.Template(resource_path="/com/github/mclellac/CacheFlow/ui/preferences.ui")
class PreferencesWindow(Adw.PreferencesDialog):
    """Dialog for managing application preferences and layer configurations."""

    __gtype_name__ = "PreferencesWindow"

    theme_toggle_group = Gtk.Template.Child()
    ssl_row = Gtk.Template.Child()
    user_agent_row = Gtk.Template.Child()
    dns_row = Gtk.Template.Child()
    font_button = Gtk.Template.Child()

    config_selector = Gtk.Template.Child()
    add_config_btn = Gtk.Template.Child()
    delete_config_btn = Gtk.Template.Child()

    domain_name_row = Gtk.Template.Child()

    # New groups
    group_cdn = Gtk.Template.Child()
    group_lb = Gtk.Template.Child()
    group_proxy = Gtk.Template.Child()
    group_app = Gtk.Template.Child()

    export_row = Gtk.Template.Child()
    import_row = Gtk.Template.Child()

    def __init__(self, **kwargs: Any):
        """Initialize the preferences dialog."""
        super().__init__(**kwargs)
        log.debug("PreferencesWindow initializing.")
        self.settings = Gio.Settings.new("com.github.mclellac.CacheFlow")
        self.config_manager = ConfigManager(self.settings)
        self.exporter = ConfigExporter(self)
        self._layer_rows: List[LayerRow] = []
        self._loading = True
        self.current_config_id: Optional[str] = None
        self.config_ids: List[str] = []

        self.settings.bind(
            "user-agent",
            self.user_agent_row,
            "text",
            Gio.SettingsBindFlags.DEFAULT,
        )
        self.dns_row.set_text(self.settings.get_string("dns-servers"))
        self.dns_row.connect("apply", self.on_dns_apply)
        self.settings.bind(
            "verify-ssl", self.ssl_row, "active", Gio.SettingsBindFlags.DEFAULT
        )

        self.load_theme()
        self.theme_toggle_group.connect(
            "notify::active-name", self.on_theme_changed
        )

        node_font = self.settings.get_string("node-font")
        if node_font:
            self.font_button.set_font_desc(
                Pango.FontDescription.from_string(node_font)
            )
        self.font_button.connect("notify::font-desc", self.on_font_set)

        # Setup Config Selector
        self.config_model = Gtk.StringList()
        self.config_selector.set_model(self.config_model)
        self.config_selector.connect("notify::selected", self.on_config_selected)

        self.add_config_btn.connect("clicked", self.on_add_config)
        self.delete_config_btn.connect("clicked", self.on_delete_config)

        self.domain_name_row.connect("notify::text", self.on_details_changed)

        # Add buttons are deprecated in strict architecture
        # self.add_cdn_row.connect("activated", lambda *_: self.add_layer("CDN"))
        # self.add_lb_row.connect("activated", lambda *_: self.add_layer("Load Balancer"))
        # self.add_proxy_row.connect(
        #     "activated", lambda *_: self.add_layer("Cache Proxy")
        # )
        # self.add_app_row.connect(
        #     "activated", lambda *_: self.add_layer("Application Backend")
        # )

        self.export_row.connect("activated", self.do_export_config)
        self.import_row.connect("activated", self.do_import_config)

        self.refresh_config_list()
        self._loading = False

        self.connect(
            "closed",
            lambda _dlg: log.debug("PreferencesWindow closed."),
        )

    def load_theme(self) -> None:
        """Loads the current theme setting."""
        log.debug("Loading and applying theme preference.")
        theme = self.settings.get_string("theme")
        if theme in ("system", "light", "dark"):
            self.theme_toggle_group.set_active_name(theme)
        else:
            self.theme_toggle_group.set_active_name("system")

    def on_theme_changed(
        self, toggle_group: Adw.ToggleGroup, _param: GObject.ParamSpec
    ) -> None:
        """Callback when the theme selection changes.

        Args:
            toggle_group: The Adw.ToggleGroup emitting the signal.
            _param: The GObject.ParamSpec for active-name.
        """
        theme = toggle_group.get_active_name() or "system"
        log.info("Theme changed to %s.", theme)
        style_manager = Adw.StyleManager.get_default()
        self.settings.set_string("theme", theme)
        if theme == "light":
            style_manager.set_color_scheme(Adw.ColorScheme.FORCE_LIGHT)
        elif theme == "dark":
            style_manager.set_color_scheme(Adw.ColorScheme.FORCE_DARK)
        else:
            style_manager.set_color_scheme(Adw.ColorScheme.DEFAULT)

    def on_font_set(
        self, button: Gtk.FontDialogButton, _param: GObject.ParamSpec
    ) -> None:
        """Callback when the node font changes.

        Args:
            button: The Gtk.FontDialogButton emitting the signal.
            _param: The GObject.ParamSpec for font-desc.
        """
        font_desc = button.get_font_desc()
        if font_desc:
            font_string = font_desc.to_string()
            log.info("Node font changed to %s.", font_string)
            self.settings.set_string("node-font", font_string)

    def refresh_config_list(self) -> None:
        """Refreshes the config selector model."""
        self._loading = True
        configs = self.config_manager.get_configurations()

        # Keep track of IDs in order
        self.config_ids = [c["id"] for c in configs]

        # Update model
        # Clear/Splice
        if self.config_model.get_n_items() > 0:
            self.config_model.splice(0, self.config_model.get_n_items(), [])

        for c in configs:
            self.config_model.append(c["name"])

        # Select active
        active_id = self.settings.get_string("active-config-id")
        if active_id in self.config_ids:
            idx = self.config_ids.index(active_id)
            self.config_selector.set_selected(idx)
        elif configs:
            self.config_selector.set_selected(0)
            self.settings.set_string("active-config-id", configs[0]["id"])

        self._loading = False
        self.on_config_selected(self.config_selector, None)

    def on_config_selected(
        self, _row: Adw.ActionRow, _param: Optional[GObject.ParamSpec]
    ) -> None:
        """Callback when a configuration is selected."""
        if self._loading:
            return

        idx = self.config_selector.get_selected()
        if idx < 0 or idx >= len(self.config_ids):
            return

        self.current_config_id = self.config_ids[idx]
        self.settings.set_string("active-config-id", self.current_config_id)

        config = self.config_manager.get_configuration(self.current_config_id)
        if config:
            self.load_config_ui(config)

    def load_config_ui(self, config: Dict[str, Any]) -> None:
        """Loads configuration into the UI fields."""
        self._loading = True
        self.domain_name_row.set_text(config.get("name", ""))

        # Clear existing layers from all groups
        for row in self._layer_rows:
            parent = row.get_parent()
            if parent:
                parent.remove(row)
        self._layer_rows = []

        # Load layers into respective groups
        raw_layers = config.get("layers", [])

        # Enforce strict architecture and consolidate backends
        normalized_layers = self._normalize_config_layers(raw_layers)

        for layer_data in normalized_layers:
            self.create_layer_row(layer_data)

        # Ensure "Add" buttons are at the end of each group
        self._reorder_add_buttons()

        self._loading = False

    def _normalize_config_layers(self, layers: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """Ensures exactly 4 layers (CDN, LB, Proxy, App) and consolidates Backends."""
        cdn_layer = None
        lb_layer = None
        proxy_layer = None
        app_layer = None

        # Temp list for app backends to consolidate
        app_backends = []

        for layer in layers:
            ltype = layer.get("layer_type", "CDN")
            if ltype == "CDN":
                if not cdn_layer: cdn_layer = layer
            elif ltype == "Load Balancer":
                if not lb_layer: lb_layer = layer
            elif ltype in ["Cache Proxy", "Caching Proxy", "Cache"]:
                if not proxy_layer: proxy_layer = layer
            elif ltype in ["Application Backend", "Backend"]:
                app_backends.append(layer)

        # Create defaults if missing
        if not cdn_layer:
            cdn_layer = self._create_default_layer("CDN")
        if not lb_layer:
            lb_layer = self._create_default_layer("Load Balancer")
        if not proxy_layer:
            proxy_layer = self._create_default_layer("Cache Proxy")

        # Consolidate Backends
        if not app_backends:
            app_layer = self._create_default_layer("Application Backend")
            # Ensure at least one default node if host_url is hidden/unused
            if not app_layer.get("nodes"):
                 app_layer["nodes"] = [{
                    "name": "Default Backend",
                    "host_url": app_layer.get("host_url", "http://localhost"),
                    "provider": app_layer.get("provider", "Apache"),
                    "header_color": app_layer.get("header_color", ""),
                    "body_color": app_layer.get("body_color", ""),
                 }]
        else:
            # Use the first one as base
            app_layer = app_backends[0]
            # Ensure nodes list exists
            if "nodes" not in app_layer or not isinstance(app_layer["nodes"], list):
                app_layer["nodes"] = []

            # If the first layer had a URL but no nodes, move URL to node
            # Only if it seems to be a legacy layer (not already using nodes)
            if app_layer.get("host_url") and not app_layer["nodes"]:
                app_layer["nodes"].append({
                    "name": app_layer.get("name", "Backend"),
                    "host_url": app_layer.get("host_url"),
                    "provider": app_layer.get("provider"),
                    "header_color": app_layer.get("header_color"),
                    "body_color": app_layer.get("body_color"),
                })

            # Merge others
            for other in app_backends[1:]:
                # If other has nodes, append them
                if other.get("nodes"):
                    app_layer["nodes"].extend(other["nodes"])
                else:
                    # Convert to node
                    app_layer["nodes"].append({
                        "name": other.get("name", "Backend"),
                        "host_url": other.get("host_url"),
                        "provider": other.get("provider"),
                        "header_color": other.get("header_color"),
                        "body_color": other.get("body_color"),
                    })

        return [cdn_layer, lb_layer, proxy_layer, app_layer]

    def _reorder_add_buttons(self) -> None:
        """Ensures Add buttons are at the end of their lists."""
        # No-op since buttons are now in separate static groups at the bottom.
        pass

    def create_layer_row(self, data: Dict[str, Any]) -> None:
        """Creates a LayerRow and adds it to the appropriate group."""
        layer_type = data.get("layer_type", "CDN")

        # In strict mode, we don't allow deleting layers
        row = LayerRow(
            layer_data=data,
            on_delete=None,
            on_change=self.save_current_config,
        )
        row.connect("type-changed-request", self.on_layer_type_changed)
        self._layer_rows.append(row)

        if layer_type == "CDN":
            self.group_cdn.append(row)
        elif layer_type == "Load Balancer":
            self.group_lb.append(row)
        elif layer_type == "Cache Proxy" or layer_type in [
            "Caching Proxy",
            "Cache",
        ]:
            self.group_proxy.append(row)
        elif layer_type == "Application Backend" or layer_type == "Backend":
            self.group_app.append(row)
        else:
            # Fallback for unknown types
            log.warning(
                "Unknown layer type '%s'. Defaulting to Application.",
                layer_type,
            )
            self.group_app.append(row)

    def on_layer_type_changed(self, row: LayerRow, new_type_str: str) -> None:
        """Handles a request to change a layer's type (moving it to another group)."""
        log.info("Layer type changed to '%s'. Recreating row.", new_type_str)
        data = row.get_data()
        # Ensure the data reflects the new type
        data["layer_type"] = new_type_str

        # Remove old row (this triggers save, but that's fine)
        self.remove_layer(row)

        # Create new row in correct group
        self.create_layer_row(data)
        self.save_current_config()

    def on_details_changed(self, *_: Any) -> None:
        """Callback when domain details change."""
        if self._loading or not self.current_config_id:
            return

        # We can try to update the GtkStringList but it's easier to wait for refresh or save.
        self.save_current_config()

    def save_current_config(self) -> None:
        """Saves the current UI state to the configuration."""
        if self._loading or not self.current_config_id:
            return

        # Collect layers in the enforced order: CDN -> LB -> Proxy -> App
        ordered_layers: List[Dict[str, Any]] = []

        # Helper to get data from rows in a group
        def get_layers_from_group(
            group: Adw.PreferencesGroup,
        ) -> List[Dict[str, Any]]:
            layers = []
            # Iterate children. AdwPreferencesGroup children are not easily accessible via list?
            # We have self._layer_rows, we can filter by type or parent.
            # Filtering by parent is safer to respect visual order (if we allowed reordering).
            # But currently we don't support DnD reordering.
            # So just iterating self._layer_rows and sorting by type/group is enough?
            # No, user might expect the order within the group to matter (if we had multiple CDN layers).
            # Since we don't have DnD, the order is append-only.

            # Use `row.get_parent() == group`
            # But Gtk widget iteration is better.
            child = group.get_first_child()
            while child:
                if isinstance(child, LayerRow):
                    layers.append(child.get_data())
                child = child.get_next_sibling()
            return layers

        ordered_layers.extend(get_layers_from_group(self.group_cdn))
        ordered_layers.extend(get_layers_from_group(self.group_lb))
        ordered_layers.extend(get_layers_from_group(self.group_proxy))
        ordered_layers.extend(get_layers_from_group(self.group_app))

        data = {
            "id": self.current_config_id,
            "name": self.domain_name_row.get_text(),
            "entry_point": self.domain_name_row.get_text(),
            "layers": ordered_layers,
        }
        self.config_manager.save_configuration(self.current_config_id, data)

    def on_add_config(self, _btn: Gtk.Button) -> None:
        """Adds a new configuration."""
        dialog = AddConfigDialog(self.do_add_config)
        dialog.present(self)

    def do_add_config(self, domain: str) -> None:
        """Actually adds the config after dialog confirms."""
        # Create default CDN layer
        default_cdn_layer = {
            "name": "CDN",
            "description": "CDN Layer for " + domain,
            "layer_type": "CDN",
            "provider": "Akamai",  # Default provider
            # Use domain as host URL for CDN (first request)
            "host_url": domain,
            "custom_headers": {},
            "host_overrides": [],
            "path_match_only": [],
            "routing_rules": [],
        }

        new_id = self.config_manager.add_configuration(
            domain, domain, layers=[default_cdn_layer]
        )

        # Refresh first
        self.refresh_config_list()
        # Set active to new
        self.settings.set_string("active-config-id", new_id)
        self.refresh_config_list()

    def on_dns_apply(self, entry_row: Adw.EntryRow) -> None:
        """Validates and saves comma-separated DNS server IP addresses.

        Args:
            entry_row: The Adw.EntryRow emitting the apply signal.
        """
        raw_text = entry_row.get_text().strip()
        if not raw_text:
            self.settings.set_string("dns-servers", "")
            self.add_toast(Adw.Toast.new("Using system default DNS servers."))
            return

        servers = [s.strip() for s in raw_text.split(",") if s.strip()]
        invalid = []
        for server in servers:
            try:
                ipaddress.ip_address(server)
            except ValueError:
                invalid.append(server)

        if invalid:
            self.add_toast(
                Adw.Toast.new(
                    f"Invalid DNS IP address: {', '.join(invalid)}"
                )
            )
            return

        normalized = ", ".join(servers)
        self.settings.set_string("dns-servers", normalized)
        entry_row.set_text(normalized)
        self.add_toast(Adw.Toast.new("DNS servers saved."))

    def on_delete_config(self, _btn: Gtk.Button) -> None:
        """Prompts for confirmation before deleting the current configuration.

        Args:
            _btn: The button that emitted the clicked signal.
        """
        if not self.current_config_id:
            return

        config = self.config_manager.get_configuration(self.current_config_id)
        name = config.get("name", "this configuration") if config else "this configuration"

        dialog = Adw.AlertDialog.new(
            f"Delete “{name}”?",
            "This will permanently remove the domain configuration and all of its layers.",
        )
        dialog.add_response("cancel", "Cancel")
        dialog.add_response("delete", "Delete")
        dialog.set_response_appearance(
            "delete", Adw.ResponseAppearance.DESTRUCTIVE
        )
        dialog.set_default_response("cancel")
        dialog.set_close_response("cancel")
        dialog.connect("response", self._on_delete_config_response)
        dialog.present(self)

    def _on_delete_config_response(
        self, _dialog: Adw.AlertDialog, response: str
    ) -> None:
        """Handles confirmation response for deleting a configuration.

        Args:
            _dialog: The confirmation dialog.
            response: The selected response identifier.
        """
        if response != "delete" or not self.current_config_id:
            return
        self.config_manager.delete_configuration(self.current_config_id)
        self.refresh_config_list()
        self.add_toast(Adw.Toast.new("Configuration deleted."))

    def _create_default_layer(self, layer_type: str) -> Dict[str, Any]:
        """Creates a default layer configuration."""
        provider = "Akamai"
        if layer_type == "Load Balancer":
            provider = "Nginx"
        elif layer_type == "Cache Proxy":
            provider = "Varnish"
        elif layer_type == "Application Backend":
            provider = "Apache"

        return {
            "name": f"{layer_type}",
            "description": "",
            "layer_type": layer_type,
            "provider": provider,
            "host_url": "http://localhost",
            "custom_headers": {},
            "host_overrides": [],
            "path_match_only": [],
            "routing_rules": [],
            "nodes": [],
        }

    def remove_layer(self, row: LayerRow) -> None:
        """Removes a layer."""
        parent = row.get_parent()
        if parent:
            parent.remove(row)
        self._layer_rows.remove(row)
        self.save_current_config()

    def do_export_config(self, _row: Adw.ActionRow) -> None:
        """Exports the current configuration."""
        # We now want to export all configurations (full state)
        # To maintain some backward compatibility or offer choice, we could ask.
        # But the request is to export everything including top level domain.
        # Exporting a list of all configurations is the most complete approach.

        configs = self.config_manager.get_configurations()
        self.exporter.export_config(configs, on_success=self.on_export_success)

    def on_export_success(self, filepath: str) -> None:
        """Callback when configuration is exported."""
        self.add_toast(Adw.Toast.new(f"Exported to {filepath}"))

    def do_import_config(self, _row: Adw.ActionRow) -> None:
        """Imports the configuration."""
        self.exporter.import_config(self.on_config_imported)

    def on_config_imported(self, data: Union[List[Any], Dict[str, Any]]) -> None:
        """Callback when configuration is imported."""
        if isinstance(data, list):
            # Check if it's a list of layers (Legacy) or list of configs (New)
            if data and "layers" in data[0]:
                # It's a list of configs (each item has 'layers' key)
                log.info("Importing list of configurations.")
                self._import_full_configs(data)
            else:
                # Assume list of layers (Legacy)
                # Replaces layers of current config
                if not self.current_config_id:
                    self.add_toast(
                        Adw.Toast.new("No active configuration to import layers into.")
                    )
                    return
                log.info("Importing legacy layers list into current config.")
                config = self.config_manager.get_configuration(self.current_config_id)
                config["layers"] = data
                self.config_manager.save_configuration(self.current_config_id, config)
                self.load_config_ui(config)
                self.add_toast(
                    Adw.Toast.new("Layers imported into current configuration")
                )

        elif isinstance(data, dict):
            # Single configuration object
            if "layers" in data and "name" in data:
                log.info("Importing single configuration object.")
                self._import_full_configs([data])
            else:
                log.error("Imported dictionary does not look like a configuration.")
                self.add_toast(Adw.Toast.new("Invalid configuration format."))

    def _import_full_configs(self, configs: List[Dict[str, Any]]) -> None:
        """Imports a list of full configuration objects."""
        self.config_manager.import_configurations(configs)
        self.refresh_config_list()
        self.add_toast(Adw.Toast.new(f"Imported {len(configs)} configurations."))
