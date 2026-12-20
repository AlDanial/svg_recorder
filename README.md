# svg_recorder

Record a terminal session as a small animated SVG.

    svg_recorder            # opens a shell; exit the shell to stop recording
    svg_recorder "cmd"      # records one command and stops when it exits
    svg_recorder render recording.cast -o out.svg
    svg_recorder render recording.cast -o out.svg --html   # also writes out.html
    svg_recorder --time-compress 0.3 recording.cast        # same as 'render'; writes recording.svg

While a recording is in progress the terminal's title bar reads
`🔴🔴🔴 RECORDING — svg_recorder 🔴🔴🔴`, in front of any title your shell or
programs set. The title is restored when recording stops and never appears in
the SVG.

## Annotating an SVG

    svg_recorder --annotate notes.txt demo.svg      # writes demo-annotated.svg

adds timed annotations to an existing SVG: notes in a box below it, pauses,
and titles shown in a box over it. Each line of the annotation file is a time
offset, written `M:S` or `M:S.F`, followed by the text to show from that time
until the next note:

    0:01.1  Hello
    0:05.5  welcome to this recording
    0:09

No note shows until 0:01.1; then "Hello" shows until 0:05.5, and "welcome to
this recording" until 0:09, where a time with no text clears it again.

Notes appear in a rounded, bordered box, in a sans-serif font, inside a tinted
band added below the recording. The band leaves the same margin above the box
as below it, so on an `--html` page the note sits midway between the terminal
and the playback controls. Notes wider than the box wrap onto more lines; the
box is as tall as the longest note needs and keeps that height throughout, and
it is hidden while there is no note to show. `-o`, `--gzip` and `--html`
apply. Annotating an SVG that already has notes adds a second band beneath the
first.

Notes and modals have slate blue boxes with pale text by default.
`--footer-colors BG FG` gives them background BG and text FG instead, with a
border of FG at half strength.

A line can instead hold the recording still:

    1:17  [modal(2.5): The Title]
    2:35  [sleep 3.1]

`[sleep 3.1]` holds the frame shown at 2:35 for 3.1 seconds before the next one
appears. `[modal(2.5): The Title]` holds the frame shown at 1:17 for 2.5
seconds while "The Title" appears in large type in a rounded box over the
dimmed recording. The box takes about a fifth of the SVG's width and height,
growing to fit longer text; `\n` in the text starts a new line, as in
`[modal(3): this is line 1\nthis is line 2]`.

All times in the annotation file are times in the SVG being annotated, as you
see them when you play it: a pause moves everything after it later, so a note
or pause after an earlier one keeps its place in the recording. Entries at the
same time take effect in the order of their lines. In a looping SVG, entries at
or after the end of the loop are left out with a warning.

When the annotation file is read:

- spaces and tabs before the time offset are ignored, so lines may be indented;
- blank lines are ignored;
- a line whose first non-blank character is `#` is a comment and is ignored.

## Combining SVGs

    svg_recorder --combine intro.svg demo.svg outro.svg -o tutorial.svg

joins two or more SVGs into one that plays them in the order given; without
`-o` it is named after the first, as `intro-combined.svg`. The result loops
unless `--no-loop` is given, whatever the inputs did, and `--gzip` and `--html`
apply. Inputs may be `.svg` or `.svgz` files, including annotated and combined
ones.

Each clip plays for its full length, including the 2 second hold at its end,
and looks as it did on its own. Clips recorded at different terminal sizes sit
at the top left of a canvas as large as the largest one, with the rest filled
in that clip's background color.

To add titles or pauses between clips, annotate the combined SVG: a time in
the annotation file is a time in the combined SVG, so the second clip above
starts at the length of the first.

SVGs written before `--combine` existed cannot be combined or annotated; render
them again from their `.cast` files.

Pre-commands run in a non-interactive shell, so put aliases in your shell rc file rather than in pre-commands.

The SVG animates inside an `<img>` tag on GitHub and PyPI. On PyPI the README
must reference the absolute raw GitHub URL of the SVG, since PyPI cannot
resolve relative paths.

## Options

```
positional arguments:
  command               command to record; omit for an interactive shell. An existing .cast file is
                        rendered instead of recorded. With --annotate, the existing .svg file to add
                        notes to

options:
  -h, --help            show this help message and exit
  -v, --version         show program's version number and exit
  -c, --pre-commands COMMANDS
                        semicolon delimited shell commands to run before recording starts
  -F, --pre-commands-file FILE
                        file of shell commands to run before recording starts
  --keep-recording      keep the intermediate .cast file next to the SVG
  -a, --annotate FILE   apply timed annotations to an existing SVG, given in place of the command; each
                        line of FILE is a time (M:S or M:S.F) followed by note text, [sleep SECONDS] or
                        [modal(SECONDS): TEXT]
  --combine SVG [SVG ...]
                        join two or more SVGs into one that plays them in the order given
  -t, --time-delta SECONDS
                        seconds between frame captures (default 0.05)
  --time-compress X     shorten pauses spent waiting for a keystroke to at most X seconds; works with a
                        command to record or an existing .cast file
  -f, --footer          show the last keystrokes in a footer row
  --footer-colors BG FG
                        background and text colors of the --footer row and, if given, of --annotate notes
                        and modals in place of their own
  -o, --output FILE     SVG output file
  --cursor              render the cursor
  --no-loop             play once instead of looping
  --gzip                write gzip compressed output to a .svgz file
  --html                also write an .html page that plays the SVG with
                        playback controls
```

Use 'svg_recorder FILE.cast' or 'svg_recorder render FILE.cast' to render a saved recording,
'svg_recorder --annotate NOTES FILE.svg' to add timed notes, pauses and titles to an SVG, and
'svg_recorder --combine A.svg B.svg ...' to join SVGs.

## HTML player

`--html` writes a page next to the SVG (`out.svg` gives `out.html`) that
embeds the recording and adds play/pause, restart, a scrubber and a speed
control.  Keys: space plays or pauses, the left and right arrows seek one
second, `,` and `.` step 50 ms, `r` restarts.

The page is a single self-contained file with no external scripts, styles or
fonts, so it can be opened straight from disk or published as is, for example
on GitHub Pages: commit `out.html` to the Pages branch and open
`https://USER.github.io/REPO/out.html`.  It needs no Jekyll configuration and
can be embedded in another page with an `<iframe>`.  The page carries its own
copy of the recording, so the `.svg` file does not have to be published with it.
Two things to watch: `--html` replaces any existing `.html` file of the same
name (so `-o index.svg --html` overwrites `index.html`), and GitHub Pages does
not publish files whose names start with `_` or `.`.

## Benchmarks

For the tdb TUI session in `tests/benchmark.cast`: default renders at 175,932 bytes (15,816 bytes gzipped), versus termtosvg's 2,022,472 bytes (138,572 bytes gzipped). The default is **11.5×** smaller raw and **8.8×** smaller gzipped.

Reproduce with: `uv run python tools/sizes.py tests/benchmark.cast`
