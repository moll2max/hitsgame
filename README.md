# Hitsgame

Build your own version of the game [Hitster][hitster]. The resulting cards
contain a QR code that point to an audio file on a webserver, no Spotify is
needed to play. The program generates a pdf with cards like this:

![Two sides of an example output page](example.png)

## Jeckster quick start

Run commands from the repository root. Create `tracks/` and add tagged MP3 or
FLAC files. Check `url_prefix` in `mkhitsgame.toml` before printing. Each QR code
contains the full URL of its audio file.

```sh
python jeckster-generator/mkhitsgame.py
```

See the [Jeckster guide](jeckster-generator/JECKSTER_NOTES.md) for Cricut
templates and duplex printing. For guided tag repair, run
`python mkhitsgame_interactive.py`. This can update the original audio files.

Git tracks the current deck in `build/`, including numbered front, back and
cut SVGs, `cards.pdf`, `ptc_front.pdf` and `ptc_back.pdf`. Before committing a
smaller deck, check for leftover numbered sheets from the previous build.

Git ignores `tracks/`, `out/`, build caches, diagnostics, dated builds and song reports.
Back up your library and deployed audio separately. Older printed cards may
still need files from earlier exports.

## Ingredients

Ingredients:

 * A collection of properly tagged MP3 or FLAC files. These files must have the
   `TITLE`, `ARTIST`, and `ORIGINALDATE` or `DATE` tags set.
 * A webserver that can serve static files.
 * Sheets of A4 paper, preferably 180 g/m².
 * Tokens from the original Hitster game, or a suitable replacement,
   e.g. poker chips.

Hardware tools needed:

 * A printer.
 * Preferably a paper cutter, alternatively scissors.

Software tools needed:

 * Either [Nix 2.17.0][nix217], which can provide all the needed packages,
   run with `nix develop --command ./mkhitsgame.py`.
 * Or install manually:
   * Python ≥ 3.11 with `qrcode==7.4.2` package.
   * FFmpeg with ffprobe, plus metaflac from the FLAC tools.
   * rsvg-convert (from librsvg) 2.55.1 or 2.57.1.

## Classic generator

 1. Create a directory named `tracks` and put the tracks in there that you want
    to include.
 2. Check `mkhitsgame.toml` next to the `tracks` directory. The classic
    generator requires a `font` entry. Add it if missing, as shown below.
 3. Run `mkhitsgame.py`. It will print statistics about the track distribution
    over years and decades, so you can tweak the track selection to balance out
    the game.
 4. You now have two new directories: `build` and `out`. `out` contains the
    tracks, compressed and anonymized. These files contain no metadata, and the
    anyone with a card URL can access the corresponding public file. `build`
    contains the pdf with the cards, as well as intermediate svg files.
 5. Upload the contents of `out` to your webserver.
 6. Print `build/cards.pdf` and cut out the cards.

## Configuration

The `mkhitsgame.toml` file follows the following format:

```toml
# The url prefix that your webserver will serve the track mp4s from.
url_prefix = "https://example.com/"

# Font to use on the cards.
font = "Cantarell"

# Whether to draw a grid around the cards. If you want to inspect the pdf on
# your computer, or if you are cutting the cards with scissors, you probably
# want to enable this. If you are cutting with a paper cutter, you should
# disable the grid, because if you don't cut *exactly* on the line you'll end
# up with ugly lines on the sides of the cards.
grid = true

# Whether to include crop marks at the sides of the page. If you are cutting
# with a paper cutter, you should enable this to know where to cut.
crop_marks = false
```

For the webserver, you need to configure it to serve the `.mp4` files with
`audio/mp4` MIME type. For Nginx, you can do this using the following snippet:

```nginx
types {
  audio/mp4 mp4;
}
```

## How to play

Refer [the original game rules][howplay] for how to play the game itself. You
do not need to connect Spotify. Scanning a QR code will open the track in your
browser. Most browsers will auto-play the track.

## License

Hitsgame is free software. It is licensed under the
[GNU General Public License][gplv3], version 3.

[gplv3]:   https://www.gnu.org/licenses/gpl-3.0.html
[hitster]: https://boardgamegeek.com/boardgame/318243/hitster
[howplay]: https://hitstergame.com/en-us/how-to-play-premium/
[nix217]:  https://nixos.org/download#nix-more
