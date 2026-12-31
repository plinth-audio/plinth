# Plugins

Plugins add new widgets, recognition services or connections (such as Sonos) to your stand.

## From the catalog

The easiest way: under **Plugins → Catalog** you find reviewed plugins. **Install** is all it takes.

- **Official** means: from the plinth project itself.
- **Community** means: built by others and reviewed before it was added to the catalog. The stand asks once
  before installing.

When there is a new version, the catalog shows "Update" – tap **Update to …** once.

![The Plugins area with the catalog open: ShazamIO and Sonos, both official, each with an Install button](../assets/screens/web-plugins-light.webp#only-light){ .screen }
![The Plugins area with the catalog open: ShazamIO and Sonos, both official, each with an Install button](../assets/screens/web-plugins-dark.webp#only-dark){ .screen }

## From a file

Widgets and recognition services that others (or you) have built also come as a file ending in **.zip** or
**.py**.

1. Go to **Plugins**.
2. Drag the file onto the field, or tap **Choose file …**.
3. Wait a moment: the stand tries the plugin out first. If everything works, the new widget is running on the
   display right away and has its own view in the list.

If a file does not work, it is **not** installed, and you see what is wrong.

Some plugins need extra programs from the internet. The stand downloads them by itself; this can take a few
minutes. If it fails (for example without internet), the plugin shows **Install packages again** – just tap it
later.

The switch turns a plugin off, **Remove** deletes it (its views disappear too).

!!! warning
    Plugins are small programs. Only install files from people you trust.

## Safe mode

If the display crashes several times in a row right after starting, the stand starts without plugins by itself.
A note appears at the top of the settings. Switch off the plugin you added last and tap **Start normally**.
