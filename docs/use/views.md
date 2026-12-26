# Views and layouts

A **view** is what the display shows – for example a spectrum, a clock, or the cover and title side by side.
The right button on the stand switches through your views.

Each view is made of **widgets** that you arrange yourself, like apps on a phone's home screen.

## Your views

Under **Display → Views** you see the list of views.

- Tap the round button on the left to show a view on the stand **right now**.
- The switch on the right decides whether the button on the stand includes this view when switching through.
- Use the arrows to change the order.
- Tap a view to change its **name** and **colour**, to **duplicate** it or to **delete** it.
- **+ Add view** offers ready-made templates, for example "Cover + spectrum", "Glow line" or "Calm clock".

## The layout editor

Open a view and choose **Edit layout**. The editor fills the whole screen.

![The layout editor: layouts at the top, the live display in the middle, the widget bar below, layers and settings on the right](../assets/screens/web-editor-light.webp#only-light){ .screen }
![The layout editor: layouts at the top, the live display in the middle, the widget bar below, layers and settings on the right](../assets/screens/web-editor-dark.webp#only-dark){ .screen }

1. In the middle you see the display. The picture is real: while the editor is open, the stand shows exactly what
   you are editing.
2. **Add a widget:** tap it in the widget bar below. It goes into a free spot. On a computer you can also drag it
   onto the display.
3. **Move and resize:** drag a widget, or drag its corners. On a phone: tap the widget and use **−** and **+**
   under **Size**.
4. The selected widget also has its **colour** and its own settings.
5. Change the **name** of the view at the top, or on the right under "View" when no widget is selected.
6. **Undo** takes back the last step, **Done** closes the editor. Everything is saved right away.

Keyboard: arrow keys move the selected widget, ++shift++ + arrow keys change its size, ++cmd+z++ or ++ctrl+z++
undoes.

### Layers

Widgets may **overlap**, like layers in an image editor. What you add later lies on top (the notification always
stays in front).

The **Layers** list (on the right; on a phone via **Layers** below the display) shows all layers, top = front.

- Drag the handle ⠿ to move a layer up or down.
- The **eye** hides a layer and shows it again.
- Tapping a layer selects it – handy when a widget is completely covered by another one.

Each widget has these layer settings:

- **Opacity** – less means see-through.
- **Blending** – **Normal** covers what is below. **Lighten** only lets bright parts show through – nice for a
  spectrum on top of the ambient light or a picture.
- **Hide** – stays in the layout, but is not shown.

If the display is already full, a new widget is added as the top layer.

## Layouts: different things in different situations

A view can have several **layouts**. Which one is shown depends on what is going on at the stand:

| State | When |
|---|---|
| **Microphone muted** | The microphone is switched off with the left button. |
| **Idle** | For a while only silence, background noise or conversation without music. If music was playing shortly before, the stand waits a few minutes longer while people talk. How long "a while" is, you set in the editor under **Idle after** (applies to all views, 0 = never). |
| **Song recognized** | Music is playing and song recognition knows the title. |
| **Song not recognized** | Music is playing, but the title is not known – also when recognition is off. |

At the top of the editor the layouts of the view are shown side by side. The first one is called **Default**; it is
shown whenever no other layout is in charge. New views usually already have an **Idle** layout with a clock.

- **New layout:** **+ Add layout** first asks what to start with: an **empty layout** or a suggestion from a
  template. Then tap the states below **"…" shown for** in which it should appear (blue with a tick = this layout).
  Grey text shows which layout has that state right now; tapping takes it over.
- **Back to Default:** tap a blue state again, or tap the grey state in the Default layout.
- **Rename**, **Duplicate** and **Delete** are next to the states. The states of a deleted layout go back to
  Default.
- If a layout is shown for "Song recognized" and something else, you can choose above the display whether the
  preview runs **with an example song** or **without a song**.

!!! example
    Default shows a spectrum across the whole display. A second layout "With cover" for **Song recognized**
    shows the cover and title on the left and a narrow spectrum next to it.

Views made only of calm widgets (clocks, fireplace, lava lamp, snow …) stay as they are when it is quiet – they do
not switch to the clock.

## Notifications

The **Notification** widget (under "Other") only shows up briefly when something happens: **a new song** (with
cover and title), **microphone off** or **microphone on**. It floats above the other widgets; its box in the grid
decides where it appears.

You can set when it appears, its **style** (Pill: small and round, Card: bigger cover, Bar: across the whole
width), how it **enters** (from the top, from the bottom or a soft fade), the **alignment**, how long it stays,
what it shows (cover, artist, album, year) and the **background** (dark, colour from the cover, light).
**Show on the display now** demonstrates it once.

!!! note
    A notification belongs to a layout. For "Microphone off" to appear, it has to be in the layout that is shown
    when the microphone is muted (usually "Idle"). New views already come with suitable notifications.
