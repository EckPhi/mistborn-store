# Mistborn plugins

These plugins require the [Runtipi plugin fork](https://github.com/EckPhi/runtipi).
Official Runtipi v4.12.0 does not include plugin support. The minimum version
field checks version order; it cannot detect whether an unrelated runtime
implements the plugin API.

Add `https://github.com/EckPhi/mistborn-store` in **Settings → App Stores**,
refresh the store, and open **App Store → Plugins**. If the store is already
added, refresh it instead of adding it again.

| Plugin | Capability | Setup |
| --- | --- | --- |
| Tailscale | Compose customization | Enter the name of an existing Docker network, then enable attachment in each app's settings and restart the app. |
| Dashboard insights | Dashboard widgets | Install and open the dashboard. Use its Widgets menu to show or hide backup status and per-app resource usage. |

## Tailscale

This plugin attaches app containers to an existing external network. It does
not install Tailscale, authenticate to a tailnet, or create a network. Keep the
Tailscale/TSDProxy container attached: Runtipi prunes unused networks at startup.
Existing app networks remain attached. Services with `network_mode` are skipped.
The optional TSDProxy settings require an independently configured TSDProxy.
Disabling/removing the plugin changes Compose on the next app restart; restart
affected apps to detach them.

## Backup extensions

App backup hooks are authored in app definitions, not installed from this list.
The fork supports declarative backup adapters, but production Restic/Borg
adapters are not bundled here. The content-addressed backend in the runtime
repository is a test fixture and is deliberately excluded from this catalog.

## Maintaining this catalog

Each listing lives at `plugins/<id>/plugin.json`; the folder name must match
`id`. Runtipi supplies `urn` from the configured store slug. Increment
`tipi_version` for every published manifest change. Keep API compatibility and
capabilities accurate, and validate manifests against the target runtime's
`pluginManifestSchema` before publishing. See the runtime's
[`examples/plugins`](https://github.com/EckPhi/runtipi/tree/develop/examples/plugins)
for authoring documentation.

From a checkout of the target fork, run:

```sh
bun release/validate-catalog.ts /path/to/mistborn-store/plugins
```

This validates the actual runtime schema (including cross-field references),
not just JSON syntax.
