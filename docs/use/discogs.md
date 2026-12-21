# Your record collection (Discogs)

If your collection is on [Discogs](https://www.discogs.com), the stand can show the covers of your records – nice
for the time when no music is playing.

## Connect

1. Log in on discogs.com, open **Settings → Developers** and press **Generate new token**.
2. In the web interface, go to **Music → Discogs**, paste the token and press **Connect**. The stand finds your
   user name by itself.
3. It now loads the list of your records and then the covers one by one (about one per second – for 500 records a
   little over 8 minutes). After that it works without the internet too. Every 6 hours it looks for new records;
   **Sync now** does it right away.
4. Add a view with the template **"My collection (Discogs)"** or **"Collection as a ticker"** – or put the widget
   **"Discogs collection"** into a layout, for example the **Idle** layout.

!!! note "Your token"
    The token stays on the stand and is never shown again in the web interface. **Disconnect** deletes the token
    and the downloaded covers.

## The widget

The widget has two styles:

- **Big cover** – one cover with artist, title, year, label and format; it changes every 10 seconds to 2 minutes
  with a soft cross-fade. The background can be a blurred version of the cover.
- **Ticker** – the covers move slowly from right to left, with artist and title below.

The order is random (every record comes up before anything repeats), by date added or by artist.

## "From your collection"

When the stand recognizes a song that is on one of your records, "From your collection · Vinyl, LP" appears below
the title – in the Title widget, in the notification for a new song and in the web interface. It compares artist
and album (extras such as "Deluxe Edition" or "Remastered" do not count); for singles the song title is enough.
You can switch it off per widget.
