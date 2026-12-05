# Plugins

Optional extension modules for OpenLabelServer.

## Planned capabilities

- Plugin interface and discovery
- Capability registration (render backends, barcode symbologies, output formats)
- Version compatibility checks
- Lifecycle management (load, configure, unload)

Plugins must not bypass RenderSpec or introduce undocumented public APIs. Any capability exposed through a plugin that affects observable behavior requires a published specification or RFC.

## Status

The plugin system will not be started for the time being: it was planned for
post-v1.0, but no milestone schedules it now, so the plugin items in
[CHECKLIST.md](../CHECKLIST.md) stay open. [ROADMAP.md](../ROADMAP.md) records the
work that is planned.

## Ownership

Owned by the **Governance** and **Platform** subsystems. See [AGENTS.md](../AGENTS.md).
